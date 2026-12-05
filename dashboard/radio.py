"""NOEMA Radio — radio-lxst station control for the dashboard."""
import json
import os
import re
import shutil
import subprocess
import time

HOME = os.path.expanduser("~")
# Install tree = parent of dashboard/ (works for ~/NOEMA-RNSGate-FULL and local clones)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_HOME_ROOT = os.path.join(HOME, "NOEMA-RNSGate-FULL")
if os.path.isdir(os.path.join(_HOME_ROOT, "radio-lxst")) and not os.path.isfile(
    os.path.join(ROOT, "radio-lxst", "radio_lxst.py")
):
    ROOT = _HOME_ROOT
RADIO_DIR = os.path.join(ROOT, "radio-lxst")
RADIO_PY = os.path.join(RADIO_DIR, "radio_lxst.py")
STATE = os.path.join(HOME, "dashboard", "noema-radio")
SETTINGS = os.path.join(STATE, "settings.json")
IDENTITY = os.path.join(STATE, "identity")
UNIT = "noema-radio"
UNIT_PATH = f"/etc/systemd/system/{UNIT}.service"
TEMPLATE_SETTINGS = os.path.join(ROOT, "config", "noema-radio-settings.json")
TEMPLATE_UNIT = os.path.join(ROOT, "systemd", "noema-radio.service")


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")

_CALL_RE = re.compile(r"Call this identity from Sideband / rnphone:\s*([0-9a-f]{16,64})", re.I)
_DEST_RE = re.compile(r"LXST destination:\s*([0-9a-f]{16,64})", re.I)


def _run(cmd, timeout=30):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return 1, str(e)


def _venv_python():
    for p in (
        os.path.join(ROOT, ".venv", "bin", "python3"),
        os.path.join(ROOT, ".venv", "bin", "python"),
    ):
        if os.path.isfile(p):
            return p
    return "python3"


def _ensure_dirs():
    os.makedirs(STATE, exist_ok=True)
    if not os.path.isfile(SETTINGS):
        src = TEMPLATE_SETTINGS if os.path.isfile(TEMPLATE_SETTINGS) else None
        if src:
            shutil.copy(src, SETTINGS)
        else:
            _write_json(SETTINGS, {"name": "NOEMA Radio", "mode": "url", "url": "", "slots": 4})
    # Keep identity path inside state dir for the station
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {}
    rns = os.path.join(HOME, ".reticulum")
    changed = False
    for k, v in (("identity", IDENTITY), ("rnsconfig", rns)):
        if d.get(k) != v:
            d[k] = v
            changed = True
    if not d.get("name"):
        d["name"] = "NOEMA Radio"
        changed = True
    if "slots" not in d:
        d["slots"] = 4
        changed = True
    if not d.get("mode"):
        d["mode"] = "url" if d.get("url") else ("folder" if d.get("folder") else "url")
        changed = True
    if changed:
        _write_json(SETTINGS, d)
    return d


def load_settings():
    return _ensure_dirs()


def save_settings(body):
    d = _ensure_dirs()
    if not isinstance(body, dict):
        body = {}
    for k in ("name", "url", "folder", "mode"):
        if k in body and body[k] is not None:
            d[k] = str(body[k]).strip()
    if "slots" in body:
        try:
            d["slots"] = max(0, int(body["slots"]))
        except Exception:
            pass
    if d.get("url"):
        d["mode"] = "url"
    elif d.get("folder") and body.get("mode") == "folder":
        d["mode"] = "folder"
    elif not d.get("mode"):
        d["mode"] = "url"
    d["identity"] = IDENTITY
    d["rnsconfig"] = os.path.join(HOME, ".reticulum")
    _write_json(SETTINGS, d)
    return d


def service_active():
    _, out = _run(["systemctl", "is-active", UNIT])
    return (out or "").strip() == "active"


def _ensure_unit():
    _ensure_dirs()
    if not os.path.isfile(RADIO_PY):
        return False, "radio-lxst missing from install tree"
    py = _venv_python()
    if os.path.isfile(TEMPLATE_UNIT):
        text = open(TEMPLATE_UNIT, encoding="utf-8").read()
        # Longer paths first — ROOT replace would break the venv python line.
        text = text.replace("/root/NOEMA-RNSGate-FULL/.venv/bin/python3", py)
        text = text.replace("/root/NOEMA-RNSGate-FULL", ROOT)
        text = text.replace("/root/dashboard/noema-radio", STATE)
        text = text.replace("/root/.reticulum", os.path.join(HOME, ".reticulum"))
        text = text.replace("Environment=HOME=/root", f"Environment=HOME={HOME}")
        venv_bin = os.path.dirname(py)
        text = text.replace(
            f"Environment=PATH={ROOT}/.venv/bin:",
            f"Environment=PATH={venv_bin}:",
        )
        with open(UNIT_PATH, "w", encoding="utf-8") as uf:
            uf.write(text)
    else:
        open(UNIT_PATH, "w").write(
            f"""[Unit]
Description=NOEMA Radio (radio-lxst)
After=network-online.target dashboard.service
[Service]
Type=simple
User=root
Environment=HOME={HOME}
Environment=PATH={os.path.dirname(py)}:/usr/local/bin:/usr/bin:/bin
WorkingDirectory={RADIO_DIR}
ExecStart={py} {RADIO_PY} --settings {SETTINGS} --rnsconfig {HOME}/.reticulum
Restart=on-failure
RestartSec=8
[Install]
WantedBy=multi-user.target
"""
        )
    _run(["systemctl", "daemon-reload"])
    _run(["systemctl", "enable", UNIT])
    return True, "ok"


def _call_id_from_identity():
    try:
        import RNS
        if not os.path.isfile(IDENTITY):
            return ""
        ident = RNS.Identity.from_file(IDENTITY)
        if ident is None:
            return ""
        h = getattr(ident, "hash", None)
        if h is None:
            return ""
        return h.hex() if hasattr(h, "hex") else str(h)
    except Exception:
        return ""


def _call_id_from_journal():
    code, out = _run(["journalctl", "-u", UNIT, "-n", "80", "--no-pager"], timeout=15)
    if code != 0:
        return "", ""
    call = ""
    dest = ""
    for line in out.splitlines():
        m = _CALL_RE.search(line)
        if m:
            call = m.group(1).lower()
        m = _DEST_RE.search(line)
        if m:
            dest = m.group(1).lower()
    return call, dest


def status():
    d = load_settings()
    active = service_active()
    call = _call_id_from_identity()
    dest = ""
    if active:
        jcall, jdest = _call_id_from_journal()
        if jcall:
            call = jcall
        dest = jdest
    return {
        "ok": True,
        "available": os.path.isfile(RADIO_PY),
        "active": active,
        "name": d.get("name") or "NOEMA Radio",
        "url": d.get("url") or "",
        "folder": d.get("folder") or "",
        "mode": d.get("mode") or "url",
        "slots": d.get("slots", 4),
        "call_id": call,
        "lxst_dest": dest,
        "ffmpeg": shutil.which("ffmpeg") is not None,
    }


def start():
    d = load_settings()
    if not (d.get("url") or d.get("folder")):
        return {"ok": False, "error": "set a stream URL (or folder) first", "active": False}
    if not shutil.which("ffmpeg"):
        return {"ok": False, "error": "ffmpeg not installed — Update NOEMA or apt install ffmpeg", "active": False}
    ok, msg = _ensure_unit()
    if not ok:
        return {"ok": False, "error": msg, "active": False}
    # Ensure deps lightly
    pip = os.path.join(ROOT, ".venv", "bin", "pip")
    if os.path.isfile(pip):
        _run([pip, "install", "-q", "lxst", "numpy", "psutil", "cbor2"], timeout=300)
    code, out = _run(["systemctl", "restart", UNIT], timeout=60)
    time.sleep(2)
    st = status()
    st["ok"] = code == 0 and st["active"]
    if not st["ok"]:
        st["error"] = (out or "failed to start").strip()[:400]
    return st


def stop():
    code, out = _run(["systemctl", "stop", UNIT])
    return {"ok": code == 0, "output": out.strip(), "active": service_active()}


def register_routes(app):
    @app.route("/api/radio/status")
    def radio_status():
        from flask import jsonify
        return jsonify(status())

    @app.route("/api/radio/settings", methods=["POST"])
    def radio_settings():
        from flask import jsonify, request
        body = request.get_json(silent=True) or {}
        d = save_settings(body)
        return jsonify({"ok": True, "settings": d})

    @app.route("/api/radio/start", methods=["POST"])
    def radio_start():
        from flask import jsonify, request
        body = request.get_json(silent=True) or {}
        if body:
            save_settings(body)
        return jsonify(start())

    @app.route("/api/radio/stop", methods=["POST"])
    def radio_stop():
        from flask import jsonify
        return jsonify(stop())
