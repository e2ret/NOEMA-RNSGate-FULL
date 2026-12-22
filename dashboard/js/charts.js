(function(){
  const cv=document.getElementById('bg-canvas'),ctx=cv.getContext('2d');
  let W,H,N;
  function resize(){W=cv.width=innerWidth;H=cv.height=innerHeight;}
  function init(){N=[];for(let i=0;i<Math.floor(W*H/18000);i++)N.push({x:Math.random()*W,y:Math.random()*H,vx:(Math.random()-.5)*.3,vy:(Math.random()-.5)*.3,r:Math.random()*1.3+.5,p:Math.random()*6.28});}
  function draw(){
    ctx.clearRect(0,0,W,H);
    N.forEach(n=>{n.x+=n.vx;n.y+=n.vy;n.p+=.02;if(n.x<0||n.x>W)n.vx*=-1;if(n.y<0||n.y>H)n.vy*=-1;});
    for(let i=0;i<N.length;i++)for(let j=i+1;j<N.length;j++){
      const dx=N[i].x-N[j].x,dy=N[i].y-N[j].y,d=Math.sqrt(dx*dx+dy*dy);
      if(d<150){ctx.beginPath();ctx.strokeStyle=`rgba(61,173,220,${(1-d/150)*.32})`;ctx.lineWidth=.8;ctx.moveTo(N[i].x,N[i].y);ctx.lineTo(N[j].x,N[j].y);ctx.stroke();}
    }
    N.forEach(n=>{const a=(Math.sin(n.p)*.5+.5)*.45+.2;ctx.beginPath();ctx.arc(n.x,n.y,n.r,0,6.28);ctx.fillStyle=`rgba(61,173,220,${a})`;ctx.fill();});
    requestAnimationFrame(draw);
  }
  window.addEventListener('resize',()=>{resize();init();draw();});
  resize();init();draw();
})();

// CONFIGS MODE
function cfgMode(mode) {
  // кнопки режима убраны — текстовый редактор всегда виден, интерфейсы — в правой колонке
  const tp = document.getElementById('cfg-text-panel');
  if(tp) tp.style.display = '';
}

// RNODE CONFIG

function rNodeTab(tab) {
  document.getElementById('rnode-tab-status-panel').style.display = tab==='status' ? '' : 'none';
  document.getElementById('rnode-tab-config-panel').style.display = tab==='config' ? '' : 'none';
  document.getElementById('rnode-tab-status').className = 'sys-btn' + (tab==='status' ? ' teal' : '');
  document.getElementById('rnode-tab-config').className = 'sys-btn' + (tab==='config' ? ' teal' : '');
  if(tab==='config') loadRnsConfig();
}

// RNS CONFIG FORM
let _rnsCfgData = null;
const _deletedIfaces = new Set();

// Interface field definitions from official docs
const RNS_IFACE_FIELDS = {
  AutoInterface: [
    {k:'enabled', label:'Enabled', type:'select', opts:['yes','no'], default:'yes'},
    {k:'mode', label:'Mode', type:'select', opts:['full','gateway','access_point','roaming','boundary','internal'], default:'full', hint:'full=default, access_point=radio AP'},
    {k:'group_id', label:'Group ID', type:'text', default:'', hint:'Isolate network segments on same LAN'},
    {k:'devices', label:'Devices (optional)', type:'text', default:'', hint:'e.g. wlan0,eth0'},
    {k:'ignored_devices', label:'Ignored Devices', type:'text', default:''},
    {k:'gravity', label:'Gravity', type:'text', default:'', hint:'Breaks ties with other interfaces on equal-hop paths — higher wins (default 0)'},
  ],
  TCPClientInterface: [
    {k:'enabled', label:'Enabled', type:'select', opts:['yes','no'], default:'yes'},
    {k:'target_host', label:'Target Host', type:'text', default:'', hint:'IP or hostname'},
    {k:'target_port', label:'Target Port', type:'text', default:'4242'},
    {k:'mode', label:'Mode', type:'select', opts:['full','gateway','access_point','roaming','boundary','internal'], default:'full'},
    {k:'network_name', label:'Network Name (IFAC)', type:'text', default:''},
    {k:'passphrase', label:'Passphrase (IFAC)', type:'text', default:''},
    {k:'gravity', label:'Gravity', type:'text', default:'', hint:'Breaks ties with other interfaces on equal-hop paths — higher wins (default 0)'},
  ],
  TCPServerInterface: [
    {k:'enabled', label:'Enabled', type:'select', opts:['yes','no'], default:'yes'},
    {k:'listen_ip', label:'Listen IP', type:'text', default:'0.0.0.0'},
    {k:'listen_port', label:'Listen Port', type:'text', default:'4242'},
    {k:'mode', label:'Mode', type:'select', opts:['full','gateway','access_point','roaming','boundary','internal'], default:'full'},
    {k:'network_name', label:'Network Name (IFAC)', type:'text', default:''},
    {k:'passphrase', label:'Passphrase (IFAC)', type:'text', default:''},
    {k:'gravity', label:'Gravity', type:'text', default:'', hint:'Breaks ties with other interfaces on equal-hop paths — higher wins (default 0)'},
  ],
  BackboneInterface: [
    {k:'enabled', label:'Enabled', type:'select', opts:['yes','no'], default:'yes'},
    {k:'listen_on', label:'Listen IP', type:'text', default:'0.0.0.0', hint:'For listener'},
    {k:'port', label:'Port', type:'text', default:'4242'},
    {k:'remote', label:'Remote Host', type:'text', default:'', hint:'For client connection'},
    {k:'target_port', label:'Remote Port', type:'text', default:'4242'},
    {k:'mode', label:'Mode', type:'select', opts:['full','gateway','access_point','roaming','boundary','internal'], default:'gateway'},
    {k:'gravity', label:'Gravity', type:'text', default:'', hint:'Breaks ties with other interfaces on equal-hop paths — higher wins (default 0)'},
  ],
  RNodeInterface: [
    {k:'enabled', label:'Enabled', type:'select', opts:['yes','no'], default:'yes'},
    {k:'port', label:'Port', type:'text', default:'/dev/ttyUSB0', hint:'e.g. /dev/ttyUSB0 or tcp://10.0.0.1'},
    {k:'frequency', label:'Frequency (Hz)', type:'text', default:'869525000', hint:'e.g. 868000000 for 868 MHz'},
    {k:'bandwidth', label:'Bandwidth (Hz)', type:'select', opts:['7800','10400','15600','20800','31250','41700','62500','125000','250000','500000'], default:'125000'},
    {k:'txpower', label:'TX Power (dBm)', type:'text', default:'17', hint:'Max depends on hardware, e.g. 7-22 dBm'},
    {k:'spreadingfactor', label:'Spreading Factor', type:'select', opts:['7','8','9','10','11','12'], default:'9', hint:'7=fastest, 12=longest range'},
    {k:'codingrate', label:'Coding Rate', type:'select', opts:['5','6','7','8'], default:'8', hint:'5=fastest, 8=longest range'},
    {k:'mode', label:'Mode', type:'select', opts:['full','access_point','gateway','boundary'], default:'full'},
    {k:'id_callsign', label:'ID Callsign', type:'text', default:'', hint:'Optional station ID'},
    {k:'id_interval', label:'ID Interval (s)', type:'text', default:'600'},
    {k:'flow_control', label:'Flow Control', type:'select', opts:['False','True'], default:'False'},
    {k:'airtime_limit_long', label:'Airtime Limit Long (%)', type:'text', default:'', hint:'e.g. 1.5 for EU 868MHz compliance'},
    {k:'airtime_limit_short', label:'Airtime Limit Short (%)', type:'text', default:'', hint:'e.g. 33'},
    {k:'network_name', label:'Network Name (IFAC)', type:'text', default:''},
    {k:'passphrase', label:'Passphrase (IFAC)', type:'text', default:''},
    {k:'gravity', label:'Gravity', type:'text', default:'', hint:'Breaks ties with other interfaces on equal-hop paths — higher wins (default 0)'},
  ],
  I2PInterface: [
    {k:'enabled', label:'Enabled', type:'select', opts:['yes','no'], default:'yes'},
    {k:'connectable', label:'Connectable', type:'select', opts:['yes','no'], default:'yes', hint:'Accept incoming I2P connections'},
    {k:'peers', label:'Peers (b32 addresses)', type:'text', default:'', hint:'Comma-separated .b32.i2p addresses'},
    {k:'mode', label:'Mode', type:'select', opts:['full','gateway','boundary'], default:'full'},
    {k:'network_name', label:'Network Name (IFAC)', type:'text', default:''},
    {k:'passphrase', label:'Passphrase (IFAC)', type:'text', default:''},
    {k:'ifac_size', label:'IFAC Size (bits)', type:'text', default:'', hint:'Default auto, 8-512 bits'},
    {k:'gravity', label:'Gravity', type:'text', default:'', hint:'Breaks ties with other interfaces on equal-hop paths — higher wins (default 0). Set higher here to prefer I2P when a competing path has the same hop count.'},
  ],
  UDPInterface: [
    {k:'enabled', label:'Enabled', type:'select', opts:['yes','no'], default:'yes'},
    {k:'listen_ip', label:'Listen IP', type:'text', default:'0.0.0.0'},
    {k:'listen_port', label:'Listen Port', type:'text', default:'4242'},
    {k:'forward_ip', label:'Forward IP', type:'text', default:'255.255.255.255'},
    {k:'forward_port', label:'Forward Port', type:'text', default:'4242'},
    {k:'gravity', label:'Gravity', type:'text', default:'', hint:'Breaks ties with other interfaces on equal-hop paths — higher wins (default 0)'},
  ],
  SerialInterface: [
    {k:'enabled', label:'Enabled', type:'select', opts:['yes','no'], default:'yes'},
    {k:'port', label:'Serial Port', type:'text', default:'/dev/ttyUSB0'},
    {k:'speed', label:'Baud Rate', type:'select', opts:['9600','19200','38400','57600','115200','230400'], default:'115200'},
    {k:'databits', label:'Data Bits', type:'select', opts:['8','7'], default:'8'},
    {k:'parity', label:'Parity', type:'select', opts:['none','even','odd'], default:'none'},
    {k:'stopbits', label:'Stop Bits', type:'select', opts:['1','2'], default:'1'},
    {k:'gravity', label:'Gravity', type:'text', default:'', hint:'Breaks ties with other interfaces on equal-hop paths — higher wins (default 0)'},
  ],
};

const IFACE_HINTS = {
  AutoInterface: 'Zero-config local LAN/WiFi. Works without any IP infrastructure.',
  TCPClientInterface: 'Connect to a remote TCP server. Use for public nodes like testnet.',
  TCPServerInterface: 'Listen for incoming TCP connections from other peers.',
  BackboneInterface: 'High-performance TCP, preferred on Linux. Compatible with TCP interfaces.',
  RNodeInterface: 'LoRa radio via RNode device. Serial USB or WiFi TCP connection.',
  I2PInterface: 'Anonymous I2P network. Requires i2pd running on system.',
  UDPInterface: 'UDP broadcast. AutoInterface is preferred for local networks.',
  SerialInterface: 'Direct serial port or transparent serial devices.',
};

function inpStyle() {
  return 'width:100%;box-sizing:border-box;background:var(--bg);border:1px solid var(--bd);border-radius:12px;color:var(--tx);font-family:var(--fn);font-size:12px;padding:5px 8px';
}

function renderIfaceField(idx, fieldDef, val) {
  const v = val !== undefined ? val : fieldDef.default;
  const hint = fieldDef.hint ? `<div style="font-size:10px;color:var(--mu);margin-top:2px">${fieldDef.hint}</div>` : '';
  if (fieldDef.type === 'select') {
    const opts = fieldDef.opts.map(o => `<option value="${o}" ${v===o?'selected':''}>${o}</option>`).join('');
    return `<div>
      <div style="font-size:11px;color:var(--mu);margin-bottom:3px">${fieldDef.label}</div>
      <select data-iface="${idx}" data-key="${fieldDef.k}" style="${inpStyle()}">
        ${opts}
      </select>${hint}
    </div>`;
  }
  return `<div>
    <div style="font-size:11px;color:var(--mu);margin-bottom:3px">${fieldDef.label}</div>
    <input data-iface="${idx}" data-key="${fieldDef.k}" value="${esc(v)}" placeholder="${fieldDef.default||''}" style="${inpStyle()}">${hint}
  </div>`;
}

async function loadRnsConfig() {
  try {
    const [d] = await Promise.all([
      fetch(API+'/api/rns_config_parsed').then(r=>r.json()),
      loadRns()
    ]);
    if(d.error){ alert(d.error); return; }
    _rnsCfgData = d;
    _deletedIfaces.clear();
    // Fill [reticulum] fields
    const rns = d.reticulum || {};
    const setVal = (id, key) => { const el = document.getElementById(id); if(el && rns[key]) el.value = rns[key]; };
    setVal('rns-main-transport', 'enable_transport');
    setVal('rns-main-share', 'share_instance');
    setVal('rns-main-siport', 'shared_instance_port');
    setVal('rns-main-icport', 'instance_control_port');
    setVal('rns-main-panic', 'panic_on_interface_error');
    renderIfacesList(d.interfaces);
  } catch(e){ alert('Error loading config: '+e); }
}

let _selectedIface = null;

function renderIfacesList(ifaces) {
  const list = document.getElementById('rns-iface-list');
  const detail = document.getElementById('rns-iface-detail');
  if(!list) return;

  list.innerHTML = (ifaces||[]).map((iface, idx) => {
    const type = (iface.params && iface.params.type) || 'Unknown';
    const color = type.includes('RNode') ? 'var(--teal)' : type.includes('I2P') ? 'var(--am)' : type.includes('TCP')||type.includes('Back') ? 'var(--bl)' : 'var(--mu)';
    const deleted = _deletedIfaces && _deletedIfaces.has(idx);
    return `<div id="iface-list-item-${idx}" onclick="selectIface(${idx})"
      style="padding:10px 14px;cursor:pointer;border-bottom:1px solid var(--bd);user-select:none;${deleted?'opacity:0.3;pointer-events:none;':''}"
      onmouseenter="this.style.background='var(--s2)'" onmouseleave="this.style.background=(_selectedIface===${idx}?'var(--s2)':'')">
      <div style="display:flex;align-items:center;gap:6px">
        ${(()=>{
          if(!(type.includes('TCPClient')||type.includes('TCPServer')||type.includes('Backbone')||type.includes('I2P'))) return '';
          const nameKey = Object.keys(_rnstatusByName).find(k => k.includes(iface.name));
          if(!nameKey) return '';
          const status = _rnstatusByName[nameKey];
          const on = (status||"").startsWith('Up');
          return '<span style="width:7px;height:7px;border-radius:50%;background:'+(on?'var(--gr)':'var(--rd)')+';flex-shrink:0;display:inline-block" title="'+esc(status)+'"></span>';
        })()}
        <div style="font-size:12px;font-weight:600;color:${color}">[[ ${esc(iface.name)} ]]</div>
      </div>
      <div style="font-size:10px;color:var(--mu);margin-top:2px">${esc(type)}</div>
    </div>`;
  }).join('');

  // restore selection
  if(_selectedIface !== null && ifaces && ifaces[_selectedIface]) {
    selectIface(_selectedIface);
  } else if(ifaces && ifaces.length > 0) {
    selectIface(0);
  } else {
    detail.innerHTML = '<div style="color:var(--mu);font-size:12px;margin-top:40px;text-align:center">No interfaces</div>';
  }
}

function selectIface(idx) {
  _selectedIface = idx;
  // highlight
  document.querySelectorAll('[id^="iface-list-item-"]').forEach(el => el.style.background = '');
  const item = document.getElementById('iface-list-item-'+idx);
  if(item) item.style.background = 'var(--s2)';

  const iface = _rnsCfgData && _rnsCfgData.interfaces && _rnsCfgData.interfaces[idx];
  const detail = document.getElementById('rns-iface-detail');
  if(!iface || !detail) return;

  const type = (iface.params && iface.params.type) || 'Unknown';
  const color = type.includes('RNode') ? 'var(--teal)' : type.includes('I2P') ? 'var(--am)' : type.includes('TCP')||type.includes('Back') ? 'var(--bl)' : 'var(--mu)';
  const fields = RNS_IFACE_FIELDS[type] || Object.keys(iface.params||{}).filter(k=>k!=='type').map(k=>({k,label:k,type:'text',default:''}));
  const fieldRows = fields.map(f => renderIfaceField(idx, f, iface.params && iface.params[f.k])).join('');

  detail.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:14px">
      <div style="font-size:13px;font-weight:600;color:${color}">[[ ${esc(iface.name)} ]]</div>
      <div style="display:flex;align-items:center;gap:8px">
        <span style="font-size:11px;color:var(--mu);background:var(--bg);padding:2px 8px;border-radius:12px">${esc(type)}</span>
        <button class="sys-btn rd" style="padding:2px 10px;font-size:11px" onclick="deleteRnsIface(${idx})">DELETE</button>
      </div>
    </div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">${fieldRows}</div>`;
  _noemaEnhanceAllSelects(detail);
}

function collectRnsConfig() {
  const rns = {
    enable_transport: document.getElementById('rns-main-transport').value,
    share_instance: document.getElementById('rns-main-share').value,
    shared_instance_port: document.getElementById('rns-main-siport').value,
    instance_control_port: document.getElementById('rns-main-icport').value,
    panic_on_interface_error: document.getElementById('rns-main-panic').value,
  };

  const ifaceMap = {};
  document.querySelectorAll('[data-iface]').forEach(el => {
    const idx = el.dataset.iface;
    if(!ifaceMap[idx]) ifaceMap[idx] = {};
    const v = el.value.trim();
    if(v) ifaceMap[idx][el.dataset.key] = v;
  });

  const interfaces = (_rnsCfgData.interfaces || [])
    .filter((_, idx) => !_deletedIfaces.has(idx))
    .map((iface, origIdx) => {
      const actualIdx = [...Array(_rnsCfgData.interfaces.length).keys()]
        .filter(i => !_deletedIfaces.has(i))[origIdx] ?? origIdx;
      return {name: iface.name, params: {...iface.params, ...(ifaceMap[actualIdx] || {})}};
    });

  return { reticulum: rns, interfaces };
}

function deleteRnsIface(idx) {
  _deletedIfaces.add(idx);
  _selectedIface = null;
  renderIfacesList(_rnsCfgData.interfaces);
}

function showAddIfaceModal() { _rnsIfaceShowAdd(); }
function hideAddIfaceModal() { _rnsIfaceHideAdd(); }
let _noemaDdActive = null;
function _noemaCloseDd(){
  if(!_noemaDdActive) return;
  _noemaDdActive.menu.remove();
  _noemaDdActive.btn.classList.remove("open");
  _noemaDdActive = null;
}
function _noemaEnhanceSelect(sel){
  if(!sel) return;
  const syncLabel = () => {
    const opt = sel.options[sel.selectedIndex];
    const lbl = sel._noemaBtn && sel._noemaBtn.querySelector(".dd-lbl");
    if(lbl) lbl.textContent = opt ? opt.textContent : (sel.value || "");
  };
  if(sel.dataset.noemaDd === "1"){
    syncLabel();
    return;
  }
  sel.dataset.noemaDd = "1";
  sel.style.display = "none";
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "noema-dd-btn";
  if(sel.style.width && sel.style.width !== "100%") btn.style.width = sel.style.width;
  else if(!sel.style.width) btn.style.width = "auto";
  if(sel.style.fontSize) btn.style.fontSize = sel.style.fontSize;
  if(sel.style.padding) btn.style.padding = sel.style.padding;
  if(sel.style.borderRadius) btn.style.borderRadius = sel.style.borderRadius;
  if(sel.style.marginBottom) btn.style.marginBottom = sel.style.marginBottom;
  btn.innerHTML = `<span class="dd-lbl" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap"></span><svg class="dd-chev" width="12" height="12" viewBox="0 0 12 12" fill="none"><path d="M2.5 4.5L6 8l3.5-3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  sel.parentNode.insertBefore(btn, sel.nextSibling);
  sel._noemaBtn = btn;
  btn._noemaSel = sel;
  sel.addEventListener("change", syncLabel);
  if(typeof MutationObserver !== "undefined"){
    new MutationObserver(syncLabel).observe(sel, {childList:true, subtree:true, attributes:true, attributeFilter:["value"]});
  }
  syncLabel();
}
function _noemaToggleDd(btn){
  const sel = btn._noemaSel || (btn.previousElementSibling && btn.previousElementSibling.tagName === "SELECT" ? btn.previousElementSibling : null);
  if(!sel) return;
  if(_noemaDdActive && _noemaDdActive.btn === btn){ _noemaCloseDd(); return; }
  _noemaCloseDd();
  const rect = btn.getBoundingClientRect();
  const menu = document.createElement("div");
  menu.className = "noema-dd-menu";
  menu.style.minWidth = Math.max(rect.width, 140) + "px";
  menu.style.maxWidth = "calc(100vw - 16px)";
  menu.style.left = Math.min(rect.left, window.innerWidth - Math.max(rect.width, 140) - 8) + "px";
  Array.from(sel.options).forEach((opt) => {
    const item = document.createElement("button");
    item.type = "button";
    const isSel = opt.value === sel.value;
    if(isSel) item.className = "sel";
    const sp = document.createElement("span");
    sp.textContent = opt.textContent;
    item.appendChild(sp);
    if(isSel){
      const ck = document.createElement("span");
      ck.textContent = "✓";
      item.appendChild(ck);
    }
    item.addEventListener("click", (ev) => {
      ev.stopPropagation();
      sel.value = opt.value;
      const lbl = btn.querySelector(".dd-lbl");
      if(lbl) lbl.textContent = opt.textContent;
      _noemaCloseDd();
      sel.dispatchEvent(new Event("change", {bubbles:true}));
    });
    menu.appendChild(item);
  });
  document.body.appendChild(menu);
  const mh = menu.offsetHeight;
  const spaceBelow = window.innerHeight - rect.bottom - 8;
  if(spaceBelow < mh && rect.top > mh + 8){
    menu.style.top = (rect.top - mh - 4) + "px";
  } else {
    menu.style.top = (rect.bottom + 4) + "px";
  }
  btn.classList.add("open");
  _noemaDdActive = { btn, menu };
}
document.addEventListener("click", (e) => {
  const ddBtn = e.target && e.target.closest ? e.target.closest(".noema-dd-btn") : null;
  if(ddBtn){
    e.stopPropagation();
    _noemaToggleDd(ddBtn);
    return;
  }
  if(_noemaDdActive && e.target && e.target.closest && e.target.closest(".noema-dd-menu")) return;
  _noemaCloseDd();
});
document.addEventListener("keydown", (e) => { if(e.key === "Escape") _noemaCloseDd(); });
function _noemaEnhanceAllSelects(root){
  const skip = new Set(["rns-main-transport","rns-main-share","rns-main-panic"]);
  (root || document).querySelectorAll("select").forEach(s => {
    if(!skip.has(s.id)) _noemaEnhanceSelect(s);
  });
}
if(document.readyState === "loading"){
  document.addEventListener("DOMContentLoaded", () => _noemaEnhanceAllSelects(document));
} else {
  _noemaEnhanceAllSelects(document);
}

function renderNewIfaceFields() {
  _noemaCloseDd();
  _noemaEnhanceSelect(document.getElementById('new-iface-type'));
  updateNewIfaceHint();
  const type = document.getElementById('new-iface-type').value;
  const fields = RNS_IFACE_FIELDS[type] || [];
  const box = document.getElementById('new-iface-fields');
  const inpSty = `width:100%;box-sizing:border-box;background:var(--bg);border:1px solid var(--bd);border-radius:8px;color:var(--tx);font-family:var(--fn);font-size:12px;padding:5px 9px`;
  box.innerHTML = fields.map(f => {
    const id = 'new-iface-f-' + f.k;
    if (type === 'RNodeInterface' && f.k === 'port') {
      return renderRNodePortField(id, f, inpSty);
    }
    let input;
    if (f.type === 'select') {
      input = `<select id="${id}" style="${inpSty}">` +
        f.opts.map(o => `<option value="${esc(o)}" ${o===f.default?'selected':''}>${esc(o)}</option>`).join('') +
        `</select>`;
    } else {
      input = `<input id="${id}" value="${esc(f.default||'')}" placeholder="${esc(f.label)}" style="${inpSty}">`;
    }
    return `<div><div style="font-size:10px;color:var(--mu);margin-bottom:3px">${esc(f.label)}</div>${input}</div>`;
  }).join('');
  box.querySelectorAll('select').forEach(_noemaEnhanceSelect);
  if(type === 'RNodeInterface') portFind('new-iface-f-port', 'pf-new', true);
}

function _i18nDict() {
  return I18N[localStorage.getItem("noema-lang")||"en"] || I18N.en;
}

function renderRNodePortField(id, f, inpSty) {
  const _d = _i18nDict();
  return `<div>
    <div style="font-size:10px;color:var(--mu);margin-bottom:3px">${esc(f.label)}</div>
    <div style="display:flex;gap:6px;margin-bottom:6px">
      <button type="button" id="ble-mode-usb" class="sys-btn teal" style="font-size:10px;padding:3px 10px" onclick="bleToggleMode('usb')">${esc(_d.btn_ble_usb)}</button>
      <button type="button" id="ble-mode-ble" class="sys-btn" style="font-size:10px;padding:3px 10px" onclick="bleToggleMode('ble')">${esc(_d.btn_ble_bluetooth)}</button>
    </div>
    <input id="${id}" value="${esc(f.default||'')}" placeholder="${esc(f.label)}" style="${inpSty}">
    <div style="margin-top:6px"><button type="button" class="sys-btn" onclick="portFind('${id}','pf-new')">${esc(t("pf_btn"))}</button></div>
    <div id="pf-new"></div>
    <div id="ble-pair-block" style="display:none;margin-top:8px;padding:10px;background:var(--s2);border:1px solid var(--bd);border-radius:8px">
      <div style="font-size:10px;color:var(--mu);margin-bottom:6px">${esc(_d.txt_ble_pair_hint)}</div>
      <select id="ble-pair-serial-port" style="${inpSty};margin-bottom:6px"><option value="">${esc(_d.txt_ble_loading_ports)}</option></select>
      <button type="button" id="ble-pair-btn" class="sys-btn teal" style="font-size:11px;width:100%" onclick="bleStartPairing()">${esc(_d.btn_ble_pair)}</button>
      <div id="ble-pair-status" style="font-size:10px;margin-top:6px;color:var(--mu)"></div>
    </div>
  </div>`;
}

function bleToggleMode(mode) {
  const usbBtn = document.getElementById('ble-mode-usb');
  const bleBtn = document.getElementById('ble-mode-ble');
  const portInput = document.getElementById('new-iface-f-port');
  const bleBlock = document.getElementById('ble-pair-block');
  if (!usbBtn || !bleBtn || !portInput || !bleBlock) return;
  if (mode === 'ble') {
    usbBtn.className = 'sys-btn'; bleBtn.className = 'sys-btn teal';
    portInput.style.display = 'none';
    bleBlock.style.display = 'block';
    bleLoadSerialPorts();
  } else {
    usbBtn.className = 'sys-btn teal'; bleBtn.className = 'sys-btn';
    portInput.style.display = '';
    bleBlock.style.display = 'none';
  }
}

async function bleLoadSerialPorts() {
  const _d = _i18nDict();
  const sel = document.getElementById('ble-pair-serial-port');
  if (!sel) return;
  sel.innerHTML = `<option value="">${esc(_d.txt_ble_loading_ports)}</option>`;
  try {
    const d = await fetch(API+'/api/ble/serial_ports').then(r=>r.json());
    sel.innerHTML = (d.ports||[]).map(p=>`<option value="${esc(p)}">${esc(p)}</option>`).join('') || `<option value="">${esc(_d.txt_ble_no_ports)}</option>`;
  } catch(e) {
    sel.innerHTML = '<option value="">Error listing ports</option>';
  }
}

async function bleStartPairing() {
  const _d = _i18nDict();
  const portSel = document.getElementById('ble-pair-serial-port');
  const port = portSel ? portSel.value : '';
  const statusEl = document.getElementById('ble-pair-status');
  const btn = document.getElementById('ble-pair-btn');
  if (!port) { statusEl.style.color = 'var(--rd)'; statusEl.textContent = _d.txt_ble_no_port_selected; return; }
  btn.disabled = true;
  statusEl.style.color = 'var(--mu)';
  statusEl.textContent = _d.txt_ble_pairing;
  try {
    const r = await fetch(API+'/api/ble/pair', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({port})});
    const d = await r.json();
    if (d.ok) {
      statusEl.style.color = 'var(--gr)';
      statusEl.textContent = _d.txt_ble_paired.replace('{name}', d.name || d.mac);
      const portInput = document.getElementById('new-iface-f-port');
      if (portInput) portInput.value = 'ble://' + d.mac;
    } else {
      statusEl.style.color = 'var(--rd)';
      statusEl.textContent = 'Error: ' + d.error;
    }
  } catch(e) {
    statusEl.style.color = 'var(--rd)';
    statusEl.textContent = 'Error: ' + e;
  } finally {
    btn.disabled = false;
  }
}
function updateNewIfaceHint() {
  const type = document.getElementById('new-iface-type')?.value;
  const el = document.getElementById('new-iface-hint');
  if(!el) return;
  const hint = (typeof IFACE_HINTS !== 'undefined' && IFACE_HINTS[type]) || '';
  el.textContent = hint;
  el.style.display = hint ? 'block' : 'none';
}
function confirmAddIface() {
  const name = document.getElementById('new-iface-name').value.trim();
  const type = document.getElementById('new-iface-type').value;
  if(!name){ alert('Enter interface name'); return; }
  const fields = RNS_IFACE_FIELDS[type] || [];
  const params = {type};
  fields.forEach(f => {
    const el = document.getElementById('new-iface-f-' + f.k);
    const val = el ? el.value.trim() : (f.default || '');
    if (val !== '') params[f.k] = val;
  });
  // Добавляем в оба кеша для совместимости
  if(!_rnsCfgData) _rnsCfgData = {reticulum:{}, interfaces:[]};
  _rnsCfgData.interfaces.push({name, params});
  if(!_rnsCfgCache) _rnsCfgCache = {reticulum:{}, interfaces:[]};
  if(!_rnsCfgCache.interfaces) _rnsCfgCache.interfaces = [];
  _rnsCfgCache.interfaces.push({name, params});
  _rnsIfaceHideAdd();
  // Сохраняем и перезагружаем
  _rnsSaveToggle();
}

async function saveRnsConfig() {
  const cfg = collectRnsConfig();
  const st = document.getElementById('rns-cfg-status');
  st.style.display='block'; st.style.color='var(--teal)'; st.textContent='Saving...';
  try {
    const r = await fetch(API+'/api/rns_config_save', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(cfg)});
    const d = await r.json();
    if(d.ok) {
      _rnsConfigDirty = true;
      st.textContent = 'Saved — restart dashboard to apply';
      _rnsIfacesLoad();
    } else {
      st.style.color='var(--rd)'; st.textContent='Error: '+d.error;
    }
  } catch(e){ st.style.color='var(--rd)'; st.textContent='Error: '+e; }
}


async function loadCronRnsd(){
  try{
    const d = await fetch(API+"/api/cron/rnsd").then(r=>r.json());
    document.getElementById("cron-rnsd-toggle").checked = d.enabled;
    document.getElementById("cron-rnsd-status").textContent = d.enabled ? "✓ enabled" : "";
  }catch(e){}
}

async function setCronRnsd(enabled){
  const st = document.getElementById("cron-rnsd-status");
  try{
    const d = await fetch(API+"/api/cron/rnsd",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({enabled})}).then(r=>r.json());
    st.textContent = d.enabled ? "✓ enabled" : "disabled";
    st.style.color = d.enabled ? "var(--teal)" : "var(--mu)";
    setTimeout(()=>{ st.textContent = d.enabled ? "✓ enabled" : ""; st.style.color="var(--mu)"; }, 3000);
  }catch(e){ st.textContent="✕ Error"; }
}

async function loadCronWatchdog(){
  try{
    const d = await fetch(API+"/api/cron/tcp_watchdog").then(r=>r.json());
    document.getElementById("cron-watchdog-toggle").checked = d.enabled;
    document.getElementById("cron-watchdog-status").textContent = d.enabled ? "✓ enabled" : "";
  }catch(e){}
}

async function setCronWatchdog(enabled){
  const st = document.getElementById("cron-watchdog-status");
  try{
    const d = await fetch(API+"/api/cron/tcp_watchdog",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({enabled})}).then(r=>r.json());
    st.textContent = d.enabled ? "✓ enabled" : "disabled";
    st.style.color = d.enabled ? "var(--teal)" : "var(--mu)";
    setTimeout(()=>{ st.textContent = d.enabled ? "✓ enabled" : ""; st.style.color="var(--mu)"; }, 3000);
  }catch(e){ st.textContent="✕ Error"; }
}
