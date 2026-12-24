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
