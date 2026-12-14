"use strict";

const POLL_MS = 1000;
const SVG_NS = "http://www.w3.org/2000/svg";
const ROBOT_COLORS = ["#f28f3b", "#c86fc9", "#5fd3bc", "#f2d649", "#8fb3ff", "#ff7a7a"];

const $ = (sel) => document.querySelector(sel);
let mapDrawn = false;
let simRunning = false;
const robotColor = {};

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

function el(tag, attrs = {}, parent = null, ns = null) {
  const node = ns ? document.createElementNS(ns, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (parent) parent.appendChild(node);
  return node;
}

function batteryColor(level) {
  if (level < 25) return "var(--err)";
  if (level < 50) return "var(--warn)";
  return "var(--ok)";
}

function drawMap(map) {
  const svg = $("#map");
  svg.innerHTML = "";
  const nodes = Object.fromEntries(map.nodes.map((n) => [n.id, n]));
  const edges = el("g", {}, svg, SVG_NS);
  for (const e of map.edges) {
    const a = nodes[e.a], b = nodes[e.b];
    el("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke: "#2c3946", "stroke-width": 6,
      "stroke-linecap": "round" }, edges, SVG_NS);
  }
  el("g", { id: "paths" }, svg, SVG_NS);
  const layer = el("g", {}, svg, SVG_NS);
  for (const n of map.nodes) {
    if (n.kind === "waypoint") {
      el("circle", { cx: n.x, cy: n.y, r: 4, fill: "#44515e" }, layer, SVG_NS);
      continue;
    }
    const fill = n.kind === "charger" ? "var(--ok)" : "var(--accent)";
    el("rect", { x: n.x - 9, y: n.y - 9, width: 18, height: 18, rx: 3, fill }, layer, SVG_NS);
    const label = el("text", { x: n.x, y: n.y + 24, "text-anchor": "middle" }, layer, SVG_NS);
    label.textContent = n.id;
  }
  el("g", { id: "robots-layer" }, svg, SVG_NS);
  svg.dataset.nodes = JSON.stringify(nodes);
  mapDrawn = true;

  const stations = map.nodes.filter((n) => n.kind === "station").map((n) => n.id);
  for (const name of ["pickup", "dropoff"]) {
    const select = document.querySelector(`#mission-form [name=${name}]`);
    select.innerHTML = stations.map((s) => `<option>${s}</option>`).join("");
  }
  document.querySelector("#mission-form [name=dropoff]").selectedIndex = 1;
}

function drawRobots(robots) {
  const nodes = JSON.parse($("#map").dataset.nodes || "{}");
  const layer = $("#robots-layer");
  const paths = $("#paths");
  layer.innerHTML = "";
  paths.innerHTML = "";
  robots.forEach((r, i) => {
    const color = robotColor[r.id] || (robotColor[r.id] = ROBOT_COLORS[i % ROBOT_COLORS.length]);
    if (r.path.length) {
      const pts = [[r.x, r.y], ...r.path.map((id) => [nodes[id].x, nodes[id].y])];
      el("polyline", { points: pts.map((p) => p.join(",")).join(" "), fill: "none",
        stroke: color, "stroke-width": 2, "stroke-dasharray": "5 4", opacity: 0.8 }, paths, SVG_NS);
    }
    const g = el("g", { transform: `translate(${r.x},${r.y})` }, layer, SVG_NS);
    el("circle", { r: 12, fill: color, stroke: r.state === "ERROR" ? "var(--err)" : "#0f1419",
      "stroke-width": 3 }, g, SVG_NS);
    const t = el("text", { y: 4, "text-anchor": "middle", style: "fill:#0f1419;font-weight:700;font-size:10px" }, g, SVG_NS);
    t.textContent = r.id.slice(-2);
  });
}

function renderRobots(robots) {
  $("#robots tbody").innerHTML = robots.map((r) => `
    <tr>
      <td><i class="dot" style="background:${robotColor[r.id] || "#888"}"></i>${r.id}</td>
      <td><span class="state ${r.state}">${r.state}</span></td>
      <td><span class="battery"><span style="width:${r.battery}%;background:${batteryColor(r.battery)}"></span></span>${r.battery.toFixed(0)}%</td>
      <td>${r.position}</td>
      <td>${r.mission_id || "-"}</td>
      <td>${r.state === "ERROR" ? `<button class="ghost" data-reset="${r.id}">reset</button>` : ""}</td>
    </tr>`).join("");
}

function renderMissions(missions) {
  const active = missions.filter((m) => !["COMPLETED", "CANCELLED", "FAILED"].includes(m.status));
  const done = missions.filter((m) => !active.includes(m)).slice(0, 8);
  $("#missions tbody").innerHTML = [...active, ...done].map((m) => `
    <tr>
      <td>${m.id}</td>
      <td>${m.pickup} &rarr; ${m.dropoff}</td>
      <td>${m.priority}</td>
      <td><span class="state ${m.status}">${m.status}</span></td>
      <td>${m.robot_id || "-"}</td>
      <td>${active.includes(m) ? `<button class="ghost" data-cancel="${m.id}">cancel</button>` : ""}</td>
    </tr>`).join("");
}

function renderKpis(k) {
  const items = [
    ["Throughput / h", k.throughput_per_hour],
    ["Avg mission time", k.avg_mission_time_s != null ? `${k.avg_mission_time_s}s` : "-"],
    ["Utilization", `${(k.fleet_utilization * 100).toFixed(0)}%`],
    ["Completed", k.missions_completed],
    ["Pending", k.missions_pending],
    ["Active", k.missions_active],
    ["Failed / late", `${k.missions_failed} / ${k.missions_late}`],
    ["Avg battery", k.avg_battery != null ? `${k.avg_battery}%` : "-"],
  ];
  $("#kpis").innerHTML = items.map(([label, value]) =>
    `<div class="kpi"><div class="label">${label}</div><div class="value">${value}</div></div>`).join("");
}

function renderEvents(events) {
  $("#events").innerHTML = events.map((e) => {
    const time = new Date(e.timestamp * 1000).toLocaleTimeString();
    const details = Object.entries(e.payload).map(([k, v]) => `${k}=${v}`).join(" ");
    return `<li><time>${time}</time>${e.type} <span class="muted">${details}</span></li>`;
  }).join("");
}

function renderSim(sim) {
  simRunning = sim.running;
  $("#sim-status").textContent = sim.running ? `running · tick ${sim.ticks}` : `paused · tick ${sim.ticks}`;
  $("#sim-status").classList.toggle("on", sim.running);
  $("#sim-toggle").textContent = sim.running ? "Pause" : "Resume";
}

async function refresh() {
  try {
    if (!mapDrawn) drawMap(await api("/api/map"));
    const [robots, missions, kpis, events, sim] = await Promise.all([
      api("/api/robots"), api("/api/missions"), api("/api/kpis"),
      api("/api/events?limit=40"), api("/api/simulation"),
    ]);
    drawRobots(robots);
    renderRobots(robots);
    renderMissions(missions);
    renderKpis(kpis);
    renderEvents(events);
    renderSim(sim);
  } catch (err) {
    $("#sim-status").textContent = "offline";
    $("#sim-status").classList.remove("on");
  }
}

async function initStrategy() {
  const s = await api("/api/strategy");
  const select = $("#strategy");
  select.innerHTML = s.available.map((n) => `<option ${n === s.active ? "selected" : ""}>${n}</option>`).join("");
  select.addEventListener("change", () =>
    api("/api/strategy", { method: "PUT", body: JSON.stringify({ name: select.value }) }));
}

document.addEventListener("click", async (ev) => {
  const { cancel, reset } = ev.target.dataset;
  if (cancel) await api(`/api/missions/${cancel}/cancel`, { method: "POST" }).catch(() => {});
  if (reset) await api(`/api/robots/${reset}/reset`, { method: "POST" }).catch(() => {});
  if (cancel || reset) refresh();
});

$("#sim-toggle").addEventListener("click", async () => {
  renderSim(await api(`/api/simulation/${simRunning ? "stop" : "start"}`, { method: "POST" }));
});

$("#mission-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const form = new FormData(ev.target);
  const payload = { pickup: form.get("pickup"), dropoff: form.get("dropoff"),
    priority: Number(form.get("priority")) };
  try {
    const m = await api("/api/missions", { method: "POST", body: JSON.stringify(payload) });
    $("#form-msg").textContent = `Mission ${m.id} queued`;
    refresh();
  } catch (err) {
    $("#form-msg").textContent = err.message;
  }
});

initStrategy();
refresh();
setInterval(refresh, POLL_MS);
