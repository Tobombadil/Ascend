"""Main simulation engine that orchestrates all components.

The SimulationEngine ties together:
- Grid topology and power flow
- Generation fleet (thermal, renewable, BESS)
- Weather simulation
- Demand modeling
- Day-ahead and real-time markets
- Ancillary services
- Scenario analysis
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable

from ercot_sim.core.clock import SimulationClock
from ercot_sim.core.types import (
    MW,
    DollarsPerMWh,
    FuelType,
    Interval,
    LMP,
    LoadZone,
    WeatherZone,
)
from ercot_sim.demand.load_model import LoadModel
from ercot_sim.generation.battery import BatteryStorage
from ercot_sim.generation.fleet import GenerationFleet
from ercot_sim.generation.renewables import SolarModel, WindModel
from ercot_sim.grid.network import TransmissionNetwork
from ercot_sim.grid.topology import build_ercot_topology
from ercot_sim.market.ancillary import AncillaryServiceMarket
from ercot_sim.market.day_ahead import DayAheadMarket, DAMResult
from ercot_sim.market.real_time import RealTimeMarket, SCEDResult
from ercot_sim.scenarios.builder import Scenario, apply_scenario
from ercot_sim.weather.simulator import WeatherSimulator


@dataclass
class SimulationConfig:
    """Configuration for a simulation run."""
    start: datetime
    end: datetime
    interval: Interval = Interval.FIVE_MIN
    gas_price: float = 3.0         # $/MMBtu
    coal_price: float = 2.5        # $/MMBtu
    weather_seed: int = 42
    run_dam: bool = True
    run_rtm: bool = True
    scenarios: list[Scenario] = field(default_factory=list)


@dataclass
class IntervalResult:
    """Aggregated result for a single simulation interval."""
    timestamp: datetime
    system_load_mw: float
    total_generation_mw: float
    wind_generation_mw: float
    solar_generation_mw: float
    thermal_generation_mw: float
    nuclear_generation_mw: float
    battery_net_mw: float
    system_lambda: DollarsPerMWh
    hub_lmps: dict[str, DollarsPerMWh]  # hub node -> LMP
    reserve_margin_mw: float
    congested_lines: int
    avg_lmp: DollarsPerMWh
    max_lmp: DollarsPerMWh
    min_lmp: DollarsPerMWh


class SimulationEngine:
    """Main orchestrator for the ERCOT grid simulation."""

    def __init__(self, config: SimulationConfig) -> None:
        self.config = config
        self.clock = SimulationClock(config.start, config.end, config.interval)

        # Build components
        self.network = build_ercot_topology()
        self.fleet = GenerationFleet()
        self.load_model = LoadModel()
        self.weather = WeatherSimulator(seed=config.weather_seed)
        self.wind_model = WindModel()
        self.solar_model = SolarModel()

        # Markets
        self.dam = DayAheadMarket(gas_price=config.gas_price)
        self.rtm = RealTimeMarket(gas_price=config.gas_price)
        self.as_market = AncillaryServiceMarket()

        # Batteries (default fleet)
        self.batteries = self._build_default_batteries()

        # Results
        self.results: list[IntervalResult] = []
        self.dam_results: list[DAMResult] = []
        self._callbacks: list[Callable[[IntervalResult], None]] = []

        # Apply scenarios
        for scenario in config.scenarios:
            gas = scenario.gas_price_override or config.gas_price
            self.dam.gas_price = gas
            self.rtm.gas_price = gas
            apply_scenario(
                scenario, self.fleet, self.network,
                self.load_model, self.batteries,
            )

    def _build_default_batteries(self) -> list[BatteryStorage]:
        """Create default BESS fleet (~5 GW)."""
        from ercot_sim.core.types import MWh
        configs = [
            ("BESS_HOU", "Houston BESS", "HOU_1", 500, 2000),
            ("BESS_NTX", "North TX BESS", "NTX_1", 500, 2000),
            ("BESS_WTX1", "West TX BESS 1", "WTX_1", 800, 3200),
            ("BESS_WTX2", "West TX BESS 2", "WTX_6", 600, 2400),
            ("BESS_CPS", "CPS BESS", "CPS_1", 300, 1200),
            ("BESS_AUS", "Austin BESS", "AUS_1", 300, 1200),
            ("BESS_STX", "South TX BESS", "STX_1", 400, 1600),
            ("BESS_CREZ", "CREZ BESS", "CREZ_2", 600, 2400),
            ("BESS_PAN", "Panhandle BESS", "PAN_1", 500, 2000),
            ("BESS_ETX", "East TX BESS", "ETX_1", 200, 800),
        ]
        batts = []
        for uid, name, node, power, energy in configs:
            batts.append(BatteryStorage(
                unit_id=uid, name=name, node_id=node,
                power_mw=MW(power), energy_mwh=MWh(energy),
            ))
        return batts

    def on_interval(self, callback: Callable[[IntervalResult], None]) -> None:
        """Register a callback for each simulation interval."""
        self._callbacks.append(callback)

    def run(self) -> list[IntervalResult]:
        """Execute the full simulation."""
        current_day = None

        for timestamp in self.clock.iter_intervals():
            # Run DAM at start of each new day
            if self.config.run_dam and (current_day is None or timestamp.date() != current_day):
                current_day = timestamp.date()
                self._run_day_ahead(timestamp)

            # Run RTM each interval
            if self.config.run_rtm:
                result = self._run_interval(timestamp)
                self.results.append(result)
                for cb in self._callbacks:
                    cb(result)

        return self.results

    def _run_day_ahead(self, day_start: datetime) -> None:
        """Run the day-ahead market for the operating day."""
        # Forecast 24 hourly loads using average weather
        hourly_loads = []
        for hour in range(24):
            ts = day_start.replace(hour=hour, minute=0, second=0)
            weather = self.weather.get_all_zones(ts)
            load = self.load_model.system_load(ts, weather)
            hourly_loads.append(load)

        as_req = self.as_market.get_requirements(day_start)
        self.dam_results = self.dam.clear_day(self.fleet, hourly_loads, as_req)

    def _run_interval(self, timestamp: datetime) -> IntervalResult:
        """Execute a single real-time interval."""
        # Get weather
        weather_by_zone = self.weather.get_all_zones(timestamp)

        # Update renewable output
        self._update_renewables(timestamp, weather_by_zone)

        # Calculate node loads
        node_loads = self._calculate_node_loads(timestamp, weather_by_zone)

        # Run SCED
        sced = self.rtm.dispatch(
            timestamp, self.network, self.fleet, self.batteries, node_loads
        )

        # Aggregate results
        wind_mw = sum(
            float(g.dispatch_mw)
            for g in self.fleet.by_fuel(FuelType.WIND)
            if float(g.dispatch_mw) > 0
        )
        solar_mw = sum(
            float(g.dispatch_mw)
            for g in self.fleet.by_fuel(FuelType.SOLAR)
            if float(g.dispatch_mw) > 0
        )
        nuclear_mw = sum(
            float(g.dispatch_mw)
            for g in self.fleet.by_fuel(FuelType.NUCLEAR)
            if float(g.dispatch_mw) > 0
        )
        thermal_mw = sced.total_gen_mw - wind_mw - solar_mw - nuclear_mw
        batt_net = sum(float(b.dispatch_mw) for b in self.batteries)

        # Hub LMPs
        hub_lmps = {}
        all_lmp_totals = []
        for nid, lmp in sced.lmps.items():
            total = float(lmp.total)
            all_lmp_totals.append(total)
            if self.network.nodes[nid].is_hub:
                hub_lmps[nid] = lmp.total

        avg_lmp = sum(all_lmp_totals) / len(all_lmp_totals) if all_lmp_totals else 0
        max_lmp = max(all_lmp_totals) if all_lmp_totals else 0
        min_lmp = min(all_lmp_totals) if all_lmp_totals else 0

        return IntervalResult(
            timestamp=timestamp,
            system_load_mw=sced.total_load_mw,
            total_generation_mw=sced.total_gen_mw,
            wind_generation_mw=wind_mw,
            solar_generation_mw=solar_mw,
            thermal_generation_mw=max(0, thermal_mw),
            nuclear_generation_mw=nuclear_mw,
            battery_net_mw=batt_net,
            system_lambda=sced.system_lambda,
            hub_lmps=hub_lmps,
            reserve_margin_mw=sced.reserve_margin_mw,
            congested_lines=len(sced.congested_lines),
            avg_lmp=DollarsPerMWh(avg_lmp),
            max_lmp=DollarsPerMWh(max_lmp),
            min_lmp=DollarsPerMWh(min_lmp),
        )

    def _update_renewables(
        self,
        timestamp: datetime,
        weather_by_zone: dict[WeatherZone, WeatherConditions],
    ) -> None:
        """Update wind and solar generation based on weather."""
        from ercot_sim.core.types import WeatherConditions

        for gen in self.fleet.by_fuel(FuelType.WIND):
            node = self.network.nodes.get(gen.node_id)
            if not node:
                continue
            weather = weather_by_zone.get(node.weather_zone)
            if weather:
                output = self.wind_model.output_mw(
                    gen.capacity_mw, weather, node.weather_zone, timestamp
                )
                gen.dispatch_mw = output

        for gen in self.fleet.by_fuel(FuelType.SOLAR):
            node = self.network.nodes.get(gen.node_id)
            if not node:
                continue
            weather = weather_by_zone.get(node.weather_zone)
            if weather:
                output = self.solar_model.output_mw(
                    gen.capacity_mw, weather, timestamp, node.latitude
                )
                gen.dispatch_mw = output

    def _calculate_node_loads(
        self,
        timestamp: datetime,
        weather_by_zone: dict[WeatherZone, WeatherConditions],
    ) -> dict[str, float]:
        """Calculate load at each node."""
        node_loads: dict[str, float] = {}

        # Zone-level loads distributed to nodes
        zone_to_nodes: dict[LoadZone, list[str]] = {}
        for nid, node in self.network.nodes.items():
            zone_to_nodes.setdefault(node.load_zone, []).append(nid)

        for zone in LoadZone:
            forecast = self.load_model.zone_load(zone, timestamp, weather_by_zone)
            nodes = zone_to_nodes.get(zone, [])
            distributed = self.load_model.distribute_to_nodes(
                zone, float(forecast.total_load_mw), nodes
            )
            for nid, load in distributed.items():
                node_loads[nid] = node_loads.get(nid, 0) + load

        return node_loads

    def summary(self) -> dict:
        """Generate summary statistics for the simulation run."""
        if not self.results:
            return {"status": "no results"}

        lmps = [float(r.avg_lmp) for r in self.results]
        loads = [r.system_load_mw for r in self.results]
        winds = [r.wind_generation_mw for r in self.results]
        solars = [r.solar_generation_mw for r in self.results]

        return {
            "intervals": len(self.results),
            "time_range": f"{self.results[0].timestamp} to {self.results[-1].timestamp}",
            "avg_system_load_mw": sum(loads) / len(loads),
            "peak_system_load_mw": max(loads),
            "min_system_load_mw": min(loads),
            "avg_lmp": sum(lmps) / len(lmps),
            "max_lmp": max(lmps),
            "min_lmp": min(lmps),
            "avg_wind_mw": sum(winds) / len(winds),
            "avg_solar_mw": sum(solars) / len(solars),
            "fleet_capacity_mw": float(self.fleet.total_capacity()),
            "fleet_summary": self.fleet.summary(),
        }
