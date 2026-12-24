// Hazard list, map and connection states of the rider app.
// Run with: node --test backend/tests/rider-map.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { Announcer, checkFeed, directionText, failureCode, mapModel, view } from "../avyukt_backend/static/rider-logic.js";

const hazard = (changes = {}) => ({
  event_id: "E1", event_type: "stationary_obstruction", validation_state: "CONFIRMED",
  visibility_class: null, severity: "HIGH", message: "Caution.", confidence: 0.8,
  distance_m: 400, bearing_deg: 180, location_accuracy_m: 20, match: "MATCH", match_reasons: [],
  affects_all_directions: false, simulated: false, reports: 1,
  alert: true, age_s: 3, expires_in_s: 50, ...changes,
});
const answer = (events = [], coverage = "ACTIVE") => ({ coverage, events });
const state = (events = [], changes = {}) => ({
  now: 1000, position: { accuracy_m: 5, heading_deg: 180, speed_mps: 14 }, positionAt: 1000,
  feedAt: 1000, feed: answer(events), ...changes,
});

test("the list shows type, severity, distance, age and direction", () => {
  const { hazards: [car, fog] } = view(state([
    hazard(),
    hazard({ event_id: "F", event_type: "visibility_degradation", visibility_class: "REDUCED",
      severity: "MEDIUM", affects_all_directions: true, age_s: 150, reports: 3 }),
  ]));
  assert.deepEqual([car.number, car.what, car.severity, car.distance, car.seen, car.direction, car.old],
    [1, "Stopped vehicle or object", "High", "400 m", "3 s ago", "Your direction, ahead", false]);
  assert.deepEqual([fog.number, fog.what, fog.severity, fog.seen, fog.direction, fog.old, fog.reports],
    [2, "Reduced visibility", "Medium", "3 min ago", "Both directions, ahead", true, 3]);
});

test("unconfirmed and simulated hazards are marked", () => {
  const { hazards: [item], headline, detail } = view(state([
    hazard({ alert: false, validation_state: "CANDIDATE", simulated: true })]));
  assert.deepEqual([item.confirmed, item.simulated], [false, true]);
  assert.match(headline, /^Unconfirmed/);
  assert.match(detail, /^Simulated/);
});

test("every uncertain direction is explained", () => {
  const reasons = ["POOR_GPS_ACCURACY", "HEADING_UNRELIABLE", "NOT_CLEARLY_AHEAD",
    "WITHIN_GPS_ERROR", "ROAD_DIRECTION_UNKNOWN", "DIRECTION_UNCLEAR", "SOMETHING_NEW"];
  const texts = reasons.map((r) => directionText(hazard({ match: "UNCERTAIN", match_reasons: [r] })));
  assert.equal(new Set(texts).size, reasons.length);
  assert.ok(texts.every((t) => t && !/undefined|_|Your direction, ahead/.test(t)));
});

test("hazards are hidden as soon as the data or the position is old", () => {
  assert.equal(view(state([hazard()])).hazards.length, 1);
  assert.equal(view(state([hazard()], { now: 9100, positionAt: 9100 })).hazards.length, 0);
  assert.equal(view(state([hazard()], { now: 11100, feedAt: 11100 })).hazards.length, 0);
  assert.equal(view(state([hazard({ expires_in_s: 2 })], { now: 4000 })).hazards.length, 0);
});

test("each kind of failure is named, and never looks live", () => {
  const seen = {};
  for (const failure of ["OFFLINE", "UNREACHABLE", "SERVER", "INVALID", "BUSY", "REFUSED"]) {
    const recent = view(state([hazard()], { failure }));
    assert.equal(recent.screen, "alert", "a fresh hazard stays while retrying");
    assert.equal(recent.status.network.level, "warn");
    const late = view(state([hazard()], { failure, now: 9100, positionAt: 9100 }));
    assert.equal(late.screen, "unavailable");
    assert.equal(late.status.network.level, "bad");
    assert.match(late.detail, /Follow road conditions and signs\.$/);
    seen[failure] = late.status.network.text;
  }
  assert.equal(new Set(Object.values(seen)).size, 6);
  assert.equal(seen.OFFLINE, "Offline");
  assert.equal(seen.UNREACHABLE, "Reconnecting");
  assert.equal(view(state()).status.network.text, "Live");
});

test("missing GPS is given as the reason", () => {
  const lost = view(state([hazard()], { now: 11100, feedAt: 11100 }));
  assert.match(lost.detail, /position/i);
  assert.equal(lost.status.gps.text, "Lost");
});

test("failures are recognised", () => {
  assert.equal(failureCode({ online: false }), "OFFLINE");
  assert.equal(failureCode({ online: true }), "UNREACHABLE");
  assert.equal(failureCode({ online: true, status: 503 }), "SERVER");
  assert.equal(failureCode({ online: true, status: 429 }), "BUSY");
  assert.equal(failureCode({ online: true, status: 422 }), "REFUSED");
  assert.equal(failureCode({ online: true, status: 200 }), "INVALID");
});

test("a good answer passes and a broken one is refused as a whole", () => {
  const good = answer([hazard(), hazard({ location_accuracy_m: null })]);
  assert.equal(checkFeed(good), good);
  const broken = [null, [], "<html>", {}, answer(null), answer([], "SUPER"), answer([null]),
    ...[["distance_m", "near"], ["distance_m", -5], ["bearing_deg", null], ["bearing_deg", NaN],
      ["expires_in_s", undefined], ["age_s", "3"], ["alert", "false"], ["message", 7],
      ["severity", "EXTREME"], ["match", "MAYBE"], ["match_reasons", null],
      ["event_id", null], ["simulated", undefined],
    ].map(([name, value]) => answer([hazard(), hazard({ [name]: value })]))];
  // Dropping only the bad hazard would hide it from the rider.
  for (const data of broken) assert.throws(() => checkFeed(data), Error, JSON.stringify(data));
});

test("the map puts hazards at their distance, with the riding direction up", () => {
  const place = (heading, changes) => {
    const [m] = mapModel(view(state([hazard(changes)])).hazards, heading).markers;
    return [m.x, m.y].map((v) => Math.round(v * 100) / 100 + 0);
  };
  assert.deepEqual(place(180, { distance_m: 500, bearing_deg: 180 }), [0, -0.5]); // ahead is up
  assert.deepEqual(place(180, { distance_m: 500, bearing_deg: 270 }), [0.5, 0]); // west is right
  assert.deepEqual(place(null, { distance_m: 500, bearing_deg: 90 }), [0.5, 0]); // north is up
  assert.deepEqual(place(0, { distance_m: 1190, bearing_deg: 0 }), [0, -1]); // kept on the edge
});

test("the map says which way is up and never claims to show roads", () => {
  assert.match(mapModel([], 180).up, /riding direction/i);
  assert.match(mapModel([], null).up, /north/i);
  assert.match(mapModel([], null).note, /not a road map/i);
});

test("the recovered feed is live again and may announce a later outage", () => {
  const announcer = new Announcer();
  const down = view(state([], { failure: "UNREACHABLE", now: 60000 }));
  assert.ok(announcer.next(down));
  assert.equal(announcer.next(view(state([hazard()]))), "Caution.");
  assert.ok(announcer.next(down));
});
