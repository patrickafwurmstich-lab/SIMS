"""Offline microphone connection and P48 envelope before PressureMixer.

This is a configurable signal model, without electrical transients or DC.
By default channels start disconnected with phantom off. The preamp noise remains.
"""
import math
import numpy as np


_STEPS = np.arange(1, 129, dtype=np.float64)


class MicPower:
    def __init__(self, rate, *, startup_ms=250., fade_ms=5., batch_ramps=False, channels=128):
        if type(channels) is not int or not 1 <= channels <= 128:
            raise ValueError("Expected 1 to 128 MIC channels")
        if rate not in (48000, 96000):
            raise ValueError("Expected 48 or 96 kHz")
        if not (math.isfinite(startup_ms) and startup_ms >= 0 and
                math.isfinite(fade_ms) and fade_ms > 0):
            raise ValueError("Invalid timing")
        if type(batch_ramps) is not bool:
            raise TypeError("Expected boolean batch_ramps")
        self._scratch = np.empty((32, 128), dtype=np.float64) if batch_ramps else None
        self._rate = int(rate)
        self._delay = round(rate * startup_ms / 1000)
        self._fade = max(1, round(rate * fade_ms / 1000))
        self._state = [(None, False, 0, 0)] * channels

    def prepare(self, sources):
        """Set settled source states before starting a new offline transport."""
        states = []
        for kind, power in sources:
            if kind not in ("dynamic", "condenser") or type(power) is not bool:
                raise ValueError("Invalid initial microphone")
            level = self._fade if kind == "dynamic" or power else 0
            states.append((kind, power, 0, level))
        if len(states) != len(self._state):
            raise ValueError("Expected one microphone per channel")
        self._state = states

    def process(self, mixer, pressure_pa, commands=(), *, switches=()):
        """Switch rows: (channel, offset, kind, phantom_enabled).

        kind is None, 'dynamic' or 'condenser'. Each row sets both controls.
        Use the same sample rate as the mixer. State commits after mixing.
        """
        if mixer.rate != self._rate:
            raise ValueError("Mixer and power sample rates differ")
        x = np.array(pressure_pa, dtype=np.float32, copy=True)
        if x.shape != (len(self._state), 128) or not np.isfinite(x).all():
            raise ValueError(f"Expected finite {len(self._state)} by 128 pressures")
        changes = {}
        for ch, offset, kind, power in switches:
            if any(type(i) is not int or not 0 <= i < 128 for i in (ch, offset)) or ch >= len(self._state):
                raise ValueError("Invalid channel or offset")
            if kind not in (None, "dynamic", "condenser") or type(power) is not bool:
                raise ValueError("Invalid microphone or power")
            if offset in changes.setdefault(ch, {}):
                raise ValueError("Duplicate switch")
            changes[ch][offset] = kind, power

        batch = None if self._scratch is not None else False
        ramps = []
        envelopes = {}
        pending = self._state.copy()
        for ch, (kind, power, wait, level) in enumerate(self._state):
            events = changes.get(ch, {})
            if not events and not wait:
                enabled = kind == "dynamic" or (kind == "condenser" and power)
                if enabled and level == self._fade:
                    continue
                if not enabled and level == 0:
                    x[ch].fill(0)
                    continue
            # One monotone ramp per channel, possibly after a silent wait.
            # Keep interrupted ramps and multiple switches on the general path.
            if batch is None:
                # Shared curves already handle synchronized or sparse changes.
                batch = self._fade <= 2**52 and (
                    len(set(self._state)) >= 16 or
                    (len(changes) >= 16 and
                     len({offset for group in changes.values() for offset in group}) >= 16))
            if batch:
                rising = falling = False
                if not events:
                    rising = (kind == "dynamic" or (kind == "condenser" and power)) and (not wait or not level)
                    falling = not wait and not rising
                    offset = 0
                elif len(events) == 1 and len(changes) >= 16:
                    offset, (target, on) = next(iter(events.items()))
                    if target == "condenser" and not wait:
                        rising = on and level == 0 and not (kind == "dynamic" or (kind == "condenser" and power))
                        falling = not on and level == self._fade and (kind == "dynamic" or (kind == "condenser" and power))
                        if rising or falling:
                            kind, power = target, on
                            wait = self._delay if rising else 0
                if rising or falling:
                    start = offset + wait
                    remaining = max(0, start - 128)
                    count = max(0, 128 - start)
                    final = min(self._fade, level + count) if rising else max(0, level - count)
                    pending[ch] = kind, power, remaining, final
                    if not count:
                        x[ch] *= 0.0
                    else:
                        ramps.append((ch, level, start, 1 if rising else -1))
                    continue
            # Equal initial state and switches produce one shared envelope.
            key = (self._state[ch], tuple(events.items()))
            if key in envelopes:
                curve, pending[ch] = envelopes[key]
                np.multiply(x[ch], curve, out=x[ch])
                continue
            curve = np.empty(128, dtype=np.float64)
            # Split at switches and at the exact end of the startup wait.
            start = 0
            for end in sorted(events) + [128]:
                while start < end:
                    n = min(wait, end - start) if wait else end - start
                    active = kind == "dynamic" or (kind == "condenser" and power and not wait)
                    limit = self._fade if active else 0
                    segment = curve[start:start+n]
                    if level == limit:
                        segment.fill(float(active))
                    elif self._fade > 2**52:
                        for j in range(n):
                            level = min(limit, level + 1) if active else max(0, level - 1)
                            segment[j] = level / self._fade
                    elif active:
                        np.minimum(level + _STEPS[:n], limit, out=segment)
                        segment /= self._fade
                        level = min(limit, level + n)
                    else:
                        np.maximum(level - _STEPS[:n], 0, out=segment)
                        segment /= self._fade
                        level = max(0, level - n)
                    wait = max(0, wait - n)
                    start += n
                if end < 128:
                    old = kind == "condenser" and power
                    kind, power = events[end]
                    if kind != "condenser" or not power:
                        wait = 0
                    elif not old:
                        wait = self._delay
            pending[ch] = kind, power, wait, level
            envelopes[key] = curve, pending[ch]
            np.multiply(x[ch], curve, out=x[ch])
        if ramps:
            channels, levels, starts, signs = np.asarray(ramps, dtype=np.int64).T
            if channels[-1] - channels[0] + 1 != len(channels):
                steps = np.maximum(_STEPS - starts[:, None], 0)
                curves = levels[:, None] + signs[:, None] * steps
                np.clip(curves, 0, self._fade, out=curves)
                curves /= self._fade
                x[channels] = x[channels] * curves
            else:
                width = len(self._scratch)
                for first in range(0, len(channels), width):
                    group = slice(first, first + width)
                    ids = channels[group]
                    curves = self._scratch[:len(ids)]
                    np.subtract(_STEPS, starts[group, None], out=curves)
                    np.maximum(curves, 0, out=curves)
                    curves *= signs[group, None]
                    curves += levels[group, None]
                    np.clip(curves, 0, self._fade, out=curves)
                    curves /= self._fade
                    view = x[ids[0]:ids[-1]+1]
                    np.multiply(view, curves, out=view)
        out = mixer.process(x, commands)
        self._state = pending
        return out
