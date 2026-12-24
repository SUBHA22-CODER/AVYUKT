// Run with: node --test backend/tests/console-logic.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { clockText, describeEvent, locationText } from "../avyukt_backend/static/console-logic.js";

test("every kind of event is described", () => {
  const say = (event_type, more = {}) => describeEvent({ event_type, ...more });
  assert.equal(say("stationary_obstruction", { object_label: "car" }), "Stationary car");
  assert.equal(say("stationary_obstruction", { object_label: null }), "Stationary object");
  assert.equal(say("visibility_degradation", { visibility_class: "SEVERE" }), "Visibility SEVERE");
  assert.equal(say("camera_health", { health_state: "CAMERA_FROZEN" }), "Fault: camera frozen");
  assert.equal(say("node_health", { health_state: "BACKEND_UNREACHABLE" }),
    "Fault: backend unreachable");
});

test("a wrong clock is pointed out", () => {
  assert.equal(clockText(0.4), "Correct");
  assert.equal(clockText(-300), "Wrong: 300 s behind");
  assert.equal(clockText(12), "Wrong: 12 s ahead");
  assert.equal(clockText(undefined), "N/A");
});

test("an unknown position is never shown as good", () => {
  assert.equal(locationText({ mode: "roadside" }), "Fixed");
  assert.equal(locationText({ mode: "mobile", location_state: "OK" }), "Known");
  assert.equal(locationText({ mode: "mobile", location_state: "STALE" }), "Not known (stale)");
  assert.equal(locationText({ mode: "mobile" }), "Not reported");
  assert.equal(locationText({ mode: "mobile", location_state: "NO_SPEED" }), "Known, but no speed");
});

// --- Phase 6 -----------------------------------------------------------------
const logic = await import("../avyukt_backend/static/console-logic.js");
const node = (changes = {}) => ({
  node_id: "N1", label: "", mode: "mobile", online: true, registered: true, camera_state: "ONLINE",
  camera_reasons: [], location_state: "OK", clock_offset_s: 0.2, last_seen_age_s: 2,
  pending_events: 0, simulated: false, ...changes,
});
const event = (changes = {}) => ({
  event_id: "E", event_type: "stationary_obstruction", state: "CONFIRMED", confidence: 0.8,
  observed_at: "2026-12-24T06:00:00+00:00", first_observed_at: "2026-12-24T06:00:00+00:00",
  history: [], simulated: false, ...changes,
});

test("a healthy node has no problems", () => {
  assert.deepEqual(logic.nodeStatus(node()), { level: "good", text: "Online", problems: [] });
  assert.equal(logic.nodeStatus(node({ mode: "roadside", location_state: null })).level, "good");
});

test("each node problem is named", () => {
  const cases = [
    [{ location_state: "STALE" }, "warn", /GPS.*stale/],
    [{ location_state: "MISSING" }, "warn", /GPS.*missing/],
    [{ clock_offset_s: -300 }, "warn", /Clock.*300 s behind/],
    [{ camera_state: "FROZEN", camera_reasons: ["UNCHANGED_FRAMES"] }, "warn", /Camera frozen/],
    [{ camera_state: "DEGRADED" }, "warn", /Camera degraded/],
    [{ pending_events: 12 }, "warn", /12 events waiting/],
    [{ registered: false }, "warn", /revoked/],
    [{ sensor: { status: "STALE" } }, "warn", /Sensor stale/],
    [{ light_sensor: { status: "UNAVAILABLE" } }, "warn", /Light sensor unavailable/],
  ];
  for (const [change, level, text] of cases) {
    const status = logic.nodeStatus(node(change));
    assert.equal(status.level, level);
    assert.equal(status.problems.length, 1, JSON.stringify(change));
    assert.match(status.problems[0], text);
  }
  const several = logic.nodeStatus(node({ location_state: "STALE", clock_offset_s: 60 }));
  assert.equal(several.problems.length, 2);
});

test("an offline node is bad, and its old values are not judged", () => {
  const status = logic.nodeStatus(node({ online: false, last_seen_age_s: 200, location_state: "STALE" }));
  assert.equal(status.level, "bad");
  assert.deepEqual(status.problems, ["No heartbeat for 3 min"]);
});

test("the summary counts what needs attention", () => {
  const nodes = [node(), node({ location_state: "STALE" }), node({ clock_offset_s: 90 }),
    node({ online: false, location_state: "STALE" })];
  const active = [event(), event({ event_type: "node_health", health_state: "LOCATION_UNAVAILABLE" })];
  assert.deepEqual(logic.summary({ nodes, never_reported: ["X"] }, active), {
    online: 3, nodes: 5, attention: 4, gps: 1, clock: 1, hazards: 1, faults: 1 });
});

test("nodes with problems come first", () => {
  const order = logic.sortNodes([node({ node_id: "good" }), node({ node_id: "gps", location_state: "STALE" }),
    node({ node_id: "off", online: false })]).map((n) => n.node_id);
  assert.deepEqual(order, ["off", "gps", "good"]);
});

test("hazards and faults are separate lists", () => {
  const { hazards, faults } = logic.splitEvents([event(), event({ event_type: "camera_health" })]);
  assert.deepEqual([hazards.length, faults.length], [1, 1]);
});

test("broken answers are refused", () => {
  const good = { nodes: [node()], never_reported: [] };
  assert.equal(logic.checkNodes(good), good);
  for (const bad of [null, {}, { nodes: {} }, { nodes: [node({ online: "yes" })], never_reported: [] },
    { nodes: [node({ camera_reasons: null })], never_reported: [] }, { nodes: [] }]) {
    assert.throws(() => logic.checkNodes(bad));
  }
  const events = { events: [event()] };
  assert.equal(logic.checkEvents(events), events);
  for (const bad of [null, {}, { events: [event({ history: null })] },
    { events: [event({ observed_at: "soon" })] }, { events: [event({ confidence: "high" })] }]) {
    assert.throws(() => logic.checkEvents(bad));
  }
});

test("every failure tells the operator what is wrong", () => {
  const texts = [{ online: false }, { online: true }, { online: true, status: 500 },
    { online: true, status: 429 }, { online: true, status: 200 }].map(logic.failureText);
  assert.equal(new Set(texts).size, 5);
});

test("a time on another day carries its date", () => {
  const now = new Date(2026, 11, 24, 15, 0, 0);
  const today = logic.whenText(new Date(2026, 11, 24, 9, 30, 0).toISOString(), now);
  const earlier = logic.whenText(new Date(2026, 11, 21, 9, 30, 0).toISOString(), now);
  assert.doesNotMatch(today, /21|24|Dec/);
  assert.match(earlier, /21/);
  assert.ok(earlier.endsWith(today));
});

test("an invented sensor value is always marked", () => {
  assert.equal(logic.sensorText(null), "Not fitted");
  assert.equal(logic.sensorText({ status: "OK", simulated: false }), "OK");
  assert.equal(logic.sensorText({ status: "OK", simulated: true }), "OK (SIMULATED)");
});

test("a slow or hot node is pointed out", () => {
  const problems = (change) => logic.nodeStatus(node(change)).problems;
  assert.deepEqual(problems({ analysed_fps: 3.7 }), ["Only 3.7 pictures a second analysed"]);
  assert.deepEqual(problems({ analysed_fps: 4.8, chip_temperature_c: 57 }), []);
  assert.deepEqual(problems({ analysed_fps: 3.7, mode: "roadside" }), []);
  assert.deepEqual(problems({ analysed_fps: 0, camera_state: "DISCONNECTED" }), ["Camera disconnected"]);
  assert.deepEqual(problems({ analysed_fps: null, chip_temperature_c: null }), []);
  assert.deepEqual(problems({ chip_temperature_c: 71.2 }), ["Processor hot: 71 °C"]);
});

test("objects in the latest picture are counted, never called hazards", () => {
  assert.equal(logic.objectsText({ car: 2, person: 1 }), "2 car, 1 person");
  assert.equal(logic.objectsText({}), "None");
  assert.equal(logic.objectsText(undefined), "N/A");
});

test("live, recorded and simulated input are never mixed up", () => {
  assert.equal(logic.inputMode({ input: "live", simulated: false }), "LIVE");
  assert.equal(logic.inputMode({ input: "recorded", simulated: false }), "RECORDED REPLAY");
  assert.equal(logic.inputMode({ input: "live", simulated: true }), "SIMULATION"); // a pretend phone
  assert.equal(logic.inputMode({ input: "recorded", simulated: true }), "SIMULATION");
  assert.equal(logic.inputMode({ simulated: false }), "INPUT NOT STATED"); // never taken for live
});
