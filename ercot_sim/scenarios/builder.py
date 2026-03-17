"""Scenario builder for what-if analysis on the ERCOT grid.

Supports adding:
- New BESS installations
- New solar farms
- New data center loads
- New gas power plants
- Transmission upgrades
- Fuel price changes
- Weather scenarios (heat wave, winter storm, etc.)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ercot_sim.core.types import (
    MW,
    MWh,
    FuelType,
    AncillaryService,
    LoadZone,
    WeatherZone,
)
from ercot_sim.generation.generator import Generator
from ercot_sim.generation.battery import BatteryStorage
from ercot_sim.grid.network import TransmissionLine


@dataclass
class NewAsset:
    """Description of a new asset to add to the grid."""
    asset_type: str  # "bess", "solar", "wind", "gas_cc", "gas_ct", "datacenter", "nuclear"
    name: str
    node_id: str
    capacity_mw: float
    energy_mwh: float = 0.0  # for BESS only
    load_mw: float = 0.0     # for datacenter/industrial loads


@dataclass
class TransmissionUpgrade:
    """A transmission line capacity increase."""
    line_id: str
    new_capacity_mw: float


@dataclass
class Scenario:
    """A complete scenario definition for what-if analysis."""
    name: str
    description: str = ""
    new_assets: list[NewAsset] = field(default_factory=list)
    retired_units: list[str] = field(default_factory=list)  # unit_ids
    transmission_upgrades: list[TransmissionUpgrade] = field(default_factory=list)
    gas_price_override: float | None = None
    additional_system_load_mw: float = 0.0  # flat adder


class ScenarioBuilder:
    """Fluent builder for constructing simulation scenarios."""

    def __init__(self, name: str) -> None:
        self._scenario = Scenario(name=name)

    def description(self, desc: str) -> ScenarioBuilder:
        self._scenario.description = desc
        return self

    def add_bess(
        self,
        name: str,
        node_id: str,
        power_mw: float,
        duration_hours: float = 4.0,
    ) -> ScenarioBuilder:
        self._scenario.new_assets.append(NewAsset(
            asset_type="bess",
            name=name,
            node_id=node_id,
            capacity_mw=power_mw,
            energy_mwh=power_mw * duration_hours,
        ))
        return self

    def add_solar(
        self, name: str, node_id: str, capacity_mw: float
    ) -> ScenarioBuilder:
        self._scenario.new_assets.append(NewAsset(
            asset_type="solar",
            name=name,
            node_id=node_id,
            capacity_mw=capacity_mw,
        ))
        return self

    def add_wind(
        self, name: str, node_id: str, capacity_mw: float
    ) -> ScenarioBuilder:
        self._scenario.new_assets.append(NewAsset(
            asset_type="wind",
            name=name,
            node_id=node_id,
            capacity_mw=capacity_mw,
        ))
        return self

    def add_gas_plant(
        self,
        name: str,
        node_id: str,
        capacity_mw: float,
        plant_type: str = "cc",
        heat_rate: float = 6800,
    ) -> ScenarioBuilder:
        self._scenario.new_assets.append(NewAsset(
            asset_type=f"gas_{plant_type}",
            name=name,
            node_id=node_id,
            capacity_mw=capacity_mw,
        ))
        return self

    def add_datacenter(
        self, name: str, node_id: str, load_mw: float
    ) -> ScenarioBuilder:
        """Add a data center as a new constant load."""
        self._scenario.new_assets.append(NewAsset(
            asset_type="datacenter",
            name=name,
            node_id=node_id,
            capacity_mw=0,
            load_mw=load_mw,
        ))
        return self

    def retire_unit(self, unit_id: str) -> ScenarioBuilder:
        self._scenario.retired_units.append(unit_id)
        return self

    def upgrade_transmission(
        self, line_id: str, new_capacity_mw: float
    ) -> ScenarioBuilder:
        self._scenario.transmission_upgrades.append(
            TransmissionUpgrade(line_id=line_id, new_capacity_mw=new_capacity_mw)
        )
        return self

    def set_gas_price(self, price: float) -> ScenarioBuilder:
        self._scenario.gas_price_override = price
        return self

    def add_system_load(self, mw: float) -> ScenarioBuilder:
        self._scenario.additional_system_load_mw = mw
        return self

    def build(self) -> Scenario:
        return self._scenario


def apply_scenario(
    scenario: Scenario,
    fleet,  # GenerationFleet
    network,  # TransmissionNetwork
    load_model,  # LoadModel
    batteries: list[BatteryStorage],
) -> tuple[list[Generator], list[BatteryStorage]]:
    """Apply a scenario's modifications to the simulation components.

    Returns new generators and batteries created by the scenario.
    """
    new_gens: list[Generator] = []
    new_batts: list[BatteryStorage] = []
    uid_counter = 9000

    for asset in scenario.new_assets:
        uid_counter += 1
        uid = f"SCEN_{uid_counter:04d}"

        if asset.asset_type == "bess":
            batt = BatteryStorage(
                unit_id=uid,
                name=asset.name,
                node_id=asset.node_id,
                power_mw=MW(asset.capacity_mw),
                energy_mwh=MWh(asset.energy_mwh),
            )
            batteries.append(batt)
            new_batts.append(batt)

        elif asset.asset_type == "solar":
            gen = Generator(
                unit_id=uid, name=asset.name, node_id=asset.node_id,
                fuel_type=FuelType.SOLAR, capacity_mw=MW(asset.capacity_mw),
            )
            fleet.add_generator(gen)
            new_gens.append(gen)

        elif asset.asset_type == "wind":
            gen = Generator(
                unit_id=uid, name=asset.name, node_id=asset.node_id,
                fuel_type=FuelType.WIND, capacity_mw=MW(asset.capacity_mw),
            )
            fleet.add_generator(gen)
            new_gens.append(gen)

        elif asset.asset_type in ("gas_cc", "gas_ct"):
            fuel = FuelType.NATURAL_GAS_CC if "cc" in asset.asset_type else FuelType.NATURAL_GAS_CT
            hr = 6800 if fuel == FuelType.NATURAL_GAS_CC else 10000
            gen = Generator(
                unit_id=uid, name=asset.name, node_id=asset.node_id,
                fuel_type=fuel, capacity_mw=MW(asset.capacity_mw),
                min_output_mw=MW(asset.capacity_mw * 0.3),
                heat_rate_btu_kwh=hr,
                ramp_rate_mw_min=asset.capacity_mw / 60 * 8,
                as_qualified=[AncillaryService.REG_UP, AncillaryService.REG_DOWN],
            )
            fleet.add_generator(gen)
            new_gens.append(gen)

        elif asset.asset_type == "datacenter":
            # Add as constant load to the load model
            if asset.node_id in load_model.flex_load_nodes:
                load_model.flex_load_nodes[asset.node_id] += asset.load_mw
            else:
                load_model.flex_load_nodes[asset.node_id] = asset.load_mw

    # Retire units
    for unit_id in scenario.retired_units:
        fleet.remove_generator(unit_id)

    # Transmission upgrades
    for upgrade in scenario.transmission_upgrades:
        if upgrade.line_id in network.lines:
            network.lines[upgrade.line_id].capacity_mw = MW(upgrade.new_capacity_mw)

    return new_gens, new_batts
