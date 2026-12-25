// The simulated riders of the replay page. Whether a rider is warned is the server's
// decision; this only places the riders and words the answer. No browser APIs.

export const RIDERS = {
  approaching: "Coming up behind it",
  opposite: "On the other side of the road",
  past: "Already past it",
};
const METRE = 1 / 111195; // degrees of latitude
const AWAY_M = 400;
const NOWHERE = { latitude: 22.5726, longitude: 88.3639, road_direction_deg: 180 }; // made up
const MIN_CONFIDENCE = 0.4; // the same limit as the server's

const placed = (event) => typeof event?.latitude === "number";

/** A made-up position, 400 m from the hazard, or at a made-up place if it has none. */
export function riderPosition(name, event) {
  const at = placed(event) ? event : NOWHERE;
  const road = at.road_direction_deg ?? 180;
  const along = ((name === "approaching" ? road + 180 : road) * Math.PI) / 180;
  return {
    latitude: at.latitude + Math.cos(along) * AWAY_M * METRE,
    longitude: at.longitude + (Math.sin(along) * AWAY_M * METRE) / Math.cos((at.latitude * Math.PI) / 180),
    accuracy_m: 8, speed_mps: 14, heading_deg: name === "opposite" ? (road + 180) % 360 : road,
  };
}

/** What the server's answer for one rider means for one event. */
export function judge(event, answer) {
  const found = answer.find((e) => e.event_id === event.event_id);
  if (found?.alert) return { result: "ALERT", why: found.message ?? "" };
  const why = !placed(event) ? "The event has no position"
    : !found ? "It does not concern this rider: behind, on the other side or too far"
      : found.validation_state === "CANDIDATE" ? "Not confirmed, so riders are not warned"
        : found.confidence < MIN_CONFIDENCE ? "The confidence is too low"
          : "Uncertain match and not close";
  return { result: "REJECTED", why };
}

/** One line for each change, for each rider. */
export class Outcomes {
  #last = new Map(); // rider and event -> {result, observed_at, event}

  next(events, answers) {
    const lines = [];
    for (const [rider, answer] of Object.entries(answers)) {
      if (!answer) continue; // no answer is no news
      for (const event of events) {
        const key = `${rider} ${event.event_id}`;
        const now = judge(event, answer), before = this.#last.get(key);
        this.#last.set(key, { result: now.result, observed_at: event.observed_at, state: event.state, event, rider });
        if (before?.result !== now.result) lines.push({ rider, event, ...now });
        else if (now.result === "ALERT" && before.observed_at !== event.observed_at) {
          lines.push({ rider, event, result: "UPDATED", why: "Seen again" });
        }
      }
      for (const [key, { event, rider: whose }] of this.#last) {
        if (whose !== rider || events.some((e) => e.event_id === event.event_id)) continue;
        this.#last.delete(key);
        lines.push({ rider, event, result: "EXPIRED", why: "No longer active" });
      }
    }
    return lines;
  }
}

// The video is played this long after the camera program read it, so that the result for a
// picture is already here when the picture is shown.
export const LAG_S = 1.5;

/** Where the video should be now, in seconds. waited: since the answer arrived. */
export const videoTarget = (data, age, waited) => data.video_time_s + data.behind_s + age + waited - LAG_S;

/** How to get there: a jump if far off, otherwise slightly faster or slower. */
export function steer(current, target) {
  if (target < 0) return null; // the pass before is still being shown
  const off = target - current;
  if (Math.abs(off) > 0.75) return { seek: target, rate: 1 };
  return { rate: Math.abs(off) < 0.05 ? 1 : 1 + Math.max(-0.1, Math.min(0.1, off / 2)) };
}

/** The result that belongs to this moment. Five a second are analysed, so 0.1 s apart. */
export function nearest(results, time, within = 0.11) {
  const best = results.reduce((a, b) =>
    (a && Math.abs(a.video_time_s - time) <= Math.abs(b.video_time_s - time) ? a : b), null);
  return best && Math.abs(best.video_time_s - time) <= within ? best : null;
}

const REASONS = {
  NO_SPEED: "speed not known", FEW_SAMPLES: "seen too briefly", BIKE_TOO_SLOW: "motorcycle too slow",
  TOO_DARK: "too dark to judge", COLLECTING_SAMPLES: "collecting pictures",
  HORIZON_NOT_IN_VIEW: "horizon not in view", NOT_CONFIGURED: "not recorded with this video",
  FIXED_CAMERA: "fixed camera, place made up", POSSIBLE_QUEUE: "may be a queue", LOW_CONFIDENCE: "not sure enough",
  NOT_STOPPED_IN_LANE: "not judged as stopped in the lane", NONE: "no reason given",
};
export const reasonText = (code) => REASONS[code] ?? String(code).toLowerCase().replaceAll("_", " ");

const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);

/** One detected object, in words for everybody. */
export function describe({ label, decision, reason }) {
  const name = capital(label), seconds = /^stopped (\d+) s$/.exec(reason)?.[1];
  const still = seconds ? `standing still for ${seconds} s` : "standing still";
  if (decision === "CONFIRMED_OBSTRUCTION") return `${name}, ${still}: hazard confirmed`;
  if (decision === "STATIONARY_CANDIDATE") return `${name}, ${still}: being checked`;
  if (decision === "MOVING") return `${name}, moving: no hazard`;
  if (decision === "STATIONARY_BESIDE_PATH") return `${name}, standing beside the path: no hazard`;
  if (decision === "NOT_STOPPED_IN_LANE") return `${name}: not standing in the road area`;
  return `${name}: not sure${reason && reason !== "NONE" ? ` (${reasonText(reason)})` : ""}`;
}

export const eventName = ({ event_type: type, object_label: label, visibility_class: seen }) => (
  type === "stationary_obstruction" ? `Stopped ${label ?? "object"}`
    : type === "visibility_degradation" ? `Poor visibility${seen ? ` (${seen.toLowerCase()})` : ""}` : capital(reasonText(type)));

// Typical heights in metres. Only for a rough "close" or "not close", never shown as a distance.
const HEIGHT_M = { person: 1.7, bicycle: 1.1, motorcycle: 1.2, car: 1.5, bus: 3, truck: 3, dog: 0.6, cow: 1.4, horse: 1.6, sheep: 0.8 };
const CLOSE_M = 8, CAMERA_M = 1.2, LOWEST_HORIZON = 0.65;

/**
 * What is close and in the middle of the picture of a moving camera, now and in one of the
 * two pictures before. Needs no speed, so it cannot tell whether it stands still. A typical
 * phone lens is assumed. Things taller than the camera must reach up to about the horizon;
 * what does not is a part of the motorcycle, such as a mirror. For the page only: it makes no hazard event and warns no other rider.
 */
export function closeAhead(pictures, width, height) {
  const lens = (width / 2) / Math.tan(((width < height ? 40 : 65) / 2) * (Math.PI / 180));
  const close = ({ objects }) => objects.filter(({ label, box: [x1, y1, x2, y2] }) =>
    HEIGHT_M[label] && Math.abs((x1 + x2) / 2 / width - 0.5) < 0.2 && (HEIGHT_M[label] * lens) / (y2 - y1) < CLOSE_M
    && (HEIGHT_M[label] <= CAMERA_M || y1 / height < LOWEST_HORIZON));
  const [now, ...before] = pictures.slice(-3).reverse();
  if (!now) return [];
  const known = new Set(before.flatMap(close).map((o) => o.label));
  return close(now).filter((o) => known.has(o.label));
}
