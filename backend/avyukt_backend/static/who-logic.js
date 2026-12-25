// Who is warned of a hazard, as the server decided. No page access here.

import { RIDERS, judge } from "./replay-logic.js";
import { view } from "./rider-logic.js";

/** feeds: rider -> what the server last answered. Null without a hazard that has a place. */
export function who(event, feeds, now) {
  if (typeof event?.latitude !== "number") return null;
  return Object.keys(RIDERS).map((name) => {
    const known = feeds[name] ?? {};
    const { screen } = view({ now, positionAt: now, ...known });
    if (screen === "waiting" || screen === "unavailable") {
      return { name, state: "unknown", text: "No current answer from the server" };
    }
    const answer = known.feed.events, { result, why } = judge(event, answer);
    if (result !== "ALERT") return { name, state: "not", text: why };
    const { distance_m: distance } = answer.find((e) => e.event_id === event.event_id);
    const seconds = Math.floor(distance / known.position.speed_mps);
    return { name, state: "warned", text: `Warned ${Math.round(distance)} m away, about ${seconds} s before reaching it` };
  });
}
