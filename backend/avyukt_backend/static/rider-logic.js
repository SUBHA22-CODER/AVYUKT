// Decides what the rider sees and hears. No browser APIs, so it can be tested.

export const FEED_STALE_MS = 8000;
export const GPS_STALE_MS = 10000;
export const UNAVAILABLE_TEXT =
  "Hazard information is unavailable. Continue to follow road conditions and signs.";

/** state: {now, position, positionAt, gpsError, feed, feedAt}. Times in ms. */
export function view(state) {
  const gpsFresh = state.position && state.now - state.positionAt <= GPS_STALE_MS;
  const feedFresh = state.feed && state.now - state.feedAt <= FEED_STALE_MS;

  const gps = state.gpsError
    ? { text: state.gpsError, level: "bad" }
    : !state.position
      ? { text: "Searching", level: "warn" }
      : !gpsFresh
        ? { text: "Lost", level: "bad" }
        : state.position.accuracy_m > 50
          ? { text: "Poor", level: "warn" }
          : { text: "Good", level: "good" };
  const network = feedFresh
    ? { text: "Live", level: "good" }
    : state.feed || state.feedFailed
      ? { text: "Unavailable", level: "bad" }
      : { text: "Connecting", level: "warn" };
  const coverage = !feedFresh
    ? { text: "Unknown", level: "none" }
    : {
        ACTIVE: { text: "Working", level: "good" },
        DEGRADED: { text: "Faulty", level: "warn" },
        NONE: { text: "None", level: "none" },
      }[state.feed.coverage];
  const status = { gps, network, coverage };

  if (!gpsFresh || !feedFresh) {
    const starting = !state.gpsError && !state.feedFailed && !(state.position && state.feed);
    return starting
      ? { screen: "waiting", headline: "Getting ready", detail: "Waiting for GPS and the hazard feed.", status, hazard: null }
      : { screen: "unavailable", headline: "Hazard information unavailable", detail: "Follow road conditions and signs.", status, hazard: null };
  }

  // Events also run out between polls.
  const age = (state.now - state.feedAt) / 1000;
  const live = state.feed.events.filter((e) => e.expires_in_s > age);
  const alert = live.find((e) => e.alert);
  if (alert) {
    return { screen: "alert", headline: alert.message, detail: describe(alert, age), status, hazard: alert };
  }
  if (live.length) {
    const e = live[0];
    const what = e.event_type === "stationary_obstruction" ? "possible obstruction" : "reduced visibility";
    const kind = e.validation_state === "CANDIDATE" ? "Unconfirmed" : "Uncertain";
    return { screen: "note", headline: `${kind} report: ${what}`, detail: describe(e, age), status, hazard: e };
  }
  const detail = {
    ACTIVE: "This does not mean the road is clear.",
    DEGRADED: "The camera here has a fault, so hazards may be missed.",
    NONE: "There is no working camera on this stretch.",
  }[state.feed.coverage];
  return { screen: "quiet", headline: "No hazards reported", detail, status, hazard: null };
}

function describe(event, age) {
  const seconds = Math.round(event.age_s + age);
  const seen = seconds < 60 ? `${seconds} s` : `${Math.round(seconds / 60)} min`;
  const direction = event.match === "UNCERTAIN" ? " It may not be on your road." : "";
  return `About ${event.distance_m} m away, seen ${seen} ago.${direction}`;
}

const severity = (event) => (event.visibility_class === "SEVERE" ? 2 : 1);

/** Remembers what has been announced so one hazard is not repeated. */
export class Announcer {
  #announced = new Map();
  #unavailable = false;

  /** Returns text to speak now, or null. */
  next(current) {
    if (current.screen === "unavailable") {
      const first = !this.#unavailable;
      this.#unavailable = true;
      return first ? UNAVAILABLE_TEXT : null;
    }
    if (current.screen === "waiting") return null;
    this.#unavailable = false;
    if (current.screen !== "alert") return null;
    const { event_id: id } = current.hazard;
    if ((this.#announced.get(id) ?? 0) >= severity(current.hazard)) return null;
    this.#announced.set(id, severity(current.hazard));
    return current.hazard.message;
  }
}
