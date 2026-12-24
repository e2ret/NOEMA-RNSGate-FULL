## 1.2.6

### Changed
- **Modular frontend (`dashboard/css/`, `dashboard/js/`).** Extracted inline CSS and JS from `dashboard/index.html` into `css/base.css`, `css/theme-hud.css`, and 7 JS modules (`boot.js`, `wardrive-beacons.js`, `app.js`, `charts.js`, `terminal.js`, `netmap.js`, `tools.js`).
- **Services tiles & Network summary (`dashboard/`).** Replaced the home services list with 1-column service tiles featuring right-edge green/red LED status strips, inline EN/RU short descriptions, and restart buttons; moved clickable copy-on-click gateway addresses below the Architecture diagram; added a 2×2 **Network summary** (`Nodes`, `LoRa peers`, `Interfaces`, `lxmd queue`) card; and compacted the `RNode` header bar into a single row.
- **Modern Web UI (`dashboard/js/app.js`, `dashboard/css/base.css`).** Replaced `.innerHTML = ""` and DOM-clearing `while` loops with `replaceChildren()`, migrated array copy-and-sort / copy-and-reverse-find patterns to ES2023 `.toSorted()`, `.toReversed()`, and `.findLast()`, and switched dartboard node grouping to `Object.groupBy()`.
- **Readability & custom tooltips (`dashboard/`).** Raised `--mu` (`#7eb3cf`) and `--slate` (`#6f9db8`) contrast, bumped small captions/hints (`9–11px` → `11–12px`), and replaced native browser `title` tooltips on service tiles and addresses with a dark `.noema-tip` tooltip.
- **NomadNet `menu.mu` auto-sync (`dashboard/app.py`).** Saving `menu.mu` via **Nomadnet → Pages** now automatically updates the navigation bar across all static `.mu` pages (`index.mu`, `meteo.mu`, `links.mu`, etc.) while Python `.mu` scripts load `menu.mu` dynamically.

### Fixed
- **Sidebar vertical jump (`dashboard/index.html`).** Placed the `#diag-btn` indicator inline to the right of `.sb-meta` inside a fixed-height row so toggling interface warnings no longer shifts the sidebar menu.
- **IME-safe Enter submit (`dashboard/index.html`).** Added `e.isComposing || e.keyCode === 229` guard on `Enter` in the Wardrive saved beacon inline rename input so IME composition is not submitted prematurely.
- **rBrowser stale cached link auto-recovery (`rBrowser/rbrowser/web_browser.py`).** Evicts dead/timed-out cached links from `nomadnet_cached_links`, tears them down, and automatically retries once with a fresh `NomadNetBrowser` link so `nomadnet` restarts no longer require manually restarting `rbrowser`.
- **NomadNet / RNS client lifecycle (`install.sh`, `systemd/*.service`).** Added `PartOf=dashboard.service` to all RNS shared-instance client units (`nomadnet`, `rbrowser`, `noema_lxmf_bridge`, `wardrive_bot`, `wardrive_map`, `noema-voice`, `lxmd`, `noema-radio`) so restarting `dashboard` cleanly restarts clients instead of leaving `nomadnet` with an orphaned `LocalInterface` socket, and lowered `nomadnet` default `announce_interval` from `360` to `15` minutes.
- **Micron Page Composer blank-line preservation (`dashboard/js/app.js`).** Skipped emitting empty `<div><br></div>` lines for standalone alignment/formatting directive lines (such as `` `c ``, `` `l ``, `` `r ``, `` `a ``) in `_mcParseMicronToHtml()`, preventing extra blank lines from accumulating on each open-and-save round-trip.
- **Dashboard CPU / syscall optimization (`dashboard/app.py`).** Replaced 20 sequential `systemctl is-active`/`is-enabled` subprocesses per `/api/services` poll with a single batched `systemctl show` call (2s TTL cache, invalidated on service actions), and switched `/api/system` to read `/proc/meminfo`, `/proc/uptime`, `/sys/class/thermal`, `os.statvfs`, and cached RNS/Python versions directly without spawning 6 subprocesses (including `python3 -c 'import RNS'`) on every poll.
- **`lxmd` messagestore stats caching & parallel addresses (`dashboard/app.py`, `dashboard/js/app.js`).** Cached `_lxmd_stats()` in memory with a non-blocking 60s background refresh (avoiding 280k+ `stat()` syscalls per `/api/addresses` or `/api/lxmf/stats` poll), parallelized `loadAddressesPanel()` fetches, and synced `#polling-mode` custom dropdown label when opening the System tab.
- **`lxmd` default limits (`config/lxmd.conf`, `scripts/post-update.sh`).** Lowered default `message_storage_limit` (`500` → `10` MB), `max_peers` (`5` → `1`), and `autopeer_maxdepth` (`2` → `1`) to prevent 300k-message propagation queue bloat and 100% CPU spikes on SBC gateways.
- **`rBrowser` shared-instance startup guard (`rBrowser/rbrowser/web_browser.py`, `scripts/post-update.sh`).** Made `rBrowser` wait for `http://127.0.0.1:8081/api/version` before calling `RNS.Reticulum()` when NOEMA `dashboard` is present and refuse to run as a rogue standalone RNS instance (`is_connected_to_shared_instance == False`), and ensured legacy `rbrowser.service` units get `ExecStartPre` wait + `PartOf=dashboard.service` during `post-update.sh`.
- **Gateway Health Check & automatic diag alerts (`dashboard/app.py`, `dashboard/index.html`, `dashboard/js/app.js`).** Added a **Health Check** button (`health_check`) in System → Quick Commands (checking services, top CPU, rogue `rBrowser` TCP sockets, `PartOf=dashboard.service`, `lxmd` queue count, and disk/load) plus automatic `#diag-btn` sidebar alerts for RNS ownership conflicts, sustained CPU ≥90%, and `lxmd` queue bloat (>20k msgs).
- **Topbar status & alert ticker (`dashboard/index.html`, `dashboard/css/base.css`, `dashboard/js/app.js`).** Added a GPU-composited scrolling ticker in `.pagebar` visible across all tabs showing live telemetry when healthy and amber/red diagnostic alerts when issues are detected (pauses on hover, hidden on mobile).
- **LXMF Bridge blacklist (`lxmf-tools/noema_lxmf_bridge.py`, `dashboard/`).** Added a **Blocked LXMF addresses** blacklist to **Bridge Access Control** (`/api/access/settings`, `[access] blacklist` in `/etc/noema/bridge.cfg`), matching Chat Access Control so specific 32-hex LXMF senders are dropped even when whitelist mode is off.

## 1.2.5

### Added
- **Echo / Signal bot (`/ping`, `/signal`).** Added an **Echo /ping** toggle (`~/dashboard/chat_echo.json`, `/api/chat/echo`) in NOEMA Chat that automatically replies to `/ping` or `/signal` with `PONG · Via: <iface> · Hops: <n> · RSSI: <dBm> · SNR: <dB>` (omitting RSSI/SNR for non-LoRa links) for LoRa and mesh field testing.
- **Built-in Micron Page Composer v1.0.** Replaced the external link on Nomadnet → Pages with an offline visual WYSIWYG editor (`#mc-modal`) supporting headings, styled text (`B`/`I`/`U`/text color/background fill/alignment), lists, links, dividers, reverse `.mu` parsing, and live compilation into `.mu`.
- **LXMF Group Hub mode in Common Room.** Added `hub_enabled` mode (`chat_room.json`, `_room_hub_handle()`) with parallel per-member delivery, a quick `⚙` Room Settings modal directly in Chat, and a separate **Room messages** (`notify_room`) Telegram notification toggle.

### Changed
- **LXMF Bridge welcome hint.** `noema_lxmf_bridge.py` now includes the gateway's `NOEMA Chat` address (and `/join` group chat hint) in its first-message welcome reply without affecting MQTT/Home Assistant or `/ask`.
- **Chat message timestamps.** Chat message bubbles now display both date and time (`toLocaleString`) instead of time only.
- **Custom NOEMA dropdowns.** Replaced all native OS `<select>` menus across `dashboard/index.html` (RNS Interfaces add/edit/discovered, BLE pairing, SDR, System, NomadNet) and `wardrive/map/map_server.py` (country/region/city filters) with custom dark NOEMA-styled dropdowns.

### Fixed
- **New chat senders visibility.** `/api/chat/contacts` now auto-syncs unknown senders from `chat_history.json` immediately so incoming messages from new peers appear in Chat without restarting `dashboard`.
- **Nomadnet page save.** Removed the unnecessary `systemctl restart nomadnet` on `POST /api/nomadnet/pages/<name>` so editing `.mu` pages no longer drops active links or triggers `Path not found`.
- **Full-backup & restore.** Added NOEMA Voice (`~/dashboard/noema-voice-state`), NOEMA Radio (`~/dashboard/noema-radio`), Common Room (`chat_room.json`, `chat_room_history.json`), and Echo `/ping` (`chat_echo.json`) to `/api/backup/download` and `/api/backup/restore`.
- **Nomadnet pages + `lxmd` conflict guard.** `_disable_nomadnet_propagation()` now sets `disable_propagation = yes` (and keeps `enable_node = yes`) in `~/.nomadnetwork/config` so NomadNet page hosting (`/page/index.mu`) stays active alongside dedicated `lxmd`.

## 1.2.4

### Added
- **Dedicated `lxmd` Propagation Node.** Added `lxmd` as an optional systemd service (`systemd/lxmd.service`) and default config (`config/lxmd.conf` → `~/.lxmd/config`), stopped and disabled by default.
- **Dashboard integration.** Added `lxmd` to Services, Logs, Configs (`~/.lxmd/config`), Backup/Restore (`~/.lxmd/config` and `~/.lxmd/identity`), Home Addresses (`lxmd_propagation` + queue/peer stats from `~/.lxmd/storage/lxmf`), **System architecture — live** diagram, **Announce** (`/api/announce`), and a one-click **Own lxmd** button in Chat Settings → LXMF Propagation Node.
- **Conflict guard.** Starting `lxmd` from the dashboard automatically sets `enable_node = no` in `~/.nomadnetwork/config` (and restarts `nomadnet` if active) so the gateway does not run two competing propagation nodes.
- **NOEMA Beacon 0.1.7 (`noema-beacon/noema-beacon.apk`).** Added 3-tab bottom bar (**Эфир** / **Карта** / **Настройки**), interactive OSM + offline-grid map with sent track and received LoRa `wardrive.beacon` markers, `bondedDevices` support in RNode scan, Classic Bluetooth SPP (`ClassicSpp`) + 20-byte BLE chunking, `flowControl = false`, RNS 1.6.2 14-byte destination stamp (`18`-byte `ext_payload`), 3 send modes (**Smart** / **Timer** / **Distance**), configurable max GPS accuracy (`300 m` default, `0` = unlimited), TX pulse animation, and an in-app collapsible debug log.
- **Wardrive saved beacons.** Added saved beacon chips below the Wardrive map toolbar (`localStorage`) with one-click switching, inline custom naming (`✎`), and removal (`×`).
- **Nodes search & `Beacon` type.** Added a clear (`×`) button inside the Nodes search box and `Beacon` classification (`wardrive.beacon`) in `_NodeAnnounceHandler`.

### Changed
- **Air table (`Via` & columns).** Shortened `Local shared instance` to `Local`, switched the Air table to `table-layout: fixed` with ellipsis on `Address` and `Via` so all 7 columns fit without horizontal scrolling or empty mid-table gaps.
- **Wardrive map bars & mobile list.** Styled `RSSI`, `SNR`, `Q` bars and source pills in the NOEMA gateway palette, expanded the mobile bottom-sheet beacon list (`66–68vh`) with a compact date filter bar, and added **Heat / Hex / Zone** coverage mode toggle with zoom-adaptive heatmap radius.
- **Configs → RNS Interfaces.** Moved `enable_transport`, **Profiles**, and **Discovered** into compact header buttons/drawers, added category filter tabs (`All` / `Local` / `Radio` / `Network` / `Active`) + quick search (`×`), and made interface group headers collapsible.
- **GitHub update indicator.** Hid the `Git could not reach GitHub` notice when offline; the update badge now appears only when an update is available (or if `git` is missing).

### Fixed
- **Wardrive map (`map_server.py`).** Escaped `\\/` in the inline `darkosm` JS regexes to eliminate Python `SyntaxWarning: invalid escape sequence`.
- **Git update check (`safe.directory`).** Passed `-c safe.directory=<install_dir>` to `git` in `/api/git_status` and **Update NOEMA** (plus registered system `safe.directory` in `post-update.sh`) so `dubious ownership` no longer hides the update button when `dashboard` runs as `root`.
- **Noema RNS Phone update.** `scripts/post-update.sh` now re-applies `/root/noema-phone/patch-dashboard.py` when present (phone-only) so in-app **Update NOEMA** keeps Alpine compatibility.
- **Native Alpine / phone support (`dashboard/app.py`).** Added built-in fallback when `systemctl` is absent (`_HAS_SYSTEMCTL`, single `ps` probe for `/api/services`, socket-based IP lookup instead of `hostname -I`, and native start/stop/restart for services including `lxmd`), speeding up the phone UI and removing `/bin/sh: systemctl: not found` errors.
- **Input validation & `shell=False` (`dashboard/app.py`).** Validated `addr` (32-hex) in `/api/rnprobe`, `port` (`/dev/...`) in `/api/ble/pair`, script filenames and 5-field cron schedules in `/api/scripts/<name>`, and replaced `shell=True` calls with argument lists.

## 1.2.3

### Added
- **Noema RNS Phone.** Android 8 and newer, arm64, no root. The app unpacks Alpine, installs this gateway, and opens the dashboard full screen inside the app. Start and stop are on the phone. A new chat message beeps from the phone speaker. The gateway does not start on boot: after a reboot, open the app and press Start. A USB RNode does not show up in this build. The APK is in `noema-phone/`.

### Fixed
- **Air log.** TCP traffic was filling the one 400-slot list in a few seconds and pushing radio rows out. RNode, TCP, I2P, Auto and other now each keep their own tail: 400, 200, 100, 100 and 100. The list is written to `~/dashboard/air_log.json` and loaded again after a dashboard restart. An empty buffer no longer swallows every packet.
- **Chat history.** A reply no longer blanks the open thread. History is written through a temporary file, so a refresh in the middle of a save cannot read a half-written file and paint an empty chat. If the file cannot be read, the request fails and the messages already on screen stay.

### Changed
- **Nodes page.** The Air log sits in the right column. The Air menu item is gone. Region and TCP columns are gone, and so is the network map. Node count, refresh and clear stay with the node table. LoRa rows are sorted by hop count, fewer hops first, then by the newest announce that arrived on an RNode.
- **Air log.** Opens on All, so a refresh shows every packet. Hop buttons filter the list and leave the time order alone. A row takes its color from the packet type. Headers stay put while the table scrolls. Type and address columns are wider.

## 1.2.2

### Added
- **Air tab.** A log of packets the Reticulum stack already unpacked: data, link, proof, announce. Nodes still keeps announces only. Filter is RNode, TCP, or all. The radio stays in the network; frames the radio dropped are not in this log.
- **Sidebar sections.** Section labels are uppercase, color `#c4b8a0`, with a trailing rule, so they do not blend into the menu items.

## 1.2.1

### Added
- **NOEMA Radio (radio-lxst).** Stream a URL as an LXST “call” station. Voice panel → Radio: name, stream URL, slots, Start/Stop, Call ID for Sideband / rnphone / radio-lxst player.
- Vendored `radio-lxst/` + `noema-radio.service`. Station stays off until you start it (needs `ffmpeg`).
- **Architecture diagram.** Radio node on the home hub (live on air / idle).

### Fixed (upgrade path)
- **Update NOEMA** installs Radio deps (`lxst`, `ffmpeg`), writes `noema-radio.service`, seeds settings — same as Voice/wardrive via `post-update.sh`.
- Boot heal runs `post-update.sh` if `radio-lxst` is present but the unit is missing.
- **Voice on phone.** Room rows no longer squeeze the join hash into one character per line; buttons stack under the room on narrow screens.

### Notes
- First ON AIR can take several minutes (RNS stamps, CPU high once); later starts are fast.
- Dial with the Call ID (Sideband: SHQ / half duplex).

## 1.2.0

### Added
- **Voice on the gateway.** Two-column Voice UI: host rooms, join remote hash, Bluetooth headset card, Talk Here / Hang up.
- **Talk Here.** Local `noema-voice-client` on the gateway with BT headset (HFP); Pulse defaults forced to bluez when buds are up.
- **Join another gateway.** Paste their 32-hex room-server hash → Connect.
- **Phone dial-in.** rnphone / Sideband number lands in Talk; Answer / Reject from the dashboard (+ Telegram / speaker ring).
- **NOEMA Voice package** in-tree (`noema-voice` service, config, BT helper scripts).

### Fixed (upgrade path — one Update, no hand commands)
- **`scripts/post-update.sh`.** After `git reset`, installs Python deps (`maxminddb` included), installs/enables `noema-voice.service`, **creates and starts** `wardrive_bot` / `wardrive_map` (not just enable on missing units).
- **Update timeout.** `noema_update` waits up to 15 minutes so pip is not killed at 60s.
- **Boot heal.** If Voice unit or `maxminddb` is missing after a partial upgrade, dashboard runs `post-update.sh` once and restarts.
- **Start Voice on bare upgrades.** **ЗАПУСК** creates the systemd unit + venv package if git Update landed code without `install.sh`.
- **Globe / map.** Self-installs `maxminddb` when the Globe panel loads; no manual `pip`.

### Notes
- From 1.1.x: **Система → Обновить NOEMA** once, wait until it finishes, hard-refresh. Do not re-run full `install.sh` unless the tree was never a git clone.
- Gateway → phone outbound dial is not supported.
- Sideband remains a phone client; gateway ↔ gateway uses room-server hashes.


## 1.1.30

### Added
- **Common room.** A shared room on the gateway for several peer gateways. Post once; the gateway fans the text out over LXMF to every member address. Peers store it in the same room and do not rebroadcast. Sideband and Crosstalk are not in this room.

### Changed
- **Chat & Access layout.** Chat Settings are two columns on desktop (Private chat | Common room), one column on phone. EN/RU labels for both sides.
- **Common room message controls.** Outgoing room messages show delivery status. Tap a bubble for reply / retry / delete (and block on incoming), same as private chat.
- **Private chat path wait.** Outgoing DMs no longer die after a short path lookup. The bubble appears as sending while Reticulum searches for a route (up to ~45s); hops line shows “Looking for path…”.
- **Send when identity is known.** Do not require `has_path` before LXMF outbound — if the peer identity is already recalled, send and let Reticulum resolve the route during delivery.
- **Orphaned sending after restart.** Outbound bubbles left as `sending` when the dashboard restarts are marked failed so Retry works.
- **Send watchdog.** If path/stamp/outbound stalls longer than ~75s, the bubble becomes failed instead of spinning forever; stages are logged as `[CHAT]`.
- **Chat emoji picker.** A compact emoji button next to the compose field inserts smileys into private and room messages.
- **Common room files.** Attach and receive files/images in the common room the same way as in private chat (LXMF attachment field, local preview).
- **Update confirm modal.** “Update NOEMA” uses the same styled dialog as Download backup instead of the browser confirm().
- **Access controls layout.** Bridge Access and Chat Access sit in two equal-height columns on desktop (stacked on phone), matching Chat Settings.
- **Styled confirms everywhere.** Destructive and apply actions use the dashboard confirm dialog instead of the browser `confirm()` (chat, nodes, SDR, Nomadnet, RNS interfaces, profiles, discovery, wardrive).
- **Unified modal style.** Backup, update, restore, reset, reboot, confirms, path and metric popups share the same rounded 16px card look.
- **Contact row actions.** Favorite, rename and delete sit on each contact in the chat list (favorites sort to the top); header Remove/Rename buttons removed.
- **Contact avatars & activity.** Chat list shows a generated icon from the LXMF address, online dot from recent announces, and relative last-message / last-seen time.
- **Profile chip language.** Built-in Home / Hike profiles follow the UI language (legacy Дом / Поход keys are renamed once).
- **Chat image send.** Large screenshots no longer fail silently: images are compressed in the browser before upload, sent as LXMF `FIELD_IMAGE` (0x06), and oversized attachments are rejected with a clear toast.
- **Image quality picker.** Chat “Add image” offers Low / Medium / High / Original (320–1280), like other LXMF clients. Retry recompresses an oversized photo instead of failing again.


## 1.1.28

### Added
- **Phone speaker for chat.** An incoming chat message plays on the phone speaker even when the panel is closed.
- **System sound choice.** Notification sound and volume live under System (default, double, high, low, bell, off). Test plays the speaker immediately. The old chat-settings control is gone.
- **Chat RSSI/SNR.** Incoming chat bubbles show LoRa RSSI (dBm), SNR (dB) and hops when the message was heard on an RNode.
- **Chat reply quote.** Reply on a bubble sends LXMF fields 0x30/0x31 (hash + quoted text). The quote shows above the new text in NOEMA and in clients that read those fields (Sideband).
- **Rounded chat bubbles.** Incoming and outgoing messages use 18px corners, with the quote in its own rounded strip.
- **Delete a message.** Tap a bubble, then Delete. The message is removed from this gateway's history only. The other side keeps its copy.
- **Retry send.** Tap an outgoing bubble that is not delivered, then Retry. The same text, quote and file are sent again. The old bubble is removed.

### Fixed
- **Missing update button.** The panel only showed “update available” after `git fetch`. The phone has no git, the check returned “up to date”, and the button stayed hidden. It now says git is missing instead of pretending there is nothing to install.
- **Update after a rewritten main.** The update button used `git pull`, which stops when local history and GitHub have diverged. It now runs `git fetch` and `git reset --hard origin/main`, then restarts services.

## 1.1.27

### Fixed
- **Dashboard CPU stampede.** Concurrent `/api/rnstatus` + collector used to spawn many `rnstatus` processes at once (UI 500 / high CPU). Shared 8s cache + lock — one run at a time.

## 1.1.26

### Fixed
- **SDR frequency inputs.** Packet-mode MHz fields widened so values like `868.825` are not clipped.
- **SDR receiver badge.** Shows whether an RTL-SDR USB dongle is plugged in (connected / in use / missing), separate from “tools installed”.
- **SDR receiver badge false “not connected”.** If waterfall/packet is already running (or USB shows Realtek 0bda via sysfs), badge shows connected/in use — no longer depends only on flaky `lsusb` string match.
- **SDR waterfall look.** Colormap and spectrum line use Noema cyan (navy → ice) instead of green/amber heat.
- **SDR world region presets.** Waterfall + Packet Detect catalogs cover RU cities and world regions (EU/UK, US/CA, AU/NZ, UA, KZ, JP/KR/TW/SG, IN, CN, BR, 433) for Meshtastic, MeshCore and Reticulum/RNode — with reference markers on the plot.

## 1.1.25

### Fixed
- **OSM info “hole”.** Collapsed attribution is a proper 32×32 “i” button (no empty dark pill, readable icon on light maps).

## 1.1.24

### Fixed
- **Discovery tab.** Icon-only control (no vertical “Discovery” label); status dots kept.

## 1.1.23

### Fixed
- **Wardrive map bottom controls.** Theme / size / tileset sit in a clear bar and no longer merge with OSM credit.
- **OSM attribution.** Shows as an info icon only; full OpenStreetMap text opens on tap.

## 1.1.22

### Fixed
- **English UI still showed Russian.** Sidebar clock and chat timestamps followed a hardcoded `ru` locale; wardrive map tileset names (Dark / Light / OSM) could stay Russian after switching the dashboard to EN because English label defaults were poisoned.

## 1.1.21

### Added
- **Home panel toggles on the Services page.** Buttons at the top show/hide Globe, Services, Architecture; remaining columns stretch. Kept in the browser.
- **Globe animation pause.** Play/pause on the globe stops auto-rotate and pulses; drag still works.

### Fixed
- **Mobile Wardrive map.** Beacon toolbar no longer overlaps; map is full-width; beacons are a collapsible bottom bar (tap header to expand); Signal Overlay top-right.
- **Mobile Chat.** Full-height layout so contacts / messages / compose stay usable.
- **Mobile Nomadnet editor.** The page/script textarea stretches to fill the remaining screen height instead of staying a short strip.
- **Mobile Configs tabs.** LXMF / Nomadnet / Reticulum tabs wrap like System (no horizontal clip).
- **Main menu height.** Sidebar nav items match System control height (32px), not the shorter compact padding.
- **Home panel toggles.** On phone, Globe / Services / Architecture always stack (no cramped 2-column); without Globe the side panel fills the row; toggle buttons match control height.

## 1.1.20

> [!CAUTION]
> **Reticulum 1.6.x stamps** — see `README.md` in this pack. After `pip install -U rns` to **1.6.1**, the first gateway start may peg CPU for several minutes (one-time stamp generation). **1.6.2** will enforce stamps and drop unstamped traffic.

### Added
- **“What’s in this update?”** next to the NOEMA update badge / Update button — opens the GitHub compare (or releases) for the pending commits.

### Fixed
- **Chat compose bar stays visible with many contacts.** A long contact list no longer stretches the chat grid and clips the message input. Contacts scroll inside their column; the compose bar stays pinned at the bottom.

### Changed
- **Wardrive bot is beacon-only (0.2.0).** Listens for `wardrive.beacon` from NOEMA Beacon and writes the map DB. Removed LXMF chat, collector, probe, ping, and aggregator destinations (no more multi-destination announce spam). Config is just `display_name` + `db_path`.
- **Wardrive collector branding.** Display name no longer mentions Sideband. Existing installs that still have “Sideband” in `/etc/reticulum/wardrive_bot.json` are refreshed on reinstall.
- **Dashboard copy** no longer names third-party LXMF apps in chat/bridge address hints (generic “LXMF client” wording).
- **Wardrive map layer picker (OSM provider).** With `basemap_provider: "osm"`, the map shows a tileset dropdown: **Dark** / **Liberty** / **Light** via [OpenFreeMap](https://openfreemap.org/) (no API key), plus **OSM** raster with building footprints. Choice is kept in the browser. Changing the layer only swaps the map tiles — page chrome (panels, stream) stays on its own theme.
- **Signal Overlay** is a simple on/off for gateway-heard beacon heat. Uplink / Downlink / Both cycling removed (probe-mode leftover).
