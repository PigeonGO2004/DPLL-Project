"""Command-line entry point for one configured DPLL1 run."""

from argparse import ArgumentParser
from dataclasses import replace
from pathlib import Path

from .config import load_config
from .recorder import EventLog
from .reporting import save_results
from .simulation import simulate


def main() -> int:
    parser = ArgumentParser(description="Simulate the nonlinear DPLL1 transient.")
    parser.add_argument("--config", type=Path, help="Complete TOML model configuration.")
    parser.add_argument("--samples", type=int, help="Override the number of reference samples.")
    parser.add_argument("--events", choices=list(EventLog), default=EventLog.TRANSACTIONS)
    parser.add_argument("--output", type=Path, default=Path("results"), help="Parent directory for new runs.")
    args = parser.parse_args()

    try:
        config = load_config(args.config)
        if args.samples is not None:
            config = replace(config, samples=args.samples)
        result = simulate(config, event_log=EventLog(args.events))
        run_directory = save_results(result, args.output)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        parser.exit(2, f"DPLL1: {error}\n")

    print(f"{len(result.trace):,} reference samples, {len(result.events):,} recorded events")
    print(f"Locked at end: {result.metrics.locked_at_end}")
    if result.metrics.final_stable_start_s is not None:
        print(f"Final stable interval starts at {result.metrics.final_stable_start_s * 1e6:.3f} us")
    if result.metrics.final_lock_confirmed_s is not None:
        print(f"Final lock confirmed at {result.metrics.final_lock_confirmed_s * 1e6:.3f} us")
    if result.metrics.locked_mean_frequency_hz is not None:
        print(f"Locked mean DCO frequency: {result.metrics.locked_mean_frequency_hz:.3f} Hz")
    print(f"Results: {run_directory.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
