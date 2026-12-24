#!/bin/bash
# Runs after git reset on "Update NOEMA". Keeps pip deps + wardrive + Voice + Radio
# alive without asking the operator to type anything.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HOME_DIR="${HOME:-/root}"
git config --system --get-all safe.directory 2>/dev/null | grep -qxF "$ROOT" || git config --system --add safe.directory "$ROOT" 2>/dev/null || true
VENV_PY="$ROOT/.venv/bin/python3"
VENV_PIP="$ROOT/.venv/bin/pip"
if [ ! -x "$VENV_PY" ]; then
  VENV_PY="$ROOT/.venv/bin/python"
fi
if [ ! -x "$VENV_PIP" ]; then
  echo "post-update: no venv pip at $ROOT/.venv/bin/pip" >&2
  exit 0
fi

echo "post-update: ensuring Python deps in $ROOT/.venv"
"$VENV_PIP" install --upgrade \
  rns lxmf lxmfy flask paho-mqtt nomadnet \
  pytz requests geopy bleak pexpect maxminddb \
  -q || true

# Voice package when present in tree
if [ -d "$ROOT/noema-voice/noema_voice" ] || [ -f "$ROOT/noema-voice/pyproject.toml" ]; then
  "$VENV_PIP" install --force-reinstall --no-deps "$ROOT/noema-voice" -q || true
  "$VENV_PIP" install "lxst>0.5" numpy -q || "$VENV_PIP" install numpy -q || true
fi

# Radio (radio-lxst) deps — station stays off until started from Voice → Radio
if [ -f "$ROOT/radio-lxst/radio_lxst.py" ]; then
  "$VENV_PIP" install "lxst>=0.6.1" numpy psutil cbor2 -q || true
  if ! command -v ffmpeg >/dev/null 2>&1; then
    apt-get update -qq 2>/dev/null || true
    apt-get install -y ffmpeg 2>/dev/null || true
  fi
  mkdir -p "$HOME_DIR/dashboard/noema-radio"
  if [ ! -f "$HOME_DIR/dashboard/noema-radio/settings.json" ] && [ -f "$ROOT/config/noema-radio-settings.json" ]; then
    cp "$ROOT/config/noema-radio-settings.json" "$HOME_DIR/dashboard/noema-radio/settings.json"
  fi
  if [ -f "$ROOT/dashboard/radio.py" ]; then
    cp -f "$ROOT/dashboard/radio.py" "$HOME_DIR/dashboard/radio.py" 2>/dev/null || true
  fi
  if [ -f "$ROOT/systemd/noema-radio.service" ]; then
    RADIO_PY="$VENV_PY"
    [ ! -x "$RADIO_PY" ] && RADIO_PY="$ROOT/.venv/bin/python"
    sed -e "s|/root/NOEMA-RNSGate-FULL/.venv/bin/python3|$RADIO_PY|g" \
        -e "s|/root/NOEMA-RNSGate-FULL|$ROOT|g" \
        -e "s|/root/dashboard/noema-radio|$HOME_DIR/dashboard/noema-radio|g" \
        -e "s|/root/.reticulum|$HOME_DIR/.reticulum|g" \
        -e "s|Environment=HOME=/root|Environment=HOME=$HOME_DIR|g" \
        "$ROOT/systemd/noema-radio.service" > /etc/systemd/system/noema-radio.service
    systemctl daemon-reload
    systemctl enable noema-radio 2>/dev/null || true
    # Do not start without a stream URL — operator presses Start in the dashboard
    echo "post-update: noema-radio.service installed (idle until started)"
  fi
fi

# LXMD (optional dedicated LXMF Propagation Node; stays stopped/disabled until started)
LXMD_DIR="$HOME_DIR/.lxmd"
mkdir -p "$LXMD_DIR"
if [ ! -f "$LXMD_DIR/config" ] && [ -f "$ROOT/config/lxmd.conf" ]; then
  cp "$ROOT/config/lxmd.conf" "$LXMD_DIR/config"
elif [ -f "$LXMD_DIR/config" ]; then
  sed -i 's/^autopeer_maxdepth = 2$/autopeer_maxdepth = 1/' "$LXMD_DIR/config" 2>/dev/null || true
  sed -i 's/^message_storage_limit = \(500\|50\)$/message_storage_limit = 10/' "$LXMD_DIR/config" 2>/dev/null || true
  sed -i 's/^max_peers = [52]$/max_peers = 1/' "$LXMD_DIR/config" 2>/dev/null || true
fi
if [ -x "$ROOT/.venv/bin/lxmd" ] && [ -f "$ROOT/systemd/lxmd.service" ]; then
  sed -e "s|/root/NOEMA-RNSGate-FULL|$ROOT|g" \
      -e "s|/root/.reticulum|$HOME_DIR/.reticulum|g" \
      -e "s|/root/.lxmd|$LXMD_DIR|g" \
      -e "s|WorkingDirectory=/root|WorkingDirectory=$HOME_DIR|g" \
      -e "s|Environment=HOME=/root|Environment=HOME=$HOME_DIR|g" \
      "$ROOT/systemd/lxmd.service" > /etc/systemd/system/lxmd.service
  systemctl daemon-reload
  echo "post-update: lxmd.service installed"
fi

"$VENV_PY" -c "import maxminddb; print('post-update: maxminddb OK')" || {
  echo "post-update: maxminddb still missing after pip" >&2
}

# --- Voice runtime files (missing on gateways upgraded from pre-1.2.0) -----
VOICE_DASH="$HOME_DIR/dashboard"
RNS_CONFIG_DIR="$HOME_DIR/.reticulum"
mkdir -p "$VOICE_DASH/noema-voice-state"
if [ ! -f "$VOICE_DASH/noema-voice-server.json" ]; then
  if [ -f "$ROOT/config/noema-voice-server.json" ]; then
    cp "$ROOT/config/noema-voice-server.json" "$VOICE_DASH/noema-voice-server.json"
  elif [ -f "$ROOT/noema-voice/server.noema.json" ]; then
    cp "$ROOT/noema-voice/server.noema.json" "$VOICE_DASH/noema-voice-server.json"
  fi
  echo "post-update: wrote $VOICE_DASH/noema-voice-server.json"
fi
# Keep ~/dashboard/voice.py in sync if that tree is used elsewhere
if [ -f "$ROOT/dashboard/voice.py" ]; then
  cp -f "$ROOT/dashboard/voice.py" "$VOICE_DASH/voice.py" 2>/dev/null || true
fi
if [ -f "$ROOT/scripts/noema-bt-headset.sh" ]; then
  install -m 755 "$ROOT/scripts/noema-bt-headset.sh" /usr/local/bin/noema-bt-headset.sh
fi
if [ -f "$ROOT/scripts/noema-voice-status.sh" ]; then
  install -m 755 "$ROOT/scripts/noema-voice-status.sh" /usr/local/bin/noema-voice-status.sh
fi

if [ -x "$ROOT/.venv/bin/noema-voice-server" ]; then
  cat > /etc/systemd/system/noema-voice.service << VOICEEOF
[Unit]
Description=NOEMA Voice server (live rooms)
After=network-online.target dashboard.service
PartOf=dashboard.service
Wants=network-online.target

[Service]
Type=simple
User=root
Environment=HOME=$HOME_DIR
Environment=PATH=$ROOT/.venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
WorkingDirectory=$HOME_DIR
ExecStartPre=/bin/bash -c 'for i in \$(seq 1 45); do curl -sf http://127.0.0.1:8081/api/version >/dev/null 2>&1 && exit 0; sleep 1; done; echo "dashboard not ready"; exit 1'
ExecStart=$ROOT/.venv/bin/noema-voice-server --config $VOICE_DASH/noema-voice-server.json --configdir $RNS_CONFIG_DIR --statedir $VOICE_DASH/noema-voice-state
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
VOICEEOF
  systemctl daemon-reload
  systemctl enable --now noema-voice 2>/dev/null || systemctl enable noema-voice 2>/dev/null || true
  systemctl restart noema-voice 2>/dev/null || systemctl start noema-voice 2>/dev/null || true
  echo "post-update: noema-voice.service installed and started"
else
  echo "post-update: noema-voice-server missing in venv" >&2
fi

# --- Wardrive map (always reinstall units — enable-only left upgraded hosts empty) ---
WARDRIVE_DIR="$ROOT/wardrive"
PYTHON="$VENV_PY"
if [ -f "$WARDRIVE_DIR/bot/wardrive_bot.py" ] && [ -f "$WARDRIVE_DIR/map/map_server.py" ]; then
  mkdir -p /etc/reticulum
  if [ ! -f /etc/reticulum/wardrive_bot.json ]; then
    cp "$WARDRIVE_DIR/config/wardrive_bot.json" /etc/reticulum/wardrive_bot.json
  fi
  if [ ! -f /etc/reticulum/wardrive_map.json ]; then
    sed "s|/root/.reticulum/storage|$RNS_CONFIG_DIR/storage|g" \
      "$WARDRIVE_DIR/config/wardrive_map.json" > /etc/reticulum/wardrive_map.json
  fi
  write_wd_unit() {
    local name="$1" desc="$2" exec="$3" workdir="$4" after="$5"
    cat > "/etc/systemd/system/${name}.service" << WDEOF
[Unit]
Description=${desc}
After=${after}
PartOf=dashboard.service

[Service]
User=root
WorkingDirectory=${workdir}
Environment=HOME=${HOME_DIR}
Environment=PATH=${ROOT}/.venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
ExecStartPre=/bin/bash -c 'for i in \$(seq 1 30); do curl -sf http://127.0.0.1:8081/api/version >/dev/null 2>&1 && exit 0; sleep 1; done; echo "dashboard not ready"; exit 1'
ExecStart=${exec}
StandardOutput=journal
StandardError=journal
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
WDEOF
  }
  write_wd_unit "wardrive_bot" \
    "NOEMA Wardrive Collector" \
    "$PYTHON -u $WARDRIVE_DIR/bot/wardrive_bot.py" \
    "$WARDRIVE_DIR/bot" \
    "network.target dashboard.service"
  write_wd_unit "wardrive_map" \
    "NOEMA Wardrive Coverage Map" \
    "$PYTHON $WARDRIVE_DIR/map/map_server.py" \
    "$WARDRIVE_DIR/map" \
    "network.target wardrive_bot.service"
  systemctl daemon-reload
  systemctl enable --now wardrive_bot wardrive_map 2>/dev/null || true
  systemctl restart wardrive_bot wardrive_map 2>/dev/null || true
  sleep 1
  echo "post-update: wardrive_bot=$(systemctl is-active wardrive_bot 2>/dev/null || true) wardrive_map=$(systemctl is-active wardrive_map 2>/dev/null || true)"
else
  echo "post-update: wardrive/ sources missing — skip map services" >&2
fi

# Sync rBrowser & lxmf-tools fixes if standalone ~/rBrowser or ~/lxmf-tools copies are used
if [ -d "$HOME_DIR/rBrowser/rbrowser" ] && [ -f "$ROOT/rBrowser/rbrowser/web_browser.py" ]; then
  cp -f "$ROOT/rBrowser/rbrowser/web_browser.py" "$HOME_DIR/rBrowser/rbrowser/web_browser.py" 2>/dev/null || true
fi
if [ -d "$HOME_DIR/lxmf-tools" ] && [ -f "$ROOT/lxmf-tools/noema_lxmf_bridge.py" ]; then
  cp -f "$ROOT/lxmf-tools/noema_lxmf_bridge.py" "$HOME_DIR/lxmf-tools/noema_lxmf_bridge.py" 2>/dev/null || true
fi
# Ensure RNS shared-instance clients (nomadnet, rbrowser, bridge) restart with dashboard
for _svc in nomadnet rbrowser noema_lxmf_bridge; do
  _unit="/etc/systemd/system/${_svc}.service"
  [ -f "$_unit" ] || continue
  sed -i 's/^After=network\.target rnsd\.service$/After=network.target dashboard.service/' "$_unit" 2>/dev/null || true
  if ! grep -q '^PartOf=dashboard\.service' "$_unit" 2>/dev/null; then
    sed -i '/^After=/a PartOf=dashboard.service' "$_unit" 2>/dev/null || true
  fi
  if [ "$_svc" = "rbrowser" ] && ! grep -q '8081/api/version' "$_unit" 2>/dev/null; then
    sed -i "/^ExecStart=/i ExecStartPre=/bin/bash -c 'for i in \$(seq 1 30); do curl -sf http://localhost:8081/api/version >/dev/null 2>&1 && exit 0; sleep 1; done; echo \"dashboard not ready after 30s\"; exit 1'" "$_unit" 2>/dev/null || true
  fi
done
if [ -f "$HOME_DIR/.nomadnetwork/config" ]; then
  sed -i 's/^announce_interval = 360/announce_interval = 15/' "$HOME_DIR/.nomadnetwork/config" 2>/dev/null || true
fi
systemctl daemon-reload 2>/dev/null || true

# Re-apply Alpine compatibility patch when running inside Noema RNS Phone only.
if [ -f /root/noema-phone/patch-dashboard.py ]; then
  python3 /root/noema-phone/patch-dashboard.py "$ROOT/dashboard/app.py" "$ROOT/wardrive/map/map_server.py" || true
fi

echo "post-update: done"
