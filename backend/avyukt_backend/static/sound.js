// A tone and a spoken warning, and the button that turns both off.

import { hindi } from "./hindi.js";
import { Announcer } from "./sound-logic.js";

const announcer = new Announcer(), audio = window.AudioContext ? new AudioContext() : null;
const button = document.createElement("button"), language = document.createElement("select");
let on = localStorage.getItem("avyukt-sound") !== "off";
let unlocking = false; // this click only allows the sound that the browser had held back

const blocked = () => audio?.state === "suspended";
function label() {
  button.textContent = !on ? "Sound is off" : blocked() ? "Click here for sound" : "Sound is on";
  button.setAttribute("aria-pressed", on);
}

const hasHindi = () => Boolean(window.speechSynthesis?.getVoices().some((voice) => /^hi\b/i.test(voice.lang)));
/** The choice appears only where Hindi can really be spoken. */
const offer = () => { language.hidden = !hasHindi(); };

function tones(urgent) {
  if (!audio || blocked()) return;
  for (const offset of urgent ? [0, 0.25, 0.5] : [0]) {
    const tone = audio.createOscillator(), volume = audio.createGain();
    tone.frequency.value = urgent ? 1000 : 700;
    volume.gain.value = 0.25;
    tone.connect(volume).connect(audio.destination);
    tone.start(audio.currentTime + offset);
    tone.stop(audio.currentTime + offset + 0.18);
  }
}

/** urgent: a confirmed hazard, not only something close. */
export function announce(text, urgent = false) {
  if (!on || document.hidden || !announcer.say(text, Date.now(), urgent)) return;
  tones(urgent);
  if (!("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  const inHindi = language.value === "hi" && hasHindi() ? hindi(text) : null;
  const speech = new SpeechSynthesisUtterance(inHindi ?? text);
  speech.lang = inHindi ? "hi-IN" : "en-IN";
  speechSynthesis.speak(speech);
}

// Browsers allow sound only after a click or a key on the page.
for (const kind of ["pointerdown", "keydown"]) {
  document.addEventListener(kind, (event) => {
    if (!blocked()) return;
    unlocking = on && kind === "pointerdown" && event.target === button;
    audio.resume().then(label);
  });
}
button.addEventListener("click", () => {
  if (!unlocking) {
    on = !on;
    localStorage.setItem("avyukt-sound", on ? "on" : "off");
    if (!on) window.speechSynthesis?.cancel();
  }
  unlocking = false;
  label();
});
audio?.addEventListener("statechange", label);
button.id = "sound";
button.type = "button";
label();
language.id = "language";
language.setAttribute("aria-label", "Language of the spoken warnings");
for (const [value, name] of [["en", "English"], ["hi", "हिन्दी"]]) language.append(new Option(name, value));
language.value = localStorage.getItem("avyukt-language") === "hi" ? "hi" : "en";
language.addEventListener("change", () => localStorage.setItem("avyukt-language", language.value));
window.speechSynthesis?.addEventListener("voiceschanged", offer); // the voices load later
offer();
document.querySelector("main > header").append(button, language);
