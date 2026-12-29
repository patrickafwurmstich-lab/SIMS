"""Offline pressure-to-mixer bridge. Use one context per audio stream."""
import ctypes as ct
import weakref
from pathlib import Path
import numpy as np


class PressureMixer:
    def __init__(self, library, rate, volts_per_pa, gain_db, pad=False):
        if rate not in (48000, 96000) or not isinstance(gain_db, int) or not 5 <= gain_db <= 60:
            raise ValueError("Invalid sample rate or gain")
        if not isinstance(pad, bool):
            raise TypeError("Expected a boolean PAD")
        scale = np.array(np.broadcast_to(volts_per_pa, (128,)), dtype=np.float64, copy=True)
        lib = ct.CDLL(str(Path(library).resolve()))
        f32 = np.ctypeslib.ndpointer(dtype=np.float32, flags=("C_CONTIGUOUS", "ALIGNED"))
        lib.sims_create.argtypes = [ct.c_uint, ct.c_int, ct.c_int,
                                    np.ctypeslib.ndpointer(dtype=np.float64, shape=(128,))]
        lib.sims_create.restype = ct.c_void_p
        lib.sims_destroy.argtypes = [ct.c_void_p]
        lib.sims_destroy.restype = None
        lib.sims_process.argtypes = [ct.c_void_p, f32, f32]
        lib.sims_process.restype = ct.c_int
        self._lib = lib
        self._handle = lib.sims_create(int(rate), gain_db, pad, scale)
        if not self._handle:
            raise ValueError("Cannot initialize mixer. Check sensitivity in V/Pa")
        self._release = weakref.finalize(self, lib.sims_destroy, self._handle)

    def process(self, pressure_pa):
        if not self._handle:
            raise RuntimeError("Closed mixer")
        src = np.require(pressure_pa, dtype=np.float32, requirements=["C", "A"])
        if src.shape != (128, 128):
            raise ValueError("Expected 128 channels by 128 samples")
        out = np.empty(128, dtype=np.float32)
        if not self._lib.sims_process(self._handle, src, out):
            raise ValueError("Invalid pressure block")
        return out

    def __enter__(self):
        return self

    def close(self):
        self._release()
        self._handle = None

    def __exit__(self, *exc):
        self.close()
