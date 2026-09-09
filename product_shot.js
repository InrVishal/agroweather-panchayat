/**
 * Capture screenshots of the workstation for visual review.
 *   node product_shot.js
 * Writes shots/ws_*.png. Local only; nothing is uploaded.
 */
const { spawn } = require("child_process");
const fs = require("fs");
const http = require("http");
const path = require("path");
const os = require("os");

const CHROME = [
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
].find((p) => fs.existsSync(p));
const APP_PORT = 8793, CDP_PORT = 9339;
const PAGE = "http://127.0.0.1:" + APP_PORT + "/";

function get(url) {
  return new Promise((res, rej) => {
    http.get(url, (r) => { const c = []; r.on("data", (d) => c.push(d));
      r.on("end", () => res({ status: r.statusCode, body: Buffer.concat(c).toString() })); }).on("error", rej);
  });
}
function wait(url, ms) {
  const t0 = Date.now();
  return new Promise((res, rej) => {
    const t = () => get(url).then((r) => (r.status === 200 ? res() : setTimeout(t, 200)))
      .catch(() => (Date.now() - t0 > ms ? rej(new Error("timeout")) : setTimeout(t, 200)));
    t();
  });
}
function cdp(url) {
  const ws = new WebSocket(url); let id = 0; const pend = new Map();
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data);
    if (m.id && pend.has(m.id)) { const { resolve, reject } = pend.get(m.id); pend.delete(m.id);
      m.error ? reject(new Error(JSON.stringify(m.error))) : resolve(m.result); }
  });
  return {
    ready: new Promise((r, j) => { ws.addEventListener("open", r); ws.addEventListener("error", j); }),
    send(method, params = {}) {
      const mid = ++id;
      return new Promise((resolve, reject) => { pend.set(mid, { resolve, reject });
        ws.send(JSON.stringify({ id: mid, method, params })); });
    },
    close() { ws.close(); },
  };
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  if (!CHROME) { console.log("SKIP: no Chrome"); return; }
  fs.mkdirSync("shots", { recursive: true });
  const server = spawn("py", ["backend/product_server.py", "--port", String(APP_PORT)],
    { stdio: "pipe", windowsHide: true });
  const ud = fs.mkdtempSync(path.join(os.tmpdir(), "aws-"));
  const chrome = spawn(CHROME, ["--headless=new", "--disable-gpu",
    "--remote-debugging-port=" + CDP_PORT, "--user-data-dir=" + ud, "--no-first-run",
    "--force-device-scale-factor=1"], { stdio: "pipe" });
  try {
    await wait("http://127.0.0.1:" + APP_PORT + "/api/health", 30000);
    await wait("http://127.0.0.1:" + CDP_PORT + "/json/version", 20000);
    let tgt = null;
    for (let i = 0; i < 40 && !tgt; i++) {
      const l = JSON.parse((await get("http://127.0.0.1:" + CDP_PORT + "/json/list")).body);
      tgt = l.find((t) => t.type === "page" && t.webSocketDebuggerUrl);
      if (!tgt) await sleep(250);
    }
    const c = cdp(tgt.webSocketDebuggerUrl);
    await c.ready;
    await c.send("Runtime.enable"); await c.send("Page.enable");
    await c.send("Emulation.setDeviceMetricsOverride",
      { width: 1600, height: 950, deviceScaleFactor: 1, mobile: false });
    await c.send("Page.navigate", { url: PAGE });
    await sleep(6000);
    const ev = async (e) => (await c.send("Runtime.evaluate",
      { expression: e, returnByValue: true, awaitPromise: true })).result.value;
    const shot = async (name) => {
      const r = await c.send("Page.captureScreenshot", { format: "png" });
      fs.writeFileSync("shots/ws_" + name + ".png", Buffer.from(r.data, "base64"));
      console.log("wrote shots/ws_" + name + ".png");
    };
    // Crop to just the Distribution & Uncertainty panel, for close visual review.
    const shotPanel = async (name) => {
      const b = await ev(`(()=>{const e=document.getElementById('card-unc');const r=e.getBoundingClientRect();
        return JSON.stringify({x:Math.floor(r.left),y:Math.floor(r.top),w:Math.ceil(r.width),h:Math.ceil(r.height)});})()`);
      const cl = JSON.parse(b);
      const r = await c.send("Page.captureScreenshot",
        { format: "png", clip: { x: cl.x, y: cl.y, width: cl.w, height: cl.h, scale: 2 } });
      fs.writeFileSync("shots/ws_" + name + ".png", Buffer.from(r.data, "base64"));
      // A clipped capture with scale:2 perturbs the emulated viewport, which changes
      // what a later fitBounds computes. Restore it so the map keeps behaving normally.
      await c.send("Emulation.setDeviceMetricsOverride",
        { width: 1600, height: 950, deviceScaleFactor: 1, mobile: false });
      await sleep(400);
      await ev("window.dispatchEvent(new Event('resize'))");
      console.log("wrote shots/ws_" + name + ".png  (" + cl.w + "x" + cl.h + ")");
    };
    const sel = (id, v) => `(()=>{const e=document.getElementById('${id}');e.value=${JSON.stringify(v)};e.dispatchEvent(new Event('change'));return 1})()`;
    const byName = (id, n) => `(()=>{const e=document.getElementById('${id}');const o=[...e.options].find(o=>o.textContent.trim()===${JSON.stringify(n)});return o?o.value:null})()`;
    const waitOpt = async (id, n) => {
      for (let i = 0; i < 60; i++) {
        const v = await ev(byName(id, n));
        if (v) return v;
        await sleep(250);
      }
      return null;
    };

    await shot("1_india");
    await shotPanel("panel_1_initial");
    await ev(sel("sel-state", "KA"));
    const d = await waitOpt("sel-district", "Hassan");
    await ev(sel("sel-district", d));
    console.log("  after district-select:", await ev("document.getElementById('st-coords').textContent"));
    const b2 = await waitOpt("sel-block", "Belur");
    console.log("  when Belur appeared  :", await ev("document.getElementById('st-coords').textContent"));
    await ev(sel("sel-block", b2));
    await sleep(1200);
    console.log("  1.2s after block-sel :", await ev("document.getElementById('st-coords').textContent"));
    // block level: Belur's real stations must be visible and prominent
    await sleep(3500);
    console.log("  coords at shot:", await ev("document.getElementById('st-coords').textContent"));
    await shot("2_belur_block");
    console.log("  stations status:", await ev("document.getElementById('st-stations').textContent"));
    console.log("  coverage panel :", (await ev("document.getElementById('coverage').innerText")).split(String.fromCharCode(10)).join(" | "));
    console.log("  map status     :", await ev("document.getElementById('map-status').innerText"));
    const p = await waitOpt("sel-pan", "Arehalli");
    await ev(sel("sel-pan", p));
    await sleep(3000);
    await shot("3_arehalli");
    // zoom right in so road/street detail is visible
    await ev(`(()=>{const m=document.querySelector('.leaflet-container');return 1})()`);
    await ev("window.dispatchEvent(new Event('resize'))");
    await sleep(500);
    await shotPanel("panel_2_real_with_ecmwf");
    // responsive sweep at the widths the brief names
    for (const w of [1440, 1280, 1024]) {
      await c.send("Emulation.setDeviceMetricsOverride",
        { width: w, height: 900, deviceScaleFactor: 1, mobile: false });
      await sleep(1200);
      await ev("window.dispatchEvent(new Event('resize'))");
      await sleep(900);
      const r = await c.send("Page.captureScreenshot", { format: "png" });
      fs.writeFileSync("shots/ws_w" + w + ".png", Buffer.from(r.data, "base64"));
      const mapw = await ev("Math.round(document.getElementById('stage').getBoundingClientRect().width)");
      console.log("  " + w + "px -> map " + mapw + "px wide");
    }
    await c.send("Emulation.setDeviceMetricsOverride",
      { width: 1600, height: 950, deviceScaleFactor: 1, mobile: false });
    await sleep(900);
    await ev("document.getElementById('btn-demo').click()"); await sleep(3000);
    await shot("4_demo");
    await shotPanel("panel_demo");
    c.close();
  } finally {
    try { chrome.kill(); } catch (e) {}
    try { server.kill(); } catch (e) {}
  }
})().catch((e) => { console.error("SHOT FAILED", e.message); process.exit(1); });
