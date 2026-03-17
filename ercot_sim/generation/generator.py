"""Individual generator unit model."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ercot_sim.core.types import (
    MW,
    DollarsPerMWh,
    FuelType,
    GeneratorBid,
    AncillaryService,
)


@dataclass
class Generator:
    """A dispatchable or non-dispatchable generation unit.

    Models capacity, heat rates, ramp limits, outage state, and offer curves.
    """

    unit_id: str
    name: str
    node_id: str
    fuel_type: FuelType
    capacity_mw: MW
    min_output_mw: MW = MW(0.0)
    heat_rate_btu_kwh: float = 0.0  # for thermal units
    var_om_dollar_mwh: float = 2.0  # variable O&M
    ramp_rate_mw_min: float = 0.0   # MW per minute ramp capability
    min_up_time_hrs: float = 0.0
    min_down_time_hrs: float = 0.0
    start_cost_dollar: float = 0.0
    forced_outage_rate: float = 0.02
    is_must_run: bool = False

    # Ancillary service qualification
    as_qualified: list[AncillaryService] = field(default_factory=list)
    as_capacity_mw: MW = MW(0.0)  # MW reserved for AS

    # Runtime state
    dispatch_mw: MW = MW(0.0)
    is_online: bool = True
    is_committed: bool = False
    hours_in_state: float = 0.0

    def marginal_cost(self, gas_price: float = 3.0) -> DollarsPerMWh:
        """Calculate short-run marginal cost.

        For thermal: MC = heat_rate * fuel_price / 1000 + VOM
        """
        if self.fuel_type in (FuelType.WIND, FuelType.SOLAR, FuelType.HYDRO):
            return DollarsPerMWh(0.0 + self.var_om_dollar_mwh)
        if self.fuel_type == FuelType.NUCLEAR:
            return DollarsPerMWh(6.0 + self.var_om_dollar_mwh)  # fixed fuel cost approx
        if self.fuel_type == FuelType.BATTERY:
            return DollarsPerMWh(0.0)  # dispatch cost handled by BatteryStorage

        fuel_cost = self.heat_rate_btu_kwh * gas_price / 1000.0
        return DollarsPerMWh(fuel_cost + self.var_om_dollar_mwh)

    def offer_stack(self, gas_price: float = 3.0) -> list[GeneratorBid]:
        """Build a multi-segment offer curve.

        Simple 3-segment curve: min output at MC, linear up to capacity.
        """
        mc = float(self.marginal_cost(gas_price))
        segments = []
        available = float(self.capacity_mw) - float(self.as_capacity_mw)

        if available <= 0:
            return segments

        min_out = float(self.min_output_mw)
        if min_out > 0:
            segments.append(GeneratorBid(mw=MW(min_out), price=DollarsPerMWh(mc * 0.8)))

        mid_mw = (available - min_out) * 0.5
        if mid_mw > 0:
            segments.append(GeneratorBid(mw=MW(mid_mw), price=DollarsPerMWh(mc)))

        top_mw = available - min_out - mid_mw
        if top_mw > 0:
            segments.append(GeneratorBid(mw=MW(top_mw), price=DollarsPerMWh(mc * 1.3)))

        return segments

    def available_capacity(self) -> MW:
        if not self.is_online:
            return MW(0.0)
        return MW(float(self.capacity_mw) - float(self.as_capacity_mw))

    def can_ramp_to(self, target_mw: float, interval_minutes: float = 5.0) -> float:
        """Max MW reachable from current dispatch in the given interval."""
        if not self.is_online:
            return 0.0
        max_ramp = self.ramp_rate_mw_min * interval_minutes
        upper = min(float(self.available_capacity()), float(self.dispatch_mw) + max_ramp)
        lower = max(float(self.min_output_mw), float(self.dispatch_mw) - max_ramp)
        return max(lower, min(target_mw, upper))
