"""Build a representative ERCOT grid topology.

ERCOT has ~10,000+ resource nodes.  This module builds a simplified but
representative topology with ~50 nodes covering the major generation
hubs and load centres connected by key 345 kV / 138 kV corridors.

Each node is placed in the correct ERCOT load zone and weather zone so
the simulation captures inter-zonal congestion and weather-driven effects.
"""

from __future__ import annotations

from ercot_sim.core.types import MW, LoadZone, WeatherZone
from ercot_sim.grid.network import TransmissionLine, TransmissionNetwork
from ercot_sim.grid.node import Node


def _node(
    nid: str,
    name: str,
    lz: LoadZone,
    wz: WeatherZone,
    lat: float = 0.0,
    lon: float = 0.0,
    hub: bool = False,
) -> Node:
    return Node(
        node_id=nid,
        name=name,
        load_zone=lz,
        weather_zone=wz,
        latitude=lat,
        longitude=lon,
        is_hub=hub,
    )


def _line(
    lid: str,
    fr: str,
    to: str,
    cap: float,
    x: float,
    r: float = 0.001,
    miles: float = 0.0,
) -> TransmissionLine:
    return TransmissionLine(
        line_id=lid,
        from_node_id=fr,
        to_node_id=to,
        capacity_mw=MW(cap),
        reactance_pu=x,
        resistance_pu=r,
        length_miles=miles,
    )


def build_ercot_topology() -> TransmissionNetwork:
    """Construct the simplified ERCOT network.

    Returns a fully wired TransmissionNetwork ready for power-flow analysis.
    """
    net = TransmissionNetwork()

    # ---- Nodes ----
    # Houston area (LZ_HOUSTON / Coast)
    nodes = [
        _node("HOU_1", "Houston Energy Hub", LoadZone.LZ_HOUSTON, WeatherZone.COAST, 29.76, -95.37, hub=True),
        _node("HOU_2", "WA Parish Gen", LoadZone.LZ_HOUSTON, WeatherZone.COAST, 29.48, -95.63),
        _node("HOU_3", "Cedar Bayou Gen", LoadZone.LZ_HOUSTON, WeatherZone.COAST, 29.77, -94.93),
        _node("HOU_4", "Texas City Industrial", LoadZone.LZ_HOUSTON, WeatherZone.COAST, 29.38, -94.90),
        _node("HOU_5", "STP Nuclear", LoadZone.LZ_HOUSTON, WeatherZone.COAST, 28.80, -96.05),
        _node("HOU_6", "Freeport LNG/Industrial", LoadZone.LZ_HOUSTON, WeatherZone.COAST, 28.95, -95.36),

        # North / Dallas-Fort Worth (LZ_NORTH / North Central)
        _node("NTX_1", "North Texas Hub", LoadZone.LZ_NORTH, WeatherZone.NORTH_CENTRAL, 32.78, -96.80, hub=True),
        _node("NTX_2", "Midlothian Gen", LoadZone.LZ_NORTH, WeatherZone.NORTH_CENTRAL, 32.48, -96.99),
        _node("NTX_3", "Comanche Peak Nuclear", LoadZone.LZ_NORTH, WeatherZone.NORTH_CENTRAL, 32.30, -97.79),
        _node("NTX_4", "Forney Gen", LoadZone.LZ_NORTH, WeatherZone.NORTH_CENTRAL, 32.75, -96.44),
        _node("NTX_5", "DFW Load Center", LoadZone.LZ_NORTH, WeatherZone.NORTH_CENTRAL, 32.90, -97.04),
        _node("NTX_6", "Collin County Load", LoadZone.LZ_NORTH, WeatherZone.NORTH, 33.20, -96.80),

        # West Texas (LZ_WEST / Far West + West)
        _node("WTX_1", "West Hub", LoadZone.LZ_WEST, WeatherZone.FAR_WEST, 31.95, -102.08, hub=True),
        _node("WTX_2", "Permian Basin Wind", LoadZone.LZ_WEST, WeatherZone.FAR_WEST, 31.50, -103.00),
        _node("WTX_3", "McCamey Wind Corridor", LoadZone.LZ_WEST, WeatherZone.WEST, 31.13, -102.22),
        _node("WTX_4", "Odessa/Midland Load", LoadZone.LZ_WEST, WeatherZone.FAR_WEST, 31.85, -102.35),
        _node("WTX_5", "Guadalupe Mtn Wind", LoadZone.LZ_WEST, WeatherZone.FAR_WEST, 31.90, -104.85),
        _node("WTX_6", "Pecos Solar Hub", LoadZone.LZ_WEST, WeatherZone.FAR_WEST, 31.42, -103.49),

        # South Texas (LZ_SOUTH / Southern)
        _node("STX_1", "South Hub", LoadZone.LZ_SOUTH, WeatherZone.SOUTHERN, 27.80, -97.40, hub=True),
        _node("STX_2", "Corpus Christi Gen", LoadZone.LZ_SOUTH, WeatherZone.SOUTHERN, 27.80, -97.40),
        _node("STX_3", "Rio Grande Valley", LoadZone.LZ_SOUTH, WeatherZone.SOUTHERN, 26.20, -98.23),
        _node("STX_4", "Laredo Load", LoadZone.LZ_SOUTH, WeatherZone.SOUTHERN, 27.51, -99.51),
        _node("STX_5", "Kenedy Wind Farm", LoadZone.LZ_SOUTH, WeatherZone.SOUTHERN, 27.20, -97.85),

        # San Antonio / CPS Energy (LZ_CPS / South Central)
        _node("CPS_1", "CPS Hub", LoadZone.LZ_CPS, WeatherZone.SOUTH_CENTRAL, 29.42, -98.49, hub=True),
        _node("CPS_2", "Braunig/Calaveras Gen", LoadZone.LZ_CPS, WeatherZone.SOUTH_CENTRAL, 29.30, -98.38),
        _node("CPS_3", "Spruce Gen", LoadZone.LZ_CPS, WeatherZone.SOUTH_CENTRAL, 29.32, -98.62),

        # Austin / LCRA (LZ_LCRA / South Central)
        _node("AUS_1", "Austin Hub", LoadZone.LZ_LCRA, WeatherZone.SOUTH_CENTRAL, 30.27, -97.74, hub=True),
        _node("AUS_2", "Decker Gen", LoadZone.LZ_LCRA, WeatherZone.SOUTH_CENTRAL, 30.34, -97.62),
        _node("AUS_3", "Sand Hill Gen", LoadZone.LZ_LCRA, WeatherZone.SOUTH_CENTRAL, 30.15, -97.83),

        # Rayburn / East Texas (LZ_RAYBN / East)
        _node("ETX_1", "East Texas Hub", LoadZone.LZ_RAYBN, WeatherZone.EAST, 32.35, -95.30, hub=True),
        _node("ETX_2", "Martin Lake Gen", LoadZone.LZ_RAYBN, WeatherZone.EAST, 32.26, -94.57),
        _node("ETX_3", "Pirkey Gen", LoadZone.LZ_RAYBN, WeatherZone.EAST, 32.58, -94.43),

        # AEN / North (LZ_AEN / North)
        _node("AEN_1", "AEN Hub", LoadZone.LZ_AEN, WeatherZone.NORTH, 33.40, -96.60, hub=True),
        _node("AEN_2", "North Texas Wind", LoadZone.LZ_AEN, WeatherZone.NORTH, 33.80, -97.30),

        # Panhandle / major wind region (mapped to LZ_WEST / North)
        _node("PAN_1", "Panhandle Wind Hub", LoadZone.LZ_WEST, WeatherZone.NORTH, 35.20, -101.83, hub=True),
        _node("PAN_2", "Panhandle Wind South", LoadZone.LZ_WEST, WeatherZone.NORTH, 34.50, -101.00),

        # Central Texas (corridor between Austin and DFW)
        _node("CTX_1", "Waco Corridor", LoadZone.LZ_NORTH, WeatherZone.NORTH_CENTRAL, 31.55, -97.15),
        _node("CTX_2", "Temple/Killeen", LoadZone.LZ_NORTH, WeatherZone.NORTH_CENTRAL, 31.10, -97.35),

        # CREZ corridor nodes (wind export)
        _node("CREZ_1", "CREZ North", LoadZone.LZ_WEST, WeatherZone.WEST, 32.50, -100.50),
        _node("CREZ_2", "CREZ Central", LoadZone.LZ_WEST, WeatherZone.WEST, 31.80, -100.00),
        _node("CREZ_3", "CREZ South", LoadZone.LZ_WEST, WeatherZone.WEST, 31.20, -100.30),
    ]

    for node in nodes:
        net.add_node(node)

    # ---- Transmission Lines (345 kV backbone + key 138 kV) ----
    lines = [
        # Houston internal
        _line("L_HOU_12", "HOU_1", "HOU_2", 3500, 0.02, 0.002, 30),
        _line("L_HOU_13", "HOU_1", "HOU_3", 3000, 0.025, 0.002, 40),
        _line("L_HOU_14", "HOU_1", "HOU_4", 2500, 0.03, 0.003, 45),
        _line("L_HOU_15", "HOU_1", "HOU_5", 2000, 0.04, 0.004, 100),
        _line("L_HOU_16", "HOU_1", "HOU_6", 2000, 0.035, 0.003, 60),

        # North Texas internal
        _line("L_NTX_12", "NTX_1", "NTX_2", 3000, 0.02, 0.002, 25),
        _line("L_NTX_13", "NTX_1", "NTX_3", 2500, 0.03, 0.003, 70),
        _line("L_NTX_14", "NTX_1", "NTX_4", 2500, 0.02, 0.002, 20),
        _line("L_NTX_15", "NTX_1", "NTX_5", 4000, 0.015, 0.001, 15),
        _line("L_NTX_16", "NTX_1", "NTX_6", 2000, 0.025, 0.002, 35),

        # West Texas internal
        _line("L_WTX_12", "WTX_1", "WTX_2", 2000, 0.03, 0.003, 60),
        _line("L_WTX_13", "WTX_1", "WTX_3", 2000, 0.035, 0.003, 55),
        _line("L_WTX_14", "WTX_1", "WTX_4", 1500, 0.025, 0.002, 20),
        _line("L_WTX_15", "WTX_1", "WTX_5", 1000, 0.06, 0.005, 180),
        _line("L_WTX_16", "WTX_1", "WTX_6", 1500, 0.04, 0.003, 90),

        # South Texas internal
        _line("L_STX_12", "STX_1", "STX_2", 2000, 0.02, 0.002, 10),
        _line("L_STX_13", "STX_1", "STX_3", 1500, 0.06, 0.005, 120),
        _line("L_STX_14", "STX_1", "STX_4", 1000, 0.07, 0.006, 150),
        _line("L_STX_15", "STX_1", "STX_5", 1500, 0.04, 0.003, 50),

        # CPS internal
        _line("L_CPS_12", "CPS_1", "CPS_2", 2000, 0.015, 0.001, 10),
        _line("L_CPS_13", "CPS_1", "CPS_3", 2000, 0.015, 0.001, 15),

        # Austin internal
        _line("L_AUS_12", "AUS_1", "AUS_2", 1500, 0.02, 0.002, 10),
        _line("L_AUS_13", "AUS_1", "AUS_3", 1500, 0.02, 0.002, 12),

        # East Texas internal
        _line("L_ETX_12", "ETX_1", "ETX_2", 1500, 0.04, 0.003, 60),
        _line("L_ETX_13", "ETX_1", "ETX_3", 1200, 0.05, 0.004, 80),

        # AEN internal
        _line("L_AEN_12", "AEN_1", "AEN_2", 1500, 0.035, 0.003, 50),

        # Panhandle internal
        _line("L_PAN_12", "PAN_1", "PAN_2", 2000, 0.04, 0.003, 60),

        # === Inter-zonal backbone (key congestion corridors) ===

        # West-to-North (CREZ export corridor — historically congested)
        _line("L_WTX_CREZ1", "WTX_1", "CREZ_2", 3000, 0.04, 0.003, 80),
        _line("L_CREZ_12", "CREZ_1", "CREZ_2", 3000, 0.03, 0.002, 50),
        _line("L_CREZ_23", "CREZ_2", "CREZ_3", 2500, 0.03, 0.002, 45),
        _line("L_CREZ_N", "CREZ_1", "CTX_1", 3500, 0.05, 0.004, 150),
        _line("L_WTX_PAN", "WTX_1", "PAN_1", 2000, 0.08, 0.006, 250),
        _line("L_PAN_AEN", "PAN_1", "AEN_1", 2000, 0.09, 0.007, 280),

        # North-South corridor
        _line("L_NTX_CTX1", "NTX_1", "CTX_1", 4500, 0.04, 0.003, 100),
        _line("L_CTX_12", "CTX_1", "CTX_2", 3500, 0.02, 0.002, 30),
        _line("L_CTX_AUS", "CTX_2", "AUS_1", 3000, 0.03, 0.002, 50),
        _line("L_AUS_CPS", "AUS_1", "CPS_1", 3000, 0.03, 0.002, 60),
        _line("L_CPS_STX", "CPS_1", "STX_1", 2500, 0.05, 0.004, 140),

        # Houston to North / Austin / South
        _line("L_HOU_NTX", "HOU_1", "NTX_1", 4000, 0.06, 0.005, 240),
        _line("L_HOU_AUS", "HOU_1", "AUS_1", 3000, 0.05, 0.004, 160),
        _line("L_HOU_STX", "HOU_1", "STX_1", 2000, 0.06, 0.005, 200),
        _line("L_HOU_ETX", "HOU_1", "ETX_1", 2500, 0.06, 0.005, 200),

        # East to North
        _line("L_ETX_NTX", "ETX_1", "NTX_1", 2500, 0.05, 0.004, 120),
        _line("L_AEN_NTX", "AEN_1", "NTX_1", 2000, 0.03, 0.002, 50),

        # West to South (via CREZ south)
        _line("L_CREZ_CPS", "CREZ_3", "CPS_1", 2000, 0.06, 0.005, 180),
    ]

    for line in lines:
        net.add_line(line)

    # Slack bus = Houston hub (largest load center)
    net.set_slack("HOU_1")

    return net
