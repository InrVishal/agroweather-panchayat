/**
 * Logic-level smoke test for index.html.
 *
 * Stubs the DOM and three.js, then executes the real page logic against the real
 * inlined payload. Catches data-access and rendering-logic errors that a syntax
 * check cannot.
 *
 * It deliberately does NOT verify that three.js actually loads, that WebGL
 * initialises, or that anything renders -- a stubbed dependency can never prove the
 * real one works. That is frontend_browser_check.js's job. Both are required.
 *
 *   node frontend_smoke.js
 */
const fs = require('fs'), vm = require('vm');
const html = fs.readFileSync('index.html', 'utf8');
const blocks = [...html.matchAll(/<script(?![^>]*src=)[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const ids = new Set([...html.matchAll(/id="([^"]+)"/g)].map(m => m[1]));

const staticText = id => {
  const m = html.match(new RegExp('id="' + id + '"[^>]*>([^<]*)<'));
  return m ? m[1].trim() : '';
};

/**
 * Build a fresh sandbox and execute the page.
 * @param {function=} mutate - called with the parsed DATA object between the
 *        payload block and the application block, to corrupt it on purpose.
 */
function runPage(mutate) {
  const listeners = {}, errs = [];
  const HIT = { i: -1 };

  const ctx2d = {
    setTransform() {}, scale() {}, clearRect() {}, fillRect() {}, beginPath() {},
    moveTo() {}, lineTo() {}, closePath() {}, stroke() {}, fill() {}, setLineDash() {},
    fillText() {}, measureText: () => ({ width: 10 }),
    createLinearGradient: () => ({ addColorStop() {} }),
    set fillStyle(v) {}, set strokeStyle(v) {}, set lineWidth(v) {}, set font(v) {},
    set globalAlpha(v) {},
  };

  /* Tracks real children, so DOM-built content (the page uses createElement +
     textContent for anything artifact-derived, never innerHTML) is observable. */
  class El {
    constructor(id) {
      this.id = id; this.style = {}; this.dataset = {}; this.attrs = {};
      this.children = []; this._own = ''; this._html = null;
      this.value = '0'; this.max = '0'; this.min = '0'; this.checked = false;
      this.className = ''; this.title = '';
      this.clientWidth = 320; this.clientHeight = 172;
      this.offsetWidth = 170; this.offsetHeight = 80;
      this.width = 0; this.height = 0;
      this.classList = {
        _s: new Set(),
        add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); },
        toggle(c, on) {
          on === undefined ? (this._s.has(c) ? this._s.delete(c) : this._s.add(c))
                           : (on ? this._s.add(c) : this._s.delete(c));
        },
        contains(c) { return this._s.has(c); },
      };
    }
    get textContent() {
      return this.children.length ? this.children.map(c => c.textContent).join(' ') : this._own;
    }
    set textContent(v) { this._own = String(v); this.children.length = 0; this._html = null; }
    get innerHTML() { return this._html !== null ? this._html : this.textContent; }
    set innerHTML(v) { this._html = String(v); this.children.length = 0; this._own = ''; }
    get innerText() { return this.textContent; }
    get firstChild() { return this.children[0] || null; }
    get firstElementChild() { return this.children[0] || null; }
    appendChild(c) { this.children.push(c); this._html = null; return c; }
    removeChild(c) { const k = this.children.indexOf(c); if (k >= 0) this.children.splice(k, 1); return c; }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
    removeAttribute(k) { delete this.attrs[k]; }
    addEventListener(t, f) { (listeners[this.id] = listeners[this.id] || {})[t] = f; }
    setPointerCapture() {} releasePointerCapture() {} focus() {}
    click() { const h = listeners[this.id]; if (h && h.click) h.click({ currentTarget: this }); }
    getBoundingClientRect() { return { left: 0, top: 0, width: 1200, height: 700, right: 1200, bottom: 700 }; }
    getContext() { return ctx2d; }
    toDataURL() { return 'data:,'; }
    querySelector() { return new El('anon'); }
  }

  const els = {};
  for (const i of ids) { els[i] = new El(i); els[i].textContent = staticText(i); }
  const document = {
    querySelector: s => els[s.replace('#', '')] || new El('anon'),
    getElementById: s => els[s] || null,
    createElement: () => new El('tmp'),
  };

  class V3 {
    constructor(x, y, z) { this.x = x || 0; this.y = y || 0; this.z = z || 0; }
    set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
    copy(o) { return this.set(o.x, o.y, o.z); }
    clone() { return new V3(this.x, this.y, this.z); }
    setScalar() { return this; }
    setFromMatrixColumn() { return this; }
    addScaledVector() { return this; }
    project() { this.x = 0.2; this.y = 0.3; return this; }
  }
  const mkColor = () => ({ r: 0, g: 0, b: 0, setStyle() { return this; }, setHex() { return this; }, setRGB() { return this; } });
  class Geo {
    constructor() { this.attributes = {}; this.index = null; }
    setAttribute(k, v) { this.attributes[k] = v; return this; }
    setIndex(v) { this.index = v; return this; }
    computeVertexNormals() {} dispose() {}
  }
  const mkAttr = n => ({ array: new Float32Array(n), needsUpdate: false });
  const mkObj = () => ({
    position: new V3(), scale: new V3(), rotation: new V3(), visible: true, userData: {},
    material: { color: mkColor(), emissive: mkColor(), opacity: 0, transparent: true },
    geometry: new Geo(), matrix: {},
  });
  const THREE = {
    WebGLRenderer: class { constructor() { this.shadowMap = {}; } setPixelRatio() {} setSize() {} render() {} },
    Scene: class { constructor() { this.background = null; this.fog = null; } add() {} },
    Group: class { constructor() { return { add() {} }; } },
    Color: class { constructor() { return mkColor(); } },
    Fog: class {}, FogExp2: class {},
    PerspectiveCamera: class {
      constructor() { this.position = new V3(); this.aspect = 1; this.matrix = {}; this.fov = 38; }
      lookAt() {} updateProjectionMatrix() {} updateMatrixWorld() {}
    },
    AmbientLight: class {}, DirectionalLight: class { constructor() { this.position = new V3(); } },
    BufferGeometry: Geo,
    Float32BufferAttribute: class { constructor(a) { return mkAttr(a.length || a); } },
    BufferAttribute: class { constructor(a) { return { array: a, needsUpdate: false }; } },
    LineBasicMaterial: class { constructor() { return { color: mkColor(), opacity: 0, transparent: true }; } },
    MeshStandardMaterial: class { constructor() { return { color: mkColor(), emissive: mkColor(), opacity: 0 }; } },
    MeshBasicMaterial: class { constructor() { return { color: mkColor(), opacity: 0 }; } },
    LineSegments: class { constructor(g) { return Object.assign(mkObj(), { geometry: g }); } },
    Line: class { constructor(g) { return Object.assign(mkObj(), { geometry: g }); } },
    Mesh: class { constructor(g) { return Object.assign(mkObj(), { geometry: g }); } },
    SphereGeometry: Geo, CylinderGeometry: Geo, TorusGeometry: Geo,
    Raycaster: class {
      setFromCamera() {}
      intersectObjects() { return HIT.i < 0 ? [] : [{ object: { userData: { i: HIT.i } } }]; }
    },
    Vector2: V3, Vector3: V3, DoubleSide: 2,
  };

  const sandbox = {
    THREE, HIT, document, devicePixelRatio: 1,
    performance: { now: () => Date.now() },
    addEventListener() {}, requestAnimationFrame() { return 0; },
    setInterval() { return 1; }, clearInterval() {},
    console: { log() {}, warn() {}, error(e) { errs.push(e); } },
  };
  sandbox.window = sandbox; sandbox.globalThis = sandbox;
  vm.createContext(sandbox);

  try {
    vm.runInContext(blocks[0], sandbox, { timeout: 30000 });      // payload block
    if (mutate) mutate(vm.runInContext('DATA', sandbox));
    for (let b = 1; b < blocks.length; b++) {
      vm.runInContext(blocks[b], sandbox, { timeout: 30000 });
    }
  } catch (e) {
    return { fatal: e.message, els, listeners, errs, HIT, sandbox };
  }
  return { els, listeners, errs, HIT, sandbox, D: vm.runInContext('DATA', sandbox) };
}

/* ======================= main run ======================= */
const run = runPage(null);
if (run.fatal) { console.log('RUNTIME ERROR:', run.fatal); process.exit(1); }
const { els, listeners, errs, HIT, D } = run;
const slider = els['slider'];
const fail = m => { errs.push(m); console.log('FAIL:', m); };

if (els['dataerr'].classList.contains('show')) fail('validator rejected a GOOD payload');

/* 1. every year */
let years = 0;
for (let i = 0; i < D.years.length; i++) {
  slider.value = String(i);
  listeners['slider'].input();
  if (String(els['yr'].textContent) !== String(D.years[i])) fail('year label ' + D.years[i]);
  years++;
}

/* 2. every node x 3 years through the real inspector path */
let panels = 0, degenSeen = false, residualOK = 0, uncOK = 0;
for (let n = 0; n < D.subdivisions.length; n++) {
  HIT.i = n;
  for (const yi of [0, 46, D.years.length - 1]) {
    slider.value = String(yi);
    listeners['slider'].input();
    listeners['gl'].pointerdown({ clientX: 5, clientY: 5, pointerId: 1, button: 0 });
    listeners['gl'].pointerup({ clientX: 5, clientY: 5, pointerId: 1, button: 0 });
    if (els['iname'].textContent !== D.subdivisions[n]) fail('name mismatch ' + n);
    const co = D.coarse[yi][n], at = D.attended[yi][n], ob = D.actual[yi][n];
    if (els['pCoarse'].textContent !== co.toFixed(1) + ' mm') fail('coarse ' + n + '/' + yi);
    if (els['pComb'].textContent !== at.toFixed(1) + ' mm') fail('combined ' + n + '/' + yi);
    if (els['pObs'].textContent !== ob.toFixed(1) + ' mm') fail('observed ' + n + '/' + yi);
    if (els['pRes'].textContent !== 'disabled') fail('residual not disabled ' + n);
    const gd = D.gatDelta[yi][n];
    const gExp = (gd >= 0 ? '+' : '') + gd.toFixed(2) + ' mm';
    if (els['pGat'].textContent !== gExp) fail('GAT delta ' + n + '/' + yi);
    residualOK++;
    if (/±\d/.test(els['uSig'].textContent) && /\d+ – \d+ mm/.test(els['uInt'].textContent)) uncOK++;
    if (/degenerate/.test(els['mdnc'].textContent)) degenSeen = true;
    panels++;
  }
}

/* 3. hover tooltip: name, year, train/held-out, predicted, observed, sigma */
HIT.i = 0;
slider.value = '0'; listeners['slider'].input();
listeners['gl'].pointermove({ clientX: 40, clientY: 40 });
const tipTxt = els['tip'].textContent;
const tipOK = tipTxt.includes(D.subdivisions[0]) && /predicted/.test(tipTxt) &&
              /observed/.test(tipTxt) && /σ/.test(tipTxt) &&
              new RegExp(String(D.years[0])).test(tipTxt) &&
              /(held-out|training)/.test(tipTxt);

/* 4. controls + aria-pressed bookkeeping */
['bReset', 'bSpin', 'bSurf', 'bCol', 'bAtt', 'bAmp', 'prev', 'next'].forEach(id => {
  const f = listeners[id] && listeners[id].click;
  if (!f) fail('missing handler ' + id); else f({ currentTarget: els[id] });
});
const ariaOK = ['bSpin', 'bSurf', 'bCol', 'bAtt', 'bAmp']
  .every(id => els[id].getAttribute('aria-pressed') !== null);
/* re-select a known node first: #alist reflects whichever node is selected */
HIT.i = 0;
listeners['gl'].pointerdown({ clientX: 5, clientY: 5, pointerId: 1, button: 0 });
listeners['gl'].pointerup({ clientX: 5, clientY: 5, pointerId: 1, button: 0 });
const attListOK = /e-/.test(els['alist'].textContent) &&
                  els['alist'].textContent.includes(D.subdivisions[D.attnRows[0].nb[0][0]]);

/* 5. payload integrity, independent of the page's own validator */
let wErr = 0, minSig = Infinity;
for (let i = 0; i < D.subdivisions.length; i++) {
  wErr += Math.abs(D.mdnWeights[i].reduce((a, b) => a + b, 0) - 1);
  D.mdnStds[i].forEach(v => { if (v <= 0) fail('sigma <= 0 at ' + i); minSig = Math.min(minSig, v); });
}
if (wErr / D.subdivisions.length > 1e-3) fail('mixture weights do not sum to 1');
if (D.edges.some(([i, j]) => i < 0 || j < 0 || i >= D.subdivisions.length || j >= D.subdivisions.length)) fail('edge index');
if (D.tris.some(t => t.some(v => v < 0 || v >= D.subdivisions.length))) fail('triangle index');
if (D.trainYears.some(y => D.testYears.includes(y))) fail('train/test overlap');
if (D.trainYears.length + D.testYears.length !== D.years.length) fail('train+test != years');
if (D.residualEnabled !== false) fail('residualEnabled must be false');
if (D.elevationAvailable !== false) fail('elevationAvailable must be false');

/* 6. NEGATIVE tests -- the validator must actually reject bad payloads and refuse to
      render, rather than silently repairing scientific data. Without these, "validation
      exists" would be an untested claim. */
const negatives = [
  ['sigma <= 0', d => { d.mdnStds[0][0] = -1; }],
  ['mixture weights do not sum to 1', d => { d.mdnWeights[0][0] += 0.5; }],
  ['non-finite prediction', d => { d.attended[0][0] = NaN; }],
  ['edge index out of bounds', d => { d.edges[0][0] = 9999; }],
  ['triangle index out of bounds', d => { d.tris[0][0] = 9999; }],
  ['row width mismatch', d => { d.actual[0].pop(); }],
  ['non-finite GAT delta', d => { d.gatDelta[0][0] = Infinity; }],
  ['residual silently re-enabled', d => { d.residualEnabled = true; }],
  ['elevation silently claimed', d => { d.elevationAvailable = true; }],
];
let caught = 0;
for (const [label, mut] of negatives) {
  const r = runPage(mut);
  const shown = !r.fatal && r.els['dataerr'].classList.contains('show');
  if (shown) caught++;
  else fail('validator did NOT reject: ' + label + (r.fatal ? ' (threw: ' + r.fatal + ')' : ''));
}

console.log('years stepped through     :', years);
console.log('inspector panels rendered :', panels, `(all ${D.subdivisions.length} nodes x 3 years)`);
console.log('residual "disabled" shown :', residualOK, 'of', panels);
console.log('uncertainty section filled:', uncOK, 'of', panels);
console.log('degenerate MDN flagged    :', degenSeen);
console.log('hover tooltip complete    :', tipOK);
console.log('attention list populated  :', attListOK);
console.log('aria-pressed maintained   :', ariaOK);
console.log('surface triangles         :', D.tris.length);
console.log('mixture weight err        :', (wErr / D.subdivisions.length).toExponential(2));
console.log('min sigma                 :', minSig, 'mm');
console.log('train/test                :', D.trainYears.length, '/', D.testYears.length, 'no overlap');
console.log('bad payloads rejected     :', caught, 'of', negatives.length);
console.log('console errors            :', errs.length);
console.log(errs.length ? 'SMOKE FAILED' : 'SMOKE PASSED');
process.exit(errs.length ? 1 : 0);
