"""Offline microphone connection and P48 envelope before PressureMixer.

This is a configurable signal model, without electrical transients or DC.
All channels start disconnected with phantom off. The preamp noise remains.
"""
import math
import numpy as np


_STEPS = np.arange(1, 129, dtype=np.float64)


class MicPower:
    def __init__(self, rate, *, startup_ms=250., fade_ms=5.):
        if rate not in (48000, 96000):
            raise ValueError("Expected 48 or 96 kHz")
        if not (math.isfinite(startup_ms) and startup_ms >= 0 and
                math.isfinite(fade_ms) and fade_ms > 0):
            raise ValueError("Invalid timing")
        self._rate = int(rate)
        self._delay = round(rate * startup_ms / 1000)
        self._fade = max(1, round(rate * fade_ms / 1000))
        self._state = [(None, False, 0, 0)] * 128

    def process(self, mixer, pressure_pa, commands=(), *, switches=()):
        """Switch rows: (channel, offset, kind, phantom_enabled).

        kind is None, 'dynamic' or 'condenser'. Each row sets both controls.
        Use the same sample rate as the mixer. State commits after mixing.
        """
        if mixer.rate != self._rate:
            raise ValueError("Mixer and power sample rates differ")
        x = np.array(pressure_pa, dtype=np.float32, copy=True)
        if x.shape != (128, 128) or not np.isfinite(x).all():
            raise ValueError("Expected finite 128 by 128 pressures")
        changes = {}
        for ch, offset, kind, power in switches:
            if any(type(i) is not int or not 0 <= i < 128 for i in (ch, offset)):
                raise ValueError("Invalid channel or offset")
            if kind not in (None, "dynamic", "condenser") or type(power) is not bool:
                raise ValueError("Invalid microphone or power")
            if offset in changes.setdefault(ch, {}):
                raise ValueError("Duplicate switch")
            changes[ch][offset] = kind, power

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
        out = mixer.process(x, commands)
        self._state = pending
        return out
