/**
 * Chrome check for the product dashboard (CDP, no puppeteer).
 *   node product_browser_check.js
 * Expects the product server on PORT (default 8765) or starts it.
 */
const { spawn } = require("child_process");
const fs = require("fs");
const http = require("http");
const path = require("path");

const CHROME = [
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
].find((p) => fs.existsSync(p));

const APP_PORT = 8770;
const CDP_PORT = 9334;
const PAGE = "http://127.0.0.1:" + APP_PORT + "/";

function get(url) {
  return new Promise((resolve, reject) => {
    http.get(url, (res) => {
      const c = [];
      res.on("data", (d) => c.push(d));
      res.on("end", () => resolve({ status: res.statusCode, body: Buffer.concat(c).toString("utf8") }));
    }).on("error", reject);
  });
}

function wait(url, ms) {
  const t0 = Date.now();
  return new Promise((resolve, reject) => {
    const tick = () => {
      get(url).then((r) => r.status === 200 ? resolve() : setTimeout(tick, 200))
        .catch(() => Date.now() - t0 > ms ? reject(new Error("timeout " + url)) : setTimeout(tick, 200));
    };
    tick();
  });
}

function cdp(url) {
  const ws = new WebSocket(url);
  let id = 0;
  const pending = new Map();
  const handlers = [];
  ws.addEventListener("message", (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) {
      const { resolve, reject } = pending.get(m.id);
      pending.delete(m.id);
      m.error ? reject(new Error(JSON.stringify(m.error))) : resolve(m.result);
    } else if (m.method) handlers.forEach((h) => h(m.method, m.params));
  });
  return {
    ready: new Promise((res, rej) => {
      ws.addEventListener("open", res);
      ws.addEventListener("error", rej);
    }),
    send(method, params = {}) {
      const mid = ++id;
      return new Promise((resolve, reject) => {
        pending.set(mid, { resolve, reject });
        ws.send(JSON.stringify({ id: mid, method, params }));
      });
    },
    on(fn) { handlers.push(fn); },
    close() { ws.close(); },
  };
}

async function evalIn(c, expr) {
  const r = await c.send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true });
  if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails));
  return r.result.value;
}

async function main() {
  if (!CHROME) {
    console.log("SKIP: Chrome not found");
    process.exit(0);
  }
  const server = spawn("py", ["backend/product_server.py", "--port", String(APP_PORT)], { stdio: "pipe", windowsHide: true });
  const userData = fs.mkdtempSync(path.join(require("os").tmpdir(), "aw-"));
  const chrome = spawn(CHROME, [
    "--headless=new",
    "--disable-gpu",
    "--remote-debugging-port=" + CDP_PORT,
    "--user-data-dir=" + userData,
    "--no-first-run",
  ], { stdio: "pipe" });

  const errors = [];
  try {
    await wait("http://127.0.0.1:" + APP_PORT + "/api/health", 25000);
    await wait("http://127.0.0.1:" + CDP_PORT + "/json/version", 15000);
    // Attach to the PAGE target: current Chrome exposes no Runtime/Page domain on the
    // browser-level endpoint, so the old ver.webSocketDebuggerUrl attach fails outright.
    let tgt = null;
    for (let i = 0; i < 40 && !tgt; i++) {
      const list = JSON.parse((await get("http://127.0.0.1:" + CDP_PORT + "/json/list")).body);
      tgt = list.find((t) => t.type === "page" && t.webSocketDebuggerUrl);
      if (!tgt) await new Promise((r) => setTimeout(r, 250));
    }
    if (!tgt) throw new Error("no CDP page target");
    const client = cdp(tgt.webSocketDebuggerUrl);
    await client.ready;
    await client.send("Runtime.enable");
    await client.send("Network.enable");
    await client.send("Page.enable");
    client.on((method, params) => {
      if (method === "Runtime.exceptionThrown") errors.push("uncaught " + JSON.stringify(params.exceptionDetails));
      if (method === "Runtime.consoleAPICalled" && (params.type === "error" || params.type === "warning")) {
        const t = (params.args || []).map((a) => a.value || a.description || "").join(" ");
        if (t) errors.push(params.type + ": " + t);
      }
      if (method === "Network.loadingFailed") errors.push("net fail " + (params.errorText || ""));
    });
    await client.send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
    await client.send("Page.navigate", { url: PAGE });
    await new Promise((r) => setTimeout(r, 2500));
    const title = await evalIn(client, "document.title");
    const h1 = await evalIn(client, "document.querySelector('.tb-name').textContent");
    const views = await evalIn(client, "document.querySelectorAll('#nav button').length");
    const broken = await evalIn(client, `[...document.querySelectorAll('img')].filter(i => i.naturalWidth===0 && i.src).map(i => i.src)`);
    console.log("title", title);
    console.log("h1", h1);
    console.log("nav buttons", views);
    console.log("broken images", broken);
    console.log("console/network issues", errors.length ? errors : "none");
    if (title.indexOf("AgroWeather Panchayat") !== 0) throw new Error("bad title: " + title);
    if (views < 3) throw new Error("nav missing");
    const uncaught = errors.filter((e) => e.startsWith("uncaught"));
    if (uncaught.length) throw new Error(uncaught.join("; "));
    client.close();
    console.log("CHROME CHECK PASSED");
  } finally {
    try { chrome.kill(); } catch (e) {}
    try { server.kill(); } catch (e) {}
  }
}

main().catch((e) => {
  console.error("CHROME CHECK FAILED", e.message);
  process.exit(1);
});
