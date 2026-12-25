// When a warning is spoken. No page access here, so that it can be tested.

const SAME_MS = 10000, OTHER_MS = 2500;

export class Announcer {
  #text = null;
  #at = -Infinity;

  /** Whether to say it now. urgent: a hazard that was confirmed goes first. */
  say(text, now, urgent = false) {
    const since = now - this.#at;
    if (since < (text === this.#text ? SAME_MS : urgent ? 0 : OTHER_MS)) return false;
    this.#text = text;
    this.#at = now;
    return true;
  }
}
