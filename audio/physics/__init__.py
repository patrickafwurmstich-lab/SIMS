from __future__ import annotations
import math
import numpy as np
from scipy import signal
import scipy
from .. import delay as b
from ..delay import C,R0,RMIN,PREF,METHODS
def freefield_transfer(f, distance, c=C, r0=R0):
    r = np.asarray(distance, dtype=float)
    if not np.isfinite(c) or c <= 0 or not np.isfinite(r0) or r0 <= 0:
        raise ValueError("Invalid medium/reference")
    if not np.all(np.isfinite(r)) or np.any(r < RMIN):
        raise ValueError("Receiver outside benchmark domain: r < 0.5 m")
    return (r0/r)*np.exp(-2j*np.pi*np.asarray(f)*r/c)


def render_path(samples, fs: float, distance: float, method: str,
                calibration_pa=1.0, c=C):
    """Zero-state offline rendering, retaining the input duration.

    Input samples are dimensionless emission-time samples, no reference
    propagation delay included. Output is Pa. FIR/IIR local delay is taken
    FROM physical delay budget, not added to it. IIR tail beyond input length
    is truncated; caller pads input if needed. Static geometry only.
    """
    if (not np.isfinite(distance) or distance < RMIN or not np.isfinite(fs)
            or fs <= 0 or not np.isfinite(c) or c <= 0
            or not np.isfinite(calibration_pa)):
        raise ValueError("Receiver outside benchmark domain")
    total = distance*fs/c
    whole = math.floor(total)
    delta = total-whole
    design = METHODS[method](delta)
    integer_delay = whole-design.base  # Explicit metadata, no recovered/rounded base.
    if integer_delay < 0:
        raise ValueError("Physical delay budget too short for this filter")
    x = np.asarray(samples, dtype=float)
    if x.ndim != 1 or not np.all(np.isfinite(x)):
        raise ValueError("Expected finite mono input")
    filtered = signal.lfilter(design.b, design.a, x)
    result = np.zeros_like(filtered)
    if integer_delay < len(result):
        if integer_delay == 0:
            result[:] = filtered
        else:
            result[integer_delay:] = filtered[:-integer_delay]
    return calibration_pa*R0/distance*result


def level_db_spl(samples):
    """Unweighted finite-record RMS in Pa; exact zero returns -inf.

    Scale before squaring to reduce underflow/overflow; no signal floor.
    Reject NaN/inf. No A/C weighting, no IEC time-weighting claim.
    """
    x = np.asarray(samples, dtype=float)
    if x.size == 0 or not np.all(np.isfinite(x)):
        raise ValueError("Finite nonempty record required")
    peak = float(np.max(np.abs(x)))
    if peak == 0:
        return -math.inf
    return (20*(math.log10(peak)-math.log10(PREF))
            + 10*math.log10(float(np.mean((x/peak)**2))))


SELECTED = ("Thiran5_low", "Sinc31_Kaiser8.6", "Sinc63_Kaiser8.6")


class StaticPath:
    """Block processor with retained filter and integer-delay state.

    Geometry/coefficient values are fixed for object lifetime. Prototype uses
    allocations and SciPy; not an allocation-free audio callback implementation.
    Coefficients are designed in float64, then quantized to selected dtype.
    No fallback silently changes method, distance or propagation time.
    """
    def __init__(self, fs, distance, method, dtype=np.float64, calibration_pa=1.):
        self.dtype = np.dtype(dtype)
        if self.dtype not in (np.dtype("float32"), np.dtype("float64")):
            raise ValueError("Only float32 and float64 supported")
        if (not np.isfinite(fs) or fs <= 0 or not np.isfinite(distance)
                or distance < b.RMIN or not np.isfinite(calibration_pa)):
            raise ValueError("Invalid sample rate, distance or calibration")
        total = distance*fs/b.C
        whole = math.floor(total)
        delta = total-whole
        design = b.METHODS[method](delta)
        integer_delay = whole-design.base
        if integer_delay < 0:
            raise ValueError("Insufficient physical delay budget; no implicit fallback")
        self.b = design.b.astype(self.dtype)
        self.a = design.a.astype(self.dtype)
        self.zi = np.zeros(max(len(self.a),len(self.b))-1,dtype=self.dtype)
        self.fifo = np.zeros(integer_delay,dtype=self.dtype)
        self.gain = self.dtype.type(calibration_pa*b.R0/distance)

    def process(self, block):
        x = np.asarray(block,dtype=self.dtype)
        if x.ndim != 1 or not np.all(np.isfinite(x)):
            raise ValueError("Expected finite mono block")
        if x.size == 0:
            return x.copy()
        y, self.zi = signal.lfilter(self.b,self.a,x,zi=self.zi)
        delay = self.fifo.size
        if delay == 0:
            return y*self.gain
        joined = np.concatenate((self.fifo,y))
        result = joined[:x.size]*self.gain
        self.fifo = joined[x.size:].copy()
        return result
