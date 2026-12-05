#!/bin/bash
# Deploy Voice Bluetooth UI+API+script to EVERY dashboard tree the unit might serve.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"

echo "→ install /usr/local/bin/noema-bt-headset.sh"
install -m 755 "$HERE/scripts/noema-bt-headset.sh" /usr/local/bin/noema-bt-headset.sh

declare -a DIRS=()
add_dir() {
  local d="${1:-}"
  [ -n "$d" ] || return 0
  d="${d%/}"
  [ -d "$d" ] || return 0
  [ -f "$d/index.html" ] || [ -f "$d/app.py" ] || return 0
  local x
  for x in "${DIRS[@]:-}"; do [ "$x" = "$d" ] && return 0; done
  DIRS+=("$d")
}

add_dir /root/dashboard
add_dir "${HOME}/dashboard"
add_dir /root/NOEMA-RNSGate-FULL/dashboard
add_dir /root/NOEMA-RNSGate/dashboard

if command -v systemctl >/dev/null; then
  for unit in dashboard noema-dashboard; do
    wd="$(systemctl show -p WorkingDirectory --value "$unit" 2>/dev/null || true)"
    add_dir "$wd"
    add_dir "${wd}/dashboard"
    exec_start="$(systemctl show -p ExecStart --value "$unit" 2>/dev/null || true)"
    app_path="$(printf '%s\n' $exec_start | grep -E '/.*dashboard/.*\.py$' | head -1 || true)"
    if [ -n "${app_path:-}" ]; then
      add_dir "$(dirname "$app_path")"
    fi
  done
fi

if [ "${#DIRS[@]}" -eq 0 ]; then
  echo "ERROR: no dashboard directories found"
  exit 1
fi

echo "→ copying UI/API into:"
for d in "${DIRS[@]}"; do
  echo "   $d"
  cp -f "$HERE/dashboard/voice.py" "$d/voice.py"
  cp -f "$HERE/dashboard/index.html" "$d/index.html"
  [ -f "$HERE/dashboard/app.py" ] && cp -f "$HERE/dashboard/app.py" "$d/app.py" || true
  mkdir -p "$d/voice_ui"
  [ -f "$HERE/dashboard/voice.js" ] && cp -f "$HERE/dashboard/voice.js" "$d/voice_ui/voice.js" || true
  [ -f "$HERE/dashboard/patch_voice_ui.py" ] && cp -f "$HERE/dashboard/patch_voice_ui.py" "$d/patch_voice_ui.py" || true
done

echo "→ patch noema-voice (stdout dial-in lines + hangup on /reject)"
VOICE_SRC="$HERE/noema-voice/noema_voice"
if [ -d "$VOICE_SRC" ]; then
  for site in \
    /root/NOEMA-RNSGate-FULL/.venv/lib/python*/site-packages/noema_voice \
    /root/NOEMA-RNSGate/.venv/lib/python*/site-packages/noema_voice \
    "${HOME}/NOEMA-RNSGate-FULL/.venv/lib/python*/site-packages/noema_voice"
  do
    for d in $site; do
      [ -d "$d" ] || continue
      echo "   $d"
      cp -f "$VOICE_SRC/dialin.py" "$d/dialin.py"
      cp -f "$VOICE_SRC/server.py" "$d/server.py"
    done
  done
  systemctl restart noema-voice 2>/dev/null || true
fi

echo "→ ensure Bluetooth audio stack"
/usr/local/bin/noema-bt-headset.sh fix-audio || true

echo "→ restart dashboard"
# Clear sticky call-mute so new calls alert again after deploy
python3 - <<'PYCLR' || true
import json, os
candidates = [
    os.path.expanduser("~/dashboard/noema-voice-state/dialin-ui.json"),
    "/root/dashboard/noema-voice-state/dialin-ui.json",
]
for path in candidates:
    if not os.path.isfile(path):
        continue
    try:
        d = json.load(open(path))
    except Exception:
        d = {}
    d.pop("suppress_until", None)
    # Hard reset — no leftover mute / snooze / answered latch
    json.dump({
        "dismissed": {},
        "muted": {},
        "notified_key": "",
        "notified_caller": "",
        "notified_ts": 0,
        "answered_caller": "",
        "answered_ts": 0,
        "beep_count": 0,
        "snooze_caller": "",
        "snooze_ts": 0,
        "ring_caller": "",
        "ring_since": 0,
        "force_alert": "",
        "force_alert_ts": 0,
        "suppressed": {},
        "call_ev": {},
    }, open(path, "w"))
    print("wiped dialin-ui state:", path)
PYCLR

systemctl restart dashboard 2>/dev/null || systemctl restart noema-dashboard 2>/dev/null || true
sleep 1

echo
echo "OK — hard-refresh browser (Cmd+Shift+R)."
echo "Voice → Bluetooth: numbered steps, INSTALL AUDIO, headset buttons after SCAN."
for d in "${DIRS[@]}"; do
  if grep -q 'data-bt-ui="5"' "$d/index.html" 2>/dev/null; then
    echo "  UI v3 OK: $d"
  else
    echo "  WARN no UI v3 marker: $d"
  fi
done
