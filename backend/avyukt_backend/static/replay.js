import { checkEvents, failureText, splitEvents, whenText } from "./console-logic.js";
import { checkFeed, view } from "./rider-logic.js";
import { Outcomes, RIDERS, closeAhead, describe, eventName, judge, nearest, reasonText, riderPosition, steer, videoTarget } from "./replay-logic.js";
import { announce } from "./sound.js";
import { drawWho } from "./who.js";

const PICTURE_MS = 150, RESULTS_MS = 400, EVENTS_MS = 2000, OLD_S = 5;
const COLOURS = { UNCERTAIN: "#f4f1e8", MOVING: "#63d297", STATIONARY_CANDIDATE: "#ffc20e",
  STATIONARY_BESIDE_PATH: "#a5abac", NOT_STOPPED_IN_LANE: "#63d297", CONFIRMED_OBSTRUCTION: "#ff6b4a" };
const $ = (id) => document.getElementById(id);
let token = sessionStorage.getItem("avyukt-admin");
const PAGE = document.body.dataset.page, LIVE = PAGE === "live";
let running = 0; // changes with every login, so that old loops end
let latest = null, age = 0, arrived = 0;
let video = null; // null: it cannot be played here, so the analysed pictures are shown instead
let results = new Map(); // pass -> analysed pictures
let near = []; // of the shown picture, close and in the middle
let nearUntil = 0; // a notice stays long enough to be read
const NOTICE_MS = 1500;
let hazardNow = null; // the newest active one of this camera
let openings = 0, stored = 0, playing; // playing: when the camera program started
let shownPass = 0, shown = null;
let outcomes = new Outcomes();
const feeds = {}; // rider -> {feed, feedAt, position, failure}

function element(tag, text, data = {}) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  Object.assign(node.dataset, data);
  return node;
}
function facts(target, values) {
  target.replaceChildren(...Object.entries(values).map(([name, value]) => {
    const pair = element("div");
    pair.append(element("dt", name), element("dd", value));
    return pair;
  }));
}
const pairs = (counts) => Object.entries(counts).sort((a, b) => b[1] - a[1])
  .map(([name, count]) => `${reasonText(name)} ${count}`).join(", ") || "None";
const words = (code) => reasonText(code);
const show = (level, text) => { $("feed").dataset.level = level; $("feed").textContent = text; };

class Unauthorized extends Error {}
async function get(path, wait = 5000) {
  const response = await fetch(path, { headers: { Authorization: `Bearer ${token}` }, signal: AbortSignal.timeout(wait) });
  if (response.status === 401) throw new Unauthorized();
  if (!response.ok) throw Object.assign(new Error("refused"), { status: response.status });
  return response;
}

async function drawPicture(data) {
  const bytes = Uint8Array.from(atob(data.picture), (c) => c.charCodeAt(0));
  const image = await createImageBitmap(new Blob([bytes], { type: "image/jpeg" }));
  paint(image, data, data.objects);
  image.close();
}

function paint(image, data, objects) {
  const canvas = $("picture"), pen = canvas.getContext("2d");
  if (canvas.width !== data.width || canvas.height !== data.height) {
    canvas.width = data.width;
    canvas.height = data.height;
  }
  pen.drawImage(image, 0, 0, data.width, data.height);
  const size = Math.max(1, data.width / 640); // a wide picture is shown smaller
  $("content").dataset.wide = data.width > data.height;
  if (data.lane) {
    pen.beginPath();
    for (const [x, y] of data.lane) pen.lineTo(x * data.width, y * data.height);
    pen.closePath();
    pen.lineWidth = 3 * size;
    pen.strokeStyle = "#4aa3ff";
    pen.stroke();
  }
  pen.font = `bold ${15 * size}px sans-serif`;
  pen.lineWidth = 2 * size;
  for (const object of objects) {
    const { box: [x1, y1, x2, y2], label, score, decision } = object;
    const text = `${label} ${score.toFixed(2)}`, top = Math.max(18 * size, y1);
    pen.strokeStyle = pen.fillStyle = near.includes(object) ? "#ff8fd8" : COLOURS[decision] ?? "#f4f1e8";
    pen.strokeRect(x1, y1, x2 - x1, y2 - y1);
    pen.fillRect(x1, top - 18 * size, pen.measureText(text).width + 8 * size, 18 * size);
    pen.fillStyle = "#17191a";
    pen.fillText(text, x1 + 4 * size, top - 4 * size);
  }
}

/** Only for a camera that moves without a known speed: there nothing can be confirmed. */
function drawNear(result) {
  const known = (results.get(video ? shownPass : latest.pass) ?? []).filter((r) => r.frame <= result.frame);
  const applies = latest.location_state === "NOT_CONFIGURED";
  near = applies ? closeAhead(known, latest.width, latest.height) : [];
  $("near").hidden = !applies;
  const kinds = [...new Set(near.map((o) => o.label))];
  if (kinds.length) nearUntil = Date.now() + NOTICE_MS;
  else if (Date.now() < nearUntil) return;
  $("near").dataset.close = near.length > 0;
  const text = kinds.length ? `Caution: ${kinds.join(" and ")} close ahead` : "Nothing close ahead detected";
  if (kinds.length && $("nearText").textContent !== text) {
    addToLog("THIS RIDER", ` ${text}, ${LIVE ? new Date().toLocaleTimeString() : `${result.video_time_s.toFixed(1)} s into the video`}`);
  }
  $("nearText").textContent = text;
  if (kinds.length && $("warning").dataset.screen !== "alert") announce(text);
}

/** The texts for one analysed picture. */
function drawResult(result) {
  shown = result;
  drawNear(result);
  $("objects").replaceChildren(...(result.objects.length ? result.objects.map((o) =>
    element("li", describe(o))) : [element("li", "Nothing")]));
  drawState();
}
const caption = (pass, time, frame) => {
  if (LIVE) {
    $("caption").textContent = `Live, ${new Date(Date.now() - age * 1000).toLocaleTimeString()}, analysed picture ${frame}`;
    return;
  }
  $("caption").textContent = `Pass ${pass}, ${time.toFixed(1)} s into the video`
    + (frame === undefined ? "" : `, analysed picture ${frame}`);
};

/** Called by the browser for every picture of the playing video. */
function drawVideo(run, time) {
  if (run !== running || !video || !latest) return;
  const result = nearest(results.get(shownPass) ?? [], time);
  paint(video, latest, result?.objects ?? []);
  caption(shownPass, time, result?.frame);
  if (result && result !== shown) drawResult(result);
  $("picture").dataset.shown = Number($("picture").dataset.shown ?? 0) + 1;
  $("picture").dataset.time = time;
}

function follow() {
  if (!video || !latest) return;
  const target = videoTarget(latest, age, (performance.now() - arrived) / 1000);
  const order = steer(latest.pass === shownPass ? video.currentTime : Infinity, target);
  if (!order || target >= video.duration) return; // the end plays out by itself
  if (order.seek !== undefined) {
    video.currentTime = order.seek;
    shownPass = latest.pass;
  }
  video.playbackRate = order.rate;
  if (video.paused) video.play().catch(() => { video = null; });
}

function closeVideo() {
  openings += 1; // one that is still loading is not wanted either
  if (!video) return;
  const old = video;
  video = null;
  old.pause();
  URL.revokeObjectURL(old.src);
}

/** Another video was uploaded: nothing of the one before may be shown with it. */
function startOver(run) {
  closeVideo();
  results = new Map();
  shownPass = 0;
  nearUntil = 0;
  outcomes = new Outcomes();
  $("log").replaceChildren();
  $("none").hidden = false;
  for (const name of Object.keys(feeds)) delete feeds[name];
  hazardNow = null;
  openVideo(run);
}

async function openVideo(run) {
  if (LIVE) return; // the analysed pictures are the picture
  try {
    const player = document.createElement("video");
    player.muted = player.playsInline = true;
    const opening = ++openings;
    // The whole file, over Wi-Fi: this can take minutes.
    player.src = URL.createObjectURL(await (await get("/api/v1/replay/video", 600000)).blob());
    await new Promise((resolve, reject) => { player.oncanplay = resolve; player.onerror = reject; });
    if (run !== running || opening !== openings || !player.requestVideoFrameCallback) {
      return URL.revokeObjectURL(player.src);
    }
    video = player;
    const next = (_, { mediaTime }) => {
      if (video !== player) return;
      drawVideo(run, mediaTime);
      if (run === running) player.requestVideoFrameCallback(next);
    };
    player.requestVideoFrameCallback(next);
  } catch {
    // Not every recording can be played by a browser. The analysed pictures always can.
  }
}

function drawNumbers(data) {
  const t = data.totals;
  $("source").textContent = `${data.label || data.node_id}: ${data.video}. ${data.width}×${data.height}. `
    + (data.simulated ? "Its position is SIMULATED."
      : data.location_state === "NOT_CONFIGURED" ? LIVE ? "No position and speed." : "Recorded without position and speed." : "");
  facts($("totals"), {
    "Pictures read": t.read, "Analysed": t.analysed, "Skipped, too late": t.skipped,
    "Analysed a second": t.fps.toFixed(1), "Arrival to result, mean": `${t.delay_ms_mean.toFixed(0)} ms`,
    "Arrival to result, P95": `${t.delay_ms_p95.toFixed(0)} ms`, "CPU (100% is one core)": `${t.cpu_percent}%`,
    "Memory, highest": `${t.memory_mb_max.toFixed(0)} MB`, "Detections": pairs(t.detected),
    "Decisions": pairs(t.decisions), "Why": pairs(t.reasons), "Visibility": pairs(t.visibility),
    "Events: candidates": t.candidates, "Events: confirmed": t.confirmed, "Camera or GPS faults": t.faults,
  });
}

/** One short text for each part, from the camera to the rider. */
function drawSteps() {
  if (!latest || !shown) return;
  const old = age > OLD_S && !latest.finished;
  const kinds = {};
  for (const { label } of shown.objects) kinds[label] = (kinds[label] ?? 0) + 1;
  const has = (decision) => shown.objects.some((o) => o.decision === decision);
  const mine = feeds[$("rider").value], screen = $("warning").dataset.screen;
  const texts = {
    camera: old ? ["bad", "No new pictures"] : latest.finished ? ["", "Video has ended"]
      : ["good", `${LIVE ? "Live" : "Playing"}, ${latest.totals.fps.toFixed(1)} pictures a second`],
    detect: ["good", Object.entries(kinds).map(([kind, n]) => `${n} ${kind}`).join(", ") || "Nothing in view"],
    decide: has("CONFIRMED_OBSTRUCTION") ? ["bad", "Hazard confirmed"]
      : has("STATIONARY_CANDIDATE") ? ["warn", "Standing still, checking"]
        : near.length ? ["warn", "Something close ahead"]
          : latest.location_state === "NOT_CONFIGURED" ? ["", "Cannot confirm: no speed"] : ["good", "No hazard here"],
    server: mine?.failure ? ["bad", "Not reachable"] : ["good", `Working, ${stored} active hazard${stored === 1 ? "" : "s"}`],
    rider: screen === "alert" ? ["warn", "Warned"]
      : $("near").dataset.close === "true" && !$("near").hidden ? ["warn", "This rider warned"] : ["", "No warning"],
  };
  for (const [step, [level, text]] of Object.entries(texts)) {
    const item = $("steps").querySelector(`[data-step=${step}]`);
    item.dataset.level = level;
    item.lastChild.textContent = text;
  }
}

function drawState() {
  const seen = shown.visibility;
  facts($("state"), {
    "Visibility": seen.class + (seen.reason ? ` (${reasonText(seen.reason)})` : ""),
    "Camera": [...new Set([shown.camera_state, ...shown.camera_reasons])].map(words).join(", "),
    "Camera's position": latest.simulated ? `SIMULATED, ${words(latest.location_state)}` : words(latest.location_state),
    "Rider's position": "SIMULATED",
  });
}

function signedIn() {
  $("login").hidden = true;
  document.body.dataset.signed = "yes";
  sessionStorage.setItem("avyukt-admin", token);
}

async function pictures(run) {
  let before = "";
  while (run === running) {
    try {
      const response = await get(LIVE ? "/api/v1/live" : "/api/v1/replay");
      age = Number(response.headers.get("X-Age-S"));
      const data = await response.json();
      if (run !== running) return;
      if (playing !== data.started_at) startOver(run);
      playing = data.started_at;
      latest = data;
      arrived = performance.now();
      const known = results.get(data.pass) ?? [];
      const newest = known.at(-1)?.frame ?? -1; // a live picture has no time
      known.push(...(data.recent ?? []).filter((r) => r.frame > newest));
      results = new Map([...results].filter(([pass]) => pass >= data.pass - 1)).set(data.pass, known.slice(-60));
      const id = `${data.started_at} ${data.pass} ${data.frame} ${data.finished}`;
      if (id !== before) {
        drawNumbers(data);
        if (!video) {
          drawResult(data);
          caption(data.pass, data.video_time_s, data.frame);
          await drawPicture(data).catch(() => { $("caption").textContent += ". This picture cannot be shown"; });
        }
        before = id;
      }
      $("content").hidden = false;
      document.body.dataset.seen = "yes";
      signedIn();
      if (data.finished) show("warn", "Connected. The video has ended");
      else if (age > OLD_S) show("bad", `Connected, but the picture is ${Math.round(age)} s old`);
      else show("good", "Connected");
    } catch (error) {
      if (run !== running) return;
      if (error instanceof Unauthorized) return signOut("That token was not accepted.");
      const text = failureText({ online: navigator.onLine, status: error.status });
      if (error.status === 404) { // the token was accepted, but nothing is playing
        signedIn();
        latest = null;
        $("content").hidden = true;
        delete document.body.dataset.seen;
        show("none", LIVE ? "No camera connected" : "Waiting for a video");
        await new Promise((resolve) => setTimeout(resolve, RESULTS_MS));
        continue;
      }
      show("bad", latest ? `Reconnecting. ${text} The picture is old` : text);
      $("problem").textContent = text;
    }
    await new Promise((resolve) => setTimeout(resolve, video ? RESULTS_MS : PICTURE_MS));
  }
}

async function ask(name, position) {
  const known = feeds[name] ??= {};
  known.position = position;
  try {
    const response = await fetch("/api/v1/events/nearby", { method: "POST", body: JSON.stringify(position),
      headers: { "Content-Type": "application/json" }, signal: AbortSignal.timeout(4000) });
    if (!response.ok) throw new Error("refused");
    known.feed = checkFeed(await response.json());
    known.feedAt = Date.now();
    known.failure = null;
    return known.feed.events;
  } catch {
    known.failure = navigator.onLine ? "UNREACHABLE" : "OFFLINE";
    return null;
  }
}

function eventRow(event) {
  const row = element("tr", undefined, { event: event.event_id });
  const cell = (label, text, data = {}) => row.append(element("td", text, { label, ...data }));
  const mine = feeds[$("rider").value]?.feed;
  const { result, why } = judge(event, mine?.events ?? []);
  const left = Math.max(0, Math.round((Date.parse(event.expires_at) - Date.now()) / 1000));
  cell("State", event.state, { state: event.state });
  cell("What", eventName(event));
  cell("Confidence", event.confidence.toFixed(2));
  cell("Position", typeof event.latitude === "number"
    ? `${event.latitude.toFixed(5)}, ${event.longitude.toFixed(5)}${event.simulated ? " (SIMULATED)" : ""}` : "Not known");
  cell("Direction", event.affects_all_directions ? "Both" : event.road_direction_deg === null ? "Not known" : `${Math.round(event.road_direction_deg)}°`);
  cell("Last seen", whenText(event.observed_at, new Date()));
  cell("Runs out", event.state === "EXPIRED" ? "Expired" : `in ${left} s`);
  cell("This rider", result === "ALERT" ? "Warned" : `Not warned: ${why}`);
  return row;
}

function drawRider() {
  drawWho(latest && hazardNow, feeds);
  const known = feeds[$("rider").value] ?? {};
  const current = view({ now: Date.now(), positionAt: Date.now(), ...known });
  if (current.screen === "alert" && $("warning").dataset.screen !== "alert") announce(current.headline, true);
  $("warning").dataset.screen = current.screen;
  $("headline").textContent = current.headline;
  $("detail").textContent = current.screen === "quiet" && latest?.location_state === "NOT_CONFIGURED"
    ? "There is no position, so nothing here can be matched to a rider. This does not mean the road is clear."
    : current.detail;
}

function drawEvents(events) {
  if (!events.length) return $("events").replaceChildren(element("p", "None so far.", { empty: true }));
  const head = element("thead"), names = element("tr"), body = element("tbody"), all = element("table");
  body.append(...events.slice(0, 20).map(eventRow));
  names.append(...[...body.rows[0].cells].map((cell) => element("th", cell.dataset.label)));
  head.append(names);
  all.append(head, body);
  return $("events").replaceChildren(all);
}

function writeLog(lines) {
  for (const { rider, event, result, why } of lines) {
    addToLog(result, ` ${RIDERS[rider]}: ${eventName(event)}. ${why}`);
  }
}

function addToLog(result, text) {
  const item = element("li", undefined, { result });
  item.append(element("b", result, { result }), text);
  $("log").prepend(item);
  while ($("log").children.length > 50) $("log").lastChild.remove();
  $("none").hidden = true;
}

async function events(run) {
  while (run === running) {
    if (latest) {
      try {
        const mine = async (status) => splitEvents(checkEvents(await (await get(`/api/v1/events?status=${status}`)).json()).events)
          .hazards.filter((e) => e.node_id === latest.node_id
            && !(Date.parse(e.first_observed_at) < Date.parse(latest.started_at))); // not of the video before
        const [active, closed] = await Promise.all([mine("active"), mine("closed")]);
        const answers = Object.fromEntries(await Promise.all(Object.keys(RIDERS).map(async (name) =>
          [name, await ask(name, riderPosition(name, active[0] ?? null))])));
        if (run !== running) return;
        // The made-up riders of all pages stand at the same place: without a hazard of this
        // camera, what they are told about belongs to another one.
        if (!active.length) for (const { feed } of Object.values(feeds)) if (feed) feed.events = [];
        stored = active.length;
        hazardNow = active[0] ?? null;
        drawRider();
        writeLog(outcomes.next(active, answers));
        drawEvents([...active, ...closed]);
      } catch {
        // The picture loop reports the connection.
      }
    }
    await new Promise((resolve) => setTimeout(resolve, latest ? EVENTS_MS : 200));
  }
}

function signOut(message) {
  running += 1;
  latest = null;
  closeVideo();
  delete document.body.dataset.signed;
  sessionStorage.removeItem("avyukt-admin");
  $("content").hidden = true;
  $("login").hidden = false;
  show("none", "");
  $("problem").textContent = message;
}

function begin() {
  running += 1;
  closeVideo();
  results = new Map();
  $("problem").textContent = "";
  playing = undefined;
  pictures(running);
  events(running);
}

$("rider").append(...Object.entries(RIDERS).map(([name, text]) => Object.assign(element("option", text), { value: name })));
$("rider").addEventListener("change", drawRider);
setInterval(() => { drawRider(); drawSteps(); }, 500);
setInterval(follow, 250);
$("login").addEventListener("submit", (submitted) => {
  submitted.preventDefault();
  token = $("token").value.trim();
  begin();
});
if (token) begin();
