/**
 * Real-browser verification for index.html.
 *
 * Drives an actual Chrome install over the DevTools Protocol (Node 22 has a
 * built-in WebSocket client, so no puppeteer/playwright dependency is needed).
 *
 *   node frontend_browser_check.js
 *
 * Reports: WebGL status, uncaught exceptions, console errors, failed network
 * requests, layout metrics at four viewports, and CDN-failure behaviour.
 * Writes screenshots to shots/.
 *
 * This script only OBSERVES. It never modifies index.html or the model.
 */
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');

const CHROME = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find(p => fs.existsSync(p));

const PORT = 9333;
const PAGE = 'file:///' + path.resolve('index.html').replace(/\\/g, '/');
const SHOTS = path.resolve('shots');

const VIEWPORTS = [
  { name: 'desktop-1440x900', w: 1440, h: 900 },
  { name: 'laptop-1280x720', w: 1280, h: 720 },
  { name: 'narrow-768', w: 768, h: 1024 },
  { name: 'phone-390', w: 390, h: 844 },
];

const sleep = ms => new Promise(r => setTimeout(r, ms));

async function getJSON(p, method = 'GET') {
  const r = await fetch(`http://127.0.0.1:${PORT}${p}`, { method });
  const txt = await r.text();
  try { return JSON.parse(txt); }
  catch { throw new Error(`${method} ${p} -> ${txt.slice(0, 120)}`); }
}

/* ---------- minimal CDP client ---------- */
function cdp(url) {
  const ws = new WebSocket(url);
  let id = 0;
  const pending = new Map();
  const handlers = [];
  ws.addEventListener('message', ev => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) {
      const { resolve, reject } = pending.get(m.id);
      pending.delete(m.id);
      m.error ? reject(new Error(JSON.stringify(m.error))) : resolve(m.result);
    } else if (m.method) {
      handlers.forEach(h => h(m.method, m.params));
    }
  });
  return {
    ready: new Promise((res, rej) => {
      ws.addEventListener('open', res);
      ws.addEventListener('error', rej);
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

const evalIn = async (c, expr) => {
  const r = await c.send('Runtime.evaluate', {
    expression: expr, returnByValue: true, awaitPromise: true,
  });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.text + ' :: ' + expr.slice(0, 90));
  return r.result.value;
};

/* ---------- collectors ---------- */
function attachCollectors(c, bag) {
  c.on((method, p) => {
    if (method === 'Runtime.exceptionThrown') {
      const d = p.exceptionDetails;
      bag.exceptions.push(d.exception?.description || d.text);
    } else if (method === 'Runtime.consoleAPICalled') {
      if (p.type === 'error' || p.type === 'warning') {
        bag.console.push(`[${p.type}] ` + p.args.map(a => a.value ?? a.description ?? '').join(' '));
      }
    } else if (method === 'Log.entryAdded') {
      const e = p.entry;
      if (e.level === 'error' || e.level === 'warning') {
        bag.log.push(`[${e.level}/${e.source}] ${e.text}`);
      }
    } else if (method === 'Network.loadingFailed') {
      bag.netFailed.push(`${p.type} ${p.errorText}${p.blockedReason ? ' (' + p.blockedReason + ')' : ''}`);
    } else if (method === 'Network.responseReceived') {
      bag.responses.push({ url: p.response.url, status: p.response.status });
    } else if (method === 'Network.requestWillBeSent') {
      bag.requested.push(p.request.url);
    }
  });
}
const freshBag = () => ({ exceptions: [], console: [], log: [], netFailed: [], responses: [], requested: [] });

async function newPage(chromeWs) {
  const t = await getJSON('/json/new?about:blank', 'PUT');
  const c = cdp(t.webSocketDebuggerUrl);
  await c.ready;
  await c.send('Runtime.enable');
  await c.send('Log.enable');
  await c.send('Network.enable');
  await c.send('Page.enable');
  return { c, id: t.id };
}

async function closePage(id) {
  try { await fetch(`http://127.0.0.1:${PORT}/json/close/${id}`, { method: 'PUT' }); } catch {}
}

/* ---------- the checks executed inside the page ---------- */
const PAGE_CHECKS = `(() => {
  const q = s => document.querySelector(s);
  const gl0 = q('#gl');
  let glOK=false, glVendor='', glLost=null;
  if (gl0) {
    const gl = gl0.getContext('webgl2') || gl0.getContext('webgl');
    if (gl) { glOK=true; glLost=gl.isContextLost();
      const dbg=gl.getExtension('WEBGL_debug_renderer_info');
      glVendor = dbg ? String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL)) : 'n/a'; }
  }
  const R = s => { const e=q(s); return e ? e.getBoundingClientRect() : null; };
  const br = R('#banner'), cv = R('#gl'), st = R('#stage'), ip = R('#insp');
  const text = document.body.innerText || '';
  const cs = q('#banner p') ? getComputedStyle(q('#banner p')) : null;
  const T = s => { const e=q(s); return e ? e.textContent.trim() : null; };
  const vh = window.innerHeight || 1;
  return {
    webgl: glOK, webglLost: glLost, renderer: glVendor,
    threeLoaded: typeof THREE !== 'undefined',
    threeRev: typeof THREE !== 'undefined' ? THREE.REVISION : null,
    fontLoaded: document.fonts ? document.fonts.check('12px "IBM Plex Mono"') : null,
    innerW: window.innerWidth, innerH: vh,
    horizontalScroll: document.documentElement.scrollWidth > window.innerWidth + 1,
    banner: br ? {top:Math.round(br.top), h:Math.round(br.height),
                  fullWidth: Math.abs(br.width-window.innerWidth)<2, fontPx: cs?cs.fontSize:null} : null,
    stage: st ? {w:Math.round(st.width), h:Math.round(st.height),
                 pctOfViewport: Math.round(100*st.height/vh)} : null,
    canvas: cv ? {w:Math.round(cv.width), h:Math.round(cv.height)} : null,
    inspector: ip ? {w:Math.round(ip.width), h:Math.round(ip.height)} : null,
    year: T('#yr'), chip: T('#chip'),
    mMae: T('#mMae'), mRmse: T('#mRmse'), mBase: T('#mBase'),
    mSb: T('#mSb'), mSw: T('#mSw'), mEw: T('#mEw'),
    slider: q('#slider') ? {min:q('#slider').min, max:q('#slider').max, val:q('#slider').value} : null,
    ampOn: q('#bAmp') ? q('#bAmp').classList.contains('on') : null,
    ampLabel: T('#bAmp'),
    attOn: q('#bAtt') ? q('#bAtt').classList.contains('on') : null,
    failShown: q('#fail') ? q('#fail').classList.contains('show') : null,
    hasSubdivScale: /validated at imd subdivision scale/i.test(text),
    has36: /36 regions/i.test(text),
    hasDates: /1901/.test(text) && /2017/.test(text),
    hasPanchayatNot: /panchayat-level accuracy has not been\\s*validated/i.test(text),
    hasNoGroundTruth: /fine-resolution rainfall ground truth is not\\s*available/i.test(text),
    hasResidualDisabled: /residual downscaling term is\\s*disabled/i.test(text),
    hasHistoricalNotForecast: /historical model output/i.test(text) && /not a forecast/i.test(text),
    axisRainfall: /predicted annual rainfall/i.test(text),
    axisNotElevation: /not elevation/i.test(text),
    badFarmer: /(farmer feedback|was this helpful|rate this)/i.test(text),
    badLive: /(live api|real-time|live imd|current rainfall)/i.test(text),
    badAdvisory: /(irrigate now|delay sowing|advisory)/i.test(text),
    badPanchayatClaim: /panchayat[- ]level (prediction|forecast)/i.test(text),
    bodyLen: text.length,
    // data integrity + a11y + security surface
    dataErrShown: q('#dataerr') ? q('#dataerr').classList.contains('show') : null,
    uSig: T('#uSig'), uInt: T('#uInt'), uIn: T('#uIn'),
    canvasAria: q('#gl') ? (q('#gl').getAttribute('aria-label')||'').slice(0,60) : null,
    canvasFocusable: q('#gl') ? q('#gl').tabIndex >= 0 : null,
    sliderAria: q('#slider') ? q('#slider').getAttribute('aria-label') : null,
    ariaPressedCount: ['#bSpin','#bSurf','#bCol','#bAtt','#bAmp']
      .filter(sel=>q(sel)&&q(sel).getAttribute('aria-pressed')!==null).length,
    allButtonsSemantic: [...document.querySelectorAll('.btn,.step,#close')]
      .every(b=>b.tagName==='BUTTON'),
    inlineHandlers: document.querySelectorAll('[onclick],[onload],[onerror]').length,
    scriptTags: document.querySelectorAll('script').length,
    externalScripts: [...document.querySelectorAll('script[src]')].map(x=>x.src),
  };
})()`;

/* ---------- node interaction probe ---------- */
const NODE_PROBE = `(() => {
  const cv = document.querySelector('#gl');
  const r = cv.getBoundingClientRect();
  const out = [], seen = {};
  for (let gx=0.10; gx<=0.92; gx+=0.028) {
    for (let gy=0.10; gy<=0.92; gy+=0.028) {
      const x=r.left+r.width*gx, y=r.top+r.height*gy;
      cv.dispatchEvent(new PointerEvent('pointerdown',{clientX:x,clientY:y,pointerId:1,button:0,bubbles:true}));
      cv.dispatchEvent(new PointerEvent('pointerup',{clientX:x,clientY:y,pointerId:1,button:0,bubbles:true}));
      const nm = document.querySelector('#iname').textContent.trim();
      if (nm && DATA.subdivisions.indexOf(nm) >= 0 && !seen[nm]) {
        seen[nm] = 1;
        const g = s => document.querySelector(s).textContent.trim();
        const rect = document.querySelector('#mdn').getBoundingClientRect();
        out.push({name:nm, coarse:g('#pCoarse'), gat:g('#pGat'), res:g('#pRes'),
          comb:g('#pComb'), obs:g('#pObs'), err:g('#pErr'), mon:g('#pMon'), split:g('#pSplit'),
          uSig:g('#uSig'), uInt:g('#uInt'), uIn:g('#uIn'),
          inspOpen: document.querySelector('#insp').classList.contains('open'),
          mdnW: Math.round(rect.width), mdnH: Math.round(rect.height),
          cmp: document.querySelector('#mdnc').innerText.replace(/\\s+/g,' ').trim().slice(0,150),
          note: document.querySelector('#mdnnote').innerText.replace(/\\s+/g,' ').trim().slice(0,230),
          attSelf: g('#aSelf'),
          attList: document.querySelector('#alist').innerText.replace(/\\s+/g,' ').trim().slice(0,110)});
      }
    }
  }
  return out;
})()`;

/* ---------- main ---------- */
(async () => {
  if (!CHROME) { console.log('NO BROWSER FOUND'); process.exit(2); }
  fs.mkdirSync(SHOTS, { recursive: true });
  console.log('browser :', CHROME);
  console.log('page    :', PAGE);

  const userDir = path.join(require('os').tmpdir(), 'cdp-verify-' + Date.now());
  const chrome = spawn(CHROME, [
    '--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${userDir}`,
    '--no-first-run', '--no-default-browser-check', '--allow-file-access-from-files',
    '--hide-scrollbars', 'about:blank',
  ], { stdio: 'ignore' });

  // wait for the debugging endpoint
  let ver = null;
  for (let i = 0; i < 60; i++) {
    try { ver = await getJSON('/json/version'); break; } catch { await sleep(250); }
  }
  if (!ver) { console.log('CHROME DID NOT EXPOSE CDP'); chrome.kill(); process.exit(2); }
  console.log('chrome  :', ver['Browser'], '\n');

  const results = { viewports: [], nodes: [], cdn: null, normal: null };

  try {
    /* ---------- pass 1: normal load at desktop ---------- */
    for (const vp of VIEWPORTS) {
      const { c, id } = await newPage();
      const bag = freshBag();
      attachCollectors(c, bag);
      await c.send('Emulation.setDeviceMetricsOverride', {
        width: vp.w, height: vp.h, deviceScaleFactor: 1,
        mobile: vp.w < 500,
      });
      await c.send('Page.navigate', { url: PAGE });
      await sleep(3200);   // fonts + three.js + first render
      const checks = await evalIn(c, PAGE_CHECKS);
      const shot = await c.send('Page.captureScreenshot', { format: 'png' });
      const file = path.join(SHOTS, vp.name + '.png');
      fs.writeFileSync(file, Buffer.from(shot.data, 'base64'));
      results.viewports.push({ vp: vp.name, checks, bag, shot: file, bytes: fs.statSync(file).size });

      if (vp.name.startsWith('desktop')) {
        results.normal = { checks, bag };
        results.nodes = await evalIn(c, NODE_PROBE);
        results.years = await evalIn(c, `(()=>{const y=document.querySelector('#slider');
          const seen=[]; for(const v of [0,10,25,50,75,92]){ y.value=v;
            y.dispatchEvent(new Event('input',{bubbles:true}));
            seen.push(document.querySelector('#yr').textContent+':'+document.querySelector('#chip').textContent); }
          return seen;})()`);
        results.amp = await evalIn(c, `(()=>{
          const b=document.querySelector('#bAmp');
          const before=b.classList.contains('on');
          const snap=()=>['#mMae','#mRmse','#mBase','#mSb','#mSw','#mEw']
            .map(s=>document.querySelector(s).textContent).join('|');
          const a=snap(); b.click(); const on=b.classList.contains('on'); const bmid=snap();
          b.click(); const after=snap();
          return {defaultOff:before===false, turnedOn:on,
                  metricsUnchanged: a===bmid && a===after, sample:a};})()`);
        results.att = await evalIn(c, `(()=>{
          const b=document.querySelector('#bAtt'); b.click();
          const sec=document.querySelector('#attsec');
          const r={on:b.classList.contains('on'), sectionShown:sec.classList.contains('show'),
                   self:document.querySelector('#aSelf').textContent.trim(),
                   nb:document.querySelector('#aNb').textContent.trim(),
                   list:document.querySelector('#alist').innerText.replace(/\\s+/g,' ').trim().slice(0,140)};
          b.click(); return r;})()`);
        results.view = await evalIn(c, `(()=>{
          const su=document.querySelector('#bSurf'), co=document.querySelector('#bCol');
          const r={surfDefaultOn:su.classList.contains('on'), colDefaultOn:co.classList.contains('on')};
          document.querySelector('#bReset').click();
          document.querySelector('#bSpin').click();
          r.spinToggles=document.querySelector('#bSpin').classList.contains('on');
          document.querySelector('#bSpin').click();
          return r;})()`);
        // Deliberately select a known node so the inspector is OPEN in the shot.
        // (The probe grid's final click can land on empty space and close it.)
        results.shot = await evalIn(c, `(()=>{
          const want='Gujarat Region';
          const cv=document.querySelector('#gl'), r=cv.getBoundingClientRect();
          for(let gx=0.10; gx<=0.92; gx+=0.02){
            for(let gy=0.10; gy<=0.92; gy+=0.02){
              const x=r.left+r.width*gx, y=r.top+r.height*gy;
              cv.dispatchEvent(new PointerEvent('pointerdown',{clientX:x,clientY:y,pointerId:1,button:0,bubbles:true}));
              cv.dispatchEvent(new PointerEvent('pointerup',{clientX:x,clientY:y,pointerId:1,button:0,bubbles:true}));
              if(document.querySelector('#iname').textContent.trim()===want){
                return {selected:want, open:document.querySelector('#insp').classList.contains('open')};
              }
            }
          }
          return {selected:document.querySelector('#iname').textContent.trim(),
                  open:document.querySelector('#insp').classList.contains('open')};
        })()`);
        await sleep(700);
        const s2 = await c.send('Page.captureScreenshot', { format: 'png' });
        fs.writeFileSync(path.join(SHOTS, 'desktop-node-selected.png'), Buffer.from(s2.data, 'base64'));

        // attention inspection mode, with the same node still selected
        await evalIn(c, `document.querySelector('#bAtt').click()`);
        await sleep(600);
        const s3 = await c.send('Page.captureScreenshot', { format: 'png' });
        fs.writeFileSync(path.join(SHOTS, 'desktop-attention-mode.png'), Buffer.from(s3.data, 'base64'));

        // amplified edges (inspection aid) so the graph structure is legible
        await evalIn(c, `document.querySelector('#bAmp').click()`);
        await sleep(600);
        const s4 = await c.send('Page.captureScreenshot', { format: 'png' });
        fs.writeFileSync(path.join(SHOTS, 'desktop-amplify-aid.png'), Buffer.from(s4.data, 'base64'));
        await evalIn(c, `document.querySelector('#bAmp').click();document.querySelector('#bAtt').click()`);
      }
      c.close(); await closePage(id);
    }

    /* ---------- pass 2: CDN blocked ---------- */
    {
      const { c, id } = await newPage();
      const bag = freshBag();
      attachCollectors(c, bag);
      await c.send('Network.setBlockedURLs', {
        urls: ['*cdnjs.cloudflare.com*', '*fonts.googleapis.com*', '*fonts.gstatic.com*'],
      });
      await c.send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
      await c.send('Page.navigate', { url: PAGE });
      await sleep(3000);
      let checks = null, err = null;
      try { checks = await evalIn(c, PAGE_CHECKS); } catch (e) { err = e.message; }
      const shot = await c.send('Page.captureScreenshot', { format: 'png' });
      fs.writeFileSync(path.join(SHOTS, 'cdn-blocked.png'), Buffer.from(shot.data, 'base64'));
      results.cdn = { checks, err, bag };
      c.close(); await closePage(id);
    }
  } finally {
    chrome.kill();
  }

  fs.writeFileSync('browser_results.json', JSON.stringify(results, null, 2));

  /* ---------- print ---------- */
  const n = results.normal, k2 = n.checks;
  const L = (a, b) => console.log('  ' + String(a).padEnd(32), b);

  console.log('=== RUNTIME (desktop, normal load) ===');
  L('WebGL context', k2.webgl + ' | lost: ' + k2.webglLost);
  L('GPU renderer', k2.renderer);
  L('three.js', k2.threeLoaded + ' r' + k2.threeRev);
  L('IBM Plex loaded', k2.fontLoaded);
  L('uncaught exceptions', n.bag.exceptions.length);
  n.bag.exceptions.slice(0, 3).forEach(e => console.log('       ', String(e).split('\n')[0]));
  L('console err/warn', n.bag.console.length);
  n.bag.console.slice(0, 3).forEach(e => console.log('       ', e));
  L('log err/warn', n.bag.log.length);
  n.bag.log.slice(0, 3).forEach(e => console.log('       ', e));
  L('failed requests', n.bag.netFailed.length + ' ' + JSON.stringify(n.bag.netFailed.slice(0, 3)));
  L('failure state shown', k2.failShown);

  console.log('\n=== COMPOSITION (is the 3D scene the hero?) ===');
  for (const r of results.viewports) {
    const c2 = r.checks;
    console.log('  ' + r.vp.padEnd(18) +
      ' stage ' + (c2.stage.w + 'x' + c2.stage.h).padEnd(10) +
      ' = ' + (c2.stage.pctOfViewport + '%').padEnd(5) + ' of viewport' +
      ' | banner ' + String(c2.banner.h).padEnd(4) +
      ' | hScroll ' + String(c2.horizontalScroll).padEnd(5) +
      ' | insp ' + c2.inspector.w + 'x' + c2.inspector.h +
      ' | exc ' + r.bag.exceptions.length +
      ' | png ' + (r.bytes / 1024).toFixed(0) + 'KB');
  }

  console.log('\n=== SCOPE / CLAIMS ===');
  L('banner top/fullWidth/font', k2.banner.top + ' / ' + k2.banner.fullWidth + ' / ' + k2.banner.fontPx);
  L('"validated at IMD subdiv scale"', k2.hasSubdivScale);
  L('"36 regions"', k2.has36);
  L('1901-2017 stated', k2.hasDates);
  L('panchayat NOT validated', k2.hasPanchayatNot);
  L('no fine-res ground truth', k2.hasNoGroundTruth);
  L('residual disabled', k2.hasResidualDisabled);
  L('historical, not a forecast', k2.hasHistoricalNotForecast);
  L('axis = predicted rainfall', k2.axisRainfall);
  L('axis says NOT elevation', k2.axisNotElevation);
  console.log('  --- prohibited (all must be false) ---');
  L('farmer feedback', k2.badFarmer);
  L('live / real-time', k2.badLive);
  L('advisory', k2.badAdvisory);
  L('panchayat prediction claim', k2.badPanchayatClaim);

  console.log('\n=== DATA INTEGRITY / SECURITY / A11Y ===');
  L('data-integrity error shown', k2.dataErrShown + '   (false = payload validated OK)');
  L('uncertainty +/-1 sigma', k2.uSig + '  interval ' + k2.uInt + '  obs inside ' + k2.uIn);
  L('canvas aria-label', (k2.canvasAria||'').slice(0,52) + '...');
  L('canvas keyboard-focusable', k2.canvasFocusable);
  L('slider aria-label', k2.sliderAria);
  L('aria-pressed on toggles', k2.ariaPressedCount + ' of 5');
  L('all controls are <button>', k2.allButtonsSemantic);
  L('inline event handlers', k2.inlineHandlers + '   (must be 0)');
  L('script tags / external', k2.scriptTags + ' / ' + JSON.stringify(k2.externalScripts));

  console.log('\n=== ATTENTION ===');
  L('self-attention (footer)', k2.mSw);
  L('max off-diagonal (footer)', k2.mEw);
  L('amplify default OFF', results.amp.defaultOff);
  L('amplify label', k2.ampLabel);
  L('amplify actually toggles', results.amp.turnedOn);
  L('model values UNCHANGED by amp', results.amp.metricsUnchanged);
  L('attention mode toggles', results.att.on + ' | section shown ' + results.att.sectionShown);
  L('attention self shown', results.att.self);
  L('neighbour total shown', results.att.nb);
  console.log('    neighbours:', results.att.list);

  console.log('\n=== VIEW CONTROLS ===');
  L('field default ON', results.view.surfDefaultOn);
  L('columns default ON', results.view.colDefaultOn);
  L('auto-rotate toggles', results.view.spinToggles);

  console.log('\n=== YEARS ===');
  L('slider range', JSON.stringify(k2.slider));
  console.log('    stepped:', (results.years || []).join('  |  '));

  console.log('\n=== NODE INSPECTION (real canvas clicks) ===');
  console.log('  distinct nodes reached by clicking:', results.nodes.length);
  results.nodes.slice(0, 3).forEach(o => {
    console.log('   -', o.name, '|', o.split);
    console.log('      coarse', o.coarse, '| GAT', o.gat, '| residual', o.res, '| combined', o.comb);
    console.log('      observed', o.obs, '| err', o.err, '| monsoon', o.mon, '| MDN canvas', o.mdnW + 'x' + o.mdnH);
    console.log('      uncertainty', o.uSig, '| interval', o.uInt, '| obs within 1 sigma:', o.uIn);
  });
  const guj = results.nodes.find(o => /Gujarat Region/.test(o.name));
  console.log('  Gujarat reachable:', !!guj);
  if (guj) {
    console.log('      components:', guj.cmp);
    console.log('      note:', guj.note);
  }
  console.log('  residual "disabled" on every node reached:',
    results.nodes.length > 0 && results.nodes.every(o => o.res === 'disabled'));

  console.log('\n=== CDN BLOCKED ===');
  if (results.cdn.err) console.log('  page eval failed:', results.cdn.err);
  else {
    const c3 = results.cdn.checks;
    L('three.js loaded', c3.threeLoaded);
    L('failure state shown', c3.failShown);
    L('metrics still populated', c3.mMae + ' / ' + c3.mRmse + ' / ' + c3.mBase);
    L('attention still shown', c3.mSw + ' / ' + c3.mEw);
    L('scope text intact', c3.hasPanchayatNot && c3.has36 && c3.hasResidualDisabled);
    L('banner intact', c3.banner.h + 'px fullWidth=' + c3.banner.fullWidth);
  }
  console.log('  blocked/failed:', results.cdn.bag.netFailed.length,
    JSON.stringify(results.cdn.bag.netFailed.slice(0, 4)));

  console.log('\n=== SCREENSHOT STATE ===');
  console.log('  inspector shot selected:', JSON.stringify(results.shot));
  console.log('\nscreenshots in', SHOTS);
})();
