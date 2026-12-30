"""SIMS Mix 8. Stereo playback and PCM24 bounce from mono stems."""
from dataclasses import dataclass
from contextlib import closing
import wave
from threading import Lock
from .mic_power import MicPower
import numpy as np
from .dynamics import Dynamics, Processor
from .tone import Tone, ChannelTone
from .pressure import PressureMixer
from .wav_mic import blocks, _new_output


@dataclass(frozen=True)
class Strip:
    db: float = 0
    pan: float = 0
    mute: bool = False
    solo: bool = False
    gain: int = 40
    pad: bool = False
    condenser: bool = False
    phantom: bool = False
    source_db: float = 0
    tone: Tone = Tone()
    dynamics: Dynamics = Dynamics()
    aux1: float = -90
    aux2: float = -90


class Meters:
    """One peak window shared by playback and the GUI, with sticky overloads."""
    def __init__(self, count):
        self.lock = Lock()
        self.loss = np.zeros((count, 2))
        self.peaks = np.full(count + 2, -np.inf)
        self.clip = np.zeros(count + 2, dtype=bool)

        self.aux = np.full(2, -np.inf)
        self.aux_clip = np.zeros(2, dtype=bool)

    def read_aux(self):
        with self.lock:
            result = self.aux.copy(), self.aux_clip.copy()
            self.aux.fill(-np.inf)
            return result

    def push(self, adc, output, reductions=None, aux=None):
        with np.errstate(divide="ignore"):
            lr = 20 * np.log10(np.max(np.abs(output), axis=0))
            if aux is not None:
                sends = 20 * np.log10(np.max(np.abs(aux), axis=0))
        with self.lock:
            if aux is not None:
                np.maximum(self.aux, sends, out=self.aux)
                self.aux_clip |= sends > 0
            np.maximum(self.peaks[:-2], adc["adc_peak_dbfs"], out=self.peaks[:-2])
            np.maximum(self.peaks[-2:], lr, out=self.peaks[-2:])
            if reductions is not None:
                np.maximum(self.loss, reductions, out=self.loss)
            self.clip[:-2] |= adc["clip"]
            self.clip[-2:] |= lr > 0

    def read(self):
        with self.lock:
            result = self.peaks.copy(), self.clip.copy()
            self.peaks.fill(-np.inf)
            return result

    def reductions(self):
        with self.lock:
            result = self.loss.copy()
            self.loss.fill(0)
            return result

    def reset(self):
        with self.lock:
            self.loss.fill(0)
            self.clip.fill(False)
            self.aux.fill(-np.inf)
            self.aux_clip.fill(False)
            self.peaks.fill(-np.inf)


class Master:
    def __init__(self):
        self.last = None

    def mix(self, planes, strips, master_db):
        if not 1 <= len(strips) <= 8 or planes.shape != (len(strips), 128):
            raise ValueError("Expected one strip per channel")
        if not -90 <= master_db <= 12:
            raise ValueError("Master outside range")
        solo = any(s.solo for s in strips)
        gains = np.zeros((len(strips), 2))
        for i, s in enumerate(strips):
            if not -1 <= s.pan <= 1 or not -90 <= s.db <= 12:
                raise ValueError("Strip outside range")
            if s.mute or (solo and not s.solo):
                continue
            angle = (s.pan + 1) * np.pi / 4
            gains[i] = (0 if s.pan == 1 else np.cos(angle),
                        0 if s.pan == -1 else np.sin(angle))
            gains[i] *= 10 ** ((s.db + master_db) / 20)
        out = planes.T @ gains
        if self.last is not None and not np.array_equal(self.last, gains):
            start = planes.T @ self.last
            out = start + (out - start) * (np.arange(1, 129)[:, None] / 128)
        self.last = gains
        return out


class Returns:
    """Two mono pre-fader sends. Route 0 = LR, 1/2 = audition, 3 = split."""
    def __init__(self):
        self.last = None
        self.route = None
        self.fade = np.arange(1, 129)[:, None] / 128

    def mix(self, planes, strips, lr, route):
        if route not in (0, 1, 2, 3):
            raise ValueError("Invalid monitor route")
        gains = np.zeros((len(strips), 2))
        for i, strip in enumerate(strips):
            for j, db in enumerate((strip.aux1, strip.aux2)):
                if not -90 <= db <= 0:
                    raise ValueError("Invalid send level")
                if not strip.mute and db > -90:
                    gains[i, j] = 10 ** (db / 20)
        pair = planes.T @ gains
        if self.last is not None and not np.array_equal(gains, self.last):
            start = planes.T @ self.last
            pair = start + (pair - start) * self.fade
        self.last = gains
        self.pair = pair

        def output(which):
            if which == 0:
                return lr
            if which == 3:
                return pair
            return np.repeat(pair[:, which-1:which], 2, axis=1)

        result = output(route)
        if self.route is not None and self.route != route:
            old = output(self.route)
            result = old + (result - old) * self.fade
        self.route = route
        return result


def stream(library, paths, controls, rate=48000, meters=None, monitor=None):
    master = Master()
    returns = Returns() if monitor is not None else None
    filters = [ChannelTone(rate) for _ in paths]
    with PressureMixer(library, rate, .01, 40, channels=len(paths)) as mic, \
            closing(blocks(paths, rate)) as tracks:
        power = MicPower(rate, channels=len(paths))
        processors = [Processor(mic._lib, rate) for _ in paths]
        previous = None
        source_levels = [None] * len(paths)
        for x, n in tracks:
            strips, level = controls()
            if len(strips) != len(paths):
                raise ValueError("Expected one strip per track")
            settings = [(s.gain, s.pad, "condenser" if s.condenser else "dynamic",
                         s.phantom) for s in strips]
            commands, switches = [], []
            for c, (gain, pad, kind, phantom) in enumerate(settings):
                before = previous[c] if previous is not None else (40, False)
                if before[:2] != (gain, pad):
                    commands.append((c, 0, gain, pad))
                if previous is not None and before[2:] != (kind, phantom):
                    switches.append((c, 0, kind, phantom))
            if previous is None:
                power.prepare(s[2:] for s in settings)
                if commands:
                    silence = np.zeros_like(x)
                    for i in range((rate * 3 // 1000 + 127) // 128):
                        mic.process(silence, commands if i == 0 else ())
                    commands.clear()
            for c, s in enumerate(strips):
                if not -24 <= s.source_db <= 24:
                    raise ValueError("Virtual source outside range")
                target = 10 ** (s.source_db / 20)
                last = source_levels[c]
                if last is not None and last != target:
                    x[c] *= np.linspace(last, target, 129)[1:]
                elif target != 1:
                    x[c] *= target
                source_levels[c] = target
            power.process(mic, x, commands, switches=switches)
            previous = settings
            planes = mic.planes()
            for c, strip in enumerate(strips):
                planes[c] = filters[c].apply(planes[c], strip.tone)
            reductions = [processors[c].apply(planes[c, :n], s.dynamics)
                          for c, s in enumerate(strips)]
            output = master.mix(planes, strips, level)
            heard = returns.mix(planes, strips, output, monitor()) if returns else output
            if meters is not None:
                if returns:
                    meters.push(mic.meters(), output[:n], reductions, returns.pair[:n])
                else:
                    meters.push(mic.meters(), output[:n], reductions)
            yield heard[:n]


def export(library, paths, controls, output, rate=48000, meters=None, monitor=None):
    overs = 0
    with _new_output(output) as dest, wave.open(dest, 'wb') as writer, \
            closing(stream(library, paths, controls, rate, meters, monitor)) as source:
        writer.setparams((2, 3, rate, 0, 'NONE', ''))
        for y in source:
            overs += int(np.count_nonzero(np.abs(y) > 1))
            pcm = np.clip(np.rint(y * 8388608), -8388608, 8388607).astype('<i4')
            writer.writeframesraw(pcm.view('u1').reshape(-1, 4)[:, :3].tobytes())
    return overs


def play(library, paths, controls, stop, rate=48000, device_factory=None, meters=None, monitor=None):
    if device_factory is None:
        from sounddevice import OutputStream
        device_factory = OutputStream
    underruns = overs = 0
    with device_factory(samplerate=rate, channels=2, dtype='float32', latency='low') as device, \
            closing(stream(library, paths, controls, rate, meters, monitor)) as source:
        for y in source:
            if stop.is_set():
                device.abort()
                break
            overs += int(np.count_nonzero(np.abs(y) > 1))
            underruns += int(device.write(np.clip(y, -1, 1).astype('f', order='C')))
    return overs, underruns
