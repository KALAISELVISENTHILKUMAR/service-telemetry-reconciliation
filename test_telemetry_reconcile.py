import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
FIXTURE = ROOT / "fixtures/skew-and-gaps.json"


class TelemetryCliTest(unittest.TestCase):
    def cli(self, path, *args):
        process = subprocess.run([sys.executable, ROOT / "telemetry_reconcile.py", path, *args],
                                 text=True, capture_output=True, check=False)
        return process, json.loads(process.stdout) if process.stdout else None

    def custom(self, change, *args):
        scenario = json.loads(FIXTURE.read_text())
        change(scenario)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "scenario.json"
            path.write_text(json.dumps(scenario))
            return self.cli(path, *args)

    def test_all_fixture_states_and_gate(self):
        run, report = self.cli(FIXTURE, "--gate")
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(report["gate"], "blocked")
        self.assertEqual([w["state"] for w in report["windows"]],
                         ["healthy_signal", "suspected_outage", "telemetry_gap", "source_conflict", "no_traffic"])
        self.assertEqual([w["confidence"] for w in report["windows"]], ["high", "high", "low", "low", "low"])
        self.assertEqual((report["duplicate_traces"], report["excluded_traces"]), (1, 1))
        self.assertEqual(report["windows"][0]["sample"], {"errors": 0, "requests": 2})
        self.assertEqual(report["windows"][1]["sample"], {"errors": 2, "requests": 2})
        self.assertIsNone(report["windows"][2]["aggregate"])

    def test_healthy_window_passes_gate(self):
        def change(data):
            data["end"] = "2026-01-01T12:01:00Z"
            data["aggregates"] = data["aggregates"][:1]
        run, report = self.custom(change, "--gate")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(report["gate"], "pass")

    def test_insufficient_samples_not_a_confirmed_outage(self):
        run, report = self.custom(lambda data: data.update(min_samples=3))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(report["windows"][1]["state"], "telemetry_gap")
        self.assertIn("floor", report["windows"][1]["why"])

    def test_impossible_trace_subset_conflict_explained(self):
        def change(data):
            data["aggregates"][1]["errors"] = 1
        run, report = self.custom(change)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(report["windows"][1]["state"], "source_conflict")
        self.assertIn("subset", report["windows"][1]["why"])

    def test_conflicting_trace_ids_rejected(self):
        def change(data):
            data["traces"][2]["outcome"] = "error"
        run, report = self.custom(change)
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertIsNone(report)
        self.assertIn("conflicting reports", run.stderr)

    def test_non_utc_date_and_misaligned_buckets_rejected(self):
        for value, expected in (("2026-01-01T12:00:00+00:00", "UTC timestamps"),
                                ("2026-01-01T12:00:01Z", "window boundary")):
            with self.subTest(value=value):
                def change(data):
                    data["aggregates"][0]["at"] = value
                run, report = self.custom(change)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIsNone(report)
                self.assertIn(expected, run.stderr)


if __name__ == "__main__":
    unittest.main()
