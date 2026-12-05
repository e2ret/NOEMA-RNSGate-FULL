# The station's NomadNet page: made from the station's live state, served as a NomadNet node on the station's
# identity and/or written to a .mu file for another node. A page edited by hand can replace the automatic one.

import json
import os
import re
import threading
import time
import unicodedata

import RNS

import radio_lxst as rl

PAGE_FILE = "page.mu"  # the page edited by hand, in the storage folder
PAGE_PATH = "/page/index.mu"
REQUESTS_PER_MIN = 30  # page requests answered per minute, all askers together
FILE_EVERY = 60  # seconds between rewrites of the page file
VISITS_FILE = "page_visits.json"  # in the storage folder: {"total", "day", "today"}
ANNOUNCE_DEFAULT, ANNOUNCE_MIN = 360, 60  # minutes between node announces; transports drop more than 1 an hour
BANNER_MAX = 64  # columns of a banner line
REPO_URL = "github.com/fr33n0w/radio-lxst"
RB_URL = "github.com/fr33n0w/rBrowser2"

# 3-row letters made of box lines (same style as the Reticulum Italia footer)
FONT = {
    "A": ("┏┓", "┣┫", "┛┗"), "B": ("┳┓", "┣┫", "┻┛"), "C": ("┏┓", "┃ ", "┗┛"), "D": ("┳┓", "┃┃", "┻┛"),
    "E": ("┏┓", "┣ ", "┗┛"), "F": ("┏┓", "┣ ", "┻ "), "G": ("┏┓", "┃┓", "┗┛"), "H": ("┓┏", "┣┫", "┛┗"),
    "I": ("┳", "┃", "┻"), "J": (" ┳", " ┃", "┗┛"), "K": ("┓┏", "┃┫", "┛┗"), "L": ("┓ ", "┃ ", "┗┛"),
    "M": ("┳┳┓", "┃┃┃", "┛ ┗"), "N": ("┳┓", "┃┃", "┛┗"), "O": ("┏┓", "┃┃", "┗┛"), "P": ("┏┓", "┣┛", "┻ "),
    "Q": ("┏┓", "┃┃", "┗┻"), "R": ("┳┓", "┣┫", "┛┗"), "S": ("┏┓", "┗┓", "┗┛"), "T": ("┏┳┓", " ┃ ", " ┻ "),
    "U": ("┳┳", "┃┃", "┗┛"), "V": ("┓┏", "┃┃", "┗┛"), "W": ("┓ ┏", "┃┃┃", "┗┻┛"), "X": ("┓ ┏", " ╋ ", "┛ ┗"),
    "Y": ("┓┏", "┗┫", "┗┛"), "Z": ("┏┓", "┏┛", "┗┛"),
    "0": ("┏┓", "┃┃", "┗┛"), "1": ("┓", "┃", "┻"), "2": ("┏┓", "┏┛", "┗┛"), "3": ("┏┓", " ┫", "┗┛"),
    "4": ("┓┏", "┗┫", " ┻"), "5": ("┏┓", "┗┓", "┗┛"), "6": ("┏┓", "┣┓", "┗┛"), "7": ("┏┓", " ┃", " ┻"),
    "8": ("┏┓", "┣┫", "┗┛"), "9": ("┏┓", "┗┫", "┗┛"),
    " ": ("  ", "  ", "  "), "-": ("  ", "╺╸", "  "), ".": (" ", " ", "•"), "!": ("┃", "┃", "•"),
    "+": ("   ", "╺╋╸", "   "), "'": ("┃", " ", " "), "&": ("   ", "╺╋╸", "   "),
}

# banner gradients, first to last letter; the middle one colours the section titles
PALETTES = {
    "Sunset": ("fc0", "f70", "e25"), "Ocean": ("0ef", "08f", "66f"), "Neon": ("f3f", "a6f", "0ff"),
    "Forest": ("cf5", "2c6", "0a8"), "Amber": ("fd8", "fa2", "c70"), "Rainbow": ("f44", "fa0", "fe3", "3e5", "3bf", "a6f"),
    "Ice": ("fff", "bdf", "7af"), "Mono": ("fff", "ccc", "999"),
}
DEFAULT_PALETTE = "Sunset"
GREY, DIM, WHITE = "999", "666", "eee"

PLACEHOLDERS = {
    "banner": "the station name in big coloured letters", "name": "station name", "badge": "ON AIR / OFF AIR badge",
    "state": "on air / off air", "now": "track or stream on air", "listeners": "listeners now",
    "slots": "listener slots (empty = no limit)", "uptime": "time on air", "call_id": "Call ID",
    "lxmf": "LXMF address", "message_link": "link to message the station", "about": "your About text",
    "listen": "how to listen block", "interfaces": "interfaces block (empty if none shown)",
    "stats": "statistics block", "top": "most played tracks", "updated": "time of the page",
    "version": "radio-lxst version", "subscribers": "LXMF subscribers",
    "visits_today": "page visits today", "visits_total": "page visits in all",
    "chat_room": "RRC chat room (empty if off)", "chat_hub": "RRC hub of the room",
    "chat": "how to join the RRC chat (empty if off)", "page_link": "link to this page",
}


def announce_min(m):
    try:
        return max(ANNOUNCE_MIN, int(m))
    except (TypeError, ValueError):
        return ANNOUNCE_DEFAULT


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f)
    os.replace(path + ".tmp", path)


class Visits:
    """Page visits of the node, today and in all, kept in the storage folder."""

    def __init__(self, storage):
        self.path = os.path.join(storage, VISITS_FILE)
        d = _read_json(self.path, {})
        self.total, self.day, self._today = int(d.get("total", 0)), d.get("day", ""), int(d.get("today", 0))
        self.lock = threading.Lock()

    @property
    def today(self):
        return self._today if self.day == time.strftime("%Y-%m-%d") else 0

    def hit(self, link_id=None):
        """Every page request counts, reloads too."""
        with self.lock:
            day = time.strftime("%Y-%m-%d")
            self._today = (self._today if self.day == day else 0) + 1
            self.day = day
            self.total += 1
            try:
                _write_json(self.path, {"total": self.total, "day": self.day, "today": self._today})
            except OSError:
                pass


def esc(text):
    """Free text in micron: backslash and backtick escaped, control characters at line start moved."""
    out = []
    for line in str(text).replace("\r", "").split("\n"):
        line = line.replace("\\", "\\\\").replace("`", "\\`").rstrip()
        if line[:1] in (">", "-", "<", "#"):
            line = " " + line
        out.append(line)
    return "\n".join(out).strip("\n")


def _rgb(h):
    return [int(c, 16) for c in h]


def _mix(a, b, t):
    return "".join("%x" % round(x + (y - x) * t) for x, y in zip(_rgb(a), _rgb(b)))


def gradient(n, palette):
    stops = PALETTES.get(palette) or PALETTES[DEFAULT_PALETTE]
    if n <= 1:
        return [stops[0]] * n
    out = []
    for i in range(n):
        pos = i / (n - 1) * (len(stops) - 1)
        k = min(int(pos), len(stops) - 2)
        out.append(_mix(stops[k], stops[k + 1], pos - k))
    return out


def accent(palette):
    stops = PALETTES.get(palette) or PALETTES[DEFAULT_PALETTE]
    return stops[len(stops) // 2]


def _letters(text):
    t = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().upper()
    return [c for c in t if c in FONT]


def banner(text, palette=DEFAULT_PALETTE, width=BANNER_MAX):
    """The name in 3-row letters, a colour per letter; words go on more lines when too wide. None if a word does not fit."""
    words, lines, cur = " ".join(str(text).split()).split(" "), [], []
    for w in words:
        test = cur + [w]
        if cur and sum(len(FONT[c][0]) for c in _letters(" ".join(test))) > width:
            lines.append(cur)
            cur = [w]
        else:
            cur = test
    if cur:
        lines.append(cur)
    rows = [_letters(" ".join(l)) for l in lines]
    if not any(rows) or any(sum(len(FONT[c][0]) for c in r) > width for r in rows):
        return None
    cols = gradient(sum(1 for r in rows for c in r if c != " "), palette)
    out, i = [], 0
    for r in rows:
        colours = []
        for c in r:
            colours.append(cols[i] if c != " " else None)
            i += c != " "
        for y in range(3):
            out.append("".join(FONT[c][y] if col is None else f"`F{col}{FONT[c][y]}" for c, col in zip(r, colours))
                       + "`f")
        out.append("")
    return "\n".join(out[:-1])


def title(text, palette):
    return f"`F{accent(palette)}━━━━  `!{esc(text)}`!  ━━━━`f"


def _dur(s):
    s = int(s)
    if s < 3600:
        return f"{s // 60} min"
    if s < 86400:
        return f"{s // 3600} h {s % 3600 // 60:02d} min"
    return f"{s // 86400} d {s % 86400 // 3600} h"


# interfaces

def _yes(v):
    return str(v).strip().lower() in ("yes", "true", "1", "on")


def interfaces(configdir=None):
    """Interfaces of the RNS config others can reach: [{name, kind, detail, port}]. Empty if not readable."""
    configdir = configdir or getattr(RNS.Reticulum, "configdir", None)
    path = os.path.join(configdir or "", "config")
    try:
        from RNS.vendor.configobj import ConfigObj
        cfg = ConfigObj(path)
        ifs = cfg.get("interfaces", {})
    except Exception:
        return []
    out = []
    for name in ifs:
        c = ifs[name]
        if not hasattr(c, "get"):
            continue
        if not _yes(c.get("enabled", c.get("interface_enabled", "yes"))):
            continue
        t = c.get("type", "")
        remote = c.get("target_host", c.get("remote", ""))
        if t == "TCPClientInterface" or (t in ("BackboneInterface", "BackboneClientInterface") and remote):
            port = c.get("target_port", c.get("port", ""))
            addr = f"{remote}:{port}" if port else str(remote)
            out.append({"name": name, "kind": "Client", "detail": f"connected to {addr}", "port": str(port),
                        "addr": addr})
        elif t == "TCPServerInterface":
            port = c.get("listen_port", c.get("port", ""))
            out.append({"name": name, "kind": "TCP", "detail": f"TCP server, port {port}", "port": str(port)})
        elif t == "BackboneInterface" and (c.get("listen_on") or c.get("device")):
            port = c.get("port", c.get("listen_port", ""))
            out.append({"name": name, "kind": "TCP", "detail": f"Backbone server, port {port}", "port": str(port)})
        elif t == "RNodeInterface":
            try:
                f = int(c.get("frequency", 0)) / 1e6
                bw = int(c.get("bandwidth", 0)) / 1e3
                detail = (f"LoRa {f:.3f} MHz, BW {bw:g} kHz, SF {c.get('spreadingfactor', '?')}, "
                          f"CR {c.get('codingrate', '?')}")
            except (TypeError, ValueError):
                detail = "LoRa"
            out.append({"name": name, "kind": "RNode", "detail": detail, "port": ""})
    return out


def interfaces_block(settings, palette):
    """Only the ones the station shows: hosts it connects to, TCP servers with a public address, RNode settings."""
    show = settings.get("page_ifaces") or {}
    rows = []
    for i in interfaces():
        want = show.get(i["name"]) or {}
        if not want.get("show"):
            continue
        note = (want.get("host") or "").strip()
        if i["kind"] == "Client":
            host = note or i["addr"]
            if note and ":" not in note and i["port"]:
                host = f"{note}:{i['port']}"
            rows.append(f"`F{accent(palette)}Connected to`f  `!{esc(host)}`!")
        elif i["kind"] == "TCP":
            if not note:
                continue
            host = note if ":" in note else f"{note}:{i['port']}"
            rows.append(f"`F{accent(palette)}Server`f  `!{esc(host)}`!")
        else:
            rows.append(f"`F{accent(palette)}RNode`f  {esc(i['detail'])}" + (f"  `F{GREY}({esc(note)})`f" if note else ""))
    if not rows:
        return ""
    return (title("Connect directly", palette) + "\n\n"
            + f"`F{GREY}One hop to the station: connect your Reticulum to one of these too`f\n\n" + "\n".join(rows))


# the page

def template(settings):
    """The automatic page, with {placeholders} filled at each request."""
    pal = settings.get("page_colors") or DEFAULT_PALETTE
    centre_all = bool(settings.get("page_center_all"))  # else only the header and the footer
    parts = ["#!c=0", "`c", "{banner}", f"`F{GREY}internet radio over Reticulum`f"]
    if not centre_all:
        parts.append("`a")
    parts += ["", title("RADIO STATUS", pal), "", "{badge}", "{now}", ""]
    if (settings.get("page_about") or "").strip():
        parts += [title("About", pal), "", "{about}", ""]
    parts += [title("How to listen", pal), "", "{listen}", ""]
    if interfaces_block(settings, pal):
        parts += ["{interfaces}", ""]
    if settings.get("page_stats", True):
        parts += [title("Station stats", pal), "", "{stats}", ""]
        if settings.get("page_top"):
            parts += ["{top}", ""]
    parts += ["-─"] + ([] if centre_all else ["`c"]) + [f"`F{GREY}radio-lxst`f  `F{accent(pal)}{REPO_URL}`f",
              f"`F{GREY}rBrowser2 (listen from the browser)`f  `F{accent(pal)}{RB_URL}`f",
              f"`F{DIM}Updated {{updated}}  -  radio-lxst {{version}}`f"]
    if settings.get("page_node"):
        parts.append(f"`F{DIM}Visits today {{visits_today}}  -  total {{visits_total}}`f")
    parts.append("`a")
    return "\n".join(parts) + "\n"


def values(radio, settings):
    pal = settings.get("page_colors") or DEFAULT_PALETTE
    snap = radio.snapshot()
    name = settings.get("name") or radio.name
    big = banner(name, pal) or f"`F{accent(pal)}`!{esc(name)}`!`f"
    on = snap["on_air"]
    badge = (f"`B1a4`Fefe`!   ● ON AIR   `!`f`b" if on else f"`B522`Fdbb   ○ OFF AIR   `f`b")
    hide = getattr(radio, "hide_titles", False)
    np_ = radio.track_text() if on and radio.shown_source is not None else ""
    if on:
        slots = f" / {radio.slots}" if radio.slots else ""
        show = getattr(radio, "show_name", "")
        now = ((f"`F{GREY}Show`f `F{accent(pal)}`!{esc(show)}`!`f\n" if show else "") +
               ("" if hide else f"`F{GREY}Now playing`f\n`F{WHITE}`!{esc(np_ or 'live')}`!`f\n") +
               f"`F{GREY}Listeners`f {snap['listeners']}{slots}   `F{GREY}On air for`f {_dur(snap['uptime'])}")
    else:
        now = f"`F{GREY}The station is resting: send \"subscribe\" by LXMF to know when it is back`f"
    lx = radio.lxmf_hash
    listen = (f"`F{GREY}Call ID`f\n`F{accent(pal)}`!{radio.identity_hash}`!`f\n\n"
              f"`!radio-lxst client`!  `F{GREY}add the Call ID`f\n"
              f"`!rBrowser2`!  `F{GREY}Radio tab`f\n"
              f"`!Sideband, Columba, rnphone`!  `F{GREY}call the Call ID`f")
    if radio.lxmf_on:
        listen += (f"\n\n`F{GREY}LXMF`f  `[Message the station`lxmf@{lx}]\n"
                   f"`F{GREY}send`f help`F{GREY},`f info `F{GREY}or`f subscribe `F{GREY}for a message when it goes on or off air`f")
    ch = getattr(radio, "chat", None)
    chat_room, chat_hub = (f"#{ch.room}", ch.want[0]) if ch and ch.want else ("", "")
    chat = ""
    if chat_room and settings.get("page_chat", True):
        hub_name = f"`!{esc(ch.hub_name)}`!  " if ch.hub_name else ""
        chat = (f"`F{GREY}Chat on RRC`f  `!{chat_room}`!\n"
                f"`F{GREY}Hub`f  {hub_name}{chat_hub}\n"
                f"`F{GREY}join it with rBrowser2 or any RRC client: add the hub, then`f /join {chat_room}")
        listen += "\n\n" + chat
    page = getattr(radio, "page", None)
    page_link = ""
    if page is not None and settings.get("page_node"):
        url = f"{page.node_hash}:{PAGE_PATH}"
        page_link = f"`F{GREY}This page`f  `[{url}`{url}]"
        listen += "\n\n" + page_link
    v = radio.stats.view()
    a = v["all"]
    stats = (f"`F{GREY}Listening time`f {_dur(a['listen_s'])}   `F{GREY}Listens`f {a['listens']}   "
             f"`F{GREY}Listeners`f {a['unique']}\n"
             f"`F{GREY}On air`f {_dur(a['air_s'])}   `F{GREY}Tracks played`f {a['tracks']}   `F{GREY}Peak`f {a['peak']}")
    from station_stats import top_tracks
    top_rows = top_tracks(radio.storage, 5) if settings.get("page_top") and not radio.hide_titles else []
    top = ""
    if top_rows:
        top = f"`F{GREY}Most played`f\n" + "\n".join(f"`F{accent(pal)}{n}x`f  {esc(t)}" for n, _, t in top_rows)
    subs = len(radio.lx.subs) if radio.lx else 0
    visits = getattr(radio.page, "visits", None)
    return {
        "banner": big, "name": esc(name), "badge": badge, "state": "on air" if on else "off air", "now": now,
        "listeners": str(snap["listeners"]), "slots": str(radio.slots or ""), "uptime": _dur(snap["uptime"]) if on else "",
        "call_id": radio.identity_hash, "lxmf": lx, "message_link": f"`[Message the station`lxmf@{lx}]",
        "about": esc(settings.get("page_about") or ""), "listen": listen,
        "interfaces": interfaces_block(settings, pal), "stats": stats, "top": top,
        "updated": time.strftime("%Y-%m-%d %H:%M"), "version": rl.__version__, "subscribers": str(subs),
        "visits_today": str(visits.today if visits else 0), "visits_total": str(visits.total if visits else 0),
        "chat_room": chat_room, "chat_hub": chat_hub, "chat": chat, "page_link": page_link,
    }


def fill(text, vals):
    """Only the known {names}: other braces in a page (ASCII art) stay as they are."""
    return re.sub(r"\{(\w+)\}", lambda m: vals.get(m.group(1), m.group(0)), text)


def custom_path(storage):
    return os.path.join(storage, PAGE_FILE)


def load_custom(storage):
    try:
        with open(custom_path(storage), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def save_custom(storage, text):
    path = custom_path(storage)
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


def source(radio, settings):
    """The page as written: the one edited by hand when chosen, else the automatic one."""
    if settings.get("page_custom"):
        text = load_custom(radio.storage)
        if text is not None:
            return text
    return template(settings)


def render(radio, settings):
    return fill(source(radio, settings), values(radio, settings))


class PageNode:
    """The page on the mesh: a nomadnetwork.node destination on the station's identity, and/or a file."""

    def __init__(self, radio, settings):
        self.radio, self.s = radio, settings  # settings: the station's dict, changes seen live
        self.dest = None
        self.announced = False  # once per run when switched on, then with the station's rounds
        self.stamp_state, self.stamp_t = None, 0.0  # None, waiting, calculating, ready
        self.hits = []
        self.lock = threading.Lock()
        self.served = 0
        self.visits = Visits(radio.storage)
        self.file_error = None
        threading.Thread(target=self._file_loop, daemon=True).start()
        threading.Thread(target=self._announce_loop, daemon=True).start()

    @property
    def node_hash(self):
        return RNS.Destination.hash(self.radio.identity, "nomadnetwork", "node").hex()

    @property
    def enabled(self):
        return self.dest is not None and bool(self.s.get("page_node"))

    def apply(self, startup=False):
        """Settings changed: make the node when switched on. At startup it goes with the station's announce round,
        switched on while running it announces once now."""
        if self.s.get("page_node") and self.dest is None:
            self.dest = RNS.Destination(self.radio.identity, RNS.Destination.IN, RNS.Destination.SINGLE,
                                        "nomadnetwork", "node")
            self.dest.register_request_handler(PAGE_PATH, response_generator=self._request,
                                               allow=RNS.Destination.ALLOW_ALL, auto_compress=True)
            self.dest.set_default_app_data(self._app_data)  # path responses carry the node name too
            RNS.log(f"NomadNet page on, node {self.node_hash}", RNS.LOG_NOTICE)
            threading.Thread(target=self._stamp, args=(not startup,), daemon=True).start()
        elif self.s.get("page_node") and self.dest is not None and not self.announced \
                and self.stamp_state not in ("waiting", "calculating"):
            threading.Thread(target=self._stamp, args=(True,), daemon=True).start()
        elif not self.s.get("page_node") and self.dest is not None:
            RNS.log("NomadNet page off", RNS.LOG_NOTICE)

    def _app_data(self):
        return self.node_name().encode("utf-8")

    def node_name(self):
        """The name others see in their node list: set in the NomadNet tab, else the station name in capitals."""
        return ((self.s.get("page_name") or "").strip() or (self.s.get("name") or self.radio.name).upper())[:48]

    @property
    def stamp_ready(self):
        return self.stamp_state == "ready"

    def stamp_text(self):
        """For the GUI: where the announce stamp of the node is."""
        st = self.stamp_state
        if st == "waiting":
            return "Stamp: waiting for the station's stamps"
        if st == "calculating":
            s = int(time.time() - self.stamp_t)
            return f"Stamp: calculating {s // 60}:{s % 60:02d} (first time only)"
        if st == "ready":
            return "Stamp ready, announced" if self.announced else "Stamp ready, announced with the next station announce"
        return ""

    def _stamp(self, first=False):
        self.stamp_state = "waiting"
        while not self.radio.stamps_ready:  # after the station's own: they come first
            time.sleep(2)
        # a stamp saved on disk is not loaded yet (stamp None) but comes back at once: only a slow one was made now
        self.stamp_state, self.stamp_t = "calculating", time.time()
        logged = threading.Timer(2.0, lambda: RNS.log(
            f"Making the stamp of the NomadNet page {self.node_hash} (first time only, can take a few minutes)",
            RNS.LOG_NOTICE) if self.stamp_state == "calculating" else None)
        logged.start()
        self.radio._stamp_one(self.dest)
        logged.cancel()
        need = time.time() - self.stamp_t > 2
        self.stamp_state = "ready"
        # switched on while running, or a stamp just made (the round at start went without it): one announce now
        if (first or need) and self.enabled and not self.announced:
            self.announce()
            RNS.log(f"Announced the NomadNet page {self.node_hash}", RNS.LOG_NOTICE)

    @property
    def every_min(self):
        return announce_min(self.s.get("page_announce_min", ANNOUNCE_DEFAULT))

    def due(self):
        return self.enabled and self.stamp_ready and \
            time.time() - self.radio.last_page_announce >= self.every_min * 60

    def announce(self):
        if self.enabled and self.stamp_ready:
            self.radio.last_page_announce = time.time()
            self.dest.announce(app_data=self._app_data())
            self.announced = True

    def _announce_loop(self):
        # its own interval, on air or not: the station's rounds take it along when it is due
        while True:
            time.sleep(30)
            try:
                if self.due() and self.radio.stamps_ready:
                    self.announce()
                    RNS.log(f"Announced the NomadNet page {self.node_hash} (every {self.every_min} min)",
                            RNS.LOG_NOTICE)
            except Exception as e:
                RNS.log(f"NomadNet page announce failed: {e}", RNS.LOG_ERROR)

    def _request(self, path, data, request_id, link_id, remote_identity, requested_at):
        if not self.s.get("page_node"):
            return None  # switched off: the destination stays until restart, it just goes quiet
        now = time.time()
        with self.lock:
            self.hits = [t for t in self.hits if now - t < 60]
            if len(self.hits) >= REQUESTS_PER_MIN:
                return None
            self.hits.append(now)
        if path == PAGE_PATH:
            self.visits.hit(link_id)
        try:
            text = render(self.radio, self.s)
        except Exception as e:
            RNS.log(f"NomadNet page failed: {e}", RNS.LOG_ERROR)
            return None
        self.served += 1
        return text.encode("utf-8")

    def write_file(self):
        path = (self.s.get("page_file") or "").strip()
        if not path:
            return False
        try:
            text = render(self.radio, self.s)
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            os.replace(path + ".tmp", path)
            self.file_error = None
            return True
        except Exception as e:
            if str(e) != self.file_error:
                RNS.log(f"NomadNet page file {path} not written: {e}", RNS.LOG_WARNING)
            self.file_error = str(e)
            return False

    def _file_loop(self):
        while True:
            if self.s.get("page_file_on"):
                self.write_file()
            time.sleep(FILE_EVERY)
