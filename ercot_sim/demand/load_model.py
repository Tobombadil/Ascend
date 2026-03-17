"""ERCOT system and zonal demand modeling.

Models load as a function of:
- Time of day / day of week
- Season
- Weather (temperature-driven, with cooling and heating degree effects)
- Economic growth / baseline trend
- Large flexible loads (data centers, industrial)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime

from ercot_sim.core.types import MW, LoadZone, WeatherConditions, WeatherZone

# Approximate peak load by zone (MW) - summer peak basis
_ZONE_PEAK_MW: dict[LoadZone, float] = {
    LoadZone.LZ_HOUSTON: 22000,
    LoadZone.LZ_NORTH: 20000,
    LoadZone.LZ_SOUTH: 6000,
    LoadZone.LZ_WEST: 5000,
    LoadZone.LZ_AEN: 2000,
    LoadZone.LZ_CPS: 5500,
    LoadZone.LZ_RAYBN: 3500,
    LoadZone.LZ_LCRA: 4000,
}

# Zone to weather zone mapping
_ZONE_TO_WEATHER: dict[LoadZone, WeatherZone] = {
    LoadZone.LZ_HOUSTON: WeatherZone.COAST,
    LoadZone.LZ_NORTH: WeatherZone.NORTH_CENTRAL,
    LoadZone.LZ_SOUTH: WeatherZone.SOUTHERN,
    LoadZone.LZ_WEST: WeatherZone.FAR_WEST,
    LoadZone.LZ_AEN: WeatherZone.NORTH,
    LoadZone.LZ_CPS: WeatherZone.SOUTH_CENTRAL,
    LoadZone.LZ_RAYBN: WeatherZone.EAST,
    LoadZone.LZ_LCRA: WeatherZone.SOUTH_CENTRAL,
}

# Hourly load shape (fraction of peak) - typical summer weekday
_HOURLY_SHAPE: list[float] = [
    0.62, 0.58, 0.56, 0.55, 0.56, 0.60,  # 00-05
    0.66, 0.74, 0.82, 0.88, 0.92, 0.95,  # 06-11
    0.97, 0.99, 1.00, 1.00, 0.98, 0.95,  # 12-17
    0.90, 0.85, 0.80, 0.75, 0.70, 0.65,  # 18-23
]


@dataclass
class LoadForecast:
    """Load forecast for a specific zone and time."""
    zone: LoadZone
    timestamp: datetime
    base_load_mw: MW
    weather_adjustment_mw: MW
    total_load_mw: MW


@dataclass
class LoadModel:
    """Models ERCOT system demand across all load zones.

    Temperature sensitivity: In Texas, load is heavily driven by cooling
    demand (AC). Above 70°F the load increases ~500-800 MW per degree F
    system-wide. Below 40°F, heating load adds ~300-500 MW per degree.
    """

    system_peak_mw: float = 85000  # ERCOT all-time record ~85 GW
    base_load_mw: float = 35000    # overnight minimum in mild weather
    zone_peaks: dict[LoadZone, float] = field(default_factory=lambda: dict(_ZONE_PEAK_MW))

    # Temperature sensitivity parameters
    cooling_threshold_f: float = 70.0
    heating_threshold_f: float = 40.0
    cooling_sensitivity_mw_per_f: float = 650.0  # system-wide per degree
    heating_sensitivity_mw_per_f: float = 400.0

    # Large flexible load (data centers, crypto, etc.)
    large_flex_load_mw: float = 3000.0
    flex_load_nodes: dict[str, float] = field(default_factory=lambda: {
        "HOU_1": 800, "NTX_5": 1000, "WTX_4": 500, "AUS_1": 400, "CPS_1": 300,
    })

    def system_load(
        self,
        timestamp: datetime,
        weather_by_zone: dict[WeatherZone, WeatherConditions],
    ) -> float:
        """Calculate total ERCOT system load in MW."""
        total = 0.0
        for zone in LoadZone:
            forecast = self.zone_load(zone, timestamp, weather_by_zone)
            total += float(forecast.total_load_mw)
        return total

    def zone_load(
        self,
        zone: LoadZone,
        timestamp: datetime,
        weather_by_zone: dict[WeatherZone, WeatherConditions],
    ) -> LoadForecast:
        """Calculate load for a specific zone."""
        hour = timestamp.hour
        peak = self.zone_peaks.get(zone, 5000)
        wz = _ZONE_TO_WEATHER.get(zone, WeatherZone.NORTH_CENTRAL)
        weather = weather_by_zone.get(wz)

        # Base load shape
        shape = _HOURLY_SHAPE[hour]

        # Weekend reduction
        if timestamp.weekday() >= 5:
            shape *= 0.90

        # Seasonal base adjustment
        season = self._season(timestamp)
        season_factor = {"summer": 1.0, "winter": 0.75, "spring": 0.70, "fall": 0.72}
        shape *= season_factor.get(season, 0.75)

        base_mw = peak * shape

        # Weather adjustment
        weather_adj = 0.0
        if weather:
            temp = weather.temperature_f
            zone_fraction = peak / self.system_peak_mw

            if temp > self.cooling_threshold_f:
                excess = temp - self.cooling_threshold_f
                weather_adj = excess * self.cooling_sensitivity_mw_per_f * zone_fraction
            elif temp < self.heating_threshold_f:
                deficit = self.heating_threshold_f - temp
                weather_adj = deficit * self.heating_sensitivity_mw_per_f * zone_fraction

        total = base_mw + weather_adj

        return LoadForecast(
            zone=zone,
            timestamp=timestamp,
            base_load_mw=MW(base_mw),
            weather_adjustment_mw=MW(weather_adj),
            total_load_mw=MW(max(0, total)),
        )

    def distribute_to_nodes(
        self,
        zone: LoadZone,
        total_mw: float,
        node_ids: list[str],
    ) -> dict[str, float]:
        """Distribute zonal load across nodes (simple proportional)."""
        if not node_ids:
            return {}
        per_node = total_mw / len(node_ids)
        result = {}
        for nid in node_ids:
            # Flex loads add on top
            flex = self.flex_load_nodes.get(nid, 0)
            result[nid] = per_node + flex
        return result

    @staticmethod
    def _season(ts: datetime) -> str:
        m = ts.month
        if m in (6, 7, 8, 9):
            return "summer"
        if m in (12, 1, 2):
            return "winter"
        if m in (3, 4, 5):
            return "spring"
        return "fall"
