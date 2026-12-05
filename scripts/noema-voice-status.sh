#!/bin/bash
echo "=== service ==="
systemctl is-active noema-voice 2>/dev/null || echo inactive
systemctl status noema-voice --no-pager -l 2>/dev/null | sed -n '1,15p' || true
echo
echo "=== addresses ==="
ADDR=/root/dashboard/noema-voice-state/addresses.json
if [ -f "$ADDR" ]; then
  cat "$ADDR"
else
  journalctl -u noema-voice -n 80 --no-pager 2>/dev/null | grep -E "Room destination|Dial-in number" || echo "(not written yet — restart noema-voice)"
fi
echo
echo "=== last log lines ==="
journalctl -u noema-voice -n 30 --no-pager 2>/dev/null || true
echo
echo "=== config ==="
[ -f /root/dashboard/noema-voice-server.json ] && cat /root/dashboard/noema-voice-server.json || echo missing
