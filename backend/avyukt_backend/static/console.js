import { clockText, describeEvent, locationText } from "./console-logic.js";

const REFRESH_MS = 2000;
const $ = (id) => document.getElementById(id);
let token = sessionStorage.getItem("avyukt-admin");
let timer;

// textContent everywhere: node labels are not trusted as HTML.
function element(tag, text, data = {}) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  Object.assign(node.dataset, data);
  return node;
}

const number = (value, unit = "", digits = 0) =>
  value === null || value === undefined ? "N/A" : `${value.toFixed(digits)}${unit}`;
const time = (iso) => new Date(iso).toLocaleTimeString();

function nodeCard(node) {
  const camera = node.online ? node.camera_state : "UNKNOWN";
  const level = !node.online ? "bad" : camera === "ONLINE" ? "good" : "warn";
  const card = element("article", undefined, { level });
  card.className = "node";
  card.append(element("h3", node.label ? `${node.label} (${node.node_id})` : node.node_id));
  card.append(element("p", node.online
    ? `Camera ${[camera, ...node.camera_reasons].join(", ")}`
    : `Offline. Last heard from ${number(node.last_seen_age_s, " s")} ago; values below are from then.`));
  const list = element("dl");
  const facts = {
    "Visibility": node.visibility_class,
    "Trend": node.visibility_trend,
    "Visibility score": number(node.visibility_score, "", 2),
    "Visibility reason": node.visibility_reason || "N/A",
    "Last frame": number(node.last_frame_age_s, " s ago", 1),
    "Received": number(node.received_fps, " fps", 1),
    "Processing, median": number(node.processing_ms_median, " ms"),
    "Processing, P95": number(node.processing_ms_p95, " ms"),
    "CPU (100% is one core)": number(node.process_cpu_percent, "%"),
    "Memory": number(node.process_memory_mb, " MB"),
    "Camera reconnects": node.camera_reconnects,
    "Position": locationText(node),
    "Clock": clockText(node.clock_offset_s),
    "Events waiting": node.pending_events,
    "Failed / refused / dropped":
      `${node.publish_failures} / ${node.rejected_events} / ${node.discarded_events}`,
    "Temperature": number(node.sensor?.temperature_c, " °C", 1),
    "Pressure": number(node.sensor?.pressure_hpa, " hPa", 1),
    "Sensor": node.sensor?.status ?? "Not fitted",
    "Detector": node.detector_version ?? "None",
    "Software": node.software_version,
  };
  for (const [name, value] of Object.entries(facts)) {
    const pair = element("div");
    pair.append(element("dt", name), element("dd", value));
    list.append(pair);
  }
  card.append(list);
  return card;
}

function eventRow(event) {
  const row = element("tr");
  row.append(
    element("td", event.state, { state: event.state }),
    element("td", describeEvent(event)), element("td", event.node_id ?? "removed"),
    element("td", number(event.confidence, "", 2)),
    element("td", time(event.first_observed_at)), element("td", time(event.observed_at)),
    element("td", event.history.map((s) => `${s.state} ${time(s.at)}`).join(" → ")),
  );
  return row;
}

async function get(path) {
  const response = await fetch(path, {
    headers: { Authorization: `Bearer ${token}` }, signal: AbortSignal.timeout(5000),
  });
  if (response.status === 401) throw new Error("unauthorized");
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function signOut(message) {
  token = null;
  sessionStorage.removeItem("avyukt-admin");
  $("content").hidden = true;
  $("login").hidden = false;
  $("feed").textContent = "";
  $("problem").textContent = message;
}

async function refresh() {
  clearTimeout(timer);
  try {
    const [{ nodes }, { events }] = await Promise.all([get("/api/v1/nodes"), get("/api/v1/events")]);
    sessionStorage.setItem("avyukt-admin", token);
    $("login").hidden = true;
    $("content").hidden = false;
    $("nodes").replaceChildren(...(nodes.length
      ? nodes.map(nodeCard) : [element("p", "No node has reported yet.")]));
    $("events").replaceChildren(...events.map(eventRow));
    $("feed").dataset.level = "good";
    $("feed").textContent = `Updated ${new Date().toLocaleTimeString()}`;
  } catch (error) {
    if (error.message === "unauthorized") return signOut("That token was not accepted.");
    $("feed").dataset.level = "bad";
    $("feed").textContent = `Not updating (${error.message}). Values shown are old.`;
    if ($("content").hidden) $("problem").textContent = "The server could not be reached.";
  }
  timer = setTimeout(refresh, REFRESH_MS);
}

$("login").addEventListener("submit", (submitted) => {
  submitted.preventDefault();
  token = $("token").value.trim();
  $("problem").textContent = "";
  refresh();
});
if (token) refresh();
