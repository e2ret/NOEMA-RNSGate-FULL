"""NOEMA Voice helpers for the dashboard."""
import json
import math
import os
import re
import signal
import subprocess
import tempfile
import threading
import time

HOME = os.path.expanduser("~")
CFG = os.path.join(HOME, "dashboard", "noema-voice-server.json")
STATE = os.path.join(HOME, "dashboard", "noema-voice-state")
ADDR_FILE = os.path.join(STATE, "addresses.json")
LOCAL_PID = os.path.join(STATE, "local-client.pid")
LOCAL_LOG = os.path.join(STATE, "local-client.log")
LOCAL_META = os.path.join(STATE, "local-client.json")
LOCAL_FIFO = os.path.join(STATE, "local-client.in")
DIALIN_STATE = os.path.join(STATE, "dialin-ui.json")
UNIT = "noema-voice"

_DIALIN_WAIT_RE = re.compile(
    r"Phone call from ([0-9a-f]{8,64}) is waiting|Dial-in:\s*([0-9a-f]{8,64}|phone-[0-9a-f]+|[^\s]+)\s+is waiting",
    re.I,
)
_DIALIN_RING_RE = re.compile(r"Dial-in:\s*(.+?)\s+ringing|Dialin:\s*incoming call", re.I)
_DIALIN_CONN_RE = re.compile(r"Dial-in:\s*(.+?)\s+connected to\s+(\S+)", re.I)
_DIALIN_HANG_RE = re.compile(r"Dial-in:\s*(.+?)\s+hung up", re.I)
_DIALIN_HASH_RE = re.compile(r"([0-9a-f]{16,64})", re.I)
# Gateway peer joined local room server (not phone bridge)
_PEER_JOIN_RE = re.compile(
    r"^(.+?)\s+#(\d+)\s+(?:<([0-9a-f]{16,64})>\s+)?joined\s+([^\s,]+)",
    re.I,
)
_PEER_LEFT_RE = re.compile(
    r"^(.+?)\s+#(\d+)\s+(?:<([0-9a-f]{16,64})>\s+)?left,",
    re.I,
)

_ROOM_RE = re.compile(r"Room destination:\s*([0-9a-f]{32})", re.I)
_DIAL_RE = re.compile(r"Dial-in number for rnphone:\s*([0-9a-f]{32})", re.I)

VOICE_PROFILES = [
    "opus-high", "opus-med", "opus-low",
    "c2-3200", "c2-2400", "c2-1200", "c2-700",
    "music-low", "music-med", "music-high",
]


def _run(cmd, timeout=20, env=None):
    try:
        run_env = None
        if env is not None:
            run_env = os.environ.copy()
            run_env.update(env)
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=run_env)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return 1, str(e)


def _bt_env():
    # Headless gateway: talk to a root PulseAudio session started by fix-audio
    return {"XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR") or "/run/user/0"}


def service_active():
    code, out = _run(["systemctl", "is-active", UNIT], timeout=5)
    return out.strip() == "active"


def _from_file():
    try:
        with open(ADDR_FILE, encoding="utf-8") as f:
            d = json.load(f)
        room = (d.get("room_destination") or "").strip().lower()
        dial = (d.get("dialin") or "").strip().lower() or None
        if len(room) == 32:
            return {
                "room_destination": room,
                "dialin": dial if dial and len(dial) == 32 else None,
                "dialin_room": d.get("dialin_room"),
                "name": d.get("name"),
            }
    except Exception:
        pass
    return None


def _from_journal():
    code, out = _run(["journalctl", "-u", UNIT, "-n", "120", "--no-pager"], timeout=10)
    room = None
    dial = None
    for m in _ROOM_RE.finditer(out):
        room = m.group(1).lower()
    for m in _DIAL_RE.finditer(out):
        dial = m.group(1).lower()
    if not room:
        return None
    data = {
        "room_destination": room,
        "dialin": dial,
        "dialin_room": None,
        "name": None,
    }
    try:
        os.makedirs(STATE, exist_ok=True)
        with open(ADDR_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass
    return data


def read_addresses():
    return _from_file() or _from_journal() or {
        "room_destination": None,
        "dialin": None,
        "dialin_room": None,
        "name": None,
    }


def load_cfg():
    try:
        with open(CFG, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cfg(cfg, restart=True):
    os.makedirs(os.path.dirname(CFG), exist_ok=True)
    raw = json.dumps(cfg, indent=2, ensure_ascii=False) + "\n"
    fd, tmp = tempfile.mkstemp(prefix="noema-voice-", suffix=".json", dir=os.path.dirname(CFG))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(raw)
        os.replace(tmp, CFG)
    except Exception:
        try:
            os.unlink(tmp)
        except Exception:
            pass
        raise
    if restart:
        code, out = _run(["systemctl", "restart", UNIT], timeout=30)
        return code == 0, out.strip()
    return True, ""


def _find_client_bin():
    candidates = [
        os.path.join(HOME, "NOEMA-RNSGate-FULL", ".venv", "bin", "noema-voice-client"),
        os.path.join(HOME, "NOEMA-RNSGate", ".venv", "bin", "noema-voice-client"),
        "/usr/local/bin/noema-voice-client",
    ]
    which = subprocess.run(["bash", "-lc", "command -v noema-voice-client"], capture_output=True, text=True)
    if which.returncode == 0 and (which.stdout or "").strip():
        candidates.insert(0, (which.stdout or "").strip())
    for path in candidates:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def local_talk_status():
    meta = {}
    try:
        with open(LOCAL_META, encoding="utf-8") as f:
            meta = json.load(f) or {}
    except Exception:
        meta = {}
    pid = None
    try:
        with open(LOCAL_PID, encoding="utf-8") as f:
            pid = int((f.read() or "").strip())
    except Exception:
        pid = meta.get("pid")
    running = bool(pid and _pid_alive(int(pid)))
    if not running:
        for path in (LOCAL_PID, LOCAL_META):
            try:
                if os.path.isfile(path):
                    os.unlink(path)
            except Exception:
                pass
        return {
            "running": False,
            "room": None,
            "pid": None,
            "destination": None,
            "remote": False,
            "client": _find_client_bin(),
        }
    return {
        "running": True,
        "room": meta.get("room"),
        "pid": int(pid),
        "started": meta.get("started"),
        "mode": meta.get("mode") or "vox",
        "destination": meta.get("destination"),
        "remote": bool(meta.get("remote")),
        "client": _find_client_bin(),
    }


def local_talk_stop():
    st = local_talk_status()
    pid = st.get("pid")
    if pid and _pid_alive(pid):
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception:
            pass
        for _ in range(20):
            if not _pid_alive(pid):
                break
            time.sleep(0.1)
        if _pid_alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except Exception:
                pass
    for path in (LOCAL_PID, LOCAL_META, LOCAL_FIFO):
        try:
            if os.path.exists(path):
                os.unlink(path)
        except Exception:
            pass
    # Drop sticky call banner after hangup (journal can lag)
    try:
        _dismiss_call("local-stop")
    except Exception:
        pass
    return {"ok": True, "local": local_talk_status()}


def local_talk_cmd(line):
    """Send a slash-command to the running local client (e.g. /answer abcdef12)."""
    st = local_talk_status()
    if not st.get("running"):
        return {"ok": False, "error": "not in a room — press Talk Here first"}
    text = (line or "").strip()
    if not text:
        return {"ok": False, "error": "empty command"}
    if not text.startswith("/"):
        text = "/" + text
    try:
        fd = os.open(LOCAL_FIFO, os.O_WRONLY | os.O_NONBLOCK)
        try:
            os.write(fd, (text + "\n").encode("utf-8"))
        finally:
            os.close(fd)
        return {"ok": True, "sent": text, "local": st}
    except Exception as e:
        return {"ok": False, "error": str(e), "local": st}


def _dialin_room_name():
    cfg = load_cfg()
    addrs = read_addresses()
    return (
        addrs.get("dialin_room")
        or ((cfg.get("dialin") or {}).get("room") if isinstance(cfg.get("dialin"), dict) else None)
        or "Talk"
    )


def _load_call_ui_state():
    try:
        with open(DIALIN_STATE, encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:
        return {}


def _save_call_ui_state(data):
    try:
        os.makedirs(STATE, exist_ok=True)
        with open(DIALIN_STATE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


def _dismiss_call(key):
    if not key:
        return
    st = _load_call_ui_state()
    dismissed = st.get("dismissed") if isinstance(st.get("dismissed"), dict) else {}
    now = int(time.time())
    # drop old dismissals
    dismissed = {k: v for k, v in dismissed.items() if isinstance(v, (int, float)) and now - int(v) < 900}
    dismissed[str(key)] = now
    st["dismissed"] = dismissed
    st["suppress_until"] = now + 120
    st["notified_key"] = ""
    _save_call_ui_state(st)


def _is_dismissed(key):
    st = _load_call_ui_state()
    if float(st.get("suppress_until") or 0) > time.time():
        return True
    dismissed = st.get("dismissed") if isinstance(st.get("dismissed"), dict) else {}
    ts = dismissed.get(str(key))
    if not isinstance(ts, (int, float)):
        return False
    return (time.time() - float(ts)) < 900


def _is_call_suppressed():
    st = _load_call_ui_state()
    return float(st.get("suppress_until") or 0) > time.time()


def dialin_status():
    """Incoming call: phone dial-in ring OR another gateway joined our room server."""
    code, out = _run(
        ["journalctl", "-u", UNIT, "--since", "90 sec ago", "--no-pager", "-o", "cat"],
        timeout=8,
    )
    text = out or ""
    pending = []
    ringing = False
    connected = []
    hung = []
    peers = {}  # key -> {name, room, id, hash, by_phone, present}
    for line in text.splitlines():
        raw = line.strip()
        if not raw:
            continue
        m = _DIALIN_WAIT_RE.search(raw)
        if m:
            h = (m.group(1) or m.group(2) or "").lower()
            hm = _DIALIN_HASH_RE.search(h) or _DIALIN_HASH_RE.search(raw)
            caller = (hm.group(1).lower() if hm else h)[:32]
            if caller and caller not in pending:
                pending.append(caller)
            ringing = True
            continue
        if _DIALIN_RING_RE.search(raw) or "incoming call" in raw.lower():
            ringing = True
            hm = _DIALIN_HASH_RE.search(raw)
            if hm:
                caller = hm.group(1).lower()[:32]
                if caller and caller not in pending:
                    pending.append(caller)
            continue
        m = _DIALIN_CONN_RE.search(raw)
        if m:
            label = m.group(1)
            room = m.group(2)
            hm = _DIALIN_HASH_RE.search(label) or _DIALIN_HASH_RE.search(raw)
            caller = (hm.group(1).lower()[:32] if hm else label.strip()[:32])
            connected.append({"caller": caller, "room": room, "label": label.strip()[:48]})
            pending = [p for p in pending if p not in caller and caller not in p]
            continue
        m = _DIALIN_HANG_RE.search(raw)
        if m:
            hung.append(m.group(1).strip()[:48])
            continue

        # Gateway / client membership on our room server
        jm = _PEER_JOIN_RE.search(raw)
        if jm:
            name = (jm.group(1) or "").strip()
            mid = jm.group(2)
            ih = (jm.group(3) or "").lower()
            room = (jm.group(4) or "Talk").strip()
            by_phone = "by phone" in raw.lower()
            key = ih or f"id:{mid}:{name.lower()}"
            peers[key] = {
                "key": key,
                "name": name[:48],
                "member_id": mid,
                "hash": ih[:32] if ih else "",
                "room": room,
                "by_phone": by_phone,
                "present": True,
            }
            continue
        lm = _PEER_LEFT_RE.search(raw)
        if lm:
            name = (lm.group(1) or "").strip()
            mid = lm.group(2)
            ih = (lm.group(3) or "").lower()
            key = ih or f"id:{mid}:{name.lower()}"
            if key in peers:
                peers[key]["present"] = False
            else:
                # left without a join in window — ignore
                pass
            continue

    phone_active = connected[-1] if connected else None
    phone_alerting = bool(pending) or (ringing and not phone_active)

    local = local_talk_status()
    local_in_room = bool(
        local.get("running")
        and not local.get("remote")
        and local.get("room")
    )
    local_room = str(local.get("room") or "").lower() if local_in_room else ""

    # Peers still present on our server (exclude phone bridge — handled above)
    gateway_pending = []
    gateway_active = None
    present_peers = []
    for p in peers.values():
        if not p.get("present") or p.get("by_phone"):
            continue
        if _is_dismissed(p.get("key")):
            continue
        room = p.get("room") or "Talk"
        present_peers.append({
            "caller": p.get("hash") or p.get("key"),
            "label": p.get("name") or "peer",
            "room": room,
            "kind": "gateway",
            "key": p.get("key"),
            "name": p.get("name") or "",
        })

    if local_in_room:
        # One "Gateway" seat in our room is us — don't treat solo presence as a call
        skipped_self = False
        others = []
        for p in present_peers:
            same = str(p.get("room") or "").lower() == local_room
            if (
                same
                and not skipped_self
                and str(p.get("name") or "").lower() == "gateway"
            ):
                skipped_self = True
                continue
            if same:
                others.append(p)
        if others:
            gateway_active = others[-1]
    else:
        gateway_pending = present_peers

    kind = "none"
    room = _dialin_room_name()
    active = None
    out_pending = []

    if _is_call_suppressed():
        phone_alerting = False
        phone_active = None
        gateway_pending = []
        gateway_active = None
        pending = []

    if phone_alerting or phone_active:
        kind = "phone"
        room = (phone_active or {}).get("room") or room
        active = phone_active
        out_pending = pending[-5:]
        alerting = phone_alerting
        peers_out = []
    elif gateway_pending:
        kind = "gateway"
        last = gateway_pending[-1]
        room = last.get("room") or room
        out_pending = [g.get("caller") for g in gateway_pending if g.get("caller")][-5:]
        active = None
        alerting = True
        peers_out = gateway_pending[-5:]
    elif gateway_active:
        kind = "gateway"
        room = gateway_active.get("room") or room
        active = gateway_active
        out_pending = [gateway_active.get("caller")] if gateway_active.get("caller") else []
        alerting = False
        # keep peer visible so Reject/Answer have an id
        peers_out = [gateway_active]
    else:
        alerting = False
        peers_out = []

    return {
        "ok": True,
        "alerting": alerting,
        "pending": out_pending,
        "active": active,
        "room": room,
        "kind": kind,
        "peers": peers_out,
        "local": local,
    }


def dialin_answer(body=None):
    body = body or {}
    st = dialin_status()
    kind = st.get("kind") or "phone"
    prefix = re.sub(r"[^0-9a-fA-F]", "", str(body.get("caller") or body.get("prefix") or ""))
    if not prefix and st.get("pending"):
        prefix = re.sub(r"[^0-9a-fA-F]", "", str(st["pending"][-1]))
    room = body.get("room") or st.get("room") or "Talk"
    if st.get("peers") and not body.get("room"):
        room = st["peers"][-1].get("room") or room

    local = local_talk_status()
    need_join = not (
        local.get("running")
        and not local.get("remote")
        and str(local.get("room") or "").lower() == str(room).lower()
    )
    if need_join:
        data, code = local_talk_start({"room": room, "mode": "vox", "display_name": "Gateway"})
        if not data.get("ok"):
            return data, code
        time.sleep(1.5)

    # Phone dial-in needs /answer; gateway peer is already in the room
    if kind == "phone" and len(prefix) >= 8:
        sent = local_talk_cmd(f"/answer {prefix[:12].lower()}")
        return {
            "ok": True,
            "answer": sent,
            "kind": kind,
            "dialin": dialin_status(),
            "local": local_talk_status(),
            "note": "joined room and sent /answer",
        }, 200

    return {
        "ok": True,
        "kind": kind,
        "dialin": dialin_status(),
        "local": local_talk_status(),
        "note": "joined room to answer gateway call" if kind == "gateway" else "joined dial-in room",
    }, 200


def dialin_reject(body=None):
    """Always clear the banner. Phone: try /reject when possible. Gateway: dismiss only."""
    body = body or {}
    st = dialin_status()
    kind = st.get("kind") or "none"

    keys = []
    raw = str(body.get("caller") or body.get("prefix") or body.get("key") or "").strip()
    if raw:
        keys.append(raw)
        hex_only = re.sub(r"[^0-9a-fA-F]", "", raw).lower()
        if hex_only:
            keys.append(hex_only)
    for p in st.get("peers") or []:
        for k in (p.get("key"), p.get("caller"), p.get("label")):
            if k:
                keys.append(str(k))
    if st.get("active"):
        for k in (st["active"].get("key"), st["active"].get("caller"), st["active"].get("label")):
            if k:
                keys.append(str(k))
    for p in st.get("pending") or []:
        if p:
            keys.append(str(p))

    # Always suppress banner even if we have no id (Reject must never stick)
    if not keys:
        _dismiss_call("manual-reject")
    else:
        seen = set()
        for k in keys:
            if k in seen:
                continue
            seen.add(k)
            _dismiss_call(k)

    sent = None
    prefix = re.sub(r"[^0-9a-fA-F]", "", raw or (st.get("pending") or [""])[-1] or "")
    if kind == "phone" and len(prefix) >= 8:
        local = local_talk_status()
        if local.get("running"):
            sent = local_talk_cmd(f"/reject {prefix[:12].lower()}")

    return {
        "ok": True,
        "kind": kind,
        "reject": sent,
        "note": "dismissed",
        "dialin": dialin_status(),
    }, 200


def local_talk_start(body=None):
    body = body or {}
    room = _norm_name(body.get("room") or body.get("name") or "Talk")
    password = body.get("password")
    if password is not None:
        password = str(password)
    mode = (body.get("mode") or "vox").strip().lower()
    if mode not in ("vox", "open", "ptt"):
        mode = "vox"
    name = _norm_name(body.get("display_name") or "Gateway") or "Gateway"

    client = _find_client_bin()
    if not client:
        return {
            "ok": False,
            "error": "noema-voice-client not installed on gateway (re-run Voice install)",
        }, 500

    addrs = read_addresses()
    local_dest = (addrs.get("room_destination") or "").strip().lower()
    raw_dest = (body.get("destination") or body.get("server") or body.get("hash") or "").strip().lower()
    raw_dest = re.sub(r"[^0-9a-f]", "", raw_dest)
    if raw_dest:
        if len(raw_dest) != 32:
            return {"ok": False, "error": "bad remote hash — need 32 hex chars (room server hash)"}, 400
        dest = raw_dest
        remote = dest != local_dest
    else:
        dest = local_dest
        remote = False
        if len(dest) != 32:
            return {"ok": False, "error": "local voice server hash missing — start Voice first"}, 400

    # Stop previous local session if any
    local_talk_stop()

    # Prefer Bluetooth headset defaults already set by noema-bt-headset
    env = os.environ.copy()
    env.update(_bt_env())
    env.setdefault("HOME", HOME)

    os.makedirs(STATE, exist_ok=True)
    # Command FIFO (O_RDWR avoids open() blocking until a peer appears)
    try:
        if os.path.exists(LOCAL_FIFO):
            os.unlink(LOCAL_FIFO)
        os.mkfifo(LOCAL_FIFO, 0o600)
    except Exception:
        pass
    cmd = [
        client,
        dest,
        "--configdir", os.path.join(HOME, ".reticulum"),
        "--room", room,
        "--name", name,
        "--mode", mode,
    ]
    if password:
        cmd.extend(["--password", password])

    try:
        logf = open(LOCAL_LOG, "ab", buffering=0)
        fifo_fd = os.open(LOCAL_FIFO, os.O_RDWR | os.O_NONBLOCK)
        proc = subprocess.Popen(
            cmd,
            stdout=logf,
            stderr=subprocess.STDOUT,
            stdin=fifo_fd,
            env=env,
            start_new_session=True,
        )
        try:
            os.close(fifo_fd)
        except Exception:
            pass
    except Exception as e:
        return {"ok": False, "error": str(e)}, 500

    meta = {
        "pid": proc.pid,
        "room": room,
        "mode": mode,
        "started": int(time.time()),
        "destination": dest,
        "remote": remote,
        "fifo": LOCAL_FIFO,
        "cmd": cmd,
    }
    try:
        with open(LOCAL_PID, "w", encoding="utf-8") as f:
            f.write(str(proc.pid))
        with open(LOCAL_META, "w", encoding="utf-8") as f:
            json.dump(meta, f)
    except Exception:
        pass

    # Brief settle — catch instant crash (audio/path)
    time.sleep(1.2)
    if proc.poll() is not None:
        tail = ""
        try:
            with open(LOCAL_LOG, "rb") as f:
                tail = f.read()[-2000:].decode("utf-8", "replace")
        except Exception:
            pass
        local_talk_stop()
        return {
            "ok": False,
            "error": "local client exited immediately",
            "output": tail.strip(),
        }, 500

    return {"ok": True, "local": local_talk_status(), "log": LOCAL_LOG}, 200


def status():
    addrs = read_addresses()
    cfg = load_cfg()
    return {
        "ok": True,
        "active": service_active(),
        "address": addrs.get("room_destination"),
        "room_destination": addrs.get("room_destination"),
        "dialin": addrs.get("dialin"),
        "dialin_room": addrs.get("dialin_room") or ((cfg.get("dialin") or {}).get("room")),
        "rooms": list(cfg.get("rooms") or []),
        "profiles": VOICE_PROFILES,
        "config": cfg,
        "local": local_talk_status(),
        "dialin_call": dialin_status(),
        # BT is slow (bluetoothctl); UI loads it via /api/voice/bt/status on demand
        "bt": None,
    }


def start():
    code, out = _run(["systemctl", "start", UNIT])
    return {"ok": code == 0, "output": out.strip(), "active": service_active()}


def stop():
    code, out = _run(["systemctl", "stop", UNIT])
    return {"ok": code == 0, "output": out.strip(), "active": service_active()}


_BT_DEV_RE = re.compile(
    r"\[\s*(AUDIO|RNODE|OTHER)\s*\]\s+([0-9A-Fa-f:]{11,17})\s+(.*)$",
    re.M,
)
_BT_LINK_RE = re.compile(
    r"\[\s*(CONNECTED|PAIRED)\s*\]\s+([0-9A-Fa-f:]{11,17})\s+(.*)$",
    re.M,
)
_HEADSET_NAME_RE = re.compile(
    r"redmi.?buds|mi.?buds|xiaomi.?buds|buds|airpods|galaxy.?buds|freebuds|"
    r"ear.?buds?|headset|headphone|wh-?1000|sony.?wf|wf-\d|jabra|soundcore|"
    r"qcy|haylou|oppo.?enco|realme.?buds|beats|bose.?qc|sennheiser|linkbuds",
    re.I,
)
_JUNK_NAME_RE = re.compile(
    r"\[TV\]|\btv\b|television|samsung|qled|soundbar|kettle|rnode|meshtastic|^x4$|\bx4\b",
    re.I,
)


def _is_headset(name, kind=""):
    n = name or ""
    if _JUNK_NAME_RE.search(n):
        return False
    if kind and kind.upper() == "AUDIO" and _HEADSET_NAME_RE.search(n):
        return True
    return bool(_HEADSET_NAME_RE.search(n))


def _parse_bt_devices(text):
    """Return headset-only devices for the Voice UI."""
    devices = []
    seen = set()
    for m in _BT_DEV_RE.finditer(text or ""):
        mac = m.group(2).upper()
        if mac in seen:
            continue
        seen.add(mac)
        kind = m.group(1).upper()
        name = (m.group(3) or "").strip()
        if not _is_headset(name, kind):
            continue
        devices.append({"kind": "AUDIO", "mac": mac, "name": name})
    def _rank(d):
        name = (d.get("name") or "").lower()
        if "redmi" in name or "buds" in name:
            return (0, name)
        return (1, name)
    devices.sort(key=_rank)
    return devices


def _parse_bt_link(text):
    """Return connected headset + paired headset list for the UI."""
    connected = None
    paired = []
    seen = set()
    for m in _BT_LINK_RE.finditer(text or ""):
        kind = m.group(1).upper()
        mac = m.group(2).upper()
        name = (m.group(3) or "").strip() or "Headset"
        if mac in seen:
            continue
        seen.add(mac)
        item = {"mac": mac, "name": name, "connected": kind == "CONNECTED"}
        if kind == "CONNECTED" and connected is None:
            connected = item
        paired.append(item)
    return connected, paired


def _bt_result(code, out):
    text = out or ""
    need = ("NEED_AUDIO_STACK=1" in text) or ("br-connection-profile-unavailable" in text) or (
        "Protocol not available" in text
    )
    connected, paired = _parse_bt_link(text)
    return {
        "ok": code == 0,
        "text": text,
        "devices": _parse_bt_devices(text),
        "connected": connected,
        "paired": paired,
        "need_audio_stack": bool(need and code != 0),
    }


def bt_status():
    code, out = _run(["/usr/local/bin/noema-bt-headset.sh", "status"], timeout=40, env=_bt_env())
    return _bt_result(code, out)


def bt_scan():
    # Script ~14s discovery + a few seconds overhead. Keep API headroom high
    # even if an older dashboard still had a 30s client-side expectation.
    code, out = _run(["/usr/local/bin/noema-bt-headset.sh", "scan"], timeout=90, env=_bt_env())
    return _bt_result(code, out or "scan finished with no output")


def bt_fix_audio():
    code, out = _run(["/usr/local/bin/noema-bt-headset.sh", "fix-audio"], timeout=300, env=_bt_env())
    return _bt_result(code, out or "fix-audio finished")


def _bt_with_audio_retry(action, mac):
    """Pair/connect; if A2DP/HFP missing, install audio stack once and retry."""
    code, out = _run(["/usr/local/bin/noema-bt-headset.sh", action, mac], timeout=180, env=_bt_env())
    result = _bt_result(code, out)
    if result.get("ok") or not result.get("need_audio_stack"):
        return result
    fix = bt_fix_audio()
    code2, out2 = _run(["/usr/local/bin/noema-bt-headset.sh", action, mac], timeout=180, env=_bt_env())
    result2 = _bt_result(code2, out2)
    result2["text"] = (fix.get("text") or "") + "\n" + (result2.get("text") or "")
    return result2


def bt_pair(mac):
    return _bt_with_audio_retry("pair", mac)


def bt_connect(mac):
    return _bt_with_audio_retry("connect", mac)


def bt_unpair(mac):
    code, out = _run(["/usr/local/bin/noema-bt-headset.sh", "unpair", mac], timeout=40, env=_bt_env())
    return _bt_result(code, out)


def _norm_name(name):
    return (name or "").strip()


def _room_from_body(body, existing=None):
    existing = existing or {}
    name = _norm_name(body.get("name") if body.get("name") is not None else existing.get("name"))
    if not name:
        return None, "name required"
    if len(name) > 48:
        return None, "name too long"
    profile = (body.get("profile") if body.get("profile") is not None else existing.get("profile")) or "opus-med"
    if profile not in VOICE_PROFILES:
        return None, "bad profile"
    try:
        max_members = int(body.get("max_members") if body.get("max_members") is not None else existing.get("max_members") or 16)
    except (TypeError, ValueError):
        return None, "bad max_members"
    if not 1 <= max_members <= 64:
        return None, "max_members must be 1..64"
    password = body.get("password") if "password" in body else existing.get("password")
    if password is not None:
        password = str(password).strip() or None
    description = body.get("description") if "description" in body else existing.get("description")
    if description is not None:
        description = str(description).strip()
    ptt = body.get("ptt") if "ptt" in body else existing.get("ptt")
    room = {
        "name": name,
        "profile": profile,
        "max_members": max_members,
    }
    if description:
        room["description"] = description
    if password:
        room["password"] = password
    if ptt:
        room["ptt"] = True
    return room, None


def rooms_list():
    cfg = load_cfg()
    return {"ok": True, "rooms": list(cfg.get("rooms") or []), "profiles": VOICE_PROFILES, "active": service_active()}


def room_add(body):
    room, err = _room_from_body(body or {})
    if err:
        return {"ok": False, "error": err}, 400
    cfg = load_cfg()
    rooms = list(cfg.get("rooms") or [])
    if any(_norm_name(r.get("name")).lower() == room["name"].lower() for r in rooms if isinstance(r, dict)):
        return {"ok": False, "error": "room already exists"}, 409
    rooms.append(room)
    cfg["rooms"] = rooms
    ok, out = save_cfg(cfg, restart=True)
    return {"ok": ok, "rooms": rooms, "restart": ok, "output": out}, (200 if ok else 500)


def room_update(name, body):
    name = _norm_name(name)
    cfg = load_cfg()
    rooms = list(cfg.get("rooms") or [])
    idx = next((i for i, r in enumerate(rooms) if isinstance(r, dict) and _norm_name(r.get("name")).lower() == name.lower()), None)
    if idx is None:
        return {"ok": False, "error": "not found"}, 404
    room, err = _room_from_body(body or {}, existing=rooms[idx])
    if err:
        return {"ok": False, "error": err}, 400
    # rename clash
    if room["name"].lower() != name.lower() and any(
        isinstance(r, dict) and _norm_name(r.get("name")).lower() == room["name"].lower()
        for i, r in enumerate(rooms) if i != idx
    ):
        return {"ok": False, "error": "room already exists"}, 409
    old_name = rooms[idx].get("name")
    rooms[idx] = room
    cfg["rooms"] = rooms
    dialin = cfg.get("dialin")
    if isinstance(dialin, dict) and dialin.get("room") == old_name:
        dialin["room"] = room["name"]
        cfg["dialin"] = dialin
    ok, out = save_cfg(cfg, restart=True)
    return {"ok": ok, "rooms": rooms, "restart": ok, "output": out}, (200 if ok else 500)


def room_delete(name):
    name = _norm_name(name)
    cfg = load_cfg()
    rooms = list(cfg.get("rooms") or [])
    if len(rooms) <= 1:
        return {"ok": False, "error": "need at least one room"}, 400
    kept = [r for r in rooms if not (isinstance(r, dict) and _norm_name(r.get("name")).lower() == name.lower())]
    if len(kept) == len(rooms):
        return {"ok": False, "error": "not found"}, 404
    cfg["rooms"] = kept
    dialin = cfg.get("dialin")
    if isinstance(dialin, dict) and _norm_name(dialin.get("room")).lower() == name.lower():
        dialin["room"] = kept[0].get("name") if isinstance(kept[0], dict) else "Talk"
        cfg["dialin"] = dialin
    ok, out = save_cfg(cfg, restart=True)
    return {"ok": ok, "rooms": kept, "restart": ok, "output": out}, (200 if ok else 500)


_NOTIFY_HOOK = None  # optional: app._tg_send
_BEEP_HOOK = None    # optional: app._phone_beep
_watcher_started = False
_watcher_lock = threading.Lock()


def _call_event_key(st):
    if not st:
        return ""
    kind = st.get("kind") or "none"
    if st.get("alerting"):
        if st.get("peers"):
            p = st["peers"][-1]
            return f"{kind}:g:{p.get('caller') or p.get('label') or ''}:{p.get('room') or ''}"
        if st.get("pending"):
            return f"{kind}:p:{st['pending'][-1]}"
        return f"{kind}:ring"
    if st.get("active") and st.get("kind") == "gateway":
        a = st["active"]
        return f"{kind}:a:{a.get('caller') or a.get('label') or ''}"
    if st.get("active") and st.get("kind") == "phone":
        a = st["active"]
        return f"phone:a:{a.get('caller') or ''}"
    return ""


def _tg_send_voice(text):
    """Telegram via bridge.cfg (same bot as chat). Independent of notify_chat flag."""
    if _NOTIFY_HOOK:
        try:
            _NOTIFY_HOOK(text)
            return True
        except Exception:
            pass
    try:
        import configparser
        import urllib.parse
        import urllib.request

        c = configparser.ConfigParser()
        c.read("/etc/noema/bridge.cfg")
        if not c.has_section("telegram"):
            return False
        # allow notify_voice=0 to silence; default on
        if c["telegram"].get("notify_voice", "1").strip() == "0":
            return False
        token = c["telegram"].get("bot_token", "").strip()
        chat_id = c["telegram"].get("chat_id", "").strip()
        if not token or not chat_id:
            return False
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        data = urllib.parse.urlencode(
            {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
        ).encode()
        urllib.request.urlopen(url, data, timeout=8)
        return True
    except Exception as e:
        print(f"[VoiceTG] {e}")
        return False


def _ring_beep():
    """Gateway speaker / BT headset beep (PipeWire root session)."""
    if _BEEP_HOOK:
        try:
            _BEEP_HOOK()
        except Exception:
            pass
    try:
        import shutil
        import struct
        import wave

        path = os.path.join(STATE, "voice-ring.wav")
        os.makedirs(STATE, exist_ok=True)
        if not os.path.isfile(path):
            rate = 22050
            length = 0.55
            n = int(rate * length)
            with wave.open(path, "w") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(rate)
                frames = bytearray()
                for i in range(n):
                    t = i / rate
                    # double ring tone
                    if 0.22 <= t < 0.30:
                        sample = 0
                    else:
                        local = t if t < 0.22 else t - 0.30
                        freq = 880 if local < 0.11 else 660
                        env = min(1.0, local / 0.01, max(0.0, (0.22 - local) / 0.04))
                        sample = int(0.55 * env * math.sin(2 * math.pi * freq * local) * 32767)
                    frames += struct.pack("<h", max(-32767, min(32767, sample)))
                out.writeframes(frames)
        env = os.environ.copy()
        env.update(_bt_env())
        player = None
        if shutil.which("paplay"):
            player = ["paplay", path]
        elif shutil.which("pw-play"):
            player = ["pw-play", path]
        elif shutil.which("aplay"):
            player = ["aplay", "-q", path]
        if not player:
            return
        subprocess.Popen(
            player,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
    except Exception as e:
        print(f"[VoiceRing] {e}")


def _format_call_tg(st):
    room = st.get("room") or "Talk"
    kind = st.get("kind") or "phone"
    if kind == "gateway":
        peer = (st.get("peers") or [None])[-1] or st.get("active") or {}
        who = peer.get("label") or peer.get("caller") or "?"
        hid = peer.get("caller") or ""
        line = f"Шлюз: <b>{_html_esc(who)}</b>"
        if hid and hid != who:
            line += f"\n<code>{_html_esc(str(hid)[:32])}</code>"
        return (
            f"📞 <b>NOEMA Voice</b> — входящий\n"
            f"Комната: <code>{_html_esc(room)}</code>\n"
            f"{line}\n"
            f"Дашборд → Voice → ОТВЕТИТЬ"
        )
    caller = ""
    if st.get("pending"):
        caller = st["pending"][-1]
    elif st.get("active"):
        caller = st["active"].get("caller") or ""
    return (
        f"📞 <b>NOEMA Voice</b> — телефон\n"
        f"Dial-in → <code>{_html_esc(room)}</code>\n"
        f"<code>{_html_esc(str(caller)[:32])}</code>\n"
        f"Дашборд → Voice → ОТВЕТИТЬ"
    )


def _html_esc(s):
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _notify_incoming(st, force_beep=False):
    """Telegram once per call key; beep on new call and while still ringing."""
    key = _call_event_key(st)
    if not key:
        return
    ui = _load_call_ui_state()
    last = ui.get("notified_key")
    last_ts = float(ui.get("notified_ts") or 0)
    last_beep = float(ui.get("beep_ts") or 0)
    now = time.time()
    is_new = key != last or (now - last_ts) > 600
    alerting = bool(st.get("alerting"))

    if is_new and (alerting or st.get("kind") in ("gateway", "phone")):
        _tg_send_voice(_format_call_tg(st))
        ui["notified_key"] = key
        ui["notified_ts"] = int(now)
        ui["beep_count"] = 0
        _save_call_ui_state(ui)
        _ring_beep()
        ui = _load_call_ui_state()
        ui["beep_ts"] = int(now)
        ui["beep_count"] = 1
        _save_call_ui_state(ui)
        return

    # Keep ringing while unanswered (dashboard may be closed)
    if alerting:
        count = int(ui.get("beep_count") or 0)
        if count < 8 and (force_beep or (now - last_beep) >= 12):
            _ring_beep()
            ui["beep_ts"] = int(now)
            ui["beep_count"] = count + 1
            _save_call_ui_state(ui)


def _call_watcher_loop():
    while True:
        try:
            if service_active():
                st = dialin_status()
                has_call = st.get("kind") in ("phone", "gateway") and (
                    st.get("alerting")
                    or st.get("pending")
                    or st.get("peers")
                    or st.get("active")
                )
                if has_call:
                    # Peer already in room but we never joined → keep ringing
                    local = st.get("local") or {}
                    in_room = bool(
                        local.get("running")
                        and not local.get("remote")
                        and str(local.get("room") or "").lower()
                        == str(st.get("room") or "").lower()
                    )
                    if not st.get("alerting") and not in_room and (st.get("peers") or st.get("active")):
                        st = dict(st)
                        st["alerting"] = True
                        if not st.get("peers") and st.get("active"):
                            st["peers"] = [st["active"]]
                    _notify_incoming(st)
        except Exception as e:
            print(f"[VoiceWatch] {e}")
        time.sleep(3)


def start_call_watcher(notify_hook=None, beep_hook=None):
    global _NOTIFY_HOOK, _BEEP_HOOK, _watcher_started
    if notify_hook:
        _NOTIFY_HOOK = notify_hook
    if beep_hook:
        _BEEP_HOOK = beep_hook
    with _watcher_lock:
        if _watcher_started:
            return
        _watcher_started = True
        t = threading.Thread(target=_call_watcher_loop, name="voice-call-watch", daemon=True)
        t.start()
        print("[Voice] call watcher started (Telegram + ring)")


def register_routes(app, notify_hook=None, beep_hook=None):
    from flask import jsonify, request

    start_call_watcher(notify_hook=notify_hook, beep_hook=beep_hook)

    @app.route("/api/voice/status")
    def voice_status():
        return jsonify(status())

    @app.route("/api/voice/start", methods=["POST"])
    def voice_start():
        return jsonify(start())

    @app.route("/api/voice/stop", methods=["POST"])
    def voice_stop():
        return jsonify(stop())

    @app.route("/api/voice/rooms")
    def voice_rooms():
        return jsonify(rooms_list())

    @app.route("/api/voice/rooms", methods=["POST"])
    def voice_rooms_add():
        data, code = room_add(request.get_json(silent=True) or {})
        return jsonify(data), code

    @app.route("/api/voice/rooms/<path:name>", methods=["PUT"])
    def voice_rooms_update(name):
        data, code = room_update(name, request.get_json(silent=True) or {})
        return jsonify(data), code

    @app.route("/api/voice/rooms/<path:name>", methods=["DELETE"])
    def voice_rooms_delete(name):
        data, code = room_delete(name)
        return jsonify(data), code

    @app.route("/api/voice/local")
    def voice_local_status():
        return jsonify({"ok": True, "local": local_talk_status()})

    @app.route("/api/voice/local/start", methods=["POST"])
    def voice_local_start():
        data, code = local_talk_start(request.get_json(silent=True) or {})
        return jsonify(data), code

    @app.route("/api/voice/local/stop", methods=["POST"])
    def voice_local_stop():
        return jsonify(local_talk_stop())

    @app.route("/api/voice/dialin")
    def voice_dialin_status():
        return jsonify(dialin_status())

    @app.route("/api/voice/dialin/answer", methods=["POST"])
    def voice_dialin_answer():
        data, code = dialin_answer(request.get_json(silent=True) or {})
        return jsonify(data), code

    @app.route("/api/voice/dialin/reject", methods=["POST"])
    def voice_dialin_reject():
        data, code = dialin_reject(request.get_json(silent=True) or {})
        return jsonify(data), code

    @app.route("/api/voice/bt/status")
    def voice_bt_status():
        return jsonify(bt_status())

    @app.route("/api/voice/bt/scan", methods=["POST"])
    def voice_bt_scan():
        return jsonify(bt_scan())

    @app.route("/api/voice/bt/pair", methods=["POST"])
    def voice_bt_pair():
        mac = (request.get_json(silent=True) or {}).get("mac") or ""
        mac = mac.strip()
        if len(mac) < 11:
            return jsonify({"ok": False, "error": "bad mac"}), 400
        return jsonify(bt_pair(mac))

    @app.route("/api/voice/bt/connect", methods=["POST"])
    def voice_bt_connect():
        mac = (request.get_json(silent=True) or {}).get("mac") or ""
        mac = mac.strip()
        if len(mac) < 11:
            return jsonify({"ok": False, "error": "bad mac"}), 400
        return jsonify(bt_connect(mac))

    @app.route("/api/voice/bt/fix-audio", methods=["POST"])
    def voice_bt_fix_audio():
        return jsonify(bt_fix_audio())

    @app.route("/api/voice/bt/unpair", methods=["POST"])
    def voice_bt_unpair():
        mac = (request.get_json(silent=True) or {}).get("mac") or ""
        mac = mac.strip()
        if len(mac) < 11:
            return jsonify({"ok": False, "error": "bad mac"}), 400
        return jsonify(bt_unpair(mac))

    try:
        view = app.view_functions.get("addresses")
        if view is not None and not getattr(view, "_noema_voice_wrapped", False):

            def addresses_with_voice(*args, **kwargs):
                resp = view(*args, **kwargs)
                try:
                    payload = resp.get_json(silent=True) if hasattr(resp, "get_json") else None
                    if not isinstance(payload, dict):
                        return resp
                    addrs = read_addresses()
                    if addrs.get("room_destination"):
                        payload["voice_room"] = addrs["room_destination"]
                    if addrs.get("dialin"):
                        payload["voice_dialin"] = addrs["dialin"]
                    return jsonify(payload)
                except Exception:
                    return resp

            addresses_with_voice._noema_voice_wrapped = True
            app.view_functions["addresses"] = addresses_with_voice
    except Exception:
        pass

    return True
