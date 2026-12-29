"""SIMS Mix 8. Stereo playback and PCM24 bounce from mono stems."""
from dataclasses import dataclass
from contextlib import closing
import wave
import numpy as np
from .pressure import PressureMixer
from .wav_mic import blocks, _new_output


@dataclass(frozen=True)
class Strip:
    db: float = 0
    pan: float = 0
    mute: bool = False
    solo: bool = False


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


def stream(library, paths, controls, rate=48000):
    master = Master()
    with PressureMixer(library, rate, .01, 40, channels=len(paths)) as mic, \
            closing(blocks(paths, rate)) as tracks:
        for x, n in tracks:
            strips, level = controls()
            mic.process(x)
            yield master.mix(mic.planes(), strips, level)[:n]


def export(library, paths, controls, output, rate=48000):
    overs = 0
    with _new_output(output) as dest, wave.open(dest, 'wb') as writer, \
            closing(stream(library, paths, controls, rate)) as source:
        writer.setparams((2, 3, rate, 0, 'NONE', ''))
        for y in source:
            overs += int(np.count_nonzero(np.abs(y) > 1))
            pcm = np.clip(np.rint(y * 8388608), -8388608, 8388607).astype('<i4')
            writer.writeframesraw(pcm.view('u1').reshape(-1, 4)[:, :3].tobytes())
    return overs


def play(library, paths, controls, stop, rate=48000, device_factory=None):
    if device_factory is None:
        from sounddevice import OutputStream
        device_factory = OutputStream
    underruns = overs = 0
    with device_factory(samplerate=rate, channels=2, dtype='float32', latency='low') as device, \
            closing(stream(library, paths, controls, rate)) as source:
        for y in source:
            if stop.is_set():
                device.abort()
                break
            overs += int(np.count_nonzero(np.abs(y) > 1))
            underruns += int(device.write(np.clip(y, -1, 1).astype('f', order='C')))
    return overs, underruns
