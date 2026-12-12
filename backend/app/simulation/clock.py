"""Shared simulation clock. Time acceleration advances the physics, not just the visuals."""
from __future__ import annotations

from dataclasses import dataclass

ALLOWED_SCALES = (1, 10, 60, 600, 3600)


@dataclass
class SimClock:
    sim_time: float = 0.0  # seconds since the scenario epoch
    time_scale: int = 1
    running: bool = False
    duration: float | None = None

    def target_after(self, wall_dt: float) -> float:
        """Simulation time reached after wall_dt seconds of real time (clamped to the scenario end)."""
        if not self.running:
            return self.sim_time
        t = self.sim_time + wall_dt * self.time_scale
        return min(t, self.duration) if self.duration is not None else t

    def to_dict(self) -> dict:
        return {"sim_time": self.sim_time, "time_scale": self.time_scale, "running": self.running,
                "duration": self.duration}
