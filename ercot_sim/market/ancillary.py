"""Ancillary Service market and procurement.

ERCOT procures five AS products:
- Regulation Up / Down: frequency regulation
- Responsive Reserve Service (RRS): fast frequency response
- ERCOT Contingency Reserve Service (ECRS): 10-minute deployable
- Non-Spinning Reserve: 30-minute deployable

AS are co-optimized with energy in the DAM and can create substitution
effects that impact energy prices.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ercot_sim.core.types import MW, DollarsPerMWh, AncillaryService


@dataclass
class ASRequirement:
    """Hourly AS requirement for a product."""
    service: AncillaryService
    mw_required: float
    max_price: float = 9999.0  # price cap


@dataclass
class ASAward:
    """AS award for a single unit."""
    unit_id: str
    service: AncillaryService
    mw_awarded: float
    clearing_price: DollarsPerMWh


@dataclass
class ASMarketResult:
    """Full AS market clearing result for one interval."""
    timestamp: datetime
    awards: list[ASAward]
    clearing_prices: dict[AncillaryService, DollarsPerMWh]
    shortfalls: dict[AncillaryService, float]  # MW of unmet requirement


class AncillaryServiceMarket:
    """Manages ERCOT ancillary service procurement and pricing.

    Handles the substitution chain: RegUp -> RRS -> ECRS -> NonSpin
    (higher-quality reserves can substitute for lower-quality).
    """

    # Default requirements by season and hour type
    DEFAULT_REQUIREMENTS: dict[str, dict[AncillaryService, float]] = {
        "summer_peak": {
            AncillaryService.REG_UP: 900,
            AncillaryService.REG_DOWN: 900,
            AncillaryService.RRS: 3300,
            AncillaryService.ECRS: 2800,
            AncillaryService.NON_SPIN: 1800,
        },
        "summer_offpeak": {
            AncillaryService.REG_UP: 700,
            AncillaryService.REG_DOWN: 700,
            AncillaryService.RRS: 2800,
            AncillaryService.ECRS: 2300,
            AncillaryService.NON_SPIN: 1500,
        },
        "winter_peak": {
            AncillaryService.REG_UP: 800,
            AncillaryService.REG_DOWN: 800,
            AncillaryService.RRS: 3000,
            AncillaryService.ECRS: 2500,
            AncillaryService.NON_SPIN: 1500,
        },
        "shoulder": {
            AncillaryService.REG_UP: 600,
            AncillaryService.REG_DOWN: 600,
            AncillaryService.RRS: 2500,
            AncillaryService.ECRS: 2000,
            AncillaryService.NON_SPIN: 1200,
        },
    }

    # Substitution chain (service -> can substitute for)
    SUBSTITUTION: dict[AncillaryService, list[AncillaryService]] = {
        AncillaryService.REG_UP: [AncillaryService.RRS, AncillaryService.ECRS, AncillaryService.NON_SPIN],
        AncillaryService.RRS: [AncillaryService.ECRS, AncillaryService.NON_SPIN],
        AncillaryService.ECRS: [AncillaryService.NON_SPIN],
        AncillaryService.NON_SPIN: [],
        AncillaryService.REG_DOWN: [],
    }

    def get_requirements(self, timestamp: datetime) -> dict[AncillaryService, float]:
        """Get AS requirements based on time/season."""
        month = timestamp.month
        hour = timestamp.hour
        is_peak = 6 <= hour < 22

        if month in (6, 7, 8, 9):
            key = "summer_peak" if is_peak else "summer_offpeak"
        elif month in (12, 1, 2):
            key = "winter_peak" if is_peak else "shoulder"
        else:
            key = "shoulder"

        return dict(self.DEFAULT_REQUIREMENTS[key])

    def estimate_prices(
        self,
        requirements: dict[AncillaryService, float],
        available_capacity_mw: float,
        system_lambda: DollarsPerMWh,
    ) -> dict[AncillaryService, DollarsPerMWh]:
        """Estimate AS clearing prices based on system conditions.

        Higher system lambda and tighter reserves drive up AS prices.
        """
        total_as_need = sum(requirements.values())
        scarcity_ratio = total_as_need / max(1, available_capacity_mw)

        base_energy = float(system_lambda)

        # AS prices as fraction of energy price + scarcity premium
        prices = {}
        price_factors = {
            AncillaryService.REG_UP: 0.35,
            AncillaryService.REG_DOWN: 0.15,
            AncillaryService.RRS: 0.25,
            AncillaryService.ECRS: 0.20,
            AncillaryService.NON_SPIN: 0.10,
        }

        for service, factor in price_factors.items():
            base = base_energy * factor
            scarcity_premium = max(0, (scarcity_ratio - 0.3) * 500)
            prices[service] = DollarsPerMWh(max(1.0, base + scarcity_premium))

        return prices
