import {
  MODES, checkEvents, checkNodes, clockText, describeEvent, failureText, inputMode, locationText, nodeStatus,
  objectsText, sensorText, sortNodes, splitEvents, summary, whenText,
} from "./console-logic.js";

const REFRESH_MS = 2000;
const $ = (id) => document.getElementById(id);
let token = sessionStorage.getItem("avyukt-admin");
let timer;
let updatedAt = null;
let modes = {}; // node -> kind of input
const open = new Set(); // nodes whose values are unfolded

// textContent everywhere: node labels are not trusted as HTML.
function element(tag, text, data = {}) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  Object.assign(node.dataset, data);
  return node;
}

const number = (value, unit = "", digits = 0) =>
  value === null || value === undefined ? "N/A" : `${value.toFixed(digits)}${unit}`;
const time = (iso) => whenText(iso, new Date());

function nodeCard(node) {
  const { level, text, problems } = nodeStatus(node);
  const card = element("article", undefined, { level, node: node.node_id });
  card.className = "node";
  const title = element("h3", node.label ? `${node.label} (${node.node_id})` : node.node_id);
  if (node.simulated) title.append(" ", element("span", "Simulated", { tag: "made-up" }));
  card.append(title, element("p", node.online
    ? `${text}. Last heartbeat ${number(node.last_seen_age_s, " s")} ago.`
    : `${text}. The values below are from its last heartbeat.`));
  if (problems.length) {
    const warnings = element("ul");
    warnings.className = "problems";
    warnings.append(...problems.map((problem) => element("li", problem)));
    card.append(warnings);
  }
  const list = element("dl");
  const facts = {
    "Input": inputMode(node),
    "Processed on": node.machine ?? "N/A",
    "Camera": [node.camera_state, ...node.camera_reasons].join(", "),
    "Visibility": node.visibility_class,
    "Trend": node.visibility_trend,
    "Visibility score": number(node.visibility_score, "", 2),
    "Visibility reason": node.visibility_reason || "N/A",
    "Last frame": number(node.last_frame_age_s, " s ago", 1),
    "Received": number(node.received_fps, " fps", 1),
    "Analysed": number(node.analysed_fps, " fps", 1),
    "Skipped pictures": node.skipped_frames ?? "N/A",
    "Arrival to result": number(node.result_delay_ms, " ms"),
    "Objects seen now": objectsText(node.objects),
    "Processing, median": number(node.processing_ms_median, " ms"),
    "Processing, P95": number(node.processing_ms_p95, " ms"),
    "CPU (100% is one core)": number(node.process_cpu_percent, "%"),
    "Processor temperature": number(node.chip_temperature_c, " °C", 1),
    "Memory": number(node.process_memory_mb, " MB"),
    "Camera reconnects": node.camera_reconnects,
    "Position": locationText(node),
    "Clock": clockText(node.clock_offset_s),
    "Events waiting": node.pending_events,
    "Failed / refused / dropped":
      `${node.publish_failures} / ${node.rejected_events} / ${node.discarded_events}`,
    "Air temperature": number(node.sensor?.temperature_c, " °C", 1),
    "Pressure": number(node.sensor?.pressure_hpa, " hPa", 1),
    "Sensor": sensorText(node.sensor),
    "Light level": number(node.light_sensor?.illuminance_lx, " lx"),
    "Light sensor": sensorText(node.light_sensor),
    "Detector": node.detector_version ?? "None",
    "Software": node.software_version,
  };
  for (const [name, value] of Object.entries(facts)) {
    const pair = element("div");
    pair.append(element("dt", name), element("dd", value));
    list.append(pair);
  }
  const more = element("details");
  more.open = open.has(node.node_id);
  more.addEventListener("toggle", () => open[more.open ? "add" : "delete"](node.node_id));
  more.append(element("summary", "All values"), list);
  card.append(more);
  return card;
}

function position(event) {
  if (event.latitude === null || event.latitude === undefined) return "Not known";
  const accuracy = event.location_accuracy_m ? ` ±${Math.round(event.location_accuracy_m)} m` : "";
  return `${event.latitude.toFixed(5)}, ${event.longitude.toFixed(5)}${accuracy}`;
}

function eventRow(event) {
  const row = element("tr", undefined, { event: event.event_id });
  const cell = (label, content, data = {}) => row.append(element("td", content, { label, ...data }));
  cell("State", event.state, { state: event.state });
  cell("What", describeEvent(event) + (event.simulated ? " (simulated)"
    : modes[event.node_id] === "RECORDED REPLAY" ? " (recorded video)" : ""));
  cell("Severity", event.severity ?? "N/A");
  cell("Position", position(event));
  cell("Node", event.node_id ?? "Removed");
  cell("Confidence", number(event.confidence, "", 2));
  cell("First seen", time(event.first_observed_at));
  cell("Last seen", time(event.observed_at));
  cell("History", event.history.map((s) => `${s.state} ${time(s.at)}`).join(" → "));
  return row;
}

const COLUMNS = ["State", "What", "Severity", "Position", "Node", "Confidence", "First seen", "Last seen", "History"];

function table(id, events, empty) {
  const target = $(id);
  if (!events.length) return target.replaceChildren(element("p", empty, { empty: true }));
  const head = element("thead"), names = element("tr"), body = element("tbody"), all = element("table");
  names.append(...COLUMNS.map((name) => element("th", name)));
  head.append(names);
  body.append(...events.map(eventRow));
  all.append(head, body);
  target.replaceChildren(all);
}

function draw(nodes, active, closed) {
  const counts = summary(nodes, active);
  modes = Object.fromEntries(nodes.nodes.map((node) => [node.node_id, inputMode(node)]));
  const tile = (name, value, level) => {
    const box = element("div", undefined, { level, tile: name });
    box.append(element("dt", name), element("dd", value));
    return box;
  };
  const alarm = (count) => (count ? "warn" : "none");
  $("summary").replaceChildren(
    tile("Active hazards", counts.hazards, alarm(counts.hazards)),
    tile("Nodes online", `${counts.online} of ${counts.nodes}`, counts.online < counts.nodes ? "bad" : "none"),
    tile("Nodes to check", counts.attention, alarm(counts.attention)),
    tile("GPS lost", counts.gps, alarm(counts.gps)),
    tile("Clock warnings", counts.clock, alarm(counts.clock)),
    tile("Active faults", counts.faults, alarm(counts.faults)),
  );
  const focused = document.activeElement?.closest("#nodes .node")?.dataset.node;
  $("nodes").replaceChildren(...MODES.flatMap((mode) => {
    const cards = sortNodes(nodes.nodes).filter((node) => modes[node.node_id] === mode).map(nodeCard);
    if (!cards.length && mode === "LIVE" && counts.nodes) cards.push(element("p", "No live camera is connected."));
    const heading = element("h3", mode, { mode });
    return cards.length ? [heading, ...cards] : [];
  }),
    ...(nodes.never_reported.length ? [element("h3", "NOT CONNECTED YET", { mode: "NONE" })] : []),
    ...nodes.never_reported.map((name) => {
      const card = element("article", undefined, { level: "none", node: name });
      card.className = "node";
      card.append(element("h3", name), element("p", "Registered, but has never reported."));
      return card;
    }));
  // Redrawing must not take the place of someone using the keyboard.
  const again = [...$("nodes").querySelectorAll(".node")].find((card) => focused && card.dataset.node === focused);
  again?.querySelector("summary")?.focus({ preventScroll: true });
  if (!counts.nodes) $("nodes").append(element("p", "No node is registered.", { empty: true }));
  const now = splitEvents(active), past = splitEvents(closed);
  table("active", now.hazards, "No active hazards are reported. Roads without a working node are not watched.");
  table("faults", now.faults, "No active faults are reported.");
  table("closed", past.hazards, "No hazards have ended in the stored period.");
}

class Unusable extends Error {}

async function get(path, check) {
  let status;
  try {
    const response = await fetch(path, {
      headers: { Authorization: `Bearer ${token}` }, signal: AbortSignal.timeout(5000),
    });
    status = response.status;
    if (response.ok) return check(await response.json());
  } catch {
    // described below
  }
  if (status === 401) throw new Error("unauthorized");
  throw new Unusable(failureText({ online: navigator.onLine, status }));
}

function signOut(message) {
  token = null;
  updatedAt = null;
  sessionStorage.removeItem("avyukt-admin");
  $("content").hidden = true;
  $("login").hidden = false;
  show("none", "");
  $("problem").textContent = message;
}

async function refresh() {
  clearTimeout(timer);
  const asked = token;
  if (!updatedAt) show("warn", "Loading");
  try {
    const [nodes, active, closed] = await Promise.all([
      get("/api/v1/nodes", checkNodes),
      get("/api/v1/events?status=active", checkEvents),
      get("/api/v1/events?status=closed", checkEvents),
    ]);
    if (asked !== token) return;
    draw(nodes, active.events, closed.events);
    sessionStorage.setItem("avyukt-admin", token);
    updatedAt = new Date();
    $("login").hidden = true;
    $("content").hidden = false;
    $("content").dataset.old = false;
    $("old").hidden = true;
    show("good", `Connected. Updated ${updatedAt.toLocaleTimeString()}`);
  } catch (error) {
    if (asked !== token) return;
    if (error.message === "unauthorized") return signOut("That token was not accepted.");
    const why = error instanceof Unusable ? error.message : "This page has a fault.";
    if (!(error instanceof Unusable)) console.error(error);
    show("bad", "Reconnecting");
    if (updatedAt) {
      $("content").dataset.old = true;
      $("old").hidden = false;
      $("old").textContent = `${why} Everything below is old, from ${updatedAt.toLocaleTimeString()}. Trying again.`;
    } else {
      $("problem").textContent = `${why} Trying again.`;
    }
  }
  timer = setTimeout(refresh, REFRESH_MS);
}

function show(level, text) {
  $("feed").dataset.level = level;
  $("feed").textContent = text;
}

$("login").addEventListener("submit", (submitted) => {
  submitted.preventDefault();
  token = $("token").value.trim();
  $("problem").textContent = "";
  refresh();
});
if (token) refresh();
