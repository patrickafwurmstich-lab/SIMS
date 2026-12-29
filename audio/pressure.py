"""Offline pressure-to-mixer bridge. Use one context per audio stream."""
import ctypes as ct
import weakref
from pathlib import Path
import numpy as np


class MicCommands:
    """Validated copy of a repeatable one-block MIC command sequence."""
    __slots__ = ("_data",)

    def __init__(self, commands):
        rows = []
        for channel, offset, gain, pad in commands:
            if type(channel) is type(offset) is type(gain) is int and type(pad) is bool:
                if not (0 <= channel < 128 and 0 <= offset < 128 and 5 <= gain <= 60):
                    raise ValueError("MIC command outside range")
                rows.append((channel, offset, gain, pad))
                continue
            if any(isinstance(v, bool) or not isinstance(v, (int, np.integer))
                   for v in (channel, offset, gain)) or not isinstance(pad, (bool, np.bool_)):
                raise TypeError("Expected integer channel, offset, gain and boolean PAD")
            if not (0 <= channel < 128 and 0 <= offset < 128 and 5 <= gain <= 60):
                raise ValueError("MIC command outside range")
            rows.append((int(channel), int(offset), int(gain), int(pad)))
        if rows:
            rows.sort()
            if any(a[0] == b[0] and a[1] == b[1] for a, b in zip(rows, rows[1:])):
                raise ValueError("Duplicate channel and offset")
        raw = np.asarray(rows, dtype=np.intc).tobytes()
        self._data = np.frombuffer(raw, dtype=np.intc).reshape(-1, 4)


class PressureMixer:
    def __init__(self, library, rate, volts_per_pa, gain_db, pad=False, *, source_ohms=150., channels=128):
        if type(channels) is not int or not 1 <= channels <= 128:
            raise ValueError("Expected 1 to 128 MIC channels")
        self._channels = channels
        if rate not in (48000, 96000) or not isinstance(gain_db, int) or not 5 <= gain_db <= 60:
            raise ValueError("Invalid sample rate or gain")
        if not isinstance(pad, bool):
            raise TypeError("Expected a boolean PAD")
        scale = np.array(np.broadcast_to(volts_per_pa, (channels,)), dtype=np.float64, copy=True)
        loads = np.array(np.broadcast_to(source_ohms, (channels,)), dtype=np.float64, copy=True)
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
        self._reader = self._history = None
        self.rate = int(rate)
        self._lib = lib
        if channels != 128:
            create = lib.sims_create_channels
            vector = np.ctypeslib.ndpointer(dtype=np.float64, shape=(channels,))
            create.argtypes = [ct.c_uint, ct.c_uint, ct.c_int, ct.c_int, vector, vector]
            create.restype = ct.c_void_p
            self._handle = create(channels, self.rate, gain_db, pad, scale, loads)
        elif np.all(loads == 150.):
            self._handle = lib.sims_create(int(rate), gain_db, pad, scale)
        else:
            create = lib.sims_create_loaded
            create.argtypes = lib.sims_create.argtypes + [lib.sims_create.argtypes[-1]]
            create.restype = ct.c_void_p
            self._handle = create(int(rate), gain_db, pad, scale, loads)
        if not self._handle:
            raise ValueError("Cannot initialize mixer. Check sensitivity in V/Pa")
        self._release = weakref.finalize(self, lib.sims_destroy, self._handle)

    @property
    def channels(self):
        return self._channels

    def process(self, pressure_pa, commands=()):
        """Commands are (channel, sample offset, gain dB, PAD boolean)."""
        if not self._handle:
            raise RuntimeError("Closed mixer")
        src = np.require(pressure_pa, dtype=np.float32, requirements=["C", "A"])
        if src.shape != (self.channels, 128):
            raise ValueError(f"Expected {self.channels} channels by 128 samples")
        out = np.empty(128, dtype=np.float32)
        if type(commands) is MicCommands:
            data = commands._data
        elif type(commands) in (tuple, list) and not commands:
            data = None
        else:
            data = MicCommands(commands)._data
        if data is not None and len(data):
            if data.shape != (len(data), 4):
                raise ValueError("Invalid command matrix")
            fn = self._lib.sims_events
            fn.argtypes = self._lib.sims_process.argtypes + [
                np.ctypeslib.ndpointer(dtype=np.intc, ndim=2, flags=("C_CONTIGUOUS", "ALIGNED")), ct.c_uint]
            fn.restype = ct.c_int
            ok = fn(self._handle, src, out, data, len(data))
        else:
            ok = self._lib.sims_process(self._handle, src, out)
        if not ok:
            raise ValueError("Invalid pressure block")
        if self._history is not None and self._accumulate is not None:
            self._accumulate(self._handle, self._pairs, self.channels * 2)
        elif self._history is not None:
            _, rows = self._read_levels()
            np.maximum(self._history[:, 0], rows[:, 3], out=self._history[:, 0])
            self._history[:, 1] += rows[:, 4]
        return out

    def __enter__(self):
        return self

    def close(self):
        self._release()
        self._handle = None

    def __exit__(self, *exc):
        self.close()

    def _bind_reader(self):
        if not self._handle:
            raise RuntimeError("Closed mixer")
        if self._reader is None:
            read = self._lib.sims_meters
            read.argtypes = [ct.c_void_p, np.ctypeslib.ndpointer(dtype=np.float64,
                             shape=(self.channels, 7), flags="C_CONTIGUOUS"), ct.c_uint]
            read.restype = ct.c_ulonglong
            self._reader = read

    def _read_levels(self):
        self._bind_reader()
        data = np.empty((self.channels, 7), dtype=np.float64)
        end = self._reader(self._handle, data, data.size)
        if not end:
            raise RuntimeError("No accepted block")
        return end, data

    def track_peaks(self, enabled=True):
        """Start a fresh measurement interval or disable tracking."""
        if not isinstance(enabled, bool):
            raise TypeError("Expected boolean")
        self._bind_reader()
        self._history = np.zeros((self.channels, 2)) if enabled else None

        self._pairs = None
        self._accumulate = getattr(self._lib, "sims_accumulate", None)
        if enabled and self._accumulate is not None:
            pair_ptr = ct.POINTER(ct.c_double)
            self._accumulate.argtypes = [ct.c_void_p, pair_ptr, ct.c_uint]
            self._accumulate.restype = None
            self._pairs = self._history.ctypes.data_as(pair_ptr)

    def clear_peaks(self, channel=None):
        if not self._handle or self._history is None:
            raise RuntimeError("Tracking inactive")
        if channel is None:
            self._history.fill(0)
        elif (isinstance(channel, (int, np.integer)) and
              not isinstance(channel, bool) and 0 <= channel < self.channels):
            self._history[int(channel)] = 0
        else:
            raise ValueError("Invalid MIC channel")

    def peak_history(self):
        if not self._handle or self._history is None:
            raise RuntimeError("Tracking inactive")
        with np.errstate(divide="ignore"):
            peak = 20 * np.log10(self._history[:, 0])
        total = self._history[:, 1].astype(np.int64)
        return dict(max_dbfs=peak, clip_latched=total > 0, over_samples=total)

    def meters(self):
        """Snapshot of the last accepted block, in physical channel order."""
        end, data = self._read_levels()
        with np.errstate(divide="ignore"):
            peak = 20 * np.log10(data[:, 3])
        return dict(end_sample=end, input_peak_v=data[:, 0],
                    input_margin_db=data[:, 1], preamp_margin_db=data[:, 2],
                    adc_peak_dbfs=peak, clip=data[:, 4] > 0,
                    over_samples=data[:, 4].astype(int),
                    full_samples=data[:, 5].astype(int),
                    invalid_samples=data[:, 6].astype(int))

    def planes(self):
        """Copy the most recent accepted block, post ADC and pre fader."""
        if not self._handle:
            raise RuntimeError("Closed mixer")
        get = self._lib.sims_planes
        get.argtypes = [ct.c_void_p, self._lib.sims_process.argtypes[1], ct.c_uint]
        get.restype = ct.c_int
        data = np.empty((self.channels, 128), dtype=np.float32)
        if not get(self._handle, data, data.size):
            raise RuntimeError("No accepted block")
        return data
