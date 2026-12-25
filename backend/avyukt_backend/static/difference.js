// The page that shows two rides to the same stopped car. The arithmetic is in difference-logic.js.

import { START_M, compare, moment, sightFor } from "./difference-logic.js";
import { conditions } from "./environment-logic.js";

const FASTER = 4, CAR_X = 915, UNITS = (CAR_X - 60) / START_M; // drawn length of a metre
const $ = (id) => document.getElementById(id);
const calm = matchMedia("(prefers-reduced-motion: reduce)");
let run = 0; // changes with every start, so that an old ride ends
let measuredLux = null;
let chosen = false; // the visitor's own sight is not changed by a new reading

const settings = () => ({ speedKmh: Number($("speed").value), sightM: Number($("sight").value), wet: $("wet").checked });

function drawLane(name, ride, seconds) {
  const lane = $(name), now = moment(ride, seconds), { sightM } = settings();
  const x = CAR_X - now.leftM * UNITS, reach = Math.min(sightM, now.leftM) * UNITS;
  lane.querySelector(".rider").setAttribute("transform", `translate(${x.toFixed(1)} 0)`);
  lane.querySelector(".beam").setAttribute("d", `M-4 62 L${reach} 48 V88 Z`);
  lane.querySelector(".speed b").textContent = Math.round(now.over && ride.hitKmh ? ride.hitKmh : now.kmh);
  const hit = now.over && ride.hitKmh > 0;
  lane.dataset.now = hit ? "hit" : now.over ? "safe" : now.braking ? "braking" : "riding";
  lane.querySelector(".says").textContent = hit ? `Hits the car at ${Math.round(ride.hitKmh)} km/h`
    : now.over ? `Stopped ${Math.round(ride.leftM)} m before the car`
      : name === "warned" ? (now.braking ? "Brakes gently" : "“Caution. Possible stationary obstruction ahead.”")
        : now.braking ? "Sees the car and brakes hard" : now.leftM <= sightM ? "Sees the car" : "Does not know";
  return now.over;
}

function resultText({ alone }) {
  const { speedKmh, sightM } = settings();
  return alone.hitKmh
    ? `At ${speedKmh} km/h with ${sightM} m of sight, the rider without a warning still hits the car at ${Math.round(alone.hitKmh)} km/h.`
    : `With ${sightM} m of sight, both riders stop in time. Try less sight, more speed or a wet road.`;
}

function draw(seconds) {
  const rides = compare(settings());
  const over = ["warned", "alone"].map((name) => drawLane(name, rides[name], seconds)).every(Boolean);
  $("result").textContent = over ? resultText(rides) : "";
  return over;
}

function reset() {
  run += 1;
  const { speedKmh, sightM } = settings();
  $("speedText").textContent = `${speedKmh} km/h`;
  $("sightText").textContent = `${sightM} m`;
  draw(0);
}

function start() {
  reset();
  if (calm.matches) return draw(Infinity);
  const mine = run, began = performance.now();
  const step = (now) => {
    if (mine === run && !draw((Math.max(0, now - began) / 1000) * FASTER)) requestAnimationFrame(step);
  };
  return requestAnimationFrame(step);
}

function useLight() {
  $("sight").value = sightFor(measuredLux);
  reset();
}

/** The light at the sensor board. Only somebody who signed in on the dashboard may read it. */
async function readLight() {
  const token = sessionStorage.getItem("avyukt-admin");
  let shown = null, lux = null;
  if (token) {
    try {
      const response = await fetch("/api/v1/environment",
        { headers: { Authorization: `Bearer ${token}` }, signal: AbortSignal.timeout(4000) });
      if (response.ok) {
        const data = await response.json();
        shown = conditions(data, Number(response.headers.get("X-Age-S")));
        if (shown.lux) lux = data.light.illuminance_lx;
      }
    } catch { /* without a reading the choice stays with the visitor */ }
  }
  const first = measuredLux === null;
  measuredLux = lux;
  $("measured").hidden = lux === null;
  if (lux === null) return;
  $("measured").querySelector("b").textContent = `Light at the UNO Q now: ${shown.lux}, ${shown.light}`
    + `${shown.level === "warn" ? ` (${shown.state})` : ""}`;
  if (first && !chosen && run === 1) useLight();
}

$("settings").addEventListener("submit", (event) => { event.preventDefault(); start(); });
$("settings").addEventListener("input", (event) => {
  if (event.target.id === "sight") chosen = true;
  reset();
});
$("measured").querySelector("button").addEventListener("click", () => { useLight(); start(); });
reset();
readLight();
setInterval(readLight, 3000);
