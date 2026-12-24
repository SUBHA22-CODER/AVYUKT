// Text for the operations console. No page access here, so that it can be tested.

const plain = (code) => (code ?? "unknown").toLowerCase().replaceAll("_", " ");

export function describeEvent(event) {
  switch (event.event_type) {
    case "stationary_obstruction": return `Stationary ${event.object_label ?? "object"}`;
    case "visibility_degradation": return `Visibility ${event.visibility_class}`;
    default: return `Fault: ${plain(event.health_state)}`;
  }
}

// The same limit as the warning in the node's log.
export function clockText(offset) {
  if (offset === null || offset === undefined) return "N/A";
  if (Math.abs(offset) <= 5) return "Correct";
  return `Wrong: ${Math.abs(offset).toFixed(0)} s ${offset > 0 ? "ahead" : "behind"}`;
}

export function locationText(node) {
  if (node.mode !== "mobile") return "Fixed";
  if (!node.location_state) return "Not reported";
  if (node.location_state === "NO_SPEED") return "Known, but no speed";
  return node.location_state === "OK" ? "Known" : `Not known (${plain(node.location_state)})`;
}

/** Invented values must never look like measured ones. */
export function sensorText(sensor) {
  if (!sensor) return "Not fitted";
  return sensor.simulated ? `${sensor.status} (SIMULATED)` : sensor.status;
}

export const MODES = ["LIVE", "RECORDED REPLAY", "SIMULATION", "INPUT NOT STATED"];

/** Only what a node itself calls live, and does not call simulated, is live. */
export function inputMode(node) {
  if (node.simulated) return "SIMULATION";
  return { live: "LIVE", recorded: "RECORDED REPLAY" }[node.input] ?? "INPUT NOT STATED";
}

export function objectsText(objects) {
  if (!objects) return "N/A";
  return Object.entries(objects).map(([kind, count]) => `${count} ${kind}`).join(", ") || "None";
}

const MANY_WAITING = 10;
// In simulated rides, fewer pictures a second missed clearly more stopped vehicles.
const FEW_PICTURES = 4;
// The project's own limit for stopping load tests.
const HOT_C = 70;

function ago(seconds) {
  return seconds < 90 ? `${Math.round(seconds)} s` : `${Math.round(seconds / 60)} min`;
}

/** What an operator should look at. Old values of a silent node are not judged. */
export function nodeStatus(node) {
  if (!node.online) {
    return { level: "bad", text: "Offline", problems: [`No heartbeat for ${ago(node.last_seen_age_s)}`] };
  }
  const problems = [];
  if (node.camera_state !== "ONLINE") problems.push(`Camera ${plain(node.camera_state)}`);
  else if (node.mode === "mobile" && typeof node.analysed_fps === "number" && node.analysed_fps < FEW_PICTURES) {
    problems.push(`Only ${node.analysed_fps.toFixed(1)} pictures a second analysed`);
  }
  if (node.chip_temperature_c >= HOT_C) problems.push(`Processor hot: ${node.chip_temperature_c.toFixed(0)} °C`);
  const location = node.mode === "mobile" ? node.location_state : null;
  if (location && !["OK", "NO_SPEED", "UNKNOWN"].includes(location)) {
    problems.push(`GPS position not usable: ${plain(location)}`);
  }
  const clock = clockText(node.clock_offset_s);
  if (clock.startsWith("Wrong")) problems.push(`Clock ${clock.toLowerCase()}`);
  if (node.pending_events >= MANY_WAITING) problems.push(`${node.pending_events} events waiting to be sent`);
  if (node.sensor && node.sensor.status !== "OK") problems.push(`Sensor ${plain(node.sensor.status)}`);
  if (node.light_sensor && node.light_sensor.status !== "OK") {
    problems.push(`Light sensor ${plain(node.light_sensor.status)}`);
  }
  if (node.registered === false) problems.push("Key revoked: it can no longer report");
  return { level: problems.length ? "warn" : "good", text: "Online", problems };
}

const isHazard = (event) => ["stationary_obstruction", "visibility_degradation"].includes(event.event_type);

export function splitEvents(events) {
  return { hazards: events.filter(isHazard), faults: events.filter((e) => !isHazard(e)) };
}

export function summary({ nodes, never_reported: never }, active) {
  const states = nodes.map((node) => [node, nodeStatus(node)]);
  const having = (word) => states.filter(([, s]) => s.problems.some((p) => p.startsWith(word))).length;
  const { hazards, faults } = splitEvents(active);
  return {
    online: nodes.filter((n) => n.online).length, nodes: nodes.length + never.length,
    attention: states.filter(([, s]) => s.level !== "good").length + never.length,
    gps: having("GPS"), clock: having("Clock"), hazards: hazards.length, faults: faults.length,
  };
}

const ORDER = { bad: 0, warn: 1, good: 2 };
export function sortNodes(nodes) {
  return nodes.toSorted((a, b) => ORDER[nodeStatus(a).level] - ORDER[nodeStatus(b).level]
    || a.node_id.localeCompare(b.node_id));
}

function check(items, tests) {
  if (!Array.isArray(items)) throw new Error("not a list");
  for (const item of items) {
    for (const [name, test] of Object.entries(tests)) {
      if (!item || !test(item[name])) throw new Error(`bad field: ${name}`);
    }
  }
}
const text = (v) => typeof v === "string";
const flag = (v) => typeof v === "boolean";
const date = (v) => text(v) && !Number.isNaN(Date.parse(v));

export function checkNodes(data) {
  check(data?.nodes, { node_id: text, online: flag, registered: flag, camera_state: text,
    camera_reasons: Array.isArray, last_seen_age_s: Number.isFinite, pending_events: Number.isFinite });
  if (!Array.isArray(data.never_reported) || !data.never_reported.every(text)) throw new Error("bad list");
  return data;
}

export function checkEvents(data) {
  check(data?.events, { event_id: text, event_type: text, state: text, confidence: Number.isFinite,
    observed_at: date, first_observed_at: date, history: Array.isArray });
  return data;
}

export function failureText({ online, status }) {
  if (!online) return "This computer has no network connection.";
  if (status === undefined) return "The server cannot be reached.";
  if (status >= 500) return `The server has a fault (HTTP ${status}).`;
  if (status === 429) return "The server is busy (HTTP 429).";
  return status >= 400 ? `The server refused the request (HTTP ${status}).`
    : "The server's answer could not be understood.";
}

/** The time of day, with the date unless it is today. */
export function whenText(iso, now) {
  const when = new Date(iso);
  const clock = when.toLocaleTimeString();
  if (when.toDateString() === now.toDateString()) return clock;
  return `${when.toLocaleDateString(undefined, { day: "numeric", month: "short" })}, ${clock}`;
}
