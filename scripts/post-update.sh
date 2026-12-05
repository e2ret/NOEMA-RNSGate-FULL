#!/bin/bash
# Runs after git reset on "Update NOEMA". Keeps pip deps + wardrive alive
# without asking the operator to type anything.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV_PY="$ROOT/.venv/bin/python3"
VENV_PIP="$ROOT/.venv/bin/pip"
if [ ! -x "$VENV_PY" ]; then
  VENV_PY="$ROOT/.venv/bin/python"
fi
if [ ! -x "$VENV_PIP" ]; then
  echo "post-update: no venv pip at $VENV_PIP" >&2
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

if systemctl list-unit-files wardrive_bot.service >/dev/null 2>&1; then
  systemctl enable --now wardrive_bot wardrive_map 2>/dev/null || true
fi
if systemctl list-unit-files noema-voice.service >/dev/null 2>&1; then
  systemctl enable noema-voice 2>/dev/null || true
fi

echo "post-update: done"
