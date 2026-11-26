#!/usr/bin/env python3
"""Run a synthetic rover acceptance test in Gazebo Harmonic."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
import threading
import time
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile


HERE = Path(__file__).resolve().parent
CASES = ("clear", "blocked")


def evaluate(scene, case, poses, range_samples, stop_reason):
    """Score sampled simulator ground truth independently of the controller."""
    ox, oy = scene[f"{case}_obstacle_xy_m"]
    sx, sy, _ = scene["obstacle_size_m"]
    radius = scene["rover_radius_m"]
    clearance = min((
        math.hypot(max(0, abs(x - ox) - sx / 2), max(0, abs(y - oy) - sy / 2)) - radius
        for _, x, y in poses
    ), default=None)
    end = poses[-1] if poses else None
    tail = [x for t, x, _ in poses if end and t >= end[0] - 0.6]
    settled = (len(tail) >= 5 and max(tail) - min(tail) <= 0.015)
    expected_reason = "route_complete" if case == "clear" else "range_stop"
    checks = {
        "sensor_and_pose_evidence": range_samples >= 10 and len(poses) >= 10,
        "expected_stop_reason": stop_reason == expected_reason,
        "settled": settled,
        "minimum_sampled_clearance": clearance is not None and clearance >= scene["minimum_clearance_m"],
        "route_progress": bool(end and (end[1] >= scene["goal_x_m"] if case == "clear"
                                         else 0.1 <= end[1] < scene["goal_x_m"])),
    }
    return {
        "case": case, "verdict": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks, "minimum_sampled_clearance_m": clearance,
        "final_x_m": end[1] if end else None, "stop_reason": stop_reason,
        "range_samples": range_samples, "pose_samples": len(poses),
    }


def box(name, size, color):
    size = " ".join(map(str, size))
    return f"""
    <collision name="{name}"><geometry><box><size>{size}</size></box></geometry></collision>
    <visual name="{name}"><geometry><box><size>{size}</size></box></geometry>
      <material><ambient>{color}</ambient><diffuse>{color}</diffuse></material></visual>"""


def world_file(scene, case):
    x, y = scene[f"{case}_obstacle_xy_m"]
    obstacle = scene["obstacle_size_m"]
    wheels = []
    for side, offset in (("left", 0.10), ("right", -0.10)):
        for end, along in (("front", 0.075), ("rear", -0.075)):
            name = f"{side}_{end}"
            shape = "<geometry><cylinder><radius>0.05</radius><length>0.03</length></cylinder></geometry>"
            wheels.append(f"""
      <link name="{name}"><pose>{along} {offset} 0.05 1.57079632679 0 0</pose>
        <inertial><mass>0.10</mass><inertia><ixx>0.00007</ixx><iyy>0.00007</iyy><izz>0.000125</izz></inertia></inertial>
        <collision name="tire">{shape}<surface><friction><ode><mu>1</mu><mu2>0.2</mu2></ode></friction></surface></collision>
        <visual name="tire">{shape}</visual>
      </link>
      <joint name="{name}_joint" type="revolute"><parent>body</parent><child>{name}</child>
        <axis><xyz expressed_in="__model__">0 1 0</xyz></axis></joint>""")
    return f"""<?xml version="1.0"?>
<sdf version="1.9">
  <world name="acceptance">
    <physics name="default" type="ignored"><max_step_size>0.001</max_step_size><real_time_factor>1</real_time_factor></physics>
    <plugin filename="gz-sim-physics-system" name="gz::sim::systems::Physics"/>
    <plugin filename="gz-sim-scene-broadcaster-system" name="gz::sim::systems::SceneBroadcaster"/>
    <plugin filename="gz-sim-sensors-system" name="gz::sim::systems::Sensors"><render_engine>ogre2</render_engine></plugin>
    <model name="floor"><static>true</static><pose>0 0 -0.05 0 0 0</pose>
      <link name="floor">{box("floor", (6, 5, .1), ".25 .28 .32 1")}</link></model>
    <model name="obstacle"><static>true</static><pose>{x} {y} {obstacle[2] / 2} 0 0 0</pose>
      <link name="obstacle">{box("obstacle", obstacle, ".8 .4 .1 1")}</link></model>
    <model name="fixture_rover">
      <link name="body"><pose>0 0 0.085 0 0 0</pose>
        <inertial><mass>1</mass><inertia><ixx>0.0026</ixx><iyy>0.0045</iyy><izz>0.0062</izz></inertia></inertial>
        {box("body", (.22, .16, .07), ".1 .55 .6 1")}
        <sensor name="range" type="gpu_lidar">
          <pose>0.115 0 0.08 0 0 0</pose><topic>/darkstar/range</topic>
          <always_on>true</always_on><update_rate>20</update_rate>
          <lidar><scan><horizontal><samples>15</samples><resolution>1</resolution>
            <min_angle>-0.12</min_angle><max_angle>0.12</max_angle>
          </horizontal></scan><range><min>0.05</min><max>4.0</max><resolution>0.01</resolution></range></lidar>
        </sensor>
      </link>
      {''.join(wheels)}
      <plugin filename="gz-sim-diff-drive-system" name="gz::sim::systems::DiffDrive">
        <left_joint>left_front_joint</left_joint><left_joint>left_rear_joint</left_joint>
        <right_joint>right_front_joint</right_joint><right_joint>right_rear_joint</right_joint>
        <wheel_separation>0.20</wheel_separation><wheel_radius>0.05</wheel_radius>
        <topic>/darkstar/drive</topic><max_linear_acceleration>0.6</max_linear_acceleration>
      </plugin>
    </model>
  </world>
</sdf>
"""


def nearest_range(values):
    # Negative infinity is a return below the sensor's minimum range.
    usable = [max(0.0, value) for value in values if not math.isnan(value)]
    return min(usable, default=None)


def seconds(stamp):
    return stamp.sec + stamp.nsec / 1e9


def execute(scene, case, folder):
    # Each case runs in its own process and transport partition.
    os.environ["GZ_PARTITION"] = f"darkstar_{uuid4().hex}"
    os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")
    from gz.msgs10.laserscan_pb2 import LaserScan
    from gz.msgs10.pose_v_pb2 import Pose_V
    from gz.msgs10.twist_pb2 import Twist
    from gz.transport13 import Node

    folder.mkdir()
    path = folder / "world.sdf"
    path.write_text(world_file(scene, case))
    lock = threading.Lock()
    poses = []
    ranges = []

    def pose_received(message):
        for pose in message.pose:
            if pose.name == "fixture_rover":
                with lock:
                    poses.append([seconds(message.header.stamp), pose.position.x, pose.position.y])
                return

    def range_received(message):
        distance = nearest_range(message.ranges)
        if distance is not None:
            with lock:
                ranges.append([seconds(message.header.stamp), distance if math.isfinite(distance) else None])

    node = Node()
    if not node.subscribe(Pose_V, "/world/acceptance/dynamic_pose/info", pose_received):
        raise RuntimeError("Could not subscribe to Gazebo pose evidence.")
    if not node.subscribe(LaserScan, "/darkstar/range", range_received):
        raise RuntimeError("Could not subscribe to the simulated range sensor.")
    drive = node.advertise("/darkstar/drive", Twist)
    stop_reason = "sensor_timeout"
    commands = []
    with (folder / "gazebo.log").open("w") as log:
        simulator = subprocess.Popen(
            ["gz", "sim", "-s", "-r", "--headless-rendering", str(path)],
            stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            start = stopped_at = last_scan_time = None
            last_scan_seen = time.monotonic()
            deadline = last_scan_seen + 22
            while time.monotonic() < deadline and simulator.poll() is None:
                with lock:
                    latest = ranges[-1] if ranges else None
                if not latest or latest[0] == last_scan_time:
                    if time.monotonic() - last_scan_seen > (2 if latest else 12):
                        stop_reason = "sensor_timeout"
                        break
                    time.sleep(.01)
                    continue
                last_scan_seen = time.monotonic()
                sim_time, distance = latest
                last_scan_time = sim_time
                if start is None:
                    start = sim_time
                if stopped_at is None:
                    if distance is not None and distance <= scene["stop_range_m"]:
                        stopped_at, stop_reason = sim_time, "range_stop"
                    elif sim_time - start >= scene["drive_duration_s"]:
                        stopped_at, stop_reason = sim_time, "route_complete"
                command = Twist()
                if stopped_at is None:
                    command.linear.x = scene["drive_speed_m_s"]
                drive.publish(command)
                commands.append([sim_time, command.linear.x])
                if stopped_at is not None and sim_time - stopped_at >= 1:
                    break
            else:
                stop_reason = "simulator_exited" if simulator.poll() is not None else "run_timeout"
        finally:
            drive.publish(Twist())
            if simulator.poll() is None:
                simulator.send_signal(signal.SIGINT)
                try:
                    simulator.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    simulator.kill()
                    simulator.wait()

    with lock:
        evidence = {"pose_txy": poses.copy(), "range_tmetres": ranges.copy(),
                    "commands_tmetres_per_second": commands, "stop_reason": stop_reason}
    (folder / "trace.json").write_text(json.dumps(evidence, indent=2, allow_nan=False))


def load_scene():
    return json.loads((HERE / "scenario.json").read_text())


def run_pair(output):
    scene = load_scene()
    version = subprocess.check_output(["gz", "sim", "--versions"], text=True, timeout=5).strip()
    output.mkdir(parents=True, mode=0o700)
    (output / "scenario.json").write_text(json.dumps(scene, indent=2) + "\n")
    shutil.copyfile(Path(__file__).resolve(), output / "rover_verification.py")
    (output / "REPRODUCE.txt").write_text(
        "Requires Gazebo Harmonic (gz sim 8) with the system Python 3 bindings "
        "for gz.transport13 and gz.msgs10, and working headless Ogre2 rendering.\n"
        "Run: python3 rover_verification.py ./rerun\n"
        "This is a synthetic fixture, with no real-room or physical rover data.\n"
    )
    results = []
    for case in CASES:
        process = subprocess.run([sys.executable, str(output / "rover_verification.py"), str(output),
                                  "--case", case], timeout=35)
        trace_file = output / case / "trace.json"
        trace = json.loads(trace_file.read_text()) if trace_file.is_file() else {}
        result = evaluate(scene, case, trace.get("pose_txy", []),
                          len(trace.get("range_tmetres", [])), trace.get("stop_reason", "no_trace"))
        result["runner_exit_code"] = process.returncode
        if process.returncode != 0:
            result["verdict"] = "FAIL"
        results.append(result)
    report = {
        "schema": 1, "source": "synthetic", "timestamp": datetime.now(timezone.utc).isoformat(),
        "gazebo": version, "platform": platform.platform(), "python": platform.python_version(),
        "controller_input": "Gazebo simulated forward lidar",
        "clearance_method": "Sampled planar rover bounding circle to obstacle box; contact events are not measured.",
        "verdict": "PASS" if all(result["verdict"] == "PASS" for result in results) else "FAIL",
        "cases": results,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    files = sorted(path for path in output.rglob("*") if path.is_file())
    manifest = {str(path.relative_to(output)): hashlib.sha256(path.read_bytes()).hexdigest() for path in files}
    checksums = output / "sha256.json"
    checksums.write_text(json.dumps(manifest, indent=2) + "\n")
    with ZipFile(output / "evidence.tmp", "w", compression=ZIP_DEFLATED) as archive:
        for path in [*files, checksums]:
            archive.write(path, path.relative_to(output))
    (output / "evidence.tmp").rename(output / "evidence.zip")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--case", choices=CASES, help=argparse.SUPPRESS)
    args = parser.parse_args()
    output = args.output.resolve()
    if args.case:
        execute(load_scene(), args.case, output / args.case)
        return 0
    report = run_pair(output)
    print(json.dumps(report, indent=2))
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
