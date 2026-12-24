import { Announcer, checkFeed, failureCode, mapModel, usableHeading, view } from "./rider-logic.js";

const POLL_MS = 2000;
const REQUEST_TIMEOUT_MS = 4000;
const SVG = "http://www.w3.org/2000/svg";
const MAP_SCALE = 100; // drawing units per kilometre
const $ = (id) => document.getElementById(id);

let ride = null; // everything belonging to the current ride

function setText(element, text) {
  if (element.textContent !== text) element.textContent = text;
}

function render() {
  const current = view({ ...ride, now: Date.now() });
  document.body.dataset.screen = current.screen;
  setText($("headline"), current.headline);
  setText($("detail"), current.detail);
  for (const [name, { text, level }] of Object.entries(current.status)) {
    $(name).dataset.level = level;
    setText($(name).querySelector("dd"), text);
  }
  drawList(current);
  drawMap(current);
  const text = ride.announcer.next(current);
  if (text) announce(text, current.screen === "alert");
}

/** Redraws only when something changed, so that the page stays calm. */
function changed(element, content) {
  const key = JSON.stringify(content);
  if (element.dataset.key === key) return false;
  element.dataset.key = key;
  return true;
}

function make(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function drawList({ hazards, note }) {
  setText($("list-note"), note);
  $("list-note").hidden = !note;
  if (!changed($("hazards"), hazards)) return;
  $("hazards").replaceChildren(...hazards.map((hazard) => {
    const item = make("li", "hazard");
    item.dataset.severity = hazard.level;
    const facts = make("p", "facts", `${hazard.distance} away, seen ${hazard.seen}`);
    const tags = make("p", "tags");
    tags.append(make("span", "tag severity", `${hazard.severity} severity`));
    if (!hazard.confirmed) tags.append(make("span", "tag", "Unconfirmed"));
    if (hazard.old) tags.append(make("span", "tag", "Older report"));
    if (hazard.reports > 1) tags.append(make("span", "tag", `${hazard.reports} reports`));
    if (hazard.simulated) tags.append(make("span", "tag made-up", "Simulated"));
    const body = make("div", "body");
    body.append(make("h3", "", hazard.what), facts, make("p", "direction", hazard.direction), tags);
    item.append(make("span", "number", hazard.number), body);
    return item;
  }));
}

function shape(tag, attributes, text) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

function drawMap({ hazards, screen }) {
  const known = screen !== "unavailable" && screen !== "waiting";
  const heading = known ? ride.feedHeading : null;
  const { markers, up, note } = mapModel(hazards, heading);
  setText($("map-up"), known ? up : "No current information");
  setText($("map-note"), note);
  $("map-panel").dataset.known = known;
  if (!changed($("map"), [known, heading === null, markers.map((m) => [m.number, m.x, m.y, m.level, m.confirmed])])) return;
  // Hazards behind the rider are left out by the server, so show mostly what is ahead.
  $("map").setAttribute("viewBox", heading === null ? "-116 -112 232 224" : "-116 -112 232 148");
  const parts = [25, 50, 100].map((r) => shape("circle", { r, class: "ring" }));
  for (const [r, text] of [[25, "250 m"], [50, "500 m"], [100, "1 km"]]) {
    parts.push(shape("text", { x: r * 0.72 + 2, y: r * 0.72 * (heading === null ? 1 : -1), class: "ring-label" }, text));
  }
  if (known && heading !== null) parts.push(shape("path", { d: "M0 -12V-104", class: "ahead" }));
  parts.push(heading === null
    ? shape("circle", { r: 5, class: "rider" })
    : shape("path", { d: "M0 -9L7 8L0 4L-7 8Z", class: "rider" }));
  for (const marker of [...markers].reverse()) { // the most important one on top
    const group = shape("g", { class: "marker", "data-severity": marker.level,
      "data-confirmed": marker.confirmed, "data-number": marker.number,
      transform: `translate(${(marker.x * MAP_SCALE).toFixed(1)} ${(marker.y * MAP_SCALE).toFixed(1)})` });
    group.append(
      shape("circle", { r: (marker.radius * MAP_SCALE).toFixed(1), class: "accuracy" }),
      marker.kind === "stationary_obstruction"
        ? shape("path", { d: "M0 -11L11 0L0 11L-11 0Z", class: "sign" })
        : shape("circle", { r: 9, class: "sign" }),
      shape("text", { y: 3.6, class: "sign-number" }, marker.number));
    parts.push(group);
  }
  $("map").replaceChildren(...parts);
}

function announce(text, urgent) {
  navigator.vibrate?.(urgent ? [400, 150, 400, 150, 800] : [200]);
  if (urgent) beep();
  if ("speechSynthesis" in window) {
    speechSynthesis.cancel();
    const speech = new SpeechSynthesisUtterance(text);
    speech.lang = "en-IN";
    speechSynthesis.speak(speech);
  }
}

function beep() {
  const { audio } = ride;
  if (!audio) return;
  for (const [offset, frequency] of [[0, 880], [0.25, 660]]) {
    const tone = audio.createOscillator();
    const volume = audio.createGain();
    tone.frequency.value = frequency;
    volume.gain.value = 0.3;
    tone.connect(volume).connect(audio.destination);
    tone.start(audio.currentTime + offset);
    tone.stop(audio.currentTime + offset + 0.18);
  }
}

async function poll(current) {
  while (ride === current) {
    if (current.position) {
      const heading = usableHeading(current.position);
      let status;
      try {
        const response = await fetch("/api/v1/events/nearby", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(current.position),
          signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
        });
        status = response.status;
        if (!response.ok) throw new Error(`HTTP ${status}`);
        current.feed = checkFeed(await response.json());
        current.feedHeading = heading;
        current.feedAt = Date.now();
        current.failure = null;
      } catch {
        current.failure = failureCode({ online: navigator.onLine, status });
      }
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
}

function watchGps(current) {
  if (!("geolocation" in navigator) || !window.isSecureContext) {
    current.gpsError = "Needs HTTPS";
    return () => {};
  }
  const id = navigator.geolocation.watchPosition(
    ({ coords }) => {
      current.gpsError = null;
      current.positionAt = Date.now();
      current.position = {
        latitude: coords.latitude,
        longitude: coords.longitude,
        accuracy_m: Math.max(coords.accuracy, 0.1),
        // Browsers report NaN when standing still.
        heading_deg: Number.isFinite(coords.heading) ? coords.heading % 360 : null,
        speed_mps: Number.isFinite(coords.speed) ? Math.max(coords.speed, 0) : null,
      };
    },
    (error) => {
      if (error.code === error.PERMISSION_DENIED) current.gpsError = "Not allowed";
    },
    { enableHighAccuracy: true, maximumAge: 0 },
  );
  return () => navigator.geolocation.clearWatch(id);
}

// Rides south towards the example node in config/node.example.json.
function simulateGps(current) {
  const node = { latitude: 22.5726, longitude: 88.3639 };
  const speed = 14;
  const started = Date.now();
  const step = () => {
    const travelled = ((Date.now() - started) / 1000) * speed % 1400;
    current.positionAt = Date.now();
    current.position = {
      latitude: node.latitude + (1150 - travelled) / 111195,
      longitude: node.longitude,
      accuracy_m: 8, heading_deg: 180, speed_mps: speed,
    };
  };
  step();
  const timer = setInterval(step, 1000);
  return () => clearInterval(timer);
}

async function keepScreenOn(current) {
  try {
    const lock = await navigator.wakeLock.request("screen");
    if (ride === current) current.wakeLock = lock;
    else lock.release();
  } catch {
    // Unsupported or refused; the setup page tells riders to keep the screen on.
  }
}

function start(simulated) {
  const current = { announcer: new Announcer(), feed: null, position: null, failure: null, feedHeading: null };
  ride = current;
  // Browsers allow sound only if it is set up during a tap.
  if (window.AudioContext) current.audio = new AudioContext();
  window.speechSynthesis?.speak(new SpeechSynthesisUtterance("Ride started"));
  current.stopGps = simulated ? simulateGps(current) : watchGps(current);
  $("simulated").hidden = !simulated;
  $("setup").hidden = true;
  $("ride").hidden = false;
  render();
  current.timer = setInterval(render, 500);
  poll(current);
  keepScreenOn(current);
}

function stop() {
  const current = ride;
  ride = null;
  clearInterval(current.timer);
  current.stopGps();
  current.wakeLock?.release();
  current.audio?.close();
  window.speechSynthesis?.cancel();
  document.body.dataset.screen = "setup";
  $("ride").hidden = true;
  $("setup").hidden = false;
}

$("start").addEventListener("click", () => start(false));
$("simulate").addEventListener("click", () => start(true));
$("stop").addEventListener("click", stop);
document.addEventListener("visibilitychange", () => {
  if (ride && document.visibilityState === "visible") keepScreenOn(ride);
});
