#!/usr/bin/env python3
"""Darkstar's local Ubuntu workstation dashboard."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import uuid
import webbrowser
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
PROJECTS = (
    ("Capture", "Jetson RealSense", ("Jetson-RealSense-Perception",)),
    ("Worlds", "RealmForge", ("RealmForge-XR",)),
    ("Robots", "RobotForge", ("RobotForge-Hackathon",)),
    ("Missions", "Omega-Code", ("Omega-Code",)),
    ("Missions", "PX4", ("PX4-Autonomous-Missions", "PX4-Autonomous-Mission")),
)
FIXTURE = Path("servers/robot_controller_backend/sim_worlds/sala_partial")


def discover(root):
    projects = []
    for area, name, candidates in PROJECTS:
        path = next((root / folder for folder in candidates if (root / folder).is_dir()), None)
        projects.append({"area": area, "name": name, "path": str(path) if path else None,
                         "state": "LOCAL" if path else "NOT FOUND"})
    return projects


def probe(command):
    try:
        return subprocess.check_output(command, text=True, stderr=subprocess.DEVNULL, timeout=3).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def memory_snapshot():
    try:
        fields = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            if key in {"MemTotal", "MemAvailable"}:
                fields[key] = int(value.split()[0]) * 1024
        if fields["MemTotal"] > 0 and 0 <= fields["MemAvailable"] <= fields["MemTotal"]:
            return {"total": fields["MemTotal"], "available": fields["MemAvailable"]}
    except (OSError, ValueError, KeyError, IndexError):
        pass
    return None


def preflight():
    return {
        "host": platform.node(),
        "os": platform.freedesktop_os_release().get("PRETTY_NAME", platform.system()),
        "ros": [p.parent.parent.name for p in sorted(Path("/opt/ros").glob("*/bin/ros2"))
                if p.is_file()] or [p.parent.name for p in sorted(Path("/opt/ros").glob("*/setup.bash"))],
        "gazebo": probe(["gz", "sim", "--versions"]),
        "memory": memory_snapshot(),
        "gpu": probe(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"]),
    }


def workstation_audit():
    """Run the existing read-only auditor once and package both renderings."""
    auditor = HERE.parent / "tools/workstation-audit/audit.py"
    bundle = BytesIO()
    with TemporaryDirectory(prefix="darkstar-audit-") as temp:
        subprocess.run([sys.executable, "-B", str(auditor), "--out-dir", temp],
                       check=True, timeout=60, capture_output=True)
        with ZipFile(bundle, "w", compression=ZIP_DEFLATED) as archive:
            for name in ("audit.json", "audit.md"):
                archive.write(Path(temp) / name, name)
    return bundle.getvalue()


def trace_summary(evidence):
    return {"verdict": evidence["status"],
            "points": [[pose["x"], pose["y"]] for pose in evidence["ground_truth_trace"]]}


def public_run(folder):
    evidence = folder / "verification/report.json"
    report = json.loads(evidence.read_text())
    points = []
    trace = evidence.parent / "blocked/trace.json"
    if trace.is_file():
        points = [pose[1:] for pose in json.loads(trace.read_text())["pose_txy"]]
    return {"state": "RECORDED", "folder": str(folder), "evidence": str(evidence),
            "verdict": report["verdict"], "cases": report["cases"], "points": points,
            "trace_label": "Synthetic blocked run",
            "bundle": (evidence.parent / "evidence.zip").is_file()}


def latest_recorded_run(output):
    candidates = []
    for evidence in [*output.glob("*/scan/gazebo/execution.json"),
                     *output.glob("*/verification/report.json")]:
        try:
            candidates.append((evidence.stat().st_mtime_ns, evidence))
        except OSError:
            continue
    for _, evidence in sorted(candidates, reverse=True):
        try:
            if evidence.name == "report.json":
                return public_run(evidence.parents[1])
            result = trace_summary(json.loads(evidence.read_text()))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        return {**result, "state": "RECORDED", "evidence": str(evidence),
                "folder": str(evidence.parents[2]),
                "detail": "Recovered from disk. See runtime.log for launch details."}
    return {"state": "IDLE"}


class Runtime:
    def __init__(self, workspace, output):
        self.workspace = workspace
        self.output = output
        self.run = latest_recorded_run(output)
        self.lock = threading.Lock()
        self.worker = None
        self.process = None
        self.closing = False

    def start(self, synthetic=False):
        omega = self.workspace / "Omega-Code"
        if not synthetic and (not (omega / "scripts/gazebo_sala_demo.py").is_file()
                              or not (omega / FIXTURE / "manifest.json").is_file()):
            raise ValueError("Omega-Code's Gazebo runner or local sala fixture is missing.")
        if not shutil.which("gz"):
            raise ValueError("Gazebo is missing from PATH.")
        if synthetic:
            try:
                bindings = all(importlib.util.find_spec(name) for name in ("gz.transport13", "gz.msgs10"))
            except ModuleNotFoundError:
                bindings = False
            if not bindings:
                raise ValueError("Use system Python with python3-gz-transport13 and python3-gz-msgs10 installed.")
        with self.lock:
            if self.closing:
                raise ValueError("The dashboard is shutting down.")
            if self.run["state"] == "RUNNING":
                raise ValueError("An Omega run is already in progress.")
            folder = self.output / uuid.uuid4().hex
            folder.mkdir(parents=True, exist_ok=False, mode=0o700)
            self.run = {"state": "RUNNING", "folder": str(folder)}
            self.worker = threading.Thread(target=self.execute, args=(omega, folder, synthetic))
            self.worker.start()

    def close(self):
        with self.lock:
            self.closing = True
            if self.process:
                self.signal_group(self.process, signal.SIGTERM)
        if self.worker:
            self.worker.join(timeout=5)
            with self.lock:
                if self.worker.is_alive() and self.process:
                    self.signal_group(self.process, signal.SIGKILL)
            self.worker.join()

    @staticmethod
    def signal_group(process, sig):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            pass

    def execute(self, omega, folder, synthetic):
        result = {"state": "ERROR", "folder": str(folder)}
        process = None
        timed_out = False
        try:
            if synthetic:
                args = [str(HERE / "rover_verification.py"), str(folder / "verification")]
            else:
                shutil.copytree(omega / FIXTURE, folder / "scan",
                                ignore=shutil.ignore_patterns("gazebo", "route_check.*"))
                args = [str(omega / "scripts/gazebo_sala_demo.py"),
                        str(folder / "scan"), "--run", "--headless"]
            with (folder / "runtime.log").open("w") as log:
                with self.lock:
                    if self.closing:
                        raise ValueError("The dashboard closed before the simulator started.")
                    process = self.process = subprocess.Popen(
                        [sys.executable, *args],
                        cwd=folder, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                    )
                try:
                    process.wait(timeout=175)
                except subprocess.TimeoutExpired:
                    timed_out = True
                finally:
                    self.signal_group(process, signal.SIGTERM)
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        self.signal_group(process, signal.SIGKILL)
                        process.wait()
            evidence = folder / "scan/gazebo/execution.json"
            result["exit_code"] = process.returncode
            if synthetic and (folder / "verification/report.json").is_file():
                result.update(public_run(folder))
            elif evidence.is_file():
                result.update(trace_summary(json.loads(evidence.read_text())), state="RECORDED",
                              evidence=str(evidence))
            else:
                result["detail"] = "No pose evidence was produced. See runtime.log."
            if timed_out:
                result["detail"] = "The run exceeded the 175-second limit."
            elif process.returncode != 0:
                result["detail"] = f"The runner exited with status {process.returncode}. See runtime.log."
        except (OSError, ValueError, KeyError, TypeError) as exc:
            result["detail"] = str(exc)
        finally:
            with self.lock:
                self.process = None
                self.run = result


class Dashboard(BaseHTTPRequestHandler):
    def response(self, status, mime, data, download=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def json(self, status, obj):
        self.response(status, "application/json", json.dumps(obj).encode())

    def host_ok(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.host_ok():
            return self.json(403, {"error": "Open the local Darkstar address."})
        runtime = self.server.runtime
        if self.path == "/api/health":
            return self.json(200, {"service": "darkstar-robotics"})
        if self.path == "/api/workstation":
            return self.json(200, {"runtime": preflight(), "projects": discover(runtime.workspace)})
        if self.path == "/api/workstation/audit.zip":
            try:
                return self.response(200, "application/zip", workstation_audit(),
                                     download="darkstar-workstation-audit.zip")
            except (OSError, subprocess.SubprocessError):
                return self.json(503, {"error": "The workstation audit could not complete."})
        if self.path == "/api/mission":
            with runtime.lock:
                return self.json(200, runtime.run)
        if self.path == "/api/mission/evidence.zip":
            with runtime.lock:
                run = runtime.run.copy()
            if run.get("bundle"):
                bundle = Path(run["folder"]) / "verification/evidence.zip"
                try:
                    return self.response(200, "application/zip", bundle.read_bytes())
                except OSError:
                    pass
            return self.json(404, {"error": "No synthetic evidence bundle is available."})
        files = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                 "/style.css": ("style.css", "text/css"),
                 "/logo.png": ("../Sources/RoboticsControlCenter/hangar-bay-logo.png", "image/png")}
        overview = "../Sources/RoboticsControlCenter/Overview/"
        files["/overview.css"] = (overview + "overview.css", "text/css")
        files["/overview.js"] = (overview + "overview.js", "text/javascript")
        if self.path in files:
            name, mime = files[self.path]
            return self.response(200, mime, (HERE / name).read_bytes())
        return self.json(404, {"error": "Page not found."})

    def do_POST(self):
        # A cross-origin browser request cannot supply this header without CORS permission.
        origin = f"http://127.0.0.1:{self.server.server_port}"
        if not self.host_ok() or self.headers.get("Origin") != origin or self.headers.get("X-Darkstar") != "1":
            return self.json(403, {"error": "Start missions from the local Darkstar dashboard."})
        if self.path not in {"/api/mission", "/api/mission/verification"}:
            return self.json(404, {"error": "Action not found."})
        try:
            self.server.runtime.start(synthetic=self.path.endswith("/verification"))
        except (OSError, ValueError) as exc:
            return self.json(409, {"error": str(exc)})
        self.json(202, {"state": "RUNNING"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=HERE.parents[1])
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    output = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "darkstar/runs"
    with ThreadingHTTPServer(("127.0.0.1", args.port), Dashboard) as server:
        server.runtime = Runtime(args.workspace.resolve(), output)
        url = f"http://127.0.0.1:{server.server_port}"
        print(f"Darkstar Robotics · {url}", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.runtime.close()


if __name__ == "__main__":
    main()
