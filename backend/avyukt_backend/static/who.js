// The road from above: the hazard, the three simulated riders, and whom the server warned.

import { RIDERS, eventName } from "./replay-logic.js";
import { who } from "./who-logic.js";

const section = document.getElementById("who");
const RESULT = { warned: "WARNED", not: "Not warned", unknown: "Not known" };
// India drives on the left: to the right on the upper lane, back on the lower one.
section.innerHTML = `
  <h2>Who gets the warning</h2>
  <p class="small">Hazard: <b></b>. The riders are SIMULATED, the decisions come from the server.</p>
  <svg viewBox="0 0 1000 190" aria-hidden="true">
    <rect class="road" y="30" width="1000" height="130"/><path class="middle" d="M0 95H1000"/>
    <path class="signal" d="M470 62H165"/>
    <circle class="ring" cx="505" cy="62" r="24"/><path class="sign" d="M505 40 527 80H483Z"/><path class="mark" d="M505 53V67M505 72V75"/>
    <path data-rider="approaching" d="M100 46 142 62 100 78 111 62Z"/>
    <path data-rider="past" d="M850 46 892 62 850 78 861 62Z"/>
    <path data-rider="opposite" d="M760 112 718 128 760 144 749 128Z"/>
  </svg>
  <ul></ul>`;
const list = section.querySelector("ul");
list.append(...Object.entries(RIDERS).map(([name, words]) => {
  const item = document.createElement("li");
  item.dataset.rider = name;
  item.innerHTML = "<b></b><span></span><small></small>";
  item.querySelector("span").textContent = words;
  return item;
}));

export function drawWho(event, feeds) {
  const riders = who(event, feeds, Date.now());
  section.hidden = !riders;
  if (!riders) return;
  section.querySelector("p b").textContent = eventName(event);
  for (const { name, state, text } of riders) {
    for (const part of section.querySelectorAll(`[data-rider=${name}]`)) part.dataset.state = state;
    const item = list.querySelector(`[data-rider=${name}]`);
    item.querySelector("b").textContent = RESULT[state];
    item.querySelector("small").textContent = text;
  }
  section.dataset.warned = riders[0].state === "warned";
}
