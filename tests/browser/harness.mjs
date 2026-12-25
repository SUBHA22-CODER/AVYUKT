// Drives an installed Chrome or Edge without extra packages, and stands between
// page and backend so that failures can be made on purpose.
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";

const PROGRAMS = [
  process.env.AVYUKT_BROWSER,
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "/usr/bin/google-chrome", "/usr/bin/chromium",
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
];
export const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** The backend, seen through a proxy. faults: path -> name of a fault, or a function(query) that makes the answer. */
export async function startProxy(backend) {
  const target = new URL(backend);
  const proxy = { faults: {}, requests: [] };
  const server = http.createServer((request, response) => {
    const chunks = [];
    request.on("data", (chunk) => chunks.push(chunk));
    request.on("end", () => {
      const where = request.url.split("?")[0];
      proxy.requests.push(`${request.method} ${request.url}`);
      const fault = where.startsWith("/api/") ? proxy.faults[where] ?? proxy.faults["*"] : undefined;
      const reply = (status, type, body) => {
        response.writeHead(status, { "Content-Type": type });
        response.end(body);
      };
      if (fault === "down") return request.socket.destroy();
      if (fault === "error") return reply(503, "application/json", '{"error":{"code":"DATABASE_UNAVAILABLE"}}');
      if (fault === "busy") return reply(429, "application/json", '{"error":{"code":"RATE_LIMITED"}}');
      if (fault === "html") return reply(200, "text/html", "<html>Log in to the Wi-Fi</html>");
      if (fault === "silent") return undefined;
      if (typeof fault === "function") {
        return reply(200, "application/json", JSON.stringify(fault(new URL(request.url, "http://x").searchParams)));
      }
      const onward = http.request({ host: target.hostname, port: target.port, path: request.url,
        method: request.method, headers: request.headers }, (answer) => {
        response.writeHead(answer.statusCode, answer.headers);
        answer.pipe(response);
      });
      onward.on("error", () => request.socket.destroy());
      onward.end(Buffer.concat(chunks));
      return undefined;
    });
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  proxy.url = `http://127.0.0.1:${server.address().port}`;
  proxy.close = () => { server.closeAllConnections(); server.close(); };
  return proxy;
}

export async function startBrowser() {
  const program = PROGRAMS.find((p) => p && existsSync(p));
  if (!program) throw new Error("no Chrome or Edge found; set AVYUKT_BROWSER to its path");
  const profile = mkdtempSync(path.join(os.tmpdir(), "avyukt-browser-"));
  const child = spawn(program, [
    "--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run",
    "--no-default-browser-check", "--mute-audio", "--disable-background-networking",
    "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows", "--disable-component-update", "--disable-sync",
    // Whatever a page asks for, only this computer can be reached.
    "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1",
    ...(process.env.CI ? ["--no-sandbox"] : []), "about:blank",
  ], { stdio: "ignore" });
  const portFile = path.join(profile, "DevToolsActivePort");
  for (let i = 0; i < 150 && !existsSync(portFile); i += 1) await sleep(100);
  await sleep(100);
  const [port, address] = readFileSync(portFile, "utf8").trim().split("\n");
  const socket = new WebSocket(`ws://127.0.0.1:${port}${address}`);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
  const waiting = new Map(), listeners = new Map();
  let last = 0;
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.id) {
      const { resolve, reject } = waiting.get(message.id);
      waiting.delete(message.id);
      return message.error ? reject(new Error(message.error.message)) : resolve(message.result);
    }
    return listeners.get(message.sessionId)?.(message);
  };
  const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
    last += 1;
    waiting.set(last, { resolve, reject });
    socket.send(JSON.stringify({ id: last, method, params, sessionId }));
  });

  async function open(url, { width = 390, height = 844, before = "" } = {}) {
    const { browserContextId } = await send("Target.createBrowserContext");
    const { targetId } = await send("Target.createTarget", { url: "about:blank", browserContextId });
    const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
    const call = (method, params) => send(method, params, sessionId);
    const page = { errors: [], addresses: [] };
    listeners.set(sessionId, ({ method, params }) => {
      if (method === "Runtime.exceptionThrown") page.errors.push(params.exceptionDetails.exception?.description ?? "exception");
      // A blocked or broken request is expected here; anything else is a fault of the page.
      if (method === "Log.entryAdded" && params.entry.level === "error" && params.entry.source !== "network") page.errors.push(params.entry.text);
      if (method === "Network.requestWillBeSent") page.addresses.push(params.request.url);
    });
    for (const domain of ["Page", "Runtime", "Log", "Network"]) await call(`${domain}.enable`);
    page.resize = (w, h) => call("Emulation.setDeviceMetricsOverride",
      { width: w, height: h, deviceScaleFactor: 1, mobile: w < 700 });
    await page.resize(width, height);
    // Speech and vibration are recorded, not performed. GPS is never asked for: a page
    // that starts a real ride meets this stand-in, which reports nothing until told to.
    await call("Page.addScriptToEvaluateOnNewDocument", { source: `
      window.spoken = []; window.spokenAt = []; window.vibrated = 0; window.gps = {};
      speechSynthesis.speak = (speech) => { spoken.push(speech.text); spokenAt.push(Date.now()); };
      navigator.vibrate = () => { vibrated += 1; return true; };
      Object.defineProperty(navigator, "geolocation", { value: {
        watchPosition(ok, failed) { gps = { ok, failed }; return 1; }, clearWatch() { gps = {}; } } });
      ${before}` });
    await call("Page.navigate", { url });
    page.run = async (code) => {
      const { result, exceptionDetails } = await call("Runtime.evaluate",
        { expression: code, awaitPromise: true, returnByValue: true, userGesture: true });
      if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
      return result.value;
    };
    page.until = async (code, what = code, seconds = 20) => {
      const end = Date.now() + seconds * 1000;
      while (Date.now() < end) {
        if (await page.run(`(() => { try { return Boolean(${code}); } catch { return false; } })()`)) return;
        await sleep(100);
      }
      const seen = await page.run("document.body.innerText.slice(0, 600)");
      throw new Error(`not seen within ${seconds} s: ${what}\nThe page shows:\n${seen}`);
    };
    page.text = (selector) => page.run(`document.querySelector(${JSON.stringify(selector)})?.innerText`);
    page.click = async (selector) => { // a real mouse click at that place
      const [x, y] = await page.run(`(() => { const e = document.querySelector(${JSON.stringify(selector)});
        e.scrollIntoView({ block: "center" }); const r = e.getBoundingClientRect();
        return [r.x + r.width / 2, r.y + r.height / 2]; })()`);
      for (const type of ["mousePressed", "mouseReleased"]) {
        await call("Input.dispatchMouseEvent", { type, x, y, button: "left", clickCount: 1 });
      }
    };
    page.offline = (offline) => call("Network.emulateNetworkConditions",
      { offline, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
    /** Chooses files as a person would in the file window. */
    page.choose = async (selector, ...files) => {
      const { result } = await call("Runtime.evaluate", { expression: `document.querySelector(${JSON.stringify(selector)})` });
      await call("DOM.setFileInputFiles", { objectId: result.objectId, files });
    };
    page.screenshot = async (name, full = true) => {
      const folder = process.env.AVYUKT_SCREENSHOTS;
      if (!folder) return;
      mkdirSync(folder, { recursive: true });
      const { data } = await call("Page.captureScreenshot", { format: "png", captureBeyondViewport: full });
      writeFileSync(path.join(folder, `${name}.png`), Buffer.from(data, "base64"));
    };
    page.close = () => send("Target.disposeBrowserContext", { browserContextId });
    await page.until('document.readyState === "complete" && location.href !== "about:blank"', "page loaded");
    return page;
  }

  async function close() {
    await send("Browser.close").catch(() => {});
    if (child.exitCode === null) await Promise.race([new Promise((r) => child.once("exit", r)), sleep(5000)]);
    if (child.exitCode === null) child.kill();
    socket.close();
    try {
      rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
    } catch (error) { // Windows can keep a closed browser's files locked for a while
      console.warn(`temporary browser folder left behind: ${error.code}`);
    }
  }
  return { open, close };
}
