// Watches the replay page during scripts/run_road_test.py and writes down what it showed.
import { writeFileSync } from "node:fs";
import path from "node:path";
import { sleep, startBrowser, startProxy } from "./harness.mjs";

const { AVYUKT_BASE: BASE, AVYUKT_TEST_ADMIN: ADMIN, AVYUKT_SCREENSHOTS: OUT } = process.env;
const proxy = await startProxy(BASE), browser = await startBrowser();
try {
  const page = await browser.open(`${proxy.url}/replay`, { width: 1366, height: 900 });
  await page.run(`document.querySelector("#token").value=${JSON.stringify(ADMIN)};document.querySelector("#login button").click()`);
  writeFileSync(path.join(OUT, "page-open"), "");
  const headlines = new Set(), wanted = [5, 15, 28];
  let drawn = 0;
  for (let turn = 0; turn < 1200; turn += 1) {
    const now = await page.run(`({ caption: document.querySelector("#caption").textContent, feed: document.querySelector("#feed").textContent,
      headline: document.querySelector("#headline").textContent, hidden: document.querySelector("#content").hidden,
      drawn: Number(document.querySelector("#picture").dataset.shown ?? 0) })`);
    drawn = now.drawn;
    const at = Number(/, ([\d.]+) s/.exec(now.caption)?.[1] ?? -1);
    if (!now.hidden) { headlines.add(now.headline); }
    if (wanted.length && at >= wanted[0]) await page.screenshot(`road-${wanted.shift()}s`, false);
    if (/has ended/.test(now.feed)) break;
    await sleep(60);
  }
  await sleep(2500); // one more round of events
  await page.screenshot("road-end");
  writeFileSync(path.join(OUT, "page.json"), JSON.stringify({
    pictures_drawn: drawn, headlines: [...headlines],
    rider_requests: proxy.requests.filter((r) => r.includes("/events/nearby")).length,
    log: await page.run('[...document.querySelectorAll("#log li")].map((e) => e.innerText)'),
    message: await page.text("#warning"), events: await page.text("#events"), page_errors: page.errors }, null, 1));
} finally {
  await browser.close();
  proxy.close();
}
