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
_DIALIN_HANG_RE = re.compile(
    r"Dial-in:\s*(.+?)\s+hung up(?:\s+after\b)?",
    re.I,
)
_DIALIN_HASH_RE = re.compile(r"([0-9a-f]{8,64})", re.I)
# RNS / journal often prefixes "[2026-12-05 10:30:01] " and/or "[Notice] "
_LOG_TS_RE = re.compile(
    r"^(?:\[\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\]\s*"
    r"|\[\d{2}:\d{2}:\d{2}\]\s*)+"
)
_LOG_LEVEL_RE = re.compile(
    r"^\[(?:Notice|Debug|Error|Warning|Critical|Verbose|info|INFO)\]\s*",
    re.I,
)
# Gateway peer joined local room server (not phone bridge)
_PEER_JOIN_RE = re.compile(
    r"(.+?)\s+#(\d+)\s+(?:<([0-9a-f]{8,64})>\s+|\(anonymous\)\s+)?joined\s+([^\s,]+)",
    re.I,
)
_PEER_LEFT_RE = re.compile(
    r"(.+?)\s+#(\d+)\s+(?:<([0-9a-f]{8,64})>\s+|\(anonymous\)\s+)?left,",
    re.I,
)
_SELF_PEER_NAMES = frozenset(
    {"gateway", "noema", "noema-gateway", "local", "rnsgate", "noema-rnsgate"}
)


def _strip_log_ts(line):
    s = _LOG_TS_RE.sub("", (line or "").strip()).strip()
    s = _LOG_LEVEL_RE.sub("", s).strip()
    return s


def _extract_hex(text):
    """Pull identity hex from <…>, Dial-in labels, or a standalone hex token."""
    if not text:
        return ""
    s = str(text)
    m = re.search(r"<([0-9a-f]{8,64})>", s, re.I)
    if m:
        return m.group(1).lower()[:32]
    m = re.search(
        r"(?:Dial-in:|Phone call from|phone-)\s*([0-9a-f]{8,64})",
        s,
        re.I,
    )
    if m:
        return m.group(1).lower()[:32]
    # Standalone token only (avoid glueing letters from English words)
    m = re.search(r"(?<![0-9a-z])([0-9a-f]{16,64})(?![0-9a-z])", s, re.I)
    if m:
        return m.group(1).lower()[:32]
    return ""


def _voice_journal_text():
    """Collect dial-in related lines from journal (+ recent stdout always)."""
    chunks = []
    code, out = _run(
        ["journalctl", "-u", UNIT, "--since", _JOURNAL_SINCE, "--no-pager", "-o", "cat"],
        timeout=8,
    )
    if out:
        chunks.append(out)
    # Broader catch if unit name/logging differs
    code2, out2 = _run(
        [
            "journalctl",
            "--since",
            _JOURNAL_SINCE,
            "--no-pager",
            "-o",
            "cat",
            "-g",
            r"Dial-in:|Dialin:|by phone|Phone call from",
        ],
        timeout=8,
    )
    if out2:
        chunks.append(out2)
    return "\n".join(chunks)


def _peer_display_name(name):
    n = _strip_log_ts(name)
    n = re.sub(r"^\[\d{4}-\d{2}-\d{2}[^\]]*\]\s*", "", n).strip()
    return n


def _is_self_peer_name(name):
    n = _peer_display_name(name).lower()
    if not n:
        return True
    if n in _SELF_PEER_NAMES:
        return True
    # timestamp leaked into name: "[2026-12-05 10:30:01] Gateway"
    if n.endswith(" gateway") or n.endswith(" local"):
        return True
    return False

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


def _ensure_bt_pulse_defaults():
    """If BlueZ HFP sink/source exist, make them Pulse defaults (USB must not steal Talk)."""
    env = _bt_env()
    try:
        p = subprocess.run(
            ["pactl", "list", "short", "sinks"],
            capture_output=True, text=True, timeout=5, env={**os.environ, **env},
        )
        sink = ""
        for line in (p.stdout or "").splitlines():
            parts = line.split()
            if len(parts) >= 2 and "bluez_output." in parts[1]:
                sink = parts[1]
                break
        p2 = subprocess.run(
            ["pactl", "list", "short", "sources"],
            capture_output=True, text=True, timeout=5, env={**os.environ, **env},
        )
        source = ""
        for line in (p2.stdout or "").splitlines():
            parts = line.split()
            if len(parts) >= 2 and "bluez_input." in parts[1] and not parts[1].endswith(".monitor"):
                source = parts[1]
                break
        if sink:
            subprocess.run(
                ["pactl", "set-default-sink", sink],
                capture_output=True, timeout=5, env={**os.environ, **env},
            )
            subprocess.run(
                ["pactl", "set-sink-mute", sink, "0"],
                capture_output=True, timeout=5, env={**os.environ, **env},
            )
        if source:
            subprocess.run(
                ["pactl", "set-default-source", source],
                capture_output=True, timeout=5, env={**os.environ, **env},
            )
            subprocess.run(
                ["pactl", "set-source-mute", source, "0"],
                capture_output=True, timeout=5, env={**os.environ, **env},
            )
    except Exception:
        pass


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


def _hangup_phone_lines(hashes=None, names=None):
    """Tell the live Talk client to drop dial-in bridges (needs /reject that hangs up connected)."""
    st = local_talk_status()
    if not st.get("running"):
        return []
    results = []
    seen = set()
    for h in hashes or []:
        hx = re.sub(r"[^0-9a-fA-F]", "", str(h or "")).lower()
        if len(hx) < 8 or hx in seen:
            continue
        seen.add(hx)
        results.append(local_talk_cmd(f"/reject {hx[:16]}"))
        time.sleep(0.15)
    for name in names or []:
        who = str(name or "").strip()
        if not who or who.lower() in seen:
            continue
        seen.add(who.lower())
        # best-effort if Gateway is operator; reject-by-hash is the real cut
        results.append(local_talk_cmd(f"/kick {who}"))
        time.sleep(0.1)
    return results


def local_talk_stop():
    st = local_talk_status()
    # Leaving Talk must also drop the phone — otherwise audio keeps flowing until THEY hang up
    if st.get("running"):
        try:
            hashes, names = [], []
            # Fresh journal snapshot without full dialin_status recursion cost is OK here
            dstat = dialin_status()
            for p in dstat.get("peers") or []:
                if str(p.get("kind") or "") != "phone":
                    continue
                if p.get("caller"):
                    hashes.append(p.get("caller"))
                if p.get("name") or p.get("label"):
                    names.append(p.get("name") or p.get("label"))
            for p in dstat.get("pending") or []:
                hashes.append(p)
            if dstat.get("active") and str((dstat.get("kind") or "")) == "phone":
                hashes.append(dstat["active"].get("caller"))
                names.append(dstat["active"].get("name") or dstat["active"].get("label"))
            if hashes or names:
                _hangup_phone_lines(hashes, names)
            elif str(dstat.get("kind") or "") == "phone" or dstat.get("alerting"):
                # nuclear: empty /reject → hangup_all_active on patched server
                local_talk_cmd("/reject ")
            time.sleep(0.35)
        except Exception:
            pass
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
        ui = _load_call_ui_state()
        ui["beep_count"] = 99
        ui["ring_caller"] = ""
        ui["ring_since"] = 0
        ui["force_alert"] = ""
        _save_call_ui_state(ui)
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


# Reject mute: seconds only (sticky journal). Hangup ALWAYS clears mute — never 5 min.
_MUTE_TTL = 15
_ANSWER_TTL = 7200  # hangup clears earlier; long calls must stay silent
_TG_SAME_CALLER_TTL = 45
_ALERT_MAX_SEC = 60
_JOURNAL_SINCE = "3 min ago"


def _mark_peers_gone(peers, cid):
    """Hangup/left — clear sticky join so journal ghosts stop alerting."""
    if not cid or not peers:
        return
    cand = _caller_candidates(cid)
    for p in peers.values():
        hx = (p.get("hash") or "")[:32]
        key = p.get("key") or ""
        name = (p.get("name") or "").lower()
        if hx and hx in cand:
            p["present"] = False
        elif key and key in cand:
            p["present"] = False
        elif any(len(c) >= 8 and c in name for c in cand):
            p["present"] = False


def _call_ev_key(cid):
    h = re.sub(r"[^0-9a-f]", "", str(cid or "").lower())
    if len(h) >= 8:
        return h[:12]
    return str(cid or "").lower()[:24]


def _callers_same(a, b):
    if not a or not b:
        return False
    if a == b or a in _caller_candidates(b) or b in _caller_candidates(a):
        return True
    ha = re.sub(r"[^0-9a-f]", "", str(a).lower())
    hb = re.sub(r"[^0-9a-f]", "", str(b).lower())
    return len(ha) >= 8 and len(hb) >= 8 and (ha.startswith(hb[:8]) or hb.startswith(ha[:8]))


def _load_persisted_call_ev():
    st = _load_call_ui_state()
    ev = st.get("call_ev")
    return ev if isinstance(ev, dict) else {}


def _save_persisted_call_ev(ev):
    st = _load_call_ui_state()
    st["call_ev"] = {str(k): v for k, v in (ev or {}).items() if v in ("in", "out")}
    _save_call_ui_state(st)


def _apply_call_ev_edges(call_ev):
    """Run hangup/rejoin side-effects ONLY on edges vs last poll — not every journal replay."""
    prev = _load_persisted_call_ev()
    prev_n = {_call_ev_key(k): v for k, v in prev.items()}
    now_n = {}
    for k, ev in (call_ev or {}).items():
        ck = _call_ev_key(k)
        if not ck:
            continue
        now_n[ck] = ev
        old = prev_n.get(ck)
        if ev == "out" and old != "out":
            _end_call_session(k)
        elif ev == "in" and old == "out":
            _arm_force_alert(k)
    _save_persisted_call_ev(now_n)


def _reset_notify_latches(cid):
    """Clear answered/TG latches. Does NOT clear Reject suppress (ghost journal)."""
    if not cid:
        return
    st = _load_call_ui_state()
    st["answered_caller"] = ""
    st["answered_ts"] = 0
    st["notified_caller"] = ""
    st["notified_key"] = ""
    st["notified_ts"] = 0
    st["beep_count"] = 0
    st["snooze_caller"] = ""
    st["snooze_ts"] = 0
    st["ring_caller"] = ""
    st["ring_since"] = 0
    st["force_alert"] = ""
    st["force_alert_ts"] = 0
    _save_call_ui_state(st)


def _end_call_session(cid):
    """Hangup/left: stop in-call latch. Keep Reject suppress until a NEW join."""
    _reset_notify_latches(cid)
    _unmute_call(cid)


def _clear_session_flags(cid):
    _end_call_session(cid)


def _arm_force_alert(cid):
    """New join after hangup — clear Reject suppress so this call notifies."""
    _reset_notify_latches(cid)
    _unmute_call(cid)
    _clear_suppress(cid)


def _should_force_alert(key):
    if not key:
        return False
    st = _load_call_ui_state()
    fa = str(st.get("force_alert") or "")
    ts = float(st.get("force_alert_ts") or 0)
    if not fa or not ts or time.time() - ts > 90:
        return False
    return fa in _caller_candidates(key)


def _snooze_call(cid):
    """Stop beeping for this unanswered ring without blocking the next call."""
    if not cid:
        return
    hx = re.sub(r"[^0-9a-fA-F]", "", str(cid)).lower()[:32] or str(cid).lower()[:48]
    st = _load_call_ui_state()
    st["snooze_caller"] = hx
    st["snooze_ts"] = int(time.time())
    st["beep_count"] = 99
    st["ring_caller"] = ""
    st["ring_since"] = 0
    _save_call_ui_state(st)


def _is_snoozed(key):
    if not key:
        return False
    st = _load_call_ui_state()
    sc = str(st.get("snooze_caller") or "")
    ts = float(st.get("snooze_ts") or 0)
    if not sc or not ts:
        return False
    if time.time() - ts > _MUTE_TTL:
        return False
    return sc in _caller_candidates(key)


def _suppress_call(key, seconds=180):
    """Reject / ignore this caller until hangup or TTL — Survives journal ghosts."""
    if not key:
        return
    st = _load_call_ui_state()
    now = time.time()
    suppressed = st.get("suppressed") if isinstance(st.get("suppressed"), dict) else {}
    suppressed = {
        k: float(v) for k, v in suppressed.items()
        if isinstance(v, (int, float)) and float(v) > now
    }
    until = now + max(30, int(seconds))
    for c in _caller_candidates(key):
        suppressed[c] = until
    st["suppressed"] = suppressed
    st["beep_count"] = 99
    st["ring_caller"] = ""
    st["ring_since"] = 0
    _save_call_ui_state(st)


def _is_suppressed(key):
    if not key:
        return False
    st = _load_call_ui_state()
    suppressed = st.get("suppressed") if isinstance(st.get("suppressed"), dict) else {}
    now = time.time()
    for c in _caller_candidates(key):
        until = suppressed.get(c)
        if isinstance(until, (int, float)) and float(until) > now:
            return True
    return False


def _clear_suppress(key):
    if not key:
        return
    st = _load_call_ui_state()
    suppressed = st.get("suppressed") if isinstance(st.get("suppressed"), dict) else {}
    cand = _caller_candidates(key)
    changed = False
    for c in list(suppressed.keys()):
        if c in cand or any(len(c) >= 12 and len(x) >= 12 and c[:12] == x[:12] for x in cand):
            suppressed.pop(c, None)
            changed = True
    if changed:
        st["suppressed"] = suppressed
        _save_call_ui_state(st)


def _caller_candidates(key):
    if not key:
        return set()
    out = {str(key), str(key).lower()}
    hx = re.sub(r"[^0-9a-fA-F]", "", str(key)).lower()
    if len(hx) >= 8:
        out.update({hx, hx[:16], hx[:32]})
    return out


def _dismiss_call(key):
    if not key:
        return
    st = _load_call_ui_state()
    dismissed = st.get("dismissed") if isinstance(st.get("dismissed"), dict) else {}
    muted = st.get("muted") if isinstance(st.get("muted"), dict) else {}
    now = int(time.time())
    dismissed = {
        k: v for k, v in dismissed.items()
        if isinstance(v, (int, float)) and now - int(v) < _MUTE_TTL
    }
    muted = {
        k: v for k, v in muted.items()
        if isinstance(v, (int, float)) and now - int(v) < _MUTE_TTL
    }
    for c in _caller_candidates(key):
        dismissed[c] = now
        muted[c] = now
    st["dismissed"] = dismissed
    st["muted"] = muted
    # Do not wipe notified_* here — reject sets them deliberately
    if st.get("answered_caller") in _caller_candidates(key):
        st["answered_caller"] = ""
        st["answered_ts"] = 0
    _save_call_ui_state(st)


def _unmute_call(key):
    """Caller left / hung up — allow the next ring to notify again."""
    if not key:
        return
    st = _load_call_ui_state()
    cand = _caller_candidates(key)
    changed = False
    for field in ("dismissed", "muted"):
        d = st.get(field) if isinstance(st.get(field), dict) else {}
        for c in list(d.keys()):
            if c in cand or any(c.startswith(x[:16]) for x in cand if len(x) >= 16):
                d.pop(c, None)
                changed = True
        st[field] = d
    if st.get("answered_caller") in cand:
        st["answered_caller"] = ""
        st["answered_ts"] = 0
        changed = True
    if st.get("notified_caller") in cand:
        st["notified_caller"] = ""
        st["notified_key"] = ""
        st["beep_count"] = 0
        changed = True
    if changed:
        _save_call_ui_state(st)


def _is_dismissed(key):
    if not key:
        return False
    st = _load_call_ui_state()
    now = time.time()
    dismissed = st.get("dismissed") if isinstance(st.get("dismissed"), dict) else {}
    muted = st.get("muted") if isinstance(st.get("muted"), dict) else {}
    for c in _caller_candidates(key):
        for bucket in (dismissed, muted):
            ts = bucket.get(c)
            if isinstance(ts, (int, float)) and now - float(ts) < _MUTE_TTL:
                return True
    return False


def _mark_answered(key):
    hx = ""
    for c in _caller_candidates(key):
        if re.fullmatch(r"[0-9a-f]{8,}", c or ""):
            hx = c[:32]
            break
    if not hx and key:
        hx = re.sub(r"[^0-9a-fA-F]", "", str(key)).lower()[:32]
    if not hx:
        return
    st = _load_call_ui_state()
    if st.get("answered_caller") == hx and float(st.get("answered_ts") or 0) > time.time() - 5:
        return  # already latched — avoid rewrite thrash
    st["answered_caller"] = hx
    st["answered_ts"] = int(time.time())
    # Stop TG / headset / banner immediately
    st["notified_key"] = f"phone:{hx}"
    st["notified_caller"] = hx
    st["notified_ts"] = int(time.time())
    st["beep_count"] = 99
    st["ring_caller"] = ""
    st["ring_since"] = 0
    st["force_alert"] = ""
    st["force_alert_ts"] = 0
    st["snooze_caller"] = ""
    st["snooze_ts"] = 0
    _save_call_ui_state(st)


def _is_answered(key):
    if not key:
        return False
    st = _load_call_ui_state()
    ans = str(st.get("answered_caller") or "")
    ts = float(st.get("answered_ts") or 0)
    if not ans or time.time() - ts > _ANSWER_TTL:
        return False
    cand = _caller_candidates(key)
    if ans in cand:
        return True
    # Match 8+ hex prefix either way (answer may store 12-char /answer prefix)
    a = re.sub(r"[^0-9a-f]", "", ans.lower())
    for c in cand:
        h = re.sub(r"[^0-9a-f]", "", str(c).lower())
        if len(a) >= 8 and len(h) >= 8 and (a.startswith(h[:8]) or h.startswith(a[:8])):
            return True
    return False


def dialin_status():
    """Incoming call: phone dial-in ring OR another gateway joined our room server."""
    text = _voice_journal_text() or ""
    pending = []
    ringing = False
    connected = []
    hung_ids = set()
    peers = {}  # key -> {name, room, id, hash, by_phone, present}
    # Per-caller last event: "in" (ring/join) or "out" (hangup/left) — chronological
    call_ev = {}

    def _note_in(cid, fresh_ring=False):
        if not cid:
            return
        c = str(cid).lower()[:64]
        call_ev[c] = "in"
        hung_ids.discard(c)
        for x in list(hung_ids):
            if c.startswith(x[:12]) or x.startswith(c[:12]):
                hung_ids.discard(x)
        # Latch changes happen once in _apply_call_ev_edges (not every journal replay)

    def _note_out(cid):
        if not cid:
            return
        c = str(cid).lower()[:64]
        call_ev[c] = "out"
        hung_ids.add(c)
        _mark_peers_gone(peers, c)
        pending[:] = [
            p for p in pending
            if not (_caller_candidates(p) & _caller_candidates(c))
        ]
        connected[:] = [
            x for x in connected
            if not (_caller_candidates(x.get("caller")) & _caller_candidates(c))
        ]

    for line in text.splitlines():
        raw = _strip_log_ts(line)
        if not raw:
            continue
        low = raw.lower()
        m = _DIALIN_WAIT_RE.search(raw)
        if m:
            h = (m.group(1) or m.group(2) or "").lower()
            caller = _extract_hex(h) or _extract_hex(raw) or h[:32]
            if caller and caller not in pending:
                pending.append(caller)
            ringing = True
            _note_in(caller, fresh_ring=True)
            continue
        if _DIALIN_RING_RE.search(raw) or "incoming call" in low:
            ringing = True
            caller = _extract_hex(raw)
            if caller:
                if caller not in pending:
                    pending.append(caller)
                _note_in(caller, fresh_ring=True)
            else:
                # No hash yet — still mark ringing so UI can show generic alert
                ringing = True
            continue
        m = _DIALIN_CONN_RE.search(raw)
        if m:
            # Bridge auto-picks up into the room (~0.6s) — this is NOT "gateway answered"
            label = m.group(1)
            room = m.group(2)
            caller = _extract_hex(label) or _extract_hex(raw) or label.strip()[:32]
            connected.append({"caller": caller, "room": room, "label": label.strip()[:48]})
            if caller and caller not in pending:
                pending.append(caller)
            ringing = True
            _note_in(caller, fresh_ring=True)
            continue
        m = _DIALIN_HANG_RE.search(raw)
        if m:
            who = m.group(1).strip()[:48]
            cid = _extract_hex(who) or _extract_hex(raw) or who
            _note_out(cid)
            continue

        # Gateway / client membership on our room server
        peer_line = raw
        jm = _PEER_JOIN_RE.search(peer_line)
        if jm:
            name = _peer_display_name(jm.group(1) or "")
            mid = jm.group(2)
            ih = (jm.group(3) or "").lower()
            room = (jm.group(4) or "Talk").strip().rstrip(",")
            by_phone = "by phone" in low
            # Our own local Talk client must never look like an incoming call
            if not by_phone and _is_self_peer_name(name):
                continue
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
            if by_phone:
                _note_in(ih[:32] if ih else key, fresh_ring=True)
            continue
        lm = _PEER_LEFT_RE.search(peer_line)
        if lm:
            name = _peer_display_name(lm.group(1) or "")
            mid = lm.group(2)
            ih = (lm.group(3) or "").lower()
            key = ih or f"id:{mid}:{name.lower()}"
            if key in peers:
                peers[key]["present"] = False
            if ih:
                _note_out(ih[:32])
            elif not _is_self_peer_name(name):
                _note_out(key)
            continue
        # Fallback: "… joined Talk by phone" without perfect peer regex
        if "by phone" in low and "joined" in low:
            hx = _extract_hex(raw)
            room_m = re.search(r"joined\s+([^\s,]+)", raw, re.I)
            room = (room_m.group(1) if room_m else "Talk").strip()
            key = hx or f"phone:{hash(raw) & 0xffffffff:08x}"
            peers[key] = {
                "key": key,
                "name": "phone",
                "member_id": "0",
                "hash": hx[:32] if hx else "",
                "room": room,
                "by_phone": True,
                "present": True,
            }
            _note_in(hx or key, fresh_ring=True)
            continue

    # Edge-detect vs previous poll — stops TG/beep spam from replaying journal
    _apply_call_ev_edges(call_ev)

    # Last event wins: only drop if this caller's final event is hangup/left
    def _still_in(cid):
        if not cid:
            return False
        c = str(cid).lower()
        # Prefer exact / prefix match on the stored key
        best = None
        for k, ev in call_ev.items():
            if c == k or c.startswith(k[:16]) or k.startswith(c[:16]):
                best = ev  # chronological overwrite already in call_ev; last write wins per key
        if best is None:
            # fuzzy: any matching key — if ANY is "in" and none later… call_ev is per-key last
            for k, ev in call_ev.items():
                if len(c) >= 8 and len(k) >= 8 and (c[:12] == k[:12]):
                    best = ev
        return best == "in"

    pending = [p for p in pending if p and _still_in(p)]
    connected = [c for c in connected if c and _still_in(c.get("caller"))]
    ringing = bool(pending or connected)

    local = local_talk_status()
    local_in_room = bool(
        local.get("running")
        and not local.get("remote")
        and local.get("room")
    )
    local_room = str(local.get("room") or "").lower() if local_in_room else ""

    phone_peers = []
    gateway_pending = []
    gateway_active = None
    present_peers = []
    for p in peers.values():
        if not p.get("present"):
            continue
        cid = p.get("hash") or p.get("key") or ""
        if p.get("by_phone") and not _still_in(cid):
            continue
        room = p.get("room") or "Talk"
        entry = {
            "caller": p.get("hash") or p.get("key"),
            "label": p.get("name") or ("phone" if p.get("by_phone") else "peer"),
            "room": room,
            "kind": "phone" if p.get("by_phone") else "gateway",
            "key": p.get("key"),
            "name": p.get("name") or "",
        }
        if p.get("by_phone"):
            phone_peers.append(entry)
            if cid and cid not in pending:
                pending.append(cid)
            continue
        present_peers.append(entry)

    if connected and not phone_peers:
        for c in connected:
            phone_peers.append({
                "caller": c.get("caller"),
                "label": c.get("label") or "phone",
                "room": c.get("room") or "Talk",
                "kind": "phone",
                "key": c.get("caller"),
                "name": c.get("label") or "phone",
            })

    # --- SIMPLE RULES (no more loops) ---
    # 1) Reject-suppressed → ignore (until hangup clears suppress)
    # 2) Answered → active, no alert
    # 3) Otherwise live phone/pending → ALERT
    # Never auto-answer just because Gateway sits in Talk.
    phone_peers = [
        p for p in phone_peers
        if not _is_suppressed(p.get("caller") or p.get("key") or "")
    ]
    pending = [p for p in pending if p and not _is_suppressed(p)]

    phone_active = None
    phone_alerting = False
    ui_now = _load_call_ui_state()
    notified_now = str(ui_now.get("notified_caller") or "")
    answered_live = any(
        _is_answered(p.get("caller") or p.get("key") or "")
        for p in phone_peers
    ) or any(_is_answered(p) for p in pending)
    # Already notified + gateway joined the room → in-call, stop spam
    in_call_silence = False
    if phone_peers and local_in_room:
        last0 = phone_peers[-1]
        cid0 = last0.get("caller") or last0.get("key") or ""
        room_ok = str(last0.get("room") or "").lower() == local_room
        if room_ok and (
            answered_live
            or _is_answered(cid0)
            or (notified_now and _callers_same(cid0, notified_now))
        ):
            in_call_silence = True
            if not _is_answered(cid0):
                _mark_answered(cid0)
            answered_live = True
    if phone_peers:
        last = phone_peers[-1]
        if answered_live or in_call_silence:
            phone_active = last
            phone_alerting = False
        else:
            phone_alerting = True
    elif pending:
        phone_alerting = False if answered_live else True

    present_peers = [
        p for p in present_peers
        if not _is_self_peer_name(p.get("name") or p.get("label") or "")
    ]

    if local_in_room:
        others = [
            p for p in present_peers
            if str(p.get("room") or "").lower() == local_room
        ]
        if others:
            gateway_active = others[-1]
    else:
        gateway_pending = []
        for p in present_peers:
            hx = re.sub(r"[^0-9a-f]", "", str(p.get("hash") or p.get("caller") or ""), flags=re.I)
            if len(hx) >= 16 and not _is_suppressed(hx):
                gateway_pending.append(p)

    kind = "none"
    room = _dialin_room_name()
    active = None
    out_pending = []
    alerting = False
    peers_out = []

    if phone_alerting or phone_active:
        kind = "phone"
        room = (phone_active or (phone_peers[-1] if phone_peers else {}) or {}).get("room") or room
        active = phone_active
        alerting = bool(phone_alerting) and not bool(phone_active)
        out_pending = pending[-5:] if alerting else []
        peers_out = phone_peers[-5:] if alerting else ([phone_active] if phone_active else [])
        if alerting and not out_pending and phone_peers:
            out_pending = [p.get("caller") for p in phone_peers if p.get("caller")][-5:]
    elif gateway_pending:
        # Gateway↔gateway: alert once; reject suppresses
        kind = "gateway"
        last = gateway_pending[-1]
        room = last.get("room") or room
        out_pending = [g.get("caller") for g in gateway_pending if g.get("caller")][-5:]
        alerting = True
        peers_out = gateway_pending[-5:]
    elif gateway_active:
        kind = "gateway"
        room = gateway_active.get("room") or room
        active = gateway_active
        peers_out = [gateway_active]

    # Idle: no live phone — clear answered/TG latches + mark call_ev out
    # so the NEXT ring notifies without needing a browser refresh
    if not phone_peers and not pending and not connected and kind != "gateway":
        prev_ev = _load_persisted_call_ev()
        cleared = False
        for k, ev in list(prev_ev.items()):
            if ev == "in":
                prev_ev[k] = "out"
                _end_call_session(k)
                cleared = True
        if cleared:
            _save_persisted_call_ev(prev_ev)
        else:
            ui_idle = _load_call_ui_state()
            if ui_idle.get("answered_caller") or ui_idle.get("notified_caller"):
                who = ui_idle.get("answered_caller") or ui_idle.get("notified_caller")
                _end_call_session(who)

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
    if not prefix and st.get("peers"):
        prefix = re.sub(r"[^0-9a-fA-F]", "", str(st["peers"][-1].get("caller") or ""))
    room = body.get("room") or st.get("room") or "Talk"
    if st.get("peers") and not body.get("room"):
        room = st["peers"][-1].get("room") or room

    # Latch Answer FIRST — stop TG/beep before join work
    answer_ids = [prefix] if prefix else []
    for p in st.get("pending") or []:
        answer_ids.append(str(p))
    for p in st.get("peers") or []:
        answer_ids.extend([str(x) for x in (p.get("caller"), p.get("key")) if x])
    for aid in answer_ids:
        if aid:
            _mark_answered(aid)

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
        for aid in answer_ids:
            if aid:
                _mark_answered(aid)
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
    """Clear banner, stop notify, and actually hang up the phone bridge."""
    body = body or {}
    st = dialin_status()
    kind = st.get("kind") or "none"
    room = st.get("room") or "Talk"

    keys = []
    hashes = []
    names = []
    raw = str(body.get("caller") or body.get("prefix") or body.get("key") or "").strip()
    if raw:
        keys.append(raw)
        hx = re.sub(r"[^0-9a-fA-F]", "", raw).lower()
        if len(hx) >= 8:
            hashes.append(hx)
            keys.append(hx)
    for p in st.get("peers") or []:
        for k in (p.get("key"), p.get("caller"), p.get("label"), p.get("name")):
            if k:
                keys.append(str(k))
        hx = re.sub(r"[^0-9a-fA-F]", "", str(p.get("caller") or p.get("key") or "")).lower()
        if len(hx) >= 8:
            hashes.append(hx)
        if p.get("name") or p.get("label"):
            names.append(str(p.get("name") or p.get("label")))
    if st.get("active"):
        for k in (st["active"].get("key"), st["active"].get("caller"), st["active"].get("label")):
            if k:
                keys.append(str(k))
        hx = re.sub(r"[^0-9a-fA-F]", "", str(st["active"].get("caller") or "")).lower()
        if len(hx) >= 8:
            hashes.append(hx)
        if st["active"].get("label") or st["active"].get("name"):
            names.append(str(st["active"].get("name") or st["active"]["label"]))
    for p in st.get("pending") or []:
        if p:
            keys.append(str(p))
            hx = re.sub(r"[^0-9a-fA-F]", "", str(p)).lower()
            if len(hx) >= 8:
                hashes.append(hx)

    if not keys:
        keys.append("manual-reject")

    # Hard suppress this caller until hangup — Reject must stop spam immediately
    for h in hashes or [raw]:
        if h:
            _suppress_call(h, seconds=120)
    ui = _load_call_ui_state()
    hx0 = (hashes[0] if hashes else re.sub(r"[^0-9a-fA-F]", "", raw).lower())[:32]
    ui["notified_key"] = f"suppressed:{hx0 or 'x'}"
    ui["notified_caller"] = hx0
    ui["notified_ts"] = int(time.time())
    ui["beep_count"] = 99
    ui["answered_caller"] = ""
    ui["answered_ts"] = 0
    ui["ring_caller"] = ""
    ui["ring_since"] = 0
    ui["force_alert"] = ""
    ui["snooze_caller"] = ""
    ui["snooze_ts"] = 0
    ui.pop("suppress_gateway_until", None)
    _save_call_ui_state(ui)

    # Must be in the dial-in room to send /reject (hangs up connected phones on patched server)
    local = local_talk_status()
    need_join = not (
        local.get("running")
        and not local.get("remote")
        and str(local.get("room") or "").lower() == str(room).lower()
    )
    hang = []
    if need_join:
        data, _code = local_talk_start({"room": room, "mode": "vox", "display_name": "Gateway"})
        if data.get("ok"):
            time.sleep(1.0)
            local = local_talk_status()
    if local.get("running"):
        if hashes:
            hang = _hangup_phone_lines(hashes, names)
        else:
            hang = [local_talk_cmd("/reject ")]
        time.sleep(0.4)
        # Leave Talk after hangup — leftover Gateway in room silenced the NEXT call
        try:
            # stop without nested hangup loop: kill client only
            st_loc = local_talk_status()
            pid = st_loc.get("pid")
            if pid and _pid_alive(pid):
                try:
                    os.kill(pid, signal.SIGTERM)
                except Exception:
                    pass
                for _ in range(15):
                    if not _pid_alive(pid):
                        break
                    time.sleep(0.1)
            for path in (LOCAL_PID, LOCAL_META, LOCAL_FIFO):
                try:
                    if os.path.exists(path):
                        os.unlink(path)
                except Exception:
                    pass
        except Exception:
            pass

    empty = {
        "ok": True,
        "alerting": False,
        "pending": [],
        "active": None,
        "peers": [],
        "kind": "none",
        "room": room,
        "local": local_talk_status(),
    }
    return {
        "ok": True,
        "kind": kind,
        "hangup": hang,
        "note": "hung up dial-in",
        "dialin": empty,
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

    # Working setup (FULL): Pulse defaults = bluez when headset connected; no --input/--output
    _ensure_bt_pulse_defaults()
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

    # Talk Here / Answer joined this room — stop ringing for phone already in it
    if not remote:
        try:
            dstat = dialin_status()
            for p in dstat.get("peers") or []:
                if str(p.get("kind") or "") == "phone" and str(p.get("room") or "").lower() == room.lower():
                    _mark_answered(p.get("caller") or p.get("key") or "")
            for p in dstat.get("pending") or []:
                if p:
                    _mark_answered(p)
        except Exception:
            pass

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


def _ensure_voice_unit():
    """Create config + systemd unit on gateways that only git-updated into 1.2.0."""
    os.makedirs(STATE, exist_ok=True)
    root = os.path.join(HOME, "NOEMA-RNSGate-FULL")
    venv_server = os.path.join(root, ".venv", "bin", "noema-voice-server")
    if not os.path.isfile(CFG):
        for src in (
            os.path.join(root, "config", "noema-voice-server.json"),
            os.path.join(root, "noema-voice", "server.noema.json"),
        ):
            if os.path.isfile(src):
                try:
                    import shutil
                    shutil.copy(src, CFG)
                except Exception:
                    pass
                break
    unit_path = f"/etc/systemd/system/{UNIT}.service"
    if os.path.isfile(unit_path) and os.path.isfile(venv_server):
        return True
    if not os.path.isfile(venv_server):
        # Package may be present in tree but not installed into venv yet
        pip = os.path.join(root, ".venv", "bin", "pip")
        pkg = os.path.join(root, "noema-voice")
        if os.path.isfile(pip) and os.path.isdir(pkg):
            _run([pip, "install", "--force-reinstall", "--no-deps", pkg], timeout=300)
            _run([pip, "install", "lxst>0.5", "numpy"], timeout=300)
    if not os.path.isfile(venv_server):
        return False
    body = f"""[Unit]
Description=NOEMA Voice server (live rooms)
After=network-online.target dashboard.service
Wants=network-online.target

[Service]
Type=simple
User=root
Environment=HOME={HOME}
Environment=PATH={root}/.venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
WorkingDirectory={HOME}
ExecStartPre=/bin/bash -c 'for i in $(seq 1 45); do curl -sf http://127.0.0.1:8081/api/version >/dev/null 2>&1 && exit 0; sleep 1; done; echo "dashboard not ready"; exit 1'
ExecStart={venv_server} --config {CFG} --configdir {HOME}/.reticulum --statedir {STATE}
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
"""
    try:
        with open(unit_path, "w") as f:
            f.write(body)
    except Exception:
        return False
    _run(["systemctl", "daemon-reload"])
    _run(["systemctl", "enable", UNIT])
    return os.path.isfile(venv_server)


def start():
    if not _ensure_voice_unit():
        return {
            "ok": False,
            "output": "noema-voice-server not installed — run Update NOEMA once",
            "active": False,
        }
    code, out = _run(["systemctl", "start", UNIT])
    # ExecStartPre waits for dashboard; give it a moment then re-check
    if code != 0 or not service_active():
        time.sleep(2)
        code2, out2 = _run(["systemctl", "start", UNIT])
        if code2 == 0:
            code, out = code2, out2
    return {"ok": code == 0 and service_active(), "output": out.strip(), "active": service_active()}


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


def _pactl(args, timeout=8):
    return _run(["pactl", *args], timeout=timeout, env=_bt_env())


def audio_volume_status():
    """Default sink volume (no forced routing)."""
    code_i, info = _pactl(["info"])
    sink = ""
    source = ""
    for line in (info or "").splitlines():
        if line.startswith("Default Sink:"):
            sink = line.split(":", 1)[1].strip()
        elif line.startswith("Default Source:"):
            source = line.split(":", 1)[1].strip()
    _c, vol_out = _pactl(["get-sink-volume", "@DEFAULT_SINK@"])
    _c, mute_out = _pactl(["get-sink-mute", "@DEFAULT_SINK@"])
    pct = 0
    for m in re.finditer(r"(\d+)%", vol_out or ""):
        pct = max(pct, int(m.group(1)))
    muted = "yes" in (mute_out or "").lower()
    return {
        "ok": True,
        "sink": sink,
        "source": source,
        "volume": pct,
        "muted": muted,
        "raw": (vol_out or "").strip(),
        "bt": "bluez" in (sink or ""),
    }


def audio_volume_set(body=None):
    body = body or {}
    try:
        pct = int(body.get("volume", body.get("pct", 100)))
    except Exception:
        pct = 100
    pct = max(0, min(150, pct))
    mute = body.get("mute")
    _pactl(["set-sink-mute", "@DEFAULT_SINK@", "1" if mute else "0"])
    if not mute:
        _pactl(["set-sink-volume", "@DEFAULT_SINK@", f"{pct}%"])
    st = audio_volume_status()
    st["ok"] = True
    st["set"] = pct
    return st, 200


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


def _stable_caller_id(st):
    """One id per incoming call — stops Telegram spam when key format flips."""
    if not st:
        return ""
    for src in (
        (st.get("pending") or [None])[-1],
        (st.get("peers") or [{}])[-1].get("caller") if st.get("peers") else None,
        (st.get("peers") or [{}])[-1].get("key") if st.get("peers") else None,
        (st.get("active") or {}).get("caller"),
        (st.get("active") or {}).get("key"),
    ):
        if not src:
            continue
        hx = re.sub(r"[^0-9a-fA-F]", "", str(src)).lower()
        if len(hx) >= 8:
            return hx[:32]
        s = str(src).strip().lower()
        if s:
            return s[:48]
    return ""


def _call_event_key(st):
    if not st:
        return ""
    kind = st.get("kind") or "none"
    caller = _stable_caller_id(st)
    if caller:
        return f"{kind}:{caller}"
    if st.get("alerting"):
        return f"{kind}:ring"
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
            f"Дашборд → Voice → ОТВЕТИТЬ / ОТКЛОНИТЬ"
        )
    caller = ""
    if st.get("pending"):
        caller = st["pending"][-1]
    elif st.get("peers"):
        caller = st["peers"][-1].get("caller") or ""
    elif st.get("active"):
        caller = st["active"].get("caller") or ""
    return (
        f"📞 <b>NOEMA Voice</b> — телефон\n"
        f"Dial-in → <code>{_html_esc(room)}</code>\n"
        f"<code>{_html_esc(str(caller)[:32])}</code>\n"
        f"Дашборд → Voice → ОТВЕТИТЬ / ОТКЛОНИТЬ"
    )


def _html_esc(s):
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _notify_incoming(st, force_beep=False):
    """One Telegram per unanswered call; beeps while ringing; silent when answered/rejected."""
    if not st.get("alerting") or st.get("active"):
        return
    caller = _stable_caller_id(st)
    if caller and (_is_answered(caller) or _is_suppressed(caller)):
        return
    # Belt: any pending/peer already answered → never notify
    for p in list(st.get("pending") or []) + [
        (x.get("caller") or x.get("key") or "") for x in (st.get("peers") or [])
    ]:
        if p and _is_answered(p):
            return
    key = _call_event_key(st) or f"{st.get('kind') or 'phone'}:ring"
    ui = _load_call_ui_state()
    last_caller = str(ui.get("notified_caller") or "")
    last_ts = float(ui.get("notified_ts") or 0)
    last_beep = float(ui.get("beep_ts") or 0)
    now = time.time()
    # One TG per ring session (latch cleared on hangup / idle — not a 1h mute)
    already = bool(caller) and last_ts > 0 and _callers_same(caller, last_caller)
    if already:
        count = int(ui.get("beep_count") or 0)
        if count >= 5:
            return
        if force_beep or (now - last_beep) >= 15:
            _ring_beep()
            ui["beep_ts"] = int(now)
            ui["beep_count"] = count + 1
            _save_call_ui_state(ui)
        return
    _tg_send_voice(_format_call_tg(st))
    ui["notified_key"] = key
    ui["notified_caller"] = caller or key
    ui["notified_ts"] = int(now)
    ui["beep_count"] = 1
    ui["beep_ts"] = int(now)
    _save_call_ui_state(ui)
    _ring_beep()


def _call_watcher_loop():
    while True:
        try:
            if service_active():
                st = dialin_status()
                # ONLY real ringing — never force-alert on stale "active" (that spammed Telegram)
                if st.get("alerting") and st.get("kind") in ("phone", "gateway"):
                    _notify_incoming(st)
        except Exception as e:
            print(f"[VoiceWatch] {e}")
        time.sleep(3)


def dialin_clear(body=None):
    """Nuclear clear: suppress current callers, wipe notify, hide banner."""
    st = dialin_status()
    keys = []
    for p in st.get("pending") or []:
        keys.append(str(p))
    for p in st.get("peers") or []:
        keys.extend([str(x) for x in (p.get("key"), p.get("caller"), p.get("label")) if x])
    if st.get("active"):
        keys.extend([str(x) for x in (st["active"].get("key"), st["active"].get("caller"), st["active"].get("label")) if x])
    body = body or {}
    if body.get("caller"):
        keys.append(str(body.get("caller")))
    for k in keys:
        if k:
            _suppress_call(k, seconds=180)
    ui = _load_call_ui_state()
    ui["notified_key"] = "cleared"
    ui["notified_caller"] = ""
    ui["answered_caller"] = ""
    ui["answered_ts"] = 0
    ui["beep_count"] = 99
    ui["notified_ts"] = int(time.time())
    ui["ring_caller"] = ""
    ui["ring_since"] = 0
    _save_call_ui_state(ui)
    return {"ok": True, "dialin": {"ok": True, "alerting": False, "pending": [], "active": None, "peers": [], "kind": "none"}}, 200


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

    @app.route("/api/voice/dialin/clear", methods=["POST"])
    def voice_dialin_clear():
        data, code = dialin_clear(request.get_json(silent=True) or {})
        return jsonify(data), code

    @app.route("/api/voice/audio")
    def voice_audio_status():
        return jsonify(audio_volume_status())

    @app.route("/api/voice/audio", methods=["POST"])
    def voice_audio_set():
        data, code = audio_volume_set(request.get_json(silent=True) or {})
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
