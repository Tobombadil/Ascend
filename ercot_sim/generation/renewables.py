"""Renewable generation models (wind and solar output profiles)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

from ercot_sim.core.types import MW, WeatherConditions, WeatherZone


@dataclass
class WindModel:
    """Model wind farm output based on weather conditions.

    Uses a simplified power curve: cut-in at 3 m/s, rated at 12 m/s,
    cut-out at 25 m/s.  Capacity factor varies by weather zone and season
    to reflect ERCOT's actual wind patterns.
    """

    cut_in_mph: float = 6.7     # ~3 m/s
    rated_mph: float = 26.8     # ~12 m/s
    cut_out_mph: float = 55.9   # ~25 m/s

    # Seasonal capacity factor adjustments by zone (base CF)
    ZONE_SEASONAL_CF: dict[str, dict[str, float]] = None

    def __post_init__(self) -> None:
        if self.ZONE_SEASONAL_CF is None:
            self.ZONE_SEASONAL_CF = {
                "PANHANDLE": {"spring": 0.50, "summer": 0.30, "fall": 0.40, "winter": 0.45},
                "WEST": {"spring": 0.40, "summer": 0.25, "fall": 0.35, "winter": 0.40},
                "COAST": {"spring": 0.45, "summer": 0.35, "fall": 0.40, "winter": 0.42},
                "SOUTH": {"spring": 0.42, "summer": 0.38, "fall": 0.38, "winter": 0.40},
                "DEFAULT": {"spring": 0.38, "summer": 0.25, "fall": 0.32, "winter": 0.38},
            }

    def capacity_factor(
        self,
        weather: WeatherConditions,
        zone: WeatherZone,
        timestamp: datetime,
    ) -> float:
        """Calculate wind capacity factor (0-1) given weather."""
        ws = weather.wind_speed_mph
        if ws < self.cut_in_mph or ws >= self.cut_out_mph:
            return 0.0
        if ws >= self.rated_mph:
            return 1.0

        # Cubic interpolation between cut-in and rated
        raw = ((ws - self.cut_in_mph) / (self.rated_mph - self.cut_in_mph)) ** 3

        # Apply zone/seasonal bias
        zone_key = self._zone_key(zone)
        season = self._season(timestamp)
        bias = self.ZONE_SEASONAL_CF.get(zone_key, self.ZONE_SEASONAL_CF["DEFAULT"])
        seasonal_factor = bias.get(season, 0.30)

        # Blend raw power curve with seasonal average
        return min(1.0, raw * 0.6 + seasonal_factor * 0.4)

    def output_mw(
        self,
        nameplate_mw: MW,
        weather: WeatherConditions,
        zone: WeatherZone,
        timestamp: datetime,
    ) -> MW:
        cf = self.capacity_factor(weather, zone, timestamp)
        return MW(float(nameplate_mw) * cf)

    @staticmethod
    def _zone_key(zone: WeatherZone) -> str:
        if zone == WeatherZone.FAR_WEST:
            return "WEST"
        if zone == WeatherZone.COAST:
            return "COAST"
        if zone in (WeatherZone.SOUTHERN,):
            return "SOUTH"
        if zone == WeatherZone.NORTH:
            return "PANHANDLE"  # simplified
        return "DEFAULT"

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


@dataclass
class SolarModel:
    """Model solar PV output based on irradiance, cloud cover, and time of day.

    Uses a simplified clear-sky model with cloud-cover attenuation.
    """

    panel_efficiency: float = 0.20  # modern utility-scale
    inverter_efficiency: float = 0.97
    degradation_factor: float = 0.995  # near-new

    def clear_sky_irradiance(self, timestamp: datetime, latitude: float) -> float:
        """Simple clear-sky GHI model (W/m²) using solar geometry."""
        day_of_year = timestamp.timetuple().tm_yday
        hour = timestamp.hour + timestamp.minute / 60.0

        # Solar declination (Spencer's formula simplified)
        B = 2 * math.pi * (day_of_year - 1) / 365.0
        declination = math.radians(
            23.45 * math.sin(math.radians(360 / 365 * (day_of_year - 81)))
        )

        # Hour angle (solar noon = 0)
        solar_noon_offset = 12.0  # simplified, no longitude correction
        hour_angle = math.radians(15.0 * (hour - solar_noon_offset))

        # Solar elevation
        lat_rad = math.radians(latitude)
        sin_elev = (
            math.sin(lat_rad) * math.sin(declination)
            + math.cos(lat_rad) * math.cos(declination) * math.cos(hour_angle)
        )

        if sin_elev <= 0:
            return 0.0

        # Air mass
        elevation_deg = math.degrees(math.asin(sin_elev))
        if elevation_deg < 1:
            return 0.0
        air_mass = 1.0 / sin_elev

        # Clear sky GHI (simplified Ineichen-Perez)
        ghi = 1361.0 * sin_elev * (0.7 ** (air_mass ** 0.678))
        return max(0.0, ghi)

    def capacity_factor(
        self,
        weather: WeatherConditions,
        timestamp: datetime,
        latitude: float = 31.0,
    ) -> float:
        """Calculate solar capacity factor (0-1)."""
        clear_sky = self.clear_sky_irradiance(timestamp, latitude)
        if clear_sky <= 0:
            return 0.0

        # Cloud cover attenuation
        cloud_factor = 1.0 - 0.75 * (weather.cloud_cover_pct / 100.0)

        # Temperature derating (panels lose ~0.4%/°C above 25°C)
        temp_c = (weather.temperature_f - 32) * 5 / 9
        temp_derate = max(0.7, 1.0 - 0.004 * max(0, temp_c - 25))

        # Capacity factor relative to 1000 W/m² STC
        irradiance = clear_sky * cloud_factor
        cf = (
            irradiance
            / 1000.0
            * self.panel_efficiency
            / self.panel_efficiency  # normalizes to 1 at STC
            * temp_derate
            * self.inverter_efficiency
            * self.degradation_factor
        )
        return min(1.0, max(0.0, cf))

    def output_mw(
        self,
        nameplate_mw: MW,
        weather: WeatherConditions,
        timestamp: datetime,
        latitude: float = 31.0,
    ) -> MW:
        cf = self.capacity_factor(weather, timestamp, latitude)
        return MW(float(nameplate_mw) * cf)
