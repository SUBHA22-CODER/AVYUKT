// Run with: node --test backend/tests/rider-logic.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { Announcer, UNAVAILABLE_TEXT, view } from "../avyukt_backend/static/rider-logic.js";

const hazard = (changes = {}) => ({
  event_id: "E1", event_type: "stationary_obstruction", validation_state: "CONFIRMED",
  visibility_class: null, message: "Caution.", distance_m: 400, match: "MATCH",
  alert: true, age_s: 3, expires_in_s: 50, ...changes,
});
const state = (events = [], changes = {}) => ({
  now: 1000, position: { accuracy_m: 5 }, positionAt: 1000, feedAt: 1000,
  feed: { coverage: "ACTIVE", events }, ...changes,
});

test("no events is never described as a clear road", () => {
  for (const coverage of ["ACTIVE", "DEGRADED", "NONE"]) {
    const shown = view(state([], { feed: { coverage, events: [] } }));
    assert.equal(shown.screen, "quiet");
    assert.match(shown.detail, /does not mean|may be missed|no working camera/);
  }
});

test("confirmed hazard alerts and candidate only shows", () => {
  assert.equal(view(state([hazard()])).screen, "alert");
  const shown = view(state([hazard({ alert: false, validation_state: "CANDIDATE" })]));
  assert.equal(shown.screen, "note");
  assert.match(shown.headline, /^Unconfirmed/);
});

test("stale feed or GPS hides hazards and says unavailable", () => {
  assert.equal(view(state([hazard()], { now: 9100, positionAt: 9100 })).screen, "unavailable");
  assert.equal(view(state([hazard()], { now: 11100, feedAt: 11100 })).screen, "unavailable");
  assert.equal(view(state([], { gpsError: "Not allowed", position: null })).screen, "unavailable");
  assert.equal(view(state([], { feed: null })).screen, "waiting");
  assert.equal(view(state([], { feed: null, feedFailed: true })).screen, "unavailable");
});

test("event that runs out between polls disappears", () => {
  assert.equal(view(state([hazard({ expires_in_s: 2 })], { now: 4000 })).screen, "quiet");
});

test("each hazard is announced once, and again only if it gets worse", () => {
  const announcer = new Announcer();
  const say = (...events) => announcer.next(view(state(events)));
  const fog = { event_id: "F", event_type: "visibility_degradation", visibility_class: "REDUCED" };
  assert.equal(say(hazard()), "Caution.");
  assert.equal(say(hazard()), null);
  assert.equal(say(), null);
  assert.equal(say(hazard()), null);
  assert.equal(say(hazard(fog)), "Caution.");
  assert.equal(say(hazard({ ...fog, visibility_class: "SEVERE" })), "Caution.");
  assert.equal(say(hazard(fog)), null);
});

test("an outage is announced once each time it happens", () => {
  const announcer = new Announcer();
  const down = () => announcer.next(view(state([], { now: 60000 })));
  assert.equal(down(), UNAVAILABLE_TEXT);
  assert.equal(down(), null);
  announcer.next(view(state()));
  assert.equal(down(), UNAVAILABLE_TEXT);
});
