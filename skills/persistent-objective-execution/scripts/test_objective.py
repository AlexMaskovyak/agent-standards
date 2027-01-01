import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("objective.py")


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "plan.json"
        self.plan = {
            "objective": "Move files", "constraints": ["Preserve behavior"],
            "acceptance": ["Build passes"], "base_revision": "base",
            "tasks": [
                {"id": "inventory", "goal": "Inventory", "checks": ["Count"], "depends_on": []},
                {"id": "move", "goal": "Move", "checks": ["Build"], "depends_on": ["inventory"]},
                {"id": "independent", "goal": "Check docs", "checks": ["Lint"], "depends_on": []},
            ],
        }
        self.write()

    def write(self):
        self.path.write_text(json.dumps(self.plan))

    def call(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.path), *args],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return json.loads(result.stdout) if ok else result.stderr

    def test_dependency_and_resume(self):
        self.assertEqual(self.call("next")["state"], "paused")
        self.call("begin", "--max-starts", "2")
        self.call("start", "move", ok=False)
        self.call("start", "inventory")
        self.call("start", "inventory", ok=False)
        self.call("end", "--reason", "stop", ok=False)
        self.call("done", "inventory", "--evidence", "count exit 0")
        self.call("start", "move")
        self.call("pause", "move", "--evidence", "partial diff saved")
        self.assertEqual(self.call("next")["state"], "paused")
        self.call("end", "--reason", "budget")
        self.call("begin")
        self.assertEqual(self.call("next")["task"]["id"], "move")
        self.call("start", "move")
        self.call("done", "move", "--evidence", "build exit 0")
        self.call("start", "independent")
        self.assertEqual(self.call("done", "independent", "--evidence", "lint exit 0")["state"],
                         "complete")
        self.call("end", "--reason", "complete")
        self.assertEqual(len(json.loads(self.path.read_text())["runs"]), 2)

    def test_retry_exhaustion_does_not_unlock_dependency(self):
        self.call("begin")
        for _ in range(2):
            self.call("start", "inventory")
            self.call("retry", "inventory", "--evidence", "classification failed")
        self.assertEqual(self.call("next")["task"]["id"], "independent")
        self.call("start", "independent")
        self.call("done", "independent", "--evidence", "lint exit 0")
        self.call("end", "--reason", "attempts")
        self.call("begin")
        self.assertEqual(self.call("next")["state"], "blocked")

    def test_expired_session_and_unverified_completion(self):
        self.call("begin")
        self.assertIn("end prior run", self.call("begin", ok=False))
        self.call("done", "inventory", "--evidence", "fake", ok=False)
        self.call("start", "inventory")
        self.call("done", "inventory", "--evidence", " ", ok=False)
        self.call("pause", "inventory", "--evidence", "interrupted")
        self.plan = json.loads(self.path.read_text())
        self.plan["session"]["deadline"] = time.time() - 1
        self.write()
        self.assertEqual(self.call("next")["state"], "paused")
        self.call("start", "inventory", ok=False)

    def test_invalid_plan_rejected(self):
        self.plan["tasks"][0]["depends_on"] = ["move"]
        self.write()
        self.assertIn("cycle", self.call("status", ok=False))
        self.plan["tasks"][0]["depends_on"] = ["unknown"]
        self.write()
        self.assertIn("unknown dependency", self.call("status", ok=False))


if __name__ == "__main__":
    unittest.main()
