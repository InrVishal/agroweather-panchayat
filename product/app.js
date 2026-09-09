/* AgroWeather Panchayat — workstation UI.
 *
 * Real Data mode never invents rainfall, boundaries or observations. Anything the
 * backend reports as pending is shown as pending, not filled in.
 *
 * The map is reached only through window.MapAdapter, so this file is identical whether
 * Google Maps or Leaflet is underneath. Google supplies the base map (roads, labels,
 * imagery); administrative geometry, gauges and forecast cells are ours.
 */
(function () {
  "use strict";

  var state = {
    mode: "real",
    view: "workstation",
    map: null,
    stateCode: "IN",
    stateName: "India",
    states: [],
    statesGeo: null,
    districtGeo: {},          // state code -> GeoJSON, fetched once, then cached
    blockGeo: {},             // state code -> GeoJSON, fetched once, then cached
    districts: [],
    district: null,
    block: null,
    panchayat: null,
    gauges: [],
    gaugesLoaded: false,
    gridCells: [],
    layerInfo: [],
    layerOn: { states: true, districts: true, blocks: true, gauges: true,
               grid: true, selection: true },
    dates: [], archiveDates: [], liveDates: [],
    demo: null,
    provider: "leaflet",
    gridBusy: false,
    // Selections fire async fetches. Without a token, a slower district lookup can
    // land after a faster block lookup and yank the map back to the wrong extent.
    navSeq: 0
  };

  var INDIA = { south: 6.5, west: 67.5, north: 36.0, east: 97.5 };

  // IMD daily-rainfall classes. Real categories from the operational scale, not a
  // decorative ramp: the breakpoints are the ones IMD uses to describe a rain day.
  // IMD's operational daily-rainfall classes. The breakpoints are IMD's, not chosen
  // here; only the ramp is ours -- a restrained light-blue to deep-blue progression
  // ending in a muted blue-violet, so it reads as a weather scale rather than a
  // rainbow and sits calmly on Google's cartography.
  var RAIN = [
    { max: 0.1,   c: "#F0EDE3", t: "No rain" },
    { max: 2.5,   c: "#DCEAF0", t: "Very light 0.1-2.4" },
    { max: 15.6,  c: "#A9CFDE", t: "Light 2.5-15.5" },
    { max: 64.5,  c: "#5FA0C4", t: "Moderate 15.6-64.4" },
    { max: 115.6, c: "#2878A8", t: "Heavy 64.5-115.5" },
    { max: 204.5, c: "#1B5480", t: "Very heavy 115.6-204.4" },
    { max: 1e9,   c: "#2E3A6B", t: "Extremely heavy >=204.5" }
  ];
  function rainColor(mm) {
    for (var i = 0; i < RAIN.length; i++) if (mm < RAIN[i].max) return RAIN[i].c;
    return RAIN[RAIN.length - 1].c;
  }

  var el = function (id) { return document.getElementById(id); };
  function text(node, v) { node.textContent = v == null ? "" : String(v); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  // Match the server-side name folding: geoBoundaries writes transliterated names with
  // macrons ("Karnataka" carries one), so a raw string compare misses.
  function fold(s) {
    return String(s || "").normalize("NFKD")
      .replace(/[̀-ͯ]/g, "").toLowerCase().trim();
  }

  async function api(path) {
    var r = await fetch(path, { headers: { Accept: "application/json" } });
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }

  function pendingBox(msg, warn) {
    var d = document.createElement("div");
    d.className = "pending" + (warn ? " warn" : "");
    text(d, msg);
    return d;
  }
  function row(k, v, cls) {
    var d = document.createElement("div"), a = document.createElement("span"),
        b = document.createElement("span");
    d.className = "row";
    if (cls) b.className = cls;
    text(a, k); text(b, v);
    d.append(a, b);
    return d;
  }

  // ------------------------------------------------------------------ selectors
  function fillSelect(sel, items, placeholder, selected) {
    sel.replaceChildren();
    var o0 = document.createElement("option");
    o0.value = ""; text(o0, placeholder);
    sel.appendChild(o0);
    items.forEach(function (it) {
      var o = document.createElement("option");
      o.value = it.code; text(o, it.name);
      if (String(it.code) === String(selected)) o.selected = true;
      sel.appendChild(o);
    });
    sel.disabled = items.length === 0;
  }

  function crumb() {
    var ol = el("crumb");
    ol.replaceChildren();
    var parts = [{ label: "India", fn: function () { selectState("IN"); } }];
    if (state.stateCode !== "IN") {
      parts.push({ label: state.stateName, fn: function () { selectState(state.stateCode); } });
    }
    if (state.district) {
      parts.push({ label: state.district.name,
                   fn: function () { selectDistrict(state.district.code); } });
    }
    if (state.block) {
      parts.push({ label: state.block.name, fn: function () { selectBlock(state.block.code); } });
    }
    if (state.panchayat) parts.push({ label: state.panchayat.name, fn: null });
    parts.forEach(function (p) {
      var li = document.createElement("li");
      if (p.fn) {
        var b = document.createElement("button");
        b.type = "button"; text(b, p.label);
        b.addEventListener("click", p.fn);
        li.appendChild(b);
      } else text(li, p.label);
      ol.appendChild(li);
    });
    text(el("st-scope"), parts.map(function (p) { return p.label; }).join(" > "));
    renderGeoRail();
    loadCoverage();
  }

  async function selectState(code) {
    var tok = ++state.navSeq;
    state.stateCode = code;
    state.district = state.block = state.panchayat = null;
    var s = state.states.find(function (x) { return x.code === code; });
    state.stateName = code === "IN" ? "India" : (s ? s.name : code);
    // Redraw the state outlines: their highlight AND their click-interception policy
    // both depend on which state is now selected.
    drawStates();

    if (code === "IN") {
      state.districts = [];
      fillSelect(el("sel-district"), [], "Select a state first");
      fillSelect(el("sel-block"), [], "—");
      fillSelect(el("sel-pan"), [], "—");
      setLevelFlags(null);
      drawSelection(null);
      renderGauges();
      locStatus(null);
    } else {
      var data = await api("/api/districts?state=" + encodeURIComponent(code));
      state.districts = data.status === "ok" ? data.districts : [];
      fillSelect(el("sel-district"), state.districts, "Select district");
      fillSelect(el("sel-block"), [], "—");
      fillSelect(el("sel-pan"), [], "—");
      setLevelFlags(data);
      locStatus(data);
      await loadDistrictGeo(code);
      loadBlockGeo(code);          // fire and forget; drawn once a district is picked
      if (code === "KA") await ensureGauges();
      drawSelection(null);
      renderGauges();
    }
    el("sel-state").value = code;
    crumb();
    applyView();
    await refreshPanels();
    refreshGrid();
  }

  async function selectDistrict(code) {
    var tok = ++state.navSeq;
    var d = state.districts.find(function (x) { return x.code === code; });
    if (!d) return;
    var data = await api("/api/blocks?state=" + encodeURIComponent(state.stateCode) +
                         "&district_code=" + encodeURIComponent(code));
    var blocks = (data.status === "ok" && data.blocks) ? data.blocks : [];
    state.district = { code: code, name: d.name, gis_name: d.gis_name,
                       bbox: d.bbox, blocks: blocks,
                       block_topology: d.block_topology };
    state.block = state.panchayat = null;
    fillSelect(el("sel-district"), state.districts, "Select district", code);
    fillSelect(el("sel-block"), blocks,
      blocks.length ? "Select block" : "GIS verification pending");
    fillSelect(el("sel-pan"), [], "—");
    setLevelFlags({ block_topology: state.district.block_topology });
    // Zoom: GIS bbox when the district carries one, otherwise the extent of its gauges.
    // Karnataka districts come from the gauge catalogue and have no bbox, so this is the
    // path the existing regression takes -- unchanged behaviour.
    drawDistricts();
    drawBlocks();
    renderGauges();          // level changed: redraw at district emphasis
    crumb();
    applyView();
    locStatus(data);
    await refreshPanels();
    refreshGrid();
  }

  async function selectBlock(code) {
    var tok = ++state.navSeq;
    if (!state.district) return;
    var data = await api("/api/panchayats?state=" + encodeURIComponent(state.stateCode) +
      "&district_code=" + encodeURIComponent(state.district.code) +
      "&block_code=" + encodeURIComponent(code));
    var b = state.district.blocks.find(function (x) { return x.code === code; });
    var pans = data.panchayats || [];
    state.block = { code: code,
                    name: (b && b.name) || (data.block && data.block.name) || code,
                    panchayats: pans };
    state.panchayat = null;
    fillSelect(el("sel-block"), state.district.blocks, "Select block", code);
    fillSelect(el("sel-pan"), pans,
      pans.length ? "Select Panchayat" : "Verification pending");
    drawBlocks();
    renderGauges();          // level changed: only this block's stations, prominent
    crumb();
    applyView();
    locStatus(data);
    await refreshPanels();
    refreshGrid();
  }

  async function selectPanchayat(code) {
    var tok = ++state.navSeq;
    if (!state.block) return;
    var p = state.block.panchayats.find(function (x) {
      return x.code === code || x.name === code;
    });
    if (!p) return;
    state.panchayat = p;
    fillSelect(el("sel-pan"), state.block.panchayats, "Select Panchayat", p.code);
    crumb();
    if (p.lat && p.lon) drawSelection(p);
    applyView();
    await refreshPanels();
    refreshGrid();
  }

  function setLevelFlags(data) {
    var bt = data && data.block_topology;
    text(el("lvl-block"), bt === "pending_verified_gis" ? "— pending" : "");
    text(el("lvl-pan"),
      (state.stateCode === "KA" || state.stateCode === "IN") ? "" : "— pending");
  }

  function locStatus(data) {
    var box = el("loc-status");
    box.replaceChildren();
    if (!data) {
      text(box, "Select a State/UT. Verified block and Panchayat topology exists for " +
                "Karnataka only.");
      return;
    }
    if (data.status === "pending_verified_gis" || data.status === "pending_verified_data") {
      box.appendChild(pendingBox(data.message || "GIS boundary verification pending."));
    } else if (data.note) {
      text(box, data.note);
    } else {
      text(box, "");
    }
  }

  /* One place decides the map extent, from whatever the CURRENT selection is.
   *
   * Previously each select* fitted the map itself. Those functions are async, so a
   * slower district lookup could land after a faster block lookup and leave the map at
   * the wrong level -- and guarding each call with a sequence token only turned that
   * into "no fit at all". Resolving the view from current state instead is idempotent:
   * however the async calls interleave, the last word is always the deepest level the
   * user has actually selected. */
  function applyView() {
    if (!state.map) return;
    if (state.panchayat && state.panchayat.lat && state.panchayat.lon) {
      state.map.setView(state.panchayat.lat, state.panchayat.lon, 12);
      return;
    }
    if (state.block) {
      var bgeo = state.blockGeo[state.stateCode];
      if (bgeo && state.district) {
        var bn = fold(state.block.name);
        var dn = fold(state.district.gis_name || state.district.name);
        var hit = bgeo.features.find(function (f) {
          return fold(f.properties.district) === dn && fold(f.properties.name) === bn;
        });
        if (hit) {
          var bb = geomBounds(hit.geometry);
          if (bb) { state.map.fitBounds(bb, 30); return; }
        }
      }
      var bp = state.gauges.filter(function (g) {
        return state.district && g.district_code === state.district.code &&
               g.block_code === state.block.code;
      });
      if (bp.length) { fitGauges(bp); return; }
    }
    if (state.district) {
      var bb = state.district.bbox;
      if (bb) {
        state.map.fitBounds({ west: bb[0], south: bb[1], east: bb[2], north: bb[3] }, 26);
        return;
      }
      var dp = state.gauges.filter(function (g) {
        return g.district_code === state.district.code;
      });
      if (dp.length) { fitGauges(dp); return; }
    }
    if (state.stateCode !== "IN") {
      var s = state.states.find(function (x) { return x.code === state.stateCode; });
      if (s && s.bbox) {
        state.map.fitBounds({ west: s.bbox[0], south: s.bbox[1],
                              east: s.bbox[2], north: s.bbox[3] }, 26);
        return;
      }
    }
    state.map.fitBounds(INDIA, 10);
  }

  // Bounds of a GeoJSON Polygon / MultiPolygon, for fitting to a real block outline
  // rather than to the scatter of its stations.
  function geomBounds(g) {
    if (!g) return null;
    var s = 90, w = 180, n = -90, e = -180, any = false;
    var polys = g.type === "Polygon" ? [g.coordinates]
              : g.type === "MultiPolygon" ? g.coordinates : [];
    polys.forEach(function (poly) {
      (poly[0] || []).forEach(function (c) {
        any = true;
        if (c[1] < s) s = c[1];
        if (c[1] > n) n = c[1];
        if (c[0] < w) w = c[0];
        if (c[0] > e) e = c[0];
      });
    });
    return any ? { south: s, west: w, north: n, east: e } : null;
  }

  function fitGauges(pts, token) {
    if (token != null && token !== state.navSeq) return;   // a newer selection won
    if (!state.map || !pts.length) return;
    var s = 90, w = 180, n = -90, e = -180;
    pts.forEach(function (p) {
      s = Math.min(s, p.lat); n = Math.max(n, p.lat);
      w = Math.min(w, p.lon); e = Math.max(e, p.lon);
    });
    if (n - s < 0.08) { s -= 0.04; n += 0.04; }
    if (e - w < 0.08) { w -= 0.04; e += 0.04; }
    state.map.fitBounds({ south: s, west: w, north: n, east: e }, 34);
  }

  // ------------------------------------------------------------------ map layers
  // The gauge catalogue is 235 KB and is only ever drawn for Karnataka, so it is not
  // part of the initial page load. Fetched once, on first entry to Karnataka.
  async function ensureGauges() {
    if (state.gaugesLoaded) return;
    try {
      var g = await api("/api/gauges");
      state.gauges = g.gauges || [];
      state.gaugesLoaded = true;
    } catch (e) { state.gauges = []; }
  }

  async function loadStateGeo() {
    if (state.statesGeo) return state.statesGeo;
    try {
      var r = await fetch("/api/geo/states");
      var j = await r.json();
      if (j && j.type === "FeatureCollection") state.statesGeo = j;
    } catch (e) { state.statesGeo = null; }
    drawStates();
    return state.statesGeo;
  }

  function drawStates() {
    if (!state.map || !state.statesGeo) return;
    // A polygon's fill intercepts clicks across its whole area, so a boundary layer is
    // made clickable only while it is the thing the user is picking. At the national view
    // clicking a state zooms into it; once a state is chosen the outlines stay visible
    // but become inert, so the forecast cells and gauges underneath are reachable.
    var pickStates = state.stateCode === "IN";
    state.map.setGeoJSON("states", state.statesGeo, function (p) {
      var sel = p && (p.code === state.stateCode);
      return { color: sel ? "#12372A" : "#7C8A82", weight: sel ? 1.8 : 0.8,
               fillColor: "#12372A", fillOpacity: 0, zIndex: 2,
               interactive: pickStates };
    }, {
      click: function (p) {
        if (p && p.code) selectState(p.code === "KARNATAKA" ? "KA" : p.code);
      },
      hover: function (p) { tip(p ? { name: p.name, level: "State / UT" } : null); }
    });
    state.map.setVisible("states", !!state.layerOn.states);
  }

  async function loadDistrictGeo(code) {
    if (!code || code === "IN") return;
    if (!state.districtGeo[code]) {
      try {
        var r = await fetch("/api/geo/districts?state=" + encodeURIComponent(code));
        var j = await r.json();
        state.districtGeo[code] = (j && j.type === "FeatureCollection") ? j : null;
      } catch (e) { state.districtGeo[code] = null; }
    }
    drawDistricts();
  }

  function drawDistricts() {
    if (!state.map) return;
    var geo = state.districtGeo[state.stateCode];
    if (!geo) { state.map.clearLayer("districts"); return; }
    var selName = state.district ? fold(state.district.name) : null;
    var pickDistricts = !state.district;   // see the note in drawStates()
    state.map.setGeoJSON("districts", geo, function (p) {
      var sel = selName && fold(p && p.name) === selName;
      return { color: sel ? "#197C83" : "#9AA79F", weight: sel ? 1.9 : 0.7,
               fillColor: "#197C83", fillOpacity: sel ? 0.05 : 0, zIndex: 3,
               interactive: pickDistricts };
    }, {
      click: function (p) {
        if (!p) return;
        var m = state.districts.find(function (x) { return fold(x.name) === fold(p.name); });
        if (m) selectDistrict(m.code);
      },
      hover: function (p) { tip(p ? { name: p.name, level: "District" } : null); }
    });
    state.map.setVisible("districts", !!state.layerOn.districts);
  }

  /* Stations are drawn for the LEVEL the user is at, so a block selection actually
   * shows that block's stations instead of losing them among 1,054 identical dots:
   *
   *   state    -> every Karnataka station, small
   *   district -> that district only, medium
   *   block    -> that block only, large + labelled
   *
   * Gauges exist for Karnataka only; every other state draws an empty layer rather
   * than anything borrowed or invented. */
  function gaugesForLevel() {
    if (state.stateCode !== "KA") return { pts: [], level: "none" };
    if (state.block) {
      return { pts: state.gauges.filter(function (g) {
        return g.district_code === state.district.code && g.block_code === state.block.code;
      }), level: "block" };
    }
    if (state.district) {
      return { pts: state.gauges.filter(function (g) {
        return g.district_code === state.district.code;
      }), level: "district" };
    }
    return { pts: state.gauges, level: "state" };
  }

  /* Blocks are the scale the problem statement starts from: the coarse forecast is
   * resolved at block level and the model's job is to get below it. They are loaded
   * per state on demand (11 MB nationally, so never all at once) and only drawn once
   * a district is chosen -- 822 polygons at state zoom is noise, not information. */
  async function loadBlockGeo(code) {
    if (!code || code === "IN") return;
    if (!state.blockGeo[code]) {
      try {
        var r = await fetch("/api/geo/blocks?state=" + encodeURIComponent(code));
        var j = await r.json();
        state.blockGeo[code] = (j && j.type === "FeatureCollection") ? j : null;
      } catch (e) { state.blockGeo[code] = null; }
    }
    drawBlocks();
  }

  function drawBlocks() {
    if (!state.map) return;
    var geo = state.blockGeo[state.stateCode];
    if (!geo || !state.district) { state.map.clearLayer("blocks"); return; }
    // The boundary dataset may spell this district differently (Karnataka's 2014
    // renames); the server tells us which name to match on via gis_name.
    var dName = fold(state.district.gis_name || state.district.name);
    var feats = geo.features.filter(function (f) {
      return fold(f.properties && f.properties.district) === dName;
    });
    if (!feats.length) { state.map.clearLayer("blocks"); return; }
    var selName = state.block ? fold(state.block.name) : null;
    var pick = !state.block;          // same click-interception rule as the other levels
    state.map.setGeoJSON("blocks",
      { type: "FeatureCollection", features: feats },
      function (p) {
        var sel = selName && fold(p && p.name) === selName;
        return { color: sel ? "#8A6A45" : "#B3A98F", weight: sel ? 2.0 : 0.8,
                 fillColor: "#8A6A45", fillOpacity: sel ? 0.06 : 0, zIndex: 4,
                 interactive: pick };
      }, {
        click: function (p) {
          if (!p || !state.district) return;
          var m = (state.district.blocks || []).find(function (x) {
            return fold(x.name) === fold(p.name);
          });
          if (m) selectBlock(m.code);
        },
        hover: function (p) { tip(p ? { name: p.name, level: "Block" } : null); }
      });
    state.map.setVisible("blocks", !!state.layerOn.blocks);
  }

  function renderGauges() {
    if (!state.map) return;
    var sel = gaugesForLevel();
    var style = {
      state:    { radius: 3.0, radiusM: 600,  weight: 1,   fillOpacity: 0.75 },
      district: { radius: 5.0, radiusM: 900,  weight: 1.4, fillOpacity: 0.85 },
      block:    { radius: 7.0, radiusM: 1100, weight: 2,   fillOpacity: 0.95 },
      none:     { radius: 3.0, radiusM: 600,  weight: 1,   fillOpacity: 0.75 }
    }[sel.level];
    state.map.setMarkers("gauges", sel.pts, {
      radius: style.radius, radiusM: style.radiusM,
      color: "#12372A", weight: style.weight,      // deep forest rim
      fillColor: "#1F6F50", fillOpacity: style.fillOpacity, zIndex: 6,
      ring: true                                    // subtle outer halo
    }, { click: gaugePopup });
    state.map.setVisible("gauges", !!state.layerOn.gauges);
    var st = el("st-stations");
    if (st) {
      text(st, state.stateCode === "KA"
        ? "stations: " + sel.pts.length + " (" + sel.level + ")"
        : "stations: none held for this state");
    }
  }

  function gaugePopup(g, lat, lon) {
    function r(k, v) {
      return '<div class="r"><span>' + esc(k) + "</span><span>" +
             esc(v || "—") + "</span></div>";
    }
    var h = ['<div class="pop"><h4>' + esc(g.name) + "</h4>"];
    h.push(r("Station code", g.station_code));
    h.push(r("Latitude", Number(g.lat).toFixed(4)));
    h.push(r("Longitude", Number(g.lon).toFixed(4)));
    h.push(r("District", g.district_name));
    h.push(r("Block", g.block_name));
    // gp_name is a NAME attached to the gauge record, not an observation attributed to a
    // Panchayat polygon. Shown only when the record actually carries one.
    if (g.gp_name) h.push(r("Panchayat (name on record)", g.gp_name));
    h.push(r("Network", "NWDP / KSNDMC"));
    h.push(r("Data source", "Verified NWDP/KSNDMC station coordinates"));
    // No observation VALUES are held in this prototype, so the honest answer for any
    // date is that the reading is unavailable -- never a filled-in number.
    h.push(r("Observation " + (el("sel-date").value || ""), "Observation unavailable"));
    h.push('<div class="cap">Station location and topology are verified. No observation ' +
           'value is served by this prototype, and this gauge is not a Panchayat-area ' +
           'measurement.</div></div>');
    state.map.popup(lat, lon, h.join(""));
    if (g.district_code && g.block_code) {
      selectDistrict(g.district_code)
        .then(function () { return selectBlock(g.block_code); })
        .then(function () { return selectPanchayat(g.gp_code); })
        .catch(function () {});
    }
  }

  function drawSelection(p) {
    if (!state.map) return;
    if (!p) { state.map.clearLayer("selection"); return; }
    state.map.setMarkers("selection", [{ lat: p.lat, lon: p.lon, name: p.name }], {
      radius: 7, radiusM: 1100, color: "#12372A", weight: 2.2,
      fillColor: "#197C83", fillOpacity: 0.55, zIndex: 9, ring: true
    }, {
      click: function (pt, lat, lon) {
        state.map.popup(lat, lon,
          '<div class="pop"><h4>' + esc(p.name) + "</h4>" +
          '<div class="r"><span>Latitude</span><span>' + Number(p.lat).toFixed(4) +
          "</span></div>" +
          '<div class="r"><span>Longitude</span><span>' + Number(p.lon).toFixed(4) +
          "</span></div>" +
          '<div class="r"><span>Boundary</span><span>' +
          esc(p.boundary || "pending_verified_gis") + "</span></div>" +
          '<div class="cap">GIS boundary verification pending. This is a point derived ' +
          'from the gauge topology, not a Panchayat polygon.</div></div>');
      }
    });
    state.map.setVisible("selection", !!state.layerOn.selection);
  }

  // ---- forecast grid: real ECMWF cell values across the current viewport -------
  async function refreshGrid() {
    if (!state.map || !state.layerOn.grid || state.gridBusy) return;
    var b = state.map.getBounds();
    if (!b) return;
    var date = el("sel-date").value, lead = el("sel-lead").value || "1";
    if (!date) return;
    state.gridBusy = true;
    try {
      var d = await api("/api/grid?bbox=" + [b.south, b.west, b.north, b.east].join(",") +
        "&date=" + encodeURIComponent(date) + "&lead=" + encodeURIComponent(lead));
      if (d.status === "zoom_in") {
        state.gridCells = [];
        state.map.clearLayer("grid");
        text(el("st-grid"), "grid: zoom in to display cells");
        return;
      }
      state.gridCells = d.cells || [];
      var rects = state.gridCells.map(function (c) {
        return { south: c.bounds.south, west: c.bounds.west,
                 north: c.bounds.north, east: c.bounds.east,
                 lat: c.lat, lon: c.lon, precip_mm: c.precip_mm, meta: d };
      });
      state.map.setRects("grid", rects, function (r) {
        return { color: "#2878A8", weight: 0.5, opacity: 0.42,
                 fillColor: rainColor(r.precip_mm), fillOpacity: 0.34, zIndex: 1 };
      }, { click: cellPopup });
      state.map.setVisible("grid", true);
      text(el("st-grid"), "grid: " + state.gridCells.length + " ECMWF cells · " +
        (d.date || "") + " lead " + (d.lead_days || ""));
      if (d.source) {
        text(el("st-source"), d.source + " · run " + (d.forecast_run || "—"));
      }
    } catch (e) {
      state.map.clearLayer("grid");
      text(el("st-grid"), "grid: unavailable for this date");
    } finally {
      state.gridBusy = false;
    }
  }

  function cellPopup(c, lat, lon) {
    var m = c.meta || {};
    function r(k, v) {
      return '<div class="r"><span>' + esc(k) + "</span><span>" +
             esc(v == null ? "—" : v) + "</span></div>";
    }
    var h = ['<div class="pop"><h4>ECMWF forecast cell</h4>',
      '<div class="big">' + Number(c.precip_mm).toFixed(2) +
        ' <small style="font-size:11px;font-weight:400">mm</small></div>',
      r("Source", m.source || "ECMWF IFS"),
      r("Resolution", (m.resolution_deg || 0.25) + "°"),
      r("Forecast date", m.date),
      r("Lead", (m.lead_days == null ? "—" : m.lead_days + " day")),
      r("Run time", m.forecast_run),
      r("Valid", m.valid_time || m.valid_date),
      r("Grid point", Number(c.lat).toFixed(2) + ", " + Number(c.lon).toFixed(2)),
      r("Units", "mm"),
      r("Interpolation", m.interpolation || "none"),
      r("Data class", m.data_class || "verified_forecast_cell"),
      '<div class="cap">0.25° forecast cell &mdash; NOT A PANCHAYAT PREDICTION. ' +
      'This value is uniform across roughly 745 km² and about 23 Panchayats.</div></div>'];
    state.map.popup(lat, lon, h.join(""));
  }

  function tip(o) {
    var t = el("hover-tip");
    if (!o) { t.classList.remove("show"); return; }
    t.replaceChildren();
    var a = document.createElement("div"); a.className = "lv"; text(a, o.level);
    var b = document.createElement("div"); text(b, o.name);
    t.append(a, b);
    t.classList.add("show");
  }

  // ------------------------------------------------------------------ layer UI
  function renderLayerControl() {
    var ul = el("layer-list");
    ul.replaceChildren();
    var swatch = { states: "#12372A", districts: "#197C83", blocks: "#8A6A45",
                   gauges: "#1F6F50", grid: "#2878A8", selection: "#197C83" };
    state.layerInfo.forEach(function (L) {
      if (L.id === "base") return;
      var li = document.createElement("li");
      var cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = !!(L.available && state.layerOn[L.id]);
      cb.disabled = !L.available;
      cb.id = "ly-" + L.id;
      cb.addEventListener("change", function () {
        state.layerOn[L.id] = cb.checked;
        if (L.id === "grid" && cb.checked) refreshGrid();
        else if (L.id === "blocks" && cb.checked) drawBlocks();
        else if (state.map) state.map.setVisible(L.id, cb.checked);
      });
      var sw = document.createElement("span");
      sw.className = "sw";
      sw.style.background = L.available ? (swatch[L.id] || "#9aa3ab") : "transparent";
      if (!L.available) sw.style.borderStyle = "dashed";
      var nm = document.createElement("label");
      nm.className = "nm"; nm.htmlFor = cb.id; text(nm, L.label);
      li.append(cb, sw, nm);
      if (L.available && L.n != null) {
        var cnt = document.createElement("span");
        cnt.className = "cnt"; text(cnt, L.n);
        li.appendChild(cnt);
      }
      if (!L.available) {
        li.classList.add("unavailable");
        var pd = document.createElement("span");
        pd.className = "pend"; text(pd, "Verification pending");
        pd.title = L.note || "";
        li.appendChild(pd);
      }
      li.title = L.note || L.source || "";
      ul.appendChild(li);
    });
  }

  /* The four coverages, never collapsed into one "supported/unsupported" flag.
   * A state having a boundary and an ECMWF cell says nothing about whether we hold
   * observations there, and nothing at all about model validation. */
  function renderCoverage(cap) {
    var box = el("coverage"), tag = el("cov-tag");
    if (!box) return;
    box.replaceChildren();
    if (!cap) {
      text(box, "Select a State/UT to see its data coverage.");
      if (tag) { tag.className = "h2-tag"; text(tag, ""); }
      return;
    }
    function line(label, ok, value, note) {
      var d = document.createElement("div");
      d.className = "cov-row";
      var k = document.createElement("span");
      k.className = "cov-k"; text(k, label);
      var v = document.createElement("span");
      v.className = "cov-v " + (ok ? "yes" : "no");
      text(v, value);
      d.append(k, v);
      if (note) d.title = note;
      box.appendChild(d);
    }
    line("Geography", cap.geographic.available, "state + district", cap.geographic.note);
    line("Forecast", cap.forecast.available,
      "ECMWF 0.25°", cap.forecast.coverage);
    line("Observations", cap.observation.available,
      cap.observation.available ? cap.observation.n_stations + " stations" : "none held",
      cap.observation.note);
    line("Model validation", false,
      cap.model.available ? "research only" : "required", cap.model.note);
    var n = document.createElement("div");
    n.className = "notes";
    text(n, cap.model.note);
    box.appendChild(n);
    if (tag) {
      var ok = cap.observation.available;
      tag.className = "h2-tag " + (ok ? "pending" : "demo");
      text(tag, ok ? "OBS: YES" : "OBS: NONE");
    }
  }

  async function loadCoverage() {
    if (state.stateCode === "IN") { renderCoverage(null); return; }
    try {
      var d = await api("/api/capability?state=" + encodeURIComponent(state.stateCode));
      renderCoverage(d.capability || null);
    } catch (e) { renderCoverage(null); }
  }

  /* Google Maps status is shown, never hidden: if a key is configured and Google still
   * does not render, that is a configuration problem the operator must see. */
  function mapStatus(kind, msg) {
    var b = el("map-status");
    if (!b) return;
    if (!kind) { b.className = "map-status"; b.replaceChildren(); return; }
    b.className = "map-status show " + kind;
    b.replaceChildren();
    var s1 = document.createElement("strong");
    text(s1, kind === "err" ? "GOOGLE MAPS UNAVAILABLE" : "BASE MAP");
    var s2 = document.createElement("span");
    text(s2, " " + msg);
    b.append(s1, s2);
  }

  /* The left rail states the administrative hierarchy as a hierarchy: indentation and
   * a hairline spine, the active level marked with a thin forest tick rather than a
   * filled pill. It reads the same selection the breadcrumb does. */
  function renderGeoRail() {
    var ol = el("georail");
    if (!ol) return;
    ol.replaceChildren();
    var rows = [{ lv: 0, label: "India", kind: "Country", on: state.stateCode === "IN",
                  go: function () { selectState("IN"); } }];
    if (state.stateCode !== "IN") {
      rows.push({ lv: 1, label: state.stateName, kind: "State",
                  on: !state.district,
                  go: function () { selectState(state.stateCode); } });
    }
    if (state.district) {
      rows.push({ lv: 2, label: state.district.name, kind: "District",
                  on: !state.block,
                  pending: state.district.block_topology === "pending_verified_gis",
                  go: function () { selectDistrict(state.district.code); } });
    }
    if (state.block) {
      rows.push({ lv: 3, label: state.block.name, kind: "Block",
                  on: !state.panchayat,
                  go: function () { selectBlock(state.block.code); } });
    }
    if (state.panchayat) {
      rows.push({ lv: 3, label: state.panchayat.name, kind: "Panchayat", on: true, go: null });
    }
    rows.forEach(function (r) {
      var li = document.createElement("li");
      li.className = "lv" + r.lv + (r.on ? " on" : "");
      var b = document.createElement(r.go ? "button" : "span");
      b.className = "gr";
      if (r.go) { b.type = "button"; b.addEventListener("click", r.go); }
      var nm = document.createElement("span");
      text(nm, r.label);
      var lv = document.createElement("span");
      lv.className = "gr-lv" + (r.pending ? " gr-pending" : "");
      text(lv, r.pending ? "GIS pending" : r.kind);
      b.append(nm, lv);
      li.appendChild(b);
      ol.appendChild(li);
    });
  }

  /* Map legend: the two data types must be distinguishable at a glance, so a station
   * is a filled disc and an ECMWF cell is an outlined diamond -- different geometry,
   * not merely a different colour. */
  function renderMapLegend() {
    var box = el("legend");
    if (!box) return;
    box.replaceChildren();
    [["gl-station", "Observation station"],
     ["gl-cell", "ECMWF 0.25° cell"],
     ["gl-line state", "State boundary"],
     ["gl-line district", "District boundary"],
     ["gl-line block", "Block boundary"]
    ].forEach(function (it) {
      var row = document.createElement("div");
      row.className = "lg-item";
      var g = document.createElement("span");
      g.className = "gl";
      var sym = document.createElement("span");
      sym.className = it[0];
      g.appendChild(sym);
      var t = document.createElement("span");
      text(t, it[1]);
      row.append(g, t);
      box.appendChild(row);
    });
  }

  function renderLegend() {
    var box = el("rain-scale");
    if (!box) return;
    box.replaceChildren();
    // continuous ramp with the IMD breakpoints called out beneath it
    var bar = document.createElement("div");
    bar.className = "rs-bar";
    RAIN.forEach(function (c) {
      var seg = document.createElement("span");
      seg.style.background = c.c;
      seg.title = c.t;
      bar.appendChild(seg);
    });
    var ticks = document.createElement("div");
    ticks.className = "rs-ticks";
    ["0", "2.5", "15.6", "64.5", "115.6", "204.5+"].forEach(function (t) {
      var x = document.createElement("span"); text(x, t);
      ticks.appendChild(x);
    });
    box.append(bar, ticks);
    var rows = document.createElement("div");
    rows.className = "rs-rows";
    RAIN.forEach(function (c) {
      var r = document.createElement("div"); r.className = "lg-row";
      var sw = document.createElement("span"); sw.className = "lg-sw"; sw.style.background = c.c;
      var t = document.createElement("span"); t.className = "lg-val"; text(t, c.t);
      r.append(sw, t);
      rows.appendChild(r);
    });
    box.appendChild(rows);
  }

  function renderBaseTypes() {
    var host = el("basetype");
    host.replaceChildren();
    if (!state.map) return;
    state.map.baseTypes().forEach(function (bt, i) {
      var b = document.createElement("button");
      b.type = "button"; text(b, bt[1]);
      if (i === 0) b.classList.add("on");
      b.addEventListener("click", function () {
        host.querySelectorAll("button").forEach(function (x) { x.classList.remove("on"); });
        b.classList.add("on");
        state.map.setBaseType(bt[0]);
      });
      host.appendChild(b);
    });
  }

  // ===========================================================================
  //  DISTRIBUTION & UNCERTAINTY
  // ===========================================================================
  // Renders the API's `distribution` contract. The pending state is the honest state
  // of this product: no validated Panchayat-level distributional model is deployed,
  // so there is no expectation, no predictive spread and no threshold probability to
  // show. Nothing here is ever computed from the deterministic ECMWF cell value --
  // doing so (via a Gaussian assumption or any other closed form) would manufacture
  // exactly the quantity the project has not been able to validate.
  //
  // When a validated model does arrive the backend flips `status` to "validated" and
  // supplies the numbers; this function already renders them. No redesign needed.

  var AWAITING = "Awaiting validated forecast";
  var DASH = "—";

  /* Format a value that may legitimately be absent. Returns {txt, cls, unit} and NEVER
   * yields "undefined", "null" or "NaN": a non-finite input falls back to the em dash,
   * because a broken number must not be rendered as though it were data. */
  function distValue(v, kind) {
    if (v === null || v === undefined || v === "") {
      return kind === "threshold" ? { txt: DASH, cls: "none" }
                                  : { txt: AWAITING, cls: "awaiting" };
    }
    var n = Number(v);
    if (!isFinite(n)) return { txt: DASH, cls: "none" };
    if (kind === "threshold") {
      // A probability is a probability: clamp the DISPLAY to [0,1] and show percent.
      var pct = Math.max(0, Math.min(1, n)) * 100;
      return { txt: (pct > 0 && pct < 1 ? pct.toFixed(1) : String(Math.round(pct))) + "%",
               cls: "num" };
    }
    return { txt: n.toFixed(1), cls: "num", unit: "mm" };
  }

  function distRow(label, value, kind, title) {
    var d = document.createElement("div");
    d.className = "d-row" + (kind === "threshold" ? " thr" : "");
    var k = document.createElement("span");
    k.className = "d-k"; text(k, label);
    var v = document.createElement("span");
    var f = distValue(value, kind);
    v.className = "d-v " + f.cls;
    text(v, f.txt);
    if (f.unit) {
      var u = document.createElement("span");
      u.className = "u"; text(u, f.unit);
      v.appendChild(u);
    }
    if (title) d.title = title;
    d.append(k, v);
    return d;
  }

  function thresholdGroup(heading, p10, p25, p50) {
    var g = document.createElement("div");
    g.className = "d-group";
    var h = document.createElement("div");
    h.className = "d-group-h"; text(h, heading);
    g.appendChild(h);
    g.appendChild(distRow("Rain > 10 mm", p10, "threshold"));
    g.appendChild(distRow("Rain > 25 mm", p25, "threshold"));
    g.appendChild(distRow("Rain > 50 mm", p50, "threshold"));
    return g;
  }

  /* dist   : the API's distribution object (may be missing entirely)
   * mode   : "real" | "demo"
   * demoSc : the demo scenario, consulted only in demo mode                     */
  function renderDistribution(dist, mode, demoSc) {
    var box = el("unc-body");
    var tag = el("dist-tag");
    if (!box) return;
    box.replaceChildren();
    if (tag) { tag.className = "h2-tag"; text(tag, ""); }

    var wrap = document.createElement("div");
    wrap.className = "dist";

    // ---------------------------------------------------------------- demo mode
    if (mode === "demo" && demoSc && demoSc.uncertainty) {
      var u = demoSc.uncertainty;
      var th = (demoSc.thresholds && demoSc.thresholds.values) || [];
      if (tag) { tag.className = "h2-tag demo"; text(tag, "DEMONSTRATION"); }
      var sub = document.createElement("p");
      sub.className = "d-sub";
      text(sub, "Illustrative values from the demonstration scenario. Not a forecast.");
      wrap.appendChild(sub);
      wrap.appendChild(distRow("Expected rainfall (illustrated)",
        demoSc.forecast && demoSc.forecast.expected_rainfall_mm, "mm"));
      wrap.appendChild(distRow("Predictive uncertainty (illustrated)", u.sigma_mm, "mm"));
      if (u.interval_50_mm && u.interval_50_mm.length === 2) {
        var iv = document.createElement("div");
        iv.className = "d-row";
        var ik = document.createElement("span");
        ik.className = "d-k"; text(ik, "50% interval (illustrated)");
        var ivv = document.createElement("span");
        ivv.className = "d-v num";
        text(ivv, u.interval_50_mm[0] + " – " + u.interval_50_mm[1] + " mm");
        iv.append(ik, ivv);
        wrap.appendChild(iv);
      }
      function demoP(t) {
        var hit = th.find(function (x) {
          return String(x.label || "").indexOf(String(t)) >= 0;
        });
        return hit ? hit.probability : null;
      }
      wrap.appendChild(thresholdGroup("Threshold probability (illustrated)",
        demoP(10), demoP(25), demoP(50)));
      box.appendChild(wrap);
      // The page-level demo banner is the primary warning; this is its local echo, so a
      // number can never be read without its label. Not a competing alert.
      var db = document.createElement("div");
      db.className = "dist-box demo";
      var strong = document.createElement("strong");
      text(strong, "DEMONSTRATION — NOT AN OPERATIONAL FORECAST.");
      db.appendChild(strong);
      db.appendChild(document.createTextNode(
        " These values illustrate the panel a validated distributional model would " +
        "fill. They are not measurements, not predictions, and carry no skill."));
      box.appendChild(db);
      return;
    }

    // ------------------------------------------------------- real data: validated
    var d = dist || {};
    if (d.status === "validated") {
      if (tag) { tag.className = "h2-tag validated"; text(tag, "VALIDATED"); }
      wrap.appendChild(distRow("Expected rainfall", d.expected_rainfall_mm, "mm",
        "Mean of the predictive distribution"));
      wrap.appendChild(distRow("Predictive uncertainty", d.predictive_uncertainty_mm, "mm",
        "Standard deviation of the predictive distribution"));
      wrap.appendChild(thresholdGroup("Threshold probability",
        d.probability_rain_gt_10, d.probability_rain_gt_25, d.probability_rain_gt_50));
      box.appendChild(wrap);
      if (d.message) {
        var mb = document.createElement("div");
        mb.className = "dist-box";
        text(mb, d.message);
        box.appendChild(mb);
      }
      return;
    }

    // --------------------------------------------------------- real data: pending
    // Short chip: the heading is long and the side column is 320px. The full
    // phrase is spelled out in the status box directly below.
    if (tag) { tag.className = "h2-tag pending"; text(tag, "PENDING"); }
    wrap.appendChild(distRow("Expected rainfall", null, "mm",
      "Mean of the predictive distribution, once a validated model exists"));
    wrap.appendChild(distRow("Predictive uncertainty", null, "mm",
      "Standard deviation of the predictive distribution, once a validated model exists"));
    wrap.appendChild(thresholdGroup("Threshold probability", null, null, null));
    box.appendChild(wrap);

    var sb = document.createElement("div");
    sb.className = "dist-box wait";
    text(sb, d.message || "Probability calculation pending validated distributional model.");
    box.appendChild(sb);

    var why = document.createElement("div");
    why.className = "notes";
    text(why, d.pending_reason ||
      "Panchayat-level prediction: RESEARCH / NOT VALIDATED. The ECMWF 0.25° cell " +
      "value shown above is deterministic and cell-scale; it is not reinterpreted as a " +
      "Panchayat predictive distribution.");
    box.appendChild(why);
  }

  // ------------------------------------------------------------------- panels
  function setMode(mode) {
    state.mode = mode;
    el("btn-real").classList.toggle("on", mode === "real");
    el("btn-demo").classList.toggle("on", mode === "demo");
    el("demo-banner").classList.toggle("show", mode === "demo");
    text(el("mode-pill"), mode === "demo" ? "DEMO SCENARIO" : "RESEARCH PROTOTYPE");
    refreshPanels();
    if (mode === "demo" && state.demo) runDemoNav();
  }

  async function runDemoNav() {
    var loc = state.demo && state.demo.location;
    if (!loc) return;
    await selectState("KA");
    await selectDistrict(loc.district_code);
    await selectBlock(loc.block_code);
    await selectPanchayat(loc.panchayat_code);
  }

  function setView(name) {
    state.view = name;
    document.querySelectorAll("#nav button").forEach(function (b) {
      b.classList.toggle("on", b.getAttribute("data-view") === name);
    });
    el("workstation").classList.toggle("off", name !== "workstation");
    el("page-data").classList.toggle("on", name === "data");
    el("page-architecture").classList.toggle("on", name === "architecture");
    if (name === "workstation" && state.map) {
      setTimeout(function () { state.map.invalidateSize(); }, 60);
    }
  }

  async function refreshPanels() {
    if (state.mode === "demo") {
      renderDemo();
      renderDistribution(null, "demo", state.demo);
      return;
    }
    var dist = await renderRealForecast();
    renderDistribution(dist, "real", null);
    renderRealAdvisory();
  }

  /* Returns the distribution object from the forecast response (or null), so the panel
   * is driven by the same request rather than a second round trip. */
  async function renderRealForecast() {
    var box = el("forecast-body");
    box.replaceChildren();
    if (!state.panchayat) {
      box.appendChild(pendingBox(
        "Select a Panchayat to sample the verified 0.25° forecast cell, or click " +
        "any cell on the map. Panchayat-level prediction remains pending."));
      return null;
    }
    var date = el("sel-date").value, lead = el("sel-lead").value || "1";
    var url = "/api/forecast?lat=" + state.panchayat.lat + "&lon=" + state.panchayat.lon +
      "&date=" + encodeURIComponent(date) + "&lead=" + encodeURIComponent(lead) +
      "&district_code=" + encodeURIComponent(state.district.code) +
      "&block_code=" + encodeURIComponent(state.block.code) +
      "&panchayat_code=" + encodeURIComponent(state.panchayat.code);
    try {
      var data = await api(url);
      var cell = data.cell_forecast || {};
      if (cell.status === "ok") {
        var v = document.createElement("div");
        v.className = "value-lead";
        v.innerHTML = esc(cell.cell_precip_mm) + " <small>mm &middot; cell</small>";
        box.appendChild(v);
        box.appendChild(row("Source", cell.source || "ECMWF IFS 0.25°"));
        box.appendChild(row("Forecast run", cell.forecast_run || "—"));
        // Archive cells carry valid_time; live cells carry valid_date.
        box.appendChild(row("Valid", cell.valid_time || cell.valid_date || "—"));
        box.appendChild(row("Lead", String(cell.lead_days == null ? "—" : cell.lead_days)));
        box.appendChild(row("Resolution", (cell.resolution_deg || 0.25) + "°"));
        box.appendChild(row("Grid point",
          (cell.grid_lat == null ? "—" : cell.grid_lat) + ", " +
          (cell.grid_lon == null ? "—" : cell.grid_lon), "mono"));
        box.appendChild(row("Interpolation", cell.interpolation || "none"));
        box.appendChild(pendingBox(cell.label, true));
      } else {
        box.appendChild(pendingBox(
          cell.status === "not_in_archive"
            ? "Forecast not available for this date."
            : (cell.reason || cell.status || "Forecast sample unavailable."), true));
        if (cell.available_first) {
          box.appendChild(row("Archive covers",
            cell.available_first + " to " + cell.available_last));
        }
      }
      if (data.panchayat_prediction && data.panchayat_prediction.message) {
        box.appendChild(pendingBox(data.panchayat_prediction.message));
      }
      return data.distribution || null;
    } catch (err) {
      box.appendChild(pendingBox("Forecast request failed. No value was invented."));
      return null;
    }
  }

  function renderRealAdvisory() {
    var box = el("adv-body");
    box.replaceChildren();
    ["IRRIGATION", "SPRAYING", "SOWING", "FERTILIZER", "HARVEST", "HEAVY RAIN RISK"]
      .forEach(function (id) {
        var art = document.createElement("article");
        var h = document.createElement("h4"), p = document.createElement("p");
        text(h, id);
        text(p, "Advisory unavailable until a validated forecast is available.");
        art.append(h, p);
        box.appendChild(art);
      });
  }

  function renderDemo() {
    var sc = state.demo;
    if (!sc) return;
    var fb = el("forecast-body");
    fb.replaceChildren();
    fb.appendChild(pendingBox(sc.banner, true));
    var v = document.createElement("div");
    v.className = "value-lead";
    v.innerHTML = esc(sc.forecast.expected_rainfall_mm) +
                  " <small>mm &middot; illustrated</small>";
    fb.appendChild(v);
    fb.appendChild(row("Horizon", sc.forecast.horizon));
    fb.appendChild(row("Class", "demonstration — not a live forecast"));
    var ab = el("adv-body");
    ab.replaceChildren();
    ab.appendChild(pendingBox(sc.advisory.banner, true));
    sc.advisory.categories.forEach(function (c) {
      var art = document.createElement("article");
      var h = document.createElement("h4"), p = document.createElement("p");
      text(h, c.id); text(p, c.text);
      art.append(h, p);
      ab.appendChild(art);
    });
  }

  function renderValidation(v) {
    var box = el("val-body");
    box.replaceChildren();
    [["Forecast semantics", v.forecast_semantics.status, "pass"],
     ["0.25° information value",
      v.information_value_0p25.status + "  R_oos " +
      Number(v.information_value_0p25.value_pct).toFixed(2) + "%", "fail"],
     ["Panchayat model", v.panchayat_model.status, "wait"],
     ["Distributional pathway", v.distributional_pathway.status, "wait"],
     ["Panchayat boundaries", v.panchayat_boundaries.status, "wait"]
    ].forEach(function (r) { box.appendChild(row(r[0], r[1], "status " + r[2])); });
    if (v.ecmwf_lead1_skill) {
      box.appendChild(row("ECMWF lead-1 MAE", v.ecmwf_lead1_skill.mae_mm_day + " mm/day"));
      box.appendChild(row("ECMWF lead-1 RMSE", v.ecmwf_lead1_skill.rmse_mm_day + " mm/day"));
      box.appendChild(row("ECMWF lead-1 corr", String(v.ecmwf_lead1_skill.corr)));
    }
    box.appendChild(pendingBox("Do not claim validated Panchayat-level forecasts from GFS " +
      "or ECMWF 0.25° static downscaling."));
  }

  function renderProvenanceSide(p, boundarySource) {
    var box = el("prov-side");
    box.replaceChildren();
    box.appendChild(row("Forecast", p.forecast_source.name));
    box.appendChild(row("Resolution", p.forecast_source.resolution));
    box.appendChild(row("Semantics", p.forecast_source.semantics));
    box.appendChild(row("Observations", p.observations.name));
    box.appendChild(row("Stations", String(p.observations.n_topology_stations)));
    if (boundarySource) {
      // adm1/adm2 are structured records (licence, attribution, vintage, hash), not
      // strings. Render the fields that matter rather than stringifying the object.
      [["State boundaries", boundarySource.adm1],
       ["District boundaries", boundarySource.adm2]].forEach(function (pair) {
        var s = pair[1];
        if (!s) return;
        box.appendChild(row(pair[0], (s.attribution || "—") +
          (s.year_represented ? " (" + s.year_represented + ")" : "")));
        box.appendChild(row(pair[0] + " licence", s.license || "—"));
      });
      if (boundarySource.name) box.appendChild(row("Boundary release", boundarySource.name));
      if (boundarySource.official_note) {
        box.appendChild(pendingBox(boundarySource.official_note));
      }
    }
    box.appendChild(pendingBox("Base map (roads, labels, imagery) is a third-party service " +
      "used for geographic context only. It is not authoritative for administrative " +
      "boundaries, jurisdiction, observations or station locations."));
  }

  function renderProvenance(p) {
    var host = el("prov-body");
    host.replaceChildren();
    function card(title, rows) {
      var c = document.createElement("div"), h = document.createElement("h3");
      c.className = "card"; text(h, title); c.appendChild(h);
      rows.forEach(function (r) { c.appendChild(row(r[0], r[1])); });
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
        ["Not claimed", p.forecast_source.not_claimed]]),
      card("Observations", [
        ["Network", p.observations.name],
        ["Stations in topology", p.observations.n_topology_stations],
        ["Districts", p.observations.n_districts],
        ["Suitability", p.observations.suitability]]),
      card("Terrain", [
        ["Source", p.terrain.name],
        ["Resolution", p.terrain.resolution],
        ["Publisher", p.terrain.source]]),
      card("Historical validation", [
        ["Product", p.historical_validation.name],
        ["Type", p.historical_validation.type],
        ["Not", p.historical_validation.not],
        ["Method", p.historical_validation.method]])
    );
  }

  function renderArchitecture(a) {
    function col(host, items, research) {
      host.replaceChildren();
      items.forEach(function (name, i) {
        var b = document.createElement("div");
        b.className = "box" + (research ? " research" : "");
        text(b, name);
        host.appendChild(b);
        if (i < items.length - 1) {
          var ar = document.createElement("div");
          ar.className = "arrow"; text(ar, "↓");
          host.appendChild(ar);
        }
      });
    }
    col(el("arch-now"), a.deployed.concat(a.research_connected_ui.map(function (x) {
      return x + " (UI ready, model pending)";
    })), false);
    col(el("arch-next"), a.research_roadmap, true);
  }

  // -------------------------------------------------------------------- dates
  function setupDateInput() {
    var input = el("sel-date");
    if (!input) return;
    var arch = state.archiveDates || [], live = state.liveDates || [];
    var all = (state.dates || []).slice().sort();
    if (all.length) { input.min = all[0]; input.max = all[all.length - 1]; }
    var today = new Date().toISOString().slice(0, 10);
    input.value = live.indexOf(today) >= 0 ? today : (live[0] || arch[arch.length - 1] || "");
    describeDate();
  }

  function describeDate() {
    var input = el("sel-date"), box = el("date-range");
    if (!input || !box) return;
    var v = input.value, arch = state.archiveDates || [], live = state.liveDates || [];
    var fmt = function (d) {
      if (!d) return "-";
      var p = d.split("-"); return p[2] + "/" + p[1] + "/" + p[0];
    };
    box.replaceChildren();
    // The chip beside the field states what KIND of day this is, the way an analysis
    // console does: a forecast day and an archived day are different objects.
    var kind = el("date-kind");
    if (kind) {
      if (live.indexOf(v) >= 0) { kind.className = "date-kind live"; text(kind, "Forecast"); }
      else if (arch.indexOf(v) >= 0) { kind.className = "date-kind archive"; text(kind, "Archive"); }
      else if (v) { kind.className = "date-kind none"; text(kind, "No data"); }
      else { kind.className = "date-kind"; text(kind, ""); }
    }
    var l1 = document.createElement("div");
    if (live.indexOf(v) >= 0) {
      l1.innerHTML = "<strong>Live forecast</strong> &mdash; latest ECMWF run";
    } else if (arch.indexOf(v) >= 0) {
      l1.innerHTML = "<strong>Verified archive</strong> &mdash; JJAS 2025, checkable against gauges";
    } else if (v) {
      l1.innerHTML = '<span class="warn-txt">Forecast not available for this date.</span>';
    }
    var parts = [];
    if (live.length) parts.push("Live: " + fmt(live[0]) + " to " + fmt(live[live.length - 1]));
    if (arch.length) parts.push("Archive: " + fmt(arch[0]) + " to " + fmt(arch[arch.length - 1]));
    var l2 = document.createElement("div");
    text(l2, parts.join("   |   "));
    box.append(l1, l2);
  }

  // --------------------------------------------------------------------- wiring
  function wire() {
    el("sel-state").addEventListener("change", function () {
      selectState(el("sel-state").value || "IN");
    });
    el("sel-district").addEventListener("change", function () {
      if (el("sel-district").value) selectDistrict(el("sel-district").value);
    });
    el("sel-block").addEventListener("change", function () {
      if (el("sel-block").value) selectBlock(el("sel-block").value);
    });
    el("sel-pan").addEventListener("change", function () {
      if (el("sel-pan").value) selectPanchayat(el("sel-pan").value);
    });
    el("sel-date").addEventListener("change", function () {
      describeDate(); refreshPanels(); refreshGrid();
    });
    el("sel-date").addEventListener("input", describeDate);
    el("sel-lead").addEventListener("change", function () { refreshPanels(); refreshGrid(); });
    el("btn-real").addEventListener("click", function () { setMode("real"); });
    el("btn-demo").addEventListener("click", function () { setMode("demo"); });
    document.querySelectorAll("#nav button").forEach(function (b) {
      b.addEventListener("click", function () { setView(b.getAttribute("data-view")); });
    });
    document.addEventListener("mousemove", function (ev) {
      var t = el("hover-tip");
      if (!t.classList.contains("show")) return;
      var st = el("stage").getBoundingClientRect();
      t.style.left = Math.min(ev.clientX - st.left + 12, st.width - 200) + "px";
      t.style.top = (ev.clientY - st.top + 14) + "px";
    });
    wireSearch();
  }

  function wireSearch() {
    var input = el("search"), list = el("search-results"), t = null;
    input.addEventListener("input", function () {
      clearTimeout(t);
      t = setTimeout(async function () {
        var q = input.value.trim();
        list.replaceChildren();
        if (q.length < 2) { list.classList.remove("show"); return; }
        try {
          var data = await api("/api/search?q=" + encodeURIComponent(q));
          var items = [];
          (data.places || []).forEach(function (p) {
            items.push({
              name: p.name, lv: p.level,
              sub: p.level === "state"
                ? (p.gauges === "verified" ? "gauges verified" : "boundary only")
                : p.state_name,
              go: async function () {
                await selectState(p.state_code);
                if (p.level === "district" && p.district_code) {
                  var m = state.districts.find(function (x) {
                    return x.code === p.district_code;
                  });
                  if (m) await selectDistrict(p.district_code);
                  else if (p.bbox && state.map) {
                    state.map.fitBounds({ west: p.bbox[0], south: p.bbox[1],
                                          east: p.bbox[2], north: p.bbox[3] }, 26);
                  }
                }
              }
            });
          });
          (data.results || []).forEach(function (r) {
            items.push({
              name: r.panchayat, lv: "panchayat", sub: r.block + ", " + r.district,
              go: async function () {
                await selectState("KA");
                await selectDistrict(r.district_code);
                await selectBlock(r.block_code);
                await selectPanchayat(r.panchayat_code);
              }
            });
          });
          items.slice(0, 30).forEach(function (it) {
            var li = document.createElement("li");
            var left = document.createElement("span");
            var lv = document.createElement("span");
            lv.className = "lv"; text(lv, it.lv);
            var nm = document.createElement("span"); text(nm, " " + it.name);
            left.append(lv, nm);
            var s = document.createElement("span");
            s.className = "sub"; text(s, it.sub);
            li.append(left, s);
            li.addEventListener("click", function () {
              list.classList.remove("show");
              input.value = it.name;
              it.go().catch(function () {});
            });
            list.appendChild(li);
          });
          list.classList.toggle("show", items.length > 0);
        } catch (e) { list.classList.remove("show"); }
      }, 180);
    });
    document.addEventListener("click", function (ev) {
      if (!input.contains(ev.target) && !list.contains(ev.target)) {
        list.classList.remove("show");
      }
    });
  }

  // Handlers + provider caption. Called once at boot and again if the map backend is
  // swapped underneath us, so both paths configure the map identically.
  function attachMap(cfg) {
    var pl = el("base-provider");
    pl.replaceChildren();
    var l1 = document.createElement("div");
    text(l1, state.provider === "google"
      ? "Base map: Google Maps"
      : "Base map: OpenStreetMap roads (keyless fallback)" +
        (state.fallbackReason ? " — " + state.fallbackReason
          : (cfg && cfg.google_maps && cfg.google_maps.available === false
             ? " — no GOOGLE_MAPS_API_KEY set" : "")));
    var l2 = document.createElement("div");
    text(l2, "Base map only. Not authoritative for boundaries, jurisdiction, " +
             "observations or station locations.");
    pl.append(l1, l2);
    renderBaseTypes();
    state.map.onIdle(function (b) {
      if (b) text(el("st-coords"),
        b.south.toFixed(2) + "," + b.west.toFixed(2) + " to " +
        b.north.toFixed(2) + "," + b.east.toFixed(2) + "  z" + b.zoom);
      refreshGrid();
    });
    state.map.onClick(function () { tip(null); });
  }

  // ----------------------------------------------------------------------- boot
  async function boot() {
    wire();
    renderLegend();
    renderMapLegend();
    // Render the pending panel immediately, before any network call, so the honest
    // state is what shows during load rather than an empty box.
    renderDistribution(null, "real", null);
    renderRealAdvisory();

    var cfg = await api("/api/config").catch(function () {
      return { provider: "leaflet", google_maps: { available: false } };
    });
    state.map = await window.MapAdapter.create(el("map"), {
      lat: 22.5, lon: 80.0, zoom: 5,
      // The key is not in the config payload by design; the server injects the loader
      // tag. This flag only tells the adapter that Google is expected to be available.
      googleKey: !!(cfg.google_maps && cfg.google_maps.available),
      // A rejected key surfaces only after the map object exists, so the swap can arrive
      // late. Re-attach every handler and redraw every layer onto the replacement.
      onFallback: function (repl, why) {
        state.map = repl;
        state.provider = repl.provider;
        state.fallbackReason = why;
        attachMap(cfg);
        mapStatus("err", why + ". Showing the keyless base map meanwhile.");
        drawStates();
        drawDistricts();
        drawBlocks();
        renderGauges();
        if (state.panchayat) drawSelection(state.panchayat);
        refreshGrid();
      }
    });
    state.provider = state.map.provider;
    attachMap(cfg);
    // Say plainly which base map is live and why. A configured key that fails to render
    // is a fault to surface, not something to paper over with the fallback.
    if (state.provider === "google") {
      mapStatus(null);
    } else if (cfg.google_maps && cfg.google_maps.available) {
      mapStatus("err", "a key is configured but Google Maps did not load. " +
        "Check the key's HTTP-referrer restriction, that the Maps JavaScript API is " +
        "enabled, and that billing is active. Showing the keyless base map meanwhile.");
    } else {
      mapStatus("info", "Google Maps not configured — set GOOGLE_MAPS_API_KEY to " +
        "enable it. Showing the keyless OpenStreetMap road base meanwhile.");
    }

    var sts = await api("/api/states");
    state.states = sts.states || [];
    state.boundarySource = Object.assign({}, sts.boundary_source || {});
    fillSelect(el("sel-state"), state.states, "Select state", "IN");

    var prov = await api("/api/provenance");
    state.dates = prov.forecast_source.run_date_list || [];
    state.archiveDates = prov.forecast_source.archive_run_dates || [];
    state.liveDates = prov.forecast_source.live_valid_dates || [];
    setupDateInput();
    renderProvenance(prov);
    renderProvenanceSide(prov, state.boundarySource);

    var layers = await api("/api/layers");
    state.layerInfo = layers.layers || [];
    renderLayerControl();

    var val = await api("/api/status");
    renderValidation(val.validation);
    var arch = await api("/api/architecture");
    renderArchitecture(arch);
    state.demo = await api("/api/demo/scenario");

    await loadStateGeo();
    await selectState("IN");
    crumb();
  }

  boot().catch(function (err) {
    var b = el("forecast-body");
    if (b) b.appendChild(pendingBox("Startup failed: " + err.message +
      ". Start the API with: py backend/product_server.py", true));
  });
})();
