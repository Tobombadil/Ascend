"""Node and Bus representations for the ERCOT grid."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ercot_sim.core.types import MW, LoadZone, WeatherZone


@dataclass
class Bus:
    """Electrical bus — the finest-grained injection/withdrawal point."""
    bus_id: str
    name: str
    voltage_kv: float
    node_id: str  # parent settlement node


@dataclass
class Node:
    """Settlement node (resource node or load zone aggregation point).

    In ERCOT, LMPs are calculated at ~10,000+ resource nodes.
    For this simulation we use a simplified set of representative nodes
    per load zone plus key generation hubs and hub interconnections.
    """

    node_id: str
    name: str
    load_zone: LoadZone
    weather_zone: WeatherZone
    latitude: float = 0.0
    longitude: float = 0.0
    buses: list[Bus] = field(default_factory=list)
    is_hub: bool = False

    # Real-time state (set during simulation)
    generation_mw: MW = MW(0.0)
    load_mw: MW = MW(0.0)
    net_injection_mw: MW = MW(0.0)

    def update_net_injection(self) -> None:
        self.net_injection_mw = MW(self.generation_mw - self.load_mw)
