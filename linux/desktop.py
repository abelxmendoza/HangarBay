#!/usr/bin/env python3
"""Install and open the Darkstar Robotics Ubuntu desktop entry."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen


HERE = Path(__file__).resolve().parent
APP_ID = "darkstar-robotics"
HOST = "http://127.0.0.1"
ICON = HERE.parent / "Sources/RoboticsControlCenter/hangar-bay-logo.png"


def desktop_arg(value):
    # The desktop-entry parser unescapes the value before parsing Exec.
    return '"' + str(value).replace("\\", "\\\\\\\\").replace('"', '\\\\"').replace("`", "\\\\`").replace("$", "\\\\$").replace("%", "%%") + '"'


def install_entry():
    data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    entries = data / "applications"
    entries.mkdir(parents=True, exist_ok=True)
    entry = entries / f"{APP_ID}.desktop"
    command = " ".join(map(desktop_arg, (sys.executable, HERE / "desktop.py")))
    icon = str(ICON).replace("\\", "\\\\")
    entry.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Darkstar Robotics\n"
        "Comment=Robotics workstation and mission verification\n"
        f"Exec={command}\n"
        f"Icon={icon}\n"
        "Terminal=false\n"
        "Categories=Development;\n"
        "StartupNotify=true\n"
        f"StartupWMClass={APP_ID}\n",
        encoding="utf-8",
    )
    print(entry)
    return entry


def ready(url):
    try:
        with urlopen(url + "/api/health", timeout=0.4) as response:
            return json.load(response) == {"service": APP_ID}
    except (OSError, URLError, ValueError):
        return False


def launch(port):
    browser = next((path for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
                    if (path := shutil.which(name))), None)
    if not browser:
        raise RuntimeError("Install Chrome or Chromium to open the Darkstar desktop window.")

    state = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "darkstar"
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    url = f"{HOST}:{port}"
    with (state / "desktop.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not ready(url):
            log_path = state / "desktop-runtime.log"
            with log_path.open("a") as log:
                process = subprocess.Popen(
                    [sys.executable, "-B", str(HERE / "dashboard.py"), "--port", str(port), "--no-browser"],
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                )
            for _ in range(40):
                if ready(url):
                    break
                if process.poll() is not None:
                    raise RuntimeError(f"Darkstar could not start. See {log_path}.")
                time.sleep(.15)
            else:
                process.terminate()
                raise RuntimeError(f"Darkstar did not respond. See {log_path}.")
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "darkstar"
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    subprocess.Popen(
        [browser, f"--class={APP_ID}", f"--user-data-dir={cache / 'desktop-profile'}",
         "--no-first-run", "--no-default-browser-check", f"--app={url}"],
        start_new_session=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="register the menu and dock entry")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        if args.install:
            install_entry()
        else:
            launch(args.port)
    except (OSError, RuntimeError) as exc:
        parser.exit(1, f"Darkstar Robotics: {exc}\n")


if __name__ == "__main__":
    main()
