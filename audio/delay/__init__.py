from __future__ import annotations
import math
import numpy as np
from dataclasses import dataclass
from scipy import signal
C = 343.0
R0 = 1.0
RMIN = 0.5
PREF = 20e-6
TARGET = 0.005


@dataclass(frozen=True)
class DelayDesign:
    b: np.ndarray
    a: np.ndarray
    base: int
    delta: float

    @property
    def delay(self):
        return self.base + self.delta


def validate_delta(delta):
    if not np.isfinite(delta) or not 0 <= delta < 1:
        raise ValueError("Fractional delay must be finite and in [0,1)")


def lagrange3(delta: float):
    """Four-tap FIR; local desired delay = 1 + delta, not fixed 1.5."""
    d = 1.0 + delta
    h = np.ones(4, dtype=np.float64)
    for n in range(4):
        for k in range(4):
            if n != k:
                h[n] *= (d-k)/(n-k)
    validate_delta(delta)
    return DelayDesign(h, np.array([1.0]), 1, delta)


def thiran_coefficients(order: int, d: float, allow_unstable=False):
    """Closed-form Thiran; explicit integer limits avoid removable 0/0.

    Stable irreducible family requires D > N-1. Integer D <= N is instead
    implemented as a pure delay of REDUCED order, not a marginal/unstable IIR.
    allow_unstable is only for pole audit; never use it in the renderer.
    """
    if d.is_integer() and 0 <= d <= order:
        b = np.zeros(int(d)+1)
        b[-1] = 1.
        return b, np.array([1.])
    if not allow_unstable and d <= order-1:
        raise ValueError("Unstable Thiran interval: D must exceed N-1")
    a = np.ones(order+1)
    for k in range(1, order+1):
        product = 1.
        for n in range(order+1):
            product *= (d-order+n)/(d-order+k+n)
        a[k] = (-1)**k*math.comb(order, k)*product
    return a[::-1].copy(), a


def thiran_design(delta, base):
    validate_delta(delta)
    b, a = thiran_coefficients(5, float(base+delta))
    return DelayDesign(b, a, base, delta)


def thiran5(delta: float):
    """Fifth-order allpass, desired group delay at DC = 5 + delta.

    Stable design interval here: D in [5,6); D=5 is pure integer delay.
    No claim of constant group delay over the whole audio band.
    """
    return thiran_design(delta, 5)


def thiran5_low(delta):
    return thiran_design(delta, 4)


def thiran5_centered(delta):
    # [4.5,5.5), with a branch change at delta=0.5. STATIC tests only.
    return thiran_design(delta, 5 if delta < .5 else 4)


def sinc63(delta: float):
    """63-tap Kaiser-windowed sinc candidate; not an optimal/minimax design.

    Local delay = 31 + delta. Generally NOT exactly linear phase for
    noninteger delta because finite taps are not symmetric about that delay.
    """
    return sinc_design(delta, 63)


def sinc_design(delta, taps):
    validate_delta(delta)
    base = (taps-1)//2
    d = base+delta
    h = np.sinc(np.arange(taps)-d) * np.kaiser(taps, 8.6)
    h /= h.sum()
    return DelayDesign(h, np.array([1.0]), base, delta)


def sinc31(delta):
    return sinc_design(delta, 31)


METHODS = {"Lagrange3": lagrange3, "Thiran5": thiran5,
           "Thiran5_low": thiran5_low, "Thiran5_centered": thiran5_centered,
           "Sinc31_Kaiser8.6": sinc31,
           "Sinc63_Kaiser8.6": sinc63}


def transfer(method: str, delta: float, f, fs: float):
    design = METHODS[method](delta)
    w = 2*np.pi*np.asarray(f)/fs
    _, h = signal.freqz(design.b, design.a, worN=w)
    ideal = np.exp(-1j*w*design.delay)
    return h, ideal
