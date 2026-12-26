import path from "node:path";
// The real pages in a real browser. Run with: python scripts/run_browser_tests.py
// Positions, hazards and nodes are made up. Speech, vibration and GPS are stand-ins.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { after, before, describe, test } from "node:test";
import { sleep, startBrowser, startProxy } from "./harness.mjs";

const { AVYUKT_BASE: BASE, AVYUKT_TEST_NODE_KEY: KEY, AVYUKT_TEST_ADMIN: ADMIN } = process.env;
const NEARBY = "/api/v1/events/nearby";
const SIZES = [[360, 640], [390, 844], [820, 1180], [1366, 768]];
let browser;
before(async () => { browser = await startBrowser(); });
after(async () => { await browser?.close(); });

async function api(method, path, body, token = ADMIN) {
  const response = await fetch(BASE + path, { method, body: body && JSON.stringify(body),
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` } });
  assert.ok(response.ok, `${method} ${path}: ${response.status} ${await response.clone().text()}`);
  return response.json();
}

function event(changes = {}) {
  const now = Date.now();
  return { schema_version: "2.0", event_id: randomUUID(), node_id: "NODE-01", source_type: "mobile_camera",
    event_type: "stationary_obstruction", severity: "HIGH", latitude: 22.5726, longitude: 88.3639,
    location_quality: "ESTIMATED", location_accuracy_m: 20, road_direction_deg: 180, confidence: 0.8,
    validation_state: "CONFIRMED", detector_version: "browser-test", object_label: "car", simulated: true,
    observed_at: new Date(now).toISOString(), created_at: new Date(now).toISOString(),
    expires_at: new Date(now + 500_000).toISOString(), ...changes };
}

const hazard = (changes = {}) => ({
  event_id: "E1", event_type: "stationary_obstruction", validation_state: "CONFIRMED",
  visibility_class: null, severity: "HIGH", message: "Caution. Possible stationary obstruction ahead.",
  confidence: 0.8, distance_m: 420, bearing_deg: 180, location_accuracy_m: 25, match: "MATCH",
  match_reasons: [], affects_all_directions: false, road_direction_deg: 180, simulated: true,
  reports: 1, location_quality: "ESTIMATED", alert: true, age_s: 4, expires_in_s: 300, ...changes });
const THREE = [
  hazard(),
  hazard({ event_id: "E2", event_type: "visibility_degradation", visibility_class: "REDUCED",
    severity: "MEDIUM", message: "Caution. Visibility is reduced ahead.", distance_m: 780,
    bearing_deg: 195, location_accuracy_m: 150, affects_all_directions: true, age_s: 190, reports: 3 }),
  hazard({ event_id: "E3", validation_state: "CANDIDATE", severity: "LOW", alert: false, distance_m: 900,
    bearing_deg: 140, match: "UNCERTAIN", match_reasons: ["DIRECTION_UNCLEAR"] }),
];
const feed = (events = [], coverage = "ACTIVE") => () => ({ server_time: new Date().toISOString(), coverage, events });

/** Opens a page behind its own proxy and checks afterwards that it stayed clean. */
function scene(name, path, faults, body, options) {
  test(name, async () => {
    const proxy = await startProxy(BASE);
    Object.assign(proxy.faults, faults);
    const page = await browser.open(proxy.url + path, options);
    try {
      await body(page, proxy);
      assert.deepEqual(page.errors, [], "errors in the page");
      const outside = page.addresses.filter((a) => !a.startsWith(proxy.url) && !a.startsWith("data:"));
      assert.deepEqual(outside, [], "requests to other servers");
      assert.ok(!page.addresses.some((a) => /latitude|22\.5|88\.3|token/i.test(a)), "private data in an address");
    } finally {
      await page.close();
      proxy.close();
    }
  });
}
const has = (selector, pattern) => `${pattern}.test(document.querySelector("${selector}").innerText)`;
const simulate = (page) => page.click("#simulate");

describe("rider app", { concurrency: 6 }, () => {
  scene("a hazard from the real backend is listed, drawn, spoken, and gone once cleared", "/", {},
    async (page, proxy) => {
      const ahead = event(), otherSide = event({ road_direction_deg: 0, latitude: 22.5716 });
      for (const item of [ahead, otherSide]) await api("POST", "/api/v1/events", item, KEY);
      await simulate(page);
      await page.until('document.body.dataset.screen === "alert"');
      assert.equal(await page.run('document.querySelectorAll(".hazard").length'), 1); // not the other side's
      const item = await page.text(".hazard");
      for (const part of [/Stopped vehicle or object/, /\d+ m away, seen \d+ s ago/,
        /Your direction, ahead/, /High severity/, /Simulated/]) assert.match(item, part);
      assert.match(await page.text("#simulated"), /SIMULATED RIDE, NOT YOUR LOCATION/);
      assert.match(await page.text("#detail"), /^Simulated\./);
      const [x, y] = await page.run(`document.querySelector(".marker").getAttribute("transform").match(/-?[\\d.]+/g).map(Number)`);
      assert.ok(Math.abs(x) < 3 && y < -20, `ahead must be drawn above the rider, not at ${x},${y}`);
      assert.deepEqual((await page.run("spoken")).slice(0, 2), ["Ride started", "Caution. Possible stationary obstruction ahead."]);
      const first = await page.run('parseInt(document.querySelector(".facts").innerText)');
      await page.until(`parseInt(document.querySelector(".facts").innerText) < ${first} - 40`, "getting closer");
      assert.equal(await page.run("spoken.length"), 2, "spoken only once");
      await page.screenshot("rider-real-backend");
      await api("PATCH", `/api/v1/events/${ahead.event_id}/status`, { state: "CLEARED" });
      await page.until('document.querySelectorAll(".hazard, .marker").length === 0', "hazard removed", 8);
      assert.match(await page.text("#list-note"), /does not mean the road is clear/);
      assert.ok(proxy.requests.every((r) => !r.includes("?")));
    });

  scene("loading, then empty", "/", { [NEARBY]: "silent" }, async (page, proxy) => {
    await simulate(page);
    await page.until(has("#headline", /Getting ready/));
    assert.match(await page.text("#network"), /Connecting/);
    assert.match(await page.text("#list-note"), /Nothing is known yet/);
    proxy.faults[NEARBY] = feed();
    await page.until(has("#headline", /No hazards reported/));
    assert.match(await page.text("#network"), /Live/);
    assert.match(await page.text("#detail"), /does not mean the road is clear/);
    await page.screenshot("rider-empty");
    proxy.faults[NEARBY] = feed([], "NONE");
    await page.until(has("#detail", /no working camera/));
  });

  scene("severity, age, direction and doubt are shown for each hazard", "/", { [NEARBY]: feed(THREE) },
    async (page) => {
      await simulate(page);
      await page.until('document.querySelectorAll(".hazard").length === 3');
      const items = await page.run('[...document.querySelectorAll(".hazard")].map((h) => [h.dataset.severity, h.innerText])');
      assert.deepEqual(items.map(([s]) => s), ["HIGH", "MEDIUM", "LOW"]);
      assert.match(items[1][1], /3 min ago[\s\S]*Both directions, ahead[\s\S]*Older report[\s\S]*3 reports/);
      assert.match(items[2][1], /May be on another road[\s\S]*Unconfirmed/);
      const drawn = await page.run('[...document.querySelectorAll(".marker")].map((m) => [m.dataset.number, m.dataset.severity, m.dataset.confirmed])');
      assert.deepEqual(drawn.sort(), [["1", "HIGH", "true"], ["2", "MEDIUM", "true"], ["3", "LOW", "false"]]);
      assert.match(await page.text("#map-note"), /not a road map/i);
      assert.match(await page.text("#map-up"), /riding direction is up/);
    });

  scene("a stopped server: reconnecting, then hidden hazards, then recovery", "/", { [NEARBY]: feed([hazard()]) },
    async (page, proxy) => {
      await simulate(page);
      await page.until('document.body.dataset.screen === "alert"');
      proxy.faults[NEARBY] = "down";
      await page.until(has("#network", /Reconnecting/), "reconnecting", 5);
      assert.equal(await page.run("document.body.dataset.screen"), "alert"); // still fresh
      await page.until('document.body.dataset.screen === "unavailable"', "too old", 10);
      assert.equal(await page.run('document.querySelectorAll(".hazard, .marker").length'), 0);
      assert.match(await page.text("#detail"), /cannot be reached.*Follow road conditions/);
      assert.match(await page.text("#map-up"), /No current information/);
      await page.screenshot("rider-reconnecting");
      proxy.faults[NEARBY] = feed([hazard()]);
      await page.until('document.body.dataset.screen === "alert"', "recovered", 6);
      assert.match(await page.text("#network"), /Live/);
      const spoken = await page.run("spoken");
      assert.equal(spoken.filter((t) => /unavailable/.test(t)).length, 1);
      assert.equal(spoken.filter((t) => /obstruction/.test(t)).length, 1);
    });

  scene("without a network the page says offline, and recovers", "/", { [NEARBY]: feed() }, async (page) => {
    await simulate(page);
    await page.until(has("#network", /Live/));
    await page.offline(true);
    await page.until(has("#network", /Offline/), "offline", 6);
    await page.until(has("#detail", /no network connection/), "explained", 12);
    await page.screenshot("rider-offline");
    await page.offline(false);
    await page.until(has("#network", /Live/), "live again", 6);
  });

  for (const [name, fault, shown] of [
    ["a server fault", "error", /Server fault/], ["a busy server", "busy", /Server busy/],
    ["a login page instead of an answer", "html", /Bad answer/],
    ["an answer with a broken hazard", feed([hazard(), hazard({ distance_m: "near" })]), /Bad answer/],
  ]) {
    scene(`${name} is named and shows no hazards`, "/", { [NEARBY]: fault }, async (page, proxy) => {
      await simulate(page);
      await page.until(has("#network", shown));
      assert.equal(await page.run("document.body.dataset.screen"), "unavailable");
      assert.equal(await page.run('document.querySelectorAll(".hazard").length'), 0);
      proxy.faults[NEARBY] = feed([hazard()]);
      await page.until('document.body.dataset.screen === "alert"', "recovered", 6);
    });
  }

  scene("a hazard that expires disappears between two answers", "/", {}, async (page, proxy) => {
    proxy.faults[NEARBY] = feed([hazard({ expires_in_s: 3 })]);
    await simulate(page);
    await page.until('document.querySelectorAll(".hazard").length === 1');
    proxy.faults[NEARBY] = "silent";
    await page.until('document.querySelectorAll(".hazard").length === 0', "expired", 5);
    assert.equal(await page.run("document.body.dataset.screen"), "quiet");
  });

  scene("missing, found, lost and refused GPS", "/", { [NEARBY]: feed([hazard()]) }, async (page, proxy) => {
    await page.click("#start");
    await page.until(has("#gps", /Searching/));
    await sleep(2500);
    assert.ok(!proxy.requests.some((r) => r.includes("nearby")), "nothing is asked without a position");
    const fix = (more) => page.run(`gps.ok({ coords: { latitude: 22.58, longitude: 88.3639, accuracy: 8, ${more} } })`);
    await fix("heading: NaN, speed: 0");
    await page.until(has("#map-up", /North is up/), "standing still", 6);
    await fix("heading: 180, speed: 14");
    await page.until(has("#map-up", /riding direction/), "riding", 6);
    await page.until(has("#gps", /Lost/), "no new position", 14);
    assert.match(await page.text("#detail"), /Your position is not known/);
    assert.equal(await page.run('document.querySelectorAll(".hazard").length'), 0);
    await page.screenshot("rider-gps-lost");
    await page.run("gps.failed({ code: 1, PERMISSION_DENIED: 1 })");
    await page.until(has("#gps", /Not allowed/));
  });

  scene("ending the ride stops sending the position", "/", { [NEARBY]: feed() }, async (page, proxy) => {
    await simulate(page);
    await page.until(has("#network", /Live/));
    await page.click("#stop");
    await page.until('!document.querySelector("#setup").hidden');
    await sleep(300);
    const sent = proxy.requests.length;
    await sleep(2600);
    assert.equal(proxy.requests.length, sent);
  });
});

const NOW = () => new Date().toISOString();
const node = (changes = {}) => ({ node_id: "BIKE-1", label: "", mode: "mobile", online: true, registered: true,
  camera_state: "ONLINE", camera_reasons: [], location_state: "OK", clock_offset_s: 0.1, last_seen: NOW(),
  last_seen_age_s: 2, visibility_class: "CLEAR", visibility_trend: "STABLE", visibility_score: 0.9,
  visibility_reason: "", last_frame_age_s: 0.2, received_fps: 5, processing_ms_median: 30,
  processing_ms_p95: 45, process_cpu_percent: 60, process_memory_mb: 90, camera_reconnects: 0,
  pending_events: 0, publish_failures: 0, rejected_events: 0, discarded_events: 0, sensor: null,
  detector_version: "yolox_nano", software_version: "0.1.0", simulated: true, ...changes });
const stored = (changes = {}) => ({ event_id: randomUUID(), event_type: "stationary_obstruction", state: "CONFIRMED",
  severity: "HIGH", latitude: 22.57, longitude: 88.36, location_accuracy_m: 20, node_id: "BIKE-1", confidence: 0.8,
  object_label: "car", first_observed_at: NOW(), observed_at: NOW(), simulated: true,
  history: [{ state: "CONFIRMED", at: NOW(), source: "NODE" }], ...changes });
const NODES = "/api/v1/nodes", EVENTS = "/api/v1/events";
const ended = () => stored({ state: "CLEARED", first_observed_at: "2026-12-01T06:00:00Z", observed_at: "2026-12-01T06:10:00Z" });
const dashboard = (nodes, events, never = [], closed = events.length ? [ended()] : []) => ({
  [NODES]: () => ({ nodes, never_reported: never }), [EVENTS]: (query) => ({ events: query.get("status") === "active" ? events : closed }) });
async function signIn(page, token = ADMIN) {
  await page.run(`document.querySelector("#token").value = ${JSON.stringify(token)}`);
  await page.click("#login button");
}
const tile = (page, name) => page.text(`[data-tile="${name}"] dd`);

describe("operations dashboard", { concurrency: 6 }, () => {
  scene("real nodes, warnings, active and closed hazards", "/console", {}, async (page) => {
    const { key } = await api("POST", "/api/v1/nodes/register", { node_id: "BIKE-GPS" });
    await api("POST", "/api/v1/nodes/register", { node_id: "BIKE-SILENT" });
    const beat = { schema_version: "2.0", mode: "mobile", latitude: null, longitude: null, software_version: "test",
      sent_at: new Date(Date.now() - 120_000).toISOString(), camera_state: "ONLINE", location_state: "STALE", simulated: true,
      light_sensor: { sensor_id: "BH1750", illuminance_lx: 333.3, timestamp: null, status: "OK", simulated: true } };
    await api("POST", "/api/v1/nodes/heartbeat", { ...beat, node_id: "BIKE-GPS" }, key);
    const far = { latitude: 22.9, node_id: "BIKE-GPS" };
    const active = event(far), closed = event({ ...far, latitude: 22.95 });
    const fault = event({ node_id: "BIKE-GPS", event_type: "node_health", severity: "MEDIUM", latitude: null, longitude: null,
      location_quality: "UNKNOWN", location_accuracy_m: null, object_label: null, health_state: "LOCATION_UNAVAILABLE" });
    for (const item of [active, closed, fault]) await api("POST", "/api/v1/events", item, key);
    await api("PATCH", `/api/v1/events/${closed.event_id}/status`, { state: "CLEARED" });

    await signIn(page, "wrong-token-000000000");
    await page.until(has("#problem", /not accepted/));
    assert.equal(await page.run('document.querySelector("#content").hidden'), true);
    await signIn(page);
    await page.until('!document.querySelector("#content").hidden');
    const card = await page.text('[data-node="BIKE-GPS"]');
    assert.match(card, /GPS position not usable: stale/);
    assert.match(card, /Clock wrong: 120 s behind/);
    assert.match(card, /Simulated/);
    await page.click('[data-node="BIKE-GPS"] summary');
    assert.match(await page.text('[data-node="BIKE-GPS"]'), /Light level\s+333 lx[\s\S]*Light sensor\s+OK \(SIMULATED\)/);
    assert.match(await page.text('[data-node="BIKE-SILENT"]'), /never reported/);
    assert.match(await page.text("#nodes"), /NOT CONNECTED YET[\s\S]*BIKE-SILENT/);
    assert.match(await page.text(`#active [data-event="${active.event_id}"]`), /CONFIRMED[\s\S]*Stationary car \(simulated\)/);
    assert.match(await page.text(`#closed [data-event="${closed.event_id}"]`), /CLEARED/);
    assert.match(await page.text(`#faults [data-event="${fault.event_id}"]`), /location unavailable/);
    assert.deepEqual([await tile(page, "GPS lost"), await tile(page, "Clock warnings")], ["1", "1"]);
    const html = await page.run("document.documentElement.outerHTML");
    assert.ok(![key, KEY, ADMIN].some((secret) => html.includes(secret)), "a key is in the page");
    await page.screenshot("dashboard-real-backend");
    await api("PATCH", `/api/v1/events/${active.event_id}/status`, { state: "RETRACTED" });
    await page.until(`document.querySelector('#closed [data-event="${active.event_id}"]')`, "moved to closed", 6);
    assert.equal(await page.run(`document.querySelector('#active [data-event="${active.event_id}"]')`), null);
  }, { width: 1366, height: 768 });

  scene("every node state has its own look", "/console", dashboard([
    node({ node_id: "GOOD" }), node({ node_id: "OFF", online: false, last_seen_age_s: 200 }),
    node({ node_id: "CAMERA", camera_state: "FROZEN", camera_reasons: ["UNCHANGED_FRAMES"] }),
    node({ node_id: "GPS", location_state: "MISSING" }), node({ node_id: "CLOCK", clock_offset_s: 45 }),
    node({ node_id: "REVOKED", registered: false }),
  ], [stored()], ["NEW"]), async (page) => {
    await signIn(page);
    await page.until('document.querySelectorAll(".node").length === 7');
    const cards = await page.run('Object.fromEntries([...document.querySelectorAll(".node")].map((n) => [n.dataset.node, [n.dataset.level, n.innerText]]))');
    const expected = { GOOD: ["good", /Online/], OFF: ["bad", /No heartbeat for 3 min/], CAMERA: ["warn", /Camera frozen/],
      GPS: ["warn", /GPS position not usable: missing/], CLOCK: ["warn", /Clock wrong: 45 s ahead/],
      REVOKED: ["warn", /Key revoked/], NEW: ["none", /never reported/] };
    for (const [name, [level, words]] of Object.entries(expected)) {
      assert.equal(cards[name][0], level, name);
      assert.match(cards[name][1], words);
    }
    assert.equal(await page.run('document.querySelector(".node").dataset.node'), "OFF"); // worst first
    assert.equal(await tile(page, "Nodes online"), "5 of 7");
    await page.click('[data-node="GPS"] summary');
    await sleep(2500); // unfolded values stay open through a refresh
    assert.match(await page.text('[data-node="GPS"]'), /Camera reconnects/);
    assert.equal(await page.run('document.activeElement.closest(".node")?.dataset.node'), "GPS", "keyboard focus is kept");
    await page.screenshot("dashboard-node-states");
  }, { width: 1366, height: 768 });

  scene("empty", "/console", dashboard([], []), async (page) => {
    await signIn(page);
    await page.until(has("#nodes", /No node is registered/));
    assert.match(await page.text("#active"), /No active hazards are reported.*not watched/);
    assert.match(await page.text("#closed"), /No hazards have ended/);
  });

  scene("loading, a server that never answered, then data", "/console", { "*": "silent" }, async (page, proxy) => {
    await signIn(page);
    await page.until(has("#feed", /Loading/));
    proxy.faults["*"] = "down";
    await page.until(has("#problem", /cannot be reached. Trying again/), "explained", 10);
    assert.equal(await page.run('document.querySelector("#content").hidden'), true);
    delete proxy.faults["*"];
    await page.until('!document.querySelector("#content").hidden', "data", 10);
  });

  for (const [name, fault, words] of [["down", "down", /cannot be reached/], ["failing", "error", /HTTP 503/],
    ["answering nonsense", "html", /could not be understood/]]) {
    scene(`old values are marked while the server is ${name}`, "/console", dashboard([node()], [stored()]),
      async (page, proxy) => {
        await signIn(page);
        await page.until(has("#feed", /Connected/));
        const good = { ...proxy.faults };
        proxy.faults[NODES] = fault;
        await page.until('document.querySelector("#content").dataset.old === "true"', "marked old", 6);
        assert.match(await page.text("#old"), words);
        assert.match(await page.text("#old"), /Everything below is old, from/);
        assert.match(await page.text("#feed"), /Reconnecting/);
        if (fault === "down") await page.screenshot("dashboard-old-values");
        Object.assign(proxy.faults, good);
        await page.until('document.querySelector("#old").hidden && document.querySelector("#content").dataset.old === "false"', "recovered", 6);
      }, { width: 1366, height: 768 });
  }
});

/** Things that must hold on every screen size. */
const LAYOUT = `(() => {
  const shown = (e) => e.getClientRects().length > 0;
  const small = [...document.querySelectorAll("button, summary, input")].filter(shown)
    .filter((e) => e.getBoundingClientRect().height < 44).map((e) => e.outerHTML.slice(0, 60));
  const cut = [...document.querySelectorAll("h1, h2, h3, p, dd, td, li, button")].filter(shown)
    .filter((e) => { const r = e.getBoundingClientRect(); return r.left < -1 || r.right > innerWidth + 1 || e.scrollWidth > e.clientWidth + 1; })
    .map((e) => e.outerHTML.slice(0, 80));
  // A single word on two lines, such as "CLEARE D".
  for (const e of [...document.querySelectorAll("th, td[data-state]")].filter(shown)) {
    const range = document.createRange();
    range.selectNodeContents(e);
    if (!/\\s/.test(e.innerText.trim()) && range.getClientRects().length > 1) cut.push(e.innerText);
  }
  return { sideways: document.documentElement.scrollWidth > innerWidth, small, cut };
})()`;
const FINE = { sideways: false, small: [], cut: [] };

/** Text contrast (WCAG AA), names of controls, and the order of headings. */
const ACCESSIBLE = `(() => {
  const parse = (c) => { const [r, g, b, a = 1] = c.match(/[\\d.]+/g).map(Number); return { rgb: [r, g, b], a }; };
  const light = (rgb) => rgb.map((v) => v / 255).map((v) => (v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4))
    .reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
  const problems = [];
  for (const e of document.querySelectorAll("body *")) {
    if (!e.getClientRects().length || e.closest("svg, script")) continue;
    if (![...e.childNodes].some((n) => n.nodeType === 3 && n.data.trim())) continue;
    let ground = null, opacity = 1;
    for (let p = e; p; p = p.parentElement) {
      const style = getComputedStyle(p);
      opacity *= Number(style.opacity);
      if (!ground && parse(style.backgroundColor).a === 1) ground = parse(style.backgroundColor).rgb;
    }
    ground ??= [34, 38, 40]; // the lighter stripe of the "unavailable" screen
    const ink = parse(getComputedStyle(e).color).rgb.map((v, i) => v * opacity + ground[i] * (1 - opacity));
    const [a, b] = [light(ink), light(ground)].sort((x, y) => y - x);
    const size = parseFloat(getComputedStyle(e).fontSize);
    if ((a + .05) / (b + .05) < (size >= 24 ? 3 : 4.5)) problems.push(["contrast", ((a + .05) / (b + .05)).toFixed(1), e.outerHTML.slice(0, 70)]);
  }
  for (const e of document.querySelectorAll("button, summary, input, svg[role=img]")) {
    if (e.getClientRects().length && !(e.innerText || e.ariaLabel || e.labels?.[0]?.innerText)) problems.push(["no name", e.outerHTML.slice(0, 70)]);
  }
  const levels = [...document.querySelectorAll("h1, h2, h3")].filter((e) => e.getClientRects().length).map((e) => Number(e.tagName[1]));
  if (levels[0] !== 1 || levels.some((v, i) => i && v > levels[i - 1] + 1)) problems.push(["headings", levels.join()]);
  if (!document.documentElement.lang || !document.title) problems.push(["no language or title"]);
  return problems;
})()`;

describe("accessibility", { concurrency: 6 }, () => {
  for (const [screen, fault, wanted] of [["alert", feed(THREE), "alert"], ["empty", feed(), "quiet"],
    ["unconfirmed", feed([THREE[2]]), "note"], ["failed", "down", "unavailable"]]) {
    scene(`rider app, ${screen}`, "/", { [NEARBY]: fault }, async (page) => {
      assert.deepEqual(await page.run(ACCESSIBLE), []);
      await simulate(page);
      await page.until(`document.body.dataset.screen === "${wanted}"`);
      assert.deepEqual(await page.run(ACCESSIBLE), []);
    });
  }
  scene("dashboard, current and old values", "/console", dashboard([node({ location_state: "STALE" }),
    node({ node_id: "OFF", online: false })], [stored()], ["NEW"]), async (page, proxy) => {
    await signIn(page);
    await page.until(has("#feed", /Connected/));
    assert.match(await page.text("#closed tbody"), /CLEARED/);
    assert.deepEqual(await page.run(ACCESSIBLE), []);
    proxy.faults["*"] = "down";
    delete proxy.faults[NODES];
    await page.until('document.querySelector("#content").dataset.old === "true"');
    assert.deepEqual(await page.run(ACCESSIBLE), []);
  });
});

// Never run by a page that treats data as text. window.hacked would show that it was.
const EVIL = '<img src=x onerror="window.hacked=1"><script>window.hacked=1</script>';
const clean = async (page) => {
  await sleep(300);
  assert.equal(await page.run("window.hacked"), undefined);
  assert.equal(await page.run('document.querySelectorAll("img, main script, iframe").length'), 0);
};

describe("hostile data", { concurrency: 6 }, () => {
  scene("text from a node is shown on the dashboard as text", "/console", {}, async (page) => {
    const { key } = await api("POST", "/api/v1/nodes/register", { node_id: "BIKE-EVIL" });
    const short = '<img src=x onerror="window.hacked=1">';
    await api("POST", "/api/v1/nodes/heartbeat", { schema_version: "2.0", mode: "mobile", node_id: "BIKE-EVIL",
      label: short, latitude: null, longitude: null, software_version: short, detector_version: short,
      sent_at: new Date().toISOString(), camera_state: "DEGRADED", camera_reasons: [short], visibility_reason: short }, key);
    const item = event({ node_id: "BIKE-EVIL", latitude: 23.5, object_label: short, detector_version: short, evidence: { [short]: short } });
    await api("POST", "/api/v1/events", item, key);
    await signIn(page);
    await page.until(`document.querySelector('[data-event="${item.event_id}"]')`);
    await page.click('[data-node="BIKE-EVIL"] summary');
    assert.ok((await page.text('[data-node="BIKE-EVIL"]')).includes(short));
    assert.ok((await page.text(`[data-event="${item.event_id}"]`)).includes(short));
    await clean(page);
  });

  scene("text in a server's answer is shown to the rider as text", "/", { [NEARBY]: feed([hazard({
    message: EVIL, event_type: EVIL, match: "UNCERTAIN", match_reasons: [EVIL], event_id: EVIL })]) }, async (page) => {
    await simulate(page);
    await page.until('document.body.dataset.screen === "alert"');
    assert.equal(await page.text("#headline"), EVIL);
    await clean(page);
  });

  scene("the page's own rules stop a script that gets in anyway", "/", {}, async (page) => {
    await page.run(`document.body.insertAdjacentHTML("beforeend", ${JSON.stringify(EVIL)});
      const s = document.createElement("script"); s.textContent = "window.hacked=1"; document.body.append(s); 0`);
    await sleep(500);
    assert.equal(await page.run("window.hacked"), undefined);
    assert.equal(await page.run('fetch("http://localhost:9/x").then(() => "sent", () => "blocked")'), "blocked");
    page.errors.length = 0; // the browser reports each thing that it blocked
    page.addresses = page.addresses.filter((a) => !a.endsWith("/x") && !a.includes("localhost:9"));
  });

  scene("the operator's token is not stored beyond the tab", "/console", dashboard([], []), async (page, proxy) => {
    await signIn(page);
    await page.until(has("#feed", /Connected/));
    assert.equal(await page.run("localStorage.length + document.cookie.length"), 0);
    assert.ok(proxy.requests.every((r) => !r.includes(ADMIN)));
    proxy.faults["*"] = undefined;
  });
});

describe("rendering", () => {
  scene("200 hazards are drawn without holding up the page", "/", {
    [NEARBY]: feed(Array.from({ length: 200 }, (_, i) => hazard({ event_id: `E${i}`, bearing_deg: (i * 7) % 360, distance_m: 100 + i * 4 }))) },
  async (page) => {
    await page.run(`window.long = []; new PerformanceObserver((l) => long.push(...l.getEntries().map((e) => e.duration))).observe({ entryTypes: ["longtask"] }); 0`);
    await simulate(page);
    await page.until('document.querySelectorAll(".hazard").length === 200');
    const before = page.addresses.filter((a) => a.endsWith("/nearby")).length;
    await sleep(10_000);
    const asked = page.addresses.filter((a) => a.endsWith("/nearby")).length - before;
    const long = (await page.run("long")).map(Math.round).sort((a, b) => a - b);
    console.log(`200 hazards: ${asked} requests in 10 s; tasks over 50 ms: ${long.length}, longest ${long.at(-1) ?? 0} ms`);
    assert.ok(asked >= 4 && asked <= 6, `${asked} requests`);
    assert.ok((long.at(-1) ?? 0) < 500, `${long}`);
  });
});

describe("delay", () => {
  scene("a new hazard is announced within 3 seconds", "/", {}, async (page) => {
    await simulate(page);
    await page.until(has("#network", /Live/));
    const delays = [];
    for (let i = 0; i < 10; i += 1) {
      const before = await page.run("spoken.length");
      await sleep(i * 200); // at different moments between two polls
      // 800 m ahead when the simulated ride starts, so it stays within warning range.
      const item = event({ latitude: 22.5726 + 350 / 111195 }), sent = Date.now();
      await api("POST", "/api/v1/events", item, KEY);
      await page.until(`spoken.length > ${before}`, "announced", 6);
      delays.push(await page.run(`spokenAt[${before}]`) - sent);
      await api("PATCH", `/api/v1/events/${item.event_id}/status`, { state: "CLEARED" });
      await page.until('document.querySelectorAll(".hazard").length === 0', "cleared", 6);
    }
    delays.sort((a, b) => a - b);
    console.log(`delay from report to announcement, ms: ${delays.join(" ")}`);
    assert.ok(delays.at(-1) < 3000, `${delays}`);
  });
});

describe("layout", { concurrency: 6 }, () => {
  for (const [width, height] of SIZES) {
    const size = `${width}x${height}`;
    scene(`rider app at ${size}`, "/", { [NEARBY]: feed(THREE) }, async (page) => {
      assert.deepEqual(await page.run(LAYOUT), FINE);
      await page.screenshot(`rider-start-${size}`);
      await simulate(page);
      await page.until('document.querySelectorAll(".hazard").length === 3');
      assert.deepEqual(await page.run(LAYOUT), FINE);
      const at = await page.run(`(() => { const box = (s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left, r.top, r.bottom]; };
        scrollTo(0, 0); return { detail: box("#detail"), map: box("#map-panel"), list: box("#list-panel") }; })()`);
      assert.ok(at.detail[2] <= height, "the warning must be visible without scrolling");
      if (width >= 900) assert.ok(at.list[0] > at.map[0] && at.list[1] === at.map[1], "side by side");
      else assert.ok(at.list[1] >= at.map[2], "below each other");
      await page.screenshot(`rider-${size}`);
    }, { width, height });

    scene(`dashboard at ${size}`, "/console", dashboard([node({ location_state: "STALE", clock_offset_s: -90 }),
      node({ node_id: "A-very-long-node-name-that-somebody-will-choose-one-day-0123456789", online: false })],
    [stored(), stored({ event_type: "visibility_degradation", visibility_class: "SEVERE", latitude: null })], ["BIKE-NEW"]),
    async (page) => {
      assert.deepEqual(await page.run(LAYOUT), FINE);
      await signIn(page);
      await page.until('document.querySelectorAll("#active tbody tr").length === 2');
      await page.click("summary");
      assert.deepEqual(await page.run(LAYOUT), FINE);
      await page.screenshot(`dashboard-${size}`);
    }, { width, height });
  }
});

// Made-up events: real footage has not produced one yet, so only this shows the warnings.
describe("replay page", { concurrency: false }, () => {
  const PICTURE = "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAIBAQEBAQIBAQECAgICAgQDAgICAgUEBAMEBgUGBgYFBgYGBwkIBgcJBwYGCAsICQoKCgoKBggLDAsKDAkKCgr/2wBDAQICAgICAgUDAwUKBwYHCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgr/wAARCAAIAAgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD8n6KKKAP/2Q==";
  const replay = (changes = {}) => () => ({ node_id: "NODE-01", label: "Test", video: "ride.mp4", simulated: false, pass: 1,
    frame: 31, video_time_s: 1, width: 478, height: 850, camera_state: "ONLINE", camera_reasons: [], location_state: "NOT_CONFIGURED",
    visibility: { class: "UNKNOWN", reason: "TOO_DARK", score: null, trend: "UNKNOWN" }, picture: PICTURE, finished: false,
    objects: [{ box: [100, 300, 200, 420], label: "car", score: 0.8, decision: "UNCERTAIN", reason: "NO_SPEED" }],
    totals: { read: 31, analysed: 6, skipped: 0, detected: { car: 6 }, decisions: { UNCERTAIN: 6 }, reasons: { NO_SPEED: 6 },
      visibility: { UNKNOWN: 6 }, visibility_reasons: {}, camera: {}, events_sent: 0, candidates: 0, confirmed: 0, faults: 0,
      fps: 5, delay_ms_mean: 80, delay_ms_p95: 120, cpu_percent: 90, memory_mb_max: 120 }, ...changes });
  const hazard = { event_id: "h1", node_id: "NODE-01", event_type: "stationary_obstruction", object_label: "car", visibility_class: null,
    state: "CONFIRMED", confidence: 0.8, latitude: 22.5, longitude: 88.3, road_direction_deg: 180, affects_all_directions: false,
    simulated: true, observed_at: NOW(), first_observed_at: NOW(), expires_at: new Date(Date.now() + 60000).toISOString(), history: [] };
  const near = { event_id: "h1", event_type: "stationary_obstruction", validation_state: "CONFIRMED", visibility_class: null, severity: "HIGH",
    simulated: true, reports: 1, message: "Caution. Possible stationary obstruction ahead.", confidence: 0.8, distance_m: 400, bearing_deg: 180,
    location_accuracy_m: 8, affects_all_directions: false, match: "MATCH", match_reasons: [], alert: true, age_s: 1, expires_in_s: 60 };
  const signIn = (page) => page.run(`document.querySelector("#token").value=${JSON.stringify(ADMIN)};document.querySelector("#login button").click()`);

  test("no event: no warning is shown, and the page says why", async () => {
    const proxy = await startProxy(BASE);
    proxy.faults["/api/v1/replay"] = replay();
    proxy.faults["/api/v1/events"] = () => ({ events: [] });
    const page = await browser.open(`${proxy.url}/replay`, { width: 1366, height: 768 });
    try {
      await signIn(page);
      await page.until('/No hazards reported/.test(document.querySelector("#headline").innerText)');
      assert.equal(await page.run("document.querySelector(\"#banner\")"), null);
      assert.match(await page.text("#caption"), /Pass 1, 1\.0 s into the video, analysed picture 31/);
      assert.match(await page.text("#objects"), /Car: not sure \(speed not known\)/);
      assert.match(await page.text("#detail"), /no position/);
      assert.match(await page.text("#near"), /Nothing close ahead[\s\S]*accuracy not measured/);
      assert.match(await page.text("#none"), /nothing to warn about/);
      await page.until('document.querySelector("#picture").width === 478', "the picture is drawn", 5);
      assert.deepEqual(await page.run(ACCESSIBLE), []);
      await page.resize(390, 844);
      assert.ok(await page.run("document.documentElement.scrollWidth <= innerWidth"), "fits a phone");
      proxy.faults["/api/v1/replay"] = replay({ frame: 37, picture: "AAAA" });
      await page.until('/picture 37.*cannot be shown/.test(document.querySelector("#caption").innerText)', "a broken picture");
      assert.equal(await page.text("#feed"), "Connected");
      assert.deepEqual(page.errors, []);
    } finally { await page.close(); proxy.close(); }
  });

  test("this rider is warned of what is close, but not by a hazard of another camera", async () => {
    const proxy = await startProxy(BASE);
    const person = [{ box: [200, 450, 280, 700], label: "person", score: 0.8, decision: "UNCERTAIN", reason: "NO_SPEED" }];
    proxy.faults["/api/v1/replay"] = replay({ objects: person, recent: [{ frame: 31, video_time_s: 1, objects: person }] });
    proxy.faults["/api/v1/events"] = () => ({ events: [] });
    proxy.faults["/api/v1/events/nearby"] = () => ({ server_time: NOW(), coverage: "ACTIVE", events: [near] });
    const page = await browser.open(`${proxy.url}/replay`, { width: 1366, height: 768 });
    try {
      await signIn(page);
      await page.until('/picture 31/.test(document.querySelector("#caption").innerText)', "the first picture", 8);
      proxy.faults["/api/v1/replay"] = replay({ objects: person, frame: 37, video_time_s: 1.2, recent: [{ frame: 31, video_time_s: 1, objects: person }, { frame: 37, video_time_s: 1.2, objects: person }] });
      await page.until('/^Caution: person close ahead/.test(document.querySelector("#nearText").innerText)', "the warning", 8);
      assert.match(await page.text("#log"), /THIS RIDER Caution: person close ahead/);
      assert.deepEqual(await page.run("spoken"), ["Caution: person close ahead"]);
      await page.run('document.querySelector("#sound").click()');
      assert.equal(await page.text("#sound"), "Sound is off");
      await page.until('/This rider warned/.test(document.querySelector("#steps [data-step=rider]").innerText)', "the last step says so", 5);
      await page.until('/No hazards reported/.test(document.querySelector("#headline").innerText)', "nothing from another camera", 8);
      assert.deepEqual(await page.run(ACCESSIBLE), []);
      assert.deepEqual(page.errors, []);
    } finally { await page.close(); proxy.close(); }
  });

  test("warned, updated, refused and expired are told apart", async () => {
    const proxy = await startProxy(BASE);
    let live = [hazard], known = [near];
    proxy.faults["/api/v1/replay"] = replay({ simulated: true, width: 1280, height: 720 });
    proxy.faults["/api/v1/events"] = (query) => ({ events: query.get("status") === "active" ? live : [] });
    proxy.faults[NEARBY] = () => ({ server_time: NOW(), coverage: "ACTIVE", events: known });
    const page = await browser.open(`${proxy.url}/replay`, { width: 1366, height: 768 });
    const log = (word) => page.until(`document.querySelector('#log [data-result=${word}]')`, word, 8);
    try {
      await signIn(page);
      await log("ALERT");
      assert.equal(await page.run('document.querySelector("#warning").dataset.screen'), "alert");
      assert.match(await page.text("#headline"), /stationary obstruction ahead/);
      await page.until('document.querySelector("#events tbody tr")', "the event");
      assert.ok(await page.run('document.querySelector("#events table").getBoundingClientRect().right <= document.querySelector("main").getBoundingClientRect().right'), "table fits beside a wide video");
      live = [{ ...hazard, observed_at: new Date(Date.now() + 1000).toISOString() }];
      await log("UPDATED");
      known = [{ ...near, alert: false, validation_state: "CANDIDATE" }];
      await log("REJECTED");
      assert.match(await page.text("#events"), /Not warned: Not confirmed/);
      live = known = [];
      await log("EXPIRED");
      proxy.faults["*"] = proxy.faults["/api/v1/replay"] = "down";
      await page.until('/Reconnecting/.test(document.querySelector("#feed").innerText)', "connection lost", 8);
      assert.deepEqual(page.errors, []);
    } finally { await page.close(); proxy.close(); }
  });

  test("live page: says how to connect, shows the camera, and hides it when it is gone", async () => {
    const proxy = await startProxy(BASE);
    proxy.faults["/api/v1/events"] = () => ({ events: [] });
    const page = await browser.open(`${proxy.url}/admin/live`, { width: 1366, height: 768 });
    try {
      await signIn(page); // no camera is connected yet
      await page.until('getComputedStyle(document.querySelector("#connect")).display !== "none"', "how to connect");
      assert.deepEqual(await page.run(ACCESSIBLE), []);
      proxy.faults["/api/v1/live/camera"] = () => ({ connected: true });
      await page.run(`{const set=(id,v)=>{document.querySelector(id).value=v}; set("#address","10.0.0.5:8080"); set("#user","me"); set("#password","pw"); document.querySelector("#join").click()}`);
      await page.until('/^Connected/.test(document.querySelector("#cameraState").innerText)', "connected", 8);
      assert.equal(await page.run('document.querySelector("#password").value'), "", "the password does not stay on the page");
      assert.equal(await page.run('document.querySelector("#leave").hidden'), false);
      proxy.faults["/api/v1/live"] = replay({ input: "live", video: "live camera", video_time_s: null, started_at: NOW() });
      await page.until('/^Live, /.test(document.querySelector("#caption").innerText)', "the live picture", 8);
      await page.until('document.querySelector("#picture").width === 478', "the picture is drawn", 5);
      assert.match(await page.text("#banner"), /LIVE PHONE CAMERA/);
      assert.deepEqual(await page.run(ACCESSIBLE), []);
      delete proxy.faults["/api/v1/live"];
      await page.until('document.querySelector("#content").hidden', "no old picture", 8);
      assert.deepEqual(page.errors, []);
    } finally { await page.close(); proxy.close(); }
  });

  test("a hazard for other riders is spoken once, and not with the sound off", async () => {
    const proxy = await startProxy(BASE);
    proxy.faults["/api/v1/replay"] = replay({ simulated: true, location_state: "OK" });
    proxy.faults["/api/v1/events"] = (query) => ({ events: query.get("status") === "active" ? [hazard] : [] });
    proxy.faults["/api/v1/events/nearby"] = () => ({ server_time: NOW(), coverage: "ACTIVE", events: [near] });
    const page = await browser.open(`${proxy.url}/replay`, { width: 1366, height: 768 });
    const alert = () => page.until('document.querySelector("#warning").dataset.screen === "alert"', "the warning", 8);
    try {
      await signIn(page);
      await alert();
      await sleep(1500); // it is drawn twice a second, but said once
      assert.deepEqual(await page.run("spoken"), [near.message]);
      await page.run('document.querySelector("#sound").click()');
      await page.run("void setTimeout(() => location.reload(), 0)");
      await sleep(700);
      await alert();
      assert.deepEqual(await page.run("spoken"), [], "the choice is remembered");
      assert.deepEqual(page.errors, []);
    } finally { await page.close(); proxy.close(); }
  });

  test("the difference that a warning makes, with the light measured by the board", async () => {
    const proxy = await startProxy(BASE);
    const ok = { status: "OK", simulated: false };
    proxy.faults["/api/v1/environment"] = () => ({ board: "CONNECTED", sensor: { ...ok, temperature_c: 25, pressure_hpa: 1015 }, light: { ...ok, illuminance_lx: 300 } });
    const page = await browser.open(`${proxy.url}/admin`, { width: 1366, height: 768 });
    try {
      await signIn(page);
      await page.until("document.body.dataset.signed !== undefined", "signed in", 8);
      await page.click('#menu a[href="/static/difference.html"]');
      await page.until('document.querySelector("#sight")?.value === "80" && !document.querySelector("#measured").hidden', "sight from the light", 8);
      await page.run('sight.value = 40; sight.dispatchEvent(new Event("input", { bubbles: true }))');
      await page.click("#go");
      await page.until('document.querySelector("#alone").dataset.now === "hit"', "the ride without a warning", 15);
      await page.until('document.querySelector("#warned").dataset.now === "safe"', "the ride with a warning", 15);
      assert.match(await page.text("#alone .says"), /Hits the car at 30 km\/h/);
      assert.match(await page.text("#warned .says"), /Stopped 20 m before the car/);
      assert.match(await page.text("#banner"), /NOT A MEASUREMENT/);
      await page.screenshot("difference");
      assert.deepEqual(await page.run(ACCESSIBLE), []);
      await page.resize(390, 844);
      assert.ok(await page.run("document.documentElement.scrollWidth <= innerWidth"), "fits a phone");
      await page.screenshot("difference-phone");
      proxy.faults["/api/v1/environment"] = "down";
      await page.until('document.querySelector("#measured").hidden', "no old light", 8);
      assert.deepEqual(page.errors, []);
    } finally { await page.close(); proxy.close(); }
  });

  test("warnings are spoken in Hindi where the device has a Hindi voice", async () => {
    const proxy = await startProxy(BASE);
    proxy.faults["/api/v1/replay"] = replay({ simulated: true, location_state: "OK" });
    proxy.faults["/api/v1/events"] = (query) => ({ events: query.get("status") === "active" ? [hazard] : [] });
    proxy.faults["/api/v1/events/nearby"] = () => ({ server_time: NOW(), coverage: "ACTIVE", events: [{ ...near, message: "Caution. Possible stationary obstruction ahead." }] });
    const open = (before) => browser.open(`${proxy.url}/replay`, { width: 1366, height: 768, before });
    const without = await open("speechSynthesis.getVoices = () => [];");
    const page = await open('speechSynthesis.getVoices = () => [{ lang: "hi-IN" }]; localStorage.setItem("avyukt-language", "hi");');
    try {
      await signIn(without);
      await without.until("spoken.length === 1", "English", 8);
      assert.match((await without.run("spoken"))[0], /^Caution/);
      assert.equal(await without.run('document.querySelector("#language").hidden'), true);
      await signIn(page);
      await page.until("spoken.length === 1", "Hindi", 8);
      assert.match((await page.run("spoken"))[0], /^सावधान/);
      assert.equal(await page.run('document.querySelector("#language").value'), "hi");
      assert.deepEqual(page.errors, []);
    } finally { await page.close(); await without.close(); proxy.close(); }
  });

  test("the road picture shows whom the server warned, and nobody without a hazard", async () => {
    const proxy = await startProxy(BASE);
    proxy.faults["/api/v1/replay"] = replay({ simulated: true, location_state: "OK" });
    proxy.faults["/api/v1/events"] = (query) => ({ events: query.get("status") === "active" ? [hazard] : [] });
    // The first question of each round is asked for the rider who comes up behind.
    let asked = 0;
    proxy.faults["/api/v1/events/nearby"] = () => ({ server_time: NOW(), coverage: "ACTIVE", events: asked++ % 3 ? [] : [near] });
    const page = await browser.open(`${proxy.url}/admin`, { width: 1366, height: 768 });
    try {
      await signIn(page);
      await page.until('document.querySelectorAll("#who li").length === 3', "the riders", 8);
      await page.until('document.querySelectorAll("#who li[data-state=not]").length === 2', "their results", 8);
      assert.equal(await page.run('document.querySelectorAll("#who li[data-state=warned]").length'), 1);
      assert.match(await page.text("#who"), /riders are SIMULATED/);
      assert.match(await page.text("#source"), /position is SIMULATED/);
      assert.equal(await page.run("document.querySelector(\"#banner\")"), null);
      await page.screenshot("who");
      assert.deepEqual(await page.run(ACCESSIBLE), []);
      await page.resize(390, 844);
      assert.ok(await page.run("document.documentElement.scrollWidth <= innerWidth"), "fits a phone");
      proxy.faults["/api/v1/events"] = () => ({ events: [] });
      await page.until('document.querySelector("#who").hidden', "no hazard, no picture", 8);
      assert.deepEqual(page.errors, []);
    } finally { await page.close(); proxy.close(); }
  });

  test("the board's readings are shown, and vanish with the board", async () => {
    const proxy = await startProxy(BASE);
    const ok = { status: "OK", simulated: false };
    proxy.faults["/api/v1/environment"] = () => ({ board: "CONNECTED", sensor: { ...ok, temperature_c: 25, pressure_hpa: 1015 }, light: { ...ok, illuminance_lx: 3 } });
    const page = await browser.open(`${proxy.url}/admin`, { width: 1366, height: 768 });
    try {
      await signIn(page);
      await page.until('/Night[^]*3 lx[^]*25\\.0 °C[^]*1015\\.0 hPa[^]*Measured now/.test(document.querySelector("#environment").innerText)', "the readings", 8);
      assert.deepEqual(await page.run(ACCESSIBLE), []);
      proxy.faults["/api/v1/environment"] = "down";
      await page.until('/–[^]*–[^]*–[^]*not connected/.test(document.querySelector("#environment").innerText)', "no old readings", 8);
      await page.resize(390, 844);
      assert.ok(await page.run("document.documentElement.scrollWidth <= innerWidth"), "fits a phone");
    } finally { await page.close(); proxy.close(); }
  });

  test("admin page: a started demonstration comes into view by itself", async () => {
    const proxy = await startProxy(BASE);
    proxy.faults["/api/v1/events"] = () => ({ events: [] });
    proxy.faults["/api/v1/replay/demos"] = () => ({ demos: ["night"] });
    proxy.faults["/api/v1/replay/demos/night"] = () => ({ id: "d1" });
    proxy.faults["/api/v1/replay/upload"] = () => ({ id: "d1", state: "RUNNING" });
    const page = await browser.open(`${proxy.url}/admin`, { width: 1366, height: 768 });
    try {
      await signIn(page);
      await page.until('document.querySelector("#demos button")', "the demonstration", 8);
      await page.run('document.querySelector("#demos button").click()');
      await page.until('/^Playing/.test(document.querySelector("#uploadState").innerText)', "started", 8);
      proxy.faults["/api/v1/replay"] = replay(); // its first picture comes a little later
      await page.until('(({ top }) => top >= 0 && top < 300)(document.querySelector("#picture").getBoundingClientRect()) && !document.querySelector("#content").hidden', "the picture in view", 8);
      assert.deepEqual(page.errors, []);
    } finally { await page.close(); proxy.close(); }
  });

  test("admin page: upload form, refusals, and the switch to another video", async () => {
    const proxy = await startProxy(BASE);
    proxy.faults["/api/v1/events"] = () => ({ events: [] });
    const page = await browser.open(`${proxy.url}/admin`, { width: 1366, height: 768 });
    const state = (text) => page.until(`/${text}/.test(document.querySelector("#uploadState").innerText)`, text, 8);
    try {
      assert.equal(await page.run('getComputedStyle(document.querySelector("#choose")).display'), "none", "only after signing in");
      await signIn(page); // no video is playing yet
      await page.until('getComputedStyle(document.querySelector("#choose")).display !== "none"', "the form");
      assert.match(await page.text("#goLive"), /Connect live camera/);
      assert.ok(await page.run('document.querySelector("#file").getClientRects().length > 0'), "the upload is visible at once");
      assert.deepEqual(await page.run(ACCESSIBLE), []);
      const send = () => page.run('document.querySelector("#send").click()');
      await page.choose("#file", path.resolve("README.md"));
      await send();
      await state("Please choose a video");
      await page.run('{const c=document.querySelector("#camera");c.value="motorcycle";c.dispatchEvent(new Event("change"))}');
      assert.match(await page.text("#hint"), /no hazard can be confirmed/);
      assert.equal(await page.run('getComputedStyle(document.querySelector("#road")).display'), "none");
      proxy.faults["/api/v1/replay"] = replay({ started_at: "2026-01-01T00:00:00Z" });
      await page.until('/Pass 1/.test(document.querySelector("#caption").innerText)', "the first video", 8);
      proxy.faults["/api/v1/replay"] = replay({ started_at: "2026-01-01T00:01:00Z", video: "second.mp4" });
      await page.until('/second/.test(document.querySelector("#source").innerText)', "the second video", 8);
      await page.resize(390, 844);
      assert.ok(await page.run("document.documentElement.scrollWidth <= innerWidth"), "fits a phone");
      assert.deepEqual(page.errors, []);
    } finally { await page.close(); proxy.close(); }
  });
});
