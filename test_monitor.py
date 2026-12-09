import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parent


class WatchTest(unittest.TestCase):
    def test_running_cli_recovers_after_partial_input(self):
        fixture = json.loads((ROOT / "fixtures/skew-and-gaps.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source, output = base / "observations.json", base / "report.json"
            with (base / "monitor.log").open("w+") as log:
                proc = subprocess.Popen([sys.executable, ROOT / "telemetry_reconcile.py", source,
                                         "--watch-output", output, "--poll-ms", "15", "--max-reports", "2"],
                                        stdout=log, stderr=subprocess.STDOUT)
                try:
                    def poll(condition):
                        cutoff = time.monotonic() + 4
                        while time.monotonic() < cutoff:
                            if condition():
                                return
                            time.sleep(0.02)
                        self.fail((base / "monitor.log").read_text())

                    def publish(data):
                        pending = base / "incoming.tmp"
                        pending.write_text(json.dumps(data))
                        os.replace(pending, source)

                    poll(lambda: "Waiting for valid observation" in (base / "monitor.log").read_text())
                    publish(fixture)
                    poll(output.exists)
                    previous_bytes = output.read_bytes()
                    self.assertEqual(json.loads(previous_bytes)["gate"], "blocked")

                    source.write_text('{"start":')
                    poll(lambda: (base / "monitor.log").read_text().count("Waiting for valid observation") >= 2)
                    self.assertEqual(previous_bytes, output.read_bytes())
                    self.assertIsNone(proc.poll())

                    fixture["end"] = "2026-01-01T12:01:00Z"
                    fixture["aggregates"] = fixture["aggregates"][:1]
                    publish(fixture)
                    self.assertEqual(proc.wait(timeout=4), 0)
                    self.assertEqual(json.loads(output.read_bytes())["gate"], "pass")
                    self.assertEqual((base / "monitor.log").read_text().count("refreshed"), 2)
                    self.assertEqual(list(base.glob(".report.json.*")), [])
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=4)

    def test_same_input_and_output_path_is_rejected(self):
        process = subprocess.run([sys.executable, ROOT / "telemetry_reconcile.py", "same.json",
                                  "--watch-output", "same.json"], capture_output=True, text=True, timeout=4)
        self.assertEqual(process.returncode, 2)
        self.assertIn("different files", process.stderr)


if __name__ == "__main__":
    unittest.main()
