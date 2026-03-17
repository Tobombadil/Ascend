"""Command-line interface for the ERCOT grid simulator."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta

from ercot_sim.core.engine import SimulationConfig, SimulationEngine, IntervalResult
from ercot_sim.core.types import Interval
from ercot_sim.scenarios.builder import ScenarioBuilder


def _print_interval(result: IntervalResult) -> None:
    """Print a single interval result."""
    ts = result.timestamp.strftime("%Y-%m-%d %H:%M")
    print(
        f"  {ts}  |  Load: {result.system_load_mw:>8.0f} MW  |  "
        f"Wind: {result.wind_generation_mw:>7.0f}  Solar: {result.solar_generation_mw:>7.0f}  "
        f"Thermal: {result.thermal_generation_mw:>7.0f}  |  "
        f"LMP: ${float(result.avg_lmp):>7.2f}  "
        f"(${float(result.min_lmp):>.0f}-${float(result.max_lmp):>.0f})  |  "
        f"Cong: {result.congested_lines}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ERCOT Grid Simulator — Energy Price Prediction",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Examples:
  ercot-sim --hours 24 --gas-price 3.5
  ercot-sim --start 2025-08-15T00:00 --end 2025-08-16T00:00 --interval hourly
  ercot-sim --scenario datacenter --hours 48
        """,
    )
    parser.add_argument("--start", type=str, default=None, help="Start datetime (ISO format)")
    parser.add_argument("--end", type=str, default=None, help="End datetime (ISO format)")
    parser.add_argument("--hours", type=int, default=24, help="Simulation hours (default: 24)")
    parser.add_argument("--interval", choices=["5min", "15min", "hourly"], default="hourly")
    parser.add_argument("--gas-price", type=float, default=3.0, help="Natural gas price $/MMBtu")
    parser.add_argument("--weather-seed", type=int, default=42, help="Weather RNG seed")
    parser.add_argument(
        "--scenario",
        choices=["none", "datacenter", "solar_boom", "bess_expansion", "winter_storm", "gas_spike"],
        default="none",
        help="Predefined scenario to apply",
    )
    parser.add_argument("--quiet", action="store_true", help="Only show summary")

    args = parser.parse_args()

    # Parse times
    if args.start:
        start = datetime.fromisoformat(args.start)
    else:
        start = datetime(2025, 8, 15, 0, 0)  # default: summer day

    if args.end:
        end = datetime.fromisoformat(args.end)
    else:
        end = start + timedelta(hours=args.hours)

    interval_map = {"5min": Interval.FIVE_MIN, "15min": Interval.FIFTEEN_MIN, "hourly": Interval.HOURLY}
    interval = interval_map[args.interval]

    # Build scenario
    scenarios = []
    if args.scenario == "datacenter":
        scenarios.append(
            ScenarioBuilder("Datacenter Expansion")
            .description("5 GW of new data center load across major hubs")
            .add_datacenter("Hyperscale DC Houston", "HOU_1", 1500)
            .add_datacenter("Hyperscale DC Dallas", "NTX_5", 1500)
            .add_datacenter("AI Cluster West TX", "WTX_4", 1000)
            .add_datacenter("Cloud Hub Austin", "AUS_1", 500)
            .add_datacenter("Edge DC San Antonio", "CPS_1", 500)
            .build()
        )
    elif args.scenario == "solar_boom":
        scenarios.append(
            ScenarioBuilder("Solar Boom")
            .description("15 GW of new utility-scale solar in West Texas")
            .add_solar("Pecos Mega Solar", "WTX_6", 5000)
            .add_solar("Permian Solar II", "WTX_2", 3000)
            .add_solar("CREZ Solar Farm", "CREZ_2", 3000)
            .add_solar("McCamey Solar II", "WTX_3", 2000)
            .add_solar("Midland Solar", "WTX_4", 2000)
            .build()
        )
    elif args.scenario == "bess_expansion":
        scenarios.append(
            ScenarioBuilder("BESS Expansion")
            .description("10 GW / 40 GWh of new battery storage")
            .add_bess("Mega BESS Houston", "HOU_1", 2000, 4)
            .add_bess("Mega BESS Dallas", "NTX_1", 2000, 4)
            .add_bess("BESS West TX", "WTX_1", 2000, 4)
            .add_bess("BESS CREZ", "CREZ_2", 2000, 4)
            .add_bess("BESS South TX", "STX_1", 2000, 4)
            .build()
        )
    elif args.scenario == "gas_spike":
        scenarios.append(
            ScenarioBuilder("Gas Price Spike")
            .description("Natural gas price doubles to $6/MMBtu")
            .set_gas_price(6.0)
            .build()
        )

    gas_price = args.gas_price
    if args.scenario == "gas_spike":
        gas_price = 6.0

    config = SimulationConfig(
        start=start,
        end=end,
        interval=interval,
        gas_price=gas_price,
        weather_seed=args.weather_seed,
        scenarios=scenarios,
    )

    print("=" * 90)
    print("  ERCOT Grid Simulator")
    print("=" * 90)
    print(f"  Period:   {start} to {end}")
    print(f"  Interval: {args.interval}")
    print(f"  Gas:      ${gas_price:.2f}/MMBtu")
    if scenarios:
        for s in scenarios:
            print(f"  Scenario: {s.name} — {s.description}")
    print("=" * 90)

    engine = SimulationEngine(config)

    # Print fleet summary
    fleet_summary = engine.fleet.summary()
    print("\n  Generation Fleet (nameplate MW):")
    for fuel, cap in fleet_summary.items():
        print(f"    {fuel:>20s}: {cap:>10,.0f} MW")

    if not args.quiet:
        print(f"\n  {'Timestamp':>18s}  |  {'Load':>10s}  |  "
              f"{'Wind':>7s}  {'Solar':>7s}  {'Thermal':>7s}  |  "
              f"{'Avg LMP':>10s}  {'Range':>12s}  |  Cong")
        print("  " + "-" * 86)

        engine.on_interval(_print_interval)

    print("\n  Running simulation...")
    results = engine.run()

    # Summary
    summary = engine.summary()
    print("\n" + "=" * 90)
    print("  SIMULATION SUMMARY")
    print("=" * 90)
    print(f"  Intervals simulated: {summary['intervals']}")
    print(f"  Time range:          {summary['time_range']}")
    print(f"  Fleet capacity:      {summary['fleet_capacity_mw']:>10,.0f} MW")
    print(f"  Avg system load:     {summary['avg_system_load_mw']:>10,.0f} MW")
    print(f"  Peak system load:    {summary['peak_system_load_mw']:>10,.0f} MW")
    print(f"  Min system load:     {summary['min_system_load_mw']:>10,.0f} MW")
    print(f"  Avg LMP:             ${summary['avg_lmp']:>9.2f}/MWh")
    print(f"  Max LMP:             ${summary['max_lmp']:>9.2f}/MWh")
    print(f"  Min LMP:             ${summary['min_lmp']:>9.2f}/MWh")
    print(f"  Avg wind gen:        {summary['avg_wind_mw']:>10,.0f} MW")
    print(f"  Avg solar gen:       {summary['avg_solar_mw']:>10,.0f} MW")
    print("=" * 90)


if __name__ == "__main__":
    main()
