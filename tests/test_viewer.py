from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from dpll import EventLog, load_config, simulate
from dpll.reporting import save_results
from dpll.viewer import read_metadata, run_directories


class ViewerTests(unittest.TestCase):
    def test_refresh_finds_completed_runs_and_ignores_staging(self):
        config = replace(load_config(), samples=12)
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            self.assertEqual(run_directories(root), {})
            first = save_results(simulate(config), root)
            self.assertEqual(list(run_directories(root)), [first.name])
            second = save_results(simulate(config, event_log=EventLog.TRANSACTIONS), root)
            staging = root / ".pending-123"
            staging.mkdir()
            for file in second.iterdir():
                (staging / file.name).touch()
            self.assertEqual(list(run_directories(root)), [second.name, first.name])

    def test_metadata_uses_the_selected_runs_configuration_and_samples(self):
        config = load_config()
        with TemporaryDirectory() as temporary:
            for count in (10, 20):
                ref = replace(config.reference, frequency_hz=config.reference.frequency_hz + count)
                result = simulate(replace(config, samples=count, reference=ref))
                run = save_results(result, Path(temporary))
                meta = read_metadata(run)
                self.assertEqual(meta["refs"], [sample.time_s for sample in result.trace])
                self.assertEqual(meta["period"], 1 / ref.frequency_hz)
                self.assertEqual(meta["count"], len(result.events))
                self.assertEqual({file.name for file in run.iterdir()},
                                 {"events.jsonl", "summary.json", "mode_transitions.csv", "trace.csv"})
