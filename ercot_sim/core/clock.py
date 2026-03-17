"""Simulation clock that drives the dispatch loop."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Iterator

from ercot_sim.core.types import Interval


@dataclass
class SimulationClock:
    """Advances simulation time in configurable intervals.

    Supports both 5-minute real-time dispatch and hourly day-ahead steps.
    """

    start: datetime
    end: datetime
    interval: Interval = Interval.FIVE_MIN
    _current: datetime = field(init=False)

    def __post_init__(self) -> None:
        self._current = self.start

    @property
    def current(self) -> datetime:
        return self._current

    @property
    def remaining(self) -> timedelta:
        return self.end - self._current

    def tick(self) -> bool:
        """Advance by one interval. Returns False when simulation is complete."""
        next_time = self._current + self.interval.value
        if next_time > self.end:
            return False
        self._current = next_time
        return True

    def iter_intervals(self) -> Iterator[datetime]:
        """Yield each timestamp in the simulation window."""
        t = self.start
        while t <= self.end:
            yield t
            t += self.interval.value

    def hour_of_day(self) -> int:
        return self._current.hour

    def is_peak(self) -> bool:
        """ERCOT peak hours: HE07-HE22 (6 AM - 10 PM)."""
        return 6 <= self._current.hour < 22

    def season(self) -> str:
        month = self._current.month
        if month in (6, 7, 8, 9):
            return "summer"
        elif month in (12, 1, 2):
            return "winter"
        elif month in (3, 4, 5):
            return "spring"
        return "fall"
