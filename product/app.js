/* AgroWeather Panchayat — product UI. Real Data mode never invents rainfall. */
(function () {
  "use strict";

  const state = {
    mode: "real",
    view: "dashboard",
    districts: [],
    district: null,
    block: null,
    panchayat: null,
    gauges: [],
    dates: [],
    demo: null,
    map: null,
    markers: null,
    cellLayer: null,
  };

  const el = (id) => document.getElementById(id);
  const text = (node, value) => { node.textContent = value == null ? "" : String(value); };

  function escapeAttr(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    }[c]));
  }

  async function api(path) {
    const r = await fetch(path, { headers: { Accept: "application/json" } });
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }

  function pendingBox(msg) {
    const d = document.createElement("div");
    d.className = "pending";
    text(d, msg);
    return d;
  }

  function row(k, v, cls) {
    const d = document.createElement("div");
    d.className = "row";
    const a = document.createElement("span");
    const b = document.createElement("span");
    if (cls) b.className = cls;
    text(a, k);
    text(b, v);
    d.append(a, b);
    return d;
  }

  function crumb() {
    const ol = el("crumb");
    ol.replaceChildren();
    const parts = [
      { label: "India", fn: () => selectState("IN") },
      { label: "Karnataka", fn: () => selectState("KA") },
    ];
    if (state.district) parts.push({ label: state.district.name, fn: () => selectDistrict(state.district.code) });
    if (state.block) parts.push({ label: state.block.name, fn: () => selectBlock(state.block.code) });
    if (state.panchayat) parts.push({ label: state.panchayat.name, fn: null });
    parts.forEach((p) => {
      const li = document.createElement("li");
      if (p.fn) {
        const b = document.createElement("button");
        b.type = "button";
        text(b, p.label);
        b.addEventListener("click", p.fn);
        li.appendChild(b);
      } else {
        text(li, p.label);
      }
      ol.appendChild(li);
    });
  }

  function fillSelect(sel, items, placeholder, valueKey, labelKey, selected) {
    sel.replaceChildren();
    const opt0 = document.createElement("option");
    opt0.value = "";
    text(opt0, placeholder);
    sel.appendChild(opt0);
    items.forEach((it) => {
      const o = document.createElement("option");
      o.value = it[valueKey];
      text(o, it[labelKey]);
      if (String(it[valueKey]) === String(selected)) o.selected = true;
      sel.appendChild(o);
    });
  }

  async function selectState(code) {
    if (code === "IN") {
      state.district = state.block = state.panchayat = null;
      fillSelect(el("sel-district"), state.districts, "Select district", "code", "name", "");
      fillSelect(el("sel-block"), [], "Select block", "code", "name");
      fillSelect(el("sel-pan"), [], "Select Panchayat", "code", "name");
      crumb();
      fitKarnataka();
      await refreshPanels();
      return;
    }
    state.district = state.block = state.panchayat = null;
    fillSelect(el("sel-district"), state.districts, "Select district", "code", "name", "");
    fillSelect(el("sel-block"), [], "Select block", "code", "name");
    fillSelect(el("sel-pan"), [], "Select Panchayat", "code", "name");
    crumb();
    fitKarnataka();
    await refreshPanels();
  }

  async function selectDistrict(code) {
    const d = state.districts.find((x) => x.code === code);
    const data = await api("/api/blocks?district_code=" + encodeURIComponent(code));
    state.district = { code, name: (d && d.name) || data.district.name, blocks: data.blocks };
    state.block = state.panchayat = null;
    fillSelect(el("sel-district"), state.districts, "Select district", "code", "name", code);
    fillSelect(el("sel-block"), data.blocks, "Select block", "code", "name", "");
    fillSelect(el("sel-pan"), [], "Select Panchayat", "code", "name");
    crumb();
    const g = state.gauges.filter((x) => x.district_code === code);
    if (g.length) fitPoints(g);
    await refreshPanels();
  }

  async function selectBlock(code) {
    if (!state.district) return;
    const data = await api(
      "/api/panchayats?district_code=" + encodeURIComponent(state.district.code) +
      "&block_code=" + encodeURIComponent(code)
    );
    const b = state.district.blocks.find((x) => x.code === code);
    state.block = { code, name: (b && b.name) || data.block.name, panchayats: data.panchayats };
    state.panchayat = null;
    fillSelect(el("sel-block"), state.district.blocks, "Select block", "code", "name", code);
    fillSelect(el("sel-pan"), data.panchayats, "Select Panchayat", "code", "name", "");
    crumb();
    const g = state.gauges.filter((x) => x.district_code === state.district.code && x.block_code === code);
    if (g.length) fitPoints(g);
    await refreshPanels();
  }

  async function selectPanchayat(code) {
    if (!state.block) return;
    const p = state.block.panchayats.find((x) => x.code === code || x.name === code);
    if (!p) return;
    state.panchayat = p;
    fillSelect(el("sel-pan"), state.block.panchayats, "Select Panchayat", "code", "name", p.code);
    crumb();
    if (p.lat && p.lon) {
      focusPoint(p.lat, p.lon);
      drawCell(p.lat, p.lon);
    }
    await refreshPanels();
  }

  function fitKarnataka() {
    if (state.map) state.map.setView([14.6, 76.1], 7);
  }

  function fitPoints(pts) {
    if (!state.map || !pts.length) return;
    const b = window.L.latLngBounds(pts.map((p) => [p.lat, p.lon]));
    state.map.fitBounds(b.pad(0.2));
  }

  function focusPoint(lat, lon) {
    if (state.map) state.map.setView([lat, lon], 10);
  }

  function drawCell(lat, lon) {
    if (!state.map || !window.L) return;
    if (state.cellLayer) {
      state.map.removeLayer(state.cellLayer);
      state.cellLayer = null;
    }
    if (!el("ly-grid").checked) return;
    const south = Math.round(lat / 0.25) * 0.25 - 0.125;
    const west = Math.round(lon / 0.25) * 0.25 - 0.125;
    state.cellLayer = window.L.rectangle(
      [[south, west], [south + 0.25, west + 0.25]],
      { color: "#c9a227", weight: 1.4, fillOpacity: 0.08 }
    ).bindTooltip("ECMWF 0.25° cell (nearest; not a Panchayat polygon)");
    state.cellLayer.addTo(state.map);
  }

  function renderGauges() {
    if (!state.map || !window.L) return;
    if (state.markers) {
      state.map.removeLayer(state.markers);
      state.markers = null;
    }
    if (!el("ly-gauges").checked) return;
    const layer = window.L.layerGroup();
    state.gauges.forEach((g) => {
      const m = window.L.circleMarker([g.lat, g.lon], {
        radius: 3, color: "#3f8f7a", weight: 1, fillOpacity: 0.75
      });
      m.bindTooltip(g.name + " · " + g.district_name);
      m.on("click", async () => {
        await selectDistrict(g.district_code);
        await selectBlock(g.block_code);
        await selectPanchayat(g.gp_code);
      });
      layer.addLayer(m);
    });
    layer.addTo(state.map);
    state.markers = layer;
  }

  function initMap() {
    const host = el("map");
    if (window.L) {
      state.map = window.L.map(host, { zoomControl: true, minZoom: 5, maxZoom: 12 }).setView([14.6, 76.1], 7);
      // CARTO basemaps now require an API key: their CDN still answers 200 but returns a
      // tile stamped "API KEY REQUIRED", which is what was appearing across the map.
      // Esri's Dark Gray Canvas is keyless, free for this use, and keeps the dark theme.
      // Note the tile order is {z}/{y}/{x} here, NOT the usual {z}/{x}/{y}.
      const esri = "https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/";
      window.L.tileLayer(esri + "World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}", {
        attribution: "&copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors",
        maxZoom: 12,
      }).addTo(state.map);
      // The dark base carries no place names; the matching reference layer supplies them,
      // so the map reads the same as it did before.
      window.L.tileLayer(esri + "World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}", {
        maxZoom: 12,
      }).addTo(state.map);
      renderGauges();
      return;
    }
    drawFallback();
  }

  function drawFallback() {
    const box = el("map-fallback");
    box.classList.add("show");
    const w = box.clientWidth || 800;
    const h = box.clientHeight || 600;
    const lat0 = 11.4, lat1 = 18.6, lon0 = 74.0, lon1 = 78.6;
    const sx = (lon) => ((lon - lon0) / (lon1 - lon0)) * w;
    const sy = (lat) => h - ((lat - lat0) / (lat1 - lat0)) * h;
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    state.gauges.forEach((g) => {
      const c = document.createElementNS(ns, "circle");
      c.setAttribute("cx", String(sx(g.lon)));
      c.setAttribute("cy", String(sy(g.lat)));
      c.setAttribute("r", "2.2");
      c.setAttribute("fill", "#3f8f7a");
      svg.appendChild(c);
    });
    box.replaceChildren(svg);
  }

  function setMode(mode) {
    state.mode = mode;
    el("btn-real").classList.toggle("on", mode === "real");
    el("btn-demo").classList.toggle("on", mode === "demo");
    el("demo-banner").classList.toggle("show", mode === "demo");
    text(el("mode-pill"), mode === "demo" ? "DEMO SCENARIO" : "RESEARCH PROTOTYPE");
    refreshPanels();
    if (mode === "demo" && state.demo) {
      runDemoNav();
    }
  }

  async function runDemoNav() {
    const loc = state.demo && state.demo.location;
    if (!loc) return;
    await selectDistrict(loc.district_code);
    await selectBlock(loc.block_code);
    await selectPanchayat(loc.panchayat_code);
  }

  function setView(name) {
    state.view = name;
    document.querySelectorAll("#nav button").forEach((b) => {
      b.classList.toggle("on", b.getAttribute("data-view") === name);
    });
    const dash = el("dash");
    const data = el("page-data");
    const arch = el("page-architecture");
    const showDash = name === "dashboard" || name === "map" || name === "forecast" || name === "advisory";
    dash.classList.toggle("off", !showDash);
    data.classList.toggle("on", name === "data");
    arch.classList.toggle("on", name === "architecture");
    if (name === "map" && state.map) setTimeout(() => state.map.invalidateSize(), 80);
    if (name === "forecast") el("card-forecast").scrollIntoView({ block: "nearest" });
    if (name === "advisory") el("card-adv").scrollIntoView({ block: "nearest" });
  }

  async function refreshPanels() {
    if (state.mode === "demo") {
      renderDemo();
      return;
    }
    await renderRealForecast();
    renderRealUncertainty();
    renderRealAdvisory();
  }

  function metaRows(cell) {
    const wrap = document.createDocumentFragment();
    wrap.appendChild(row("Source", cell.source || "ECMWF IFS 0.25°"));
    wrap.appendChild(row("Forecast run", cell.forecast_run || "—"));
    wrap.appendChild(row("Valid time", cell.valid_time || "—"));
    wrap.appendChild(row("Lead", String(cell.lead_days != null ? cell.lead_days : "—")));
    wrap.appendChild(row("Resolution", cell.resolution_deg ? cell.resolution_deg + "°" : "0.25°"));
    wrap.appendChild(row("Grid point", (cell.grid_lat || "—") + ", " + (cell.grid_lon || "—")));
    return wrap;
  }

  async function renderRealForecast() {
    const box = el("forecast-body");
    box.replaceChildren();
    if (!state.panchayat) {
      box.appendChild(pendingBox("Select a Panchayat to sample the verified 0.25° forecast cell. Panchayat prediction remains pending."));
      return;
    }
    const date = el("sel-date").value;
    const lead = el("sel-lead").value || "1";
    const url = "/api/forecast?lat=" + state.panchayat.lat + "&lon=" + state.panchayat.lon +
      "&date=" + encodeURIComponent(date) + "&lead=" + encodeURIComponent(lead) +
      "&district_code=" + encodeURIComponent(state.district.code) +
      "&block_code=" + encodeURIComponent(state.block.code) +
      "&panchayat_code=" + encodeURIComponent(state.panchayat.code);
    try {
      const data = await api(url);
      const cell = data.cell_forecast || {};
      if (cell.status === "ok") {
        box.appendChild(row("Cell rainfall", cell.cell_precip_mm + " mm", "mono"));
        box.appendChild(metaRows(cell));
        box.appendChild(pendingBox(cell.label));
      } else {
        box.appendChild(pendingBox(cell.reason || cell.status || "Forecast sample unavailable for this date/lead."));
      }
      box.appendChild(pendingBox(data.panchayat_prediction.message));
    } catch (err) {
      box.appendChild(pendingBox("Forecast request failed. The UI remains available; no value was invented."));
    }
  }

  function renderRealUncertainty() {
    const box = el("unc-body");
    box.replaceChildren();
    box.appendChild(row("Expected rainfall", "Awaiting validated forecast"));
    box.appendChild(row("Predictive uncertainty", "Awaiting validated forecast"));
    ["Rain > 10 mm", "Rain > 25 mm", "Rain > 50 mm"].forEach((lab) => {
      box.appendChild(row(lab, "—"));
    });
    box.appendChild(pendingBox("Probability calculation pending validated distributional model."));
  }

  function renderRealAdvisory() {
    const box = el("adv-body");
    box.replaceChildren();
    ["IRRIGATION", "SPRAYING", "SOWING", "FERTILIZER", "HARVEST", "HEAVY RAIN RISK"].forEach((id) => {
      const art = document.createElement("article");
      const h = document.createElement("h4");
      const p = document.createElement("p");
      text(h, id);
      text(p, "Advisory unavailable until validated forecast is available.");
      art.append(h, p);
      box.appendChild(art);
    });
  }

  function renderDemo() {
    const sc = state.demo;
    if (!sc) return;
    const fb = el("forecast-body");
    fb.replaceChildren();
    fb.appendChild(pendingBox(sc.banner));
    fb.appendChild(row("Illustrated expected rainfall", sc.forecast.expected_rainfall_mm + " mm"));
    fb.appendChild(row("Horizon", sc.forecast.horizon));
    fb.appendChild(row("Class", "demonstration — not a live forecast"));
    const ub = el("unc-body");
    ub.replaceChildren();
    ub.appendChild(pendingBox(sc.uncertainty.label));
    ub.appendChild(row("Illustrated σ", sc.uncertainty.sigma_mm + " mm"));
    ub.appendChild(row("Illustrated 50% interval", sc.uncertainty.interval_50_mm[0] + " – " + sc.uncertainty.interval_50_mm[1] + " mm"));
    sc.thresholds.values.forEach((t) => {
      ub.appendChild(row(t.label + " (illustration)", Math.round(t.probability * 100) + "%"));
    });
    const ab = el("adv-body");
    ab.replaceChildren();
    const ban = document.createElement("div");
    ban.className = "pending";
    text(ban, sc.advisory.banner);
    ab.appendChild(ban);
    sc.advisory.categories.forEach((c) => {
      const art = document.createElement("article");
      const h = document.createElement("h4");
      const p = document.createElement("p");
      text(h, c.id);
      text(p, c.text);
      art.append(h, p);
      ab.appendChild(art);
    });
  }

  function renderValidation(v) {
    const box = el("val-body");
    box.replaceChildren();
    const items = [
      ["Forecast semantics", v.forecast_semantics.status, "pass"],
      ["0.25° information-value", v.information_value_0p25.status + "  R_oos " + Number(v.information_value_0p25.value_pct).toFixed(2) + "%", "fail"],
      ["Panchayat model", v.panchayat_model.status, "wait"],
      ["Distributional pathway", v.distributional_pathway.status, "wait"],
      ["Panchayat boundaries", v.panchayat_boundaries.status, "wait"],
    ];
    items.forEach(([k, val, cls]) => box.appendChild(row(k, val, "status " + cls)));
    if (v.ecmwf_lead1_skill) {
      box.appendChild(row("ECMWF lead-1 MAE", v.ecmwf_lead1_skill.mae_mm_day + " mm/day"));
      box.appendChild(row("ECMWF lead-1 RMSE", v.ecmwf_lead1_skill.rmse_mm_day + " mm/day"));
      box.appendChild(row("ECMWF lead-1 corr", String(v.ecmwf_lead1_skill.corr)));
    }
    box.appendChild(pendingBox("Do not claim validated Panchayat-level forecasts from GFS or ECMWF 0.25° static downscaling."));
  }

  function renderProvenance(p) {
    const host = el("prov-body");
    host.replaceChildren();
    function card(title, rows) {
      const c = document.createElement("div");
      c.className = "card";
      const h = document.createElement("h3");
      text(h, title);
      c.appendChild(h);
      rows.forEach((r) => c.appendChild(row(r[0], r[1])));
      return c;
    }
    host.append(
      card("Forecast source", [
        ["Model", p.forecast_source.name],
        ["Resolution", p.forecast_source.resolution],
        ["Type", "Operational forecast"],
        ["Semantics", p.forecast_source.semantics],
        ["Coverage", p.forecast_source.coverage + " · " + p.forecast_source.n_runs + " runs"],
        ["Information value", p.forecast_source.information_value],
        ["Not claimed", p.forecast_source.not_claimed],
      ]),
      card("Observations", [
        ["Network", p.observations.name],
        ["Stations in topology", p.observations.n_topology_stations],
        ["Districts", p.observations.n_districts],
        ["Suitability", p.observations.suitability],
      ]),
      card("Terrain", [
        ["Source", p.terrain.name],
        ["Resolution", p.terrain.resolution],
        ["Publisher", p.terrain.source],
      ]),
      card("Historical validation", [
        ["Product", p.historical_validation.name],
        ["Type", p.historical_validation.type],
        ["Not", p.historical_validation.not],
        ["Method", p.historical_validation.method],
      ])
    );
  }

  function renderArchitecture(a) {
    function col(host, items, research) {
      host.replaceChildren();
      items.forEach((name, i) => {
        const b = document.createElement("div");
        b.className = "box" + (research ? " research" : "");
        text(b, name);
        host.appendChild(b);
        if (i < items.length - 1) {
          const ar = document.createElement("div");
          ar.className = "arrow";
          text(ar, "↓");
          host.appendChild(ar);
        }
      });
    }
    col(el("arch-now"), a.deployed.concat(a.research_connected_ui.map((x) => x + " (UI ready, model pending)")), false);
    col(el("arch-next"), a.research_roadmap, true);
  }

  function wire() {
    el("sel-state").addEventListener("change", () => selectState(el("sel-state").value));
    el("sel-district").addEventListener("change", () => {
      if (el("sel-district").value) selectDistrict(el("sel-district").value);
    });
    el("sel-block").addEventListener("change", () => {
      if (el("sel-block").value) selectBlock(el("sel-block").value);
    });
    el("sel-pan").addEventListener("change", () => {
      if (el("sel-pan").value) selectPanchayat(el("sel-pan").value);
    });
    el("sel-date").addEventListener("change", () => { describeDate(); refreshPanels(); });
    el("sel-date").addEventListener("input", describeDate);
    el("sel-lead").addEventListener("change", refreshPanels);
    el("btn-real").addEventListener("click", () => setMode("real"));
    el("btn-demo").addEventListener("click", () => setMode("demo"));
    el("ly-gauges").addEventListener("change", renderGauges);
    el("ly-grid").addEventListener("change", () => {
      if (state.panchayat) drawCell(state.panchayat.lat, state.panchayat.lon);
    });
    document.querySelectorAll("#nav button").forEach((b) => {
      b.addEventListener("click", () => setView(b.getAttribute("data-view")));
    });
    const input = el("search");
    const list = el("search-results");
    let t = null;
    input.addEventListener("input", () => {
      clearTimeout(t);
      t = setTimeout(async () => {
        const q = input.value.trim();
        list.replaceChildren();
        if (q.length < 2) { list.classList.remove("show"); return; }
        try {
          const data = await api("/api/search?q=" + encodeURIComponent(q));
          data.results.forEach((r) => {
            const li = document.createElement("li");
            const n = document.createElement("span");
            const s = document.createElement("span");
            s.className = "sub";
            text(n, r.panchayat);
            text(s, r.block + ", " + r.district);
            li.append(n, s);
            li.addEventListener("click", async () => {
              list.classList.remove("show");
              input.value = r.panchayat;
              await selectDistrict(r.district_code);
              await selectBlock(r.block_code);
              await selectPanchayat(r.panchayat_code);
            });
            list.appendChild(li);
          });
          list.classList.toggle("show", data.results.length > 0);
        } catch (e) {
          list.classList.remove("show");
        }
      }, 180);
    });
    document.addEventListener("click", (ev) => {
      if (!el("search").contains(ev.target) && !list.contains(ev.target)) list.classList.remove("show");
    });
  }

  // ---- date entry -----------------------------------------------------------
  // A typed/picked date rather than a dropdown. The native control returns
  // YYYY-MM-DD, which is exactly what /api/forecast expects, so nothing is parsed.
  // Two disjoint ranges are servable -- the JJAS 2025 verified archive and the live
  // ECMWF run -- so min/max spans both and describeDate() tells the user which one
  // they are in, including when they land in the gap between them.
  function setupDateInput(prov) {
    const input = el("sel-date");
    if (!input) return;
    const arch = state.archiveDates || [];
    const live = state.liveDates || [];
    const all = (state.dates || []).slice().sort();
    if (all.length) {
      input.min = all[0];
      input.max = all[all.length - 1];
    }
    const today = new Date().toISOString().slice(0, 10);
    input.value = live.includes(today) ? today : (live[0] || arch[arch.length - 1] || "");
    describeDate();
  }

  function describeDate() {
    const input = el("sel-date");
    const box = el("date-range");
    if (!input || !box) return;
    const v = input.value;
    const arch = state.archiveDates || [];
    const live = state.liveDates || [];
    const fmt = (d) => {
      if (!d) return "-";
      const p = d.split("-");
      return p[2] + "/" + p[1] + "/" + p[0];
    };
    let where = "";
    if (live.includes(v)) {
      where = '<b>Live forecast</b> - latest ECMWF run';
    } else if (arch.includes(v)) {
      where = '<b>Verified archive</b> - JJAS 2025, checkable against gauges';
    } else if (v) {
      where = '<span class="warn">No forecast for this date.</span>';
    }
    const parts = [];
    if (live.length) {
      parts.push("Live: " + fmt(live[0]) + " to " + fmt(live[live.length - 1]));
    }
    if (arch.length) {
      parts.push("Archive: " + fmt(arch[0]) + " to " + fmt(arch[arch.length - 1]));
    }
    box.innerHTML = "";
    const line1 = document.createElement("div");
    line1.innerHTML = where;
    const line2 = document.createElement("div");
    line2.textContent = parts.join("  |  ");
    box.appendChild(line1);
    box.appendChild(line2);
  }

  async function boot() {
    wire();
    const loc = await api("/api/locations");
    state.districts = loc.districts;
    fillSelect(el("sel-state"), [
      { code: "IN", name: "India" },
      { code: "KA", name: "Karnataka" },
    ], "Select state", "code", "name", "KA");
    fillSelect(el("sel-district"), state.districts, "Select district", "code", "name", "");
    const gauges = await api("/api/gauges");
    state.gauges = gauges.gauges;
    const prov = await api("/api/provenance");
    const dates = prov.forecast_source.run_date_list || [];
    state.dates = dates;
    state.archiveDates = prov.forecast_source.archive_run_dates || [];
    state.liveDates = prov.forecast_source.live_valid_dates || [];
    setupDateInput(prov);
    const val = await api("/api/status");
    renderValidation(val.validation);
    renderProvenance(prov);
    const arch = await api("/api/architecture");
    renderArchitecture(arch);
    state.demo = await api("/api/demo/scenario");
    initMap();
    crumb();
    await refreshPanels();
  }

  boot().catch((err) => {
    const h = el("hero");
    const p = document.createElement("p");
    text(p, "Startup failed: " + err.message + ". Start the API with: py backend/product_server.py");
    h.appendChild(p);
  });
})();
