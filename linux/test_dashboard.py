import json
import tempfile
import unittest
from pathlib import Path

from dashboard import Runtime, discover, trace_summary


class DashboardTests(unittest.TestCase):
    def test_discovery_does_not_call_missing_repo_ready(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "RealmForge-XR").mkdir()
            projects = {item["name"]: item for item in discover(root)}
            self.assertEqual(projects["RealmForge"]["state"], "LOCAL")
            self.assertEqual(projects["RobotForge"]["state"], "NOT FOUND")

    def test_route_failure_is_preserved_with_trace(self):
        result = trace_summary({"status": "left_conservative_corridor",
                                "ground_truth_trace": [{"x": 0, "y": 1}, {"x": 2, "y": 3}]})
        self.assertEqual(result["verdict"], "left_conservative_corridor")
        self.assertEqual(result["points"], [[0, 1], [2, 3]])

    def test_restart_recovers_recorded_run_and_skips_incomplete_run(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            evidence = root / "first/scan/gazebo/execution.json"
            evidence.parent.mkdir(parents=True)
            evidence.write_text(json.dumps({
                "status": "left_conservative_corridor",
                "ground_truth_trace": [{"x": 1, "y": 2}],
            }))
            incomplete = root / "incomplete/scan/gazebo/execution.json"
            incomplete.parent.mkdir(parents=True)
            incomplete.write_text("{")
            run = Runtime(root, root).run
            self.assertEqual(run["state"], "RECORDED")
            self.assertEqual(run["verdict"], "left_conservative_corridor")
            self.assertEqual(run["evidence"], str(evidence))
            self.assertEqual(run["points"], [[1, 2]])
