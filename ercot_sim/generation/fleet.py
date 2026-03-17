"""Generation fleet representing the full ERCOT resource mix."""

from __future__ import annotations

from dataclasses import dataclass, field

from ercot_sim.core.types import MW, DollarsPerMWh, FuelType, AncillaryService
from ercot_sim.generation.generator import Generator


def _build_default_fleet() -> list[Generator]:
    """Build a representative ERCOT generation fleet (~150 GW nameplate).

    Based on ERCOT's actual resource mix as of 2024-2025:
    - ~70 GW natural gas (CC + CT)
    - ~41 GW wind
    - ~24 GW solar
    - ~5 GW nuclear
    - ~5 GW coal (declining)
    - ~5 GW battery storage
    - ~0.5 GW hydro
    """
    units: list[Generator] = []
    uid = 0

    def _uid() -> str:
        nonlocal uid
        uid += 1
        return f"GEN_{uid:04d}"

    # --- Natural Gas Combined Cycle (~45 GW across ~60 units) ---
    gas_cc_configs = [
        ("HOU_2", "WA Parish CC", 3600, 6800, 500),
        ("HOU_3", "Cedar Bayou CC", 2400, 7000, 300),
        ("HOU_4", "Texas City CC", 1800, 7200, 350),
        ("NTX_2", "Midlothian CC", 2200, 6900, 400),
        ("NTX_4", "Forney CC", 1800, 7100, 350),
        ("CPS_2", "Braunig CC", 1200, 7300, 250),
        ("AUS_3", "Sand Hill CC", 800, 7000, 200),
        ("ETX_2", "East TX CC 1", 1500, 7200, 300),
        ("STX_2", "Corpus CC", 1000, 7400, 200),
        ("CTX_1", "Waco CC", 800, 7100, 200),
    ]
    # Add ~35 more GW in additional CC units spread across nodes
    additional_cc_nodes = [
        "HOU_1", "HOU_6", "NTX_1", "NTX_5", "CPS_3",
        "AUS_2", "ETX_3", "STX_1", "CTX_2", "HOU_2",
    ]
    for node, name, cap, hr, ramp in gas_cc_configs:
        units.append(Generator(
            unit_id=_uid(), name=name, node_id=node,
            fuel_type=FuelType.NATURAL_GAS_CC,
            capacity_mw=MW(cap), min_output_mw=MW(cap * 0.3),
            heat_rate_btu_kwh=hr, ramp_rate_mw_min=ramp / 60,
            min_up_time_hrs=4, min_down_time_hrs=4, start_cost_dollar=cap * 50,
            as_qualified=[AncillaryService.REG_UP, AncillaryService.REG_DOWN],
        ))
    for i, node in enumerate(additional_cc_nodes):
        cap = 1500 + (i % 4) * 500
        units.append(Generator(
            unit_id=_uid(), name=f"CC Unit {10+i}", node_id=node,
            fuel_type=FuelType.NATURAL_GAS_CC,
            capacity_mw=MW(cap), min_output_mw=MW(cap * 0.3),
            heat_rate_btu_kwh=7000 + i * 50, ramp_rate_mw_min=cap / 60 * 8,
            min_up_time_hrs=4, min_down_time_hrs=4, start_cost_dollar=cap * 50,
            as_qualified=[AncillaryService.REG_UP, AncillaryService.REG_DOWN],
        ))

    # --- Natural Gas Combustion Turbines (peakers, ~25 GW) ---
    ct_nodes = [
        "HOU_1", "HOU_3", "NTX_1", "NTX_5", "CPS_1",
        "AUS_1", "ETX_1", "STX_1", "WTX_4", "CTX_1",
        "HOU_2", "NTX_2", "CPS_2", "AUS_2", "HOU_4",
    ]
    for i, node in enumerate(ct_nodes):
        cap = 400 + (i % 5) * 200
        units.append(Generator(
            unit_id=_uid(), name=f"CT Peaker {i+1}", node_id=node,
            fuel_type=FuelType.NATURAL_GAS_CT,
            capacity_mw=MW(cap), min_output_mw=MW(cap * 0.15),
            heat_rate_btu_kwh=10000 + i * 100, ramp_rate_mw_min=cap / 5,
            min_up_time_hrs=1, min_down_time_hrs=1, start_cost_dollar=cap * 20,
            as_qualified=[
                AncillaryService.REG_UP, AncillaryService.RRS,
                AncillaryService.ECRS, AncillaryService.NON_SPIN,
            ],
        ))

    # --- Nuclear (~5 GW: Comanche Peak + STP) ---
    units.append(Generator(
        unit_id=_uid(), name="Comanche Peak 1", node_id="NTX_3",
        fuel_type=FuelType.NUCLEAR,
        capacity_mw=MW(1259), min_output_mw=MW(1200),
        ramp_rate_mw_min=2, is_must_run=True,
    ))
    units.append(Generator(
        unit_id=_uid(), name="Comanche Peak 2", node_id="NTX_3",
        fuel_type=FuelType.NUCLEAR,
        capacity_mw=MW(1207), min_output_mw=MW(1150),
        ramp_rate_mw_min=2, is_must_run=True,
    ))
    units.append(Generator(
        unit_id=_uid(), name="STP Unit 1", node_id="HOU_5",
        fuel_type=FuelType.NUCLEAR,
        capacity_mw=MW(1354), min_output_mw=MW(1300),
        ramp_rate_mw_min=2, is_must_run=True,
    ))
    units.append(Generator(
        unit_id=_uid(), name="STP Unit 2", node_id="HOU_5",
        fuel_type=FuelType.NUCLEAR,
        capacity_mw=MW(1354), min_output_mw=MW(1300),
        ramp_rate_mw_min=2, is_must_run=True,
    ))

    # --- Coal (~5 GW, declining) ---
    coal_configs = [
        ("ETX_2", "Martin Lake 1-3", 2250, 10500),
        ("HOU_2", "WA Parish Coal", 1500, 10800),
        ("ETX_3", "Pirkey Coal", 650, 11000),
        ("NTX_2", "Midlothian Coal", 600, 10600),
    ]
    for node, name, cap, hr in coal_configs:
        units.append(Generator(
            unit_id=_uid(), name=name, node_id=node,
            fuel_type=FuelType.COAL,
            capacity_mw=MW(cap), min_output_mw=MW(cap * 0.4),
            heat_rate_btu_kwh=hr, ramp_rate_mw_min=cap / 60 * 3,
            min_up_time_hrs=12, min_down_time_hrs=12, start_cost_dollar=cap * 100,
        ))

    # --- Wind (~41 GW across Panhandle, West TX, South TX, Coast) ---
    wind_configs = [
        ("PAN_1", "Panhandle Wind 1", 4000),
        ("PAN_2", "Panhandle Wind 2", 3500),
        ("WTX_2", "Permian Wind", 3000),
        ("WTX_3", "McCamey Wind", 3500),
        ("WTX_5", "Guadalupe Wind", 2500),
        ("CREZ_1", "CREZ North Wind", 3000),
        ("CREZ_2", "CREZ Central Wind", 3000),
        ("CREZ_3", "CREZ South Wind", 2500),
        ("STX_5", "Kenedy Wind", 2500),
        ("HOU_6", "Coast Wind", 2000),
        ("AEN_2", "North TX Wind", 2500),
        ("WTX_1", "West Hub Wind", 3000),
        ("WTX_6", "Pecos Wind", 2000),
        ("ETX_1", "East TX Wind", 1500),
        ("CTX_2", "Central TX Wind", 1500),
    ]
    for node, name, cap in wind_configs:
        units.append(Generator(
            unit_id=_uid(), name=name, node_id=node,
            fuel_type=FuelType.WIND,
            capacity_mw=MW(cap), var_om_dollar_mwh=0.0,
        ))

    # --- Solar (~24 GW, concentrated in West TX) ---
    solar_configs = [
        ("WTX_6", "Pecos Solar 1", 3000),
        ("WTX_1", "West Hub Solar", 2500),
        ("WTX_2", "Permian Solar", 2000),
        ("WTX_3", "McCamey Solar", 2000),
        ("CREZ_3", "CREZ South Solar", 1500),
        ("CPS_1", "CPS Solar", 1500),
        ("AUS_1", "Austin Solar", 1200),
        ("STX_1", "South TX Solar", 1500),
        ("HOU_1", "Houston Area Solar", 1000),
        ("NTX_1", "North TX Solar", 1500),
        ("CTX_1", "Central TX Solar", 1300),
        ("CREZ_2", "CREZ Central Solar", 1500),
        ("CREZ_1", "CREZ North Solar", 1500),
        ("WTX_4", "Midland Solar", 1000),
    ]
    for node, name, cap in solar_configs:
        units.append(Generator(
            unit_id=_uid(), name=name, node_id=node,
            fuel_type=FuelType.SOLAR,
            capacity_mw=MW(cap), var_om_dollar_mwh=0.0,
        ))

    # --- Hydro (~0.5 GW) ---
    units.append(Generator(
        unit_id=_uid(), name="LCRA Hydro", node_id="AUS_1",
        fuel_type=FuelType.HYDRO,
        capacity_mw=MW(500), var_om_dollar_mwh=1.0,
        ramp_rate_mw_min=50,
    ))

    return units


class GenerationFleet:
    """Container for all generation resources on the ERCOT grid."""

    def __init__(self, generators: list[Generator] | None = None) -> None:
        if generators is None:
            generators = _build_default_fleet()
        self.generators: dict[str, Generator] = {g.unit_id: g for g in generators}

    def total_capacity(self, fuel: FuelType | None = None) -> MW:
        gens = self.generators.values()
        if fuel is not None:
            gens = [g for g in gens if g.fuel_type == fuel]
        return MW(sum(float(g.capacity_mw) for g in gens))

    def available_capacity(self, fuel: FuelType | None = None) -> MW:
        gens = self.generators.values()
        if fuel is not None:
            gens = [g for g in gens if g.fuel_type == fuel]
        return MW(sum(float(g.available_capacity()) for g in gens))

    def by_node(self, node_id: str) -> list[Generator]:
        return [g for g in self.generators.values() if g.node_id == node_id]

    def by_fuel(self, fuel: FuelType) -> list[Generator]:
        return [g for g in self.generators.values() if g.fuel_type == fuel]

    def merit_order(self, gas_price: float = 3.0) -> list[Generator]:
        """Sort all online generators by marginal cost (merit order)."""
        online = [g for g in self.generators.values() if g.is_online]
        return sorted(online, key=lambda g: float(g.marginal_cost(gas_price)))

    def add_generator(self, gen: Generator) -> None:
        self.generators[gen.unit_id] = gen

    def remove_generator(self, unit_id: str) -> None:
        self.generators.pop(unit_id, None)

    def summary(self) -> dict[str, float]:
        result = {}
        for fuel in FuelType:
            cap = float(self.total_capacity(fuel))
            if cap > 0:
                result[fuel.name] = cap
        result["TOTAL"] = float(self.total_capacity())
        return result
