// The panel with the readings of the board's sensors. replay.js signs in.

import { conditions } from "./environment-logic.js";

const EVERY_MS = 3000;
const panel = document.getElementById("environment");

async function update() {
  if (!document.body.dataset.signed) return;
  let data = null, age = Infinity;
  try {
    const response = await fetch("/api/v1/environment", {
      headers: { Authorization: `Bearer ${sessionStorage.getItem("avyukt-admin")}` }, signal: AbortSignal.timeout(4000) });
    if (response.ok) {
      data = await response.json();
      age = Number(response.headers.get("X-Age-S"));
    }
  } catch { /* the page itself says when the server is gone; here no value may stay */ }
  const shown = conditions(data, age);
  for (const part of ["light", "lux", "temperature", "pressure", "state"]) {
    panel.querySelector(`[data-part=${part}]`).textContent = shown[part];
  }
  panel.dataset.level = shown.level;
}
new MutationObserver(update).observe(document.body, { attributeFilter: ["data-signed"] });
setInterval(update, EVERY_MS);
update();
