// Text for the operations console. No page access here, so that it can be tested.

const plain = (code) => (code ?? "unknown").toLowerCase().replaceAll("_", " ");

export function describeEvent(event) {
  switch (event.event_type) {
    case "stationary_obstruction": return `Stationary ${event.object_label ?? "object"}`;
    case "visibility_degradation": return `Visibility ${event.visibility_class}`;
    default: return `Fault: ${plain(event.health_state)}`;
  }
}

// The same limit as the warning in the node's log.
export function clockText(offset) {
  if (offset === null || offset === undefined) return "N/A";
  if (Math.abs(offset) <= 5) return "Correct";
  return `Wrong: ${Math.abs(offset).toFixed(0)} s ${offset > 0 ? "ahead" : "behind"}`;
}

export function locationText(node) {
  if (node.mode !== "mobile") return "Fixed";
  if (!node.location_state) return "Not reported";
  if (node.location_state === "NO_SPEED") return "Known, but no speed";
  return node.location_state === "OK" ? "Known" : `Not known (${plain(node.location_state)})`;
}
