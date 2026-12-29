"""Cubic Hermite receiver motion with explicit velocities at keyframes."""
import numpy as np
from .delay import C


class Trajectory:
    def __init__(self, seconds, positions_m, velocities_m_s):
        t, p, v = (np.array(a, dtype=np.float64, copy=True)
                   for a in (seconds, positions_m, velocities_m_s))
        if (t.ndim != 1 or t.size < 2 or t[0] != 0 or
                p.shape != (t.size, 3) or v.shape != p.shape or
                not all(np.isfinite(a).all() for a in (t, p, v)) or
                np.any(np.diff(t) <= 0)):
            raise ValueError("Expected increasing times from zero and finite XYZ keys")
        if np.any(v[-1]):
            raise ValueError("Final velocity must be zero for the stationary tail")
        # The derivative is a quadratic Bezier curve. Bounding all three
        # control vectors bounds speed even between audio samples.
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            dt = np.diff(t)[:, None]
            middle = 3 * np.diff(p, axis=0) / dt - v[:-1] - v[1:]
            if any(np.any(np.linalg.norm(a, axis=1) >= C) for a in (v, middle)):
                raise ValueError("Cannot guarantee subsonic motion")
        self._t, self._p, self._v = t, p, v

    def positions(self, seconds):
        t = np.asarray(seconds, dtype=np.float64)
        if t.ndim != 1 or not np.isfinite(t).all() or np.any(t < 0):
            raise ValueError("Expected nonnegative sample times")
        i = np.minimum(np.searchsorted(self._t, t, side="right"), len(self._t)-1)
        start = self._t[i-1]
        dt = (self._t[i]-start)[:, None]
        u = (np.minimum(t, self._t[-1])-start)[:, None] / dt
        w = u*u*(3-2*u)
        return ((1-w)*self._p[i-1] + w*self._p[i] +
                dt*u*(1-u)*((1-u)*self._v[i-1] - u*self._v[i]))
