from __future__ import annotations
import math
import numpy as np
from .. import delay as b
class MovingReceiverPath:
    """Persistent sampled source history, sample-by-sample geometric readout.

    Source positions are constant. Receiver coordinates are supplied at EVERY
    audio sample time, including within each block. Samples prior to source
    clock zero are zero. Sinc is computed per sample for reference accuracy,
    not realtime efficiency. No smoothing or crossfade changes physical delay.
    """
    def __init__(self, fs, taps=63, source_position=(0.,0.,0.), max_distance=100.):
        if fs not in (48000,96000) or taps not in (31,63):
            raise ValueError("Reference configuration: fs=48/96 kHz, taps=31/63")
        if not np.isfinite(max_distance) or max_distance < b.RMIN:
            raise ValueError("Invalid maximum distance")
        self.fs,self.taps,self.base=fs,taps,(taps-1)//2
        self.source=np.asarray(source_position,dtype=float)
        if self.source.shape != (3,) or not np.all(np.isfinite(self.source)):
            raise ValueError("Expected finite stationary source position")
        self.max_distance=max_distance
        self.history_size=math.ceil(max_distance*fs/b.C)+taps+2
        self.history=np.zeros(self.history_size)
        self.window=np.kaiser(taps,8.6)
        self.clock_samples=0

    def process(self, source_samples, receiver_positions):
        x=np.asarray(source_samples,dtype=np.float64)
        positions=np.asarray(receiver_positions,dtype=np.float64)
        if (x.ndim != 1 or positions.shape != (len(x),3)
                or not np.all(np.isfinite(x)) or not np.all(np.isfinite(positions))):
            raise ValueError("Expected finite mono samples and one 3D position per sample")
        if not len(x):
            return x.copy()
        distance=np.linalg.norm(positions-self.source,axis=1)
        if np.any(distance < b.RMIN) or np.any(distance > self.max_distance):
            raise ValueError("Receiver outside declared spatial domain")
        total=distance*self.fs/b.C
        whole=np.floor(total).astype(np.int64)
        delta=total-whole
        if np.any(whole-self.base < 0):
            raise ValueError("Insufficient physical propagation budget")
        k=np.arange(self.taps)
        coefficients=np.sinc(k[None,:]-(self.base+delta[:,None]))*self.window
        coefficients/=coefficients.sum(axis=1,keepdims=True)
        context=np.concatenate((self.history,x))
        latest=self.history_size+np.arange(len(x))
        indices=latest[:,None]-(whole-self.base)[:,None]-k[None,:]
        # The current block is present in context; assert no future sample is read.
        if np.any(indices < 0) or np.any(indices > latest[:,None]):
            raise AssertionError("Invalid/noncausal source-history access")
        y=np.sum(coefficients*context[indices],axis=1)*b.R0/distance
        self.history=context[-self.history_size:].copy()
        self.clock_samples+=len(x)
        return y


def emission_time(t,positions,source=(0.,0.,0.)):
    r=np.linalg.norm(positions-np.asarray(source),axis=1)
    # Explicit for a stationary source. No root solve or moving-source Jacobian.
    return np.asarray(t)-r/b.C,r


class HybridMovingReceiverPath:
    """Hybrid precision path following the agreed protocol.

    Coordinates, distances, clock, indices, time, delay and delta: float64.
    Coefficient design: float64 then convert.
    History, applied coefficients, FIR products/accumulation, gain, output: float32
    when dtype=float32. Explicit casts; no silent promotion in the inner loop.
    """
    def __init__(self, fs, taps=63, source_position=(0., 0., 0.),
                 max_distance=100., dtype=np.float64):
        if fs not in (48000, 96000) or taps not in (31, 63):
            raise ValueError("Reference configuration: fs=48/96 kHz, taps=31/63")
        self.dtype = np.dtype(dtype)
        if self.dtype not in (np.dtype("float32"), np.dtype("float64")):
            raise ValueError("Only float32 and float64 supported")
        if not np.isfinite(max_distance) or max_distance < b.RMIN:
            raise ValueError("Invalid maximum distance")
        self.fs = fs
        self.taps = taps
        self.base = (taps - 1) // 2
        self.source = np.asarray(source_position, dtype=np.float64)
        if self.source.shape != (3,) or not np.all(np.isfinite(self.source)):
            raise ValueError("Expected finite stationary source position")
        self.max_distance = float(max_distance)
        self.history_size = math.ceil(max_distance * fs / b.C) + taps + 2
        # History is always the selected dtype
        self.history = np.zeros(self.history_size, dtype=self.dtype)
        self.window = np.kaiser(taps, 8.6).astype(np.float64)  # design in f64
        self.clock_samples = 0

    def process(self, source_samples, receiver_positions):
        # Geometry path stays float64
        positions = np.asarray(receiver_positions, dtype=np.float64)
        x_in = np.asarray(source_samples)
        if (x_in.ndim != 1 or positions.shape != (len(x_in), 3)
                or not np.all(np.isfinite(x_in)) or not np.all(np.isfinite(positions))):
            raise ValueError("Expected finite mono samples and one 3D position per sample")
        if not len(x_in):
            return np.asarray([], dtype=self.dtype)

        # Explicit conversion of audio to working dtype (no silent promotion later)
        x = np.asarray(x_in, dtype=self.dtype)

        distance = np.linalg.norm(positions - self.source, axis=1)  # float64
        if np.any(distance < b.RMIN) or np.any(distance > self.max_distance):
            raise ValueError("Receiver outside declared spatial domain")
        total = distance * self.fs / b.C          # float64
        whole = np.floor(total).astype(np.int64)  # integer indices
        delta = total - whole                     # float64 fraction

        if np.any(whole - self.base < 0):
            raise ValueError("Insufficient physical propagation budget")

        # Coefficient design in float64, then convert
        k = np.arange(self.taps, dtype=np.float64)
        coeffs64 = np.sinc(k[None, :] - (self.base + delta[:, None])) * self.window
        coeffs64 /= coeffs64.sum(axis=1, keepdims=True)
        coeffs = coeffs64.astype(self.dtype)  # explicit conversion

        # History + new samples in working dtype
        context = np.concatenate((self.history, x))
        latest = self.history_size + np.arange(len(x))
        indices = latest[:, None] - (whole - self.base)[:, None] - np.arange(self.taps)[None, :]

        if np.any(indices < 0) or np.any(indices > latest[:, None]):
            raise AssertionError("Invalid/noncausal source-history access")

        # FIR in working dtype: products and accumulation stay in self.dtype
        # Avoid promotion by using dtype-matched arrays
        gathered = context[indices]  # already self.dtype
        y = np.sum(coeffs * gathered, axis=1)  # stays in self.dtype if both are

        # Gain: compute in float64 then convert, or keep consistent
        gain = (b.R0 / distance).astype(self.dtype)
        y = y * gain

        self.history = context[-self.history_size:].copy()
        self.clock_samples += len(x)
        return y
