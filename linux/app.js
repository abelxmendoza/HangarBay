const select = (id) => document.getElementById(id);
const links = {
  "Jetson RealSense": "Jetson-RealSense-Perception",
  RealmForge: "RealmForge-XR",
  RobotForge: "RobotForge-Hackathon",
  "Omega-Code": "Omega-Code",
  PX4: "PX4-Autonomous-Missions",
};

function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function request(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

async function loadWorkstation() {
  try {
    const { runtime, projects } = await request("/api/workstation");
    const status = (label, state) => ({ label, state });
    const live = status("LIVE", "live");
    const unknown = status("UNKNOWN", "unknown");
    const px4 = projects.find(({ name }) => name === "PX4");
    const gib = (bytes) => `${(bytes / 1024 ** 3).toFixed(1)} GiB`;
    window.renderDarkstarOverview(select("dashboard"), {
      logo: "/logo.png",
      subtitle: `BUILD • EXPLORE • DEPLOY · ${runtime.host} · ${runtime.os}`,
      badges: [status("RUNTIME · LIVE", "live")],
      cards: [
        { title: "Linux Runtime", status: live, rows: [["Host", runtime.host], ["Target", "Local Ubuntu"]],
          actions: [{ id: "refresh", label: "Refresh" }] },
        { title: "Active Pairing", status: runtime.ros.length && runtime.gazebo ? live : unknown,
          rows: [["Ubuntu", runtime.os], ["ROS 2 installed", runtime.ros.join(", ") || "Unknown"],
            ["Simulator", runtime.gazebo ? `Gazebo ${runtime.gazebo}` : "Unknown"]] },
        { title: "PX4 SITL", status: unknown, rows: [["Project checkout", px4?.state || "Unknown"],
          ["SITL", "Not probed"]] },
        { title: "Runtime Connection", status: live, rows: [["Transport", "Local process"],
          ["Endpoint", "Loopback"]] },
      ],
      resources: {
        title: "Workstation Resources", status: runtime.memory ? live : unknown,
        memoryUsedFraction: runtime.memory ? 1 - runtime.memory.available / runtime.memory.total : null,
        rows: [...(runtime.memory ? [
          ["Memory used", `${gib(runtime.memory.total - runtime.memory.available)} of ${gib(runtime.memory.total)}`],
          ["Available", gib(runtime.memory.available)],
        ] : []), ["GPU and VRAM", runtime.gpu || "Unknown"]],
      },
    }, (action) => { if (action === "refresh") loadWorkstation(); });
    const checks = [
      ["ROS 2 installed", runtime.ros.join(", ")],
      ["Gazebo version", runtime.gazebo],
    ];
    select("checks").replaceChildren(...checks.map(([label, value]) => {
      const card = element("div", "", "card");
      card.append(element("dt", label), element("dd", value || "Unknown"));
      return card;
    }));
    const hardware = element("div", "", "card");
    hardware.append(element("dt", "Local GPU and VRAM"), element("dd", runtime.gpu || "Unknown"));
    select("hardware-checks").replaceChildren(hardware);
    select("project-list").replaceChildren(...projects.map((project) => {
      const card = element("article", "", "card");
      const link = element("a", project.name);
      link.href = `https://github.com/abelxmendoza/${links[project.name]}`;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      const heading = element("h3", "");
      heading.append(link);
      card.append(element("p", `${project.area} · ${project.state}`), heading);
      if (project.path) card.append(element("code", project.path));
      return card;
    }));
  } catch (error) {
    select("dashboard").replaceChildren(element("p", error.message));
  }
}

function drawTrace(points, label) {
  const figure = select("trace");
  figure.hidden = !points?.length;
  select("viewer-empty").hidden = !figure.hidden;
  if (figure.hidden) return;
  const canvas = select("plot");
  const context = canvas.getContext("2d");
  const xs = points.map(([x]) => x);
  const ys = points.map(([, y]) => y);
  const left = Math.min(...xs);
  const bottom = Math.min(...ys);
  const margin = 30;
  const scale = Math.min(
    (canvas.width - 2 * margin) / Math.max(Math.max(...xs) - left, .01),
    (canvas.height - 2 * margin) / Math.max(Math.max(...ys) - bottom, .01),
  );
  const position = ([x, y]) => [margin + (x - left) * scale, canvas.height - margin - (y - bottom) * scale];
  context.clearRect(0, 0, canvas.width, canvas.height);
  context.beginPath();
  context.moveTo(...position(points[0]));
  for (const point of points.slice(1)) context.lineTo(...position(point));
  context.lineWidth = 2;
  context.strokeStyle = "#00cfff";
  context.stroke();
  for (const [point, color] of [[points[0], "#e8eaf0"], [points.at(-1), "#ff4a2f"]]) {
    context.beginPath();
    context.arc(...position(point), 4, 0, 2 * Math.PI);
    context.fillStyle = color;
    context.fill();
  }
  select("trace-caption").textContent = `${label || "Top-down Gazebo ground-truth pose trace"} · ${points.length} samples · white start, orange end`;
}

async function loadMission() {
  const run = await request("/api/mission");
  select("state").textContent = run.state;
  select("launch").disabled = select("verify").disabled = run.state === "RUNNING";
  select("download").hidden = !run.bundle;
  const cases = select("case-results");
  cases.hidden = !run.cases?.length;
  cases.replaceChildren(...(run.cases || []).map((entry) => {
    const clearance = entry.minimum_sampled_clearance_m;
    const detail = clearance == null ? "no clearance estimate" : `${clearance.toFixed(3)} m minimum sampled clearance`;
    return element("li", `${entry.case}: ${entry.verdict} · ${detail} · ${entry.stop_reason.replaceAll("_", " ")}`);
  }));
  select("outcome").textContent = [run.verdict?.replaceAll("_", " "), run.detail].filter(Boolean).join(". ");
  select("evidence").textContent = run.evidence || run.folder || "";
  drawTrace(run.points, run.trace_label);
}

function updateNav() {
  for (const link of document.querySelectorAll("nav a")) {
    link.toggleAttribute("aria-current", link.hash === (location.hash || "#dashboard"));
  }
}

select("refresh").addEventListener("click", loadWorkstation);
async function launch(path) {
  select("launch").disabled = select("verify").disabled = true;
  select("launch-error").hidden = true;
  try {
    await request(path, { method: "POST", headers: { "X-Darkstar": "1" } });
    await loadMission();
  } catch (error) {
    select("launch-error").textContent = error.message;
    select("launch-error").hidden = false;
    select("launch").disabled = select("verify").disabled = false;
  }
}
select("launch").addEventListener("click", () => launch("/api/mission"));
select("verify").addEventListener("click", () => launch("/api/mission/verification"));
window.addEventListener("hashchange", updateNav);
updateNav();
loadWorkstation();
loadMission().catch((error) => { select("outcome").textContent = error.message; });
setInterval(() => loadMission().catch(() => {}), 1800);
