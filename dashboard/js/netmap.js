let _sysPanelBuilt = false;
const _SYS_TABS = [
  {id:'ops',     i18n:'sys_tab_ops',      label:'Operations'},
  {id:'versions',i18n:'sys_tab_versions', label:'Versions / Support'},
  {id:'access',  i18n:'sys_tab_access',   label:'Chat & Access'},
  {id:'telegram',i18n:'sys_tab_telegram', label:'Telegram / Globe'},
];
const _SYS_SEC_MAP = {ops:'sec_system',versions:'sec_versions',access:'sec_chat_settings',telegram:'sec_telegram'};
const _SYS_MERGE = {
  ops: ['sec_quick_commands','sec_maintenance','sec_system','sec_backup_restore'],
  versions: ['sec_versions','sec_support'],
  access: ['sec_chat_settings'],
  telegram: ['sec_telegram','sec_globe'],
};
const _SYS_RIGHT = {
  ops: ['sec_system','sec_backup_restore'],
  versions: ['sec_support'],
  telegram: ['sec_globe'],
};

function _initSysPanel() {
  const panel = document.getElementById('panel-system');
  if(!panel || _sysPanelBuilt) { sysTab('ops'); return; }
  _sysPanelBuilt = true;

  const _SYS_SEC_MAP_FULL = {quickcmds:'sec_quick_commands',maintenance:'sec_maintenance',system:'sec_system',backup:'sec_backup_restore',versions:'sec_versions',chat:'sec_chat_settings',bridge:'sec_bridge_access',chataccess:'sec_chat_access',support:'sec_support',telegram:'sec_telegram',globe:'sec_globe'};

  const allLabels = [...panel.querySelectorAll('.section-lbl[data-i18n]')];
  const sections = {};
  console.log('[SysPanel] found labels:', allLabels.map(l=>l.getAttribute('data-i18n')));
  allLabels.forEach((lbl, i) => {
    const i18nKey = lbl.getAttribute('data-i18n');
    const tabId = Object.keys(_SYS_SEC_MAP_FULL).find(k => _SYS_SEC_MAP_FULL[k] === i18nKey);
    if(!tabId) return;
    const nextLbl = allLabels[i+1];
    const nodes = [];
    let el = lbl.nextSibling;
    while(el && el !== nextLbl && !(el.classList?.contains('section-lbl'))) {
      nodes.push(el.cloneNode(true));
      el = el.nextSibling;
    }
    sections[tabId] = {label: lbl, nodes};
  });

  panel.innerHTML = `
    <div id="sys-shell" style="display:grid;grid-template-columns:180px 1fr;gap:0;flex:1;min-height:0;background:var(--s1);border:1px solid var(--bd);border-radius:12px;overflow:hidden">
      <div id="sys-sidebar" style="border-right:1px solid var(--bd);padding:8px 0;display:flex;flex-direction:column">
        ${_SYS_TABS.map((t,i)=>`${t.sep?'<div style="height:1px;background:var(--bd);margin:4px 8px"></div>':''}<button class="sys-side-btn${i===0?' active':''}" onclick="sysTab('${t.id}')" data-sys-tab="${t.id}"><span data-i18n="${t.i18n}">${t.label}</span></button>`).join('')}
      </div>
      <div id="sys-frame">
      <div id="sys-content-area" style="padding:20px;overflow-y:auto">
        ${_SYS_TABS.map((t,i)=>`<div id="sys-tab-${t.id}" style="display:${i===0?'block':'none'}"></div>`).join('')}
      </div>
      </div>
    </div>`;

  // Fill tab content — support merged sections
  _SYS_TABS.forEach(t => {
    const tab = document.getElementById(`sys-tab-${t.id}`);
    if(!tab) return;
    const mergedKeys = _SYS_MERGE[t.id];
    if(mergedKeys) {
      const rightList = _SYS_RIGHT[t.id];
      if(rightList){
        const grid = document.createElement('div');
        grid.className = 'sys-ops-grid' + (t.id === 'ops' ? '' : ' even');
        const left = document.createElement('div');
        const right = document.createElement('div');
        left.className = 'sys-ops-col';
        right.className = 'sys-ops-col';
        grid.append(left, right);
        const rightKeys = new Set(rightList);
        mergedKeys.forEach(i18nKey => {
          const sec = sections[Object.keys(_SYS_SEC_MAP_FULL).find(k=>_SYS_SEC_MAP_FULL[k]===i18nKey)];
          if(!sec) return;
          const col = rightKeys.has(i18nKey) ? right : left;
          col.appendChild(sec.label.cloneNode(true));
          sec.nodes.forEach(n=>col.appendChild(n));
        });
        tab.appendChild(grid);
      } else {
      mergedKeys.forEach(i18nKey => {
        const sec = sections[Object.keys(_SYS_SEC_MAP_FULL).find(k=>_SYS_SEC_MAP_FULL[k]===i18nKey)];
        if(!sec) return;
        tab.appendChild(sec.label.cloneNode(true));
        sec.nodes.forEach(n=>tab.appendChild(n));
      });
      }
    } else {
      const sec = sections[t.id];
      if(!sec) return;
      tab.appendChild(sec.label.cloneNode(true));
      sec.nodes.forEach(n=>tab.appendChild(n));
    }
  });

  sysTab('ops');
  applyLang();
}

function sysTab(id) {
  _SYS_TABS.forEach(t => {
    const tab = document.getElementById(`sys-tab-${t.id}`);
    const btn = document.querySelector(`button[onclick="sysTab('${t.id}')"]`);
    if(tab) tab.style.display = t.id===id ? 'block' : 'none';
    if(btn) btn.classList.toggle('active', t.id===id);
  });
}

/* ===== NETWORK MAP: globe + connection list (view only) ===== */
const NM = {
  data: null, status: {}, land: null, rot: [20, 25], zoom: 1, sel: null,
  run: false, raf: 0, last: 0, interact: 0, drag: null, pick: false, focus: null,
  cols: null, hits: [], timers: [], dlTimer: 0, auto: true, animPaused: false, animFreeze: 0,
  w: 0, h: 0, dpr: 1, ro: null, bound: {}, cid: "nm-canvas"
};
try{ NM.animPaused = localStorage.getItem("noema_globe_anim") === "0"; }catch(e){}
function nmSyncAnimBtn(){
  document.querySelectorAll(".nm-anim-btn").forEach(b => {
    b.classList.toggle("is-paused", !!NM.animPaused);
    b.textContent = NM.animPaused ? "▶" : "❚❚";
    b.setAttribute("aria-pressed", NM.animPaused ? "true" : "false");
  });
}
function nmToggleAnim(){
  NM.animPaused = !NM.animPaused;
  if(NM.animPaused) NM.animFreeze = performance.now();
  try{ localStorage.setItem("noema_globe_anim", NM.animPaused ? "0" : "1"); }catch(e){}
  nmSyncAnimBtn();
}

const NM_PALS = {
  /* both palettes are single-tone with a wide brightness range: near-black ocean, mid-tone land, bright arcs, almost white gateway */
  green: { name: "green", sphereIn: "rgba(36,77,100,.78)", sphereOut: "rgba(2,4,10,.98)", sphereStroke: "rgba(109,215,255,.45)", grat: "rgba(109,215,255,.09)",
    landFill: "rgba(61,173,220,.30)", landStroke: "rgba(109,215,255,.65)", up: "#6dd7ff", down: "#2b647a", unk: "#a6daf0", gateway: "#f2fcff", gwRing: "#6dd7ff",
    pulse: "#ffffff", labelBg: "rgba(3,5,12,.92)", labelBorder: "#2c596b", labelSel: "#6dd7ff", labelText: "#e6f8ff" },
  /* palette of the Noema 3D Print Card: one cyan-blue tone, states told apart by brightness */
  blue: { name: "blue", sphereIn: "rgba(24,82,140,.82)", sphereOut: "rgba(3,6,22,.98)", sphereStroke: "rgba(61,173,220,.5)", grat: "rgba(120,204,226,.10)",
    landFill: "rgba(27,92,150,.78)", landStroke: "rgba(120,204,226,.72)", up: "#3daddc", down: "#4e7988", unk: "#78cce2", gateway: "#eaf9ff", gwRing: "#00aeff",
    pulse: "#ffffff", labelBg: "rgba(3,8,28,.94)", labelBorder: "rgba(61,173,220,.45)", labelSel: "#3daddc", labelText: "#cfe8f5" }
};
function nmPalKey(){ return "blue"; }
NM.pal = NM_PALS[nmPalKey()];
function nmApplyLegend(){
  const set = (cls, col) => document.querySelectorAll(cls).forEach(e => { e.style.background = col; });
  set(".lg-up", NM.pal.up); set(".lg-down", NM.pal.down); set(".lg-home", NM.pal.gateway);
  document.querySelectorAll(".nm-pal-btn").forEach(b => { b.dataset.pal = NM.pal.name; });
}
function nmTogglePal(){
  const k = NM.pal.name === "green" ? "blue" : "green";
  try{ localStorage.setItem("noema-globe-pal", k); }catch(e){}
  NM.pal = NM_PALS[k]; nmApplyLegend();
}
function nmColors(){
  nmApplyLegend();
  const cs = getComputedStyle(document.documentElement), g = (n, d) => (cs.getPropertyValue(n).trim() || d);
  NM.cols = {
    teal: g("--teal", "#3daddc"), gr: g("--gr", "#3daddc"), rd: g("--rd", "#eaf9ff"), am: g("--am", "#a9dcf0"),
    mu: g("--mu", "#5586a9"), tx: g("--tx", "#d8edf5"), bd: g("--bd-hi", "#244b5a"), bg: g("--bg", "#04060c")
  };
}

/* --- land polygons from TopoJSON (vendor/land-110m.json) --- */
async function nmLoadLand(){
  if(NM.land) return;
  try{
    const topo = await fetch("vendor/land-110m.json").then(r => r.json());
    const [sx, sy] = topo.transform.scale, [tx, ty] = topo.transform.translate;
    const arcs = topo.arcs.map(a => { let x = 0, y = 0; return a.map(p => { x += p[0]; y += p[1]; return [x * sx + tx, y * sy + ty]; }); });
    const ring = idxs => { const out = []; idxs.forEach(i => { const a = i < 0 ? arcs[~i].toReversed() : arcs[i]; out.push(...(out.length ? a.slice(1) : a)); }); return out; };
    const rings = [];
    topo.objects.land.geometries.forEach(g => {
      const polys = g.type === "Polygon" ? [g.arcs] : g.arcs;
      polys.forEach(poly => poly.forEach(r => rings.push(ring(r))));
    });
    NM.land = rings;
  }catch(e){ NM.land = []; }
}

/* --- projection: orthographic, centred on NM.rot --- */
const NM_D2R = Math.PI / 180;
function nmProj(lon, lat, r){
  r = r || 1;
  const l0 = NM.rot[0] * NM_D2R, p0 = NM.rot[1] * NM_D2R, l = lon * NM_D2R, p = lat * NM_D2R, R = NM.R;
  const cp = Math.cos(p), c = Math.sin(p0) * Math.sin(p) + Math.cos(p0) * cp * Math.cos(l - l0);
  const x = cp * Math.sin(l - l0), y = Math.cos(p0) * Math.sin(p) - Math.sin(p0) * cp * Math.cos(l - l0);
  return { x: NM.cx + R * r * x, y: NM.cy - R * r * y, c: c, vis: (r * c >= 0) || (r * r * (1 - c * c) >= 1) };
}
function nmInvert(px, py){
  const R = NM.R, x = (px - NM.cx) / R, y = -(py - NM.cy) / R, rho = Math.hypot(x, y);
  if(rho > 1) return null;
  const c = Math.asin(rho), p0 = NM.rot[1] * NM_D2R, l0 = NM.rot[0] * NM_D2R;
  const lat = rho === 0 ? p0 : Math.asin(Math.cos(c) * Math.sin(p0) + y * Math.sin(c) * Math.cos(p0) / rho);
  const lon = l0 + Math.atan2(x * Math.sin(c), rho * Math.cos(p0) * Math.cos(c) - y * Math.sin(p0) * Math.sin(c));
  return [((lon / NM_D2R + 540) % 360) - 180, lat / NM_D2R];
}

/* --- great circle --- */
function nmVec(lon, lat){ const l = lon * NM_D2R, p = lat * NM_D2R; return [Math.cos(p) * Math.cos(l), Math.cos(p) * Math.sin(l), Math.sin(p)]; }
function nmGC(a, b){
  const u = nmVec(a.lon, a.lat), v = nmVec(b.lon, b.lat);
  const d = Math.acos(Math.max(-1, Math.min(1, u[0] * v[0] + u[1] * v[1] + u[2] * v[2]))), sd = Math.sin(d);
  return { d: d, at: t => {
    const k1 = sd < 1e-6 ? 1 - t : Math.sin((1 - t) * d) / sd, k2 = sd < 1e-6 ? t : Math.sin(t * d) / sd;
    const x = k1 * u[0] + k2 * v[0], y = k1 * u[1] + k2 * v[1], z = k1 * u[2] + k2 * v[2];
    return [Math.atan2(y, x) / NM_D2R, Math.atan2(z, Math.hypot(x, y)) / NM_D2R];
  } };
}

/* --- link state (config + rnstatus) --- */
function nmLinkState(l){
  if(!l.enabled) return "off";
  const s = NM.status[l.name];
  if(!s) return "unknown";
  return /^up/i.test(s.status) ? "up" : "down";
}
function nmStateColor(st){ const p = NM.pal; return st === "up" ? p.up : st === "down" ? p.down : st === "unknown" ? p.unk : NM.cols.mu; }

/* --- drawing --- */
function nmResize(){
  const cv = document.getElementById(NM.cid); if(!cv) return;
  const r = cv.getBoundingClientRect(); if(!r.width || !r.height) return;
  NM.dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = Math.round(r.width), h = Math.round(r.height);
  // a layout wobble of a pixel or two (cards above/beside re-rendering) must not clear the canvas or move the globe
  if(NM.w && cv.width && Math.abs(w - NM.w) < 3 && Math.abs(h - NM.h) < 3) return;
  cv.width = Math.round(w * NM.dpr); cv.height = Math.round(h * NM.dpr);
  NM.w = w; NM.h = h;
}
function nmRoundRect(ctx, x, y, w, h, r){
  ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}
function nmDraw(now){
  const cv = document.getElementById(NM.cid); if(!cv || !NM.w) return;
  const ctx = cv.getContext("2d"), C = NM.cols;
  const animT = NM.animPaused ? (NM.animFreeze || now) : now;
  ctx.setTransform(NM.dpr, 0, 0, NM.dpr, 0, 0); ctx.clearRect(0, 0, NM.w, NM.h);
  NM.cx = NM.w / 2; NM.cy = NM.h / 2; NM.R = Math.min(NM.w, NM.h) * 0.42 * NM.zoom;
  const R = NM.R;

  // sphere
  const g = ctx.createRadialGradient(NM.cx - R * 0.35, NM.cy - R * 0.4, R * 0.1, NM.cx, NM.cy, R);
  g.addColorStop(0, NM.pal.sphereIn); g.addColorStop(1, NM.pal.sphereOut);
  ctx.beginPath(); ctx.arc(NM.cx, NM.cy, R, 0, 6.2832); ctx.fillStyle = g; ctx.fill();
  ctx.strokeStyle = NM.pal.sphereStroke; ctx.lineWidth = 1; ctx.stroke();

  // graticule
  ctx.strokeStyle = NM.pal.grat; ctx.lineWidth = 1;
  for(let lon = -180; lon < 180; lon += 30){
    ctx.beginPath(); let pen = false;
    for(let lat = -90; lat <= 90; lat += 5){ const p = nmProj(lon, lat); if(p.c > 0){ pen ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y); pen = true; } else pen = false; }
    ctx.stroke();
  }
  for(let lat = -60; lat <= 60; lat += 30){
    ctx.beginPath(); let pen = false;
    for(let lon = -180; lon <= 180; lon += 5){ const p = nmProj(lon, lat); if(p.c > 0){ pen ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y); pen = true; } else pen = false; }
    ctx.stroke();
  }

  // land (clipped at the horizon)
  if(NM.land){
    ctx.fillStyle = NM.pal.landFill; ctx.strokeStyle = NM.pal.landStroke; ctx.lineWidth = 0.8;
    NM.land.forEach(ring => {
      const n = ring.length, P = new Array(n);
      let s0 = -1;
      for(let i = 0; i < n; i++){ const p = nmProj(ring[i][0], ring[i][1]); P[i] = p; if(s0 < 0 && p.c > 0) s0 = i; }
      if(s0 < 0) return;
      // clip to the visible hemisphere: cut each edge at the horizon and follow the horizon circle across hidden stretches
      const ang = q => Math.atan2(q[1] - NM.cy, q[0] - NM.cx);
      const out = []; let exitA = null;
      const hor = (a, b) => { let dd = b - a; while(dd > Math.PI) dd -= 6.2832; while(dd < -Math.PI) dd += 6.2832; const st = Math.max(1, Math.ceil(Math.abs(dd) / 0.1)); for(let k = 1; k < st; k++){ const t = a + dd * k / st; out.push([NM.cx + R * Math.cos(t), NM.cy + R * Math.sin(t)]); } };
      const cut = (a, b) => { const t = a.c / (a.c - b.c), x = ((a.x - NM.cx) + t * ((b.x - NM.cx) - (a.x - NM.cx))) / R, y = ((a.y - NM.cy) + t * ((b.y - NM.cy) - (a.y - NM.cy))) / R, m = Math.hypot(x, y) || 1; return [NM.cx + R * x / m, NM.cy + R * y / m]; };
      for(let k = 0; k < n; k++){
        const a = P[(s0 + k) % n], b = P[(s0 + k + 1) % n], av = a.c > 0, bv = b.c > 0;
        if(av) out.push([a.x, a.y]);
        if(av && !bv){ const e = cut(a, b); out.push(e); exitA = ang(e); }
        else if(!av && bv){ const e = cut(a, b); if(exitA !== null) hor(exitA, ang(e)); out.push(e); exitA = null; }
      }
      if(exitA !== null){ const f = out[0]; if(f) hor(exitA, ang(f)); }
      if(out.length < 3) return;
      ctx.beginPath(); ctx.moveTo(out[0][0], out[0][1]);
      for(let i = 1; i < out.length; i++) ctx.lineTo(out[i][0], out[i][1]);
      ctx.closePath(); ctx.fill(); ctx.stroke();
    });
  }

  const d = NM.data, o = d && d.origin;
  NM.hits = [];
  if(!d) return;
  const links = d.links.map((l, i) => ({ l: l, i: i, st: nmLinkState(l) })).filter(x => x.l.geo && x.st !== "off");
  const labels = [];

  if(o){
    links.forEach(x => {
      const A = { lon: o.lon, lat: o.lat }, B = x.l.geo, gc = nmGC(A, B), up = x.st === "up", sel = NM.sel === x.i;
      const col = nmStateColor(x.st), hgt = 0.06 + 0.2 * (gc.d / Math.PI), N = 56;
      ctx.beginPath(); let pen = false;
      for(let k = 0; k <= N; k++){
        const t = k / N, pt = gc.at(t), p = nmProj(pt[0], pt[1], 1 + hgt * Math.sin(Math.PI * t));
        if(p.vis){ pen ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y); pen = true; } else pen = false;
      }
      ctx.strokeStyle = col; ctx.globalAlpha = up ? (sel ? 1 : 0.88) : 0.6; ctx.lineWidth = sel ? 2.6 : 1.5;
      ctx.shadowColor = col; ctx.shadowBlur = up ? (sel ? 12 : 6) : 0;
      ctx.setLineDash(up ? [] : [4, 5]); ctx.stroke(); ctx.setLineDash([]); ctx.globalAlpha = 1; ctx.shadowBlur = 0;
      if(up){ // pulses travelling from the gateway to the peer
        for(let n = 0; n < 2; n++){
          const t = ((animT / 2600) + x.i * 0.173 + n * 0.5) % 1, pt = gc.at(t), p = nmProj(pt[0], pt[1], 1 + hgt * Math.sin(Math.PI * t));
          if(!p.vis) continue;
          ctx.beginPath(); ctx.arc(p.x, p.y, sel ? 3.2 : 2.4, 0, 6.2832); ctx.fillStyle = NM.pal.pulse; ctx.shadowColor = col; ctx.shadowBlur = 8; ctx.fill(); ctx.shadowBlur = 0;
        }
      }
    });
  }

  // peer markers
  links.forEach(x => {
    const p = nmProj(x.l.geo.lon, x.l.geo.lat); if(p.c <= 0) return;
    const col = nmStateColor(x.st), sel = NM.sel === x.i;
    ctx.beginPath(); ctx.arc(p.x, p.y, sel ? 5.5 : 3.8, 0, 6.2832);
    if(x.st === "down"){ ctx.fillStyle = C.bg; ctx.fill(); ctx.lineWidth = 2; ctx.strokeStyle = col; ctx.stroke(); }
    else { ctx.fillStyle = col; ctx.fill(); ctx.lineWidth = 1.5; ctx.strokeStyle = C.bg; ctx.stroke(); }
    NM.hits.push({ x: p.x, y: p.y, i: x.i });
    labels.push({ x: p.x, y: p.y, text: x.l.geo.city || x.l.geo.country || x.l.host, pri: sel ? 2 : 0 });
  });
  // gateway marker
  if(o){
    const p = nmProj(o.lon, o.lat);
    if(p.c > 0){
      const pulse = (animT / 1400) % 1;
      ctx.beginPath(); ctx.arc(p.x, p.y, 5 + pulse * 14, 0, 6.2832); ctx.strokeStyle = NM.pal.gwRing; ctx.globalAlpha = 0.5 * (1 - pulse); ctx.lineWidth = 1.5; ctx.stroke(); ctx.globalAlpha = 1;
      ctx.beginPath(); ctx.arc(p.x, p.y, 5.5, 0, 6.2832); ctx.fillStyle = NM.pal.gateway; ctx.fill(); ctx.lineWidth = 1.5; ctx.strokeStyle = C.bg; ctx.stroke();
      labels.push({ x: p.x, y: p.y, text: o.label || t("nm_home"), pri: 3 });
    }
  }

  // labels (greedy, no overlaps)
  ctx.font = "600 11px " + (getComputedStyle(document.body).getPropertyValue("--mono") || "monospace"); ctx.textBaseline = "middle";
  const placed = [];
  labels.sort((a, b) => b.pri - a.pri).forEach(lb => {
    const w = ctx.measureText(lb.text).width + 12, h = 18, bx = lb.x + 8, by = lb.y - 24;
    if(bx + w > NM.w - 4 || by < 4) return;
    if(placed.some(r => bx < r.x + r.w + 2 && bx + w > r.x - 2 && by < r.y + r.h + 2 && by + h > r.y - 2)) return;
    placed.push({ x: bx, y: by, w: w, h: h });
    nmRoundRect(ctx, bx, by, w, h, 6); ctx.fillStyle = NM.pal.labelBg; ctx.fill();
    ctx.strokeStyle = lb.pri >= 2 ? NM.pal.labelSel : NM.pal.labelBorder; ctx.lineWidth = 1; ctx.stroke();
    ctx.fillStyle = NM.pal.labelText; ctx.fillText(lb.text, bx + 6, by + h / 2 + 0.5);
  });
}

/* --- animation loop --- */
function nmFrame(ts){
  if(!NM.run) return;
  NM.raf = requestAnimationFrame(nmFrame);
  if(document.hidden || ts - NM.last < 28) return; // ~30 fps; the margin keeps it on every 2nd vsync (a hard 33 ms limit skipped to every 3rd frame and made it judder)
  const dt = Math.min((ts - NM.last) / 1000, 0.2); NM.last = ts;
  if(NM.focus){
    let dl = NM.focus[0] - NM.rot[0]; dl = ((dl + 540) % 360) - 180;
    const k = 1 - Math.exp(-dt * 4);
    NM.rot[0] += dl * k; NM.rot[1] += (NM.focus[1] - NM.rot[1]) * k;
    if(Math.abs(dl) < 0.3 && Math.abs(NM.focus[1] - NM.rot[1]) < 0.3) NM.focus = null;
  } else if(!NM.animPaused && NM.auto && !NM.drag && NM.sel === null && !NM.pick && ts - NM.interact > 8000){
    NM.rot[0] += dt * 5;
  }
  NM.rot[0] = ((NM.rot[0] + 540) % 360) - 180;
  nmDraw(ts);
}

/* --- interaction --- */
function nmBind(){
  ["nm-canvas", "nm-canvas-home"].forEach(nmBindCanvas);
  const list = document.getElementById("nm-list");
  if(list && !NM.bound.list){ NM.bound.list = true; list.addEventListener("click", e => { const it = e.target.closest(".nm-item"); if(it) nmSelect(parseInt(it.dataset.i, 10)); }); }
}
function nmBindCanvas(id){
  const cv = document.getElementById(id); if(!cv || NM.bound[id]) return; NM.bound[id] = true;
  cv.addEventListener("pointerdown", e => { cv.setPointerCapture(e.pointerId); NM.drag = { x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY }; NM.focus = null; NM.interact = performance.now(); });
  cv.addEventListener("pointermove", e => {
    if(!NM.drag) return;
    const dx = e.clientX - NM.drag.x, dy = e.clientY - NM.drag.y; NM.drag.x = e.clientX; NM.drag.y = e.clientY;
    NM.rot[0] -= dx / NM.R * 57.3; NM.rot[1] = Math.max(-85, Math.min(85, NM.rot[1] + dy / NM.R * 57.3)); NM.interact = performance.now();
  });
  const up = e => {
    if(!NM.drag) return;
    const moved = Math.hypot(e.clientX - NM.drag.sx, e.clientY - NM.drag.sy); NM.drag = null;
    if(moved > 4) return;
    const r = cv.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top;
    if(NM.pick){ const ll = nmInvert(px, py); if(ll){ document.getElementById("nm-lat").value = ll[1].toFixed(3); document.getElementById("nm-lon").value = ll[0].toFixed(3); NM.pick = false; nmRenderOrigin(); } return; }
    let best = null, bd = 16; NM.hits.forEach(h => { const d = Math.hypot(h.x - px, h.y - py); if(d < bd){ bd = d; best = h; } });
    if(best) nmSelect(best.i); else if(NM.sel !== null) nmSelect(null);
  };
  cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", () => { NM.drag = null; });
  cv.addEventListener("wheel", e => { e.preventDefault(); NM.zoom = Math.max(0.7, Math.min(2.6, NM.zoom * Math.exp(-e.deltaY * 0.0015))); NM.interact = performance.now(); }, { passive: false });
  if(window.ResizeObserver){ NM.ro = NM.ro || new ResizeObserver(nmResize); NM.ro.observe(cv.parentElement); }
}

function nmSelect(i){
  NM.sel = (i === null || NM.sel === i) ? null : i;
  if(NM.sel !== null){ const l = NM.data.links[NM.sel]; if(l && l.geo) NM.focus = [l.geo.lon, Math.max(-70, Math.min(70, l.geo.lat))]; }
  NM.interact = performance.now(); nmRenderList();
}

/* --- data --- */
async function nmFetchData(){
  try{
    const d = await fetch(API + "/api/netmap/data").then(r => r.json());
    const first = !NM.data; NM.data = d;
    if(first && d.origin){ NM.rot = [d.origin.lon, Math.max(-60, Math.min(60, d.origin.lat))]; }
    nmRenderAll();
  }catch(e){}
}
async function nmFetchStatus(){
  try{
    const d = await fetch(API + "/api/rnstatus").then(r => r.json()), map = {};
    (d.interfaces || []).forEach(it => {
      const m = /\[(.*)\]/.exec(it.name || ""); if(!m) return;
      const nm = m[1].replace(/\/[^\/]*:\d+$/, "").trim(), f = it.fields || {}, tx = /↑\s*([\d.]+\s*[A-Za-z]+)/.exec(f.Traffic || "");
      map[nm] = { status: f.Status || "", tx: tx ? tx[1] : "" };
    });
    NM.status = map; nmRenderList();
  }catch(e){}
}

/* --- side panel --- */
function nmReason(r){ return t("nm_reason_" + r) || r; }
function nmRenderList(){
  const box = document.getElementById("nm-list"); if(!box || !NM.data) return;
  const links = NM.data.links;
  if(!links.length){ box.innerHTML = `<div class="nm-card" style="color:var(--mu)">${esc(t("nm_no_links"))}</div>`; return; }
  const order = { up: 0, unknown: 1, down: 2, off: 3 };
  const rows = links.map((l, i) => ({ l: l, i: i, st: nmLinkState(l) })).sort((a, b) => order[a.st] - order[b.st] || a.l.name.localeCompare(b.l.name));
  box.innerHTML = rows.map(({ l, i, st }) => {
    const col = nmStateColor(st), place = l.geo ? [l.geo.city, l.geo.country].filter(Boolean).join(", ") : nmReason(l.reason);
    const stat = NM.status[l.name], tx = stat && stat.tx ? ` · ↑${esc(stat.tx)}` : "";
    return `<div class="nm-item${NM.sel === i ? " sel" : ""}${st === "off" ? " off" : ""}" data-i="${i}">
      <span class="nm-dot" style="background:${col}"></span>
      <div style="min-width:0;flex:1">
        <div class="nm-name">${esc(l.name)} <span class="nm-st" style="color:${col}">${esc(t("nm_st_" + st))}</span></div>
        <div class="nm-sub">${esc(place || "—")}</div>
        <div class="nm-sub nm-mono">${esc(l.host)}${l.port ? ":" + l.port : ""}${l.ip && l.ip !== l.host ? " · " + esc(l.ip) : ""}${tx}</div>
      </div></div>`;
  }).join("");
}
function nmRenderOrigin(){
  const box = document.getElementById("nm-origin"); if(!box || !NM.data) return;
  const o = NM.data.origin, editing = box.dataset.edit === "1" || !o;
  if(!editing){
    box.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;gap:8px"><span>📍 <b>${esc(o.label || t("nm_home"))}</b> <span class="nm-sub nm-mono">${o.lat}, ${o.lon}</span></span><button class="sys-btn" onclick="nmEditOrigin(true)">${esc(t("nm_change"))}</button></div>`;
    return;
  }
  const keep = id => { const e = document.getElementById(id); return e ? e.value : null; };
  const lat = keep("nm-lat"), lon = keep("nm-lon"), lab = keep("nm-label");
  box.innerHTML = `${o ? "" : `<div class="nm-sub" style="margin-bottom:6px">${esc(t("nm_origin_hint"))}</div>`}
    <div class="nm-form">
      <input class="nm-in" id="nm-lat" placeholder="${esc(t("nm_lat"))}" inputmode="decimal" value="${esc(lat !== null ? lat : (o ? o.lat : ""))}">
      <input class="nm-in" id="nm-lon" placeholder="${esc(t("nm_lon"))}" inputmode="decimal" value="${esc(lon !== null ? lon : (o ? o.lon : ""))}">
      <input class="nm-in" id="nm-label" placeholder="${esc(t("nm_label"))}" maxlength="40" value="${esc(lab !== null ? lab : (o ? o.label : ""))}">
    </div>
    <div style="display:flex;gap:6px;margin-top:6px;flex-wrap:wrap">
      <button class="sys-btn teal" onclick="nmSaveOrigin()">${esc(t("nm_save"))}</button>
      ${o ? `<button class="sys-btn" onclick="nmEditOrigin(false)">${esc(t("btn_cancel"))}</button>` : ""}
    </div><div class="nm-sub" style="margin-top:6px">${esc(t("nm_origin_tip"))}</div><div class="nm-sub" id="nm-origin-msg" style="margin-top:4px"></div>`;
}
function nmEditOrigin(on){ const b = document.getElementById("nm-origin"); b.dataset.edit = on ? "1" : "0"; NM.pick = false; nmRenderOrigin(); }
async function nmSaveOrigin(){
  const body = { lat: document.getElementById("nm-lat").value.replace(",", "."), lon: document.getElementById("nm-lon").value.replace(",", "."), label: document.getElementById("nm-label").value };
  const msg = document.getElementById("nm-origin-msg");
  try{
    const r = await fetch(API + "/api/netmap/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }), d = await r.json();
    if(!d.ok){ msg.style.color = "var(--rd)"; msg.textContent = d.error || "error"; return; }
    NM.pick = false; document.getElementById("nm-origin").dataset.edit = "0"; NM.data.origin = d.origin; NM.focus = [d.origin.lon, d.origin.lat]; nmRenderAll();
  }catch(e){ msg.style.color = "var(--rd)"; msg.textContent = String(e); }
}
function nmRenderDb(){
  const box = document.getElementById("nm-db"); if(!box || !NM.data) return;
  const db = NM.data.db, dl = db.download || {};
  let h = "";
  if(!db.lib){ h = `<div style="color:var(--am)">${esc(t("nm_db_nolib"))}</div>`; }
  else if(dl.state === "running"){
    const pct = dl.total ? Math.min(100, Math.round(dl.done * 100 / dl.total)) : 0;
    h = `<div>${esc(t("nm_db_progress"))} ${dl.total ? pct + "%" : Math.round(dl.done / 1048576) + " MB"}</div><div class="nm-bar"><div style="width:${pct}%"></div></div>`; nmPollDb();
  } else if(!db.present){
    h = `<div style="color:var(--am)">${esc(t("nm_db_missing"))}</div><div class="nm-sub" style="margin-top:4px">${esc(t("nm_db_hint"))}</div><div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px"><button class="sys-btn teal" onclick="document.getElementById('nm-file').click()">${esc(t("nm_db_upload"))}</button><button class="sys-btn" onclick="nmDbDownload()">${esc(t("nm_db_download"))}</button></div>`;
    if(dl.state === "error") h += `<div style="color:var(--rd);margin-top:4px">${esc(dl.message)}</div>`;
  } else {
    const dt = new Date(db.date * 1000).toLocaleDateString();
    h = `<div style="display:flex;justify-content:space-between;align-items:center;gap:8px"><span class="nm-sub">${esc(t("nm_db_ok").replace("{date}", dt))}</span><span style="display:flex;gap:6px"><button class="sys-btn" onclick="document.getElementById('nm-file').click()">${esc(t("nm_db_upload"))}</button></span></div>`;
    if(dl.state === "error") h += `<div style="color:var(--rd);margin-top:4px">${esc(dl.message)}</div>`;
  }
  box.innerHTML = h + `<input type="file" id="nm-file" accept=".gz,.mmdb,.bin" style="display:none" onchange="nmDbUpload(this)"><div class="nm-sub" id="nm-up-msg" style="margin-top:4px"></div>`;
}
async function nmDbUpload(inp){
  const f = inp.files && inp.files[0]; if(!f) return;
  const msg = document.getElementById("nm-up-msg"); msg.style.color = "var(--mu)"; msg.textContent = t("nm_db_uploading");
  const fd = new FormData(); fd.append("file", f);
  try{
    const r = await fetch(API + "/api/netmap/db/upload", { method: "POST", body: fd }), d = await r.json();
    if(!d.ok){ msg.style.color = "var(--rd)"; msg.textContent = d.error || "error"; return; }
    await nmFetchData();
  }catch(e){ msg.style.color = "var(--rd)"; msg.textContent = String(e); }
}
function nmPollDb(){
  if(NM.dlTimer) return;
  NM.dlTimer = setInterval(async () => {
    try{
      const db = await fetch(API + "/api/netmap/db").then(r => r.json()); if(NM.data) NM.data.db = db; nmRenderDb();
      if(!db.download || db.download.state !== "running"){ clearInterval(NM.dlTimer); NM.dlTimer = 0; nmFetchData(); }
    }catch(e){}
  }, 1500);
}
async function nmDbDownload(){
  try{ await fetch(API + "/api/netmap/db/download", { method: "POST" }); }catch(e){}
  if(NM.data){ NM.data.db.download = { state: "running", done: 0, total: 0 }; nmRenderDb(); }
  nmPollDb();
}
async function nmSettingsOpen(){ await new Promise(r => setTimeout(r, 300)); await nmFetchData(); }
function nmRenderHint(){
  const h = document.getElementById("nm-hint-home"); if(!h || !NM.data) return;
  const msg = !NM.data.origin ? t("nm_hint_origin") : (!NM.data.db.present ? t("nm_hint_db") : "");
  if(!msg){ h.style.display = "none"; return; }
  h.style.display = ""; h.innerHTML = `<span>${esc(msg)}</span><button class="sys-btn teal" onclick="nmGoMap()">${esc(t("nm_hint_open"))}</button>`;
}
function nmGoMap(){ const p = [...document.querySelectorAll(".hub-pill")].find(x => (x.getAttribute("onclick") || "").includes("nav('system'")); if(p) p.click(); setTimeout(() => { try{ sysTab("telegram"); }catch(e){} }, 400); }
function nmRenderAll(){ nmRenderDb(); nmRenderOrigin(); nmRenderList(); nmRenderHint(); }

/* --- lifecycle --- */
async function netmapOpen(which){
  NM.cid = which === "home" ? "nm-canvas-home" : "nm-canvas";
  nmColors(); nmBind(); nmResize(); nmSyncAnimBtn();
  await nmLoadLand();
  setTimeout(nmResize, 60);
  if(NM.run) return; NM.run = true; NM.last = 0; NM.raf = requestAnimationFrame(nmFrame);
  nmFetchData(); nmFetchStatus();
  NM.timers = [setInterval(() => { if(!document.hidden) nmFetchData(); }, 60000), setInterval(() => { if(!document.hidden) nmFetchStatus(); }, 60000), setInterval(() => { if(!document.hidden) loadAddressesPanel(); }, 120000)];
}
nmSyncAnimBtn();
/* diagnostics: localStorage.nm_debug=1 and reload; the console then lists main-thread stalls and the requests around them */
try{ if(localStorage.getItem("nm_debug")){
  const _f = window.fetch, _rq = []; window.fetch = function(u){ _rq.push([Math.round(performance.now()), String(u).split("?")[0]]); if(_rq.length > 60) _rq.shift(); return _f.apply(this, arguments); };
  if(window.PerformanceObserver) new PerformanceObserver(l => l.getEntries().forEach(e => { const t0 = e.startTime - 200, t1 = e.startTime + e.duration; console.warn("[nm] main thread blocked " + Math.round(e.duration) + " ms at " + Math.round(e.startTime), _rq.filter(r => r[0] >= t0 && r[0] <= t1).map(r => r[0] + " " + r[1]), JSON.stringify(e.attribution && e.attribution.map(a => a.containerType + ":" + (a.containerSrc || a.name)))); })).observe({ type: "longtask", buffered: true });
  let _lt = 0; const _tick = ts => { if(_lt && ts - _lt > 250) console.warn("[nm] frame gap " + Math.round(ts - _lt) + " ms at " + Math.round(ts), "NM.run=" + NM.run, "hidden=" + document.hidden); _lt = ts; requestAnimationFrame(_tick); }; requestAnimationFrame(_tick);
} }catch(e){}
function netmapClose(){
  NM.run = false; cancelAnimationFrame(NM.raf); NM.timers.forEach(clearInterval); NM.timers = [];
}
function netmapRelang(){ if(NM.data) nmRenderAll(); try{ loadServices(); }catch(e){} }
setTimeout(() => { const p = document.getElementById("panel-home"); if(p && p.classList.contains("active")){ netmapOpen("home"); loadAddressesPanel(); } }, 0);

