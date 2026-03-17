"""Real-Time Market (RTM) dispatch engine.

ERCOT's real-time market runs Security-Constrained Economic Dispatch (SCED)
every 5 minutes, producing real-time LMPs that reflect actual grid conditions
including congestion, outages, and forecast deviations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ercot_sim.core.types import (
    MW,
    DollarsPerMWh,
    FuelType,
    LMP,
    TransmissionConstraint,
)
from ercot_sim.generation.fleet import GenerationFleet
from ercot_sim.generation.battery import BatteryStorage
from ercot_sim.grid.network import TransmissionNetwork


@dataclass
class SCEDResult:
    """Result of a single 5-minute SCED run."""
    timestamp: datetime
    system_lambda: DollarsPerMWh
    total_load_mw: float
    total_gen_mw: float
    lmps: dict[str, LMP]
    congested_lines: list[TransmissionConstraint]
    reserve_margin_mw: float
    dispatched_units: dict[str, float]  # unit_id -> MW


class RealTimeMarket:
    """5-minute SCED-based real-time dispatch.

    Coordinates with the transmission network to produce congestion-aware LMPs.
    """

    SYSTEM_WIDE_OFFER_CAP = 5000.0
    OPERATING_RESERVE_DEMAND_CURVE_FLOOR = 2000  # MW before ORDC kicks in
    VOLL = 9000.0  # Value of Lost Load ($/MWh)

    def __init__(self, gas_price: float = 3.0) -> None:
        self.gas_price = gas_price
        self.history: list[SCEDResult] = []

    def dispatch(
        self,
        timestamp: datetime,
        network: TransmissionNetwork,
        fleet: GenerationFleet,
        batteries: list[BatteryStorage],
        node_loads: dict[str, float],
    ) -> SCEDResult:
        """Run a single 5-minute SCED interval.

        1. Set node loads
        2. Dispatch generators by merit order, respecting ramp limits
        3. Dispatch batteries based on price signals
        4. Solve power flow
        5. Compute LMPs with congestion
        """
        total_load = sum(node_loads.values())

        # Set loads on network nodes
        for nid, load in node_loads.items():
            if nid in network.nodes:
                network.nodes[nid].load_mw = MW(load)

        # Merit-order dispatch with ramp constraints
        dispatched = self._economic_dispatch(fleet, total_load)

        # Set generation on network nodes
        for nid in network.nodes:
            network.nodes[nid].generation_mw = MW(0.0)
        for uid, mw in dispatched.items():
            gen = fleet.generators[uid]
            gen.dispatch_mw = MW(mw)
            node = network.nodes.get(gen.node_id)
            if node:
                node.generation_mw = MW(float(node.generation_mw) + mw)

        # Battery dispatch
        total_gen = sum(dispatched.values())
        system_lambda = self._get_system_lambda(fleet, dispatched)

        for batt in batteries:
            signal = batt.arbitrage_signal(system_lambda)
            actual = batt.step(signal, interval_hours=5 / 60)
            node = network.nodes.get(batt.node_id)
            if node and actual != 0:
                if actual > 0:  # discharging
                    node.generation_mw = MW(float(node.generation_mw) + actual)
                    total_gen += actual
                else:  # charging
                    node.load_mw = MW(float(node.load_mw) + abs(actual))
                    total_load += abs(actual)

        # Power flow and LMPs
        network.solve_power_flow()
        congested = network.get_congested_lines()
        lmps = network.compute_lmps(timestamp, system_lambda)

        # Reserve margin
        available = float(fleet.available_capacity())
        reserve_margin = available - total_load

        # ORDC adder for scarcity
        if reserve_margin < self.OPERATING_RESERVE_DEMAND_CURVE_FLOOR:
            ordc_adder = self._ordc_price(reserve_margin)
            system_lambda = DollarsPerMWh(float(system_lambda) + ordc_adder)
            for lmp in lmps.values():
                lmp.energy = DollarsPerMWh(float(lmp.energy) + ordc_adder)

        result = SCEDResult(
            timestamp=timestamp,
            system_lambda=system_lambda,
            total_load_mw=total_load,
            total_gen_mw=total_gen,
            lmps=lmps,
            congested_lines=congested,
            reserve_margin_mw=reserve_margin,
            dispatched_units=dispatched,
        )
        self.history.append(result)
        return result

    def _economic_dispatch(
        self, fleet: GenerationFleet, total_load: float
    ) -> dict[str, float]:
        """Dispatch generators in merit order with ramp constraints."""
        merit = fleet.merit_order(self.gas_price)
        dispatched: dict[str, float] = {}
        remaining = total_load

        # Must-run units first
        for gen in merit:
            if gen.is_must_run and gen.is_online:
                mw = float(gen.min_output_mw)
                dispatched[gen.unit_id] = mw
                remaining -= mw

        # Economic dispatch
        for gen in merit:
            if gen.unit_id in dispatched:
                continue
            if remaining <= 0:
                break
            if not gen.is_online:
                continue

            target = min(float(gen.available_capacity()), remaining)
            actual = gen.can_ramp_to(target)
            if actual > 0:
                dispatched[gen.unit_id] = actual
                remaining -= actual

        return dispatched

    def _get_system_lambda(
        self, fleet: GenerationFleet, dispatched: dict[str, float]
    ) -> DollarsPerMWh:
        """Find the marginal unit price (system lambda)."""
        max_price = 0.0
        for uid, mw in dispatched.items():
            if mw > 0:
                gen = fleet.generators[uid]
                price = float(gen.marginal_cost(self.gas_price))
                if price > max_price:
                    max_price = price
        return DollarsPerMWh(max_price)

    def _ordc_price(self, reserve_margin_mw: float) -> float:
        """Operating Reserve Demand Curve pricing.

        Models the ERCOT ORDC adder which increases as reserves decrease.
        """
        if reserve_margin_mw >= self.OPERATING_RESERVE_DEMAND_CURVE_FLOOR:
            return 0.0
        if reserve_margin_mw <= 0:
            return self.VOLL

        # Exponential decay from VOLL to 0 as reserves increase
        ratio = reserve_margin_mw / self.OPERATING_RESERVE_DEMAND_CURVE_FLOOR
        return self.VOLL * (1 - ratio) ** 3
