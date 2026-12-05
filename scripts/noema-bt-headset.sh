#!/bin/bash
# Pair / connect a Bluetooth headset (Classic audio) on the gateway.
# Usage:
#   noema-bt-headset.sh scan
#   noema-bt-headset.sh pair AA:BB:CC:DD:EE:FF
#   noema-bt-headset.sh connect AA:BB:CC:DD:EE:FF
#   noema-bt-headset.sh status
#   noema-bt-headset.sh disconnect

set -uo pipefail

cmd="${1:-status}"
mac="${2:-}"
# Keep wall-clock under ~25s so UI/API never hit old 30s subprocess caps.
SCAN_SECS="${NOEMA_BT_SCAN_SECS:-14}"
SCAN_LOG="${NOEMA_BT_SCAN_LOG:-/tmp/noema-bt-scan.log}"

need_bt() {
  command -v bluetoothctl >/dev/null || { echo "bluetoothctl not found — install bluez"; exit 1; }
  systemctl is-active --quiet bluetooth || systemctl start bluetooth || true
  rfkill unblock bluetooth 2>/dev/null || true
}

is_junk_name() {
  echo "$1" | grep -qiE '\[TV\]|\btv\b|television|samsung|qled|soundbar|kettle|rnode|meshtastic|rak\b|heltec|t-beam|^x4$|\bx4\b'
}

is_headset_name() {
  local n="$1"
  is_junk_name "$n" && return 1
  # Require clear headset/earbuds naming — not short speaker codes like "X4"
  echo "$n" | grep -qiE 'redmi.?buds|mi.?buds|xiaomi.?buds|buds|airpods|galaxy.?buds|freebuds|ear.?buds?|headset|headphone|wh-?1000|sony.?wf|wf-[0-9]|jabra|soundcore|qcy|haylou|oppo.?enco|realme.?buds|beats|bose.?qc|sennheiser|momentum|linkbuds'
}

classify_device() {
  local addr="$1" name="$2" info
  if is_junk_name "$name" || echo "$name" | grep -qiE 'rnode|meshtastic|rak\b|heltec|t-beam'; then
    printf '%s' "RNODE"
    return
  fi
  if is_headset_name "$name"; then
    printf '%s' "AUDIO"
    return
  fi
  info="$(timeout 2 bluetoothctl info "$addr" 2>/dev/null || true)"
  # Strict: headset icons / HFP only — not generic A2DP (TVs, speakers)
  if echo "$info" | grep -qiE 'Icon: audio-headset|Icon: audio-headphones|UUID: Headset|UUID: Handsfree|UUID: Hands-Free|Class:.*(Headset|Headphones)'; then
    if ! is_junk_name "$name"; then
      printf '%s' "AUDIO"
      return
    fi
  fi
  printf '%s' "OTHER"
}

# Machine-readable link lines for the dashboard: [CONNECTED]/[PAIRED]
print_link_state() {
  echo "Link state:"
  local any=0 conn_macs=""
  while read -r _ addr name; do
    [ -n "${addr:-}" ] || continue
    kind="$(classify_device "$addr" "${name:-}")"
    [ "$kind" = "AUDIO" ] || continue
    any=1
    conn_macs="$conn_macs $addr"
    echo "  [CONNECTED]  $addr  ${name:-headset}"
  done < <(bluetoothctl devices Connected 2>/dev/null || true)
  while read -r _ addr name; do
    [ -n "${addr:-}" ] || continue
    kind="$(classify_device "$addr" "${name:-}")"
    [ "$kind" = "AUDIO" ] || continue
    case " $conn_macs " in
      *" $addr "*) continue ;;
    esac
    any=1
    echo "  [PAIRED]  $addr  ${name:-headset}"
  done < <(bluetoothctl devices Paired 2>/dev/null || true)
  if [ "$any" -eq 0 ]; then
    echo "  (none)"
  fi
}

# Print headset-only list for the UI (no RNode / TV / kettle noise).
print_headsets() {
  local any=0
  echo "Headsets (tap in UI to pair):"
  while read -r _ addr name; do
    [ -n "${addr:-}" ] || continue
    kind="$(classify_device "$addr" "${name:-}")"
    [ "$kind" = "AUDIO" ] || continue
    any=1
    echo "  [AUDIO]  $addr  ${name:-unknown}"
  done < <(bluetoothctl devices 2>/dev/null || true)
  if [ "$any" -eq 0 ]; then
    echo "  (none — open case, hold case button until LED blinks, scan again)"
  fi
  echo
  echo "How to pair:"
  echo "  1) Forget/disconnect the headset on the phone."
  echo "  2) Put headset in pairing mode (LED blinks)."
  echo "  3) SCAN in the dashboard → tap the headset."
}

bt_set_scan_filter() {
  local transport="${1:-dual}"
  timeout 8 bluetoothctl >/dev/null 2>&1 <<EOF || true
menu scan
clear
transport $transport
back
EOF
}

# Start PipeWire audio session for the process user (usually root on the gateway).
# Restored from NOEMA-RNSGate-FULL — do not pkill/cold-restart aggressively.
start_pipewire_session() {
  mkdir -p /run/user/0
  chmod 700 /run/user/0 2>/dev/null || true
  export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/0}"
  # Prefer existing user sessions if any
  for u in $(ls /run/user 2>/dev/null || true); do
    if [ -S "/run/user/$u/pipewire-0" ] || [ -S "/run/user/$u/pulse/native" ]; then
      export XDG_RUNTIME_DIR="/run/user/$u"
      XDG_RUNTIME_DIR="/run/user/$u" systemctl --user restart pipewire pipewire-pulse wireplumber 2>/dev/null || true
      return 0
    fi
  done
  # Headless root: launch PipeWire stack into /run/user/0
  if ! [ -S "$XDG_RUNTIME_DIR/pulse/native" ] && ! [ -S "$XDG_RUNTIME_DIR/pipewire-0" ]; then
    if command -v pipewire >/dev/null; then
      nohup pipewire >/tmp/noema-pipewire.log 2>&1 &
      sleep 0.4
    fi
    if command -v pipewire-pulse >/dev/null; then
      nohup pipewire-pulse >/tmp/noema-pipewire-pulse.log 2>&1 &
      sleep 0.4
    fi
    if command -v wireplumber >/dev/null; then
      nohup wireplumber >/tmp/noema-wireplumber.log 2>&1 &
      sleep 0.8
    fi
  else
    # Soft restart wireplumber so bluez profiles reattach
    pkill -u "$(id -u)" -x wireplumber 2>/dev/null || true
    sleep 0.3
    if command -v wireplumber >/dev/null; then
      nohup wireplumber >/tmp/noema-wireplumber.log 2>&1 &
      sleep 0.8
    fi
  fi
  return 0
}

# Load A2DP/HFP backend so connect does not die with br-connection-profile-unavailable
ensure_bt_audio() {
  echo "Preparing Bluetooth audio profiles…"
  start_pipewire_session || true
  if ! command -v pactl >/dev/null; then
    echo "WARN: pactl missing"
    return 1
  fi
  # Wait briefly for pulse socket
  local i
  for i in 1 2 3 4 5; do
    if pactl info >/dev/null 2>&1; then
      break
    fi
    sleep 0.5
  done
  if ! pactl info >/dev/null 2>&1; then
    echo "WARN: no PipeWire/Pulse server on $XDG_RUNTIME_DIR"
    return 1
  fi
  sleep 0.5
  return 0
}

hint_profile_packages() {
  echo
  echo "NEED_AUDIO_STACK=1"
  echo "Audio profile missing — preparing sound automatically…"
}

# True when WirePlumber/PipeWire bluez5 plugin is present on disk
have_spa_bluez() {
  ls /usr/lib/*/spa-*/bluez5 2>/dev/null | head -1 | grep -q . \
    || ls /usr/lib/*/pipewire-*/libspa-bluez5.so 2>/dev/null | head -1 | grep -q . \
    || dpkg -l libspa-0.2-bluetooth 2>/dev/null | grep -q '^ii'
}

# Full forget: disconnect + remove bond (repeat — BlueZ sometimes keeps a ghost entry)
bt_forget_device() {
  local addr="$1"
  timeout 8 bluetoothctl disconnect "$addr" >/dev/null 2>&1 || true
  timeout 8 bluetoothctl remove "$addr" >/dev/null 2>&1 || true
  sleep 1
  timeout 8 bluetoothctl remove "$addr" >/dev/null 2>&1 || true
  # Drop stale cache entry if still listed without a live bond
  if timeout 2 bluetoothctl devices 2>/dev/null | grep -qi "$addr"; then
    timeout 8 bluetoothctl remove "$addr" >/dev/null 2>&1 || true
  fi
}

# Exactly one bluetoothctl process owns agent + scan + pair + trust.
# Split clients are why we only saw "Attempting to pair…" + AdvertisementMonitor.
bt_pair_session() {
  local addr="$1" do_connect="${2:-0}"
  local log="/tmp/noema-bt-pair-session.log"
  : >"$log"
  bt_set_scan_filter dual
  timeout 2 bluetoothctl power on >/dev/null 2>&1 || true
  timeout 2 bluetoothctl pairable on >/dev/null 2>&1 || true
  pkill -f 'bluetoothctl$' >/dev/null 2>&1 || true
  sleep 0.3

  echo "Discovering + pairing $addr in one agent session…"
  # Timing: scan settles → pair while still discoverable → trust → optional connect
  (
    printf 'agent NoInputNoOutput\ndefault-agent\npairable on\nscan on\n'
    sleep 10
    printf 'pair %s\n' "$addr"
    sleep 22
    printf 'trust %s\n' "$addr"
    sleep 2
    if [ "$do_connect" = "1" ]; then
      printf 'connect %s\n' "$addr"
      sleep 14
    fi
    printf 'scan off\nquit\n'
  ) | timeout 60 bluetoothctl 2>&1 | tee "$log"

  if grep -qiE 'Device '"$addr"' not available|Failed to pair|Organization' "$log" 2>/dev/null \
    && ! grep -qiE 'Pairing successful|AlreadyExists' "$log" 2>/dev/null \
    && ! bt_is_paired "$addr"; then
    return 1
  fi
  return 0
}

bt_is_paired() {
  timeout 3 bluetoothctl info "$1" 2>/dev/null | grep -qiE 'Paired:\s*yes'
}

bt_is_connected() {
  timeout 3 bluetoothctl info "$1" 2>/dev/null | grep -qiE 'Connected:\s*yes'
}

bt_scan_transport() {
  local transport="$1" secs="$2"
  echo "→ discovery transport=$transport for ${secs}s…"
  bt_set_scan_filter "$transport"
  : >"$SCAN_LOG"
  (
    printf 'power on\npairable on\nagent on\ndefault-agent\nscan on\n'
    sleep "$secs"
    printf 'scan off\nquit\n'
  ) | timeout $((secs + 4)) bluetoothctl >>"$SCAN_LOG" 2>&1 || true
}

print_scan_hits() {
  echo
  echo "Seen during scan (headsets only):"
  if [ -f "$SCAN_LOG" ]; then
    # Keep only lines that look like buds/headset names
    if grep -E '\[NEW\] Device|\[CHG\] Device .* Name:' "$SCAN_LOG" 2>/dev/null \
      | grep -viE 'rnode|kettle|samsung|\[TV\]|television' \
      | grep -qiE 'buds|headset|headphone|airpods|freebuds|jabra|soundcore|redmi|xiaomi|sony|bose|qcy|haylou|ear'; then
      grep -E '\[NEW\] Device|\[CHG\] Device .* Name:' "$SCAN_LOG" \
        | grep -viE 'rnode|kettle|samsung|\[TV\]|television' \
        | grep -iE 'buds|headset|headphone|airpods|freebuds|jabra|soundcore|redmi|xiaomi|sony|bose|qcy|haylou|ear' \
        | sed 's/^/  /' | tail -n 20
    else
      echo "  (no headset ads — keep LED blinking / forget on phone)"
    fi
  else
    echo "  (no scan log)"
  fi
}

# After RF connect: prefer HFP (mic+speaker) for Voice talk, not music-only A2DP.
# Keep this SIMPLE — aggressive CVSD/USB/stream-move experiments broke duplex.
bt_prefer_talk_profile() {
  local addr="$1"
  local card_mac sink src card prof
  card_mac="$(echo "$addr" | tr ':' '_')"
  sleep 1
  card="$(pactl list short cards 2>/dev/null | awk '{print $2}' | grep -i "bluez_card\\.${card_mac}" | head -1 || true)"
  if [ -z "$card" ]; then
    card="$(pactl list short cards 2>/dev/null | awk '/bluez_card\\./{print $2}' | head -1 || true)"
  fi
  if [ -z "$card" ]; then
    echo "BlueZ sound card not listed yet."
    return 1
  fi
  echo "BlueZ card: $card"
  for prof in headset-head-unit headset_head_unit handsfree_head_unit handsfree-head-unit a2dp-sink a2dp_sink; do
    if pactl set-card-profile "$card" "$prof" 2>/dev/null; then
      echo "Audio profile: $prof"
      break
    fi
  done
  sink="$(pactl list short sinks 2>/dev/null | awk '/bluez_output\\./{print $2}' | head -1 || true)"
  src="$(pactl list short sources 2>/dev/null | awk '/bluez_input\\./{print $2}' | head -1 || true)"
  if [ -n "$sink" ]; then
    pactl set-default-sink "$sink" >/dev/null 2>&1 || true
    pactl set-sink-mute "$sink" 0 >/dev/null 2>&1 || true
    echo "Default speaker: $sink"
  fi
  if [ -n "$src" ]; then
    pactl set-default-source "$src" >/dev/null 2>&1 || true
    pactl set-source-mute "$src" 0 >/dev/null 2>&1 || true
    echo "Default mic: $src"
  else
    echo "WARN: Bluetooth mic not up yet (A2DP music-only). Voice talk needs headset/HFP profile."
  fi
  # Confirm — USB must not remain default while buds are on HFP
  echo "Now: $(pactl info 2>/dev/null | awk -F': ' '/Default Sink|Default Source/{print}')"
  return 0
}

bt_connect_with_profiles() {
  local addr="$1"
  ensure_bt_audio || true
  if ! have_spa_bluez; then
    echo "NEED_AUDIO_STACK=1"
    echo "BlueZ audio plugin missing (libspa-0.2-bluetooth)."
    return 2
  fi
  # Do NOT restart bluetooth on every connect — that drops the link and causes empty attempts.
  timeout 2 bluetoothctl power on >/dev/null 2>&1 || true
  timeout 2 bluetoothctl agent on >/dev/null 2>&1 || true
  local out attempt
  for attempt in 1 2 3; do
    echo "Connect attempt $attempt…"
    out="$(timeout 20 bluetoothctl connect "$addr" 2>&1 || true)"
    echo "$out"
    if echo "$out" | grep -qi 'Connection successful'; then
      bt_prefer_talk_profile "$addr" || true
      return 0
    fi
    if echo "$out" | grep -qi 'profile-unavailable\|Protocol not available'; then
      echo "NEED_AUDIO_STACK=1"
      ensure_bt_audio || true
      systemctl restart bluetooth >/dev/null 2>&1 || true
      sleep 2
      timeout 2 bluetoothctl power on >/dev/null 2>&1 || true
      continue
    fi
    # Device asleep / out of range / still bonded to phone
    if echo "$out" | grep -qiE 'not available|Failed to connect|br-connection-page-timeout|br-connection-canceled|br-connection-timeout'; then
      echo "Headset did not accept connect (asleep, in case, or still on phone)."
      return 3
    fi
    # Hung connect with only AdvertisementMonitor noise
    if echo "$out" | grep -qi 'AdvertisementMonitor' && ! echo "$out" | grep -qiE 'Failed|successful|profile'; then
      echo "No response from headset — open case / pairing mode."
      sleep 1
      continue
    fi
    sleep 1
  done
  if echo "${out:-}" | grep -qi 'profile-unavailable\|Protocol not available'; then
    echo "NEED_AUDIO_STACK=1"
    return 2
  fi
  echo "Headset did not accept connect (asleep, in case, or still on phone)."
  return 3
}

case "$cmd" in
  scan)
    need_bt
    echo "Preparing Bluetooth adapter…"
    timeout 2 bluetoothctl power on >/dev/null 2>&1 || true
    timeout 2 bluetoothctl pairable on >/dev/null 2>&1 || true
    timeout 2 bluetoothctl agent on >/dev/null 2>&1 || true
    timeout 3 bluetoothctl show 2>/dev/null | sed -n '1,6p' || true
    echo
    echo "Scanning ${SCAN_SECS}s… keep headset in pairing mode."
    bt_scan_transport dual "$SCAN_SECS"
    bt_set_scan_filter auto
    print_scan_hits
    echo
    print_headsets
    print_link_state
    ;;
  fix-audio|fix_audio)
    need_bt
    echo "Preparing sound for Bluetooth headsets…"
    export DEBIAN_FRONTEND=noninteractive
    # Ubuntu ships PipeWire. Do NOT install pulseaudio — it conflicts and removes pipewire-audio.
    apt-get install -y -qq bluez libspa-0.2-bluetooth pipewire pipewire-pulse pipewire-audio wireplumber >/tmp/noema-bt-apt.log 2>&1 || {
      echo "WARN: apt install had issues (see /tmp/noema-bt-apt.log)"
    }
    if ! dpkg -l libspa-0.2-bluetooth 2>/dev/null | grep -q '^ii'; then
      echo "ERROR: libspa-0.2-bluetooth is not installed"
      exit 1
    fi
    # Remove classic pulseaudio if it sneaks back — it fights PipeWire on Ubuntu
    if dpkg -l pulseaudio 2>/dev/null | grep -q '^ii'; then
      apt-get remove -y -qq pulseaudio pulseaudio-module-bluetooth >/dev/null 2>&1 || true
      apt-get install -y -qq pipewire-audio pipewire-pulse wireplumber >/dev/null 2>&1 || true
    fi
    # Drop experimental CVSD drop-ins that broke duplex for some buds
    rm -f /etc/wireplumber/wireplumber.conf.d/51-noema-hfp-cvsd.conf 2>/dev/null || true
    rm -f /root/.config/wireplumber/wireplumber.conf.d/51-noema-hfp-cvsd.conf 2>/dev/null || true
    rm -f /etc/wireplumber/bluetooth.lua.d/51-noema-hfp-cvsd.lua 2>/dev/null || true
    rm -f /root/.config/wireplumber/bluetooth.lua.d/51-noema-hfp-cvsd.lua 2>/dev/null || true
    start_pipewire_session || true
    systemctl restart bluetooth || true
    sleep 2
    ensure_bt_audio || true
    echo
    if pactl info >/dev/null 2>&1; then
      pactl set-sink-mute @DEFAULT_SINK@ 0 >/dev/null 2>&1 || true
      echo "Sound server: $(pactl info 2>/dev/null | awk -F': ' '/Server Name/{print $2}')"
      echo "OK: sound ready for headset connect."
      exit 0
    fi
    echo "ERROR: sound server still not running"
    exit 1
    ;;
  pair)
    need_bt
    [ -n "$mac" ] || { echo "Need MAC, e.g. $0 pair AA:BB:CC:DD:EE:FF"; exit 1; }
    mac="$(echo "$mac" | tr 'a-f' 'A-F' | tr -d ' ')"
    echo "Pairing $mac …"
    timeout 2 bluetoothctl power on >/dev/null 2>&1 || true
    timeout 2 bluetoothctl pairable on >/dev/null 2>&1 || true
    timeout 2 bluetoothctl agent on >/dev/null 2>&1 || true
    timeout 2 bluetoothctl default-agent >/dev/null 2>&1 || true
    info_now="$(timeout 3 bluetoothctl info "$mac" 2>/dev/null || true)"
    if echo "$info_now" | grep -qiE 'Paired:\s*yes'; then
      echo "Already paired — connecting…"
      bt_connect_with_profiles "$mac"
      rc=$?
      if [ "$rc" -eq 0 ]; then
        echo
        echo "OK: connected $mac"
        print_link_state
        command -v pactl >/dev/null && { echo; pactl list short sinks 2>/dev/null; pactl list short sources 2>/dev/null; }
        exit 0
      fi
      if [ "$rc" -eq 2 ]; then
        hint_profile_packages
        exit 1
      fi
      echo "Reconnect failed — removing old bond and pairing fresh (keep LED blinking)…"
      bt_forget_device "$mac"
      sleep 1
      # fall through to fresh pair below
    fi
    # Always clear cache/bond before fresh pair (half-entries break handshake)
    if timeout 2 bluetoothctl devices 2>/dev/null | grep -qi "$mac" \
      || timeout 2 bluetoothctl info "$mac" 2>/dev/null | grep -qiE 'Paired:|Trusted:|Device '; then
      echo "Clearing previous bond / cache…"
      bt_forget_device "$mac"
      sleep 1
    fi
    echo "Keep headset LED blinking until paired…"
    echo "Forget this headset on the phone if it is still bonded there."
    ensure_bt_audio || true
    echo "Single-session pair (agent + scan + bond)…"
    pair_out="$(bt_pair_session "$mac" 0 || true)"
    echo "$pair_out"
    # Success if message says so OR BlueZ ended up Paired:yes (UI often misses the string)
    if echo "$pair_out" | grep -qiE 'Pairing successful|AlreadyExists|Failed to pair: org.bluez.Error.AlreadyExists'; then
      :
    elif bt_is_paired "$mac"; then
      echo "Bond present after session — continuing."
    else
      # Pairing-mode buds often accept connect which creates the bond
      echo "Pair handshake weak — trying connect-to-bond…"
      conn_try="$(timeout 25 bluetoothctl connect "$mac" 2>&1 || true)"
      echo "$conn_try"
      if bt_is_paired "$mac" || echo "$conn_try" | grep -qi 'Connection successful'; then
        :
      else
        if echo "$pair_out$conn_try" | grep -qi 'not available'; then
          echo "Pair failed: device vanished — keep LED blinking and try again."
        else
          echo "Pair failed. Forget on phone, open case, LED blinking, then Find → Connect again."
        fi
        timeout 2 bluetoothctl scan off >/dev/null 2>&1 || true
        exit 1
      fi
    fi
    timeout 5 bluetoothctl trust "$mac" || true
    timeout 2 bluetoothctl scan off >/dev/null 2>&1 || true
    if bt_is_connected "$mac"; then
      bt_prefer_talk_profile "$mac" || true
      echo
      echo "OK: paired and connected $mac"
      print_link_state
      if command -v pactl >/dev/null; then
        echo
        pactl list short sinks 2>/dev/null || true
        pactl list short sources 2>/dev/null || true
      fi
      exit 0
    fi
    bt_connect_with_profiles "$mac"
    rc=$?
    if [ "$rc" -eq 0 ]; then
      :
    elif [ "$rc" -eq 2 ]; then
      echo "Paired, but audio profile missing."
      hint_profile_packages
      exit 1
    else
      echo "Paired, but connect failed — open case / pairing mode and tap again."
      exit 1
    fi
    echo
    echo "OK: paired and connected $mac"
    print_link_state
    echo "For talk use HFP/HSP mic profile, not music-only A2DP."
    if command -v pactl >/dev/null; then
      echo
      echo "Sound cards now:"
      pactl list short sinks 2>/dev/null || true
      pactl list short sources 2>/dev/null || true
    fi
    ;;
  connect)
    need_bt
    [ -n "$mac" ] || { echo "Need MAC"; exit 1; }
    mac="$(echo "$mac" | tr 'a-f' 'A-F' | tr -d ' ')"
    timeout 2 bluetoothctl power on >/dev/null 2>&1 || true
    bt_connect_with_profiles "$mac"
    rc=$?
    if [ "$rc" -eq 0 ]; then
      echo "Connected: $mac"
    elif [ "$rc" -eq 2 ]; then
      hint_profile_packages
      exit 1
    else
      echo "Connect failed — open case / pairing mode and try again."
      exit 1
    fi
    ;;
  disconnect)
    need_bt
    [ -n "$mac" ] || { echo "Need MAC"; exit 1; }
    mac="$(echo "$mac" | tr 'a-f' 'A-F' | tr -d ' ')"
    timeout 10 bluetoothctl disconnect "$mac" || true
    echo "Disconnected: $mac"
    ;;
  unpair|forget)
    need_bt
    [ -n "$mac" ] || { echo "Need MAC, e.g. $0 unpair AA:BB:CC:DD:EE:FF"; exit 1; }
    mac="$(echo "$mac" | tr 'a-f' 'A-F' | tr -d ' ')"
    echo "Removing pairing $mac …"
    bt_forget_device "$mac"
    if timeout 3 bluetoothctl devices Paired 2>/dev/null | grep -qi "$mac"; then
      echo "Remove failed — device still paired"
      exit 1
    fi
    echo "OK: unpaired $mac"
    print_link_state
    ;;
  status)
    need_bt
    echo "=== Adapter ==="
    timeout 5 bluetoothctl show 2>/dev/null | sed -n '1,12p' || true
    echo
    print_headsets
    print_link_state
    echo
    if command -v pactl >/dev/null; then
      echo "=== Sound inputs (mic) ==="
      pactl list short sources 2>/dev/null || true
      echo "=== Sound outputs ==="
      pactl list short sinks 2>/dev/null || true
      echo "=== Server ==="
      pactl info 2>/dev/null | grep -iE 'Server Name|Server Version' || true
    fi
    ;;
  *)
    echo "Usage: $0 {scan|pair|connect|disconnect|unpair|status|fix-audio} [MAC]"
    exit 1
    ;;
esac
