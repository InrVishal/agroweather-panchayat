/**
 * Product smoke: API + page load via HTTP.
 *   node product_smoke.js
 * Starts py backend/product_server.py --port 8767 if needed.
 */
const { spawn } = require("child_process");
const http = require("http");

const PORT = 8767;
const BASE = "http://127.0.0.1:" + PORT;

function get(path) {
  return new Promise((resolve, reject) => {
    http.get(BASE + path, (res) => {
      const chunks = [];
      res.on("data", (c) => chunks.push(c));
      res.on("end", () => {
        const buf = Buffer.concat(chunks).toString("utf8");
        resolve({ status: res.statusCode, body: buf, headers: res.headers });
      });
    }).on("error", reject);
  });
}

function waitHealth(ms) {
  const t0 = Date.now();
  return new Promise((resolve, reject) => {
    const tick = () => {
      get("/api/health").then((r) => {
        if (r.status === 200) resolve();
        else if (Date.now() - t0 > ms) reject(new Error("health timeout"));
        else setTimeout(tick, 250);
      }).catch(() => {
        if (Date.now() - t0 > ms) reject(new Error("health timeout"));
        else setTimeout(tick, 250);
      });
    };
    tick();
  });
}

async function main() {
  const child = spawn("py", ["backend/product_server.py", "--port", String(PORT)], {
    stdio: "pipe",
    windowsHide: true,
  });
  let failed = 0;
  const check = (name, ok, extra) => {
    console.log((ok ? "PASS" : "FAIL") + "  " + name + (extra ? "  " + extra : ""));
    if (!ok) failed++;
  };
  try {
    await waitHealth(20000);
    check("startup", true);

    const health = JSON.parse((await get("/api/health")).body);
    check("api health", health.status === "ok");

    const page = await get("/");
    check("dashboard html", page.status === 200 && page.body.includes("AgroWeather Panchayat"));
    check("css asset", (await get("/product/styles.css")).status === 200);
    check("js asset", (await get("/product/app.js")).status === 200);

    const loc = JSON.parse((await get("/api/locations")).body);
    check("navigation districts", loc.districts && loc.districts.length > 10);

    const search = JSON.parse((await get("/api/search?q=Belur")).body);
    check("panchayat search", search.results && search.results.length >= 0);

    const fc = JSON.parse((await get("/api/forecast?lat=13.0453&lon=75.8028&date=2025-08-15&lead=1")).body);
    check("forecast pending panchayat", fc.panchayat_prediction && fc.panchayat_prediction.status === "pending_validation");
    check("thresholds pending", fc.thresholds && fc.thresholds.status === "pending_validation");

    const adv = JSON.parse((await get("/api/advisory")).body);
    check("advisory empty/pending", adv.status === "pending_validation");

    const demo = JSON.parse((await get("/api/demo/scenario")).body);
    check("demo mode labelled", demo.data_class === "demonstration");

    const missing = await get("/no-such-route");
    check("failed request is json 404", missing.status === 404 && missing.body.includes("not found"));

    const inst = await get("/instrument");
    check("scientific instrument still served", inst.status === 200);

    const arch = await get("/docs/SYSTEM_ARCHITECTURE.svg");
    check("architecture svg", arch.status === 200);
  } catch (e) {
    check("exception", false, e.message);
  } finally {
    child.kill();
  }
  if (failed) {
    console.log("\nSMOKE FAILED", failed);
    process.exit(1);
  }
  console.log("\nSMOKE PASSED");
}

main();
