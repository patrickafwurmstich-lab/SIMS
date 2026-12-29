"""Offline pressure-to-mixer bridge. Use one context per audio stream."""
import ctypes as ct
import weakref
from pathlib import Path
import numpy as np


class PressureMixer:
    def __init__(self, library, rate, volts_per_pa, gain_db, pad=False, *, source_ohms=150.):
        if rate not in (48000, 96000) or not isinstance(gain_db, int) or not 5 <= gain_db <= 60:
            raise ValueError("Invalid sample rate or gain")
        if not isinstance(pad, bool):
            raise TypeError("Expected a boolean PAD")
        scale = np.array(np.broadcast_to(volts_per_pa, (128,)), dtype=np.float64, copy=True)
        loads = np.array(np.broadcast_to(source_ohms, (128,)), dtype=np.float64, copy=True)
        if not np.all(np.isfinite(loads) & (loads >= 0) & (loads <= 600)):
            raise ValueError("Source resistance must be within 0 to 600 ohms")
        lib = ct.CDLL(str(Path(library).resolve()))
        f32 = np.ctypeslib.ndpointer(dtype=np.float32, flags=("C_CONTIGUOUS", "ALIGNED"))
        lib.sims_create.argtypes = [ct.c_uint, ct.c_int, ct.c_int,
                                    np.ctypeslib.ndpointer(dtype=np.float64, shape=(128,))]
        lib.sims_create.restype = ct.c_void_p
        lib.sims_destroy.argtypes = [ct.c_void_p]
        lib.sims_destroy.restype = None
        lib.sims_process.argtypes = [ct.c_void_p, f32, f32]
        lib.sims_process.restype = ct.c_int
        self.rate = int(rate)
        self._lib = lib
        if np.all(loads == 150.):
            self._handle = lib.sims_create(int(rate), gain_db, pad, scale)
        else:
            create = lib.sims_create_loaded
            create.argtypes = lib.sims_create.argtypes + [lib.sims_create.argtypes[-1]]
            create.restype = ct.c_void_p
            self._handle = create(int(rate), gain_db, pad, scale, loads)
        if not self._handle:
            raise ValueError("Cannot initialize mixer. Check sensitivity in V/Pa")
        self._release = weakref.finalize(self, lib.sims_destroy, self._handle)

    def process(self, pressure_pa, commands=()):
        """Commands are (channel, sample offset, gain dB, PAD boolean)."""
        if not self._handle:
            raise RuntimeError("Closed mixer")
        src = np.require(pressure_pa, dtype=np.float32, requirements=["C", "A"])
        if src.shape != (128, 128):
            raise ValueError("Expected 128 channels by 128 samples")
        out = np.empty(128, dtype=np.float32)
        rows = []
        for channel, offset, gain, pad in commands:
            if any(isinstance(v, bool) or not isinstance(v, (int, np.integer))
                   for v in (channel, offset, gain)) or not isinstance(pad, (bool, np.bool_)):
                raise TypeError("Expected integer channel, offset, gain and boolean PAD")
            if not (0 <= channel < 128 and 0 <= offset < 128 and 5 <= gain <= 60):
                raise ValueError("MIC command outside range")
            rows.append((int(channel), int(offset), int(gain), int(pad)))
        if rows:
            rows.sort()
            if any(a[:2] == b[:2] for a, b in zip(rows, rows[1:])):
                raise ValueError("Duplicate channel and offset")
            data = np.array(rows, dtype=np.intc)
            fn = self._lib.sims_events
            fn.argtypes = self._lib.sims_process.argtypes + [
                np.ctypeslib.ndpointer(dtype=np.intc, flags="C_CONTIGUOUS"), ct.c_uint]
            fn.restype = ct.c_int
            ok = fn(self._handle, src, out, data, len(rows))
        else:
            ok = self._lib.sims_process(self._handle, src, out)
        if not ok:
            raise ValueError("Invalid pressure block")
        return out

    def __enter__(self):
        return self

    def close(self):
        self._release()
        self._handle = None

    def __exit__(self, *exc):
        self.close()

    def meters(self):
        """Snapshot of the last accepted block, in physical channel order."""
        if not self._handle:
            raise RuntimeError("Closed mixer")
        data = np.empty((128, 7), dtype=np.float64)
        read = self._lib.sims_meters
        read.argtypes = [ct.c_void_p, np.ctypeslib.ndpointer(dtype=np.float64,
                         shape=(128, 7), flags="C_CONTIGUOUS"), ct.c_uint]
        read.restype = ct.c_ulonglong
        end = read(self._handle, data, data.size)
        if not end:
            raise RuntimeError("No accepted block")
        with np.errstate(divide="ignore"):
            peak = 20 * np.log10(data[:, 3])
        return dict(end_sample=end, input_peak_v=data[:, 0],
                    input_margin_db=data[:, 1], preamp_margin_db=data[:, 2],
                    adc_peak_dbfs=peak, clip=data[:, 4] > 0,
                    over_samples=data[:, 4].astype(int),
                    full_samples=data[:, 5].astype(int),
                    invalid_samples=data[:, 6].astype(int))
