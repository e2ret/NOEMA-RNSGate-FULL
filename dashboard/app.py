#!/usr/bin/env python3
__version__ = "1.2.6"
import subprocess, threading, os
from collections import deque
from flask import Flask, jsonify, request, send_file, send_from_directory

app = Flask(__name__, static_folder=".")

_HOME = os.path.expanduser("~")

# --- NOEMA FULL: dashboard owns the Reticulum instance directly ---
# Unlike NOEMA Lite (where a separate `rnsd` process owns the physical
# interfaces and dashboard/bridge/nomadnet all attach as shared-instance
# clients), FULL removes the standalone rnsd process. This dashboard
# process itself calls RNS.Reticulum() with the real config directory,
# becoming the primary instance — bridge/nomadnet/rbrowser then attach to
# THIS process as clients (systemd starts them after dashboard.service).
#
# This is what actually unlocks per-interface telemetry (RSSI/SNR, real
# interface type/name per destination) that a shared-instance client can
# never see — those live only on the object that physically owns the
# interface, which is now this process instead of a separate rnsd.
#
# This must run at import time (module scope), not lazily inside a
# request handler — the shared-instance socket needs to exist before any
# other NOEMA service tries to connect to it.
RNS_CONFIG_DIR = f"{_HOME}/.reticulum"
try:
    import sys as _boot_sys, glob as _boot_glob
    _boot_sp = _boot_glob.glob(f"{_HOME}/NOEMA-RNSGate-FULL/.venv/lib/python*/site-packages") + \
               _boot_glob.glob(f"{_HOME}/NOEMA-RNSGate-FULL/.venv/lib/python*/site-packages") + \
               _boot_glob.glob(f"{_HOME}/MeshGate/.venv/lib/python*/site-packages")
    if _boot_sp and _boot_sp[0] not in _boot_sys.path:
        _boot_sys.path.insert(0, _boot_sp[0])
    import RNS as _boot_rns
    _reticulum_instance = _boot_rns.Reticulum(configdir=RNS_CONFIG_DIR, loglevel=_boot_rns.LOG_NOTICE)
    print(f"[NOEMA FULL] Reticulum instance owned directly by dashboard (configdir={RNS_CONFIG_DIR})")
except Exception as _boot_e:
    _reticulum_instance = None
    print(f"[NOEMA FULL] WARNING: failed to initialize owned Reticulum instance: {_boot_e}")
    print("[NOEMA FULL] Dashboard will likely fail to route traffic until this is fixed.")

import RNS as _RNS_global  # noqa: E402 — must be after Reticulum() init

# --- LoRa announce-origin tracking -----------------------------------------
# RNS.Transport.inbound(raw, interface) is the single choke point every
# incoming packet — from any interface — passes through, before RNS decides
# whether to update its path table (which only keeps the *shortest* known
# path per destination, so it can't reliably answer "was this ever heard
# directly over LoRa" — a later, shorter path via TCP/I2P silently replaces
# it there). We wrap this one staticmethod and, for packets arriving on an
# RNode interface, peek at them with RNS's own public Packet.unpack() (the
# same class/method RNS uses internally) to record which destination just
# came in over the radio, then hand off to the original implementation
# unchanged. _NodeAnnounceHandler below reads this record to set a sticky
# "seen via LoRa" flag per node that later, better paths can't erase.
_rnode_announce_seen: dict = {}  # hex_hash -> (iface_name, ts)
# hex_hash -> {"rnode"|"tcp"|"i2p"|"auto"|"other": last_ts}: through which kind of interface
# announces of this destination arrived (lets the Nodes tab filter "heard over LoRa / over TCP")
_announce_via: dict = {}
_ANNOUNCE_VIA_MAX = 8000
# hex_hash -> {"rssi": dBm, "snr": dB, "ts": t}: signal of the last announce heard straight over an RNode
_announce_sig: dict = {}
# Recent packets the stack already accepted. The Nodes tab keeps announces only.
# Each interface kind keeps its own tail, so a TCP flood cannot push the
# RNode rows out of the log. The file survives a dashboard restart.
_AIR_KEEP = {"rnode": 400, "tcp": 200, "i2p": 100, "auto": 100, "other": 100}
_AIR_FILE = f"{_HOME}/dashboard/air_log.json"
_air_logs = {k: deque(maxlen=n) for k, n in _AIR_KEEP.items()}
_air_lock = threading.Lock()
_air_save_lock = threading.Lock()
_air_save_timer = None


def _air_bucket(kind):
    # An empty deque is falsy. `get(kind) or other` threw every packet
    # into the 100-slot bucket until that bucket was no longer empty,
    # so the rnode/tcp deques never received anything.
    if kind in _air_logs:
        return _air_logs[kind]
    return _air_logs["other"]


def _air_rows():
    rows = []
    for bucket in _air_logs.values():
        rows.extend(bucket)
    rows.sort(key=lambda r: r.get("ts") or 0, reverse=True)
    return rows


def _air_load():
    try:
        import json as _aj
        data = _aj.load(open(_AIR_FILE))
        items = []
        if isinstance(data, dict):
            for kind, rows in data.items():
                if isinstance(rows, list):
                    items.extend(row for row in rows if isinstance(row, dict))
        elif isinstance(data, list):
            items = [row for row in data if isinstance(row, dict)]
        items.sort(key=lambda r: r.get("ts") or 0)
        for row in items:
            _air_bucket(row.get("kind")).append(row)
    except Exception:
        pass


def _air_save():
    try:
        import json as _aj
        with _air_lock:
            snapshot = {k: list(v) for k, v in _air_logs.items()}
        tmp = _AIR_FILE + ".tmp"
        _aj.dump(snapshot, open(tmp, "w"), ensure_ascii=False)
        os.replace(tmp, _AIR_FILE)
    except Exception:
        pass


def _air_schedule_save():
    global _air_save_timer

    def _run():
        global _air_save_timer
        with _air_save_lock:
            _air_save_timer = None
        _air_save()

    with _air_save_lock:
        if _air_save_timer is not None:
            return
        _air_save_timer = threading.Timer(2.0, _run)
        _air_save_timer.daemon = True
        _air_save_timer.start()


_air_load()
# Latched last-known RSSI/SNR per RNode + most recent RX (must exist before inbound hook runs)
_rnode_last_rf_stats = {}
_rnode_rf_stats_lock = threading.Lock()
_last_rx_rf = {"rssi": None, "snr": None, "ts": 0.0, "iface": ""}

def _iface_kind(interface):
    name = str(getattr(interface, "name", ""))
    cls = type(interface).__name__.lower()
    if "RNode" in name or "rnode" in cls:
        return "rnode"
    if "tcp" in cls or "backbone" in cls:
        return "tcp"
    if "i2p" in cls:
        return "i2p"
    if "auto" in cls:
        return "auto"
    return "other"

def _air_type_name(pkt):
    P = _RNS_global.Packet
    t = getattr(pkt, "packet_type", None)
    if t == getattr(P, "ANNOUNCE", None):
        return "announce"
    if t == getattr(P, "DATA", None):
        return "data"
    if t == getattr(P, "LINKREQUEST", None):
        return "link"
    if t == getattr(P, "PROOF", None):
        return "proof"
    return "other"


def _air_push(now_t, kind, iface, ptype, dest, hops, rssi, snr):
    row = {
        "ts": now_t,
        "kind": kind,
        "iface": iface,
        "type": ptype,
        "dest": dest,
        "hops": hops,
        "rssi": rssi,
        "snr": snr,
    }
    with _air_lock:
        _air_bucket(kind).appendleft(row)
    _air_schedule_save()


def _install_rnode_announce_hook():
    import time as _hook_time
    try:
        _orig_inbound = _RNS_global.Transport.inbound
        # Accept *any* call shape — different RNS releases have called this
        # with extra keyword args (e.g. tc=, ifac_handled=) that a fixed
        # (raw, interface=None) signature can't absorb, causing a TypeError
        # before our body even runs, which in turn means the original
        # inbound() never gets called either and the packet is dropped
        # outright. Extract what we need defensively and always forward
        # the exact original call unchanged.
        def _hooked_inbound(*args, **kwargs):
            try:
                raw = args[0] if len(args) > 0 else kwargs.get("raw")
                interface = args[1] if len(args) > 1 else kwargs.get("interface")
                # Latch RF while r_stat_* are still set (RNode clears them right after inbound)
                if interface is not None and _iface_kind(interface) == "rnode":
                    rssi = getattr(interface, "r_stat_rssi", None)
                    snr = getattr(interface, "r_stat_snr", None)
                    if rssi is not None or snr is not None:
                        name = str(getattr(interface, "name", "?"))
                        now_t = _hook_time.time()
                        global _last_rx_rf
                        _last_rx_rf = {"rssi": rssi, "snr": snr, "ts": now_t, "iface": name}
                        with _rnode_rf_stats_lock:
                            entry = _rnode_last_rf_stats.setdefault(name, {"rssi": None, "snr": None})
                            if rssi is not None:
                                entry["rssi"] = rssi
                            if snr is not None:
                                entry["snr"] = snr
                if raw and interface is not None and len(raw) > 1:
                    peek = _RNS_global.Packet(None, raw)
                    if peek.unpack():
                        now_t = _hook_time.time()
                        kind = _iface_kind(interface)
                        dest_hash = getattr(peek, "destination_hash", None)
                        hx = dest_hash.hex() if dest_hash else ""
                        rssi = getattr(interface, "r_stat_rssi", None) if kind == "rnode" else None
                        snr = getattr(interface, "r_stat_snr", None) if kind == "rnode" else None
                        _air_push(
                            now_t, kind, str(getattr(interface, "name", "")),
                            _air_type_name(peek), hx, getattr(peek, "hops", None), rssi, snr,
                        )
                        if peek.packet_type == _RNS_global.Packet.ANNOUNCE and hx:
                            _announce_via.setdefault(hx, {})[kind] = now_t
                            if kind == "rnode":
                                _rnode_announce_seen[hx] = (str(getattr(interface, "name", "")), now_t)
                                if rssi is not None or snr is not None:
                                    _announce_sig[hx] = {"rssi": rssi, "snr": snr, "ts": now_t}
                            if len(_announce_via) > _ANNOUNCE_VIA_MAX:
                                for k in sorted(_announce_via, key=lambda x: max(_announce_via[x].values()))[:2000]:
                                    _announce_via.pop(k, None)
                                for k in [k for k in _announce_sig if k not in _announce_via]:
                                    _announce_sig.pop(k, None)
            except Exception:
                pass
            return _orig_inbound(*args, **kwargs)
        _RNS_global.Transport.inbound = staticmethod(_hooked_inbound)
        print("[NOEMA FULL] RNode announce-origin hook installed")
    except Exception as _hook_e:
        print(f"[NOEMA FULL] WARNING: failed to install RNode announce hook: {_hook_e}")

_install_rnode_announce_hook()

# --- interface diagnostics: remember the stack's own warnings about broken interface connections ---
try:
    import ifdiag as _ifdiag_mod
    _ifdiag = _ifdiag_mod.Diag(f"{_HOME}/dashboard")
    _rns_log_orig = _RNS_global.log
    def _rns_log_capture(msg, *a, **k):
        try:
            if "interface error occurred" in str(msg):
                _ifdiag.capture(str(msg))
        except Exception:
            pass
        return _rns_log_orig(msg, *a, **k)
    _RNS_global.log = _rns_log_capture
except Exception as _ifdiag_err:
    _ifdiag = None
    print(f"[IfDiag] unavailable: {_ifdiag_err}")

def _kind_from_name(name):
    """Interface kind from rnpath / get_path_table text, e.g. 'RNodeInterface[Heltec V4]', 'TCPInterface[...]'."""
    n = str(name).lower()
    if "rnode" in n: return "rnode"
    if "tcp" in n or "backbone" in n: return "tcp"
    if "i2p" in n: return "i2p"
    if "auto" in n: return "auto"
    return "other"

_pt_cache = {"ts": 0.0, "map": {}}
def _shared_path_table(now_t, force=False):
    """hash -> (timestamp, interface text) from the instance that owns the interfaces (we are only its client), cached for 2 s."""
    if not force and now_t - _pt_cache["ts"] < 2.0:
        return _pt_cache["map"]
    m = {}
    try:
        inst = _RNS_global.Reticulum.get_instance()
        for e in inst.get_path_table():
            h = e.get("hash")
            if h is not None:
                m[bytes(h)] = (e.get("timestamp") or 0, str(e.get("interface") or ""))
    except Exception:
        pass
    _pt_cache["ts"], _pt_cache["map"] = now_t, m
    return m

def _note_announce_kind(hx, kind, iface_name, now_t, rssi=None, snr=None):
    _announce_via.setdefault(hx, {})[kind] = now_t
    if kind == "rnode":
        _rnode_announce_seen[hx] = (iface_name, now_t)
        if rssi is not None or snr is not None:
            _announce_sig[hx] = {"rssi": rssi, "snr": snr, "ts": now_t}

def _late_iface_lookup(hex_hash, dest, pkt, ts):
    """The owner of the radio records the path a moment after our handler ran: look again and mark the node."""
    try:
        ent = _shared_path_table(_nt_time.time(), force=True).get(bytes(dest))
        if not ent or abs(ent[0] - ts) > 8.0:
            return
        rssi = snr = None
        try:
            ph = getattr(pkt, "packet_hash", None) or (bytes(pkt) if isinstance(pkt, (bytes, bytearray)) else None)
            if ph:
                inst = _RNS_global.Reticulum.get_instance()
                rssi, snr = inst.get_packet_rssi(ph), inst.get_packet_snr(ph)
        except Exception:
            pass
        kind = _kind_from_name(ent[1])
        _note_announce_kind(hex_hash, kind, ent[1], ts, rssi, snr)
        if kind == "rnode":
            with _node_tracker_lock:
                n = _node_tracker.get(hex_hash)
                if n is not None:
                    n["via_rnode"], n["via_interface"], n["last_via_rnode"] = True, ent[1], ts
    except Exception:
        pass

def _note_announce_iface(hx, interface, now_t):
    """Remember through which kind of interface an announce arrived (+ RNode signal at that moment)."""
    kind = _iface_kind(interface)
    _announce_via.setdefault(hx, {})[kind] = now_t
    if kind == "rnode":
        _rnode_announce_seen[hx] = (str(getattr(interface, "name", "")), now_t)
        rssi = getattr(interface, "r_stat_rssi", None)
        snr = getattr(interface, "r_stat_snr", None)
        if rssi is not None or snr is not None:
            _announce_sig[hx] = {"rssi": rssi, "snr": snr, "ts": now_t}
    if len(_announce_via) > _ANNOUNCE_VIA_MAX:       # keep memory bounded
        for k in sorted(_announce_via, key=lambda x: max(_announce_via[x].values()))[:2000]:
            _announce_via.pop(k, None)
        for k in [k for k in _announce_sig if k not in _announce_via]:
            _announce_sig.pop(k, None)


# Detect RNS binary path - support both old (rns-env) and new (MeshGate/.venv) layouts
import shutil as _shutil
def _find_rns_bin(name):
    # Check known locations
    for path in [
        f"{_HOME}/rns-env/bin/{name}",
        f"{_HOME}/MeshGate/.venv/bin/{name}",
        f"{_HOME}/NOEMA-RNSGate-FULL/.venv/bin/{name}",
        f"{_HOME}/NOEMA-RNSGate-FULL/.venv/bin/{name}",
    ]:
        if os.path.exists(path):
            return path
    # Fallback to system PATH
    found = _shutil.which(name)
    return found or name
_RNS_BIN = os.path.dirname(_find_rns_bin("rnstatus"))

# One shared rnstatus run — UI + collectors used to stampede concurrent
# subprocesses (5+ at once), pegging CPU and making /api/* return 500.
_rnstatus_lock = threading.Lock()
_rnstatus_cache = {"ts": 0.0, "stdout": "", "ok": False}
_RNSTATUS_CACHE_SECS = 8.0


def _rnstatus_stdout(force=False):
    """Return rnstatus stdout, refreshed at most every _RNSTATUS_CACHE_SECS."""
    import time as _t
    now = _t.time()
    if (not force) and _rnstatus_cache["ok"] and (now - _rnstatus_cache["ts"]) < _RNSTATUS_CACHE_SECS:
        return _rnstatus_cache["stdout"]
    with _rnstatus_lock:
        now = _t.time()
        if (not force) and _rnstatus_cache["ok"] and (now - _rnstatus_cache["ts"]) < _RNSTATUS_CACHE_SECS:
            return _rnstatus_cache["stdout"]
        try:
            r = subprocess.run(
                f"{_RNS_BIN}/rnstatus", shell=True,
                capture_output=True, text=True, timeout=15,
            )
            out = r.stdout or ""
            _rnstatus_cache["stdout"] = out
            _rnstatus_cache["ok"] = True
            _rnstatus_cache["ts"] = _t.time()
            return out
        except Exception:
            # Keep last good output if a run fails/times out
            if _rnstatus_cache["ok"]:
                return _rnstatus_cache["stdout"]
            return ""

SERVICES = ["dashboard", "noema_lxmf_bridge", "i2pd", "nomadnet", "lxmd", "rbrowser", "wardrive_bot", "wardrive_map", "noema-voice", "noema-radio"]

NOMADNET_PAGE = f"{_HOME}/.nomadnetwork/storage/pages/index.mu"
NOMADNET_PAGES_DIR = f"{_HOME}/.nomadnetwork/storage/pages"
SCRIPTS_DIR = f"{_HOME}/NOEMA-RNSGate-FULL/scripts"
NOMADNET_ADDR_FILE = f"{_HOME}/.nomadnetwork/storage/hashes"

CONFIGS = {
    "LXMF Bridge": "/etc/noema/bridge.cfg",
    "reticulum": f"{_HOME}/.reticulum/config",
    "nomadnet": f"{_HOME}/.nomadnetwork/config",
    "lxmd": f"{_HOME}/.lxmd/config",
}

lxmf_log = deque(maxlen=200)

# Background CPU monitor
_cpu_percent = 0
def _cpu_monitor():
    global _cpu_percent
    import time as _t
    while True:
        try:
            def _r():
                s = open("/proc/stat").readline().split()
                return sum(int(x) for x in s[1:8]), int(s[4])
            t1,i1=_r(); _t.sleep(1); t2,i2=_r()
            dt=t2-t1
            if dt>0: _cpu_percent=round(100*(dt-(i2-i1))/dt)
        except: pass
        _t.sleep(4)
import threading as _cpu_th
_cpu_th.Thread(target=_cpu_monitor,daemon=True).start()

traffic_history = deque(maxlen=60)

def sh(cmd, timeout=60):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        out = (r.stdout + r.stderr).strip()
        return out, r.returncode
    except subprocess.TimeoutExpired as e:
        out = ((e.stdout or b"") + (e.stderr or b"")).decode("utf-8", "replace") if isinstance(e.stdout, (bytes, bytearray)) else str(e)
        return (out or "timeout").strip(), 124

def _venv_python():
    for p in (
        f"{_HOME}/NOEMA-RNSGate-FULL/.venv/bin/python3",
        f"{_HOME}/NOEMA-RNSGate-FULL/.venv/bin/python",
        f"{_RNS_BIN}/python3",
        f"{_HOME}/MeshGate/.venv/bin/python3",
    ):
        if os.path.isfile(p):
            return p
    return "python3"

def _heal_runtime_deps():
    """After git Update onto an older install: install missing packages/units once."""
    import sys as _sys
    import time as _ht
    _ht.sleep(2)
    root = f"{_HOME}/NOEMA-RNSGate-FULL"
    post = f"{root}/scripts/post-update.sh"
    voice_unit = "/etc/systemd/system/noema-voice.service"
    radio_unit = "/etc/systemd/system/noema-radio.service"
    wd_unit = "/etc/systemd/system/wardrive_map.service"
    lxmd_unit = "/etc/systemd/system/lxmd.service"
    need_post = os.path.isfile(post) and (
        not os.path.isfile(voice_unit)
        or not os.path.isfile(f"{root}/.venv/bin/noema-voice-server")
        or not os.path.isfile(wd_unit)
        or (
            os.path.isfile(f"{root}/radio-lxst/radio_lxst.py")
            and not os.path.isfile(radio_unit)
        )
        or (
            os.path.isfile(f"{root}/systemd/lxmd.service")
            and not os.path.isfile(lxmd_unit)
        )
    )
    py = _venv_python()
    installed = False
    ok = False
    seen = set()
    for candidate in (_sys.executable, py):
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        try:
            chk = subprocess.run(
                [candidate, "-c", "import maxminddb"],
                capture_output=True, text=True, timeout=30,
            )
        except Exception as e:
            print(f"[heal] check failed {candidate}: {e}")
            continue
        if chk.returncode == 0:
            ok = True
            break
        need_post = True
        try:
            inst = subprocess.run(
                [candidate, "-m", "pip", "install", "-q", "maxminddb"],
                capture_output=True, text=True, timeout=300,
            )
        except Exception as e:
            print(f"[heal] pip failed {candidate}: {e}")
            continue
        print(f"[heal] {candidate} -m pip install maxminddb: rc={inst.returncode} {(inst.stdout or '')[:120]}{(inst.stderr or '')[:120]}")
        if inst.returncode == 0:
            installed = True
            ok = True
            break
    if need_post and os.path.isfile(post):
        out, rc = sh(f"bash {post} 2>&1", timeout=900)
        print(f"[heal] post-update.sh rc={rc} {out[-400:]}")
        installed = True
    if _HAS_SYSTEMCTL:
        out, _ = sh("systemctl list-unit-files wardrive_bot.service wardrive_map.service 2>/dev/null | grep -c wardrive || true")
        try:
            n = int((out or "0").strip().splitlines()[-1])
        except Exception:
            n = 0
        if n > 0:
            sh("systemctl enable --now wardrive_bot wardrive_map 2>&1 || true", timeout=120)
            print("[heal] wardrive_bot / wardrive_map enable --now")
        if installed:
            print("[heal] restarting dashboard after runtime heal")
            subprocess.Popen("sleep 2 && systemctl restart dashboard", shell=True)
    elif not ok:
        print("[heal] maxminddb still missing after pip attempts")

threading.Thread(target=_heal_runtime_deps, daemon=True).start()

# RNode history for graphs
from collections import deque as _dq
rnode_history = _dq(maxlen=120)  # 120 samples = 20 min at 10s intervals

# Interference event log — keeps last 100 detected noise spikes
# Each entry: {ts, iface, noise_db, baseline_db, delta_db}
_interference_events = _dq(maxlen=100)
# Per-interface baseline tracking for interference detection
_noise_baselines: dict = {}  # iface -> deque of recent noise values
_INTERFERENCE_THRESHOLD_DB = 3.0   # spike must exceed baseline by this many dB
_BASELINE_WINDOW = 6               # number of samples (~1 min) for rolling baseline

# RF Activity Log — each received packet with RSSI/SNR, newest first
# Entry: {ts, iface, rssi, snr}
_rf_activity_log = _dq(maxlen=200)
_noise_last: dict = {}  # iface -> last logged noise value (for change detection)

def collect_metrics():
    import time as _t
    while True:
        try:
            out = _rnstatus_stdout()
            ts = int(_t.time())
            interfaces = {}
            cur = None
            for line in out.splitlines():
                line = line.strip()
                if not line: continue
                if "[" in line and "]" in line:
                    cur = line
                    interfaces[cur] = {}
                elif cur and ":" in line:
                    k,v = line.split(":",1)
                    interfaces[cur][k.strip()] = v.strip()
            traffic_history.append({"ts": ts, "interfaces": interfaces})
            # Collect RNode specific metrics
            for iname, fields in interfaces.items():
                if "RNode" in iname:
                    try:
                        airtime_str = fields.get("Airtime","0%").split("%")[0].split("(")[-1] if "(" in fields.get("Airtime","") else fields.get("Airtime","0%").split("%")[0]
                        noise_str = fields.get("Noise Fl.","0").split()[0].replace("dBm","")
                        traffic_str = fields.get("Traffic","0").replace("↑","").replace("↓","").strip()

                        # Match against the RF watcher's latched values by name
                        # (same in-process dict the /api/rnode/rf_stats endpoint
                        # reads — collect_metrics and the watcher thread share
                        # this dashboard process's memory, so no cross-process
                        # shared-instance limitation applies here)
                        rssi, snr = None, None
                        with _rnode_rf_stats_lock:
                            for latched_name, vals in _rnode_last_rf_stats.items():
                                if latched_name in iname or iname in latched_name:
                                    rssi = vals.get("rssi")
                                    snr = vals.get("snr")
                                    break

                        noise_val = float(noise_str.strip()) if noise_str.strip().replace("-","").replace(".","").isdigit() else 0

                        # Parse extra fields for graphs
                        def _parse_pct(s):
                            try: return float(s.split("%")[0].split("(")[-1].strip())
                            except: return None
                        def _parse_kbps(s):
                            # "1.10 kbps" or "0 bps"
                            try:
                                s = s.strip()
                                if "kbps" in s: return float(s.replace("kbps","").strip()) * 1000
                                if "bps" in s: return float(s.replace("bps","").strip())
                                return None
                            except: return None

                        ch_load_str = fields.get("Ch. Load","")
                        ch_load_val = _parse_pct(ch_load_str.split(",")[0]) if ch_load_str else None

                        rate_str = fields.get("Rate","")
                        rate_val = _parse_kbps(rate_str) if rate_str else None

                        battery_str = fields.get("Battery","")
                        battery_val = None
                        if battery_str:
                            try:
                                import re as _bre
                                bm = _bre.search(r"(\d+\.?\d*)", battery_str)
                                if bm: battery_val = float(bm.group(1))
                            except: pass

                        cpu_temp_str = fields.get("CPU temp","")
                        cpu_temp_val = None
                        if cpu_temp_str:
                            try: cpu_temp_val = float(cpu_temp_str.replace("°C","").replace("C","").strip())
                            except: pass

                        # Parse traffic TX: "↑513 B  0 bps ↓..." or "↑9.45 KB  1.10 kbps ↓..."
                        tx_bps_val = None
                        tx_bytes_val = None
                        try:
                            traffic_full = fields.get("Traffic","")
                            import re as _re
                            # Extract TX section (between ↑ and ↓)
                            tx_section = _re.search(r"↑(.+?)(?:↓|$)", traffic_full)
                            if tx_section:
                                tx_str = tx_section.group(1).strip()
                                # Find speed: last number + unit before bps/kbps/Kbps/Mbps
                                speed_m = _re.search(r"(\d+\.?\d*)\s*(Mbps|kbps|Kbps|bps)\s*$", tx_str.strip())
                                if speed_m:
                                    num2, unit2 = float(speed_m.group(1)), speed_m.group(2).lower()
                                    if "kbps" in unit2: tx_bps_val = num2 * 1000
                                    elif "mbps" in unit2: tx_bps_val = num2 * 1_000_000
                                    else: tx_bps_val = num2
                                # Find total bytes: first number + B/KB/MB
                                bytes_m = _re.search(r"(\d+\.?\d*)\s*(MB|KB|B)\b", tx_str)
                                if bytes_m:
                                    num3, unit3 = float(bytes_m.group(1)), bytes_m.group(2)
                                    if unit3 == "MB": tx_bytes_val = int(num3 * 1024 * 1024)
                                    elif unit3 == "KB": tx_bytes_val = int(num3 * 1024)
                                    else: tx_bytes_val = int(num3)
                        except: pass

                        rnode_history.append({
                            "ts": ts,
                            "iface": iname,
                            "airtime": float(airtime_str.strip()) if airtime_str.strip().replace(".","").isdigit() else 0,
                            "noise": noise_val,
                            "traffic_raw": traffic_str,
                            "tx_bps": tx_bps_val,
                            "tx_bytes": tx_bytes_val,
                            "rssi": rssi,
                            "snr": snr,
                            "ch_load": ch_load_val,
                            "rate": rate_val,
                            "battery": battery_val,
                            "cpu_temp": cpu_temp_val,
                        })

                        # Interference detection: compare current noise to rolling baseline
                        if noise_val != 0:
                            if iname not in _noise_baselines:
                                _noise_baselines[iname] = _dq(maxlen=_BASELINE_WINDOW)
                            baseline_buf = _noise_baselines[iname]
                            if len(baseline_buf) >= 3:
                                baseline = sum(baseline_buf) / len(baseline_buf)
                                delta = noise_val - baseline
                                # Noise is negative dBm; spike = less negative (higher value)
                                # e.g. baseline=-100, noise_val=-96 → delta=+4 → spike
                                if delta >= _INTERFERENCE_THRESHOLD_DB:
                                    _interference_events.appendleft({
                                        "ts": ts,
                                        "iface": iname.replace("RNodeInterface[","").replace("]",""),
                                        "noise_db": round(noise_val, 1),
                                        "baseline_db": round(baseline, 1),
                                        "delta_db": round(delta, 1),
                                    })
                            baseline_buf.append(noise_val)

                        # Log noise to RF activity when it changes by ≥1 dBm
                        iface_short = iname.replace("RNodeInterface[","").replace("]","")
                        prev_noise = _noise_last.get(iname)
                        if noise_val != 0 and (prev_noise is None or abs(noise_val - prev_noise) >= 1.0):
                            _noise_last[iname] = noise_val
                            _rf_activity_log.appendleft({
                                "ts": round(ts, 2),
                                "iface": iface_short,
                                "type": "noise",
                                "noise": round(noise_val, 1),
                            })
                    except: pass
        except: pass
        _t.sleep(10)

import threading as _th
_th.Thread(target=collect_metrics, daemon=True).start()

@app.route("/api/lxmf/clear", methods=["POST"])
def lxmf_clear():
    lxmf_log.clear()
    return jsonify({"ok": True})

def lxmf_collector():
    import paho.mqtt.client as mqtt, time
    def on_connect(cl, u, f, rc):
        if rc == 0:
            cl.subscribe([("message/lxmf/receive", 0), ("message/lxmf/send", 0)])
    def on_message(cl, u, m):
        import json as _j
        try:
            raw = m.payload.decode("utf-8", errors="replace")
            ts = time.strftime("%H:%M:%S")
            topic = m.topic
            lxmf_log.append(f"[{ts}] {topic} >> {raw}")
        except: pass
    while True:
        try:
            client = mqtt.Client()
            cfg = {}
            try:
                with open("/etc/noema/bridge.cfg") as f:
                    for line in f:
                        if "=" in line and not line.strip().startswith("#"):
                            k,v = line.split("=",1)
                            cfg[k.strip().lower()] = v.strip()
            except: pass
            host = cfg.get("host","10.0.1.111")
            port = int(cfg.get("port",1883))
            user = cfg.get("username","mqtt")
            pw   = cfg.get("password","mqtt")
            client.username_pw_set(user, pw)
            client.on_connect = on_connect
            client.on_message = on_message
            client.connect(host, port, 60)
            client.loop_forever()
        except Exception as e:
            lxmf_log.append(f"MQTT error: {e}")
            import time; time.sleep(10)

threading.Thread(target=lxmf_collector, daemon=True).start()

@app.route("/api/lxmf/stats")
def lxmf_stats():
    import json as _json
    count = {"total": 0, "sent": 0, "recv": 0}
    nodes = {}
    for line in lxmf_log:
        count["total"] += 1
        if "lxmf/send" in line:
            count["sent"] += 1
        elif "lxmf/receive" in line:
            count["recv"] += 1
            try:
                raw = line.split(">>",1)[1].strip()
                d = _json.loads(raw)
                src = d.get("source","")
                if src:
                    if src not in nodes:
                        nodes[src] = {"msgs": 0, "last": ""}
                    nodes[src]["msgs"] += 1
                    ts = line.split("]")[0].replace("[","").strip()
                    nodes[src]["last"] = ts
            except: pass
    return jsonify({
        "count": count,
        "nodes": [{"id": k, "last": v["last"], "msgs": v["msgs"]}
                  for k,v in sorted(nodes.items(), key=lambda x: x[1]["last"], reverse=True)]
    })

@app.route("/api/lxmf")
def lxmf_api():
    since = int(request.args.get("since", 0))
    msgs = list(lxmf_log)
    return jsonify({"msgs": msgs[since:], "total": len(msgs)})

def _wardrive_db_path():
    """SQLite path shared by wardrive_bot and the map (prefer map/bot json)."""
    import json as _wd_json
    for cfg_path in ("/etc/reticulum/wardrive_map.json", "/etc/reticulum/wardrive_bot.json"):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = _wd_json.load(f)
            p = cfg.get("db_path")
            if p:
                return os.path.expanduser(str(p))
        except Exception:
            pass
    return "/etc/reticulum/wardrive_bot.db"

@app.route("/api/wardrive/map")
def wardrive_map_info():
    """Port/host for the embedded Wardrive map iframe (from wardrive_map.json)."""
    import json as _wd_json
    port = 5001
    host = "0.0.0.0"
    path = "/etc/reticulum/wardrive_map.json"
    try:
        with open(path, "r", encoding="utf-8") as f:
            cfg = _wd_json.load(f)
        port = int(cfg.get("port", port))
        host = str(cfg.get("listen_on", host) or host)
    except Exception:
        pass
    return jsonify({"port": port, "listen_on": host, "url_path": "/"})

@app.route("/api/wardrive/clear", methods=["POST"])
def wardrive_clear_db():
    """Delete all coverage points from the wardrive SQLite database."""
    import sqlite3 as _sq
    db_path = _wardrive_db_path()
    if not os.path.isfile(db_path):
        return jsonify({"ok": True, "deleted": 0, "db_path": db_path, "note": "no database yet"})
    try:
        con = _sq.connect(db_path, timeout=10)
        try:
            before = con.execute("SELECT COUNT(*) FROM points").fetchone()[0]
            con.execute("DELETE FROM points")
            con.commit()
            try:
                con.execute("VACUUM")
            except Exception:
                pass
        finally:
            con.close()
        return jsonify({"ok": True, "deleted": int(before), "db_path": db_path})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e), "db_path": db_path}), 500

_HAS_SYSTEMCTL = os.path.isfile("/bin/systemctl") or os.path.isfile("/usr/bin/systemctl")
_SVC_PROBES = {
    "dashboard": "dashboard/app.py",
    "noema_lxmf_bridge": "noema_lxmf_bridge.py",
    "i2pd": "i2pd",
    "nomadnet": "nomadnet",
    "lxmd": "lxmd",
    "noema-voice": "noema-voice-server",
    "rbrowser": "rBrowser.py",
    "wardrive_bot": "wardrive_bot.py",
    "wardrive_map": "map_server.py",
    "noema-radio": "radio_lxst.py",
}


def _svc_status_pair(name, ps_out=None):
    """Return (status, enabled) for a service on systemd or Alpine/PRoot."""
    if not _HAS_SYSTEMCTL:
        if name == "dashboard":
            return "active", "n/a"
        probe = _SVC_PROBES.get(name)
        if not probe:
            return "inactive", "n/a"
        if ps_out is None:
            ps_out, _ = sh("ps")
        return ("active" if probe in ps_out else "inactive"), "n/a"
    st_lines = sh(f"systemctl is-active {name} 2>/dev/null")[0].splitlines()
    en_lines = sh(f"systemctl is-enabled {name} 2>/dev/null")[0].splitlines()
    st = st_lines[0].strip() if st_lines else "inactive"
    en = en_lines[0].strip() if en_lines else "n/a"
    if st not in ("active", "inactive", "failed", "activating", "deactivating"):
        st = "inactive"
    return st, en


def _svc_ctl(name, action):
    """Start/stop/restart a service on systemd or Alpine/PRoot."""
    if _HAS_SYSTEMCTL:
        return sh(f"sudo systemctl {action} {name}")
    if action in ("enable", "disable"):
        return "", 0
    probe = _SVC_PROBES.get(name)
    if action in ("stop", "restart") and probe and name != "dashboard":
        sh(f"pkill -f '{probe}' 2>/dev/null || true")
        if action == "stop":
            return "", 0
        import time as _t
        _t.sleep(1)
    root = f"{_HOME}/NOEMA-RNSGate-FULL"
    py = f"{root}/.venv/bin/python3"
    cmds = {
        "noema_lxmf_bridge": f"nohup {py} {root}/noema_lxmf_bridge.py >/var/log/noema_lxmf_bridge.log 2>&1 &",
        "i2pd": "i2pd --daemon --conf=/etc/i2pd/i2pd.conf --tunconf=/etc/i2pd/tunnels.conf >/var/log/i2pd.log 2>&1 || i2pd --daemon >/var/log/i2pd.log 2>&1",
        "nomadnet": f"nohup {root}/.venv/bin/nomadnet --daemon --rnsconfig {RNS_CONFIG_DIR} >/var/log/nomadnet.log 2>&1 &",
        "lxmd": f"nohup {root}/.venv/bin/lxmd --rnsconfig {RNS_CONFIG_DIR} --config {_HOME}/.lxmd -p >/var/log/lxmd.log 2>&1 &",
        "rbrowser": f"nohup {py} {root}/rBrowser.py >/var/log/rbrowser.log 2>&1 &",
        "wardrive_bot": f"nohup {py} {root}/wardrive/bot/wardrive_bot.py >/var/log/wardrive_bot.log 2>&1 &",
        "wardrive_map": f"nohup {py} {root}/wardrive/map/map_server.py >/var/log/wardrive_map.log 2>&1 &",
        "noema-voice": f"nohup {root}/.venv/bin/noema-voice-server --config {_HOME}/dashboard/noema-voice-server.json --configdir {RNS_CONFIG_DIR} --statedir {_HOME}/dashboard/noema-voice-state >/var/log/noema-voice.log 2>&1 &",
        "noema-radio": f"nohup {py} {root}/radio-lxst/radio_lxst.py --settings {_HOME}/dashboard/noema-radio/settings.json --rnsconfig {RNS_CONFIG_DIR} >/var/log/noema-radio.log 2>&1 &",
    }
    cmd = cmds.get(name)
    if action in ("start", "restart") and cmd:
        return sh(cmd)
    return "", 0


_svc_batch_cache = {"ts": 0.0, "data": {}}
_svc_batch_lock = threading.Lock()


def _svc_status_batch(force=False):
    """Fetch (status, enabled) for all SERVICES in one systemctl call (2s cache)."""
    import time as _t
    now = _t.time()
    with _svc_batch_lock:
        if not force and _svc_batch_cache["data"] and (now - _svc_batch_cache["ts"]) < 2.0:
            return dict(_svc_batch_cache["data"])
    units = " ".join(f"{s}.service" for s in SERVICES)
    out, _ = sh(f"systemctl show {units} --property=Id,ActiveState,UnitFileState 2>/dev/null")
    parsed = {}
    cur = {}
    for line in out.splitlines() + [""]:
        line = line.strip()
        if not line:
            uid = cur.get("Id", "")
            if uid.endswith(".service"):
                uid = uid[:-8]
            if uid:
                st = cur.get("ActiveState", "inactive")
                if st not in ("active", "inactive", "failed", "activating", "deactivating"):
                    st = "inactive"
                en = cur.get("UnitFileState") or "n/a"
                parsed[uid] = (st, en)
            cur = {}
        elif "=" in line:
            k, v = line.split("=", 1)
            cur[k] = v.strip()
    if parsed:
        with _svc_batch_lock:
            _svc_batch_cache["ts"] = _t.time()
            _svc_batch_cache["data"] = dict(parsed)
    return parsed


@app.route("/api/services")
def svc_list():
    if _HAS_SYSTEMCTL:
        batch = _svc_status_batch()
        rows = []
        for s in SERVICES:
            st, en = batch.get(s) or _svc_status_pair(s)
            rows.append({"name": s, "status": st, "enabled": en})
        return jsonify(rows)
    ps_out = sh("ps")[0]
    rows = []
    for s in SERVICES:
        st, en = _svc_status_pair(s, ps_out)
        rows.append({"name": s, "status": st, "enabled": en})
    return jsonify(rows)

@app.route("/api/services/<name>/status")
def svc_status(name):
    return jsonify({"enabled": _svc_status_pair(name)[1]})

def _ensure_lxmd_unit():
    root = f"{_HOME}/NOEMA-RNSGate-FULL"
    lxmd_dir = f"{_HOME}/.lxmd"
    os.makedirs(lxmd_dir, exist_ok=True)
    cfg_dst = f"{lxmd_dir}/config"
    cfg_src = f"{root}/config/lxmd.conf"
    if not os.path.isfile(cfg_dst) and os.path.isfile(cfg_src):
        import shutil as _shutil
        _shutil.copyfile(cfg_src, cfg_dst)
    if not _HAS_SYSTEMCTL:
        return
    unit_dst = "/etc/systemd/system/lxmd.service"
    unit_src = f"{root}/systemd/lxmd.service"
    if not os.path.isfile(unit_dst) and os.path.isfile(unit_src):
        txt = open(unit_src, encoding="utf-8").read()
        txt = (txt
            .replace("/root/NOEMA-RNSGate-FULL", root)
            .replace("/root/.reticulum", RNS_CONFIG_DIR)
            .replace("/root/.lxmd", lxmd_dir)
            .replace("WorkingDirectory=/root", f"WorkingDirectory={_HOME}")
            .replace("Environment=HOME=/root", f"Environment=HOME={_HOME}"))
        open(unit_dst, "w", encoding="utf-8").write(txt)
        sh("sudo systemctl daemon-reload")


def _disable_nomadnet_propagation():
    """Disable only LXMF propagation in NomadNet while keeping page hosting (enable_node = yes) alive."""
    cfg_path = f"{_HOME}/.nomadnetwork/config"
    if not os.path.isfile(cfg_path):
        return False
    try:
        import re as _re
        raw = open(cfg_path, encoding="utf-8").read()
        new_raw = raw
        changed = False
        # Restore enable_node = yes if an older conflict guard turned it off
        new_raw, c1 = _re.subn(r"(?m)^(\s*enable_node\s*=\s*)(?:no|false)\b", r"\1yes", new_raw, flags=_re.I)
        if c1 > 0:
            changed = True
        if _re.search(r"(?m)^\s*disable_propagation\s*=", new_raw):
            new_raw, c2 = _re.subn(r"(?m)^(\s*disable_propagation\s*=\s*)(?:no|false)\b", r"\1yes", new_raw, flags=_re.I)
            if c2 > 0:
                changed = True
        else:
            new_raw, c3 = _re.subn(r"(?m)^(\s*enable_node\s*=.*)$", r"\1\ndisable_propagation = yes", new_raw, count=1)
            if c3 > 0:
                changed = True
        if changed:
            open(cfg_path, "w", encoding="utf-8").write(new_raw)
            if _svc_status_pair("nomadnet")[0] == "active":
                _svc_ctl("nomadnet", "restart")
            return True
    except Exception:
        pass
    return False


@app.route("/api/services/<name>/<action>", methods=["POST"])
def svc_action(name, action):
    if name not in SERVICES or action not in ("start","stop","restart","enable","disable"):
        return jsonify({"error":"bad"}), 400
    extra = {}
    if name == "lxmd" and action in ("start", "restart"):
        _ensure_lxmd_unit()
        if _disable_nomadnet_propagation():
            extra["nomadnet_node_disabled"] = True
    _svc_ctl(name, action)
    import time; time.sleep(1)
    with _svc_batch_lock:
        _svc_batch_cache["ts"] = 0.0
    st, en = _svc_status_pair(name)
    res = {"status": st, "enabled": en}
    res.update(extra)
    return jsonify(res)

@app.route("/api/debug/rnstatus_raw")
def debug_rnstatus_raw():
    """TEMPORARY diagnostic — same cached rnstatus path as collect_metrics /api/rnstatus."""
    try:
        out = _rnstatus_stdout(force=True)
        return jsonify({
            "cmd": f"{_RNS_BIN}/rnstatus",
            "returncode": 0,
            "stdout": out,
            "stderr": "",
            "cached_age_s": round(__import__("time").time() - _rnstatus_cache["ts"], 2),
        })
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route("/api/debug/interfaces")
def debug_interfaces():
    """
    Diagnostic endpoint — lists RNS.Transport.interfaces as seen from
    within this dashboard process. In NOEMA FULL, dashboard owns the
    Reticulum instance directly, so real interface objects (RNodeInterface,
    TCPServerInterface, etc.) show up here — not just a shared-instance
    client proxy, as would be the case in NOEMA Lite's architecture.
    """
    try:
        import RNS
        result = []
        for i in RNS.Transport.interfaces:
            result.append({
                "type": type(i).__name__,
                "name": str(getattr(i, "name", "?")),
                "has_rssi_attr": hasattr(i, "r_stat_rssi"),
            })
        return jsonify({"interfaces": result})
    except Exception as e:
        return jsonify({"error": str(e)})

def _rnode_rf_watcher():
    """
    RNS.Interfaces.RNodeInterface resets r_stat_rssi/r_stat_snr back to
    None immediately after processing each incoming packet (see its
    process_incoming() — it sets self.owner.inbound(...) then nulls both
    stats right after). That means the attributes are only non-None for a
    split second per packet; an HTTP request arriving at an arbitrary
    moment will almost always see None even right after a real reception.

    This background loop polls every 100ms — much faster than packets
    normally arrive — and latches the last seen non-None value into a
    persistent dict that the API reads from, instead of racing against
    the library's own reset.
    """
    import time as _t
    while True:
        try:
            import RNS
            for i in RNS.Transport.interfaces:
                if not hasattr(i, "r_stat_rssi"):
                    continue
                name = str(getattr(i, "name", "?"))
                rssi = getattr(i, "r_stat_rssi", None)
                snr = getattr(i, "r_stat_snr", None)
                if rssi is not None or snr is not None:
                    with _rnode_rf_stats_lock:
                        entry = _rnode_last_rf_stats.setdefault(name, {"rssi": None, "snr": None})
                        prev_rssi = entry["rssi"]
                        if rssi is not None: entry["rssi"] = rssi
                        if snr is not None: entry["snr"] = snr
                    # Log as a new RF packet event only when rssi actually changed
                    # (avoid duplicate log entries from repeated polling of same value)
                    if rssi is not None and rssi != prev_rssi:
                        import time as _rft
                        _rf_activity_log.appendleft({
                            "ts": round(_rft.time(), 2),
                            "iface": name.replace("RNodeInterface[", "").replace("]", ""),
                            "type": "packet",
                            "rssi": rssi,
                            "snr": snr,
                        })
        except Exception:
            pass
        _t.sleep(0.1)

_th.Thread(target=_rnode_rf_watcher, daemon=True).start()


def _rnode_watchdog():
    """
    Monitors RNodeInterface connectivity and calls reconnect() if offline.
    Checks every 30s; reconnects after 2 consecutive Down readings (60s grace).
    """
    import time as _wdt
    _down_counts = {}  # iface_name -> consecutive down count
    _THRESHOLD = 2     # reconnect after N consecutive down readings
    print('[RNodeWatchdog] started')
    while True:
        _wdt.sleep(30)
        try:
            ifaces = list(_RNS_global.Transport.interfaces)
            for iface in ifaces:
                if "RNode" not in type(iface).__name__:
                    continue  # not an RNode interface
                name = getattr(iface, "name", str(iface))
                online = getattr(iface, "online", True)
                if not online:
                    _down_counts[name] = _down_counts.get(name, 0) + 1
                    if _down_counts[name] >= _THRESHOLD:
                        print(f"[RNodeWatchdog] {name} offline for {_down_counts[name]*30}s — reconnecting")
                        try:
                            iface.reconnect()
                            _down_counts[name] = 0
                        except Exception as e:
                            print(f"[RNodeWatchdog] reconnect failed: {e}")
                else:
                    if _down_counts.get(name, 0) > 0:
                        print(f"[RNodeWatchdog] {name} back online")
                    _down_counts[name] = 0
        except Exception as e:
            print(f"[RNodeWatchdog] error: {e}")


_th.Thread(target=_rnode_watchdog, daemon=True).start()

# ---------------------------------------------------------------------------
# NODE TRACKER  (Этап 2 — NOEMA FULL)
# ---------------------------------------------------------------------------
# Registers an RNS announce handler at startup. Every announce heard by
# this Reticulum instance is recorded in _node_tracker (keyed by hex hash).
# Persisted to TRACKER_FILE so data survives dashboard restarts.
#
# Aspect classification follows the rns-map convention:
#   lxmf.delivery          → LXMF
#   nomadnetwork.node      → Nomadnet
#   lxmf.propagation       → PropNode
#   everything else        → RNS
# ---------------------------------------------------------------------------

import json as _nt_json, time as _nt_time

TRACKER_FILE = f"{_HOME}/dashboard/node_tracker.json"

# In-memory store: { hex_hash: {name, app_type, hops, first_seen, last_seen} }
_node_tracker: dict = {}
_node_tracker_lock = threading.Lock()


def _nt_load():
    try:
        data = _nt_json.load(open(TRACKER_FILE))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _nt_save():
    try:
        with _node_tracker_lock:
            snapshot = dict(_node_tracker)
        _nt_json.dump(snapshot, open(TRACKER_FILE, "w"), indent=2, ensure_ascii=False)
    except Exception:
        pass


_NODE_TTL = 1 * 86400  # 1 day, ordinary nodes
_NODE_MAX = 500  # hard cap on ordinary nodes
_NODE_MAX_RNODE = 300  # separate, smaller cap on LoRa-confirmed nodes


def _nt_evict():
    """Trim _node_tracker in place. Shared by startup (so a bloated
    tracker.json from before this cap existed doesn't sit fully loaded in
    memory for up to a minute) and the periodic maintenance loop."""
    now = _nt_time.time()
    with _node_tracker_lock:
        stale = [k for k, v in _node_tracker.items()
                 if now - v.get("last_seen", 0) > (_NODE_TTL * 7 if v.get("via_rnode") else _NODE_TTL)]
        for k in stale:
            del _node_tracker[k]
        ordinary = [k for k, v in _node_tracker.items() if not v.get("via_rnode")]
        if len(ordinary) > _NODE_MAX:
            sorted_keys = sorted(ordinary, key=lambda k: _node_tracker[k].get("last_seen", 0))
            for k in sorted_keys[:len(ordinary) - _NODE_MAX]:
                del _node_tracker[k]
        rnode = [k for k, v in _node_tracker.items() if v.get("via_rnode")]
        if len(rnode) > _NODE_MAX_RNODE:
            sorted_keys = sorted(rnode, key=lambda k: _node_tracker[k].get("last_via_rnode") or 0)
            for k in sorted_keys[:len(rnode) - _NODE_MAX_RNODE]:
                del _node_tracker[k]
    return len(stale)


def _classify_aspect(app_name: str, aspects) -> str:
    """Return a human-readable node type from RNS app_name / aspects."""
    if app_name == "lxmf" and aspects and "delivery" in str(aspects):
        return "LXMF"
    if app_name == "lxmf" and aspects and "propagation" in str(aspects):
        return "PropNode"
    if app_name == "nomadnetwork":
        return "Nomadnet"
    if app_name == "lxmf":
        return "LXMF"
    return "RNS"


# Load persisted data at module import time (before handler registration)
with _node_tracker_lock:
    _node_tracker = _nt_load()
_evicted_at_load = _nt_evict()
if _evicted_at_load:
    print(f"[NodeTracker] Trimmed {_evicted_at_load} stale nodes from tracker.json on load "
          f"({len(_node_tracker)} remain)")
    _nt_save()


class _NodeAnnounceHandler:
    """
    RNS announce handler — registered once after Reticulum is up.
    `received_announce` is called by the RNS stack for every announce
    we hear, regardless of app_name / aspect.
    """
    # Setting aspect_filter = None means "receive all aspects"
    aspect_filter = None
    # Also receive path responses (announces that come in reply to request_path)
    receive_path_responses = True
    call_count = 0

    def received_announce(self, destination_hash, announced_identity, app_data):
        _NodeAnnounceHandler.call_count += 1
        try:
            import RNS as _rns
            hex_hash = _rns.hexrep(destination_hash, delimit=False)
            ts = _nt_time.time()

            # Classify app type by checking known aspects
            app_name = ""
            app_type = "RNS"
            try:
                for aspect, aname, atype in [
                    ("lxmf.delivery",     "lxmf",        "LXMF"),
                    ("lxmf.propagation",  "lxmf",        "PropNode"),
                    ("nomadnetwork.node", "nomadnetwork", "Nomadnet"),
                    ("wardrive.beacon",   "wardrive",    "Beacon"),
                ]:
                    test_hash = _rns.Destination.hash_from_name_and_identity(aspect, announced_identity)
                    if test_hash == destination_hash:
                        app_name = aname
                        app_type = atype
                        break
            except Exception:
                pass

            # Try to extract human-readable name from app_data
            name = None
            tcp_addr = None
            region = None
            if app_data:
                try:
                    raw_str = app_data.decode("utf-8", errors="replace").strip()
                    # Try JSON first
                    try:
                        import json as _jmod2
                        jd = _jmod2.loads(raw_str)
                        if isinstance(jd, dict):
                            # Priority: name > n > kind+region > h:p
                            name = jd.get("name") or jd.get("n") or ""
                            region = jd.get("region", "") or jd.get("r", "")
                            if not name:
                                kind = jd.get("kind", "")
                                if kind:
                                    name = f"{kind}/{region}" if region else kind
                                    app_type = kind  # upgrade type
                            if not name and "h" in jd and "p" in jd:
                                name = f"{jd['h']}:{jd['p']}"
                            if "h" in jd and "p" in jd:
                                tcp_addr = f"{jd['h']}:{jd['p']}"
                            name = name or None
                    except Exception:
                        # Plain string
                        name = raw_str.split("\n")[0]
                        if len(name) > 80 or not all(c.isprintable() for c in name):
                            name = None
                except Exception:
                    name = None

            # LXMF announces carry the display name as msgpack, not plain text
            if app_data and app_type in ("LXMF", "PropNode"):
                try:
                    import LXMF as _lx
                    _ln = _lx.display_name_from_app_data(app_data)
                    if _ln:
                        name = _ln
                except Exception:
                    pass
            if (not name or "\ufffd" in name) and app_data and app_type in ("LXMF", "PropNode"):
                try:    # same thing without the LXMF helper: msgpack [display_name, stamp_cost]
                    import RNS.vendor.umsgpack as _mp
                    _dd = _mp.unpackb(app_data)
                    if isinstance(_dd, (list, tuple)) and _dd and isinstance(_dd[0], (bytes, bytearray)):
                        name = bytes(_dd[0]).decode("utf-8", "replace").strip() or None
                except Exception:
                    pass
            if name and "\ufffd" in name:
                name = None

            # Hops to this destination
            try:
                hops = _rns.Transport.hops_to(destination_hash)
            except Exception:
                hops = None

            # Was this specific announce heard arriving over an RNode (LoRa)
            # interface? See _install_rnode_announce_hook() above — sticky
            # per-node, unaffected by later path-table races.
            via_rnode = False
            via_interface = ""
            seen = _rnode_announce_seen.get(hex_hash)
            if not seen or (ts - seen[1]) > 5.0:
                # the inbound hook did not see it (depends on the RNS version): the path table knows the interface
                # this announce arrived on; its timestamp tells whether it is the announce we are handling now
                try:
                    pe = _rns.Transport.path_table.get(destination_hash)
                    if pe and (ts - pe[0]) <= 5.0 and pe[5] is not None:
                        if type(pe[5]).__name__ == "LocalClientInterface":
                            # we are a client of the shared instance that owns the radio: ask it which interface the path came in on
                            ent = _shared_path_table(ts).get(bytes(destination_hash))
                            if not ent or (ts - ent[0]) > 8.0:
                                # not recorded (or only an older path) at the radio's owner yet: look again in a moment
                                import threading as _th
                                _th.Timer(1.5, _late_iface_lookup, args=(hex_hash, destination_hash, pe[6], ts)).start()
                            else:
                                rssi = snr = None
                                try:
                                    ph = getattr(pe[6], "packet_hash", None) or (bytes(pe[6]) if isinstance(pe[6], (bytes, bytearray)) else None)
                                    if ph:
                                        inst = _rns.Reticulum.get_instance()
                                        rssi, snr = inst.get_packet_rssi(ph), inst.get_packet_snr(ph)
                                except Exception:
                                    pass
                                _note_announce_kind(hex_hash, _kind_from_name(ent[1]), ent[1], ts, rssi, snr)
                        else:
                            _note_announce_iface(hex_hash, pe[5], ts)
                        seen = _rnode_announce_seen.get(hex_hash)
                except Exception:
                    pass
            if seen and (ts - seen[1]) <= 5.0:
                via_rnode = True
                via_interface = seen[0]

            with _node_tracker_lock:
                existing = _node_tracker.get(hex_hash)
                if existing is None:
                    # Priority: always add typed/named nodes; only add bare RNS if space allows
                    _NODE_MAX_TOTAL = 1000
                    _NODE_MAX_RNS   = 400  # cap on unnamed RNS to leave room for others
                    rns_count = sum(1 for v in _node_tracker.values() if v.get("app_type") == "RNS" and not v.get("name"))
                    is_bare_rns = app_type == "RNS" and not name
                    can_add = (len(_node_tracker) < _NODE_MAX_TOTAL and
                               (not is_bare_rns or rns_count < _NODE_MAX_RNS))
                    if can_add:
                        _node_tracker[hex_hash] = {
                            "hash": hex_hash,
                            "name": name or "",
                            "app_name": app_name,
                            "app_type": app_type,
                            "hops": hops,
                            "first_seen": ts,
                            "last_seen": ts,
                            "tcp_addr": tcp_addr,
                            "region": region or "",
                            "via_rnode": via_rnode,
                            "via_interface": via_interface,
                            "last_via_rnode": ts if via_rnode else None,
                        }
                else:
                    existing["last_seen"] = ts
                    existing["hops"] = hops
                    if name:
                        existing["name"] = name
                    elif "\ufffd" in (existing.get("name") or ""):
                        existing["name"] = ""      # a name stored from an undecoded announce
                    if tcp_addr:
                        existing["tcp_addr"] = tcp_addr
                    if region:
                        existing["region"] = region
                    if app_name and app_name != existing.get("app_name"):
                        existing["app_name"] = app_name
                        existing["app_type"] = app_type
                    if via_rnode:
                        existing["via_rnode"] = True
                        existing["via_interface"] = via_interface
                        existing["last_via_rnode"] = ts
                    elif "via_rnode" not in existing:
                        existing["via_rnode"] = False
                        existing["via_interface"] = ""
                        existing["last_via_rnode"] = None

        except Exception:
            pass


def _nt_register():
    """Register the announce handler and periodically flush to disk."""
    import time as _t
    try:
        import RNS as _rns
        _rns.Transport.register_announce_handler(_NodeAnnounceHandler())
    except Exception as e:
        print(f"[NodeTracker] Failed to register announce handler: {e}")
        return

    print("[NodeTracker] Announce handler registered")

    # Seed tracker from RNS destination_table file (entries known before handler start)
    # Format per entry: [hex_hash, ts, next_hop_hex, hops, expires, iface_tokens, ...]
    try:
        import time as _seed_t, os as _seed_os
        _seed_t.sleep(2)  # let RNS write its table
        import RNS.vendor.umsgpack as _mp
        _dt_path = _seed_os.path.join(RNS_CONFIG_DIR, "storage", "destination_table")
        raw = open(_dt_path, "rb").read()
        entries = _mp.unpackb(raw)
        seeded = 0
        now = _nt_time.time()
        for entry in entries:
            try:
                if not isinstance(entry, (list, tuple)) or len(entry) < 4:
                    continue
                import binascii as _bx
                hex_hash = entry[0] if isinstance(entry[0], str) else _bx.hexlify(entry[0]).decode()
                hops = entry[3]
                expires = entry[4] if len(entry) > 4 else None
                # Skip expired entries
                if expires and expires < now:
                    continue
                with _node_tracker_lock:
                    if hex_hash in _node_tracker:
                        continue
                    _node_tracker[hex_hash] = {
                        "hash": hex_hash,
                        "name": "",
                        "app_name": "",
                        "app_type": "RNS",
                        "hops": hops,
                        "first_seen": now,
                        "last_seen": now,
                    }
                seeded += 1
            except Exception:
                pass
        if seeded:
            print(f"[NodeTracker] Seeded {seeded} nodes from destination_table")
    except Exception as e:
        print(f"[NodeTracker] Seed error: {e}")

    # Seeding can add far more than the cap in one go (RNS's own
    # destination_table routinely holds thousands of entries on a busy
    # mesh) — evict right away instead of leaving the tracker bloated for
    # up to a minute until the periodic loop below gets to it first.
    evicted_after_seed = _nt_evict()
    if evicted_after_seed:
        print(f"[NodeTracker] Trimmed {evicted_after_seed} nodes after seeding ({len(_node_tracker)} remain)")
    _nt_save()

    while True:
        _t.sleep(60)
        evicted = _nt_evict()
        if evicted:
            print(f"[NodeTracker] Evicted {evicted} stale nodes")
        _nt_save()


threading.Thread(target=_nt_register, daemon=True).start()


@app.route("/api/diag/interfaces")
def api_diag_interfaces():
    """Problems of the Reticulum interfaces in plain words (view only)."""
    issues = []
    if _ifdiag is not None:
        try:
            stats = _RNS_global.Reticulum.get_instance().get_interface_stats()
        except Exception:
            stats = {}
        try:
            issues = list(_ifdiag.issues(stats) or [])
        except Exception:
            pass
    try:
        inst = _RNS_global.Reticulum.get_instance()
        if inst is not None and getattr(inst, "is_connected_to_shared_instance", False):
            issues.append({"kind": "rns_conflict", "iface": "dashboard", "level": "error", "count": 1, "detail": "other"})
    except Exception:
        pass
    if _cpu_percent >= 90:
        issues.append({"kind": "high_cpu", "iface": "CPU", "level": "error", "count": int(_cpu_percent), "detail": "other"})
    try:
        lxmd_msgs = int(_lxmd_stats_cache.get("data", {}).get("messages", 0) or 0)
        if lxmd_msgs > 100000:
            issues.append({"kind": "lxmd_bloat", "iface": "lxmd", "level": "warn", "count": lxmd_msgs, "detail": "other"})
    except Exception:
        pass
    return jsonify({"issues": issues})

def _nomadnet_node_name(cfgdir):
    """Name the Nomadnet node announces: [node] node_name of its config, else '<display name>'s Node' like Nomadnet itself."""
    import re as _re
    try:
        text = open(f"{cfgdir}/config", encoding="utf-8").read()
        sec = _re.search(r"^\s*\[node\]\s*$(.*?)(?=^\s*\[[^\[]|\Z)", text, _re.S | _re.M)
        m = _re.search(r"^\s*node_name\s*=\s*(.+?)\s*$", sec.group(1) if sec else "", _re.M)
        if m and m.group(1).lower() != "none":
            return m.group(1)
    except Exception:
        pass
    display = "Anonymous Peer"
    try:
        from RNS.vendor import umsgpack as _mp
        display = _mp.unpackb(open(f"{cfgdir}/storage/peersettings", "rb").read()).get("display_name") or display
    except Exception:
        pass
    return f"{display}'s Node"


def _announce_nomadnet():
    """Announce the Nomadnet node from here, without touching the nomadnet service.
    The dashboard owns the Reticulum instance, so it can announce the node's destination (same identity, same
    name) and drop its own copy of the destination right away, so that link requests still go to nomadnet."""
    RNS = _RNS_global
    inst = RNS.Reticulum.get_instance()
    if inst is not None and getattr(inst, "is_connected_to_shared_instance", False):
        return "skipped (dashboard is not the owner of Reticulum)"
    cfgdir = f"{_HOME}/.nomadnetwork"
    ident = RNS.Identity.from_file(f"{cfgdir}/storage/identity")
    if ident is None:
        return "no nomadnet identity"
    dest = RNS.Destination(ident, RNS.Destination.IN, RNS.Destination.SINGLE, "nomadnetwork", "node")
    try:
        dest.announce(app_data=_nomadnet_node_name(cfgdir).encode("utf-8"))
    finally:
        RNS.Transport.deregister_destination(dest)
    return "announced"


@app.route("/api/announce", methods=["POST"])
def api_announce():
    """Manual announce. Nothing is restarted: Nomadnet and the LXMF bridge do not react to signals (a signal
    would only stop them), so the node is announced from here and the bridge announces itself every 10 minutes."""
    results = {}

    # Nomadnet node: announced from the dashboard (the owner of Reticulum)
    try:
        results["nomadnet"] = _announce_nomadnet()
    except Exception as e:
        results["nomadnet"] = f"error: {e}"

    # LXMF bridge: announces itself every 10 minutes (and at start), nothing to trigger
    results["lxmf"] = "automatic (every 10 min)"

    # NOEMA Chat: the LXMF address of this gateway's own chat (lives in this process)
    try:
        if _chat_router is None:
            _chat_init()
        if _chat_router is not None and _chat_dest is not None:
            _chat_router.announce(destination_hash=_chat_dest.hash)
            results["chat"] = "announced"
        else:
            results["chat"] = "chat not started"
    except Exception as e:
        results["chat"] = f"error: {e}"

    # lxmd Propagation Node: if active, restart triggers native announce_at_start
    try:
        if _svc_status_pair("lxmd")[0] == "active":
            _svc_ctl("lxmd", "restart")
            results["lxmd"] = "announced"
        else:
            results["lxmd"] = "stopped"
    except Exception as e:
        results["lxmd"] = f"error: {e}"

    return jsonify({"ok": True, "results": results})

@app.route("/api/rnpath")
def api_rnpath():
    import RNS as _rns
    h = request.args.get("hash","").strip().lower()
    if not h or len(h) not in (32, 64):
        return jsonify({"error": "Invalid hash — must be 64 hex chars"})
    try:
        dest_hash = bytes.fromhex(h)
        hops = _rns.Transport.hops_to(dest_hash)
        # Get next hop interface
        path_table = _rns.Transport.path_table
        entry = None
        for k, v in path_table.items():
            if k == dest_hash:
                entry = v
                break
        iface_name = None
        next_hop   = None
        if entry:
            # path_table entry structure varies by RNS version
            # Try to find interface object and next hop hash
            for item in (entry if hasattr(entry, '__iter__') else []):
                try:
                    if hasattr(item, 'name') and isinstance(item.name, str):
                        iface_name = item.name
                    elif isinstance(item, bytes) and len(item) in (16, 32):
                        next_hop = item.hex()
                except: pass
        return jsonify({"hash": h, "hops": hops, "interface": iface_name, "next_hop": next_hop})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route("/api/nodes")
def api_nodes():
    """
    Returns the list of all RNS nodes heard via announce, sorted by
    last_seen descending (most recent first).
    """
    try:
        with _node_tracker_lock:
            nodes = [dict(n) for n in _node_tracker.values()]
        for n in nodes:
            n["via"] = dict(_announce_via.get(n.get("hash"), {}))
            sig = _announce_sig.get(n.get("hash"))
            if sig:
                n["rssi"], n["snr"], n["sig_ts"] = sig["rssi"], sig["snr"], sig["ts"]
        nodes.sort(key=lambda n: n.get("last_seen", 0), reverse=True)
        return jsonify({"nodes": nodes, "total": len(nodes)})
    except Exception as e:
        return jsonify({"error": str(e), "nodes": [], "total": 0})


@app.route("/api/nodes/clear", methods=["POST"])
def api_nodes_clear():
    """Wipe the node tracker (in-memory + disk)."""
    with _node_tracker_lock:
        _node_tracker.clear()
    _nt_save()
    return jsonify({"ok": True})


@app.route("/api/air")
def api_air():
    """Packets the stack already accepted. Announces and everything else."""
    with _air_lock:
        rows = _air_rows()
        counts = {k: len(v) for k, v in _air_logs.items()}
    return jsonify({"packets": rows, "total": len(rows), "counts": counts})


@app.route("/api/air/clear", methods=["POST"])
def api_air_clear():
    with _air_lock:
        for bucket in _air_logs.values():
            bucket.clear()
    _air_save()
    return jsonify({"ok": True})



# ---------------------------------------------------------------------------
# PTY TERMINAL (browser-accessible bash shell)
# ---------------------------------------------------------------------------
import pty as _pty, os as _pty_os, select as _pty_sel, signal as _pty_sig
import fcntl as _pty_fcntl, struct as _pty_struct, termios as _pty_term
import subprocess as _pty_sub, threading as _pty_th, time as _pty_time

_pty_master_fd = None
_pty_proc      = None
_pty_lock      = threading.Lock()
_pty_clients   = []   # list of queue.Queue for SSE clients
_pty_clients_lock = threading.Lock()
import queue as _pty_queue


def _pty_broadcast(data: bytes):
    with _pty_clients_lock:
        dead = []
        for q in _pty_clients:
            try:
                q.put_nowait(data)
            except Exception:
                dead.append(q)
        for q in dead:
            _pty_clients.remove(q)


def _pty_reader():
    """Background thread: reads PTY master and broadcasts to SSE clients."""
    global _pty_master_fd
    while True:
        try:
            if _pty_master_fd is None:
                _pty_time.sleep(0.1)
                continue
            r, _, _ = _pty_sel.select([_pty_master_fd], [], [], 0.1)
            if r:
                data = _pty_os.read(_pty_master_fd, 4096)
                if data:
                    _pty_broadcast(data)
        except OSError:
            _pty_master_fd = None
            _pty_time.sleep(0.5)
        except Exception:
            _pty_time.sleep(0.1)


threading.Thread(target=_pty_reader, daemon=True).start()


def _pty_ensure():
    """Start PTY session if not running."""
    global _pty_master_fd, _pty_proc
    with _pty_lock:
        if _pty_proc and _pty_proc.poll() is None:
            return True
        master, slave = _pty.openpty()
        env = _pty_os.environ.copy()
        env["TERM"] = "xterm-256color"
        proc = _pty_sub.Popen(
            ["/bin/bash", "--login"],
            stdin=slave, stdout=slave, stderr=slave,
            close_fds=True, env=env,
            preexec_fn=_pty_os.setsid,
        )
        _pty_os.close(slave)
        _pty_master_fd = master
        _pty_proc = proc
        return True


@app.route("/api/pty/start", methods=["POST"])
def pty_start():
    _pty_ensure()
    return jsonify({"ok": True})


@app.route("/api/pty/input", methods=["POST"])
def pty_input():
    global _pty_master_fd
    _pty_ensure()
    data = request.get_json()
    text = data.get("data", "")
    if _pty_master_fd is not None and text:
        try:
            _pty_os.write(_pty_master_fd, text.encode())
        except OSError:
            pass
    return jsonify({"ok": True})


@app.route("/api/pty/resize", methods=["POST"])
def pty_resize():
    global _pty_master_fd
    data = request.get_json()
    rows = int(data.get("rows", 24))
    cols = int(data.get("cols", 80))
    if _pty_master_fd is not None:
        try:
            fcntl_val = struct.pack("HHHH", rows, cols, 0, 0)
            import fcntl, termios
            fcntl.ioctl(_pty_master_fd, termios.TIOCSWINSZ, fcntl_val)
        except Exception:
            pass
    return jsonify({"ok": True})


@app.route("/api/pty/stream")
def pty_stream():
    """SSE endpoint — streams PTY output to browser."""
    _pty_ensure()
    q = _pty_queue.Queue(maxsize=512)
    with _pty_clients_lock:
        _pty_clients.append(q)

    def generate():
        import base64
        yield "data: ready\n\n"
        try:
            while True:
                try:
                    chunk = q.get(timeout=15)
                    encoded = base64.b64encode(chunk).decode()
                    yield f"data: {encoded}\n\n"
                except _pty_queue.Empty:
                    yield ": heartbeat\n\n"
        except GeneratorExit:
            pass
        finally:
            with _pty_clients_lock:
                try:
                    _pty_clients.remove(q)
                except ValueError:
                    pass

    from flask import Response
    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache",
                             "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------------------
# END PTY TERMINAL
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# SDR SPECTRUM MONITOR (optional — RTL-SDR via rtl_power, manually started)
#
# Hardware: any RTL2832U-based dongle (R820T2, R828D, etc.) — that's what
# `rtl_power` and librtlsdr talk to. Tested against an RTL-SDR Blog V4
# (R828D tuner); older/plain RTL-SDR dongles work the same way, no code
# changes needed, just re-check `rtl_test -t` for that dongle's own gain
# table. A non-RTL2832U SDR (HackRF, Airspy, SDRplay) is NOT compatible —
# those don't speak librtlsdr/rtl_power at all and would need a different
# capture tool and a different CSV/output format to parse here.
#
# Not a systemd service and not auto-started: continuous rtl_power sweeps
# cost real CPU, and this dashboard also has to run on weak boards (Orange
# Pi Zero, 512MB). The subprocess lives only as long as the dashboard
# process itself wants it — started/stopped from the SDR tab, same as the
# PTY terminal above.
# ---------------------------------------------------------------------------
_sdr_proc = None
_sdr_lock = threading.Lock()
_sdr_history = deque(maxlen=150)  # ~5 min at 2s/sweep
_sdr_seq = 0
_sdr_meta = {}
_sdr_error = None
_sdr_floor = []  # per-bin leaky-minimum tracker, see _sdr_update_floor()

# Common LoRa ISM sub-bands: (lo_hz, hi_hz, label) — used to auto-pick a
# sensible sweep range from whatever frequency the RNode interface is
# actually configured for.
_SDR_BANDS = [
    (863_000_000, 870_000_000, "EU868"),
    (902_000_000, 928_000_000, "US915 / AU915"),
    (470_000_000, 510_000_000, "CN470"),
    (779_000_000, 787_000_000, "CN779"),
    (433_050_000, 434_790_000, "EU433"),
    (920_000_000, 923_000_000, "JP920"),
]


def _sdr_rtl_power_bin():
    return _shutil.which("rtl_power") or (
        "/usr/local/bin/rtl_power" if os.path.exists("/usr/local/bin/rtl_power") else None
    )





def _sdr_detect_band():
    """Read the RNode interface's configured frequency from .reticulum/config
    and match it to a known LoRa ISM band. Falls back to EU868."""
    try:
        import re
        text = open(f"{_HOME}/.reticulum/config").read()
        for m in re.finditer(r'^\s*\[\[([^\]]+)\]\](.*?)(?=^\s*\[\[|\Z)', text, re.MULTILINE | re.DOTALL):
            params = {}
            for line in m.group(2).splitlines():
                line = line.strip()
                if '=' in line and not line.startswith('#'):
                    k, v = line.split('=', 1)
                    params[k.strip()] = v.strip()
            freq = params.get("frequency")
            if not freq:
                continue
            try:
                freq_hz = int(float(freq))
            except ValueError:
                continue
            for lo, hi, label in _SDR_BANDS:
                if lo <= freq_hz <= hi:
                    return {"label": label, "start": lo, "stop": hi, "detected_freq": freq_hz}
    except Exception:
        pass
    return {"label": "EU868 (default — no RNode frequency found)", "start": 863_000_000,
            "stop": 870_000_000, "detected_freq": None}


def _sdr_scrub_dc_spike(bins, width=2):
    """R820x tuners leak LO energy right at the center of whatever frequency
    they're retuned to. rtl_power has to retune (hop) to cover a band wider
    than the dongle's own ~2.4MHz bandwidth, so that leakage lands at the
    same known bin — the middle of THIS hop's own bins — on every single
    sweep, showing up as a fixed, fake-looking vertical line in the
    waterfall. We know exactly where it is (we don't need to detect it), so
    blank a couple of bins around it via linear interpolation instead of
    plotting it. (rtl_power's own `-c` crop trims hop *edges*, for the
    unrelated filter-rolloff artifact — it doesn't touch this.)"""
    n = len(bins)
    if n < width * 2 + 3:
        return bins
    c = n // 2
    lo, hi = c - width, c + width + 1
    left = bins[lo - 1] if lo > 0 else bins[hi]
    right = bins[hi] if hi < n else bins[lo - 1]
    span = hi - lo + 1
    for i in range(lo, hi):
        t = (i - lo + 1) / span
        bins[i] = left + (right - left) * t
    return bins


def _sdr_update_floor(bins):
    """Any persistent, always-on artifact — the R820x DC spike included,
    whichever bin it actually lands on — reads elevated on literally every
    sweep. A real LoRa packet or other transmission doesn't: it comes and
    goes. So instead of guessing where a fixed artifact sits geometrically,
    track a per-bin 'floor' that snaps down instantly to any new low reading
    (so it always finds the true noise floor) and creeps back up slowly
    otherwise (so it can recover if a channel that was busy goes quiet).
    Subtracting this floor from each sweep zeroes out anything that's
    always there, leaving only what actually changes — real activity."""
    global _sdr_floor
    if len(_sdr_floor) != len(bins):
        _sdr_floor = list(bins)
        return [0.0] * len(bins)
    rel = [0.0] * len(bins)
    floor = _sdr_floor
    for i, v in enumerate(bins):
        f = floor[i]
        f = v if v < f else f + (v - f) * 0.01
        floor[i] = f
        rel[i] = v - f
    return rel


def _sdr_reader(proc):
    """Background thread: reads rtl_power's CSV lines from stdout and groups
    hop-lines that share one timestamp (wide bands need several hops per
    sweep, since the dongle's own bandwidth is ~2.4MHz) into one combined
    spectrum row before pushing it into the history buffer."""
    global _sdr_seq
    group_key = None
    group_rows = []  # (freq_low, freq_high, bin_size, bins)

    def flush():
        nonlocal group_rows
        global _sdr_seq
        if not group_rows:
            return
        import time as _t
        group_rows.sort(key=lambda r: r[0])
        bins = []
        for _, _, _, row_bins in group_rows:
            bins.extend(_sdr_scrub_dc_spike(row_bins))
        _sdr_seq += 1
        _sdr_history.append({
            "seq": _sdr_seq,
            "ts": _t.time(),
            "freq_start": group_rows[0][0],
            "freq_stop": group_rows[-1][1],
            "bin_size": group_rows[0][2],
            "bins": bins,
            "bins_rel": _sdr_update_floor(bins),
        })
        group_rows = []

    try:
        for line in iter(proc.stdout.readline, ''):
            if not line:
                break
            line = line.strip()
            if not line:
                continue
            parts = line.split(', ')
            if len(parts) < 7:
                continue
            try:
                key = (parts[0], parts[1])
                freq_low = int(parts[2])
                freq_high = int(parts[3])
                bin_size = float(parts[4])
                bins = [float(x) for x in parts[6:]]
            except ValueError:
                continue
            if group_key is not None and key != group_key:
                flush()
            group_key = key
            group_rows.append((freq_low, freq_high, bin_size, bins))
    except Exception:
        pass
    finally:
        flush()


def _sdr_start(gain=40, freq_start=None, freq_stop=None, label=None):
    global _sdr_proc, _sdr_meta, _sdr_error, _sdr_floor
    _sdr_scan_full_stop()  # mutually exclusive with packet-detect/scan mode — same USB dongle
    with _sdr_lock:
        if _sdr_proc and _sdr_proc.poll() is None:
            return True, None
        rtl_power_bin = _sdr_rtl_power_bin()
        if not rtl_power_bin:
            _sdr_error = "rtl_power not found — install RTL-SDR tools first"
            return False, _sdr_error
        is_preset = bool(freq_start and freq_stop)
        if is_preset:
            # explicit preset (e.g. a protocol's known sub-band) overrides
            # the auto-detected full ISM band
            band = {"label": label or "custom", "start": int(freq_start),
                    "stop": int(freq_stop), "detected_freq": None}
        else:
            band = _sdr_detect_band()
        # Finer step on a narrow preset (e.g. Meshtastic EU868's 250kHz
        # allocation) — 10kHz across a wide multi-MHz sweep keeps hop count
        # sane, but the same step across a narrow band would only be ~25
        # bins wide, too coarse to be useful.
        span = band["stop"] - band["start"]
        step = 1_000 if span <= 1_000_000 else 10_000
        # -c 20%: crop each hop's edges (with overlap) — fixes the filter-
        # rolloff artifact at hop boundaries. The DC spike at each hop's
        # center is a separate thing, handled by _sdr_update_floor() instead.
        cmd = [rtl_power_bin, "-f", f"{band['start']}:{band['stop']}:{step}",
               "-i", "2", "-e", "86400", "-g", str(gain), "-c", "20%", "-"]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, bufsize=1)
        except Exception as e:
            _sdr_error = str(e)
            return False, _sdr_error
        _sdr_proc = proc
        _sdr_error = None
        _sdr_history.clear()
        _sdr_floor = []
        _sdr_meta = {"band": band["label"], "freq_start": band["start"],
                     "freq_stop": band["stop"], "step": step, "gain": gain,
                     "detected_freq": band["detected_freq"], "is_preset": is_preset}
        threading.Thread(target=_sdr_reader, args=(proc,), daemon=True).start()
        return True, None


def _sdr_stop():
    global _sdr_proc, _sdr_floor
    with _sdr_lock:
        if _sdr_proc and _sdr_proc.poll() is None:
            try:
                _sdr_proc.terminate()
                _sdr_proc.wait(timeout=3)
            except Exception:
                try:
                    _sdr_proc.kill()
                except Exception:
                    pass
        _sdr_proc = None
        # Otherwise a stale sweep from before Stop keeps coming back from
        # /api/sdr/spectrum — on the next page load too, since it's just
        # reading this same buffer — looking like it's still running.
        _sdr_history.clear()
        _sdr_floor = []
        return True


# Realtek RTL2832U family — what almost every RTL-SDR stick enumerates as.
_SDR_USB_PIDS = ("2832", "2838", "2839", "2837", "2836", "2830")


def _sdr_usb_present():
    """Detect RTL-SDR stick without claiming it (sysfs first, then lsusb)."""
    try:
        import glob as _glob
        for vend in _glob.glob("/sys/bus/usb/devices/*/idVendor"):
            try:
                if open(vend).read().strip().lower() != "0bda":
                    continue
                prod_path = vend.replace("idVendor", "idProduct")
                prod = open(prod_path).read().strip().lower()
                if prod in _SDR_USB_PIDS:
                    return f"0bda:{prod}"
            except Exception:
                continue
    except Exception:
        pass
    try:
        r = subprocess.run(
            ["lsusb"], capture_output=True, text=True, timeout=3
        )
        out = (r.stdout or "").lower()
    except Exception:
        out = ""
    for pid in _SDR_USB_PIDS:
        token = f"0bda:{pid}"
        if token in out:
            return token
    # Some images omit usbutils; string match still helps when lsusb works
    # but uses a verbose product name without the hex id on the same line.
    if any(s in out for s in ("rtl283", "rtl-sdr", "rtl sdr", "realtek")):
        if "0bda" in out or "rtl283" in out or "rtl-sdr" in out or "rtl sdr" in out:
            return "rtl-sdr"
    return None


def _sdr_receiver_info():
    """Is an RTL-SDR USB dongle present? (tools installed ≠ stick plugged in).

    If waterfall/packet mode is already talking to the stick, that counts as
    connected even when USB enumeration is flaky (no lsusb, odd product strings).
    """
    try:
        if _sdr_proc is not None and _sdr_proc.poll() is None:
            return {"connected": True, "detail": "in_use"}
    except Exception:
        pass
    try:
        if _sdr_pkt_proc is not None and _sdr_pkt_proc.poll() is None:
            return {"connected": True, "detail": "in_use"}
    except Exception:
        pass
    try:
        if _sdr_scan_is_active():
            return {"connected": True, "detail": "in_use"}
    except Exception:
        pass
    found = _sdr_usb_present()
    if found:
        return {"connected": True, "detail": found}
    return {"connected": False, "detail": "missing"}


@app.route("/api/sdr/status")
def sdr_status():
    running = _sdr_proc is not None and _sdr_proc.poll() is None
    rx = _sdr_receiver_info()
    if running and not rx.get("connected"):
        rx = {"connected": True, "detail": "in_use"}
    return jsonify({
        "running": running, "meta": _sdr_meta, "error": _sdr_error,
        "installed": _sdr_rtl_power_bin() is not None,
        "receiver": rx,
    })


@app.route("/api/sdr/start", methods=["POST"])
def sdr_start():
    data = request.get_json(silent=True) or {}
    gain = data.get("gain", 40)
    try:
        gain = float(gain)
    except (TypeError, ValueError):
        gain = 40
    freq_start = data.get("freq_start")
    freq_stop = data.get("freq_stop")
    label = data.get("label")
    try:
        freq_start = int(freq_start) if freq_start else None
        freq_stop = int(freq_stop) if freq_stop else None
    except (TypeError, ValueError):
        freq_start = freq_stop = None
    ok, err = _sdr_start(gain=gain, freq_start=freq_start, freq_stop=freq_stop, label=label)
    return jsonify({"ok": ok, "error": err, "meta": _sdr_meta})


@app.route("/api/sdr/stop", methods=["POST"])
def sdr_stop():
    _sdr_stop()
    return jsonify({"ok": True})


@app.route("/api/sdr/spectrum")
def sdr_spectrum():
    n = int(request.args.get("n", 60))
    return jsonify({
        "running": _sdr_proc is not None and _sdr_proc.poll() is None,
        "meta": _sdr_meta,
        "history": list(_sdr_history)[-n:],
    })


# User-saved custom ranges (name + freq_start/freq_stop/gain), kept on disk
# instead of localStorage so they're the same from any device/browser that
# opens the dashboard.
SDR_PRESETS_FILE = f"{_HOME}/dashboard/sdr_presets.json"


def _sdr_presets_load():
    import json as _j
    try:
        return _j.load(open(SDR_PRESETS_FILE))
    except Exception:
        return []


def _sdr_presets_save(presets):
    import json as _j
    os.makedirs(os.path.dirname(SDR_PRESETS_FILE), exist_ok=True)
    _j.dump(presets, open(SDR_PRESETS_FILE, "w"), indent=2, ensure_ascii=False)


@app.route("/api/sdr/presets")
def sdr_presets_list():
    return jsonify(_sdr_presets_load())


@app.route("/api/sdr/presets", methods=["POST"])
def sdr_presets_add():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    try:
        freq_start = int(data.get("freq_start"))
        freq_stop = int(data.get("freq_stop"))
        gain = float(data.get("gain", 40))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid freq_start/freq_stop/gain"}), 400
    if not name:
        return jsonify({"error": "name required"}), 400
    if freq_stop <= freq_start:
        return jsonify({"error": "freq_stop must be greater than freq_start"}), 400
    presets = [p for p in _sdr_presets_load() if p.get("name") != name]
    presets.append({"name": name, "freq_start": freq_start, "freq_stop": freq_stop, "gain": gain})
    _sdr_presets_save(presets)
    return jsonify({"ok": True, "presets": presets})


@app.route("/api/sdr/presets/<name>", methods=["DELETE"])
def sdr_presets_delete(name):
    presets = [p for p in _sdr_presets_load() if p.get("name") != name]
    _sdr_presets_save(presets)
    return jsonify({"ok": True, "presets": presets})


# ---------------------------------------------------------------------------
# LoRa PACKET DETECT MODE (rtl_sdr | lorarx) — separate pipeline from the
# rtl_power waterfall above, mutually exclusive with it (both want the same
# USB dongle). lorarx (dxlAPRS, OE5DXL) actually demodulates LoRa PHY frames
# — SF/BW/CR/level/SNR per packet — instead of just measuring RF power.
#
# Metadata only: lorarx's raw payload bytes are discarded on arrival and
# never stored, parsed, or decrypted. This reports "a LoRa packet matching
# these PHY parameters was heard", not what it said.
# ---------------------------------------------------------------------------
_sdr_pkt_proc = None
_sdr_pkt_log = deque(maxlen=200)
_sdr_pkt_meta = {}
_sdr_pkt_port = 47100  # local-only UDP port lorarx's -J output is sent to

# Known LoRa mesh protocol PHY profiles.
# - Meshtastic's LongFast (its default, public channel preset) is
#   SF11/BW250kHz — confirmed against Meshtastic's own docs.
# - MeshCore has no algorithmic default the way Meshtastic does (users set
#   frequency/SF/BW by hand, per node) — but as of late 2025 the community
#   settled on de-facto regional conventions confirmed across MeshCore
#   community docs: US/Canada is specifically 910.525 MHz / SF7 / BW62.5
#   (their official "Recommended" preset); EU/UK is BW62.5 / SF8 "for
#   pretty much all of Europe and the UK", but with no single agreed
#   frequency to point at (unlike Meshtastic's slot hash) — offered as a
#   Scan preset across the EU868 band instead of one fixed frequency.
# World + RU community centers. Frontend usually sends explicit freq/bw;
# keys remain for older clients and Scan presets. SF in the label is the
# community modem preset — the demodulator still listens on SF7–12 at once.
_SDR_PROTOCOL_PRESETS = {
    # Meshtastic
    "meshtastic_eu868": {"freq": 869_525_000, "sf": 11, "bw_code": 8, "label": "Meshtastic EU868 (869.525 / BW250)"},
    "meshtastic_eu433": {"freq": 433_875_000, "sf": 11, "bw_code": 8, "label": "Meshtastic EU433 (433.875 / BW250)"},
    "meshtastic_us915": {"freq": 906_875_000, "sf": 11, "bw_code": 8, "label": "Meshtastic US (906.875 / BW250)"},
    "meshtastic_ru_slot2": {"freq": 869_075_000, "sf": 11, "bw_code": 8, "label": "Meshtastic RU slot2 (869.075 / BW250)"},
    "meshtastic_nsk": {"freq": 868_825_000, "sf": 8, "bw_code": 8, "label": "Meshtastic Novosibirsk (868.825 / BW250)"},
    "meshtastic_ru": {"freq": 869_075_000, "sf": 11, "bw_code": 8, "label": "Meshtastic RU (869.075 / BW250)"},
    "meshtastic_anz": {"freq": 919_875_000, "sf": 11, "bw_code": 8, "label": "Meshtastic ANZ (919.875 / BW250)"},
    "meshtastic_nz865": {"freq": 865_250_000, "sf": 11, "bw_code": 8, "label": "Meshtastic NZ_865 (865.250 / BW250)"},
    "meshtastic_ua868": {"freq": 868_300_000, "sf": 11, "bw_code": 8, "label": "Meshtastic UA_868 (868.300 / BW250)"},
    "meshtastic_jp": {"freq": 920_800_000, "sf": 11, "bw_code": 8, "label": "Meshtastic JP (920.800 / BW250)"},
    "meshtastic_kr": {"freq": 921_900_000, "sf": 11, "bw_code": 8, "label": "Meshtastic KR (921.900 / BW250)"},
    "meshtastic_tw": {"freq": 923_200_000, "sf": 11, "bw_code": 8, "label": "Meshtastic TW/SG (923.200 / BW250)"},
    "meshtastic_in": {"freq": 865_062_500, "sf": 11, "bw_code": 8, "label": "Meshtastic IN (865.0625 / BW250)"},
    # MeshCore (official app API + RU city tables)
    "meshcore_us915": {"freq": 910_525_000, "sf": 7, "bw_code": 6, "label": "MeshCore US/Canada (910.525 / BW62.5)"},
    "meshcore_us": {"freq": 910_525_000, "sf": 7, "bw_code": 6, "label": "MeshCore US/Canada (910.525 / BW62.5)"},
    "meshcore_eu_uk": {"freq": 869_618_000, "sf": 8, "bw_code": 6, "label": "MeshCore EU/UK Narrow (869.618 / BW62.5)"},
    "meshcore_eu868": {"freq": 869_618_000, "sf": 8, "bw_code": 6, "label": "MeshCore EU/UK Narrow (869.618 / BW62.5)"},
    "meshcore_mow": {"freq": 868_731_000, "sf": 7, "bw_code": 6, "label": "MeshCore Moscow (868.731 / BW62.5)"},
    "meshcore_spb": {"freq": 868_856_000, "sf": 7, "bw_code": 6, "label": "MeshCore SPb (868.856 / BW62.5)"},
    "meshcore_cz": {"freq": 869_432_000, "sf": 7, "bw_code": 6, "label": "MeshCore Czechia (869.432 / BW62.5)"},
    "meshcore_au": {"freq": 915_800_000, "sf": 10, "bw_code": 8, "label": "MeshCore Australia (915.800 / BW250)"},
    "meshcore_au_n": {"freq": 916_575_000, "sf": 7, "bw_code": 6, "label": "MeshCore Australia Narrow (916.575 / BW62.5)"},
    "meshcore_nz": {"freq": 917_375_000, "sf": 7, "bw_code": 6, "label": "MeshCore NZ Narrow (917.375 / BW62.5)"},
    "meshcore_br": {"freq": 923_125_000, "sf": 8, "bw_code": 6, "label": "MeshCore Brazil (923.125 / BW62.5)"},
    "meshcore_vn": {"freq": 920_250_000, "sf": 8, "bw_code": 6, "label": "MeshCore Vietnam Narrow (920.250 / BW62.5)"},
    "meshcore_eu433": {"freq": 433_650_000, "sf": 8, "bw_code": 6, "label": "MeshCore EU 433 (433.650 / BW62.5)"},
    # Reticulum / RNode
    "reticulum_mow": {"freq": 868_825_000, "sf": 7, "bw_code": 7, "label": "Reticulum Moscow (868.825 / BW125)"},
    "reticulum_eu_868": {"freq": 868_000_000, "sf": 7, "bw_code": 7, "label": "Reticulum EU typical (868.000 / BW125)"},
    "reticulum_eu_869525": {"freq": 869_525_000, "sf": 7, "bw_code": 7, "label": "Reticulum EU alt (869.525 / BW125)"},
    "reticulum_us": {"freq": 914_875_000, "sf": 8, "bw_code": 7, "label": "RNode US default (914.875 / BW125)"},
    "reticulum_ua": {"freq": 868_300_000, "sf": 7, "bw_code": 7, "label": "Reticulum UA typical (868.300 / BW125)"},
    "reticulum_433": {"freq": 433_575_000, "sf": 7, "bw_code": 7, "label": "Reticulum 433 typical (433.575 / BW125)"},
}


def _sdr_rtl_sdr_bin():
    return _shutil.which("rtl_sdr") or (
        "/usr/local/bin/rtl_sdr" if os.path.exists("/usr/local/bin/rtl_sdr") else None
    )


def _sdr_lorarx_bin():
    return _shutil.which("lorarx") or (
        "/usr/local/bin/lorarx" if os.path.exists("/usr/local/bin/lorarx") else None
    )


def _sdr_pkt_udp_listener(proc, freq):
    import socket, json as _j, time as _t
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(1.0)
    try:
        sock.bind(("127.0.0.1", _sdr_pkt_port))
    except Exception:
        return
    try:
        while proc.poll() is None:
            try:
                data, _addr = sock.recvfrom(65536)
            except socket.timeout:
                continue
            except Exception:
                break
            try:
                pkt = _j.loads(data.decode("utf-8", "ignore"))
            except Exception:
                continue
            pkt.pop("payload", None)  # metadata only — never kept, parsed, or decrypted
            pkt["ts"] = _t.time()
            pkt["freq"] = freq  # which listen frequency caught it — matters once scanning cycles several
            _sdr_pkt_log.appendleft(pkt)
    finally:
        sock.close()


def _sdr_pkt_start(freq, sf, bw_code, gain=40, clear_log=True):
    global _sdr_pkt_proc, _sdr_error
    _sdr_stop()  # mutually exclusive with waterfall mode — same USB dongle
    with _sdr_lock:
        if _sdr_pkt_proc and _sdr_pkt_proc.poll() is None:
            return True, None
        rtl_sdr_bin = _sdr_rtl_sdr_bin()
        lorarx_bin = _sdr_lorarx_bin()
        if not rtl_sdr_bin or not lorarx_bin:
            missing = []
            if not rtl_sdr_bin: missing.append("rtl_sdr")
            if not lorarx_bin: missing.append("lorarx")
            _sdr_error = f"{' and '.join(missing)} not found — install RTL-SDR + lorarx tools first"
            return False, _sdr_error
        samplerate = 1_000_000
        # lorarx supports stacking multiple -s flags to run several
        # spreading-factor demodulators on the same capture at once — so
        # rather than making the user guess/try SF7..SF12 one at a time
        # (as manual troubleshooting on real hardware required), always
        # listen on all of them simultaneously. `sf` is kept as a parameter
        # only for display in the status line / packet log.
        sf_flags = " ".join(f"-s {v}" for v in (12, 11, 10, 9, 8, 7))
        cmd = (
            f'"{rtl_sdr_bin}" -f {int(freq)} -s {samplerate} -g {gain} - | '
            f'"{lorarx_bin}" -i /dev/stdin -f u8 -v -b {int(bw_code)} {sf_flags} '
            f'-r {samplerate} -J 127.0.0.1:{_sdr_pkt_port}'
        )
        try:
            proc = subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, preexec_fn=os.setsid)
        except Exception as e:
            _sdr_error = str(e)
            return False, _sdr_error
        _sdr_pkt_proc = proc
        _sdr_error = None
        if clear_log:
            _sdr_pkt_log.clear()
        threading.Thread(target=_sdr_pkt_udp_listener, args=(proc, freq), daemon=True).start()
        return True, None


def _sdr_pkt_stop(clear_log=True):
    global _sdr_pkt_proc
    with _sdr_lock:
        if _sdr_pkt_proc and _sdr_pkt_proc.poll() is None:
            import signal as _signal
            try:
                os.killpg(os.getpgid(_sdr_pkt_proc.pid), _signal.SIGTERM)
                _sdr_pkt_proc.wait(timeout=3)
            except Exception:
                try:
                    os.killpg(os.getpgid(_sdr_pkt_proc.pid), _signal.SIGKILL)
                except Exception:
                    pass
        _sdr_pkt_proc = None
        if clear_log:
            _sdr_pkt_log.clear()


# --- Scan mode: cycle through several frequencies automatically instead of
# needing the exact one up front (e.g. Meshtastic's actual channel/slot
# frequency isn't always the well-known default — it depends on channel
# name/PSK). Each frequency gets `dwell` seconds of real listening via the
# same _sdr_pkt_start/_sdr_pkt_stop as a single-frequency session, cycling
# continuously; packets accumulate into the same log across the whole scan,
# each tagged with which frequency caught it.
_sdr_scan_thread = None
_sdr_scan_stop_evt = threading.Event()
_sdr_scan_meta = {}


def _sdr_scan_is_active():
    return _sdr_scan_thread is not None and _sdr_scan_thread.is_alive()


def _sdr_scan_worker(freqs, sf, bw_code, gain, dwell):
    idx = 0
    while not _sdr_scan_stop_evt.is_set():
        freq = freqs[idx % len(freqs)]
        _sdr_scan_meta["current_index"] = idx % len(freqs)
        _sdr_scan_meta["current_freq"] = freq
        ok, _err = _sdr_pkt_start(freq, sf, bw_code, gain, clear_log=False)
        if not ok:
            break  # e.g. tools went missing mid-scan — no point spinning forever
        _sdr_scan_stop_evt.wait(dwell)
        _sdr_pkt_stop(clear_log=False)
        idx += 1


def _sdr_scan_start(freq_start, freq_stop, step, sf, bw_code, gain, dwell):
    global _sdr_scan_thread, _sdr_scan_meta
    _sdr_scan_full_stop()
    _sdr_pkt_stop(clear_log=True)  # fresh log for this new scan
    freqs = list(range(int(freq_start), int(freq_stop) + 1, int(step)))
    if not freqs:
        return False, "invalid frequency range"
    _sdr_scan_stop_evt.clear()
    _sdr_scan_meta = {"freq_start": freq_start, "freq_stop": freq_stop, "step": step,
                       "sf": sf, "bw_code": bw_code, "gain": gain, "dwell": dwell,
                       "n_freqs": len(freqs), "current_index": 0, "current_freq": freqs[0]}
    _sdr_scan_thread = threading.Thread(target=_sdr_scan_worker, args=(freqs, sf, bw_code, gain, dwell), daemon=True)
    _sdr_scan_thread.start()
    return True, None


def _sdr_scan_full_stop():
    global _sdr_scan_thread
    _sdr_scan_stop_evt.set()
    t = _sdr_scan_thread
    if t:
        t.join(timeout=5)
    _sdr_scan_thread = None
    _sdr_pkt_stop(clear_log=False)


@app.route("/api/sdr/packets/start", methods=["POST"])
def sdr_packets_start():
    global _sdr_pkt_meta
    _sdr_scan_full_stop()  # a leftover scan thread would otherwise keep cycling its own
                            # frequency in the background and stop/override this single-freq session
    data = request.get_json(silent=True) or {}
    gain = data.get("gain", 40)
    try:
        gain = float(gain)
    except (TypeError, ValueError):
        gain = 40
    preset_key = data.get("preset")
    if preset_key and preset_key in _SDR_PROTOCOL_PRESETS:
        p = _SDR_PROTOCOL_PRESETS[preset_key]
        freq, sf, bw_code, label = p["freq"], p["sf"], p["bw_code"], p["label"]
    else:
        try:
            freq = int(data.get("freq"))
            sf = int(data.get("sf"))
            bw_code = int(data.get("bw_code"))
        except (TypeError, ValueError):
            return jsonify({"error": "invalid freq/sf/bw_code"}), 400
        if not (5 <= sf <= 12) or not (0 <= bw_code <= 9):
            return jsonify({"error": "sf must be 5-12, bw_code must be 0-9"}), 400
        label = str(data.get("label") or "custom")
    ok, err = _sdr_pkt_start(freq, sf, bw_code, gain)
    _sdr_pkt_meta = {"freq": freq, "sf": sf, "bw_code": bw_code, "label": label, "gain": gain}
    return jsonify({"ok": ok, "error": err, "meta": _sdr_pkt_meta})


@app.route("/api/sdr/packets/stop", methods=["POST"])
def sdr_packets_stop():
    _sdr_pkt_stop()
    return jsonify({"ok": True})


@app.route("/api/sdr/packets")
def sdr_packets_list():
    scanning = _sdr_scan_is_active()
    running = scanning or (_sdr_pkt_proc is not None and _sdr_pkt_proc.poll() is None)
    rx = _sdr_receiver_info()
    if running and not rx.get("connected"):
        rx = {"connected": True, "detail": "in_use"}
    return jsonify({
        "running": running,
        "scanning": scanning,
        "meta": _sdr_scan_meta if scanning else _sdr_pkt_meta,
        "installed": _sdr_rtl_sdr_bin() is not None and _sdr_lorarx_bin() is not None,
        "receiver": rx,
        "packets": list(_sdr_pkt_log)[:100],
    })


@app.route("/api/sdr/packets/clear", methods=["POST"])
def sdr_packets_clear():
    _sdr_pkt_log.clear()
    return jsonify({"ok": True})


@app.route("/api/sdr/scan/start", methods=["POST"])
def sdr_scan_start():
    data = request.get_json(silent=True) or {}
    try:
        freq_start = int(data.get("freq_start"))
        freq_stop = int(data.get("freq_stop"))
        step = int(data.get("step", 50_000))
        sf = int(data.get("sf", 11))
        bw_code = int(data.get("bw_code", 8))
        gain = float(data.get("gain", 40))
        dwell = float(data.get("dwell", 3))
    except (TypeError, ValueError):
        return jsonify({"error": "invalid scan parameters"}), 400
    if freq_stop <= freq_start or step <= 0:
        return jsonify({"error": "freq_stop must be greater than freq_start, step must be positive"}), 400
    if not (5 <= sf <= 12) or not (0 <= bw_code <= 9):
        return jsonify({"error": "sf must be 5-12, bw_code must be 0-9"}), 400
    ok, err = _sdr_scan_start(freq_start, freq_stop, step, sf, bw_code, gain, dwell)
    return jsonify({"ok": ok, "error": err, "meta": _sdr_scan_meta})


@app.route("/api/sdr/scan/stop", methods=["POST"])
def sdr_scan_stop():
    _sdr_scan_full_stop()
    return jsonify({"ok": True})

# ---------------------------------------------------------------------------
# END SDR SPECTRUM MONITOR
# ---------------------------------------------------------------------------

@app.route("/api/rnode/interference")
def rnode_interference():
    """List of detected noise spike events, newest first."""
    return jsonify({
        "events": list(_interference_events),
        "threshold_db": _INTERFERENCE_THRESHOLD_DB,
        "baseline_window": _BASELINE_WINDOW,
    })


@app.route("/api/rnode/interference/clear", methods=["POST"])
def rnode_interference_clear():
    _interference_events.clear()
    return jsonify({"ok": True})


@app.route("/api/rnode/activity")
def rnode_activity():
    """RF packet activity log — last 200 received packets with RSSI/SNR."""
    n = min(int(request.args.get("n", 50)), 200)
    return jsonify({"events": list(_rf_activity_log)[:n]})


@app.route("/api/rnode/activity/clear", methods=["POST"])
def rnode_activity_clear():
    _rf_activity_log.clear()
    return jsonify({"ok": True})


@app.route("/api/nodes/debug")
def api_nodes_debug():
    """Debug: show announce handler registration state."""
    try:
        import RNS as _rns
        handlers = [type(h).__name__ for h in _rns.Transport.announce_handlers]
        return jsonify({
            "announce_handlers": handlers,
            "call_count": _NodeAnnounceHandler.call_count,
            "tracker_size": len(_node_tracker),
        })
    except Exception as e:
        return jsonify({"error": str(e)})

# ---------------------------------------------------------------------------
# END NODE TRACKER
# ---------------------------------------------------------------------------

@app.route("/api/rnode/rf_stats")
def rnode_rf_stats():
    """
    Last-known RSSI/SNR per RNode interface, latched by the background
    watcher above. This only works at all because dashboard.py owns the
    Reticulum instance directly (see the module-level init at the top of
    this file) — a shared-instance client process can never see these
    attributes, only the real owner.

    A value stays None until the RNode has received at least one packet
    since dashboard started — that's a hardware fact, not a bug.
    """
    try:
        import RNS
        result = []
        seen_names = set()
        for i in RNS.Transport.interfaces:
            if hasattr(i, "r_stat_rssi"):
                name = str(getattr(i, "name", "?"))
                seen_names.add(name)
                with _rnode_rf_stats_lock:
                    latched = _rnode_last_rf_stats.get(name, {"rssi": None, "snr": None})
                result.append({"name": name, "rssi": latched["rssi"], "snr": latched["snr"]})
        return jsonify({"interfaces": result})
    except Exception as e:
        return jsonify({"error": str(e), "interfaces": []})

_SYS_VERSIONS = None


def _get_sys_versions():
    global _SYS_VERSIONS
    if _SYS_VERSIONS is not None:
        return _SYS_VERSIONS
    import platform as _plat
    rns_v = getattr(_RNS_global, "__version__", None)
    if not rns_v:
        rns_v, _ = sh(f"{_RNS_BIN}/python3 -c 'import RNS; print(RNS.__version__)' 2>/dev/null")
    _SYS_VERSIONS = (rns_v or "—", _plat.python_version() or "—")
    return _SYS_VERSIONS


@app.route("/api/system")
def system():
    cpu = str(_cpu_percent)
    rt, ru = 1, 0
    try:
        meminfo = {}
        with open("/proc/meminfo") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    meminfo[parts[0].rstrip(":")] = int(parts[1])
        mt = meminfo.get("MemTotal", 0)
        ma = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
        if mt > 0:
            rt = max(1, mt // 1024)
            ru = max(0, (mt - ma) // 1024)
    except Exception:
        mem, _ = sh("LC_ALL=C free -m | awk '/^Mem:/{print $2,$3}'")
        try: rt, ru = map(int, mem.split())
        except Exception: rt, ru = 1, 0
    dt, du = 1, 0
    try:
        st_vfs = os.statvfs("/")
        dt = max(1, (st_vfs.f_blocks * st_vfs.f_frsize) // 1048576)
        du = max(0, ((st_vfs.f_blocks - st_vfs.f_bfree) * st_vfs.f_frsize) // 1048576)
    except Exception:
        disk, _ = sh("df -m / | awk 'NR==2{print $2,$3}'")
        try: dt, du = map(int, disk.split())
        except Exception: dt, du = 1, 0
    temp_val = 0
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            temp_val = round(int(f.read().strip()) / 1000)
    except Exception:
        pass
    uptime = "—"
    try:
        with open("/proc/uptime") as f:
            s = int(float(f.read().split()[0]))
        uptime = f"{s//86400}д {(s%86400)//3600}ч {(s%3600)//60}м"
    except Exception:
        pass
    ip = ""
    try:
        import socket as _sk
        _s = _sk.socket(_sk.AF_INET, _sk.SOCK_DGRAM)
        _s.connect(("10.255.255.255", 1))
        ip = _s.getsockname()[0]
        _s.close()
    except Exception:
        if _HAS_SYSTEMCTL:
            ip, _ = sh("hostname -I | awk '{print $1}'")
    ver, pyver = _get_sys_versions()
    return jsonify({
        "rns_version": ver,
        "py_version": pyver,
        "cpu": int(cpu) if cpu else 0,
        "temp": temp_val,
        "ram_used": ru, "ram_total": rt,
        "disk_used": du, "disk_total": dt,
        "uptime": uptime, "ip": ip
    })

@app.route("/api/reboot", methods=["POST"])
def reboot():
    sh("sudo shutdown -r +0")
    return jsonify({"ok": True})

import json as _json, os as _os
NODES_FILE = f"{_HOME}/dashboard/monitored_nodes.json"

def load_nodes_list():
    try:
        return _json.load(open(NODES_FILE))
    except:
        return [
            {"name": "Санкт-Петербург", "host": "rns.obomba.tech", "port": 4242},
            {"name": "Норильск", "host": "rns_m9.kopcap.online", "port": 4242},
            {"name": "Москва", "host": "artyom.ddns.net", "port": 4242},
            {"name": "Сидней", "host": "sydney.reticulum.au", "port": 4242},
            {"name": "Новосибирск", "host": "37.193.84.9", "port": 4242},
        ]

def save_nodes_list(nodes):
    _json.dump(nodes, open(NODES_FILE, "w"), indent=2)

@app.route("/api/nodes_monitor")
def nodes_monitor():
    import socket, threading
    nodes = load_nodes_list()
    result = [{**n, "status": "offline"} for n in nodes]
    def check(i, n):
        try:
            s = socket.create_connection((n["host"], n["port"]), timeout=5)
            s.close()
            result[i]["status"] = "online"
        except: pass
    threads = [threading.Thread(target=check, args=(i, n)) for i, n in enumerate(nodes)]
    for t in threads: t.start()
    for t in threads: t.join(timeout=6)
    return jsonify(result)

@app.route("/api/nodes_monitor", methods=["POST"])
def nodes_monitor_save():
    nodes = request.get_json(silent=True) or []
    save_nodes_list(nodes)
    return jsonify({"ok": True})

@app.route("/api/rnprobe", methods=["POST"])
def rnprobe():
    import re as _re
    addr = (request.get_json(silent=True) or {}).get("addr","").strip()
    if not addr: return jsonify({"error":"no address"}), 400
    if not _re.fullmatch(r"[0-9a-fA-F]{32}", addr):
        return jsonify({"error": "invalid address"}), 400
    try:
        r = subprocess.run(
            [f"{_RNS_BIN}/rnprobe", "lxmf.delivery", addr, "-n", "3", "-t", "10"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=20,
        )
        return jsonify({"output": r.stdout, "rc": r.returncode})
    except subprocess.TimeoutExpired:
        return jsonify({"output": "timeout", "rc": 124})
    except Exception as e:
        return jsonify({"output": str(e), "rc": 1})

_lxmd_stats_cache = {"ts": 0.0, "data": {"messages": 0, "bytes": 0, "peers": 0}, "refreshing": False}
_lxmd_stats_lock = threading.Lock()


def _lxmd_stats_compute():
    """Compute message count, storage bytes, and synced peers count from ~/.lxmd/storage."""
    msgs = 0
    total_bytes = 0
    peers = 0
    try:
        for msg_dir in (
            os.path.join(_HOME, ".lxmd", "storage", "lxmf", "messagestore"),
            os.path.join(_HOME, ".lxmd", "storage", "messagestore"),
        ):
            if os.path.isdir(msg_dir):
                names = os.listdir(msg_dir)
                msgs = len(names)
                if msgs <= 2000:
                    for name in names:
                        try:
                            total_bytes += os.path.getsize(os.path.join(msg_dir, name))
                        except Exception:
                            pass
                else:
                    du_out, du_rc = sh(f"du -sk '{msg_dir}' 2>/dev/null | awk '{{print $1}}'")
                    if du_rc == 0 and du_out.strip().isdigit():
                        total_bytes = int(du_out.strip()) * 1024
                break
        for peers_file in (
            os.path.join(_HOME, ".lxmd", "storage", "lxmf", "peers"),
            os.path.join(_HOME, ".lxmd", "storage", "peers"),
        ):
            if os.path.isfile(peers_file):
                try:
                    import RNS.vendor.umsgpack as _mp
                    data = _mp.unpackb(open(peers_file, "rb").read())
                    if isinstance(data, (dict, list, tuple, set)):
                        peers = len(data)
                except Exception:
                    pass
                break
    except Exception:
        pass
    return {"messages": msgs, "bytes": total_bytes, "peers": peers}


def _lxmd_stats():
    """Return cached lxmd stats immediately and refresh in background at most every 60s."""
    import time as _t
    now = _t.time()
    with _lxmd_stats_lock:
        snap = dict(_lxmd_stats_cache["data"])
        need_refresh = (now - _lxmd_stats_cache["ts"]) >= 60.0 and not _lxmd_stats_cache["refreshing"]
        if need_refresh:
            _lxmd_stats_cache["refreshing"] = True
    if need_refresh:
        def _bg():
            try:
                res = _lxmd_stats_compute()
                with _lxmd_stats_lock:
                    _lxmd_stats_cache["data"] = res
                    _lxmd_stats_cache["ts"] = _t.time()
            finally:
                with _lxmd_stats_lock:
                    _lxmd_stats_cache["refreshing"] = False
        threading.Thread(target=_bg, daemon=True).start()
    return snap


@app.route("/api/lxmd/stats")
def lxmd_stats_api():
    return jsonify(_lxmd_stats())


@app.route("/api/addresses")
def addresses():
    addrs = {}
    try:
        addrs["lxmf_bridge"] = open("/root/lxmf-tools/lxmf_address").read().strip()
    except: pass
    # NOEMA Voice room + dial-in (same home Addresses panel)
    try:
        import voice as _voice_addrs
        va = _voice_addrs.read_addresses()
        if va.get("room_destination"):
            addrs["voice_room"] = va["room_destination"]
        if va.get("dialin"):
            addrs["voice_dialin"] = va["dialin"]
    except Exception:
        try:
            import json as _json, re as _re, os as _os
            _af = _os.path.expanduser("~/dashboard/noema-voice-state/addresses.json")
            if _os.path.isfile(_af):
                _d = _json.load(open(_af, encoding="utf-8"))
                if _d.get("room_destination"):
                    addrs["voice_room"] = _d["room_destination"]
                if _d.get("dialin"):
                    addrs["voice_dialin"] = _d["dialin"]
            else:
                _out, _ = sh("journalctl -u noema-voice -n 120 --no-pager")
                _rm = _re.findall(r"Room destination:\s*([0-9a-f]{32})", _out, _re.I)
                _di = _re.findall(r"Dial-in number for rnphone:\s*([0-9a-f]{32})", _out, _re.I)
                if _rm:
                    addrs["voice_room"] = _rm[-1].lower()
                if _di:
                    addrs["voice_dialin"] = _di[-1].lower()
        except Exception:
            pass
    # lxmd Propagation Node address (derived from ~/.lxmd/identity, fallback to storage/identity & journal)
    try:
        for _lxmd_id in (
            os.path.join(_HOME, ".lxmd", "identity"),
            os.path.join(_HOME, ".lxmd", "storage", "identity"),
        ):
            if os.path.isfile(_lxmd_id):
                _ident = _RNS_global.Identity.from_file(_lxmd_id)
                if _ident is not None:
                    addrs["lxmd_propagation"] = _RNS_global.Destination.hash(_ident, "lxmf", "propagation").hex()
                    break
        if "lxmd_propagation" not in addrs:
            import re as _re
            _lout, _ = sh("journalctl -u lxmd -n 100 --no-pager")
            _lm = _re.findall(r"(?:Propagation[^0-9a-f\n]*|lxmf\.propagation[^0-9a-f\n]*)([0-9a-f]{32})", _lout, _re.I)
            if _lm:
                addrs["lxmd_propagation"] = _lm[-1].lower()
    except Exception:
        pass
    addrs["lxmd_stats"] = _lxmd_stats()
    return jsonify(addrs)

@app.route("/api/lxmf/address")
def lxmf_address():
    try:
        addr = open("/root/lxmf-tools/lxmf_address").read().strip()
        return jsonify({"address": addr})
    except:
        return jsonify({"address": ""})

@app.route("/api/rnode/history")
def rnode_history_api():
    iface = request.args.get("iface")
    data = list(rnode_history)
    if iface:
        data = [d for d in data if iface in d.get("iface","")]
    return jsonify(data)

@app.route("/api/rnstatus")
def rnstatus():
    out = _rnstatus_stdout()
    interfaces = []
    cur = None
    for line in out.splitlines():
        line = line.strip()
        if not line: continue
        if "[" in line and "]" in line:
            if cur: interfaces.append(cur)
            cur = {"name": line, "fields": {}}
        elif cur and ":" in line:
            k,v = line.split(":",1)
            cur["fields"][k.strip()] = v.strip()
    if cur: interfaces.append(cur)
    return jsonify({"interfaces": interfaces})

@app.route("/api/mqtt/status")
def mqtt_status():
    cfg = {}
    try:
        with open("/etc/noema/bridge.cfg") as f:
            for line in f:
                if "=" in line and not line.strip().startswith("#"):
                    k,v = line.split("=",1)
                    cfg[k.strip().lower()] = v.strip()
    except: pass
    import socket
    host = cfg.get("host","10.0.1.111")
    port = int(cfg.get("port",1883))
    try:
        s = socket.create_connection((host, port), timeout=3)
        s.close()
        status = "ok"
    except:
        status = "error"
    return jsonify({"status": status, "host": host, "port": port})

@app.route("/api/configs")
def get_configs():
    result = {}
    for k, path in CONFIGS.items():
        try:
            result[k] = {"path": path, "content": open(path).read()}
        except:
            result[k] = {"path": path, "content": ""}
    return jsonify(result)

@app.route("/api/configs/<name>", methods=["POST"])
def save_config(name):
    if name not in CONFIGS:
        return jsonify({"error": "unknown config"}), 400
    content = (request.get_json(silent=True) or {}).get("content", "")
    try:
        os.makedirs(os.path.dirname(CONFIGS[name]), exist_ok=True)
        open(CONFIGS[name], "w").write(content)
        if name == "LXMF Bridge":
            sh("sudo systemctl restart noema_lxmf_bridge")
        elif name == "reticulum":
            sh("sudo systemctl restart noema_lxmf_bridge")
        elif name == "lxmd":
            if sh("systemctl is-active lxmd")[0] == "active":
                sh("sudo systemctl restart lxmd")
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/logs/<name>")
def get_log(name):
    import re as _re
    allowed = {
        "noema_lxmf_bridge": "noema_lxmf_bridge",
        "nomadnet": "nomadnet",
        "dashboard": "dashboard",
        "rbrowser": "rbrowser",
        "wardrive_bot": "wardrive_bot",
        "wardrive_map": "wardrive_map",
        "noema-voice": "noema-voice",
        "noema-radio": "noema-radio",
        "lxmd": "lxmd",
    }
    if name not in allowed:
        return jsonify({"error": "unknown"}), 400
    out, _ = sh(f"journalctl -u {allowed[name]} -n 200 --no-pager -o cat")
    lines = []
    for line in out.splitlines():
        line = line.strip()
        if not line: continue
        ll = line.lower()
        if any(w in ll for w in ("error","fail","crit","exception","traceback")): lvl="err"
        elif any(w in ll for w in ("warn","warning")): lvl="warn"
        elif any(w in ll for w in ("info","notice","started","connected","address")): lvl="info"
        else: lvl="ok"
        lines.append({"t": line, "l": lvl})
    return jsonify(lines)

@app.route("/api/chat/display_name")
def chat_display_name_get():
    return jsonify({"display_name": _chat_get_display_name()})

@app.route("/api/chat/propagation_node")
def chat_propagation_node_get():
    return jsonify({"propagation_node": _chat_get_propagation_node()})

@app.route("/api/chat/propagation_node", methods=["POST"])
def chat_propagation_node_set():
    data = request.get_json(silent=True) or {}
    hex_hash = str(data.get("propagation_node", "")).strip().lower()
    if len(hex_hash) != 32 or not all(c in "0123456789abcdef" for c in hex_hash):
        return jsonify({"ok": False, "error": "expected a 32-char hex destination hash"}), 400
    if not _chat_router:
        return jsonify({"ok": False, "error": "chat router not initialized yet"}), 503
    try:
        _chat_router.set_outbound_propagation_node(bytes.fromhex(hex_hash))
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
    _chat_set_propagation_node(hex_hash)
    return jsonify({"ok": True})

_CHAT_ECHO_FILE = os.path.join(_HOME, "dashboard", "chat_echo.json")

def _chat_echo_enabled():
    try:
        with open(_CHAT_ECHO_FILE, encoding="utf-8") as f:
            return bool(_chat_json.load(f).get("enabled", False))
    except Exception:
        return False

def _chat_set_echo_enabled(val):
    os.makedirs(os.path.dirname(_CHAT_ECHO_FILE), exist_ok=True)
    with open(_CHAT_ECHO_FILE, "w", encoding="utf-8") as f:
        _chat_json.dump({"enabled": bool(val)}, f)

@app.route("/api/chat/echo", methods=["GET", "POST"])
def chat_echo_cfg():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        val = bool(data.get("enabled", False))
        _chat_set_echo_enabled(val)
        return jsonify({"ok": True, "enabled": val})
    return jsonify({"enabled": _chat_echo_enabled()})

@app.route("/api/chat/settings", methods=["POST"])
def chat_settings():
    data = request.get_json(silent=True) or {}
    max_msgs = int(data.get("max_msgs", 200))
    max_files_mb = int(data.get("max_files_mb", CHAT_FILES_MAX_MB))

    # Update display name if provided
    if "display_name" in data:
        new_name = str(data["display_name"]).strip()[:64]
        if new_name:
            _chat_set_display_name(new_name)
            # Apply to running router
            if _chat_router and _chat_dest:
                try: _chat_router.set_display_name(_chat_dest.hash, new_name)
                except: pass
                try: _chat_router.announce(destination_hash=_chat_dest.hash)
                except: pass
    # Apply message limit
    with _chat_lock:
        try:
            hist = _chat_json.load(open(CHAT_FILE))
            for addr in hist:
                hist[addr] = hist[addr][-max_msgs:]
            _chat_hist_write(hist)
        except: pass
    # Apply file limit
    try:
        _chat_cleanup_files(max_mb=max_files_mb)
    except: pass
    return jsonify({"ok": True})

@app.route("/api/chat/cleanup", methods=["POST"])
def chat_cleanup():
    import glob as _g
    max_mb = int((request.get_json(silent=True) or {}).get("max_files_mb", CHAT_FILES_MAX_MB))
    before = sum(os.path.getsize(f) for f in _g.glob(os.path.join(CHAT_FILES_DIR, "*")) if os.path.isfile(f))
    try:
        _chat_cleanup_files(max_mb=max_mb)
    except: pass
    after = sum(os.path.getsize(f) for f in _g.glob(os.path.join(CHAT_FILES_DIR, "*")) if os.path.isfile(f))
    return jsonify({"ok": True, "freed": max(0, before - after)})

@app.route("/api/chat/history/clear", methods=["POST"])
def chat_history_clear():
    import time as _t
    days = (request.get_json(silent=True) or {}).get("days", 0)
    cutoff = int(_t.time()) - days * 86400 if days > 0 else 0
    with _chat_lock:
        try:
            try:
                data = _chat_json.load(open(CHAT_FILE, encoding="utf-8"))
            except:
                data = {}
            deleted = 0
            removed_fids = set()
            for addr in data:
                before = len(data[addr])
                if cutoff > 0:
                    kept = [m for m in data[addr] if m.get("ts", 0) >= cutoff]
                    removed = [m for m in data[addr] if m.get("ts", 0) < cutoff]
                    data[addr] = kept
                else:
                    removed = data[addr]
                    data[addr] = []
                deleted += before - len(data[addr])
                for m in removed:
                    if m.get("file_id"):
                        removed_fids.add(m["file_id"])
            _chat_hist_write(data)
            # Remove orphaned files
            meta = _files_get_meta()
            new_meta = []
            for m in meta:
                if m.get("id") in removed_fids:
                    try: os.remove(os.path.join(CHAT_FILES_DIR, m["id"]))
                    except: pass
                else:
                    new_meta.append(m)
            _files_save_meta(new_meta)
            return jsonify({"ok": True, "deleted": deleted})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

@app.route("/api/backup/download")
def backup_download():
    import zipfile, io, time as _t, glob as _g
    buf = io.BytesIO()

    single_files = {
        "configs/reticulum.cfg":           f"{_HOME}/.reticulum/config",
        "configs/noema_bridge.cfg":        "/etc/noema/bridge.cfg",
        "configs/nomadnet.cfg":            f"{_HOME}/.nomadnetwork/config",
        "configs/lxmd.cfg":                f"{_HOME}/.lxmd/config",
        "configs/dashboard_override.conf": "/etc/systemd/system/dashboard.service.d/override.conf",
        "identity/reticulum_identity":     f"{_HOME}/.reticulum/storage/identity",
        "identity/lxmd_identity":          f"{_HOME}/.lxmd/identity",
        "identity/i2p_keys":               "/var/lib/i2pd/router.keys",
        "identity/i2p_reticulum.dat":      "/var/lib/i2pd/reticulum.dat",
        "data/monitored_nodes.json":       f"{_HOME}/dashboard/monitored_nodes.json",
        "data/node_tracker.json":          f"{_HOME}/dashboard/node_tracker.json",
        "data/nomadnet_hashes":            NOMADNET_ADDR_FILE,
        "data/sdr_presets.json":           SDR_PRESETS_FILE,
        "data/netmap.json":                f"{_HOME}/dashboard/netmap.json",
        "data/profiles.json":                f"{_HOME}/dashboard/profiles.json",
    }

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for arcname, path in single_files.items():
            try:
                zf.write(path, arcname)
            except: pass

        for p in _g.glob(f"{NOMADNET_PAGES_DIR}/*.mu"):
            try: zf.write(p, f"pages/{os.path.basename(p)}")
            except: pass

        # Nomadnet chat data
        for fname in ["chat_log.json", "topic.json", "emoticons.txt", "emoticon.txt", "chatusers.db"]:
            p = os.path.join(NOMADNET_PAGES_DIR, fname)
            if os.path.exists(p):
                try: zf.write(p, f"pages/{fname}")
                except: pass

        for p in _g.glob(f"{SCRIPTS_DIR}/*.py") + _g.glob(f"{SCRIPTS_DIR}/*.sh"):
            try: zf.write(p, f"scripts/{os.path.basename(p)}")
            except: pass

        for p in _g.glob("/etc/i2pd/tunnels.conf") + _g.glob("/etc/i2pd/tunnels.d/*.conf"):
            try: zf.write(p, f"configs/i2p/{os.path.basename(p)}")
            except: pass

        rns_dest = f"{_HOME}/.reticulum/storage/destinations"
        for p in _g.glob(f"{rns_dest}/*"):
            try:
                if os.path.isfile(p):
                    zf.write(p, f"identity/rns_destinations/{os.path.basename(p)}")
            except: pass

        # Nomadnet identity and node_address
        nn_identity = os.path.join(_HOME, ".nomadnetwork/storage/identity")
        if os.path.exists(nn_identity):
            try: zf.write(nn_identity, "identity/nomadnet_identity")
            except: pass
        nn_addr = os.path.join(_HOME, ".nomadnetwork/node_address")
        if os.path.exists(nn_addr):
            try: zf.write(nn_addr, "identity/nomadnet_node_address")
            except: pass

        # LXMF Bridge identity (lxmfy framework storage)
        lxmf_address_file = os.path.join(_HOME, "lxmf-tools/lxmf_address")
        if os.path.exists(lxmf_address_file):
            try: zf.write(lxmf_address_file, "identity/lxmf_bridge/lxmf_address")
            except: pass
        for storage_name in ["lxmfy_data", "lxmfy_config"]:
            storage_dir = os.path.join(_HOME, "lxmf-tools", storage_name)
            for p in _g.glob(f"{storage_dir}/**/*", recursive=True):
                try:
                    if os.path.isfile(p):
                        rel = os.path.relpath(p, storage_dir)
                        zf.write(p, f"identity/lxmf_bridge/{storage_name}/{rel}")
                except: pass

        # Chat LXMF identity directory
        chat_lxmf_dir = os.path.join(_HOME, "dashboard/chat_lxmf")
        for p in _g.glob(f"{chat_lxmf_dir}/**/*", recursive=True) + _g.glob(f"{chat_lxmf_dir}/*"):
            try:
                if os.path.isfile(p):
                    rel = os.path.relpath(p, os.path.join(_HOME, "dashboard"))
                    zf.write(p, f"identity/chat_lxmf/{os.path.relpath(p, chat_lxmf_dir)}")
            except: pass

        # I2P tunnel key (reticulum.dat)
        for p in ["/var/lib/i2pd/reticulum.dat", "/etc/i2pd/tunnels.d/reticulum.dat"]:
            if os.path.exists(p):
                try: zf.write(p, "identity/i2p_tunnel.dat")
                except: pass
                break

        # Chat history, contacts, files meta, room & echo settings
        for key, path in [
            ("data/chat_history.json",      f"{_HOME}/dashboard/chat_history.json"),
            ("data/chat_contacts.json",     f"{_HOME}/dashboard/chat_contacts.json"),
            ("data/chat_files_meta.json",   f"{_HOME}/dashboard/chat_files_meta.json"),
            ("data/chat_room.json",         CHAT_ROOM_CFG),
            ("data/chat_room_history.json", CHAT_ROOM_HISTORY),
            ("data/chat_echo.json",         _CHAT_ECHO_FILE),
        ]:
            try: zf.write(path, key)
            except: pass

        # NOEMA Voice & Radio state (identities, addresses, settings)
        for arc_prefix, src_dir in [
            ("identity/noema_voice", os.path.join(_HOME, "dashboard/noema-voice-state")),
            ("identity/noema_radio", os.path.join(_HOME, "dashboard/noema-radio")),
        ]:
            for p in _g.glob(f"{src_dir}/**/*", recursive=True):
                try:
                    if os.path.isfile(p):
                        zf.write(p, f"{arc_prefix}/{os.path.relpath(p, src_dir)}")
                except: pass

        # Chat files
        chat_files_dir = os.path.join(_HOME, "dashboard/chat_files")
        for p in _g.glob(f"{chat_files_dir}/*"):
            try:
                if os.path.isfile(p):
                    zf.write(p, f"data/chat_files/{os.path.basename(p)}")
            except: pass

    buf.seek(0)
    from flask import send_file
    ts = _t.strftime("%Y%m%d_%H%M%S")
    return send_file(buf, mimetype="application/zip",
                     as_attachment=True,
                     download_name=f"noema_backup_{ts}.zip")

@app.route("/api/backup/restore", methods=["POST"])
def backup_restore():
    import zipfile, io
    f = request.files.get("file")
    if not f: return jsonify({"error": "no file"}), 400

    single_restore = {
        "configs/reticulum.cfg":       f"{_HOME}/.reticulum/config",
        "configs/noema_bridge.cfg":    "/etc/noema/bridge.cfg",
        "configs/nomadnet.cfg":        f"{_HOME}/.nomadnetwork/config",
        "configs/lxmd.cfg":            f"{_HOME}/.lxmd/config",
        "identity/reticulum_identity": f"{_HOME}/.reticulum/storage/identity",
        "identity/lxmd_identity":      f"{_HOME}/.lxmd/identity",
        "data/monitored_nodes.json":   f"{_HOME}/dashboard/monitored_nodes.json",
        "data/nomadnet_hashes":        NOMADNET_ADDR_FILE,
        "data/sdr_presets.json":       SDR_PRESETS_FILE,
        "data/netmap.json":            f"{_HOME}/dashboard/netmap.json",
        "data/profiles.json":            f"{_HOME}/dashboard/profiles.json",
        # legacy keys from old backups
        "reticulum_config":            f"{_HOME}/.reticulum/config",
        "noema_bridge.cfg":            "/etc/noema/bridge.cfg",
        "monitored_nodes.json":        f"{_HOME}/dashboard/monitored_nodes.json",
    }

    try:
        with zipfile.ZipFile(io.BytesIO(f.read())) as zf:
            names = zf.namelist()

            # Single files
            for arcname, path in single_restore.items():
                if arcname in names:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    open(path, "wb").write(zf.read(arcname))

            # Pages
            os.makedirs(NOMADNET_PAGES_DIR, exist_ok=True)
            for n in names:
                if n.startswith("pages/") and (n.endswith(".mu") or
                        os.path.basename(n) in {"chat_log.json","topic.json","emoticons.txt","emoticon.txt","chatusers.db"}):
                    fname = os.path.basename(n)
                    if fname:
                        open(os.path.join(NOMADNET_PAGES_DIR, fname), "wb").write(zf.read(n))

            # Scripts
            os.makedirs(SCRIPTS_DIR, exist_ok=True)
            for n in names:
                if n.startswith("scripts/") and (n.endswith(".py") or n.endswith(".sh")):
                    fname = os.path.basename(n)
                    if fname:
                        open(os.path.join(SCRIPTS_DIR, fname), "wb").write(zf.read(n))

            # RNS destinations
            rns_dest = f"{_HOME}/.reticulum/storage/destinations"
            os.makedirs(rns_dest, exist_ok=True)
            for n in names:
                if n.startswith("identity/rns_destinations/"):
                    fname = os.path.basename(n)
                    if fname:
                        open(os.path.join(rns_dest, fname), "wb").write(zf.read(n))

            # Nomadnet identity
            if "identity/nomadnet_identity" in names:
                nn_id_path = os.path.join(_HOME, ".nomadnetwork/storage/identity")
                os.makedirs(os.path.dirname(nn_id_path), exist_ok=True)
                data = zf.read("identity/nomadnet_identity")
                if data:  # Only write if not empty
                    open(nn_id_path, "wb").write(data)
                    # Recalculate nomadnet address from restored identity
                    try:
                        import subprocess as _sp_nn
                        _venv = os.path.join(_HOME, "NOEMA-RNSGate-FULL/.venv/bin/python3")
                        _script = os.path.join(_HOME, "NOEMA-RNSGate-FULL/recalc_nn_addr.py")
                        if os.path.exists(_venv) and os.path.exists(_script):
                            _sp_nn.run([_venv, _script], timeout=30, capture_output=True)
                    except: pass

            # LXMF Bridge identity (lxmfy framework storage)
            lxmf_bridge_dir = os.path.join(_HOME, "lxmf-tools")
            bridge_restored = False
            for n in names:
                if n.startswith("identity/lxmf_bridge/"):
                    fname = n[len("identity/lxmf_bridge/"):]
                    if fname:
                        p = os.path.join(lxmf_bridge_dir, fname)
                        os.makedirs(os.path.dirname(p), exist_ok=True)
                        open(p, "wb").write(zf.read(n))
                        bridge_restored = True

            # Chat LXMF identity
            chat_lxmf_dir = os.path.join(_HOME, "dashboard/chat_lxmf")
            for n in names:
                if n.startswith("identity/chat_lxmf/"):
                    fname = n[len("identity/chat_lxmf/"):]
                    if fname:
                        p = os.path.join(chat_lxmf_dir, fname)
                        os.makedirs(os.path.dirname(p), exist_ok=True)
                        open(p, "wb").write(zf.read(n))

            # I2P tunnel key — stop i2pd first to prevent key regeneration
            i2pd_was_stopped = False
            if "identity/i2p_tunnel.dat" in names:
                import subprocess as _sp_i2p
                _sp_i2p.run("systemctl stop i2pd", shell=True, capture_output=True)
                i2pd_was_stopped = True
                import time as _t_i2p; _t_i2p.sleep(1)
                for dest in ["/var/lib/i2pd/reticulum.dat", "/etc/i2pd/tunnels.d/reticulum.dat"]:
                    try:
                        os.makedirs(os.path.dirname(dest), exist_ok=True)
                        open(dest, "wb").write(zf.read("identity/i2p_tunnel.dat"))
                        break
                    except: pass

            # Chat history, contacts, files meta, room & echo settings
            chat_restore = {
                "data/chat_history.json":      f"{_HOME}/dashboard/chat_history.json",
                "data/chat_contacts.json":     f"{_HOME}/dashboard/chat_contacts.json",
                "data/chat_files_meta.json":   f"{_HOME}/dashboard/chat_files_meta.json",
                "data/chat_room.json":         CHAT_ROOM_CFG,
                "data/chat_room_history.json": CHAT_ROOM_HISTORY,
                "data/chat_echo.json":         _CHAT_ECHO_FILE,
            }
            for arcname, path in chat_restore.items():
                if arcname in names:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    open(path, "wb").write(zf.read(arcname))

            # NOEMA Voice & Radio state (identities, addresses, settings)
            for arc_prefix, dst_dir in [
                ("identity/noema_voice/", os.path.join(_HOME, "dashboard/noema-voice-state")),
                ("identity/noema_radio/", os.path.join(_HOME, "dashboard/noema-radio")),
            ]:
                for n in names:
                    if n.startswith(arc_prefix):
                        rel = n[len(arc_prefix):]
                        if rel and not rel.endswith("/"):
                            p = os.path.join(dst_dir, rel)
                            os.makedirs(os.path.dirname(p), exist_ok=True)
                            open(p, "wb").write(zf.read(n))

            # Chat files
            chat_files_dir = os.path.join(_HOME, "dashboard/chat_files")
            os.makedirs(chat_files_dir, exist_ok=True)
            for n in names:
                if n.startswith("data/chat_files/"):
                    fname = os.path.basename(n)
                    if fname:
                        open(os.path.join(chat_files_dir, fname), "wb").write(zf.read(n))

        if i2pd_was_stopped:
            import subprocess as _sp_i2p2
            _sp_i2p2.Popen("sleep 1 && systemctl start i2pd", shell=True)

        if bridge_restored:
            import subprocess as _sp_bridge
            _sp_bridge.Popen("sleep 1 && systemctl restart noema_lxmf_bridge", shell=True)

        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/backup", methods=["POST"])
def backup():
    import time as _t
    ts = _t.strftime("%Y%m%d_%H%M%S")
    for path in CONFIGS.values():
        try:
            content = open(path).read()
            open(f"{path}.bak.{ts}", "w").write(content)
        except: pass
    return jsonify({"ok": True, "ts": ts})


# ============================================================
# LXMF MESSENGER
# ============================================================
import json as _chat_json
import threading as _chat_th

CHAT_FILE = f"{_HOME}/dashboard/chat_history.json"

def _chat_norm_addr(addr):
    return "".join(ch for ch in str(addr or "").lower() if ch in "0123456789abcdef")

def _chat_is_mms_spam(text):
    """Unsolicited Monero MMS envelope seen on the mesh. Text only; nothing is decoded or run."""
    if not isinstance(text, str):
        return False
    if "mms_adapter" not in text or "payload_b64" not in text:
        return False
    return "bootstrap" in text.lower()

def _load_chat_access():
    import configparser as _cp5
    parser = _cp5.ConfigParser()
    parser.read("/etc/noema/bridge.cfg")
    enabled = parser.get("chat_access", "enabled", fallback="0") == "1"
    wl = set(x.strip() for x in parser.get("chat_access", "whitelist", fallback="").split(",") if x.strip())
    bl = set()
    for x in parser.get("chat_access", "blacklist", fallback="").split(","):
        n = _chat_norm_addr(x)
        if len(n) == 32:
            bl.add(n)
    spam = parser.get("chat_access", "spam_filter", fallback="1") == "1"
    return enabled, wl, bl, spam

_chat_access_enabled, _chat_access_whitelist, _chat_blacklist, _chat_spam_filter = _load_chat_access()

# ─── Deduplication ───────────────────────────────────────────────────────────
# Same LXMF message can arrive more than once over multiple paths/retransmits.

_chat_dedup_lock = threading.Lock()
_chat_seen_messages = {}  # message_id -> first_seen_timestamp
_CHAT_DEDUP_TTL = 3600  # 1 hour

def _chat_is_duplicate(message, src):
    import time as _t_dedup
    msg_id = None
    try:
        if hasattr(message, "hash") and message.hash:
            msg_id = message.hash.hex() if isinstance(message.hash, (bytes, bytearray)) else str(message.hash)
    except Exception:
        msg_id = None
    if not msg_id:
        try:
            import hashlib
            raw = f"{src}|{message.content}|{message.timestamp}".encode("utf-8", errors="replace")
            msg_id = hashlib.sha256(raw).hexdigest()
        except Exception:
            return False
    now = _t_dedup.time()
    with _chat_dedup_lock:
        expired = [k for k, t in _chat_seen_messages.items() if now - t > _CHAT_DEDUP_TTL]
        for k in expired:
            del _chat_seen_messages[k]
        if msg_id in _chat_seen_messages:
            return True
        _chat_seen_messages[msg_id] = now
        return False
CHAT_DISPLAY_NAME_FILE = f"{_HOME}/dashboard/chat_lxmf/display_name"

def _chat_get_display_name():
    try:
        n = open(CHAT_DISPLAY_NAME_FILE).read().strip()
        return n if n else "NOEMA Chat"
    except: return "NOEMA Chat"

def _chat_set_display_name(name):
    try: open(CHAT_DISPLAY_NAME_FILE, "w").write(name.strip())
    except: pass

CHAT_PROPAGATION_NODE_FILE = f"{_HOME}/dashboard/chat_lxmf/propagation_node"
_DEFAULT_PROPAGATION_NODE = "6e434db107d540b24a953b5f1bfed57c"

def _chat_get_propagation_node():
    try:
        n = open(CHAT_PROPAGATION_NODE_FILE).read().strip()
        return n if n else _DEFAULT_PROPAGATION_NODE
    except: return _DEFAULT_PROPAGATION_NODE

def _chat_set_propagation_node(hex_hash):
    try: open(CHAT_PROPAGATION_NODE_FILE, "w").write(hex_hash.strip())
    except: pass

CONTACTS_FILE = f"{_HOME}/dashboard/chat_contacts.json"

_chat_lock = _chat_th.Lock()

def _json_replace(path, data):
    """Write JSON via a temp file. A reader never sees a truncated history."""
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        _chat_json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)

def _chat_hist_write(data):
    _json_replace(CHAT_FILE, data)

def _chat_drop_mms_spam():
    """Remove already stored inbound MMS-spam bubbles. Files are not attached to these messages."""
    if not _chat_spam_filter or not os.path.exists(CHAT_FILE):
        return 0
    with _chat_lock:
        try:
            data = _chat_json.load(open(CHAT_FILE, encoding="utf-8"))
        except Exception:
            return 0
        if not isinstance(data, dict):
            return 0
        n = 0
        emptied = set()
        for addr, msgs in list(data.items()):
            if not isinstance(msgs, list):
                continue
            kept = []
            removed = 0
            for m in msgs:
                if isinstance(m, dict) and m.get("direction") == "in" and _chat_is_mms_spam(m.get("text") or ""):
                    removed += 1
                    continue
                kept.append(m)
            n += removed
            if removed and not kept:
                emptied.add(_chat_norm_addr(addr))
                data.pop(addr, None)
            else:
                data[addr] = kept
        if n:
            _chat_hist_write(data)
            print(f"[CHAT SPAM] Removed {n} stored mms_adapter message(s)")
        if emptied and os.path.exists(CONTACTS_FILE):
            try:
                contacts = _chat_json.load(open(CONTACTS_FILE, encoding="utf-8"))
                if isinstance(contacts, list):
                    kept_c = [c for c in contacts if _chat_norm_addr((c or {}).get("addr")) not in emptied]
                    if len(kept_c) != len(contacts):
                        _chat_json.dump(kept_c, open(CONTACTS_FILE, "w", encoding="utf-8"), ensure_ascii=False)
            except Exception:
                pass
        return n

_chat_drop_mms_spam()

_chat_router = None
_chat_identity = None
_chat_dest = None
_chat_incoming = deque(maxlen=500)
_chat_seq = 0      # running number of incoming messages: the page asks for 'newer than N', no clocks involved
_room_incoming = deque(maxlen=500)
_room_seq = 0

CHAT_STORAGE = f"{_HOME}/dashboard/chat_lxmf"

# Shared room across peer gateways. Fan-out over LXMF; receivers store and do not rebroadcast.
CHAT_ROOM_CFG = f"{_HOME}/dashboard/chat_room.json"
CHAT_ROOM_HISTORY = f"{_HOME}/dashboard/chat_room_history.json"
CHAT_ROOM_ID = "common"
CHAT_ROOM_FIELD_MARK = 0x70
CHAT_ROOM_FIELD_ID = 0x71
CHAT_ROOM_FIELD_MSG = 0x72
CHAT_ROOM_MARK = "noema.room"
_ROOM_HISTORY_MAX = 500

def _room_default_cfg():
    return {"id": CHAT_ROOM_ID, "name": "Common", "members": [], "hub_enabled": True}

def _room_load_cfg():
    try:
        data = _chat_json.load(open(CHAT_ROOM_CFG, encoding="utf-8"))
        if not isinstance(data, dict):
            return _room_default_cfg()
        members = []
        for x in data.get("members") or []:
            n = _chat_norm_addr(x)
            if len(n) == 32 and n not in members:
                members.append(n)
        name = str(data.get("name") or "Common").strip()[:64] or "Common"
        return {"id": CHAT_ROOM_ID, "name": name, "members": members, "hub_enabled": bool(data.get("hub_enabled", True))}
    except Exception:
        return _room_default_cfg()

def _room_save_cfg(cfg):
    os.makedirs(os.path.dirname(CHAT_ROOM_CFG), exist_ok=True)
    out = {
        "id": CHAT_ROOM_ID,
        "name": str(cfg.get("name") or "Common").strip()[:64] or "Common",
        "members": [],
        "hub_enabled": bool(cfg.get("hub_enabled", True)),
    }
    for x in cfg.get("members") or []:
        n = _chat_norm_addr(x)
        if len(n) == 32 and n not in out["members"]:
            out["members"].append(n)
    _chat_json.dump(out, open(CHAT_ROOM_CFG, "w", encoding="utf-8"), ensure_ascii=False)
    return out

def _room_load_history():
    if not os.path.exists(CHAT_ROOM_HISTORY):
        return []
    try:
        with open(CHAT_ROOM_HISTORY, encoding="utf-8") as f:
            data = _chat_json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return None

def _room_save_msg(msg):
    """Append one room message. Returns False if msg_id already present."""
    mid = str(msg.get("msg_id") or "")
    with _chat_lock:
        hist = _room_load_history()
        if hist is None:
            return False
        if mid and any(m.get("msg_id") == mid for m in hist):
            return False
        hist.append(msg)
        hist = hist[-_ROOM_HISTORY_MAX:]
        os.makedirs(os.path.dirname(CHAT_ROOM_HISTORY), exist_ok=True)
        _json_replace(CHAT_ROOM_HISTORY, hist)
        return True

def _room_set_peer_status(msg_id, peer_addr, status, attempts=None):
    """Update one peer's delivery state and recompute overall room message status."""
    mid = str(msg_id or "")
    if not mid:
        return
    with _chat_lock:
        try:
            hist = _room_load_history()
            if hist is None:
                return
            changed = False
            for m in hist:
                if m.get("msg_id") != mid:
                    continue
                ps = m.setdefault("peer_status", {})
                if peer_addr:
                    ps[peer_addr] = status
                if attempts is not None:
                    try:
                        m["attempts"] = max(int(m.get("attempts") or 0), int(attempts))
                    except Exception:
                        m["attempts"] = attempts
                vals = list(ps.values()) if ps else [status]
                if vals and all(v == "delivered" for v in vals):
                    m["status"] = "delivered"
                elif any(v == "sending" for v in vals):
                    m["status"] = "sending"
                elif any(v == "failed" for v in vals) and not any(v in ("sending", "sent") for v in vals):
                    m["status"] = "failed" if not any(v == "delivered" for v in vals) else "delivered"
                elif any(v == "sent" for v in vals):
                    m["status"] = "sent"
                else:
                    m["status"] = status
                changed = True
                break
            if changed:
                os.makedirs(os.path.dirname(CHAT_ROOM_HISTORY), exist_ok=True)
                _json_replace(CHAT_ROOM_HISTORY, hist)
        except Exception:
            pass

def _room_drop_msg(msg_id="", ts=None, direction="", text=""):
    """Remove one message from local room history. Returns removed dict or None."""
    mid = str(msg_id or "")
    text = "" if text is None else str(text)
    direction = str(direction or "")
    with _chat_lock:
        hist = _room_load_history()
        if hist is None:
            return None
        found = None
        for i, m in enumerate(hist):
            if mid and m.get("msg_id") == mid:
                found = i
                break
            if not mid and ts is not None and m.get("ts") == ts and m.get("direction") == direction and (m.get("text") or "") == text:
                found = i
                break
        if found is None:
            return None
        removed = hist.pop(found)
        os.makedirs(os.path.dirname(CHAT_ROOM_HISTORY), exist_ok=True)
        _json_replace(CHAT_ROOM_HISTORY, hist)
        return removed

def _room_field_str(fields, key):
    val = (fields or {}).get(key)
    if isinstance(val, (bytes, bytearray)):
        return val.decode("utf-8", "replace")
    if isinstance(val, str):
        return val
    return ""

def _chat_pull_lxmf_attachment(fields, ts):
    """Save first LXMF file/image attachment into chat_files. Returns meta dict or None."""
    import uuid as _uid, mimetypes as _mt
    try:
        fname = None
        fdata = None
        att_data = (fields or {}).get(0x05)
        if att_data and isinstance(att_data, list) and len(att_data) > 0:
            att = att_data[0]
            if isinstance(att, list) and len(att) >= 2:
                fname = str(att[0]) if att[0] else "file"
                fdata = att[1] if isinstance(att[1], (bytes, bytearray)) else None
        if fdata is None:
            img_data = (fields or {}).get(0x06)
            if img_data and isinstance(img_data, list) and len(img_data) >= 2:
                img_fmt = str(img_data[0]) if img_data[0] else "webp"
                img_bytes = img_data[1] if isinstance(img_data[1], (bytes, bytearray)) else None
                if img_bytes:
                    fname = f"image.{img_fmt}"
                    fdata = img_bytes
        if not fdata:
            return None
        fdata = bytes(fdata)
        fid = str(_uid.uuid4())
        os.makedirs(CHAT_FILES_DIR, exist_ok=True)
        open(os.path.join(CHAT_FILES_DIR, fid), "wb").write(fdata)
        mime = _mt.guess_type(fname or "file")[0] or "application/octet-stream"
        if fdata[:8] == b"\x89PNG\r\n\x1a\n": mime = "image/png"
        elif fdata[:3] == b"\xff\xd8\xff": mime = "image/jpeg"
        elif fdata[:6] in (b"GIF87a", b"GIF89a"): mime = "image/gif"
        elif len(fdata) >= 12 and fdata[:4] == b"RIFF" and fdata[8:12] == b"WEBP": mime = "image/webp"
        meta = {"id": fid, "name": fname or "file", "size": len(fdata), "mime": mime, "ts": ts}
        try:
            all_meta = _files_get_meta()
            all_meta.append(meta)
            _files_save_meta(all_meta)
        except Exception:
            pass
        return {
            "file_id": fid,
            "file_name": meta["name"],
            "file_size": meta["size"],
            "file_mime": mime,
        }
    except Exception as e:
        print(f"[CHAT] attachment save failed: {e}")
        return None

def _room_sender_label(addr):
    n = _chat_norm_addr(addr)
    try:
        for c in _load_contacts():
            if _chat_norm_addr(c.get("addr")) == n and str(c.get("name") or "").strip():
                return str(c["name"]).strip()
    except Exception:
        pass
    return n[:8]

def _room_set_contact_name(addr, nick):
    n = _chat_norm_addr(addr)
    nick = str(nick or "").strip()[:48]
    if len(n) != 32 or not nick:
        return
    try:
        contacts = _load_contacts()
        found = False
        for c in contacts:
            if _chat_norm_addr(c.get("addr")) == n:
                c["name"] = nick
                found = True
                break
        if not found:
            contacts.append({"addr": n, "name": nick})
        _save_contacts(contacts)
    except Exception:
        pass

def _room_send_reply(dest_addr, reply_text):
    import RNS, LXMF
    if not _chat_router or not _chat_dest:
        return
    def _send():
        try:
            identity = _chat_resolve_peer(bytes.fromhex(dest_addr), timeout=45)
            if not identity:
                return
            dest = RNS.Destination(identity, RNS.Destination.OUT, RNS.Destination.SINGLE, "lxmf", "delivery")
            lxm = LXMF.LXMessage(dest, _chat_dest, reply_text, desired_method=LXMF.LXMessage.DIRECT)
            _chat_router.handle_outbound(lxm)
        except Exception as _re:
            print(f"[ROOM HUB] reply failed for {dest_addr}: {_re}")
    _th.Thread(target=_send, daemon=True).start()

def _room_format_history(limit=5):
    hist = _room_load_history() or []
    tail = hist[-limit:]
    if not tail:
        return "(no recent messages)"
    lines = []
    for m in tail:
        who = "Gateway" if m.get("direction") == "out" else _room_sender_label(m.get("from", ""))
        body = (m.get("text") or m.get("file_name") or "").replace("\n", " ")[:140]
        lines.append(f"[{who}]: {body}")
    return "\n".join(lines)

def _room_hub_handle(src, text, fields, ts):
    """Handle LXMF group hub commands (/join, /leave, /who, /history) and relay member messages."""
    global _room_seq
    cfg = _room_load_cfg()
    if not cfg.get("hub_enabled", True):
        return False
    my = _room_my_addr()
    src_n = _chat_norm_addr(src)
    if not src_n or (my and src_n == my):
        return False
    stripped = (text or "").strip()
    low = stripped.lower()
    if low in ("/ping", "/signal", "ping") or low.startswith("/ping "):
        return False

    members = list(cfg.get("members") or [])
    room_name = cfg.get("name") or "Common"

    if low == "/join" or low.startswith("/join "):
        nick = stripped[5:].strip()[:48]
        if nick:
            _room_set_contact_name(src_n, nick)
        if src_n not in members:
            members.append(src_n)
            cfg["members"] = members
            _room_save_cfg(cfg)
            print(f"[ROOM HUB] {src_n} joined ({_room_sender_label(src_n)})")
        hist_txt = _room_format_history(5)
        _room_send_reply(src_n, f"✓ Joined '{room_name}' ({len(members)} members).\nCommands: /who, /history, /leave\n\n{hist_txt}")
        return True

    if low == "/leave":
        if src_n in members:
            members = [m for m in members if m != src_n]
            cfg["members"] = members
            _room_save_cfg(cfg)
            print(f"[ROOM HUB] {src_n} left")
            _room_send_reply(src_n, f"✓ Left '{room_name}'.")
        else:
            _room_send_reply(src_n, f"You are not in '{room_name}'. Send /join to join.")
        return True

    if low in ("/who", "/members"):
        if not members:
            _room_send_reply(src_n, f"'{room_name}' has no members yet.")
        else:
            rows = [f"• {_room_sender_label(m)} ({m[:8]})" for m in members]
            _room_send_reply(src_n, f"'{room_name}' ({len(members)}):\n" + "\n".join(rows))
        return True

    if low == "/history":
        _room_send_reply(src_n, f"Recent in '{room_name}':\n" + _room_format_history(10))
        return True

    if low in ("/room", "/roomhelp"):
        _room_send_reply(src_n, f"NOEMA Room '{room_name}':\n/join [nick] — join group\n/leave — leave group\n/who — list members\n/history — last 10 messages")
        return True

    if src_n not in members:
        return False

    import uuid as _uid
    msg_id = _uid.uuid4().hex
    record = {
        "ts": ts,
        "from": src_n,
        "text": text,
        "direction": "in",
        "msg_id": msg_id,
        "room_id": CHAT_ROOM_ID,
    }
    file_meta = _chat_pull_lxmf_attachment(fields, ts)
    if file_meta:
        record.update(file_meta)
    if not (record.get("text") or record.get("file_id")):
        return False
    if not _room_save_msg(record):
        return True
    _room_seq += 1
    record["seq"] = _room_seq
    _room_incoming.append(record)
    _phone_beep()
    sender_lbl = _room_sender_label(src_n)
    try:
        import html as _html
        body = _html.escape((record.get("text") or record.get("file_name") or "")[:200])
        _tg_send(f"💬 <b>NOEMA Room</b>\nОт: <b>{_html.escape(sender_lbl)}</b> (<code>{src_n[:8]}</code>)\n{body}", flag="notify_room")
    except Exception:
        pass
    relay_text = f"[{sender_lbl}]: {record.get('text') or ''}" if record.get("text") else f"[{sender_lbl}]"
    targets = [m for m in members if m != src_n and m != my]
    if targets:
        for peer in targets:
            _th.Thread(
                target=_room_send_one,
                args=(peer, relay_text, msg_id),
                kwargs={
                    "file_id": record.get("file_id"),
                    "file_name": record.get("file_name"),
                    "file_mime": record.get("file_mime"),
                },
                daemon=True,
            ).start()
    return True

def _room_handle_inbound(src, text, fields, ts):
    """Store an inbound room message. Returns the saved record, or None if duplicate/ignored."""
    global _room_seq
    mark = _room_field_str(fields, CHAT_ROOM_FIELD_MARK)
    if mark != CHAT_ROOM_MARK:
        return None
    room_id = _room_field_str(fields, CHAT_ROOM_FIELD_ID) or CHAT_ROOM_ID
    if room_id != CHAT_ROOM_ID:
        return None
    msg_id = _room_field_str(fields, CHAT_ROOM_FIELD_MSG)
    if not msg_id:
        msg_id = f"{src}-{ts}"
    record = {
        "ts": ts,
        "from": src,
        "text": text,
        "direction": "in",
        "msg_id": msg_id,
        "room_id": CHAT_ROOM_ID,
    }
    quote = _room_field_str(fields, 0x31).strip()[:240]
    if quote:
        record["reply_quote"] = quote
    file_meta = _chat_pull_lxmf_attachment(fields, ts)
    if file_meta:
        record.update(file_meta)
    if not (record.get("text") or record.get("file_id")):
        return None
    if not _room_save_msg(record):
        print(f"[ROOM DEDUP] Dropped {msg_id} from {src}")
        return None
    # So replies work without manually mirroring the roster both ways.
    try:
        n = _chat_norm_addr(src)
        if len(n) == 32:
            cfg = _room_load_cfg()
            if n not in (cfg.get("members") or []):
                cfg.setdefault("members", []).append(n)
                _room_save_cfg(cfg)
                print(f"[ROOM] Auto-added member {n}")
    except Exception as _me:
        print(f"[ROOM] Auto-add member failed: {_me}")
    _room_seq += 1
    record["seq"] = _room_seq
    _room_incoming.append(record)
    return record

def _chat_init():
    global _chat_router, _chat_identity, _chat_dest
    if _chat_router is not None:
        return  # Already initialized
    import sys as _sys, glob as _glob
    # Find site-packages in venv
    _sp_paths = _glob.glob(f"{_HOME}/rns-env/lib/python*/site-packages") +                 _glob.glob(f"{_HOME}/MeshGate/.venv/lib/python*/site-packages") + \
                _glob.glob(f"{_HOME}/NOEMA-RNSGate-FULL/.venv/lib/python*/site-packages")
    if _sp_paths: _sys.path.insert(0, _sp_paths[0])
    import RNS, LXMF
    os.makedirs(CHAT_STORAGE, exist_ok=True)
    identity_file = f"{CHAT_STORAGE}/identity"
    # NOEMA FULL: no RNS.Reticulum() call here anymore — the module-level
    # initialization at the top of this file already created the single
    # Reticulum instance for this process. Calling it again would try to
    # re-bind the same physical interface(s) a second time and fail.
    if os.path.exists(identity_file):
        identity = RNS.Identity.from_file(identity_file)
    else:
        identity = RNS.Identity()
        identity.to_file(identity_file)
    router = LXMF.LXMRouter(identity=identity, storagepath=CHAT_STORAGE)
    try:
        dest = router.register_delivery_identity(identity, display_name=_chat_get_display_name())
    except Exception as _reg_e:
        if "already registered" in str(_reg_e).lower():
            # Get existing destination
            dest_hash = RNS.Destination.hash(identity, "lxmf", "delivery")
            dest = RNS.Destination(identity, RNS.Destination.IN, RNS.Destination.SINGLE, "lxmf", "delivery")
        else:
            raise
    router.register_delivery_callback(_chat_on_receive)
    router.announce(destination_hash=dest.hash)
    _chat_router = router
    _chat_dest = dest
    # Save address to file for persistent access
    try:
        addr_str = RNS.hexrep(dest.hash, delimit=False)
        open(f"{CHAT_STORAGE}/address", "w").write(addr_str)
    except: pass

    # Propagation node for offline message delivery — without this, LXMF
    # messages sent while this gateway is offline are simply lost, since
    # the router has no store-and-forward relay to check on reconnect.
    # Address is user-configurable (System > Chat Settings) rather than
    # fixed, so it can be switched instantly — e.g. to a LoRa-reachable
    # node — if the interface it's currently reachable through goes away.
    try:
        router.set_outbound_propagation_node(bytes.fromhex(_chat_get_propagation_node()))
    except Exception as _pn_e:
        print(f"[Chat] Failed to set propagation node: {_pn_e}")

    # Re-announce, request paths, and sync with the propagation node
    # periodically — this is what actually retrieves messages that
    # arrived while this gateway was offline.
    def _announce_loop():
        import time as _t
        _t.sleep(5)
        # Request paths to all known contacts and room peers
        try:
            contacts = _load_contacts()
            for c in contacts:
                try:
                    dest_hash = bytes.fromhex(c["addr"])
                    if not RNS.Identity.recall(dest_hash):
                        RNS.Transport.request_path(dest_hash)
                except: pass
            for addr in (_room_load_cfg().get("members") or []):
                try:
                    dest_hash = bytes.fromhex(addr)
                    if not RNS.Identity.recall(dest_hash):
                        RNS.Transport.request_path(dest_hash)
                except: pass
        except: pass
        while True:
            try:
                router.announce(destination_hash=dest.hash)
            except: pass
            try:
                router.request_messages_from_propagation_node(identity)
            except Exception as _pn_sync_e:
                print(f"[Chat] Propagation sync failed: {_pn_sync_e}")
            _t.sleep(300)
    import threading as _ann_th
    _ann_th.Thread(target=_announce_loop, daemon=True).start()
    _chat_identity = identity
    _chat_dest = dest
    open(f"{CHAT_STORAGE}/address", "w").write(RNS.hexrep(dest.hash, delimit=False))
    try:
        n = _chat_fail_stale_sending()
        if n:
            print(f"[CHAT] Marked {n} orphaned sending message(s) as failed after restart")
    except Exception as _stale_e:
        print(f"[CHAT] Stale sending cleanup failed: {_stale_e}")

def _chat_fail_stale_sending():
    """Background sends die with the process; orphaned 'sending' rows need a Retry button."""
    n = 0
    with _chat_lock:
        try:
            data = _chat_json.load(open(CHAT_FILE, encoding="utf-8"))
        except Exception:
            data = {}
        changed = False
        for addr, msgs in (data or {}).items():
            if not isinstance(msgs, list):
                continue
            for m in msgs:
                if m.get("direction") == "out" and m.get("status") in ("sending", "sent"):
                    # Only the ones that never got a final callback — keep delivered.
                    if m.get("status") == "sending":
                        m["status"] = "failed"
                        n += 1
                        changed = True
        if changed:
            _chat_hist_write(data)
    try:
        hist = _room_load_history()
        rchanged = False
        if not isinstance(hist, list):
            hist = []
        for m in hist:
            if m.get("direction") == "out" and m.get("status") == "sending":
                m["status"] = "failed"
                n += 1
                rchanged = True
        if rchanged:
            os.makedirs(os.path.dirname(CHAT_ROOM_HISTORY), exist_ok=True)
            _json_replace(CHAT_ROOM_HISTORY, hist)
    except Exception:
        pass
    return n

def _pretty_iface_name(raw):
    import re as _re
    s = str(raw or "").strip()
    if not s:
        return ""
    if s.startswith("AutoInterface"):
        return "Wi-Fi (Auto)"
    if s.startswith("I2P"):
        return "I2P"
    m = _re.match(r"^(RNodeInterface|TCPClientInterface|TCPServerInterface|TCPInterface|BackboneInterface)\[([^\]]+)\]$", s)
    if m:
        kind, inner = m.group(1), m.group(2).split("/")[0].strip()
        if kind == "RNodeInterface":
            return f"LoRa ({inner})"
        if kind.startswith("TCP"):
            return f"TCP ({inner})"
        return f"Backbone ({inner})"
    return s


def _chat_attach_rf(msg, source_hash, message=None):
    """Stamp RSSI/SNR/hops/iface onto an inbound chat message."""
    import RNS, time as _t
    try:
        hops = RNS.Transport.hops_to(source_hash)
        # PATHFINDER_M means “unknown / no path” in RNS — skip that sentinel
        unknown = getattr(RNS.Transport, "PATHFINDER_M", 128)
        if hops is not None and hops < unknown:
            msg["hops"] = int(hops)
        elif message is not None:
            pkt = getattr(message, "packet", None)
            lnk = getattr(message, "incoming_link", None)
            phops = getattr(pkt, "hops", None)
            if phops is None and lnk is not None:
                phops = getattr(lnk, "hops", None)
            if phops is not None:
                msg["hops"] = int(phops)
    except Exception:
        pass
    rssi = getattr(message, "rssi", None) if message is not None else None
    snr = getattr(message, "snr", None) if message is not None else None
    iface_name = ""
    try:
        rf = _last_rx_rf
        if rf and (_t.time() - float(rf.get("ts") or 0)) < 3.0:
            if rssi is None: rssi = rf.get("rssi")
            if snr is None: snr = rf.get("snr")
            iface_name = str(rf.get("iface") or "").strip()
    except Exception:
        pass
    if not iface_name and message is not None:
        try:
            pkt = getattr(message, "packet", None)
            lnk = getattr(message, "incoming_link", None)
            rif = (
                getattr(pkt, "receiving_interface", None)
                or getattr(message, "receiving_interface", None)
                or getattr(lnk, "attached_interface", None)
            )
            if rif is not None:
                iface_name = str(getattr(rif, "name", None) or rif).strip()
        except Exception:
            pass
    if not iface_name:
        try:
            ent = RNS.Transport.path_table.get(source_hash)
            if ent and len(ent) > 5 and ent[5] is not None:
                iface_name = str(getattr(ent[5], "name", None) or ent[5]).strip()
        except Exception:
            pass
    if not iface_name:
        try:
            for lnk in list(getattr(RNS.Transport, "active_links", []) or []):
                dest = getattr(lnk, "destination", None)
                if dest is not None and getattr(dest, "hash", None) == source_hash:
                    rif = getattr(lnk, "attached_interface", None)
                    if rif is not None:
                        iface_name = str(getattr(rif, "name", None) or rif).strip()
                        break
        except Exception:
            pass
    pretty_iface = _pretty_iface_name(iface_name)
    if pretty_iface:
        msg["iface"] = pretty_iface
    is_non_lora = pretty_iface.startswith("Wi-Fi") or pretty_iface.startswith("TCP") or pretty_iface.startswith("I2P") or pretty_iface.startswith("Backbone")
    if is_non_lora:
        rssi = snr = None
    elif rssi is None and snr is None:
        try:
            with _rnode_rf_stats_lock:
                for vals in _rnode_last_rf_stats.values():
                    if vals.get("rssi") is not None or vals.get("snr") is not None:
                        rssi = vals.get("rssi") if rssi is None else rssi
                        snr = vals.get("snr") if snr is None else snr
                        break
        except Exception:
            pass
    if rssi is not None:
        try:
            msg["rssi"] = int(rssi)
        except Exception:
            msg["rssi"] = rssi
    if snr is not None:
        try:
            msg["snr"] = round(float(snr), 1)
        except Exception:
            msg["snr"] = snr


def _chat_on_receive(message):
    import RNS, time as _t, uuid as _uid, mimetypes as _mt
    try:
        src = RNS.hexrep(message.source_hash, delimit=False)
        if _chat_norm_addr(src) in _chat_blacklist:
            print(f"[CHAT BLOCK] Dropped message from {src}")
            return
        if _chat_access_enabled and src not in _chat_access_whitelist:
            print(f"[CHAT ACCESS] Blocked message from {src} (not whitelisted)")
            return
        if _chat_is_duplicate(message, src):
            print(f"[CHAT DEDUP] Dropped duplicate message from {src}")
            return
        text = message.content.decode("utf-8") if isinstance(message.content, bytes) else str(message.content)
        if _chat_spam_filter and _chat_is_mms_spam(text):
            print(f"[CHAT SPAM] Dropped mms_adapter message from {src}")
            return
        ts = int(_t.time())
        fields = message.fields or {}
        if _room_field_str(fields, CHAT_ROOM_FIELD_MARK) == CHAT_ROOM_MARK:
            room_msg = _room_handle_inbound(src, text, fields, ts)
            if room_msg:
                _phone_beep()
                try:
                    import html as _html
                    body = _html.escape((room_msg.get("text") or room_msg.get("file_name") or "")[:200])
                    _tg_send(f"💬 <b>NOEMA Room</b>\nОт: <code>{src}</code>\n{body}", flag="notify_room")
                except Exception:
                    pass
            return
        if not fields.get(CHAT_ROOM_FIELD_MARK) and _room_hub_handle(src, text, fields, ts):
            return
        msg = {"ts": ts, "from": src, "to": "me", "text": text, "direction": "in"}
        try:
            hx = getattr(message, "hash", None)
            if isinstance(hx, (bytes, bytearray)) and hx:
                msg["lxmf_hash"] = bytes(hx).hex()
        except Exception:
            pass
        try:
            _chat_attach_rf(msg, message.source_hash, message=message)
        except Exception:
            pass

        # Extract file attachment and reply quote from LXMF fields
        try:
            quote = fields.get(0x31)  # FIELD_REPLY_QUOTE
            if isinstance(quote, (bytes, bytearray)):
                msg["reply_quote"] = quote.decode("utf-8", "replace")[:400]
            elif isinstance(quote, str) and quote.strip():
                msg["reply_quote"] = quote.strip()[:400]
            replied = fields.get(0x30)  # FIELD_REPLY_TO
            if isinstance(replied, (bytes, bytearray)) and replied:
                msg["reply_to"] = bytes(replied).hex()
            file_meta = _chat_pull_lxmf_attachment(fields, ts)
            if file_meta:
                msg.update(file_meta)
        except: pass

        _save_chat_msg(src, msg)
        global _chat_seq
        _chat_seq += 1
        msg["seq"] = _chat_seq
        _chat_incoming.append(msg)
        _phone_beep()
        if _chat_echo_enabled() and not msg.get("file_id"):
            _cmd = text.strip().lower()
            if _cmd in ("/ping", "/signal", "ping") or _cmd.startswith("/ping "):
                try:
                    _my_hex = RNS.hexrep(_chat_dest.hash, delimit=False) if _chat_dest else ""
                except Exception:
                    _my_hex = ""
                if src and src != _my_hex:
                    _parts = ["PONG"]
                    if msg.get("iface"):
                        _parts.append(f"Via: {msg['iface']}")
                    if msg.get("hops") is not None:
                        _parts.append(f"Hops: {msg['hops']}")
                    if msg.get("rssi") is not None:
                        _parts.append(f"RSSI: {msg['rssi']} dBm")
                    if msg.get("snr") is not None:
                        _parts.append(f"SNR: {msg['snr']} dB")
                    _chat_send_echo_reply(src, " · ".join(_parts))
        # Telegram notification for chat messages
        try:
            import html as _html
            name = msg.get("from_name") or ""
            text = _html.escape(msg.get("text","")[:200])
            who = (f"{_html.escape(name)}\n" if name else "") + f"<code>{src}</code>"      # the full address: tap it in Telegram to copy and add the contact
            _tg_send(f"💬 <b>NOEMA Chat</b>\nОт: {who}\n{text}")
        except: pass
    except: pass

def _load_chat_history(addr):
    """Return the thread, [] if this peer has none, or None if the file could not be read."""
    with _chat_lock:
        if not os.path.exists(CHAT_FILE):
            return []
        try:
            with open(CHAT_FILE, encoding="utf-8") as f:
                data = _chat_json.load(f)
        except Exception:
            return None
    if not isinstance(data, dict):
        return []
    msgs = data.get(addr, [])
    return msgs if isinstance(msgs, list) else []

def _save_chat_msg(addr, msg):
    if not msg.get('text') and not msg.get('file_id'):
        return  # skip empty
    with _chat_lock:
        try:
            if os.path.exists(CHAT_FILE):
                with open(CHAT_FILE, encoding="utf-8") as f:
                    data = _chat_json.load(f)
            else:
                data = {}
            if not isinstance(data, dict):
                data = {}
            if addr not in data:
                data[addr] = []
            data[addr].append(msg)
            data[addr] = data[addr][-200:]
            _chat_hist_write(data)
        except Exception:
            pass
    # Cleanup chat files if folder exceeds configured limit
    try:
        _chat_cleanup_files(max_mb=CHAT_FILES_MAX_MB)
    except: pass

def _update_chat_msg_status(addr, msg_id, status):
    _update_chat_msg_fields(addr, msg_id, status=status)

def _update_chat_msg_fields(addr, msg_id, **fields):
    """
    Merge the given fields into a previously-saved outbound message,
    found by its msg_id. Used both by LXMF's delivery/failed callbacks
    and by the in-flight state watcher below.
    """
    with _chat_lock:
        try:
            try:
                data = _chat_json.load(open(CHAT_FILE, encoding="utf-8"))
            except:
                return
            for m in data.get(addr, []):
                if m.get("msg_id") == msg_id:
                    m.update(fields)
                    break
            else:
                return
            _chat_hist_write(data)
        except: pass

def _watch_lxm_state(msg, addr, msg_id):
    """
    Poll an in-flight LXMessage's state and delivery_attempts while it's
    still being sent, so the UI can show retry progress (e.g. "sending,
    attempt 2") instead of just a flat "sent" until the final delivered/
    failed callback fires. Stops once a terminal state is reached, or
    after a generous timeout so a stuck message doesn't loop forever.
    """
    import LXMF, time as _wt
    terminal = (LXMF.LXMessage.DELIVERED, LXMF.LXMessage.FAILED, LXMF.LXMessage.CANCELLED, LXMF.LXMessage.REJECTED)
    state_map = {
        LXMF.LXMessage.GENERATING: "sending",
        LXMF.LXMessage.OUTBOUND:   "sending",
        LXMF.LXMessage.SENDING:    "sending",
        LXMF.LXMessage.SENT:       "sent",
        LXMF.LXMessage.DELIVERED:  "delivered",
        LXMF.LXMessage.FAILED:     "failed",
        LXMF.LXMessage.CANCELLED:  "failed",
        LXMF.LXMessage.REJECTED:   "failed",
    }
    last_seen = None
    for _ in range(120):  # ~2 minutes at 1s intervals, generous upper bound
        try:
            state = getattr(msg, "state", None)
            attempts = getattr(msg, "delivery_attempts", 0)
            snapshot = (state, attempts)
            if snapshot != last_seen:
                fields = {"attempts": attempts}
                mapped = state_map.get(state)
                if mapped:
                    fields["status"] = mapped
                _update_chat_msg_fields(addr, msg_id, **fields)
                last_seen = snapshot
            if state in terminal:
                return
        except Exception:
            return
        _wt.sleep(1)

def _chat_cleanup_files(max_mb=50):
    import glob as _g
    max_bytes = max_mb * 1024 * 1024
    files = sorted(
        [f for f in _g.glob(os.path.join(CHAT_FILES_DIR, "*")) if os.path.isfile(f)],
        key=os.path.getmtime
    )
    total = sum(os.path.getsize(f) for f in files)
    removed_ids = set()
    while total > max_bytes and files:
        oldest = files.pop(0)
        size = os.path.getsize(oldest)
        os.remove(oldest)
        total -= size
        fid = os.path.basename(oldest)
        removed_ids.add(fid)
        try:
            meta = _files_get_meta()
            meta = [m for m in meta if m.get("id") != fid]
            _files_save_meta(meta)
        except: pass
    # Remove orphaned file references from chat history
    if removed_ids:
        with _chat_lock:
            try:
                data = _chat_json.load(open(CHAT_FILE))
                for addr in data:
                    data[addr] = [m for m in data[addr] if m.get("file_id") not in removed_ids]
                _chat_hist_write(data)
            except: pass

def _load_contacts():
    try:
        return _chat_json.load(open(CONTACTS_FILE))
    except:
        return []

def _save_contacts(contacts):
    _chat_json.dump(contacts, open(CONTACTS_FILE, "w"), ensure_ascii=False)

# Init chat in main thread at startup
try:
    _chat_init()
except Exception as _e:
    open(f"{_HOME}/dashboard/chat_init_error.log", "w").write(str(_e))

# Sync contacts from history - restore any missing contacts
try:
    _hist = _chat_json.load(open(CHAT_FILE)) if os.path.exists(CHAT_FILE) else {}
    _contacts = _load_contacts()
    _contact_addrs = {c["addr"] for c in _contacts}
    _changed = False
    # Get own chat address to exclude it
    _own_addr = ""
    try:
        _own_addr = open(f"{_HOME}/dashboard/chat_lxmf/address").read().strip()
    except: pass
    for _addr in _hist:
        if _addr not in _contact_addrs and _addr != "me" and _addr != _own_addr:
            _contacts.append({"addr": _addr, "name": _addr[:8]})
            _changed = True
    if _changed:
        _save_contacts(_contacts)
except: pass

@app.route("/api/chat/address")
def chat_address():
    try:
        addr = open(f"{CHAT_STORAGE}/address").read().strip()
        return jsonify({"address": addr})
    except:
        return jsonify({"address": ""})

@app.route("/api/chat/hops/<addr>")
def chat_hops(addr):
    """
    Number of hops to a known destination, via RNS's own path table.
    Only meaningful once a path has actually been discovered (e.g. after
    an announce was heard, or a path request has resolved) — otherwise
    RNS doesn't know a route yet and there's nothing to report.
    """
    try:
        import sys as _sys, glob as _glob
        _sp_paths = _glob.glob(f"{_HOME}/rns-env/lib/python*/site-packages") + \
                    _glob.glob(f"{_HOME}/MeshGate/.venv/lib/python*/site-packages") + \
                    _glob.glob(f"{_HOME}/NOEMA-RNSGate-FULL/.venv/lib/python*/site-packages")
        if _sp_paths: _sys.path.insert(0, _sp_paths[0])
        import RNS
        dest_hash = bytes.fromhex(addr)
        if not RNS.Transport.has_path(dest_hash):
            # We don't know a route yet — ask for one so a future check can succeed
            RNS.Transport.request_path(dest_hash)
            return jsonify({"hops": None, "known": False})
        hops = RNS.Transport.hops_to(dest_hash)
        return jsonify({"hops": hops, "known": True})
    except Exception as e:
        return jsonify({"hops": None, "known": False, "error": str(e)})

@app.route("/api/chat/contacts")
def chat_contacts():
    """Contacts plus last chat activity and announce presence when known."""
    contacts = _load_contacts()
    hist = {}
    try:
        if os.path.exists(CHAT_FILE):
            hist = _chat_json.load(open(CHAT_FILE, encoding="utf-8"))
    except Exception:
        hist = {}
    # Auto-add any new sender from history so inbound messages appear without restart
    try:
        known = {c.get("addr") for c in contacts if isinstance(c, dict)}
        own_addr = ""
        try:
            own_addr = open(f"{CHAT_STORAGE}/address").read().strip()
        except Exception:
            pass
        added = False
        for addr_k in hist:
            if addr_k and addr_k not in known and addr_k != "me" and addr_k != own_addr:
                contacts.append({"addr": addr_k, "name": addr_k[:8]})
                known.add(addr_k)
                added = True
        if added:
            _save_contacts(contacts)
    except Exception:
        pass
    now = _nt_time.time()
    out = []
    for c in contacts:
        if not isinstance(c, dict):
            continue
        cc = dict(c)
        addr = str(cc.get("addr") or "")
        last_ts = 0
        for m in (hist.get(addr) or []):
            if not isinstance(m, dict):
                continue
            try:
                last_ts = max(last_ts, int(m.get("ts") or 0))
            except Exception:
                pass
        if last_ts:
            cc["last_ts"] = last_ts
            cc["last_kind"] = "chat"
        node = None
        try:
            with _node_tracker_lock:
                n = _node_tracker.get(addr)
                if n is not None:
                    node = dict(n)
        except Exception:
            node = None
        if node:
            try:
                ls = int(node.get("last_seen") or 0)
            except Exception:
                ls = 0
            if ls:
                cc["last_seen"] = ls
                cc["online"] = (now - ls) < 600
                if not cc.get("last_ts"):
                    cc["last_ts"] = ls
                    cc["last_kind"] = "announce"
        out.append(cc)
    return jsonify(out)

@app.route("/api/chat/contacts", methods=["POST"])
def chat_contacts_save():
    contacts = request.get_json(silent=True) or []
    _save_contacts(contacts)
    return jsonify({"ok": True})

@app.route("/api/chat/history/<addr>/delete", methods=["POST"])
def chat_history_delete(addr):
    with _chat_lock:
        try:
            try:
                data = _chat_json.load(open(CHAT_FILE, encoding="utf-8"))
            except:
                data = {}
            msgs = data.pop(addr, [])
            _chat_hist_write(data)
            # Remove files from this contact
            fids = {m["file_id"] for m in msgs if m.get("file_id")}
            if fids:
                meta = _files_get_meta()
                new_meta = []
                for m in meta:
                    if m.get("id") in fids:
                        try: os.remove(os.path.join(CHAT_FILES_DIR, m["id"]))
                        except: pass
                    else:
                        new_meta.append(m)
                _files_save_meta(new_meta)
            return jsonify({"ok": True})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

@app.route("/api/chat/history/<addr>/drop", methods=["POST"])
def chat_message_drop(addr):
    """Remove one message from this gateway's chat history. The other side keeps its copy."""
    body = request.get_json(silent=True) or {}
    msg_id = str(body.get("msg_id") or "")
    direction = str(body.get("direction") or "")
    text = body.get("text")
    text = "" if text is None else str(text)
    file_id = str(body.get("file_id") or "")
    try:
        ts = int(body.get("ts"))
    except (TypeError, ValueError):
        ts = None
    with _chat_lock:
        try:
            try:
                data = _chat_json.load(open(CHAT_FILE, encoding="utf-8"))
            except Exception:
                data = {}
            msgs = data.get(addr, [])
            found = None
            for i, m in enumerate(msgs):
                if msg_id and m.get("msg_id") == msg_id:
                    found = i
                    break
                if not msg_id and ts is not None and m.get("ts") == ts and m.get("direction") == direction and (m.get("text") or "") == text and (m.get("file_id") or "") == file_id:
                    found = i
                    break
            if found is None:
                return jsonify({"error": "not found"}), 404
            removed = msgs.pop(found)
            data[addr] = msgs
            _chat_hist_write(data)
        except Exception as e:
            return jsonify({"error": str(e)}), 500
    fid = removed.get("file_id")
    if fid and not any(m.get("file_id") == fid for bucket in data.values() for m in bucket):
        try:
            os.remove(os.path.join(CHAT_FILES_DIR, fid))
        except OSError:
            pass
        try:
            meta = [m for m in _files_get_meta() if m.get("id") != fid]
            _files_save_meta(meta)
        except Exception:
            pass
    return jsonify({"ok": True})

@app.route("/api/chat/history/<addr>")
def chat_history(addr):
    msgs = _load_chat_history(addr)
    if msgs is None:
        return jsonify({"error": "history unreadable"}), 503
    return jsonify(msgs)

def _chat_resolve_peer(dest_hash, timeout=45):
    """
    Resolve LXMF peer identity. Path is best-effort: if identity is already
    known (e.g. after an inbound message), return it and let LXMF request the
    path during handle_outbound — requiring has_path first blocked all sends
    on some links.
    """
    import RNS, time as _t
    try:
        if _chat_router and _chat_dest:
            _chat_router.announce(destination_hash=_chat_dest.hash)
    except Exception:
        pass
    try:
        RNS.Transport.request_path(dest_hash)
    except Exception:
        pass

    identity = RNS.Identity.recall(dest_hash)
    if identity:
        # Prefer a known path, but do not block send if the table is stale.
        if not RNS.Transport.has_path(dest_hash):
            try:
                if hasattr(RNS.Transport, "await_path"):
                    RNS.Transport.await_path(dest_hash, timeout=min(8.0, max(1.0, float(timeout))))
                else:
                    _t.sleep(min(3.0, max(0.5, float(timeout))))
            except Exception:
                pass
        return identity

    deadline = _t.time() + max(5, int(timeout))
    # Keep re-asking while we wait — single request is easy to miss on LoRa.
    while _t.time() < deadline:
        try:
            if hasattr(RNS.Transport, "await_path"):
                left = max(0.5, deadline - _t.time())
                RNS.Transport.await_path(dest_hash, timeout=min(8.0, left))
            elif not RNS.Transport.has_path(dest_hash):
                RNS.Transport.request_path(dest_hash)
                _t.sleep(1)
        except Exception:
            _t.sleep(0.5)
        identity = RNS.Identity.recall(dest_hash)
        if identity:
            return identity
        try:
            RNS.Transport.request_path(dest_hash)
        except Exception:
            pass
        _t.sleep(0.4)
    return RNS.Identity.recall(dest_hash)

def _chat_send_echo_reply(dest_addr, reply_text):
    """Send an automated Echo/Signal PONG reply asynchronously."""
    import threading as _th, time as _t, uuid as _uuid
    if not _chat_router or not _chat_dest:
        return
    dest_addr = _chat_norm_addr(dest_addr)
    if len(dest_addr) != 32:
        return
    msg_id = _uuid.uuid4().hex
    record = {
        "ts": int(_t.time()), "from": "me", "to": dest_addr, "text": reply_text,
        "direction": "out", "msg_id": msg_id, "status": "sending", "attempts": 0,
    }
    _save_chat_msg(dest_addr, record)

    def _run():
        try:
            import RNS, LXMF
            dest_hash = bytes.fromhex(dest_addr)
            identity = _chat_resolve_peer(dest_hash, timeout=30)
            if not identity:
                _update_chat_msg_status(dest_addr, msg_id, "failed")
                return
            dest = RNS.Destination(identity, RNS.Destination.OUT, RNS.Destination.SINGLE, "lxmf", "delivery")
            lxm = LXMF.LXMessage(dest, _chat_dest, reply_text, desired_method=LXMF.LXMessage.DIRECT)
            lxm.register_delivery_callback(lambda m: _update_chat_msg_status(dest_addr, msg_id, "delivered"))
            lxm.register_failed_callback(lambda m: _update_chat_msg_status(dest_addr, msg_id, "failed"))
            _chat_router.handle_outbound(lxm)
        except Exception as e:
            print(f"[ECHO] reply error for {dest_addr}: {e}")
            _update_chat_msg_status(dest_addr, msg_id, "failed")

    _th.Thread(target=_run, daemon=True).start()


@app.route("/api/chat/send", methods=["POST"])
def chat_send():
    import sys as _sys, glob as _glob, threading as _th
    # Find site-packages in venv
    _sp_paths = _glob.glob(f"{_HOME}/rns-env/lib/python*/site-packages") +                 _glob.glob(f"{_HOME}/MeshGate/.venv/lib/python*/site-packages") + \
                _glob.glob(f"{_HOME}/NOEMA-RNSGate-FULL/.venv/lib/python*/site-packages")
    if _sp_paths: _sys.path.insert(0, _sp_paths[0])
    import RNS, LXMF, time as _t, uuid as _uuid
    data = request.get_json(silent=True) or {}
    dest_addr = _chat_norm_addr(data.get("to", ""))
    text = data.get("text", "").strip()
    file_id = data.get("file_id")
    file_name = data.get("file_name")
    file_size = data.get("file_size")
    file_mime = data.get("file_mime")
    if not dest_addr or len(dest_addr) != 32 or (not text and not file_id):
        return jsonify({"error": "no dest or text"}), 400
    # MeshChat requires non-empty text with attachments
    if file_id and not text:
        text = file_name or "📎 файл"
    if not _chat_router or not _chat_dest:
        return jsonify({"error": "LXMF not ready"}), 503
    if file_id:
        fpath = os.path.join(CHAT_FILES_DIR, str(file_id))
        if not os.path.exists(fpath):
            return jsonify({"error": "file missing"}), 404
        try:
            fsize = os.path.getsize(fpath)
        except OSError:
            fsize = 0
        if fsize > CHAT_ATTACH_MAX_BYTES:
            return jsonify({"error": "file too large", "max_bytes": CHAT_ATTACH_MAX_BYTES, "size": fsize}), 413
    try:
        dest_hash = bytes.fromhex(dest_addr)
        quote = str(data.get("reply_quote") or "").replace("\x00", "").strip()[:240]
        reply_to_hex = str(data.get("reply_to") or "").strip().lower()
        msg_id = _uuid.uuid4().hex
        ts = int(_t.time())
        # Show the bubble immediately; path lookup continues in the background.
        record = {
            "ts": ts, "from": "me", "to": dest_addr, "text": text,
            "direction": "out", "msg_id": msg_id, "status": "sending", "attempts": 0,
        }
        if quote:
            record["reply_quote"] = quote
        if reply_to_hex and len(reply_to_hex) in (32, 64) and all(c in "0123456789abcdef" for c in reply_to_hex):
            record["reply_to"] = reply_to_hex
        if file_id:
            record.update({"file_id": file_id, "file_name": file_name, "file_size": file_size, "file_mime": file_mime})
        _save_chat_msg(dest_addr, record)

        def _bg_send():
            done = _th.Event()
            def _watchdog():
                if done.wait(75):
                    return
                # Still blocked in path/stamp/outbound — free the UI for Retry.
                print(f"[CHAT] send watchdog timeout for {dest_addr} msg={msg_id}")
                _update_chat_msg_status(dest_addr, msg_id, "failed")
            _th.Thread(target=_watchdog, daemon=True).start()
            try:
                print(f"[CHAT] resolve start {dest_addr}")
                identity = _chat_resolve_peer(dest_hash, timeout=45)
                if not identity:
                    print(f"[CHAT] path/identity not found for {dest_addr}")
                    _update_chat_msg_status(dest_addr, msg_id, "failed")
                    return
                try:
                    has_path = RNS.Transport.has_path(dest_hash)
                except Exception:
                    has_path = None
                try:
                    stamp_cost = _chat_router.get_outbound_stamp_cost(dest_hash)
                except Exception:
                    stamp_cost = None
                print(f"[CHAT] resolve ok {dest_addr} has_path={has_path} stamp_cost={stamp_cost}")
                dest = RNS.Destination(identity, RNS.Destination.OUT, RNS.Destination.SINGLE, "lxmf", "delivery")
                msg = LXMF.LXMessage(dest, _chat_dest, text, desired_method=LXMF.LXMessage.DIRECT)
                fields = {}
                if quote:
                    fields[0x31] = quote.encode("utf-8")
                if record.get("reply_to"):
                    try:
                        fields[0x30] = bytes.fromhex(record["reply_to"])
                    except Exception:
                        pass
                if file_id:
                    fpath = os.path.join(CHAT_FILES_DIR, str(file_id))
                    if not os.path.exists(fpath):
                        print(f"[CHAT] attachment missing {file_id}")
                        _update_chat_msg_status(dest_addr, msg_id, "failed")
                        return
                    try:
                        fsize = os.path.getsize(fpath)
                    except OSError:
                        fsize = 0
                    if fsize > CHAT_ATTACH_MAX_BYTES:
                        print(f"[CHAT] attachment too large {file_id} size={fsize}")
                        _update_chat_msg_status(dest_addr, msg_id, "failed")
                        return
                    if not _lxmf_put_attachment(fields, file_id, file_name, file_mime):
                        print(f"[CHAT] attachment pack failed {file_id}")
                        _update_chat_msg_status(dest_addr, msg_id, "failed")
                        return
                if fields:
                    msg.fields = fields

                def _on_delivered(m):
                    _update_chat_msg_status(dest_addr, msg_id, "delivered")
                def _on_failed(m):
                    _update_chat_msg_status(dest_addr, msg_id, "failed")
                try:
                    msg.register_delivery_callback(_on_delivered)
                    msg.register_failed_callback(_on_failed)
                except Exception:
                    pass

                print(f"[CHAT] handle_outbound begin {dest_addr}")
                _chat_router.handle_outbound(msg)
                print(f"[CHAT] handle_outbound done {dest_addr}")
                try:
                    hx = getattr(msg, "hash", None)
                    if isinstance(hx, (bytes, bytearray)) and hx:
                        _update_chat_msg_fields(dest_addr, msg_id, lxmf_hash=bytes(hx).hex(), status="sent")
                    else:
                        _update_chat_msg_status(dest_addr, msg_id, "sent")
                except Exception:
                    _update_chat_msg_status(dest_addr, msg_id, "sent")
                _th.Thread(target=_watch_lxm_state, args=(msg, dest_addr, msg_id), daemon=True).start()
            except Exception as e:
                print(f"[CHAT] background send failed: {e}")
                _update_chat_msg_status(dest_addr, msg_id, "failed")
            finally:
                done.set()

        _th.Thread(target=_bg_send, daemon=True).start()
        return jsonify({"ok": True, "ts": ts, "msg_id": msg_id, "status": "sending"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/chat/incoming")
def chat_incoming():
    after = request.args.get("after")
    if after is not None:                       # new style: by sequence number
        if after == "now":
            return jsonify({"seq": _chat_seq, "msgs": []})
        try:
            after = int(after)
        except ValueError:
            after = 0
        return jsonify({"seq": _chat_seq, "msgs": [m for m in _chat_incoming if m.get("seq", 0) > after]})
    since = int(request.args.get("since", 0))   # old style, kept for old pages
    msgs = [m for m in _chat_incoming if m["ts"] > since]
    return jsonify(msgs)

def _room_my_addr():
    import RNS
    if not _chat_dest:
        return ""
    try:
        return RNS.hexrep(_chat_dest.hash, delimit=False)
    except Exception:
        return ""

def _watch_room_lxm_state(msg, peer_addr, msg_id):
    """Same idea as _watch_lxm_state, but writes into room history."""
    import LXMF, time as _wt
    terminal = (LXMF.LXMessage.DELIVERED, LXMF.LXMessage.FAILED, LXMF.LXMessage.CANCELLED, LXMF.LXMessage.REJECTED)
    state_map = {
        LXMF.LXMessage.GENERATING: "sending",
        LXMF.LXMessage.OUTBOUND:   "sending",
        LXMF.LXMessage.SENDING:    "sending",
        LXMF.LXMessage.SENT:       "sent",
        LXMF.LXMessage.DELIVERED:  "delivered",
        LXMF.LXMessage.FAILED:     "failed",
        LXMF.LXMessage.CANCELLED:  "failed",
        LXMF.LXMessage.REJECTED:   "failed",
    }
    last_seen = None
    for _ in range(120):
        try:
            state = getattr(msg, "state", None)
            attempts = getattr(msg, "delivery_attempts", 0)
            snapshot = (state, attempts)
            if snapshot != last_seen:
                mapped = state_map.get(state) or "sending"
                _room_set_peer_status(msg_id, peer_addr, mapped, attempts=attempts)
                last_seen = snapshot
            if state in terminal:
                return
        except Exception:
            return
        _wt.sleep(1)

def _room_send_one(dest_addr, text, msg_id, reply_quote="", file_id=None, file_name=None, file_mime=None):
    """Send one room LXMF to a peer gateway. Returns None on success, else error string."""
    import RNS, LXMF, threading as _th
    if not _chat_router or not _chat_dest:
        return "LXMF not ready"
    try:
        dest_hash = bytes.fromhex(dest_addr)
        identity = _chat_resolve_peer(dest_hash, timeout=45)
        if not identity:
            _room_set_peer_status(msg_id, dest_addr, "failed")
            print(f"[ROOM] destination unknown for {dest_addr}")
            return "destination unknown / no path"
        dest = RNS.Destination(identity, RNS.Destination.OUT, RNS.Destination.SINGLE, "lxmf", "delivery")
        send_text = text or (file_name if file_id else "") or "📎 файл"
        msg = LXMF.LXMessage(dest, _chat_dest, send_text, desired_method=LXMF.LXMessage.DIRECT)
        fields = {
            CHAT_ROOM_FIELD_MARK: CHAT_ROOM_MARK.encode("utf-8"),
            CHAT_ROOM_FIELD_ID: CHAT_ROOM_ID.encode("utf-8"),
            CHAT_ROOM_FIELD_MSG: str(msg_id).encode("utf-8"),
        }
        quote = str(reply_quote or "").replace("\x00", "").strip()[:240]
        if quote:
            fields[0x31] = quote.encode("utf-8")
        if file_id:
            fpath = os.path.join(CHAT_FILES_DIR, str(file_id))
            if not os.path.exists(fpath):
                _room_set_peer_status(msg_id, dest_addr, "failed")
                return "file missing"
            try:
                fsize = os.path.getsize(fpath)
            except OSError:
                fsize = 0
            if fsize > CHAT_ATTACH_MAX_BYTES:
                _room_set_peer_status(msg_id, dest_addr, "failed")
                return "file too large"
            if not _lxmf_put_attachment(fields, file_id, file_name, file_mime):
                _room_set_peer_status(msg_id, dest_addr, "failed")
                return "attachment pack failed"
        msg.fields = fields

        def _on_delivered(m):
            _room_set_peer_status(msg_id, dest_addr, "delivered")
        def _on_failed(m):
            _room_set_peer_status(msg_id, dest_addr, "failed")
        try:
            msg.register_delivery_callback(_on_delivered)
            msg.register_failed_callback(_on_failed)
        except Exception:
            pass

        _room_set_peer_status(msg_id, dest_addr, "sending", attempts=0)
        _chat_router.handle_outbound(msg)
        _th.Thread(target=_watch_room_lxm_state, args=(msg, dest_addr, msg_id), daemon=True).start()
        return None
    except Exception as e:
        _room_set_peer_status(msg_id, dest_addr, "failed")
        return str(e)

@app.route("/api/chat/room", methods=["GET", "POST"])
def chat_room_settings():
    if request.method == "GET":
        cfg = _room_load_cfg()
        cfg["my_addr"] = _room_my_addr()
        return jsonify(cfg)
    data = request.get_json(silent=True) or {}
    cfg = _room_load_cfg()
    if "name" in data:
        cfg["name"] = str(data.get("name") or "Common").strip()[:64] or "Common"
    if "members" in data:
        cfg["members"] = data.get("members") or []
    if "hub_enabled" in data:
        cfg["hub_enabled"] = bool(data.get("hub_enabled"))
    cfg = _room_save_cfg(cfg)
    cfg["my_addr"] = _room_my_addr()
    return jsonify({"ok": True, **cfg})

@app.route("/api/chat/room/history")
def chat_room_history():
    hist = _room_load_history()
    if hist is None:
        return jsonify({"error": "history unreadable"}), 503
    return jsonify(hist)

@app.route("/api/chat/room/history/drop", methods=["POST"])
def chat_room_history_drop():
    """Remove one message from this gateway's room history only."""
    body = request.get_json(silent=True) or {}
    msg_id = str(body.get("msg_id") or "")
    direction = str(body.get("direction") or "")
    text = body.get("text")
    try:
        ts = int(body.get("ts"))
    except (TypeError, ValueError):
        ts = None
    removed = _room_drop_msg(msg_id=msg_id, ts=ts, direction=direction, text=text)
    if removed is None:
        return jsonify({"error": "not found"}), 404
    return jsonify({"ok": True})

@app.route("/api/chat/room/incoming")
def chat_room_incoming():
    after = request.args.get("after", "now")
    if after == "now":
        return jsonify({"seq": _room_seq, "msgs": []})
    try:
        after = int(after)
    except ValueError:
        after = 0
    return jsonify({"seq": _room_seq, "msgs": [m for m in _room_incoming if m.get("seq", 0) > after]})

@app.route("/api/chat/room/send", methods=["POST"])
def chat_room_send():
    import time as _t, uuid as _uuid
    data = request.get_json(silent=True) or {}
    text = str(data.get("text") or "").strip()
    file_id = data.get("file_id")
    file_name = data.get("file_name")
    file_size = data.get("file_size")
    file_mime = data.get("file_mime")
    if file_id and not text:
        text = file_name or "📎 файл"
    if not text and not file_id:
        return jsonify({"error": "no text"}), 400
    if not _chat_router or not _chat_dest:
        return jsonify({"error": "LXMF not ready"}), 503
    if file_id and not os.path.exists(os.path.join(CHAT_FILES_DIR, str(file_id))):
        return jsonify({"error": "file missing"}), 404
    if file_id:
        try:
            fsize = os.path.getsize(os.path.join(CHAT_FILES_DIR, str(file_id)))
        except OSError:
            fsize = 0
        if fsize > CHAT_ATTACH_MAX_BYTES:
            return jsonify({"error": "file too large", "max_bytes": CHAT_ATTACH_MAX_BYTES, "size": fsize}), 413
    cfg = _room_load_cfg()
    my = _room_my_addr()
    msg_id = _uuid.uuid4().hex
    ts = int(_t.time())
    quote = str(data.get("reply_quote") or "").replace("\x00", "").strip()[:240]
    members = [a for a in (cfg.get("members") or []) if not (my and a == my)]
    record = {
        "ts": ts,
        "from": my or "me",
        "text": text,
        "direction": "out",
        "msg_id": msg_id,
        "room_id": CHAT_ROOM_ID,
        "status": "sending" if members else "sent",
        "attempts": 0,
        "peer_status": {a: "sending" for a in members},
    }
    if quote:
        record["reply_quote"] = quote
    if file_id:
        record.update({
            "file_id": file_id,
            "file_name": file_name,
            "file_size": file_size,
            "file_mime": file_mime,
        })
    if not _room_save_msg(record):
        return jsonify({"error": "duplicate"}), 409
    global _room_seq
    _room_seq += 1
    record["seq"] = _room_seq
    _room_incoming.append(record)
    for addr in members:
        _th.Thread(
            target=_room_send_one,
            args=(addr, text, msg_id),
            kwargs={
                "reply_quote": quote,
                "file_id": file_id,
                "file_name": file_name,
                "file_mime": file_mime,
            },
            daemon=True,
        ).start()
    if not members:
        _room_set_peer_status(msg_id, "", "sent")
    return jsonify({"ok": True, "ts": ts, "msg_id": msg_id, "errors": []})


# ============================================================
# CHAT FILES
# ============================================================
import uuid as _uuid
import shutil as _shutil

CHAT_FILES_DIR = f"{_HOME}/dashboard/chat_files"
CHAT_FILES_MAX_MB = 100
CHAT_FILES_META = f"{_HOME}/dashboard/chat_files_meta.json"

os.makedirs(CHAT_FILES_DIR, exist_ok=True)

def _files_get_meta():
    try:
        return _chat_json.load(open(CHAT_FILES_META))
    except:
        return []

def _files_save_meta(meta):
    _chat_json.dump(meta, open(CHAT_FILES_META, "w"), ensure_ascii=False)

# Soft cap for LXMF attachments (mesh / stamp cost). UI compresses images first.
CHAT_ATTACH_MAX_BYTES = 450 * 1024

def _lxmf_image_fmt(file_name=None, file_mime=None):
    mime = (file_mime or "").lower()
    name = (file_name or "").lower()
    if "webp" in mime or name.endswith(".webp"):
        return "webp"
    if "png" in mime or name.endswith(".png"):
        return "png"
    if "gif" in mime or name.endswith(".gif"):
        return "gif"
    if "jpeg" in mime or "jpg" in mime or name.endswith((".jpg", ".jpeg")):
        return "jpg"
    if mime.startswith("image/"):
        return mime.split("/", 1)[-1][:8] or "jpg"
    return None

def _lxmf_put_attachment(fields, file_id, file_name=None, file_mime=None):
    """Attach a stored chat file to LXMF fields. Images use FIELD_IMAGE (0x06)."""
    if not file_id:
        return False
    fpath = os.path.join(CHAT_FILES_DIR, str(file_id))
    if not os.path.exists(fpath):
        return False
    fdata = open(fpath, "rb").read()
    name = file_name or "file"
    fmt = _lxmf_image_fmt(name, file_mime)
    if fmt is None and fdata[:8] == b"\x89PNG\r\n\x1a\n":
        fmt = "png"
    elif fmt is None and fdata[:3] == b"\xff\xd8\xff":
        fmt = "jpg"
    elif fmt is None and len(fdata) >= 12 and fdata[:4] == b"RIFF" and fdata[8:12] == b"WEBP":
        fmt = "webp"
    if fmt:
        fields[0x06] = [fmt, fdata]  # LXMF FIELD_IMAGE
    else:
        fields[0x05] = [[name, fdata]]  # LXMF FIELD_FILE_ATTACHMENTS
    return True

def _files_get_dir_size_mb():
    total = 0
    for f in os.scandir(CHAT_FILES_DIR):
        try: total += f.stat().st_size
        except: pass
    return total / 1024 / 1024

def _files_cleanup():
    """Remove oldest files if over limit"""
    meta = _files_get_meta()
    while _files_get_dir_size_mb() > CHAT_FILES_MAX_MB and meta:
        oldest = meta.pop(0)
        try:
            os.remove(os.path.join(CHAT_FILES_DIR, oldest["id"]))
        except: pass
    _files_save_meta(meta)

@app.route("/api/chat/files/upload", methods=["POST"])
def chat_file_upload():
    import time as _t
    f = request.files.get("file")
    if not f: return jsonify({"error": "no file"}), 400
    fid = str(_uuid.uuid4())
    fname = f.filename or "file"
    fpath = os.path.join(CHAT_FILES_DIR, fid)
    f.save(fpath)
    fsize = os.path.getsize(fpath)
    mime = f.content_type or "application/octet-stream"
    meta = _files_get_meta()
    meta.append({
        "id": fid,
        "name": fname,
        "size": fsize,
        "mime": mime,
        "ts": int(_t.time())
    })
    _files_save_meta(meta)
    _files_cleanup()
    return jsonify({"ok": True, "id": fid, "name": fname, "size": fsize, "mime": mime})

@app.route("/api/chat/files/<fid>")
def chat_file_download(fid):
    from flask import send_file
    fpath = os.path.join(CHAT_FILES_DIR, fid)
    if not os.path.exists(fpath):
        return jsonify({"error": "not found"}), 404
    meta = _files_get_meta()
    info = next((m for m in meta if m["id"] == fid), {})
    fname = info.get("name", fid)
    return send_file(fpath, as_attachment=True, download_name=fname)

@app.route("/api/chat/files/<fid>/preview")
def chat_file_preview(fid):
    from flask import send_file
    fpath = os.path.join(CHAT_FILES_DIR, fid)
    if not os.path.exists(fpath):
        return jsonify({"error": "not found"}), 404
    meta = _files_get_meta()
    info = next((m for m in meta if m["id"] == fid), {})
    mime = info.get("mime", "application/octet-stream")
    return send_file(fpath, mimetype=mime)

@app.route("/api/chat/files")
def chat_files_list():
    meta = _files_get_meta()
    size_mb = round(_files_get_dir_size_mb(), 2)
    return jsonify({
        "files": meta,
        "size_mb": size_mb,
        "max_mb": CHAT_FILES_MAX_MB
    })

@app.route("/api/chat/files/<fid>", methods=["DELETE"])
def chat_file_delete(fid):
    fpath = os.path.join(CHAT_FILES_DIR, fid)
    try: os.remove(fpath)
    except: pass
    meta = [m for m in _files_get_meta() if m["id"] != fid]
    _files_save_meta(meta)
    return jsonify({"ok": True})

@app.route("/api/chat/files/clear", methods=["POST"])
def chat_files_clear():
    meta = _files_get_meta()
    for m in meta:
        try: os.remove(os.path.join(CHAT_FILES_DIR, m["id"]))
        except: pass
    _files_save_meta([])
    return jsonify({"ok": True})

@app.route("/api/chat/files/settings", methods=["POST"])
def chat_files_settings():
    global CHAT_FILES_MAX_MB
    data = request.get_json(silent=True) or {}
    if "max_mb" in data:
        CHAT_FILES_MAX_MB = int(data["max_mb"])
    return jsonify({"ok": True, "max_mb": CHAT_FILES_MAX_MB})


_SOUND_FILE = "/home/phablet/.config/noema/sound.json"
_SOUND_TYPES = ("default", "double", "high", "low", "bell", "off")


def _sound_get():
    cfg = {"type": "default", "volume": 0.45}
    try:
        import json
        with open(_SOUND_FILE) as f:
            data = json.load(f)
        kind = str(data.get("type") or "default")
        if kind not in _SOUND_TYPES:
            kind = "default"
        vol = max(0.0, min(1.0, float(data.get("volume", 0.45))))
        cfg = {"type": kind, "volume": vol}
    except Exception:
        pass
    return cfg


def _sound_set(kind, volume):
    import json
    if kind not in _SOUND_TYPES:
        kind = "default"
    volume = max(0.0, min(1.0, float(volume)))
    os.makedirs(os.path.dirname(_SOUND_FILE), exist_ok=True)
    with open(_SOUND_FILE, "w") as f:
        json.dump({"type": kind, "volume": volume}, f)
    cache = "/home/phablet/.cache/noema"
    if os.path.isdir(cache):
        for name in os.listdir(cache):
            if name.startswith("chat-beep"):
                try:
                    os.remove(os.path.join(cache, name))
                except OSError:
                    pass
    return {"type": kind, "volume": volume}


def _beep_sample(kind, t, volume):
    """Один отсчёт выбранного сигнала. t в секундах от начала."""
    import math
    if kind == "double":
        if t < 0.10:
            freq, env, local = 880, min(1.0, t / 0.01, (0.10 - t) / 0.02), t
        elif 0.15 <= t < 0.25:
            freq, env, local = 880, min(1.0, (t - 0.15) / 0.01, (0.25 - t) / 0.02), t - 0.15
        else:
            return 0
    elif kind == "high":
        if t >= 0.18:
            return 0
        freq, env, local = 1400 + (1200 - 1400) * (t / 0.18), min(1.0, t / 0.01, (0.18 - t) / 0.04), t
    elif kind == "low":
        if t >= 0.25:
            return 0
        freq, env, local = 440 + (220 - 440) * (t / 0.25), min(1.0, t / 0.01, (0.25 - t) / 0.05), t
    elif kind == "bell":
        freq, env, local = 1046, math.exp(-t / 0.18) * min(1.0, t / 0.005), t
    else:
        freq = 880 if t < 0.12 else 440
        env, local = min(1.0, t / 0.01, (0.22 - t) / 0.04), t
    return volume * env * math.sin(2 * math.pi * freq * local)


def _phone_beep():
    """Короткий сигнал динамиком телефона. Панель может быть закрыта."""
    try:
        import os, shutil, struct, subprocess, wave
        cfg = _sound_get()
        if cfg["type"] == "off" or cfg["volume"] <= 0:
            return
        kind, volume = cfg["type"], cfg["volume"]
        length = {"double": 0.28, "high": 0.20, "low": 0.28, "bell": 0.60}.get(kind, 0.22)
        path = "/home/phablet/.cache/noema/chat-beep-{}-{:.2f}.wav".format(kind, volume)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.exists(path):
            rate = 22050
            n = int(rate * length)
            with wave.open(path, "w") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(rate)
                frames = bytearray()
                for i in range(n):
                    sample = int(_beep_sample(kind, i / rate, volume) * 32767)
                    frames += struct.pack("<h", max(-32767, min(32767, sample)))
                out.writeframes(frames)
        player = ["paplay", path] if shutil.which("paplay") else ["aplay", "-q", path] if shutil.which("aplay") else None
        if not player:
            return
        subprocess.Popen(
            ["runuser", "-u", "phablet", "--", "env",
             "XDG_RUNTIME_DIR=/run/user/32011",
             "PULSE_SERVER=unix:/run/user/32011/pulse/native",
             *player],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except Exception as e:
        print(f"[beep] {e}")


@app.route("/api/system/sound", methods=["GET", "POST"])
def system_sound():
    if request.method == "GET":
        return jsonify(_sound_get())
    data = request.get_json(silent=True) or {}
    cur = _sound_get()
    return jsonify(_sound_set(data.get("type", cur["type"]), data.get("volume", cur["volume"])))


@app.route("/api/system/sound/test", methods=["POST"])
def system_sound_test():
    data = request.get_json(silent=True) or {}
    cur = _sound_get()
    saved = _sound_set(data.get("type", cur["type"]), data.get("volume", cur["volume"]))
    _phone_beep()
    return jsonify({"ok": True, **saved})

def _tg_send(text, flag="notify_chat"):
    """Send Telegram notification using settings from bridge.cfg"""
    try:
        import configparser as _cp2, urllib.request as _ur, urllib.parse as _up
        _c = _cp2.ConfigParser()
        _c.read("/etc/noema/bridge.cfg")
        if not _c.has_section("telegram"):
            return
        token   = _c["telegram"].get("bot_token","").strip()
        chat_id = _c["telegram"].get("chat_id","").strip()
        enabled = _c["telegram"].get(flag,"1").strip()
        if not token or not chat_id or enabled == "0":
            return
        url  = f"https://api.telegram.org/bot{token}/sendMessage"
        data = _up.urlencode({"chat_id": chat_id, "text": text, "parse_mode": "HTML"}).encode()
        _ur.urlopen(url, data, timeout=8)
    except Exception as e:
        print(f"[TG] Error: {e}")

# --- Support / diagnostic reports -----------------------------------------
# Builds a sanitized zip (no identities, no MQTT/Telegram secrets) for local
# download. The operator shares it however they like — no remote upload.
_SUPPORT_DIR = "/tmp/noema-support-reports"
_SUPPORT_UNITS = [
    "dashboard", "noema_lxmf_bridge", "nomadnet", "rbrowser",
    "wardrive_bot", "wardrive_map", "i2pd",
]

def _support_redact_text(text: str) -> str:
    import re as _re
    if not text:
        return ""
    # key = value / key: value style secrets
    patterns = [
        (_re.compile(r'(?i)(bot_token|token|password|passwd|secret|api_key|apikey)\s*[=:]\s*\S+'),
         r'\1=***'),
        (_re.compile(r'(?i)("(?:bot_token|token|password|secret|api_key)"\s*:\s*")[^"]*(")'),
         r'\1***\2'),
        (_re.compile(r'\d{6,12}:[A-Za-z0-9_-]{20,}'), '***TELEGRAM_TOKEN***'),
    ]
    out = text
    for rx, repl in patterns:
        out = rx.sub(repl, out)
    return out

def _support_run(cmd: str, timeout: int = 20) -> str:
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        body = (r.stdout or "") + (("\n" + r.stderr) if r.stderr else "")
        return _support_redact_text(body[-200_000:])
    except Exception as e:
        return f"[error running `{cmd}`: {e}]\n"

def _support_build_report(note: str = "", contact: str = ""):
    """Return (zip_bytes, meta_dict)."""
    import io, json as _j, platform, time as _t, zipfile
    from datetime import datetime, timezone

    os.makedirs(_SUPPORT_DIR, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_id = f"noema-report-{ts}"

    files = {}

    # Manifest / operator note (always first thing the maintainer reads)
    git_out = _support_run(
        f"cd {_HOME}/NOEMA-RNSGate-FULL && git rev-parse --short HEAD 2>/dev/null; "
        f"git status -sb 2>/dev/null | head -5"
    )
    svc_lines = []
    for u in _SUPPORT_UNITS:
        st, _ = sh(f"systemctl is-active {u} 2>/dev/null || echo missing")
        en, _ = sh(f"systemctl is-enabled {u} 2>/dev/null || echo n/a")
        svc_lines.append(f"{u:20s} active={st.strip():12s} enabled={en.strip()}")

    failed = [ln.split()[0] for ln in svc_lines if "active=failed" in ln or "active=inactive" in ln]
    manifest = {
        "report_id": report_id,
        "created_utc": ts,
        "noema_version": __version__,
        "hostname": platform.node(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "note": (note or "")[:4000],
        "contact": (contact or "")[:500],
        "failed_or_inactive_services": failed,
        "services": svc_lines,
        "git": git_out.strip(),
    }
    files["00-manifest.json"] = _j.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    files["00-NOTE.txt"] = (
        f"NOEMA support report {report_id}\n"
        f"Version: {__version__}\n"
        f"Host: {platform.node()} / {platform.platform()}\n"
        f"Contact: {(contact or '-').strip()}\n\n"
        f"Operator note:\n{(note or '(none)').strip()}\n\n"
        f"Services:\n" + "\n".join(svc_lines) + "\n"
    )

    files["01-systemctl-status.txt"] = _support_run(
        "systemctl status " + " ".join(_SUPPORT_UNITS) + " --no-pager -l 2>&1 | head -c 120000"
    )
    for u in _SUPPORT_UNITS:
        files[f"journal/{u}.log"] = _support_run(
            f"journalctl -u {u} -n 400 --no-pager -o short-iso 2>&1"
        )
    files["02-rnstatus.txt"] = _support_run(f"{_RNS_BIN}/rnstatus 2>&1 | head -c 80000")
    files["03-ports.txt"] = _support_run(
        "ss -tlnp 2>/dev/null | grep -E ':(5000|5001|5002|8081|8082|4242|37428|37429)\\s' || "
        "ss -tlnp 2>/dev/null | head -80"
    )
    files["04-memory-disk.txt"] = _support_run("free -h; echo; df -h /; echo; uptime")
    files["05-versions.txt"] = _support_run(
        f"echo NOEMA={__version__}; "
        f"{_RNS_BIN}/python3 -c 'import RNS,lxmf; print(\"rns\",RNS.__version__); print(\"lxmf\",lxmf.__version__)' 2>&1; "
        f"{_RNS_BIN}/python3 -c 'from nomadnet._version import __version__ as v; print(\"nomadnet\",v)' 2>&1; "
        f"python3 --version 2>&1"
    )
    files["06-git.txt"] = git_out

    # Redacted configs (no identity files)
    for label, path in (
        ("configs/reticulum.cfg.redacted", f"{_HOME}/.reticulum/config"),
        ("configs/bridge.cfg.redacted", "/etc/noema/bridge.cfg"),
        ("configs/wardrive_map.json", "/etc/reticulum/wardrive_map.json"),
        ("configs/wardrive_bot.json", "/etc/reticulum/wardrive_bot.json"),
        ("configs/nomadnet.cfg.redacted", f"{_HOME}/.nomadnetwork/config"),
    ):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                files[label] = _support_redact_text(f.read()[:100_000])
        except Exception as e:
            files[label] = f"[missing: {e}]\n"

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content if isinstance(content, str) else content)
    data = buf.getvalue()

    # Keep a copy briefly so the download link works after Collect
    out_path = os.path.join(_SUPPORT_DIR, f"{report_id}.zip")
    try:
        with open(out_path, "wb") as f:
            f.write(data)
        now = _t.time()
        for fn in os.listdir(_SUPPORT_DIR):
            fp = os.path.join(_SUPPORT_DIR, fn)
            try:
                if os.path.isfile(fp) and now - os.path.getmtime(fp) > 86400:
                    os.remove(fp)
            except OSError:
                pass
    except OSError:
        out_path = None

    meta = {
        "ok": True,
        "report_id": report_id,
        "size": len(data),
        "failed_services": failed,
        "download_url": f"/api/support/report/{report_id}",
        "path": out_path,
    }
    return data, meta

@app.route("/api/support/report", methods=["POST"])
def support_report_create():
    data = request.get_json(silent=True) or {}
    note = str(data.get("note") or data.get("description") or "")[:4000]
    contact = str(data.get("contact") or "")[:500]
    try:
        _zip_bytes, meta = _support_build_report(note=note, contact=contact)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
    return jsonify(meta)

@app.route("/api/support/report/<report_id>")
def support_report_download(report_id):
    import re as _re
    if not _re.fullmatch(r"noema-report-\d{8}T\d{6}Z", report_id or ""):
        return jsonify({"error": "bad id"}), 400
    path = os.path.join(_SUPPORT_DIR, f"{report_id}.zip")
    if not os.path.isfile(path):
        zip_bytes, meta = _support_build_report()
        path = meta.get("path") or path
        if not path or not os.path.isfile(path):
            buf = __import__("io").BytesIO(zip_bytes)
            buf.seek(0)
            return send_file(buf, mimetype="application/zip",
                             as_attachment=True, download_name=f"{report_id}.zip")
    return send_file(path, mimetype="application/zip",
                     as_attachment=True, download_name=f"{report_id}.zip")

@app.route("/api/telegram/settings", methods=["GET","POST"])
def telegram_settings():
    import configparser as _cp
    cfg_path = "/etc/noema/bridge.cfg"
    parser = _cp.ConfigParser()
    parser.read(cfg_path)
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        if not parser.has_section("telegram"):
            parser.add_section("telegram")
        # Don't overwrite token/chat_id if not provided
        if data.get("bot_token","").strip():
            parser.set("telegram", "bot_token", data["bot_token"].strip())
        if data.get("chat_id","").strip():
            parser.set("telegram", "chat_id", data["chat_id"].strip())
        parser.set("telegram", "notify_bridge","1" if data.get("notify_bridge",True) else "0")
        parser.set("telegram", "notify_chat",  "1" if data.get("notify_chat",True)   else "0")
        parser.set("telegram", "notify_room",  "1" if data.get("notify_room",True)   else "0")
        with open(cfg_path, "w") as f:
            parser.write(f)
        import subprocess as _sp2
        _sp2.run("systemctl restart noema_lxmf_bridge", shell=True)
        return jsonify({"ok": True})
    token   = parser.get("telegram","bot_token",fallback="") if parser.has_section("telegram") else ""
    chat_id = parser.get("telegram","chat_id",fallback="")   if parser.has_section("telegram") else ""
    notify_bridge = parser.get("telegram","notify_bridge",fallback="1") if parser.has_section("telegram") else "1"
    notify_chat   = parser.get("telegram","notify_chat",fallback="1")   if parser.has_section("telegram") else "1"
    notify_room   = parser.get("telegram","notify_room",fallback="1")   if parser.has_section("telegram") else "1"
    return jsonify({"bot_token": token, "chat_id": chat_id, "enabled": bool(token and chat_id),
                    "notify_bridge": notify_bridge=="1", "notify_chat": notify_chat=="1", "notify_room": notify_room=="1"})

@app.route("/api/git_status")
def git_status():
    try:
        import shutil
        if not shutil.which("git"):
            return jsonify({"behind": 0, "commit": "", "update_available": False, "error": "git-missing"})
        install_dir = os.path.join(_HOME, "NOEMA-RNSGate-FULL")
        git_safe = f'git -c safe.directory="{install_dir}"'
        fetched = subprocess.run(f"{git_safe} fetch origin", shell=True, cwd=install_dir, capture_output=True, text=True, timeout=10)
        r = subprocess.run(f"{git_safe} rev-list HEAD..origin/main --count", shell=True, cwd=install_dir, capture_output=True, text=True, timeout=5)
        h = subprocess.run(f"{git_safe} rev-parse --short HEAD", shell=True, cwd=install_dir, capture_output=True, text=True, timeout=5)
        if fetched.returncode != 0 or r.returncode != 0 or h.returncode != 0 or not h.stdout.strip():
            detail = (fetched.stderr or r.stderr or h.stderr or "").strip()
            return jsonify({"behind": 0, "commit": "", "update_available": False, "error": "git-failed", "detail": detail[:300]})
        behind = int(r.stdout.strip() or 0)
        return jsonify({"behind": behind, "commit": h.stdout.strip(), "update_available": behind > 0})
    except Exception as e:
        return jsonify({"behind": 0, "commit": "unknown", "update_available": False, "error": str(e)})

@app.route("/api/run", methods=["POST"])
def run_command():
    allowed = {
        "find_ports":      "ls /dev/ttyUSB* /dev/ttyACM* 2>/dev/null | grep . || echo 'не найдено'",
        "rnstatus":        f"{_RNS_BIN}/rnstatus",
        "restart_rnsd":    "sudo systemctl restart dashboard noema_lxmf_bridge nomadnet wardrive_bot wardrive_map && sleep 2 && systemctl is-active dashboard noema_lxmf_bridge nomadnet wardrive_bot wardrive_map",
        "restart_lxmf":    "sudo systemctl restart noema_lxmf_bridge && sleep 1 && systemctl is-active noema_lxmf_bridge",
        "restart_dash":    None,  # handled separately
        "free_mem":        "LC_ALL=C free -h",
        "disk":            "df -h /",
        "uptime":          "uptime",
        "health_check":    (
            "echo '=== SERVICES ==='; "
            "for s in dashboard nomadnet rbrowser noema_lxmf_bridge lxmd i2pd; do "
            "printf '%-18s %s\\n' \"$s\" \"$(systemctl is-active \"$s\" 2>/dev/null || true)\"; done; "
            "echo ''; echo '=== TOP CPU ==='; "
            "ps -eo pid,%cpu,%mem,comm --sort=-%cpu | head -n 8; "
            "echo ''; echo '=== RNS / SYSTEMD CHECK ==='; "
            "RB_PID=$(pgrep -f rBrowser.py | head -n1); "
            "if [ -n \"$RB_PID\" ] && ss -tpn 2>/dev/null | grep -q \"pid=$RB_PID,\" && ss -tpn 2>/dev/null | grep \"pid=$RB_PID,\" | grep -qE ':(4242|5201|49553)\\b'; then "
            "echo '[WARN] rBrowser has direct TCP RNS connections (should use shared instance only)!'; "
            "else echo '[OK] rBrowser uses shared RNS instance'; fi; "
            "for u in nomadnet rbrowser noema_lxmf_bridge; do "
            "if [ -f /etc/systemd/system/${u}.service ] && ! grep -q '^PartOf=dashboard.service' /etc/systemd/system/${u}.service; then "
            "echo \"[WARN] ${u}.service missing PartOf=dashboard.service\"; fi; done; "
            "echo \"lxmd messagestore files: $(ls -U /root/.lxmd/storage/lxmf/messagestore 2>/dev/null | wc -l)\"; "
            "echo ''; echo '=== DISK & LOAD ==='; uptime; df -h / | tail -n 1"
        ),
        "rns_update":      f"{_RNS_BIN}/pip install --upgrade rns && echo OK",
        "noema_update":    (
            f'cd {_HOME}/NOEMA-RNSGate-FULL && git -c safe.directory="{_HOME}/NOEMA-RNSGate-FULL" fetch origin 2>&1 && '
            f'git -c safe.directory="{_HOME}/NOEMA-RNSGate-FULL" reset --hard origin/main 2>&1 && '
            f"bash {_HOME}/NOEMA-RNSGate-FULL/scripts/post-update.sh 2>&1 && "
            "sudo systemctl restart dashboard noema_lxmf_bridge nomadnet rbrowser wardrive_bot wardrive_map noema-voice 2>/dev/null; "
            "sudo systemctl try-restart noema-radio 2>/dev/null; "
            "sleep 3 && systemctl is-active dashboard noema_lxmf_bridge nomadnet rbrowser wardrive_bot wardrive_map"
        ),
        "log_cleanup":     (
            "journalctl --vacuum-size=50M 2>&1 && "
            "rm -rf /var/log/i2pd/* && "
            "truncate -s 0 /var/log/syslog 2>/dev/null; "
            "truncate -s 0 /var/log/kern.log 2>/dev/null; "
            "truncate -s 0 /var/log/dmesg 2>/dev/null; "
            "apt clean -y 2>/dev/null; "
            "mkdir -p /etc/systemd/journald.conf.d && "
            "printf '[Journal]\\nSystemMaxUse=100M\\n' > /etc/systemd/journald.conf.d/size.conf && "
            "systemctl restart systemd-journald && "
            "mkdir -p /etc/logrotate.d && "
            "printf '/var/log/i2pd/*.log {\\n  daily\\n  rotate 3\\n  compress\\n  missingok\\n  notifempty\\n  size 20M\\n  copytruncate\\n}\\n' > /etc/logrotate.d/i2pd && "
            "df -h /"
        ),
    }
    cmd_id = (request.get_json(silent=True) or {}).get("cmd", "")
    if cmd_id not in allowed:
        return jsonify({"error": "unknown command"}), 400
    if cmd_id == "restart_dash":
        subprocess.Popen("sleep 2 && systemctl restart dashboard", shell=True)
        return jsonify({"output": "Restarting...", "rc": 0})
    # Update pulls + pip can exceed the default 60s and used to kill mid-install
    # (maxminddb never landed; map stayed broken after "successful" update).
    out, rc = sh(allowed[cmd_id], timeout=900 if cmd_id == "noema_update" else 60)
    return jsonify({"output": out, "rc": rc})


import subprocess as _i2p_sp

def _i2p_running():
    return _svc_status_pair("i2pd")[0] == "active"

def _i2p_b32():
    try:
        import urllib.request
        r = urllib.request.urlopen("http://127.0.0.1:7070/?page=i2p_tunnels", timeout=3)
        html = r.read().decode()
        import re
        m = re.search(r'reticulum.*?([a-z2-7]{52}\.b32\.i2p)', html, re.DOTALL)
        if m: return m.group(1)
    except: pass
    return None

@app.route("/api/i2p/status")
def i2p_status():
    running = _i2p_running()
    b32 = _i2p_b32() if running else None
    return jsonify({"running": running, "b32_address": b32})

@app.route("/api/i2p/action", methods=["POST"])
def i2p_action():
    import time as _t
    action = (request.get_json(silent=True) or {}).get("action","")
    allowed = ["install","start","stop","restart","setup_tunnel"]
    if action not in allowed:
        return jsonify({"ok":False,"error":"unknown action"}), 400

    if action == "install":
        # Debian ships i2pd natively in its own repos — install directly,
        # no need for the third-party repo.i2pd.xyz repository (which as
        # of writing has a broken/unsigned release file for trixie and
        # will fail to add: "repository is not signed").
        distro_id = "unknown"
        try:
            with open("/etc/os-release") as f:
                for line in f:
                    if line.startswith("ID="):
                        distro_id = line.strip().split("=", 1)[1].strip('"')
                        break
        except Exception:
            pass

        if distro_id == "debian":
            install_cmd = (
                "sudo apt-get update -qq 2>&1 && "
                "sudo apt-get install -y i2pd 2>&1"
            )
        else:
            install_cmd = (
                "wget -q -O - https://repo.i2pd.xyz/.help/add_repo | sudo bash -s - 2>&1 && "
                "sudo apt-get update -qq 2>&1 && "
                "sudo apt-get install -y i2pd 2>&1"
            )
        out, rc = sh(install_cmd)
        if rc == 0:
            sh("sudo systemctl enable --now i2pd")
        return jsonify({"ok": rc==0, "output": out})

    elif action in ["start","stop","restart"]:
        out, rc = sh(f"sudo systemctl {action} i2pd 2>&1")
        _t.sleep(2)
        return jsonify({"ok": rc==0, "output": out or f"i2pd {action}ed"})

    elif action == "setup_tunnel":
        # Add tunnel to i2pd config
        tunnel_conf = """
[reticulum]
type = server
host = 127.0.0.1
port = 4242
keys = reticulum.dat
"""
        try:
            conf_paths = ["/var/lib/i2pd/tunnels.conf", "/etc/i2pd/tunnels.conf"]
            conf_path = None
            for p in conf_paths:
                if os.path.exists(p):
                    conf_path = p
                    break
            if not conf_path:
                conf_path = "/etc/i2pd/tunnels.conf"

            existing = open(conf_path).read() if os.path.exists(conf_path) else ""
            if "[reticulum]" not in existing:
                with open(conf_path, "a") as f:
                    f.write(tunnel_conf)

            subprocess.Popen("sudo systemctl stop i2pd && sleep 2 && sudo systemctl start i2pd", shell=True)
            _t.sleep(5)
            b32 = _i2p_b32()
            return jsonify({"ok": True, "output": f"Tunnel configured.\nAddress: {b32 or 'generating...'}", "b32_address": b32})
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)})

    return jsonify({"ok": False, "error": "unknown"})

@app.route("/api/i2p/add_interface", methods=["POST"])
def i2p_add_interface():
    addr = (request.get_json(silent=True) or {}).get("addr","").strip()
    name = (request.get_json(silent=True) or {}).get("name","I2P-Node").strip()
    if not addr or ".b32.i2p" not in addr:
        return jsonify({"ok":False,"error":"invalid b32 address"})
    try:
        cfg_path = os.path.expanduser("~/.reticulum/config")
        cfg = open(cfg_path).read()
        if addr in cfg:
            return jsonify({"ok":False,"error":"address already in config"})
        import re
        # If I2PInterface block exists - add peer to it
        pattern = r"(\[\[I2P-Node\]\][^\[]*peers\s*=\s*)([^\n]+)"
        match = re.search(pattern, cfg)
        if match:
            current_peers = match.group(2).strip()
            new_peers = current_peers + ", " + addr
            cfg = cfg[:match.start(2)] + new_peers + cfg[match.end(2):]
        else:
            block = f"""
  [[{name}]]
    type = I2PInterface
    enabled = yes
    peers = {addr}
"""
            cfg += block
        open(cfg_path,"w").write(cfg)
        return jsonify({"ok":True})
    except Exception as e:
        return jsonify({"ok":False,"error":str(e)})

@app.route("/api/nomadnet/status")
def nomadnet_status():
    running = _svc_status_pair("nomadnet")[0]
    # Try to get page address from nomadnet log
    addr = ""
    try:
        addr = open("/root/.nomadnetwork/node_address").read().strip()
        if not addr: raise ValueError
    except:
        try:
            import sys as _sys, glob as _glob
            _sp = _glob.glob(f"{_HOME}/NOEMA-RNSGate-FULL/.venv/lib/python*/site-packages")
            if _sp: _sys.path.insert(0, _sp[0])
            import RNS as _rns
            # NOEMA FULL: Reticulum is already initialized at module level —
            # no second Reticulum(configdir=...) call needed (or safe) here.
            _id = _rns.Identity.from_file(f"{_HOME}/.nomadnetwork/storage/identity")
            _dest = _rns.Destination(_id, _rns.Destination.IN, _rns.Destination.SINGLE, "nomadnetwork", "node")
            addr = _rns.hexrep(_dest.hash, delimit=False)
            open(f"{_HOME}/.nomadnetwork/node_address","w").write(addr)
        except: addr = ""
    return jsonify({"running": running.strip() == "active", "status": running.strip(), "page_addr": addr})

@app.route("/api/nomadnet/page")
def nomadnet_page_get():
    try:
        content = open(NOMADNET_PAGE).read()
        return jsonify({"content": content, "path": NOMADNET_PAGE})
    except:
        return jsonify({"content": "", "path": NOMADNET_PAGE})

@app.route("/api/nomadnet/page", methods=["POST"])
def nomadnet_page_save():
    content = (request.get_json(silent=True) or {}).get("content", "")
    try:
        os.makedirs(os.path.dirname(NOMADNET_PAGE), exist_ok=True)
        open(NOMADNET_PAGE, "w").write(content)
        sh("sudo systemctl restart nomadnet")
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

# Multi-page support
@app.route("/api/nomadnet/pages")
def nomadnet_pages_list():
    SYSTEM_PAGES = {"fullchat.mu", "last100.mu", "meshchat.mu", "nomadnet.mu"}
    try:
        files = [f for f in os.listdir(NOMADNET_PAGES_DIR) if f.endswith(".mu") and f not in SYSTEM_PAGES]
        return jsonify(sorted(files))
    except:
        return jsonify([])

@app.route("/api/nomadnet/pages/<name>")
def nomadnet_page_read(name):
    if not name.endswith(".mu") or "/" in name:
        return jsonify({"ok": False, "error": "Invalid name"})
    path = os.path.join(NOMADNET_PAGES_DIR, name)
    try:
        return jsonify({"content": open(path).read(), "path": path})
    except:
        return jsonify({"content": "", "path": path})

def _sync_menu_to_static_pages(menu_content: str):
    """Sync the nav-bar line from menu.mu into static .mu pages (non-Python files)."""
    menu_lines = [ln for ln in (menu_content or "").splitlines() if ":/page/" in ln]
    if not menu_lines:
        return []
    new_bar = menu_lines[0]
    synced = []
    if not os.path.isdir(NOMADNET_PAGES_DIR):
        return synced
    for fname in sorted(os.listdir(NOMADNET_PAGES_DIR)):
        if not fname.endswith(".mu") or fname == "menu.mu":
            continue
        fpath = os.path.join(NOMADNET_PAGES_DIR, fname)
        if not os.path.isfile(fpath):
            continue
        try:
            raw = open(fpath, "r", encoding="utf-8").read()
            if raw.lstrip().startswith("#!"):
                continue  # skip Python scripts; they load menu.mu dynamically
            lines = raw.splitlines()
            replaced = False
            for idx, ln in enumerate(lines):
                if ln.count(":/page/") >= 2:
                    lines[idx] = new_bar
                    replaced = True
                    break
            if replaced:
                open(fpath, "w", encoding="utf-8").write("\n".join(lines) + ("\n" if raw.endswith("\n") else ""))
                synced.append(fname)
        except Exception:
            pass
    return synced


@app.route("/api/nomadnet/pages/<name>", methods=["POST"])
def nomadnet_page_save_named(name):
    if not name.endswith(".mu") or "/" in name:
        return jsonify({"ok": False, "error": "Invalid name"})
    content = (request.get_json(silent=True) or {}).get("content", "")
    path = os.path.join(NOMADNET_PAGES_DIR, name)
    try:
        os.makedirs(NOMADNET_PAGES_DIR, exist_ok=True)
        open(path, "w").write(content)
        synced = _sync_menu_to_static_pages(content) if name == "menu.mu" else []
        return jsonify({"ok": True, "synced": synced})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

@app.route("/api/nomadnet/pages/<name>", methods=["DELETE"])
def nomadnet_page_delete(name):
    if not name.endswith(".mu") or "/" in name or name == "index.mu":
        return jsonify({"ok": False, "error": "Cannot delete"})
    path = os.path.join(NOMADNET_PAGES_DIR, name)
    try:
        os.remove(path)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

@app.route("/api/nomadnet/node_name")
def nomadnet_node_name_get():
    """Read the current [node] node_name value from ~/.nomadnetwork/config."""
    import re as _re
    path = CONFIGS["nomadnet"]
    try:
        text = open(path).read()
    except Exception:
        return jsonify({"node_name": ""})
    m = _re.search(r'(?ms)^\[node\].*?^node_name\s*=\s*(.*?)\s*$', text)
    if not m:
        return jsonify({"node_name": ""})
    value = m.group(1).strip()
    if value in ("None", ""):
        value = ""
    return jsonify({"node_name": value})

@app.route("/api/nomadnet/node_name", methods=["POST"])
def nomadnet_node_name_save():
    """
    Set [node] node_name in ~/.nomadnetwork/config without touching the
    rest of the file. Empty string is written back as `None` (NomadNet's
    own convention for "no custom name, just show the address hash").
    Restarts the nomadnet service to apply the new announce name.
    """
    import re as _re
    new_name = (request.get_json(silent=True) or {}).get("node_name", "").strip()
    path = CONFIGS["nomadnet"]
    try:
        text = open(path).read()
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

    written_value = new_name if new_name else "None"
    pattern = _re.compile(r'(?ms)(^\[node\].*?^node_name\s*=\s*).*?$')

    if pattern.search(text):
        text = pattern.sub(lambda m: m.group(1) + written_value, text, count=1)
    else:
        # No [node] section / no node_name line yet — nothing to safely patch,
        # bail out rather than guessing where to insert it.
        return jsonify({"ok": False, "error": "[node] section or node_name key not found in config"})

    try:
        open(path, "w").write(text)
        sh("sudo systemctl restart nomadnet")
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

# Scripts support
@app.route("/api/scripts")
def scripts_list():
    try:
        os.makedirs(SCRIPTS_DIR, exist_ok=True)
        files = [f for f in os.listdir(SCRIPTS_DIR) if f.endswith(".py")]
        return jsonify(sorted(files))
    except:
        return jsonify([])

def _valid_script_name(name):
    import re as _re
    return bool(name) and ".." not in name and bool(_re.fullmatch(r"[A-Za-z0-9_.-]+\.py", name))

@app.route("/api/scripts/<name>")
def script_read(name):
    if not _valid_script_name(name):
        return jsonify({"ok": False, "error": "Invalid name"}), 400
    path = os.path.join(SCRIPTS_DIR, name)
    try:
        return jsonify({"content": open(path).read(), "path": path})
    except:
        return jsonify({"content": "", "path": path})

@app.route("/api/scripts/<name>", methods=["POST"])
def script_save(name):
    if not _valid_script_name(name):
        return jsonify({"ok": False, "error": "Invalid name"}), 400
    content = (request.get_json(silent=True) or {}).get("content", "")
    path = os.path.join(SCRIPTS_DIR, name)
    try:
        os.makedirs(SCRIPTS_DIR, exist_ok=True)
        open(path, "w").write(content)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

@app.route("/api/scripts/<name>", methods=["DELETE"])
def script_delete(name):
    if not _valid_script_name(name):
        return jsonify({"ok": False, "error": "Invalid name"}), 400
    path = os.path.join(SCRIPTS_DIR, name)
    try:
        os.remove(path)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

@app.route("/api/scripts/<name>/run", methods=["POST"])
def script_run(name):
    if not _valid_script_name(name):
        return jsonify({"ok": False, "error": "Invalid name"}), 400
    path = os.path.join(SCRIPTS_DIR, name)
    try:
        venv_python = f"{_HOME}/NOEMA-RNSGate-FULL/.venv/bin/python3"
        r = subprocess.run([venv_python, path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=30)
        return jsonify({"ok": r.returncode == 0, "output": r.stdout})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

@app.route("/api/scripts/<name>/cron")
def script_cron_get(name):
    if not _valid_script_name(name):
        return jsonify({"ok": False, "error": "Invalid name"}), 400
    path = os.path.join(SCRIPTS_DIR, name)
    try:
        venv_python = f"{_HOME}/NOEMA-RNSGate-FULL/.venv/bin/python3"
        crontab_out, _ = sh("crontab -l 2>/dev/null")
        marker = f"# noema-script:{name}"
        schedule = None
        for line in crontab_out.splitlines():
            if marker in line and not line.strip().startswith("#"):
                parts = line.split()
                schedule = " ".join(parts[:5])
                break
        return jsonify({"ok": True, "schedule": schedule, "enabled": schedule is not None})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})

@app.route("/api/scripts/<name>/cron", methods=["POST"])
def script_cron_set(name):
    import re as _re
    if not _valid_script_name(name):
        return jsonify({"ok": False, "error": "Invalid name"}), 400
    path = os.path.join(SCRIPTS_DIR, name)
    data = request.get_json(silent=True) or {}
    schedule = data.get("schedule")  # None = disable
    if schedule is not None:
        schedule = str(schedule).strip()
        if schedule and not _re.fullmatch(r"[0-9*,/-]+(?:\s+[0-9*,/-]+){4}", schedule):
            return jsonify({"ok": False, "error": "Invalid cron schedule"}), 400
    try:
        venv_python = f"{_HOME}/NOEMA-RNSGate-FULL/.venv/bin/python3"
        marker = f"# noema-script:{name}"
        crontab_out, _ = sh("crontab -l 2>/dev/null")
        lines = [l for l in crontab_out.splitlines() if marker not in l]
        if schedule:
            lines.append(f"{schedule} {venv_python} {path} >> /tmp/{name}.log 2>&1 {marker}")
        new_crontab = "\n".join(lines) + "\n"
        import tempfile
        with tempfile.NamedTemporaryFile(mode='w', suffix='.cron', delete=False) as f:
            f.write(new_crontab)
            tmp = f.name
        subprocess.run(["crontab", tmp], check=False)
        os.unlink(tmp)
        return jsonify({"ok": True, "schedule": schedule, "enabled": bool(schedule)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/version")
def version(): return jsonify({"version": __version__})

@app.route("/api/rns_config_parsed")
def rns_config_parsed():
    import configparser, re
    path = f"{_HOME}/.reticulum/config"
    try:
        text = open(path).read()
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    # Parse [reticulum] section
    rns = {}
    rns_match = re.search(r'^\[reticulum\](.*?)^(?=\[|\Z)', text, re.MULTILINE | re.DOTALL)
    if rns_match:
        for line in rns_match.group(1).splitlines():
            line = line.strip()
            if '=' in line and not line.startswith('#'):
                k, v = line.split('=', 1)
                rns[k.strip()] = v.strip()

    # Parse [[Interface]] sections
    interfaces = []
    for m in re.finditer(r'^\s*\[\[([^\]]+)\]\](.*?)(?=^\s*\[\[|\Z)', text, re.MULTILINE | re.DOTALL):
        name = m.group(1).strip()
        params = {}
        for line in m.group(2).splitlines():
            line = line.strip()
            if '=' in line and not line.startswith('#'):
                k, v = line.split('=', 1)
                params[k.strip()] = v.strip()
        interfaces.append({"name": name, "params": params})

    return jsonify({"reticulum": rns, "interfaces": interfaces})


@app.route("/api/rns_config_save", methods=["POST"])
def rns_config_save():
    import re
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "no data"}), 400
    path = f"{_HOME}/.reticulum/config"
    try:
        # Build new config text
        rns = data.get("reticulum", {})
        interfaces = data.get("interfaces", [])

        lines = ["[reticulum]\n"]
        for k, v in rns.items():
            lines.append(f"  {k} = {v}\n")
        lines.append("\n[interfaces]\n\n")

        for iface in interfaces:
            name = iface.get("name", "Interface")
            params = iface.get("params", {})
            lines.append(f"  [[{name}]]\n")
            for k, v in params.items():
                lines.append(f"    {k} = {v}\n")
            lines.append("\n")

        # Backup
        import shutil, time as _t
        shutil.copy2(path, path + ".bak." + _t.strftime("%Y%m%d_%H%M%S"))
        open(path, "w").write("".join(lines))
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/ble/serial_ports")
def ble_serial_ports():
    import glob
    ports = sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))
    return jsonify({"ports": ports})


@app.route("/api/ble/pair", methods=["POST"])
def ble_pair():
    import json, re as _re
    data = request.get_json(silent=True) or {}
    port = data.get("port", "").strip()
    if not port:
        return jsonify({"ok": False, "error": "no serial port given"}), 400
    if ".." in port or not _re.fullmatch(r"/dev/[A-Za-z0-9_./:-]+", port):
        return jsonify({"ok": False, "error": "invalid serial port"}), 400

    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ble_autopair.py")
    try:
        r = subprocess.run(
            [f"{_RNS_BIN}/python3", script, "--port", port, "--timeout", "30"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=45,
        )
        out, code = r.stdout, r.returncode
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

    last_line = (out or "").strip().splitlines()[-1] if out else ""
    try:
        result = json.loads(last_line)
    except Exception:
        return jsonify({"ok": False, "error": out or f"pairing script exited with code {code}"}), 500
    return jsonify(result)


@app.route("/api/rns_update_check")
def rns_update_check():
    import urllib.request, json as _json
    def get_ver(mod):
        v,_ = sh(f"{_RNS_BIN}/python3 -c 'import {mod}; print({mod}.__version__)' 2>/dev/null")
        return (v or "").strip() or "—"
    def get_pypi(pkg):
        try:
            with urllib.request.urlopen(f"https://pypi.org/pypi/{pkg}/json", timeout=5) as r:
                return _json.loads(r.read())["info"]["version"]
        except: return "—"
    try:
        py_ver,_ = sh(f"{_RNS_BIN}/python3 --version 2>&1")
        rns_cur   = get_ver("RNS")
        lxmf_cur  = get_ver("LXMF")
        lxmfy_cur = get_ver("lxmfy")
        nomad_ver,_ = sh(f"{_RNS_BIN}/python3 -c 'from nomadnet._version import __version__; print(__version__)' 2>/dev/null")
        nomad_cur = (nomad_ver or "").strip() or "\u2014"
        flask_cur = get_ver("flask")
        mqtt_ver,_ = sh(f"{_RNS_BIN}/python3 -c 'import paho.mqtt; print(paho.mqtt.__version__)' 2>/dev/null")
        mqtt_cur  = (mqtt_ver or "").strip() or "—"
        rns_lat   = get_pypi("rns")
        lxmf_lat  = get_pypi("lxmf")
        lxmfy_lat = get_pypi("lxmfy")
        nomad_lat = get_pypi("nomadnet")
        mqtt_lat  = get_pypi("paho-mqtt")
        return jsonify({
            "current": rns_cur, "latest": rns_lat, "update_available": rns_cur != rns_lat,
            "python": py_ver.replace("Python ","").strip(),
            "components": [
                {"name": "RNS",       "pkg": "rns",       "installed": rns_cur,   "latest": rns_lat},
                {"name": "LXMF",      "pkg": "lxmf",      "installed": lxmf_cur,  "latest": lxmf_lat},
                {"name": "lxmfy",     "pkg": "lxmfy",     "installed": lxmfy_cur, "latest": lxmfy_lat},
                {"name": "nomadnet",  "pkg": "nomadnet",  "installed": nomad_cur, "latest": nomad_lat},
                {"name": "paho-mqtt", "pkg": "paho-mqtt", "installed": mqtt_cur,  "latest": mqtt_lat},
                {"name": "Flask",     "pkg": "flask",     "installed": flask_cur,  "latest": "—"},
            ]
        })
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route("/api/rns_update", methods=["POST"])
def rns_update():
    pkg = (request.get_json(silent=True) or {}).get("package", "rns")
    allowed = ["rns","lxmf","lxmfy","nomadnet","paho-mqtt","flask","waitress"]
    if pkg not in allowed:
        return jsonify({"ok": False, "error": "not allowed"})
    out, rc = sh(f"{_RNS_BIN}/pip install --upgrade {pkg} 2>&1")
    return jsonify({"ok": rc==0, "output": out})

@app.route("/api/reset_identity", methods=["POST"])
def reset_identity():
    import shutil, time as _t, subprocess as _sp
    try:
        # Remove LXMF chat identity
        chat_lxmf = os.path.join(_HOME, "dashboard/chat_lxmf")
        if os.path.exists(chat_lxmf):
            shutil.rmtree(chat_lxmf)
        # Remove chat history and contacts
        for f in ["dashboard/chat_history.json", "dashboard/chat_contacts.json",
                  "dashboard/chat_files_meta.json"]:
            p = os.path.join(_HOME, f)
            if os.path.exists(p): os.remove(p)
        chat_files = os.path.join(_HOME, "dashboard/chat_files")
        if os.path.exists(chat_files):
            shutil.rmtree(chat_files)
        # Remove Reticulum identity/storage
        rns_storage = os.path.join(_HOME, ".reticulum/storage")
        if os.path.exists(rns_storage):
            shutil.rmtree(rns_storage)
        # Remove LXMF Bridge identity (lxmfy framework storage)
        for f in ["lxmf-tools/identity", "lxmf-tools/lxmf_address",
                  "lxmf-tools/lxmfy_data", "lxmf-tools/lxmfy_config"]:
            p = os.path.join(_HOME, f)
            if os.path.isdir(p):
                shutil.rmtree(p)
            elif os.path.exists(p):
                os.remove(p)
        # Remove group chat identity

        # Remove Nomadnet identity (keep pages)
        nn_storage = os.path.join(_HOME, ".nomadnetwork/storage")
        nn_addr = os.path.join(_HOME, ".nomadnetwork/node_address")
        if os.path.exists(nn_storage):
            for item in os.listdir(nn_storage):
                if item != "pages":
                    p = os.path.join(nn_storage, item)
                    shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
        if os.path.exists(nn_addr): os.remove(nn_addr)
        # Remove I2P tunnel keys
        for p in ["/etc/i2pd/tunnels.d/reticulum.dat",
                  "/var/lib/i2pd/reticulum.dat"]:
            if os.path.exists(p):
                sh(f"sudo rm -f {p}")
        # Recalculate nomadnet address after restart
        def _recalc_nn():
            import time as _time
            id_file = f"{_HOME}/.nomadnetwork/storage/identity"
            for _ in range(30):
                _time.sleep(2)
                if os.path.exists(id_file):
                    break
            try:
                import RNS as _rns
                # NOEMA FULL: Reticulum already initialized at module level —
                # this background thread runs in the same long-lived process,
                # so no second Reticulum(configdir=...) call is needed here.
                _id = _rns.Identity.from_file(id_file)
                _dest = _rns.Destination(_id, _rns.Destination.IN, _rns.Destination.SINGLE, "nomadnetwork", "node")
                addr = _rns.hexrep(_dest.hash, delimit=False)
                open(f"{_HOME}/.nomadnetwork/node_address","w").write(addr)
            except: pass
        import threading as _thr
        _thr.Thread(target=_recalc_nn, daemon=True).start()
        # Restart all services in background - dashboard last
        _sp.Popen(f"sleep 1 && sudo systemctl restart i2pd noema_lxmf_bridge nomadnet && sleep 8 && {_HOME}/NOEMA-RNSGate-FULL/.venv/bin/python3 {_HOME}/NOEMA-RNSGate-FULL/recalc_nn_addr.py && sleep 2 && sudo systemctl restart dashboard", shell=True)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})




@app.route("/api/cron/rnsd", methods=["GET", "POST"])
def cron_rnsd():
    cron_line = "0 4 * * * systemctl restart dashboard noema_lxmf_bridge nomadnet wardrive_bot wardrive_map"
    def get_crontab():
        try:
            r = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
            return r.stdout if r.returncode == 0 else ""
        except Exception:
            return ""
    def set_crontab(lines):
        text = chr(10).join(lines) + chr(10)
        p = subprocess.Popen(["crontab", "-"], stdin=subprocess.PIPE, text=True)
        p.communicate(text)
    if request.method == "GET":
        return jsonify({"enabled": cron_line in get_crontab()})
    data = request.get_json(silent=True) or {}
    enabled = bool(data.get("enabled", False))
    lines = [l for l in get_crontab().splitlines() if cron_line not in l and l.strip()]
    if enabled:
        lines.append(cron_line)
    set_crontab(lines)
    return jsonify({"enabled": enabled})

@app.route("/api/cron/tcp_watchdog", methods=["GET", "POST"])
def cron_tcp_watchdog():
    watchdog_path = f"{_HOME}/lxmf-tools/tcp_watchdog.py"
    python_bin = f"{_HOME}/NOEMA-RNSGate-FULL/.venv/bin/python3"
    cron_line = f"*/5 * * * * {python_bin} {watchdog_path} >> /var/log/noema_tcp_watchdog.log 2>&1"
    def get_crontab():
        try:
            r = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
            return r.stdout if r.returncode == 0 else ""
        except Exception:
            return ""
    def set_crontab(lines):
        text = chr(10).join(lines) + chr(10)
        p = subprocess.Popen(["crontab", "-"], stdin=subprocess.PIPE, text=True)
        p.communicate(text)
    if request.method == "GET":
        current = get_crontab()
        enabled = any("tcp_watchdog.py" in l for l in current.splitlines())
        return jsonify({"enabled": enabled})
    data = request.get_json(silent=True) or {}
    enabled = bool(data.get("enabled", False))
    lines = [l for l in get_crontab().splitlines() if "tcp_watchdog.py" not in l and l.strip()]
    if enabled:
        lines.append(cron_line)
    set_crontab(lines)
    return jsonify({"enabled": enabled})



@app.route("/api/access/settings", methods=["GET", "POST"])
def access_settings():
    import configparser as _cp3
    BRIDGE_CFG = "/etc/noema/bridge.cfg"
    parser = _cp3.ConfigParser()
    parser.read(BRIDGE_CFG)
    if request.method == "GET":
        enabled = parser.get("access", "enabled", fallback="0") == "1"
        whitelist_raw = parser.get("access", "whitelist", fallback="")
        whitelist = [x.strip() for x in whitelist_raw.split(",") if x.strip()]
        blacklist_raw = parser.get("access", "blacklist", fallback="")
        blacklist = sorted({n for n in (_chat_norm_addr(x) for x in blacklist_raw.split(",")) if len(n) == 32})
        rate_limit = parser.get("access", "rate_limit", fallback="5")
        cooldown = parser.get("access", "cooldown", fallback="60")
        return jsonify({"enabled": enabled, "whitelist": whitelist, "blacklist": blacklist, "rate_limit": rate_limit, "cooldown": cooldown})

    data = request.get_json(silent=True) or {}
    if not parser.has_section("access"):
        parser.add_section("access")
    if "enabled" in data:
        parser.set("access", "enabled", "1" if data.get("enabled") else "0")
    if "whitelist" in data:
        wl = data.get("whitelist") or []
        parser.set("access", "whitelist", ",".join(x.strip() for x in wl if x.strip()))
    if "blacklist" in data:
        bl = []
        for x in data.get("blacklist") or []:
            n = _chat_norm_addr(x)
            if len(n) == 32 and n not in bl:
                bl.append(n)
        parser.set("access", "blacklist", ",".join(bl))
    if "rate_limit" in data:
        parser.set("access", "rate_limit", str(int(data.get("rate_limit", 5))))
    if "cooldown" in data:
        parser.set("access", "cooldown", str(int(data.get("cooldown", 60))))
    with open(BRIDGE_CFG, "w") as f:
        parser.write(f)
    import subprocess as _sp3
    _sp3.Popen("sleep 1 && systemctl restart noema_lxmf_bridge", shell=True)
    return jsonify({"ok": True, "restarting": True})

@app.route("/api/chat_access/settings", methods=["GET", "POST"])
def chat_access_settings():
    global _chat_access_enabled, _chat_access_whitelist, _chat_blacklist, _chat_spam_filter
    import configparser as _cp4
    BRIDGE_CFG = "/etc/noema/bridge.cfg"
    parser = _cp4.ConfigParser()
    parser.read(BRIDGE_CFG)
    if request.method == "GET":
        enabled = parser.get("chat_access", "enabled", fallback="0") == "1"
        whitelist_raw = parser.get("chat_access", "whitelist", fallback="")
        whitelist = [x.strip() for x in whitelist_raw.split(",") if x.strip()]
        blacklist = sorted(_chat_blacklist)
        return jsonify({"enabled": enabled, "whitelist": whitelist, "blacklist": blacklist, "spam_filter": _chat_spam_filter})

    data = request.get_json(silent=True) or {}
    if not parser.has_section("chat_access"):
        parser.add_section("chat_access")
    if "enabled" in data:
        parser.set("chat_access", "enabled", "1" if data.get("enabled") else "0")
    if "whitelist" in data:
        wl = data.get("whitelist") or []
        parser.set("chat_access", "whitelist", ",".join(x.strip() for x in wl if x.strip()))
    if "blacklist" in data:
        bl = []
        for x in data.get("blacklist") or []:
            n = _chat_norm_addr(x)
            if len(n) == 32 and n not in bl:
                bl.append(n)
        parser.set("chat_access", "blacklist", ",".join(bl))
    if "spam_filter" in data:
        parser.set("chat_access", "spam_filter", "1" if data.get("spam_filter") else "0")
    with open(BRIDGE_CFG, "w") as f:
        parser.write(f)
    _chat_access_enabled, _chat_access_whitelist, _chat_blacklist, _chat_spam_filter = _load_chat_access()
    if _chat_spam_filter:
        _chat_drop_mms_spam()
    return jsonify({"ok": True})

@app.route("/api/chat_access/block", methods=["POST"])
def chat_access_block():
    """Add one LXMF address to the blacklist and delete its chat on this gateway."""
    import configparser as _cpb
    data = request.get_json(silent=True) or {}
    addr = _chat_norm_addr(data.get("addr") or "")
    if len(addr) != 32:
        return jsonify({"error": "bad address"}), 400
    BRIDGE_CFG = "/etc/noema/bridge.cfg"
    parser = _cpb.ConfigParser()
    parser.read(BRIDGE_CFG)
    if not parser.has_section("chat_access"):
        parser.add_section("chat_access")
    current = []
    for x in parser.get("chat_access", "blacklist", fallback="").split(","):
        n = _chat_norm_addr(x)
        if len(n) == 32 and n not in current:
            current.append(n)
    if addr not in current:
        current.append(addr)
    parser.set("chat_access", "blacklist", ",".join(current))
    with open(BRIDGE_CFG, "w") as f:
        parser.write(f)
    global _chat_blacklist
    _chat_blacklist = set(current)
    with _chat_lock:
        try:
            try:
                hist = _chat_json.load(open(CHAT_FILE, encoding="utf-8"))
            except Exception:
                hist = {}
            msgs = []
            if isinstance(hist, dict):
                for key in list(hist.keys()):
                    if _chat_norm_addr(key) == addr:
                        popped = hist.pop(key, [])
                        if isinstance(popped, list):
                            msgs.extend(popped)
                _chat_hist_write(hist)
            if os.path.exists(CONTACTS_FILE):
                try:
                    contacts = _chat_json.load(open(CONTACTS_FILE, encoding="utf-8"))
                    if isinstance(contacts, list):
                        kept_c = [c for c in contacts if _chat_norm_addr((c or {}).get("addr")) != addr]
                        _chat_json.dump(kept_c, open(CONTACTS_FILE, "w", encoding="utf-8"), ensure_ascii=False)
                except Exception:
                    pass
        except Exception as e:
            return jsonify({"error": str(e)}), 500
    fids = {m.get("file_id") for m in msgs if isinstance(m, dict) and m.get("file_id")}
    if fids:
        try:
            meta = _files_get_meta()
            new_meta = []
            for m in meta:
                if m.get("id") in fids:
                    try: os.remove(os.path.join(CHAT_FILES_DIR, m["id"]))
                    except OSError: pass
                else:
                    new_meta.append(m)
            _files_save_meta(new_meta)
        except Exception:
            pass
    return jsonify({"ok": True})

# --- Network map (where the Reticulum interfaces connect to) ---
try:
    import netmap as _netmap_mod
    _netmap = _netmap_mod.register_routes(app, f"{_HOME}/dashboard", home=_HOME)
except Exception as _netmap_err:
    _netmap = None
    print(f"[NetMap] unavailable: {_netmap_err}")

# --- interface profiles (named sets of interfaces that are switched on together) ---
try:
    import profiles as _profiles_mod
    _profiles = _profiles_mod.register_routes(app, _HOME, f"{_HOME}/dashboard")
except Exception as _profiles_err:
    _profiles = None
    print(f"[Profiles] unavailable: {_profiles_err}")

# --- interfaces announced by other nodes (read the discovery files, add one to the config on request) ---
try:
    import discovered as _discovered_mod
    _discovered = _discovered_mod.register_routes(app, _HOME)
except Exception as _discovered_err:
    _discovered = None
    print(f"[Discovered] unavailable: {_discovered_err}")

# --- reachability checks for one destination: path request and probe (only when a button is pressed) ---
try:
    import reach as _reach_mod
    _reach_mod.register_routes(app, _RNS_global,
        iface_of=lambda h: (_shared_path_table(_nt_time.time(), force=True).get(bytes(h)) or (0, ""))[1] or None)
except Exception as _reach_err:
    print(f"[Reach] unavailable: {_reach_err}")

# --- USB serial ports the gateway sees (to pick the port of an RNode without a terminal) ---
try:
    import serialports as _serialports_mod
    _serialports_mod.register_routes(app, _HOME)
except Exception as _serialports_err:
    print(f"[SerialPorts] unavailable: {_serialports_err}")


# --- NOEMA Voice (live rooms) -----------------------------------------------
try:
    import voice as _voice_mod
    _voice_mod.register_routes(app, notify_hook=_tg_send, beep_hook=_phone_beep)
    print("[Voice] routes registered")
except Exception as _voice_err:
    print(f"[Voice] unavailable: {_voice_err}")

# --- NOEMA Radio (radio-lxst station) ---------------------------------------
try:
    import radio as _radio_mod
    _radio_mod.register_routes(app)
    print("[Radio] routes registered")
except Exception as _radio_err:
    print(f"[Radio] unavailable: {_radio_err}")

@app.route("/<path:filename>")
def static_files(filename):
    resp = send_from_directory(".", filename)
    if filename == "index.html":
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
    return resp

@app.route("/")
def index():
    resp = send_from_directory(".", "index.html")
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    return resp

if __name__ == "__main__":
    print("▶ http://0.0.0.0:8081")
    app.run(host="0.0.0.0", port=8081, threaded=True)
