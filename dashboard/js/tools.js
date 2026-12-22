/* interface profiles: choose, check what changes, apply (config is backed up first), create and edit your own */
let _prof = {profiles: [], interfaces: [], active: null}, _profSel = null, _profEdit = null, _profNotice = "";
async function _profPost(path, body){
  const r = await fetch(API + "/api/profiles" + path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body || {})});
  return r.json();
}
async function profLoad(){ try{ _prof = await fetch(API + "/api/profiles").then(r => r.json()); if(!_prof.profiles) _prof = {profiles: [], interfaces: [], active: null}; profRender(); }catch(e){} }
function _profList(a){ return a.length ? a.join(", ") : t("prof_none"); }
/* Built-in Home/Hike (and legacy Дом/Поход) follow the UI language; custom names stay as stored. */
function _profLabel(name){
  if(name === "Home" || name === "Дом") return t("prof_def_home");
  if(name === "Hike" || name === "Поход") return t("prof_def_hike");
  return name;
}
async function profRender(){
  const chips = document.getElementById("prof-chips"), box = document.getElementById("prof-detail"); if(!chips || !box) return;
  chips.innerHTML = _prof.profiles.map(p => '<button class="prof-chip' + (p.name === _profSel ? " sel" : "") + (p.name === _prof.active ? " act" : "") + '" onclick="profSelect(' + JSON.stringify(p.name).replace(/"/g, "&quot;") + ')">' + esc(_profLabel(p.name)) + '</button>').join("") + '<button class="prof-chip" onclick="profEditOpen(null)">' + esc(t("prof_new")) + '</button>';
  if(_profEdit){ box.innerHTML = _profEditHtml(); return; }
  if(!_profSel){ box.innerHTML = _profNotice; return; }
  let d; try{ d = await _profPost("/preview", {name: _profSel}); }catch(e){ return; }
  if(!d.ok){ box.innerHTML = '<div class="dg-a">' + esc(t("prof_err").replace("{e}", d.error || "")) + '</div>'; return; }
  const on = d.changes.filter(c => c.to).map(c => c.name), off = d.changes.filter(c => !c.to).map(c => c.name);
  const nameJs = JSON.stringify(_profSel).replace(/"/g, "&quot;");
  const label = _profLabel(_profSel);
  box.innerHTML = '<div class="dg-a" style="margin:0 0 6px"><b style="color:var(--tx)">' + esc(t("prof_will").replace("{name}", label)) + '</b><br>' +
    (d.changes.length ? (on.length ? esc(t("prof_on").replace("{list}", _profList(on))) + '<br>' : '') + (off.length ? esc(t("prof_off").replace("{list}", _profList(off))) : '') : esc(t("prof_same"))) + '</div>' +
    '<div style="display:flex;gap:6px;flex-wrap:wrap">' + (d.changes.length ? '<button class="sys-btn teal" onclick="profApply()">' + esc(t("prof_apply")) + '</button>' : '') +
    '<button class="sys-btn" onclick="profEditOpen(' + nameJs + ')">' + esc(t("prof_edit")) + '</button><button class="sys-btn rd" onclick="profDelete()">' + esc(t("prof_delete")) + '</button></div><div id="prof-msg">' + _profNotice + '</div>';
}
function profSelect(n){ _profSel = _profSel === n ? null : n; _profEdit = null; _profNotice = ""; profRender(); }
async function profApply(){
  if(!(await uiConfirm({title:t("txt_confirm_title"), body:t("prof_confirm"), okLabel:t("prof_apply")}))) return;
  const d = await _profPost("/apply", {name: _profSel, confirm: true}), m = document.getElementById("prof-msg");
  if(!d.ok){ m.innerHTML = '<div class="dg-a">' + esc(t("prof_err").replace("{e}", d.error || "")) + '</div>'; return; }
  _profNotice = '<div class="dg-a" style="margin-top:6px">' + esc(t("prof_done").replace("{file}", d.backup ? d.backup.split("/").pop() : "—")) + '</div><button class="sys-btn teal" style="margin-top:6px" onclick="svcAction(\'dashboard\',\'restart\')">' + esc(t("prof_restart")) + '</button>';
  profLoad();
}
async function profDelete(){
  if(!(await uiConfirm({title:t("txt_confirm_title"), body:t("prof_del_confirm").replace("{name}", _profLabel(_profSel)), danger:true, okLabel:t("prof_delete")}))) return;
  await _profPost("/delete", {name: _profSel}); _profSel = null; profLoad();
}
function profEditOpen(name){ _profEdit = {name: name, isNew: name === null}; _profSel = name; profRender(); }
function _profEditHtml(){
  const cur = _profEdit.isNew ? _prof.interfaces.filter(i => i.enabled).map(i => i.name) : ((_prof.profiles.find(p => p.name === _profEdit.name) || {}).members || []);
  const shown = _profEdit.isNew ? (_profEdit.name || "") : _profLabel(_profEdit.name || "");
  return '<div class="dg-a" style="margin:0">' + esc(t("prof_name")) + '</div><input class="prof-in" id="prof-name" maxlength="40" value="' + esc(shown) + '"' + (_profEdit.isNew ? '' : ' disabled') + '>' +
    '<div class="dg-a" style="margin:0 0 4px">' + esc(t("prof_members")) + '</div>' +
    _prof.interfaces.map((i, k) => '<label class="prof-ck"><input type="checkbox" class="prof-m" value="' + esc(i.name) + '"' + (cur.includes(i.name) ? ' checked' : '') + '> ' + esc(i.name) + ' <span style="color:var(--mu);font-size:10px">' + esc(i.type || "") + '</span></label>').join("") +
    '<div style="display:flex;gap:6px;margin-top:8px"><button class="sys-btn teal" onclick="profSave()">' + esc(t("prof_save")) + '</button><button class="sys-btn" onclick="profEditClose()">' + esc(t("prof_cancel")) + '</button></div><div id="prof-msg"></div>';
}
function profEditClose(){ _profEdit = null; profRender(); }
async function profSave(){
  const name = _profEdit.isNew ? document.getElementById("prof-name").value.trim() : _profEdit.name;
  const members = [...document.querySelectorAll(".prof-m:checked")].map(x => x.value);
  const d = await _profPost("/save", {name: name, members: members});
  if(!d.ok){ document.getElementById("prof-msg").innerHTML = '<div class="dg-a">' + esc(t("prof_err").replace("{e}", d.error || "")) + '</div>'; return; }
  _profEdit = null; _profSel = name; await profLoad();
}

/* path request and probe for one address, only when the button is pressed (nothing is sent in the background) */
async function _reachPost(path, body, btnId){
  const btns = ["reach-path-btn", "reach-probe-btn"].map(i => document.getElementById(i)); btns.forEach(b => b && (b.disabled = true));
  try{ const r = await fetch(API + "/api/reach" + path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)}); return await r.json(); }
  catch(e){ return {ok: false, error: e.message}; }
  finally{ btns.forEach(b => b && (b.disabled = false)); }
}
function _reachSay(txt){ document.getElementById("reach-out").textContent = txt; }
async function reachPath(){
  const h = document.getElementById("rnpath-hash").textContent.trim();
  _reachSay(t("reach_wait_path"));
  const d = await _reachPost("/path", {hash: h, wait: 12});
  if(!d.ok){ _reachSay(t("prof_err").replace("{e}", d.error || "")); return; }
  if(!d.known){ _reachSay(t("reach_nopath").replace("{s}", d.waited)); return; }
  _showRnpath(h, true);          // the lines above show the same path as the answer
  _reachSay(t(d.requested ? "reach_found" : "reach_known").replace("{hops}", d.hops).replace("{s}", d.waited) + (d.interface ? "\n" + t("reach_via").replace("{i}", d.interface) : ""));
}
async function reachProbe(){
  const h = document.getElementById("rnpath-hash").textContent.trim();
  _reachSay(t("reach_wait_probe"));
  const d = await _reachPost("/probe", {hash: h, timeout: 15});
  if(!d.ok){ _reachSay(t("prof_err").replace("{e}", d.error || "")); return; }
  if(!d.delivered){ _reachSay(t("reach_probe_" + (d.error || "silent")) || t("reach_probe_silent")); return; }
  _reachSay(t("reach_probe_ok").replace("{ms}", d.rtt_ms).replace("{hops}", d.hops) + (d.rssi != null ? "  RSSI " + d.rssi + " dBm" : "") + (d.snr != null ? "  SNR " + d.snr + " dB" : ""));
}

/* port finder for RNode: asks the gateway which USB serial devices it sees; tap one to put it into the Port field */
async function portFind(inputId, boxId, auto){
  const box = document.getElementById(boxId), inp = document.getElementById(inputId); if(!box || !inp) return;
  let d; try{ d = await fetch(API + "/api/serial/ports").then(r => r.json()); }catch(e){ return; }
  const ports = d.ports || [];
  if(!ports.length){ box.innerHTML = auto ? "" : '<div class="dg-a" style="margin:6px 0 0">' + esc(t("pf_none")) + '</div>'; return; }
  const free = ports.filter(p => !p.in_config);
  const pick = free.length === 1 ? free[0] : (ports.length === 1 ? ports[0] : null);
  const val = p => p.stable || p.path;
  if(auto && pick && (!inp.value.trim() || /^\/dev\/tty(USB|ACM)\d+$/.test(inp.value.trim()))){
    inp.value = val(pick);
    box.innerHTML = '<div class="dg-a" style="margin:6px 0 0">' + esc(t("pf_auto").replace("{p}", val(pick))) + '</div>';
    return;
  }
  if(auto && !pick && ports.length > 1){ /* several: let the person choose */ }
  box.innerHTML = '<div class="dg-a" style="margin:6px 0 4px">' + esc(t("pf_found").replace("{n}", ports.length)) + '</div>' + ports.map(p =>
    '<div class="dg-i" style="cursor:pointer;margin-bottom:4px" onclick="portUse(\'' + inputId + '\',\'' + boxId + '\',\'' + esc(val(p)).replace(/'/g, "") + '\')">' +
      '<div class="dg-h" style="overflow-wrap:anywhere">' + esc(p.path) + (p.name ? ' <span style="color:var(--mu);font-weight:400;font-size:10px">' + esc(p.name) + '</span>' : '') + '</div>' +
      '<div class="dg-a" style="margin:0;overflow-wrap:anywhere">' + (p.stable ? esc(p.stable) + ' · ' + esc(t("pf_stable")) : '') + (p.in_config ? (p.stable ? ' · ' : '') + esc(t("pf_cfg").replace("{n}", p.in_config)) : '') + '</div></div>').join("");
}
function portUse(inputId, boxId, value){
  const inp = document.getElementById(inputId); if(inp) inp.value = value;
  const box = document.getElementById(boxId); if(box) box.innerHTML = '<div class="dg-a" style="margin:6px 0 0">' + esc(t("pf_auto").replace("{p}", value)) + '</div>';
}

/* interfaces announced by other nodes: a list to look at; Add writes one config entry (backup first) */
let _disc = null, _discNotice = "";
async function _discPost(path, body){
  const r = await fetch(API + "/api/discovered" + path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  return r.json();
}
function profToggle(force){
  const c = document.getElementById("prof-card"), b = document.getElementById("prof-toggle");
  if(!c) return;
  const open = typeof force === "boolean" ? force : (c.style.display === "none");
  c.style.display = open ? "block" : "none";
  if(b) b.classList.toggle("active", open);
  if(open) discToggle(false);
}
function discToggle(force){
  const c = document.getElementById("disc-card"), b = document.getElementById("disc-toggle");
  if(!c) return;
  const open = typeof force === "boolean" ? force : (c.style.display === "none");
  c.style.display = open ? "block" : "none";
  if(b) b.classList.toggle("active", open);
  if(open){ profToggle(false); discLoad(); }
}
async function discLoad(){
  try{ _disc = await fetch(API + "/api/discovered").then(r => r.json()); }catch(e){ _disc = null; }
  discRender();
}
function _discAgo(s){ return s < 3600 ? Math.max(1, Math.round(s / 60)) + " " + t("ago_min") : s < 86400 ? Math.round(s / 3600) + " " + t("ago_h") : Math.round(s / 86400) + " " + t("ago_d"); }
let _discQ = "", _discType = "all", _discNew = true, _discSort = "km";
function _discCat(i){
  if(/rnode|kiss|weave/i.test(i.type)) return "radio";
  if(/i2p/i.test(i.type)) return "i2p";
  return /\.onion$/i.test(i.host) ? "tor" : "tcp";
}
function _discHops(n){
  if((localStorage.getItem("noema-lang") || "en") === "ru"){ const a = n % 10, b = n % 100; return n + " " + (a === 1 && b !== 11 ? "хоп" : a >= 2 && a <= 4 && (b < 12 || b > 14) ? "хопа" : "хопов"); }
  return n + (n === 1 ? " hop" : " hops");
}
function _discShort(h){ return h.length > 36 ? h.slice(0, 14) + "…" + h.slice(-14) : h; }
function discSet(k, v){ if(k === "q") _discQ = v; if(k === "type") _discType = v; if(k === "new") _discNew = !_discNew; if(k === "sort") _discSort = v; if(k === "q") discList(); else discRender(); }
function discRender(){
  const b = document.getElementById("disc-body"); if(!b || b.style.display === "none") return;
  let h = '<div class="dg-a" style="margin:0 0 8px">' + esc(t("disc_hint")) + '</div>';
  if(!_disc || _disc.ok === false){ b.innerHTML = h; return; }
  if(!_disc.enabled) h += '<div class="dg-a" style="margin:0 0 8px">' + esc(t("disc_off")) + '</div><button class="sys-btn teal" onclick="discEnable()">' + esc(t("disc_on_btn")) + '</button>';
  else if(!_disc.items.length) h += '<div class="dg-a">' + esc(t("disc_empty")) + '</div>';
  if(_disc.items.length){
    h += '<input class="prof-in" id="disc-q" style="margin:0 0 6px" placeholder="' + esc(t("disc_search")) + '" value="' + esc(_discQ) + '" oninput="discSet(\'q\', this.value)">' +
      '<div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:6px">' +
      ["all", "tcp", "tor", "i2p", "radio"].map(k => '<button class="prof-chip' + (_discType === k ? " sel" : "") + '" onclick="discSet(\'type\', \'' + k + '\')">' + esc(t("disc_t_" + k)) + '</button>').join("") +
      '<button class="prof-chip' + (_discNew ? " sel" : "") + '" onclick="discSet(\'new\')">' + esc(t("disc_new")) + '</button>' +
      '<select onchange="discSet(\'sort\', this.value)">' + ["km", "hops", "age"].map(k => '<option value="' + k + '"' + (_discSort === k ? " selected" : "") + '>' + esc(t("disc_s_" + k)) + '</option>').join("") + '</select></div>' +
      '<div class="dg-a" id="disc-count" style="margin:0 0 6px"></div><div id="disc-list" style="max-height:40vh;overflow-y:auto;overscroll-behavior:contain"></div>';
  }
  b.innerHTML = h + '<div id="disc-msg">' + _discNotice + '</div>';
  _noemaEnhanceAllSelects(b);
  if(_disc.items.length) discList();
}
function discList(){
  const box = document.getElementById("disc-list"); if(!box) return;
  const q = _discQ.trim().toLowerCase(), all = _disc.items;
  const items = all.filter(i => (_discType === "all" || _discCat(i) === _discType) && !(_discNew && i.added) && (!q || (i.name + " " + i.host).toLowerCase().includes(q)));
  const big = 1e9, key = {km: i => i.km == null ? big : i.km, hops: i => i.hops == null ? big : i.hops, age: i => i.age}[_discSort];
  items.sort((a, b) => key(a) - key(b) || a.age - b.age);
  document.getElementById("disc-count").textContent = t("disc_count").replace("{n}", items.length).replace("{all}", all.length);
  box.innerHTML = items.map(i => {
    const where = i.type === "I2PInterface" ? i.host.slice(0, 16) + "…" : i.host ? _discShort(i.host) + (i.port ? ":" + i.port : "") : i.frequency ? (i.frequency / 1e6) + " MHz, SF" + i.sf + ", " + (i.bandwidth / 1000) + " kHz" : "";
    const act = i.added ? '<span class="dg-a" style="margin:0">' + esc(t("disc_added")) + '</span>' : i.addable ? '<button class="sys-btn teal" onclick="discAdd(\'' + i.id + '\')">' + esc(t("disc_add")) + '</button>' : '';
    return '<div class="dg-i" style="display:flex;align-items:center;gap:8px;justify-content:space-between"><div style="min-width:0"><div class="dg-h" style="overflow-wrap:anywhere">' + esc(i.name) + ' <span style="color:var(--mu);font-weight:400;font-size:10px">' + esc(i.type.replace("Interface", "")) + '</span></div>' +
      '<div class="dg-a" style="margin:0;overflow-wrap:anywhere">' + esc(where) + (where ? ' · ' : '') + esc(t("disc_st_" + i.status)) + (i.hops != null ? ' · ' + esc(_discHops(i.hops)) : '') + ' · ' + esc(t("disc_ago").replace("{t}", _discAgo(i.age))) +
      (i.lat != null && i.lon != null ? ' · ' + i.lat.toFixed(3) + ', ' + i.lon.toFixed(3) + (i.km != null ? ' <b style="color:var(--teal);font-weight:600">' + i.km + ' ' + esc(t("disc_km")) + '</b>' : '') : '') +
      (i.protected ? ' · ' + esc(t("disc_prot")) : '') + (!i.addable && !i.host ? ' · ' + esc(t("disc_radio")) : '') + '</div></div>' + act + '</div>';
  }).join("");
}
async function discEnable(){
  if(!(await uiConfirm({title:t("txt_confirm_title"), body:t("prof_confirm")}))) return;
  const d = await _discPost("/enable", {confirm: true});
  _discNotice = d.ok ? '<div class="dg-a" style="margin-top:6px">' + esc(t("disc_enabled_done").replace("{file}", d.backup ? d.backup.split("/").pop() : "—")) + '</div><button class="sys-btn teal" style="margin-top:6px" onclick="svcAction(\'dashboard\',\'restart\')">' + esc(t("prof_restart")) + '</button>' : '<div class="dg-a">' + esc(t("prof_err").replace("{e}", d.error || "")) + '</div>';
  discLoad();
}
async function discAdd(id){
  const it = (_disc.items || []).find(x => x.id === id); if(!it) return;
  if(!(await uiConfirm({title:t("txt_confirm_title"), body:t("disc_confirm").replace("{name}", it.name), okLabel:t("disc_add")}))) return;
  const d = await _discPost("/add", {id: id, confirm: true});
  _discNotice = d.ok ? '<div class="dg-a" style="margin-top:6px">' + esc(t("disc_done").replace("{name}", d.name).replace("{file}", d.backup.split("/").pop())) + '</div><button class="sys-btn teal" style="margin-top:6px" onclick="svcAction(\'dashboard\',\'restart\')">' + esc(t("prof_restart")) + '</button>' : '<div class="dg-a">' + esc(t("prof_err").replace("{e}", d.error || "")) + '</div>';
  discLoad();
}

/* interface diagnostics: a small button in the page bar that appears only when something is wrong */
let _diag = [];
function diagShort(n){        // "TCPInterface[norilsk/host:4242]" -> "norilsk (host:4242)"
  const m = /^[A-Za-z]+\[([^\]]*)\]$/.exec(n || ""); if(!m) return n || "";
  const p = m[1].split("/"); return p.length > 1 ? p[0] + " (" + p.slice(1).join("/") + ")" : p[0];
}
function _diagItemKey(i){ return (i.kind||"") + ":" + (i.iface||"") + ":" + (i.count??""); }
function _diagDismissedSet(){
  try{ return new Set(JSON.parse(localStorage.getItem("noema_diag_dismissed") || "[]")); }catch(e){ return new Set(); }
}
function _diagActive(){
  const dis = _diagDismissedSet();
  return (_diag || []).filter(i => !dis.has(_diagItemKey(i)));
}
function diagDismiss(key, ev){
  if(ev) ev.stopPropagation();
  const dis = _diagDismissedSet();
  if(key === "*"){ _diagActive().forEach(i => dis.add(_diagItemKey(i))); }
  else if(key){ dis.add(key); }
  try{ localStorage.setItem("noema_diag_dismissed", JSON.stringify([...dis].slice(-60))); }catch(e){}
  diagRender();
  if(typeof _updateTopTicker === "function") _updateTopTicker();
}
function diagRender(){
  const btn = document.getElementById("diag-btn"), panel = document.getElementById("diag-panel"); if(!btn || !panel) return;
  const active = _diagActive();
  btn.style.display = active.length ? "" : "none"; document.getElementById("diag-n").textContent = active.length;
  btn.classList.toggle("err", active.some(i => i.level === "error"));
  btn.classList.toggle("blink", active.length > 0 && _diagSig() !== _diagSeen());
  panel.innerHTML = '<div class="dg-t">' + esc(t("diag_title")) + '</div>' + (active.length ? active.map(i => {
    const why = t("diag_why_" + (i.detail || "other")) || "";
    const net = /^(TCP|Backbone|I2P)/i.test(i.iface || "");               // a network hub has no cable: other advice
    const key = i.kind === "down" && net ? "down_net" : i.kind;
    const head = t("diag_" + key).replace("{name}", diagShort(i.iface)).replace("{n}", i.count).replace("{why}", why);
    const dk = _diagItemKey(i).replace(/'/g, "\\'");
    return '<div class="dg-i' + (i.level === "error" ? " err" : "") + '" style="position:relative;padding-right:24px"><button type="button" onclick="diagDismiss(\'' + dk + '\',event)" title="Dismiss" style="position:absolute;top:4px;right:6px;background:none;border:0;color:var(--mu);cursor:pointer;font-size:14px;line-height:1;padding:2px">×</button><div class="dg-h">' + esc(head) + '</div><div class="dg-a">' + esc(t("diag_" + key + "_a")) + '</div></div>';
  }).join("") : '<div class="dg-a">' + esc(t("diag_ok")) + '</div>');
}
function _diagSig(){ return _diagActive().map(i => i.kind + ":" + i.iface).sort().join("|"); }
function _diagSeen(){ try{ return localStorage.getItem("noema_diag_seen") || ""; }catch(e){ return ""; } }
function diagToggle(){
  const p = document.getElementById("diag-panel"), b = document.getElementById("diag-btn");
  if(p.style.display === "none"){
    const r = b.getBoundingClientRect(); p.style.left = Math.max(8, r.left) + "px"; p.style.top = (r.bottom + 8) + "px"; p.style.right = "auto";
    p.style.display = "block";
    try{ localStorage.setItem("noema_diag_seen", _diagSig()); }catch(e){}     // seen: it stops blinking until the problems change
    b.classList.remove("blink");
  } else p.style.display = "none";
}
async function diagLoad(){
  try{ const d = await fetch(API + "/api/diag/interfaces").then(r => r.json()); _diag = d.issues || []; diagRender(); }catch(e){}
}
document.addEventListener("click", e => { const p = document.getElementById("diag-panel"); if(p && p.style.display !== "none" && !e.target.closest("#diag-panel") && !e.target.closest("#diag-btn")) p.style.display = "none"; });
setTimeout(diagLoad, 3000); setInterval(diagLoad, 60000);

/* === NOEMA Voice UI === */
const VOICE_PROFILES_FALLBACK = ["opus-high","opus-med","opus-low","c2-3200","c2-2400","c2-1200","c2-700","music-low","music-med","music-high"];
function voiceProfileLabel(p){
  const key = "vp_" + String(p || "").replace(/-/g, "_");
  const label = t(key);
  return (label && label !== key) ? label : p;
}
function voiceFillProfiles(profiles){
  const list = (Array.isArray(profiles) && profiles.length) ? profiles : VOICE_PROFILES_FALLBACK;
  const hidden = document.getElementById("voice-room-profile");
  const menu = document.getElementById("voice-profile-menu");
  if(!hidden || !menu) return;
  const cur = hidden.value || "opus-med";
  menu.innerHTML = list.map(p=>{
    const active = p === cur ? " active" : "";
    return `<button type="button" class="voice-profile-item${active}" role="option" data-profile="${esc(p)}" onclick="voicePickProfile(this.getAttribute('data-profile'))"><span class="vp-title">${esc(voiceProfileLabel(p))}</span><span class="vp-code">${esc(p)}</span></button>`;
  }).join("");
  hidden.dataset.filled = "1";
}
function voicePickProfile(p){
  const hidden = document.getElementById("voice-room-profile");
  const menu = document.getElementById("voice-profile-menu");
  if(hidden) hidden.value = p;
  if(menu){
    menu.querySelectorAll(".voice-profile-item").forEach(el=>{
      el.classList.toggle("active", el.getAttribute("data-profile") === p);
    });
  }
}
function voiceOpenCreateModal(){
  voiceFillProfiles(window._voiceProfiles || VOICE_PROFILES_FALLBACK);
  const m = document.getElementById("voice-create-modal");
  if(m) m.style.display = "flex";
  const name = document.getElementById("voice-room-name");
  if(name) setTimeout(()=>name.focus(), 30);
}
function voiceCloseCreateModal(){
  closeModal("voice-create-modal");
}
async function loadVoicePanel(){
  try{
    const d = await fetch(API+"/api/voice/status").then(r=>r.json());
    const st = document.getElementById("voice-status");
    const ad = document.getElementById("voice-addr");
    const di = document.getElementById("voice-dialin");
    if(st) st.textContent = d.active ? "active" : "inactive";
    const room = d.room_destination || d.address || "";
    const dial = d.dialin || "";
    window._voiceAddr = room;
    window._voiceDialin = dial;
    if(ad) ad.textContent = room || "—";
    if(di) di.textContent = dial || "—";
    if(Array.isArray(d.profiles) && d.profiles.length) window._voiceProfiles = d.profiles;
    window._voiceRooms = d.rooms || [];
    voiceFillProfiles(window._voiceProfiles || d.profiles);
    voiceRenderLocal(d.local || null);
    voiceRenderDialin(d.dialin_call || null);
    voiceRenderRooms(d.rooms || []);
    voiceVolLoad();
    voiceBtRefresh();
    loadRadioPanel();
    try{ if(window.Notification && Notification.permission === "default") Notification.requestPermission(); }catch(e){}
  }catch(e){
    const st = document.getElementById("voice-status");
    if(st) st.textContent = "error";
  }
}
function voiceRenderLocal(local){
  window._voiceLocal = local || null;
  const box = document.getElementById("voice-local-box");
  const roomEl = document.getElementById("voice-local-room");
  const destEl = document.getElementById("voice-local-dest");
  const titleEl = document.getElementById("voice-local-title");
  if(!box) return;
  if(local && local.running){
    box.style.display = "block";
    if(roomEl) roomEl.textContent = local.room || "—";
    if(destEl) destEl.textContent = local.destination || "";
    if(titleEl) titleEl.textContent = local.remote ? t("txt_voice_local_remote") : t("txt_voice_local_on");
  }else{
    box.style.display = "none";
  }
}
function voiceCallKey(d){
  if(!d) return "";
  const kind = d.kind || "phone";
  if(d.active && (d.active.caller || d.active.label)) return kind+":a:"+(d.active.caller||d.active.label);
  if(d.peers && d.peers.length) return kind+":g:"+(d.peers[d.peers.length-1].caller||d.peers[d.peers.length-1].label||"");
  if(d.pending && d.pending.length) return kind+":p:"+d.pending[d.pending.length-1];
  if(d.alerting) return kind+":r";
  return "";
}
function voiceCallWaitText(d){
  const room = (d && d.room) || "Talk";
  if(d && d.kind === "gateway"){
    let who = (d.peers && d.peers.length && (d.peers[d.peers.length-1].label || d.peers[d.peers.length-1].name || d.peers[d.peers.length-1].caller)) || "";
    who = String(who).replace(/^\[[0-9:\-\s.,]+\]\s*/g, "").trim();
    if(/^gateway$/i.test(who) || !who) who = "";
    return t("txt_voice_call_waiting_gw").replace("{room}", room) + (who ? (" · "+who.slice(0,16)) : "");
  }
  return t("txt_voice_call_waiting").replace("{room}", room)
    + (d && d.pending && d.pending.length ? (" · "+String(d.pending[d.pending.length-1]).slice(0,12)) : "");
}
function voiceNotifyCall(d){
  const key = voiceCallKey(d);
  const isNew = key && key !== window._voiceCallNotified;
  if(!key) return;
  if(isNew) window._voiceCallNotified = key;
  const room = d.room || "Talk";
  const body = d.active && !d.alerting
    ? t("txt_voice_call_connected").replace("{room}", room).replace("{caller}", d.active.caller || d.active.label || "?")
    : voiceCallWaitText(d);
  if(isNew){
    try{
      if(window.Notification && Notification.permission === "granted"){
        new Notification(t("txt_voice_call_in"), {body, tag:"noema-voice-call", requireInteraction:true});
      }else if(window.Notification && Notification.permission !== "denied"){
        Notification.requestPermission();
      }
    }catch(e){}
    try{ if(navigator.vibrate) navigator.vibrate([300,120,300,120,300]); }catch(e){}
  }
  // Browser beep only while unanswered
  if(!d.alerting || d.active) return;
  const now = Date.now();
  if(!window._voiceCallBeepAt || now - window._voiceCallBeepAt > 4000){
    window._voiceCallBeepAt = now;
    try{ if(typeof chatPlaySound === "function") chatPlaySound(); }catch(e){}
  }
}
function voiceRenderDialin(d){
  // Server says ringing again → drop local "answered" latch (else no banner until F5)
  if(d && d.alerting && !d.active){
    window._voiceAnsweredUntil = 0;
    window._voiceAnsweredCaller = "";
    if(window._voiceCallNotified === "answered" || window._voiceCallNotified === "rejected"){
      window._voiceCallNotified = "";
    }
    window._voiceCallBeepAt = 0;
  }else if(d && window._voiceAnsweredUntil && Date.now() < window._voiceAnsweredUntil){
    // After Answer — force silent UI only while server is NOT alerting a new ring
    const ac = String(window._voiceAnsweredCaller || "");
    d = Object.assign({}, d, {
      alerting: false,
      active: d.active || {caller: ac, label: ac || "phone", kind: "phone"},
      pending: [],
    });
  }
  // Call ended — drop local answered latch
  if(d && !d.alerting && !d.active && !(d.pending&&d.pending.length) && !(d.peers&&d.peers.length)){
    window._voiceAnsweredUntil = 0;
    window._voiceAnsweredCaller = "";
    if(window._voiceCallNotified === "answered" || window._voiceCallNotified === "rejected"){
      window._voiceCallNotified = "";
    }
  }
  window._voiceDialinCall = d || null;
  const box = document.getElementById("voice-call-box");
  const title = document.getElementById("voice-call-title");
  const detail = document.getElementById("voice-call-detail");
  if(!box) return;
  // After Reject — ignore server lag that re-shows the same ring
  if(window._voiceCallSuppressUntil && Date.now() < window._voiceCallSuppressUntil){
    box.style.display = "none";
    return;
  }
  // Ring UI only while unanswered — hide as soon as we're in the call
  const show = !!(d && d.alerting && !d.active);
  box.style.display = show ? "block" : "none";
  if(!show){ window._voiceDialinCall = d || null; return; }
  const room = d.room || "Talk";
  if(title) title.textContent = (d.alerting || !d.active) ? t("txt_voice_call_in") : t("txt_voice_call_active");
  if(detail){
    detail.textContent = (!d.alerting && d.active)
      ? t("txt_voice_call_connected").replace("{room}", room).replace("{caller}", d.active.caller || d.active.label || "?")
      : voiceCallWaitText(d);
  }
  voiceNotifyCall(d);
}
async function voiceDialinPoll(){
  try{
    if(window._voiceCallSuppressUntil && Date.now() < window._voiceCallSuppressUntil){
      const box = document.getElementById("voice-call-box");
      if(box) box.style.display = "none";
      return;
    }
    const d = await fetch(API+"/api/voice/dialin").then(r=>r.json());
    voiceRenderDialin(d);
  }catch(e){}
}
function voiceCallCallerId(){
  const d = window._voiceDialinCall || {};
  if(d.pending && d.pending.length) return String(d.pending[d.pending.length-1]);
  if(d.peers && d.peers.length){
    const p = d.peers[d.peers.length-1];
    return String(p.caller || p.key || p.label || "");
  }
  if(d.active) return String(d.active.caller || d.active.key || d.active.label || "");
  return "";
}
async function voiceDialinAnswer(){
  // Hide ring UI immediately — backend latch may lag one poll
  try{
    const box = document.getElementById("voice-call-box");
    if(box) box.style.display = "none";
    window._voiceCallNotified = "answered";
    window._voiceCallBeepAt = Date.now() + 600000;
    window._voiceAnsweredUntil = Date.now() + 180000; // 3 min max — new ring from server clears sooner
    window._voiceAnsweredCaller = voiceCallCallerId();
  }catch(e){}
  try{
    const caller = voiceCallCallerId();
    const r = await fetch(API+"/api/voice/dialin/answer",{
      method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({caller, room: (window._voiceDialinCall&&window._voiceDialinCall.room)||"Talk"})
    });
    const d = await r.json().catch(()=>({}));
    if(!r.ok || !d.ok){ toast((d && d.error) || ("HTTP "+r.status), false); return; }
    toast(t("toast_voice_call_answered"));
    voiceRenderDialin({alerting:false, active:d.dialin&&d.dialin.active||{caller}, pending:[], peers:[], kind:"phone"});
    loadVoicePanel();
  }catch(e){ toast(String(e.message||e), false); }
}
async function voiceDialinReject(){
  // Hide immediately and keep hidden — journal/server lag must not re-open banner
  try{
    const box = document.getElementById("voice-call-box");
    if(box) box.style.display = "none";
    window._voiceCallNotified = "rejected";
    window._voiceCallBeepAt = Date.now() + 600000;
    window._voiceCallSuppressUntil = Date.now() + 120000;
    window._voiceDialinCall = null;
  }catch(e){}
  try{
    const caller = voiceCallCallerId();
    let r = await fetch(API+"/api/voice/dialin/reject",{
      method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({caller})
    });
    let d = await r.json().catch(()=>({}));
    try{
      await fetch(API+"/api/voice/dialin/clear",{
        method:"POST", headers:{"Content-Type":"application/json"},
        body: JSON.stringify({caller})
      });
    }catch(e2){}
    if(!r.ok || !d.ok){ toast((d && d.error) || ("HTTP "+r.status), false); }
    else toast(t("toast_voice_call_rejected"));
    voiceRenderDialin({alerting:false, active:null, pending:[], peers:[], kind:"none"});
  }catch(e){ toast(String(e.message||e), false); }
}
if(!window._voiceDialinTimer){
  // Poll even outside Voice tab so browser notification can fire
  window._voiceDialinTimer = setInterval(voiceDialinPoll, 3000);
  setTimeout(voiceDialinPoll, 1500);
}
function voiceVolPreview(v){
  const lbl = document.getElementById("voice-vol-lbl");
  if(lbl) lbl.textContent = String(v)+"%" ;
}
async function voiceVolLoad(){
  try{
    const d = await fetch(API+"/api/voice/audio").then(r=>r.json());
    const sl = document.getElementById("voice-vol");
    const lbl = document.getElementById("voice-vol-lbl");
    const sink = document.getElementById("voice-vol-sink");
    const vol = Math.max(0, Math.min(150, parseInt(d.volume||0,10)||0));
    if(sl) sl.value = String(vol);
    if(lbl) lbl.textContent = vol+"%";
    if(sink){
      const name = (d.sink||"").replace(/^bluez_output\./, "BT ").replace(/^alsa_output\./, "").replace(/_/g, ":");
      sink.textContent = name ? ((d.muted?"MUTE · ":"")+name) : "";
    }
  }catch(e){}
}
async function voiceVolSet(v){
  const vol = Math.max(0, Math.min(150, parseInt(v,10)||0));
  voiceVolPreview(vol);
  try{
    const d = await fetch(API+"/api/voice/audio",{
      method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({volume: vol, mute: false})
    }).then(r=>r.json());
    const sl = document.getElementById("voice-vol");
    const lbl = document.getElementById("voice-vol-lbl");
    const sink = document.getElementById("voice-vol-sink");
    const got = Math.max(0, Math.min(150, parseInt(d.volume||vol,10)||vol));
    if(sl) sl.value = String(got);
    if(lbl) lbl.textContent = got+"%";
    if(sink){
      const name = (d.sink||"").replace(/^bluez_output\./, "BT ").replace(/^alsa_output\./, "").replace(/_/g, ":");
      sink.textContent = name ? ((d.muted?"MUTE · ":"")+name) : "";
    }
  }catch(e){ toast(String(e.message||e), false); }
}
function voiceRenderRooms(rooms){
  const box = document.getElementById("voice-rooms-list");
  if(!box) return;
  if(!rooms.length){
    box.innerHTML = `<div style="font-size:12px;color:var(--mu)">${esc(t("txt_voice_no_rooms"))}</div>`;
    return;
  }
  const addr = window._voiceAddr || "";
  const localRoom = (window._voiceLocal && window._voiceLocal.running && !window._voiceLocal.remote) ? (window._voiceLocal.room || "") : "";
  box.innerHTML = rooms.map(r=>{
    const name = r.name || "?";
    const bits = [voiceProfileLabel(r.profile || "opus-med")];
    if(r.password) bits.push(t("txt_voice_locked"));
    if(r.ptt) bits.push("PTT");
    bits.push((r.max_members != null ? r.max_members : "—") + " " + t("txt_voice_seats"));
    const desc = r.description ? `<div style="font-size:11px;color:var(--mu);margin-top:2px;word-break:break-word">${esc(r.description)}</div>` : "";
    // Hash already shown above (Hash to share); keep a short join hint without squeezing the row
    const joinLine = addr
      ? `<div class="voice-room-join">${esc(addr.slice(0, 8))}… → ${esc(name)}</div>`
      : "";
    const talking = localRoom && localRoom.toLowerCase() === String(name).toLowerCase();
    const talkBtn = talking
      ? `<button type="button" class="sys-btn rd" onclick="voiceLocalStop()">${esc(t("btn_voice_local_stop"))}</button>`
      : `<button type="button" class="sys-btn teal" data-voice-room="${esc(name)}" onclick="voiceLocalStart(this.getAttribute('data-voice-room'))">${esc(t("btn_voice_local_talk"))}</button>`;
    return `<div class="voice-room-row">
      <div class="voice-room-meta">
        <div style="font-size:13px;font-weight:600;color:var(--tx);word-break:break-word">${esc(name)}${talking ? ' · <span style="color:var(--teal)">ON</span>' : ""}</div>
        <div style="font-size:11px;color:var(--mu);margin-top:2px;word-break:break-word">${esc(bits.join(" · "))}</div>
        ${desc}${joinLine}
      </div>
      <div class="voice-room-actions">
        ${talkBtn}
        <button type="button" class="sys-btn" data-voice-room="${esc(name)}" onclick="voiceCopyJoin(this.getAttribute('data-voice-room'))">${esc(t("btn_voice_copy_join"))}</button>
        <button type="button" class="sys-btn rd" data-voice-room="${esc(name)}" onclick="voiceDeleteRoom(this.getAttribute('data-voice-room'))" title="${esc(t("btn_delete"))}"><span class="b-i">×</span><span class="b-t"> ${esc(t("btn_delete"))}</span></button>
      </div>
    </div>`;
  }).join("");
}
async function voiceLocalStart(name){
  if(!name) return;
  const rooms = window._voiceRooms || [];
  const room = rooms.find(r => String((r && r.name) || "").toLowerCase() === String(name).toLowerCase());
  let password = "";
  if(room && room.password){
    const entered = await uiPrompt({
      title: t("txt_voice_local_need_pass"),
      body: name,
      okLabel: t("btn_voice_local_talk")
    });
    if(entered == null) return;
    password = String(entered);
  }
  voiceBtMsg(t("txt_voice_local_starting"));
  try{
    const r = await fetch(API+"/api/voice/local/start",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body: JSON.stringify({room:name, password, mode:"vox", display_name:"Gateway"})
    });
    const d = await r.json().catch(()=>({}));
    if(!r.ok || !d.ok){
      toast((d && (d.error || d.output)) || ("HTTP "+r.status), false);
      return;
    }
    toast(t("toast_voice_local_on"));
    loadVoicePanel();
  }catch(e){ toast(String(e.message||e), false); }
}
async function voiceLocalStop(){
  try{
    await fetch(API+"/api/voice/local/stop",{method:"POST"});
    toast(t("toast_voice_local_off"));
    loadVoicePanel();
  }catch(e){ toast(String(e.message||e), false); }
}
async function voiceStart(){
  try{
    const r = await fetch(API+"/api/voice/start",{method:"POST"});
    const d = await r.json();
    if(d && d.ok===false && d.output){
      try{ toast(d.output); }catch(e){ alert(d.output); }
    }
  }catch(e){}
  loadVoicePanel();
}
async function voiceStop(){ await fetch(API+"/api/voice/stop",{method:"POST"}); loadVoicePanel(); }

/* === NOEMA Radio (radio-lxst) === */
async function loadRadioPanel(){
  try{
    const d = await fetch(API+"/api/radio/status").then(r=>r.json());
    const box = document.getElementById("voice-radio-box");
    if(box) box.style.display = (d && d.available===false) ? "none" : "";
    const nameEl = document.getElementById("radio-name");
    const urlEl = document.getElementById("radio-url");
    const slotsEl = document.getElementById("radio-slots");
    if(nameEl && document.activeElement !== nameEl) nameEl.value = (d && d.name) || "NOEMA Radio";
    if(urlEl && document.activeElement !== urlEl) urlEl.value = (d && d.url) || "";
    if(slotsEl && document.activeElement !== slotsEl) slotsEl.value = (d && d.slots != null) ? d.slots : 4;
    const call = (d && d.call_id) || "";
    window._radioCallId = call;
    const callEl = document.getElementById("radio-call-id");
    if(callEl) callEl.textContent = call || "—";
    const st = document.getElementById("radio-status");
    if(st){
      st.textContent = (d && d.active) ? "on air" : "off air";
      st.style.color = (d && d.active) ? "var(--teal)" : "var(--mu)";
    }
    const ff = document.getElementById("radio-ffmpeg");
    if(ff) ff.textContent = (d && d.ffmpeg) ? "ok" : "missing";
    const msg = document.getElementById("radio-msg");
    if(msg && !(d && d.active)) msg.textContent = "";
  }catch(e){}
}
function radioCopyCall(){
  const a = window._radioCallId || (document.getElementById("radio-call-id")||{}).textContent || "";
  if(!a || a==="—") return;
  navigator.clipboard.writeText(a).then(()=>toast(t("toast_copied"))).catch(()=>{});
}
function radioBody(){
  const name = ((document.getElementById("radio-name")||{}).value || "").trim() || "NOEMA Radio";
  const url = ((document.getElementById("radio-url")||{}).value || "").trim();
  let slots = parseInt((document.getElementById("radio-slots")||{}).value, 10);
  if(!Number.isFinite(slots)) slots = 4;
  return {name, url, slots, mode:"url"};
}
async function radioStart(){
  const body = radioBody();
  if(!body.url){ toast(t("txt_radio_need_url"), false); return; }
  const msg = document.getElementById("radio-msg");
  if(msg) msg.textContent = "…";
  try{
    const r = await fetch(API+"/api/radio/start",{
      method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify(body)
    });
    const d = await r.json().catch(()=>({}));
    if(!r.ok || d.ok===false){
      toast((d && d.error) || ("HTTP "+r.status), false);
      if(msg) msg.textContent = (d && d.error) || "";
      return;
    }
    toast(t("toast_radio_on"));
    setTimeout(loadRadioPanel, 2500);
    loadRadioPanel();
  }catch(e){ toast(String(e.message||e), false); }
}
async function radioStop(){
  try{
    await fetch(API+"/api/radio/stop",{method:"POST"});
    toast(t("toast_radio_off"));
  }catch(e){}
  loadRadioPanel();
}

function voiceCopyAddr(){
  const a = window._voiceAddr || (document.getElementById("voice-addr")||{}).textContent || "";
  if(!a || a==="—") return;
  navigator.clipboard.writeText(a).then(()=>toast(t("toast_copied"))).catch(()=>{});
}
function voiceCopyDialin(){
  const a = window._voiceDialin || (document.getElementById("voice-dialin")||{}).textContent || "";
  if(!a || a==="—") return;
  navigator.clipboard.writeText(a).then(()=>toast(t("toast_copied"))).catch(()=>{});
}
function voiceCopyJoin(name){
  const a = window._voiceAddr || "";
  if(!a || a==="—"){ toast(t("txt_voice_need_addr"), false); return; }
  navigator.clipboard.writeText(a).then(()=>toast(t("toast_voice_join_copied"))).catch(()=>{});
}
async function voiceRemoteConnect(){
  const hashEl = document.getElementById("voice-remote-hash");
  const roomEl = document.getElementById("voice-remote-room");
  const passEl = document.getElementById("voice-remote-pass");
  const hash = ((hashEl && hashEl.value) || "").replace(/[^0-9a-fA-F]/g,"").toLowerCase();
  if(hash.length !== 32){ toast(t("txt_voice_remote_need_hash"), false); return; }
  const mine = String(window._voiceAddr || "").replace(/[^0-9a-fA-F]/g,"").toLowerCase();
  if(mine && hash === mine){ toast(t("txt_voice_remote_self"), false); return; }
  const room = ((roomEl && roomEl.value) || "Talk").trim() || "Talk";
  const password = (passEl && passEl.value) || "";
  voiceBtMsg(t("txt_voice_local_starting"));
  try{
    const r = await fetch(API+"/api/voice/local/start",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body: JSON.stringify({destination:hash, room, password, mode:"vox", display_name:"Gateway"})
    });
    const d = await r.json().catch(()=>({}));
    if(!r.ok || !d.ok){
      toast((d && (d.error || d.output)) || ("HTTP "+r.status), false);
      return;
    }
    toast(t("toast_voice_local_on"));
    loadVoicePanel();
  }catch(e){ toast(String(e.message||e), false); }
}
async function voiceCreateRoom(){
  const name = (document.getElementById("voice-room-name")||{}).value || "";
  const password = (document.getElementById("voice-room-pass")||{}).value || "";
  const profile = (document.getElementById("voice-room-profile")||{}).value || "opus-med";
  const max_members = parseInt((document.getElementById("voice-room-max")||{}).value || "2", 10);
  const description = (document.getElementById("voice-room-desc")||{}).value || "";
  const ptt = !!(document.getElementById("voice-room-ptt")||{}).checked;
  if(!name.trim()){ toast(t("txt_voice_need_name"), false); return; }
  try{
    const r = await fetch(API+"/api/voice/rooms",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body: JSON.stringify({name:name.trim(), password, profile, max_members, description, ptt})
    });
    const d = await r.json();
    if(!d.ok){ toast(d.error || "error", false); return; }
    toast(t("toast_voice_room_created"));
    ["voice-room-name","voice-room-pass","voice-room-desc"].forEach(id=>{ const el=document.getElementById(id); if(el) el.value=""; });
    const mx=document.getElementById("voice-room-max"); if(mx) mx.value="2";
    const pt=document.getElementById("voice-room-ptt"); if(pt) pt.checked=false;
    voicePickProfile("opus-med");
    voiceCloseCreateModal();
    loadVoicePanel();
  }catch(e){ toast(String(e.message||e), false); }
}
async function voiceDeleteRoom(name){
  if(!name) return;
  const ok = await uiConfirm({
    title: t("txt_confirm_title"),
    body: t("txt_voice_delete_confirm").replace("{name}", name),
    danger: true,
    okLabel: t("btn_delete")
  });
  if(!ok) return;
  try{
    const r = await fetch(API+"/api/voice/rooms/"+encodeURIComponent(name),{method:"DELETE"});
    const d = await r.json().catch(()=>({}));
    if(!r.ok || !d.ok){ toast(d.error || ("HTTP "+r.status), false); return; }
    toast(t("toast_voice_room_deleted"));
    loadVoicePanel();
  }catch(e){ toast(String(e.message||e), false); }
}
function voiceBtParsePicks(text){
  const picks=[];
  const re=/\[\s*(AUDIO|RNODE|OTHER)\s*\]\s+([0-9A-Fa-f:]{11,17})\s+(.*)$/gm;
  let m;
  while((m=re.exec(String(text||"")))){
    picks.push({kind:m[1].toUpperCase(), mac:m[2].toUpperCase(), name:(m[3]||"").trim()});
  }
  return picks;
}
function voiceBtBusy(on){
  ["voice-bt-scan-btn","voice-bt-unpair-btn"].forEach(id=>{
    const el=document.getElementById(id);
    if(el) el.disabled=!!on;
  });
  const box=document.getElementById("voice-bt-picks");
  if(box) box.querySelectorAll("button").forEach(b=>b.disabled=!!on);
}
function voiceBtMsg(text, bad){
  const el=document.getElementById("voice-bt-msg");
  if(!el) return;
  el.textContent=text||"";
  el.style.color=bad?"var(--am)":"var(--mu)";
}
function voiceBtRenderLink(d){
  const box=document.getElementById("voice-bt-link");
  if(!box) return;
  const link=(d&&d.connected)||((d&&d.paired)||[]).find(x=>x&&x.mac)||null;
  if(!link||!link.mac){
    box.style.display="none";
    window._voiceBtLink=null;
    return;
  }
  window._voiceBtLink=link;
  const st=document.getElementById("voice-bt-link-state");
  const nm=document.getElementById("voice-bt-link-name");
  const mc=document.getElementById("voice-bt-link-mac");
  if(st) st.textContent=link.connected?t("txt_voice_bt_connected"):t("txt_voice_bt_paired");
  if(nm) nm.textContent=link.name||t("txt_voice_bt_headset");
  if(mc) mc.textContent=link.mac;
  const inp=document.getElementById("voice-bt-mac");
  if(inp) inp.value=link.mac;
  box.style.display="block";
}
function voiceBtIsHeadset(p){
  const n=String((p&&p.name)||"");
  if(/\[TV\]|\btv\b|television|samsung|kettle|rnode|\bx4\b/i.test(n)) return false;
  return /buds|headset|headphone|airpods|freebuds|jabra|soundcore|redmi|xiaomi|sony.?wf|ear.?bud|qcy|haylou|enco|beats|bose|sennheiser/i.test(n)
    || (p&&p.kind==="AUDIO");
}
function voiceBtRenderPicks(devicesOrText){
  const box=document.getElementById("voice-bt-picks");
  if(!box) return;
  let picks=Array.isArray(devicesOrText)?devicesOrText.slice():voiceBtParsePicks(devicesOrText);
  const show=picks.filter(p=>p && p.mac && (p.kind==="AUDIO" || voiceBtIsHeadset(p)));
  if(!show.length){
    box.replaceChildren();
    voiceBtMsg(t("txt_voice_bt_no_audio"), true);
    return;
  }
  voiceBtMsg("");
  box.innerHTML=show.map(p=>{
    const mac=esc(p.mac);
    const name=esc(p.name||t("txt_voice_bt_headset"));
    return `<button type="button" class="sys-btn teal" style="justify-content:space-between;text-align:left;width:100%;padding:12px 14px" data-mac="${mac}" data-name="${name}" onclick="voiceBtUse(this.getAttribute('data-mac'), this.getAttribute('data-name'))">
      <span style="font-weight:700;font-size:14px">${name}</span>
      <span style="font-weight:700">${esc(t("txt_voice_bt_use"))}</span>
    </button>`;
  }).join("");
}
function voiceBtApplyResult(d){
  const out=document.getElementById("voice-bt-out");
  const text=d && (d.text || d.error) ? (d.text || d.error) : JSON.stringify(d||{});
  if(out) out.textContent=text;
  if(d && (d.connected || (d.paired&&d.paired.length))) voiceBtRenderLink(d);
  else if(d && d.ok===false && !(d.connected|| (d.paired&&d.paired.length))) {/* keep previous link unless explicit empty status */}
  if(d && Array.isArray(d.devices) && d.devices.length) voiceBtRenderPicks(d.devices);
  else if(text && /\[AUDIO\]/.test(text)) voiceBtRenderPicks(text);
}
async function voiceBtFixAudioSilent(){
  voiceBtMsg(t("txt_voice_bt_preparing"));
  const ctrl=typeof AbortController!=="undefined"?new AbortController():null;
  const timer=ctrl?setTimeout(()=>ctrl.abort(),320000):null;
  try{
    const r=await fetch(API+"/api/voice/bt/fix-audio",{method:"POST",signal:ctrl?ctrl.signal:undefined});
    if(timer) clearTimeout(timer);
    return await r.json();
  }catch(e){
    if(timer) clearTimeout(timer);
    return {ok:false, text:String(e.message||e), need_audio_stack:true};
  }
}
async function voiceBtPairOnce(mac){
  const ctrl=typeof AbortController!=="undefined"?new AbortController():null;
  const timer=ctrl?setTimeout(()=>ctrl.abort(),100000):null;
  const r=await fetch(API+"/api/voice/bt/pair",{
    method:"POST",
    headers:{"Content-Type":"application/json"},
    body:JSON.stringify({mac}),
    signal:ctrl?ctrl.signal:undefined
  });
  if(timer) clearTimeout(timer);
  return r.json();
}
async function voiceBtRefresh(){
  try{
    const d=await fetch(API+"/api/voice/bt/status").then(r=>r.json());
    voiceBtApplyResult(d);
    if(d.connected||(d.paired&&d.paired.length)){
      voiceBtRenderLink(d);
      if(d.connected) voiceVolLoad();
    }else{
      const box=document.getElementById("voice-bt-link");
      if(box) box.style.display="none";
      window._voiceBtLink=null;
    }
  }catch(e){}
}
async function voiceBtUnpair(){
  const link=window._voiceBtLink;
  const mac=(link&&link.mac)||((document.getElementById("voice-bt-mac")||{}).value||"").trim();
  if(!mac||mac.length<11){ toast(t("txt_voice_bt_none"), false); return; }
  const name=(link&&link.name)||mac;
  const ok=await uiConfirm({
    title:t("txt_confirm_title"),
    body:t("txt_voice_bt_unpair_confirm").replace("{name}", name),
    danger:true,
    okLabel:t("btn_bt_unpair")
  });
  if(!ok) return;
  voiceBtMsg(t("txt_voice_bt_unpairing"));
  voiceBtBusy(true);
  try{
    const d=await fetch(API+"/api/voice/bt/unpair",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({mac})
    }).then(r=>r.json());
    voiceBtApplyResult(d);
    if(d.ok){
      window._voiceBtLink=null;
      const box=document.getElementById("voice-bt-link");
      if(box) box.style.display="none";
      voiceBtMsg(t("toast_voice_bt_unpaired"));
      toast(t("toast_voice_bt_unpaired"));
      await voiceBtRefresh();
    }else{
      voiceBtMsg(d.error||t("txt_voice_bt_fail"), true);
      toast(d.error||t("txt_voice_bt_fail"), false);
    }
  }catch(e){
    voiceBtMsg(String(e.message||e), true);
  }finally{
    voiceBtBusy(false);
  }
}
async function voiceBtUse(mac, name){
  const inp=document.getElementById("voice-bt-mac");
  if(inp) inp.value=mac;
  const label=name||mac;
  voiceBtMsg(t("txt_voice_bt_working").replace("{name}", label));
  voiceBtBusy(true);
  try{
    // Server pair/connect already prepares sound once if needed
    const d=await voiceBtPairOnce(mac);
    voiceBtApplyResult(d);
    if(d.ok){
      voiceBtMsg(t("toast_voice_bt_ok"));
      toast(t("toast_voice_bt_ok"));
      await voiceBtRefresh();
    }else{
      const tip=/asleep|in case|pairing|not available|не принял|кейсе/i.test(d.text||"")
        ? t("txt_voice_bt_wake")
        : t("txt_voice_bt_fail");
      voiceBtMsg(tip, true);
      toast(tip, false);
    }
  }catch(e){
    voiceBtMsg(String(e.message||e), true);
    const out=document.getElementById("voice-bt-out");
    if(out) out.textContent=String(e.message||e);
  }finally{
    voiceBtBusy(false);
  }
}
async function voiceBtScan(){
  const picks=document.getElementById("voice-bt-picks");
  if(picks) picks.replaceChildren();
  voiceBtMsg(t("txt_voice_bt_scanning"));
  voiceBtBusy(true);
  try{
    const ctrl=typeof AbortController!=="undefined"?new AbortController():null;
    const timer=ctrl?setTimeout(()=>ctrl.abort(),130000):null;
    const r=await fetch(API+"/api/voice/bt/scan",{method:"POST",signal:ctrl?ctrl.signal:undefined});
    if(timer) clearTimeout(timer);
    const d=await r.json();
    voiceBtApplyResult(d);
    await voiceBtRefresh();
    const audio=(d.devices||[]).filter(p=>p && p.mac && (p.kind==="AUDIO" || voiceBtIsHeadset(p)));
    if(!audio.length) voiceBtMsg(t("txt_voice_bt_no_audio"), true);
    else voiceBtMsg(t("txt_voice_bt_pick_one"));
  }catch(e){
    voiceBtMsg(String(e.message||e), true);
    const out=document.getElementById("voice-bt-out");
    if(out) out.textContent=String(e.message||e);
  }finally{
    voiceBtBusy(false);
  }
}
