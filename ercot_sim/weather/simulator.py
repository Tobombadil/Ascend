"""Synthetic weather generation for ERCOT weather zones.

Generates realistic temperature, wind, cloud cover, and solar irradiance
profiles by zone and season, including heat waves, cold snaps, and fronts.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import datetime

from ercot_sim.core.types import WeatherConditions, WeatherZone


# Seasonal average temperatures (°F) by weather zone
_ZONE_TEMPS: dict[WeatherZone, dict[str, tuple[float, float]]] = {
    # (avg_high, avg_low)
    WeatherZone.COAST:         {"summer": (94, 77), "winter": (63, 45), "spring": (82, 65), "fall": (84, 67)},
    WeatherZone.EAST:          {"summer": (95, 74), "winter": (57, 37), "spring": (79, 58), "fall": (82, 60)},
    WeatherZone.FAR_WEST:      {"summer": (97, 72), "winter": (58, 32), "spring": (83, 55), "fall": (82, 55)},
    WeatherZone.NORTH:         {"summer": (96, 74), "winter": (55, 33), "spring": (78, 56), "fall": (80, 57)},
    WeatherZone.NORTH_CENTRAL: {"summer": (97, 76), "winter": (57, 35), "spring": (80, 58), "fall": (82, 59)},
    WeatherZone.SOUTH_CENTRAL: {"summer": (97, 75), "winter": (62, 40), "spring": (84, 62), "fall": (86, 63)},
    WeatherZone.SOUTHERN:      {"summer": (97, 77), "winter": (68, 49), "spring": (87, 67), "fall": (89, 69)},
    WeatherZone.WEST:          {"summer": (95, 70), "winter": (58, 33), "spring": (82, 54), "fall": (81, 54)},
}

# Average wind speeds (mph) by zone and season
_ZONE_WIND: dict[WeatherZone, dict[str, float]] = {
    WeatherZone.COAST:         {"summer": 10, "winter": 12, "spring": 14, "fall": 10},
    WeatherZone.EAST:          {"summer": 7, "winter": 9, "spring": 10, "fall": 7},
    WeatherZone.FAR_WEST:      {"summer": 12, "winter": 14, "spring": 18, "fall": 13},
    WeatherZone.NORTH:         {"summer": 11, "winter": 15, "spring": 18, "fall": 12},
    WeatherZone.NORTH_CENTRAL: {"summer": 9, "winter": 12, "spring": 14, "fall": 10},
    WeatherZone.SOUTH_CENTRAL: {"summer": 8, "winter": 10, "spring": 12, "fall": 9},
    WeatherZone.SOUTHERN:      {"summer": 11, "winter": 12, "spring": 15, "fall": 11},
    WeatherZone.WEST:          {"summer": 10, "winter": 13, "spring": 16, "fall": 11},
}


@dataclass
class WeatherEvent:
    """An extreme weather event overlay."""
    name: str
    temp_offset_f: float = 0.0
    wind_multiplier: float = 1.0
    cloud_override: float | None = None
    probability: float = 0.02  # per-day


@dataclass
class WeatherSimulator:
    """Generate weather for all ERCOT zones at each simulation timestep.

    Supports deterministic seeding for reproducibility.
    """

    seed: int = 42
    _rng: random.Random = field(init=False)
    _active_events: dict[WeatherZone, WeatherEvent] = field(default_factory=dict)

    EXTREME_EVENTS: list[WeatherEvent] = field(default_factory=lambda: [
        WeatherEvent("Heat Wave", temp_offset_f=12, wind_multiplier=0.7, probability=0.03),
        WeatherEvent("Cold Front", temp_offset_f=-20, wind_multiplier=1.5, probability=0.02),
        WeatherEvent("Winter Storm", temp_offset_f=-35, wind_multiplier=2.0, cloud_override=90, probability=0.005),
        WeatherEvent("Overcast", temp_offset_f=-3, cloud_override=85, probability=0.08),
        WeatherEvent("Clear Sky", temp_offset_f=3, cloud_override=5, probability=0.10),
    ])

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)

    def _season(self, ts: datetime) -> str:
        m = ts.month
        if m in (6, 7, 8, 9):
            return "summer"
        if m in (12, 1, 2):
            return "winter"
        if m in (3, 4, 5):
            return "spring"
        return "fall"

    def _check_events(self, zone: WeatherZone, ts: datetime) -> WeatherEvent | None:
        """Roll for extreme weather events (once per day per zone)."""
        if ts.hour == 0 and ts.minute == 0:
            self._active_events.pop(zone, None)
            for event in self.EXTREME_EVENTS:
                if self._rng.random() < event.probability:
                    self._active_events[zone] = event
                    break
        return self._active_events.get(zone)

    def get_conditions(
        self, zone: WeatherZone, timestamp: datetime
    ) -> WeatherConditions:
        """Generate weather conditions for a zone at a specific time."""
        season = self._season(timestamp)
        hour = timestamp.hour + timestamp.minute / 60.0

        # Base temperature with diurnal cycle
        temps = _ZONE_TEMPS.get(zone, _ZONE_TEMPS[WeatherZone.NORTH_CENTRAL])
        high, low = temps[season]
        # Peak at 3pm, trough at 5am
        diurnal = math.sin(math.pi * (hour - 5) / 18) if 5 <= hour <= 23 else math.sin(math.pi * (hour + 19) / 18) * 0.5
        temp = low + (high - low) * max(0, diurnal) + self._rng.gauss(0, 2)

        # Base wind with some variability
        avg_wind = _ZONE_WIND.get(zone, _ZONE_WIND[WeatherZone.NORTH_CENTRAL])[season]
        # Wind tends to be higher in afternoon
        wind_diurnal = 1.0 + 0.3 * math.sin(math.pi * (hour - 6) / 12) if 6 <= hour <= 18 else 0.8
        wind = max(0, avg_wind * wind_diurnal + self._rng.gauss(0, 3))

        # Cloud cover
        cloud = max(0, min(100, 30 + self._rng.gauss(0, 20)))

        # Humidity
        humidity = max(20, min(95, 50 + (100 - temp) * 0.3 + self._rng.gauss(0, 10)))

        # Apply extreme events
        event = self._check_events(zone, timestamp)
        if event:
            temp += event.temp_offset_f
            wind *= event.wind_multiplier
            if event.cloud_override is not None:
                cloud = event.cloud_override

        # Solar irradiance (simplified)
        solar = 0.0
        if 6 <= hour <= 20:
            solar_factor = math.sin(math.pi * (hour - 6) / 14)
            cloud_factor = 1.0 - 0.75 * cloud / 100.0
            solar = max(0, 1000 * solar_factor * cloud_factor)

        return WeatherConditions(
            temperature_f=round(temp, 1),
            wind_speed_mph=round(max(0, wind), 1),
            cloud_cover_pct=round(max(0, min(100, cloud)), 1),
            humidity_pct=round(max(0, min(100, humidity)), 1),
            solar_irradiance_w_m2=round(solar, 1),
        )

    def get_all_zones(self, timestamp: datetime) -> dict[WeatherZone, WeatherConditions]:
        """Get weather for all ERCOT weather zones."""
        return {zone: self.get_conditions(zone, timestamp) for zone in WeatherZone}
