import assert from "node:assert/strict";
import test from "node:test";
import { START_M, compare, moment, sightFor } from "../avyukt_backend/static/difference-logic.js";

const near = (a, b, by = 0.5) => assert.ok(Math.abs(a - b) <= by, `${a} is not about ${b}`);

test("60 km/h, dry, 40 m of sight: one stops, the other reaches the car at about 30 km/h", () => {
  const { warned, alone } = compare({ speedKmh: 60, sightM: 40, wet: false });
  assert.equal(warned.hitKmh, 0);
  near(warned.leftM, 20);
  // 25 m pass in 1.5 s; the 15 m left take away only 2 * 7 * 15 from the speed squared.
  near(alone.hitKmh, 29.7);
});

test("a wet road is worse, and good sight is enough without a warning", () => {
  const at = (sightM, wet) => compare({ speedKmh: 60, sightM, wet }).alone;
  assert.ok(at(40, true).hitKmh > at(40, false).hitKmh);
  assert.equal(at(200, false).hitKmh, 0);
  near(at(200, false).leftM, 200 - 25 - 19.8);
});

test("who sees it too late does not brake at all", () => {
  near(compare({ speedKmh: 90, sightM: 20, wet: false }).alone.hitKmh, 90, 0.01);
});

test("the warned rider always stops, at every speed that can be chosen", () => {
  for (let speedKmh = 30; speedKmh <= 100; speedKmh += 5) {
    assert.equal(compare({ speedKmh, sightM: 20, wet: true }).warned.hitKmh, 0);
  }
});

test("the moments of a ride agree with its end", () => {
  for (const ride of Object.values(compare({ speedKmh: 60, sightM: 40, wet: false }))) {
    assert.deepEqual(moment(ride, 0), { leftM: START_M, kmh: 60, braking: false, over: false });
    const end = moment(ride, 1000);
    near(end.leftM, ride.leftM, 0.01);
    assert.equal(end.over, true);
    assert.equal(moment(ride, ride.endS - 0.05).braking, true);
    for (let t = 0, last = START_M; t < ride.endS; t += 0.1) {
      const now = moment(ride, t);
      assert.ok(now.leftM <= last && now.leftM >= 0);
      last = now.leftM;
    }
  }
});

test("the sight follows the measured light", () => {
  assert.deepEqual([3, 300, 5000].map(sightFor), [40, 80, 200]);
});
