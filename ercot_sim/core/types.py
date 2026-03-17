"""Fundamental types used across the simulation."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum, auto
from typing import NewType

# ---------- physical / monetary units (thin wrappers for clarity) ----------
MW = NewType("MW", float)
MWh = NewType("MWh", float)
DollarsPerMWh = NewType("DollarsPerMWh", float)


class Interval(Enum):
    """Market dispatch intervals used by ERCOT."""
    FIVE_MIN = timedelta(minutes=5)
    FIFTEEN_MIN = timedelta(minutes=15)
    HOURLY = timedelta(hours=1)


class FuelType(Enum):
    NATURAL_GAS_CC = auto()
    NATURAL_GAS_CT = auto()
    COAL = auto()
    NUCLEAR = auto()
    WIND = auto()
    SOLAR = auto()
    HYDRO = auto()
    BATTERY = auto()
    OTHER = auto()


class AncillaryService(Enum):
    """ERCOT ancillary service products."""
    REG_UP = "Regulation Up"
    REG_DOWN = "Regulation Down"
    RRS = "Responsive Reserve Service"
    ECRS = "ERCOT Contingency Reserve Service"
    NON_SPIN = "Non-Spinning Reserve"


class WeatherZone(Enum):
    """ERCOT weather zones."""
    COAST = "Coast"
    EAST = "East"
    FAR_WEST = "Far West"
    NORTH = "North"
    NORTH_CENTRAL = "North Central"
    SOUTH_CENTRAL = "South Central"
    SOUTHERN = "Southern"
    WEST = "West"


class LoadZone(Enum):
    """ERCOT load zones used for settlement."""
    LZ_HOUSTON = "LZ_HOUSTON"
    LZ_NORTH = "LZ_NORTH"
    LZ_SOUTH = "LZ_SOUTH"
    LZ_WEST = "LZ_WEST"
    LZ_AEN = "LZ_AEN"
    LZ_CPS = "LZ_CPS"
    LZ_RAYBN = "LZ_RAYBN"
    LZ_LCRA = "LZ_LCRA"


@dataclass
class GeneratorBid:
    """A price-quantity pair in a generator's offer stack."""
    mw: MW
    price: DollarsPerMWh


@dataclass
class LoadBid:
    """A price-quantity pair in a load's bid stack."""
    mw: MW
    price: DollarsPerMWh


@dataclass
class TransmissionConstraint:
    """Active transmission constraint affecting LMP decomposition."""
    name: str
    from_node: str
    to_node: str
    limit_mw: MW
    flow_mw: MW
    shadow_price: DollarsPerMWh = DollarsPerMWh(0.0)


@dataclass
class LMP:
    """Locational Marginal Price decomposition at a node."""
    node_id: str
    timestamp: datetime
    energy: DollarsPerMWh = DollarsPerMWh(0.0)
    congestion: DollarsPerMWh = DollarsPerMWh(0.0)
    losses: DollarsPerMWh = DollarsPerMWh(0.0)

    @property
    def total(self) -> DollarsPerMWh:
        return DollarsPerMWh(self.energy + self.congestion + self.losses)


@dataclass
class WeatherConditions:
    """Weather snapshot for a point in time and location."""
    temperature_f: float
    wind_speed_mph: float
    cloud_cover_pct: float  # 0-100
    humidity_pct: float
    solar_irradiance_w_m2: float = 0.0
