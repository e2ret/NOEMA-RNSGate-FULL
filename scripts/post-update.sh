#!/bin/bash
# Runs after git reset on "Update NOEMA". Keeps pip deps + wardrive + Voice
# alive without asking the operator to type anything.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HOME_DIR="${HOME:-/root}"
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

if systemctl list-unit-files wardrive_bot.service >/dev/null 2>&1; then
  systemctl enable --now wardrive_bot wardrive_map 2>/dev/null || true
fi

echo "post-update: done"
