import { Announcer, view } from "./rider-logic.js";

const POLL_MS = 2000;
const REQUEST_TIMEOUT_MS = 4000;
const ROAD_LENGTH_M = 1000;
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
  $("marker").hidden = !current.hazard;
  if (current.hazard) {
    const share = Math.min(1, current.hazard.distance_m / ROAD_LENGTH_M);
    $("marker").style.top = `${92 - share * 84}%`;
  }
  const text = ride.announcer.next(current);
  if (text) announce(text, current.screen === "alert");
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
      try {
        const response = await fetch("/api/v1/events/nearby", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(current.position),
          signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        current.feed = await response.json();
        current.feedAt = Date.now();
        current.feedFailed = false;
      } catch {
        current.feedFailed = true;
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
  const current = { announcer: new Announcer(), feed: null, position: null, feedFailed: false };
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
