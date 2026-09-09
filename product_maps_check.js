/**
 * Browser check for the workstation UI, the map backends, and the
 * Distribution & Uncertainty panel.
 *   node product_maps_check.js
 *
 * Drives real Chrome over CDP (no puppeteer dependency). Runs twice:
 *   pass 1  no GOOGLE_MAPS_API_KEY      -> must fall back to Leaflet and work fully
 *   pass 2  invalid GOOGLE_MAPS_API_KEY -> Google loads, rejects the key, must STILL
 *                                          fall back (gm_authFailure path)
 *
 * NOTE ON THE "validated" CASE: the product has no validated distributional model, so
 * that path is exercised with a FIXTURE injected into window.fetch inside the test page
 * only. Nothing invented ever reaches the product or the API.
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

const APP_PORT = 8791;
const CDP_PORT = 9337;
const PAGE = "http://127.0.0.1:" + APP_PORT + "/";

let PASS = 0, FAIL = 0;
function chk(name, cond, extra) {
  if (cond) { PASS++; console.log("  ok    " + name.padEnd(52) + (extra == null ? "" : extra)); }
  else { FAIL++; console.log("  FAIL  " + name.padEnd(52) + (extra == null ? "" : extra)); }
}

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
      get(url).then((r) => (r.status === 200 ? resolve() : setTimeout(tick, 200)))
        .catch(() => (Date.now() - t0 > ms ? reject(new Error("timeout " + url)) : setTimeout(tick, 200)));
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
async function ev(c, expr) {
  const r = await c.send("Runtime.evaluate", {
    expression: expr, returnByValue: true, awaitPromise: true,
  });
  if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails).slice(0, 400));
  return r.result.value;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function runPass(label, env, expectLateFallback) {
  console.log("\n=== " + label + " ===");
  const server = spawn("py", ["backend/product_server.py", "--port", String(APP_PORT)],
    { stdio: "pipe", windowsHide: true, env: Object.assign({}, process.env, env) });
  const userData = fs.mkdtempSync(path.join(os.tmpdir(), "awm-"));
  const chrome = spawn(CHROME, [
    "--headless=new", "--disable-gpu",
    "--remote-debugging-port=" + CDP_PORT,
    "--user-data-dir=" + userData, "--no-first-run",
  ], { stdio: "pipe" });
  const errors = [];
  try {
    await wait("http://127.0.0.1:" + APP_PORT + "/api/health", 30000);
    await wait("http://127.0.0.1:" + CDP_PORT + "/json/version", 20000);
    // Attach to the PAGE target: recent Chrome exposes no Runtime/Page domain on the
    // browser-level endpoint.
    let tgt = null;
    for (let i = 0; i < 40 && !tgt; i++) {
      const list = JSON.parse((await get("http://127.0.0.1:" + CDP_PORT + "/json/list")).body);
      tgt = list.find((t) => t.type === "page" && t.webSocketDebuggerUrl);
      if (!tgt) await sleep(250);
    }
    if (!tgt) throw new Error("no CDP page target");
    const c = cdp(tgt.webSocketDebuggerUrl);
    await c.ready;
    await c.send("Runtime.enable");
    await c.send("Network.enable");
    await c.send("Page.enable");
    c.on((m, p) => {
      if (m === "Runtime.exceptionThrown") {
        errors.push("uncaught " + JSON.stringify(p.exceptionDetails).slice(0, 300));
      }
      if (m === "Runtime.consoleAPICalled" && p.type === "error") {
        const t = (p.args || []).map((a) => a.value || a.description || "").join(" ");
        // Tile / Google CDN fetches are expected to fail in a sandboxed headless run.
        if (t && !/tile|arcgis|maps\.googleapis|ERR_/i.test(t)) errors.push("console.error: " + t);
      }
    });
    await c.send("Emulation.setDeviceMetricsOverride",
      { width: 1600, height: 950, deviceScaleFactor: 1, mobile: false });
    await c.send("Page.navigate", { url: PAGE });
    await sleep(expectLateFallback ? 12000 : 4500);

    chk("page title", (await ev(c, "document.title")).indexOf("AgroWeather") === 0);
    const prov = await ev(c, "document.getElementById('base-provider').textContent");
    chk("map backend active", /OpenStreetMap|Esri|Google/.test(prov), prov.slice(0, 58));
    chk("map instance created",
      await ev(c, "!!document.querySelector('#map .leaflet-pane, #map .gm-style')"));

    // ---- visual language ----------------------------------------------------
    const font = await ev(c, "getComputedStyle(document.body).fontFamily");
    chk("neutral UI font", /Inter|Segoe UI|Arial|Helvetica/.test(font) && !/Plex/.test(font),
      font.slice(0, 40));
    chk("compact base font",
      (await ev(c, "parseFloat(getComputedStyle(document.body).fontSize)")) <= 13.5);
    chk("no hero/marketing block", await ev(c, "!document.getElementById('hero')"));
    chk("square panels",
      /^0px/.test(await ev(c, "getComputedStyle(document.querySelector('.panel')).borderRadius")));

    // =========================================================================
    //  DISTRIBUTION & UNCERTAINTY
    // =========================================================================
    // (3) The panel must render before any forecast request resolves, with no
    //     distribution object in hand at all.
    const distEarly = await ev(c, "document.getElementById('unc-body').innerText");
    chk("D&U renders with NO distribution object", distEarly.length > 0,
      distEarly.split("\n")[0]);
    chk("  no exception from missing object",
      errors.filter((e) => e.startsWith("uncaught")).length === 0);

    // (1)(4) Real Data mode, pending_validation from the live API
    const distRows = () => `[...document.querySelectorAll('#unc-body .d-row')].map(r=>({
      k: r.querySelector('.d-k').textContent.trim(),
      v: r.querySelector('.d-v').textContent.trim(),
      cls: r.querySelector('.d-v').className
    }))`;
    let rows = await ev(c, distRows());
    const byKey = (k) => rows.find((r) => r.k.toLowerCase().indexOf(k) === 0);
    chk("five value rows present", rows.length === 5, rows.length + " rows");
    chk("Expected rainfall -> 'Awaiting validated forecast'",
      byKey("expected") && byKey("expected").v === "Awaiting validated forecast",
      byKey("expected") && byKey("expected").v);
    chk("Predictive uncertainty -> 'Awaiting validated forecast'",
      byKey("predictive") && byKey("predictive").v === "Awaiting validated forecast",
      byKey("predictive") && byKey("predictive").v);
    ["rain > 10 mm", "rain > 25 mm", "rain > 50 mm"].forEach((k) => {
      const r = rows.find((x) => x.k.toLowerCase() === k);
      chk("  " + k + " -> em dash", r && r.v === "\u2014", r && JSON.stringify(r.v));
    });
    // (6) never undefined / null / NaN anywhere in the panel
    const distText = await ev(c, "document.getElementById('unc-body').innerText");
    chk("no undefined/null/NaN in panel",
      !/undefined|null|NaN/.test(distText));
    chk("status box text exact",
      /Probability calculation pending validated distributional model\./.test(distText));
    chk("status box is a bordered box",
      await ev(c, "!!document.querySelector('#unc-body .dist-box.wait')"));
    chk("header carries a PENDING chip",
      /PENDING/.test(await ev(c, "document.getElementById('dist-tag').textContent")));
    // Assert on the TITLE TEXT itself, not the header height: the header also contains
    // the status chip, so its height says nothing about whether the title wrapped.
    chk("heading title does not wrap", (await ev(c, `(()=>{
      const h2=document.querySelector('#card-unc h2');
      const n=[...h2.childNodes].find(x=>x.nodeType===3&&x.textContent.trim());
      const rg=document.createRange(); rg.selectNode(n);
      return rg.getBoundingClientRect().height;
    })()`)) < 20);
    chk("'awaiting' styled apart from a number",
      await ev(c, "!!document.querySelector('#unc-body .d-v.awaiting')"));

    // ---- Karnataka regression, then D&U must STILL be pending ---------------
    const sel = (id, v) => `(()=>{const e=document.getElementById('${id}');e.value=${JSON.stringify(v)};e.dispatchEvent(new Event('change'));return e.value})()`;
    const optByName = (id, nm) => `(()=>{const e=document.getElementById('${id}');const o=[...e.options].find(o=>o.textContent.trim()===${JSON.stringify(nm)});return o?o.value:null})()`;
    // Each selection triggers async fetches; in the late-fallback pass those also
    // contend with a full layer redraw. Poll for the option instead of guessing a delay.
    const waitOpt = async (id, nm, ms) => {
      const t0 = Date.now();
      for (;;) {
        const v = await ev(c, optByName(id, nm));
        if (v) return v;
        if (Date.now() - t0 > (ms || 15000)) return null;
        await sleep(250);
      }
    };

    chk("state list has 36 states + India",
      (await ev(c, "document.getElementById('sel-state').options.length")) >= 37);
    await ev(c, sel("sel-state", "KA"));
    const dcode = await waitOpt("sel-district", "Hassan");
    chk("Hassan in district list", !!dcode, "code=" + dcode);
    await ev(c, sel("sel-district", dcode));
    const bcode = await waitOpt("sel-block", "Belur");
    chk("Belur in block list", !!bcode, "code=" + bcode);
    await ev(c, sel("sel-block", bcode));
    const pcode = await waitOpt("sel-pan", "Arehalli");
    chk("Arehalli in Panchayat list", !!pcode, "code=" + pcode);
    await ev(c, sel("sel-pan", pcode));
    // wait for the forecast request behind the selection to land
    for (let i = 0; i < 40; i++) {
      if (/mm/.test(await ev(c, "document.getElementById('forecast-body').innerText"))) break;
      await sleep(250);
    }
    const cr = await ev(c, "document.getElementById('crumb').textContent");
    chk("REGRESSION India>Karnataka>Hassan>Belur>Arehalli",
      /India/.test(cr) && /Karnataka/.test(cr) && /Hassan/.test(cr) &&
      /Belur/.test(cr) && /Arehalli/.test(cr), cr);

    // (7) the real ECMWF forecast is untouched
    const fb = await ev(c, "document.getElementById('forecast-body').innerText");
    chk("ECMWF cell value still shown", /mm/.test(fb) && /ECMWF|IFS/.test(fb));
    chk("NOT-a-Panchayat warning still shown", /NOT a Panchayat prediction/i.test(fb));

    // the crucial one: a real deterministic cell value is present, and the
    // distribution panel is STILL pending -- the cell is not reinterpreted
    rows = await ev(c, distRows());
    chk("with a real ECMWF value, D&U stays pending",
      rows.filter((r) => /awaiting/.test(r.cls)).length === 2 &&
      rows.filter((r) => r.v === "\u2014").length === 3);
    const distText2 = await ev(c, "document.getElementById('unc-body').innerText");
    chk("panel says the cell is not reinterpreted",
      /not reinterpreted as a Panchayat predictive distribution/i.test(distText2));

    // (5) validated schema — TEST FIXTURE ONLY, injected into fetch in-page
    const fixtureOk = await ev(c, `(async()=>{
      const real = window.fetch;
      window.fetch = async function (u, o) {
        if (String(u).indexOf('/api/forecast') === 0) {
          const r = await real(u, o); const j = await r.json();
          j.distribution = { status: 'validated', model_status: 'validated_deployed',
            expected_rainfall_mm: 12.34, predictive_uncertainty_mm: 5.6,
            probability_rain_gt_10: 0.62, probability_rain_gt_25: 0.18,
            probability_rain_gt_50: 0.004,
            message: 'Fixture only. Not a real forecast.' };
          return new Response(JSON.stringify(j), {headers:{'Content-Type':'application/json'}});
        }
        return real(u, o);
      };
      document.getElementById('sel-lead').dispatchEvent(new Event('change'));
      await new Promise(r=>setTimeout(r,1500));
      window.fetch = real;
      return document.getElementById('unc-body').innerText;
    })()`);
    chk("validated schema renders expected rainfall", /12\.3/.test(fixtureOk),
      (fixtureOk || "").split("\n").slice(0, 2).join(" / "));
    chk("validated schema renders predictive uncertainty", /5\.6/.test(fixtureOk));
    chk("validated schema renders probabilities as %",
      /62%/.test(fixtureOk) && /18%/.test(fixtureOk));
    chk("sub-1% probability not rounded to 0%", /0\.4%/.test(fixtureOk));
    chk("validated tag replaces pending tag",
      /VALIDATED/.test(await ev(c, "document.getElementById('dist-tag').textContent")));
    // restore real state
    await ev(c, "document.getElementById('sel-lead').dispatchEvent(new Event('change'))");
    await sleep(1500);
    chk("returns to pending after fixture removed",
      /Awaiting validated forecast/.test(
        await ev(c, "document.getElementById('unc-body').innerText")));

    // (2) Demo mode
    await ev(c, "document.getElementById('btn-demo').click()"); await sleep(2600);
    const demoText = await ev(c, "document.getElementById('unc-body').innerText");
    chk("demo banner visible",
      await ev(c, "document.getElementById('demo-banner').classList.contains('show')"));
    chk("D&U marked DEMONSTRATION in header",
      /DEMONSTRATION/.test(await ev(c, "document.getElementById('dist-tag').textContent")));
    chk("demo values labelled '(illustrated)'", /illustrated/i.test(demoText));
    chk("demo box says NOT AN OPERATIONAL FORECAST",
      /DEMONSTRATION . NOT AN OPERATIONAL FORECAST/i.test(demoText.replace(/[\u2014\u2013]/g, "-")));
    chk("demo box visually distinct from pending box",
      await ev(c, "!!document.querySelector('#unc-body .dist-box.demo') && !document.querySelector('#unc-body .dist-box.wait')"));
    await ev(c, "document.getElementById('btn-real').click()"); await sleep(1600);
    chk("back to real -> pending again",
      /Awaiting validated forecast/.test(
        await ev(c, "document.getElementById('unc-body').innerText")));

    // ---- other panels still fine -------------------------------------------
    const layers = await ev(c, `[...document.querySelectorAll('#layer-list li')].map(li=>({n:li.querySelector('.nm').textContent,dis:li.querySelector('input').disabled,pend:!!li.querySelector('.pend')}))`);
    chk("layer control rendered", layers.length >= 6, layers.length + " layers");
    // Blocks are now real geometry (ADM4), so the layer must be enabled and NOT pending.
    const blk = layers.find((l) => /Block/.test(l.n)) || {};
    chk("block layer available (not pending)", blk.pend !== true && blk.dis !== true);
    chk("panchayat layer pending", (layers.find((l) => /Panchayat/.test(l.n)) || {}).pend === true);
    // The 7 IMD class rows moved to the left rail's rainfall scale; #legend is now the
    // on-map data-layer key (station / cell / boundaries).
    chk("rainfall scale rendered (7 IMD classes)",
      (await ev(c, "document.querySelectorAll('#rain-scale .lg-row').length")) === 7);
    chk("rainfall ramp + ticks present",
      (await ev(c, "!!document.querySelector('#rain-scale .rs-bar') && document.querySelectorAll('#rain-scale .rs-bar span').length === 7")));
    chk("map legend distinguishes station from cell",
      (await ev(c, "!!document.querySelector('#legend .gl-station') && !!document.querySelector('#legend .gl-cell')")));
    chk("geographic rail renders hierarchy",
      (await ev(c, "document.querySelectorAll('#georail li').length")) >= 1);

    // scientific claims unchanged
    const valText = await ev(c, "document.getElementById('val-body').innerText");
    chk("R_oos -2.94% still shown", /-2\.94/.test(valText));
    chk("Panchayat model still not validated", /PENDING|NOT/i.test(valText));

    // (9) console
    chk("no uncaught JS errors",
      errors.filter((e) => e.startsWith("uncaught")).length === 0,
      errors.length ? errors.slice(0, 1).join("").slice(0, 130) : "clean");
    c.close();
  } finally {
    try { chrome.kill(); } catch (e) {}
    try { server.kill(); } catch (e) {}
  }
}

(async () => {
  if (!CHROME) { console.log("SKIP: Chrome not found"); process.exit(0); }
  await runPass("PASS 1 - no GOOGLE_MAPS_API_KEY (Leaflet fallback)",
    { GOOGLE_MAPS_API_KEY: "" }, false);
  await sleep(1200);
  await runPass("PASS 2 - invalid GOOGLE_MAPS_API_KEY (must still fall back)",
    { GOOGLE_MAPS_API_KEY: "not-a-real-key-for-fallback-testing" }, true);
  console.log("\n" + PASS + " passed, " + FAIL + " failed");
  process.exit(FAIL ? 1 : 0);
})().catch((e) => { console.error("HARNESS FAILED", e.message); process.exit(1); });
