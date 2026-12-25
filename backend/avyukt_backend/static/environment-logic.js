// What the panel "Environment now" says. No page access here, so that it can be tested.

const OLD_S = 20;
const has = (reading) => reading?.status === "OK";

/** From the light level at the sensor alone: a lamp or a hand over it changes the answer. */
export function dayOrNight(lux) {
  return lux < 10 ? "Night" : lux < 1000 ? "Dim: dusk or indoor light" : "Day";
}

/** data: what the board sent, or null without one. age: seconds since it was written. */
export function conditions(data, age) {
  const { board, sensor, light } = data ?? {};
  const fresh = board === "CONNECTED" && age <= OLD_S;
  const air = fresh && has(sensor), lit = fresh && has(light);
  let level = "bad", state;
  if (!data) state = "Sensor board not connected";
  else if (board !== "CONNECTED") state = "Sensor board not reachable";
  else if (!fresh) state = "Readings are not updated";
  else if (!air && !lit) state = "Board connected, but its sensor app is not running";
  else if (!air || !lit) [level, state] = ["warn", `No reading from the ${air ? "light sensor (BH1750)" : "air sensor (BMP280)"}`];
  else [level, state] = ["good", "Measured now by the UNO Q"];
  if ((air && sensor.simulated) || (lit && light.simulated)) [level, state] = ["warn", "SIMULATED values"];
  return {
    level, state,
    light: lit ? dayOrNight(light.illuminance_lx) : "–",
    lux: lit ? `${light.illuminance_lx.toFixed(0)} lx` : "",
    temperature: air ? `${sensor.temperature_c.toFixed(1)} °C` : "–",
    pressure: air ? `${sensor.pressure_hpa.toFixed(1)} hPa` : "–",
  };
}
