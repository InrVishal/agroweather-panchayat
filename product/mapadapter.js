/* Map abstraction: one interface, two backends.
 *
 *   APPLICATION  ->  MapAdapter  ->  Google Maps (preferred, needs a key)
 *                                \-> Leaflet     (fallback, keyless, always works)
 *
 * The application never talks to google.maps or L directly. It names layers by id and
 * hands over plain GeoJSON / plain {lat,lon} points, so the same calls draw the same
 * things whichever backend loaded. Google Maps supplies ONLY the base map -- roads,
 * highways, settlements, labels, imagery, terrain. Every administrative boundary, every
 * gauge and every forecast cell drawn on top comes from our own verified data.
 */
(function (global) {
  "use strict";

  var GOOGLE_TIMEOUT_MS = 8000;

  /* Load the Google Maps JS API. Resolves false (rather than rejecting) on any failure,
   * so a missing key, a blocked network or a billing problem all degrade to Leaflet
   * instead of leaving a blank page. */
  function loadGoogle(key) {
    return new Promise(function (resolve) {
      // Preferred path: the server injected the loader into <head>, so the key never
      // travelled through a JSON response. Wait on the promise that tag created.
      if (global.__gmapsPromise) {
        return global.__gmapsPromise.then(function (ok) {
          resolve(!!(ok && global.google && global.google.maps));
        });
      }
      if (global.google && global.google.maps) return resolve(true);
      if (!key) return resolve(false);
      if (global.google && global.google.maps) return resolve(true);
      var done = false;
      var finish = function (ok) { if (!done) { done = true; resolve(ok); } };
      var cb = "__gmapsReady" + Date.now();
      global[cb] = function () { finish(true); };
      var s = document.createElement("script");
      s.src = "https://maps.googleapis.com/maps/api/js?key=" +
        encodeURIComponent(key) + "&v=weekly&loading=async&callback=" + cb;
      s.async = true;
      s.onerror = function () { finish(false); };
      setTimeout(function () { finish(!!(global.google && global.google.maps)); },
        GOOGLE_TIMEOUT_MS);
      document.head.appendChild(s);
    });
  }

  // ---------------------------------------------------------------- Google backend
  function GoogleAdapter(host, opts) {
    var g = global.google.maps;
    this.provider = "google";
    this.host = host;
    this.map = new g.Map(host, {
      center: { lat: opts.lat, lng: opts.lon },
      zoom: opts.zoom,
      mapTypeId: "roadmap",
      // Restrained controls: a scientific workstation, not a consumer map.
      mapTypeControl: false,
      streetViewControl: false,
      fullscreenControl: false,
      rotateControl: false,
      zoomControl: true,
      zoomControlOptions: { position: g.ControlPosition.RIGHT_BOTTOM },
      scaleControl: true,
      clickableIcons: false,
      gestureHandling: "greedy"
    });
    this.layers = {};
    this.info = new g.InfoWindow();
    this._clickFns = [];
    var self = this;
    this.map.addListener("click", function (ev) {
      var ll = ev.latLng;
      self._clickFns.forEach(function (f) { f(ll.lat(), ll.lng()); });
    });
    this.map.addListener("idle", function () {
      if (self._idleFn) self._idleFn(self.getBounds());
    });
  }

  GoogleAdapter.prototype._ensure = function (id) {
    if (!this.layers[id]) this.layers[id] = { items: [], visible: true };
    return this.layers[id];
  };
  GoogleAdapter.prototype.clearLayer = function (id) {
    var l = this.layers[id];
    if (!l) return;
    l.items.forEach(function (it) { it.setMap(null); });
    l.items = [];
  };
  GoogleAdapter.prototype.setVisible = function (id, on) {
    var l = this._ensure(id);
    l.visible = on;
    var m = on ? this.map : null;
    l.items.forEach(function (it) { it.setMap(m); });
  };

  GoogleAdapter.prototype.setGeoJSON = function (id, geojson, style, handlers) {
    this.clearLayer(id);
    var l = this._ensure(id);
    var g = global.google.maps;
    var data = new g.Data({ map: l.visible ? this.map : null });
    data.addGeoJson(geojson);
    function props(f) { var o = {}; f.forEachProperty(function (v, k) { o[k] = v; }); return o; }
    data.setStyle(function (f) {
      var st = typeof style === "function" ? style(props(f)) : style;
      return {
        strokeColor: st.color, strokeWeight: st.weight,
        strokeOpacity: st.opacity == null ? 1 : st.opacity,
        fillColor: st.fillColor || st.color,
        fillOpacity: st.fillOpacity == null ? 0 : st.fillOpacity,
        // st.interactive === false makes a polygon inert so whatever is beneath it (the
        // forecast grid, a gauge) stays clickable.
        clickable: st.interactive !== false &&
                   !!(handlers && (handlers.click || handlers.hover)),
        zIndex: st.zIndex || 1
      };
    });
    if (handlers && handlers.click) {
      data.addListener("click", function (ev) {
        handlers.click(props(ev.feature), ev.latLng.lat(), ev.latLng.lng());
      });
    }
    if (handlers && handlers.hover) {
      data.addListener("mouseover", function (ev) {
        data.overrideStyle(ev.feature, { strokeWeight: 2.4 });
        handlers.hover(props(ev.feature));
      });
      data.addListener("mouseout", function () { data.revertStyle(); handlers.hover(null); });
    }
    l.items.push({ setMap: function (m) { data.setMap(m); } });
    return this;
  };

  GoogleAdapter.prototype.setMarkers = function (id, points, style, handlers) {
    this.clearLayer(id);
    var l = this._ensure(id), g = global.google.maps, self = this;
    // Marker + vector symbol, NOT Circle: a Circle's radius is in METRES, so it grows
    // with zoom and a station becomes a blob covering its own village. A symbol scale is
    // in pixels, so a station stays a station at every zoom -- which is what a point
    // observation actually is.
    points.forEach(function (p) {
      // A halo behind the station: reads as an instrument location rather than a pin,
      // and keeps the point legible over Google's road and terrain colours.
      if (style.ring) {
        var halo = new g.Marker({
          position: { lat: p.lat, lng: p.lon },
          icon: { path: g.SymbolPath.CIRCLE, scale: (style.radius || 4) + 2.5,
                  strokeWeight: 0, fillColor: style.fillColor || style.color,
                  fillOpacity: 0.22 },
          clickable: false, zIndex: (style.zIndex || 5) - 1,
          optimized: true, map: l.visible ? self.map : null
        });
        l.items.push(halo);
      }
      var m = new g.Marker({
        position: { lat: p.lat, lng: p.lon },
        icon: {
          path: g.SymbolPath.CIRCLE,
          scale: style.radius || 4,
          strokeColor: style.color, strokeWeight: style.weight || 1,
          fillColor: style.fillColor || style.color,
          fillOpacity: style.fillOpacity == null ? 0.7 : style.fillOpacity
        },
        clickable: true, zIndex: style.zIndex || 5,
        optimized: true,
        map: l.visible ? self.map : null
      });
      if (handlers && handlers.click) {
        m.addListener("click", function () { handlers.click(p, p.lat, p.lon); });
      }
      l.items.push(m);
    });
    return this;
  };

  GoogleAdapter.prototype.setRects = function (id, rects, style, handlers) {
    this.clearLayer(id);
    var l = this._ensure(id), g = global.google.maps, self = this;
    rects.forEach(function (r) {
      var st = typeof style === "function" ? style(r) : style;
      var rect = new g.Rectangle({
        bounds: { south: r.south, west: r.west, north: r.north, east: r.east },
        strokeColor: st.color, strokeWeight: st.weight,
        strokeOpacity: st.opacity == null ? 1 : st.opacity,
        fillColor: st.fillColor || st.color,
        fillOpacity: st.fillOpacity == null ? 0 : st.fillOpacity,
        clickable: !!(handlers && handlers.click), zIndex: st.zIndex || 3,
        map: l.visible ? self.map : null
      });
      if (handlers && handlers.click) {
        rect.addListener("click", function (ev) {
          handlers.click(r, ev.latLng.lat(), ev.latLng.lng());
        });
      }
      l.items.push(rect);
    });
    return this;
  };

  GoogleAdapter.prototype.popup = function (lat, lon, html) {
    this.info.setContent(html);
    this.info.setPosition({ lat: lat, lng: lon });
    this.info.open(this.map);
  };
  GoogleAdapter.prototype.closePopup = function () { this.info.close(); };
  GoogleAdapter.prototype.setView = function (lat, lon, zoom) {
    this.map.setCenter({ lat: lat, lng: lon });
    if (zoom != null) this.map.setZoom(zoom);
  };
  GoogleAdapter.prototype.fitBounds = function (b, padPx) {
    var g = global.google.maps;
    this.map.fitBounds(new g.LatLngBounds(
      { lat: b.south, lng: b.west }, { lat: b.north, lng: b.east }), padPx || 24);
  };
  GoogleAdapter.prototype.getBounds = function () {
    var b = this.map.getBounds();
    if (!b) return null;
    var sw = b.getSouthWest(), ne = b.getNorthEast();
    return { south: sw.lat(), west: sw.lng(), north: ne.lat(), east: ne.lng(),
             zoom: this.map.getZoom() };
  };
  GoogleAdapter.prototype.setBaseType = function (t) {
    this.map.setMapTypeId({ road: "roadmap", satellite: "hybrid", terrain: "terrain" }[t] || "roadmap");
  };
  GoogleAdapter.prototype.baseTypes = function () {
    return [["road", "Road"], ["satellite", "Satellite"], ["terrain", "Terrain"]];
  };
  GoogleAdapter.prototype.onClick = function (fn) { this._clickFns.push(fn); };
  GoogleAdapter.prototype.onIdle = function (fn) { this._idleFn = fn; };
  GoogleAdapter.prototype.invalidateSize = function () {
    global.google.maps.event.trigger(this.map, "resize");
  };

  // --------------------------------------------------------------- Leaflet backend
  function LeafletAdapter(host, opts) {
    var L = global.L;
    this.provider = "leaflet";
    this.host = host;
    this.map = L.map(host, { zoomControl: false, minZoom: 4, maxZoom: 19, preferCanvas: true })
      .setView([opts.lat, opts.lon], opts.zoom);
    L.control.zoom({ position: "bottomright" }).addTo(this.map);
    L.control.scale({ imperial: false, position: "bottomleft" }).addTo(this.map);
    // Keyless fallback. The DEFAULT is a road map, not a topographic one: OpenStreetMap
    // standard carries streets, road names, buildings at high zoom, settlements and POI
    // labels, which is the kind of context a road basemap is wanted for. Esri's
    // World_Topo_Map was the previous default and is a terrain product -- wrong choice
    // for an operational road view, so it is now only reachable as "Terrain".
    var esri = "https://server.arcgisonline.com/ArcGIS/rest/services/";
    this.bases = {
      road: L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
        maxZoom: 19, crossOrigin: true
      }),
      satellite: L.layerGroup([
        L.tileLayer(esri + "World_Imagery/MapServer/tile/{z}/{y}/{x}", {
          attribution: "Esri, Maxar, Earthstar Geographics", maxZoom: 19
        }),
        L.tileLayer(esri + "Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
          { maxZoom: 19 })
      ]),
      terrain: L.layerGroup([
        L.tileLayer(esri + "World_Terrain_Base/MapServer/tile/{z}/{y}/{x}", {
          attribution: "Esri, USGS, NOAA", maxZoom: 13
        }),
        L.tileLayer(esri + "Reference/World_Reference_Overlay/MapServer/tile/{z}/{y}/{x}",
          { maxZoom: 13 })
      ])
    };
    this.baseType = "road";
    this.bases.road.addTo(this.map);
    this.layers = {};
    this._clickFns = [];
    var self = this;
    this.map.on("click", function (ev) {
      self._clickFns.forEach(function (f) { f(ev.latlng.lat, ev.latlng.lng); });
    });
    this.map.on("moveend zoomend", function () {
      if (self._idleFn) self._idleFn(self.getBounds());
    });
  }

  /* Stacking order. Without this the grid wins every click: it is redrawn on each map
   * idle, so in a shared canvas renderer it ends up on top of the gauges and the
   * selected location and swallows their clicks. */
  LeafletAdapter.ZINDEX = { grid: 402, states: 406, districts: 408, gauges: 430, selection: 440 };

  LeafletAdapter.prototype._ensure = function (id) {
    if (!this.layers[id]) {
      var L = global.L;
      var pane = "ly-" + id;
      if (!this.map.getPane(pane)) {
        this.map.createPane(pane);
        this.map.getPane(pane).style.zIndex = String(LeafletAdapter.ZINDEX[id] || 405);
      }
      // Renderer choice is a hit-testing decision, not a style one. A canvas fills its
      // whole pane and captures every click in it, so a canvas above another layer makes
      // that layer unclickable. An SVG pane only captures on painted shapes, so clicks
      // pass through the gaps. The grid is the bottom layer and the one with many
      // rectangles, so it gets the canvas; everything above it must be SVG.
      this.layers[id] = {
        group: L.layerGroup().addTo(this.map),
        renderer: (id === "grid" ? L.canvas : L.svg)({ pane: pane, padding: 0.2 }),
        pane: pane,
        visible: true
      };
    }
    return this.layers[id];
  };

  LeafletAdapter.prototype.clearLayer = function (id) {
    var l = this.layers[id];
    if (l) l.group.clearLayers();
  };
  LeafletAdapter.prototype.setVisible = function (id, on) {
    var l = this._ensure(id);
    l.visible = on;
    if (on) { if (!this.map.hasLayer(l.group)) l.group.addTo(this.map); }
    else if (this.map.hasLayer(l.group)) this.map.removeLayer(l.group);
  };

  LeafletAdapter.prototype.setGeoJSON = function (id, geojson, style, handlers) {
    this.clearLayer(id);
    var l = this._ensure(id), L = global.L;
    L.geoJSON(geojson, {
      style: function (f) {
        var st = typeof style === "function" ? style(f.properties || {}) : style;
        return { color: st.color, weight: st.weight,
                 opacity: st.opacity == null ? 1 : st.opacity,
                 fillColor: st.fillColor || st.color,
                 fillOpacity: st.fillOpacity == null ? 0 : st.fillOpacity,
                 pane: l.pane, renderer: l.renderer,
                 interactive: st.interactive !== false &&
                              !!(handlers && (handlers.click || handlers.hover)) };
      },
      onEachFeature: function (f, lyr) {
        // Leaflet reads `interactive` as a LAYER option when the path is first created,
        // not from the per-feature style result, so setting it in the style callback has
        // no effect. onEachFeature runs before addLayer/_initPath, which is the last
        // moment it can still be turned off.
        var st0 = typeof style === "function" ? style(f.properties || {}) : style;
        if (st0 && st0.interactive === false) {
          lyr.options.interactive = false;
          return;
        }
        if (handlers && handlers.click) {
          lyr.on("click", function (ev) {
            L.DomEvent.stopPropagation(ev);
            handlers.click(f.properties || {}, ev.latlng.lat, ev.latlng.lng);
          });
        }
        if (handlers && handlers.hover) {
          lyr.on("mouseover", function () {
            lyr.setStyle({ weight: 2.4 }); handlers.hover(f.properties || {});
          });
          lyr.on("mouseout", function () {
            var st = typeof style === "function" ? style(f.properties || {}) : style;
            lyr.setStyle({ weight: st.weight }); handlers.hover(null);
          });
        }
      }
    }).addTo(l.group);
    return this;
  };

  LeafletAdapter.prototype.setMarkers = function (id, points, style, handlers) {
    this.clearLayer(id);
    var l = this._ensure(id), L = global.L;
    points.forEach(function (p) {
      var m = L.circleMarker([p.lat, p.lon], {
        radius: style.radius || 3.2, color: style.color, weight: style.weight || 1,
        fillColor: style.fillColor || style.color,
        fillOpacity: style.fillOpacity == null ? 0.7 : style.fillOpacity,
        pane: l.pane, renderer: l.renderer
      });
      if (handlers && handlers.click) {
        m.on("click", function (ev) {
          L.DomEvent.stopPropagation(ev); handlers.click(p, p.lat, p.lon);
        });
      }
      m.addTo(l.group);
    });
    return this;
  };

  LeafletAdapter.prototype.setRects = function (id, rects, style, handlers) {
    this.clearLayer(id);
    var l = this._ensure(id), L = global.L;
    rects.forEach(function (r) {
      var st = typeof style === "function" ? style(r) : style;
      var rect = L.rectangle([[r.south, r.west], [r.north, r.east]], {
        color: st.color, weight: st.weight, opacity: st.opacity == null ? 1 : st.opacity,
        fillColor: st.fillColor || st.color,
        fillOpacity: st.fillOpacity == null ? 0 : st.fillOpacity,
        pane: l.pane, renderer: l.renderer,
        interactive: !!(handlers && handlers.click)
      });
      if (handlers && handlers.click) {
        rect.on("click", function (ev) {
          L.DomEvent.stopPropagation(ev); handlers.click(r, ev.latlng.lat, ev.latlng.lng);
        });
      }
      rect.addTo(l.group);
    });
    return this;
  };

  LeafletAdapter.prototype.popup = function (lat, lon, html) {
    global.L.popup({ maxWidth: 320, autoPan: true })
      .setLatLng([lat, lon]).setContent(html).openOn(this.map);
  };
  LeafletAdapter.prototype.closePopup = function () { this.map.closePopup(); };
  LeafletAdapter.prototype.setView = function (lat, lon, zoom) {
    this.map.setView([lat, lon], zoom == null ? this.map.getZoom() : zoom);
  };
  LeafletAdapter.prototype.fitBounds = function (b, padPx) {
    this.map.fitBounds([[b.south, b.west], [b.north, b.east]],
      { padding: [padPx || 24, padPx || 24] });
  };
  LeafletAdapter.prototype.getBounds = function () {
    var b = this.map.getBounds();
    return { south: b.getSouth(), west: b.getWest(), north: b.getNorth(), east: b.getEast(),
             zoom: this.map.getZoom() };
  };
  LeafletAdapter.prototype.setBaseType = function (t) {
    if (!this.bases[t] || t === this.baseType) return;
    this.map.removeLayer(this.bases[this.baseType]);
    this.bases[t].addTo(this.map);
    this.baseType = t;
  };
  LeafletAdapter.prototype.baseTypes = function () {
    return [["road", "Topo"], ["satellite", "Satellite"], ["terrain", "Terrain"]];
  };
  LeafletAdapter.prototype.onClick = function (fn) { this._clickFns.push(fn); };
  LeafletAdapter.prototype.onIdle = function (fn) { this._idleFn = fn; };
  LeafletAdapter.prototype.invalidateSize = function () { this.map.invalidateSize(); };

  // ------------------------------------------------------------------------ factory
  function leaflet(host, opts) {
    if (!global.L) throw new Error("no map backend available");
    host.replaceChildren();
    return new LeafletAdapter(host, opts);
  }

  global.MapAdapter = {
    /* create(host, {lat, lon, zoom, googleKey, onFallback}) -> Promise<adapter>
     *
     * Tries Google when a key is supplied; falls back to Leaflet on any failure. Note
     * that a bad key is NOT a load failure: Google's script loads happily, fires its
     * callback, and only then rejects the key through gm_authFailure, leaving an empty
     * map. So the swap has to be able to happen after create() has already resolved --
     * onFallback hands the caller the replacement adapter so it can redraw its layers.
     */
    create: function (host, opts) {
      return loadGoogle(opts.googleKey).then(function (ok) {
        if (!ok) return leaflet(host, opts);
        var adapter;
        try { adapter = new GoogleAdapter(host, opts); }
        catch (e) { return leaflet(host, opts); }
        global.gm_authFailure = function () {
          if (adapter.provider !== "google") return;   // already swapped
          var repl;
          try { repl = leaflet(host, opts); } catch (e) { return; }
          adapter.provider = "superseded";
          if (typeof opts.onFallback === "function") {
            opts.onFallback(repl, "Google Maps rejected the API key (gm_authFailure)");
          }
        };
        return adapter;
      });
    }
  };
})(window);
