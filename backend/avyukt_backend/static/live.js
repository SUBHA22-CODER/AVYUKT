// Connects and disconnects the phone. replay.js, which this page loads too, signs in and
// shows the picture by itself as soon as there is one.

const $ = (id) => document.getElementById(id);
const HINTS = {
  fixed: "A vehicle must stand in the blue area for 15 s to be confirmed. The position is made up.",
  motorcycle: "Shows what is found and what is close ahead. No hazard can be confirmed without speed.",
};
const say = (text, level = "none") => { $("cameraState").textContent = text; $("cameraState").dataset.level = level; };
let connected = false, working = false;

async function ask(method, body) {
  const response = await fetch("/api/v1/live/camera", {
    method, signal: AbortSignal.timeout(30000), body: body && JSON.stringify(body),
    headers: { Authorization: `Bearer ${sessionStorage.getItem("avyukt-admin")}`, "Content-Type": "application/json" },
  });
  const answer = await response.json();
  if (response.ok) return answer.connected;
  if (response.status === 403) throw new Error(`Please open this page on the laptop as http://127.0.0.1:${location.port}/admin/live to connect a camera.`);
  throw new Error(answer.error?.message ?? "The server refused this.");
}

function show(now) {
  connected = now;
  $("leave").hidden = !now;
}

async function run(text, action) {
  working = true;
  $("join").disabled = $("leave").disabled = true;
  say(text);
  try {
    await action();
  } catch (error) {
    say(error.name === "TimeoutError" ? "The laptop does not answer. Please try again." : error.message, "bad");
  } finally {
    working = false;
    $("join").disabled = $("leave").disabled = false;
  }
}

$("phone").addEventListener("submit", (submitted) => {
  submitted.preventDefault();
  run("Asking the phone", async () => {
    const login = { address: $("address").value.trim(), user: $("user").value.trim(), password: $("password").value,
      camera: $("camera").value, road_top: Number($("roadTop").value) };
    show(await ask("POST", login));
    $("password").value = "";
    say("Connected. The picture appears in a few seconds.", "good");
  });
});
$("leave").addEventListener("click", () => run("Disconnecting", async () => {
  show(await ask("DELETE"));
  say("Disconnected.");
}));

function choose() {
  $("road").hidden = $("camera").value !== "fixed";
  $("hint").textContent = HINTS[$("camera").value];
}
$("camera").addEventListener("change", choose);
$("roadTop").addEventListener("input", () => { $("shownTop").textContent = $("roadTop").value; });
choose();

/** The camera program can end by itself, and the page can be opened again while it runs. */
setInterval(async () => {
  if (!document.body.dataset.signed || working) return;
  const now = await ask("GET").catch(() => null);
  if (now === null || working) return;
  if (connected && !now) say("The camera program stopped. Please connect again.", "bad");
  show(now);
}, 3000);
