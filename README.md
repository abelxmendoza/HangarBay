# Darkstar Robotics

<p align="center">
  <img src="docs/logo.png" alt="Darkstar Robotics — BUILD • EXPLORE • DEPLOY" width="320">
</p>

*BUILD • EXPLORE • DEPLOY*

A native macOS app (Swift + SwiftUI) — a robotics development
workstation that gives budding roboticists one friendly place for
robotics development on their MacBook:

- **Dashboard** — live state of the managed Linux runtime (UTM VM), the
  active Ubuntu/ROS/Gazebo pairing, PX4 SITL, and the Tailscale link.
- **Preflight** — a prerequisite checklist that probes this Mac and the
  runtime (memory, disk, Xcode, UTM, VM state, Tailscale, ROS 2, Gazebo,
  PX4), gives each failed item a one-click remedy where one exists, and
  lists every heavy dependency with its size, source, and download state.
- **Environments** — validated pairings (Ubuntu 24.04 + ROS 2 Jazzy +
  Gazebo Harmonic today; Ubuntu 22.04 + ROS 2 Humble next). Pick what you
  want to build, never which versions "go together".
- **Hardware** — photo/scan intake: drop a picture of a board, flight
  controller, label, or QR code and the fleet starts from what you own.
  (Recognition engine plugs in behind this intake.)
- **Missions** — the PX4 swarm-recovery golden demo with its verified
  evidence (PASS · 8.095 m min separation · 641 samples · 2 reassignments).
- **Viewer** — embedded replay/telemetry viewing.

The Linux side runs in a managed runtime under the hood (the Omega-Ubuntu
UTM VM is the working prototype, built and tuned Oct 2026). The user never
touches a terminal, an apt lock, or a version matrix.

**Runtime VM disk:** give the Ubuntu 24.04 VM a 64 GB drive. The full
install (ROS 2 desktop, Gazebo, PX4 SITL build, workspace) takes ~15 GB;
`bash dev.sh runtime` wants ~25 GB free before a fresh install. Ubuntu's
default LVM layout assigns only half the drive to `/` — the provisioner
offers to claim the rest (online, keeps data; `DARKSTAR_YES=1` to accept),
and `bash dev.sh doctor` prints the one-line fix when space is low.

**Restarting the runtime:** use Power Off, then Start — not Reboot. Warm
reboots of the arm64 guest under UTM can hang at "Exiting boot services";
the Dashboard flags a VM that UTM calls running but that hasn't answered
SSH for 2 minutes and offers **Force restart**. Golden images ship with a
3-second boot menu so you can always pick the previous kernel.

## Why I built it

Darkstar Robotics started with two things I care about: robotics and the experience of using a MacBook.

After reading Steve Jobs' biography and spending years with iPhones and MacBook Pros, I became a fan of Apple's attention to design. A MacBook is lightweight, portable, and powerful enough to work from almost anywhere—even comfortably reclining with it on my lap. I wanted that ease of use to carry over into robotics development.

But much of the robotics ecosystem is built around Linux. When I started working with ROS 2, PX4, Gazebo, and their surrounding frameworks, getting the right versions and dependencies running on a Mac was a project in itself. I spent time wrestling with virtual machines, setup instructions, terminal commands, and failures that were hard to distinguish from bugs in my own code. At one point, even the browser inside my VM was breaking because of its graphics/session configuration; changing the Wayland-related setting resolved it. That's the kind of obscure environment issue a beginner shouldn't have to diagnose just to start learning robotics. I don't want the next MacBook user getting started in robotics to have to struggle through all of that.

That's why I'm building Darkstar: a native macOS front end for Linux-based robotics workflows, with compatible environments, clear preflight checks, actionable fixes, and visible simulation and test evidence. The aim isn't to replace Linux or hide how robotics works. It's to make those tools easier to access from a computer people already enjoy using.

I want students, independent builders, and robotics teams—especially MacBook users new to these stacks—to spend less time fighting their setup and more time building, experimenting, and learning. Darkstar starts with the problems I've encountered firsthand and grows as the workflows are tested and improved.

**Build the robot. Explore the system. Deploy with evidence.**

## Run it

Open `Package.swift` in Xcode and press Run — or:

```
swift run
```

Requires macOS 14+. Settings (⌘,) holds the VM name and SSH target.
The Swift package/target is still named `RoboticsControlCenter`
internally; the product name is Darkstar Robotics (renamed from
Hangar Bay on 2026-10-23 — the GitHub repo keeps its original name
for now).

## Status

v0.4 — Error handling + test suite, 2026-10-24. New DarkstarCore
library: typed errors with plain-language messages and recovery
suggestions for every failure the app can hit (missing utmctl, failed
probes, blocked cleartext replay URLs, update-check failures), surfaced
in the UI instead of silently swallowed. 52 automated tests (unit,
integration, end-to-end) verified on macOS and Linux toolchains. The
installer now validates its payload version, stages the install, and
rolls back on failure. Release packaging: bundles are ad-hoc
code-signed and zipped with ditto on a Mac so downloads open with the
standard unsigned-build prompt. App icon baked into the bundle.

v0.3 — Darkstar Robotics rebrand, 2026-10-23. New user-supplied star
emblem logo; palette retuned to the rebrand system (Starfire #FF4A2F
primary, Ember #FF785A, Signal Cyan #00CFFF instrumentation, System
Green #28D97A verified success only, Alert Red #F64D4D errors only).
Honesty taxonomy unchanged; all runtime behavior preserved.

v0.2 — DARKSTAR design foundation, 2026-10-23 (see
`docs/DARKSTAR-UI-UX-PLAN.md`). Obsidian/gunmetal theme tokens, branded
sidebar, mission-control Dashboard, and the honesty taxonomy as a UI
component: every status is chipped LIVE, RECORDED, DEMO, PENDING, or
UNKNOWN — telemetry green means verified success only; signal red is
brand + alerts only. All v0.1 runtime behavior preserved.

v0.1 — first native build, written 2026-10-23. Runtime probes are real
(utmctl, Tailscale CLI, FileManager). In-runtime checks (ROS/Gazebo/PX4)
currently show their out-of-band verified state and move in-app with the
runtime bridge. Provisioning/download engine lands with the packaging step
(one setup script + golden image) described in the project notes.

## Native Linux dashboard

To add Darkstar to the Ubuntu app menu, run this once from the checkout:

```bash
python3 linux/desktop.py --install
```

Open **Darkstar Robotics** from Activities. In GNOME, right-click its icon
and choose **Add to Favorites** to pin it. The window uses Chrome or Chromium
app mode and opens the same dashboard without browser tabs. The launcher
registers only the current user and starts a loopback runtime when needed.
It uses the files in this checkout, so rerun the installer if you move it.

For headless use or a regular browser, run this from the HangarBay checkout on Ubuntu or inside an Ubuntu guest:

```bash
python3 linux/dashboard.py --workspace ~/Desktop
```

Darkstar opens a loopback-only dashboard at `http://127.0.0.1:8765`.
Preflight can also export the existing read-only PX4 workstation audit as a
ZIP containing Markdown and JSON from the same run. The audit targets Ubuntu
24.04 and ROS 2 Jazzy, independently of the active local rover runtime.

It reads local Ubuntu, ROS 2, Gazebo and GPU information and discovers
supported repositories beneath the workspace directory. It uses the local
Linux environment directly and requires no VM or additional Python packages.

Under **Missions**, **Run Omega‑1** uses the existing Omega-Code headless
Gazebo runner and its local sala fixture. Omega-Code's own runtime
dependencies must be installed. Darkstar copies the fixture into a private
run directory under `~/.local/state/darkstar/runs` (or `XDG_STATE_HOME`),
keeps the runtime log and evidence, and plots the ground-truth pose trace
when one is available. On restart, the Viewer recovers the most recent
readable mission evidence. A recorded result can contain a failed verdict.
Use **Ctrl+C** in the dashboard terminal to stop the server and its active
mission.

```bash
python3 -m unittest discover -s linux -v
```

The macOS and Linux Fleet Overview render the same HTML, CSS, and JavaScript
from `Sources/RoboticsControlCenter/Overview`. Runtime adapters supply local
Ubuntu readings on Linux and UTM controls on macOS. The other macOS views
remain native SwiftUI.

### Public rover verification fixture

Select **Missions → Run clear and blocked**. The public fixture runs without a
sibling checkout, room scan, or connected robot. It requires Gazebo Harmonic
with headless Ogre2 rendering and the system Python packages
`python3-gz-transport13` and `python3-gz-msgs10`.

The synthetic rover drives a fixed-duration straight route and stops on a
simulated forward lidar return. The second world moves only the box into the
route. A separate evaluation uses sampled Gazebo ground truth and predeclared
thresholds for clearance, forward progress and settling. The clearance is a
planar bounding-circle estimate, and the fixture scores neither contact
events nor physical rover behavior.

Download the evidence bundle from the result. It includes both worlds,
sensor and pose traces, command samples, logs, a JSON verdict, input hashes,
and the exact script and scenario to rerun. The same runner works headless
from the CLI and returns 0 for both cases passing or 1 for a recorded failure.

```bash
run=$(mktemp -d)
python3 linux/rover_verification.py "$run/verification"
```
