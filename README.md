# NOEMA RNSGate FULL

<img width="200" alt="NOEMA RNSGate FULL" src="https://github.com/user-attachments/assets/624b33aa-1919-4163-b62d-09b35190ad65" />

**Full-featured Reticulum/LXMF gateway with Radio Observatory dashboard**
**Reticulum / LXMF / RNode LoRa gateway with web dashboard**

<img width="800" alt="NOEMA RNSGate FULL" src="https://github.com/user-attachments/assets/0e1a1ee3-6a08-4b54-9403-e0680cf26596" />

> [!IMPORTANT]
> **Android.** Noema RNS Phone runs this gateway on a phone. Android 8 or newer, arm64, no root. The app unpacks Alpine, installs the gateway, and opens the dashboard full screen. [Download the APK](https://github.com/e2ret/NOEMA-RNSGate-FULL/releases/download/v1.2.3/Noema.RNS.Phone.apk). The same file sits in [`noema-phone/`](noema-phone/). After a reboot, open the app and press Start. A USB RNode does not show up in this build.

[![Translate](https://img.shields.io/badge/Translate-To_Your_Language-red)](https://translate.google.com/translate?sl=auto&u=https://github.com/e2ret/NOEMA-RNSGate-FULL)

FULL is a sibling to [NOEMA RNSGate Lite](https://github.com/e2ret/NOEMA-RNSGate-Lite) — the key architectural difference is that the dashboard itself owns the Reticulum instance directly, giving it real access to RF telemetry from RNode interfaces.

> [!CAUTION]
> **Reticulum 1.6.x — network stamps (transition in 3 stages)**
>
> RNS is rolling out cryptographic **stamps** against spam. This affects every gateway.
>
> | Stage | Version | What happens |
> |-------|---------|--------------|
> | 1 | **1.6.0** | Stamps mostly off by default; checked but **not enforced** |
> | 2 | **1.6.1** *(current)* | Stamp **generation/emission ON** by default; enforcement still off |
> | 3 | **1.6.2** | **Enforcement ON** — announces / path / link requests without a valid stamp are **dropped** |
>
> **After upgrading the gateway venv to 1.6.1**, the first start can load the CPU hard for several minutes (one-time stamp generation for chat, bridge, wardrive, nomadnet destinations). That is expected; stamps are then saved and later restarts are quieter.
>
> **Before 1.6.2:** update the gateway to RNS **≥ 1.6.1**, keep phones/Beacon/friends on compatible clients, or older nodes may stop talking to stamp-enforcing peers. Old transport nodes can still *carry* stamped traffic, but cannot fully *talk* as peers once enforcement is on.
>
> Check the version used by NOEMA (not system Python):
> ```bash
> /root/NOEMA-RNSGate-FULL/.venv/bin/python3 -c "import RNS; print(RNS.__version__)"
> /root/NOEMA-RNSGate-FULL/.venv/bin/pip install -U rns
> sudo systemctl restart dashboard wardrive_bot noema_lxmf_bridge nomadnet
> ```
>
> Details: [RNS Changelog](https://github.com/markqvist/Reticulum/blob/master/Changelog.md) · [Protecting Open Networks](https://reticulum.network/manual/protecting.html)

### Key difference from Lite

| | Lite | FULL |
|---|---|---|
| Reticulum owner | `rnsd` (separate process) | `dashboard` (Flask app) |
| RSSI/SNR access | ❌ always null | ✅ real values |
| RF telemetry history | ❌ | ✅ |
| Node Tracker | ❌ | ✅ |
| RF Activity Log | ❌ | ✅ |
| Interference Detection | ❌ | ✅ |
| Network Map (dartboard) | ❌ | ✅ |
| PTY Terminal | ❌ | ✅ |
| SDR Spectrum & LoRa Packet Detection | ❌ | ✅ |

### Features

- **Radio Observatory** — real-time RSSI/SNR/Noise/Airtime graphs from RNodeInterface
- **RF Activity Log** — every received LoRa packet with signal bar, RSSI, SNR; Noise floor changes
- **Interference Events** — automatic detection of noise floor spikes (>3 dBm above baseline)
- **Node Tracker** — all Reticulum nodes heard via announce, dartboard network map with hop rings
- **PTY Terminal** — full bash terminal in the browser (Logs panel)
- **SDR Spectrum** — RTL-SDR power-sweep waterfall, plus real LoRa PHY packet detection (Meshtastic/MeshCore, SF/BW/CR/level/SNR/CRC per packet, metadata only) via an optional RTL-SDR dongle
- **LXMF Chat** — send/receive messages via MQTT bridge
- **Nomadnet** — page browser and node hosting
- **I2P integration** — anonymous incoming tunnel via i2pd
- **System panel** — services control, Reticulum config editor, backup/restore

[NOEMA RNSGate Full — Documentation](https://github.com/e2ret/NOEMA-RNSGate-FULL/wiki)

### Requirements

| Component | Minimum | Recommended |
|---|---|---|
| RAM | 2 GB | 4 GB+ |
| Storage | 8 GB | 16 GB+ |
| OS | Ubuntu 22.04+ / Debian 12+ (x86_64 or ARM64) | Ubuntu 24.04 LTS |
| Android | Noema RNS Phone, Android 8+, arm64, no root | the same phone |
| Python | 3.10+ | 3.11+ |
| RNode (optional) | any supported RNode device | Heltec LoRa32 v4 |
| RTL-SDR (optional) | RTL-SDR Blog V4 | RTL-SDR Blog V4 |

**Tested on:** Orange Pi 3 LTS, Orange Pi 5, Raspberry Pi 4, x86_64 mini PCs (Beelink, etc.), Android 10 via Noema RNS Phone

### Quick Install

```bash
git clone https://github.com/e2ret/NOEMA-RNSGate-FULL.git
cd NOEMA-RNSGate-FULL
sudo bash install.sh
```

After installation, open `http://<your-ip>:8081`

### Update (existing gateway)

In the dashboard: **System → Update NOEMA**. Wait until it finishes (can take several minutes — pip + Voice). Then hard-refresh the browser.

That runs `git reset` to `main` and `scripts/post-update.sh` (Python deps including `maxminddb`, `noema-voice.service`, Radio deps, wardrive enable). No hand `pip` / `systemctl` needed.

### Services

| Service | Description |
|---|---|
| `dashboard` | Main Flask app — owns Reticulum instance |
| `noema_lxmf_bridge` | LXMF ↔ MQTT bridge |
| `nomadnet` | Nomadnet node daemon |
| `noema-voice` | Voice room server (1.2.0+) |
| `noema-radio` | LXST radio station / radio-lxst (1.2.1+; start from Voice → Radio) |
| `wardrive_bot` / `wardrive_map` | Coverage map |
| `rbrowser` | rBrowser web UI (port 5000) |
| `i2pd` | I2P daemon |

### Radio Observatory — API endpoints

| Endpoint | Description |
|---|---|
| `GET /api/rnode/history` | RSSI/SNR/Noise/Airtime ring buffer (20 min) |
| `GET /api/rnode/rf_stats` | Current RF metrics |
| `GET /api/rnode/activity` | RF packet + Noise activity log |
| `GET /api/rnode/interference` | Noise spike events |
| `GET /api/nodes` | Node tracker — all heard announces |
| `GET /api/nodes/debug` | Announce handler state |

### Credits / third-party

Authors and projects whose work is bundled, adapted, or clearly relied on in-tree. Their licenses stay with their files — do not strip copyright notices.

#### Network stack & clients (runtime / protocol)

| Project | Author | Links |
|---------|--------|--------|
| **Reticulum**, **LXMF**, **LXST**, **Nomad Network**, **Sideband** | Mark Qvist | [reticulum.network](https://reticulum.network) · [Reticulum](https://github.com/markqvist/Reticulum) · [LXMF](https://github.com/markqvist/LXMF) · [LXST](https://pypi.org/project/lxst/) · [Sideband](https://github.com/markqvist/Sideband) |

#### Bundled applications (in this repo)

| Component | Author / upstream | Links |
|-----------|-------------------|--------|
| **radio-lxst** → NOEMA Radio | **fr33n0w** | [github.com/fr33n0w/radio-lxst](https://github.com/fr33n0w/radio-lxst) · [LICENSE](radio-lxst/LICENSE) (Reticulum License) |
| **rBrowser** | **fr33n0w**, **neoemit** | [github.com/fr33n0w/rBrowser](https://github.com/fr33n0w/rBrowser) · [LICENSE](rBrowser/LICENSE) (MIT) |
| **NOEMA Voice** | adapted for NOEMA from public-domain voice-room software (Unlicense); some modules note **rfnx** | [LICENSE](noema-voice/LICENSE) · [icons LICENSE](noema-voice/noema_voice/icons/LICENSE) |
| **Wardrive** bot / map | **deuxyeux** — [rns-wardrive-tools](https://git.rns.moscow/deuxyeux/rns-wardrive-tools) (permission to ship in FULL; see [UPSTREAM.md](wardrive/UPSTREAM.md)) | [wardrive/](wardrive/) |
| **i2pd** (optional packages) | PurpleI2P | [github.com/PurpleI2P/i2pd](https://github.com/PurpleI2P/i2pd) · debs under `packages/` |

#### Map / geo assets

| Component | Author / upstream | Links |
|-----------|-------------------|--------|
| **MapLibre GL JS** | MapLibre contributors (and included notices) | [maplibre.org](https://maplibre.org) · [LICENSE](wardrive/map/vendor/LICENSE.maplibre-gl.txt) |
| **PMTiles** | Protomaps LLC | [protomaps.com](https://protomaps.com) · [LICENSE](wardrive/map/vendor/LICENSE.pmtiles.txt) |
| **OpenMapTiles** styles (e.g. dark-matter / positron used by the map stack) | OpenMapTiles | [github.com/openmaptiles](https://github.com/openmaptiles) |
| **DB-IP City Lite** (Globe / IP geo) | DB-IP.com | [db-ip.com](https://db-ip.com) — **CC BY 4.0** (credit in the UI) |
| **Natural Earth** (globe base) | Natural Earth | [naturalearthdata.com](https://www.naturalearthdata.com) |

#### UI assets

| Component | Author / upstream | Links |
|-----------|-------------------|--------|
| **Tabler Icons** (NOEMA Voice icons) | Paweł Kuna | [tabler.io/icons](https://tabler.io/icons) · [icons LICENSE](noema-voice/noema_voice/icons/LICENSE) |
| **Inter** / **JetBrains Mono** (dashboard fonts) | rsms / JetBrains | [rsms.me/inter](https://rsms.me/inter/) · [jetbrains.com/mono](https://www.jetbrains.com/lp/mono/) |

Broadcast content on a Radio station is the operator’s responsibility (see radio-lxst LICENSE note).

### License

NOEMA RNSGate FULL (dashboard, install, integration glue): **MIT**.

Bundled trees above keep **their own** licenses. When in doubt, open the linked LICENSE / UPSTREAM file next to that component.

---

## Support the project
If you find this useful, donations are welcome.

![USDT TRC20](https://img.shields.io/badge/USDT_(TRC20)-26A17B?style=flat&logo=tether&logoColor=white) `TD89XXL9ehwhp4WysfqHSBGJjxxdoaVsYD`

![TON](https://img.shields.io/badge/TON-0098EA?style=flat&logo=ton&logoColor=white) `UQCmROnKeaWIt5Uxu3MTebKUjYQHuvVeyOauWdVn6srUWKX8`

[![Boosty](https://img.shields.io/badge/Boosty-E55F2A?style=flat&logo=boosty&logoColor=white)](https://boosty.to/noemarns/donate)

## Contacts

[![Telegram](https://img.shields.io/badge/Telegram-2CA5E0?style=flat&logo=telegram&logoColor=2CA5E0&labelColor=white&label=)](t.me/https://t.me/reticulum_belgorod/70) 

![LXMF](https://img.shields.io/badge/LXMF-222222?style=flat) `3c4d222ee3acca1b386f5c2ad7ff1c6f`

[![GitHub](https://img.shields.io/badge/GitHub-121011?style=flat&logo=github&logoColor=121011&labelColor=white&label=)](https://github.com/e2ret)

