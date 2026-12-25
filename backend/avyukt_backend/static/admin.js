// The upload form of the admin page. replay.js, which this page loads too, signs in and
// switches to the new video by itself as soon as the first result of it arrives.

const $ = (id) => document.getElementById(id);
const KINDS = ["mp4", "mov", "m4v", "webm", "mkv", "avi", "3gp"];
const HINTS = {
  fixed: "A vehicle must stand in the blue area for 15 s to be confirmed. The position is made up.",
  motorcycle: "Objects are detected, but no hazard can be confirmed: the video has no speed.",
};
const DEMOS = {
  ride: ["Simulated motorcycle ride", "Drawn road. A car stands ahead, and the rider behind is warned after about 10 seconds. Drawn trees are sometimes taken for people."],
  car: ["Real stopped car", "Night camera. The warning comes after 15 seconds."],
  traffic: ["Real passing traffic", "Cars drive by or are parked beside the road. No warning may come."],
  night: ["Real night ride", "Our own motorcycle video. Shows what is close ahead. Without GPS nothing is sent to others."],
};
const PROBLEMS = {
  UNREADABLE: "This file cannot be read as a video. The one before is still playing.",
  STOPPED: "The analysis stopped before the end. Please try another video.",
  401: "The token is no longer accepted. Please reload the page.",
  404: "This server takes no uploads. Start it with scripts/run_dashboard.py.",
  413: "The video is larger than 500 MB. Please shorten it.",
};
const headers = () => ({ Authorization: `Bearer ${sessionStorage.getItem("avyukt-admin")}` });
const say = (text, level = "none") => { $("uploadState").textContent = text; $("uploadState").dataset.level = level; };

/** fetch cannot report how much has been sent. */
function send(file, query) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `/api/v1/replay/video?${query}`);
    for (const [name, value] of Object.entries(headers())) request.setRequestHeader(name, value);
    request.upload.onprogress = ({ loaded, total }) => { if (total) $("progress").value = loaded / total; };
    request.onload = () => (request.status === 202 ? resolve(JSON.parse(request.response).id)
      : reject(new Error(PROBLEMS[request.status] ?? "The server refused the video.")));
    request.onerror = () => reject(new Error("The upload was interrupted. Please try again."));
    request.send(file);
  });
}

async function ask(path, method = "GET") {
  const response = await fetch(path, { method, headers: headers(), signal: AbortSignal.timeout(5000) });
  if (!response.ok) throw new Error(PROBLEMS[response.status] ?? "The server refused this.");
  return response.json();
}

function busy(on) {
  for (const button of document.querySelectorAll("#choose button")) button.disabled = on;
}

async function startDemo(name, chosen) {
  busy(true);
  try {
    say(`Starting: ${DEMOS[name][0]}`);
    await untilRunning((await ask(`/api/v1/replay/demos/${name}`, "POST")).id);
    for (const button of $("demos").children) button.setAttribute("aria-pressed", button === chosen);
    say(`Playing: ${DEMOS[name][0]}. The rider view shows the same.`, "good");
    goToVideo();
  } catch (error) {
    say(error.message, "bad");
  } finally {
    busy(false);
  }
}

/** Only those whose video is on this computer. */
async function showDemos() {
  if (!document.body.dataset.signed || $("demos").children.length) return;
  const { demos } = await ask("/api/v1/replay/demos").catch(() => ({ demos: [] }));
  $("demos").replaceChildren(...demos.filter((name) => DEMOS[name]).map((name) => {
    const button = document.createElement("button"), title = document.createElement("b");
    title.textContent = DEMOS[name][0];
    button.type = "button";
    button.setAttribute("aria-pressed", "false");
    button.append(title, DEMOS[name][1]);
    button.addEventListener("click", () => startDemo(name, button));
    return button;
  }));
}
new MutationObserver(showDemos).observe(document.body, { attributeFilter: ["data-signed"] });
showDemos();

async function untilRunning(id) {
  for (const end = Date.now() + 60000; Date.now() < end;) {
    const response = await fetch("/api/v1/replay/upload", { headers: headers(), signal: AbortSignal.timeout(5000) }).catch(() => null);
    const status = response?.ok ? await response.json() : {};
    if (status.id === id && status.state === "RUNNING") return;
    if (status.id === id && status.state === "FAILED") throw new Error(PROBLEMS[status.reason]);
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error("The analysis did not start. Is scripts/run_dashboard.py still running?");
}

/** The new video plays below the choices. */
async function goToVideo() {
  for (const end = Date.now() + 20000; $("content").hidden && Date.now() < end;) await new Promise((resolve) => setTimeout(resolve, 200));
  $("content").scrollIntoView({ block: "start" });
}

function choose() {
  $("road").hidden = $("camera").value !== "fixed";
  $("hint").textContent = HINTS[$("camera").value];
}
$("camera").addEventListener("change", choose);
$("roadTop").addEventListener("input", () => { $("shownTop").textContent = $("roadTop").value; });
choose();

$("upload").addEventListener("submit", async (submitted) => {
  submitted.preventDefault();
  const file = $("file").files[0], kind = file.name.split(".").pop().toLowerCase();
  if (!KINDS.includes(kind)) return say(`Please choose a video: ${KINDS.join(", ")}.`, "bad");
  $("send").disabled = true;
  $("progress").value = 0;
  $("progress").hidden = false;
  try {
    say("Uploading to this computer");
    const id = await send(file, new URLSearchParams({ camera: $("camera").value, kind, road_top: $("roadTop").value }));
    say("Checking the video");
    await untilRunning(id);
    for (const button of $("demos").children) button.setAttribute("aria-pressed", "false");
    say("Playing your video. The rider view shows the same.", "good");
    goToVideo();
  } catch (error) {
    say(error.message, "bad");
  } finally {
    $("send").disabled = false;
    $("progress").hidden = true;
  }
});
