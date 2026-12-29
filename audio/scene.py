"""Free-field pressure at one moving receiver, before electrical conversion."""
from copy import copy
import numpy as np
from . import delay as b
from .doppler import MovingReceiverPath


class MovingMicrophone:
    def __init__(self, rate, sources_xyz, taps=63, max_distance=100.):
        xyz = np.array(sources_xyz, dtype=np.float64, copy=True)
        if xyz.ndim != 2 or xyz.shape[1] != 3 or not len(xyz):
            raise ValueError("Expected at least one stationary 3D source")
        self._paths = [MovingReceiverPath(rate, taps, p, max_distance) for p in xyz]

    @property
    def clock_samples(self):
        return self._paths[0].clock_samples

    def process(self, emissions_pa, receiver_xyz):
        """Sum signed pressure from each source. Emissions are referenced to 1 m."""
        x = np.asarray(emissions_pa, dtype=np.float64)
        xyz = np.asarray(receiver_xyz, dtype=np.float64)
        if x.ndim != 2 or x.shape[0] != len(self._paths) or xyz.shape != (x.shape[1], 3):
            raise ValueError("Expected sources x samples and samples x 3")
        # Each path replaces its history on success. Stage all clocks and
        # histories so a rejected later source cannot desynchronize the scene.
        pending = [copy(path) for path in self._paths]
        total = np.zeros(x.shape[1])
        with np.errstate(over="raise", invalid="raise"):
            for path, signal in zip(pending, x):
                total += path.process(signal, xyz)
        if not np.all(np.isfinite(total)):
            raise ValueError("Pressure outside numeric range")
        self._paths = pending
        return total

    def process_linear(self, emissions_pa, origin_m, velocity_m_s):
        """Follow a straight line from the position at scene sample zero."""
        x = np.asarray(emissions_pa, dtype=np.float64)
        origin = np.asarray(origin_m, dtype=np.float64)
        velocity = np.asarray(velocity_m_s, dtype=np.float64)
        if x.ndim != 2 or origin.shape != (3,) or velocity.shape != (3,):
            raise ValueError("Expected planar emissions and two XYZ vectors")
        if not np.isfinite(origin).all() or not np.isfinite(velocity).all():
            raise ValueError("Non-finite motion")
        if np.linalg.norm(velocity) >= b.C:
            raise ValueError("Linear motion must be subsonic")
        samples = self.clock_samples + np.arange(x.shape[1], dtype=np.int64)
        seconds = samples / self._paths[0].fs
        return self.process(x, origin + seconds[:, None] * velocity)

    def process_trajectory(self, emissions_pa, trajectory):
        """Sample a trajectory at the scene clock, including within blocks."""
        x = np.asarray(emissions_pa, dtype=np.float64)
        if x.ndim != 2:
            raise ValueError("Expected planar emissions")
        indices = self.clock_samples + np.arange(x.shape[1], dtype=np.int64)
        return self.process(x, trajectory.positions(indices / self._paths[0].fs))
