// Load xterm CSS dynamically — avoids global .terminal class conflicts
(function(){
  const lnk = document.createElement('link');
  lnk.rel = 'stylesheet'; lnk.type = 'text/css';
  lnk.href = '/vendor/xterm.min.css';
  document.head.appendChild(lnk);
})();

let _ptyTerm=null, _ptyFit=null, _ptySSE=null;

function _ptyInit(){
  if(typeof Terminal==='undefined'){ setTimeout(_ptyInit,300); return; }
  const el=document.getElementById('pty-container');
  if(!el) return;
  if(_ptyTerm){ _ptyFit&&_ptyFit.fit(); return; }
  _ptyTerm=new Terminal({
    theme:{background:'#070911',foreground:'#3daddc',cursor:'#3daddc',
           selectionBackground:'#3daddc33',black:'#070911',green:'#3daddc'},
    fontFamily:"'JetBrains Mono','Courier New',monospace",
    fontSize:12,lineHeight:1.4,cursorBlink:true,cursorStyle:'block',scrollback:2000,
  });
  _ptyFit=new FitAddon.FitAddon();
  _ptyTerm.loadAddon(_ptyFit);
  _ptyTerm.open(el);
  setTimeout(()=>{ _ptyFit&&_ptyFit.fit(); },100);
  _ptyTerm.onData(d=>fetch(API+'/api/pty/input',{method:'POST',
    headers:{'Content-Type':'application/json'},body:JSON.stringify({data:d})}));
  new ResizeObserver(()=>{
    if(!_ptyFit)return;
    _ptyFit.fit();
    fetch(API+'/api/pty/resize',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({rows:_ptyTerm.rows,cols:_ptyTerm.cols})});
  }).observe(el);
  _ptyConnect();
}

function _ptyConnect(){
  if(_ptySSE){_ptySSE.close();_ptySSE=null;}
  fetch(API+'/api/pty/start',{method:'POST'});
  _ptySSE=new EventSource(API+'/api/pty/stream');
  _ptySSE.onmessage=e=>{
    if(e.data==='ready'){
      setTimeout(()=>{
        _ptyFit&&_ptyFit.fit();
        fetch(API+'/api/pty/resize',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({rows:_ptyTerm?_ptyTerm.rows:24,cols:_ptyTerm?_ptyTerm.cols:80})});
        setTimeout(()=>fetch(API+'/api/pty/input',{method:'POST',
          headers:{'Content-Type':'application/json'},body:JSON.stringify({data:'\r'})}),200);
      },100);
      return;
    }
    if(_ptyTerm){const b=Uint8Array.from(atob(e.data),c=>c.charCodeAt(0));_ptyTerm.write(b);}
  };
  _ptySSE.onerror=()=>{
    // readyState 2 = CLOSED — соединение закрыто намеренно через .close(), не переподключаемся
    if(_ptySSE && _ptySSE.readyState === 2){ _ptySSE=null; return; }
    if(_ptyTerm)_ptyTerm.write('\r\n\x1b[31m[disconnected]\x1b[0m\r\n');
    _ptySSE=null;
    setTimeout(_ptyConnect,3000);
  };
}
function ptyReconnect(){if(_ptyTerm)_ptyTerm.clear();_ptyConnect();}
function ptyClear(){if(_ptyTerm)_ptyTerm.clear();}

// Возвращает человекочитаемое сообщение об ошибке без JS-внутренностей
function _errMsg(e) {
  if(!e) return "Unknown error";
  const m = e.message || String(e);
  if(m.includes("SyntaxError") || m.includes("Unexpected token")) return "Server returned an unexpected response";
  if(m.includes("Failed to fetch") || m.includes("NetworkError")) return "Server unavailable";
  if(m.length > 120) return m.slice(0, 120) + "…";
  return m;
}

// ── RNS INTERFACES v2 ─────────────────────────────────────────────────────────
let _rnsExpandedIdx = null;

// Иконки типов интерфейсов
function _rnsIfaceIcon(type) {
  if(type.includes("RNode")) return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.55a11 11 0 0 1 14.08 0"/><path d="M1.42 9a16 16 0 0 1 21.16 0"/><path d="M8.53 16.11a6 6 0 0 1 6.95 0"/><circle cx="12" cy="20" r="1"/></svg>`;
  if(type.includes("I2P")) return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/><line x1="2" y1="12" x2="22" y2="12"/></svg>`;
  if(type.includes("TCP")||type.includes("Backbone")||type.includes("UDP")) return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><line x1="6" y1="6" x2="6.01" y2="6"/><line x1="6" y1="18" x2="6.01" y2="18"/></svg>`;
  if(type.includes("Auto")) return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.55a11 11 0 0 1 14.08 0"/><path d="M1.42 9a16 16 0 0 1 21.16 0"/><circle cx="12" cy="20" r="1"/></svg>`;
  return `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2"/></svg>`;
}

function _rnsIfaceTypeColor(type) {
  if(type.includes("RNode")) return "var(--teal)";
  if(type.includes("TCP")||type.includes("Backbone")) return "var(--bl)";
  if(type.includes("I2P")) return "var(--am)";
  if(type.includes("Auto")) return "var(--gr)";
  return "var(--mu)";
}

let _rnsHasPending = false;
// True after config write until the page reloads (dashboard restart applies Reticulum).
// Not the same as an interface that is simply Down — that is runtime status, not a pending config apply.
let _rnsConfigDirty = false;

// rnstatus отдаёт имена вида "RNodeInterface[RNode-WiFi]", "TCPInterface[spb/rns.obomba.tech:4242]",
// "TCPServerInterface[TCP/0.0.0.0:4242]". Нужно вытащить имя интерфейса как оно записано в конфиге.
function _rnsStatusKey(rawName) {
  const s = String(rawName || "");
  const m = s.match(/\[([^\]]*)\]/);
  if(!m) return s.trim();
  // Внутри скобок: "<имя>" либо "<имя>/<host:port>" — берём часть до первого слэша
  return m[1].split("/")[0].trim();
}

async function _rnsIfacesLoad() {
  _rnsHasPending = !!_rnsConfigDirty;
  try {
    const [cfgRes, statusRes] = await Promise.all([
      fetch(API+"/api/rns_config_parsed").then(r=>r.json()),
      fetch(API+"/api/rnstatus").then(r=>r.json()).catch(()=>({interfaces:[]}))
    ]);
    _rnsCfgCache = cfgRes;

    // transport pill
    const transport = cfgRes.reticulum?.enable_transport || "No";
    const isOn = transport === "Yes";
    const dot = document.getElementById("rns-transport-dot");
    const val = document.getElementById("rns-transport-val");
    const btn = document.getElementById("rns-transport-btn");
    if(dot) dot.style.background = isOn ? "var(--gr)" : "var(--off)";
    if(val) val.textContent = transport;
    if(btn) { btn.textContent = isOn ? "OFF" : "ON"; btn.className = isOn ? "sys-btn rd" : "sys-btn teal"; }

    // live status map: ключ = имя как в конфиге, плюс исходная строка для запасного поиска
    const liveMap = {};
    const liveRaw = [];
    (statusRes.interfaces||[]).forEach(iface => {
      const key = _rnsStatusKey(iface.name);
      if(key) liveMap[key] = iface.fields || {};
      liveRaw.push({raw: String(iface.name||""), fields: iface.fields || {}});
    });
    // Резолвер: точное совпадение → без учёта регистра → подстрока в исходной строке
    const findLive = (cfgName) => {
      if(!cfgName) return null;
      if(liveMap[cfgName]) return liveMap[cfgName];
      const lower = cfgName.toLowerCase();
      const ciKey = Object.keys(liveMap).find(k => k.toLowerCase() === lower);
      if(ciKey) return liveMap[ciKey];
      const hit = liveRaw.find(r => r.raw.includes(cfgName));
      return hit ? hit.fields : null;
    };

    const el = document.getElementById("rns-iface-toggles");
    if(!el) return;
    const ifaces = cfgRes.interfaces || [];

    if(!ifaces.length) {
      el.innerHTML = `<div style="color:var(--mu);font-size:12px;text-align:center;padding:24px 0">No interfaces configured</div>`;
      return;
    }

    const _cards = ifaces.map((iface, i) => {
      const type = iface.params?.type || "Unknown";
      const enabled = _ifaceIsEnabled(iface.params);
      const live = findLive(iface.name);
      const status = live?.Status || null;
      const liveUp = !!status && status.startsWith("Up");
      // Рассинхрон: конфиг изменён, но работающий экземпляр Reticulum ещё со старым
      const pendingOff = !enabled && liveUp;   // выключен в конфиге, но ещё в эфире → нужен рестарт
      const pendingOn  = enabled && status !== null && !liveUp; // включён, но не Up (runtime, не «грязный» конфиг)
      const connected = enabled && liveUp;
      // Цвет точки
      const statusCol = pendingOff ? "var(--am)"
                      : !enabled ? "var(--off)"
                      : connected ? "var(--gr)"
                      : (status ? "var(--rd)" : "var(--mu)");
      // Баннер только если конфиг ещё не применён рестартом, или выключенный iface всё ещё live.
      // Интерфейс просто Down (pendingOn) баннер не держит — иначе он «горит» вечно после рестарта.
      if(pendingOff) _rnsHasPending = true;
      const typeCol = _rnsIfaceTypeColor(type);
      const icon = _rnsIfaceIcon(type);

      // secondary info line
      // Разбор полей rnstatus:
      //   Rate     : "10.00 Mbps, MTU 16384"        -> "10.00 Mbps"
      //   Traffic  : "↑240.57 KB  0 bps ↓44.53 MB  3.90 Kbps"
      //   Noise Fl.: "-97 dBm, no interference"     -> "-97 dBm"
      const brate = (live?.Rate || live?.Bitrate || "").split(",")[0].trim();
      const peers = live?.Peers || live?.Clients || "";
      const noise = (live?.["Noise Fl."] || live?.Noise || "").split(",")[0].trim();
      let txb = "", rxb = "";
      if(live?.Traffic){
        const tr = String(live.Traffic);
        const up = tr.match(/↑\s*([\d.]+\s*\S+)/);
        const dn = tr.match(/↓\s*([\d.]+\s*\S+)/);
        if(up) txb = up[1].trim();
        if(dn) rxb = dn[1].trim();
      }
      const airtime = (live?.Airtime || "").split(",")[0].trim();

      const parts = [
        brate,
        txb ? "↑"+txb : "",
        rxb ? "↓"+rxb : "",
        peers ? peers+" peers" : "",
        noise ? "Noise "+noise : "",
        airtime ? "Air "+airtime : "",
      ].filter(Boolean);
      const infoChips = parts.map(esc).join(" · ");
      const infoTitle = parts.join(" · ");

      const isEditing = _rnsExpandedIdx === i;

      const editBlock = isEditing ? `
        <div style="border-top:1px solid var(--bd);padding:12px;background:var(--s2)">
          <div style="display:flex;align-items:center;gap:6px;margin-bottom:12px">
            <button class="sys-btn" style="padding:2px 8px;font-size:10px" onclick="_rnsIfaceToggleExpand(null)">← Back</button>
            <span style="font-size:11px;font-weight:600;color:var(--teal)">${esc(iface.name)}</span>
          </div>
          ${_rnsIfaceEditFields(iface, i)}
          <div style="display:flex;gap:6px;margin-top:12px">
            <button class="sys-btn teal" style="font-size:11px;padding:4px 14px" onclick="_rnsIfaceSave(${i})">Save & Restart</button>
            <button class="sys-btn" style="font-size:11px;padding:4px 12px" onclick="_rnsIfaceToggleExpand(null)">Cancel</button>
          </div>
        </div>` : "";

      const html = `<div style="background:var(--s1);border:1px solid ${isEditing?"var(--bd-hi)":(pendingOff?"rgba(169,220,240,.35)":"var(--bd)")};border-radius:10px;overflow:hidden;opacity:${(enabled||pendingOff)?1:0.55};transition:border-color .15s,opacity .15s;flex-shrink:0">
        <!-- card header -->
        <div style="height:56px;box-sizing:border-box;padding:0 10px 0 12px;display:flex;align-items:center;gap:9px">
          <!-- status dot + icon -->
          <div style="position:relative;flex-shrink:0;display:flex">
            <span style="color:${(enabled||pendingOff)?typeCol:"var(--off)"};display:flex;align-items:center">${icon}</span>
            <span style="position:absolute;bottom:-1px;right:-2px;width:6px;height:6px;border-radius:50%;background:${statusCol};border:1.5px solid var(--bg)"></span>
          </div>
          <!-- name + type + info -->
          <div style="flex:1;min-width:0;overflow:hidden">
            <div style="display:flex;align-items:center;gap:6px;line-height:1.25">
              <span style="font-size:11px;font-weight:700;color:${(enabled||pendingOff)?"var(--tx)":"var(--mu)"};white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(iface.name)}</span>
              ${pendingOff ? `<span title="Disabled in config but still on air — restart dashboard to apply" style="font-size:8px;font-family:var(--mono);color:var(--am);border:1px solid rgba(169,220,240,.5);border-radius:3px;padding:0 4px;flex-shrink:0;letter-spacing:.04em;white-space:nowrap">OFF · LIVE</span>`
                : !enabled ? `<span style="font-size:8px;font-family:var(--mono);color:var(--off);border:1px solid var(--off);border-radius:3px;padding:0 4px;flex-shrink:0;letter-spacing:.04em">OFF</span>`
                : pendingOn ? `<span title="Enabled in config but not up — restart dashboard or check settings" style="font-size:8px;font-family:var(--mono);color:var(--rd);border:1px solid rgba(234,249,255,.5);border-radius:3px;padding:0 4px;flex-shrink:0;letter-spacing:.04em;white-space:nowrap">DOWN</span>` : ""}
            </div>
            <div title="${esc(type)}${infoTitle?" · "+esc(infoTitle):""}" style="font-size:9px;font-family:var(--mono);line-height:1.35;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">
              <span style="color:${(enabled||pendingOff)?typeCol:"var(--off)"}">${esc(type)}</span>${(enabled||pendingOff)&&infoChips?`<span style="color:var(--mu)"> · ${infoChips}</span>`:""}
            </div>
          </div>
          <!-- action buttons -->
          <div style="display:flex;align-items:center;gap:4px;flex-shrink:0">
            <!-- power -->
            <button title="${enabled?"Disable":"Enable"}" onclick="event.stopPropagation();_rnsToggleIface(${i})"
              style="width:var(--ctl-h);height:var(--ctl-h);border-radius:6px;border:1px solid ${enabled?"rgba(61,173,220,.4)":"var(--bd)"};background:${enabled?"rgba(61,173,220,.12)":"transparent"};color:${enabled?"var(--gr)":"var(--off)"};cursor:pointer;display:flex;align-items:center;justify-content:center;transition:all .15s;flex-shrink:0"
              onmouseenter="this.style.borderColor='var(--bd-hi)'" onmouseleave="this.style.borderColor='${enabled?"rgba(61,173,220,.4)":"var(--bd)"}'">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M18.36 6.64a9 9 0 1 1-12.73 0"/><line x1="12" y1="2" x2="12" y2="12"/></svg>
            </button>
            <!-- edit -->
            <button title="Edit" onclick="event.stopPropagation();_rnsIfaceToggleExpand(${i})"
              style="width:var(--ctl-h);height:var(--ctl-h);border-radius:6px;border:1px solid ${isEditing?"var(--bd-hi)":"var(--bd)"};background:${isEditing?"rgba(61,173,220,.12)":"var(--s2)"};color:${isEditing?"var(--teal)":"var(--mu)"};cursor:pointer;display:flex;align-items:center;justify-content:center;transition:all .15s"
              onmouseenter="this.style.borderColor='var(--bd-hi)';this.style.color='var(--teal)'" onmouseleave="this.style.borderColor='${isEditing?"var(--bd-hi)":"var(--bd)"}'">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>
            </button>
            <!-- delete -->
            <button title="Delete" onclick="event.stopPropagation();_rnsIfaceDelete(${i})"
              style="width:var(--ctl-h);height:var(--ctl-h);border-radius:6px;border:1px solid var(--bd);background:var(--s2);color:var(--mu);cursor:pointer;display:flex;align-items:center;justify-content:center;transition:all .15s"
              onmouseenter="this.style.borderColor='var(--rd)';this.style.color='var(--rd)'" onmouseleave="this.style.borderColor='var(--bd)';this.style.color='var(--mu)'">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>
            </button>
          </div>
        </div>
        ${editBlock}
      </div>`;
      return {i, name: iface.name, type, on: enabled || pendingOff, editing: isEditing, html};
    });
    _rnsLastCards = _cards;
    _rnsRenderFilteredCards();

    // Баннер: сохранённый конфиг ждёт рестарта, либо выключенный iface ещё live
    const pb = document.getElementById("rns-pending-bar");
    const msg = document.getElementById("rns-pending-msg");
    if(msg){
      msg.textContent = _rnsConfigDirty
        ? "Config saved — restart dashboard to apply"
        : "Disabled interface still live — restart to apply";
    }
    if(pb) pb.style.display = _rnsHasPending ? "flex" : "none";
  } catch(e){ console.error(e); }
}

// В FULL Reticulum работает внутри процесса дашборда — отдельного rnsd нет.
// Применить изменения конфига = перезапустить сервис дашборда (юнит "dashboard",
// тот же, что дёргает кнопка Restart Dashboard в системной панели).
const RNS_DASH_SERVICE = "dashboard";

async function _rnsRestartDaemon() {
  const st = document.getElementById("rns-toggle-status");
  const say = (msg, col) => { if(st){ st.style.display=""; st.style.color=col||"var(--am)"; st.textContent=msg; } };

  if(!(await uiConfirm({title:t("txt_confirm_title"), body:t("txt_rns_restart_confirm"), okLabel:t("btn_restart_caps")}))) return;

  say("Restarting dashboard…");
  try {
    await fetch(API+`/api/services/${RNS_DASH_SERVICE}/restart`, {method:"POST"});
  } catch(e) { /* обрыв соединения при рестарте — это норма */ }
  say("Dashboard restarting, reloading…", "var(--teal)");
  setTimeout(()=>location.reload(), 6000);
}

/* interfaces are shown in groups (radio, network, other); the switched-off ones of a group are folded into one line */
let _rnsOffOpen = {};
let _rnsGroupFold = {};
let _rnsIfaceTab = "all";
let _rnsLastCards = [];
function _rnsGroupOf(type){
  const x = String(type || "");
  if(/rnode|lora|kiss|serial|weave|ble/i.test(x)) return "radio";
  if(/tcp|backbone|udp|i2p/i.test(x)) return "net";
  return "other";
}
function _rnsToggleOff(key){ _rnsOffOpen[key] = !_rnsOffOpen[key]; _rnsRenderFilteredCards(); }
function _rnsToggleGroupFold(key){ _rnsGroupFold[key] = !_rnsGroupFold[key]; _rnsRenderFilteredCards(); }
function _rnsSetIfaceTab(tab){
  _rnsIfaceTab = tab || "all";
  document.querySelectorAll("#rns-iface-tabs [data-ifacetab]").forEach(b => {
    b.classList.toggle("active", b.getAttribute("data-ifacetab") === _rnsIfaceTab);
  });
  _rnsRenderFilteredCards();
}
function _rnsRenderFilteredCards(){
  const el = document.getElementById("rns-iface-toggles");
  if(!el) return;
  const cards = _rnsLastCards || [];
  const counts = {
    all: cards.length,
    other: cards.filter(c => _rnsGroupOf(c.type) === "other").length,
    radio: cards.filter(c => _rnsGroupOf(c.type) === "radio").length,
    net: cards.filter(c => _rnsGroupOf(c.type) === "net").length,
    on: cards.filter(c => c.on).length,
  };
  document.querySelectorAll("#rns-iface-tabs [data-cnt]").forEach(s => {
    const k = s.getAttribute("data-cnt");
    s.textContent = counts[k] ? `(${counts[k]})` : "";
  });
  const q = String((document.getElementById("rns-iface-search") || {}).value || "").trim().toLowerCase();
  let list = cards;
  if(_rnsIfaceTab === "on") list = list.filter(c => c.on);
  else if(_rnsIfaceTab !== "all") list = list.filter(c => _rnsGroupOf(c.type) === _rnsIfaceTab);
  if(q) list = list.filter(c => String(c.name || "").toLowerCase().includes(q) || String(c.type || "").toLowerCase().includes(q));
  if(!list.length){
    el.innerHTML = `<div style="color:var(--mu);font-size:12px;text-align:center;padding:20px 0">—</div>`;
    return;
  }
  if(_rnsIfaceTab !== "all" || q){
    el.innerHTML = '<div style="display:flex;flex-direction:column;gap:6px">' + list.map(c => c.html).join("") + '</div>';
    _noemaEnhanceAllSelects(el);
    return;
  }
  el.innerHTML = _rnsGroupCards(list);
  _noemaEnhanceAllSelects(el);
}
function _rnsGroupCards(cards){
  const groups = [["other", "ifg_other"], ["radio", "ifg_radio"], ["net", "ifg_net"]];     // local (Default Interface) first, then radio, then network
  return groups.map(([key, label]) => {
    const all = cards.filter(c => _rnsGroupOf(c.type) === key); if(!all.length) return "";
    const on = all.filter(c => c.on), off = all.filter(c => !c.on), nOn = on.length;
    const folded = !!_rnsGroupFold[key] && !all.some(c => c.editing);
    const open = _rnsOffOpen[key] || off.some(c => c.editing);
    if(off.length === 1){ on.push(off[0]); off.length = 0; }       // a single switched-off interface is simply shown (no fold for one card)
    const body = folded ? "" :
      '<div style="display:flex;flex-direction:column;gap:6px">' + on.map(c => c.html).join("") + '</div>' +
      (off.length ? '<button class="sys-btn" style="width:100%;margin-top:6px;font-size:10px;padding:4px 8px;text-align:left" onclick="_rnsToggleOff(\'' + key + '\')">' + (open ? "▾ " : "▸ ") + esc(t("ifg_off").replace("{n}", off.length)) + '</button>' +
        (open ? '<div style="display:flex;flex-direction:column;gap:6px;margin-top:6px">' + off.map(c => c.html).join("") + '</div>' : "") : "");
    return '<div onclick="_rnsToggleGroupFold(\'' + key + '\')" style="display:flex;align-items:center;gap:8px;margin:10px 0 6px;cursor:pointer;user-select:none"><span style="font-size:10px;color:var(--mu)">' + (folded ? "▸" : "▾") + '</span><span class="dg-t" style="margin:0">' + esc(t(label)) + '</span><span style="font-family:var(--mono);font-size:10px;color:var(--mu)">' + nOn + "/" + all.length + '</span><span style="flex:1;border-top:1px solid var(--bd)"></span></div>' + body;
  }).join("");
}

function _rnsIfaceToggleExpand(idx){
  _rnsExpandedIdx = _rnsExpandedIdx === idx ? null : idx;
  _rnsIfacesLoad();
}

function _rnsIfaceShowAdd() {
  document.getElementById("rns-add-form").style.display = "flex";
  document.getElementById("rns-add-form").style.flexDirection = "column";
  document.getElementById("rns-iface-toggles").style.display = "none";
  const pb = document.getElementById("rns-pending-bar");
  if(pb) pb.style.display = "none";
  renderNewIfaceFields();
}
function _rnsIfaceHideAdd() {
  document.getElementById("rns-add-form").style.display = "none";
  document.getElementById("rns-iface-toggles").style.display = "flex";
  document.getElementById("new-iface-name").value = "";
  // Восстанавливаем баннер если нужен
  _rnsIfacesLoad();
}

function _rnsIfaceEditFields(iface, i){
  const p=iface.params||{};
  const type=p.type||"TCPClientInterface";
  const fields=[
    {k:"name",label:"Name",val:iface.name,full:true},
    {k:"type",label:"Type",val:type,sel:["AutoInterface","TCPClientInterface","TCPServerInterface","RNodeInterface","I2PInterface"]},
    {k:"enabled",label:"Enabled",val:_ifaceIsEnabled(p)?"yes":"no",sel:["yes","no"]},
  ];
  if(type.includes("TCPClient")){fields.push({k:"target_host",label:"Host",val:p.target_host||""},{k:"target_port",label:"Port",val:p.target_port||"4242"});}
  if(type.includes("TCPServer")){fields.push({k:"port",label:"Port",val:p.port||"4242"},{k:"listen_ip",label:"Listen IP",val:p.listen_ip||"0.0.0.0"});}
  if(type.includes("RNode")){fields.push(
    {k:"port",label:"Port/TCP",val:p.port||""},{k:"frequency",label:"Frequency Hz",val:p.frequency||"869525000"},
    {k:"bandwidth",label:"Bandwidth Hz",val:p.bandwidth||"125000"},{k:"txpower",label:"TX Power",val:p.txpower||"17"},
    {k:"spreadingfactor",label:"SF",val:p.spreadingfactor||"9"},{k:"codingrate",label:"CR",val:p.codingrate||"8"}
  );}
  const mk=f=>{
    const id=`rns-edit-${i}-${f.k}`;
    const sty=`style="background:var(--bg);border:1px solid var(--bd);border-radius:6px;color:var(--tx);font-family:var(--fn);font-size:11px;padding:4px 6px;width:100%;box-sizing:border-box"`;
    const wrap=c=>`<div style="display:flex;flex-direction:column;gap:2px${f.full?";grid-column:span 2":""}"><label style="font-size:9px;color:var(--mu)">${f.label}</label>${c}</div>`;
    if(f.sel) return wrap(`<select id="${id}" ${sty}>${f.sel.map(o=>`<option${o===f.val?" selected":""}>${o}</option>`).join("")}</select>`);
    return wrap(`<input id="${id}" value="${esc(f.val||"")}" ${sty}>`);
  };
  const finder = type.includes("RNode") ? `<div style="margin-top:8px"><button type="button" class="sys-btn" onclick="portFind('rns-edit-${i}-port','pf-${i}')">${esc(t("pf_btn"))}</button></div><div id="pf-${i}"></div>` : "";
  return `<div style="display:grid;grid-template-columns:1fr 1fr;gap:6px">${fields.map(mk).join("")}</div>${finder}`;
}

async function _rnsIfaceSave(idx){
  if(!_rnsCfgCache) return;
  const iface=_rnsCfgCache.interfaces[idx]; if(!iface) return;
  const get=k=>document.getElementById(`rns-edit-${idx}-${k}`)?.value?.trim();
  const newName=get("name"); if(newName) iface.name=newName;
  const prev = iface.params || {};
  iface.params = { ...prev };

  // Флаг включённости — всегда enabled = yes/no
  const enSel = get("enabled");
  if(enSel !== undefined && enSel !== null && enSel !== ""){
    const key = _ifaceEnabledKey(prev);
    delete iface.params.enabled; delete iface.params.interface_enabled;
    iface.params[key] = _ifaceEnabledValue(prev, enSel.toLowerCase() === "yes");
  }

  ["type","target_host","target_port","port","listen_ip","frequency","bandwidth","txpower","spreadingfactor","codingrate"].forEach(k=>{
    const v=get(k); if(v!==undefined&&v!==null&&v!=="") iface.params[k]=v;
  });
  _rnsExpandedIdx=null;
  await _rnsSaveToggle();
}

async function _rnsIfaceDelete(idx){
  if(!_rnsCfgCache) return;
  const iface=_rnsCfgCache.interfaces[idx];
  if(!iface) return;
  if(!(await uiConfirm({title:t("txt_confirm_title"), body:t("txt_iface_delete_confirm").replace("{name}", iface.name||""), danger:true}))) return;
  _rnsCfgCache.interfaces.splice(idx,1);
  if(_rnsExpandedIdx===idx) _rnsExpandedIdx=null;
  await _rnsSaveToggle();
}
