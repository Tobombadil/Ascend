"""Battery Energy Storage System (BESS) model."""

from __future__ import annotations

from dataclasses import dataclass

from ercot_sim.core.types import MW, MWh, DollarsPerMWh, AncillaryService


@dataclass
class BatteryStorage:
    """Utility-scale battery storage with charge/discharge/AS logic.

    Models a 4-hour lithium-ion BESS by default, supporting energy
    arbitrage, ancillary services, and congestion relief.
    """

    unit_id: str
    name: str
    node_id: str
    power_mw: MW          # max charge/discharge rate
    energy_mwh: MWh       # total energy capacity
    round_trip_efficiency: float = 0.87
    min_soc_pct: float = 10.0   # minimum state of charge %
    max_soc_pct: float = 90.0   # maximum state of charge %
    degradation_per_cycle: float = 0.0001  # capacity fade per full cycle
    var_om_dollar_mwh: float = 1.5

    # Runtime state
    soc_mwh: MWh = MWh(0.0)
    dispatch_mw: MW = MW(0.0)  # positive = discharging, negative = charging
    total_cycles: float = 0.0
    is_online: bool = True

    # AS participation
    as_qualified: list[AncillaryService] = None

    def __post_init__(self) -> None:
        if self.as_qualified is None:
            self.as_qualified = [
                AncillaryService.REG_UP,
                AncillaryService.REG_DOWN,
                AncillaryService.RRS,
                AncillaryService.ECRS,
            ]
        if float(self.soc_mwh) == 0.0:
            self.soc_mwh = MWh(float(self.energy_mwh) * 0.5)

    @property
    def soc_pct(self) -> float:
        return float(self.soc_mwh) / float(self.energy_mwh) * 100.0

    @property
    def available_discharge_mw(self) -> MW:
        if not self.is_online:
            return MW(0.0)
        min_energy = float(self.energy_mwh) * self.min_soc_pct / 100.0
        available_energy = float(self.soc_mwh) - min_energy
        if available_energy <= 0:
            return MW(0.0)
        return MW(min(float(self.power_mw), available_energy * 12))  # 5-min interval

    @property
    def available_charge_mw(self) -> MW:
        if not self.is_online:
            return MW(0.0)
        max_energy = float(self.energy_mwh) * self.max_soc_pct / 100.0
        headroom = max_energy - float(self.soc_mwh)
        if headroom <= 0:
            return MW(0.0)
        return MW(min(float(self.power_mw), headroom * 12))

    def step(self, dispatch_mw: float, interval_hours: float = 1 / 12) -> float:
        """Execute one dispatch interval.

        Args:
            dispatch_mw: Positive = discharge, negative = charge.
            interval_hours: Duration of the interval.

        Returns:
            Actual dispatched MW (may be clipped).
        """
        if not self.is_online:
            return 0.0

        if dispatch_mw > 0:
            actual = min(dispatch_mw, float(self.available_discharge_mw))
            energy_used = actual * interval_hours
            self.soc_mwh = MWh(float(self.soc_mwh) - energy_used)
        elif dispatch_mw < 0:
            actual = -min(-dispatch_mw, float(self.available_charge_mw))
            energy_stored = -actual * interval_hours * self.round_trip_efficiency
            self.soc_mwh = MWh(float(self.soc_mwh) + energy_stored)
        else:
            actual = 0.0

        self.dispatch_mw = MW(actual)
        self.total_cycles += abs(actual) * interval_hours / float(self.energy_mwh)
        return actual

    def arbitrage_signal(self, price: DollarsPerMWh, threshold_buy: float = 20.0, threshold_sell: float = 50.0) -> float:
        """Simple price-based arbitrage: charge when cheap, discharge when expensive."""
        p = float(price)
        if p <= threshold_buy and float(self.available_charge_mw) > 0:
            return -float(self.power_mw)  # charge
        elif p >= threshold_sell and float(self.available_discharge_mw) > 0:
            return float(self.power_mw)  # discharge
        return 0.0
