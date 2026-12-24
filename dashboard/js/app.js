const API="";
let cfgData={},curCfg=null;
let lxmfMsgs=[];
let _nodeStatuses = {}; // host:port -> bool

function toggleBurger(){const m=document.getElementById("burger-menu");m.classList.toggle("open");}
function closeBurger(){document.getElementById("burger-menu").classList.remove("open");}
function toggleSidebar(force){
  const sb=document.getElementById("sidebar"); if(!sb) return;
  const open=(typeof force==="boolean")?force:!sb.classList.contains("open");
  sb.classList.toggle("open",open); document.body.classList.toggle("sb-open",open);
}
function _syncPageTitle(){
  const sp=document.querySelector(".hub-pill.active span"), pt=document.getElementById("page-title");
  if(sp&&pt) pt.textContent=sp.textContent;
}
function nav(id,el){
  document.querySelectorAll(".hub-pill").forEach(n=>n.classList.remove("active"));
  document.querySelectorAll(".panel").forEach(p=>p.classList.remove("active"));
  el.classList.add("active");
  document.getElementById("panel-"+id).classList.add("active");
  _syncPageTitle();
  document.querySelector(".shell").classList.toggle("on-home", id==="home");
  toggleSidebar(false);
  const main = document.querySelector(".main");
  const _rbf = document.getElementById("rbrowser-frame");
  if(_rbf){ if(id==="rbrowser"){ if(!_rbf.getAttribute("src") || _rbf.getAttribute("src")==="about:blank") _rbf.src = _rbHost; } else if(_rbf.getAttribute("src") && _rbf.getAttribute("src")!=="about:blank") _rbf.src = "about:blank"; }
  const _wdf = document.getElementById("wardrive-frame");
  if(_wdf){
    if(id==="wardrive"){
      _fillWardriveBeaconInput();
      Promise.resolve(_refreshWardriveHost()).then(function(){ _wdf.src = wardriveMapUrl(); });
    } else if(_wdf.getAttribute("src") && _wdf.getAttribute("src")!=="about:blank") _wdf.src = "about:blank";
  }
  if(id==="rbrowser" || id==="wardrive"){ main.style.overflow="hidden"; main.style.padding="0"; }
  else { main.style.overflow=""; main.style.padding=""; }
  // Закрываем PTY SSE если уходим с Logs
  if(id !== "logs" && _ptySSE){ _ptySSE.close(); _ptySSE = null; }
  if(id==="chat") loadChatPanel();
  if(id==="logs") { loadLogs(); setTimeout(_ptyInit, 150); }
  if(id==="monitor"){ loadLxmf(); loadRns(); }
  if(id==="system") checkRnsVersion();
  if(id==="configs") { loadConfigs(); _rnsIfacesLoad(); profLoad(); discLoad(); }

  if(id==="rnode") { loadRnodePanel(); loadInterference(); loadRfActivity(); }
  if(id==="sdr") sdrPanelOpen();
  if(id!=="sdr") sdrPanelClose();
  if(id==="nodes") loadNodesPanel();
  else if(_airTimer){ clearInterval(_airTimer); _airTimer=null; }
  if(id==="home"){ netmapOpen("home"); loadAddressesPanel(); } else netmapClose();
  if(id==="system") nmSettingsOpen();
  if(id==="i2p") loadI2pStatus();
  if(id==="voice"){ loadVoicePanel(); loadRadioPanel(); }
  if(id==="system"){ loadSystem(); loadSystemFiles(); loadTgSettings(); loadCronRnsd(); loadCronWatchdog(); loadAccessSettings(); loadChatAccessSettings(); loadRoomSettings(); _loadChatDisplayName(); _loadChatPropagationNode(); _initSysPanel(); const pm=document.getElementById("polling-mode"); if(pm){ pm.value = localStorage.getItem("noema_polling_mode") || "fast"; if(typeof _noemaEnhanceSelect==="function") _noemaEnhanceSelect(pm); } }
}

function _updateTopTicker(){
  const box = document.getElementById("pg-ticker");
  const trk = document.getElementById("pg-ticker-track");
  if(!box || !trk) return;
  const issues = (typeof _diagActive === "function") ? _diagActive() : ((typeof _diag !== "undefined" && Array.isArray(_diag)) ? _diag : []);
  let cls = "";
  let msg = "";
  if(issues.length){
    cls = issues.some(i => i.level === "error") ? "err" : "warn";
    msg = issues.map(i => {
      const k = (i.kind === "down" && /^(TCP|Backbone|I2P)/i.test(i.iface || "")) ? "down_net" : i.kind;
      const tpl = t("diag_" + k) || (i.kind + " (" + (i.iface || "") + ")");
      return "⚠ " + tpl.replace("{name}", i.iface || "").replace("{n}", i.count ?? "").replace("{why}", "");
    }).join("   ·   ");
  } else {
    const cpu = document.getElementById("m-cpu")?.textContent || "—";
    const ram = document.getElementById("m-ram")?.textContent || "—";
    const temp = document.getElementById("m-temp")?.textContent || "—";
    const nodes = document.getElementById("hn-nodes")?.textContent || "—";
    const ifaces = document.getElementById("hn-ifaces")?.textContent || "—";
    const sent = document.getElementById("m-lxmf-sent")?.textContent || "0";
    const recv = document.getElementById("m-lxmf-recv")?.textContent || "0";
    const ru = (localStorage.getItem("noema-lang") || "en") === "ru";
    const parts = [
      (ru ? "СИСТЕМА В НОРМЕ" : "SYSTEM OK"),
      `CPU ${cpu}`,
      `RAM ${ram}`,
      temp
    ];
    if(nodes !== "—") parts.push(`${ru ? "Узлы" : "Nodes"} ${nodes}`);
    if(ifaces !== "—") parts.push(`${ru ? "Интерфейсы" : "Ifaces"} ${ifaces}`);
    parts.push(`LXMF ${sent}/${recv}`);
    msg = parts.join(" · ");
  }
  box.className = "pg-ticker" + (cls ? " " + cls : "");
  const segs = trk.querySelectorAll(".pg-ticker-seg");
  if(segs.length >= 2){
    segs.forEach(s => { if(s.textContent !== msg) s.textContent = msg; });
  } else if(trk.textContent !== msg){
    trk.textContent = msg;
  }
}
setInterval(_updateTopTicker, 4000);
setTimeout(_updateTopTicker, 1500);

function toast(msg,ok=true){
  const t=document.getElementById("toast");
  t.textContent=msg;
  t.style.background=ok?"var(--gr)":"var(--rd)";
  t.classList.add("show");
  setTimeout(()=>t.classList.remove("show"),2000);
}
// older code calls showToast(): same toast, shown as an error when the text starts with ✕
function showToast(msg){ toast(msg, !String(msg).startsWith("✕")); }

function esc(s){return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;")}
function cssVar(name){return getComputedStyle(document.documentElement).getPropertyValue(name).trim()}

// ─── i18n ────────────────────────────────────────────────────────────────
const I18N = {
  en: {
    nav_netmap: "Map", nm_credit: "IP geolocation by DB-IP.com (CC BY 4.0) · map: Natural Earth", nm_legend_home: "Gateway", nm_home: "Gateway",
    nm_st_up: "Connected", nm_st_down: "No link", nm_st_unknown: "Unknown", nm_st_off: "Off",
    nm_no_links: "No interfaces with a remote host in the Reticulum config.",
    nm_reason_private: "private address", nm_reason_dns: "name not resolved", nm_reason_no_db: "no geo database", nm_reason_no_lib: "maxminddb not installed", nm_reason_not_found: "not in the database", nm_reason_db_error: "database error",
    nm_db_missing: "The geo database is not installed, so connections can't be placed on the map.", nm_db_upload: "Choose file…", nm_db_uploading: "Uploading and unpacking, this can take a minute…", nm_hint_origin: "Set where your gateway is (System → Globe) to draw the arcs.", nm_hint_db: "Install the geo database (System → Globe) to see cities.", nm_hint_open: "Open settings", sec_globe: "Globe (home page)", home_panel_globe: "Globe", home_panel_svc: "Services", home_panel_arch: "Architecture", nm_anim_toggle: "Pause / resume globe animation", nm_origin_tip: "Tip: right-click your place on openstreetmap.org and copy the coordinates.", nm_db_hint: "Choose the geo database file: ipcity.bin (from Noema Snitch) or dbip-city-lite.mmdb (db-ip.com).", nm_db_download: "Download (~100 MB)", nm_db_update: "Update", nm_db_progress: "Downloading…", nm_db_ok: "Database: DB-IP City Lite, {date}",
    nm_db_nolib: "Geo library is installing… wait a few seconds and refresh. If this stays, run Update NOEMA once.",
    nm_origin_hint: "Set where this gateway is: the arcs start from this point.", nm_lat: "Latitude", nm_lon: "Longitude", nm_label: "Name", nm_pick: "Pick on globe", nm_save: "Save", nm_change: "Change",
    flt_hops: "Hops", flt_any: "Any", flt_tcp_hint: "Show only nodes whose announces reached us over TCP / the network (not LoRa) — works together with the other filters",
    sec_monitoring: "Monitoring", sec_network: "Network", sec_messaging: "Messaging", sec_system: "System",
    nav_services: "Services", nav_configs: "Configs", nav_addresses: "Addresses",                                  
    nav_monitor: "Monitor", nav_rnode: "RNode", nav_sdr: "SDR", nav_nodes: "Nodes", nav_air: "Air", nav_i2p: "I2P", nav_nomadnet: "Nomadnet",
    txt_air_hint: "Packets this gateway's Reticulum already accepted. Announces stay on Nodes. Data, link and proof packets show up here, with the RSSI and SNR of that reception when it came from the RNode. The radio stays on the network. Frames the radio itself dropped are not in this log.",
    txt_air_empty: "No packets yet.", air_f_rnode: "RNode", air_col_via: "Via",
    air_announce: "announce", air_data: "data", air_link: "link", air_proof: "proof", air_other: "other",
    col_time: "Time",
        nav_voice: "Voice", sec_voice: "Voice", sec_voice_rooms: "Rooms", sec_voice_bt: "Bluetooth headset",
    sec_voice_radio: "3. Radio (LXST station)",
    txt_voice_radio_hint: "Broadcast a stream URL as an LXST call. Listeners dial the Call ID from Sideband / rnphone (SHQ, half duplex) or radio-lxst player.",
    ph_radio_name: "Station name", ph_radio_url: "https://…/stream.mp3",
    txt_radio_slots: "Slots", txt_radio_call_id: "Call ID",
    btn_radio_start: "ON AIR", btn_radio_stop: "OFF AIR",
    toast_radio_on: "Radio on air", toast_radio_off: "Radio off air",
    txt_radio_need_url: "Paste a stream URL first",
    txt_voice_hint: "You host a voice server. Share your hash. Guests connect to you.",
    sec_voice_host: "1. Your server (people join you)",
    sec_voice_main: "Main",
    sec_voice_settings: "Settings",
    sec_voice_service: "Service",
    txt_voice_host_how: "You host. Copy this hash and send it to others. Then open a room with Talk Here and speak on the headset.",
    txt_voice_bt_hint: "Put the headset in pairing mode, then find it.",
    txt_voice_bt_simple: "Put the headset in pairing mode (LED blinks), then find it and tap it.",
    txt_voice_bt_no_audio: "No headset found. Pairing mode, then Find again.",
    txt_voice_bt_pick_one: "Tap a headset to connect.",
    txt_voice_bt_headset: "Headset",
    txt_voice_bt_use: "Connect",
    txt_voice_bt_scanning: "Looking for headsets…",
    txt_voice_bt_working: "Connecting {name}…",
    txt_voice_bt_preparing: "Preparing audio…",
    txt_voice_bt_fail: "Could not connect. Pairing mode and try again.",
    txt_voice_bt_wake: "Headset did not answer. Open the case, pairing mode (LED blinks), Find → tap again.",
    txt_voice_bt_log: "Details",
    txt_voice_bt_connected: "CONNECTED",
    txt_voice_bt_paired: "PAIRED",
    txt_voice_bt_none: "No headset linked",
    txt_voice_bt_unpairing: "Removing pairing…",
    txt_voice_bt_unpair_confirm: "Forget headset “{name}” on this gateway?",
    toast_voice_bt_ok: "Headset connected",
    toast_voice_bt_unpaired: "Pairing removed",
    txt_voice_room_addr: "Hash to share", txt_voice_dialin_addr: "Voice dial-in",
    txt_voice_join_how: "Share your hash. Guests paste it and connect.",
    sec_voice_remote: "2. Join someone else’s server",
    txt_voice_remote_hint: "Only when you visit another host. Paste THEIR hash (not yours), pick room, Connect.",
    ph_voice_remote_hash: "Their hash (not yours)",
    ph_voice_remote_room: "Room (Talk)", ph_voice_remote_pass: "Password (optional)",
    btn_voice_remote_connect: "CONNECT",
    txt_voice_create: "Create room", txt_voice_rooms_hint: "Talk Here = you enter that room on YOUR server with the headset.", txt_voice_volume: "Listen volume (USB/BT)", txt_voice_ptt: "Push to talk",
    btn_voice_copy_join: "COPY", btn_voice_local_talk: "TALK HERE", btn_voice_local_stop: "HANG UP",
    txt_voice_local_on: "IN A ROOM",
    txt_voice_local_remote: "ON SOMEONE ELSE’S SERVER",
    txt_voice_local_starting: "Connecting…",
    txt_voice_local_need_pass: "This room needs a password",
    txt_voice_remote_need_hash: "Paste THEIR hash (32 hex), not yours",
    toast_voice_join_copied: "Hash copied — send this to guests",
    toast_voice_local_on: "In the room — speak on the headset",
    toast_voice_local_off: "Hung up",
    txt_voice_need_addr: "Hash not ready — press START first",
    txt_voice_remote_self: "That is YOUR hash. Guests connect to you — you use Talk Here on a room.",
    txt_voice_call_in: "INCOMING CALL",
    txt_voice_call_active: "CALLER IN ROOM",
    txt_voice_call_waiting: "Phone is calling dial-in → {room}",
    txt_voice_call_waiting_gw: "Another gateway joined → {room}",
    txt_voice_call_connected: "Caller in {room}: {caller}",
    btn_voice_call_answer: "ANSWER / JOIN TALK",
    btn_voice_call_reject: "REJECT",
    toast_voice_call_answered: "Joining Talk — put the headset on",
    toast_voice_call_rejected: "Call rejected",
    txt_voice_profile: "Codec / quality", txt_voice_seats_lbl: "Seats",
    txt_voice_no_rooms: "No rooms yet", txt_voice_locked: "password", txt_voice_seats: "seats",
    txt_voice_need_name: "Enter a room name", txt_voice_delete_confirm: "Delete room “{name}”?",
    vp_opus_high: "Clear talk", vp_opus_med: "Normal talk", vp_opus_low: "Light talk",
    vp_c2_3200: "Radio, strong link", vp_c2_2400: "Radio, OK link", vp_c2_1200: "Radio, weak link", vp_c2_700: "Radio, tiny link",
    vp_music_low: "Music, low", vp_music_med: "Music, mid", vp_music_high: "Music, high",
    ph_voice_room_name: "Room name", ph_voice_room_pass: "Password (optional)", ph_voice_room_desc: "Description (optional)",
    btn_voice_create: "CREATE ROOM", btn_bt_find: "FIND HEADSET", btn_bt_scan: "FIND HEADSET", btn_bt_unpair: "FORGET",
    btn_echo_bot: "Echo /ping", tip_echo_bot: "Auto-reply to /ping or /signal with RSSI, SNR, hops and interface",
    toast_echo_on: "Echo /ping bot enabled", toast_echo_off: "Echo /ping bot disabled",
    toast_voice_room_created: "Room created — voice server restarted", toast_voice_room_deleted: "Room deleted",
    toast_copied: "Copied",
    nav_chat: "Chat", nav_logs: "Logs", nav_system: "System", nav_wardrive: "Wardrive map", wardrive_map_hint: "coverage points received by this gateway", wardrive_beacon_label: "Beacon hash", wardrive_beacon_ph: "paste from the phone", wardrive_beacon_apply: "Show", wardrive_beacon_clear: "All", wardrive_saved_label: "Saved", wardrive_beacon_del: "Delete", wardrive_beacon_rename: "Rename", wardrive_beacon_name_ph: "Beacon name",
    wardrive_db_clear: "Clear DB", wardrive_db_clear_confirm: "Delete all coverage points from the wardrive database on this gateway?", wardrive_db_clear_done: "Deleted {n} points",
    nav_group_network: "Network", nav_group_monitoring: "Monitoring",
    nav_group_apps: "Apps", nav_group_settings: "Settings",
    sec_quick_commands: "Quick Commands", sec_maintenance: "Maintenance", sec_system: "System",
    sec_backup_restore: "Backup & Restore", sec_versions: "Versions", sec_chat_settings: "Chat Settings",
    sec_chat_private: "Private chat", sec_chat_room: "Common room",
    btn_update_available: "UPDATE AVAILABLE",
    txt_git_missing: "Git is not installed on the phone, so the update button stays hidden.",
    txt_git_failed: "Git could not reach GitHub, so the update button stays hidden.",
    btn_update_noema: "⬆ Update NOEMA",
    txt_noema_update_confirm: "Update NOEMA from GitHub and restart services?",
    txt_noema_update_title: "⬆ Update NOEMA",
    txt_noema_update_body: "Will run:<br>• pull latest code from GitHub<br>• apply dashboard and gateway files<br>• restart NOEMA services<br><br>The page may reload when the dashboard restarts.",
    btn_noema_update_go: "⬆ Update",
    txt_noema_update_notes: "What’s in this update?",
    txt_chat_display_name: "Chat display name", txt_chat_display_name_hint: "Visible to other LXMF clients as your gateway name",
    txt_propagation_node: "LXMF Propagation Node", txt_propagation_node_hint: "Where offline messages are picked up from. Pick any node from the PropNode tab in Nodes — takes effect immediately, no restart needed.",
    txt_room_name: "Room name",
    txt_room_name_hint: "Title of the shared room in the chat list on this gateway.",
    txt_room_hub: "Group Hub mode (/join, /leave, /who, /history)",
    txt_room_hub_hint: "Allows Sideband, Columba and MeshChat users to join the room via LXMF commands and relays their messages to all members.",
    txt_room_send_partial: "Room delivery problem:",
    txt_room_members: "Members",
    txt_room_members_hint: "LXMF addresses of room members (gateways or clients). A post in the room is sent to each of them.",
    txt_room_empty_members: "No members yet.",
    txt_room_default: "Common",
    txt_room_peers: "{n} members",
    txt_room_badge: "Room",
    txt_chat_storage: "History and files",
    txt_rate_limit: "Rate limit (msgs/min)",
    txt_cooldown: "Cooldown (sec)",
    sec_bridge_access: "Bridge Access Control", sec_chat_access: "Chat Access Control",
    sys_tab_ops: "Operations", sys_tab_access: "Chat & Access", sys_tab_globe: "Globe", sys_tab_versions: "Versions / Support", sys_tab_telegram: "Telegram / Globe", sec_svc_addr: "Services & addresses",
    svc_desc_dashboard: "Web UI & RNS", svc_desc_bridge: "LXMF ↔ MQTT", svc_desc_i2pd: "I2P tunnel", svc_desc_nomadnet: "Node & pages", svc_desc_lxmd: "Propagation", svc_desc_rbrowser: "Page browser", svc_desc_wd_bot: "LoRa beacons", svc_desc_wd_map: "Coverage map", svc_desc_voice: "LXST voice", svc_desc_radio: "LXST stream",
    sec_net_summary: "Network summary", hn_nodes: "Nodes", hn_lora: "LoRa peers", hn_ifaces: "Interfaces", hn_lxmd: "lxmd queue",
    sec_telegram: "Telegram Notifications",
    sec_support: "Support / error report",
    txt_support_hint: "Collects service logs, versions and redacted configs (no identities, no passwords) into a zip you can download and share yourself.",
    txt_support_note: "What went wrong",
    txt_support_contact: "Your contact (optional)",
    ph_support_note: "e.g. wardrive_map failed after update, port 5001 busy…",
    ph_support_contact: "Telegram @name or email",
    btn_support_download: "Collect & download",
    txt_support_working: "Collecting logs…",
    txt_support_done: "Report ready: {id} ({size} bytes)",
    txt_support_failed_svcs: "Inactive/failed: {list}",
    col_type: "Type", col_hash: "Address", col_name: "Name", col_hops: "Hops", col_last_seen: "Last seen",
    col_region: "Region", col_tcp: "TCP", col_first_seen: "First seen",
    ph_nodes_search: "Search by name, hash or type…",
    filter_all: "All", txt_nodes_loading: "Loading…",
    sec_interference: "⚡ Interference Events", txt_interference_empty: "No interference events detected.",
    sec_rf_activity: "📡 RF Activity (LoRa)", txt_rf_activity_empty: "No LoRa packets received yet.",
    sec_sdr: "SDR Spectrum", txt_sdr_gain: "Gain", txt_sdr_preset: "Range", btn_sdr_start: "▶ START", btn_sdr_stop: "■ STOP",
    opt_sdr_preset_auto: "Full band (auto)",
    opt_sdr_preset_ru_lora: "RU LoRa overview (868.0–869.2)",
    opt_sdr_preset_mt_ru: "Meshtastic RU (868.70–869.20)",
    opt_sdr_preset_mt_ru_s2: "Meshtastic RU slot2 · Moscow/SPb/… (869.075)",
    opt_sdr_preset_mt_nsk: "Meshtastic Novosibirsk slot1 (868.825)",
    opt_sdr_preset_mt_eu: "Meshtastic EU868 (869.40–869.65)",
    opt_sdr_preset_mc_mow: "MeshCore Moscow / Ivanovo (868.731)",
    opt_sdr_preset_mc_spb: "MeshCore SPb (868.856)",
    opt_sdr_preset_rns_mow: "Reticulum Moscow (868.825)",
    txt_sdr_band_ru_lora: "RU LoRa overview",
    txt_sdr_band_mt_ru: "Meshtastic RU",
    txt_sdr_band_mt_ru_s2: "Meshtastic RU slot2",
    txt_sdr_band_mt_nsk: "Meshtastic Novosibirsk",
    txt_sdr_band_mt_eu: "Meshtastic EU868",
    txt_sdr_band_mc_mow: "MeshCore Moscow",
    txt_sdr_band_mc_spb: "MeshCore SPb",
    txt_sdr_band_rns_mow: "Reticulum Moscow",
    txt_sdr_marker_mt_eu: "Meshtastic EU868 default",
    txt_sdr_marker_mt_us: "Meshtastic US915 default",
    txt_sdr_marker_mt_ru: "Meshtastic RU slot2",
    txt_sdr_marker_rns_mow: "RNS Moscow · Meshtastic NSK",
    txt_sdr_marker_mc_mow: "MeshCore Moscow",
    txt_sdr_marker_mc_spb: "MeshCore SPb",
    txt_sdr_missing_title: "rtl_power not found",
    txt_sdr_missing_body: "Install the RTL-SDR Blog driver fork first (needed for V4 dongles — the stock apt package is too old):",
    txt_sdr_hint: "Raw RF around the LoRa band — separate from the RNode's own RSSI/SNR, useful for spotting other transmitters or interference. Needs its own RTL-SDR USB receiver. Minimum: ~1GB free RAM and a Pi 4 / Pi Zero 2W class board or better — not recommended on an Orange Pi Zero (512MB).",
    txt_sdr_hover_hint: "Hover the waterfall to read a point's exact frequency and level",
    opt_sdr_preset_custom: "Custom range…",
    txt_sdr_save_preset_title: "Save current range as a preset",
    txt_sdr_delete_preset_title: "Delete this preset",
    txt_sdr_set_range_first: "Set a valid range first",
    txt_sdr_preset_name_prompt: "Preset name:",
    txt_sdr_preset_saved: "Preset saved",
    txt_sdr_confirm_delete_preset: "Delete preset \"{name}\"?",
    txt_sdr_mode: "Mode", opt_sdr_mode_waterfall: "Waterfall", opt_sdr_mode_packets: "Packet Detect",
    txt_sdr_protocol: "Protocol",
    opt_sdr_pkt_mt_ru_s2: "Meshtastic RU slot2 · Moscow/SPb/… (869.075 / BW250)",
    opt_sdr_pkt_mt_nsk: "Meshtastic Novosibirsk slot1 (868.825 / BW250)",
    opt_sdr_pkt_mt_ru: "Meshtastic RU scan (868.70–869.20 / BW250)",
    opt_sdr_pkt_mt_eu: "Meshtastic EU868 (SF11/BW250)", opt_sdr_pkt_mt_us: "Meshtastic US915 (SF11/BW250)",
    opt_sdr_pkt_mc_mow: "MeshCore Moscow / Ivanovo (868.731 / BW62.5)",
    opt_sdr_pkt_mc_spb: "MeshCore SPb (868.856 / BW62.5)",
    opt_sdr_pkt_mc_us: "MeshCore US/Canada (SF7/BW62.5)", opt_sdr_pkt_mc_eu: "MeshCore EU/UK (SF8/BW62.5, scan recommended)",
    opt_sdr_pkt_rns_mow: "Reticulum Moscow (868.825 / BW125)",
    opt_sdr_pkt_custom: "Custom…",
    txt_sdr_sf: "SF", txt_sdr_bw: "BW", txt_sdr_all_sf: "all SF",
    txt_sdr_pkt_missing_title: "rtl_sdr / lorarx not found",
    txt_sdr_pkt_missing_body: "Needs RTL-SDR tools (same driver as Waterfall mode) plus lorarx, the LoRa packet decoder — both are built automatically by install.sh. To build lorarx by hand instead:",
    txt_sdr_pkt_hint: "Actual LoRa PHY demodulation (SF/BW/CR/level/SNR per packet) via lorarx — not just a power sweep. Metadata only: payload bytes are never stored, parsed, or decrypted, so this can't show message content, only that a matching packet was heard. Mutually exclusive with Waterfall mode — both need the same USB receiver.",
    txt_sdr_pkt_empty: "No packets detected yet.",
    txt_sdr_pkt_recent: "recent",
    txt_sdr_scan: "Scan", txt_sdr_scan_title: "Cycle through several frequencies automatically instead of needing the exact one",
    txt_sdr_rx_ok: "RTL-SDR connected", txt_sdr_rx_busy: "RTL-SDR in use", txt_sdr_rx_missing: "RTL-SDR not connected",
    txt_sdr_rx_missing_hint: "No RTL-SDR USB receiver detected — plug it in and refresh",
    txt_sdr_scanning: "Scanning",
    btn_ports: "Ports", btn_rnstatus: "RNStatus", btn_restart_rnsd: "Restart Core Services", btn_health_check: "🩺 Health Check",
    btn_restart_lxmf: "Restart LXMF", btn_memory: "Memory", btn_uptime: "Uptime",
    btn_restart_dash: "Restart Dashboard", btn_reboot: "Reboot", btn_reset_identity: "Reset All Identity",
    btn_download_backup: "Download Backup", btn_restore: "Restore",
    btn_save_limits: "Save limits", btn_clean_files: "Clean files now", btn_clear_history: "Clear all history",
    txt_restart_rnsd_night: "Restart core services every night at 04:00 (frees memory)",
    txt_tcp_watchdog: "TCP watchdog: auto-restart on dropped TCP interfaces (every 5 min)",
    txt_bridge_whitelist_only: "Only allow messages from whitelisted addresses",
    txt_chat_whitelist_only: "Only allow chat messages from whitelisted addresses",
    txt_chat_spam_filter: "Drop Monero MMS spam",
    txt_chat_spam_filter_hint: "An inbound message whose text is an mms_adapter bootstrap envelope is not saved.",
    txt_blocked_lxmf: "Blocked LXMF addresses",
    txt_blacklist_empty: "Nobody is blocked.",
    txt_blacklist_bad: "Address must be 32 hex characters.",
    txt_block_confirm: "Block this address? Messages from it will be dropped, and this chat will be deleted on the gateway.",
    txt_bridge_restart_note: "Changes automatically restart the LXMF Bridge.",
    txt_chat_applies_note: "Applies immediately, no restart needed.",
    txt_max_msgs: "Max messages per contact", txt_max_files_mb: "Max files folder size (MB)",
    sec_arch_live: "System architecture — live", btn_restart_all: "restart all", btn_announce: "📡 Announce",
    btn_start: "start", btn_stop: "stop", btn_restart: "restart",
    btn_cfg_text: "TEXT", btn_cfg_form: "RETICULUM FORM", btn_save: "Save",
    btn_load: "↻ LOAD", btn_save_restart: "SAVE & RESTART", btn_add_interface: "+ ADD INTERFACE",
    sec_reticulum: "Reticulum", sec_interfaces: "Interfaces", txt_select_interface: "Select an interface",
    txt_add_interface_title: "Add Interface", txt_interface_name: "Interface Name", txt_type: "Type",
    btn_add: "ADD", btn_cancel: "CANCEL",
    btn_ble_usb: "USB / TCP", btn_ble_bluetooth: "Bluetooth", btn_ble_pair: "Pair via Bluetooth",
    txt_ble_pair_hint: "Connect the RNode via USB, then pair it over Bluetooth. USB is only needed for this one-time setup — unplug it afterwards.",
    txt_ble_no_ports: "No serial device found — plug in the RNode",
    txt_ble_loading_ports: "Loading ports...",
    txt_ble_no_port_selected: "No serial port selected",
    txt_ble_pairing: "Pairing... this can take up to 30s, do not unplug yet.",
    txt_ble_paired: "Paired: {name} — you can unplug USB now.",
    sec_gateway_addresses: "Gateway Addresses",
    txt_lxmf_bridge: "LXMF Bridge", txt_i2p_address: "I2P Address (b32)",
    txt_nn_node: "Nomadnet Node", txt_nn_chat: "Nomadnet Chat", txt_noema_chat: "NOEMA Chat",
    txt_voice_room: "NOEMA Voice", txt_voice_dialin: "Voice dial-in",
    txt_lxmd_prop: "lxmd Propagation",
    txt_lxmd_prop_missing: "Start lxmd first so its propagation address is created",
    btn_use_own_lxmd: "Own lxmd",
    toast_lxmd_nomadnet_off: "lxmd started (Nomadnet propagation node disabled to avoid conflict)",
    txt_nn_display_name: "Node name", ph_nn_node_name: "NOEMA RNSGate",
    txt_nn_node_name_hint: "Visible to other peers in announces — helps tell multiple gateways apart",
    toast_nn_name_saved: "Node name saved", toast_nn_name_error: "Could not save node name",
    txt_addr_bridge_desc: "For receiving commands from Reticulum to MQTT / Home Assistant. Add as a contact in any LXMF client.",
    txt_addr_i2p_desc: "Anonymous connection without public IP. Share with another gateway.",
    txt_addr_nn_node_desc: "Gateway info page in the Reticulum network.",
    txt_addr_nn_chat_desc: "IRC-style chat in the Nomadnet network. Open in Nomadnet browser.",
    txt_addr_noema_chat_desc: "LXMF address of the gateway chat. Add as a contact in any LXMF client to message the gateway directly.",
    txt_addr_voice_room_desc: "Live voice rooms on this gateway. Connect with a Reticulum voice client using this hash.",
    txt_addr_voice_dialin_desc: "Phone / rnphone dial-in number. Callers land in the Talk room.",
    txt_addr_lxmd_prop_desc: "Dedicated LXMF store-and-forward propagation node (lxmd).",
    ifg_radio: "Radio", ifg_net: "Network", ifg_other: "Local", ifg_off: "Disabled ({n})",
    prof_title: "Interface profiles", prof_btn: "Profiles", disc_btn: "Discovered", ifg_on: "Active", ph_iface_search: "Filter interfaces…", prof_hint: "A profile is a set of interfaces that are on together. Applying it turns all other interfaces off. The configuration is backed up first; restart the dashboard afterwards.",
    prof_def_home: "Home", prof_def_hike: "Hike",
    prof_new: "+ New", prof_will: "Applying “{name}”:", prof_on: "turn on: {list}", prof_off: "turn off: {list}", prof_same: "Nothing to change: the interfaces already match this profile.",
    prof_apply: "Apply", prof_edit: "Edit", prof_delete: "Delete", prof_confirm: "Change the interface settings and write the Reticulum config? A backup copy is made first.",
    prof_done: "Done. Backup: {file}. Restart the dashboard for the change to take effect.", prof_restart: "Restart dashboard", prof_none: "no interfaces",
    disc_search: "Search by name or address", disc_t_all: "All", disc_t_tcp: "TCP", disc_t_tor: "Tor", disc_t_i2p: "I2P", disc_t_radio: "Radio", disc_new: "Only new", disc_s_km: "By distance", disc_s_hops: "By hops", disc_s_age: "By freshness", disc_count: "Shown {n} of {all}",
    reach_copy: "Copy address", reach_path: "Request path", reach_probe: "Probe", reach_wait_path: "Asking the network for a path…", reach_wait_probe: "Sending a probe, up to 15 s…",
    reach_nopath: "No path found in {s} s. The node may be offline or too far; try again later.", reach_found: "Path found in {s} s: {hops} hops.", reach_known: "Path is known: {hops} hops.", reach_via: "Interface: {i}",
    reach_probe_ok: "The node answered: round trip {ms} ms over {hops} hops.", reach_probe_silent: "No answer to the probe. Many nodes do not answer probes (only Reticulum transport nodes that allow it do), so silence does not mean the node is down.",
    reach_probe_unknown: "The address is not known yet (no announce heard). Try Request path first.", reach_probe_no_path: "No path to the probe address of this node. It probably does not answer probes.", reach_probe_send: "The probe could not be sent.",
    pf_btn: "Find port", pf_none: "No USB device found. Check the cable (it must carry data, not only power), plug the RNode in and press again.", pf_found: "Found on the gateway ({n}). Tap one to use it:",
    pf_auto: "Port found and filled in: {p}", pf_cfg: "already used by {n}", pf_stable: "stays the same after a reboot",
    ago_min: "min", ago_h: "h", ago_d: "d", disc_km: "km from the gateway",
    disc_title: "Discovered interfaces", disc_hint: "Other nodes announce their public interfaces (hubs, radio). Nothing is connected by itself: press Add to write one into the Reticulum config (backup first), then restart the dashboard.",
    disc_off: "Interface discovery is off. Turn it on to listen for announcements; this writes discover_interfaces = yes to the config (backup first) and needs a restart.", disc_on_btn: "Turn on discovery",
    disc_empty: "Nothing found yet. Announcements arrive slowly, give it a few hours.", disc_add: "Add", disc_added: "in config", disc_confirm: "Add “{name}” to the Reticulum config? A backup copy is made first.",
    disc_done: "Added “{name}”. Backup: {file}. Restart the dashboard for the change to take effect.", disc_hops: "hops", disc_prot: "needs a network name / key (included)", disc_radio: "radio: configure it with your own device",
    disc_st_available: "available", disc_st_unknown: "not heard for a day", disc_st_stale: "not heard for 3 days", disc_ago: "heard {t} ago", disc_enabled_done: "Discovery is on. Backup: {file}. Restart the dashboard.",
    prof_name: "Profile name", prof_members: "Interfaces that stay on:", prof_save: "Save", prof_cancel: "Cancel", prof_del_confirm: "Delete the profile “{name}”?", prof_err: "Error: {e}",
    diag_title: "Interface diagnostics", diag_ok: "No interface problems found.",
    diag_rns_conflict: "RNS ownership conflict ({name})", diag_rns_conflict_a: "Dashboard is not the primary Reticulum owner. Restart dashboard so clients reconnect cleanly.",
    diag_high_cpu: "High gateway CPU load ({n}%)", diag_high_cpu_a: "Open System -> Quick Commands -> Health Check to inspect top processes.",
    diag_lxmd_bloat: "Large lxmd queue ({n} msgs)", diag_lxmd_bloat_a: "Check message_storage_limit in ~/.lxmd/config or clean old propagation files.",
    diag_down_net: "{name}: the hub does not respond", diag_down_net_a: "The hub may be switched off, or it may not let your address in. If you do not need this hub, disable it in Configs: a dead network interface only loads the gateway.",
    diag_down: "{name}: the interface is offline", diag_down_a: "Check the cable, power or address of this interface, then restart the dashboard. If you do not need it, disable it in Configs.",
    diag_reset: "{name}: the connection broke {n} times in 30 minutes ({why})", diag_reset_a: "The remote hub may be offline or may be refusing your address. If this keeps repeating and you do not need this hub, disable it in Configs: a dead network interface only loads the gateway.",
    diag_restarts: "The dashboard was started {n} times in 12 hours", diag_restarts_a: "Some public hubs may temporarily refuse an address after many short connections. While you test, avoid restarting the dashboard too often; if connections are refused, wait a few hours.",
    diag_why_reset: "connection reset", diag_why_closed: "closed by the hub", diag_why_refused: "refused", diag_why_timeout: "timed out", diag_why_other: "error",
    txt_copied: "✓ Copied", btn_copy: "COPY",
    sec_lxmf_messages: "LXMF Messages", btn_clear: "CLEAR",
    sec_rns_interfaces: "RNS interfaces", btn_refresh: "REFRESH",
    sec_airtime: "Airtime % (15s)", sec_noise: "Noise dBm",
    sec_rssi: "RSSI dBm", sec_snr: "SNR dB",
    sec_i2p_integration: "I2P Integration", txt_i2pd_daemon: "i2pd daemon",
    txt_i2p_tunnel_addr: "I2P Tunnel Address (Reticulum)", sec_daemon_control: "Daemon Control",
    btn_install_i2pd: "INSTALL I2PD", btn_start_caps: "START", btn_stop_caps: "STOP", btn_restart_caps: "RESTART",
    sec_reticulum_interface: "Reticulum Interface",
    txt_i2p_add_iface_desc: "Add I2P interface to Reticulum config pointing to a remote node:",
    btn_add_to_config: "ADD TO CONFIG", sec_local_tunnel: "Local Tunnel Setup",
    txt_i2p_setup_tunnel_desc: "Create incoming I2P tunnel for this MeshGate (so others can connect anonymously):",
    btn_setup_i2p_tunnel: "SETUP I2P TUNNEL",
    btn_pages: "PAGES", btn_scripts: "SCRIPTS", btn_open_rbrowser: "OPEN RBROWSER",
    btn_nomadnet_chat: "NOMADNET CHAT", btn_save_caps: "SAVE", btn_delete: "DELETE",
    btn_run: "RUN", btn_new: "+ NEW", txt_schedule: "Schedule",
    btn_micron_composer: "MICRON COMPOSER",
    mc_title: "Micron Page Composer v1.0", mc_add_h: "+ Heading", mc_add_txt: "+ Text",
    mc_add_list: "+ List", mc_add_link: "+ Link", mc_add_nav: "+ Nav Bar",
    mc_add_div: "+ Divider", mc_add_raw: "+ Raw / ASCII", mc_clear: "Clear",
    mc_preview: "Preview", mc_code: "Micron (.mu)", mc_copy: "Copy",
    mc_apply: "Apply to Editor", mc_apply_save: "Apply & Save",
    mc_blk_heading: "Heading", mc_blk_text: "Text", mc_blk_list: "List",
    mc_blk_link: "Link", mc_blk_nav: "Nav Bar", mc_blk_divider: "Divider", mc_blk_raw: "Raw / ASCII",
    mc_ph_heading: "Section title...", mc_ph_text: "Readable text...",
    mc_ph_list: "One item per line...", mc_ph_label: "Button label", mc_ph_url: "/page/index.mu",
    mc_ph_raw: "ASCII art or raw Micron...", mc_empty: "Add blocks above to compose your NomadNet page visually.",
    mc_copied: "Micron code copied", mc_fg: "Text:", mc_bg: "Fill:",
    opt_disabled: "— disabled —", opt_every_5min: "Every 5 min", opt_every_15min: "Every 15 min",
    opt_every_30min: "Every 30 min", opt_every_hour: "Every hour", opt_every_6h: "Every 6 hours",
    opt_every_day: "Every day", btn_apply: "APPLY",
    ph_lxmf_address: "LXMF address...", txt_select_contact: "Select a contact",
    txt_my_address: "My address:", title_copy_my_address: "Copy my LXMF address",
    btn_remove: "Remove",
    title_chat_fav: "Favorite", title_chat_unfav: "Remove from favorites",
    title_chat_rename: "Rename", title_chat_delete: "Delete contact",
    txt_chat_delete_confirm: "Delete contact “{name}” and its chat history on this gateway?",
    txt_chat_last_msg: "Last message", txt_chat_last_announce: "Last announce / seen",
    txt_rel_s: "{n}s ago", txt_rel_m: "{n}m ago", txt_rel_h: "{n}h ago", txt_rel_d: "{n}d ago",
    ph_attach_file: "Attach file", ph_attach_image: "Add image", ph_emoji: "Emoji", ph_message: "Message...", btn_send: "Send",
    img_q_low: "Low quality (320×320)", img_q_medium: "Medium quality (640×640)", img_q_high: "High quality (1280×1280)", img_q_original: "Original quality",
    btn_reply: "Reply", btn_retry: "Retry", btn_delete_msg: "Delete", btn_block: "Block", txt_replying: "Replying",
    btn_log_refresh: "↻ Refresh", txt_auto: "Auto", btn_clear_view: "Clear view",
    txt_download_backup_title: "⬇ Download backup",
    txt_backup_contents: "Will be saved:<br>• configs: reticulum, noema_bridge, nomadnet, i2p tunnels<br>• identity: lxmf, reticulum, i2p keys, rns destinations<br>• pages: all .mu files<br>• scripts: all .py and .sh<br>• data: monitored_nodes, nomadnet hashes",
    btn_cancel_lc: "Cancel", btn_download: "⬇ Download",
    txt_confirm_title: "Confirm", btn_confirm_ok: "OK",
    txt_clear_nodes_confirm: "Clear node tracker? All seen nodes will be erased.",
    txt_clear_chat_all_confirm: "Clear ALL chat history and files?",
    txt_nn_delete_confirm: "Delete {name}?",
    txt_rns_restart_confirm: "Restart the dashboard to apply Reticulum config changes?\n\nThe page will reload automatically.",
    txt_iface_delete_confirm: "Delete “{name}”?",
    txt_restore_title: "↑ Restore from backup", txt_select_zip: "Select ZIP-file backup:",
    btn_restore_arrow: "↑ Restore",
    txt_reset_identity_title: "⚠︎ Reset Identity",
    txt_reset_identity_desc: "Reset: LXMF address, I2P tunnel, Reticulum identity, chat history.",
    btn_reset: "Reset",
    txt_rebooting_title: "⏻ Rebooting",
    txt_reboot_desc: "Server will reboot. All services will temporarily stop.",
    btn_reboot_icon: "⏻ Reboot",
    toast_all_restarted: "All services restarted", toast_backup_error: "Backup error",
    toast_backup_downloaded: "Backup downloaded", toast_select_file: "Select file",
    toast_restored: "Restored! Restart services.", toast_rebooting: "Rebooting...",
    toast_saved: "Saved", toast_upload_error: "Upload error",
    toast_file_attached: "File attached — add text or send", toast_file_compressed: "Image compressed to {kb} KB",
    toast_file_too_large: "File is too large for LXMF (max {mb} MB). Pick a lower image quality.",
    toast_file_retry_compress: "Image was too large — recompressed and resent",
    toast_name_saved: "Name saved",
    toast_deleted_n: "Deleted {n} messages", toast_history_cleared: "History cleared",
    toast_all_files_deleted: "All files deleted",
    txt_polling_freq: "Dashboard polling frequency",
    txt_polling_desc: "Lower frequency reduces CPU load on weak hardware (e.g. Orange Pi Zero)",
    opt_fast: "Fast (default)", opt_normal: "Normal (2x slower)", opt_slow: "Slow / Low-power (4x slower)",
    th_component: "Component", th_installed: "Installed", th_latest: "Latest",
    txt_allowed_lxmf: "Allowed LXMF addresses", ph_hex_lxmf: "hex LXMF address",
    txt_bot_token: "Bot Token", txt_chat_id: "Chat ID",
    txt_tg_bridge_msgs: "LXMF Bridge messages", txt_tg_chat_msgs: "Chat messages", txt_tg_room_msgs: "Room messages", txt_tg_voice_calls: "Voice calls",
    btn_test: "Test", txt_enabled: "Enabled",
    txt_notif_sound: "Notification sound", txt_volume: "Volume", txt_sound_phone: "Plays from the phone speaker when a chat message arrives.", btn_add_lc: "Add",
    txt_hop: "hop", txt_hops: "hops", txt_hops_away: "away", txt_path_searching: "Looking for path…",
    txt_attempt_n: "attempt {n}",
  },
  ru: {
    nav_netmap: "Карта", nm_credit: "Геолокация IP: DB-IP.com (CC BY 4.0) · карта: Natural Earth", nm_legend_home: "Шлюз", nm_home: "Шлюз",
    nm_st_up: "Подключён", nm_st_down: "Нет связи", nm_st_unknown: "Неизвестно", nm_st_off: "Выключен",
    nm_no_links: "В конфиге Reticulum нет интерфейсов с удалённым хостом.",
    nm_reason_private: "частный адрес", nm_reason_dns: "имя не разрешилось", nm_reason_no_db: "нет базы геолокации", nm_reason_no_lib: "не установлен maxminddb", nm_reason_not_found: "нет в базе", nm_reason_db_error: "ошибка базы",
    nm_db_missing: "База геолокации не установлена, поэтому соединения нельзя разместить на карте.", nm_db_upload: "Выбрать файл…", nm_db_uploading: "Загрузка и распаковка, это может занять минуту…", nm_hint_origin: "Укажите положение шлюза (Система → Глобус), чтобы появились дуги.", nm_hint_db: "Установите базу геолокации (Система → Глобус), чтобы увидеть города.", nm_hint_open: "Открыть настройки", sec_globe: "Глобус (главная)", home_panel_globe: "Глобус", home_panel_svc: "Сервисы", home_panel_arch: "Архитектура", nm_anim_toggle: "Пауза / продолжить анимацию глобуса", nm_origin_tip: "Подсказка: нажмите правой кнопкой на своё место на openstreetmap.org и скопируйте координаты.", nm_db_hint: "Выберите файл геобазы: ipcity.bin (из Noema Snitch) или dbip-city-lite.mmdb (с db-ip.com).", nm_db_download: "Скачать (~100 МБ)", nm_db_update: "Обновить", nm_db_progress: "Загрузка…", nm_db_ok: "База: DB-IP City Lite, {date}",
    nm_db_nolib: "Ставится библиотека геолокации… подождите и обновите страницу. Если не исчезнет — один раз «Обновить NOEMA».",
    nm_origin_hint: "Укажите, где находится шлюз: от этой точки пойдут дуги.", nm_lat: "Широта", nm_lon: "Долгота", nm_label: "Название", nm_pick: "Выбрать на глобусе", nm_save: "Сохранить", nm_change: "Изменить",
    flt_hops: "Хопы", flt_any: "Любые", flt_tcp_hint: "Только узлы, чьи анонсы пришли по TCP / сети (не по LoRa) — работает вместе с остальными фильтрами",
    sec_monitoring: "Мониторинг", sec_network: "Сеть", sec_messaging: "Общение", sec_system: "Система",
    nav_services: "Сервисы", nav_configs: "Конфиги", nav_addresses: "Адреса",                                  
    nav_monitor: "Монитор", nav_rnode: "RNode", nav_sdr: "SDR", nav_nodes: "Узлы", nav_air: "Эфир", nav_i2p: "I2P", nav_nomadnet: "Nomadnet",
    txt_air_hint: "Пакеты, которые Reticulum шлюза уже принял. Анонсы по-прежнему на вкладке Узлы. Здесь данные, запросы связи и подтверждения, и RSSI со SNR этой посылки, если она пришла с RNode. Радио остаётся в сети. Кадры, которые радио отбросило само, в этот журнал не попадают.",
    txt_air_empty: "Пакетов пока нет.", air_f_rnode: "RNode", air_col_via: "Откуда",
    air_announce: "анонс", air_data: "данные", air_link: "связь", air_proof: "подтверждение", air_other: "прочее",
    col_time: "Время",
    nav_group_network: "Сеть", nav_group_monitoring: "Мониторинг",
    nav_group_apps: "Приложения", nav_group_settings: "Настройка",
        nav_voice: "Голос", sec_voice: "Голос", sec_voice_rooms: "Комнаты", sec_voice_bt: "Bluetooth-гарнитура",
    sec_voice_radio: "3. Радио (станция LXST)",
    txt_voice_radio_hint: "Вещай URL-поток как LXST-вызов. Слушатели набирают Call ID в Sideband / rnphone (SHQ, half duplex) или в плеере radio-lxst.",
    ph_radio_name: "Имя станции", ph_radio_url: "https://…/stream.mp3",
    txt_radio_slots: "Слоты", txt_radio_call_id: "Call ID",
    btn_radio_start: "В ЭФИР", btn_radio_stop: "СНЯТЬ",
    toast_radio_on: "Радио в эфире", toast_radio_off: "Радио снято с эфира",
    txt_radio_need_url: "Сначала вставь URL потока",
    txt_voice_hint: "Ты хост голосового сервера. Отдай свой хэш — гости подключаются к тебе.",
    sec_voice_host: "1. Твой сервер (к тебе заходят)",
    sec_voice_main: "Основное",
    sec_voice_settings: "Настройки",
    sec_voice_service: "Служба",
    txt_voice_host_how: "Ты хост. Скопируй хэш и отправь людям. Потом «Говорить здесь» у комнаты — и говори в гарнитуру.",
    txt_voice_bt_hint: "Режим сопряжения, затем найти гарнитуру.",
    txt_voice_bt_simple: "Включите режим сопряжения гарнитуры (мигает LED), нажмите «Найти» и выберите её в списке.",
    txt_voice_bt_no_audio: "Гарнитура не найдена. Режим сопряжения и снова «Найти».",
    txt_voice_bt_pick_one: "Нажмите на гарнитуру, чтобы подключить.",
    txt_voice_bt_headset: "Гарнитура",
    txt_voice_bt_use: "Подключить",
    txt_voice_bt_scanning: "Ищем гарнитуры…",
    txt_voice_bt_working: "Подключаем {name}…",
    txt_voice_bt_preparing: "Готовим звук…",
    txt_voice_bt_fail: "Не удалось подключить. Режим сопряжения и ещё раз.",
    txt_voice_bt_wake: "Гарнитура не ответила. Откройте кейс, режим сопряжения (мигает LED), Найти → нажмите снова.",
    txt_voice_bt_log: "Подробности",
    txt_voice_bt_connected: "ПОДКЛЮЧЕНО",
    txt_voice_bt_paired: "СПАРЕННО",
    txt_voice_bt_none: "Гарнитура не привязана",
    txt_voice_bt_unpairing: "Снимаем сопряжение…",
    txt_voice_bt_unpair_confirm: "Забыть гарнитуру «{name}» на этом шлюзе?",
    toast_voice_bt_ok: "Гарнитура подключена",
    toast_voice_bt_unpaired: "Сопряжение удалено",
    txt_voice_room_addr: "Хэш — отдай людям", txt_voice_dialin_addr: "Голос dial-in",
    txt_voice_join_how: "Отдай свой хэш. Гости вставляют его и подключаются.",
    sec_voice_remote: "2. Зайти на чужой сервер",
    txt_voice_remote_hint: "Только если идёшь в гости. Вставь ИХ хэш (не свой), комнату, Подключить.",
    ph_voice_remote_hash: "Их хэш (не свой)",
    ph_voice_remote_room: "Комната (Talk)", ph_voice_remote_pass: "Пароль (необязательно)",
    btn_voice_remote_connect: "ПОДКЛЮЧИТЬ",
    txt_voice_create: "Создать комнату", txt_voice_rooms_hint: "«Говорить здесь» = ты входишь в эту комнату НА СВОЁМ сервере с гарнитурой.", txt_voice_volume: "Громкость слуха (USB/BT)", txt_voice_ptt: "Рация (PTT)",
    btn_voice_copy_join: "КОПИРОВАТЬ", btn_voice_local_talk: "ГОВОРИТЬ ЗДЕСЬ", btn_voice_local_stop: "СБРОС",
    txt_voice_local_on: "В КОМНАТЕ",
    txt_voice_local_remote: "НА ЧУЖОМ СЕРВЕРЕ",
    txt_voice_local_starting: "Подключаемся…",
    txt_voice_local_need_pass: "Нужен пароль комнаты",
    txt_voice_remote_need_hash: "Вставь ИХ хэш (32 символа), не свой",
    toast_voice_join_copied: "Хэш скопирован — отдай гостям",
    toast_voice_local_on: "В комнате — говори в гарнитуру",
    toast_voice_local_off: "Сброшено",
    txt_voice_need_addr: "Хэш ещё не готов — нажми ЗАПУСК",
    txt_voice_remote_self: "Это ТВОЙ хэш. Гости подключаются к тебе — тебе нужно «Говорить здесь» у комнаты.",
    txt_voice_call_in: "ВХОДЯЩИЙ ЗВОНОК",
    txt_voice_call_active: "АБОНЕНТ В КОМНАТЕ",
    txt_voice_call_waiting: "Телефон звонит на dial-in → {room}",
    txt_voice_call_waiting_gw: "Другой шлюз вошёл → {room}",
    txt_voice_call_connected: "В комнате {room}: {caller}",
    btn_voice_call_answer: "ОТВЕТИТЬ / ВОЙТИ В TALK",
    btn_voice_call_reject: "ОТКЛОНИТЬ",
    toast_voice_call_answered: "Входим в Talk — надень гарнитуру",
    toast_voice_call_rejected: "Звонок отклонён",
    txt_voice_profile: "Кодек / качество", txt_voice_seats_lbl: "Мест",
    txt_voice_no_rooms: "Комнат пока нет", txt_voice_locked: "пароль", txt_voice_seats: "мест",
    txt_voice_need_name: "Введите имя комнаты", txt_voice_delete_confirm: "Удалить комнату «{name}»?",
    vp_opus_high: "Чёткий голос", vp_opus_med: "Обычный голос", vp_opus_low: "Лёгкий голос",
    vp_c2_3200: "Рация, хороший линк", vp_c2_2400: "Рация, средний линк", vp_c2_1200: "Рация, слабый линк", vp_c2_700: "Рация, крошечный линк",
    vp_music_low: "Музыка, низко", vp_music_med: "Музыка, средне", vp_music_high: "Музыка, высоко",
    ph_voice_room_name: "Имя комнаты", ph_voice_room_pass: "Пароль (необязательно)", ph_voice_room_desc: "Описание (необязательно)",
    btn_voice_create: "СОЗДАТЬ КОМНАТУ", btn_bt_find: "НАЙТИ ГАРНИТУРУ", btn_bt_scan: "НАЙТИ ГАРНИТУРУ", btn_bt_unpair: "ЗАБЫТЬ",
    btn_echo_bot: "Эхо /ping", tip_echo_bot: "Автоответ на /ping или /signal с RSSI, SNR, хопами и интерфейсом",
    toast_echo_on: "Эхо-бот /ping включён", toast_echo_off: "Эхо-бот /ping выключен",
    toast_voice_room_created: "Комната создана — голосовой сервер перезапущен", toast_voice_room_deleted: "Комната удалена",
    toast_copied: "Скопировано",
    nav_chat: "Чат", nav_logs: "Логи", nav_system: "Система", nav_wardrive: "Карта wardrive", wardrive_map_hint: "точки покрытия, принятые этим шлюзом", wardrive_beacon_label: "Адрес маяка", wardrive_beacon_ph: "вставьте с телефона", wardrive_beacon_apply: "Показать", wardrive_beacon_clear: "Все", wardrive_saved_label: "Сохранённые", wardrive_beacon_del: "Удалить", wardrive_beacon_rename: "Задать имя", wardrive_beacon_name_ph: "Имя маяка",
    wardrive_db_clear: "Очистить БД", wardrive_db_clear_confirm: "Удалить все точки покрытия из базы wardrive на этом шлюзе?", wardrive_db_clear_done: "Удалено точек: {n}",
    sec_quick_commands: "Быстрые команды", sec_maintenance: "Обслуживание", sec_system: "Система",
    sec_backup_restore: "Резервная копия", sec_versions: "Версии", sec_chat_settings: "Настройки чата",
    sec_chat_private: "Личный чат", sec_chat_room: "Общая комната",
    btn_update_available: "ЕСТЬ ОБНОВЛЕНИЕ",
    txt_git_missing: "На телефоне нет git, поэтому кнопки обновления нет.",
    txt_git_failed: "Git не достучался до GitHub, поэтому кнопки обновления нет.",
    btn_update_noema: "⬆ Обновить NOEMA",
    txt_noema_update_confirm: "Обновить NOEMA с GitHub и перезапустить сервисы?",
    txt_noema_update_title: "⬆ Обновить NOEMA",
    txt_noema_update_body: "Будет выполнено:<br>• загрузка кода с GitHub<br>• обновление файлов дашборда и шлюза<br>• перезапуск сервисов NOEMA<br><br>Страница может перезагрузиться после рестарта дашборда.",
    btn_noema_update_go: "⬆ Обновить",
    txt_noema_update_notes: "О чём это обновление?",
    txt_chat_display_name: "Имя чата", txt_chat_display_name_hint: "Отображается в LXMF-клиентах как имя вашего шлюза",
    txt_propagation_node: "LXMF Propagation Node", txt_propagation_node_hint: "Откуда забираются сообщения, пришедшие пока вы были офлайн. Скопируйте любой адрес из вкладки PropNode в Nodes — применяется сразу, без перезапуска.",
    txt_room_name: "Имя комнаты",
    txt_room_name_hint: "Заголовок общей комнаты в списке чата на этом шлюзе.",
    txt_room_hub: "Режим группового хаба (/join, /leave, /who, /history)",
    txt_room_hub_hint: "Позволяет пользователям Sideband, Columba и MeshChat подключаться к комнате по LXMF-командам и ретранслирует их сообщения всем участникам.",
    txt_room_send_partial: "Проблема доставки в комнату:",
    txt_room_members: "Участники",
    txt_room_members_hint: "LXMF-адреса участников комнаты (шлюзов и клиентов). Сообщение из комнаты уходит на каждый из них.",
    txt_room_empty_members: "Пока нет участников.",
    txt_room_default: "Общая",
    txt_room_peers: "{n} участников",
    txt_room_badge: "Комната",
    txt_chat_storage: "История и файлы",
    txt_rate_limit: "Лимит (сообщ./мин)",
    txt_cooldown: "Пауза (сек)",
    sec_bridge_access: "Доступ к мосту", sec_chat_access: "Доступ к чату",
    sys_tab_ops: "Операции", sys_tab_access: "Чат и Доступ", sys_tab_globe: "Глобус", sys_tab_versions: "Версии / поддержка", sys_tab_telegram: "Telegram / глобус", sec_svc_addr: "Сервисы и адреса",
    svc_desc_dashboard: "Веб-UI и RNS", svc_desc_bridge: "Мост LXMF ↔ MQTT", svc_desc_i2pd: "I2P-туннель", svc_desc_nomadnet: "Нода и страницы", svc_desc_lxmd: "Ретранслятор", svc_desc_rbrowser: "Браузер страниц", svc_desc_wd_bot: "Сбор маяков", svc_desc_wd_map: "Карта покрытия", svc_desc_voice: "Голос LXST", svc_desc_radio: "Радио LXST",
    sec_net_summary: "Сводка сети", hn_nodes: "Узлы", hn_lora: "По LoRa", hn_ifaces: "Интерфейсы", hn_lxmd: "Очередь lxmd",
    sec_telegram: "Уведомления Telegram",
    sec_support: "Поддержка / отчёт об ошибке",
    txt_support_hint: "Собирает логи сервисов, версии и конфиги без секретов (без ключей и паролей) в zip — скачайте и передайте сами, как удобно.",
    txt_support_note: "Что сломалось",
    txt_support_contact: "Как с вами связаться (необязательно)",
    ph_support_note: "например: wardrive_map не стартует после обновления, порт 5001 занят…",
    ph_support_contact: "Telegram @имя или email",
    btn_support_download: "Собрать и скачать",
    txt_support_working: "Собираю логи…",
    txt_support_done: "Отчёт готов: {id} ({size} байт)",
    txt_support_failed_svcs: "Неактивны/упали: {list}",
    col_type: "Тип", col_hash: "Адрес", col_name: "Имя", col_hops: "Хопы", col_last_seen: "Последний раз",
    col_region: "Регион", col_tcp: "TCP", col_first_seen: "Первый раз",
    ph_nodes_search: "Поиск по имени, хешу или типу…",
    filter_all: "Все", txt_nodes_loading: "Загрузка…",
    sec_interference: "⚡ События помех", txt_interference_empty: "Событий помех не обнаружено.",
    sec_rf_activity: "📡 RF Активность (LoRa)", txt_rf_activity_empty: "Пакеты LoRa ещё не получены.",
    sec_sdr: "SDR-спектр", txt_sdr_gain: "Усиление", txt_sdr_preset: "Диапазон", btn_sdr_start: "▶ СТАРТ", btn_sdr_stop: "■ СТОП",
    opt_sdr_preset_auto: "Весь диапазон (авто)",
    opt_sdr_preset_ru_lora: "Обзор RU LoRa (868.0–869.2)",
    opt_sdr_preset_mt_ru: "Meshtastic RU (868.70–869.20)",
    opt_sdr_preset_mt_ru_s2: "Meshtastic RU слот2 · МСК/СПб/… (869.075)",
    opt_sdr_preset_mt_nsk: "Meshtastic Новосибирск слот1 (868.825)",
    opt_sdr_preset_mt_eu: "Meshtastic EU868 (869.40–869.65)",
    opt_sdr_preset_mc_mow: "MeshCore Москва / Иваново (868.731)",
    opt_sdr_preset_mc_spb: "MeshCore СПб (868.856)",
    opt_sdr_preset_rns_mow: "Reticulum Москва (868.825)",
    txt_sdr_band_ru_lora: "Обзор RU LoRa",
    txt_sdr_band_mt_ru: "Meshtastic RU",
    txt_sdr_band_mt_ru_s2: "Meshtastic RU слот2",
    txt_sdr_band_mt_nsk: "Meshtastic Новосибирск",
    txt_sdr_band_mt_eu: "Meshtastic EU868",
    txt_sdr_band_mc_mow: "MeshCore Москва",
    txt_sdr_band_mc_spb: "MeshCore СПб",
    txt_sdr_band_rns_mow: "Reticulum Москва",
    txt_sdr_marker_mt_eu: "Meshtastic EU868 дефолт",
    txt_sdr_marker_mt_us: "Meshtastic US915 дефолт",
    txt_sdr_marker_mt_ru: "Meshtastic RU слот2",
    txt_sdr_marker_rns_mow: "RNS Москва · Meshtastic НСК",
    txt_sdr_marker_mc_mow: "MeshCore Москва",
    txt_sdr_marker_mc_spb: "MeshCore СПб",
    txt_sdr_missing_title: "rtl_power не найден",
    txt_sdr_missing_body: "Сначала поставь форк драйвера RTL-SDR Blog (нужен для донглов V4 — штатный пакет apt слишком старый):",
    txt_sdr_hint: "Сырой радиоэфир вокруг LoRa-диапазона — отдельно от RSSI/SNR самого RNode, удобно для поиска помех и посторонних передатчиков. Нужен отдельный RTL-SDR USB-приёмник. Минимум: ~1ГБ свободной RAM и плата не слабее Pi 4 / Pi Zero 2W — на Orange Pi Zero (512МБ) не рекомендуется.",
    txt_sdr_hover_hint: "Наведи курсор на водопад, чтобы узнать точную частоту и уровень",
    opt_sdr_preset_custom: "Свой диапазон…",
    txt_sdr_save_preset_title: "Сохранить текущий диапазон как пресет",
    txt_sdr_delete_preset_title: "Удалить этот пресет",
    txt_sdr_set_range_first: "Сначала задай корректный диапазон",
    txt_sdr_preset_name_prompt: "Имя пресета:",
    txt_sdr_preset_saved: "Пресет сохранён",
    txt_sdr_confirm_delete_preset: "Удалить пресет «{name}»?",
    txt_sdr_mode: "Режим", opt_sdr_mode_waterfall: "Водопад", opt_sdr_mode_packets: "Детекция пакетов",
    txt_sdr_protocol: "Протокол",
    opt_sdr_pkt_mt_ru_s2: "Meshtastic RU слот2 · МСК/СПб/… (869.075 / BW250)",
    opt_sdr_pkt_mt_nsk: "Meshtastic Новосибирск слот1 (868.825 / BW250)",
    opt_sdr_pkt_mt_ru: "Meshtastic RU скан (868.70–869.20 / BW250)",
    opt_sdr_pkt_mt_eu: "Meshtastic EU868 (SF11/BW250)", opt_sdr_pkt_mt_us: "Meshtastic US915 (SF11/BW250)",
    opt_sdr_pkt_mc_mow: "MeshCore Москва / Иваново (868.731 / BW62.5)",
    opt_sdr_pkt_mc_spb: "MeshCore СПб (868.856 / BW62.5)",
    opt_sdr_pkt_mc_us: "MeshCore US/Canada (SF7/BW62.5)", opt_sdr_pkt_mc_eu: "MeshCore EU/UK (SF8/BW62.5, лучше со Scan)",
    opt_sdr_pkt_rns_mow: "Reticulum Москва (868.825 / BW125)",
    opt_sdr_pkt_custom: "Свои параметры…",
    txt_sdr_sf: "SF", txt_sdr_bw: "BW", txt_sdr_all_sf: "все SF",
    txt_sdr_pkt_missing_title: "rtl_sdr / lorarx не найдены",
    txt_sdr_pkt_missing_body: "Нужны RTL-SDR инструменты (тот же драйвер, что для Waterfall) плюс lorarx — декодер LoRa-пакетов. Оба ставятся автоматически через install.sh. Собрать lorarx вручную:",
    txt_sdr_pkt_hint: "Реальная демодуляция LoRa PHY (SF/BW/CR/уровень/SNR на каждый пакет) через lorarx — не просто свип мощности. Только метаданные: байты payload никогда не сохраняются, не парсятся и не расшифровываются — видно только факт совпадающего по параметрам пакета, не содержимое. Несовместимо с режимом Waterfall — оба требуют один и тот же USB-приёмник.",
    txt_sdr_pkt_empty: "Пакетов пока не обнаружено.",
    txt_sdr_pkt_recent: "недавних",
    txt_sdr_scan: "Скан", txt_sdr_scan_title: "Перебирать несколько частот автоматически вместо ввода точной",
    txt_sdr_rx_ok: "RTL-SDR подключён", txt_sdr_rx_busy: "RTL-SDR занят", txt_sdr_rx_missing: "RTL-SDR не подключён",
    txt_sdr_rx_missing_hint: "RTL-SDR USB-приёмник не найден — воткни и обнови страницу",
    txt_sdr_scanning: "Сканирую",
    btn_ports: "Порты", btn_rnstatus: "RNStatus", btn_restart_rnsd: "Перезапуск сервисов", btn_health_check: "🩺 Проверка шлюза",
    btn_restart_lxmf: "Перезапуск LXMF", btn_memory: "Память", btn_uptime: "Аптайм",
    btn_restart_dash: "Перезапуск дашборда", btn_reboot: "Перезагрузка", btn_reset_identity: "Сброс идентификаторов",
    btn_download_backup: "Скачать бэкап", btn_restore: "Восстановить",
    btn_save_limits: "Сохранить лимиты", btn_clean_files: "Очистить файлы", btn_clear_history: "Очистить историю",
    txt_restart_rnsd_night: "Перезапускать сервисы каждую ночь в 04:00 (освобождает память)",
    txt_tcp_watchdog: "TCP watchdog: авто-перезапуск при обрыве TCP-интерфейсов (каждые 5 мин)",
    txt_bridge_whitelist_only: "Разрешать сообщения только с адресов из списка",
    txt_chat_whitelist_only: "Разрешать сообщения в чат только с адресов из списка",
    txt_chat_spam_filter: "Отбрасывать спам Monero MMS",
    txt_chat_spam_filter_hint: "Входящее сообщение с конвертом mms_adapter bootstrap не сохраняется.",
    txt_blocked_lxmf: "Заблокированные LXMF-адреса",
    txt_blacklist_empty: "Никого нет.",
    txt_blacklist_bad: "Адрес должен быть из 32 шестнадцатеричных знаков.",
    txt_block_confirm: "Заблокировать этот адрес? Сообщения с него будут отбрасываться, а этот чат удалится на шлюзе.",
    txt_bridge_restart_note: "Изменения автоматически перезапускают LXMF Bridge.",
    txt_chat_applies_note: "Применяется сразу, без перезапуска.",
    txt_max_msgs: "Макс. сообщений на контакт", txt_max_files_mb: "Макс. размер папки файлов (МБ)",
    sec_arch_live: "Архитектура системы — live", btn_restart_all: "перезапустить все", btn_announce: "📡 Анонс",
    btn_start: "запуск", btn_stop: "стоп", btn_restart: "рестарт",
    btn_cfg_text: "ТЕКСТ", btn_cfg_form: "ФОРМА RETICULUM", btn_save: "Сохранить",
    btn_load: "↻ ЗАГРУЗИТЬ", btn_save_restart: "СОХРАНИТЬ И ПЕРЕЗАПУСТИТЬ", btn_add_interface: "+ ДОБАВИТЬ ИНТЕРФЕЙС",
    sec_reticulum: "Reticulum", sec_interfaces: "Интерфейсы", txt_select_interface: "Выберите интерфейс",
    txt_add_interface_title: "Добавить интерфейс", txt_interface_name: "Название интерфейса", txt_type: "Тип",
    btn_add: "ДОБАВИТЬ", btn_cancel: "ОТМЕНА",
    btn_ble_usb: "USB / TCP", btn_ble_bluetooth: "Bluetooth", btn_ble_pair: "Сопрячь по Bluetooth",
    txt_ble_pair_hint: "Подключите RNode по USB, затем сопрягите его по Bluetooth. USB нужен только для этой разовой настройки — потом можно отключить.",
    txt_ble_no_ports: "Устройство не найдено — подключите RNode",
    txt_ble_loading_ports: "Загрузка портов...",
    txt_ble_no_port_selected: "Не выбран serial-порт",
    txt_ble_pairing: "Сопряжение... может занять до 30с, пока не отключайте.",
    txt_ble_paired: "Сопряжено: {name} — теперь можно отключить USB.",
    sec_gateway_addresses: "Адреса шлюза",
    txt_lxmf_bridge: "LXMF Bridge", txt_i2p_address: "I2P адрес (b32)",
    txt_nn_node: "Nomadnet Node", txt_nn_chat: "Nomadnet Chat", txt_noema_chat: "NOEMA Chat",
    txt_voice_room: "NOEMA Voice", txt_voice_dialin: "Голос dial-in",
    txt_lxmd_prop: "lxmd Propagation",
    txt_lxmd_prop_missing: "Сначала запустите lxmd, чтобы создался адрес Propagation Node",
    btn_use_own_lxmd: "Свой lxmd",
    toast_lxmd_nomadnet_off: "lxmd запущен (узел распространения Nomadnet отключён во избежание конфликта)",
    txt_nn_display_name: "Имя узла", ph_nn_node_name: "NOEMA RNSGate",
    txt_nn_node_name_hint: "Видно другим узлам в анонсах — помогает различать несколько шлюзов",
    toast_nn_name_saved: "Имя узла сохранено", toast_nn_name_error: "Не удалось сохранить имя узла",
    txt_addr_bridge_desc: "Для приёма команд из Reticulum в MQTT / Home Assistant. Добавьте как контакт в любом LXMF-клиенте.",
    txt_addr_i2p_desc: "Анонимное соединение без публичного IP. Поделитесь с другим шлюзом.",
    txt_addr_nn_node_desc: "Информационная страница шлюза в сети Reticulum.",
    txt_addr_nn_chat_desc: "IRC-чат в сети Nomadnet. Откройте в браузере Nomadnet.",
    txt_addr_noema_chat_desc: "LXMF-адрес чата шлюза. Добавьте как контакт в любом LXMF-клиенте чтобы написать шлюзу напрямую.",
    txt_addr_voice_room_desc: "Живые голосовые комнаты на этом шлюзе. Подключайтесь голосовым клиентом Reticulum по этому хешу.",
    txt_addr_voice_dialin_desc: "Номер для звонка (rnphone). Звонящие попадают в комнату Talk.",
    txt_addr_lxmd_prop_desc: "Выделенный узел распространения LXMF (store-and-forward) на базе lxmd.",
    ifg_radio: "Радио", ifg_net: "Сеть", ifg_other: "Локальные", ifg_off: "Отключённые ({n})",
    prof_title: "Профили интерфейсов", prof_btn: "Профили", disc_btn: "Найденные", ifg_on: "Вкл", ph_iface_search: "Поиск интерфейса…", prof_hint: "Профиль это набор интерфейсов, которые включены вместе. При применении все остальные интерфейсы выключаются. Сначала делается резервная копия конфигурации; после этого перезапустите дашборд.",
    prof_def_home: "Дом", prof_def_hike: "Поход",
    prof_new: "+ Новый", prof_will: "Применение «{name}»:", prof_on: "включить: {list}", prof_off: "выключить: {list}", prof_same: "Менять нечего: интерфейсы уже соответствуют этому профилю.",
    prof_apply: "Применить", prof_edit: "Изменить", prof_delete: "Удалить", prof_confirm: "Изменить настройки интерфейсов и записать конфигурацию Reticulum? Сначала будет сделана резервная копия.",
    prof_done: "Готово. Резервная копия: {file}. Чтобы изменение вступило в силу, перезапустите дашборд.", prof_restart: "Перезапустить дашборд", prof_none: "нет интерфейсов",
    disc_search: "Поиск по имени или адресу", disc_t_all: "Все", disc_t_tcp: "TCP", disc_t_tor: "Tor", disc_t_i2p: "I2P", disc_t_radio: "Радио", disc_new: "Только новые", disc_s_km: "По расстоянию", disc_s_hops: "По хопам", disc_s_age: "По свежести", disc_count: "Показано {n} из {all}",
    reach_copy: "Копировать адрес", reach_path: "Запросить путь", reach_probe: "Probe", reach_wait_path: "Спрашиваю сеть о пути…", reach_wait_probe: "Отправляю пробный пакет, до 15 с…",
    reach_nopath: "Путь не найден за {s} с. Узел может быть выключен или слишком далеко; повторите позже.", reach_found: "Путь найден за {s} с: {hops} хопов.", reach_known: "Путь известен: {hops} хопов.", reach_via: "Интерфейс: {i}",
    reach_probe_ok: "Узел ответил: время отклика {ms} мс, хопов: {hops}.", reach_probe_silent: "Ответа на probe нет. Многие узлы на probe не отвечают (только транспортные узлы Reticulum, где это разрешено), так что молчание не значит, что узел выключен.",
    reach_probe_unknown: "Адрес пока неизвестен (анонс не слышали). Сначала нажмите «Запросить путь».", reach_probe_no_path: "Нет пути к probe-адресу этого узла. Скорее всего, он не отвечает на probe.", reach_probe_send: "Не удалось отправить пробный пакет.",
    pf_btn: "Найти порт", pf_none: "USB-устройств не найдено. Проверьте кабель (нужен кабель с передачей данных, не только зарядный), подключите RNode и нажмите ещё раз.", pf_found: "Найдено на шлюзе ({n}). Нажмите на нужный, чтобы выбрать:",
    pf_auto: "Порт найден и подставлен: {p}", pf_cfg: "уже занят интерфейсом {n}", pf_stable: "не меняется после перезагрузки",
    ago_min: "мин", ago_h: "ч", ago_d: "дн", disc_km: "км от шлюза",
    disc_title: "Найденные интерфейсы", disc_hint: "Другие узлы объявляют свои публичные интерфейсы (хабы, радио). Само ничего не подключается: нажмите «Добавить», и интерфейс запишется в конфигурацию Reticulum (сначала резервная копия), после этого перезапустите дашборд.",
    disc_off: "Поиск интерфейсов выключен. Включите, чтобы слушать объявления: в конфигурацию запишется discover_interfaces = yes (сначала резервная копия), нужен перезапуск.", disc_on_btn: "Включить поиск",
    disc_empty: "Пока ничего не найдено. Объявления приходят медленно, подождите несколько часов.", disc_add: "Добавить", disc_added: "уже в конфиге", disc_confirm: "Добавить «{name}» в конфигурацию Reticulum? Сначала будет сделана резервная копия.",
    disc_done: "Добавлено «{name}». Резервная копия: {file}. Чтобы изменение вступило в силу, перезапустите дашборд.", disc_hops: "хопов", disc_prot: "нужны имя сети и ключ (уже в записи)", disc_radio: "радио: настраивается под ваше устройство вручную",
    disc_st_available: "доступен", disc_st_unknown: "не слышно сутки", disc_st_stale: "не слышно 3 дня", disc_ago: "слышали {t} назад", disc_enabled_done: "Поиск включён. Резервная копия: {file}. Перезапустите дашборд.",
    prof_name: "Название профиля", prof_members: "Интерфейсы, которые остаются включёнными:", prof_save: "Сохранить", prof_cancel: "Отмена", prof_del_confirm: "Удалить профиль «{name}»?", prof_err: "Ошибка: {e}",
    diag_title: "Диагностика интерфейсов", diag_ok: "Проблем с интерфейсами не найдено.",
    diag_rns_conflict: "Конфликт RNS ({name})", diag_rns_conflict_a: "Dashboard не владеет основным RNS-инстансом. Перезапустите dashboard.",
    diag_high_cpu: "Высокая нагрузка CPU ({n}%)", diag_high_cpu_a: "Откройте Система -> Быстрые команды -> Проверка шлюза, чтобы увидеть нагруженный процесс.",
    diag_lxmd_bloat: "Большая очередь lxmd ({n} сообщ.)", diag_lxmd_bloat_a: "Проверьте message_storage_limit в ~/.lxmd/config или очистите старую очередь.",
    diag_down_net: "{name}: хаб не отвечает", diag_down_net_a: "Хаб может быть выключен или не пускать ваш адрес. Если он вам не нужен, отключите его на странице Configs: мёртвый сетевой интерфейс только нагружает шлюз.",
    diag_down: "{name}: интерфейс не в сети", diag_down_a: "Проверьте кабель, питание или адрес этого интерфейса и перезапустите дашборд. Если он не нужен, отключите его на странице Configs.",
    diag_reset: "{name}: соединение рвалось {n} раз за 30 минут ({why})", diag_reset_a: "Удалённый хаб может быть выключен или не пускать ваш адрес. Если это повторяется, а хаб вам не нужен, отключите его на странице Configs: мёртвый сетевой интерфейс только нагружает шлюз.",
    diag_restarts: "Дашборд запускался {n} раз за 12 часов", diag_restarts_a: "Некоторые публичные хабы могут временно не пускать адрес после множества коротких подключений. Пока вы проверяете, не перезапускайте дашборд слишком часто; если подключения отказывают, подождите несколько часов.",
    diag_why_reset: "сброс соединения", diag_why_closed: "закрыто хабом", diag_why_refused: "отказ", diag_why_timeout: "таймаут", diag_why_other: "ошибка",
    txt_copied: "✓ Скопировано", btn_copy: "КОПИРОВАТЬ",
    sec_lxmf_messages: "Сообщения LXMF", btn_clear: "ОЧИСТИТЬ",
    sec_rns_interfaces: "Интерфейсы RNS", btn_refresh: "ОБНОВИТЬ",
    sec_airtime: "Airtime % (15с)", sec_noise: "Шум dBm",
    sec_rssi: "RSSI dBm", sec_snr: "SNR dB",
    sec_i2p_integration: "Интеграция I2P", txt_i2pd_daemon: "демон i2pd",
    txt_i2p_tunnel_addr: "I2P туннель адрес (Reticulum)", sec_daemon_control: "Управление демоном",
    btn_install_i2pd: "УСТАНОВИТЬ I2PD", btn_start_caps: "ЗАПУСК", btn_stop_caps: "СТОП", btn_restart_caps: "РЕСТАРТ",
    sec_reticulum_interface: "Интерфейс Reticulum",
    txt_i2p_add_iface_desc: "Добавить I2P интерфейс в конфиг Reticulum, указывающий на удалённый узел:",
    btn_add_to_config: "ДОБАВИТЬ В КОНФИГ", sec_local_tunnel: "Настройка локального туннеля",
    txt_i2p_setup_tunnel_desc: "Создать входящий I2P туннель для этого шлюза (чтобы другие могли подключаться анонимно):",
    btn_setup_i2p_tunnel: "НАСТРОИТЬ I2P ТУННЕЛЬ",
    btn_pages: "СТРАНИЦЫ", btn_scripts: "СКРИПТЫ", btn_open_rbrowser: "ОТКРЫТЬ RBROWSER",
    btn_nomadnet_chat: "ЧАТ NOMADNET", btn_save_caps: "СОХРАНИТЬ", btn_delete: "УДАЛИТЬ",
    btn_run: "ЗАПУСК", btn_new: "+ НОВЫЙ", txt_schedule: "Расписание",
    btn_micron_composer: "MICRON COMPOSER",
    mc_title: "Micron Page Composer v1.0", mc_add_h: "+ Заголовок", mc_add_txt: "+ Текст",
    mc_add_list: "+ Список", mc_add_link: "+ Ссылка", mc_add_nav: "+ Навигация",
    mc_add_div: "+ Разделитель", mc_add_raw: "+ Сырой / ASCII", mc_clear: "Очистить",
    mc_preview: "Предпросмотр", mc_code: "Микрокод (.mu)", mc_copy: "Копировать",
    mc_apply: "В редактор", mc_apply_save: "Применить и сохранить",
    mc_blk_heading: "Заголовок", mc_blk_text: "Текст", mc_blk_list: "Список",
    mc_blk_link: "Ссылка", mc_blk_nav: "Навигация", mc_blk_divider: "Разделитель", mc_blk_raw: "Сырой / ASCII",
    mc_ph_heading: "Текст заголовка...", mc_ph_text: "Читаемый текст...",
    mc_ph_list: "По одному пункту на строку...", mc_ph_label: "Текст кнопки", mc_ph_url: "/page/index.mu",
    mc_ph_raw: "ASCII-арт или сырой микрокод...", mc_empty: "Добавь блоки сверху, чтобы собрать страницу в читаемом виде.",
    mc_copied: "Микрокод скопирован", mc_fg: "Цвет:", mc_bg: "Заливка:",
    opt_disabled: "— выключено —", opt_every_5min: "Каждые 5 мин", opt_every_15min: "Каждые 15 мин",
    opt_every_30min: "Каждые 30 мин", opt_every_hour: "Каждый час", opt_every_6h: "Каждые 6 часов",
    opt_every_day: "Каждый день", btn_apply: "ПРИМЕНИТЬ",
    ph_lxmf_address: "LXMF адрес...", txt_select_contact: "Выберите контакт",
    txt_my_address: "Мой адрес:", title_copy_my_address: "Скопировать мой LXMF-адрес",
    btn_remove: "Удалить",
    title_chat_fav: "В избранное", title_chat_unfav: "Убрать из избранного",
    title_chat_rename: "Переименовать", title_chat_delete: "Удалить контакт",
    txt_chat_delete_confirm: "Удалить контакт «{name}» и историю чата на этом шлюзе?",
    txt_chat_last_msg: "Последнее сообщение", txt_chat_last_announce: "Последний анонс / видели",
    txt_rel_s: "{n} сек. назад", txt_rel_m: "{n} мин. назад", txt_rel_h: "{n} ч. назад", txt_rel_d: "{n} дн. назад",
    ph_attach_file: "Прикрепить файл", ph_attach_image: "Добавить картинку", ph_emoji: "Смайлики", ph_message: "Сообщение...", btn_send: "Отправить",
    img_q_low: "Низкое качество (320×320)", img_q_medium: "Среднее качество (640×640)", img_q_high: "Высокое качество (1280×1280)", img_q_original: "Оригинал",
    btn_reply: "Ответить", btn_retry: "Повторить", btn_delete_msg: "Удалить", btn_block: "Блок", txt_replying: "Ответ",
    btn_log_refresh: "↻ Обновить", txt_auto: "Авто", btn_clear_view: "Очистить вид",
    txt_download_backup_title: "⬇ Скачать бэкап",
    txt_backup_contents: "Будет сохранено:<br>• конфиги: reticulum, noema_bridge, nomadnet, i2p туннели<br>• идентификаторы: lxmf, reticulum, i2p ключи, rns адреса<br>• страницы: все .mu файлы<br>• скрипты: все .py и .sh<br>• данные: monitored_nodes, nomadnet hashes",
    btn_cancel_lc: "Отмена", btn_download: "⬇ Скачать",
    txt_confirm_title: "Подтверждение", btn_confirm_ok: "OK",
    txt_clear_nodes_confirm: "Очистить трекер узлов? Все найденные узлы будут удалены.",
    txt_clear_chat_all_confirm: "Очистить ВСЮ историю чата и файлы?",
    txt_nn_delete_confirm: "Удалить {name}?",
    txt_rns_restart_confirm: "Перезапустить дашборд, чтобы применить изменения конфига Reticulum?\n\nСтраница перезагрузится сама.",
    txt_iface_delete_confirm: "Удалить «{name}»?",
    txt_restore_title: "↑ Восстановить из бэкапа", txt_select_zip: "Выберите ZIP-файл бэкапа:",
    btn_restore_arrow: "↑ Восстановить",
    txt_reset_identity_title: "⚠︎ Сброс идентификаторов",
    txt_reset_identity_desc: "Будут сброшены: LXMF-адрес, I2P туннель, Reticulum identity, история чата.",
    btn_reset: "Сбросить",
    txt_rebooting_title: "⏻ Перезагрузка",
    txt_reboot_desc: "Сервер будет перезагружен. Все сервисы временно остановятся.",
    btn_reboot_icon: "⏻ Перезагрузить",
    toast_all_restarted: "Все сервисы перезапущены", toast_backup_error: "Ошибка бэкапа",
    toast_backup_downloaded: "Бэкап скачан", toast_select_file: "Выберите файл",
    toast_restored: "Восстановлено! Перезапустите сервисы.", toast_rebooting: "Перезагрузка...",
    toast_saved: "Сохранено", toast_upload_error: "Ошибка загрузки",
    toast_file_attached: "Файл прикреплён — добавьте текст или отправьте", toast_file_compressed: "Картинка сжата до {kb} КБ",
    toast_file_too_large: "Файл слишком большой для LXMF (макс. {mb} МБ). Выберите качество пониже.",
    toast_file_retry_compress: "Картинка была слишком большой — сжал и отправил снова",
    toast_name_saved: "Имя сохранено",
    toast_deleted_n: "Удалено сообщений: {n}", toast_history_cleared: "История очищена",
    toast_all_files_deleted: "Все файлы удалены",
    txt_polling_freq: "Частота опроса дашборда",
    txt_polling_desc: "Меньшая частота снижает нагрузку CPU на слабом железе (напр. Orange Pi Zero)",
    opt_fast: "Быстро (по умолчанию)", opt_normal: "Обычно (в 2 раза медленнее)", opt_slow: "Медленно / энергосбережение (в 4 раза медленнее)",
    th_component: "Компонент", th_installed: "Установлено", th_latest: "Последняя",
    txt_allowed_lxmf: "Разрешённые LXMF-адреса", ph_hex_lxmf: "hex LXMF адрес",
    txt_bot_token: "Bot Token", txt_chat_id: "Chat ID",
    txt_tg_bridge_msgs: "Сообщения LXMF Bridge", txt_tg_chat_msgs: "Сообщения чата", txt_tg_room_msgs: "Сообщения комнаты", txt_tg_voice_calls: "Голосовой вызов",
    btn_test: "Тест", txt_enabled: "Включено",
    txt_notif_sound: "Звук уведомления", txt_volume: "Громкость", txt_sound_phone: "Играет из динамика телефона, когда в чат приходит сообщение.", btn_add_lc: "Добавить",
    txt_hop: "хоп", txt_hops: "хопов", txt_hops_away: "отсюда", txt_path_searching: "Ищем путь…",
    txt_attempt_n: "попытка {n}",
  }
};

function t(key){
  const lang = localStorage.getItem("noema-lang") || "en";
  const dict = I18N[lang] || I18N.en;
  return dict[key] || I18N.en[key] || key;
}

function applyLang(){
  const lang = localStorage.getItem("noema-lang") || "en";
  document.getElementById("lang-toggle").textContent = lang === "en" ? "EN" : "RU";
  const dict = I18N[lang] || I18N.en;
  document.querySelectorAll("[data-i18n]").forEach(el => {
    const key = el.getAttribute("data-i18n");
    if(dict[key]) el.textContent = dict[key];
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach(el => {
    const key = el.getAttribute("data-i18n-placeholder");
    if(dict[key]) el.setAttribute("placeholder", dict[key]);
  });
  document.querySelectorAll("[data-i18n-title]").forEach(el => {
    const key = el.getAttribute("data-i18n-title");
    if(dict[key]) el.setAttribute("title", dict[key]);
  });
  document.querySelectorAll("[data-i18n-html]").forEach(el => {
    const key = el.getAttribute("data-i18n-html");
    if(dict[key]) el.innerHTML = dict[key];
  });
  if(typeof sdrLoadPresets === "function") sdrLoadPresets();
  try{ chatRelabelImgMenu(); }catch(e){}
  syncWardriveLanguage();
}

function syncWardriveLanguage(){
  const frame = document.getElementById("wardrive-frame");
  if(!frame || !frame.contentWindow) return;
  const lang = localStorage.getItem("noema-lang") || "en";
  frame.contentWindow.postMessage({type:"lang", lang}, "*");
}

const wardriveFrame = document.getElementById("wardrive-frame");
if(wardriveFrame) wardriveFrame.addEventListener("load", syncWardriveLanguage);

function toggleLang(){ setTimeout(_syncPageTitle,0); setTimeout(()=>{try{diagRender()}catch(e){} try{profRender()}catch(e){}},0); setTimeout(()=>{try{netmapRelang()}catch(e){}},0);
  const cur = localStorage.getItem("noema-lang") || "en";
  const next = cur === "en" ? "ru" : "en";
  localStorage.setItem("noema-lang", next);
  applyLang();
  if(typeof loadServices === "function") loadServices();
}

// Clock — follow UI language (not a hardcoded locale)
function _uiLocale(){ return (localStorage.getItem("noema-lang")||"en")==="ru" ? "ru-RU" : "en-GB"; }
var _frameDate="";
function _tickClock(){
  const n=new Date(), loc=_uiLocale();
  var hm=n.toLocaleTimeString(loc,{hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:false});
  var date=n.toLocaleDateString(loc,{weekday:"long",day:"numeric",month:"long",year:"numeric"});
  var fc=document.getElementById("frame-clock");
  if(fc) fc.textContent=date+"  ·  "+hm;
  if(date!==_frameDate){
    _frameDate=date;
    if(window._redrawFrame) window._redrawFrame();
  }
}
_tickClock();
setInterval(_tickClock,1000);

// System
async function loadSystem(){
  const r=await fetch(API+"/api/system?_="+Date.now());
  const d=await r.json();
  document.getElementById("uptime-lbl").textContent="Uptime: "+d.uptime;
    try{const vr=await fetch(API+"/api/version").then(r=>r.json());const vl=document.getElementById("rns-ver-lbl");if(vl&&vr.version)vl.textContent="Dashboard: v"+vr.version;}catch(e){}
  document.getElementById("ip-lbl").textContent=d.ip;
  const cpu=d.cpu||0, ram=d.ram_total?Math.round(d.ram_used/d.ram_total*100):0;
  const disk=d.disk_total?Math.round(d.disk_used/d.disk_total*100):0;
  const setBar = (pbId, valId, pct, val, warn, danger) => {
    const pb = document.getElementById(pbId);
    const vm = document.getElementById(valId);
    if(pb){ pb.style.width=pct+"%"; pb.className="pbf"+(pct>=danger?" r":pct>=warn?" a":""); }
    if(vm){ vm.className="vl"+(pct>=danger?" rd":pct>=warn?" am":""); if(val!==undefined) vm.textContent=val; }
  };
  setBar("pb-cpu",  "m-cpu",  Math.round(cpu),  Math.round(cpu)+"%",  60, 85);
  setBar("pb-ram",  "m-ram",  ram,               ram+"%",              70, 85);
  setBar("pb-disk", "m-disk", disk,              disk+"%",             75, 90);
  const tempPct = Math.min(Math.max((d.temp||0)/100*100, 0), 100);
  setBar("pb-temp", "m-temp", tempPct, d.temp+"°C", 50, 70);
  const _si=document.getElementById("sys-info"); if(_si) _si.innerHTML=
    `IP: ${esc(d.ip)}<br>Uptime: ${esc(d.uptime)}<br>RNS: ${esc(d.rns_version)}<br>Python: ${esc(d.py_version)}<br>CPU: ${cpu}%<br>RAM: ${d.ram_used}/${d.ram_total} MB<br>Disk: ${d.disk_used}/${d.disk_total} MB`;
  // home sys
  const _hs=document.getElementById("home-sys"); if(_hs) _hs.innerHTML=`IP: ${esc(d.ip)}<br>Uptime: ${esc(d.uptime)}<br>CPU: ${cpu}% · RAM: ${ram}% · Disk: ${disk}%<br>Temp: ${d.temp}°C`;
}

// MQTT status
async function checkMqttStatus(){
  try{
    const r=await fetch(API+"/api/mqtt/status");
    const d=await r.json();
    const el=document.getElementById("m-mqtt-status");
    el.textContent=d.status==="ok"?"OK":"Error";
    el.className="vl "+(d.status==="ok"?"g":"r");
    const pbMqtt=document.getElementById("pb-mqtt");
    if(pbMqtt){pbMqtt.style.width=d.status==="ok"?"100%":"0%";pbMqtt.className="pbf "+(d.status==="ok"?"g":"r");}
  }catch(e){}
}

// Which gateway address belongs to which service (shown under the service on the home page)
const SVC_ADDR = {
  dashboard: [["ap-chat-addr","txt_noema_chat"]],
  noema_lxmf_bridge: [["ap-lxmf-bridge","txt_lxmf_bridge"]],
  nomadnet: [["ap-nn-node","txt_nn_node"],["ap-nn-chat","txt_nn_chat"]],
  lxmd: [["ap-lxmd-prop","txt_lxmd_prop"]],
  i2pd: [["ap-i2p","txt_i2p_address"]],
  "noema-voice": [["ap-voice-room","txt_voice_room"],["ap-voice-dialin","txt_voice_dialin"]]
};
const ADDR_DESC = {txt_noema_chat:"txt_addr_noema_chat_desc", txt_lxmf_bridge:"txt_addr_bridge_desc", txt_nn_node:"txt_addr_nn_node_desc", txt_nn_chat:"txt_addr_nn_chat_desc", txt_lxmd_prop:"txt_addr_lxmd_prop_desc", txt_i2p_address:"txt_addr_i2p_desc", txt_voice_room:"txt_addr_voice_room_desc", txt_voice_dialin:"txt_addr_voice_dialin_desc"};
const ADDR_ICON = {txt_noema_chat:"💬", txt_lxmf_bridge:"🔹", txt_nn_node:"🌐", txt_nn_chat:"💬", txt_lxmd_prop:"📦", txt_i2p_address:"🔹", txt_voice_room:"🎙", txt_voice_dialin:"📞"};
const AP = {};   // address texts by element id, so a re-rendered service list keeps them
function apSet(id, val){ AP[id] = val; const e = document.getElementById(id); if(e){ e.textContent = val; e.title = val; } }

// Services
async function loadServices(){
  const r=await fetch(API+"/api/services");
  const raw=await r.json();
  // In FULL, dashboard owns Reticulum directly — rnsd is not used, hide it
  const data=raw.filter(s=>s.name!=="rnsd");
  const lang = localStorage.getItem("noema-lang")||"en";
  const _d = I18N[lang] || I18N.en;
  const _svcDescKey = {
    dashboard: "svc_desc_dashboard",
    noema_lxmf_bridge: "svc_desc_bridge",
    i2pd: "svc_desc_i2pd",
    nomadnet: "svc_desc_nomadnet",
    lxmd: "svc_desc_lxmd",
    rbrowser: "svc_desc_rbrowser",
    wardrive_bot: "svc_desc_wd_bot",
    wardrive_map: "svc_desc_wd_map",
    "noema-voice": "svc_desc_voice",
    "noema-radio": "svc_desc_radio",
  };
  const box=document.getElementById("svc-compact");
  if(box) box.innerHTML=data.map(s=>{
    const isAct = s.status==="active";
    const shortName = s.name.replace("noema_lxmf_","").replace("noema-","").replace("wardrive_","wd_");
    const desc = _d[_svcDescKey[s.name]] || "";
    const tipAct = lang==="ru" ? (isAct?"нажмите, чтобы остановить":"нажмите, чтобы запустить") : (isAct?"click to stop":"click to start");
    return `
    <div class="uac-svc-tile ${isAct?"on":"off"}">
      <button type="button" class="uac-svc-main" data-tip="${esc(s.name)} (${esc(s.status)}) · ${tipAct}" onclick="svcAction('${s.name}','${isAct?"stop":"start"}')">
        <span class="uac-svc-name">${esc(shortName)}</span>${desc?`<span class="uac-svc-desc">${esc(desc)}</span>`:""}
      </button>
      <button type="button" class="uac-svc-rst" data-tip="${esc(_d.btn_restart)}" onclick="svcAction('${s.name}','restart')">↺</button>
      <span class="uac-svc-led"></span>
    </div>`;
  }).join("");

  const addrsBox = document.getElementById("uac-addrs");
  if(addrsBox){
    const addrRows = [];
    data.forEach(s => {
      (SVC_ADDR[s.name]||[]).forEach(([id,k]) => {
        addrRows.push(`
          <button type="button" class="uac-addr-row" onclick="apCopy('${id}')" data-tip="${esc(t(ADDR_DESC[k]||""))}">
            <span class="uac-addr-k">${ADDR_ICON[k]||""} ${esc(t(k))}</span>
            <span class="uac-addr-v" id="${id}">${esc(AP[id]||"—")}</span>
          </button>`);
      });
    });
    addrsBox.innerHTML = addrRows.join("");
  }
}

(function(){
  let tipEl = null;
  function ensureTip(){
    if(tipEl) return tipEl;
    tipEl = document.createElement("div");
    tipEl.className = "noema-tip";
    document.body.appendChild(tipEl);
    return tipEl;
  }
  function posTip(e){
    if(!tipEl || !tipEl.classList.contains("show")) return;
    const pad = 10, w = tipEl.offsetWidth || 180, h = tipEl.offsetHeight || 28;
    const x = Math.min(e.clientX + 12, window.innerWidth - w - pad);
    const y = Math.min(e.clientY + 14, window.innerHeight - h - pad);
    tipEl.style.left = Math.max(pad, x) + "px";
    tipEl.style.top = Math.max(pad, y) + "px";
  }
  document.addEventListener("pointerover", e => {
    const tgt = e.target && e.target.closest ? e.target.closest("[data-tip]") : null;
    if(!tgt || !tgt.dataset.tip) return;
    const el = ensureTip();
    el.textContent = tgt.dataset.tip;
    el.classList.add("show");
    posTip(e);
  });
  document.addEventListener("pointermove", posTip);
  document.addEventListener("pointerout", e => {
    const tgt = e.target && e.target.closest ? e.target.closest("[data-tip]") : null;
    if(!tgt || !tipEl) return;
    if(e.relatedTarget && tgt.contains(e.relatedTarget)) return;
    tipEl.classList.remove("show");
  });
})();

async function svcAction(name,action){
  const r = await fetch(API+`/api/services/${name}/${action}`,{method:"POST"}).catch(()=>null);
  const d = r ? await r.json().catch(()=>({})) : {};
  if(name === "dashboard" && action === "restart"){
    toast("Dashboard restarting…");
    const tryReload = (n) => {
      fetch(API+"/api/system?_="+Date.now()).then(r=>{ if(r.ok) location.reload(); else if(n>0) setTimeout(()=>tryReload(n-1),1500); }).catch(()=>{ if(n>0) setTimeout(()=>tryReload(n-1),1500); });
    };
    setTimeout(()=>tryReload(20), 2500);
    return;
  }
  if(d && d.nomadnet_node_disabled){
    toast(t("toast_lxmd_nomadnet_off"));
  } else {
    toast(name+" "+action);
  }
  loadServices();
  if(name === "lxmd"){
    loadAddressesPanel();
    setTimeout(loadAddressesPanel, 4000);
  }
}

async function restartAll(){
  for(const s of ["noema_lxmf_bridge","nomadnet","dashboard"]){
    await fetch(API+`/api/services/${s}/restart`,{method:"POST"}).catch(()=>{});
  }
  toast(t("toast_all_restarted"));
  loadServices();
}

async function announceAll(){
  try {
    const r = await fetch(API+"/api/announce", {method:"POST"});
    const d = await r.json();
    const res = d.results || {};
    const msg = Object.entries(res).map(([k,v])=>`${k}: ${v}`).join(", ");
    showToast("📡 " + msg);
  } catch(e) {
    showToast("✕ " + e.message);
  }
}

// Modals
function showBackupModal(){const m=document.getElementById("backup-modal");m.style.display="flex";}
function showRestoreModal(){const m=document.getElementById("restore-modal");m.style.display="flex";}
function showResetModal(){const m=document.getElementById("reset-modal");m.style.display="flex";}
function showNoemaUpdateModal(){const m=document.getElementById("noema-update-modal");if(m) m.style.display="flex";}
function confirmNoemaUpdate(){
  closeModal("noema-update-modal");
  runCmd("noema_update");
}
async function _loadChatDisplayName(){
  try {
    const r = await fetch(API+"/api/chat/display_name");
    const d = await r.json();
    const el = document.getElementById("chat-display-name");
    if(el && d.display_name) el.value = d.display_name;
  } catch(e){}
}

async function saveChatDisplayName(){
  const name = document.getElementById("chat-display-name")?.value?.trim();
  if(!name){ showToast("Enter a name"); return; }
  const r = await fetch(API+"/api/chat/settings", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({display_name: name})});
  const d = await r.json();
  if(d.ok){
    showToast("✓ Saved — restarting…");
    setTimeout(async()=>{
      await fetch(API+"/api/services/dashboard/restart", {method:"POST"});
    }, 800);
  }
}

async function _loadChatPropagationNode(){
  try {
    const r = await fetch(API+"/api/chat/propagation_node");
    const d = await r.json();
    const el = document.getElementById("chat-propagation-node");
    if(el && d.propagation_node) el.value = d.propagation_node;
  } catch(e){}
}

async function saveChatPropagationNode(){
  const hash = document.getElementById("chat-propagation-node")?.value?.trim();
  if(!hash || hash.length !== 32 || !/^[0-9a-fA-F]+$/.test(hash)){
    toast("Enter a 32-char hex destination hash", false); return;
  }
  try {
    const r = await fetch(API+"/api/chat/propagation_node", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({propagation_node: hash})});
    const d = await r.json();
    if(d.ok) toast("✓ Propagation node updated");
    else toast("✕ " + (d.error || "failed"), false);
  } catch(e){ toast("✕ " + e.message, false); }
}

async function useOwnLxmdPropagation(){
  try {
    const d = await fetch(API+"/api/addresses").then(r=>r.json());
    const hash = d.lxmd_propagation || AP["ap-lxmd-prop"] || "";
    if(!hash || hash.length !== 32){
      toast(t("txt_lxmd_prop_missing"), false);
      return;
    }
    const el = document.getElementById("chat-propagation-node");
    if(el) el.value = hash;
    await saveChatPropagationNode();
  } catch(e){ toast("✕ " + e.message, false); }
}

async function saveChatSettings(){
  const msgs = parseInt(document.getElementById("chat-limit-msgs").value)||200;
  const files = parseInt(document.getElementById("chat-limit-files").value)||50;
  const st = document.getElementById("chat-settings-status");
  try{
    await fetch(API+"/api/chat/settings", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({max_msgs:msgs, max_files_mb:files})});
    st.textContent = "Saved"; st.style.display="block";
    setTimeout(()=>st.style.display="none", 2000);
  }catch(e){ st.textContent="Error"; st.style.display="block"; }
}

async function chatCleanupFiles(){
  const files = parseInt(document.getElementById("chat-limit-files").value)||50;
  const st = document.getElementById("chat-settings-status");
  try{
    const r = await fetch(API+"/api/chat/cleanup", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({max_files_mb:files})});
    const d = await r.json();
    st.textContent = d.freed ? "Freed: "+Math.round(d.freed/1024/1024*10)/10+" MB" : "Done";
    st.style.display="block";
    setTimeout(()=>st.style.display="none", 3000);
  }catch(e){ st.textContent="Error"; st.style.display="block"; }
}

async function chatClearAll(){
  if(!(await uiConfirm({title:t("txt_confirm_title"), body:t("txt_clear_chat_all_confirm"), danger:true}))) return;
  const st = document.getElementById("chat-settings-status");
  try{
    await fetch(API+"/api/chat/history/clear", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({days:0})});
    await fetch(API+"/api/chat/cleanup", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({max_files_mb:0})});
    st.textContent = "Cleared"; st.style.display="block";
    setTimeout(()=>st.style.display="none", 2000);
    // Refresh chat UI
    if(chatCurrentAddr) renderChatMsgs([]);
  }catch(e){ st.textContent="Error"; st.style.display="block"; }
}

async function doResetIdentity(){
  const st=document.getElementById("reset-status");
  st.textContent="Resetting...";
  try{
    const r=await fetch(API+"/api/reset_identity",{method:"POST"});
    const d=await r.json();
    if(d.ok){
      closeModal("reset-modal");
      // Show overlay with countdown
      const ov=document.createElement("div");
      ov.style.cssText="position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,.85);z-index:9999;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:12px";
      ov.innerHTML="<div style='font-size:18px;font-weight:700;color:#4aabde'>Identity Reset</div><div style='font-size:13px;color:#8b91b8'>Please wait...</div><div id='reset-cnt' style='font-size:24px;font-weight:700;color:#ffffff'>8</div>";
      document.body.appendChild(ov);
      let n=8;
      const t=setInterval(()=>{
        n--;
        const el=document.getElementById("reset-cnt");
        if(el) el.textContent=n;
        if(n<=0){clearInterval(t);location.reload();}
      },1000);
    } else {
      st.style.color="var(--rd)";st.textContent="Error: "+d.error;
    }
  }catch(e){st.style.color="var(--rd)";st.textContent="Error: "+_errMsg(e);}
}
async function checkGitUpdate(){
  try{
    const d = await fetch(API+"/api/git_status").then(r=>r.json());
    const wrap = document.getElementById("git-update-wrap");
    const badge = document.getElementById("git-update-badge");
    const notes = document.getElementById("git-update-notes");
    const notesSys = document.getElementById("noema-update-notes");
    const notesUrl = "https://github.com/e2ret/NOEMA-RNSGate-FULL/blob/main/CHANGELOG.md";
    if(notes) notes.href = notesUrl;
    if(notesSys) notesSys.href = notesUrl;
    if(!wrap || !badge) return;
    if(d.update_available){
      wrap.style.display="flex";
      badge.style.display="";
      badge.title=d.behind+" commit(s) behind";
      const count = document.getElementById("git-update-count");
      if(count) count.textContent = d.behind;
      if(notes) notes.textContent = t("txt_noema_update_notes");
    }
    else if(d.error==="git-missing"){
      wrap.style.display="flex";
      badge.style.display="none";
      if(notes){
        notes.removeAttribute("href");
        notes.textContent = t("txt_git_missing");
      }
    }
    else { wrap.style.display="none"; badge.style.display=""; }
  }catch(e){}
}
async function checkRnsVersion(){
  try{
    const d = await fetch(API+"/api/rns_update_check").then(r=>r.json());
    if(d.error) return;
    document.getElementById("rns-cur-ver").textContent = d.current || "—";
    document.getElementById("rns-latest-ver").textContent = d.latest || "—";
    if(d.python) document.getElementById("ver-python").textContent = d.python;
    const tbl = document.getElementById("ver-table");
    let updCount = 0;
    if(tbl && d.components){
      tbl.innerHTML = d.components.map(c => {
        const notInstalled = !c.installed || c.installed === "—";
        const upd = c.latest && c.latest !== "—" && !notInstalled && c.installed !== c.latest;
        if(upd) updCount++;
        const instColor = notInstalled ? "var(--rd)" : "var(--tx)";
        const latColor  = upd ? "var(--am)" : c.latest === "—" ? "var(--mu)" : "var(--gr)";
        const btnLabel = notInstalled ? "INSTALL" : "UPDATE";
        const showBtn = notInstalled && c.latest && c.latest !== "—" || upd;
        const btn = showBtn ? `<button class="sys-btn teal" style="padding:2px 10px;font-size:11px" onclick="updatePkg('${c.pkg||c.name.toLowerCase()}')">${btnLabel}</button>` : "";
        return `<tr>
          <td style="color:var(--mu);padding:6px 8px 6px 0">${c.name}</td>
          <td style="color:${instColor};padding:6px 8px">${c.installed}</td>
          <td style="color:${latColor};padding:6px 8px">${c.latest||"—"}</td>
          <td style="text-align:right;padding:6px 0 6px 8px">${btn}</td>
        </tr>`;
      }).join("");
    }
    const badge = document.getElementById("update-badge");
    if(badge){
      if(updCount>0){
        badge.textContent = updCount;
        badge.style.display = "block";
        const pill = document.getElementById("system-pill");
        if(pill){
          const ic = pill.querySelector(".hub-pill-ic");
          const r = (ic||pill).getBoundingClientRect();
          badge.style.left = (r.right - 10) + "px";
          badge.style.top  = (r.top - 6) + "px";
        }
      } else badge.style.display="none";
    }
  }catch(e){}
}
async function updatePkg(pkg){
  const st = document.getElementById("rns-update-status");
  st.style.display="block"; st.textContent="Updating "+pkg+"...";
  try{
    const r = await fetch(API+"/api/rns_update",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({package:pkg})});
    const d = await r.json();
    st.style.color = d.ok ? "var(--teal)" : "var(--rd)";
    st.textContent = d.ok ? pkg+" updated!" : "Error: "+(d.error||"");
    if(d.ok) setTimeout(checkRnsVersion, 2000);
  }catch(e){ st.style.color="var(--rd)"; st.textContent="Error: "+_errMsg(e); }
}
async function rnsUpdate(){
  const st = document.getElementById("rns-update-status");
  st.style.display = "block";
  st.textContent = "Updating...";
  try{
    const d = await fetch(API+"/api/run_cmd",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({cmd:"rns_update"})}).then(r=>r.json());
    st.textContent = d.output || d.error || "Done";
    setTimeout(checkRnsVersion, 3000);
  }catch(e){ st.textContent = "Error: "+_errMsg(e); }
}
function showRebootModal(){const m=document.getElementById("reboot-modal");m.style.display="flex";}
function closeModal(id){const el=document.getElementById(id); if(el) el.style.display="none";}

let _uiConfirmResolve = null;
function uiConfirm(opts){
  opts = opts || {};
  return new Promise(resolve => {
    if(_uiConfirmResolve){ try{ _uiConfirmResolve(false); }catch(e){} }
    _uiConfirmResolve = resolve;
    const m = document.getElementById("ui-confirm-modal");
    const title = document.getElementById("ui-confirm-title");
    const body = document.getElementById("ui-confirm-body");
    const okBtn = document.getElementById("ui-confirm-ok");
    const cancelBtn = document.getElementById("ui-confirm-cancel");
    if(title) title.textContent = opts.title || t("txt_confirm_title");
    if(body) body.textContent = opts.body || "";
    if(cancelBtn) cancelBtn.textContent = t("btn_cancel_lc");
    if(okBtn){
      okBtn.textContent = opts.okLabel || t("btn_confirm_ok");
      okBtn.className = "sys-btn " + (opts.danger ? "rd" : "teal");
    }
    const card = document.getElementById("ui-confirm-card");
    const titleEl = document.getElementById("ui-confirm-title");
    if(card) card.classList.toggle("danger", !!opts.danger);
    if(titleEl) titleEl.classList.toggle("danger", !!opts.danger);
    if(m) m.style.display = "flex";
  });
}
function uiConfirmFinish(ok){
  closeModal("ui-confirm-modal");
  const r = _uiConfirmResolve;
  _uiConfirmResolve = null;
  if(r) r(!!ok);
}

let _uiPromptResolve = null;
function uiPrompt(opts){
  opts = opts || {};
  return new Promise(resolve => {
    if(_uiPromptResolve){ try{ _uiPromptResolve(null); }catch(e){} }
    _uiPromptResolve = resolve;
    const m = document.getElementById("ui-prompt-modal");
    const title = document.getElementById("ui-prompt-title");
    const body = document.getElementById("ui-prompt-body");
    const inp = document.getElementById("ui-prompt-input");
    const okBtn = document.getElementById("ui-prompt-ok");
    const cancelBtn = document.getElementById("ui-prompt-cancel");
    if(title) title.textContent = opts.title || t("txt_confirm_title");
    if(body){
      if(opts.body){ body.style.display = ""; body.textContent = opts.body; }
      else { body.style.display = "none"; body.textContent = ""; }
    }
    if(cancelBtn) cancelBtn.textContent = t("btn_cancel_lc");
    if(okBtn) okBtn.textContent = opts.okLabel || t("btn_save");
    if(inp){
      inp.value = opts.value == null ? "" : String(opts.value);
      inp.maxLength = opts.maxLength || 64;
      inp.placeholder = opts.placeholder || "";
    }
    if(m) m.style.display = "flex";
    setTimeout(()=>{
      if(!inp) return;
      inp.focus();
      inp.select();
    }, 30);
  });
}
function uiPromptFinish(value){
  closeModal("ui-prompt-modal");
  const r = _uiPromptResolve;
  _uiPromptResolve = null;
  if(r) r(value === null || value === undefined ? null : String(value));
}
document.addEventListener("keydown", e => {
  if(e.key !== "Escape") return;
  const c = document.getElementById("ui-confirm-modal");
  if(c && c.style.display === "flex"){ uiConfirmFinish(false); return; }
  const p = document.getElementById("ui-prompt-modal");
  if(p && p.style.display === "flex") uiPromptFinish(null);
});

async function doBackupDownload(){
  closeModal("backup-modal");
  try{
    const r=await fetch(API+"/api/backup/download");
    if(!r.ok){toast(t("toast_backup_error"),false);return;}
    const blob=await r.blob();
    const url=URL.createObjectURL(blob);
    const a=document.createElement("a");
    a.href=url;
    const ts=new Date().toISOString().slice(0,16).replace("T","_").replace(/:/g,"-");
    a.download="meshgate_backup_"+ts+".zip";
    a.click();
    URL.revokeObjectURL(url);
    toast(t("toast_backup_downloaded"));
  }catch(e){toast("Error: "+_errMsg(e),false);}
}

async function doRestore(){
  const file=document.getElementById("restore-file").files[0];
  if(!file){toast(t("toast_select_file"),false);return;}
  closeModal("restore-modal");
  const fd=new FormData();
  fd.append("file",file);
  try{
    const r=await fetch(API+"/api/backup/restore",{method:"POST",body:fd});
    const d=await r.json();
    if(d.ok) toast(t("toast_restored"));
    else toast("Error: "+d.error,false);
  }catch(e){toast("Error: "+_errMsg(e),false);}
}

async function doReboot(){
  closeModal("reboot-modal");
  await fetch(API+"/api/reboot",{method:"POST"});
  toast(t("toast_rebooting"));
}

// LXMF
async function loadLxmf(){
  const r=await fetch(API+"/api/lxmf?since=0");
  const d=await r.json();
  lxmfMsgs=d.msgs||[];
  renderLxmf();
  // stats
  const s=await fetch(API+"/api/lxmf/stats").then(r=>r.json());
  document.getElementById("m-lxmf-sent").textContent=s.count?.sent||0;
  document.getElementById("m-lxmf-recv").textContent=s.count?.recv||0;
  const sent=s.count?.sent||0, recv=s.count?.recv||0, maxLxmf=Math.max(sent,recv,10);
  const pbSent=document.getElementById("pb-lxmf-sent"); if(pbSent) pbSent.style.width=Math.min(sent/maxLxmf*100,100)+"%";
  const pbRecv=document.getElementById("pb-lxmf-recv"); if(pbRecv) pbRecv.style.width=Math.min(recv/maxLxmf*100,100)+"%";
  // last msg
  if(lxmfMsgs.length>0){
    // home msgs
    const recent=lxmfMsgs.slice(-5).reverse();
    document.getElementById("home-msgs").innerHTML=recent.map(m=>{
      const {ts,content,isSend}=parseLxmfMsg(m);
      return `<div style="border-bottom:1px solid var(--s3);padding:2px 0"><span style="color:var(--mu);margin-right:6px">${esc(ts)}</span><span style="color:${isSend?"var(--gr)":"var(--bl)"}"> ${isSend?"→":"←"}</span> ${esc(content)}</div>`;
    }).join("")||"no messages";
  }
}

function parseLxmfMsg(raw){
  try{
    const jsonPart=raw.split(">>")[1]?.trim();
    const d=JSON.parse(jsonPart);
    const content=d.content||d.destination||"";
    const ts=raw.match(/\[(.+?)\]/)?.[1]||"";
    const isSend=raw.includes("lxmf/send");
    return {ts, content, isSend};
  }catch(e){
    return {ts:"", content:raw, isSend:false};
  }
}

function renderLxmf(){
  const box=document.getElementById("lxmf-box");
  box.innerHTML=lxmfMsgs.map(m=>{
    const {ts,content,isSend}=parseLxmfMsg(m);
    const dir=isSend?"→":"←";
    const cls=isSend?"send":"recv";
    return `<div class="lm ${cls}"><span class="ts">${esc(ts)}</span><span style="color:${isSend?"var(--gr)":"var(--bl)"}">${dir}</span> ${esc(content)}</div>`;
  }).join("");
  box.scrollTop=box.scrollHeight;
}

async function clearLxmf(){
  await fetch(API+"/api/lxmf/clear",{method:"POST"});
  lxmfMsgs=[];
  renderLxmf();
}

// Topology update
async function updateTopology(){
  try{
    const sv=await fetch(API+"/api/services").then(r=>r.json());
    const rns=sv.find(s=>s.name==="rnsd");
    const lxmf=sv.find(s=>s.name==="noema_lxmf_bridge");
    // In FULL, no rnsd — show NET node as always active (TCP prop nodes)
    {
      document.getElementById("mg-n-rns")?.classList.remove("dim");
      document.getElementById("mg-l-rns")?.classList.remove("off");
    }
    if(lxmf){
      const on=lxmf.status==="active";
      const hub=document.getElementById("mg-n-hub");
      hub?.classList.toggle("dim",!on);
      document.getElementById("mg-l-rns")?.classList.toggle("off",!on);
      document.getElementById("mg-l-mqtt")?.classList.toggle("off",!on);
      document.getElementById("mg-l-net")?.classList.toggle("off",!on);
      const el=document.getElementById("mg-hub-status");
      if(el) el.textContent="● "+(on?"active":"inactive");
    }
    const mq=await fetch(API+"/api/mqtt/status").then(r=>r.json());
    const mqOn=mq.status==="ok";
    document.getElementById("mg-n-mqtt")?.classList.toggle("dim",!mqOn);
    document.getElementById("mg-l-mqtt")?.classList.toggle("off",!mqOn);
    const ms=document.getElementById("mg-mqtt-status");
    if(ms) ms.textContent="broker · "+(mqOn?"OK":"error");

    const rnsStatus=await fetch(API+"/api/rnstatus").then(r=>r.json());
    const ifaces=rnsStatus.interfaces||[];
    const upCnt=ifaces.filter(i=>i.fields&&String(i.fields["Status"]||"").startsWith("Up")).length;
    const hnIf=document.getElementById("hn-ifaces");
    if(hnIf) hnIf.textContent = ifaces.length ? `${upCnt} / ${ifaces.length}` : "—";
    try{
      const nd=await fetch(API+"/api/nodes?_="+Date.now()).then(r=>r.json());
      const nlist=nd.nodes||[];
      const hnN=document.getElementById("hn-nodes");
      const hnL=document.getElementById("hn-lora");
      if(hnN) hnN.textContent = String(nlist.length);
      if(hnL) hnL.textContent = String(nlist.filter(n=>n.via_rnode).length);
    }catch(e){}
    try{
      const ls=await fetch(API+"/api/lxmd/stats").then(r=>r.json());
      const hnX=document.getElementById("hn-lxmd");
      if(hnX) hnX.textContent = `${ls.messages||0} · ${ls.peers||0}p`;
    }catch(e){}
    const rnode=ifaces.find(i=>i.name&&i.name.includes("RNode"));
    const rnodeOn=rnode&&rnode.fields&&(rnode.fields["Status"]||"").startsWith("Up");
    document.getElementById("mg-n-rnode")?.classList.toggle("dim",!rnodeOn);
    document.getElementById("mg-l-rnode")?.classList.toggle("off",!rnodeOn);

    // I2P status
    try{
      const i2p=await fetch(API+"/api/i2p/status").then(r=>r.json());
      const i2pOn=i2p.running;
      document.getElementById("mg-n-i2p")?.classList.toggle("dim",!i2pOn);
      document.getElementById("mg-l-i2p")?.classList.toggle("off",!i2pOn);
      const is=document.getElementById("mg-i2p-status");
      if(is) is.textContent="i2pd · "+(i2pOn?"running":"stopped");
    } catch(e){}
    try{
      const nn=await fetch(API+"/api/nomadnet/status").then(r=>r.json());
      const nnOn=nn.running;
      document.getElementById("mg-n-nn")?.classList.toggle("dim",!nnOn);
      document.getElementById("mg-l-nn")?.classList.toggle("off",!nnOn);
      const ns=document.getElementById("mg-nn-status");
      if(ns) ns.textContent="nomadnet · "+(nnOn?"active":"stopped");
    }catch(e){}
    try{
      const rb=await fetch(API+"/api/services/rbrowser/status").then(r=>r.json());
      const rbOn=rb.enabled==="active"||false;
      const svcs=await fetch(API+"/api/services").then(r=>r.json());
      const rbSvc=svcs.find(s=>s.name==="rbrowser");
      const rbActive=rbSvc&&rbSvc.status==="active";
      document.getElementById("mg-n-rb")?.classList.toggle("dim",!rbActive);
      document.getElementById("mg-l-rb")?.classList.toggle("off",!rbActive);
      const rs=document.getElementById("mg-rb-status");
      if(rs) rs.textContent="rbrowser · "+(rbActive?"active":"stopped");
    }catch(e){}
    try{
      const voiceSvc=sv.find(s=>s.name==="noema-voice");
      const voiceOn=!!(voiceSvc&&voiceSvc.status==="active");
      document.getElementById("mg-n-voice")?.classList.toggle("dim",!voiceOn);
      document.getElementById("mg-l-voice")?.classList.toggle("off",!voiceOn);
      const vs=document.getElementById("mg-voice-status");
      if(vs) vs.textContent="noema-voice · "+(voiceOn?"active":"stopped");
    }catch(e){}
    try{
      const radioSvc=sv.find(s=>s.name==="noema-radio");
      let radioOn=!!(radioSvc&&radioSvc.status==="active");
      let radioLbl="stopped";
      try{
        const rs=await fetch(API+"/api/radio/status").then(r=>r.json());
        if(rs && rs.available===false){
          radioOn=false; radioLbl="n/a";
        }else if(rs && rs.active){
          radioOn=true; radioLbl="on air";
        }else{
          radioOn=false; radioLbl="idle";
        }
      }catch(_e){
        radioLbl=radioOn?"active":"idle";
      }
      document.getElementById("mg-n-radio")?.classList.toggle("dim",!radioOn);
      document.getElementById("mg-l-radio")?.classList.toggle("off",!radioOn);
      const rsEl=document.getElementById("mg-radio-status");
      if(rsEl) rsEl.textContent="noema-radio · "+radioLbl;
    }catch(e){}
    try{
      const lxmdSvc=sv.find(s=>s.name==="lxmd");
      const lxmdOn=!!(lxmdSvc&&lxmdSvc.status==="active");
      document.getElementById("mg-n-lxmd")?.classList.toggle("dim",!lxmdOn);
      document.getElementById("mg-l-lxmd")?.classList.toggle("off",!lxmdOn);
      let lxmdLbl=lxmdOn?"active":"lxmd · stopped";
      if(lxmdOn){
        try{
          const ls=await fetch(API+"/api/lxmd/stats").then(r=>r.json());
          if(ls && typeof ls.messages==="number") lxmdLbl=`${ls.messages} msgs · ${ls.peers||0} peers`;
        }catch(_e){}
      }
      const lsEl=document.getElementById("mg-lxmd-status");
      if(lsEl) lsEl.textContent=lxmdLbl;
    }catch(e){}
  }catch(e){}
}

// Polling LXMF
let lxmfTotal=0;
async function pollLxmf(){
  try{
    const r=await fetch(API+"/api/lxmf?since="+lxmfTotal);
    const d=await r.json();
    if(d.msgs&&d.msgs.length>0){
      lxmfMsgs=[...lxmfMsgs,...d.msgs];
      lxmfTotal=d.total;
      renderLxmf();
    }
    const s=await fetch(API+"/api/lxmf/stats").then(r=>r.json());
    document.getElementById("m-lxmf-sent").textContent=s.count?.sent||0;
    document.getElementById("m-lxmf-recv").textContent=s.count?.recv||0;
  }catch(e){}
}

// RNS
let _rnstatusByName = {}; // interface name -> status string ("Up"/"Down"/etc)

async function loadRns(){
  const r=await fetch(API+"/api/rnstatus");
  const d=await r.json();
  const ifaces=d.interfaces||[];
  _rnstatusByName = {};
  ifaces.forEach(i => { _rnstatusByName[i.name] = i.fields["Status"] || ""; });
  const el=document.getElementById("rns-list");
  if(!el) return;
  el.innerHTML=ifaces.map(i=>{
    const status=i.fields["Status"]||"—";
    const color=status.startsWith("Up")?"var(--gr)":"var(--rd)";
    const fields=Object.entries(i.fields).map(([k,v])=>`<span style="color:var(--mu)">${esc(k)}:</span> ${esc(v)}`).join(" &nbsp;·&nbsp; ");
    return `<div style="padding:8px 0;border-bottom:1px solid var(--s3)">
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px">
        <div style="width:8px;height:8px;border-radius:50%;background:${color}"></div>
        <b>${esc(i.name)}</b>
      </div>
      <div style="font-size:11px;color:var(--mu);padding-left:16px">${fields}</div>
    </div>`;
  }).join("")||"no data";
  // home rns
  document.getElementById("home-rns").innerHTML=ifaces.map(i=>{
    const status=i.fields["Status"]||"—";
    const color=status.startsWith("Up")?"var(--gr)":"var(--rd)";
    return `<div style="display:flex;align-items:center;gap:6px"><div style="width:6px;height:6px;border-radius:50%;background:${color}"></div>${esc(i.name)}</div>`;
  }).join("")||"—";
}

// Logs
let _logAutoTimer = null;
async function loadLogs(){
  const unit=document.getElementById("log-unit").dataset.value;
  try{
    const r=await fetch(API+"/api/logs/"+unit);
    const lines=await r.json();
    const box=document.getElementById("log-box");
    box.innerHTML=lines.map(l=>`<div class="ll ${l.l}">${esc(l.t)}</div>`).join("");
    box.scrollTop=box.scrollHeight;
  }catch(e){}
}
document.getElementById("log-unit").addEventListener("click", e => {
  const b = e.target.closest("button");
  if(!b) return;
  const root = document.getElementById("log-unit");
  root.dataset.value = b.dataset.unit;
  root.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
  loadLogs();
});
function clearLogView(){
  document.getElementById("log-box").replaceChildren();
}
function toggleLogAuto(){
  const on=document.getElementById("log-auto").checked;
  if(on){ _logAutoTimer=setInterval(loadLogs,3000 * _pollMul); }
  else{ clearInterval(_logAutoTimer); _logAutoTimer=null; }
}

// Configs
let _rnsCfgCache = null;

// (старая _rnsTogglesLoad удалена — заменена на _rnsIfacesLoad)
async function _rnsToggleTransport() {
  if(!_rnsCfgCache) return;
  const cur = _rnsCfgCache.reticulum?.enable_transport || "No";
  _rnsCfgCache.reticulum = { ...(_rnsCfgCache.reticulum||{}), enable_transport: cur === "Yes" ? "No" : "Yes" };
  await _rnsSaveToggle();
}

// --- Флаг включённости интерфейса ---
// Читаем оба ключа (`enabled`, `interface_enabled`) и все формы значений.
// Пишем всегда `enabled = yes/no`.
function _ifaceEnabledKey(params) {
  return 'enabled';
}
function _ifaceIsEnabled(params) {
  const p = params || {};
  const raw = p.enabled !== undefined ? p.enabled
            : (p.interface_enabled !== undefined ? p.interface_enabled : null);
  if (raw === null || raw === undefined || raw === '') return true; // не указано = включён
  const v = String(raw).trim().toLowerCase();
  return !(v === 'no' || v === 'false' || v === '0' || v === 'off' || v === 'n');
}
function _ifaceEnabledValue(params, on) {
  return on ? 'yes' : 'no';
}

async function _rnsToggleIface(idx) {
  if(!_rnsCfgCache) return;
  const iface = _rnsCfgCache.interfaces[idx];
  if(!iface) return;
  const p = iface.params || {};
  const nowOn = _ifaceIsEnabled(p);
  const key = _ifaceEnabledKey(p);
  const next = { ...p };
  // убираем возможный дубль второго ключа, чтобы RNS не запутался
  delete next.enabled; delete next.interface_enabled;
  next[key] = _ifaceEnabledValue(p, !nowOn);
  iface.params = next;
  await _rnsSaveToggle();
}

async function _rnsSaveToggle() {
  const st = document.getElementById("rns-toggle-status");
  if(st) { st.style.display=""; st.style.color="var(--teal)"; st.textContent="Saving…"; }
  try {
    const r = await fetch(API+"/api/rns_config_save", {
      method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify(_rnsCfgCache)
    });
    const d = await r.json();
    if(d.ok || d.status==="ok") {
      _rnsConfigDirty = true;
      if(st) { st.textContent="✓ Saved — restart dashboard to apply"; setTimeout(()=>{ if(st) st.style.display="none"; }, 4000); }
      _rnsIfacesLoad();
    } else {
      if(st) { st.style.color="var(--rd)"; st.textContent="✕ "+(d.error||"Error"); }
    }
  } catch(e) {
    if(st) { st.style.color="var(--rd)"; st.textContent="✕ "+e; }
  }
}

async function loadConfigs(){
  const r=await fetch(API+"/api/configs");
  cfgData=await r.json();
  const tabs=document.getElementById("cfg-tabs");
  tabs.innerHTML=Object.keys(cfgData).map(k=>`<div class="ctab" onclick="selectCfg('${k}',this)">${esc(k)}</div>`).join("");
  const first=tabs.querySelector(".ctab");
  if(first){first.click();}
}

function selectCfg(name,el){
  document.querySelectorAll(".ctab").forEach(t=>t.classList.remove("active"));
  el.classList.add("active");
  curCfg=name;
  document.getElementById("cfg-path").textContent=cfgData[name].path;
  document.getElementById("cfg-area").value=cfgData[name].content;
}

async function saveConfig(){
  if(!curCfg)return;
  const content=document.getElementById("cfg-area").value;
  const r=await fetch(API+"/api/configs/"+curCfg,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({content})});
  const d=await r.json();
  if(d.ok){
    toast(t("toast_saved"));
    // В FULL нет rnsd: Reticulum живёт в процессе дашборда.
    // Для reticulum.cfg предлагаем перезапуск дашборда, остальное — как раньше.
    if(curCfg === "reticulum"){
      _rnsConfigDirty = true;
      _rnsIfacesLoad();
      toast("Saved — restart dashboard to apply");
    } else {
      const svcMap={"noema_lxmf_bridge":"noema_lxmf_bridge","nomadnet":"nomadnet"};
      const svc=svcMap[curCfg];
      if(svc){
        await fetch(API+"/api/services/"+svc+"/restart",{method:"POST"});
        toast("Restarting "+svc+"...");
      }
    }
  } else toast("Error: "+d.error,false);
}

function downloadConfig(){
  if(!curCfg)return;
  const blob=new Blob([document.getElementById("cfg-area").value],{type:"text/plain"});
  const a=document.createElement("a");
  a.href=URL.createObjectURL(blob);
  a.download=curCfg+".cfg";
  a.click();
}

// Nodes monitor
async function loadNodeStatuses() {
  try {
    const d = await fetch(API+"/api/nodes_monitor").then(r=>r.json());
    _nodeStatuses = {};
    (Array.isArray(d)?d:(d.nodes||[])).forEach(n => {
      _nodeStatuses[n.host+':'+n.port] = n.online===true || n.status==='online';
    });
  } catch(e) {}
}

async function loadNodesMonitor(){
  const r=await fetch(API+"/api/nodes_monitor");
  const nodes=await r.json();
  document.getElementById("home-nodes").innerHTML=nodes.map(n=>`
    <div style="display:flex;align-items:center;gap:6px">
      <div style="width:6px;height:6px;border-radius:50%;background:${n.status==="online"?"var(--gr)":"var(--rd)"}"></div>
      ${esc(n.name)}
    </div>`).join("")||"—";
}

// QR
function showQR(){
  const addr=document.getElementById("lxmf-addr-lbl").textContent;
  if(addr==="—")return;
  const url=`https://lxmf.reticulum.io/?addr=${addr}`;
  const modal=document.getElementById("qr-modal");
  modal.style.display="flex";
  document.getElementById("qr-addr").textContent=addr;
  document.getElementById("qr-box").innerHTML=`<img src="https://api.qrserver.com/v1/create-qr-code/?size=200x200&data=${encodeURIComponent(url)}" style="width:200px;height:200px;border-radius:12px">`;
}

// Addresses
async function loadAddresses(){
  try{
    const d=await fetch(API+"/api/addresses").then(r=>r.json());
    if(d.lxmf_bridge) document.getElementById("lxmf-addr-lbl").textContent=d.lxmf_bridge;
  }catch(e){}
}

function copyGroupAddr(){
  const p=document.getElementById("group-chat-pill");
  const addr=p?.dataset.full;
  if(!addr) return;
  const doCopy = () => {
    const l=document.getElementById("group-addr-lbl");
    const orig=l.textContent;
    l.textContent="copied!";
    setTimeout(()=>{ l.textContent=orig; }, 1200);
  };
  if(navigator.clipboard && window.isSecureContext){
    navigator.clipboard.writeText(addr).then(doCopy).catch(()=>fallbackCopy(addr,doCopy));
  } else {
    fallbackCopy(addr, doCopy);
  }
}
function fallbackCopy(text, cb){
  const ta=document.createElement("textarea");
  ta.value=text; ta.style.position="fixed"; ta.style.opacity="0";
  document.body.appendChild(ta); ta.select();
  try{ document.execCommand("copy"); cb&&cb(); }catch(e){}
  document.body.removeChild(ta);
}

function refreshAll(){
  loadServices();
  checkMqttStatus();
  loadAddresses();
  loadRns();
}

// CHAT
async function _chatSaveContacts(){
  await fetch(API+"/api/chat/contacts", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(chatContacts)});
}

async function chatRenameContact(addr){
  addr = addr || chatCurrentAddr;
  if(!addr) return;
  const c = chatContacts.find(x=>x.addr===addr);
  const current = c?.name || addr.slice(0,8);
  const newName = await uiPrompt({
    title: t("title_chat_rename"),
    value: current,
    maxLength: 64,
    okLabel: t("btn_save")
  });
  if(newName===null) return;
  const name = newName.trim() || addr.slice(0,8);
  if(name === current) return;
  if(c) c.name = name;
  else chatContacts.push({addr, name});
  await _chatSaveContacts();
  if(chatMode==="dm" && chatCurrentAddr===addr){
    document.getElementById("chat-peer-name").textContent = name;
  }
  renderChatContacts();
  toast(t("toast_name_saved"));
}

async function chatToggleFav(addr){
  if(!addr) return;
  const c = chatContacts.find(x=>x.addr===addr);
  if(!c) return;
  c.fav = !c.fav;
  await _chatSaveContacts();
  renderChatContacts();
}

async function chatRemoveContact(addr, opts){
  addr = addr || chatCurrentAddr;
  if(!addr) return;
  const c = chatContacts.find(x=>x.addr===addr);
  const label = (c && c.name) ? c.name : addr.slice(0,8);
  if(!(opts && opts.skipConfirm)){
    if(!(await uiConfirm({
      title: t("title_chat_delete"),
      body: t("txt_chat_delete_confirm").replace("{name}", label),
      danger: true,
      okLabel: t("btn_remove")
    }))) return;
  }
  chatContacts = chatContacts.filter(x=>x.addr!==addr);
  await _chatSaveContacts();
  await fetch(API+"/api/chat/history/"+encodeURIComponent(addr)+"/delete", {method:"POST"});
  if(chatCurrentAddr===addr){
    chatCurrentAddr = null;
    document.getElementById("chat-peer-name").textContent = "—";
    document.getElementById("chat-peer-addr").textContent = "";
    const hops = document.getElementById("chat-peer-hops");
    if(hops) hops.style.display = "none";
    document.getElementById("chat-messages").innerHTML = '<div style="color:var(--mu);font-size:12px;text-align:center;margin-top:40px" data-i18n="txt_select_contact">Select a contact</div>';
    applyLang();
    chatShowContacts();
  }
  renderChatContacts();
}

function setChatMyAddr(addr){
  const val = document.getElementById("chat-my-addr-val");
  const wrap = document.getElementById("chat-my-addr");
  const a = (addr||"").trim();
  if(val) val.textContent = a || "—";
  if(wrap){
    wrap.dataset.addr = a;
    wrap.title = t("title_copy_my_address");
  }
}
function chatCopyMyAddr(){
  const wrap = document.getElementById("chat-my-addr");
  const addr = (wrap && wrap.dataset.addr) || (document.getElementById("chat-my-addr-val")||{}).textContent || "";
  if(!addr || addr === "—") return;
  _copyToClipboard(addr);
}

async function loadChatPanel(){
  chatShowContacts();
  try{
    const r = await fetch(API+"/api/chat/address");
    const d = await r.json();
    setChatMyAddr(d.address||"");
  }catch(e){}
  _loadChatDisplayName();
  loadChatEcho();
  await loadRoomSettings();
  await loadChatContacts();
}

let _chatEchoOn = false;
function _renderChatEcho(){
  const btn = document.getElementById("chat-echo-btn");
  const dot = document.getElementById("chat-echo-dot");
  const st  = document.getElementById("chat-echo-state");
  if(btn) btn.classList.toggle("teal", _chatEchoOn);
  if(dot) dot.style.background = _chatEchoOn ? "var(--gr)" : "var(--off)";
  if(st){ st.textContent = _chatEchoOn ? "ON" : "OFF"; st.style.color = _chatEchoOn ? "var(--gr)" : "var(--mu)"; }
}
async function loadChatEcho(){
  try{
    const r = await fetch(API+"/api/chat/echo");
    const d = await r.json();
    _chatEchoOn = !!d.enabled;
    _renderChatEcho();
  }catch(e){}
}
async function toggleChatEcho(){
  try{
    const next = !_chatEchoOn;
    const r = await fetch(API+"/api/chat/echo", {
      method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({enabled: next})
    });
    const d = await r.json();
    if(d.ok){
      _chatEchoOn = !!d.enabled;
      _renderChatEcho();
      if(typeof toast === "function") toast(t(_chatEchoOn ? "toast_echo_on" : "toast_echo_off"));
    }
  }catch(e){}
}

async function loadChatContacts(){
  try{
    const r = await fetch(API+"/api/chat/contacts");
    chatContacts = await r.json();
    renderChatContacts();
  }catch(e){}
}

async function chatAddContact(){
  const addr = (document.getElementById("chat-new-addr").value||"").trim();
  if(!addr) return;
  if(!Array.isArray(chatContacts)) chatContacts = [];
  if(!chatContacts.find(c=>c.addr===addr)){
    chatContacts.push({addr, name:addr.slice(0,8)});
    await fetch(API+"/api/chat/contacts", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(chatContacts)});
    renderChatContacts();
  }
  document.getElementById("chat-new-addr").value = "";
}

async function chatSend(){
  if(!chatCurrentAddr) return;
  const input = document.getElementById("chat-input");
  const text = (input.value||"").trim();
  if(!text) return;
  input.value = "";
  try{
    await fetch(API+"/api/chat/send", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({to:chatCurrentAddr, text})});
    const r = await fetch(API+"/api/chat/history/"+chatCurrentAddr);
    renderChatMsgs(await r.json(), true);
  }catch(e){}
}

let chatCurrentAddr = null;
let chatMode = "dm"; // "dm" | "room"
let chatLastRenderedMsgs = [];
let chatReply = null;
let chatContacts = [];
let chatPollTimer = null;
let chatLastTs = Math.floor(Date.now()/1000);
let chatLastSeq = null;
let roomLastSeq = null;
let roomCfg = {id:"common", name:"Common", members:[], my_addr:""};
let _roomMembersEdit = [];
let _roomUnread = 0;

async function loadChat(){
  const r = await fetch(API+"/api/chat/address");
  const d = await r.json();
  setChatMyAddr(d.address||"");
  const cr = await fetch(API+"/api/chat/contacts");
  chatContacts = await cr.json();
  renderChatContacts();
}

let _contactUnread = {};

function _escAttr(s){
  return String(s==null?"":s).replace(/&/g,"&amp;").replace(/"/g,"&quot;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
}

function _fmtChatRel(ts){
  if(!ts) return "";
  const diff = Math.max(0, Math.floor(Date.now()/1000 - Number(ts)));
  if(diff < 60) return t("txt_rel_s").replace("{n}", diff);
  if(diff < 3600) return t("txt_rel_m").replace("{n}", Math.floor(diff/60));
  if(diff < 86400) return t("txt_rel_h").replace("{n}", Math.floor(diff/3600));
  return t("txt_rel_d").replace("{n}", Math.floor(diff/86400));
}

function chatIdenticonSvg(addr, size){
  size = size || 28;
  const hex = String(addr||"").replace(/[^0-9a-f]/gi,"").toLowerCase().padEnd(32,"0");
  const hue = parseInt(hex.slice(0,6), 16) % 360;
  const color = `hsl(${hue},58%,58%)`;
  const bg = `hsl(${hue},28%,16%)`;
  let cells = "";
  for(let y=0;y<5;y++){
    for(let x=0;x<3;x++){
      const nibble = parseInt(hex[(y*3+x+6) % hex.length], 16);
      if((nibble & 1) === 0) continue;
      cells += `<rect x="${x}" y="${y}" width="1" height="1" fill="${color}"/>`;
      const mx = 4-x;
      if(mx !== x) cells += `<rect x="${mx}" y="${y}" width="1" height="1" fill="${color}"/>`;
    }
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 5 5" aria-hidden="true" style="background:${bg}">${cells}</svg>`;
}

function renderChatContacts(){
  const el = document.getElementById("chat-contacts-list");
  if(!el) return;
  if(!el._chatCtBound){
    el._chatCtBound = true;
    el.addEventListener("click", e => {
      const room = e.target.closest && e.target.closest("[data-chat-room]");
      if(room){ openRoom(); return; }
      const btn = e.target.closest && e.target.closest(".chat-ct-btn");
      const row = e.target.closest && e.target.closest(".chat-ct");
      if(btn && row){
        e.preventDefault();
        e.stopPropagation();
        const addr = row.getAttribute("data-addr") || "";
        const act = btn.getAttribute("data-act");
        if(act === "fav") chatToggleFav(addr);
        else if(act === "ren") chatRenameContact(addr);
        else if(act === "del") chatRemoveContact(addr);
        return;
      }
      if(row){
        openChat(row.getAttribute("data-addr") || "", row.getAttribute("data-name") || "");
      }
    });
  }
  const roomName = roomCfg.name || t("txt_room_default");
  const roomBadge = _roomUnread > 0 ? `<span style="background:#eaf9ff;color:#060a1a;border-radius:12px;padding:1px 5px;font-size:9px;margin-left:4px">${_roomUnread}</span>` : '';
  const roomActive = chatMode === "room";
  let html = `<div data-chat-room="1" style="padding:9px 12px;cursor:pointer;border-bottom:1px solid var(--bd);border-left:2px solid ${roomActive?'var(--teal)':'transparent'};background:${roomActive?'var(--s3)':'transparent'}">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:6px">
        <div style="font-size:12px;font-weight:700;color:var(--tx);min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(roomName)}</div>
        <div style="display:flex;align-items:center;gap:4px;flex-shrink:0">
          ${roomBadge}
          <button type="button" onclick="event.stopPropagation();openRoomModal()" title="${esc(t("sec_chat_room"))}" style="background:none;border:1px solid var(--bd);border-radius:6px;color:var(--mu);font-size:11px;padding:1px 6px;cursor:pointer;line-height:1.3">⚙</button>
        </div>
      </div>
      <div style="font-size:9px;color:var(--mu);margin-top:2px">${t("txt_room_badge")} · ${t("txt_room_peers").replace("{n}", (roomCfg.members||[]).length)}</div>
    </div>`;
  if(!chatContacts.length){
    html += '<div style="padding:12px;font-size:11px;color:var(--mu);text-align:center">no contacts</div>';
    el.innerHTML = html;
    return;
  }
  const sorted = chatContacts.toSorted((a,b) =>
    (!!b.fav) - (!!a.fav) ||
    (Number(b.last_ts||b.last_seen||0) - Number(a.last_ts||a.last_seen||0)) ||
    String(a.name||a.addr).localeCompare(String(b.name||b.addr))
  );
  html += sorted.map(c => {
    const unread = _contactUnread[c.addr] || 0;
    const badge = unread > 0 ? `<span style="background:#eaf9ff;color:#060a1a;border-radius:12px;padding:1px 5px;font-size:9px;margin-left:4px">${unread}</span>` : '';
    const active = chatMode === "dm" && chatCurrentAddr===c.addr;
    const favOn = !!c.fav;
    const name = c.name || c.addr.slice(0,8);
    const activityTs = Number(c.last_ts || c.last_seen || 0) || 0;
    const rel = activityTs ? _fmtChatRel(activityTs) : "";
    const relTitle = c.last_kind === "announce" ? t("txt_chat_last_announce") : t("txt_chat_last_msg");
    const online = !!c.online;
    return `<div class="chat-ct${active?' is-active':''}" data-addr="${_escAttr(c.addr)}" data-name="${_escAttr(name)}" style="padding:9px 8px 9px 10px;cursor:pointer;border-bottom:1px solid var(--bd);border-left:2px solid ${active?'var(--teal)':'transparent'};background:${active?'var(--s3)':'transparent'}">
      <div style="display:flex;align-items:center;gap:8px">
        <div class="chat-ct-avatar" title="${_escAttr(c.addr)}">${chatIdenticonSvg(c.addr, 28)}<span class="chat-ct-dot${online?' on':''}" title="${online?'online':'offline'}"></span></div>
        <div style="flex:1;min-width:0">
          <div style="display:flex;align-items:center;gap:4px">
            ${favOn?'<span style="color:var(--am);font-size:10px;line-height:1" aria-hidden="true">★</span>':''}
            <div style="font-size:12px;font-weight:700;color:var(--tx);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(name)}</div>
            ${badge}
          </div>
          <div class="chat-ct-meta" title="${rel ? _escAttr(relTitle) : _escAttr(c.addr)}">${rel || (esc(c.addr.slice(0,16))+'…')}</div>
        </div>
        <div class="chat-ct-actions">
          <button type="button" class="chat-ct-btn fav${favOn?' on':''}" data-act="fav" title="${_escAttr(favOn?t('title_chat_unfav'):t('title_chat_fav'))}" aria-label="${_escAttr(favOn?t('title_chat_unfav'):t('title_chat_fav'))}">${favOn?'★':'☆'}</button>
          <button type="button" class="chat-ct-btn ren" data-act="ren" title="${_escAttr(t('title_chat_rename'))}" aria-label="${_escAttr(t('title_chat_rename'))}">✏</button>
          <button type="button" class="chat-ct-btn del" data-act="del" title="${_escAttr(t('title_chat_delete'))}" aria-label="${_escAttr(t('title_chat_delete'))}">🗑</button>
        </div>
      </div>
    </div>`;
  }).join("");
  el.innerHTML = html;
}

async function openRoom(){
  chatMode = "room";
  chatCurrentAddr = null;
  _roomUnread = 0;
  chatClearReply();
  chatShowMessages();
  document.getElementById("chat-peer-name").textContent = roomCfg.name || t("txt_room_default");
  document.getElementById("chat-peer-addr").textContent = t("txt_room_peers").replace("{n}", (roomCfg.members||[]).length);
  document.getElementById("chat-peer-hops").style.display = "none";
  const rg = document.getElementById("chat-room-gear");
  if(rg) rg.style.display = "";
  const fileBtn = document.getElementById("chat-file-btn");
  if(fileBtn) fileBtn.style.display = "";
  chatHideEmoji();
  chatCancelFile();
  renderChatContacts();
  const r = await fetch(API+"/api/chat/room/history");
  renderChatMsgs(await r.json(), true);
}

async function openChat(addr, name){
  chatMode = "dm";
  chatCurrentAddr = addr;
  clearUnread(addr);
  chatShowMessages();
  const rg = document.getElementById("chat-room-gear");
  if(rg) rg.style.display = "none";
  const fileBtn = document.getElementById("chat-file-btn");
  if(fileBtn) fileBtn.style.display = "";
  chatHideEmoji();
  chatCancelFile();
  document.getElementById("chat-peer-name").textContent = name || addr.slice(0,16)+"…";
  document.getElementById("chat-peer-addr").textContent = addr;
  renderChatContacts();
  chatClearReply();
  loadChatHops(addr);
  const r = await fetch(API+"/api/chat/history/"+addr);
  const msgs = await r.json();
  renderChatMsgs(msgs, true);
  if(msgs.length) chatLastTs = Math.max(chatLastTs, ...msgs.map(m=>m.ts));
}

async function loadChatHops(addr, tries){
  const el = document.getElementById("chat-peer-hops");
  if(!el) return;
  tries = tries || 0;
  el.style.display = "block";
  el.textContent = t("txt_path_searching");
  try{
    const r = await fetch(API+"/api/chat/hops/"+addr);
    const d = await r.json();
    if(addr !== chatCurrentAddr) return; // user already switched contacts
    if(d.known && d.hops !== null && d.hops !== undefined){
      el.textContent = d.hops + " " + (d.hops === 1 ? t("txt_hop") : t("txt_hops")) + " " + t("txt_hops_away");
      el.style.display = "block";
    } else {
      el.textContent = t("txt_path_searching");
      el.style.display = "block";
      // Path requests take a while on LoRa — refresh a few times (~1 min).
      if(tries < 15) setTimeout(()=>{ if(chatCurrentAddr===addr) loadChatHops(addr, tries+1); }, 4000);
    }
  }catch(e){
    el.textContent = t("txt_path_searching");
  }
}


function renderChatMsgs(msgs, forceScroll){
  if(!Array.isArray(msgs)) return;
  const box = document.getElementById("chat-messages");
  if(!box) return;
  const wasNearBottom = forceScroll || (box.scrollHeight - box.scrollTop - box.clientHeight) < 80;
  const inRoom = chatMode === "room";
  let html = "";
  try{
  html = msgs.filter(m => m && (m.text || m.file_id)).map((m, i) => {
    const isOut = m.direction==="out";
    const time = new Date(m.ts*1000).toLocaleString(_uiLocale(),{day:"2-digit",month:"2-digit",year:"numeric",hour:"2-digit",minute:"2-digit",hour12:false});
    let body = "";
    if(m.file_id){
      const isImg = m.file_mime && m.file_mime.startsWith("image/");
      if(isImg){
        const fname = String(m.file_name || "").replace(/\\/g,"\\\\").replace(/'/g,"\\'");
        body = `<img src="/api/chat/files/${m.file_id}/preview" style="max-width:220px;max-height:180px;border-radius:14px;display:block;cursor:pointer;margin-bottom:6px" onclick="event.stopPropagation();chatOpenImage('${m.file_id}','${fname}')">`;
      } else {
        body = `<a href="/api/chat/files/${m.file_id}" style="color:var(--teal);font-size:12px;text-decoration:none;display:block;margin-bottom:4px">📎 ${esc(m.file_name||'file')} ${m.file_size?'('+Math.round(m.file_size/1024)+' KB)':''}</a>`;
      }
      if(m.text && m.text !== m.file_name) body += `<div style="font-size:12px;color:var(--tx)">${esc(m.text)}</div>`;
    } else {
      body = `<div style="font-size:12px;color:var(--tx)">${esc(m.text)}</div>`;
    }
    const quote = String(m.reply_quote || "").trim();
    const quoteHtml = quote ? `<div class="chat-quote">${esc(quote)}</div>` : "";
    const fromLabel = (!isOut && inRoom && m.from) ? `<div style="font-size:9px;color:var(--teal);margin-bottom:2px">${esc((chatContacts.find(c=>c.addr===m.from)||{}).name || String(m.from).slice(0,8))}</div>` : "";
    const rfBits = [];
    if(m.rssi != null && m.rssi !== "") rfBits.push("RSSI "+m.rssi+" dBm");
    if(m.snr != null && m.snr !== "") rfBits.push("SNR "+m.snr+" dB");
    if(!isOut && m.hops != null && m.hops !== "") rfBits.push(m.hops+" "+(m.hops===1?t("txt_hop"):t("txt_hops")));
    const rfLine = rfBits.length ? `<div style="font-size:9px;color:var(--mu);margin-top:2px;opacity:.85;text-align:${isOut?'right':'left'}">${rfBits.join(" · ")}</div>` : "";
    const menu = `<div class="chat-menu">
          <button type="button" class="reply" onclick="event.stopPropagation();chatStartReply(${i})">${t("btn_reply")}</button>
          ${isOut && m.status!=="delivered" ? `<button type="button" class="reply" onclick="event.stopPropagation();chatRetryMsg(${i})">${t("btn_retry")}</button>` : ""}
          ${isOut ? "" : `<button type="button" class="del" onclick="event.stopPropagation();chatBlockSender(${i})">${t("btn_block")}</button>`}
          <button type="button" class="del" onclick="event.stopPropagation();chatDeleteMsg(${i})">${t("btn_delete_msg")}</button>
        </div>`;
    return `<div class="chat-row ${isOut?'out':'in'}">
      <div class="chat-bubble${isOut?'':' in'}" onclick="chatBubbleClick(${i}, event)">
        ${fromLabel}${quoteHtml}${body}
        <div style="font-size:10px;color:var(--mu);margin-top:3px;text-align:${isOut?'right':'left'}">${time}<span id="${m.msg_id?'msg-status-'+m.msg_id:''}">${isOut?chatStatusIcon(m.status, m.attempts):''}</span></div>
        ${rfLine}
        ${menu}
      </div>
    </div>`;
}).join("");
  }catch(e){
    return;
  }
  chatLastRenderedMsgs = msgs;
  box.innerHTML = html;
  if(wasNearBottom) box.scrollTop = box.scrollHeight;
}

function chatOpenImage(fid, name){
  if(!fid) return;
  const box = document.getElementById("chat-img-lightbox");
  const img = document.getElementById("chat-img-lightbox-img");
  const lab = document.getElementById("chat-img-lightbox-name");
  const dl = document.getElementById("chat-img-lightbox-dl");
  if(!box || !img) return;
  const src = API + "/api/chat/files/" + encodeURIComponent(fid) + "/preview";
  img.src = src;
  img.alt = name || "";
  if(lab) lab.textContent = name || "";
  if(dl){
    dl.href = API + "/api/chat/files/" + encodeURIComponent(fid);
    dl.setAttribute("download", name || "image");
  }
  box.style.display = "flex";
  try{ box.focus(); }catch(e){}
}
function chatCloseImage(){
  const box = document.getElementById("chat-img-lightbox");
  const img = document.getElementById("chat-img-lightbox-img");
  if(box) box.style.display = "none";
  if(img) img.removeAttribute("src");
}
document.addEventListener("keydown", (ev) => {
  if(ev.key !== "Escape") return;
  const box = document.getElementById("chat-img-lightbox");
  if(box && box.style.display === "flex") chatCloseImage();
});

function chatBubbleClick(i, ev){
  if(ev.target.closest("a, img, button")) return;
  const bubble = ev.currentTarget;
  const open = bubble.classList.contains("open");
  document.querySelectorAll(".chat-bubble.open").forEach(el => el.classList.remove("open"));
  if(!open) bubble.classList.add("open");
}

async function chatRetryMsg(i){
  const m = (chatLastRenderedMsgs || []).filter(x => x.text || x.file_id)[i];
  if(!m || m.direction!=="out") return;
  async function _attachPayload(payload){
    if(!m.file_id) return false;
    payload.file_id = m.file_id;
    payload.file_name = m.file_name;
    payload.file_size = m.file_size;
    payload.file_mime = m.file_mime;
    return false;
  }
  async function _sendOnce(url, payload){
    const r = await fetch(url, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)});
    const d = await r.json().catch(()=>({}));
    return {r, d};
  }
  if(chatMode === "room"){
    const payload = {text: m.text || ""};
    if(m.reply_quote) payload.reply_quote = m.reply_quote;
    await _attachPayload(payload);
    let {r, d} = await _sendOnce(API+"/api/chat/room/send", payload);
    if((!r.ok || !d.ok) && d.error === "file too large" && m.file_id){
      try{
        const neu = await _chatRecompressStored(m.file_id, m.file_name, "medium");
        payload.file_id = neu.id; payload.file_name = neu.name; payload.file_size = neu.size; payload.file_mime = neu.mime;
        ({r, d} = await _sendOnce(API+"/api/chat/room/send", payload));
        if(r.ok && d.ok) toast(t("toast_file_retry_compress"));
      }catch(e){ toast(t("toast_file_too_large").replace("{mb}", "0.4"), false); return; }
    }
    if(!r.ok || !d.ok){ toast(d.error||"Error", false); return; }
    await fetch(API+"/api/chat/room/history/drop", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({msg_id:m.msg_id||"", ts:m.ts, direction:m.direction||"", text:m.text||""})
    });
    const hist = await fetch(API+"/api/chat/room/history");
    renderChatMsgs(await hist.json(), true);
    return;
  }
  if(!chatCurrentAddr) return;
  const payload = {to: chatCurrentAddr, text: m.text || ""};
  if(m.reply_quote) payload.reply_quote = m.reply_quote;
  if(m.reply_to) payload.reply_to = m.reply_to;
  await _attachPayload(payload);
  let {r, d} = await _sendOnce(API+"/api/chat/send", payload);
  if((!r.ok || !d.ok) && d.error === "file too large" && m.file_id){
    try{
      const neu = await _chatRecompressStored(m.file_id, m.file_name, "medium");
      payload.file_id = neu.id; payload.file_name = neu.name; payload.file_size = neu.size; payload.file_mime = neu.mime;
      ({r, d} = await _sendOnce(API+"/api/chat/send", payload));
      if(r.ok && d.ok) toast(t("toast_file_retry_compress"));
    }catch(e){ toast(t("toast_file_too_large").replace("{mb}", "0.4"), false); return; }
  }
  if(!r.ok || !d.ok){ toast(d.error||"Error", false); return; }
  await fetch(API+"/api/chat/history/"+encodeURIComponent(chatCurrentAddr)+"/drop", {
    method:"POST",
    headers:{"Content-Type":"application/json"},
    body:JSON.stringify({msg_id:m.msg_id||"", ts:m.ts, direction:m.direction||"", text:m.text||"", file_id:m.file_id||""})
  });
  const hist = await fetch(API+"/api/chat/history/"+chatCurrentAddr);
  renderChatMsgs(await hist.json(), true);
}

async function chatBlockSender(i){
  let addr = chatCurrentAddr;
  if(chatMode === "room"){
    const m = (chatLastRenderedMsgs || []).filter(x => x.text || x.file_id)[i];
    addr = m && m.from ? m.from : "";
  }
  if(!addr) return;
  if(!(await uiConfirm({title:t("txt_confirm_title"), body:t("txt_block_confirm"), danger:true, okLabel:t("btn_block")}))) return;
  const r = await fetch(API+"/api/chat_access/block", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({addr})});
  const d = await r.json().catch(()=>({}));
  if(!r.ok || !d.ok){ toast(d.error||"Error", false); return; }
  if(chatMode === "room"){
    toast(t("btn_block"), true);
    return;
  }
  await chatRemoveContact(addr, {skipConfirm:true});
}

async function chatDeleteMsg(i){
  const m = (chatLastRenderedMsgs || []).filter(x => x.text || x.file_id)[i];
  if(!m) return;
  if(chatMode === "room"){
    const r = await fetch(API+"/api/chat/room/history/drop", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({msg_id:m.msg_id||"", ts:m.ts, direction:m.direction||"", text:m.text||""})
    });
    const d = await r.json().catch(()=>({}));
    if(!r.ok){ toast(d.error||"Error", false); return; }
    const hist = await fetch(API+"/api/chat/room/history");
    renderChatMsgs(await hist.json(), false);
    return;
  }
  if(!chatCurrentAddr) return;
  const r = await fetch(API+"/api/chat/history/"+encodeURIComponent(chatCurrentAddr)+"/drop", {
    method:"POST",
    headers:{"Content-Type":"application/json"},
    body:JSON.stringify({msg_id:m.msg_id||"", ts:m.ts, direction:m.direction||"", text:m.text||"", file_id:m.file_id||""})
  });
  const d = await r.json().catch(()=>({}));
  if(!r.ok){ toast(d.error||"Error", false); return; }
  const hist = await fetch(API+"/api/chat/history/"+chatCurrentAddr);
  renderChatMsgs(await hist.json(), false);
}

function chatStartReply(i){
  document.querySelectorAll(".chat-bubble.open").forEach(el => el.classList.remove("open"));
  const m = (chatLastRenderedMsgs || []).filter(x => x.text || x.file_id)[i];
  if(!m) return;
  let quote = (m.text || m.file_name || "").replace(/\s+/g, " ").trim();
  if(quote.length > 180) quote = quote.slice(0, 177) + "...";
  if(!quote) return;
  chatReply = {quote, reply_to: m.lxmf_hash || ""};
  const bar = document.getElementById("chat-reply-bar");
  const txt = document.getElementById("chat-reply-text");
  if(txt) txt.textContent = quote;
  if(bar) bar.style.display = "flex";
  const inp = document.getElementById("chat-input");
  if(inp) inp.focus();
}

function chatClearReply(){
  chatReply = null;
  const bar = document.getElementById("chat-reply-bar");
  if(bar) bar.style.display = "none";
}

const CHAT_EMOJIS = [
  "😀","😃","😄","😁","😆","😅","😂","🤣","😊","😇",
  "🙂","😉","😍","😘","😗","😋","😜","🤪","🤨","😎",
  "🤩","🥳","😏","😒","🙄","😬","😔","😢","😭","😤",
  "😠","🤯","😳","🥵","🥶","😱","😨","🤗","🤔","🫡",
  "👍","👎","👏","🙌","🤝","✌️","🤞","👋","🙏","💪",
  "❤️","🧡","💛","💚","💙","💜","🖤","💔","✨","🔥",
  "✅","❌","⭐","🎉","🎂","🍺","☕","🚀","⚡","🌙",
];

function chatEnsureEmojiGrid(){
  const grid = document.getElementById("chat-emoji-grid");
  if(!grid || grid.dataset.ready === "1") return;
  grid.innerHTML = CHAT_EMOJIS.map(e =>
    `<button type="button" class="chat-emoji-item" onclick="chatInsertEmoji('${e}')">${e}</button>`
  ).join("");
  grid.dataset.ready = "1";
}

function chatToggleEmoji(){
  const panel = document.getElementById("chat-emoji-panel");
  if(!panel) return;
  const open = panel.style.display !== "none";
  if(open){ panel.style.display = "none"; return; }
  chatEnsureEmojiGrid();
  panel.style.display = "block";
}

function chatHideEmoji(){
  const panel = document.getElementById("chat-emoji-panel");
  if(panel) panel.style.display = "none";
  chatHideImgMenu();
}

function chatInsertEmoji(emoji){
  const inp = document.getElementById("chat-input");
  if(!inp) return;
  const start = inp.selectionStart ?? inp.value.length;
  const end = inp.selectionEnd ?? inp.value.length;
  inp.value = inp.value.slice(0, start) + emoji + inp.value.slice(end);
  const pos = start + emoji.length;
  inp.focus();
  try{ inp.setSelectionRange(pos, pos); }catch(e){}
}

function chatStatusIcon(status, attempts){
  if(status === "delivered") return ' <span style="color:var(--teal)">✓✓</span>';
  if(status === "failed") return ' <span style="color:var(--rd,#eaf9ff)">✕</span>';
  if(status === "sending"){
    const n = attempts && attempts > 0 ? attempts : 1;
    const label = t("txt_attempt_n").replace("{n}", n);
    return ` <span style="color:var(--mu)">⟳ ${label}</span>`;
  }
  // "sent", or missing status on older messages saved before this feature — plain single check
  return ' ✓';
}

let _accessWhitelist = [];
let _accessBlacklist = [];

function renderAccessWhitelist(){
  const box = document.getElementById("access-whitelist");
  if(!box) return;
  if(_accessWhitelist.length === 0){
    box.innerHTML = '<div style="font-size:11px;color:var(--mu)">List is empty — if whitelist is enabled, no one will be able to write.</div>';
    return;
  }
  box.innerHTML = _accessWhitelist.map((addr,i) =>
    `<div style="display:flex;align-items:center;gap:8px;background:var(--bg);border:1px solid var(--bd);border-radius:5px;padding:5px 8px">
      <span style="font-family:var(--fn);font-size:11px;color:var(--tx);flex:1;word-break:break-all">${esc(addr)}</span>
      <button class="sys-btn rd" style="padding:2px 8px;font-size:10px" onclick="accessRemoveAddr(${i})">✕</button>
    </div>`
  ).join("");
}

function accessAddAddr(){
  const inp = document.getElementById("access-new-addr");
  const val = inp.value.trim();
  if(!val) return;
  if(!_accessWhitelist.includes(val)) _accessWhitelist.push(val);
  inp.value = "";
  renderAccessWhitelist();
}

function accessRemoveAddr(i){
  _accessWhitelist.splice(i,1);
  renderAccessWhitelist();
}

async function loadAccessSettings(){
  try{
    const d = await fetch(API+"/api/access/settings").then(r=>r.json());
    document.getElementById("access-enabled-toggle").checked = !!d.enabled;
    _accessWhitelist = d.whitelist || [];
    _accessBlacklist = d.blacklist || [];
    renderAccessWhitelist();
    renderAccessBlacklist();
    if(d.rate_limit) document.getElementById("access-rate-limit").value = d.rate_limit;
    if(d.cooldown)   document.getElementById("access-cooldown").value   = d.cooldown;
  }catch(e){}
}

function renderAccessBlacklist(){
  const box = document.getElementById("access-blacklist");
  if(!box) return;
  if(_accessBlacklist.length === 0){
    box.innerHTML = '<div style="font-size:11px;color:var(--mu)">'+esc(t("txt_blacklist_empty"))+'</div>';
    return;
  }
  box.innerHTML = _accessBlacklist.map((addr,i) =>
    `<div style="display:flex;align-items:center;gap:8px;background:var(--bg);border:1px solid var(--bd);border-radius:5px;padding:5px 8px">
      <span style="font-family:var(--fn);font-size:11px;color:var(--tx);flex:1;word-break:break-all">${esc(addr)}</span>
      <button class="sys-btn rd" style="padding:2px 8px;font-size:10px" onclick="accessBlacklistRemoveAddr(${i})">✕</button>
    </div>`
  ).join("");
}

function accessBlacklistAddAddr(){
  const inp = document.getElementById("access-blacklist-new-addr");
  const val = _normLxmfAddr(inp.value);
  if(val.length !== 32){ toast(t("txt_blacklist_bad"), false); return; }
  if(!_accessBlacklist.includes(val)) _accessBlacklist.push(val);
  inp.value = "";
  renderAccessBlacklist();
}

function accessBlacklistRemoveAddr(i){
  _accessBlacklist.splice(i,1);
  renderAccessBlacklist();
}

async function saveAccessSettings(){
  const st = document.getElementById("access-status");
  try{
    const enabled    = document.getElementById("access-enabled-toggle").checked;
    const rate_limit = document.getElementById("access-rate-limit").value;
    const cooldown   = document.getElementById("access-cooldown").value;
    const r = await fetch(API+"/api/access/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({enabled,whitelist:_accessWhitelist,blacklist:_accessBlacklist,rate_limit,cooldown})});
    const d = await r.json();
    st.textContent = d.ok ? "✓ Saved · Bridge restarting" : "✕ Error";
    st.style.color = d.ok ? "var(--teal)" : "var(--rd)";
    st.style.display = "inline";
    setTimeout(()=>st.style.display="none", 4000);
  }catch(e){ st.textContent="✕ Error"; st.style.display="inline"; }
}

let _chatAccessWhitelist = [];
let _chatAccessBlacklist = [];

function _normLxmfAddr(v){
  return String(v||"").toLowerCase().replace(/[^0-9a-f]/g, "");
}

function renderChatAccessWhitelist(){
  const box = document.getElementById("chat-access-whitelist");
  if(!box) return;
  if(_chatAccessWhitelist.length === 0){
    box.innerHTML = '<div style="font-size:11px;color:var(--mu)">List is empty — if whitelist is enabled, no one will be able to chat.</div>';
    return;
  }
  box.innerHTML = _chatAccessWhitelist.map((addr,i) =>
    `<div style="display:flex;align-items:center;gap:8px;background:var(--bg);border:1px solid var(--bd);border-radius:5px;padding:5px 8px">
      <span style="font-family:var(--fn);font-size:11px;color:var(--tx);flex:1;word-break:break-all">${esc(addr)}</span>
      <button class="sys-btn rd" style="padding:2px 8px;font-size:10px" onclick="chatAccessRemoveAddr(${i})">✕</button>
    </div>`
  ).join("");
}

function chatAccessAddAddr(){
  const inp = document.getElementById("chat-access-new-addr");
  const val = inp.value.trim();
  if(!val) return;
  if(!_chatAccessWhitelist.includes(val)) _chatAccessWhitelist.push(val);
  inp.value = "";
  renderChatAccessWhitelist();
}

function chatAccessRemoveAddr(i){
  _chatAccessWhitelist.splice(i,1);
  renderChatAccessWhitelist();
}

function renderChatAccessBlacklist(){
  const box = document.getElementById("chat-access-blacklist");
  if(!box) return;
  if(_chatAccessBlacklist.length === 0){
    box.innerHTML = '<div style="font-size:11px;color:var(--mu)">'+esc(t("txt_blacklist_empty"))+'</div>';
    return;
  }
  box.innerHTML = _chatAccessBlacklist.map((addr,i) =>
    `<div style="display:flex;align-items:center;gap:8px;background:var(--bg);border:1px solid var(--bd);border-radius:5px;padding:5px 8px">
      <span style="font-family:var(--fn);font-size:11px;color:var(--tx);flex:1;word-break:break-all">${esc(addr)}</span>
      <button class="sys-btn rd" style="padding:2px 8px;font-size:10px" onclick="chatBlacklistRemoveAddr(${i})">✕</button>
    </div>`
  ).join("");
}

function chatBlacklistAddAddr(){
  const inp = document.getElementById("chat-blacklist-new-addr");
  const val = _normLxmfAddr(inp.value);
  if(val.length !== 32){ toast(t("txt_blacklist_bad"), false); return; }
  if(!_chatAccessBlacklist.includes(val)) _chatAccessBlacklist.push(val);
  inp.value = "";
  renderChatAccessBlacklist();
}

function chatBlacklistRemoveAddr(i){
  _chatAccessBlacklist.splice(i,1);
  renderChatAccessBlacklist();
}

async function loadChatAccessSettings(){
  try{
    const d = await fetch(API+"/api/chat_access/settings").then(r=>r.json());
    document.getElementById("chat-access-enabled-toggle").checked = !!d.enabled;
    const spam = document.getElementById("chat-spam-filter-toggle");
    if(spam) spam.checked = d.spam_filter !== false;
    _chatAccessWhitelist = d.whitelist || [];
    _chatAccessBlacklist = d.blacklist || [];
    renderChatAccessWhitelist();
    renderChatAccessBlacklist();
  }catch(e){}
}

async function saveChatAccessSettings(){
  const st = document.getElementById("chat-access-status");
  try{
    const enabled = document.getElementById("chat-access-enabled-toggle").checked;
    const spamEl = document.getElementById("chat-spam-filter-toggle");
    const spam_filter = spamEl ? spamEl.checked : true;
    const r = await fetch(API+"/api/chat_access/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({enabled,whitelist:_chatAccessWhitelist,blacklist:_chatAccessBlacklist,spam_filter})});
    const d = await r.json();
    st.textContent = d.ok ? "✓ Saved" : "✕ Error";
    st.style.color = d.ok ? "var(--teal)" : "var(--rd)";
    st.style.display = "inline";
    setTimeout(()=>st.style.display="none", 4000);
  }catch(e){ st.textContent="✕ Error"; st.style.display="inline"; }
}

async function loadTgSettings(){
  try{
    const d = await fetch(API+"/api/telegram/settings").then(r=>r.json());
    if(d.bot_token) document.getElementById("tg-token").value = d.bot_token;
    if(d.chat_id)   document.getElementById("tg-chatid").value = d.chat_id;
    if(document.getElementById("tg-notify-bridge")) document.getElementById("tg-notify-bridge").checked = d.notify_bridge !== false;
    if(document.getElementById("tg-notify-chat"))   document.getElementById("tg-notify-chat").checked   = d.notify_chat   !== false;
    if(document.getElementById("tg-notify-room"))   document.getElementById("tg-notify-room").checked   = d.notify_room   !== false;
    if(document.getElementById("tg-notify-voice"))  document.getElementById("tg-notify-voice").checked  = d.notify_voice  !== false;
    const st = document.getElementById("tg-status");
    if(d.enabled){ st.textContent="✓ "+t("txt_enabled"); st.style.display="inline"; }
  }catch(e){}
}

function _supportStatus(msg, ok){
  const el = document.getElementById("support-status");
  if(!el) return;
  el.style.display = "block";
  el.style.color = ok === false ? "var(--rd,#f87171)" : "var(--teal)";
  el.textContent = msg;
}
async function supportCollect(){
  const note = (document.getElementById("support-note")||{}).value || "";
  const contact = (document.getElementById("support-contact")||{}).value || "";
  _supportStatus(t("txt_support_working") || "Collecting logs…", true);
  try{
    const r = await fetch(API+"/api/support/report", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body: JSON.stringify({note, contact})
    });
    const d = await r.json();
    if(!d.ok && d.error){ _supportStatus(d.error, false); return; }
    let msg = (t("txt_support_done")||"Report ready: {id} ({size} bytes)")
      .replace("{id}", d.report_id||"?")
      .replace("{size}", String(d.size||0));
    if(d.failed_services && d.failed_services.length){
      msg += "\n" + (t("txt_support_failed_svcs")||"Inactive/failed: {list}")
        .replace("{list}", d.failed_services.join(", "));
    }
    _supportStatus(msg, true);
    if(d.download_url) window.location.href = d.download_url;
  }catch(e){
    _supportStatus(String(e), false);
  }
}
async function saveTgSettings(){
  const token  = document.getElementById("tg-token").value.trim();
  const chatid = document.getElementById("tg-chatid").value.trim();
  const st = document.getElementById("tg-status");
  try{
    const notify_bridge = document.getElementById("tg-notify-bridge")?.checked ?? true;
    const notify_chat   = document.getElementById("tg-notify-chat")?.checked ?? true;
    const notify_room   = document.getElementById("tg-notify-room")?.checked ?? true;
    const notify_voice  = document.getElementById("tg-notify-voice")?.checked ?? true;
    const r = await fetch(API+"/api/telegram/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({bot_token:token,chat_id:chatid,notify_bridge,notify_chat,notify_room,notify_voice})});
    const d = await r.json();
    if(d.ok){ st.textContent="✓ Saved"; st.style.color="var(--teal)"; }
    else { st.textContent="✕ Error"; st.style.color="var(--rd)"; }
    st.style.display="inline";
    setTimeout(()=>st.style.display="none", 3000);
  }catch(e){ st.textContent="✕ Error"; st.style.display="inline"; }
}

async function testTgNotify(){
  const st = document.getElementById("tg-status");
  try{
    const token  = document.getElementById("tg-token").value.trim();
    const chatid = document.getElementById("tg-chatid").value.trim();
    const url = `https://api.telegram.org/bot${token}/sendMessage`;
    const r = await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({chat_id:chatid,text:"🔔 NOEMA RNSGate — test notification"})});
    const d = await r.json();
    if(d.ok){ st.textContent="✓ Sent"; st.style.color="var(--teal)"; }
    else { st.textContent="✕ "+d.description; st.style.color="var(--rd)"; }
    st.style.display="inline";
    setTimeout(()=>st.style.display="none", 4000);
  }catch(e){ st.textContent="✕ Error"; st.style.display="inline"; }
}

function sysSoundVolLabel(){
  const rng = document.getElementById("sys-sound-vol");
  const pct = document.getElementById("sys-sound-pct");
  if(rng && pct) pct.textContent = Math.round(rng.value*100)+"%";
}

async function sysSoundLoad(){
  try{
    const d = await (await fetch(API+"/api/system/sound")).json();
    const sel = document.getElementById("sys-sound-type");
    const rng = document.getElementById("sys-sound-vol");
    if(sel && d.type) sel.value = d.type;
    if(rng && d.volume != null){ rng.value = d.volume; sysSoundVolLabel(); }
  }catch(e){}
}

async function sysSoundSave(play){
  const type = document.getElementById("sys-sound-type").value;
  const volume = parseFloat(document.getElementById("sys-sound-vol").value);
  await fetch(API+"/api/system/sound",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({type, volume})});
  if(play) sysSoundTest();
}

async function sysSoundTest(){
  const type = document.getElementById("sys-sound-type").value;
  const volume = parseFloat(document.getElementById("sys-sound-vol").value);
  chatPlaySound();
  await fetch(API+"/api/system/sound/test",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({type, volume})});
}

function chatPlaySound(){
  const type = (document.getElementById("sys-sound-type")||{value:"default"}).value;
  if(type==="off") return;
  const vol = parseFloat((document.getElementById("sys-sound-vol")||{value:"0.45"}).value)||0.45;
  try{
    const ctx = new (window.AudioContext||window.webkitAudioContext)();
    if(ctx.state === "suspended") ctx.resume().catch(()=>{});
    const g = ctx.createGain();
    g.connect(ctx.destination);
    const play = (freq, start, dur, fEnd) => {
      const o = ctx.createOscillator();
      o.connect(g);
      o.type = "sine";
      o.frequency.setValueAtTime(freq, ctx.currentTime+start);
      if(fEnd) o.frequency.exponentialRampToValueAtTime(fEnd, ctx.currentTime+start+dur);
      g.gain.setValueAtTime(vol, ctx.currentTime+start);
      g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime+start+dur);
      o.start(ctx.currentTime+start);
      o.stop(ctx.currentTime+start+dur);
    };
    if(type==="default"){ play(880,0,0.22,440); }
    else if(type==="double"){ play(880,0,0.1,880); play(880,0.15,0.1,880); }
    else if(type==="high"){ play(1400,0,0.18,1200); }
    else if(type==="low"){ play(440,0,0.25,220); }
    else if(type==="bell"){
      const o=ctx.createOscillator(); o.connect(g);
      o.type="sine"; o.frequency.setValueAtTime(1046,ctx.currentTime);
      g.gain.setValueAtTime(vol,ctx.currentTime);
      g.gain.exponentialRampToValueAtTime(0.001,ctx.currentTime+0.6);
      o.start(ctx.currentTime); o.stop(ctx.currentTime+0.6);
    }
  }catch(e){}
}

function chatPushNotify(name, text){
  if(!("Notification" in window)) return;
  if(Notification.permission === "granted"){
    const n = new Notification("💬 NOEMA Chat", {
      body: name + ": " + (text||"").slice(0,80),
      icon: "/logo.png",
      tag: "noema-chat",
      renotify: true
    });
    setTimeout(()=>n.close(), 5000);
  } else if(Notification.permission !== "denied"){
    Notification.requestPermission();
  }
}

function chatHasPendingStatus(){
  return chatLastRenderedMsgs.some(m => m.direction === "out" && (!m.status || m.status === "sent" || m.status === "sending"));
}

async function pollChatStatus(){
  if(!chatHasPendingStatus()) return; // nothing pending — skip the fetch entirely
  try{
    if(chatMode === "room"){
      const r = await fetch(API+"/api/chat/room/history");
      patchChatStatuses(await r.json());
      return;
    }
    if(!chatCurrentAddr) return;
    const r = await fetch(API+"/api/chat/history/"+chatCurrentAddr);
    const all = await r.json();
    patchChatStatuses(all);
  }catch(e){}
}

function patchChatStatuses(all){
  // Surgical update: only touch the status span of messages whose status
  // or attempt count actually changed since last render. Messages already
  // at a final status (delivered/failed) are left completely alone — no
  // DOM write, no re-render, no scroll interaction — once resolved, a
  // message is done being polled/touched for good.
  const prevById = {};
  for(const m of chatLastRenderedMsgs) if(m.msg_id) prevById[m.msg_id] = m;
  let anyChanged = false;
  for(const m of all){
    if(!m.msg_id) continue;
    const prev = prevById[m.msg_id];
    if(prev && prev.status === m.status && prev.attempts === m.attempts) continue; // unchanged, skip
    const el = document.getElementById("msg-status-"+m.msg_id);
    if(el) el.innerHTML = chatStatusIcon(m.status, m.attempts);
    anyChanged = true;
  }
  // Keep our bookkeeping in sync so chatHasPendingStatus() reflects reality
  // (and so the poller naturally stops once nothing is pending anymore),
  // without triggering a full re-render for what was just a status patch.
  if(anyChanged) chatLastRenderedMsgs = all;
}

async function pollRoomIncoming(){
  try{
    const r = await fetch(API+"/api/chat/room/incoming?after="+(roomLastSeq===null ? "now" : roomLastSeq));
    const d = await r.json();
    if(roomLastSeq === null){ roomLastSeq = d.seq; return; }
    if(d.seq < roomLastSeq){ roomLastSeq = 0; return; }
    roomLastSeq = d.seq;
    const msgs = (d.msgs || []).filter(m => m.direction === "in");
    if(!msgs.length) return;
    const last = msgs[msgs.length-1];
    const name = (chatContacts.find(c=>c.addr===last.from)||{}).name || String(last.from||"").slice(0,8);
    chatPlaySound();
    chatPushNotify(roomCfg.name || t("txt_room_default"), last.text||"");
    const viewing = chatMode==="room" && document.getElementById("panel-chat").classList.contains("active");
    if(viewing){
      const r2 = await fetch(API+"/api/chat/room/history");
      renderChatMsgs(await r2.json());
    } else {
      _roomUnread += msgs.length;
      renderChatContacts();
    }
    toast("💬 "+(roomCfg.name||t("txt_room_default"))+": "+(last.text||"").slice(0,30));
  }catch(e){}
}

async function pollChatIncoming(){
  try{
    await pollRoomIncoming();
    // Load contacts if not yet loaded
    if(chatContacts.length===0){
      const cr = await fetch(API+"/api/chat/contacts");
      chatContacts = await cr.json();
    }
    // the server numbers incoming messages; ask only for the ones newer than the last number we saw (no clocks involved)
    const r = await fetch(API+"/api/chat/incoming?after="+(chatLastSeq===null ? "now" : chatLastSeq));
    const d = await r.json();
    if(Array.isArray(d)) return;                      // an old server without numbering
    if(chatLastSeq === null){ chatLastSeq = d.seq; return; }
    if(d.seq < chatLastSeq){ chatLastSeq = 0; return; }   // the dashboard was restarted: numbering started again
    chatLastSeq = d.seq;
    const msgs = d.msgs || [];
    if(!msgs.length) return;
    chatLastTs = Math.max(chatLastTs, ...msgs.map(m=>m.ts));
    const senders = [...new Set(msgs.map(m=>m.from))];
    for(const addr of senders){
      if(!chatContacts.find(c=>c.addr===addr)){
        chatContacts.push({addr, name: addr.slice(0,8)});
        await fetch(API+"/api/chat/contacts",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(chatContacts)});
        renderChatContacts();
      }
      const name = chatContacts.find(c=>c.addr===addr)?.name||addr.slice(0,8);
      const text = msgs.find(m=>m.from===addr)?.text||"";
      chatPlaySound();
      chatPushNotify(name, text);
      const viewing = chatMode==="dm" && addr===chatCurrentAddr && document.getElementById("panel-chat").classList.contains("active");
      if(viewing){      // the open conversation shows the new messages at once
        const r2 = await fetch(API+"/api/chat/history/"+addr);
        const all = await r2.json();
        renderChatMsgs(all);
      }
      toast("💬 "+name+": "+text.slice(0,30));
      addUnread(msgs.filter(m=>m.from===addr).length, addr);      // the counter is shown in every case; it is cleared when you click into the conversation
    }
  }catch(e){}
}

let chatPendingFile = null;

function renderRoomMembersEdit(){
  const box = document.getElementById("room-members-list");
  if(!box) return;
  if(!_roomMembersEdit.length){
    box.innerHTML = '<div style="font-size:11px;color:var(--mu)">'+esc(t("txt_room_empty_members"))+'</div>';
    return;
  }
  box.innerHTML = _roomMembersEdit.map((addr,i) => {
    const c = (typeof chatContacts !== "undefined" && Array.isArray(chatContacts)) ? chatContacts.find(x => x.addr === addr) : null;
    const nick = c && c.name && c.name !== addr.slice(0,8) ? `<span style="color:var(--teal);font-weight:600">${esc(c.name)}</span> · ` : "";
    return `<div style="display:flex;align-items:center;gap:8px;background:var(--bg);border:1px solid var(--bd);border-radius:5px;padding:5px 8px">
      <span style="font-family:var(--fn);font-size:11px;color:var(--tx);flex:1;word-break:break-all">${nick}${esc(addr)}</span>
      <button class="sys-btn rd" style="padding:2px 8px;font-size:10px" onclick="roomMemberRemove(${i})">✕</button>
    </div>`;
  }).join("");
}

function roomMemberAdd(){
  const inp = document.getElementById("room-member-new");
  const val = _normLxmfAddr(inp && inp.value);
  if(val.length !== 32){ toast(t("txt_blacklist_bad"), false); return; }
  if(!_roomMembersEdit.includes(val)) _roomMembersEdit.push(val);
  if(inp) inp.value = "";
  renderRoomMembersEdit();
}

function roomMemberRemove(i){
  _roomMembersEdit.splice(i,1);
  renderRoomMembersEdit();
  renderRoomModalMembers();
}

function _ensureRoomModal(){
  if(document.getElementById("room-modal")) return;
  const el = document.createElement("div");
  el.id = "room-modal";
  el.style.cssText = "display:none;position:fixed;inset:0;z-index:2500;background:rgba(4,7,14,.82);backdrop-filter:blur(6px);align-items:center;justify-content:center;padding:16px;box-sizing:border-box";
  el.innerHTML = `
    <div onclick="event.stopPropagation()" style="width:min(520px,100%);max-height:86vh;background:var(--s1);border:1px solid var(--bd-hi);border-radius:14px;box-shadow:0 24px 64px rgba(0,0,0,.75);display:flex;flex-direction:column;overflow:hidden">
      <div style="display:flex;align-items:center;justify-content:space-between;padding:12px 16px;border-bottom:1px solid var(--bd);background:var(--s2)">
        <span style="font-size:13px;font-weight:700;color:var(--teal)">${esc(t("sec_chat_room"))}</span>
        <button type="button" class="sys-btn" style="padding:3px 10px" onclick="closeRoomModal()">✕</button>
      </div>
      <div style="padding:14px 16px;overflow-y:auto;display:flex;flex-direction:column;gap:12px;flex:1;min-height:0">
        <div>
          <div style="font-size:11px;color:var(--mu);margin-bottom:4px">${esc(t("txt_room_name"))}</div>
          <input id="rm-name-input" type="text" maxlength="64" style="width:100%;box-sizing:border-box;background:var(--bg);border:1px solid var(--bd);border-radius:8px;color:var(--tx);font-family:var(--fn);font-size:12px;padding:6px 10px">
        </div>
        <div>
          <label style="display:flex;align-items:center;gap:8px;cursor:pointer;font-size:12px;color:var(--tx)">
            <input type="checkbox" id="rm-hub-toggle" style="width:16px;height:16px;cursor:pointer">
            <span>${esc(t("txt_room_hub"))}</span>
          </label>
          <div style="font-size:10.5px;color:var(--mu);margin-top:4px">${esc(t("txt_room_hub_hint"))}</div>
        </div>
        <div>
          <div style="font-size:11px;color:var(--mu);margin-bottom:6px">${esc(t("txt_room_members"))}</div>
          <div id="rm-members-list" style="display:flex;flex-direction:column;gap:5px;max-height:220px;overflow-y:auto;margin-bottom:8px"></div>
          <div style="display:flex;gap:6px">
            <input id="rm-member-new" type="text" placeholder="${esc(t("ph_hex_lxmf"))}" style="flex:1;min-width:0;background:var(--bg);border:1px solid var(--bd);border-radius:8px;color:var(--tx);font-family:var(--fn);font-size:12px;padding:6px 10px">
            <button type="button" class="sys-btn" onclick="roomModalAdd()">${esc(t("btn_add_lc"))}</button>
          </div>
        </div>
      </div>
      <div style="display:flex;align-items:center;justify-content:space-between;padding:10px 16px;border-top:1px solid var(--bd);background:var(--s2)">
        <span id="rm-status" style="font-size:11px;color:var(--teal);display:none"></span>
        <div style="display:flex;gap:8px;margin-left:auto">
          <button type="button" class="sys-btn" onclick="closeRoomModal()">${esc(t("btn_cancel")||"Cancel")}</button>
          <button type="button" class="sys-btn teal" onclick="saveRoomModal()">${esc(t("btn_save"))}</button>
        </div>
      </div>
    </div>`;
  el.addEventListener("click", closeRoomModal);
  document.body.appendChild(el);
}

function renderRoomModalMembers(){
  const box = document.getElementById("rm-members-list");
  if(!box) return;
  if(!_roomMembersEdit.length){
    box.innerHTML = '<div style="font-size:11px;color:var(--mu)">'+esc(t("txt_room_empty_members"))+'</div>';
    return;
  }
  box.innerHTML = _roomMembersEdit.map((addr,i) => {
    const c = (typeof chatContacts !== "undefined" && Array.isArray(chatContacts)) ? chatContacts.find(x => x.addr === addr) : null;
    const nick = c && c.name && c.name !== addr.slice(0,8) ? `<span style="color:var(--teal);font-weight:600">${esc(c.name)}</span> · ` : "";
    return `<div style="display:flex;align-items:center;gap:8px;background:var(--bg);border:1px solid var(--bd);border-radius:6px;padding:5px 8px">
      <span style="font-family:var(--fn);font-size:11px;color:var(--tx);flex:1;word-break:break-all">${nick}${esc(addr)}</span>
      <button type="button" class="sys-btn rd" style="padding:2px 8px;font-size:10px" onclick="roomMemberRemove(${i})">✕</button>
    </div>`;
  }).join("");
}

function roomModalAdd(){
  const inp = document.getElementById("rm-member-new");
  const val = _normLxmfAddr(inp && inp.value);
  if(val.length !== 32){ toast(t("toast_need_32_hex"), false); return; }
  if(!_roomMembersEdit.includes(val)) _roomMembersEdit.push(val);
  if(inp) inp.value = "";
  renderRoomMembersEdit();
  renderRoomModalMembers();
}

async function openRoomModal(){
  _ensureRoomModal();
  await loadRoomSettings();
  const n = document.getElementById("rm-name-input");
  if(n) n.value = roomCfg.name || "Common";
  const h = document.getElementById("rm-hub-toggle");
  if(h) h.checked = roomCfg.hub_enabled !== false;
  renderRoomModalMembers();
  document.getElementById("room-modal").style.display = "flex";
}

function closeRoomModal(){
  const m = document.getElementById("room-modal");
  if(m) m.style.display = "none";
}

async function saveRoomModal(){
  const name = (document.getElementById("rm-name-input")||{}).value || "Common";
  const hub_enabled = !!((document.getElementById("rm-hub-toggle")||{}).checked);
  const st = document.getElementById("rm-status");
  try{
    const r = await fetch(API+"/api/chat/room",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name, members:_roomMembersEdit, hub_enabled})});
    const d = await r.json();
    if(d.ok){
      roomCfg = d;
      _roomMembersEdit = (d.members || []).slice();
      const sn = document.getElementById("room-name-input"); if(sn) sn.value = d.name || "Common";
      const sh = document.getElementById("room-hub-toggle"); if(sh) sh.checked = d.hub_enabled !== false;
      renderRoomMembersEdit();
      renderRoomModalMembers();
      renderChatContacts();
      if(chatMode==="room"){
        document.getElementById("chat-peer-name").textContent = roomCfg.name || t("txt_room_default");
        document.getElementById("chat-peer-addr").textContent = t("txt_room_peers").replace("{n}", (roomCfg.members||[]).length);
      }
      closeRoomModal();
      toast("✓ " + (t("btn_save")||"Saved"));
    } else if(st){
      st.textContent = "✕ Error"; st.style.color = "var(--rd)"; st.style.display = "inline";
    }
  }catch(e){
    if(st){ st.textContent = "✕ Error"; st.style.color = "var(--rd)"; st.style.display = "inline"; }
  }
}

async function loadRoomSettings(){
  try{
    const d = await fetch(API+"/api/chat/room").then(r=>r.json());
    roomCfg = d || roomCfg;
    _roomMembersEdit = (d.members || []).slice();
    const nameEl = document.getElementById("room-name-input");
    if(nameEl) nameEl.value = d.name || "Common";
    const hubEl = document.getElementById("room-hub-toggle");
    if(hubEl) hubEl.checked = d.hub_enabled !== false;
    renderRoomMembersEdit();
    renderChatContacts();
  }catch(e){}
}

async function saveRoomSettings(){
  const st = document.getElementById("room-settings-status");
  try{
    const name = (document.getElementById("room-name-input")||{}).value || "Common";
    const hub_enabled = !!((document.getElementById("room-hub-toggle")||{}).checked);
    const r = await fetch(API+"/api/chat/room",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name, members:_roomMembersEdit, hub_enabled})});
    const d = await r.json();
    if(d.ok){
      roomCfg = d;
      _roomMembersEdit = (d.members || []).slice();
      renderRoomMembersEdit();
      renderChatContacts();
      if(chatMode==="room"){
        document.getElementById("chat-peer-name").textContent = roomCfg.name || t("txt_room_default");
        document.getElementById("chat-peer-addr").textContent = t("txt_room_peers").replace("{n}", (roomCfg.members||[]).length);
      }
    }
    if(st){
      st.textContent = d.ok ? "✓ Saved" : "✕ Error";
      st.style.color = d.ok ? "var(--teal)" : "var(--rd)";
      st.style.display = "inline";
      setTimeout(()=>st.style.display="none", 4000);
    }
  }catch(e){ if(st){ st.textContent="✕ Error"; st.style.display="inline"; } }
}

/* Image quality presets — same idea as Sideband/Crosstalk: pick size before send. */
const CHAT_IMG_PRESETS = {
  low:      {edge: 320,  quality: 0.55, maxBytes: 120*1024},
  medium:   {edge: 640,  quality: 0.65, maxBytes: 220*1024},
  high:     {edge: 1280, quality: 0.72, maxBytes: 350*1024},
  original: {edge: 0,    quality: 1,    maxBytes: 450*1024, keep: true},
};
let _chatImgQuality = localStorage.getItem("noema-chat-img-q") || "high";

function chatHideImgMenu(){
  const m = document.getElementById("chat-img-menu");
  if(m) m.classList.remove("open");
}
function chatRelabelImgMenu(){
  const m = document.getElementById("chat-img-menu"); if(!m) return;
  m.querySelectorAll("button[data-q]").forEach(btn => {
    const q = btn.getAttribute("data-q");
    btn.textContent = t("img_q_" + q);
    btn.classList.toggle("sel", q === _chatImgQuality);
  });
}
function chatToggleImgMenu(ev){
  if(ev) ev.stopPropagation();
  chatHideEmoji();
  const m = document.getElementById("chat-img-menu"); if(!m) return;
  chatRelabelImgMenu();
  m.classList.toggle("open");
}
function chatPickImage(q){
  _chatImgQuality = CHAT_IMG_PRESETS[q] ? q : "high";
  localStorage.setItem("noema-chat-img-q", _chatImgQuality);
  chatHideImgMenu();
  const inp = document.getElementById("chat-img-input");
  if(inp){ inp.value = ""; inp.click(); }
}
document.addEventListener("click", (ev) => {
  const wrap = document.querySelector(".chat-img-wrap");
  if(wrap && !wrap.contains(ev.target)) chatHideImgMenu();
});

async function _chatCompressImage(file, presetKey){
  if(!file || !(file.type||"").startsWith("image/")) return {file, compressed:false};
  const preset = CHAT_IMG_PRESETS[presetKey] || CHAT_IMG_PRESETS.high;
  const maxEdge = preset.edge || 4096;
  const quality = preset.quality == null ? 0.72 : preset.quality;
  const maxBytes = preset.maxBytes || 350*1024;
  const force = !preset.keep;
  if(preset.keep && file.size <= maxBytes) return {file, compressed:false};
  if(!force && file.size <= 160*1024 && !/png|bmp|tiff|heic|heif/i.test((file.type||"")+" "+(file.name||""))) return {file, compressed:false};
  try{
    const bmp = await createImageBitmap(file);
    let w = bmp.width, h = bmp.height;
    const scale = Math.min(1, maxEdge / Math.max(w, h || 1));
    w = Math.max(1, Math.round(w * scale)); h = Math.max(1, Math.round(h * scale));
    const canvas = document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    canvas.getContext("2d").drawImage(bmp, 0, 0, w, h);
    try{ bmp.close(); }catch(e){}
    let q = quality, blob = await new Promise(res => canvas.toBlob(res, "image/jpeg", q));
    if(blob && blob.size > maxBytes && q > 0.45){
      blob = await new Promise(res => canvas.toBlob(res, "image/jpeg", 0.5));
    }
    if(blob && blob.size > maxBytes && Math.max(w, h) > 640){
      const s2 = Math.min(1, 640 / Math.max(w, h));
      const c2 = document.createElement("canvas");
      c2.width = Math.max(1, Math.round(w * s2)); c2.height = Math.max(1, Math.round(h * s2));
      c2.getContext("2d").drawImage(canvas, 0, 0, c2.width, c2.height);
      blob = await new Promise(res => c2.toBlob(res, "image/jpeg", 0.55));
    }
    if(!blob) return {file, compressed:false};
    if(!force && blob.size >= file.size) return {file, compressed:false};
    const name = ((file.name || "image").replace(/\.[^.]+$/, "") || "image") + ".jpg";
    return {file: new File([blob], name, {type: "image/jpeg"}), compressed:true};
  }catch(e){
    return {file, compressed:false};
  }
}
async function _chatUploadBlob(file, compressed){
  const fd = new FormData();
  fd.append("file", file);
  const r = await fetch(API+"/api/chat/files/upload", {method:"POST", body:fd});
  const d = await r.json();
  if(!d.ok) throw new Error(d.error || "upload");
  chatPendingFile = d;
  const prev = document.getElementById("chat-file-preview");
  const prevName = document.getElementById("chat-file-preview-name");
  if(prev && prevName){ prevName.textContent = "📎 " + d.name; prev.style.display="flex"; }
  return {d, compressed};
}
async function uploadChatFile(input, qualityKey){
  if((chatMode!=="room" && !chatCurrentAddr) || !input.files[0]) return;
  let file = input.files[0];
  input.value = "";
  const isImg = (file.type||"").startsWith("image/") || /\.(png|jpe?g|webp|gif|heic|heif|bmp)$/i.test(file.name||"");
  const q = qualityKey || (isImg ? _chatImgQuality : null);
  toast("Uploading " + file.name + "...");
  try{
    let compressed = false;
    if(isImg){
      const packed = await _chatCompressImage(file, q || "high");
      file = packed.file; compressed = packed.compressed;
    }
    const {d} = await _chatUploadBlob(file, compressed);
    document.getElementById("chat-input").focus();
    if(compressed) toast(t("toast_file_compressed").replace("{kb}", Math.max(1, Math.round((d.size||file.size)/1024))));
    else toast(t("toast_file_attached"));
  }catch(e){ toast("Error: "+_errMsg(e), false); }
}

async function _chatRecompressStored(fileId, fileName, qualityKey){
  const r = await fetch(API+"/api/chat/files/"+encodeURIComponent(fileId)+"/preview");
  if(!r.ok) throw new Error("file missing");
  const blob = await r.blob();
  const name = fileName || "image.jpg";
  const src = new File([blob], name, {type: blob.type || "image/jpeg"});
  const packed = await _chatCompressImage(src, qualityKey || "medium");
  const fd = new FormData(); fd.append("file", packed.file);
  const up = await fetch(API+"/api/chat/files/upload", {method:"POST", body:fd});
  const d = await up.json();
  if(!d.ok) throw new Error(d.error || "upload");
  return d;
}

function chatCancelFile(){
  chatPendingFile = null;
  const prev = document.getElementById("chat-file-preview");
  if(prev) prev.style.display="none";
  const fi = document.getElementById("chat-file-input");
  if(fi) fi.value="";
}

async function renameChatContact(){ return chatRenameContact(chatCurrentAddr); }

async function sendChatMsg(){
  const inp = document.getElementById("chat-input");
  const text = inp.value.trim();
  chatHideEmoji();
  if(chatMode === "room"){
    if(!text && !chatPendingFile) return;
    inp.value = "";
    const payload = {text: text || ""};
    if(chatReply && chatReply.quote){
      payload.reply_quote = chatReply.quote;
    }
    chatClearReply();
    if(chatPendingFile){
      payload.file_id = chatPendingFile.id;
      payload.file_name = chatPendingFile.name;
      payload.file_size = chatPendingFile.size;
      payload.file_mime = chatPendingFile.mime;
      chatPendingFile = null;
      const prev = document.getElementById("chat-file-preview");
      if(prev) prev.style.display="none";
    }
    const r = await fetch(API+"/api/chat/room/send",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    const d = await r.json().catch(()=>({}));
    if(d.ok){
      const r2 = await fetch(API+"/api/chat/room/history");
      renderChatMsgs(await r2.json(), true);
      if(d.errors && d.errors.length){
        const detail = d.errors.map(e => (e.addr||"").slice(0,8)+": "+(e.error||"?")).join("; ");
        toast(t("txt_room_send_partial")+" "+detail, false);
      }
    } else if(d.error === "file too large"){
      toast(t("toast_file_too_large").replace("{mb}", ((d.max_bytes||450*1024)/1048576).toFixed(1)), false);
    } else {
      toast("Error: "+(d.error||"unknown"),false);
    }
    return;
  }
  if(!chatCurrentAddr) return;
  if(!text && !chatPendingFile) return;
  inp.value = "";
  inp.placeholder = "Message...";
  const payload = {to: chatCurrentAddr, text: text || ""};
  if(chatReply && chatReply.quote){
    payload.reply_quote = chatReply.quote;
    if(chatReply.reply_to) payload.reply_to = chatReply.reply_to;
  }
  chatClearReply();
  if(chatPendingFile){
    payload.file_id = chatPendingFile.id;
    payload.file_name = chatPendingFile.name;
    payload.file_size = chatPendingFile.size;
    payload.file_mime = chatPendingFile.mime;
    chatPendingFile = null;
    const prev = document.getElementById("chat-file-preview");
    if(prev) prev.style.display="none";
  }
  const r = await fetch(API+"/api/chat/send",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
  const d = await r.json().catch(()=>({}));
  if(d.ok){
    const r2 = await fetch(API+"/api/chat/history/"+chatCurrentAddr);
    const all = await r2.json();
    renderChatMsgs(all, true);
    chatLastTs = Math.max(chatLastTs, d.ts);
  } else if(d.error === "file too large"){
    toast(t("toast_file_too_large").replace("{mb}", ((d.max_bytes||450*1024)/1048576).toFixed(1)), false);
  } else {
    toast("Error: "+(d.error||"unknown"),false);
  }
}

async function addChatContact(){
  const addr = document.getElementById("new-contact-addr").value.trim().replace(/[<>]/g,"");
  const name = document.getElementById("new-contact-name").value.trim();
  if(!addr) return;
  chatContacts.push({addr, name: name||addr.slice(0,8)});
  await fetch(API+"/api/chat/contacts",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(chatContacts)});
  document.getElementById("new-contact-addr").value = "";
  document.getElementById("new-contact-name").value = "";
  renderChatContacts();
}

async function removeChatContact(){ return chatRemoveContact(chatCurrentAddr); }

// CHAT HISTORY MANAGEMENT
function showClearChatModal(){
  const days = document.getElementById("chat-clear-days").value;
  const desc = document.getElementById("clear-chat-desc");
  if(days==="0") desc.textContent = "All chat history will be permanently deleted.";
  else desc.textContent = `Messages older than ${days} days will be deleted.`;
  document.getElementById("clear-chat-modal").style.display="flex";
}

async function doClearChat(){
  const days = parseInt(document.getElementById("chat-clear-days").value);
  closeModal("clear-chat-modal");
  try{
    const r = await fetch(API+"/api/chat/history/clear",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({days})});
    const d = await r.json();
    if(d.error){ toast("Error: "+d.error); return; }
    toast(d.deleted ? t("toast_deleted_n").replace("{n}", d.deleted) : t("toast_history_cleared"));
    if(chatCurrentAddr){
      const r2 = await fetch(API+"/api/chat/history/"+chatCurrentAddr);
      renderChatMsgs(await r2.json());
    } else {
      renderChatMsgs([]);
    }
  }catch(e){ toast("Clear failed: "+e); }
}

// FILES MANAGEMENT
async function loadSystemFiles(){
  try{
    const r = await fetch(API+"/api/chat/files");
    const d = await r.json();
    document.getElementById("files-size").textContent = d.size_mb.toFixed(1);
    document.getElementById("files-max").textContent = d.max_mb;
    document.getElementById("files-max-input").value = d.max_mb;
    const list = document.getElementById("files-list");
    if(!d.files.length){
      list.innerHTML = '<div style="color:var(--mu);padding:4px 0">no files</div>';
      return;
    }
    list.innerHTML = d.files.slice().reverse().map(f => {
      const isImg = f.mime && f.mime.startsWith("image/");
      const size = f.size > 1048576 ? (f.size/1048576).toFixed(1)+" MB" : Math.round(f.size/1024)+" KB";
      const time = new Date(f.ts*1000).toLocaleString(_uiLocale(),{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false});
      return `<div style="display:flex;align-items:center;justify-content:space-between;padding:5px 0;border-bottom:1px solid var(--bd)">
        <div style="display:flex;align-items:center;gap:8px;min-width:0">
          ${isImg?`<img src="/api/chat/files/${f.id}/preview" style="width:32px;height:32px;object-fit:cover;border-radius:12px;flex-shrink:0">`:'<div style="width:32px;height:32px;background:var(--bg);border-radius:12px;display:flex;align-items:center;justify-content:center;font-size:16px;flex-shrink:0">📎</div>'}
          <div style="min-width:0">
            <div style="color:var(--tx);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:180px">${esc(f.name)}</div>
            <div style="color:var(--mu);font-size:10px">${size} · ${time}</div>
          </div>
        </div>
        <div style="display:flex;gap:4px;flex-shrink:0">
          <a href="/api/chat/files/${f.id}" style="color:var(--teal);text-decoration:none;font-size:11px;padding:2px 6px;border:1px solid var(--teal);border-radius:12px">↓</a>
          <button onclick="deleteFile('${f.id}')" style="background:transparent;border:1px solid var(--rd);color:var(--rd);border-radius:12px;padding:2px 6px;font-size:11px;cursor:pointer;font-family:var(--fn)">✕</button>
        </div>
      </div>`;
    }).join("");
  }catch(e){}
}

async function setFilesLimit(){
  const val = parseInt(document.getElementById("files-max-input").value);
  if(!val || val < 10) return;
  await fetch(API+"/api/chat/files/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({max_mb:val})});
  toast("Limit set: "+val+" MB");
  loadSystemFiles();
}

async function deleteFile(fid){
  await fetch(API+"/api/chat/files/"+fid,{method:"DELETE"});
  loadSystemFiles();
}

function showClearFilesModal(){
  document.getElementById("clear-files-modal").style.display="flex";
}

async function doClearFiles(){
  closeModal("clear-files-modal");
  await fetch(API+"/api/chat/files/clear",{method:"POST"});
  toast(t("toast_all_files_deleted"));
  loadSystemFiles();
}

// UNREAD
function _chatSeen(){ if(chatCurrentAddr && (_contactUnread[chatCurrentAddr]||0) > 0) clearUnread(chatCurrentAddr); }
document.addEventListener("click", e => { if(e.target.closest && e.target.closest("#chat-messages")) _chatSeen(); });
document.addEventListener("focusin", e => { if(e.target && e.target.id === "chat-input") _chatSeen(); });
let _unread = 0;
function addUnread(n, addr){
  _unread += n;
  if(addr){ _contactUnread[addr] = (_contactUnread[addr]||0) + n; }
  _updateChatBadge();
  if(_unread>0) document.title = "("+_unread+") MeshGate";
  renderChatContacts();
}
function clearUnread(addr){
  if(addr){
    const n = _contactUnread[addr]||0;
    _unread = Math.max(0, _unread - n);
    delete _contactUnread[addr];
  } else {
    _unread = 0;
    _contactUnread = {};
  }
  _updateChatBadge();
  if(_unread===0) document.title = "NOEMA RNSGate";
  else document.title = "("+_unread+") MeshGate";
  renderChatContacts();
}
function _updateChatBadge(){
  const b = document.getElementById("chat-badge");
  if(!b) return;
  if(_unread > 0){
    b.textContent = _unread;
    b.style.display = "block";
  } else {
    b.style.display = "none";
  }
}

// Continuously reposition badges over their pills
function _tickBadges(){
  const cb = document.getElementById("chat-badge");
  const cp = document.getElementById("chat-pill");
  if(cb && cb.style.display !== "none" && cp){
    const r = cp.getBoundingClientRect();
    if(r.width > 0){ cb.style.left=(r.right-cb.offsetWidth-8)+"px"; cb.style.top=(r.top+(r.height-16)/2)+"px"; }
  }
  const ub = document.getElementById("update-badge");
  const sp = document.getElementById("system-pill");
  if(ub && ub.style.display !== "none" && sp){
    const r = sp.getBoundingClientRect();
    if(r.width > 0){ ub.style.left=(r.right-ub.offsetWidth-8)+"px"; ub.style.top=(r.top+(r.height-16)/2)+"px"; }
  }
  requestAnimationFrame(_tickBadges);
}
requestAnimationFrame(_tickBadges);

// SDR SPECTRUM MONITOR
let _sdrPollTimer = null;
let _sdrWaterfallRows = [];
let _sdrLastSeq = 0;

function sdrPanelOpen(){
  sdrLoadPresets();
  _sdrInitHover();
  sdrModeChange();  // syncs control/view visibility, then triggers status+poll for the current mode
  if(!_sdrPollTimer) _sdrPollTimer = setInterval(sdrPoll, 2000);
}
function sdrPanelClose(){
  if(_sdrPollTimer){ clearInterval(_sdrPollTimer); _sdrPollTimer = null; }
}

// --- Mode dispatch: Waterfall (rtl_power) vs Packet Detect (rtl_sdr|lorarx) ---
// Mutually exclusive on the backend (same USB dongle) — this just routes
// the shared Start/Stop button and controls to whichever is selected.
let _sdrLastMode = null;
function sdrModeChange(){
  const mode = document.getElementById("sdr-mode")?.value || "waterfall";
  const isWf = mode === "waterfall";
  const wfControls = document.getElementById("sdr-waterfall-controls");
  const pktControls = document.getElementById("sdr-packet-controls");
  const wfView = document.getElementById("sdr-waterfall-view");
  const pktView = document.getElementById("sdr-packets-view");
  const wfHint = document.getElementById("sdr-hint-waterfall");
  const pktHint = document.getElementById("sdr-hint-packets");
  if(wfControls) wfControls.style.display = isWf ? "inline-flex" : "none";
  if(pktControls) pktControls.style.display = isWf ? "none" : "inline-flex";
  if(wfView) wfView.style.display = isWf ? "flex" : "none";
  if(pktView) pktView.style.display = isWf ? "none" : "flex";
  if(wfHint) wfHint.style.display = isWf ? "block" : "none";
  if(pktHint) pktHint.style.display = isWf ? "none" : "block";
  // Packet Detect defaults to rtl_sdr's auto-gain (0) — a fixed gain that's
  // fine for the waterfall sweep can badly overload the front end at close
  // range and corrupt the actual chirp demodulation (found live: a strong,
  // nearby signal only decoded once gain was set to auto, not 20 or 40).
  const gainEl = document.getElementById("sdr-gain");
  if(gainEl && mode !== _sdrLastMode){ gainEl.value = isWf ? "40" : "0"; }
  _sdrLastMode = mode;
  sdrRefreshStatus();
  sdrPoll();
}

async function sdrRefreshStatus(){
  const mode = document.getElementById("sdr-mode")?.value || "waterfall";
  if(mode === "packets") return sdrPktRefreshStatus();
  return sdrWaterfallRefreshStatus();
}

async function sdrStart(){
  const mode = document.getElementById("sdr-mode")?.value || "waterfall";
  if(mode === "packets") return sdrPktStart();
  return sdrWaterfallStart();
}

async function sdrStop(){
  const mode = document.getElementById("sdr-mode")?.value || "waterfall";
  if(mode === "packets") return sdrPktStop();
  return sdrWaterfallStop();
}

async function sdrPoll(){
  const mode = document.getElementById("sdr-mode")?.value || "waterfall";
  if(mode === "packets") return sdrPktPoll();
  return sdrWaterfallPoll();
}

function sdrPaintReceiverBadge(d){
  const badge = document.getElementById("sdr-receiver-badge");
  if(!badge) return;
  const rx = d && d.receiver;
  // Waterfall/packet already running ⇒ stick is there, even if USB probe
  // (lsusb/sysfs) failed or an older backend omitted `receiver`.
  const connected = !!(rx && rx.connected) || !!(d && d.running);
  badge.style.display = "inline-flex";
  if(connected){
    const busy = (rx && rx.detail === "in_use") || !!(d && d.running);
    badge.textContent = busy ? t("txt_sdr_rx_busy") : t("txt_sdr_rx_ok");
    badge.className = "badge active";
    badge.style.color = "var(--gr)";
    badge.style.borderColor = "rgba(61,173,220,.35)";
  } else {
    badge.textContent = t("txt_sdr_rx_missing");
    badge.className = "badge";
    badge.style.color = "var(--rd)";
    badge.style.borderColor = "rgba(234,249,255,.3)";
  }
}

async function sdrWaterfallRefreshStatus(){
  try{
    const d = await fetch(API+"/api/sdr/status").then(r=>r.json());
    const notInstalled = document.getElementById("sdr-not-installed");
    if(notInstalled) notInstalled.style.display = d.installed ? "none" : "block";
    sdrPaintReceiverBadge(d);
    const btnStart = document.getElementById("sdr-btn-start");
    const btnStop = document.getElementById("sdr-btn-stop");
    if(btnStart) btnStart.style.display = d.running ? "none" : "inline-flex";
    if(btnStop) btnStop.style.display = d.running ? "inline-flex" : "none";
    const meta = d.meta || {};
    const bandEl = document.getElementById("sdr-band-label");
    if(bandEl){
      if(meta.is_preset){
        bandEl.textContent = `${meta.band} (preset)`;
      } else if(meta.band){
        const df = meta.detected_freq ? (meta.detected_freq/1e6).toFixed(3)+" MHz" : "not detected — using default";
        bandEl.textContent = `${meta.band} · RNode freq: ${df}`;
      } else {
        bandEl.textContent = "";
      }
    }
    const st = document.getElementById("sdr-status");
    if(st){
      if(d.error){ st.textContent = "Error: "+d.error; st.style.color = "var(--rd)"; }
      else if(d.running){ st.textContent = `Running — gain ${meta.gain ?? "?"} dB, step ${meta.step ? (meta.step/1000)+" kHz" : "?"}`; st.style.color = "var(--teal)"; }
      else if(d.receiver && !d.receiver.connected){ st.textContent = t("txt_sdr_rx_missing_hint"); st.style.color = "var(--am)"; }
      else { st.textContent = "Stopped"; st.style.color = "var(--mu)"; }
    }
  }catch(e){}
}

// Reference ticks on the waterfall when a known community center falls
// inside the swept window. `label` is shown as-is (world names stay Latin).
const SDR_REF_MARKERS = [
  {freq: 433_575_000, label: "RNS 433"},
  {freq: 433_650_000, label: "MeshCore EU433"},
  {freq: 433_875_000, label: "Meshtastic EU433"},
  {freq: 865_062_500, label: "Meshtastic IN"},
  {freq: 865_250_000, label: "Meshtastic NZ_865"},
  {freq: 868_300_000, label: "Meshtastic/RNS UA"},
  {freq: 868_731_000, label: "MeshCore Moscow"},
  {freq: 868_825_000, label: "RNS Moscow · Meshtastic NSK"},
  {freq: 868_856_000, label: "MeshCore SPb"},
  {freq: 869_075_000, label: "Meshtastic RU slot2"},
  {freq: 869_525_000, label: "Meshtastic EU868"},
  {freq: 869_618_000, label: "MeshCore EU/UK"},
  {freq: 906_875_000, label: "Meshtastic US"},
  {freq: 910_525_000, label: "MeshCore US/CA"},
  {freq: 914_875_000, label: "RNode US"},
  {freq: 915_800_000, label: "MeshCore AU"},
  {freq: 916_575_000, label: "MeshCore AU Narrow"},
  {freq: 917_375_000, label: "MeshCore NZ"},
  {freq: 919_875_000, label: "Meshtastic ANZ"},
  {freq: 920_250_000, label: "MeshCore VN"},
  {freq: 920_800_000, label: "Meshtastic JP"},
  {freq: 921_900_000, label: "Meshtastic KR"},
  {freq: 923_200_000, label: "Meshtastic TW/SG"},
];

// Waterfall range windows — world ISM overview + protocol/region slices.
// Community city centers kept for RU; elsewhere band / published defaults.
const SDR_WF_CATALOG = [
  {group: null, items: [
    {id:"auto", labelKey:"opt_sdr_preset_auto", label:"Full band (auto)"},
    {id:"ru_lora", label:"RU LoRa overview (868.0–869.2)", freq_start:868_000_000, freq_stop:869_200_000},
    {id:"eu_lora", label:"EU/UK LoRa overview (863–870)", freq_start:863_000_000, freq_stop:870_000_000},
    {id:"us915", label:"US/CA 915 overview (902–928)", freq_start:902_000_000, freq_stop:928_000_000},
    {id:"anz915", label:"AU/NZ 915 overview (915–928)", freq_start:915_000_000, freq_stop:928_000_000},
    {id:"as920", label:"Asia 920 overview (920–925)", freq_start:920_000_000, freq_stop:925_000_000},
    {id:"in865", label:"IN/NP 865 overview (865–867)", freq_start:865_000_000, freq_stop:867_000_000},
    {id:"ua868", label:"UA 868 overview (868.0–868.6)", freq_start:868_000_000, freq_stop:868_600_000},
    {id:"kz863", label:"KZ 863 overview (863–868)", freq_start:863_000_000, freq_stop:868_000_000},
    {id:"cn470", label:"CN 470 overview (470–510)", freq_start:470_000_000, freq_stop:510_000_000},
    {id:"eu433", label:"EU 433 overview (433.05–434.79)", freq_start:433_050_000, freq_stop:434_790_000},
  ]},
  {group:"Meshtastic", items: [
    {id:"meshtastic_ru", label:"Meshtastic RU (868.70–869.20)", freq_start:868_700_000, freq_stop:869_200_000},
    {id:"meshtastic_ru_slot2", label:"Meshtastic RU slot2 · МСК/СПб/… (869.075)", freq_start:868_950_000, freq_stop:869_200_000},
    {id:"meshtastic_nsk", label:"Meshtastic Новосибирск slot1 (868.825)", freq_start:868_700_000, freq_stop:868_950_000},
    {id:"meshtastic_eu868", label:"Meshtastic EU868 (869.40–869.65)", freq_start:869_400_000, freq_stop:869_650_000},
    {id:"meshtastic_eu433", label:"Meshtastic EU433 (433.05–434.0)", freq_start:433_050_000, freq_stop:434_000_000},
    {id:"meshtastic_us915", label:"Meshtastic US (902–928)", freq_start:902_000_000, freq_stop:928_000_000},
    {id:"meshtastic_anz", label:"Meshtastic ANZ (915–928)", freq_start:915_000_000, freq_stop:928_000_000},
    {id:"meshtastic_nz865", label:"Meshtastic NZ_865 (864–868)", freq_start:864_000_000, freq_stop:868_000_000},
    {id:"meshtastic_ua868", label:"Meshtastic UA_868 (868.0–868.6)", freq_start:868_000_000, freq_stop:868_600_000},
    {id:"meshtastic_jp", label:"Meshtastic JP (920.5–923.5)", freq_start:920_500_000, freq_stop:923_500_000},
    {id:"meshtastic_kr", label:"Meshtastic KR (920–923)", freq_start:920_000_000, freq_stop:923_000_000},
    {id:"meshtastic_tw", label:"Meshtastic TW/SG (920–925)", freq_start:920_000_000, freq_stop:925_000_000},
    {id:"meshtastic_in", label:"Meshtastic IN (865–867)", freq_start:865_000_000, freq_stop:867_000_000},
    {id:"meshtastic_cn", label:"Meshtastic CN (470–510)", freq_start:470_000_000, freq_stop:510_000_000},
  ]},
  {group:"MeshCore", items: [
    {id:"meshcore_mow", label:"MeshCore Москва / Иваново (868.731)", freq_start:868_600_000, freq_stop:868_850_000},
    {id:"meshcore_spb", label:"MeshCore СПб (868.856)", freq_start:868_750_000, freq_stop:869_000_000},
    {id:"meshcore_eu_uk", label:"MeshCore EU/UK Narrow (869.618)", freq_start:869_500_000, freq_stop:869_750_000},
    {id:"meshcore_cz", label:"MeshCore Czechia (869.432)", freq_start:869_300_000, freq_stop:869_550_000},
    {id:"meshcore_us", label:"MeshCore US/Canada (910.525)", freq_start:910_400_000, freq_stop:910_650_000},
    {id:"meshcore_au", label:"MeshCore Australia (915.800)", freq_start:915_650_000, freq_stop:915_950_000},
    {id:"meshcore_au_n", label:"MeshCore Australia Narrow (916.575)", freq_start:916_450_000, freq_stop:916_700_000},
    {id:"meshcore_nz", label:"MeshCore NZ Narrow (917.375)", freq_start:917_250_000, freq_stop:917_500_000},
    {id:"meshcore_br", label:"MeshCore Brazil (923.125)", freq_start:923_000_000, freq_stop:923_250_000},
    {id:"meshcore_vn", label:"MeshCore Vietnam Narrow (920.250)", freq_start:920_100_000, freq_stop:920_400_000},
    {id:"meshcore_eu433", label:"MeshCore EU 433 (433.650)", freq_start:433_500_000, freq_stop:433_800_000},
  ]},
  {group:"Reticulum", items: [
    {id:"reticulum_mow", label:"Reticulum Москва (868.825)", freq_start:868_700_000, freq_stop:868_950_000},
    {id:"reticulum_eu", label:"Reticulum EU typical (867.5–869.6)", freq_start:867_500_000, freq_stop:869_600_000},
    {id:"reticulum_us", label:"RNode US default (914.875)", freq_start:914_700_000, freq_stop:915_050_000},
    {id:"reticulum_ua", label:"Reticulum UA typical (868.300)", freq_start:868_150_000, freq_stop:868_450_000},
    {id:"reticulum_anz", label:"Reticulum AU/NZ local (915–927)", freq_start:915_000_000, freq_stop:927_000_000},
    {id:"reticulum_433", label:"Reticulum 433 typical (433.575)", freq_start:433_450_000, freq_stop:433_700_000},
  ]},
];

const SDR_PRESETS = Object.fromEntries(
  SDR_WF_CATALOG.flatMap(g => g.items)
    .filter(it => it.freq_start != null)
    .map(it => [it.id, {freq_start: it.freq_start, freq_stop: it.freq_stop, label: it.label}])
);

// Packet Detect: published community centers. SF is always all (7–12) on the
// backend; bw_code is what matters for lorarx. Optional scan_* for Scan mode.
const SDR_PKT_SF_ALL = 11;
const SDR_PKT_CATALOG = [
  {group:"Meshtastic", items: [
    {id:"meshtastic_ru_slot2", label:"Meshtastic RU slot2 · МСК/СПб/… (869.075 / BW250)", freq:869_075_000, bw_code:8, scan_start:868_700_000, scan_stop:869_200_000, scan_step:50_000},
    {id:"meshtastic_nsk", label:"Meshtastic Новосибирск slot1 (868.825 / BW250)", freq:868_825_000, bw_code:8, scan_start:868_700_000, scan_stop:869_200_000, scan_step:50_000},
    {id:"meshtastic_ru", label:"Meshtastic RU scan (868.70–869.20 / BW250)", freq:869_075_000, bw_code:8, scan_start:868_700_000, scan_stop:869_200_000, scan_step:50_000},
    {id:"meshtastic_eu868", label:"Meshtastic EU868 (869.525 / BW250)", freq:869_525_000, bw_code:8, scan_start:869_400_000, scan_stop:869_650_000, scan_step:50_000},
    {id:"meshtastic_eu433", label:"Meshtastic EU433 (433.875 / BW250)", freq:433_875_000, bw_code:8, scan_start:433_050_000, scan_stop:434_000_000, scan_step:50_000},
    {id:"meshtastic_us915", label:"Meshtastic US (906.875 / BW250)", freq:906_875_000, bw_code:8, scan_start:902_000_000, scan_stop:928_000_000, scan_step:500_000},
    {id:"meshtastic_anz", label:"Meshtastic ANZ (919.875 / BW250)", freq:919_875_000, bw_code:8, scan_start:915_000_000, scan_stop:928_000_000, scan_step:500_000},
    {id:"meshtastic_nz865", label:"Meshtastic NZ_865 (865.250 / BW250)", freq:865_250_000, bw_code:8, scan_start:864_000_000, scan_stop:868_000_000, scan_step:50_000},
    {id:"meshtastic_ua868", label:"Meshtastic UA_868 (868.300 / BW250)", freq:868_300_000, bw_code:8, scan_start:868_000_000, scan_stop:868_600_000, scan_step:50_000},
    {id:"meshtastic_jp", label:"Meshtastic JP (920.800 / BW250)", freq:920_800_000, bw_code:8, scan_start:920_500_000, scan_stop:923_500_000, scan_step:100_000},
    {id:"meshtastic_kr", label:"Meshtastic KR (921.900 / BW250)", freq:921_900_000, bw_code:8, scan_start:920_000_000, scan_stop:923_000_000, scan_step:100_000},
    {id:"meshtastic_tw", label:"Meshtastic TW/SG (923.200 / BW250)", freq:923_200_000, bw_code:8, scan_start:920_000_000, scan_stop:925_000_000, scan_step:100_000},
    {id:"meshtastic_in", label:"Meshtastic IN (865.0625 / BW250)", freq:865_062_500, bw_code:8, scan_start:865_000_000, scan_stop:867_000_000, scan_step:50_000},
  ]},
  {group:"MeshCore", items: [
    {id:"meshcore_mow", label:"MeshCore Москва / Иваново (868.731 / BW62.5)", freq:868_731_000, bw_code:6, scan_start:868_600_000, scan_stop:868_900_000, scan_step:25_000},
    {id:"meshcore_spb", label:"MeshCore СПб (868.856 / BW62.5)", freq:868_856_000, bw_code:6, scan_start:868_700_000, scan_stop:869_000_000, scan_step:25_000},
    {id:"meshcore_eu_uk", label:"MeshCore EU/UK Narrow (869.618 / BW62.5)", freq:869_618_000, bw_code:6, scan_start:869_400_000, scan_stop:869_650_000, scan_step:25_000},
    {id:"meshcore_eu868", label:"MeshCore EU/UK Narrow (869.618 / BW62.5)", freq:869_618_000, bw_code:6, scan_start:869_400_000, scan_stop:869_650_000, scan_step:25_000},
    {id:"meshcore_cz", label:"MeshCore Czechia (869.432 / BW62.5)", freq:869_432_000, bw_code:6},
    {id:"meshcore_us915", label:"MeshCore US/Canada (910.525 / BW62.5)", freq:910_525_000, bw_code:6},
    {id:"meshcore_us", label:"MeshCore US/Canada (910.525 / BW62.5)", freq:910_525_000, bw_code:6},
    {id:"meshcore_au", label:"MeshCore Australia (915.800 / BW250)", freq:915_800_000, bw_code:8},
    {id:"meshcore_au_n", label:"MeshCore Australia Narrow (916.575 / BW62.5)", freq:916_575_000, bw_code:6},
    {id:"meshcore_nz", label:"MeshCore NZ Narrow (917.375 / BW62.5)", freq:917_375_000, bw_code:6},
    {id:"meshcore_br", label:"MeshCore Brazil (923.125 / BW62.5)", freq:923_125_000, bw_code:6},
    {id:"meshcore_vn", label:"MeshCore Vietnam Narrow (920.250 / BW62.5)", freq:920_250_000, bw_code:6},
    {id:"meshcore_eu433", label:"MeshCore EU 433 Narrow (433.650 / BW62.5)", freq:433_650_000, bw_code:6},
  ]},
  {group:"Reticulum", items: [
    {id:"reticulum_mow", label:"Reticulum Москва (868.825 / BW125)", freq:868_825_000, bw_code:7},
    {id:"reticulum_eu_868", label:"Reticulum EU typical (868.000 / BW125)", freq:868_000_000, bw_code:7, scan_start:867_500_000, scan_stop:869_600_000, scan_step:25_000},
    {id:"reticulum_eu_869525", label:"Reticulum EU alt (869.525 / BW125)", freq:869_525_000, bw_code:7},
    {id:"reticulum_us", label:"RNode US default (914.875 / BW125)", freq:914_875_000, bw_code:7},
    {id:"reticulum_ua", label:"Reticulum UA typical (868.300 / BW125)", freq:868_300_000, bw_code:7},
    {id:"reticulum_433", label:"Reticulum 433 typical (433.575 / BW125)", freq:433_575_000, bw_code:7},
  ]},
];

const _SDR_PROTOCOL_PRESETS_JS = Object.fromEntries(
  SDR_PKT_CATALOG.flatMap(g => g.items).map(it => [it.id, {
    sf: SDR_PKT_SF_ALL, bw_code: it.bw_code, freq: it.freq, label: it.label,
    scan_start: it.scan_start, scan_stop: it.scan_stop, scan_step: it.scan_step,
  }])
);
const SDR_SCAN_RANGES = Object.fromEntries(
  SDR_PKT_CATALOG.flatMap(g => g.items)
    .filter(it => it.scan_start != null)
    .map(it => [it.id, {freq_start: it.scan_start, freq_stop: it.scan_stop, step: it.scan_step || 25_000}])
);

function sdrRebuildWorldPresetSelects(){
  const wf = document.getElementById("sdr-preset");
  if(wf){
    const prev = wf.value;
    const custom = [...wf.options].find(o => o.value === "__custom__");
    const saved = [...wf.querySelectorAll('option[data-saved="1"]')];
    wf.replaceChildren();
    const addOpt = (parent, it) => {
      const o = document.createElement("option");
      o.value = it.id;
      o.textContent = it.labelKey ? (t(it.labelKey) || it.label) : it.label;
      if(it.labelKey) o.setAttribute("data-i18n", it.labelKey);
      parent.appendChild(o);
    };
    SDR_WF_CATALOG.forEach(g => {
      const parent = g.group ? document.createElement("optgroup") : wf;
      if(g.group){ parent.label = g.group; wf.appendChild(parent); }
      g.items.forEach(it => addOpt(parent, it));
    });
    const cust = document.createElement("option");
    cust.value = "__custom__";
    cust.setAttribute("data-i18n", "opt_sdr_preset_custom");
    cust.textContent = t("opt_sdr_preset_custom") || "Custom range…";
    wf.appendChild(cust);
    saved.forEach(o => wf.insertBefore(o, cust));
    if([...wf.options].some(o => o.value === prev)) wf.value = prev;
    else wf.value = "auto";
  }
  const pkt = document.getElementById("sdr-pkt-preset");
  if(pkt){
    const prev = pkt.value;
    pkt.replaceChildren();
    SDR_PKT_CATALOG.forEach(g => {
      // Hide alias duplicates that share the same label as a preferred id
      const seen = new Set();
      const og = document.createElement("optgroup");
      og.label = g.group;
      g.items.forEach(it => {
        if(it.id === "meshcore_eu868" || it.id === "meshcore_us") return; // aliases kept in catalog for start API
        if(seen.has(it.label)) return;
        seen.add(it.label);
        const o = document.createElement("option");
        o.value = it.id;
        o.textContent = it.label;
        og.appendChild(o);
      });
      pkt.appendChild(og);
    });
    const cust = document.createElement("option");
    cust.value = "__custom__";
    cust.setAttribute("data-i18n", "opt_sdr_pkt_custom");
    cust.textContent = t("opt_sdr_pkt_custom") || "Custom…";
    pkt.appendChild(cust);
    if([...pkt.options].some(o => o.value === prev)) pkt.value = prev;
    else pkt.value = "meshtastic_ru_slot2";
  }
}

let _sdrSavedPresets = [];

async function sdrLoadPresets(){
  sdrRebuildWorldPresetSelects();
  try{ _sdrSavedPresets = await fetch(API+"/api/sdr/presets").then(r=>r.json()); }
  catch(e){ _sdrSavedPresets = []; }
  const sel = document.getElementById("sdr-preset");
  if(!sel) return;
  const prevValue = sel.value;
  [...sel.querySelectorAll('option[data-saved="1"]')].forEach(o=>o.remove());
  const customOpt = [...sel.options].find(o=>o.value==="__custom__");
  _sdrSavedPresets.forEach(p=>{
    const opt = document.createElement("option");
    opt.value = "saved:"+p.name;
    opt.textContent = `${p.name} (${(p.freq_start/1e6).toFixed(3)}–${(p.freq_stop/1e6).toFixed(3)})`;
    opt.dataset.saved = "1";
    if(customOpt) sel.insertBefore(opt, customOpt);
    else sel.appendChild(opt);
  });
  if([...sel.options].some(o=>o.value===prevValue)) sel.value = prevValue;
}

function sdrPresetChange(){
  const v = document.getElementById("sdr-preset")?.value || "auto";
  const customEl = document.getElementById("sdr-custom-range");
  const delBtn = document.getElementById("sdr-btn-delete-preset");
  if(customEl) customEl.style.display = v === "__custom__" ? "inline-flex" : "none";
  if(delBtn) delBtn.style.display = v.startsWith("saved:") ? "inline-flex" : "none";
  if(v.startsWith("saved:")){
    const p = _sdrSavedPresets.find(x=>x.name===v.slice(6));
    const gainEl = document.getElementById("sdr-gain");
    if(p && gainEl) gainEl.value = p.gain;
  }
}

function _sdrCurrentRange(){
  const v = document.getElementById("sdr-preset")?.value || "auto";
  if(v === "__custom__"){
    const s = parseFloat(document.getElementById("sdr-custom-start")?.value);
    const e = parseFloat(document.getElementById("sdr-custom-stop")?.value);
    if(!isFinite(s) || !isFinite(e) || e<=s) return null;
    return {freq_start: Math.round(s*1e6), freq_stop: Math.round(e*1e6), label: `${s}–${e} MHz`};
  }
  if(v.startsWith("saved:")){
    const p = _sdrSavedPresets.find(x=>x.name===v.slice(6));
    return p ? {freq_start: p.freq_start, freq_stop: p.freq_stop, label: p.name} : null;
  }
  const preset = SDR_PRESETS[v];
  return preset ? {freq_start: preset.freq_start, freq_stop: preset.freq_stop, label: preset.label} : null;
}

async function sdrSavePreset(){
  const range = _sdrCurrentRange();
  if(!range){ toast(t("txt_sdr_set_range_first"), false); return; }
  const name = prompt(t("txt_sdr_preset_name_prompt"));
  if(!name) return;
  const _gainRaw = parseFloat(document.getElementById("sdr-gain")?.value); const gain = isFinite(_gainRaw) ? _gainRaw : 40;
  try{
    const d = await fetch(API+"/api/sdr/presets", {method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({name, freq_start: range.freq_start, freq_stop: range.freq_stop, gain})}).then(r=>r.json());
    if(d.ok){
      await sdrLoadPresets();
      const sel = document.getElementById("sdr-preset");
      if(sel) sel.value = "saved:"+name;
      sdrPresetChange();
      toast(t("txt_sdr_preset_saved"));
    } else toast(d.error || "Save failed", false);
  }catch(e){ toast("Save failed", false); }
}

async function sdrDeletePreset(){
  const v = document.getElementById("sdr-preset")?.value || "";
  if(!v.startsWith("saved:")) return;
  const name = v.slice(6);
  if(!(await uiConfirm({title:t("txt_confirm_title"), body:t("txt_sdr_confirm_delete_preset").replace("{name}", name), danger:true}))) return;
  try{ await fetch(API+"/api/sdr/presets/"+encodeURIComponent(name), {method:"DELETE"}); }catch(e){}
  await sdrLoadPresets();
  const sel = document.getElementById("sdr-preset");
  if(sel) sel.value = "auto";
  sdrPresetChange();
}

async function sdrWaterfallStart(){
  const gainEl = document.getElementById("sdr-gain");
  const gain = parseFloat(gainEl?.value) || 40;
  const preset = _sdrCurrentRange();
  const btn = document.getElementById("sdr-btn-start");
  if(btn) btn.disabled = true;
  try{
    const body = {gain};
    if(preset){ body.freq_start = preset.freq_start; body.freq_stop = preset.freq_stop; body.label = preset.label; }
    const d = await fetch(API+"/api/sdr/start", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)}).then(r=>r.json());
    if(!d.ok) toast(d.error || "SDR start failed", false);
    _sdrWaterfallRows = [];
    _sdrLastSeq = 0;
  }catch(e){ toast("SDR start failed", false); }
  if(btn) btn.disabled = false;
  sdrWaterfallRefreshStatus();
}

function sdrWaterfallClearDisplay(){
  _sdrWaterfallRows = [];
  _sdrLastSeq = 0;
  _sdrGeom = null;
  ["sdr-waterfall","sdr-linechart"].forEach(id=>{
    const c = document.getElementById(id);
    if(c){ const ctx = c.getContext("2d"); ctx.clearRect(0,0,c.width,c.height); }
  });
  const freqLoEl = document.getElementById("sdr-freq-lo");
  const freqHiEl = document.getElementById("sdr-freq-hi");
  const peakEl = document.getElementById("sdr-peak");
  const hoverEl = document.getElementById("sdr-hover");
  if(freqLoEl) freqLoEl.textContent = "—";
  if(freqHiEl) freqHiEl.textContent = "—";
  if(peakEl) peakEl.textContent = "";
  if(hoverEl) hoverEl.textContent = hoverEl.dataset.hint || "";
}

async function sdrWaterfallStop(){
  try{ await fetch(API+"/api/sdr/stop", {method:"POST"}); }catch(e){}
  sdrWaterfallClearDisplay();
  sdrWaterfallRefreshStatus();
}

async function sdrWaterfallPoll(){
  if(!document.getElementById("panel-sdr")?.classList.contains("active")) return;
  if((document.getElementById("sdr-mode")?.value || "waterfall") !== "waterfall") return;
  try{
    const d = await fetch(API+"/api/sdr/spectrum?n=90").then(r=>r.json());
    sdrWaterfallRefreshStatus();
    const hist = d.history || [];
    if(!hist.length){
      // Empty on the backend (freshly stopped, or a page load that caught
      // a stopped/never-started state) — don't leave a stale frame parked
      // on screen implying it's still live.
      if(_sdrWaterfallRows.length) sdrWaterfallClearDisplay();
      return;
    }
    const newRows = hist.filter(r => r.seq > _sdrLastSeq);
    if(newRows.length){
      _sdrLastSeq = hist[hist.length-1].seq;
      _sdrWaterfallRows.push(...newRows);
      if(_sdrWaterfallRows.length > 90) _sdrWaterfallRows = _sdrWaterfallRows.slice(-90);
      sdrDraw();
    }
  }catch(e){}
}

// --- Packet Detect mode (rtl_sdr | lorarx) ---
// Metadata only, same as the backend: never reads or shows packet payload
// content, just that a LoRa frame matching these PHY parameters was heard.
const SDR_BW_LABELS = {0:"7.8k",1:"10.4k",2:"15.6k",3:"20.8k",4:"31.25k",5:"41.7k",6:"62.5k",7:"125k",8:"250k",9:"500k"};
function _sdrBwLabel(code){ return SDR_BW_LABELS[code] ?? code; }

function sdrPktPresetChange(){
  const v = document.getElementById("sdr-pkt-preset")?.value;
  const customEl = document.getElementById("sdr-pkt-custom");
  if(customEl) customEl.style.display = v === "__custom__" ? "inline-flex" : "none";
  const scanEl = document.getElementById("sdr-pkt-scan");
  if(scanEl && scanEl.checked && v !== "__custom__" && !SDR_SCAN_RANGES[v]){
    scanEl.checked = false;
  }
  _sdrPktSyncScanUI();
}

function sdrPktScanToggle(){
  _sdrPktSyncScanUI();
}

function _sdrPktSyncScanUI(){
  const isCustom = document.getElementById("sdr-pkt-preset")?.value === "__custom__";
  const isScan = document.getElementById("sdr-pkt-scan")?.checked;
  const toWrap = document.getElementById("sdr-pkt-freq-to-wrap");
  if(toWrap) toWrap.style.display = (isCustom && isScan) ? "inline-flex" : "none";
}

function _sdrPktCurrentProfile(){
  const v = document.getElementById("sdr-pkt-preset")?.value;
  const scanning = !!document.getElementById("sdr-pkt-scan")?.checked;
  if(v === "__custom__"){
    const freq = parseFloat(document.getElementById("sdr-pkt-freq")?.value);
    const bw_code = parseInt(document.getElementById("sdr-pkt-bw")?.value, 10);
    if(!isFinite(freq) || !isFinite(bw_code)) return null;
    if(scanning){
      const freqTo = parseFloat(document.getElementById("sdr-pkt-freq-to")?.value);
      if(!isFinite(freqTo) || freqTo<=freq) return null;
      return {scan:true, freq_start: Math.round(freq*1e6), freq_stop: Math.round(freqTo*1e6),
              step: 25_000, sf: SDR_PKT_SF_ALL, bw_code, label: `${freq}–${freqTo} MHz`};
    }
    return {freq: Math.round(freq*1e6), sf: SDR_PKT_SF_ALL, bw_code, label: `${freq} MHz`};
  }
  if(!v) return null;
  const preset = _SDR_PROTOCOL_PRESETS_JS[v];
  if(!preset) return null;
  if(scanning){
    const range = SDR_SCAN_RANGES[v];
    if(!range) return null;
    return {scan:true, freq_start: range.freq_start, freq_stop: range.freq_stop, step: range.step,
            sf: SDR_PKT_SF_ALL, bw_code: preset.bw_code, label: preset.label + " (scan)"};
  }
  // Explicit freq/bw so the backend does not need every world key hard-coded.
  return {freq: preset.freq, sf: SDR_PKT_SF_ALL, bw_code: preset.bw_code, label: preset.label};
}

async function sdrPktRefreshStatus(){
  try{
    const d = await fetch(API+"/api/sdr/packets").then(r=>r.json());
    const notInstalled = document.getElementById("sdr-pkt-not-installed");
    if(notInstalled) notInstalled.style.display = d.installed ? "none" : "block";
    sdrPaintReceiverBadge(d);
    const btnStart = document.getElementById("sdr-btn-start");
    const btnStop = document.getElementById("sdr-btn-stop");
    if(btnStart) btnStart.style.display = d.running ? "none" : "inline-flex";
    if(btnStop) btnStop.style.display = d.running ? "inline-flex" : "none";
    const meta = d.meta || {};
    const bandEl = document.getElementById("sdr-band-label");
    if(bandEl) bandEl.textContent = meta.label || "";
    const st = document.getElementById("sdr-status");
    if(st){
      if(d.error){ st.textContent = "Error: "+d.error; st.style.color = "var(--rd)"; }
      else if(d.scanning){
        const cur = meta.current_freq ? (meta.current_freq/1e6).toFixed(3) : "?";
        st.textContent = `${t("txt_sdr_scanning")} ${(meta.current_index??0)+1}/${meta.n_freqs??"?"} — ${cur} MHz, ${t("txt_sdr_all_sf")} BW${_sdrBwLabel(meta.bw_code)}, gain ${meta.gain ?? "?"} dB`;
        st.style.color = "var(--teal)";
      }
      else if(d.running){ st.textContent = `Listening — ${t("txt_sdr_all_sf")} BW${_sdrBwLabel(meta.bw_code)} @ ${meta.freq?(meta.freq/1e6).toFixed(3):"?"} MHz, gain ${meta.gain ?? "?"} dB`; st.style.color = "var(--teal)"; }
      else if(d.receiver && !d.receiver.connected){ st.textContent = t("txt_sdr_rx_missing_hint"); st.style.color = "var(--am)"; }
      else { st.textContent = "Stopped"; st.style.color = "var(--mu)"; }
    }
    const countEl = document.getElementById("sdr-pkt-count");
    if(countEl) countEl.textContent = `${(d.packets||[]).length} ${t("txt_sdr_pkt_recent")}`;
  }catch(e){}
}

async function sdrPktStart(){
  const _gainRaw = parseFloat(document.getElementById("sdr-gain")?.value); const gain = isFinite(_gainRaw) ? _gainRaw : 40;
  const profile = _sdrPktCurrentProfile();
  if(!profile){ toast(t("txt_sdr_set_range_first"), false); return; }
  const btn = document.getElementById("sdr-btn-start");
  if(btn) btn.disabled = true;
  try{
    const isScan = profile.scan;
    const endpoint = isScan ? "/api/sdr/scan/start" : "/api/sdr/packets/start";
    const body = Object.assign({gain}, profile);
    delete body.scan;
    const d = await fetch(API+endpoint, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)}).then(r=>r.json());
    if(!d.ok) toast(d.error || "Packet Detect start failed", false);
  }catch(e){ toast("Packet Detect start failed", false); }
  if(btn) btn.disabled = false;
  sdrPktRefreshStatus();
}

async function sdrPktStop(){
  try{
    await fetch(API+"/api/sdr/scan/stop", {method:"POST"});
    await fetch(API+"/api/sdr/packets/stop", {method:"POST"});
  }catch(e){}
  sdrPktRefreshStatus();
}

async function sdrPktClear(){
  try{ await fetch(API+"/api/sdr/packets/clear", {method:"POST"}); }catch(e){}
  sdrPktPoll();
}

function _sdrPktRenderLog(packets){
  const logEl = document.getElementById("sdr-pkt-log");
  if(!logEl) return;
  if(!packets.length){
    logEl.innerHTML = `<span style="color:var(--mu)">${t("txt_sdr_pkt_empty")}</span>`;
    return;
  }
  logEl.innerHTML = packets.map(p=>{
    const time = new Date(p.ts*1000).toLocaleTimeString();
    const bw = (typeof p.bw === "number") ? p.bw.toFixed(0)+"k" : "?";
    const crcOk = p.crc === 1 || p.crc === true;
    const crcColor = crcOk ? "var(--gr)" : "var(--rd)";
    const freq = p.freq ? (p.freq/1e6).toFixed(3)+" MHz" : "";
    return `<div style="padding:3px 0;border-bottom:1px solid var(--bd)">
      <span style="color:var(--mu)">${time}</span>
      ${freq ? `<span style="color:var(--sky)">${freq}</span>` : ""}
      <span style="color:var(--teal)">SF${p.sf ?? "?"}</span> BW${bw}
      <span style="color:var(--mu)">lev</span> ${p.level ?? "?"}dB
      <span style="color:var(--mu)">snr</span> ${p.snr ?? "?"}dB
      <span style="color:${crcColor}">${crcOk ? "CRC ok" : "CRC fail"}</span>
    </div>`;
  }).join("");
}

async function sdrPktPoll(){
  if(!document.getElementById("panel-sdr")?.classList.contains("active")) return;
  if((document.getElementById("sdr-mode")?.value || "waterfall") !== "packets") return;
  try{
    const d = await fetch(API+"/api/sdr/packets").then(r=>r.json());
    sdrPktRefreshStatus();
    _sdrPktRenderLog(d.packets || []);
  }catch(e){}
}

function _sdrColorRGB(db, lo, hi){
  let t = (db-lo)/(hi-lo);
  t = Math.max(0, Math.min(1, t));
  // Soft perceptual lift so quiet floor stays navy and mid peaks read cyan sooner
  t = Math.pow(t, 0.85);
  // Noema dash palette: deep navy → cyan → ice (one hue, brightness = signal)
  const stops = [
    [6, 10, 26],       // --bg
    [8, 28, 52],       // deep wash
    [18, 72, 112],     // teal depth
    [0, 174, 255],     // --bl
    [56, 189, 248],    // --gr
    [92, 203, 250],    // --teal
    [169, 220, 240],   // --am
    [234, 249, 255],   // ice peak
  ];
  const seg = t*(stops.length-1);
  const i = Math.min(stops.length-2, Math.floor(seg));
  const f = seg-i;
  const a=stops[i], b=stops[i+1];
  return [
    Math.round(a[0]+(b[0]-a[0])*f),
    Math.round(a[1]+(b[1]-a[1])*f),
    Math.round(a[2]+(b[2]-a[2])*f),
  ];
}
function _sdrColor(db, lo, hi){
  const [r,g,b] = _sdrColorRGB(db, lo, hi);
  return `rgb(${r},${g},${b})`;
}

// Color scale adapts to whatever dynamic range is actually present in the
// buffered sweeps — a fixed absolute dBm scale looked all-red or all-black
// depending on gain/receiver noise floor, burying real signal contrast.
function _sdrRange(rows){
  let min=Infinity, max=-Infinity;
  for(const row of rows){
    for(const v of row.bins){
      if(v<min) min=v;
      if(v>max) max=v;
    }
  }
  if(!isFinite(min) || !isFinite(max) || (max-min)<3){
    // Degenerate case: almost everything is at/near its own floor (rel≈0),
    // which is the GOOD outcome, not missing data. This function is fed
    // floor-relative dB (bins_rel), not absolute dBm, so "at floor" always
    // means ≈0 regardless of gain or RF environment — a fixed small window
    // around 0 keeps that reading dark/quiet instead of the old mid±spread
    // fallback (built for absolute dBm, where "mid" could be -60) dragging
    // a near-zero relative value into the hot end of the scale.
    return {lo: -1, hi: 6};
  }
  const pad = (max-min)*0.05;
  return {lo: min-pad, hi: max+pad};
}

let _sdrGeom = null;  // last-drawn waterfall geometry, reused by the hover readout
let _sdrOffscreen = null;  // native-resolution buffer, scaled+smoothed onto the visible canvas

function sdrDraw(){
  const wCanvas = document.getElementById("sdr-waterfall");
  const lCanvas = document.getElementById("sdr-linechart");
  if(!wCanvas || !_sdrWaterfallRows.length) return;
  const rows = _sdrWaterfallRows;
  // bins_rel (floor-subtracted) drives color/peak-detection — a persistent
  // artifact (e.g. the RTL-SDR's own DC spike) reads ~0 there regardless of
  // its absolute dBm, while real transient activity still stands out.
  const relRows = rows.map(r => ({...r, bins: r.bins_rel || r.bins}));
  const nBins = Math.max(...rows.map(r=>r.bins.length));
  if(!nBins) return;

  const {lo, hi} = _sdrRange(relRows);
  const dpr = window.devicePixelRatio || 1;
  const rectW = wCanvas.clientWidth, rectH = wCanvas.clientHeight;
  const last = rows[rows.length-1];
  const visibleMarkers = SDR_REF_MARKERS.filter(m => m.freq >= last.freq_start && m.freq <= last.freq_stop);
  if(rectW && rectH){
    if(wCanvas.width !== Math.round(rectW*dpr) || wCanvas.height !== Math.round(rectH*dpr)){
      wCanvas.width = Math.round(rectW*dpr); wCanvas.height = Math.round(rectH*dpr);
    }
    const wctx = wCanvas.getContext("2d");
    wctx.setTransform(dpr,0,0,dpr,0,0);
    wctx.clearRect(0,0,rectW,rectH);
    const rowH = rectH/rows.length;
    // Render at native (bin × sweep) resolution into an offscreen canvas,
    // then let the browser's own image scaling smooth it up to display
    // size — cheaper and smoother than hand-rolled interpolation, and it's
    // how a real waterfall reads: interpolated, not hard rectangular cells.
    if(!_sdrOffscreen){ _sdrOffscreen = document.createElement("canvas"); }
    if(_sdrOffscreen.width !== nBins || _sdrOffscreen.height !== rows.length){
      _sdrOffscreen.width = nBins; _sdrOffscreen.height = rows.length;
    }
    const octx = _sdrOffscreen.getContext("2d");
    const img = octx.createImageData(nBins, rows.length);
    rows.forEach((row,ri)=>{
      const relBins = row.bins_rel || row.bins;
      const destRow = rows.length-1-ri;  // newest row at the bottom
      for(let bi=0; bi<nBins; bi++){
        const srcBi = row.bins.length===nBins ? bi : Math.min(row.bins.length-1, Math.floor(bi*row.bins.length/nBins));
        const [r,g,b] = _sdrColorRGB(relBins[srcBi], lo, hi);
        const idx = (destRow*nBins+bi)*4;
        img.data[idx]=r; img.data[idx+1]=g; img.data[idx+2]=b; img.data[idx+3]=255;
      }
    });
    octx.putImageData(img, 0, 0);
    wctx.imageSmoothingEnabled = true;
    wctx.imageSmoothingQuality = "high";
    wctx.drawImage(_sdrOffscreen, 0, 0, nBins, rows.length, 0, 0, rectW, rectH);
    visibleMarkers.forEach(m=>{
      const x = ((m.freq-last.freq_start)/(last.freq_stop-last.freq_start))*rectW;
      wctx.strokeStyle = "rgba(92,203,250,.45)";
      wctx.lineWidth = 1;
      wctx.setLineDash([3,3]);
      wctx.beginPath(); wctx.moveTo(x,0); wctx.lineTo(x,rectH); wctx.stroke();
      wctx.setLineDash([]);
    });
    // soft top/bottom vignette so the canvas sits in the Noema frame
    const vig = wctx.createLinearGradient(0,0,0,rectH);
    vig.addColorStop(0, "rgba(6,10,26,.35)");
    vig.addColorStop(0.08, "rgba(6,10,26,0)");
    vig.addColorStop(0.92, "rgba(6,10,26,0)");
    vig.addColorStop(1, "rgba(6,10,26,.4)");
    wctx.fillStyle = vig;
    wctx.fillRect(0,0,rectW,rectH);
    _sdrGeom = {rectW, rectH, rows, nBins, rowH};
  }

  if(lCanvas){
    const rectW2 = lCanvas.clientWidth, rectH2 = lCanvas.clientHeight;
    if(rectW2 && rectH2){
      if(lCanvas.width !== Math.round(rectW2*dpr) || lCanvas.height !== Math.round(rectH2*dpr)){
        lCanvas.width = Math.round(rectW2*dpr); lCanvas.height = Math.round(rectH2*dpr);
      }
      const lctx = lCanvas.getContext("2d");
      lctx.setTransform(dpr,0,0,dpr,0,0);
      lctx.clearRect(0,0,rectW2,rectH2);
      // subtle grid in Noema cyan
      lctx.strokeStyle = "rgba(61,173,220,.10)";
      lctx.lineWidth = 1;
      for(let g=1; g<4; g++){
        const gy = (rectH2/4)*g;
        lctx.beginPath(); lctx.moveTo(0,gy); lctx.lineTo(rectW2,gy); lctx.stroke();
      }
      const bins = last.bins;
      const relBins = last.bins_rel || last.bins;
      const pts = [];
      let peakRel=-1e9, peakIdx=0;
      relBins.forEach((rv,i)=>{
        if(rv>peakRel){ peakRel=rv; peakIdx=i; }
        const x = bins.length>1 ? (i/(bins.length-1))*rectW2 : 0;
        const tt = Math.max(0,Math.min(1,(rv-lo)/(hi-lo)));
        const y = rectH2 - tt*rectH2;
        pts.push([x,y]);
      });
      if(pts.length){
        const fill = lctx.createLinearGradient(0,0,0,rectH2);
        fill.addColorStop(0, "rgba(61,173,220,.35)");
        fill.addColorStop(0.55, "rgba(0,174,255,.12)");
        fill.addColorStop(1, "rgba(6,10,26,0)");
        lctx.beginPath();
        lctx.moveTo(pts[0][0], rectH2);
        pts.forEach(([x,y],i)=>{ if(i===0) lctx.lineTo(x,y); else lctx.lineTo(x,y); });
        lctx.lineTo(pts[pts.length-1][0], rectH2);
        lctx.closePath();
        lctx.fillStyle = fill;
        lctx.fill();
        lctx.beginPath();
        pts.forEach(([x,y],i)=>{ if(i===0) lctx.moveTo(x,y); else lctx.lineTo(x,y); });
        lctx.strokeStyle = "rgba(92,203,250,.35)";
        lctx.lineWidth = 3.2;
        lctx.stroke();
        lctx.strokeStyle = "#5ccbfa";
        lctx.lineWidth = 1.4;
        lctx.stroke();
        // peak marker
        const [px,py] = pts[peakIdx] || pts[0];
        lctx.beginPath();
        lctx.arc(px, py, 3.2, 0, Math.PI*2);
        lctx.fillStyle = "#eaf9ff";
        lctx.fill();
        lctx.strokeStyle = "rgba(61,173,220,.9)";
        lctx.lineWidth = 1;
        lctx.stroke();
      }

      visibleMarkers.forEach(m=>{
        const x = ((m.freq-last.freq_start)/(last.freq_stop-last.freq_start))*rectW2;
        lctx.strokeStyle = "rgba(92,203,250,.55)";
        lctx.lineWidth = 1;
        lctx.setLineDash([3,3]);
        lctx.beginPath(); lctx.moveTo(x,0); lctx.lineTo(x,rectH2); lctx.stroke();
        lctx.setLineDash([]);
        lctx.fillStyle = "rgba(207,232,245,.92)";
        lctx.font = "9px monospace";
        const label = m.label || t(m.labelKey);
        const labelW = lctx.measureText(label).width;
        const overflowsRight = x + 4 + labelW > rectW2;
        lctx.textAlign = overflowsRight ? "right" : "left";
        lctx.fillText(label, x + (overflowsRight ? -4 : 4), 9);
      });

      const freqLoEl = document.getElementById("sdr-freq-lo");
      const freqHiEl = document.getElementById("sdr-freq-hi");
      const peakEl = document.getElementById("sdr-peak");
      if(freqLoEl) freqLoEl.textContent = (last.freq_start/1e6).toFixed(3)+" MHz";
      if(freqHiEl) freqHiEl.textContent = (last.freq_stop/1e6).toFixed(3)+" MHz";
      if(peakEl && bins.length>1){
        const peakFreq = last.freq_start + (peakIdx/(bins.length-1))*(last.freq_stop-last.freq_start);
        peakEl.textContent = `peak ${(peakFreq/1e6).toFixed(4)} MHz · ${bins[peakIdx].toFixed(1)} dBm (+${peakRel.toFixed(1)} above floor)`;
      }
    }
  }
}

function _sdrInitHover(){
  const wCanvas = document.getElementById("sdr-waterfall");
  const hoverEl = document.getElementById("sdr-hover");
  if(!wCanvas || wCanvas._sdrHoverBound) return;
  wCanvas._sdrHoverBound = true;
  wCanvas.addEventListener("mousemove", (ev)=>{
    if(!_sdrGeom || !hoverEl) return;
    const rect = wCanvas.getBoundingClientRect();
    const x = ev.clientX - rect.left, y = ev.clientY - rect.top;
    const {rectW, rectH, rows, rowH} = _sdrGeom;
    if(x<0 || x>rectW || y<0 || y>rectH) return;
    const ri = Math.min(rows.length-1, Math.max(0, rows.length-1-Math.floor(y/rowH)));
    const row = rows[ri];
    const bins = row.bins;
    const bi = Math.min(bins.length-1, Math.max(0, Math.floor((x/rectW)*bins.length)));
    const freq = row.freq_start + (bi/(bins.length-1))*(row.freq_stop-row.freq_start);
    const ageS = Math.max(0, Math.round((Date.now()/1000) - row.ts));
    const rel = (row.bins_rel || row.bins)[bi];
    hoverEl.textContent = `${(freq/1e6).toFixed(4)} MHz · ${bins[bi].toFixed(1)} dBm (+${rel.toFixed(1)} above floor) · ${ageS}s ago`;
  });
  wCanvas.addEventListener("mouseleave", ()=>{
    if(hoverEl) hoverEl.textContent = hoverEl.dataset.hint || "";
  });
  if(hoverEl) hoverEl.dataset.hint = hoverEl.textContent;
}

// RNODE PANEL
let rnodeChartAirtime = null;
let rnodeChartNoise = null;
let rnodeChartRssi = null;
let rnodeChartSnr = null;

async function loadRnodePanel(){
  try{
    const r = await fetch(API+"/api/rnstatus?_="+Date.now());
    const d = await r.json();
    const ifaces = d.interfaces||[];
    const rnodes = ifaces.filter(i=>i.name&&i.name.includes("RNode"));

    const statusEl = document.getElementById("rnode-status");
    const metricsEl = document.getElementById("rnode-metrics");
    if(!statusEl||!metricsEl) return;

    if(!rnodes.length){
      statusEl.innerHTML = '<div style="color:var(--mu);font-size:13px">RNode not connected or not configured in ~/.reticulum/config</div>';
      metricsEl.replaceChildren();
      return;
    }

    // Render tabs
    statusEl.innerHTML = `
      <div style="display:flex;gap:4px;flex-wrap:wrap;margin-bottom:12px" id="rnode-tabs">
        ${rnodes.map((rnode,i) => {
          const f = rnode.fields||{};
          const isUp = (f["Status"]||"").startsWith("Up");
          return `<button class="sys-btn${i===0?' teal':''}" onclick="selectRnode(${i})" id="rnode-tab-${i}">
            <span style="width:8px;height:8px;border-radius:50%;background:${isUp?"#4aabde":"#eaf9ff"};display:inline-block;margin-right:6px"></span>
            ${esc(rnode.name.replace("RNodeInterface[","").replace("]",""))}
          </button>`;
        }).join("")}
      </div>
      <div id="rnode-selected-name" style="font-size:13px;font-weight:700;color:var(--tx);margin-bottom:8px"></div>
    `;

    window._rnodes = rnodes;
    selectRnode(0);

  }catch(e){}
}

function selectRnode(idx){
  const rnodes = window._rnodes||[];
  if(!rnodes[idx]) return;

  // Update tabs
  rnodes.forEach((_,i) => {
    const tab = document.getElementById("rnode-tab-"+i);
    if(tab) tab.className = "sys-btn"+(i===idx?" teal":"");
  });

  const rnode = rnodes[idx];
  const f = rnode.fields||{};
  const isUp = (f["Status"]||"").startsWith("Up");

  // Name + status + metrics all in one row — set via metricsEl after building bars
  const nameEl = document.getElementById("rnode-selected-name");
  if(nameEl) nameEl.style.display = "none"; // hidden — we render inline with metrics

  const metricsEl = document.getElementById("rnode-metrics");
  const metrics = [
    f["Mode"]       && {icon:"⚙",  label:"Mode",       value: f["Mode"]},
  ].filter(Boolean);

  // Build CPU temp and Battery bars
  const cpuTempVal = f["CPU temp"] ? parseFloat(f["CPU temp"]) : null;
  const batteryVal = (() => {
    const s = f["Battery"] || "";
    const m = s.match(/(\d+\.?\d*)/);
    return m ? parseFloat(m[1]) : null;
  })();
  const batteryStr = f["Battery"] || "";
  const isCharging = batteryStr.toLowerCase().includes("charg");

  const extraBars = [];
  if(cpuTempVal !== null) {
    const pct = Math.min(cpuTempVal / 120 * 100, 100);
    const col = cpuTempVal >= 70 ? "#eaf9ff" : cpuTempVal >= 55 ? "#a9dcf0" : "#1074b9";
    extraBars.push(`<div class="rnode-chip" style="background:var(--s2);border:1px solid var(--bd);border-radius:10px;padding:5px 10px;display:flex;flex-direction:column;justify-content:center;min-width:130px">
      <div style="display:flex;align-items:center;gap:5px;margin-bottom:3px">
        <span style="font-size:11px">🌡</span>
        <span style="font-size:9px;color:var(--mu);letter-spacing:.07em;text-transform:uppercase">CPU Temp</span>
        <span style="font-size:11px;font-weight:700;color:${col};margin-left:auto">${cpuTempVal}°C</span>
      </div>
      <div style="height:3px;background:var(--bd);border-radius:2px"><div style="height:100%;width:${pct}%;background:${col};border-radius:2px;transition:width .4s"></div></div>
    </div>`);
  }
  if(batteryVal !== null) {
    const col = batteryVal <= 20 ? "#eaf9ff" : batteryVal <= 40 ? "#a9dcf0" : "#1074b9";
    const icon = isCharging ? "🔌" : "🔋";
    extraBars.push(`<div class="rnode-chip" style="background:var(--s2);border:1px solid var(--bd);border-radius:10px;padding:5px 10px;display:flex;flex-direction:column;justify-content:center;min-width:130px">
      <div style="display:flex;align-items:center;gap:5px;margin-bottom:3px">
        <span style="font-size:11px">${icon}</span>
        <span style="font-size:9px;color:var(--mu);letter-spacing:.07em;text-transform:uppercase">Battery</span>
        <span style="font-size:11px;font-weight:700;color:${col};margin-left:auto">${batteryVal}%</span>
      </div>
      <div style="height:3px;background:var(--bd);border-radius:2px"><div style="height:100%;width:${batteryVal}%;background:${col};border-radius:2px;transition:width .4s"></div></div>
    </div>`);
  }

  if(metricsEl) metricsEl.innerHTML =
    `<div class="rnode-chip" style="display:flex;align-items:center;gap:6px;padding:5px 10px;background:var(--s2);border:1px solid var(--bd);border-radius:10px;flex-shrink:0">
      <div style="width:8px;height:8px;border-radius:50%;background:${isUp?"#4aabde":"#eaf9ff"};flex-shrink:0"></div>
      <span style="font-size:12px;font-weight:700;color:var(--tx);white-space:nowrap">${esc(rnode.name.replace("RNodeInterface[","").replace("]",""))}</span>
      <span style="font-size:10px;color:${isUp?"var(--gr)":"var(--rd)"}">${isUp?"online":"offline"}</span>
    </div>` +
    metrics.map(m=>`
    <div class="rnode-chip" style="background:var(--s2);border:1px solid var(--bd);border-radius:10px;padding:5px 10px;display:flex;flex-direction:column;justify-content:center;min-width:100px">
      <div style="display:flex;align-items:center;gap:5px;margin-bottom:3px">
        <span style="font-size:11px">${m.icon}</span>
        <span style="font-size:9px;color:var(--mu);letter-spacing:.07em;text-transform:uppercase">${esc(m.label)}</span>
        <span style="font-size:11px;font-weight:700;color:var(--teal);margin-left:auto">${esc(m.value)}</span>
      </div>
      <div style="height:3px;background:var(--bd);border-radius:2px"></div>
    </div>`).join("") + extraBars.join("");

  // Update chart overlays with current values
  const _setVal = (id, val) => { const el = document.getElementById(id); if(el) el.textContent = val || "—"; };
  _setVal("rnode-val-airtime", f["Airtime"] ? f["Airtime"].split(",")[0] : null);
  _setVal("rnode-val-noise",   f["Noise Fl."] && f["Noise Fl."] !== "Unknown" ? f["Noise Fl."] : null);

  loadRnodeCharts(rnode.name);
}

async function loadRnodeCharts(rnodeName){
  try{
    const url = rnodeName ? API+"/api/rnode/history?iface="+encodeURIComponent(rnodeName) : API+"/api/rnode/history";
    const r = await fetch(url);
    const data = await r.json();
    if(!data.length) return;

    const labels = data.map(d=>{
      const dt = new Date(d.ts*1000);
      return dt.getHours()+":"+String(dt.getMinutes()).padStart(2,"0");
    });
    const airtime = data.map(d=>d.airtime||0);
    const noise = data.map(d=>d.noise||0);
    // rssi/snr only update when the RNode has actually received a packet —
    // null means "no packet yet at this sample", plotted as a gap, not zero
    const rssi = data.map(d=>d.rssi===null||d.rssi===undefined?null:d.rssi);
    const snr = data.map(d=>d.snr===null||d.snr===undefined?null:d.snr);

    const ctxA = document.getElementById("rnode-chart-airtime");
    const ctxN = document.getElementById("rnode-chart-noise");
    if(!ctxA||!ctxN) return;

    if(rnodeChartAirtime) rnodeChartAirtime.destroy();
    if(rnodeChartNoise) rnodeChartNoise.destroy();
    if(rnodeChartRssi) rnodeChartRssi.destroy();
    if(rnodeChartSnr) rnodeChartSnr.destroy();

    const chartOpts = (color) => ({
      type:"line",
      options:{
        responsive:true,maintainAspectRatio:false,
        animation:false,
        spanGaps:false,
        plugins:{legend:{display:false}},
        scales:{
          x:{ticks:{color:cssVar("--mu"),font:{size:9},maxTicksLimit:8},grid:{color:cssVar("--chart-grid")}},
          y:{ticks:{color:cssVar("--mu"),font:{size:9}},grid:{color:cssVar("--chart-grid")}}
        }
      }
    });

    rnodeChartAirtime = new Chart(ctxA, {
      ...chartOpts(cssVar("--bl")),
      data:{labels, datasets:[{data:airtime,borderColor:cssVar("--bl"),backgroundColor:cssVar("--bl")+"20",borderWidth:1.5,pointRadius:0,fill:true,tension:.3}]}
    });
    rnodeChartNoise = new Chart(ctxN, {
      ...chartOpts(cssVar("--purple")),
      data:{labels, datasets:[{data:noise,borderColor:cssVar("--purple"),backgroundColor:cssVar("--purple")+"20",borderWidth:1.5,pointRadius:0,fill:true,tension:.3}]}
    });

    const ctxR = document.getElementById("rnode-chart-rssi");
    const ctxS = document.getElementById("rnode-chart-snr");
    if(ctxR) rnodeChartRssi = new Chart(ctxR, {
      ...chartOpts(cssVar("--gr")),
      data:{labels, datasets:[{data:rssi,borderColor:cssVar("--gr"),backgroundColor:cssVar("--gr")+"20",borderWidth:1.5,pointRadius:0,fill:true,tension:.3}]}
    });
    if(ctxS) rnodeChartSnr = new Chart(ctxS, {
      ...chartOpts(cssVar("--am")),
      data:{labels, datasets:[{data:snr,borderColor:cssVar("--am"),backgroundColor:cssVar("--am")+"20",borderWidth:1.5,pointRadius:0,fill:true,tension:.3}]}
    });

    // Update RSSI/SNR overlays with last non-null value
    const lastRssi = rssi.findLast(v => v !== null);
    const lastSnr  = snr.findLast(v => v !== null);
    const _sv = (id, val, unit) => { const el=document.getElementById(id); if(el) el.textContent = val!=null ? val+unit : "—"; };
    _sv("rnode-val-rssi", lastRssi, " dBm");
    _sv("rnode-val-snr",  lastSnr,  " dB");

    // Extra charts: battery, ch_load, rate, cpu_temp
    const _extraChart = (key, wrapId, canvasId, valId, color, unit, fmtFn, alwaysShow, labelCb) => {
      const vals = data.map(d => d[key] != null ? d[key] : null);
      const hasData = vals.some(v => v !== null);
      const wrap = document.getElementById(wrapId);
      if(!wrap) return;
      wrap.style.display = (alwaysShow || hasData) ? "flex" : "none";
      if(!hasData) return;
      const ctx = document.getElementById(canvasId);
      if(!ctx) return;
      if(ctx._chart) { ctx._chart.destroy(); ctx._chart = null; }
      ctx._chart = new Chart(ctx, {
        type:"line",
        options:{responsive:true,maintainAspectRatio:false,animation:false,spanGaps:false,
          plugins:{legend:{display:false}},
          scales:{
            x:{ticks:{color:cssVar("--mu"),font:{size:9},maxTicksLimit:8},grid:{color:cssVar("--chart-grid")}},
            y:{ticks:{color:cssVar("--mu"),font:{size:9}},grid:{color:cssVar("--chart-grid")}}
          }},
        data:{labels, datasets:[{data:vals,borderColor:color,backgroundColor:color+"20",borderWidth:1.5,pointRadius:0,fill:true,tension:.3}]}
      });
      if(labelCb) {
        labelCb(data);
      } else {
        const lastVal = vals.findLast(v => v !== null);
        const el = document.getElementById(valId);
        if(el) el.textContent = lastVal != null ? (fmtFn ? fmtFn(lastVal) : lastVal+unit) : "—";
      }
    };

    _extraChart("ch_load",  "rnode-chart-chload-wrap",   "rnode-chart-chload",   "rnode-val-chload",   cssVar("--sky"),  "%",    v => v.toFixed(1)+"%", false);
    _extraChart("rate",     "rnode-chart-rate-wrap",     "rnode-chart-rate",     "rnode-val-rate",     cssVar("--am"),   "",     v => v >= 1000 ? (v/1000).toFixed(2)+" kbps" : v.toFixed(0)+" bps", false);
    _extraChart("tx_bps",   "rnode-chart-traffic-wrap",  "rnode-chart-traffic",  "rnode-val-traffic",  cssVar("--teal"),"",
      v => v >= 1000 ? (v/1000).toFixed(2)+" kbps" : v.toFixed(0)+" bps",
      false,
      data => {
        // Show total TX bytes as overlay label
        const last = data.findLast(d => d.tx_bytes != null);
        if(!last) return;
        const b = last.tx_bytes;
        const el = document.getElementById("rnode-val-traffic");
        if(el) el.textContent = b >= 1048576 ? (b/1048576).toFixed(2)+" MB" : b >= 1024 ? (b/1024).toFixed(1)+" KB" : b+" B";
      }
    );

  }catch(e){}
}

let _trafficCharts = {};
async function loadTrafficCharts(){
  try{
    const r = await fetch(API+"/api/traffic/history");
    const history = await r.json();
    if(!history.length) return;

    // Get all RNode interface names only
    const ifaceNames = [...new Set(history.flatMap(h=>Object.keys(h.interfaces||{})))].filter(n=>n.includes("RNode"));
    const container = document.getElementById("rnode-traffic-charts");
    if(!container) return;

    // Build canvases if needed
    ifaceNames.forEach(name => {
      const safeId = "tc-"+name.replace(/[^a-z0-9]/gi,"_");
      if(!document.getElementById(safeId)){
        const div = document.createElement("div");
        div.style.cssText = "background:var(--s1);border:1px solid var(--bd);border-radius:12px;padding:10px 12px;min-width:0;overflow:hidden";
        const shortName = name.replace(/.*\[/,"").replace(/\].*/,"");
        div.innerHTML = `<div class="section-lbl" style="margin-bottom:4px;font-size:10px">${esc(shortName)}</div><div style="position:relative;height:80px"><canvas id="${safeId}"></canvas></div>`;
        container.appendChild(div);
      }
    });

    // Parse traffic bytes from string like "↑1.2 MB  0 bps"
    function parseBytes(str){
      if(!str) return 0;
      const m = str.match(/([\d.]+)\s*(B|KB|MB|GB)/i);
      if(!m) return 0;
      const v = parseFloat(m[1]);
      const u = m[2].toUpperCase();
      if(u==="GB") return v*1e9;
      if(u==="MB") return v*1e6;
      if(u==="KB") return v*1e3;
      return v;
    }

    const labels = history.map(h=>{
      const dt = new Date(h.ts*1000);
      return dt.getHours()+":"+String(dt.getMinutes()).padStart(2,"0")+":"+String(dt.getSeconds()).padStart(2,"0");
    });

    const colors = ["#4f8cd1","#6fb4e0","#a9dcf0","#3daddc","#eaf9ff","#7fa3d4","#eaf9ff","#7d93b3"];

    ifaceNames.forEach((name,ci) => {
      const safeId = "tc-"+name.replace(/[^a-z0-9]/gi,"_");
      const ctx = document.getElementById(safeId);
      if(!ctx) return;

      const txData = history.map(h=>{
        const t = (h.interfaces||{})[name]||"";
        const parts = t.split(/\s{2,}/);
        return parseBytes(parts[0]||"");
      });
      const rxData = history.map(h=>{
        const t = (h.interfaces||{})[name]||"";
        const parts = t.split(/\s{2,}/);
        return parseBytes(parts[1]||"");
      });

      const color = colors[ci % colors.length];
      if(_trafficCharts[safeId]) _trafficCharts[safeId].destroy();
      _trafficCharts[safeId] = new Chart(ctx, {
        type:"line",
        data:{
          labels,
          datasets:[
            {label:"TX",data:txData,borderColor:color,backgroundColor:color+"20",borderWidth:1.5,pointRadius:0,fill:true,tension:.3},
            {label:"RX",data:rxData,borderColor:"#6fb4e0",backgroundColor:"#c98fb310",borderWidth:1,pointRadius:0,fill:false,tension:.3}
          ]
        },
        options:{
          responsive:true,maintainAspectRatio:false,animation:false,
          plugins:{legend:{display:true,labels:{color:cssVar("--mu"),font:{size:8},boxWidth:8}}},
          scales:{
            x:{display:false},
            y:{ticks:{color:cssVar("--mu"),font:{size:8}},grid:{color:cssVar("--chart-grid")}}
          }
        }
      });
    });
  }catch(e){}
}

async function loadRnsLog(){
  const el = document.getElementById("rns-log");
  if(!el) return;
  try{
    const r = await fetch(API+"/api/rns/log?n=100");
    const d = await r.json();
    if(d.lines&&d.lines.length){
      el.textContent = d.lines.join("\n");
      el.scrollTop = el.scrollHeight;
    } else {
      el.textContent = "No log entries found. Check if noema_lxmf_bridge is running.";
    }
  }catch(e){ el.textContent = "Error: "+_errMsg(e); }
}



// ── RF ACTIVITY LOG ───────────────────────────────────────────────────────────
const _METRIC_INFO = {
  airtime: {
    en: { title: "Airtime % (15s)", body: "Channel occupancy over the last 15 seconds.\n\n0% — no transmissions on the channel.\n\nA LoRa packet at SF9 / BW125 kHz takes about 0.5–1 second to transmit, so a single packet shows up as roughly 3–7% airtime.\n\nHigh airtime means the channel is busy — more collisions, more retries." },
    ru: { title: "Airtime % (15с)", body: "Занятость канала за последние 15 секунд.\n\n0% — нет передач на канале.\n\nОдин пакет LoRa SF9 / BW125 кГц занимает ~0.5–1 сек, поэтому отображается как ≈ 3–7% airtime.\n\nВысокий airtime = канал загружен, больше коллизий и повторных передач." }
  },
  noise: {
    en: { title: "Noise Floor (dBm)", body: "Background electromagnetic noise on the channel — measured constantly, even when no packets are received.\n\n−100 to −112 dBm — very clean channel, ideal conditions.\n\nRising noise (e.g. −90 dBm) means interference from other devices transmitting on the same or nearby frequency." },
    ru: { title: "Шум (dBm)", body: "Фоновый электромагнитный шум на канале — измеряется постоянно, даже без пакетов.\n\n−100…−112 dBm — очень чистый канал, идеальные условия.\n\nРост шума (например −90 dBm) = помехи от других устройств на той же или соседней частоте." }
  },
  rssi: {
    en: { title: "RSSI (dBm)", body: "Received Signal Strength Indicator — the power of the last received packet at the antenna input.\n\nCloser to 0 = stronger signal:\n• −20 dBm — node is very close (same room)\n• −60 dBm — good signal\n• −90 dBm — weak, near reception limit\n• −120 dBm — barely decodable\n\nMeasured only when a packet is received." },
    ru: { title: "RSSI (dBm)", body: "Мощность принятого сигнала последнего пакета на входе антенны.\n\nБлиже к 0 = сильнее сигнал:\n• −20 dBm — нода очень близко (соседняя комната)\n• −60 dBm — хороший сигнал\n• −90 dBm — слабый, на грани приёма\n• −120 dBm — едва декодируется\n\nИзмеряется только при получении пакета." }
  },
  snr: {
    en: { title: "SNR (dB)", body: "Signal-to-Noise Ratio — how much stronger the signal is compared to background noise.\n\nHigher = better:\n• +10 dB — excellent\n• 0 dB — signal equals noise\n• −10 dB — signal is below noise, but LoRa can still decode it!\n\nThis is the key advantage of LoRa spread spectrum: it can receive packets even at negative SNR, where conventional radio would hear only noise." },
    ru: { title: "SNR (dB)", body: "Отношение сигнал/шум — насколько сигнал сильнее фонового шума.\n\nВыше = лучше:\n• +10 dB — отлично\n• 0 dB — сигнал равен шуму\n• −10 dB — сигнал ниже шума, но LoRa всё равно декодирует!\n\nЭто ключевое преимущество технологии LoRa: она принимает пакеты даже при отрицательном SNR, где обычное радио слышит только шум." }
  },
  rf_activity: {
    en: { title: "📡 RF Activity (LoRa)", body: "Real-time log of all LoRa radio events from RNode.\n\nPacket entries show:\n• RSSI — received signal strength\n• SNR — signal-to-noise ratio\n• Signal bar — visual strength indicator\n\nNoise entries show the current noise floor level — recorded periodically even without packets.\n\nAll timestamps are local time. Newest events appear at the top." },
    ru: { title: "📡 RF Активность (LoRa)", body: "Лог всех радиособытий LoRa от RNode в реальном времени.\n\nЗаписи пакетов показывают:\n• RSSI — мощность принятого сигнала\n• SNR — отношение сигнал/шум\n• Бар сигнала — визуальный индикатор мощности\n\nЗаписи шума показывают текущий уровень фонового шума — фиксируется периодически даже без пакетов.\n\nВсе временные метки — местное время. Новые события вверху." }
  },
  ch_load: {
    en: { title: "Ch. Load %", body: "Channel Load — the percentage of time the channel is occupied by any transmissions, measured over the last 15 seconds and the last hour.\n\nDiffers from Airtime: Airtime counts only your own node's transmissions, while Channel Load counts all traffic on the frequency, including other nodes.\n\nHigh channel load means the frequency is congested — expect increased collisions and retries." },
    ru: { title: "Ch. Load % — Загрузка канала", body: "Процент времени за который канал был занят любыми передачами за последние 15 секунд и последний час.\n\nОтличие от Airtime: Airtime считает только передачи вашей ноды, Ch. Load — весь трафик на частоте, включая другие ноды.\n\nВысокая загрузка канала = частота перегружена, больше коллизий и повторных передач." }
  },
  tx_bps: {
    en: { title: "TX BPS — Transmit rate", body: "Current transmit rate of this RNode interface in bits per second.\n\nThe value shows how fast data is being sent over LoRa at this moment.\n\nThe header shows total TX bytes transferred since the interface started.\n\nTypical values depend on spreading factor and bandwidth:\n• SF9 / BW125 — ~1.1 kbps\n• SF7 / BW250 — ~5.5 kbps" },
    ru: { title: "TX BPS — Скорость передачи", body: "Текущая скорость передачи этого RNode интерфейса в битах в секунду.\n\nЗначение показывает как быстро данные передаются через LoRa прямо сейчас.\n\nВ заголовке — суммарный TX трафик с момента запуска интерфейса.\n\nТипичные значения зависят от spreading factor и полосы:\n• SF9 / BW125 — ~1.1 kbps\n• SF7 / BW250 — ~5.5 kbps" }
  },
};

function _showMetricInfo(key) {
  const lang = localStorage.getItem("noema-lang") || "en";
  const info = _METRIC_INFO[key];
  if (!info) return;
  const d = info[lang] || info.en;
  const popup = document.getElementById("metric-popup");
  document.getElementById("metric-popup-title").textContent = d.title;
  document.getElementById("metric-popup-body").innerHTML = d.body.replace(/\n/g, "<br>");
  popup.style.display = "flex";
}
document.addEventListener("keydown", e => { if(e.key==="Escape") { const p=document.getElementById("metric-popup"); if(p) p.style.display="none"; } });

function _rssiBar(rssi){
  // -60 dBm = strong, -120 dBm = weak; map to 0-100%
  const pct = Math.max(0, Math.min(100, ((rssi + 120) / 60) * 100));
  const color = pct > 60 ? 'var(--gr)' : pct > 30 ? 'var(--am)' : 'var(--rd)';
  return `<span style="display:inline-block;width:40px;height:6px;background:var(--bd);border-radius:3px;vertical-align:middle;margin:0 4px"><span style="display:block;width:${pct.toFixed(0)}%;height:100%;background:${color};border-radius:3px"></span></span>`;
}

async function loadRfActivity(){
  try{
    const r = await fetch(API+'/api/rnode/activity?n=80&_='+Date.now());
    const d = await r.json();
    const log = document.getElementById('rf-activity-log');
    const cnt = document.getElementById('rf-activity-count');
    if(!log) return;
    const evts = d.events || [];
    const packets = evts.filter(e => e.type === 'packet' || !e.type);
    if(cnt) cnt.textContent = packets.length ? `${packets.length} packets` : '';
    if(!evts.length){
      log.innerHTML = '<span style="color:var(--mu)">No LoRa packets received yet.</span>';
      return;
    }
    log.innerHTML = evts.map(e => {
      const t = _fmtTs(e.ts);
      if(e.type === 'noise'){
        // Noise floor change line
        return `<div style="display:flex;gap:8px;padding:2px 0;border-bottom:1px solid var(--bd);align-items:center">
          <span style="color:var(--mu);white-space:nowrap">${t}</span>
          <span style="color:var(--mu);font-size:10px">${esc(e.iface||'')}</span>
          <span style="color:var(--mu);font-style:italic">Noise <b style="color:var(--purple)">${e.noise}</b> dBm</span>
        </div>`;
      }
      // Packet line
      const rssi = e.rssi !== null && e.rssi !== undefined ? e.rssi : '—';
      const snr  = e.snr  !== null && e.snr  !== undefined ? e.snr  : '—';
      const bar  = typeof e.rssi === 'number' ? _rssiBar(e.rssi) : '';
      return `<div style="display:flex;gap:8px;padding:3px 0;border-bottom:1px solid var(--bd);align-items:center;flex-wrap:wrap">
        <span style="color:var(--mu);white-space:nowrap">${t}</span>
        <span style="color:var(--teal);font-size:10px">${esc(e.iface||'')}</span>
        ${bar}
        <span style="color:var(--tx)">RSSI <b>${rssi}</b> dBm</span>
        <span style="color:var(--sky)">SNR <b>${snr}</b> dB</span>
      </div>`;
    }).join('');
  } catch(e){ /* silent */ }
}

async function clearRfActivity(){
  await fetch(API+'/api/rnode/activity/clear', {method:'POST'});
  loadRfActivity();
}
// ── END RF ACTIVITY LOG ───────────────────────────────────────────────────────

// ── VU METERS (RSSI / SNR) ────────────────────────────────────────────────────
// Arc: center (110,100), radius 76, sweep from -135° to +45° (total 180°)
// RSSI range: -120 dBm (full left) to 0 dBm (full right)
// SNR  range: -20 dB  (full left) to +20 dB (full right)

function _vuDrawScale(svgGroupId, ticks, unitSuffix) {
  const g = document.getElementById(svgGroupId);
  if (!g) return;
  g.replaceChildren();
  const cx = 110, cy = 100, r = 76;
  const startDeg = -135, endDeg = 45, totalDeg = endDeg - startDeg;
  const minVal = ticks[0], maxVal = ticks[ticks.length - 1];

  // Arc background (dim)
  const arcPath = (r2, s, e) => {
    const sr = s * Math.PI / 180, er = e * Math.PI / 180;
    return `M${cx + r2*Math.cos(sr)} ${cy + r2*Math.sin(sr)} A${r2} ${r2} 0 1 1 ${cx + r2*Math.cos(er)} ${cy + r2*Math.sin(er)}`;
  };
  const arc = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  arc.setAttribute('d', arcPath(76, startDeg, endDeg));
  arc.setAttribute('fill', 'none');
  arc.setAttribute('stroke', '#3daddc22');
  arc.setAttribute('stroke-width', '12');
  g.appendChild(arc);

  // Zone coloring: green zone (left 2/3), amber (middle), red (right zone for RSSI ≥ -40, SNR ≥ 15)
  const zones = [
    {from: 0, to: 0.55, color: '#3daddc44'},
    {from: 0.55, to: 0.8, color: '#f5a62344'},
    {from: 0.8, to: 1.0, color: '#ff4b4b44'},
  ];
  zones.forEach(z => {
    const sa = startDeg + z.from * totalDeg;
    const ea = startDeg + z.to * totalDeg;
    const sr = sa * Math.PI / 180, er = ea * Math.PI / 180;
    const large = (z.to - z.from) * totalDeg > 180 ? 1 : 0;
    const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    p.setAttribute('d', `M${cx+76*Math.cos(sr)} ${cy+76*Math.sin(sr)} A76 76 0 ${large} 1 ${cx+76*Math.cos(er)} ${cy+76*Math.sin(er)}`);
    p.setAttribute('fill', 'none');
    p.setAttribute('stroke', z.color);
    p.setAttribute('stroke-width', '12');
    g.appendChild(p);
  });

  // Tick marks and labels
  ticks.forEach(v => {
    const pct = (v - minVal) / (maxVal - minVal);
    const deg = startDeg + pct * totalDeg;
    const rad = deg * Math.PI / 180;
    // Major tick
    const x1 = cx + 70 * Math.cos(rad), y1 = cy + 70 * Math.sin(rad);
    const x2 = cx + 60 * Math.cos(rad), y2 = cy + 60 * Math.sin(rad);
    const tick = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    tick.setAttribute('x1', x1); tick.setAttribute('y1', y1);
    tick.setAttribute('x2', x2); tick.setAttribute('y2', y2);
    tick.setAttribute('stroke', '#3daddc77'); tick.setAttribute('stroke-width', '1.5');
    g.appendChild(tick);
    // Label
    const lx = cx + 50 * Math.cos(rad), ly = cy + 50 * Math.sin(rad);
    const lbl = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    lbl.setAttribute('x', lx); lbl.setAttribute('y', ly + 3);
    lbl.setAttribute('text-anchor', 'middle');
    lbl.setAttribute('fill', '#3daddc99');
    lbl.setAttribute('font-family', "'JetBrains Mono',monospace");
    lbl.setAttribute('font-size', '7');
    lbl.textContent = v;
    g.appendChild(lbl);
  });

  // Minor ticks between major
  for (let i = 0; i <= 40; i++) {
    const pct = i / 40;
    const deg = startDeg + pct * totalDeg;
    const rad = deg * Math.PI / 180;
    const isMajor = ticks.some(v => Math.abs((v - minVal) / (maxVal - minVal) - pct) < 0.01);
    if (isMajor) continue;
    const r1 = 70, r2 = 65;
    const mt = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    mt.setAttribute('x1', cx + r1*Math.cos(rad)); mt.setAttribute('y1', cy + r1*Math.sin(rad));
    mt.setAttribute('x2', cx + r2*Math.cos(rad)); mt.setAttribute('y2', cy + r2*Math.sin(rad));
    mt.setAttribute('stroke', '#3daddc33'); mt.setAttribute('stroke-width', '0.8');
    g.appendChild(mt);
  }
}

function _vuSetValue(needleId, valId, value, minVal, maxVal, unit) {
  const needle = document.getElementById(needleId);
  const valEl = document.getElementById(valId);
  if (!needle) return;
  const startDeg = -135, endDeg = 45, totalDeg = endDeg - startDeg;
  if (value === null || value === undefined) {
    needle.style.transform = 'rotate(-135deg)';
    if (valEl) valEl.textContent = `— ${unit}`;
    return;
  }
  const pct = Math.max(0, Math.min(1, (value - minVal) / (maxVal - minVal)));
  const deg = startDeg + pct * totalDeg;
  needle.style.transform = `rotate(${deg}deg)`;
  // Color needle by zone
  const color = pct > 0.8 ? '#eaf9ff' : pct > 0.55 ? '#a9dcf0' : '#3daddc';
  needle.setAttribute('stroke', color);
  needle.nextElementSibling.setAttribute('fill', color); // circle
  if (valEl) {
    valEl.textContent = `${value} ${unit}`;
    valEl.setAttribute('fill', color);
  }
}

function _vuInit() {
  _vuDrawScale('vu-rssi-scale', [-120,-100,-80,-60,-40,-20,0], 'dBm');
  _vuDrawScale('vu-snr-scale',  [-20,-10,0,5,10,15,20], 'dB');
  _vuSetValue('vu-rssi-needle','vu-rssi-val', null, -120, 0, 'dBm');
  _vuSetValue('vu-snr-needle', 'vu-snr-val',  null, -20, 20, 'dB');
}

function _vuUpdate(rssiVal, snrVal) {
  _vuSetValue('vu-rssi-needle', 'vu-rssi-val', rssiVal, -120, 0,   'dBm');
  _vuSetValue('vu-snr-needle',  'vu-snr-val',  snrVal,  -20,  20,  'dB');
}
// ── END VU METERS ─────────────────────────────────────────────────────────────

// ── INTERFERENCE EVENTS ───────────────────────────────────────────────────────
function _showInterferenceInfo() {
  const lang = localStorage.getItem("noema-lang") || "en";
  const info = {
    en: {
      title: "⚡ Interference Events",
      body: "An interference event is detected when the noise floor rises more than 3 dBm above the rolling baseline.\n\nBaseline — the average noise level calculated from the last 6 samples (~1 minute of history).\n\nNoise floor is negative dBm — a less negative value means more noise:\n• −112 dBm — very clean channel\n• −100 dBm — slightly elevated\n• −90 dBm — significant interference\n\nCommon causes: nearby transmitters on the same frequency, industrial equipment, WiFi on adjacent bands, lightning."
    },
    ru: {
      title: "⚡ События помех",
      body: "Событие помехи фиксируется когда уровень шума поднимается более чем на 3 dBm выше скользящего базового уровня.\n\nБазовый уровень — среднее значение шума за последние 6 измерений (~1 минута истории).\n\nШум измеряется в отрицательных dBm — чем ближе к нулю, тем больше помех:\n• −112 dBm — очень чистый канал\n• −100 dBm — незначительный шум\n• −90 dBm — существенные помехи\n\nТипичные причины: передатчики на той же частоте, промышленное оборудование, WiFi на соседних полосах, молния."
    }
  };
  const d = info[lang] || info.en;
  const popup = document.getElementById("metric-popup");
  document.getElementById("metric-popup-title").textContent = d.title;
  document.getElementById("metric-popup-body").innerHTML = d.body.replace(/\n/g, "<br>");
  popup.style.display = "flex";
}


function _fmtTs(ts){
  const d = new Date(ts*1000);
  return d.getHours()+':'+String(d.getMinutes()).padStart(2,'0')+':'+String(d.getSeconds()).padStart(2,'0');
}

async function loadInterference(){
  try{
    const r = await fetch(API+'/api/rnode/interference?_='+Date.now());
    const d = await r.json();
    const log = document.getElementById('interference-log');
    const thr = document.getElementById('interference-threshold');
    if(!log) return;
    if(thr) thr.textContent = `threshold: +${d.threshold_db} dB`;
    const evts = d.events || [];
    if(!evts.length){
      log.innerHTML = '<span style="color:var(--mu)">No interference events detected.</span>';
      return;
    }
    log.innerHTML = evts.map(e=>{
      const t = _fmtTs(e.ts);
      return `<div style="display:flex;gap:8px;padding:3px 0;border-bottom:1px solid var(--bd);align-items:baseline">
        <span style="color:var(--mu);white-space:nowrap">${t}</span>
        <span style="color:var(--am);font-weight:600">${esc(e.iface)}</span>
        <span style="color:var(--tx)">noise <b>${e.noise_db} dBm</b></span>
        <span style="color:var(--rd);font-weight:700">+${e.delta_db} dB</span>
        <span style="color:var(--mu);font-size:10px">(base ${e.baseline_db})</span>
      </div>`;
    }).join('');
  } catch(e){ /* silent */ }
}

async function clearInterference(){
  await fetch(API+'/api/rnode/interference/clear', {method:'POST'});
  loadInterference();
}
// ── END INTERFERENCE EVENTS ───────────────────────────────────────────────────

// ── NODE TRACKER ──────────────────────────────────────────────────────────────
let _nodesData = [];
let _nodesFilter = 'all';
let _nodesInterval = null;
let _loraOnly = false;
let _hopSel = new Set();   // selected hop buckets: "0","1","2","3","4+","?" — empty = all
let _tcpOnly = false;
function _hopBucket(h){ if(h === null || h === undefined) return "?"; return h >= 4 ? "4+" : String(h); }

const _nodeTypeColor = {
  LXMF:     'var(--pink)',
  Nomadnet: 'var(--sky)',
  PropNode: 'var(--am)',
  RNS:      'var(--mu)',
};

function _fmtRelTime(ts){
  if(!ts) return '—';
  const diff = Math.floor(Date.now()/1000 - ts);
  if(diff < 60)  return diff + 's ago';
  if(diff < 3600) return Math.floor(diff/60) + 'm ago';
  if(diff < 86400) return Math.floor(diff/3600) + 'h ago';
  return Math.floor(diff/86400) + 'd ago';
}

function _renderDartboard(nodes) {
  const g = document.getElementById('dartboard-nodes');
  const tip = document.getElementById('dartboard-tooltip');
  if (!g) return;
  g.replaceChildren();

  // Group nodes by hop count
  const byHop = Object.groupBy(nodes, n =>
    (n.hops !== null && n.hops !== undefined) ? Math.min(n.hops, 6) : 6
  );

  const ringR = [12, 25, 50, 75, 100, 125, 150]; // radius per hop 0..6

  Object.entries(byHop).forEach(([hop, hnodes]) => {
    const r = ringR[parseInt(hop)] || 140;
    const count = hnodes.length;
    hnodes.forEach((n, i) => {
      // Spread nodes evenly around ring, with slight random jitter
      const angle = (i / count) * Math.PI * 2 - Math.PI / 2;
      const jitter = (Math.sin(n.hash.charCodeAt(0) * 7 + i) * 0.15);
      const rj = r * (1 + jitter);
      const x = Math.cos(angle) * rj;
      const y = Math.sin(angle) * rj;
      const color = _nodeTypeColor[n.app_type] || 'var(--mu)';
      const colorHex = {
        LXMF: '#6fb4e0', Nomadnet: '#3daddc',
        PropNode: '#a9dcf0', RNS: '#6b7280'
      }[n.app_type] || '#6b7280';

      const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
      dot.setAttribute('cx', x.toFixed(1));
      dot.setAttribute('cy', y.toFixed(1));
      dot.setAttribute('r', n.app_type === 'Nomadnet' ? '4' : '3');
      dot.setAttribute('fill', colorHex);
      dot.setAttribute('opacity', '0.85');
      dot.style.cursor = 'pointer';
      dot.style.filter = `drop-shadow(0 0 3px ${colorHex})`;

      dot.addEventListener('mouseenter', () => {
        dot.setAttribute('r', '5');
        if (tip) {
          tip.style.display = 'block';
          tip.textContent = `${n.app_type} · ${n.name || n.hash.substring(0,12)+'…'} · ${hop} hop${hop==1?'':'s'}`;
        }
      });
      dot.addEventListener('mouseleave', () => {
        dot.setAttribute('r', n.app_type === 'Nomadnet' ? '4' : '3');
        if (tip) tip.style.display = 'none';
      });

      g.appendChild(dot);
    });
  });
}

function _renderNodesTable(){
  const tbody = document.getElementById('nodes-tbody');
  if(!tbody) return;
  const searchEl = document.getElementById('nodes-search');
  const q = searchEl ? searchEl.value.trim().toLowerCase() : '';

  let rows = (_nodesFilter === 'all' ? _nodesData : _nodesData.filter(n => n.app_type === _nodesFilter))
    .filter(n => !_loraOnly || n.via_rnode)
    .filter(n => !_hopSel.size || _hopSel.has(_hopBucket(n.hops)))
    .filter(n => !_tcpOnly || (n.via && n.via.tcp))
    .filter(n => !q ||
      (n.hash && n.hash.includes(q)) ||
      (n.name && n.name.toLowerCase().includes(q)) ||
      (n.app_type && n.app_type.toLowerCase().includes(q)) ||
      (n.region && n.region.toLowerCase().includes(q)) ||
      (n.tcp_addr && n.tcp_addr.toLowerCase().includes(q))
    );

  if(_loraOnly) rows = rows.toSorted((a,b) => {
    const ha = (a.hops === null || a.hops === undefined) ? 999 : a.hops;
    const hb = (b.hops === null || b.hops === undefined) ? 999 : b.hops;
    if(ha !== hb) return ha - hb;
    return (b.last_via_rnode||0) - (a.last_via_rnode||0);
  });

  document.getElementById('nodes-count').textContent =
    (_nodesFilter === 'all' && !_loraOnly && !_hopSel.size && !_tcpOnly)
      ? `${_nodesData.length} nodes`
      : `${rows.length} / ${_nodesData.length}`;

  _renderDartboard(_nodesData);

  if(!rows.length){
    tbody.innerHTML = `<tr><td colspan="6" style="padding:32px;text-align:center;color:var(--mu)">No nodes seen yet — waiting for announces…</td></tr>`;
    return;
  }

  tbody.innerHTML = rows.map(n => {
    const color = _nodeTypeColor[n.app_type] || 'var(--mu)';
    const badge = `<span style="display:inline-block;padding:2px 7px;border-radius:10px;font-size:10px;font-weight:700;background:${color}22;color:${color}">${esc(n.app_type||'RNS')}</span>`;
    const sigTxt = (n.rssi !== null && n.rssi !== undefined)
      ? `<span title="RSSI ${n.rssi} dBm${(n.snr !== null && n.snr !== undefined) ? ', SNR ' + n.snr + ' dB' : ''} — last announce over LoRa, ${_fmtRelTime(n.sig_ts)}" style="margin-left:4px;white-space:nowrap;font-family:var(--mono);font-size:10px;color:${n.rssi >= -95 ? 'var(--teal)' : n.rssi >= -112 ? 'var(--sky)' : 'var(--mu)'}">${Math.round(n.rssi)} dBm${(n.snr !== null && n.snr !== undefined) ? ' · ' + Math.round(n.snr) + ' dB' : ''}</span>`
      : '';
    const loraBadge = (n.via_rnode
      ? `<span title="Announce arrived on ${esc(n.via_interface||'RNode')} — last: ${_fmtRelTime(n.last_via_rnode)}" style="margin-left:5px">📡</span>${sigTxt}`
      : '') + ((n.via && n.via.tcp)
      ? `<span title="Announce heard over TCP / network — last: ${_fmtRelTime(n.via.tcp)}" style="margin-left:5px">🌐</span>`
      : '');
    const hashShort = n.hash ? n.hash.substring(0,22)+'…' : '—';
    const fullHash  = esc(n.hash||'');
    const name  = n.name ? esc(n.name) : `<span style="color:var(--mu)">—</span>`;
    const hops  = (n.hops !== null && n.hops !== undefined) ? n.hops : '?';
    const first = n.first_seen ? _fmtRelTime(n.first_seen) : '—';
    const last  = _fmtRelTime(n.last_seen);
    const isNomad = n.app_type === 'Nomadnet';
    const rbuUrl  = `http://${location.hostname}:5000/?url=${encodeURIComponent(fullHash+':/page/index.mu')}`;
    const hashTd  = isNomad
      ? `<a href="${rbuUrl}" target="_blank" style="color:var(--sky);font-family:var(--fn);font-size:11px;text-decoration:none;cursor:pointer" title="Open in rBrowser">${hashShort}</a>`
      : `<span style="color:var(--teal);font-family:var(--fn);font-size:11px;cursor:pointer" onclick="_showRnpath('${fullHash}')" title="Show path">${hashShort}</span>`;
    return `<tr style="border-bottom:1px solid var(--bd);transition:background .15s" onmouseover="this.style.background='var(--s1)'" onmouseout="this.style.background=''">
      <td style="padding:8px 8px">${badge}${loraBadge}</td>
      <td style="padding:8px 8px;white-space:nowrap">${hashTd}</td>
      <td style="padding:8px 8px;color:var(--tx)">${name}</td>
      <td style="padding:8px 8px;text-align:center;color:var(--mu)">${hops}</td>
      <td style="padding:8px 8px;color:var(--mu);white-space:nowrap">${first}</td>
      <td style="padding:8px 8px;color:var(--mu);white-space:nowrap">${last}</td>
    </tr>`;
  }).join('');
}

function _copyToClipboard(text){
  text=(text||'').trim(); if(!text) return;
  const ok = ()=>toast(t("txt_copied"));
  const fail = ()=>toast("Copy failed", false);
  const _do=()=>{
    const el=document.createElement('textarea');
    el.value=text; el.style.cssText='position:fixed;top:-9999px;left:-9999px;opacity:0';
    document.body.appendChild(el); el.focus(); el.select();
    try{ document.execCommand('copy'); ok(); }
    catch(e){ fail(); }
    document.body.removeChild(el);
  };
  if(navigator.clipboard && window.isSecureContext){
    navigator.clipboard.writeText(text).then(ok).catch(_do);
  } else { _do(); }
}
function _copyHash(hash){ _copyToClipboard(hash); }

async function _showRnpath(hash, keep){
  const popup  = document.getElementById('rnpath-popup');
  const body   = document.getElementById('rnpath-body');
  const hashEl = document.getElementById('rnpath-hash');
  if(!popup) return;
  hashEl.textContent = hash;
  if(!keep){ const ro = document.getElementById('reach-out'); if(ro) ro.textContent = ''; body.textContent = 'Looking up path…'; }
  popup.style.display = 'flex';
  try {
    const r = await fetch(API + '/api/rnpath?hash=' + hash);
    const d = await r.json();
    if(d.error) {
      body.textContent = '✕ ' + d.error;
    } else {
      const hops  = d.hops !== null && d.hops !== undefined ? d.hops : '?';
      const iface = d.interface || '—';
      const next  = d.next_hop  || '—';
      body.textContent =
        `Hops     : ${hops}\n` +
        `Interface: ${iface}\n` +
        `Next hop : ${next}` +
        (d.raw ? '\n\n' + d.raw : '');
    }
  } catch(e) {
    body.textContent = '✕ ' + e.message;
  }
}
window.addEventListener('resize', () => {
  if(_unread > 0) _updateChatBadge();
  const ub = document.getElementById("update-badge");
  if(ub && ub.style.display !== "none"){
    const pill = document.getElementById("system-pill");
    if(pill){ const ic=pill.querySelector(".hub-pill-ic"); const r=(ic||pill).getBoundingClientRect(); ub.style.left=(r.right-10)+"px"; ub.style.top=(r.top-6)+"px"; }
  }
});
document.addEventListener('keydown', e => {
  if(e.key === 'Escape') {
    ['rnpath-popup','metric-popup'].forEach(id => {
      const p = document.getElementById(id);
      if(p) p.style.display = 'none';
    });
  }
});

function _setLoraBtnVisual(on){
  const btn = document.getElementById('nodes-lora-toggle');
  if(!btn) return;
  btn.style.background = on ? 'rgba(61,173,220,.18)' : '';
  btn.style.borderColor = on ? 'var(--teal)' : '';
  btn.style.boxShadow = on ? 'var(--glow)' : '';
}

function toggleLoraFilter(btn){
  _loraOnly = !_loraOnly;
  _setLoraBtnVisual(_loraOnly);
  // LoRa is a view across all types, not a modifier on top of one —
  // combining it with a single type tab mostly yields 0-1 rows on a
  // small radio set, which reads as a stuck/broken filter. Keep the two
  // mutually exclusive, same as the type tabs are with each other.
  if(_loraOnly && _nodesFilter !== 'all'){
    _nodesFilter = 'all';
    document.querySelectorAll('#nodes-filter .sys-btn').forEach(b=>b.classList.remove('active'));
    const allBtn = document.querySelector('#nodes-filter .sys-btn[onclick*="\'all\'"]');
    if(allBtn) allBtn.classList.add('active');
  }
  _renderNodesTable();
}

function setHopFilter(key, btn){
  if(key === 'any') _hopSel.clear();
  else if(key === 'p03') _hopSel = (_hopSel.size === 4 && ['0','1','2','3'].every(k => _hopSel.has(k))) ? new Set() : new Set(['0','1','2','3']);
  else { if(_hopSel.has(key)) _hopSel.delete(key); else _hopSel.add(key); }
  const all03 = _hopSel.size === 4 && ['0','1','2','3'].every(k => _hopSel.has(k));
  document.querySelectorAll('#nodes-hops [data-hop]').forEach(b => {
    const k = b.dataset.hop;
    b.classList.toggle('active', k === 'any' ? _hopSel.size === 0 : k === 'p03' ? all03 : _hopSel.has(k));
  });
  _renderNodesTable();
}
function toggleTcpFilter(btn){
  _tcpOnly = !_tcpOnly;
  btn.style.background = _tcpOnly ? 'rgba(61,173,220,.18)' : '';
  btn.style.borderColor = _tcpOnly ? 'var(--bl)' : '';
  btn.style.boxShadow = _tcpOnly ? 'var(--glow)' : '';
  _renderNodesTable();
}

function setNodeFilter(type, btn){
  _nodesFilter = type;
  document.querySelectorAll('#nodes-filter .sys-btn').forEach(b=>b.classList.remove('active'));
  btn.classList.add('active');
  if(_loraOnly){
    _loraOnly = false;
    _setLoraBtnVisual(false);
  }
  _renderNodesTable();
}

async function loadNodesPanel(){
  loadAirPanel();
  try{
    const r = await fetch(API+'/api/nodes?_='+Date.now());
    const d = await r.json();
    _nodesData = d.nodes || [];
    _renderNodesTable();
  } catch(e){
    const tbody = document.getElementById('nodes-tbody');
    if(tbody) tbody.innerHTML = `<tr><td colspan="6" style="padding:24px;text-align:center;color:var(--rd)">Failed to load nodes — server unavailable or returned an unexpected response</td></tr>`;
  }
}

async function clearNodes(){
  await fetch(API+'/api/nodes/clear', {method:'POST'});
  _nodesData = [];
  _renderNodesTable();
}

let _airRows = [];
let _airFilter = "all";
let _airHopSel = new Set();
let _airTimer = null;

function setAirFilter(kind, btn){
  _airFilter = kind;
  ["rnode","tcp","all"].forEach(k=>{
    const b = document.getElementById("air-f-"+k);
    if(b) b.classList.toggle("active", k===kind);
  });
  _renderAir();
}

function setAirHopFilter(key, btn){
  if(key === 'any') _airHopSel.clear();
  else if(key === 'p03') _airHopSel = (_airHopSel.size === 4 && ['0','1','2','3'].every(k => _airHopSel.has(k))) ? new Set() : new Set(['0','1','2','3']);
  else { if(_airHopSel.has(key)) _airHopSel.delete(key); else _airHopSel.add(key); }
  const all03 = _airHopSel.size === 4 && ['0','1','2','3'].every(k => _airHopSel.has(k));
  document.querySelectorAll('#air-hops [data-hop]').forEach(b => {
    const k = b.dataset.hop;
    b.classList.toggle('active', k === 'any' ? _airHopSel.size === 0 : k === 'p03' ? all03 : _airHopSel.has(k));
  });
  _renderAir();
}

function _renderAir(){
  const tbody = document.getElementById("air-tbody");
  const count = document.getElementById("air-count");
  if(!tbody) return;
  const rows = _airRows.filter(r => _airFilter==="all" || r.kind===_airFilter)
    .filter(r => !_airHopSel.size || _airHopSel.has(_hopBucket(r.hops)));
  if(count) count.textContent = rows.length ? String(rows.length) : "";
  if(!rows.length){
    tbody.innerHTML = `<tr><td colspan="7" style="padding:24px;text-align:center;color:var(--mu)">${t("txt_air_empty")}</td></tr>`;
    return;
  }
  const airTone = {
    data:"#5ec0e6",
    announce:"#d7eef8",
    link:"#1e6f96",
    proof:"#7eb4d0",
    other:"#5a8eaa",
  };
  tbody.innerHTML = rows.map(r=>{
    const tm = r.ts ? new Date(r.ts*1000).toLocaleTimeString() : "";
    const typ = t("air_"+(r.type||"other")) || r.type || "";
    const tone = airTone[r.type] || airTone.other;
    const dest = r.dest ? `<span style="font-family:var(--mono);font-size:11px" title="${esc(r.dest)}">${esc(r.dest)}</span>` : "";
    const hops = (r.hops===null || r.hops===undefined) ? "" : r.hops;
    const rssi = (r.rssi===null || r.rssi===undefined) ? "" : Math.round(r.rssi);
    const snr = (r.snr===null || r.snr===undefined) ? "" : Math.round(r.snr);
    const rawVia = r.iface || r.kind || "";
    const via = /^local\s+shared\s+instance$/i.test(rawVia) ? "Local" : rawVia;
    return `<tr style="border-bottom:1px solid var(--bd);color:${tone}"><td style="padding:5px 4px 5px 8px;font-family:var(--mono);font-size:11px;white-space:nowrap;box-shadow:inset 3px 0 0 ${tone}">${tm}</td><td style="padding:5px 4px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${typ}</td><td style="padding:5px 4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${dest}</td><td style="padding:5px 4px;text-align:center;font-family:var(--mono)">${hops}</td><td style="padding:5px 4px;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis" title="${esc(rawVia)}">${esc(via)}</td><td style="padding:5px 4px;font-family:var(--mono);text-align:right">${rssi}</td><td style="padding:5px 6px 5px 4px;font-family:var(--mono);text-align:right">${snr}</td></tr>`;
  }).join("");
}

async function _airFetch(){
  try{
    const r = await fetch(API+"/api/air?_="+Date.now());
    const d = await r.json();
    _airRows = d.packets || [];
    _renderAir();
  }catch(e){}
}

function loadAirPanel(){
  setAirFilter(_airFilter, document.getElementById("air-f-"+_airFilter));
  _airFetch();
  if(_airTimer) clearInterval(_airTimer);
  _airTimer = setInterval(_airFetch, 2000);
}

async function clearAir(){
  await fetch(API+"/api/air/clear", {method:"POST"});
  _airRows = [];
  _renderAir();
}
// ── END NODE TRACKER ──────────────────────────────────────────────────────────

async function runCmd(cmd){
  const out = document.getElementById("cmd-output");
  if(!out) return;
  out.style.display = "block";
  out.style.color = "var(--mu)";
  out.textContent = "executing...";
  const restartsDashboard = (cmd === "noema_update" || cmd === "restart_dash");
  try{
    const r = await fetch(API+"/api/run", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({cmd})});
    const d = await r.json();
    out.style.color = d.rc===0 ? "var(--teal)" : "var(--rd)";
    out.textContent = d.output || "(no output)";
    if(restartsDashboard){
      out.style.color = "var(--teal)";
      out.textContent += "\n\nDashboard is restarting, reloading page...";
      setTimeout(()=>location.reload(), 6000);
    }
  }catch(e){
    if(restartsDashboard){
      out.style.color = "var(--am)";
      out.textContent = "Dashboard is restarting, reloading page...";
      setTimeout(()=>location.reload(), 6000);
    } else {
      out.style.color = "var(--rd)";
      out.textContent = "Error: "+_errMsg(e);
    }
  }
}

// I2P
async function loadI2pStatus(){
  try{
    const r = await fetch(API+"/api/i2p/status?_="+Date.now());
    const d = await r.json();
    const dot = document.getElementById("i2p-dot");
    const lbl = document.getElementById("i2p-status-lbl");
    const addrBlock = document.getElementById("i2p-addr-block");
    const addrEl = document.getElementById("i2p-addr");
    if(!dot) return;
    const running = d.running;
    dot.style.background = running ? "#4aabde" : "#eaf9ff";
    dot.style.boxShadow = running ? "0 0 8px #4aabde60" : "none";
    lbl.style.color = running ? "var(--gr)" : "var(--rd)";
    lbl.textContent = running ? "● running" : "● stopped";
    if(d.b32_address){
      addrBlock.style.display = "block";
      addrEl.textContent = d.b32_address;
    } else {
      addrBlock.style.display = "none";
    }
  }catch(e){}
}

async function i2pAction(action){
  const out = document.getElementById("i2p-output");
  if(out){ out.style.display="block"; out.textContent="executing..."; }
  try{
    const r = await fetch(API+"/api/i2p/action",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action})});
    const d = await r.json();
    if(out){
      out.style.color = d.ok ? "var(--teal)" : "var(--rd)";
      out.textContent = d.output || d.error || "(no output)";
    }
    if(action==="setup_tunnel" && d.b32_address){
      const tr = document.getElementById("i2p-tunnel-result");
      if(tr) tr.textContent = "✓ Tunnel address: "+d.b32_address;
    }
    setTimeout(loadI2pStatus, 2000);
  }catch(e){
    if(out){ out.style.color="var(--rd)"; out.textContent="Error: "+_errMsg(e); }
  }
}

async function i2pAddInterface(){
  const addr = document.getElementById("i2p-peer-addr")?.value.trim();
  const name = document.getElementById("i2p-peer-name")?.value.trim()||"I2P-Node";
  const st = document.getElementById("i2p-rns-status");
  if(!addr){ if(st) st.textContent="Enter b32 address"; return; }
  if(st) st.textContent = "Adding...";
  try{
    const r = await fetch(API+"/api/i2p/add_interface",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({addr,name})});
    const d = await r.json();
    if(st) st.style.color = d.ok?"var(--gr)":"var(--rd)";
    if(st) st.textContent = d.ok?"✓ Added to Reticulum config. Restart dashboard to apply.":("Error: "+d.error);
  }catch(e){
    if(st){ st.style.color="var(--rd)"; st.textContent="Error: "+_errMsg(e); }
  }
}

function _fmtBytes(b){
  if(!b) return "0 B";
  if(b<1024) return b+" B";
  if(b<1048576) return (b/1024).toFixed(1)+" KB";
  return (b/1048576).toFixed(1)+" MB";
}

async function loadAddressesPanel(){
  await Promise.allSettled([
    fetch(API+"/api/addresses").then(r=>r.json()).then(d=>{
      if(d.lxmf_bridge) apSet("ap-lxmf-bridge", d.lxmf_bridge);
      if(d.lxmd_propagation) apSet("ap-lxmd-prop", d.lxmd_propagation);
      if(d.lxmd_stats) apSet("ap-lxmd-stats", `msgs: ${d.lxmd_stats.messages||0} (${_fmtBytes(d.lxmd_stats.bytes||0)}) · peers: ${d.lxmd_stats.peers||0}`);
      if(d.voice_room) apSet("ap-voice-room", d.voice_room);
      if(d.voice_dialin) apSet("ap-voice-dialin", d.voice_dialin);
    }),
    fetch(API+"/api/nomadnet/status").then(r=>r.json()).then(d=>{
      if(d.page_addr){
        apSet("ap-nn-node", d.page_addr+":/page/index.mu");
        apSet("ap-nn-chat", d.page_addr+":/page/nomadnet.mu");
      }
    }),
    fetch(API+"/api/i2p/status").then(r=>r.json()).then(d=>{
      if(d.b32||d.b32_address) apSet("ap-i2p", d.b32||d.b32_address);
    }),
    fetch(API+"/api/chat/address").then(r=>r.json()).then(d=>{
      if(d.address) apSet("ap-chat-addr", d.address);
    }),
    fetch(API+"/api/voice/status").then(r=>r.json()).then(d=>{
      if(d.room_destination||d.address) apSet("ap-voice-room", d.room_destination||d.address);
      if(d.dialin) apSet("ap-voice-dialin", d.dialin);
    })
  ]);
  // Re-render service cards so voice hashes appear even if rows were built before AP was filled
  try{ if(typeof loadServices==="function") loadServices(); }catch(e){}
}

function apCopy(id){
  const el = document.getElementById(id);
  if(!el||el.textContent==="—") return;
  try {
    const range = document.createRange();
    range.selectNodeContents(el);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    document.execCommand("copy");
    sel.removeAllRanges();
    const t=document.getElementById("ap-toast");
    if(t){ t.textContent="Copied"; t.style.display="block"; setTimeout(()=>t.style.display="none",1500); }
  } catch(e) {
    const t=document.getElementById("ap-toast");
    if(t){ t.textContent="Select manually"; t.style.display="block"; setTimeout(()=>t.style.display="none",2000); }
  }
}

// Nomadnet Pages + Scripts Manager
let nnCurrentTab = 'pages';
let nnCurrentFile = null;

async function loadNomadnet(){
  try{
    const r = await fetch(API+"/api/nomadnet/status");
    const d = await r.json();
    const dot = document.getElementById("nn-status-dot");
    const txt = document.getElementById("nn-status-txt");
    const addr = document.getElementById("nn-addr");
    if(dot) dot.style.background = d.running?"#4ab8de":"#6b7280";
    if(txt) txt.textContent = d.status;
    if(addr) addr.textContent = d.page_addr || "—";
  }catch(e){}
  nnTab('pages');
}

async function nnTab(tab){
  nnCurrentTab = tab;
  document.getElementById("nn-tab-pages").className = tab==='pages' ? "sys-btn teal" : "sys-btn";
  document.getElementById("nn-tab-scripts").className = tab==='scripts' ? "sys-btn teal" : "sys-btn";
  const micron = document.getElementById("nn-micron-btn");
  if(micron) micron.style.display = tab==='pages' ? '' : 'none';
  const runBtn = document.getElementById("nn-run-btn");
  if(runBtn) runBtn.style.display = tab==='scripts' ? '' : 'none';
  await nnLoadFiles();
}

async function nnLoadFiles(){
  const url = nnCurrentTab==='pages' ? API+"/api/nomadnet/pages" : API+"/api/scripts";
  try{
    const files = await fetch(url).then(r=>r.json());
    const tabs = document.getElementById("nn-file-tabs");
    tabs.innerHTML = files.map(f=>`<button class="sys-btn" onclick="nnOpenFile('${f}')" id="nn-ft-${f.replace('.','_')}">${f}</button>`).join('');
    if(files.length > 0) nnOpenFile(files[0]);
    else { document.getElementById("nn-editor").value=''; document.getElementById("nn-file-label").textContent='—'; }
  }catch(e){}
}

async function nnOpenFile(name){
  nnCurrentFile = name;
  const url = nnCurrentTab==='pages' ? API+"/api/nomadnet/pages/"+name : API+"/api/scripts/"+name;
  try{
    const d = await fetch(url).then(r=>r.json());
    document.getElementById("nn-editor").value = d.content || '';
    document.getElementById("nn-file-label").textContent = d.path || name;
    document.querySelectorAll("#nn-file-tabs button").forEach(b=>b.className="sys-btn");
    const btn = document.getElementById("nn-ft-"+name.replace('.','_'));
    if(btn) btn.className="sys-btn teal";
    const del = document.getElementById("nn-delete-btn");
    if(del) del.style.display = name==='index.mu' ? 'none' : '';
    // cron block
    const cronBlock = document.getElementById("nn-cron-block");
    if(cronBlock) cronBlock.style.display = nnCurrentTab==='scripts' ? '' : 'none';
    if(nnCurrentTab==='scripts') await nnCronLoad();
  }catch(e){}
}

async function nnCronLoad(){
  if(!nnCurrentFile) return;
  try{
    const d = await fetch(API+"/api/scripts/"+nnCurrentFile+"/cron").then(r=>r.json());
    const sel = document.getElementById("nn-cron-select");
    const st = document.getElementById("nn-cron-status");
    if(sel) sel.value = d.schedule || "";
    if(st) st.textContent = d.enabled ? "✓ active: "+d.schedule : "";
  }catch(e){}
}

async function nnCronSave(){
  if(!nnCurrentFile) return;
  const sel = document.getElementById("nn-cron-select");
  const st = document.getElementById("nn-cron-status");
  const schedule = sel.value || null;
  try{
    const d = await fetch(API+"/api/scripts/"+nnCurrentFile+"/cron",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({schedule})}).then(r=>r.json());
    if(st) st.textContent = d.enabled ? "✓ active: "+d.schedule : "disabled";
  }catch(e){ if(st) st.textContent="Error"; }
}

async function nnSave(){
  if(!nnCurrentFile) return;
  const content = document.getElementById("nn-editor").value;
  const url = nnCurrentTab==='pages' ? API+"/api/nomadnet/pages/"+nnCurrentFile : API+"/api/scripts/"+nnCurrentFile;
  const out = document.getElementById("nn-output");
  try{
    const d = await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({content})}).then(r=>r.json());
    out.style.display="block";
    out.style.color = d.ok ? "var(--teal)" : "var(--rd)";
    out.textContent = d.ok ? "✓ Saved" : ("Error: "+d.error);
    setTimeout(()=>out.style.display="none",3000);
  }catch(e){ out.style.display="block"; out.textContent="Error: "+_errMsg(e); }
}

async function nnSaveNodeName(){
  const node_name = document.getElementById("nn-node-name").value.trim();
  try{
    const d = await fetch(API+"/api/nomadnet/node_name",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({node_name})}).then(r=>r.json());
    if(d.ok) toast(t("toast_nn_name_saved"));
    else toast(t("toast_nn_name_error")+": "+d.error,false);
  }catch(e){ toast(t("toast_nn_name_error")+": "+e,false); }
}

async function nnDelete(){
  if(!nnCurrentFile || nnCurrentFile==='index.mu') return;
  if(!(await uiConfirm({title:t("txt_confirm_title"), body:t("txt_nn_delete_confirm").replace("{name}", nnCurrentFile), danger:true}))) return;
  const url = nnCurrentTab==='pages' ? API+"/api/nomadnet/pages/"+nnCurrentFile : API+"/api/scripts/"+nnCurrentFile;
  await fetch(url,{method:"DELETE"});
  nnCurrentFile = null;
  await nnLoadFiles();
}

async function nnRun(){
  if(!nnCurrentFile || nnCurrentTab!=='scripts') return;
  const out = document.getElementById("nn-output");
  out.style.display="block"; out.textContent="Running..."; out.style.color="var(--mu)";
  try{
    const d = await fetch(API+"/api/scripts/"+nnCurrentFile+"/run",{method:"POST"}).then(r=>r.json());
    out.style.color = d.ok ? "var(--teal)" : "var(--rd)";
    out.textContent = d.output || d.error || "(no output)";
  }catch(e){ out.style.color="var(--rd)"; out.textContent="Error: "+_errMsg(e); }
}

async function nnNewFile(){
  const ext = nnCurrentTab==='pages' ? '.mu' : '.py';
  const name = prompt("File name (without extension):");
  if(!name) return;
  const filename = name.replace(/[^a-z0-9_\-]/gi,'_') + ext;
  const url = nnCurrentTab==='pages' ? API+"/api/nomadnet/pages/"+filename : API+"/api/scripts/"+filename;
  await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({content:""})});
  await nnLoadFiles();
  nnOpenFile(filename);
}

async function nnSavePage(){
  await nnSave();
}

const MC_COLORS = [
  { code: "", hex: "#dbe6f2", name: "Default" },
  { code: "0ac", hex: "#00aacc", name: "Teal" },
  { code: "3df", hex: "#33ddff", name: "Cyan" },
  { code: "3d8", hex: "#33dd88", name: "Green" },
  { code: "fc4", hex: "#ffcc44", name: "Amber" },
  { code: "f55", hex: "#ff5555", name: "Red" },
  { code: "fff", hex: "#ffffff", name: "White" },
  { code: "89a", hex: "#8899aa", name: "Muted" }
];

const MC_BG_COLORS = [
  { code: "", hex: "", name: "No Fill" },
  { code: "012", hex: "#001122", name: "Navy" },
  { code: "123", hex: "#112233", name: "Slate" },
  { code: "034", hex: "#003344", name: "Teal Dark" },
  { code: "032", hex: "#003322", name: "Green Dark" },
  { code: "320", hex: "#332200", name: "Amber Dark" },
  { code: "311", hex: "#331111", name: "Red Dark" },
  { code: "213", hex: "#221133", name: "Purple Dark" }
];

function _mcEnsureModal(){
  if(document.getElementById("mc-modal")) return;
  const el = document.createElement("div");
  el.id = "mc-modal";
  const swatches = MC_COLORS.map(c =>
    `<button type="button" class="mc-swatch" title="${c.name}" style="background:${c.code?c.hex:'linear-gradient(135deg,#222 45%,#f55 50%,#222 55%)'}" onmousedown="event.preventDefault()" onclick="mcFmtColor('${c.code?c.hex:''}')"></button>`
  ).join("");
  const bgSwatches = MC_BG_COLORS.map(c =>
    `<button type="button" class="mc-swatch" title="${c.name}" style="background:${c.code?c.hex:'linear-gradient(135deg,#222 45%,#f55 50%,#222 55%)'}" onmousedown="event.preventDefault()" onclick="mcFmtBg('${c.hex}')"></button>`
  ).join("");
  el.innerHTML = `
    <div class="mc-shell" onclick="event.stopPropagation()">
      <div class="mc-head">
        <div style="display:flex;align-items:center;gap:10px">
          <span style="font-size:13px;font-weight:700;color:var(--teal)">${esc(t("mc_title"))}</span>
          <span id="mc-filename" style="font-size:11px;color:var(--mu);background:var(--bg);padding:2px 8px;border-radius:6px;border:1px solid var(--bd)">index.mu</span>
        </div>
        <button type="button" class="sys-btn" style="padding:3px 10px" onclick="mcClose()">✕</button>
      </div>
      <div class="mc-toolbar">
        <button type="button" class="sys-btn" onmousedown="event.preventDefault()" onclick="mcFmtBlock('h1')">H1</button>
        <button type="button" class="sys-btn" onmousedown="event.preventDefault()" onclick="mcFmtBlock('h2')">H2</button>
        <button type="button" class="sys-btn" onmousedown="event.preventDefault()" onclick="mcFmtBlock('h3')">H3</button>
        <button type="button" class="sys-btn" onmousedown="event.preventDefault()" onclick="mcFmtBlock('div')">P</button>
        <span class="mc-sep"></span>
        <button type="button" class="sys-btn" onmousedown="event.preventDefault()" onclick="mcCmd('bold')"><b>B</b></button>
        <button type="button" class="sys-btn" onmousedown="event.preventDefault()" onclick="mcCmd('italic')"><i>I</i></button>
        <button type="button" class="sys-btn" onmousedown="event.preventDefault()" onclick="mcCmd('underline')"><u>U</u></button>
        <span class="mc-sep"></span>
        <button type="button" class="sys-btn" title="Left" onmousedown="event.preventDefault()" onclick="mcCmd('justifyLeft')">⫷</button>
        <button type="button" class="sys-btn" title="Center" onmousedown="event.preventDefault()" onclick="mcCmd('justifyCenter')">⫼</button>
        <button type="button" class="sys-btn" title="Right" onmousedown="event.preventDefault()" onclick="mcCmd('justifyRight')">⫸</button>
        <span class="mc-sep"></span>
        <div style="display:flex;align-items:center;gap:4px"><span style="font-size:10px;color:var(--mu)">${esc(t("mc_fg"))}</span>${swatches}</div>
        <span class="mc-sep"></span>
        <div style="display:flex;align-items:center;gap:4px"><span style="font-size:10px;color:var(--mu)">${esc(t("mc_bg"))}</span>${bgSwatches}</div>
        <span class="mc-sep"></span>
        <button type="button" class="sys-btn" onmousedown="event.preventDefault()" onclick="mcCmd('insertUnorderedList')">${esc(t("mc_add_list"))}</button>
        <button type="button" class="sys-btn" onmousedown="event.preventDefault()" onclick="mcInsertLink()">${esc(t("mc_add_link"))}</button>
        <button type="button" class="sys-btn" onmousedown="event.preventDefault()" onclick="mcCmd('insertHorizontalRule')">${esc(t("mc_add_div"))}</button>
        <span style="flex:1"></span>
        <button type="button" class="sys-btn rd" onclick="mcClear()">${esc(t("mc_clear"))}</button>
      </div>
      <div class="mc-body">
        <div class="mc-left">
          <div id="mc-editor" class="mc-editor" contenteditable="true" spellcheck="false" oninput="mcSyncCode()"></div>
        </div>
        <div class="mc-right">
          <div style="display:flex;align-items:center;justify-content:space-between;padding:8px 12px;border-bottom:1px solid var(--bd);background:var(--s2)">
            <span style="font-size:11px;font-weight:600;color:var(--teal)">${esc(t("mc_code"))}</span>
            <button type="button" class="sys-btn" onclick="mcCopyCode()">${esc(t("mc_copy"))}</button>
          </div>
          <textarea id="mc-code-pane" readonly style="flex:1;width:100%;box-sizing:border-box;background:#070b14;color:var(--teal);border:0;padding:14px 16px;font-family:var(--mono,monospace);font-size:12px;line-height:1.5;resize:none;outline:none"></textarea>
        </div>
      </div>
      <div class="mc-foot">
        <button type="button" class="sys-btn" onclick="mcClose()">${esc(t("btn_cancel")||"Cancel")}</button>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button type="button" class="sys-btn" onclick="mcApply(false)">${esc(t("mc_apply"))}</button>
          <button type="button" class="sys-btn teal" onclick="mcApply(true)">${esc(t("mc_apply_save"))}</button>
        </div>
      </div>
    </div>`;
  el.addEventListener("click", mcClose);
  document.body.appendChild(el);
}

function mcOpen(){
  _mcEnsureModal();
  document.getElementById("mc-filename").textContent = nnCurrentFile || "index.mu";
  const raw = document.getElementById("nn-editor")?.value || "";
  const ed = document.getElementById("mc-editor");
  ed.innerHTML = _mcMicronToHtml(raw);
  mcSyncCode();
  document.getElementById("mc-modal").classList.add("open");
  ed.focus();
}

function mcClose(){
  const m = document.getElementById("mc-modal");
  if(m) m.classList.remove("open");
}

function mcCmd(cmd, val){
  const ed = document.getElementById("mc-editor");
  if(ed) ed.focus();
  document.execCommand(cmd, false, val || null);
  mcSyncCode();
}

function mcFmtBlock(tag){
  mcCmd("formatBlock", "<" + tag + ">");
}

function mcFmtColor(hex){
  const ed = document.getElementById("mc-editor");
  if(ed) ed.focus();
  if(!hex){
    document.execCommand("removeFormat", false, null);
  } else {
    document.execCommand("styleWithCSS", false, false);
    document.execCommand("foreColor", false, hex);
  }
  mcSyncCode();
}

function mcFmtBg(hex){
  const ed = document.getElementById("mc-editor");
  if(ed) ed.focus();
  document.execCommand("styleWithCSS", false, true);
  if(!document.execCommand("hiliteColor", false, hex || "transparent")){
    document.execCommand("backColor", false, hex || "transparent");
  }
  mcSyncCode();
}

function mcInsertLink(){
  const ed = document.getElementById("mc-editor");
  if(ed) ed.focus();
  const sel = window.getSelection();
  const selTxt = sel ? sel.toString().trim() : "";
  const label = prompt(t("mc_ph_label"), selTxt || "Link");
  if(label === null) return;
  const urlRaw = prompt(t("mc_ph_url"), ":/page/index.mu");
  if(!urlRaw) return;
  const url = urlRaw.startsWith("/") ? ":" + urlRaw : urlRaw;
  const a = `<a class="mc-link" href="#" data-mu-url="${esc(url)}" onclick="return false">${esc(label || url)}</a>&nbsp;`;
  document.execCommand("insertHTML", false, a);
  mcSyncCode();
}

function mcClear(){
  const ed = document.getElementById("mc-editor");
  if(ed) ed.innerHTML = "<div><br></div>";
  mcSyncCode();
}

function _mcHex3ToCss(c){
  if(!c || !/^[0-9a-fA-F]{3}$/.test(c)) return "";
  return "#" + c[0]+c[0] + c[1]+c[1] + c[2]+c[2];
}

function _mcCssToHex3(col){
  if(!col) return "";
  const s = String(col).trim().toLowerCase();
  if(/^#[0-9a-f]{3}$/.test(s)) return s.slice(1);
  if(/^#[0-9a-f]{6}$/.test(s)) return s[1] + s[3] + s[5];
  const m = s.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
  if(m){
    const h = (n) => Math.round(Math.max(0, Math.min(255, +n)) / 17).toString(16);
    return h(m[1]) + h(m[2]) + h(m[3]);
  }
  return "";
}

function _mcMicronToHtml(mu){
  const rows = String(mu || "").split(/\r?\n/);
  if(!mu || !mu.trim()) return "<div><br></div>";
  let align = "left";
  let bold = false, italic = false, under = false, fg = "", bg = "";
  const out = [];
  for(const rawLine of rows){
    let line = rawLine;
    if(line.trim().startsWith("#")) continue;
    let hTag = "div";
    const hm = line.match(/^(>{1,3})(.*)$/);
    if(hm){ hTag = "h" + hm[1].length; line = hm[2]; }
    if(/^(`F[0-9a-fA-F]{3})?[-=─]{3,}(`f)?$/.test(line.trim())){
      out.push("<hr>");
      continue;
    }
    let html = "";
    let i = 0;
    const wrapOpen = () => {
      let pre = "", post = "";
      if(bg){ pre += `<span style="background-color:${bg}">`; post = `</span>` + post; }
      if(fg){ pre += `<font color="${fg}">`; post = `</font>` + post; }
      if(bold){ pre += `<b>`; post = `</b>` + post; }
      if(italic){ pre += `<i>`; post = `</i>` + post; }
      if(under){ pre += `<u>`; post = `</u>` + post; }
      return [pre, post];
    };
    let buf = "";
    const flush = () => {
      if(!buf) return;
      const [pre, post] = wrapOpen();
      html += pre + esc(buf) + post;
      buf = "";
    };
    while(i < line.length){
      if(line[i] === "`" && i + 1 < line.length){
        const nx = line[i+1];
        if(nx === "c"){ flush(); align = "center"; i += 2; continue; }
        if(nx === "l" || nx === "a"){ flush(); align = "left"; i += 2; continue; }
        if(nx === "r"){ flush(); align = "right"; i += 2; continue; }
        if(nx === "!"){ flush(); bold = !bold; i += 2; continue; }
        if(nx === "*" || nx === "i"){ flush(); italic = !italic; i += 2; continue; }
        if(nx === "_"){ flush(); under = !under; i += 2; continue; }
        if(nx === "`"){ flush(); bold = italic = under = false; fg = ""; bg = ""; i += 2; continue; }
        if(nx === "f"){ flush(); fg = ""; i += 2; continue; }
        if(nx === "b"){ flush(); bg = ""; i += 2; continue; }
        if(nx === "F" && /^[0-9a-fA-F]{3}/.test(line.slice(i+2, i+5))){
          flush(); fg = _mcHex3ToCss(line.slice(i+2, i+5)); i += 5; continue;
        }
        if(nx === "B" && /^[0-9a-fA-F]{3}/.test(line.slice(i+2, i+5))){
          flush(); bg = _mcHex3ToCss(line.slice(i+2, i+5)); i += 5; continue;
        }
        if(nx === "["){
          const end = line.indexOf("]", i+2);
          if(end !== -1){
            flush();
            const inner = line.slice(i+2, end);
            const btick = inner.indexOf("`");
            const sep = btick >= 0 ? btick : inner.indexOf(":");
            let lbl = sep >= 0 ? inner.slice(0, sep) : inner;
            let url = sep >= 0 ? inner.slice(sep+1) : "";
            if(btick < 0 && /^https?:$/i.test(lbl)){ lbl = inner; url = inner; }
            html += `<a class="mc-link" href="#" data-mu-url="${esc(url)}" onclick="return false">${esc(lbl)}</a>`;
            i = end + 1;
            continue;
          }
        }
      }
      buf += line[i++];
    }
    flush();
    if(!html && rawLine.trim() !== "") continue;
    out.push(`<${hTag} style="text-align:${align}">${html || "<br>"}</${hTag}>`);
  }
  return out.join("") || "<div><br></div>";
}

function _mcInlineToMicron(node){
  if(node.nodeType === 3) return node.nodeValue || "";
  if(node.nodeType !== 1) return "";
  const tag = node.tagName.toLowerCase();
  if(tag === "br") return "";
  if(tag === "a"){
    let url = node.getAttribute("data-mu-url") || node.getAttribute("href") || ":/page/index.mu";
    if(url.startsWith("/")) url = ":" + url;
    const lbl = (node.textContent || "").trim() || url;
    return "`[" + lbl + "`" + url + "]";
  }
  let inner = "";
  for(const ch of node.childNodes) inner += _mcInlineToMicron(ch);
  if(!inner) return "";
  if(tag === "b" || tag === "strong" || (node.style && (+node.style.fontWeight >= 600 || node.style.fontWeight === "bold"))){
    inner = "`!" + inner + "`!";
  }
  if(tag === "i" || tag === "em" || (node.style && node.style.fontStyle === "italic")){
    inner = "`*" + inner + "`*";
  }
  if(tag === "u" || (node.style && node.style.textDecoration && node.style.textDecoration.includes("underline"))){
    inner = "`_" + inner + "`_";
  }
  const col = node.getAttribute("color") || (node.style && node.style.color);
  const hex3 = _mcCssToHex3(col);
  if(hex3 && hex3 !== "dde"){
    inner = "`F" + hex3 + inner + "`f";
  }
  const bgCol = node.style && node.style.backgroundColor;
  if(bgCol && bgCol !== "transparent" && bgCol !== "rgba(0, 0, 0, 0)"){
    const bg3 = _mcCssToHex3(bgCol);
    if(bg3) inner = "`B" + bg3 + inner + "`b";
  }
  return inner;
}

function mcCompile(){
  const ed = document.getElementById("mc-editor");
  if(!ed) return "";
  const lines = [];
  let curAlign = "l";
  const setAlign = (al) => {
    const tAl = al === "center" ? "c" : al === "right" ? "r" : "l";
    if(tAl !== curAlign){ lines.push("`" + tAl); curAlign = tAl; }
  };
  for(const node of ed.childNodes){
    if(node.nodeType === 3){
      const tVal = (node.nodeValue || "").replace(/\r?\n/g, "");
      if(tVal) lines.push(tVal);
      continue;
    }
    if(node.nodeType !== 1) continue;
    const tag = node.tagName.toLowerCase();
    if(tag === "hr"){
      if(curAlign !== "l"){ lines.push("`a"); curAlign = "l"; }
      lines.push("---");
      continue;
    }
    if(tag === "ul" || tag === "ol"){
      setAlign("left");
      node.querySelectorAll("li").forEach(li => {
        const txt = _mcInlineToMicron(li).trim();
        if(txt) lines.push("• " + txt);
      });
      continue;
    }
    const al = (node.style && node.style.textAlign) || node.getAttribute("align") || "left";
    setAlign(al);
    let prefix = "";
    if(tag === "h1") prefix = ">";
    else if(tag === "h2") prefix = ">>";
    else if(tag === "h3") prefix = ">>>";
    const content = _mcInlineToMicron(node).replace(/\u00a0/g, " ");
    lines.push(prefix + content);
  }
  if(curAlign !== "l") lines.push("`a");
  return lines.join("\n");
}

function mcSyncCode(){
  const cd = document.getElementById("mc-code-pane");
  if(cd) cd.value = mcCompile();
}

function mcCopyCode(){
  const code = mcCompile();
  navigator.clipboard?.writeText(code).then(()=>toast(t("mc_copied"))).catch(()=>{});
}

async function mcApply(andSave){
  const ed = document.getElementById("nn-editor");
  if(ed) ed.value = mcCompile();
  mcClose();
  if(andSave) await nnSave();
}
async function nnAction(action){
  const out = document.getElementById("nn-output");
  if(out){ out.style.display="block"; out.textContent="..."; }
  try{
    const r = await fetch(API+"/api/services/nomadnet/"+action,{method:"POST"});
    const d = await r.json();
    if(out) out.textContent = action+" → "+d.status;
    setTimeout(loadNomadnet, 2000);
  }catch(e){ if(out) out.textContent = "Error: "+_errMsg(e); }
}

// Init
applyLang();
loadSystem();
sysSoundLoad();
if(document.getElementById("tg-token")) loadTgSettings();
loadServices();
checkMqttStatus();
loadAddresses();
loadLxmf();
loadNodesMonitor();
loadRns();
checkRnsVersion();
checkGitUpdate();
setInterval(checkGitUpdate,300000);

setInterval(()=>{
  document.querySelectorAll(".skel").forEach(el=>{
    const t=el.textContent.trim();
    if(t && t!=="—") el.classList.remove("skel");
  });
},250);

const POLLING_MULTIPLIERS = {fast: 1, normal: 2, slow: 4};
const _HOME_PANEL_KEYS = {globe:"noema_home_globe", svc:"noema_home_svc", arch:"noema_home_arch"};
function _homePanelOn(key){
  try{ return localStorage.getItem(_HOME_PANEL_KEYS[key]) !== "0"; }catch(e){ return true; }
}
function syncHomePanelToggles(){
  ["globe","svc","arch"].forEach(k => {
    const el = document.getElementById("home-tog-"+k);
    if(el) el.classList.toggle("on", _homePanelOn(k));
  });
}
function setHomePanel(key, on){
  const keys = Object.keys(_HOME_PANEL_KEYS);
  let next = {};
  keys.forEach(k => { next[k] = (k===key) ? !!on : _homePanelOn(k); });
  if(!next.globe && !next.svc && !next.arch) next[key] = true;
  keys.forEach(k => {
    try{ localStorage.setItem(_HOME_PANEL_KEYS[k], next[k] ? "1" : "0"); }catch(e){}
  });
  applyHomePanels();
}
function applyHomePanels(){
  const show = {
    globe: _homePanelOn("globe"),
    svc: _homePanelOn("svc"),
    arch: _homePanelOn("arch"),
  };
  if(!show.globe && !show.svc && !show.arch) show.svc = true;
  const globe = document.getElementById("home-globe");
  const svc = document.getElementById("home-panel-svc");
  const arch = document.getElementById("home-panel-arch");
  const side = document.getElementById("home-side");
  const grid = document.getElementById("home-grid");
  if(globe) globe.classList.toggle("home-off", !show.globe);
  if(svc) svc.classList.toggle("home-off", !show.svc);
  if(arch) arch.classList.toggle("home-off", !show.arch);
  if(side) side.classList.toggle("home-off", !show.svc && !show.arch);
  // wide (≥1300): display:contents → each panel is a grid cell
  // narrower: outer grid is globe + side only
  const wide = window.matchMedia("(min-width:1300px)").matches;
  const n = wide
    ? (show.globe?1:0) + (show.svc?1:0) + (show.arch?1:0)
    : (show.globe?1:0) + ((show.svc||show.arch)?1:0);
  if(grid) grid.dataset.homeN = String(n);
  syncHomePanelToggles();
  try{ if(typeof nmResize === "function") setTimeout(nmResize, 40); }catch(e){}
}
let _homeResizeT=0;
window.addEventListener("resize", ()=>{
  clearTimeout(_homeResizeT);
  _homeResizeT=setTimeout(()=>{ try{ applyHomePanels(); }catch(e){} }, 120);
});
applyHomePanels();

const _pollingMode = localStorage.getItem("noema_polling_mode") || "fast";
const _pollMul = POLLING_MULTIPLIERS[_pollingMode] || 1;

function setPollingMode(mode){
  localStorage.setItem("noema_polling_mode", mode);
  location.reload();
}
(function(){
  const pm = document.getElementById("polling-mode");
  if(pm){
    pm.value = _pollingMode;
    pm.addEventListener("change", () => setPollingMode(pm.value));
  }
})();

setInterval(loadSystem, 10000 * _pollMul);
setInterval(loadServices, 15000 * _pollMul);
setInterval(checkMqttStatus, 10000 * _pollMul);
setInterval(pollLxmf, 3000 * _pollMul);
setInterval(loadRfActivity, 5000 * _pollMul);
setInterval(updateTopology, 10000 * _pollMul);
updateTopology();
setInterval(() => {
  if(document.getElementById("panel-rnode")?.classList.contains("active")) {
    loadRnodePanel();
    loadInterference();
  }
}, 10000 * _pollMul);
pollChatIncoming();                                  // the first check at once: it fixes the starting number, so nothing that arrives later is taken for old
setInterval(pollChatIncoming, Math.min(5000 * _pollMul, 10000));   // chat is checked at least every 10 s even in the slow mode
setInterval(pollChatStatus, 3000 * _pollMul);


if("Notification" in window && Notification.permission === "default"){ Notification.requestPermission(); }
// Load contacts and initialize chatLastTs from history at startup
fetch(API+"/api/chat/contacts").then(r=>r.json()).then(async d=>{
  chatContacts=d;
  // Get max timestamp from all conversations to avoid fake unread notifications
  let maxTs = Math.floor(Date.now()/1000);
  for(const c of d){
    try{
      const r = await fetch(API+"/api/chat/history/"+c.addr);
      const msgs = await r.json();
      if(msgs.length) maxTs = Math.max(maxTs, ...msgs.map(m=>m.ts));
    }catch(e){}
  }
  chatLastTs = maxTs;
});

