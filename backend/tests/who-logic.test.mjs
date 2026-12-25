import assert from "node:assert/strict";
import test from "node:test";
import { who } from "../avyukt_backend/static/who-logic.js";

const event = { event_id: "h1", latitude: 22.5, longitude: 88.3, road_direction_deg: 180, confidence: 0.8, validation_state: "CONFIRMED" };
const told = (changes = {}) => ({ position: { speed_mps: 14 }, feedAt: 1000,
  feed: { coverage: "ACTIVE", events: [{ ...event, distance_m: 400, alert: true, expires_in_s: 60, message: "Caution.", ...changes }] } });
const nothing = { position: { speed_mps: 14 }, feedAt: 1000, feed: { coverage: "ACTIVE", events: [] } };

test("only the rider whom the server warned is shown as warned, with the time that is left", () => {
  const riders = who(event, { approaching: told(), opposite: nothing, past: nothing }, 2000);
  assert.deepEqual(riders.map((r) => [r.name, r.state]), [["approaching", "warned"], ["opposite", "not"], ["past", "not"]]);
  assert.match(riders[0].text, /28 s before/);
  assert.match(riders[1].text, /does not concern this rider/);
});

test("an answer that is missing or too old is never shown as a decision", () => {
  const riders = who(event, { approaching: told(), opposite: { ...nothing, failure: "UNREACHABLE", feed: undefined } }, 60000);
  assert.deepEqual(riders.map((r) => r.state), ["unknown", "unknown", "unknown"]);
});

test("a hazard that is not confirmed warns nobody", () => {
  const riders = who(event, { approaching: told({ alert: false, validation_state: "CANDIDATE" }), opposite: nothing, past: nothing }, 2000);
  assert.equal(riders[0].state, "not");
  assert.match(riders[0].text, /Not confirmed/);
});

test("without a hazard or its position there is no picture", () => {
  assert.equal(who(null, {}, 0), null);
  assert.equal(who({ ...event, latitude: null }, {}, 0), null);
});
