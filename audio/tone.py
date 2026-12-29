"""Per-channel polarity, Butterworth high-pass and four peaking biquads."""
from dataclasses import dataclass
import math
import numpy as np
from scipy.signal import sosfilt


@dataclass(frozen=True)
class Tone:
    invert: bool = False
    hpf: float = 0
    enabled: bool = False
    bands: tuple = ((100, 0, 1), (400, 0, 1), (2000, 0, 1), (8000, 0, 1))


def sections(tone, rate):
    rows = []
    if tone.hpf:
        if not 20 <= tone.hpf <= 500:
            raise ValueError("HPF outside 20–500 Hz")
        w = math.tau * tone.hpf / rate
        b = (1 + math.cos(w)) / 2
        a = math.sin(w) / math.sqrt(2)
        rows.append([b, -2*b, b, 1+a, -2*math.cos(w), 1-a])
    if len(tone.bands) != 4:
        raise ValueError("Expected four EQ bands")
    for hz, db, q in tone.bands:
        if not (20 <= hz <= 20000 and -15 <= db <= 15 and .3 <= q <= 10):
            raise ValueError("Invalid EQ band")
        if tone.enabled and db:
            w = math.tau * hz / rate
            a = math.sin(w) / (2*q)
            gain = 10 ** (db / 40)
            c = -2*math.cos(w)
            rows.append([1+a*gain, c, 1-a*gain, 1+a/gain, c, 1-a/gain])
    if not rows:
        return None
    sos = np.array(rows, dtype=float)
    return sos / sos[:, 3:4]


class _Path:
    def __init__(self, tone, rate):
        self.tone = tone
        self.sos = sections(tone, rate)
        if self.sos is not None:
            self.state = np.zeros((len(self.sos), 2))

    def run(self, x):
        if self.sos is not None:
            x, self.state = sosfilt(self.sos, x, zi=self.state)
        return -x if self.tone.invert else x


_BLEND = np.arange(1, 129) / 128


class ChannelTone:
    def __init__(self, rate):
        self.rate = rate
        self.path = None
        self.previous = None

    def apply(self, x, tone):
        if self.path is None:
            self.path = _Path(tone, self.rate)
        if tone != self.path.tone:
            new = _Path(tone, self.rate)
            old = self.path.run(x)
            if np.array_equal(new.sos, self.path.sos):
                self.path.tone = tone
                out = old * (1 - 2 * _BLEND) if self.inverted != tone.invert else old
            else:
                self.path = new
                self.path.run(self.previous)
                out = old + (self.path.run(x) - old) * _BLEND
        else:
            out = self.path.run(x)
        self.inverted = tone.invert
        self.previous = x.copy()
        return out
