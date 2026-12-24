// Decides what the rider sees and hears. No browser APIs, so it can be tested.

export const FEED_STALE_MS = 8000;
export const GPS_STALE_MS = 10000;
export const UNAVAILABLE_TEXT =
  "Hazard information is unavailable. Continue to follow road conditions and signs.";
const FOLLOW = "Follow road conditions and signs.";
const OLD_REPORT_S = 120;
const MIN_HEADING_SPEED_MPS = 2.5; // the same limit as the server's
const MAP_RADIUS_M = 1000;

const FAILURES = {
  OFFLINE: { text: "Offline", why: "This device has no network connection." },
  UNREACHABLE: { text: "Reconnecting", why: "The server cannot be reached. Trying again." },
  SERVER: { text: "Server fault", why: "The server has a fault. Trying again." },
  BUSY: { text: "Server busy", why: "The server is busy. Trying again." },
  REFUSED: { text: "Refused", why: "The server refused the request." },
  INVALID: { text: "Bad answer", why: "The server's answer could not be understood." },
};

/** Why a request gave no usable answer. status is missing if there was no answer. */
export function failureCode({ online, status }) {
  if (!online) return "OFFLINE";
  if (status === undefined) return "UNREACHABLE";
  if (status >= 500) return "SERVER";
  if (status === 429) return "BUSY";
  return status >= 400 ? "REFUSED" : "INVALID";
}

const isNumber = (value) => Number.isFinite(value);
const isText = (value) => typeof value === "string";
const isFlag = (value) => typeof value === "boolean";
const EVENT_CHECKS = {
  event_id: isText, event_type: isText, message: isText, alert: isFlag, simulated: isFlag,
  affects_all_directions: isFlag, age_s: isNumber, expires_in_s: isNumber, bearing_deg: isNumber,
  distance_m: (v) => isNumber(v) && v >= 0,
  validation_state: (v) => ["CANDIDATE", "CONFIRMED"].includes(v),
  severity: (v) => Object.hasOwn(SEVERITIES, v), match: (v) => ["MATCH", "UNCERTAIN"].includes(v),
  match_reasons: Array.isArray,
  location_accuracy_m: (v) => v === null || isNumber(v),
};

/** Returns the server's answer, or throws. One bad hazard makes the whole answer
 *  unusable, because leaving it out would hide it from the rider. */
export function checkFeed(data) {
  if (!data || !["ACTIVE", "DEGRADED", "NONE"].includes(data.coverage) || !Array.isArray(data.events)) {
    throw new Error("not a hazard answer");
  }
  for (const event of data.events) {
    for (const [name, check] of Object.entries(EVENT_CHECKS)) {
      if (!event || !check(event[name])) throw new Error(`bad hazard field: ${name}`);
    }
  }
  return data;
}

const SEVERITIES = { LOW: "Low", MEDIUM: "Medium", HIGH: "High" };
const KINDS = { stationary_obstruction: "Stopped vehicle or object", visibility_degradation: "Reduced visibility" };
const UNSURE = {
  POOR_GPS_ACCURACY: "Your GPS is not accurate",
  HEADING_UNRELIABLE: "Your riding direction is not known",
  NOT_CLEARLY_AHEAD: "Not straight ahead",
  WITHIN_GPS_ERROR: "Very close to you",
  ROAD_DIRECTION_UNKNOWN: "Side of the road not known",
  DIRECTION_UNCLEAR: "May be on another road",
};

/** Whether the hazard concerns the rider. The server leaves out those that do not. */
export function directionText(event) {
  const side = event.affects_all_directions ? "Both directions" : "Your direction";
  if (event.match !== "UNCERTAIN") return `${side}, ahead`;
  const reason = UNSURE[event.match_reasons?.[0]] ?? "May not be on your road";
  return event.affects_all_directions ? `${side}. ${reason}` : reason;
}

function seenAgo(seconds) {
  return seconds < 60 ? `${Math.round(seconds)} s ago` : `${Math.round(seconds / 60)} min ago`;
}

function listItem(event, index, age) {
  return {
    number: index + 1, id: event.event_id, kind: event.event_type,
    what: event.visibility_class === "SEVERE" ? "Severely reduced visibility"
      : KINDS[event.event_type] ?? "Other hazard",
    level: event.severity, severity: SEVERITIES[event.severity],
    distance_m: event.distance_m, distance: `${event.distance_m} m`,
    bearing_deg: event.bearing_deg, accuracy_m: event.location_accuracy_m,
    seen: seenAgo(event.age_s + age), old: event.age_s + age > OLD_REPORT_S,
    direction: directionText(event), confirmed: event.validation_state === "CONFIRMED",
    simulated: event.simulated === true, reports: event.reports ?? 1,
  };
}

/** The heading to turn the map by, or null if it means nothing at this speed. */
export function usableHeading(position) {
  const { heading_deg: heading = null, speed_mps: speed = null } = position ?? {};
  return heading !== null && speed !== null && speed >= MIN_HEADING_SPEED_MPS ? heading : null;
}

/** Where to draw each hazard: the rider is at 0,0 and 1 is one kilometre. */
export function mapModel(hazards, heading) {
  const markers = hazards.map((hazard) => {
    const angle = ((hazard.bearing_deg - (heading ?? 0)) * Math.PI) / 180;
    const distance = Math.min(1, hazard.distance_m / MAP_RADIUS_M);
    return { ...hazard, x: Math.sin(angle) * distance, y: -Math.cos(angle) * distance,
      radius: Math.min(hazard.accuracy_m ?? 0, 200) / MAP_RADIUS_M };
  });
  return {
    markers,
    up: heading === null ? "North is up" : "Your riding direction is up",
    note: "Distance and direction only. This is not a road map.",
  };
}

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
  const failure = FAILURES[state.failure ?? (state.feedFailed ? "UNREACHABLE" : "")];
  const network = failure
    ? { text: failure.text, level: feedFresh ? "warn" : "bad" }
    : feedFresh
      ? { text: "Live", level: "good" }
      : state.feed
        ? { text: "Reconnecting", level: "bad" }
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
    const starting = !state.gpsError && !failure && !(state.position && state.feed);
    const why = !gpsFresh ? "Your position is not known."
      : failure?.why ?? "The hazard information is too old.";
    return starting
      ? { screen: "waiting", headline: "Getting ready", detail: "Waiting for GPS and the hazard feed.", status, hazard: null,
          hazards: [], note: "Loading. Nothing is known yet." }
      : { screen: "unavailable", headline: "Hazard information unavailable", detail: `${why} ${FOLLOW}`, status, hazard: null,
          hazards: [], note: "No current information. Earlier hazards are hidden because they may have changed." };
  }

  // Events also run out between polls.
  const age = (state.now - state.feedAt) / 1000;
  const live = state.feed.events.filter((e) => e.expires_in_s > age);
  const hazards = live.map((event, index) => listItem(event, index, age));
  const alert = live.find((e) => e.alert);
  if (alert) {
    return { screen: "alert", headline: alert.message, detail: describe(alert, age), status, hazard: alert, hazards, note: "" };
  }
  if (live.length) {
    const e = live[0];
    const what = e.event_type === "stationary_obstruction" ? "possible obstruction" : "reduced visibility";
    const kind = e.validation_state === "CANDIDATE" ? "Unconfirmed" : "Uncertain";
    return { screen: "note", headline: `${kind} report: ${what}`, detail: describe(e, age), status, hazard: e, hazards, note: "" };
  }
  const detail = {
    ACTIVE: "This does not mean the road is clear.",
    DEGRADED: "The camera here has a fault, so hazards may be missed.",
    NONE: "There is no working camera on this stretch.",
  }[state.feed.coverage];
  return { screen: "quiet", headline: "No hazards reported", detail, status, hazard: null,
    hazards, note: "None reported. This does not mean the road is clear." };
}

function describe(event, age) {
  const label = event.simulated ? "Simulated. " : "";
  const direction = event.match === "UNCERTAIN" ? " It may not be on your road." : "";
  return `${label}About ${event.distance_m} m away, seen ${seenAgo(event.age_s + age)}.${direction}`;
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
