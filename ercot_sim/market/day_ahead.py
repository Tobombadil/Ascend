"""Day-Ahead Market (DAM) clearing engine.

The ERCOT DAM runs once per day, clearing 24 hourly intervals.
It co-optimizes energy and ancillary services, producing:
- Hourly energy schedules for each resource
- Day-ahead LMPs at each node
- AS awards and prices
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ercot_sim.core.types import (
    MW,
    DollarsPerMWh,
    FuelType,
    GeneratorBid,
    LMP,
    AncillaryService,
)
from ercot_sim.generation.fleet import GenerationFleet
from ercot_sim.generation.generator import Generator


@dataclass
class DAMResult:
    """Result of day-ahead market clearing for one hour."""
    hour: int
    system_lambda: DollarsPerMWh
    total_load_mw: float
    total_gen_mw: float
    cleared_units: dict[str, float]  # unit_id -> awarded MW
    as_awards: dict[AncillaryService, dict[str, float]] = field(default_factory=dict)
    as_prices: dict[AncillaryService, DollarsPerMWh] = field(default_factory=dict)


class DayAheadMarket:
    """Simplified ERCOT Day-Ahead Market clearing.

    Uses merit-order dispatch (SCED-like) to clear supply against demand,
    with ancillary service co-optimization.
    """

    SYSTEM_WIDE_OFFER_CAP = DollarsPerMWh(5000.0)  # ERCOT SWOC
    LOW_SYSTEM_WIDE_OFFER_FLOOR = DollarsPerMWh(-250.0)

    def __init__(self, gas_price: float = 3.0) -> None:
        self.gas_price = gas_price

    def clear_day(
        self,
        fleet: GenerationFleet,
        hourly_loads: list[float],  # 24 hourly system loads
        as_requirements: dict[AncillaryService, float] | None = None,
    ) -> list[DAMResult]:
        """Clear the DAM for a full 24-hour operating day.

        Returns 24 DAMResult objects, one per hour.
        """
        if as_requirements is None:
            as_requirements = {
                AncillaryService.REG_UP: 800,
                AncillaryService.REG_DOWN: 800,
                AncillaryService.RRS: 3000,
                AncillaryService.ECRS: 2500,
                AncillaryService.NON_SPIN: 1500,
            }

        results = []
        for hour in range(24):
            load = hourly_loads[hour] if hour < len(hourly_loads) else hourly_loads[-1]
            result = self._clear_hour(fleet, load, hour, as_requirements)
            results.append(result)
        return results

    def _clear_hour(
        self,
        fleet: GenerationFleet,
        load_mw: float,
        hour: int,
        as_requirements: dict[AncillaryService, float],
    ) -> DAMResult:
        """Clear a single hour using merit-order dispatch."""
        # First, reserve capacity for ancillary services
        as_awards: dict[AncillaryService, dict[str, float]] = {}
        as_prices: dict[AncillaryService, DollarsPerMWh] = {}
        as_reserved: dict[str, float] = {}  # unit_id -> total AS MW

        for service, requirement in as_requirements.items():
            awards, price = self._clear_as(fleet, service, requirement, as_reserved)
            as_awards[service] = awards
            as_prices[service] = price
            for uid, mw in awards.items():
                as_reserved[uid] = as_reserved.get(uid, 0) + mw

        # Merit-order energy dispatch
        merit = fleet.merit_order(self.gas_price)
        cleared: dict[str, float] = {}
        remaining_load = load_mw
        marginal_price = DollarsPerMWh(0.0)

        for gen in merit:
            if remaining_load <= 0:
                break

            reserved = as_reserved.get(gen.unit_id, 0)
            available = float(gen.available_capacity()) - reserved
            if available <= 0:
                continue

            dispatch = min(available, remaining_load)
            cleared[gen.unit_id] = dispatch
            remaining_load -= dispatch
            marginal_price = gen.marginal_cost(self.gas_price)

        # If load not fully met, price spikes toward cap
        if remaining_load > 0:
            scarcity_adder = min(remaining_load * 0.5, float(self.SYSTEM_WIDE_OFFER_CAP))
            marginal_price = DollarsPerMWh(float(marginal_price) + scarcity_adder)

        total_gen = sum(cleared.values())

        return DAMResult(
            hour=hour,
            system_lambda=marginal_price,
            total_load_mw=load_mw,
            total_gen_mw=total_gen,
            cleared_units=cleared,
            as_awards=as_awards,
            as_prices=as_prices,
        )

    def _clear_as(
        self,
        fleet: GenerationFleet,
        service: AncillaryService,
        requirement: float,
        already_reserved: dict[str, float],
    ) -> tuple[dict[str, float], DollarsPerMWh]:
        """Clear a single ancillary service product.

        Returns (awards dict, clearing price).
        """
        candidates = []
        for gen in fleet.generators.values():
            if not gen.is_online:
                continue
            if service not in gen.as_qualified:
                continue
            reserved = already_reserved.get(gen.unit_id, 0)
            headroom = float(gen.available_capacity()) - float(gen.dispatch_mw) - reserved
            if headroom > 0:
                # AS offer price ~ marginal cost * factor
                mc = float(gen.marginal_cost(self.gas_price))
                as_price = mc * 0.3  # AS typically cheaper than energy
                candidates.append((gen.unit_id, headroom, as_price))

        candidates.sort(key=lambda x: x[2])

        awards: dict[str, float] = {}
        remaining = requirement
        price = DollarsPerMWh(0.0)
        for uid, headroom, offer_price in candidates:
            if remaining <= 0:
                break
            award = min(headroom, remaining)
            awards[uid] = award
            remaining -= award
            price = DollarsPerMWh(offer_price)

        return awards, price
