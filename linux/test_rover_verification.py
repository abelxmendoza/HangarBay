import json
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET
from rover_verification import evaluate, nearest_range, world_file

SCENE = json.loads(Path(__file__).with_name("scenario.json").read_text())


class VerificationTests(unittest.TestCase):
    def evaluate(self, case, xs, reason):
        poses = [[index * 0.05, x, 0] for index, x in enumerate(xs + [xs[-1]] * 15)]
        return evaluate(SCENE, case, poses, 20, reason)

    def test_clear_requires_goal(self):
        self.assertEqual(self.evaluate("clear", [0, .3, .65, .70, .70, .70, .70], "route_complete")["verdict"], "PASS")
        self.assertEqual(self.evaluate("clear", [0, .2, .2, .2, .2], "route_complete")["verdict"], "FAIL")

    def test_blocked_requires_range_stop_and_clearance(self):
        xs = [0, .31, .37, .37, .37, .37, .37]
        self.assertEqual(self.evaluate("blocked", xs, "range_stop")["verdict"], "PASS")
        self.assertEqual(self.evaluate("blocked", xs, "sensor_timeout")["verdict"], "FAIL")
        self.assertEqual(self.evaluate("blocked", [0, .77, .37, .37, .37, .37, .37], "range_stop")["verdict"], "FAIL")

    def test_no_evidence_cannot_pass(self):
        self.assertEqual(evaluate(SCENE, "blocked", [], 0, "range_stop")["verdict"], "FAIL")

    def test_only_obstacle_pose_changes_between_worlds(self):
        clear = ET.fromstring(world_file(SCENE, "clear"))
        blocked = ET.fromstring(world_file(SCENE, "blocked"))
        clear_pose = clear.find(".//model[@name='obstacle']/pose")
        blocked_pose = blocked.find(".//model[@name='obstacle']/pose")
        self.assertNotEqual(clear_pose.text, blocked_pose.text)
        clear_pose.text = blocked_pose.text
        self.assertEqual(ET.tostring(clear), ET.tostring(blocked))

    def test_range_below_sensor_minimum_is_treated_as_near(self):
        self.assertEqual(nearest_range([float("nan"), float("-inf"), 1.0]), 0.0)
        self.assertEqual(nearest_range([float("inf")]), float("inf"))
        self.assertIsNone(nearest_range([float("nan")]))
