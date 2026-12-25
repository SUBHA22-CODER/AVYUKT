import assert from "node:assert/strict";
import test from "node:test";
import { conditions, dayOrNight } from "../avyukt_backend/static/environment-logic.js";

const ok = (values, more) => ({ status: "OK", simulated: false, ...values, ...more });
const board = (more = {}) => ({ board: "CONNECTED", sensor: ok({ temperature_c: 25.04, pressure_hpa: 1015.26 }), light: ok({ illuminance_lx: 108.3 }), ...more });

test("day or night comes from the light level alone", () => {
  assert.equal(dayOrNight(0), "Night");
  assert.equal(dayOrNight(9.9), "Night");
  assert.equal(dayOrNight(108), "Dim: dusk or indoor light");
  assert.equal(dayOrNight(1000), "Day");
});

test("measured values with their units", () => {
  assert.deepEqual(conditions(board(), 1), { level: "good", state: "Measured now by the UNO Q",
    light: "Dim: dusk or indoor light", lux: "108 lx", temperature: "25.0 °C", pressure: "1015.3 hPa" });
});

test("nothing old, lost or missing looks measured", () => {
  const none = { light: "–", lux: "", temperature: "–", pressure: "–" };
  const stale = { status: "STALE", temperature_c: null, pressure_hpa: null, illuminance_lx: null };
  for (const [data, age, state] of [
    [board(), 30, /not updated/], [{ board: "NOT_REACHABLE", sensor: null, light: null }, 1, /not reachable/],
    [board({ sensor: stale, light: stale }), 1, /sensor app is not running/], [null, 0, /not connected/]]) {
    const shown = conditions(data, age);
    assert.match(shown.state, state);
    assert.deepEqual({ light: shown.light, lux: shown.lux, temperature: shown.temperature, pressure: shown.pressure }, none);
    assert.notEqual(shown.level, "good");
  }
});

test("one broken sensor does not hide the other, and simulated values say so", () => {
  const half = conditions(board({ light: null }), 1);
  assert.equal(half.temperature, "25.0 °C");
  assert.equal(half.light, "–");
  assert.match(half.state, /light sensor/);
  assert.match(conditions(board({ sensor: ok({ temperature_c: 25, pressure_hpa: 1000 }, { simulated: true }) }), 1).state, /SIMULATED/);
});
