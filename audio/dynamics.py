"""Independent gate and compressor settings per strip."""
import ctypes as ct
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class Dynamics:
    gate: bool = False
    gate_db: float = -45
    opening: float = 2
    hold: float = 60
    closing: float = 120
    depth: float = 60
    comp: bool = False
    threshold: float = -18
    ratio: float = 4
    attack: float = 10
    release: float = 120
    makeup: float = 0


# Field order also defines the C ABI parameter array.
LIMITS = (None, (-90, 0), (.1, 50), (0, 500), (1, 1000), (0, 90),
          None, (-60, 0), (1, 20), (.1, 100), (5, 2000), (-12, 24))


class Processor:
    def __init__(self, library, rate):
        self.lib = library
        self.rate = rate
        self.state = (ct.c_double * 8)()
        self.config = None

    def apply(self, x, config):
        if not config.gate and not config.comp and self.config is None:
            return 0., 0.
        if config != self.config:
            values = [getattr(config, k) for k in Dynamics.__dataclass_fields__]
            for v, bounds in zip(values, LIMITS):
                if (bounds is None and type(v) is not bool) or (
                        bounds and not bounds[0] <= v <= bounds[1]):
                    raise ValueError("Invalid dynamics control")
            self.params = (ct.c_double * 12)(*values)
            self.fn = self.lib.sims_dynamics
            self.fn.argtypes = [np.ctypeslib.ndpointer(dtype=np.float32, ndim=1,
                                flags=("C_CONTIGUOUS","ALIGNED","WRITEABLE")),
                                ct.c_uint, ct.c_uint, ct.POINTER(ct.c_double),
                                ct.POINTER(ct.c_double)]
            self.fn.restype = None
            self.config = config
        self.fn(x, len(x), self.rate, self.params, self.state)
        if not config.gate and not config.comp:
            self.config = None
        return self.state[6], self.state[7]
