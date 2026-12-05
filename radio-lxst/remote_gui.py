# radio-lxst remote: the station window for a station running elsewhere (headless or GUI), over a Reticulum Link.
# The station must list this identity's LXMF address among its admins.

import json
import os
import queue
import sys
import threading
import time
import types
import zlib
import tkinter as tk
from collections import deque
from tkinter import ttk
from tkinter import font as tkfont

import RNS
import radio_lxst as rl
import ui_common as U

HERE = os.path.dirname(os.path.abspath(__file__))
REMOTE_FILE = os.path.join(HERE, "remote_settings.json")
STATE_EVERY = 0.4   # s between state requests
SLOW_EVERY = 3.0    # when one takes over 1 s (LoRa)
RECENT_MAX = 10
EDIT_HOLD = 3.0     # s a control moved here is not overwritten by the station's value
TYPE_WAIT = 1200    # ms after the last key before a typed field goes to the station
TAB_KEYS = {"RRC Chat": "chat", "Input": "input", "Playlist": "playlist", "Settings": "settings",
            "Replies": "replies", "NomadNet": "page", "Stats": "stats", "MASTER OUT": "master"}  # tabs whose data the station sends only while on screen
NP_LABELS = {"off": "off", "track": "each track", "every": "every N min"}


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _hex(text):
    t = (text or "").strip().strip("<>").split()[0].lower() if (text or "").strip() else ""
    return t if len(t) == 32 and all(c in "0123456789abcdef" for c in t) else None


def _mmss(t):
    t = int(max(0, t))
    return f"{t // 60}:{t % 60:02d}"


class Conn:
    """Link to one station: state every STATE_EVERY s, ctl lines, reconnects by itself. Events go to q."""

    def __init__(self, identity, target, q):
        self.identity, self.target, self.q = identity, target, q
        self.link = None
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.pending, self.done = {}, {}  # ctl id -> line / result that came first
        self.log_seq, self.wave_key = -1, None
        self.tab = ""  # tab on screen: the station sends its data only then
        self.chat_seq, self.hubs_key = -1, None
        self.pl_key = None
        self.jg_key = None  # jingle rows of the playlist seen
        self.rep_key = None
        self.st_key = None
        self.ms_key = None
        self.slow = False  # state requests over 1 s: LoRa or alike
        threading.Thread(target=self._run, daemon=True).start()

    def _status(self, text, warn=False):
        self.q.put(("status", (text, warn)))

    def _dest(self):
        """Station destination of the hash typed: a Call ID (identity) or the station address itself."""
        h = bytes.fromhex(self.target)
        ident = RNS.Identity.recall(h)
        if ident is not None and RNS.Destination.hash(ident, *rl.STATION_ASPECT) == h:
            return h
        return RNS.Destination.hash(h, *rl.STATION_ASPECT)

    def _run(self):
        dest_hash = self._dest()
        while not self.stop.is_set():
            if not RNS.Transport.has_path(dest_hash):
                self._status("Looking for the station...")
                RNS.Transport.request_path(dest_hash)
                t = time.time()
                while not RNS.Transport.has_path(dest_hash) and time.time() - t < 30 and not self.stop.is_set():
                    time.sleep(0.3)
            ident = RNS.Identity.recall(dest_hash)
            if ident is None:
                self._status("Station not found: is it running and reachable? Trying again in 15 s", True)
                if self.stop.wait(15):
                    return
                continue
            self._status("Connecting...")
            dest = RNS.Destination(ident, RNS.Destination.OUT, RNS.Destination.SINGLE, *rl.STATION_ASPECT)
            ev = threading.Event()
            link = RNS.Link(dest, established_callback=lambda l: ev.set(), closed_callback=lambda l: ev.set())
            ev.wait(30)
            if link.status != RNS.Link.ACTIVE:
                link.teardown()
                self._status("No link to the station, trying again in 10 s", True)
                if self.stop.wait(10):
                    return
                continue
            link.identify(self.identity)
            self.link = link
            self._loop(link)
            self.link = None
            try:
                link.teardown()
            except Exception:
                pass
            if self.stop.is_set():
                return
            self.q.put(("lost", None))
            self._status("Link lost, connecting again in 5 s", True)
            if self.stop.wait(5):
                return

    def _loop(self, link):
        every, misses = STATE_EVERY, 0
        while not self.stop.is_set() and link.status == RNS.Link.ACTIVE:
            t0 = time.time()
            done, box = threading.Event(), {}

            def ok(rr):
                box["r"] = rr.response
                done.set()
            req = {"log": self.log_seq, "wave": self.wave_key, "dt": every, "tab": self.tab}
            if self.tab == "chat":
                req.update(chat_seq=self.chat_seq, hubs_key=self.hubs_key)
            elif self.tab == "playlist":
                req.update(pl_key=self.pl_key, jg_key=self.jg_key)
            elif self.tab == "replies":
                req["rep_key"] = self.rep_key
            elif self.tab == "stats":
                req["st_key"] = self.st_key
            elif self.tab == "master":
                req["ms_key"] = self.ms_key
            link.request("state", req, response_callback=ok, failed_callback=lambda rr: done.set(), timeout=15)
            done.wait(20)
            r = box.get("r")
            if not isinstance(r, dict):
                misses += 1
                if misses >= 3:
                    return
                continue
            misses = 0
            if "err" in r:
                self.q.put(("refused", r))
                if self.stop.wait(10):
                    return
                continue
            self.log_seq = r.get("seq", self.log_seq)
            if "wave" in r:
                self.wave_key = r["wave"][0]
            ch = r.get("chat")
            if isinstance(ch, dict):
                self.chat_seq = ch.get("seq", self.chat_seq)
                self.hubs_key = ch.get("hubs_key", self.hubs_key)
            mst = r.get("master")
            if isinstance(mst, dict) and "s" in mst:
                self.ms_key = mst.get("key")
            sts = r.get("stats")
            if isinstance(sts, dict) and "top" in sts:
                self.st_key = sts.get("key")
            rep = r.get("rep")
            if isinstance(rep, dict) and "texts" in rep:
                self.rep_key = rep.get("key")
            pl = r.get("pl")
            if isinstance(pl, dict):
                if "rows" in pl:  # unpacked here, not in the window's thread
                    try:
                        pl["rows"] = json.loads(zlib.decompress(pl["rows"]).decode("utf-8"))
                        self.pl_key = pl.get("key")
                    except Exception:
                        pl.pop("rows", None)
                elif "patch" in pl:
                    self.pl_key = pl.get("key")
                elif pl.get("none"):
                    self.pl_key = None
                if "jingles" in pl:
                    self.jg_key = pl.get("jk")
            r["_rtt"], r["_rx"] = time.time() - t0, time.monotonic()  # to place what is on air now
            self.q.put(("state", r))
            for cid, good, lines in r.get("res") or ():
                with self.lock:
                    line = self.pending.pop(cid, None)
                    if line is None:
                        self.done[cid] = (good, lines)
                if line is not None:
                    self.q.put(("res", (line, good, lines)))
            rtt = time.time() - t0
            every = STATE_EVERY if rtt < 1 else SLOW_EVERY
            self.slow = every == SLOW_EVERY
            if self.stop.wait(max(0.0, every - rtt)):
                return

    def send(self, line, order=None):
        link = self.link
        if link is None or link.status != RNS.Link.ACTIVE:
            self.q.put(("res", (line, False, ["not connected"])))
            return

        def got(rr):
            r = rr.response
            if isinstance(r, dict) and "id" in r:
                with self.lock:
                    res = self.done.pop(r["id"], None)
                    if res is None:
                        self.pending[r["id"]] = line
                if res is not None:
                    self.q.put(("res", (line, res[0], res[1])))
            else:
                err = r.get("err") if isinstance(r, dict) else None
                self.q.put(("res", (line, False, [err or "no answer"])))
        link.request("ctl", line if order is None else {"line": line, "order": order}, response_callback=got,
                     failed_callback=lambda rr: self.q.put(("res", (line, False, ["no answer from the station"]))),
                     timeout=30)

    def close(self):
        self.stop.set()
        link = self.link
        if link is not None:
            try:
                link.teardown()
            except Exception:
                pass


class MasterLink:
    """What master_tab.MasterTab needs from its window, for the remote: the station's master settings here,
    the changes sent as --ctl lines (RemoteApp._master_send)."""

    def __init__(self, app, s=None):
        import master as mastering
        self.app = app
        self.s = s if s is not None else dict(mastering.DEFAULTS)
        self.radio = types.SimpleNamespace(master=types.SimpleNamespace(configure=app._master_send))
        self.v_lim, self.v_ceil, self.v_norm, self.v_norm_lufs = app.v_lim, app.v_ceil, app.v_norm, app.v_norm_lufs

    def save(self):
        pass


class RemoteWave(U.Waveform):
    """Waveform of the track on air as the station sent it."""

    def __init__(self):
        super().__init__()
        self.key, self.data = None, None

    def set(self, key, pk, mn):
        import numpy as np
        self.key = key
        self.data = (np.frombuffer(pk, np.uint8).astype(np.float32) / 255, np.frombuffer(mn, np.uint8).astype(np.float32) / 255)
        self._cols = None

    def get(self, path):
        return self.data if path is not None and path == self.key else None


class RemoteApp:
    def __init__(self, root, settings_path, target="", ident_path=None):
        self.root = root
        s = _load(settings_path)
        base = os.path.dirname(settings_path)
        self.ident_path = ident_path or player_identity()
        self.r = _load(REMOTE_FILE)
        U.apply_theme(self.r.get("theme") or U.theme_from(settings_path))
        U.UI_SIZE = U.ui_size_from(self.r.get("ui_size"))
        U.EFFECTS = bool(self.r.get("effects", True))
        self.q = queue.Queue()
        self.conn = None
        self.st = None           # last state from the station
        self.restarting = None   # station name while a restart asked here is under way
        self.tick = 0
        self.vu = [0.0, 0.0]
        self.lim_now = 0.0
        self.lim_marks = (None, set())
        self.bands = None
        self.wave = RemoteWave()
        self.spectrum = U.Spectrum(rl.SAMPLE_RATE)
        self.edited = {}         # setting -> time moved here
        self._syncing = False
        self._mix_job = None
        self.hist, self.hist_i = [], 0
        self.flash = ("", 0)
        self.status_text = ("Not connected: pick a station", False)
        self._quiet = {}         # line sent by a control -> flash its answer (else only errors show)
        self.chat_lines = deque(maxlen=500)  # room lines got here: back on screen after a theme change
        self.chat_s = None       # the station's chat settings, last state with the tab open
        self.chat_hubs = []
        self._ch_job = None
        self._ch_syncing = False
        self.input_s = None      # the station's source settings, last state with the Input tab open
        self.inputs = []         # its input devices, asked with "inputs"
        self._inputs_tried = False
        self._in_job = None
        self.set_s, self.set_idv = None, {}  # the station's settings and addresses, Settings tab open
        self.outputs, self._outputs_tried = [], False
        self._set_job = None
        self.rep_saved = None    # the station's reply texts; rep_text = as edited here
        self.rep_text, self.rep_custom, self.rep_cur = {}, set(), None
        self.page_c, self._pg_job = None, None  # the station's page settings, NomadNet tab open
        self.stats_c = None
        self.master_s = None     # the station's master settings, MASTER OUT tab open
        self._ms_new = False
        self.mon = None          # radio_client.Client of MONITOR, made at the first click
        self.mon_delay = None    # s the MONITOR audio comes after the station (smoothed)
        self.pl_data = None      # the station's list rows, kept for a theme change
        self.pl_meta = None
        self.pl_jg = []          # jingle rows from the station: [after track index, name, on air]
        self._pl_rows_before = None

        root.title(f"RADIO-LXST REMOTE CONTROL v{rl.__version__}")
        U.apply_style(root)
        root.configure(bg=U.BG)
        cfg = rl.settings_path(s["rnsconfig"], base) if s.get("rnsconfig") else None
        RNS.Reticulum(configdir=cfg, loglevel=RNS.LOG_WARNING)
        RNS.logtimefmt = "%H:%M:%S"
        RNS.logdest = RNS.LOG_CALLBACK
        RNS.logcall = lambda line: self.q.put(("local", line))
        self.identity = rl.load_identity(self.ident_path)
        self.my_lxmf = RNS.Destination.hash(self.identity, "lxmf", "delivery").hex()
        self._build()
        geo = self.r.get("geometry")
        U.restore_geometry(root, geo if isinstance(geo, str) else "", self.r.get("zoomed"), "1100x760")
        U.track_geometry(root, self._geometry_changed)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self._out(f"radio-lxst remote {rl.__version__}, admin address of this window: {self.my_lxmf}")
        self._out(f"on the station: radio_lxst.py --ctl admin add {self.my_lxmf}")
        if target:
            self.v_target.set(target)
            self.connect()
        self._update()

    # settings of this window
    def _geometry_changed(self, geo, zoomed):
        self.r["zoomed"] = zoomed
        if geo:
            self.r["geometry"] = geo
        self._save()

    def _save(self):
        try:
            with open(REMOTE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.r, f, indent=2)
        except OSError:
            pass

    def _recent(self):
        out = []
        for d in self.r.get("stations") or []:
            if isinstance(d, dict) and _hex(d.get("hash")):
                out.append(f"{d['hash']}  {d.get('name') or ''}".rstrip())
        return out

    def _remember(self, h, name):
        st = [d for d in self.r.get("stations") or [] if isinstance(d, dict) and d.get("hash") != h]
        self.r["stations"] = [{"hash": h, "name": name}] + st[:RECENT_MAX - 1]
        self._save()
        self.cb_target["values"] = self._recent()

    # window
    def _build(self):
        r = self.root
        top = tk.Frame(r, bg=U.BG)
        top.pack(fill="x", padx=8, pady=(8, 0))
        tk.Label(top, text="radio-lxst", bg=U.BG, fg=U.LCD, font=U.TITLE_FONT).pack(side="left")
        tk.Label(top, text="  remote control", bg=U.BG, fg=U.DIM, font=U.UI_FONT).pack(side="left")
        self.me = tk.Label(top, text=f"admin address {self.my_lxmf}", bg=U.BG, fg=U.DIM, font=U.UI_FONT, cursor="hand2")
        self.me.pack(side="left", padx=(16, 0))
        self.me.bind("<Button-1>", lambda e: self.copied("admin address", self.my_lxmf))
        self.v_size = tk.StringVar(value=U.UI_SIZE)
        sz = ttk.Combobox(top, textvariable=self.v_size, values=list(U.UI_SIZES), width=5, state="readonly")
        sz.pack(side="right")
        sz.bind("<<ComboboxSelected>>", lambda e: self._size_pick(self.v_size.get()))
        tk.Label(top, text="UI size", bg=U.BG, fg=U.DIM, font=U.UI_FONT).pack(side="right", padx=(12, 4))
        self.v_theme = tk.StringVar(value=U.THEME)
        ttk.Button(top, text="Edit", width=5, command=lambda: U.theme_editor(
            self.root, lambda n: self.root.after_idle(self._retheme, n))).pack(side="right", padx=(4, 0))
        cb = ttk.Combobox(top, textvariable=self.v_theme, values=list(U.THEMES), width=14, state="readonly")
        cb.configure(postcommand=lambda: cb.configure(values=U.theme_names()))
        cb.pack(side="right")
        cb.bind("<<ComboboxSelected>>", lambda e: self.root.after_idle(self._retheme, self.v_theme.get()))
        tk.Label(top, text="Theme", bg=U.BG, fg=U.DIM, font=U.UI_FONT).pack(side="right", padx=(12, 4))
        self.v_spectrum = tk.BooleanVar(value=bool(self.r.get("spectrum", True)))
        ttk.Checkbutton(top, text="Spectrum", variable=self.v_spectrum, command=self._view_pick,
                        style="Bar.TCheckbutton").pack(side="right")
        self.v_wave = tk.BooleanVar(value=bool(self.r.get("waveform", True)))
        ttk.Checkbutton(top, text="Waveform", variable=self.v_wave, command=self._view_pick,
                        style="Bar.TCheckbutton").pack(side="right", padx=(0, 8))
        self.v_effects = tk.BooleanVar(value=U.EFFECTS)
        ttk.Checkbutton(top, text="Effects", variable=self.v_effects, command=self._view_pick,
                        style="Bar.TCheckbutton").pack(side="right", padx=(0, 8))

        row = tk.Frame(r, bg=U.BG)
        row.pack(fill="x", padx=8, pady=(6, 0))
        tk.Label(row, text="Remote station", bg=U.BG, fg=U.DIM, font=U.UI_FONT).pack(side="left")
        self.v_target = tk.StringVar(value=getattr(self, "_target_keep", ""))
        self.cb_target = ttk.Combobox(row, textvariable=self.v_target, values=self._recent(), width=48)
        self.cb_target.pack(side="left", padx=6)
        self.cb_target.bind("<Return>", lambda e: self.connect())
        self.cb_target.bind("<<ComboboxSelected>>", lambda e: self.connect())
        ttk.Button(row, text="Connect", command=self.connect).pack(side="left", padx=(0, 4))
        ttk.Button(row, text="Disconnect", command=self.disconnect).pack(side="left")
        self.conn_lbl = tk.Label(row, text="Not connected", bg=U.BG, fg=U.DIM, font=U.UI_FONT)
        self.conn_lbl.pack(side="left", padx=(10, 0))

        wrap = tk.Frame(r, bg=U.EDGE, padx=2, pady=2)
        wrap.pack(fill="x", padx=8, pady=6)
        self.lcd = tk.Canvas(wrap, height=U.px(self._lcd_h()), bg=U.LCD_BG, highlightthickness=0)
        self.lcd.pack(fill="x")
        self.lcd.wide = True
        self.lcd.bind("<Configure>", lambda e: self._draw_lcd())
        self.lcd.tag_bind("cid", "<Button-1>", lambda ev: self.copy_id())
        self.lcd.tag_bind("mon", "<Button-1>", lambda ev: self.toggle_monitor())
        self.lcd.tag_bind("mon", "<Button-3>", self._monitor_menu)
        self._seek_bar = None
        self.lcd.bind("<Button-1>", self._seek_click, add="+")
        self.lcd.bind("<Motion>", lambda ev: self.lcd.configure(cursor="hand2" if self._on_bar(ev) else ""))

        self.for_lbl = tk.Label(r, text="", bg=U.BG, fg=U.AMBER, font=U.UI_FONT, anchor="w")
        self.for_lbl.pack(fill="x", padx=8, pady=(0, 2))
        bar = tk.Frame(r, bg=U.BG)
        bar.pack(fill="x", padx=8)
        self.bar = bar
        self.icons = U.button_icons((("play", "Air"), ("stop", "Stop"), ("next", "Next"), ("restart", "Restart")))
        self.b_air = ttk.Button(bar, text=" On air", image=self.icons["play"], compound="left", style="Air.TButton",
                                command=lambda: self.send("onair"))
        self.b_stop = ttk.Button(bar, text=" Stop station", image=self.icons["stop"], compound="left", style="Stop.TButton",
                                 command=lambda: self._ask("stop"))
        self.b_next = ttk.Button(bar, text=" Next track now", image=self.icons["next"], compound="left",
                                 style="Next.TButton", command=self.next_now)
        self.b_ann = ttk.Button(bar, text="Announce now", command=lambda: self.send("announce"))
        self.b_copy = ttk.Button(bar, text="Copy station call ID", command=self.copy_id)
        self.b_restart = ttk.Button(bar, text=" Restart station", image=self.icons["restart"], compound="left",
                                    style="Restart.TButton", command=lambda: self._ask("restart"))
        f = tkfont.nametofont(ttk.Style().lookup("TButton", "font") or "TkDefaultFont")
        self.b_master = ttk.Button(bar, text="Master DSP off", command=self.master_toggle,
                                   width=-(-(-f.measure("Master DSP off") // max(1, f.measure("0"))) + 1))
        self.b_off = ttk.Button(bar, text="Shut down station", style="Stop.TButton", command=lambda: self._ask("shutdown"))
        for b in (self.b_air, self.b_stop, self.b_next, self.b_ann, self.b_copy, self.b_restart, self.b_master, self.b_off):
            b.pack(side="left", padx=(0, 6))
        self.b_ann.configure(text="Announce in 00:00")
        bar.update_idletasks()
        r.minsize(max(U.px(720), bar.winfo_reqwidth() + 16), U.px(560))
        self.b_ann.configure(text="Announce now")
        self.ask_row = tk.Frame(r, bg=U.BG)
        self.ask_lbl = tk.Label(self.ask_row, text="", bg=U.BG, fg=U.AMBER, font=U.UI_FONT)
        self.ask_lbl.pack(side="left")
        self.ask_go = ttk.Button(self.ask_row, text="", command=self._ask_go)
        self.ask_go.pack(side="left", padx=(8, 4))
        ttk.Button(self.ask_row, text="Cancel", command=self._ask_hide).pack(side="left")
        self._ask_cmd, self._ask_job = None, None

        mix = tk.Frame(r, bg=U.BG)
        mix.pack(fill="x", padx=8, pady=(8, 0))
        self.v_gain = tk.DoubleVar(value=0.0)
        self.v_lim = tk.BooleanVar(value=True)
        self.v_ceil = tk.StringVar(value="-2.0")
        self.v_norm = tk.BooleanVar(value=False)
        lo, hi = rl.NORM_LUFS
        self.v_norm_lufs = tk.StringVar(value="-14")
        tk.Label(mix, text="VOLUME", bg=U.BG, fg=U.DIM, font=U.UI_FONT).pack(side="left")
        tk.Label(mix, text="LUFS", bg=U.BG, fg=U.DIM, font=U.UI_FONT).pack(side="right")
        ttk.Spinbox(mix, values=list(range(lo, hi + 1)), width=4, textvariable=self.v_norm_lufs,
                    state="readonly").pack(side="right", padx=4)
        ttk.Checkbutton(mix, text="Normalize", variable=self.v_norm, style="Bar.TCheckbutton").pack(
            side="right", padx=(12, 4))
        tk.Label(mix, text="dB", bg=U.BG, fg=U.DIM, font=U.UI_FONT).pack(side="right")
        ttk.Spinbox(mix, from_=-12, to=0, increment=0.5, width=5, textvariable=self.v_ceil).pack(side="right", padx=4)
        tk.Label(mix, text="ceiling", bg=U.BG, fg=U.DIM, font=U.UI_FONT).pack(side="right")
        ttk.Checkbutton(mix, text="Limiter", variable=self.v_lim, style="Bar.TCheckbutton").pack(
            side="right", padx=(12, 4))
        self.gain_lbl = tk.Label(mix, text="", bg=U.BG, fg=U.LCD, font=U.LCD_FONT, width=8, anchor="w", cursor="hand2")
        self.gain_lbl.pack(side="right")
        self.gain_lbl.bind("<Double-Button-1>", lambda e: self.v_gain.set(0.0))
        U.volume_scale(mix, self.v_gain, length=170).pack(side="left", fill="x", expand=True, padx=6)
        self.mix_vars = {"gain_db": self.v_gain, "limiter_on": self.v_lim, "limiter_ceiling_db": self.v_ceil,
                         "norm_on": self.v_norm, "norm_lufs": self.v_norm_lufs}
        for k, v in self.mix_vars.items():
            v.trace_add("write", lambda *a, k=k: self._mix_moved(k))
        self.gain_lbl.configure(text=f"{self.v_gain.get():+.1f} dB")

        frow = tk.Frame(r, bg=U.BG)
        frow.pack(fill="x", padx=8, pady=(6, 0))
        tk.Label(frow, text="FOLDER", bg=U.BG, fg=U.DIM, font=U.UI_FONT).pack(side="left")
        self.v_folder = tk.StringVar()
        self.cb_folder = ttk.Combobox(frow, textvariable=self.v_folder, state="readonly", values=[])
        self.cb_folder.pack(side="left", fill="x", expand=True, padx=6)
        self.b_folder = ttk.Button(frow, text="Put on air", command=self.folder_go)
        self.b_folder.pack(side="left")
        self.folder_lbl = tk.Label(frow, text="", bg=U.BG, fg=U.DIM, font=U.UI_FONT)
        self.folder_lbl.pack(side="left", padx=(8, 0))
        self._folders_shown = None

        nb = ttk.Notebook(r)
        self.nb = nb
        nb.pack(fill="both", expand=True, padx=8, pady=8)
        nb.add(self._tab_listeners(nb), text="Listeners")
        nb.add(self._tab_chat(nb), text="RRC Chat")
        nb.add(self._tab_input(nb), text="Input")
        nb.add(self._tab_playlist(nb), text="Playlist")
        nb.add(self._tab_settings(nb), text="Settings")
        nb.add(self._tab_replies(nb), text="Replies")
        outer, inner = self._scroll_box(nb)  # tall tab: scrolls in a short window (big UI size)
        self.page_sb = self.scroll_sb
        self._tab_page(inner).pack(fill="both", expand=True)
        nb.add(outer, text="NomadNet")
        nb.add(self._tab_stats(nb), text="Stats")
        nb.add(self._tab_console(nb), text="Console")
        f = ttk.Frame(nb, padding=4)
        self.logbox = U.LogBox(f)
        nb.add(f, text="Log")
        import master_tab
        self.mlink = MasterLink(self, getattr(self, "mlink", None) and self.mlink.s)
        outer, inner = self._scroll_box(nb)  # the station's tab is taller than the room under the remote's rows
        self.mtab = master_tab.MasterTab(self.mlink, inner)
        self.mtab.frame.pack(fill="both", expand=True)
        nb.add(outer, text="MASTER OUT")
        nb.enable_traversal()
        nb.bind("<<NotebookTabChanged>>", lambda e: self._tab_changed())

        self.status_row = tk.Frame(r, bg=U.BG)
        self.status_row.pack(side="bottom", fill="x", padx=10, pady=(0, 6), before=nb)
        self.status = tk.Label(self.status_row, text="", bg=U.BG, fg=U.DIM, font=U.UI_FONT, anchor="w")
        self.status.pack(side="left", fill="x", expand=True)

    def _tab_listeners(self, nb):
        f = ttk.Frame(nb, padding=6)
        cols = ("id", "user", "app", "sub", "profile", "time", "kbps", "lost")
        box, self.tree = U.tree_box(f, columns=cols, show="headings", height=8)
        for c, t, w in (("id", "Listener", 255), ("user", "Name", 110), ("app", "Client", 100), ("sub", "Sub", 36),
                        ("profile", "Quality", 140), ("time", "Time", 70), ("kbps", "kbit/s", 55),
                        ("lost", "Lost", 40)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="center" if c == "sub" else
                             ("w" if c in ("id", "user", "app", "profile") else "e"))
        U.keep_columns(self.tree, self.r, "listeners_fit", self._save)
        box.pack(fill="both", expand=True)
        self.tree.bind("<Button-3>", self._listener_menu)
        self.lst_info = ttk.Label(f, text="", style="Dim.TLabel")
        self.lst_info.pack(anchor="w", pady=(6, 0))
        return f

    # RRC Chat: the station's tab, every change is a "chat ..." line
    def _tab_chat(self, nb):
        import station_rrc as sr
        f = ttk.Frame(nb, padding=6)
        self.v_ch_on = tk.BooleanVar()
        self.v_ch_hub = tk.StringVar()
        self.v_ch_room = tk.StringVar()
        self.v_ch_topic = tk.StringVar()
        self.v_ch_lock = tk.BooleanVar()
        self.v_ch_np = tk.StringVar(value="off")
        self.v_ch_np_min = tk.StringVar()
        self.v_ch_greet = tk.BooleanVar()
        self.v_ch_cmds = tk.BooleanVar()
        self.ch_vars = {"chat_on": self.v_ch_on, "chat_hub": self.v_ch_hub, "chat_room": self.v_ch_room,
                        "chat_topic": self.v_ch_topic, "chat_topic_lock": self.v_ch_lock, "chat_np": self.v_ch_np,
                        "chat_np_min": self.v_ch_np_min, "chat_greet": self.v_ch_greet, "chat_cmds": self.v_ch_cmds}

        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Checkbutton(row, text="Join a chat room on an RRC hub", variable=self.v_ch_on).pack(side="left")
        self.ch_state = ttk.Label(row, text="Not connected", style="Dim.TLabel")
        self.ch_state.pack(side="left", padx=10)
        self.v_ch_font = tk.StringVar(value=str(self.r.get("chat_size") or U.CHAT_SIZE))
        ttk.Combobox(row, textvariable=self.v_ch_font, values=[str(n) for n in range(8, 21)], width=3,
                     state="readonly").pack(side="right")
        ttk.Label(row, text="Text size").pack(side="right", padx=(0, 6))
        self.v_ch_font.trace_add("write", lambda *a: self._chat_font())

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(4, 0))
        ttk.Label(row, text="Hub", width=6).pack(side="left")
        self.ch_hub_cb = ttk.Combobox(row, textvariable=self.v_ch_hub, width=58,
                                      postcommand=lambda: self.ch_hub_cb.configure(values=self.chat_hubs))
        self.ch_hub_cb.pack(side="left")
        self.ch_hub_cb.bind("<<ComboboxSelected>>", lambda e: self.v_ch_hub.set(sr.hub_hash(self.v_ch_hub.get())))
        ttk.Button(row, text="Save", command=lambda: self._chat_hub("save")).pack(side="left", padx=(6, 0))
        ttk.Button(row, text="Forget", command=lambda: self._chat_hub("forget")).pack(side="left", padx=(4, 0))
        ttk.Label(row, text="Room  #").pack(side="left", padx=(12, 0))
        ttk.Entry(row, textvariable=self.v_ch_room, width=20).pack(side="left")
        self.ch_room_hint = ttk.Label(row, text="", style="Dim.TLabel")
        self.ch_room_hint.pack(side="left", padx=4)

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(4, 0))
        ttk.Label(row, text="Topic", width=6).pack(side="left")
        ttk.Entry(row, textvariable=self.v_ch_topic, width=40).pack(side="left")
        ttk.Label(row, text="empty = the station name", style="Dim.TLabel").pack(side="left", padx=4)
        ttk.Checkbutton(row, text="Lock the topic (only the station changes it)", variable=self.v_ch_lock).pack(
            side="left", padx=(10, 0))
        ttk.Checkbutton(row, text="Answer !commands", variable=self.v_ch_cmds).pack(side="left", padx=(14, 0))

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(4, 0))
        ttk.Label(row, text="Now playing in the room").pack(side="left")
        ttk.Combobox(row, textvariable=self.v_ch_np, values=list(NP_LABELS.values()), width=12,
                     state="readonly").pack(side="left", padx=6)
        ttk.Spinbox(row, from_=sr.NP_MIN, to=240, increment=5, width=4, textvariable=self.v_ch_np_min).pack(side="left")
        ttk.Label(row, text="min", style="Dim.TLabel").pack(side="left", padx=(2, 0))
        ttk.Checkbutton(row, text="Say when a listener tunes in", variable=self.v_ch_greet).pack(side="left", padx=(14, 0))
        ttk.Label(row, text="(only with someone in the room)", style="Dim.TLabel").pack(side="left", padx=4)

        self._chat_font()
        self.ch_view = U.ChatView(f, self._chat_menu)
        self.ch_view.box.pack(fill="both", expand=True, pady=(6, 0))
        if self.chat_lines:
            self.ch_view.add(list(self.chat_lines))

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(4, 0))
        self.v_ch_say = tk.StringVar()
        self.ch_entry = ttk.Entry(row, textvariable=self.v_ch_say)
        self.ch_entry.pack(side="left", fill="x", expand=True)
        self.ch_entry.bind("<Return>", lambda e: self._chat_say())
        ttk.Button(row, text="Send", command=self._chat_say).pack(side="left", padx=(6, 0))

        for k, v in self.ch_vars.items():
            typed = k in ("chat_hub", "chat_room", "chat_topic", "chat_np_min")
            v.trace_add("write", lambda *a, k=k, typed=typed: self._chat_moved(k, typed))
        if self.chat_s is not None:
            self._sync_chat(self.chat_s)
        return f

    def _chat_font(self):
        size = int(self.v_ch_font.get())
        base = tkfont.nametofont(U.LOG_FONT).actual()
        try:
            self._ch_font = tkfont.Font(self.root, name="RadioChat", family=base["family"], size=size,
                                        weight=base["weight"], exists=False)
        except tk.TclError:
            tkfont.nametofont("RadioChat").configure(family=base["family"], size=size, weight=base["weight"])
        if self.r.get("chat_size") != size:
            self.r["chat_size"] = size
            self._save()

    def _chat_moved(self, key, typed):
        if self._ch_syncing:
            return
        self.edited[key] = time.time()
        if self._ch_job:
            self.root.after_cancel(self._ch_job)
        self._ch_job = self.root.after(TYPE_WAIT if typed else 1, self._chat_send)

    def _chat_send(self):
        """What differs from the station's settings goes as chat lines."""
        import station_rrc as sr
        self._ch_job = None
        s = self.chat_s
        if s is None or self.conn is None:
            return
        out = []
        if self.v_ch_on.get() != bool(s.get("chat_on")):
            out.append("chat " + ("on" if self.v_ch_on.get() else "off"))
        h = sr.hub_hash(self.v_ch_hub.get())
        if h and h != sr.hub_hash(s.get("chat_hub")):
            out.insert(0, f"chat hub {h}")  # before "chat on": joins the hub just set
        room = sr.norm_room(self.v_ch_room.get())
        if room != (s.get("chat_room") or ""):
            out.append(f"chat room {room}" if room else "chat room default")
        topic = self.v_ch_topic.get().strip()[:200]
        if topic != (s.get("chat_topic") or ""):
            out.append(f"chat topic {topic}" if topic else "chat topic default")
        for k, word in (("chat_topic_lock", "lock"), ("chat_greet", "greet"), ("chat_cmds", "cmds")):
            if bool(self.ch_vars[k].get()) != bool(s.get(k, k == "chat_cmds")):
                out.append(f"chat {word} " + ("on" if self.ch_vars[k].get() else "off"))
        mode = {v: k for k, v in NP_LABELS.items()}.get(self.v_ch_np.get(), "off")
        if mode == "every":
            try:
                m = int(self.v_ch_np_min.get())
            except ValueError:
                m = 0
            if m >= sr.NP_MIN and (s.get("chat_np") != "every" or m != s.get("chat_np_min")):
                out.append(f"chat np {m}")
        elif mode != s.get("chat_np"):
            out.append(f"chat np {mode}")
        for line in out:
            self.send(line, quiet=True)

    def _sync_chat(self, s):
        vals = dict(s)
        vals["chat_np"] = NP_LABELS.get(s.get("chat_np"), "off")
        self._sync_vars(self.ch_vars, vals, self._ch_job)

    def _sync_vars(self, tab_vars, vals, pending):
        """Tab controls follow the station, except the ones just changed here or about to be sent."""
        if pending:
            return
        now = time.time()
        self._ch_syncing = True
        try:
            for k, var in tab_vars.items():
                if k not in vals or now - self.edited.get(k, 0) < EDIT_HOLD:
                    continue
                v = vals[k]
                v = bool(v) if isinstance(var, tk.BooleanVar) else "" if v is None else str(v)
                if var.get() != v:
                    var.set(v)
        finally:
            self._ch_syncing = False

    def _chat_hub(self, what):
        import station_rrc as sr
        h = sr.hub_hash(self.v_ch_hub.get())
        if not h:
            self.flash = ("Type or pick a hub address first (32 hex)", time.time() + 4)
            return
        self.send(f"chat hub {what} {h}", quiet=True, flash=True)

    def _chat_say(self):
        text = self.v_ch_say.get().strip()
        if not text:
            return
        if not (self.st and self.st["info"].get("rrc") == "on"):
            self.flash = ("The station is not in the chat room now", time.time() + 4)
            return
        self.v_ch_say.set("")
        self.ch_view.to_end()
        self.send(f"chat say {text}", quiet=True)

    def _chat_menu(self, ev):
        try:
            sel = self.ch_view.text.get("sel.first", "sel.last")
        except tk.TclError:
            sel = ""
        U.context_menu(self.root, ev, [("Copy", lambda: U.copy_text(self.root, sel) if sel else None),
                                       ("Clear the window", self._chat_clear)])

    def _chat_clear(self):
        self.chat_lines.clear()
        self.ch_view.clear()

    def _fill_chat(self, c):
        self.chat_s = c.get("s") or {}
        if "hubs" in c:
            self.chat_hubs = list(c["hubs"])
        new = [tuple(l) for l in c.get("lines") or ()]
        if new:
            self.chat_lines.extend(new)
            self.ch_view.add(new)
        self.ch_state.configure(text=c.get("status") or "")
        self.ch_view.set_members([(n, "") for n in c.get("members") or ()], bool(c.get("joined")))
        rd = c.get("room_default") or ""
        self.ch_room_hint.configure(text="" if self.v_ch_room.get().strip() else f"empty = #{rd}")
        self._sync_chat(self.chat_s)

    # Input: the source set on the station, switched on air with Switch now
    def _tab_input(self, nb):
        import station_ctl as ctl
        outer = ttk.Frame(nb, padding=(10, 8))
        row = ttk.Frame(outer)  # Switch now always at the bottom: a short window cuts the rows above, not it
        row.pack(side="bottom", fill="x", pady=(4, 0))
        f = ttk.Frame(outer)
        f.pack(side="top", fill="both", expand=True)
        v = self.in_vars = {
            "mode": tk.StringVar(), "url": tk.StringVar(), "folder": tk.StringVar(), "input_device": tk.StringVar(),
            "shuffle": tk.BooleanVar(), "fade_on": tk.BooleanVar(), "fade_s": tk.StringVar(),
            "mix_on": tk.BooleanVar(), "mix_s": tk.StringVar(), "trim_silence": tk.BooleanVar(),
            "beat_on": tk.BooleanVar(), "beat_n": tk.StringVar(), "loop_out": tk.BooleanVar(),
            "loop_in": tk.BooleanVar(), "loop_n": tk.StringVar(), "loop_times": tk.StringVar(),
            "jingle_on": tk.BooleanVar(), "jingle_every": tk.StringVar(), "jingle_min": tk.StringVar(), "jingle_order": tk.StringVar(),
            "jingle_show": tk.BooleanVar(), "jingle_folder": tk.StringVar()}

        ttk.Radiobutton(f, text="Existing stream (Icecast, Shoutcast, Zeno, any http audio)",
                        variable=v["mode"], value="url").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Entry(f, textvariable=v["url"], width=60).grid(row=1, column=0, columnspan=3, sticky="we",
                                                           padx=(20, 0), pady=(2, 6))
        ttk.Radiobutton(f, text="Folder playlist, subfolders included (mp3, ogg, opus, flac, wav, m4a)",
                        variable=v["mode"], value="folder").grid(row=2, column=0, columnspan=3, sticky="w")
        self.in_folder_cb = ttk.Combobox(f, textvariable=v["folder"], width=50, state="readonly")
        self.in_folder_cb.grid(row=3, column=0, columnspan=2, sticky="we", padx=(20, 6), pady=2)
        self.in_folder_cb.bind("<<ComboboxSelected>>", lambda e: v["mode"].set("folder"))
        ttk.Label(f, text="folders the station used before", style="Dim.TLabel").grid(row=3, column=2, sticky="w")
        ttk.Checkbutton(f, text="Shuffle every round", variable=v["shuffle"]).grid(row=4, column=0, sticky="w",
                                                                                   padx=(20, 0), pady=4)
        self.b_in_next = ttk.Button(f, text="Next track", command=lambda: self.send("next", quiet=True))
        self.b_in_next.grid(row=4, column=1, sticky="w", pady=4)
        opts = ttk.Frame(f)
        opts.grid(row=5, column=0, columnspan=3, sticky="w", padx=(20, 0), pady=(0, 4))
        for text, on, val in (("Fade in/out", "fade_on", "fade_s"), ("Mix tracks", "mix_on", "mix_s")):
            ttk.Checkbutton(opts, text=text, variable=v[on]).pack(side="left")
            ttk.Spinbox(opts, from_=1, to=30, increment=1, width=3, textvariable=v[val]).pack(side="left", padx=(4, 2))
            ttk.Label(opts, text="s", style="Dim.TLabel").pack(side="left", padx=(0, 14))
        ttk.Checkbutton(opts, text="Remove gaps (silence between tracks)", variable=v["trim_silence"]).pack(side="left")
        bm = ttk.Frame(f)
        bm.grid(row=6, column=0, columnspan=3, sticky="w", padx=(20, 0), pady=(0, 4))
        ttk.Checkbutton(bm, text="Beatmix (experimental)", variable=v["beat_on"]).pack(side="left")
        ttk.Spinbox(bm, values=ctl.BEAT_CHOICES, width=4, textvariable=v["beat_n"], state="readonly").pack(
            side="left", padx=(4, 2))
        ttk.Label(bm, text="beats", style="Dim.TLabel").pack(side="left", padx=(0, 16))
        ttk.Checkbutton(bm, text="Loop out", variable=v["loop_out"]).pack(side="left")
        ttk.Checkbutton(bm, text="Loop in", variable=v["loop_in"]).pack(side="left", padx=(8, 0))
        ttk.Spinbox(bm, values=rl.LOOP_CHOICES, width=3, textvariable=v["loop_n"], state="readonly").pack(
            side="left", padx=(8, 2))
        ttk.Label(bm, text="beats  x", style="Dim.TLabel").pack(side="left")
        ttk.Spinbox(bm, values=rl.LOOP_TIMES, width=3, textvariable=v["loop_times"], state="readonly").pack(
            side="left", padx=(4, 0))
        ttk.Label(f, text="Beatmix needs a BPM on both tracks (else Mix/Fade); Mix wins over Fade; "
                          "applies from the next track",
                  style="Dim.TLabel").grid(row=7, column=0, columnspan=3, sticky="w", padx=(20, 0))
        jg = ttk.Frame(f)
        jg.grid(row=8, column=0, columnspan=2, sticky="we", padx=(20, 6), pady=(6, 2))
        ttk.Checkbutton(jg, text="Jingles every", variable=v["jingle_on"]).pack(side="left")
        ttk.Spinbox(jg, from_=1, to=99, increment=1, width=3, textvariable=v["jingle_every"]).pack(side="left", padx=(4, 2))
        ttk.Label(jg, text="tracks or", style="Dim.TLabel").pack(side="left", padx=(0, 4))
        ttk.Spinbox(jg, from_=1, to=240, increment=5, width=4, textvariable=v["jingle_min"]).pack(side="left", padx=(0, 2))
        ttk.Label(jg, text="min stream", style="Dim.TLabel").pack(side="left", padx=(0, 14))
        ttk.Radiobutton(jg, text="By name", variable=v["jingle_order"], value="name").pack(side="left")
        ttk.Radiobutton(jg, text="Random", variable=v["jingle_order"], value="random").pack(side="left", padx=(8, 14))
        ttk.Checkbutton(jg, text="Show in playlist", variable=v["jingle_show"]).pack(side="left")
        # jingle folder on the same row: under the display the tab has no room for one more
        ttk.Label(jg, text="folder", style="Dim.TLabel").pack(side="left", padx=(14, 4))
        ttk.Entry(jg, textvariable=v["jingle_folder"], width=24).pack(side="left", fill="x", expand=True)
        self.in_jg_info = ttk.Label(f, text="jingle folder on the station", style="Dim.TLabel")
        self.in_jg_info.grid(row=8, column=2, sticky="w", pady=(6, 2))
        ttk.Radiobutton(f, text="Line input (mic, sound card, VB-Cable, SDR app, Loopback = what the PC plays)",
                        variable=v["mode"], value="line").grid(row=10, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self.in_dev_cb = ttk.Combobox(f, textvariable=v["input_device"], width=50, state="readonly",
                                      values=self.inputs)
        self.in_dev_cb.grid(row=11, column=0, columnspan=2, sticky="we", padx=(20, 6), pady=2)
        self.in_dev_cb.bind("<<ComboboxSelected>>", lambda e: v["mode"].set("line"))
        ttk.Button(f, text="Refresh", command=self._inputs_ask).grid(row=11, column=2, sticky="w")
        self.b_in_switch = ttk.Button(row, text="Switch now", style="Air.TButton", command=self._in_switch)
        self.b_in_switch.pack(side="left")
        self.in_info = ttk.Label(row, text="", style="Dim.TLabel", justify="left")
        self.in_info.pack(side="left", padx=(10, 0))
        f.columnconfigure(1, weight=1)
        for k, var in v.items():
            typed = k in ("url", "fade_s", "mix_s", "jingle_every", "jingle_min", "jingle_folder")
            var.trace_add("write", lambda *a, k=k, typed=typed: self._in_moved(k, typed))
        if self.input_s is not None:
            self._sync_vars(v, self.input_s, None)
        return outer

    def _in_moved(self, key, typed):
        if self._ch_syncing:
            return
        self.edited["in_" + key] = time.time()
        if self._in_job:
            self.root.after_cancel(self._in_job)
        self._in_job = self.root.after(TYPE_WAIT if typed else 1, self._in_send)

    def _in_send(self):
        """What differs from the station's source settings goes as --ctl lines."""
        self._in_job = None
        s, v = self.input_s, self.in_vars
        if s is None or self.conn is None:
            return
        out = []
        mode = v["mode"].get()
        if mode == "url":
            url = v["url"].get().strip()
            if url and (s.get("mode") != "url" or url != s.get("url")):
                out.append(f"source url {url}")
        elif mode == "folder":
            path = v["folder"].get()
            if path and (s.get("mode") != "folder" or os.path.normcase(path) != os.path.normcase(s.get("folder") or "")):
                out.append(f'source folder "{path}"')
        elif mode == "line":
            dev = v["input_device"].get()
            if dev and (s.get("mode") != "line" or dev != s.get("input_device")):
                out.append(f'source input "{dev}"')
        for k, cmd in (("shuffle", "shuffle"), ("trim_silence", "trim"), ("loop_out", "loop out"), ("loop_in", "loop in")):
            if v[k].get() != bool(s.get(k)):
                out.append(f"{cmd} " + ("on" if v[k].get() else "off"))
        for on, sec, cmd in (("fade_on", "fade_s", "fade"), ("mix_on", "mix_s", "mix")):
            want = v[on].get()
            try:
                n = int(v[sec].get())
            except ValueError:
                n = None
            if want and n is not None and 1 <= n <= 30 and (not s.get(on) or n != s.get(sec)):
                out.append(f"{cmd} {n}")
            elif want and not s.get(on):
                out.append(f"{cmd} on")
            elif not want and s.get(on):
                out.append(f"{cmd} off")
        n = v["beat_n"].get()
        if v["beat_on"].get() and (not s.get("beat_on") or n != str(s.get("beat_n"))):
            out.append(f"beatmix {n}")
        elif not v["beat_on"].get() and s.get("beat_on"):
            out.append("beatmix off")
        for k, word in (("loop_n", "beats"), ("loop_times", "times")):
            if v[k].get() and v[k].get() != str(s.get(k)):
                out.append(f"loop {word} {v[k].get()}")
        if "jingle_on" in s:  # a station older than the jingles has none of these
            path = v["jingle_folder"].get().strip()
            if path and path != (s.get("jingle_folder") or ""):
                out.append(f'jingles folder "{path}"')
            n = v["jingle_every"].get().strip()
            if n.isdigit() and 1 <= int(n) <= 99 and n != str(s.get("jingle_every")):
                out.append(f"jingles every {n}")
            m = v["jingle_min"].get().strip()
            if "jingle_min" in s and m.isdigit() and 1 <= int(m) <= 240 and m != str(s.get("jingle_min")):
                out.append(f"jingles minutes {m}")
            if v["jingle_order"].get() in rl.JINGLE_ORDERS and v["jingle_order"].get() != s.get("jingle_order"):
                out.append(f"jingles order {v['jingle_order'].get()}")
            if v["jingle_show"].get() != bool(s.get("jingle_show", True)):
                out.append("jingles show " + ("on" if v["jingle_show"].get() else "off"))
            if v["jingle_on"].get() != bool(s.get("jingle_on")):
                out.append("jingles " + ("on" if v["jingle_on"].get() else "off"))  # last: after a new folder
        for line in out:
            self.send(line, quiet=True)

    def _inputs_ask(self):
        self._inputs_tried = True
        self.send("inputs", quiet=True, then=self._inputs_got)

    def _inputs_got(self, lines):
        devs = [l for l in lines if l and l != "no input devices found"]
        cur = self.in_vars["input_device"].get()
        if cur and cur not in devs:
            devs.append(cur)  # the one set, even if unplugged now
        self.inputs = devs
        self.in_dev_cb["values"] = devs

    def _in_switch(self):
        if self.st is None:
            return
        self.send("switch" if self.st["snap"]["on_air"] else "onair", quiet=True, flash=True)

    def _fill_input(self, c):
        self.input_s = c.get("s") or {}
        if not self._inputs_tried:
            self._inputs_ask()  # once, the first time the tab is open
        st = self.st
        folders = (st or {}).get("folders") or []
        if tuple(self.in_folder_cb.cget("values") or ()) != tuple(folders):
            self.in_folder_cb["values"] = folders
        self._sync_vars({k: var for k, var in self.in_vars.items()},
                        {k: val for k, val in self.input_s.items()}, self._in_job or self._held("in_"))
        s = self.input_s
        set_text = {"url": f"stream {s.get('url') or '(none)'}", "folder": f"folder {s.get('folder') or '(none)'}",
                    "line": f"input {s.get('input_device') or '(none)'}"}.get(s.get("mode"), s.get("mode") or "")
        sn = st["snap"] if st else {}
        self.in_info.configure(text=f"Source: {sn.get('source_state', '')}   {sn.get('now_playing', '')}\n"
                                    f"Set on the station: {set_text}   (Switch now puts it on air, listeners stay connected)")
        self.b_in_next.state(["!disabled"] if sn.get("on_air") and st["info"]["folder"] else ["disabled"])
        n = c.get("jingles")
        jt = ("jingle folder on the station" if "jingle_on" not in s or n is None else
              "folder not found" if n < 0 else "no audio files" if n == 0 else f"{n} jingle{'' if n == 1 else 's'}")
        if self.in_jg_info.cget("text") != jt:
            self.in_jg_info.configure(text=jt)

    def _held(self, prefix):
        now = time.time()
        return any(k.startswith(prefix) and now - t < EDIT_HOLD for k, t in self.edited.items())

    # Playlist: the station's list, every action a --ctl line with the track numbers of the order seen here
    PL_SORTS = (
        ("Title A-Z", "name", False), ("Title Z-A", "name", True), None,
        ("BPM low to high", "bpm", False), ("BPM high to low", "bpm", True), None,
        ("Shortest first", "len", False), ("Longest first", "len", True), None,
        ("Most played", "plays", True), ("Least played", "plays", False), None,
        ("Not played yet first", "fresh", False),
        ("Played longest ago first", "last", False), ("Played most recently first", "last", True), None,
        ("Randomize list", "random", False),
    )

    def _tab_playlist(self, nb):
        f = ttk.Frame(nb, padding=6)
        self.pl_iid = {}         # tree row -> index in the station's list
        self.pl_drawn = None     # rows key on screen
        self.pl_air = None       # (on air, mixing) as drawn
        self.pl_words = []
        self._drag = None
        head = ttk.Frame(f)
        head.pack(fill="x", pady=(0, 4))
        self.v_pl_confirm = tk.BooleanVar(value=bool(((self.st or {}).get("s") or {}).get("confirm_play")))
        self.v_pl_confirm.trace_add("write", lambda *a: self._pl_confirm())
        ttk.Checkbutton(head, text="Ask before changing track on air", variable=self.v_pl_confirm).pack(side="right")
        self.pl_info = ttk.Label(head, text="", style="Dim.TLabel")
        self.pl_info.pack(side="left")
        find = ttk.Frame(head)
        find.pack(side="left", padx=(16, 8))
        ttk.Label(find, text="Search").pack(side="left")
        self.v_pl_find = tk.StringVar()
        self.pl_find = ttk.Entry(find, textvariable=self.v_pl_find, width=28)
        self.pl_find.pack(side="left", padx=(6, 4))
        ttk.Button(find, text="✕", width=3, command=lambda: self.v_pl_find.set("")).pack(side="left")
        self.pl_found = ttk.Label(find, text="", style="Dim.TLabel")
        self.pl_found.pack(side="left", padx=8)
        self._pl_find_job = None
        self.v_pl_find.trace_add("write", lambda *a: self._pl_find_later())
        self.pl_find.bind("<Escape>", lambda e: self.v_pl_find.set(""))

        low = ttk.Frame(f)  # packed before the list: a low window squeezes the list, not the buttons
        low.pack(side="bottom", fill="x")
        box = ttk.Frame(f)
        box.pack(fill="both", expand=True)
        t = self.pl_tree = ttk.Treeview(box, columns=("n", "track", "len", "bpm", "gain", "ok", "plays", "last"),
                                        show="headings", height=8, selectmode="extended")
        for c, text, w, anchor in (("n", "#", 50, "e"), ("ok", "Played", 50, "center"), ("plays", "Plays", 45, "e"),
                                   ("last", "Last played", 110, "w"), ("bpm", "BPM", 55, "e"),
                                   ("gain", "Gain dB", 60, "e"), ("len", "Length", 60, "e")):
            t.heading(c, text=text)
            t.column(c, width=w, anchor=anchor, stretch=False)
        t.heading("track", text="Track (drag to move)")
        t.column("track", width=420, anchor="w")
        t.tag_configure("air", foreground=U.LCD, font=U.LCD_BOLD)
        t.tag_configure("mix", foreground=U.AMBER, font=U.LCD_BOLD)
        t.tag_configure("jingle", foreground=U.DIM)
        self.pl_jg_drawn = None
        t.bind("<Control-a>", lambda e: (t.selection_set(t.get_children()), "break")[1])
        side = ttk.Frame(box)
        side.pack(side="right", fill="y", padx=(4, 0))
        for text, step in (("▲", "up"), ("▼", "down")):
            ttk.Button(side, text=text, width=3, command=lambda s=step: self._pl_move(s)).pack(fill="x", pady=(0, 4))
        for text, cmd in (("+ Jingle", self._pl_add_jingle), ("Remove", self._pl_remove), ("Clear", self._pl_clear)):
            ttk.Button(side, text=text, width=10, command=cmd).pack(fill="x", pady=(8 if text == "+ Jingle" else 0, 4))
        U.auto_scrollbars(box, t)
        t.pack(side="left", fill="both", expand=True)
        t.bind("<ButtonPress-1>", self._pl_press)
        t.bind("<B1-Motion>", self._pl_motion)
        t.bind("<ButtonRelease-1>", self._pl_release)
        U.keep_columns(t, self.r, "playlist", self._save, fill="track")  # after the drag bindings
        t.bind("<Double-Button-1>", lambda e: t.identify_region(e.x, e.y) == "cell" and self._pl_play_now(), add="+")
        U.cell_tip(t, "track")
        sort = tuple(s and (s[0], lambda k=s[1], r=s[2]: self._pl_send(f"sort {k}" + (" desc" if r else ""))) for s in
                     self.PL_SORTS)
        play = (("Play now", self._pl_play_now), ("Queue next", lambda: self._pl_send("queue", sel=True)),
                ("Next track now", self._pl_skip), ("Set unplayed", lambda: self._pl_send("unplayed", sel=True)))
        tools = (("Shuffle", lambda: self._pl_send("reshuffle")), ("Sort", sort),
                 ("Detect BPM", lambda: self._pl_send("bpm", sel=True)), ("Rescan", lambda: self._pl_send("rescan")))
        for buttons in (play, tools):
            row = ttk.Frame(low)
            row.pack(fill="x", pady=(6, 0))
            for i, (text, cmd) in enumerate(buttons):
                row.columnconfigure(i, weight=1, uniform="pl")
                if callable(cmd):
                    w = ttk.Button(row, text=text, command=cmd)
                else:
                    w = ttk.Menubutton(row, text=text)
                    menu = tk.Menu(w, tearoff=0)
                    for item in cmd:
                        if item is None:
                            menu.add_separator()
                        else:
                            menu.add_command(label=item[0], command=item[1])
                    w["menu"] = menu
                w.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0))
        self.pl_hint = ttk.Label(low, text="Double click = play now, Queue next = after the track on air. "
                                         "Played = since the station started. Tracks are added on the station.", style="Dim.TLabel")
        self.pl_hint.pack(anchor="w", pady=(6, 0))
        self.pl_ask = ttk.Frame(low)
        btns = ttk.Frame(self.pl_ask)
        btns.pack(side="right")
        self.pl_ask_no = ttk.Button(btns, text="Cancel", command=self._pl_ask_hide)
        self.pl_ask_no.pack(side="right")
        self.pl_ask_yes = ttk.Button(btns, text="Play")
        self.pl_ask_yes.pack(side="right", padx=(0, 4))
        self.pl_ask_text = ttk.Label(self.pl_ask, text="", foreground=U.AMBER)
        self.pl_ask_text.pack(side="left", fill="x", expand=True)
        self._pl_ask_job = None
        if self.pl_data:
            self._pl_draw()
        return f

    def _pl_fmt(self, i, row, air=False):
        name, dur, bpm, gain, now, plays, last = row
        if last:
            fmt = "%H:%M" if time.strftime("%Y%m%d", time.localtime(last)) == time.strftime("%Y%m%d") else "%d/%m/%y %H:%M"
            last = time.strftime(fmt, time.localtime(last))
        length = (f"{dur // 60}:{dur % 60:02d}" if dur < 3600 else U.hms(dur)) if dur else ""
        return ("▶" if air else i + 1, name, length, bpm, gain, "✓" if now else "", plays or "", last or "")

    def _fill_pl(self, c):
        if c.get("none"):
            self.pl_meta, self.pl_data = None, None
            if self.pl_drawn is not None:
                self.pl_tree.delete(*self.pl_tree.get_children())
                self.pl_iid, self.pl_drawn, self.pl_air = {}, None, None
            self.pl_info.configure(text="No folder set on the station: choose one in Input")
            return
        if isinstance(c.get("rows"), list):
            self.pl_data = c["rows"]
        if isinstance(c.get("jingles"), list) and c["jingles"] != self.pl_jg:
            self.pl_jg = c["jingles"]
        self.pl_meta = c
        if self.pl_data is None:
            return
        if c.get("patch") and self.pl_drawn is not None:
            air = (self.pl_air or (-1,))[0]
            for i, row in c["patch"]:  # analysis results: only those rows change
                if 0 <= i < len(self.pl_data):
                    self.pl_data[i] = row
                    if f"t{i}" in self.pl_iid and self._drag is None:
                        self.pl_tree.item(f"t{i}", values=self._pl_fmt(i, row, i == air))
            self.pl_drawn = c["key"]
        if (self.pl_drawn != c["key"] or self.pl_jg_drawn is not self.pl_jg) and self._drag is None:
            self._pl_draw()
        self._pl_marks()
        n = c.get("n", len(self.pl_data))
        nf = c.get("folders") or 0
        text = (f"{n} tracks in {nf} folder{'' if nf == 1 else 's'}" if c.get("scanned") else "scanning...") + \
            f"  ({'on air' if c.get('on') else 'not on air'})" + \
            (f"   BPM: {c['bpm_left']} to analyse" if c.get("bpm_left") else "")
        if self.pl_info.cget("text") != text:
            self.pl_info.configure(text=text)
        s = (self.st or {}).get("s") or {}
        if "confirm_play" in s and time.time() - self.edited.get("confirm_play", 0) > EDIT_HOLD \
                and self.v_pl_confirm.get() != bool(s["confirm_play"]):
            self._ch_syncing = True
            self.v_pl_confirm.set(bool(s["confirm_play"]))
            self._ch_syncing = False

    def _pl_draw(self):
        """Whole list again: new rows from the station or a new search."""
        t, rows, meta = self.pl_tree, self.pl_data, self.pl_meta or {}
        keep = {rows[self.pl_iid[i]][0] for i in t.selection() if i in self.pl_iid and self.pl_iid[i] < len(rows)} \
            if self.pl_drawn is not None and self._pl_rows_before else set()
        top = t.yview()[0]
        t.delete(*t.get_children())
        self.pl_iid, sel = {}, []
        words = self.pl_words
        jat = {}
        for k, slot in enumerate(self.pl_jg if not words else ()):  # a search shows tracks only
            if isinstance(slot, list) and len(slot) == 3:
                jat.setdefault(slot[0], []).append((k, slot))

        def jingle_rows(after):
            for k, (_, name, on) in jat.get(after, ()):
                t.insert("", "end", iid=f"j{k}", values=("▶" if on else "♪", f"♪ {name}") + ("",) * 6,
                         tags=("air",) if on else ("jingle",))
        jingle_rows(-1)
        for i, row in enumerate(rows):
            if words and not all(w in row[0].lower() for w in words):
                continue
            iid = f"t{i}"
            self.pl_iid[iid] = i
            t.insert("", "end", iid=iid, values=self._pl_fmt(i, row))
            if row[0] in keep:
                sel.append(iid)
            jingle_rows(i)
        if sel:
            t.selection_set(sel)
        t.yview_moveto(top)
        self.pl_jg_drawn = self.pl_jg
        self._pl_rows_before = rows
        self.pl_drawn, self.pl_air = meta.get("key"), None
        self.pl_found.configure(text=f"{len(self.pl_iid)} of {len(rows)} tracks" if words else "")

    def _pl_marks(self):
        """Track on air and the ones mixing: only their rows change."""
        meta, rows, t = self.pl_meta or {}, self.pl_data or [], self.pl_tree
        air, mixing = meta.get("air", -1), frozenset(meta.get("mixing") or ())
        state = (air, mixing)
        if state == self.pl_air:
            return
        old_air, old_mix = self.pl_air or (-1, frozenset())
        for i in {old_air, air} | old_mix | mixing:
            iid = f"t{i}"
            if 0 <= i < len(rows) and iid in self.pl_iid:
                tag = ("mix",) if i in mixing else ("air",) if i == air else ()
                t.item(iid, values=self._pl_fmt(i, rows[i], i == air), tags=tag)
                if i == air and air != old_air and not self.pl_words:
                    t.see(iid)
        self.pl_air = state

    def _pl_find_later(self):
        if self._pl_find_job:
            self.root.after_cancel(self._pl_find_job)
        self._pl_find_job = self.root.after(250, self._pl_find_now)

    def _pl_find_now(self):
        self._pl_find_job = None
        words = self.v_pl_find.get().lower().split()
        if words == self.pl_words:
            return
        self.pl_words = words
        if self.pl_data is not None:
            self._pl_draw()
            self._pl_marks()

    def _pl_nums(self):
        return sorted(self.pl_iid[i] + 1 for i in self.pl_tree.selection() if i in self.pl_iid)

    def _pl_send(self, cmd, sel=False):
        """A playlist command; with sel the selected tracks by number, valid only for the order seen here."""
        meta = self.pl_meta
        if meta is None:
            return
        if sel:
            nums = self._pl_nums()
            if not nums:
                self.flash = ("Select tracks first", time.time() + 3)
                return
            self.send(f"{cmd} {','.join(map(str, nums))}", quiet=True, flash=True, order=meta.get("order"))
        else:
            self.send(cmd, quiet=True, flash=True)

    def _pl_confirm(self):
        if self._ch_syncing:
            return
        self.edited["confirm_play"] = time.time()
        self.send("confirm " + ("on" if self.v_pl_confirm.get() else "off"), quiet=True)

    def _pl_move(self, step):
        if self.pl_words:
            self.pl_found.configure(text="Clear the search to move tracks")
            return
        nums = self._pl_nums()
        if nums and self.pl_meta:
            self.send(f"move {','.join(map(str, nums))} {step}", quiet=True, order=self.pl_meta.get("order"))

    def _pl_add_jingle(self):
        nums = self._pl_nums()
        if not nums:
            self._pl_ask_show("Select a track, then press + Jingle again: the jingle goes after it.")
            return
        if self.pl_meta is not None:
            self.send(f"jingles add {nums[-1]}", quiet=True, flash=True, order=self.pl_meta.get("order"))

    def _pl_remove(self):
        jrows = [self.pl_jg[int(i[1:])] for i in self.pl_tree.selection()
                 if i.startswith("j") and int(i[1:]) < len(self.pl_jg)]
        if jrows and self.pl_meta is not None:
            for after, _, _ in jrows:
                self.send(f"jingles remove {after + 1}", quiet=True, flash=True, order=self.pl_meta.get("order"))
            if not self._pl_nums():
                return
        self._pl_send("remove", sel=True)

    def _pl_clear(self):
        if self.pl_data:
            self._pl_ask_show("Clear the whole list? Files stay on disk, adding the folder on the station brings "
                              "them back.", lambda: (self._pl_ask_hide(), self._pl_send("clear yes")), "Clear")

    def _pl_play_now(self):
        nums, st = self._pl_nums(), self.st
        if not nums or st is None or self.pl_data is None:
            return
        n = nums[0]
        name = self.pl_data[n - 1][0]
        on = st["snap"]["on_air"]
        if on and not st["info"]["folder"]:
            return self._pl_ask_show("On air with a stream or line input: switch to the folder in Input first")
        go = lambda: (self._pl_ask_hide(), self.send(f"play {n}", quiet=True, flash=True,
                                                     order=self.pl_meta.get("order")))
        if not on:  # always asked: going on air by mistake is worse
            self._pl_ask_show(f"The station is off air. Start streaming with {name} ?", go, "Go on air")
        elif self.v_pl_confirm.get():
            self._pl_ask_show(f"Play now on air: {name} ?", go)
        else:
            go()

    def _pl_skip(self):
        st = self.st
        if not (st and st["snap"]["on_air"] and st["info"]["folder"]):
            return
        go = lambda: (self._pl_ask_hide(), self.send("next", quiet=True))
        if self.v_pl_confirm.get():
            self._pl_ask_show("Skip to the next track on air ?", go)
        else:
            go()

    def _pl_press(self, ev):
        row = self.pl_tree.identify_row(ev.y)
        cell = self.pl_tree.identify_region(ev.x, ev.y) == "cell"  # not a heading or a column edge
        self._drag = None if self.pl_words or not cell or row not in self.pl_iid else row  # jingle rows stay put
        self._dragged = False

    def _pl_motion(self, ev):
        if not self._drag:
            return
        target = self.pl_tree.identify_row(ev.y)
        if target and target != self._drag:
            self.pl_tree.move(self._drag, "", self.pl_tree.index(target))
            self._dragged = True

    def _pl_release(self, ev):
        drag, self._drag = self._drag, None
        if drag and self._dragged and drag in self.pl_iid and self.pl_meta:
            kids = self.pl_tree.get_children()
            pos = sum(1 for i in kids[:kids.index(drag)] if i in self.pl_iid) + 1  # tracks only, not jingle rows
            self.pl_tree.selection_set(drag)
            self.send(f"move {self.pl_iid[drag] + 1} to {pos}", quiet=True, order=self.pl_meta.get("order"))

    def _pl_ask_show(self, text, on_yes=None, yes="Play"):
        self.pl_ask_text.configure(text=text)
        if on_yes:
            self.pl_ask_yes.configure(command=on_yes, text=yes)
            self.pl_ask_yes.pack(side="right", padx=(0, 4))
            self.pl_ask_no.configure(text="Cancel")
        else:
            self.pl_ask_yes.pack_forget()
            self.pl_ask_no.configure(text="OK")
        self.pl_ask.pack(fill="x", pady=(6, 0), before=self.pl_hint)
        if self._pl_ask_job:
            self.root.after_cancel(self._pl_ask_job)
        self._pl_ask_job = self.root.after(15000, self._pl_ask_hide)

    def _pl_ask_hide(self):
        if self._pl_ask_job:
            self.root.after_cancel(self._pl_ask_job)
            self._pl_ask_job = None
        self.pl_ask.pack_forget()

    # Settings: the station's own settings tab, identity shown only (export, import, new: on the station)
    def _tab_settings(self, nb):
        f = ttk.Frame(nb, padding=10)
        v = self.set_vars = {
            "name": tk.StringVar(), "slots": tk.StringVar(), "show_name": tk.StringVar(), "frame_ms": tk.StringVar(),
            "announce_on_start": tk.BooleanVar(), "auto_start": tk.BooleanVar(), "announce_every_min": tk.StringVar(),
            "phone_60": tk.BooleanVar(), "monitor_device": tk.StringVar(), "lxmf_on": tk.BooleanVar(),
            "lxmf_every_h": tk.StringVar(), "lxmf_admin": tk.BooleanVar()}
        ttk.Label(f, text="Station name").grid(row=0, column=0, sticky="w")
        row = ttk.Frame(f)
        row.grid(row=0, column=1, columnspan=2, sticky="w", pady=2)
        ttk.Entry(row, textvariable=v["name"], width=36).pack(side="left")
        ttk.Label(row, text="Listener slots").pack(side="left", padx=(16, 4))
        ttk.Spinbox(row, from_=0, to=99, increment=1, width=4, textvariable=v["slots"]).pack(side="left")
        ttk.Label(row, text="0 = no limit; when full new callers get BUSY", style="Dim.TLabel").pack(side="left", padx=4)
        ttk.Label(f, text="Transmission name").grid(row=1, column=0, sticky="w")
        row = ttk.Frame(f)
        row.grid(row=1, column=1, columnspan=2, sticky="w", pady=2)
        ttk.Entry(row, textvariable=v["show_name"], width=36).pack(side="left")
        ttk.Button(row, text="Off", width=5, command=lambda: v["show_name"].set("")).pack(side="left", padx=(6, 0))
        ttk.Label(row, text='show or playlist, live: "NAME | track"; empty = off', style="Dim.TLabel").pack(
            side="left", padx=8)
        ttk.Label(f, text="Quality").grid(row=2, column=0, sticky="w", pady=(6, 0))
        row = ttk.Frame(f)  # one row: the window has the display above the tabs
        row.grid(row=2, column=1, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Radiobutton(row, text="Steady: 120 ms packets, up to 28 kbit/s (slow paths)",
                        variable=v["frame_ms"], value="120").pack(side="left")
        ttk.Radiobutton(row, text="High: 60 ms packets, up to 56 kbit/s (smooth path)",
                        variable=v["frame_ms"], value="60").pack(side="left", padx=(16, 0))
        ttk.Label(f, text="Announce").grid(row=4, column=0, sticky="w", pady=(6, 0))
        ttk.Checkbutton(f, text="when going on air", variable=v["announce_on_start"]).grid(
            row=4, column=1, sticky="w", pady=(6, 0))
        ttk.Checkbutton(f, text="Go on air when the program starts", variable=v["auto_start"]).grid(
            row=4, column=2, sticky="w", pady=(6, 0))
        row = ttk.Frame(f)
        row.grid(row=5, column=1, columnspan=2, sticky="w")
        ttk.Label(row, text="every").pack(side="left")
        ttk.Spinbox(row, values=(0, 20, 30, 45, 60, 90, 120, 180, 240, 360, 720), width=5,
                    textvariable=v["announce_every_min"]).pack(side="left", padx=4)
        ttk.Label(row, text=f"minutes (0 = off, min {rl.ANNOUNCE_MIN_EVERY}; "
                            f"at most one announce every {rl.ANNOUNCE_MIN_GAP // 60} min)").pack(side="left")
        self.set_ann = ttk.Label(f, text="", style="Dim.TLabel")
        self.set_ann.grid(row=4, column=3, sticky="w", padx=(24, 0), pady=(6, 0))
        ttk.Label(f, text="Identity").grid(row=7, column=0, sticky="nw", pady=(6, 0))
        self.set_ids = {}
        for i, (key, lbl) in enumerate((("cid", "Call ID (dial this)"), ("dest", "LXST destination"),
                                        ("lxmf", "LXMF address"), ("node", "NomadNet node"))):
            ttk.Label(f, text=lbl, style="Dim.TLabel").grid(row=7 + i, column=1, sticky="w", pady=(6 if i == 0 else 2, 0))
            e = ttk.Entry(f, width=36)
            e.state(["readonly"])
            e.configure(cursor="hand2")
            e.bind("<Button-1>", lambda ev, k=key, l=lbl: self.copied(l.split(" (")[0], self.set_idv.get(k, "")))
            e.grid(row=7 + i, column=2, sticky="w", pady=(6 if i == 0 else 2, 0))
            self.set_ids[key] = e
        f.columnconfigure(3, weight=1)
        ttk.Label(f, text="Export, import and a new identity: on the station only (the private key never travels)",
                  style="Dim.TLabel").grid(row=11, column=1, columnspan=3, sticky="w", pady=(2, 0))
        rt = ttk.Frame(f)  # beside the addresses: the window has the display above the tabs
        rt.grid(row=7, column=3, rowspan=6, sticky="nw", padx=(24, 0), pady=(6, 0))
        ttk.Checkbutton(rt, text="Phones always get 60 ms packets", variable=v["phone_60"]).pack(anchor="w")
        row = ttk.Frame(rt)
        row.pack(anchor="w", pady=(6, 0))
        ttk.Label(row, text="Monitor").pack(side="left")
        self.set_mon_cb = ttk.Combobox(row, textvariable=v["monitor_device"], width=26, state="readonly",
                                       values=["Default"] + self.outputs)
        self.set_mon_cb.pack(side="left", padx=(6, 0))
        ttk.Label(rt, text="headphones on the station: MON on the display", style="Dim.TLabel").pack(anchor="w")
        ttk.Checkbutton(rt, text="LXMF autoresponder + on-air messages", variable=v["lxmf_on"]).pack(
            anchor="w", pady=(6, 0))
        row = ttk.Frame(rt)
        row.pack(anchor="w")
        ttk.Label(row, text="announce its address every").pack(side="left")
        ttk.Spinbox(row, values=(1, 2, 3, 4, 6, 8, 12, 24), width=4, textvariable=v["lxmf_every_h"]).pack(
            side="left", padx=4)
        ttk.Label(row, text="hours").pack(side="left")
        ttk.Checkbutton(rt, text="Admin commands by message", variable=v["lxmf_admin"]).pack(anchor="w")
        self.set_shut = ttk.Label(f, text="", style="Dim.TLabel")
        self.set_shut.grid(row=12, column=1, columnspan=2, sticky="w", pady=(2, 0))
        for k, var in v.items():
            typed = k in ("name", "show_name", "slots", "announce_every_min", "lxmf_every_h")
            var.trace_add("write", lambda *a, k=k, typed=typed: self._set_moved(k, typed))
        if self.set_s is not None:
            self._fill_set({"s": self.set_s, "ids": self.set_idv})
        return f

    def _set_moved(self, key, typed):
        if self._ch_syncing:
            return
        self.edited["set_" + key] = time.time()
        if self._set_job:
            self.root.after_cancel(self._set_job)
        self._set_job = self.root.after(TYPE_WAIT if typed else 1, self._set_send)

    def _set_send(self):
        """What differs from the station's settings goes as --ctl lines."""
        self._set_job = None
        s, v = self.set_s, self.set_vars
        if s is None or self.conn is None:
            return
        out = []
        name = v["name"].get().strip()
        if name and name != s.get("name"):
            out.append(f"name {name}")
        show = v["show_name"].get().strip()
        if show != (s.get("show_name") or ""):
            out.append(f"show {show}" if show else "show off")
        for k, cmd, lo in (("slots", "slots", 0), ("announce_every_min", "announce every", 0),
                           ("lxmf_every_h", "lxmf every", rl.LXMF_MIN_EVERY_H)):
            try:
                n = int(v[k].get())
            except ValueError:
                continue
            if n >= lo and n != s.get(k):
                out.append(f"{cmd} {n}")
        if v["frame_ms"].get() and v["frame_ms"].get() != str(s.get("frame_ms")):
            out.append("quality " + ("steady" if v["frame_ms"].get() == "120" else "high"))
        for k, cmd in (("announce_on_start", "announce start"), ("auto_start", "autostart"), ("phone_60", "phone60"),
                       ("lxmf_on", "lxmf"), ("lxmf_admin", "lxmf admin")):
            if v[k].get() != bool(s.get(k)):
                out.append(f"{cmd} " + ("on" if v[k].get() else "off"))
        dev = v["monitor_device"].get()
        if dev and ("" if dev == "Default" else dev) != (s.get("monitor_device") or ""):
            out.append("monitor device " + ("default" if dev == "Default" else dev))
        for line in out:
            self.send(line, quiet=True)

    def _outputs_got(self, lines):
        self.outputs = [l for l in lines if l and l != "no output devices found"]
        self.set_mon_cb["values"] = ["Default"] + self.outputs

    def _fill_set(self, c):
        self.set_s, self.set_idv = c.get("s") or {}, c.get("ids") or {}
        if not self._outputs_tried:
            self._outputs_tried = True
            self.send("outputs", quiet=True, then=self._outputs_got)
        vals = dict(self.set_s)
        vals["monitor_device"] = vals.get("monitor_device") or "Default"
        self._sync_vars(self.set_vars, vals, self._set_job or self._held("set_"))
        for k, e in self.set_ids.items():
            val = self.set_idv.get(k, "")
            if e.get() != val:
                e.state(["!readonly"])
                e.delete(0, "end")
                e.insert(0, val)
                e.state(["readonly"])
        sn = (self.st or {}).get("snap") or {}
        na = sn.get("next_announce")
        self.set_ann.configure(text=f"next announce in {U.hms(max(0, na))}" if na is not None else "")
        self.set_shut.configure(text="The remote control window can shut the station down: " +
                                ("yes" if self.set_s.get("remote_shutdown") else "no") + " (changed on the station only)")

    # Stats: the station's statistics, most played, top listeners
    def _tab_stats(self, nb):
        f = ttk.Frame(nb, padding=6)
        self.st_tree = ttk.Treeview(f, columns=("what", "run", "all"), show="headings", height=12)
        for c, t, w, a in (("what", "", 190, "w"), ("run", "This run", 140, "e"), ("all", "All time", 190, "e")):
            self.st_tree.heading(c, text=t)
            self.st_tree.column(c, width=w, anchor=a, stretch=c == "what")
        sb = ttk.Scrollbar(f, orient="vertical", command=self.st_tree.yview)
        self.st_tree.configure(yscrollcommand=sb.set)
        self.st_tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        right = ttk.Frame(f)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        row = ttk.Frame(right)
        row.pack(side="bottom", fill="x", pady=(4, 0))
        self.st_clear = ttk.Button(row, text="Clear most played", width=22, command=self._stats_clear_top)
        self.st_clear.pack(side="left")
        self._st_clear_job = None
        fbox, self.st_fans = U.tree_box(right, columns=("t", "name"), show="headings", height=4)
        self.st_fans.heading("t", text="Listened")
        self.st_fans.heading("name", text="Top listeners")
        self.st_fans.column("t", width=80, anchor="e", stretch=False)
        self.st_fans.column("name", width=190, anchor="w")
        U.keep_columns(self.st_fans, self.r, "fans", self._save, "name")
        fbox.pack(side="bottom", fill="both", expand=True, pady=(6, 0))
        top = ttk.Frame(right)
        top.pack(side="top", fill="both", expand=True)
        self.st_top = ttk.Treeview(top, columns=("n", "name"), show="headings", height=5)
        self.st_top.heading("n", text="Plays")
        self.st_top.heading("name", text="Most played")
        self.st_top.column("n", width=50, anchor="e", stretch=False)
        self.st_top.column("name", width=220, anchor="w")
        U.keep_columns(self.st_tree, self.r, "stats", self._save, "what")
        U.keep_columns(self.st_top, self.r, "top", self._save, "name")
        sb2 = ttk.Scrollbar(top, orient="vertical", command=self.st_top.yview)
        self.st_top.configure(yscrollcommand=sb2.set)
        sb2.pack(side="right", fill="y")
        self.st_top.pack(side="left", fill="both", expand=True)
        self.st_shown = {}
        if self.stats_c is not None:
            self._fill_stats(self.stats_c, redraw=True)
        return f

    def _fill_stats(self, c, redraw=False):
        if redraw:
            c = dict(self.stats_c or {}, rows=c.get("rows") or [])
        self.stats_c = dict(self.stats_c or {}, **c)
        for i, vals in enumerate(c.get("rows") or ()):
            iid, vals = f"r{i}", tuple(vals)
            if self.st_shown.get(iid) != vals:
                if iid in self.st_shown:
                    self.st_tree.item(iid, values=vals)
                else:
                    self.st_tree.insert("", "end", iid=iid, values=vals)
                self.st_shown[iid] = vals
        if "top" in c or redraw:
            self.st_top.delete(*self.st_top.get_children())
            for n, name in self.stats_c.get("top") or ():
                self.st_top.insert("", "end", values=(n, name))
            self.st_fans.delete(*self.st_fans.get_children())
            for t, name in self.stats_c.get("fans") or ():
                self.st_fans.insert("", "end", values=(t, name))

    def _stats_clear_top(self):
        """Two clicks: the first asks, the second (within 15 s, like the station) clears."""
        if self._st_clear_job is None:
            self.st_clear.configure(text="Click again to clear")
            self.flash = ("Click again within 15 s: most played starts from zero, on the station and its page",
                          time.time() + 15)
            self._st_clear_job = self.root.after(15000, self._stats_clear_reset)
            return
        self.root.after_cancel(self._st_clear_job)
        self._stats_clear_reset()
        self.send("stats clear top", quiet=True, flash=True)

    def _stats_clear_reset(self):
        self._st_clear_job = None
        self.st_clear.configure(text="Clear most played")

    # NomadNet: the station page settings; Edit page by hand and the file path stay on the station
    def _tab_page(self, nb):
        import station_page as sp
        f = ttk.Frame(nb, padding=10)
        f.columnconfigure(1, weight=1)
        v = self.pg_vars = {
            "page_node": tk.BooleanVar(), "page_name": tk.StringVar(), "page_announce_min": tk.StringVar(),
            "page_file_on": tk.BooleanVar(), "page_colors": tk.StringVar(), "page_stats": tk.BooleanVar(),
            "page_top": tk.BooleanVar(), "page_chat": tk.BooleanVar(), "page_center_all": tk.BooleanVar()}
        ttk.Checkbutton(f, text="Serve the station page as a NomadNet node", variable=v["page_node"]).grid(
            row=0, column=0, columnspan=2, sticky="w")
        row = ttk.Frame(f)
        row.grid(row=1, column=0, columnspan=3, sticky="w", padx=(22, 0))
        ttk.Label(row, text="Node address", style="Dim.TLabel").pack(side="left")
        self.pg_node_e = ttk.Entry(row, width=36)
        self.pg_node_e.state(["readonly"])
        self.pg_node_e.configure(cursor="hand2")
        self.pg_node_e.bind("<Button-1>", lambda ev: self.copied("node address", self.pg_node_e.get()))
        self.pg_node_e.pack(side="left", padx=6)
        self.pg_served = ttk.Label(row, text="", style="Dim.TLabel")
        self.pg_served.pack(side="left")
        row = ttk.Frame(f)
        row.grid(row=2, column=0, columnspan=3, sticky="w", padx=(22, 0), pady=(2, 0))
        ttk.Label(row, text="Node name", style="Dim.TLabel").pack(side="left")
        ttk.Entry(row, textvariable=v["page_name"], width=36).pack(side="left", padx=(16, 6))
        ttk.Label(row, text="empty = the station name in capitals", style="Dim.TLabel").pack(side="left")
        row = ttk.Frame(f)
        row.grid(row=3, column=0, columnspan=3, sticky="w", padx=(22, 0), pady=(2, 0))
        ttk.Label(row, text="Announce every", style="Dim.TLabel").pack(side="left")
        ttk.Spinbox(row, values=(60, 120, 180, 240, 360, 480, 720, 1440), width=5,
                    textvariable=v["page_announce_min"]).pack(side="left", padx=4)
        ttk.Label(row, text=f"min (min {sp.ANNOUNCE_MIN}), on air or not", style="Dim.TLabel").pack(side="left")
        row = ttk.Frame(f)
        row.grid(row=4, column=0, columnspan=3, sticky="we", pady=(8, 0))
        ttk.Checkbutton(row, text="Also write it to a file every minute", variable=v["page_file_on"]).pack(side="left")
        self.pg_file = ttk.Label(row, text="", style="Dim.TLabel")
        self.pg_file.pack(side="left", padx=6)
        row = ttk.Frame(f)
        row.grid(row=5, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Label(row, text="Colours").pack(side="left")
        ttk.Combobox(row, textvariable=v["page_colors"], values=list(sp.PALETTES), width=10, state="readonly").pack(
            side="left", padx=6)
        ttk.Checkbutton(row, text="Show the station stats", variable=v["page_stats"]).pack(side="left", padx=(12, 0))
        ttk.Checkbutton(row, text="Most played", variable=v["page_top"]).pack(side="left", padx=(8, 0))
        ttk.Checkbutton(row, text="RRC chat", variable=v["page_chat"]).pack(side="left", padx=(8, 0))
        ttk.Checkbutton(row, text="Centre the whole page", variable=v["page_center_all"]).pack(side="left", padx=(8, 0))
        self.pg_mode = ttk.Label(row, text="", style="Dim.TLabel")
        self.pg_mode.pack(side="left", padx=(16, 0))
        ttk.Label(f, text="About the station").grid(row=6, column=0, sticky="nw", pady=(8, 0))
        self.pg_about = tk.Text(f, bg=U.LCD_BG, fg=U.LCD, insertbackground=U.LCD, font=U.LCD_FONT, relief="flat",
                                wrap="word", height=3, undo=True)
        self.pg_about.grid(row=7, column=0, columnspan=3, sticky="we")
        self.pg_about.bind("<<Modified>>", self._pg_about_typed)
        self._pg_about_job = None
        ttk.Label(f, text="Interfaces on the page (one hop to the station)").grid(
            row=8, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.pg_ifaces = ttk.Frame(f)
        self.pg_ifaces.grid(row=9, column=0, columnspan=3, sticky="we")
        self.pg_if_shown = None
        row = ttk.Frame(f)
        row.grid(row=10, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Button(row, text="Preview", command=lambda: self.send("page show", quiet=True, then=self._pg_preview)).pack(
            side="left")
        self.pg_auto_btn = ttk.Button(row, text="Use the automatic page", command=lambda: self.send("page auto", quiet=True,
                                                                                                    flash=True))
        self.pg_auto_btn.pack(side="left", padx=6)
        ttk.Label(row, text="Edit page by hand and the file path: on the station", style="Dim.TLabel").pack(
            side="left", padx=6)
        for k, var in v.items():
            typed = k in ("page_name", "page_announce_min")
            var.trace_add("write", lambda *a, k=k, typed=typed: self._pg_moved(k, typed))
        if self.page_c is not None:
            self._fill_page(self.page_c)
        return f

    def _pg_moved(self, key, typed):
        if self._ch_syncing:
            return
        self.edited["pg_" + key] = time.time()
        if self._pg_job:
            self.root.after_cancel(self._pg_job)
        self._pg_job = self.root.after(TYPE_WAIT if typed else 1, self._pg_send)

    def _pg_send(self):
        self._pg_job = None
        c, v = self.page_c, self.pg_vars
        if c is None or self.conn is None:
            return
        s, out = c["s"], []
        if v["page_node"].get() != bool(s.get("page_node")):
            out.append("page " + ("on" if v["page_node"].get() else "off"))
        name = v["page_name"].get().strip()
        if name != (s.get("page_name") or ""):
            out.append(f"page name {name}" if name else "page name default")
        try:
            m = int(v["page_announce_min"].get())
            if m != s.get("page_announce_min"):
                out.append(f"page announce {m}")
        except ValueError:
            pass
        if v["page_file_on"].get() != bool(s.get("page_file_on")):
            out.append("page file " + ("on" if v["page_file_on"].get() else "off"))
        if v["page_colors"].get() and v["page_colors"].get() != s.get("page_colors"):
            out.append(f"page colors {v['page_colors'].get()}")
        for k, word in (("page_stats", "stats"), ("page_top", "top"), ("page_chat", "chat")):
            if v[k].get() != bool(s.get(k, k == "page_chat")):
                out.append(f"page {word} " + ("on" if v[k].get() else "off"))
        if v["page_center_all"].get() != bool(s.get("page_center_all")):
            out.append("page center " + ("all" if v["page_center_all"].get() else "header"))
        want = s.get("page_ifaces") or {}
        for name, (show, host) in getattr(self, "pg_if_vars", {}).items():
            cur = want.get(name) or {}
            h = host.get().strip()
            if show.get() != bool(cur.get("show")) or (h and h != cur.get("host", "")):
                out.append(f'page iface "{name}" ' + ("on" if show.get() else "off") + (f" {h}" if h else ""))
        for line in out:
            self.send(line, quiet=True)

    def _pg_about_typed(self, ev=None):
        if not self.pg_about.edit_modified():
            return
        self.pg_about.edit_modified(False)
        if self._ch_syncing:
            return
        self.edited["pg_about"] = time.time()
        if self._pg_about_job:
            self.root.after_cancel(self._pg_about_job)
        self._pg_about_job = self.root.after(TYPE_WAIT, self._pg_about_send)

    def _pg_about_send(self):
        self._pg_about_job = None
        text = self.pg_about.get("1.0", "end-1c").strip()[:2000]
        if self.page_c is not None and text != (self.page_c["s"].get("page_about") or ""):
            self.send("page text " + (text.replace("\n", "\\n") if text else "clear"), quiet=True)

    def _pg_iface_rows(self, ifaces, want):
        names = tuple(i["name"] for i in ifaces)
        if names == self.pg_if_shown:
            return
        self.pg_if_shown = names
        for w in self.pg_ifaces.winfo_children():
            w.destroy()
        self.pg_if_vars = {}
        if not ifaces:
            ttk.Label(self.pg_ifaces, text="No TCP or RNode interface in the station's RNS config.",
                      style="Dim.TLabel").pack(anchor="w")
            return
        for i in ifaces:
            w = want.get(i["name"]) or {}
            show, host = tk.BooleanVar(value=bool(w.get("show"))), tk.StringVar(value=w.get("host", ""))
            row = ttk.Frame(self.pg_ifaces)
            row.pack(fill="x", pady=1)
            ttk.Checkbutton(row, text=i["name"], variable=show, width=24).pack(side="left")
            ttk.Label(row, text=i["detail"], style="Dim.TLabel", width=40).pack(side="left")
            ttk.Label(row, text={"TCP": "public address", "Client": "other address"}.get(i["kind"], "note"),
                      style="Dim.TLabel").pack(side="left")
            ttk.Entry(row, textvariable=host, width=24).pack(side="left", padx=4)
            self.pg_if_vars[i["name"]] = (show, host)
            show.trace_add("write", lambda *a, n=i["name"]: self._pg_moved("if_" + n, False))
            host.trace_add("write", lambda *a, n=i["name"]: self._pg_moved("if_" + n, True))

    def _fill_page(self, c):
        self.page_c = c
        s = c.get("s") or {}
        held = self._pg_job or self._held("pg_")
        vals = dict(s)
        vals["page_chat"] = s.get("page_chat", True)
        self._sync_vars(self.pg_vars, vals, held)
        self._pg_iface_rows(c.get("ifaces") or [], s.get("page_ifaces") or {})
        if not held:
            want = s.get("page_ifaces") or {}
            self._ch_syncing = True
            for name, (show, host) in getattr(self, "pg_if_vars", {}).items():
                cur = want.get(name) or {}
                if show.get() != bool(cur.get("show")):
                    show.set(bool(cur.get("show")))
                if host.get() != cur.get("host", ""):
                    host.set(cur.get("host", ""))
            about = s.get("page_about") or ""
            if self.pg_about.get("1.0", "end-1c").strip() != about and self.root.focus_get() is not self.pg_about \
                    and not self._pg_about_job:
                self.pg_about.delete("1.0", "end")
                self.pg_about.insert("1.0", about)
                self.pg_about.edit_modified(False)
            self._ch_syncing = False
        node = c.get("node") or ""
        if self.pg_node_e.get() != node:
            self.pg_node_e.state(["!readonly"])
            self.pg_node_e.delete(0, "end")
            self.pg_node_e.insert(0, node)
            self.pg_node_e.state(["readonly"])
        vis = c.get("visits") or (0, 0)
        info = (f"visits today {vis[0]}, total {vis[1]}" + (f"   {c['stamp']}" if c.get("stamp") else ""))
        if self.pg_served.cget("text") != info:
            self.pg_served.configure(text=info)
        ftxt = (s.get("page_file") or "(no path set on the station)") + \
            (f"  (error: {c['file_error']})" if c.get("file_error") else "")
        if self.pg_file.cget("text") != ftxt:
            self.pg_file.configure(text=ftxt)
        custom = bool(s.get("page_custom") and c.get("has_custom"))
        self.pg_mode.configure(text="Page: edited by hand" if custom else "Page: automatic")
        self.pg_auto_btn.state(["!disabled"] if custom else ["disabled"])

    def _pg_preview(self, lines):
        top = tk.Toplevel(self.root)
        top.title("NomadNet page preview (from the station)")
        top.configure(bg="#000000")
        t = tk.Text(top, bg="#000000", fg="#dddddd", font=("Consolas", 10) if os.name == "nt" else ("DejaVu Sans Mono", 10),
                    relief="flat", width=90, height=40, wrap="none", padx=10, pady=8)
        t.pack(fill="both", expand=True)
        U.micron_to_text(t, "\n".join(lines), width=88)
        t.configure(state="disabled")
        self.pg_preview_win = top

    # Replies: the station's texts, edited here, Save sends "reply KEY TEXT" for the changed ones
    def _tab_replies(self, nb):
        import station_lxmf as sl
        f = ttk.Frame(nb, padding=6)
        left = ttk.Frame(f)
        left.pack(side="left", fill="y")
        self.rep_list = tk.Listbox(left, width=33, height=11, bg=U.LCD_BG, fg=U.LCD, selectbackground=U.EDGE,
                                   font=U.LCD_FONT, relief="flat", activestyle="none", exportselection=False)
        rsb = ttk.Scrollbar(left, command=self.rep_list.yview)
        self.rep_list.configure(yscrollcommand=rsb.set)
        rsb.pack(side="right", fill="y")
        self.rep_list.pack(fill="y", expand=True)
        self.rep_list.bind("<<ListboxSelect>>", lambda ev: self._rep_pick())
        right = ttk.Frame(f)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        row = ttk.Frame(right)  # first: a low window squeezes the text, not the buttons
        row.pack(side="bottom", fill="x", pady=(4, 0))
        ttk.Button(row, text="Save", command=self._rep_save).pack(side="left")
        ttk.Button(row, text="Default", command=self._rep_default).pack(side="left", padx=6)
        self.rep_state = tk.Label(row, text="", bg=U.BG, fg=U.DIM, font=U.UI_FONT, anchor="w")
        self.rep_state.pack(side="left", padx=6)
        self.rep_ph = tk.Label(right, text="", bg=U.BG, fg=U.DIM, font=U.UI_FONT, anchor="w", justify="left",
                               wraplength=U.px(520))
        self.rep_ph.pack(side="bottom", fill="x", pady=(4, 0))
        self.rep_edit = tk.Text(right, bg=U.LCD_BG, fg=U.LCD, insertbackground=U.LCD, font=U.LCD_FONT, relief="flat",
                                wrap="word", height=7, undo=True)
        self.rep_edit.pack(fill="both", expand=True)
        self.rep_edit.bind("<<Modified>>", self._rep_typed)
        self.rep_rows = [None] + [k for k, _ in sl.REPLY_LABELS] + [None] + [k for k, _ in sl.RRC_LABELS]
        self.rep_titles = ("── LXMF messages ──", "── RRC chat room ──")
        if self.rep_saved is not None:
            self._rep_fill()
            i = self.rep_rows.index(self.rep_cur) if self.rep_cur in self.rep_rows else 1
            self.rep_list.selection_set(i)
            self._rep_pick()
        return f

    def _fill_rep(self, c):
        if isinstance(c.get("texts"), dict):
            old = self.rep_saved or {}
            new = dict(c["texts"])
            for k, v in new.items():  # texts not edited here follow the station
                if k not in self.rep_text or self.rep_text[k] == old.get(k):
                    self.rep_text[k] = v
            first = self.rep_saved is None
            self.rep_saved = new
            self.rep_custom = set(c.get("custom") or ())
            self._rep_fill()
            if first:
                self.rep_list.selection_clear(0, "end")
                self.rep_list.selection_set(1)
            self._rep_pick(keep_text=not first)

    def _rep_fill(self):
        import station_lxmf as sl
        if self.rep_saved is None:
            return
        sel = self.rep_list.curselection()
        labels = dict(sl.ALL_LABELS)
        titles = iter(self.rep_titles)
        self.rep_list.delete(0, "end")
        for i, key in enumerate(self.rep_rows):
            if key is None:
                self.rep_list.insert("end", next(titles))
                self.rep_list.itemconfigure(i, foreground=U.AMBER, selectforeground=U.AMBER,
                                            selectbackground=U.LCD_BG)
                continue
            mark = "*" if self.rep_text.get(key) != self.rep_saved.get(key) else "+" if key in self.rep_custom else " "
            self.rep_list.insert("end", f"{mark} {labels.get(key, key)}")
        for i in sel:
            self.rep_list.selection_set(i)

    def _rep_pick(self, keep_text=False):
        import station_lxmf as sl
        sel = self.rep_list.curselection()
        if not sel or self.rep_saved is None:
            return
        i = sel[0]
        if self.rep_rows[i] is None:  # a section title: the first reply under it
            self.rep_list.selection_clear(0, "end")
            i += 1
            self.rep_list.selection_set(i)
        key = self.rep_rows[i]
        if keep_text and key == self.rep_cur and self.rep_edit.get("1.0", "end-1c") == self.rep_text.get(key, ""):
            return self._rep_status()
        self.rep_cur = key
        rrc = key.startswith("rrc_")
        ph = sl.RRC_PLACEHOLDERS + sl.RRC_EXTRA.get(key, ()) if rrc else sl.PLACEHOLDERS
        self.rep_ph.configure(text="Placeholders: " + " ".join("{" + p + "}" for p in ph)
                              + ("   One line in the room." if rrc else ""))
        self.rep_edit.delete("1.0", "end")
        self.rep_edit.insert("1.0", self.rep_text.get(key, ""))
        self.rep_edit.edit_modified(False)
        self._rep_status()

    def _rep_typed(self, ev=None):
        if not self.rep_edit.edit_modified() or not self.rep_cur:
            return
        self.rep_edit.edit_modified(False)
        self.rep_text[self.rep_cur] = self.rep_edit.get("1.0", "end-1c")
        self._rep_fill()
        self._rep_status()

    def _rep_status(self):
        if self.rep_saved is None:
            return
        unsaved = sum(self.rep_text.get(k) != v for k, v in self.rep_saved.items())
        self.rep_state.configure(text=(f"{unsaved} not saved   " if unsaved else "") +
                                 f"{len(self.rep_custom)} custom   (+ custom, * changed; link and !link are fixed)",
                                 fg=U.AMBER if unsaved else U.DIM)

    def _rep_default(self):
        import station_lxmf as sl
        if self.rep_cur:
            self.rep_edit.delete("1.0", "end")
            self.rep_edit.insert("1.0", sl.DEFAULT_REPLIES.get(self.rep_cur, ""))

    def _rep_save(self):
        if self.rep_saved is None:
            return
        for k, saved in self.rep_saved.items():
            text = self.rep_text.get(k, saved)
            if text != saved:
                t = text.strip()
                self.send(f"reply {k} " + (t.replace("\n", "\\n") if t else "default"), quiet=True)

    def _scroll_box(self, parent):
        """A frame that scrolls up and down when it is taller than the room: scrollbar only then, wheel too."""
        outer = ttk.Frame(parent)
        canvas = tk.Canvas(outer, bg=U.PANEL, highlightthickness=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        win = canvas.create_window(0, 0, window=inner, anchor="nw")

        def set_(lo, hi):
            sb.set(lo, hi)
            need = float(lo) > 0 or float(hi) < 1
            if need and not sb.winfo_ismapped():
                sb.pack(side="right", fill="y", before=canvas)
            elif not need and sb.winfo_ismapped():
                sb.pack_forget()
        canvas.configure(yscrollcommand=set_)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=(0, 0, e.width, e.height)))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        wheel = lambda e: canvas.yview_scroll(-1 if (getattr(e, "delta", 0) > 0 or e.num == 4) else 1, "units") \
            if sb.winfo_ismapped() else None
        outer.bind("<Enter>", lambda e: (outer.bind_all("<MouseWheel>", wheel), outer.bind_all("<Button-4>", wheel),
                                         outer.bind_all("<Button-5>", wheel)))
        outer.bind("<Leave>", lambda e: (outer.unbind_all("<MouseWheel>"), outer.unbind_all("<Button-4>"),
                                         outer.unbind_all("<Button-5>")))
        canvas.pack(side="left", fill="both", expand=True)
        self.scroll_canvas, self.scroll_sb = canvas, sb
        return outer, inner

    # MASTER OUT: master_tab.MasterTab on MasterLink; a chain preset as one line, the rest key by key
    def _master_send(self, s):
        import master as mastering
        ms = self.master_s
        if ms is None or self.conn is None:
            return
        self.edited["master"] = time.time()
        name = s.get("master_preset")
        if name in mastering.CHAIN_PRESETS and name != ms.get("master_preset"):
            self.send(f"master preset {name}", quiet=True)
            return
        for k in mastering.DEFAULTS:
            a, b = s.get(k), ms.get(k)
            same = (abs(float(a) - float(b)) < 1e-9 if isinstance(a, (int, float)) and isinstance(b, (int, float))
                    and not isinstance(a, bool) and not isinstance(b, bool) else
                    [float(x) for x in a] == [float(x) for x in b] if isinstance(a, list) and isinstance(b, list)
                    else a == b)
            if not same:
                self.send(f"master set {k} {json.dumps(a)}", quiet=True)

    def _fill_master(self, c):
        if isinstance(c.get("s"), dict):
            self.master_s, self._ms_new = c["s"], True
        if self._ms_new and self.mtab._job is None and time.time() - self.edited.get("master", 0) > EDIT_HOLD:
            self._ms_new = False  # the station's values, once the change made here has settled
            self.mlink.s.update(self.master_s)
            self.mtab.sync()
        st = self.st or {}
        self.mtab.tick({"master": c.get("now") or {}, "reduction_db": c.get("red") or 0.0,
                        "limiter_on": (st.get("s") or {}).get("limiter_on"), "on_air": (st.get("snap") or {}).get("on_air")})

    def _tab_changed(self):
        try:
            name = self.nb.tab(self.nb.select(), "text")
        except tk.TclError:
            return
        if self.conn is not None:
            self.conn.tab = TAB_KEYS.get(name, "")

    def _tab_console(self, nb):
        f = ttk.Frame(nb, padding=6)
        row = tk.Frame(f, bg=U.BG)
        row.pack(side="bottom", fill="x", pady=(6, 0))
        tk.Label(row, text="Command", bg=U.BG, fg=U.DIM, font=U.UI_FONT).pack(side="left")
        self.v_cmd = tk.StringVar()
        e = ttk.Entry(row, textvariable=self.v_cmd)
        e.pack(side="left", fill="x", expand=True, padx=6)
        e.bind("<Return>", lambda ev: self._cmd_send())
        e.bind("<Up>", lambda ev: self._hist(-1))
        e.bind("<Down>", lambda ev: self._hist(1))
        self.cmd_entry = e
        ttk.Button(row, text="Commands ▾", command=lambda: self.cmd_drop.toggle()).pack(side="left", padx=(0, 4))
        ttk.Button(row, text="Send", command=self._cmd_send).pack(side="left", padx=(0, 4))
        ttk.Button(row, text="help", command=lambda: self.send("help")).pack(side="left", padx=(0, 4))
        ttk.Button(row, text="status", command=lambda: self.send("status")).pack(side="left", padx=(0, 4))
        ttk.Button(row, text="Clear", command=lambda: self._out_clear()).pack(side="left")
        box = ttk.Frame(f)
        box.pack(fill="both", expand=True)
        self.out = U.LogBox(box)
        self.out.text.tag_configure("cmd", foreground=U.AMBER)
        self.out.text.tag_configure("err", foreground=U.RED)
        self.out.text.tag_configure("dim", foreground=U.LCD_DIM)
        import client_lxmf  # the same ready commands as the player's LXMF Admin row
        self.cmd_drop = U.CommandList(box, e, self.v_cmd, client_lxmf.ADMIN_PRESETS + client_lxmf.REMOTE_PRESETS)
        return f

    def _view_pick(self):
        self.r.update(spectrum=self.v_spectrum.get(), waveform=self.v_wave.get(), effects=self.v_effects.get())
        U.EFFECTS = self.v_effects.get()
        self._save()
        self.lcd.configure(height=U.px(self._lcd_h()))
        self.spectrum = U.Spectrum(rl.SAMPLE_RATE)
        self._draw_lcd()

    def _size_pick(self, size):
        if size != U.UI_SIZE:
            self.r["ui_size"] = U.UI_SIZE = size
            self.root.after_idle(self._retheme, U.THEME)  # same rebuild as a new theme

    def _retheme(self, name):
        self.r["theme"] = name
        self._save()
        U.apply_theme(name)
        tab = self.nb.index("current")
        log = self.logbox.text.get("1.0", "end-1c")
        out = self.out.text.dump("1.0", "end-1c", text=True, tag=True)
        self._target_keep = self.v_target.get()
        for job in (self._ask_job, self._pl_ask_job, self._pl_find_job, self._st_clear_job):
            if job:
                self.root.after_cancel(job)
        for w in self.root.winfo_children():
            if not isinstance(w, tk.Menu):
                w.destroy()
        U.apply_style(self.root)
        self.root.configure(bg=U.BG)
        self._build()
        self.nb.select(tab)
        if log:
            self.logbox.add(log)
        self._out_restore(out)
        self.edited.clear()
        if self.st:
            self._sync_mix(self.st.get("s") or {})
        self._draw_lcd()

    # console
    def _out(self, line, tag="dim"):
        t = self.out.text
        t.configure(state="normal")
        t.insert("end", line + "\n", (tag,) if tag else ())
        t.configure(state="disabled")
        t.see("end")

    def _out_clear(self):
        self.out.text.configure(state="normal")
        self.out.text.delete("1.0", "end")
        self.out.text.configure(state="disabled")

    def _out_restore(self, dump):
        t = self.out.text
        t.configure(state="normal")
        tags = []
        for kind, val, _ in dump:
            if kind == "tagon":
                tags.append(val)
            elif kind == "tagoff" and val in tags:
                tags.remove(val)
            elif kind == "text":
                t.insert("end", val, tuple(x for x in tags if x in ("cmd", "err", "dim")))
        t.configure(state="disabled")
        t.see("end")

    def _cmd_send(self):
        line = self.v_cmd.get().strip()
        if not line:
            return
        if not self.hist or self.hist[-1] != line:
            self.hist.append(line)
        self.hist_i = len(self.hist)
        self.v_cmd.set("")
        self.send(line)

    def _hist(self, d):
        if not self.hist:
            return "break"
        self.hist_i = max(0, min(len(self.hist), self.hist_i + d))
        self.v_cmd.set(self.hist[self.hist_i] if self.hist_i < len(self.hist) else "")
        self.cmd_entry.icursor("end")
        return "break"

    def send(self, line, quiet=False, flash=False, then=None, order=None):
        """quiet: sent by a control, not shown in the Console unless it fails (flash: its answer in the status,
        then: a function that gets the answer lines)."""
        if not quiet:
            self._out(f"> {line}", "cmd")
        if self.conn is None:
            self._out("not connected", "err")
            return
        if quiet:
            self._quiet[line] = then or flash
        self.conn.send(line, order)

    # connection
    def connect(self):
        self.monitor_off()  # a call to the old station must not go on
        h = _hex(self.v_target.get())
        if h is None:
            self._set_status("Station: its Call ID or station address, 32 hex characters", True)
            return
        self.disconnect()
        self.v_target.set(h)
        self.target = h
        self.conn = Conn(self.identity, h, queue.Queue())  # its own queue: nothing of an old link comes in later
        self._chat_clear()
        self.chat_hubs = []
        self.inputs, self._inputs_tried = [], False
        self.outputs, self._outputs_tried = [], False
        self.pl_data = self.pl_meta = self._pl_rows_before = None
        self.pl_jg = []
        self.pl_tree.delete(*self.pl_tree.get_children())
        self.pl_iid, self.pl_drawn, self.pl_air = {}, None, None
        self._quiet.clear()
        self._tab_changed()
        self._out(f"connecting to {h}")

    def disconnect(self):
        self.monitor_off()
        if self.conn is not None:
            self.conn.close()
            self.conn = None
            self._out("disconnected")
        self.st = None
        self.restarting = None
        self.chat_s = None
        self.input_s = None
        self.set_s = None
        self.rep_saved, self.rep_text = None, {}
        self.page_c = self.stats_c = self.master_s = None
        self.ch_state.configure(text="Not connected")
        self.ch_view.set_members([], False)
        self.bands = None
        self.vu = [0.0, 0.0]
        self._set_status("Not connected: pick a station")

    def _set_status(self, text, warn=False):
        self.status_text = (text, warn)

    # buttons
    def _ask(self, what):
        st = self.st
        if st is None:
            return
        on, name = st["snap"]["on_air"], st["info"]["name"]
        if what == "shutdown":
            if not (st.get("s") or {}).get("remote_shutdown"):
                self.flash = ("Shut down is not allowed: on the station run --ctl remote shutdown on "
                              "(GUI station: Settings)", time.time() + 8)
                return
            text, go = f"Shut down {name}? It cannot be started again from this window.", "Shut down station"
        elif what == "stop":
            if not (on or st["snap"]["waiting"]):
                return
            text, go = f"Stop {name}? Listeners will be cut off.", "Stop station"
        elif what == "next":
            text, go = "Skip to the next track on air?", "Next track"
        else:
            text, go = (f"Restart {name}? Listeners are cut off for a few seconds. "
                        "This window stays open and reconnects." if on else
                        f"Restart {name}? This window stays open and reconnects."), "Restart station"
        self._ask_cmd = what
        self.ask_lbl.configure(text=text)
        self.ask_go.configure(text=go)
        self.ask_row.pack(fill="x", padx=8, pady=(4, 0), after=self.bar)
        if self._ask_job:
            self.root.after_cancel(self._ask_job)
        self._ask_job = self.root.after(15000, self._ask_hide)

    def _ask_go(self):
        cmd = self._ask_cmd
        self._ask_hide()
        if cmd:
            if cmd == "restart" and self.st is not None:
                self.restarting = self.st["info"]["name"]
            self.send(cmd)

    def _ask_hide(self):
        if self._ask_job:
            self.root.after_cancel(self._ask_job)
            self._ask_job = None
        self._ask_cmd = None
        self.ask_row.pack_forget()

    def next_now(self):
        st = self.st
        if st is None or not (st["snap"]["on_air"] and st["info"]["folder"]):
            return
        if (st.get("s") or {}).get("confirm_play", True):
            return self._ask("next")
        self.send("next")

    def folder_go(self):
        """The folder picked on air: set it, then switch live (or go on air)."""
        st = self.st
        path = self.v_folder.get()
        if st is None or not path:
            return
        if path == st.get("air_folder"):
            self.flash = ("That folder is on air already", time.time() + 4)
            return
        self.send(f'source folder "{path}"')
        self.send("switch" if st["snap"]["on_air"] else "onair")

    def _fill_folders(self, data):
        folders = data.get("folders") or []
        if folders != self._folders_shown:
            self._folders_shown = folders
            self.cb_folder.configure(values=folders)
        if not self.v_folder.get() or self.v_folder.get() not in folders:
            s = data.get("s") or {}
            self.v_folder.set(data.get("air_folder") or s.get("folder") or (folders[0] if folders else ""))
        s = data.get("s") or {}
        air = data.get("air_folder")
        mode = s.get("mode")
        self.folder_lbl.configure(text="on air" if air and air == self.v_folder.get() else
                                  "stream on air" if data["snap"]["on_air"] and not air and mode == "url" else
                                  "line input on air" if data["snap"]["on_air"] and not air else "")

    def master_toggle(self):
        st = self.st
        if st is not None:
            self.send("master " + ("off" if (st.get("s") or {}).get("master_on") else "on"))

    # MONITOR: hear the station by calling it like a player (a normal listener for the station)
    def toggle_monitor(self):
        if self.mon is not None and self.mon.state not in ("idle", "failed", "ended"):
            return self.monitor_off()
        st = self.st
        if st is None:
            self.flash = ("Connect to a station first", time.time() + 4)
            return
        if self.conn is not None and self.conn.slow:
            self.flash = ("MONITOR needs a fast path (about 28 kbit/s, like a listener): not on LoRa",
                          time.time() + 6)
            return
        import radio_client as rc
        if self.mon is None:
            self.mon = rc.Client(self.identity, prefill=3.0, device=self.r.get("monitor_device") or None)
            self.mon.reconnect = True  # the station restarts: call again, like the player
        self.mon.player.volume_db = float(self.r.get("monitor_volume", 0.0))
        self.mon.set_quality("STEADY")  # 120 ms packets: the lightest and steadiest
        self.mon.tune(st["info"]["cid"], name=st["info"]["name"], why="remote monitor")

    def monitor_off(self):
        if self.mon is not None:
            try:
                self.mon.hangup()
            except Exception:
                pass

    def _monitor_text(self):
        m = self.mon
        if m is None or m.state in ("idle", "ended"):
            return ""
        if m.state == "playing":
            if self.mon_delay is not None:
                return f"   MONITOR on: audio {self.mon_delay:.1f} s after the station (waveform follows the audio)"
            if self.st is not None:  # live source or track change: estimate it
                return f"   MONITOR on: audio about {self.st.get('_rtt', 0) / 2 + m.player.buffer_s:.1f} s after the station"
            return f"   MONITOR on: buffer {m.player.buffer_s:.1f} s"
        return f"   MONITOR {m.state}" + (f": {m.message}" if m.message else "")

    def _on_air_now(self, snap):
        """Position on air at the station now: last state + time since it left the station."""
        if not snap["progress"] or self.st is None:
            return None
        pos, dur = snap["progress"]
        if snap["on_air"]:
            pos += time.monotonic() - self.st.get("_rx", time.monotonic()) + self.st.get("_rtt", 0) / 2
        return min(pos, dur), dur

    def _monitor_sync(self, snap):
        """(position heard in the MONITOR, on-air position) of the same track, None when not comparable.
        The heard position comes with the audio (meta tp) minus the player's buffer: it is what plays now."""
        m = self.mon
        if m is None or m.state != "playing":
            self.mon_delay = None
            return None
        now = self._on_air_now(snap)
        try:
            _, heard = m.heard_track(*m.shown_meta(m.meta))
        except Exception:
            heard = None
        if not now or not heard or abs(heard[1] - now[1]) > 0.5:  # another track (or a jingle) in the ears
            return None
        d = now[0] - heard[0]
        if not -1.0 < d < 60.0:
            return None
        self.mon_delay = d if self.mon_delay is None else self.mon_delay * 0.9 + d * 0.1
        return heard, now

    def _monitor_menu(self, ev):
        import radio_client as rc

        def device(name):
            self.r["monitor_device"] = name
            self._save()
            if self.mon is not None:
                on = self.mon.state not in ("idle", "failed", "ended")
                self.monitor_off()
                self.mon = None
                if on:
                    self.toggle_monitor()

        def volume(db):
            self.r["monitor_volume"] = db
            self._save()
            if self.mon is not None:
                self.mon.player.volume_db = db
        cur, vol = self.r.get("monitor_device") or "", float(self.r.get("monitor_volume", 0.0))
        items = [(("● " if not cur else "   ") + "Default output", lambda: device(""))]
        items += [(("● " if d == cur else "   ") + d, lambda d=d: device(d)) for d in rc.list_devices()]
        items += [None] + [(("● " if abs(db - vol) < 0.1 else "   ") + f"Monitor volume {db:+g} dB",
                            lambda db=db: volume(db)) for db in (0.0, -6.0, -12.0, -18.0)]
        U.context_menu(self.root, ev, items)

    def copy_id(self):
        if self.st:
            self.copied("Call ID", self.st["info"]["cid"])

    def copied(self, what, text):
        U.copy_text(self.root, text)
        self.flash = (f"Copied {what}: {text}", time.time() + 3)

    def _listener_menu(self, ev):
        row = self.tree.identify_row(ev.y)
        if not row:
            return
        self.tree.selection_set(row)
        lid = self.tree.item(row, "values")[0]
        if len(lid) != 32:
            return
        U.context_menu(self.root, ev, [
            ("Copy listener ID", lambda: self.copied("listener ID", lid)),
            ("Copy listener LXMF address", lambda: self.copied("listener LXMF address", U.hash_of("lxmf.delivery", lid))),
            None,
            ("Kick (can call again)", lambda: self.send(f"kick {lid}")),
            ("Ban (kept out, unban CALLID to let back in)", lambda: self.send(f"ban {lid}")),
        ])

    # volume row: a move here goes to the station after a short pause
    def _mix_moved(self, key):
        if self._syncing:
            return
        self.edited[key] = time.time()
        self.gain_lbl.configure(text=f"{round(float(self.v_gain.get()) * 2) / 2:+.1f} dB")
        if self._mix_job:
            self.root.after_cancel(self._mix_job)
        self._mix_job = self.root.after(400, self._mix_send)

    def _mix_send(self):
        self._mix_job = None
        st = self.st
        if st is None:
            return
        s = st.get("s") or {}
        g = round(float(self.v_gain.get()) * 2) / 2
        if abs(g - float(s.get("gain_db") or 0)) >= 0.25:
            self.send(f"volume {g:+.1f}", quiet=True)
        if bool(self.v_lim.get()) != bool(s.get("limiter_on")):
            self.send("limiter " + ("on" if self.v_lim.get() else "off"), quiet=True)
        try:
            c = max(-12.0, min(0.0, float(self.v_ceil.get())))
            if abs(c - float(s.get("limiter_ceiling_db") or 0)) >= 0.05:
                self.send(f"ceiling {c:g}", quiet=True)
        except ValueError:
            pass
        lufs = int(self.v_norm_lufs.get())
        if self.v_norm.get() and (not s.get("norm_on") or lufs != s.get("norm_lufs")):
            self.send(f"normalize {lufs}", quiet=True)
        elif not self.v_norm.get() and s.get("norm_on"):
            self.send("normalize off", quiet=True)

    def _sync_mix(self, s):
        """Controls follow the station, except the ones just moved here."""
        now = time.time()
        self._syncing = True
        try:
            for k, var in self.mix_vars.items():
                if k not in s or s[k] is None or now - self.edited.get(k, 0) < EDIT_HOLD or self._mix_job:
                    continue
                v = s[k]
                v = bool(v) if isinstance(var, tk.BooleanVar) else float(v) if isinstance(var, tk.DoubleVar) else str(v)
                if k == "limiter_ceiling_db":
                    v = f"{float(s[k]):g}"
                try:
                    if var.get() != v:
                        var.set(v)
                except (tk.TclError, ValueError):
                    var.set(v)
        finally:
            self._syncing = False
        self.gain_lbl.configure(text=f"{round(float(self.v_gain.get()) * 2) / 2:+.1f} dB")
        on = bool(s.get("master_on"))
        self.b_master.configure(text="Master DSP on" if on else "Master DSP off",
                                style="MasterOn.TButton" if on else "MasterOff.TButton")

    # events from the link
    def _event(self, kind, data):
        if kind == "status":
            if self.restarting and self.st is None and not data[0].startswith("Station not found"):
                data = (f"{self.restarting} is restarting, reconnecting...", False)
            self._set_status(*data)
            if data[1]:
                self._out(data[0], "err")
        elif kind == "local":
            self._out(data)
        elif kind == "lost":
            self.st = None
            self.bands = None
        elif kind == "refused":
            if data.get("err") == "not admin":
                self._set_status(f"The station does not know this window as admin: on the station run "
                                 f"--ctl admin add {self.my_lxmf} (trying again every 10 s)", True)
            else:
                self._set_status(f"Refused by the station: {data.get('err')}", True)
            self.st = None
        elif kind == "res":
            line, good, lines = data
            if good and line.split()[0].lower() == "restart" and self.st is not None:
                self.restarting = self.st["info"]["name"]
            if good and line.split()[0].lower() == "shutdown":
                self.root.after(2500, lambda: (self.disconnect(), self._set_status("The station was shut down")))
            if line in self._quiet:
                show = self._quiet.pop(line)
                if good:
                    if callable(show):
                        show(lines or [])
                    elif show and lines:
                        self.flash = (lines[0], time.time() + 4)
                    return
                self.flash = (f"{line}: {(lines or ['error'])[0]}", time.time() + 8)
                self._out(f"> {line}", "cmd")
            for l in lines or (["ok"] if good else ["error"]):
                self._out(("  " if good else "  err ") + l, "" if good else "err")
        elif kind == "state":
            first = self.st is None
            self.st = data
            if first:
                info = data["info"]
                if self.restarting:
                    self._set_status(f"{info['name']} is back on air" if data["snap"]["on_air"]
                                     else f"{info['name']} is back")
                    self.restarting = None
                else:
                    self._set_status(f"Connected to {info['name']} ({self.target}), radio-lxst {data.get('v')}")
                self._remember(self.target, info["name"])
                self.root.title(f"RADIO-LXST REMOTE CONTROL v{rl.__version__} - {info['name']}")
            for line in data.get("log") or ():
                self.logbox.add(line)
            if "wave" in data:
                self.wave.set(*data["wave"])
            pk = data.get("pk") or (0.0, 0.0)
            self.vu = [max(p, v) for p, v in zip(pk, self.vu)]
            self.lim_now = data.get("lim") or 0.0
            self.bands = [b / 255 for b in data["bands"]] if data.get("bands") else None
            self._lim_mark(data)
            self._sync_mix(data.get("s") or {})
            if isinstance(data.get("chat"), dict):
                self._fill_chat(data["chat"])
            if isinstance(data.get("input"), dict):
                self._fill_input(data["input"])
            if isinstance(data.get("pl"), dict):
                self._fill_pl(data["pl"])
            if isinstance(data.get("set"), dict):
                self._fill_set(data["set"])
            if isinstance(data.get("rep"), dict):
                self._fill_rep(data["rep"])
            if isinstance(data.get("page"), dict):
                self._fill_page(data["page"])
            if isinstance(data.get("stats"), dict):
                self._fill_stats(data["stats"])
            if isinstance(data.get("master"), dict):
                self._fill_master(data["master"])
            self._fill_folders(data)
            self._fill_listeners(data["snap"])
            self._buttons(data)

    def _buttons(self, data):
        snap, info = data["snap"], data["info"]
        on = snap["on_air"]
        self.b_stop.state(["!disabled"] if on or snap["waiting"] else ["disabled"])
        self.b_next.state(["!disabled"] if on and info["folder"] else ["disabled"])
        aw = snap["announce_wait"] or 0
        self.b_ann.configure(text=f"Announce in {int(aw) // 60}:{int(aw) % 60:02d}" if aw else "Announce now")
        self.b_ann.state(["disabled"] if aw else ["!disabled"])

    def _fill_listeners(self, snap):
        keep = []
        for row in snap["rows"]:
            sub = "✓" if row["sub"] else ""
            if row["state"] == "listening":
                vals = (row["id"], row["user"], row["app"], sub, row["profile"], U.hms(row["time"]),
                        f"{row['kbps']:.1f}", row["lost"])
            else:
                vals = (row["id"], row["user"], row["app"], sub, row["state"], "", "", "")
            iid, n = f"l{row['id']}", 1
            while iid in keep:
                n += 1
                iid = f"l{row['id']}#{n}"
            keep.append(iid)
            if self.tree.exists(iid):
                if tuple(str(x) for x in self.tree.item(iid, "values")) != tuple(str(x) for x in vals):
                    self.tree.item(iid, values=vals)
            else:
                self.tree.insert("", "end", iid=iid, values=vals)
            self.tree.move(iid, "", len(keep) - 1)
        gone = [i for i in self.tree.get_children() if i not in keep]
        if gone:
            self.tree.delete(*gone)
        self.lst_info.configure(text=f"Peak {snap['peak']}   Calls {snap['calls']}   Sent {RNS.prettysize(snap['bytes'])}")

    def _lim_mark(self, data):
        snap = data["snap"]
        key = data["info"].get("track") if snap["on_air"] and snap["progress"] else None
        if self.lim_marks[0] != key:
            self.lim_marks = (key, set())
        pos, dur = snap["progress"] or (0, 0)
        if key and dur > 0 and self.lim_now >= 0.05:
            self.lim_marks[1].add(min(999, int(pos / dur * 1000)))

    # refresh
    def _update(self):
        self.tick += 1
        for q in (self.q, self.conn.q if self.conn else None):
            try:
                while q is not None:
                    self._event(*q.get_nowait())
            except queue.Empty:
                pass
            except Exception as e:
                self._out(f"display error: {e}", "err")
        self.vu = [v * 0.85 for v in self.vu]
        try:
            self._draw_lcd()
        except Exception as e:
            if self.tick % 50 == 1:
                self._out(f"display error: {e}", "err")
        if self.tick % 4 == 0:
            text, warn = self.status_text
            if time.time() < self.flash[1]:
                self.status.configure(text=self.flash[0], fg=U.LCD)
            else:
                if self.st is not None and not warn:
                    sn = self.st["snap"]
                    text = (f"{text}   buffer {sn['buffer_ms'] / 1000:.1f} s   send late {sn['late_ms']:.0f} ms   "
                            f"missing frames {self.st['info'].get('late', 0)}") + self._monitor_text()
                self.status.configure(text=text, fg=U.AMBER if warn else U.DIM)
            self._conn_labels()
        self.root.after(120, self._update)

    def _conn_labels(self):
        name = self.st["info"]["name"] if self.st is not None else None
        conn = (f"Connected to {name}", U.LCD) if name else ("Not connected", U.DIM)
        if self.conn_lbl.cget("text") != conn[0]:
            self.conn_lbl.configure(text=conn[0], fg=conn[1])
        cmds = f"Commands for {name}:" if name else "Commands for the remote station:"
        if self.for_lbl.cget("text") != cmds:
            self.for_lbl.configure(text=cmds, fg=U.AMBER if name else U.DIM)

    def _lcd_h(self):
        return U.LCD_H + WAVE_EXTRA if self.v_wave.get() else U.LCD_H

    def _bar_y(self):
        return U.BAND_BAR_Y + WAVE_EXTRA if self.v_wave.get() else U.BAND_BAR_Y

    def _on_bar(self, ev):
        sb = self._seek_bar
        x, y = U.lcd_xy(ev)
        if not sb or not sb[0][0] <= x <= sb[0][1]:
            return False
        by = self._bar_y()
        return abs(y - by) <= 8 or (sb[2] and WAVE_Y - WAVE_HALF - 3 <= y <= by)

    def _seek_click(self, ev):
        if not self._on_bar(ev):
            return
        (bx0, bx1), dur, _ = self._seek_bar
        self.send(f"seek {_mmss((U.lcd_xy(ev)[0] - bx0) / max(1, bx1 - bx0) * dur)}")

    def _draw_lcd(self):
        self._paint_lcd()
        U.lcd_scale(self.lcd)

    def _paint_lcd(self):
        """The display at 100%: _draw_lcd grows it to the UI size."""
        c = self.lcd
        c.delete("all")
        w, h = U.lcd_size(c, self._lcd_h())
        st = self.st
        if st is None:
            U.draw_theme_fx(c, w, h, False)
            c.create_text(12, 18, text="REMOTE", anchor="w", fill=U.LCD_DIM, font=U.LCD_BIG)
            U.draw_badge(c, w, "OFFLINE", False, False)
            text, warn = self.status_text
            c.create_text(12, 50, text=text[:110], anchor="w", fill=U.AMBER if warn else U.LCD_DIM, font=U.LCD_FONT)
            c.create_text(12, 68, text=f"ADMIN {self.my_lxmf}", anchor="w", fill=U.LCD_DIM, font=U.LCD_FONT)
            U.draw_vu(c, w, (0, 0), False)
            return
        snap, info = st["snap"], st["info"]
        on = snap["on_air"]
        U.draw_theme_fx(c, w, h, on)
        name = (info["name"] or "radio-lxst")[:34]
        c.create_text(12, 18, text=name, anchor="w", fill=U.LCD if on else U.LCD_DIM, font=U.LCD_BIG)
        blink = (self.tick // 5) % 2 == 0
        if snap["waiting"]:
            U.draw_badge(c, w, "STAMPS", True, blink, U.AMBER)
        else:
            U.draw_badge(c, w, "ON AIR" if on else "OFF AIR", on, blink)
        col = U.LCD if on else U.LCD_DIM
        vx = U.values_x(w)
        U.lcd_value(c, vx, 40, f"VOL {snap['gain_db']:+5.1f}", "dB", col)
        if snap["limiter_on"]:
            gr = self.lim_now if on else 0.0
            U.lcd_value(c, vx, 55, f"LIM {-gr:5.1f}" if gr >= 0.05 else "LIM    ok", "dB" if gr >= 0.05 else "",
                        U.AMBER if gr >= 0.5 else col)
        else:
            U.lcd_value(c, vx, 55, "LIM   off", "", U.LCD_DIM)
        od, rms = snap.get("out_db"), snap.get("out_rms")
        U.lcd_value(c, vx, 70, f"OUT {od:5.1f}" if od is not None else "OUT    --", "LUFS", col)
        U.lcd_value(c, vx, 85, f"OUT {rms:5.1f}" if rms is not None else "OUT    --", "dB RMS", col)
        pk = U.peak_db(c, self.vu, on)
        U.lcd_value(c, vx, 100, f"OUT {pk:5.1f}" if pk is not None else "OUT    --", "dBFS pk", col)
        slots = info.get("slots")
        lines = [
            f"CALL ID   {info['cid']}",
            f"LISTENERS {(str(snap['listeners']) + (f'/{slots}' if slots else '')):<5} PEAK {snap['peak']:<3} SENT {RNS.prettysize(snap['bytes'])}",
            f"UPTIME    {U.hms(snap['uptime'])}   SRC {str(snap['source_state']).upper()}",
            f"LXMF: {'on' if info['lxmf'] else 'off'}   NOMADNET: {'on' if (st.get('s') or {}).get('page_node') else 'off'}   "
            f"RRC: {info['rrc']}",
        ]
        for i, t in enumerate(lines):
            c.create_text(12, 44 + i * 18, text=t, anchor="w", fill=col, font=U.LCD_FONT, tags=("cid",) if i == 0 else ())
        spec = None
        if self.v_spectrum.get():
            x0 = 12 + max(U.text_w(U.LCD_FONT, t) for t in lines) + 24
            keep = getattr(self, "_spec_x0", (0, 0))
            x0 = max(x0, keep[1]) if keep[0] == w else x0
            self._spec_x0 = (w, x0)
            top = U.spectrum_top(name, x0)
            self.spectrum.draw(c, x0, top, vx - 10, U.BAND_Y - 4, None, on,
                               gr=self.lim_now if snap["limiter_on"] else None,
                               ceiling_db=snap["ceiling_db"] if snap["limiter_on"] else None, bands=self.bands)
            spec = (x0, top)
        U.draw_separators(c, w, h, spec)
        c.create_line(w - 102, U.BAND_Y, w - 102, U.BAND_SEP_Y, fill=U.mix_color(U.LCD_DIM, U.LCD_BG, 0.35))
        ty = U.BAND_TEXT_Y
        if snap["stamps_ready"]:
            U.draw_track(c, ty, w - 110, info["np"], info["show"], on, self.tick // 2)
        else:
            band = (f"STAMPS  preparing {snap['stamps_done']}/{snap['stamps_total']}" +
                    (", on air when ready" if snap["waiting"] else ", first start only"))
            c.create_text((12 + w - 110) // 2, ty, text=band, fill=U.AMBER, font=U.LCD_BOLD)
        progress = tuple(snap["progress"]) if snap["progress"] else None
        sync = self._monitor_sync(snap)
        if sync:  # MONITOR on: bar and waveform show what is heard, a tick marks what is on air
            progress = sync[0]
        bar = U.draw_progress(c, 12, w - 12, self._bar_y(), progress, on, snap["live_text"], self.tick // 2,
                              mixing=snap.get("mixing") and blink)
        wave = False
        if self.v_wave.get():
            ly = U.BAND_SEP_Y + WAVE_EXTRA
            c.create_line(8, ly, w - 8, ly, fill=U.mix_color(U.LCD_DIM, U.LCD_BG, 0.35))
        if bar and self.v_wave.get():
            key = info.get("track") if on and progress else None
            pos, dur = progress or (0, 0)
            gain = 10 ** ((snap["gain_db"] + (info.get("norm_gain") or 0.0)) / 20)
            marks = self.lim_marks[1] if self.lim_marks[0] == key else ()
            wave = self.wave.draw(c, bar[0], bar[1], WAVE_Y, WAVE_HALF, key, pos / dur if dur else 0, on,
                                  mixing=snap.get("mixing") and blink, gain=gain, marks=marks,
                                  ceiling=10 ** (snap["ceiling_db"] / 20) if snap["limiter_on"] else None)
        if sync and bar and sync[0][1] > 0:
            x = bar[0] + (bar[1] - bar[0]) * min(1.0, sync[1][0] / sync[1][1])
            top = WAVE_Y - WAVE_HALF if wave else self._bar_y() - 7
            c.create_line(x, top, x, self._bar_y() + 7, fill=U.AMBER, dash=(2, 2))
        self._seek_bar = (bar, progress[1], wave) if bar and on and progress and info["folder"] else None
        # MONITOR: a call to the station like a player, in its cell (w-102 .. w-8)
        ms = self.mon.state if self.mon is not None else "idle"
        playing, busy = ms == "playing", ms in ("searching", "connecting", "retrying", "ringing")
        col = U.LCD if playing else U.AMBER if busy else U.LCD_DIM
        c.create_rectangle(w - 96, ty - 7, w - 14, ty + 7, outline=col, fill=U.LCD if playing else U.LCD_BG,
                           tags=("mon",))
        c.create_text(w - 55, ty, text="MONITOR", fill=U.LCD_BG if playing else col, font=U.LCD_BOLD, tags=("mon",))
        U.draw_vu(c, w, self.vu, on, snap["ceiling_db"] if snap["limiter_on"] else None)

    def quit(self):
        try:
            geo, self.r["zoomed"] = U.window_place(self.root)
            if geo:
                self.r["geometry"] = geo
            self._save()
        except Exception:
            pass
        self.monitor_off()
        if self.conn is not None:
            self.conn.close()
        time.sleep(0.2)
        self.root.destroy()
        os._exit(0)


WAVE_EXTRA = U.PWAVE_EXTRA
WAVE_Y = U.BAND_SEP_Y + WAVE_EXTRA // 2
WAVE_HALF = 17


def player_identity():
    """The player's identity: its LXMF address is the one a station adds as admin (Set admin)."""
    c = _load(os.path.join(HERE, "client_settings.json"))
    return rl.settings_path(c.get("identity") or os.path.join(HERE, "storage", "client_identity"), HERE)


def main(settings_path, target=""):
    U.app_id("station")
    root = tk.Tk()
    U.set_icon(root, "station")
    RemoteApp(root, settings_path, target or "")
    root.mainloop()


if __name__ == "__main__":
    here_settings = os.path.join(HERE, "settings.json")
    main(here_settings, sys.argv[1] if len(sys.argv) > 1 else "")
