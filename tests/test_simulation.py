"""Integration tests for the ERCOT grid simulator."""

from datetime import datetime, timedelta

from ercot_sim.core.clock import SimulationClock
from ercot_sim.core.engine import SimulationConfig, SimulationEngine
from ercot_sim.core.types import Interval, FuelType, WeatherZone, LoadZone
from ercot_sim.demand.load_model import LoadModel
from ercot_sim.generation.fleet import GenerationFleet
from ercot_sim.generation.renewables import WindModel, SolarModel
from ercot_sim.grid.topology import build_ercot_topology
from ercot_sim.scenarios.builder import ScenarioBuilder
from ercot_sim.weather.simulator import WeatherSimulator


def test_clock_iteration():
    clock = SimulationClock(
        start=datetime(2025, 8, 15, 0, 0),
        end=datetime(2025, 8, 15, 1, 0),
        interval=Interval.FIFTEEN_MIN,
    )
    timestamps = list(clock.iter_intervals())
    assert len(timestamps) == 5  # 0:00, 0:15, 0:30, 0:45, 1:00
    assert timestamps[0] == datetime(2025, 8, 15, 0, 0)


def test_topology_builds():
    net = build_ercot_topology()
    assert len(net.nodes) >= 40
    assert len(net.lines) >= 40
    hubs = [n for n in net.nodes.values() if n.is_hub]
    assert len(hubs) >= 8


def test_fleet_capacity():
    fleet = GenerationFleet()
    total = float(fleet.total_capacity())
    assert total > 100_000  # >100 GW
    wind = float(fleet.total_capacity(FuelType.WIND))
    assert wind > 30_000
    solar = float(fleet.total_capacity(FuelType.SOLAR))
    assert solar > 15_000


def test_weather_generates():
    ws = WeatherSimulator(seed=123)
    ts = datetime(2025, 7, 15, 14, 0)
    conditions = ws.get_all_zones(ts)
    assert len(conditions) == len(WeatherZone)
    coast = conditions[WeatherZone.COAST]
    assert 60 < coast.temperature_f < 120
    assert coast.wind_speed_mph >= 0


def test_wind_model():
    wm = WindModel()
    from ercot_sim.core.types import WeatherConditions, MW
    weather = WeatherConditions(
        temperature_f=85, wind_speed_mph=20, cloud_cover_pct=30,
        humidity_pct=60, solar_irradiance_w_m2=0,
    )
    cf = wm.capacity_factor(weather, WeatherZone.FAR_WEST, datetime(2025, 3, 15, 12, 0))
    assert 0 < cf <= 1.0


def test_solar_model():
    sm = SolarModel()
    from ercot_sim.core.types import WeatherConditions, MW
    # Midday, clear sky
    weather = WeatherConditions(
        temperature_f=90, wind_speed_mph=5, cloud_cover_pct=10,
        humidity_pct=40, solar_irradiance_w_m2=900,
    )
    cf = sm.capacity_factor(weather, datetime(2025, 6, 21, 13, 0), latitude=31.0)
    assert cf > 0.3

    # Nighttime
    cf_night = sm.capacity_factor(weather, datetime(2025, 6, 21, 2, 0), latitude=31.0)
    assert cf_night == 0.0


def test_load_model():
    lm = LoadModel()
    from ercot_sim.core.types import WeatherConditions
    weather = {
        wz: WeatherConditions(
            temperature_f=100, wind_speed_mph=5, cloud_cover_pct=20,
            humidity_pct=50, solar_irradiance_w_m2=800,
        )
        for wz in WeatherZone
    }
    ts = datetime(2025, 8, 15, 15, 0)  # summer afternoon
    load = lm.system_load(ts, weather)
    assert load > 50_000  # should be high on hot summer afternoon


def test_power_flow():
    net = build_ercot_topology()
    # Set some generation and load
    for nid, node in net.nodes.items():
        node.generation_mw = 1000
        node.load_mw = 800
    net.solve_power_flow()
    # Check that flows computed
    has_flow = any(abs(float(l.flow_mw)) > 0 for l in net.lines.values())
    assert has_flow


def test_scenario_builder():
    scenario = (
        ScenarioBuilder("Test Scenario")
        .add_bess("Test BESS", "HOU_1", 500, 4)
        .add_solar("Test Solar", "WTX_6", 1000)
        .add_datacenter("Test DC", "NTX_5", 200)
        .set_gas_price(5.0)
        .build()
    )
    assert len(scenario.new_assets) == 3
    assert scenario.gas_price_override == 5.0


def test_full_simulation_hourly():
    """Run a short hourly simulation and verify results."""
    config = SimulationConfig(
        start=datetime(2025, 8, 15, 0, 0),
        end=datetime(2025, 8, 15, 6, 0),
        interval=Interval.HOURLY,
        gas_price=3.0,
    )
    engine = SimulationEngine(config)
    results = engine.run()
    assert len(results) == 7  # 0:00 through 6:00
    for r in results:
        assert r.system_load_mw > 0
        assert r.total_generation_mw > 0
        assert float(r.system_lambda) >= 0  # system lambda always non-negative


def test_simulation_with_scenario():
    """Run with a datacenter scenario."""
    scenario = (
        ScenarioBuilder("DC Test")
        .add_datacenter("Big DC", "HOU_1", 2000)
        .add_bess("Support BESS", "HOU_1", 500, 4)
        .build()
    )
    config = SimulationConfig(
        start=datetime(2025, 8, 15, 12, 0),
        end=datetime(2025, 8, 15, 14, 0),
        interval=Interval.HOURLY,
        gas_price=3.0,
        scenarios=[scenario],
    )
    engine = SimulationEngine(config)
    results = engine.run()
    assert len(results) >= 2
