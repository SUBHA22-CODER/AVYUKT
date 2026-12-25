import assert from "node:assert/strict";
import { test } from "node:test";
import { LAG_S, Outcomes, closeAhead, describe, eventName, judge, nearest, reasonText, riderPosition, steer, videoTarget } from "../avyukt_backend/static/replay-logic.js";

const EVENT = { event_id: "a", event_type: "stationary_obstruction", state: "CONFIRMED", confidence: 0.7,
  latitude: 22.5, longitude: 88.3, road_direction_deg: 180, affects_all_directions: false,
  observed_at: "2026-01-01T10:00:00Z" };
const NEAR = { event_id: "a", alert: true, validation_state: "CONFIRMED", confidence: 0.7, match: "MATCH", match_reasons: [] };

test("riders are placed around the hazard, one behind it, one past it, one on the other side", () => {
  const behind = riderPosition("approaching", EVENT);
  assert.ok(behind.latitude > 22.5 && behind.heading_deg === 180, "north of it, riding south");
  const past = riderPosition("past", EVENT);
  assert.ok(past.latitude < 22.5 && past.heading_deg === 180);
  const other = riderPosition("opposite", EVENT);
  assert.ok(other.latitude < 22.5 && other.heading_deg === 0);
});

test("without a hazard position the rider stands at a made-up place", () => {
  assert.deepEqual(riderPosition("approaching", { ...EVENT, latitude: null }), riderPosition("approaching", null));
});

test("an alert is only what the server says", () => {
  assert.equal(judge(EVENT, [NEAR]).result, "ALERT");
  assert.deepEqual(judge({ ...EVENT, state: "CANDIDATE" }, [{ ...NEAR, alert: false, validation_state: "CANDIDATE" }]),
    { result: "REJECTED", why: "Not confirmed, so riders are not warned" });
  assert.match(judge(EVENT, []).why, /does not concern this rider/);
  assert.match(judge({ ...EVENT, latitude: null }, []).why, /no position/);
  assert.match(judge(EVENT, [{ ...NEAR, alert: false, confidence: 0.2 }]).why, /confidence/);
});

test("the log has one line for each change", () => {
  const log = new Outcomes();
  assert.deepEqual(log.next([EVENT], { approaching: [NEAR] }).map((l) => l.result), ["ALERT"]);
  assert.deepEqual(log.next([EVENT], { approaching: [NEAR] }), []);
  const renewed = { ...EVENT, observed_at: "2026-01-01T10:00:15Z" };
  assert.deepEqual(log.next([renewed], { approaching: [NEAR] }).map((l) => l.result), ["UPDATED"]);
  assert.deepEqual(log.next([], { approaching: [] }).map((l) => l.result), ["EXPIRED"]);
  assert.deepEqual(log.next([], { approaching: [] }), []);
});

test("an unanswered question changes nothing", () => {
  const log = new Outcomes();
  assert.deepEqual(log.next([EVENT], { approaching: null }), []);
});

test("reasons are in plain words", () => {
  assert.equal(reasonText("NO_SPEED"), "speed not known");
  assert.equal(reasonText("SOMETHING_NEW"), "something new");
});

test("the video is steered to the place where the camera program was a moment ago", () => {
  assert.equal(videoTarget({ video_time_s: 10, behind_s: 0.3 }, 0.1, 0.5), 10 + 0.3 + 0.1 + 0.5 - LAG_S);
  assert.deepEqual(steer(10, 10.02), { rate: 1 });
  assert.ok(steer(10, 10.2).rate > 1 && steer(10, 10.2).rate <= 1.1, "a little behind: a little faster");
  assert.ok(steer(10, 9.8).rate < 1);
  assert.deepEqual(steer(10, 14), { seek: 14, rate: 1 });
  assert.equal(steer(37, -0.5), null, "a new pass has begun, but its start is not due yet");
});

test("boxes belong to the picture that is shown, or none are drawn", () => {
  const results = [{ video_time_s: 1, objects: ["a"] }, { video_time_s: 1.2, objects: ["b"] }, { video_time_s: 1.8, objects: ["c"] }];
  assert.deepEqual(nearest(results, 1.08).objects, ["a"]);
  assert.deepEqual(nearest(results, 1.13).objects, ["b"]);
  assert.equal(nearest(results, 1.5), null, "nothing was analysed near this moment");
  assert.equal(nearest([], 1), null);
});

test("a rider who was not warned is not told about every renewal", () => {
  const log = new Outcomes();
  assert.deepEqual(log.next([EVENT], { past: [] }).map((l) => l.result), ["REJECTED"]);
  assert.deepEqual(log.next([{ ...EVENT, observed_at: "2026-01-01T10:00:15Z" }], { past: [] }), []);
});

test("objects and events are described in plain words", () => {
  const said = (decision, reason) => describe({ label: "car", decision, reason });
  assert.equal(said("CONFIRMED_OBSTRUCTION", "stopped 16 s"), "Car, standing still for 16 s: hazard confirmed");
  assert.equal(said("STATIONARY_CANDIDATE", "STATIONARY"), "Car, standing still: being checked");
  assert.equal(said("NOT_STOPPED_IN_LANE", "NONE"), "Car: not standing in the road area");
  assert.equal(said("UNCERTAIN", "NO_SPEED"), "Car: not sure (speed not known)");
  assert.equal(eventName({ event_type: "stationary_obstruction", object_label: "car" }), "Stopped car");
  assert.equal(eventName({ event_type: "visibility_degradation", visibility_class: "SEVERE" }), "Poor visibility (severe)");
});

test("close ahead: large, in the middle, and seen twice", () => {
  const seen = (...objects) => ({ objects });
  const person = (x, height) => ({ label: "person", score: 0.6, box: [x - 30, 700 - height, x + 30, 700] });
  const near = person(240, 200), far = person(240, 60), side = person(60, 200);
  const look = (...pictures) => closeAhead(pictures, 478, 850).map((o) => o.label);
  assert.deepEqual(look(seen(near), seen(near)), ["person"]);
  assert.deepEqual(look(seen(near)), [], "one picture is not enough");
  assert.deepEqual(look(seen(near), seen()), [], "it must be there now");
  assert.deepEqual(look(seen(far), seen(far)), []);
  assert.deepEqual(look(seen(side), seen(side)), []);
  assert.deepEqual(look(seen({ ...near, label: "chair" }), seen({ ...near, label: "chair" })), []);
});

test("the motorcycle's own mirror is not a car ahead", () => {
  const box = (label, top, bottom) => ({ objects: [{ label, score: 0.4, box: [130, top, 340, bottom] }] });
  const look = (picture) => closeAhead([picture, picture], 478, 850).length;
  assert.equal(look(box("car", 690, 848)), 0, "a car is taller than the camera, so it reaches the horizon");
  assert.equal(look(box("car", 420, 640)), 1);
  assert.equal(look(box("dog", 560, 640)), 1, "a dog is lower than the camera");
});
