"""Save the data and summary of one DPLL run."""

from collections.abc import Iterable
from csv import DictWriter
from dataclasses import asdict, fields
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .recorder import ModeTransition, ReferenceSample
from .results import SimulationResult


def _write_csv(path: Path, headers: list[str], rows: Iterable[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = DictWriter(file, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def save_results(result: SimulationResult, directory: Path) -> Path:
    """Publish one complete run in a fresh child directory and return its path."""
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory, prefix=".pending-") as temporary:
        staging = Path(temporary)
        run_name = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + staging.name.removeprefix(".pending-")
        _write_tables(result, staging)
        summary = {
            "run_id": run_name,
            "event_log": result.event_log,
            "config": asdict(result.config),
            "target_hz": result.config.target_hz,
            "metrics": asdict(result.metrics),
            "reference_samples": len(result.trace),
            "recorded_events": len(result.events),
            "files": sorted(["summary.json", *(p.name for p in staging.iterdir())]),
        }
        (staging / "summary.json").write_text(
            json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8",
        )
        run_directory = directory / run_name
        staging.rename(run_directory)
    return run_directory


def _write_tables(result: SimulationResult, directory: Path) -> None:
    _write_csv(
        directory / "trace.csv",
        [field.name for field in fields(ReferenceSample)],
        (asdict(sample) for sample in result.trace),
    )
    _write_csv(
        directory / "mode_transitions.csv",
        [field.name for field in fields(ModeTransition)],
        (asdict(transition) for transition in result.mode_transitions),
    )
    with (directory / "events.jsonl").open("w", encoding="utf-8") as file:
        for event in result.events:
            row = {"type": event.kind, **asdict(event)}
            file.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")
