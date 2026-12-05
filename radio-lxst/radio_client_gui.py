#!/usr/bin/env python3
# radio-lxst client GUI: station list + player, same look as the server console.

import os
import re
import sys
import json
import time
import queue
import random
import threading
import faulthandler
import tkinter as tk
from tkinter import ttk

import RNS
import radio_client as rc
import client_lxmf
import listener_stats as lstats
import ui_common
# theme before the names below are taken: it applies at start
ui_common.apply_theme(ui_common.theme_from(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else
                                           os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                        "client_settings.json")))
from ui_common import (app_id, stop_children, set_icon, lcd_value, values_x, BG, EDGE, LCD, LCD_DIM, LCD_BG, AMBER, RED, DIM, UI_FONT, TITLE_FONT, LCD_FONT, LCD_BIG, LOG_FONT, LCD_BOLD, hms,
                       apply_style, volume_scale, draw_vu, draw_badge, draw_progress, LogBox, copy_text, context_menu, hash_of, update_banner, about_tab, rns_watch, rns_lost, usage_watch)

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "client_settings.json")
# emoji on Windows; Linux often has no emoji font (empty boxes), so plain symbols there
ICONS = {"radio": "📻"} if sys.platform == "win32" else {"radio": "♫"}  # emoji only where a font has them
DEFAULTS = {"call_id": "", "quality": "SHQ", "volume_db": 0.0, "buffer_s": 3.0, "device": "", "leveler": True,
            "identity": os.path.join(HERE, "storage", "client_identity"), "rnsconfig": "", "autoplay": False,
            "nick": "", "reconnect": True, "spectrum": True, "waveform": False, "chat_on": False, "chat_hub": "", "chat_room": "", "chat_nick": "",
            "chat_hubs": [], "chat_size": ui_common.CHAT_SIZE, "forget_off": True, "forget_hours": 6,
            "lyrics": False, "lyrics_mode": "band", "lyrics_offset": 0.0}
COLOURS = ("BG", "EDGE", "LCD", "LCD_DIM", "LCD_BG", "AMBER", "RED", "DIM")  # taken from ui_common by name


def badges():
    return {"playing": ("PLAYING", LCD), "buffering": ("BUFFER", AMBER), "searching": ("SEARCH", AMBER),
            "retrying": ("RETRY", AMBER),
            "connecting": ("CONNECT", AMBER), "ringing": ("RINGING", AMBER), "failed": ("FAILED", RED),
            "ended": ("ENDED", RED)}


BADGES = badges()


def open_log(name, keep=1_000_000):
    """storage/<name>, emptied when it grows past keep bytes."""
    try:
        path = os.path.join(HERE, "storage", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        big = os.path.isfile(path) and os.path.getsize(path) > keep
        return open(path, "w" if big else "a", encoding="utf-8")
    except OSError:
        return None


LOGFILE = open_log("client.log")
_crash = open_log("client_crash.log")
if _crash:
    faulthandler.enable(file=_crash, all_threads=True)  # native crashes leave a trace even under pythonw


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            s.update(json.load(f))
    except Exception:
        pass
    return s


def ago(t):
    d = time.time() - t
    if d < 90:
        return "now"
    if d < 5400:
        return f"{int(d // 60)} min"
    if d < 172800:
        return f"{int(d // 3600)} h"
    return f"{int(d // 86400)} d"


class App:
    def __init__(self, root):
        self.root = root
        root.report_callback_exception = self._gui_error
        self.s = load_settings()
        self.logq = queue.Queue()
        self.tick = 0
        self.vu = [0.0, 0.0]
        self.dir_dirty = True
        self._marked_off = None  # call ID already marked off air for the current hang up
        self.flash = ("", 0)

        root.title(f"RADIO-LXST PLAYER v{rc.__version__}")
        root.configure(bg=BG)
        ui_common.UI_SIZE = ui_common.ui_size_from(self.s.get("ui_size"))
        apply_style(root)
        root.minsize(ui_common.px(800), ui_common.px(600))
        self._restore_geometry()

        RNS.Reticulum(configdir=self.s["rnsconfig"] or None, loglevel=RNS.LOG_NOTICE)
        RNS.logtimefmt = "%H:%M:%S"
        RNS.logdest = RNS.LOG_CALLBACK
        RNS.logcall = self._logline
        self.dir = rc.Directory(os.path.join(HERE, "storage", "stations.json"))
        self.dir.on_change = lambda: setattr(self, "dir_dirty", True)
        self.client = rc.Client(rc.load_identity(self.s["identity"]), float(self.s["buffer_s"]),
                                self.s["device"] or None, nick=self.s.get("nick", ""))
        self.dir.on_heard = self.client.station_back
        self.cmds = None
        self.cmds_wait = "preparing the LXMF address..."
        self.stamping = False
        self.cmds_go = False
        self.notices = queue.Queue()
        self.mystats = lstats.MyStats(os.path.join(HERE, "storage"))
        import player_rrc
        self.chat = player_rrc.PlayerChat(self.client.identity, os.path.join(HERE, "storage"), self.s, rc.__version__)
        import lyrics_gui
        self.lyr = lyrics_gui.LyricsUI(self, os.path.join(HERE, "storage"), rc.__version__)
        self.sel_back = ()  # station list selection kept across a theme change
        threading.Thread(target=self._start_cmds, daemon=True).start()

        self.s["chat_on"] = False  # the player joins a room only when Join (or Chat on RRC) is pressed
        self._build()
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self.log(f"radio-lxst client {rc.__version__} ready")
        self.bars = (update_banner(root, self.status_row, rc.__version__, self.log), rns_watch(root, self.status_row))
        if self.s.get("autoplay") and self.s["call_id"]:
            root.after(800, lambda: self.play("autoplay"))
        self._update()

    def _build(self):
        r = self.root
        top = tk.Frame(r, bg=BG)
        top.pack(fill="x", padx=8, pady=(8, 0))
        tk.Label(top, text="radio-lxst", bg=BG, fg=LCD, font=TITLE_FONT).pack(side="left")
        tk.Label(top, text="  player", bg=BG, fg=DIM, font=UI_FONT).pack(side="left")
        # our name for the stations (sent in the call); empty = Radio-LXST Client #xxxx
        self.v_nick = tk.StringVar(value=self.s.get("nick", ""))
        self.v_size = tk.StringVar(value=ui_common.UI_SIZE)
        sz = ttk.Combobox(top, textvariable=self.v_size, values=list(ui_common.UI_SIZES), width=5, state="readonly")
        sz.pack(side="right")
        sz.bind("<<ComboboxSelected>>", lambda e: self._size_pick(self.v_size.get()))
        tk.Label(top, text="UI size", bg=BG, fg=DIM, font=UI_FONT).pack(side="right", padx=(12, 4))
        self.v_theme = tk.StringVar(value=self.s.get("theme", ui_common.THEME))
        ttk.Button(top, text="Edit", width=5, command=lambda: ui_common.theme_editor(self.root, self._theme_saved)).pack(
            side="right", padx=(4, 0))
        cb = ttk.Combobox(top, textvariable=self.v_theme, values=list(ui_common.THEMES), width=14, state="readonly")
        cb.configure(postcommand=lambda: cb.configure(values=ui_common.theme_names()))
        cb.pack(side="right")
        cb.bind("<<ComboboxSelected>>", lambda e: self._theme_pick(self.v_theme.get()))
        tk.Label(top, text="Theme", bg=BG, fg=DIM, font=UI_FONT).pack(side="right", padx=(12, 4))
        self.v_spectrum = tk.BooleanVar(value=bool(self.s.get("spectrum", True)))
        ttk.Checkbutton(top, text="Spectrum", variable=self.v_spectrum, command=self._spectrum_pick,
                        style="Bar.TCheckbutton").pack(
            side="right", padx=(12, 0))
        self.v_wave = tk.BooleanVar(value=bool(self.s.get("waveform", False)))
        self.wave = getattr(self, "wave", None) or ui_common.LiveWaveform()  # kept across a theme change
        ttk.Checkbutton(top, text="Waveform", variable=self.v_wave, command=self._wave_pick,
                        style="Bar.TCheckbutton").pack(side="right", padx=(12, 0))
        self.v_lyrics = tk.BooleanVar(value=self.lyr.on)
        ttk.Checkbutton(top, text="Lyrics", variable=self.v_lyrics,
                        style="Bar.TCheckbutton").pack(side="right", padx=(12, 0))
        self.v_lyrics.trace_add("write", lambda *a: self.lyr.set_on(self.v_lyrics.get()))
        self.v_effects = tk.BooleanVar(value=bool(self.s.get("effects", True)))
        ui_common.EFFECTS = self.v_effects.get()
        ttk.Checkbutton(top, text="Effects", variable=self.v_effects, command=self._effects_pick,
                        style="Bar.TCheckbutton").pack(side="right")
        ttk.Entry(top, textvariable=self.v_nick, width=22).pack(side="right")
        tk.Label(top, text="Your name", bg=BG, fg=DIM, font=UI_FONT).pack(side="right", padx=(0, 4))

        lcd_wrap = tk.Frame(r, bg=EDGE, padx=2, pady=2)
        lcd_wrap.pack(fill="x", padx=8, pady=6)
        self.lcd = tk.Canvas(lcd_wrap, height=ui_common.px(self._lcd_h()), bg=LCD_BG, highlightthickness=0)
        self.lcd.wide = True  # badge and VU fill their columns
        self.lcd.pack(fill="x")

        # transport row, volume on the right like a player
        bar = tk.Frame(r, bg=BG)
        bar.pack(fill="x", padx=8)
        # icons drawn in each button's text colour (rebuilt with the theme)
        self.icons = ui_common.button_icons((("play", "Air"), ("stop", "Stop"), ("next", "Next"), ("random", "Next"),
                                             ("mute", "Mute"), ("unmute", "Mute"), ("restart", "Restart")))
        muted = getattr(self.client.player, "muted", False)
        for text, icon, style, cmd in (("Play", "play", "Air", lambda: self.play("Play button")),
                                       ("Stop", "stop", "Stop", self.stop),
                                       ("Next", "next", "Next", lambda: self.next_station(False)),
                                       ("Random", "random", "Next", lambda: self.next_station(True)),
                                       ("Unmute" if muted else "Mute", "unmute" if muted else "mute", "Mute",
                                        self.toggle_mute),
                                       ("Restart", "restart", "Restart", self.restart)):
            b = ttk.Button(bar, text=" " + text, image=self.icons[icon], compound="left", style=f"{style}.TButton",
                           width=8, padding=(6, 3), command=cmd)
            b.pack(side="left", padx=(0, 4))
            if style == "Mute":
                self.b_mute = b
        self.v_vol = tk.DoubleVar(value=float(self.s["volume_db"]))
        self.vol_lbl = tk.Label(bar, text="", bg=BG, fg=LCD, font=LCD_FONT, width=8, anchor="w", cursor="hand2")
        self.vol_lbl.pack(side="right")
        self.vol_lbl.bind("<Double-Button-1>", lambda ev: self.v_vol.set(0.0))
        # slider placed (not packed) so following the out combobox width cannot grow the window
        vbox = tk.Frame(bar, bg=BG, width=110)
        vbox.pack_propagate(False)
        vbox.pack(side="right", padx=4, fill="both", expand=True)
        vs = volume_scale(vbox, self.v_vol, length=60)
        vbox.configure(height=vs.winfo_reqheight())
        vol_txt = tk.Label(vbox, text="VOLUME", bg=BG, fg=DIM, font=UI_FONT)

        mix = tk.Frame(r, bg=BG)
        mix.pack(fill="x", padx=8, pady=(8, 0))
        tk.Label(mix, text="Call ID", bg=BG, fg=DIM, font=UI_FONT).pack(side="left")
        self.v_call = tk.StringVar(value=self.s["call_id"])
        e = ttk.Entry(mix, textvariable=self.v_call, width=34)
        e.pack(side="left", padx=4)
        e.bind("<Return>", lambda ev: self.play("Enter"))
        ttk.Button(mix, text="Save station", width=12, command=self._save_call).pack(side="left", padx=4)
        tk.Label(mix, text="AUDIO QUALITY", bg=BG, fg=DIM, font=UI_FONT).pack(side="left", padx=(8, 0))
        self.v_quality = tk.StringVar(value=self.s["quality"] if self.s["quality"] in rc.PROFILES else "SHQ")
        ttk.Combobox(mix, textvariable=self.v_quality, values=list(rc.PROFILES), width=7,
                     state="readonly").pack(side="left", padx=4)
        tk.Label(mix, text="buffer", bg=BG, fg=DIM, font=UI_FONT).pack(side="left", padx=(8, 0))
        self.v_buf = tk.StringVar(value=str(self.s["buffer_s"]))
        ttk.Spinbox(mix, from_=0.5, to=10, increment=0.5, width=4, textvariable=self.v_buf).pack(side="left", padx=4)
        tk.Label(mix, text="s", bg=BG, fg=DIM, font=UI_FONT).pack(side="left")
        self.v_level = tk.BooleanVar(value=bool(self.s.get("leveler", True)))
        ttk.Checkbutton(mix, text="Leveler", variable=self.v_level).pack(side="left", padx=(12, 0))
        tk.Label(mix, text="AUDIO OUT:", bg=BG, fg=DIM, font=UI_FONT).pack(side="left", padx=(12, 0))
        self.v_dev = tk.StringVar(value=self.s["device"] or "default")
        out = ttk.Combobox(mix, textvariable=self.v_dev, values=self._devices(), width=16, state="readonly")
        out.pack(side="left", padx=4, fill="x", expand=True)

        def fit_vol(_ev=None):
            # label right beside the slider, not at the far left of the free space
            w = max(60, min(out.winfo_width(), vbox.winfo_width() - vol_txt.winfo_reqwidth() - 6))
            vs.place(relx=1, rely=0.5, anchor="e", width=w)
            vol_txt.place(relx=1, x=-w - 6, rely=0.5, anchor="e")
        out.bind("<Configure>", fit_vol, add="+")
        vbox.bind("<Configure>", fit_vol, add="+")
        for v in (self.v_vol, self.v_buf, self.v_dev, self.v_quality, self.v_call, self.v_nick, self.v_level):
            v.trace_add("write", lambda *a: self._changed())
        self.v_quality.trace_add("write", lambda *a: self.client.set_quality(self.v_quality.get()))
        self.client.set_quality(self.v_quality.get())
        self._changed()

        nb = ttk.Notebook(r)
        self.nb = nb
        nb.pack(fill="both", expand=True, padx=8, pady=8)
        nb.add(self._tab_stations(nb), text="Stations")
        nb.add(self._tab_chat(nb), text="RRC Chat")
        self.cmd_tab = self._tab_commands(nb)
        nb.add(self.cmd_tab, text="LXMF Commands")
        nb.add(self._tab_mystats(nb), text="My stats")
        nb.bind("<<NotebookTabChanged>>", lambda ev: nb.select() == str(self.cmd_tab) and self._cmd_pick_current())
        f = ttk.Frame(nb, padding=4)
        self.logbox = LogBox(f)
        nb.add(f, text="Log")
        nb.add(about_tab(nb, "radio-lxst player", rc.__version__, "client"), text="About")

        # usage in its own label beside status, as in the station
        # packed before the tabs: a taller display squeezes the tabs, not this row
        self.status_row = tk.Frame(r, bg=BG)
        self.status_row.pack(side="bottom", fill="x", padx=10, pady=(0, 6), before=nb)
        self.usage = tk.Label(self.status_row, text="", bg=BG, fg=DIM, font=UI_FONT)
        self.usage.pack(side="right")
        self.status = tk.Label(self.status_row, text="", bg=BG, fg=DIM, font=UI_FONT, anchor="w", cursor="hand2")
        self.status.pack(side="left")
        # our LXMF address: the one a station adds with Set admin
        self.status_lx = tk.Label(self.status_row, text="", bg=BG, fg=DIM, font=UI_FONT, anchor="w", cursor="hand2")
        self.status_lx.pack(side="left", fill="x", expand=True, padx=(12, 0))
        self.status_lx.bind("<Button-1>", lambda ev: self.cmds and self.copied("LXMF address", self.cmds.address))
        usage_watch(r.winfo_toplevel(), self.usage)
        self.status.bind("<Button-1>", lambda ev: self.copied("client ID", self.client.identity.hash.hex()))
        # click on the CALL ID line of the display copies it
        self.lcd.tag_bind("cid", "<Button-1>", lambda ev: self.snap["call_id"] and
                          self.copied("Call ID", self.snap["call_id"]))
        self.lyr.bind(self.lcd)
        self.lyr.rebuilt()

    def _tab_stations(self, nb):
        f = ttk.Frame(nb, padding=6)
        cols = ("fav", "name", "air", "sub", "lst", "q", "rx", "kbps", "np", "cid", "hops", "ver", "heard")
        box, self.tree = ui_common.tree_box(f, columns=cols, show="headings", height=8)
        # thin line under the favourites
        self.fav_line = tk.Frame(self.tree, height=1, bg=DIM)
        self.tree.on_scroll = self._place_fav_line
        for c, t, w in (("fav", "★", 26), ("name", "Station", 160), ("air", "", 34), ("sub", "Sub", 36), ("lst", "Listeners", 75),
                        ("q", "Quality", 55), ("rx", "Receiving", 120), ("kbps", "kbit/s", 50),
                        ("np", "Now playing", 95), ("cid", "Call ID", 255), ("hops", "Hops", 40), ("ver", "Version", 55),
                        ("heard", "Heard", 54)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="center" if c == "fav" else "e" if c in ("lst", "hops", "kbps")
                             else "w")
        box.pack(fill="both", expand=True)
        self.tree.bind("<Double-Button-1>", self._tune_clicked)
        self.tree.bind("<Button-1>", self._star_clicked, add="+")
        self.tree.bind("<Button-3>", self._station_menu)
        self.tree.bind("<Control-c>", lambda ev: self._copy_selected())
        ui_common.keep_columns(self.tree, self.s, "stations_fit", self._changed,
                               cap={"np": 260})  # after the bindings above
        row = ttk.Frame(f)  # before the list: a short tab squeezes the list, not the buttons
        row.pack(side="bottom", fill="x", pady=(6, 0), before=box)
        ttk.Button(row, text="Listen", command=lambda: self._tune_selected("Listen button")).pack(side="left")
        ttk.Button(row, text="Copy Call ID", command=self._copy_selected).pack(side="left", padx=6)
        ttk.Button(row, text="Forget", command=self._forget_selected).pack(side="left")
        ttk.Button(row, text="Refresh", command=lambda: self.dir.refresh(self._playing_cid())).pack(side="left", padx=6)
        self.v_auto = tk.BooleanVar(value=bool(self.s.get("autoplay")))
        ttk.Checkbutton(row, text="Play last station at start", variable=self.v_auto).pack(side="right")
        self.v_auto.trace_add("write", lambda *a: self._changed())
        self.v_reconnect = tk.BooleanVar(value=bool(self.s.get("reconnect", True)))
        ttk.Checkbutton(row, text="Retry on hang up", variable=self.v_reconnect).pack(
            side="right", padx=(0, 10))
        self.v_reconnect.trace_add("write", lambda *a: self._changed())
        self.client.reconnect = self.v_reconnect.get()
        # stations off air for hours leave the list: no more status and path requests for them
        row2 = ttk.Frame(f)  # before fg: a frame made earlier would hide it; packed only while fg is in it
        fg = ttk.Frame(f)
        ttk.Label(fg, text="hours").pack(side="right", padx=(4, 0))
        self.v_forget_h = tk.StringVar(value=str(self.s.get("forget_hours", 6)))
        ttk.Spinbox(fg, from_=1, to=72, width=3, textvariable=self.v_forget_h).pack(side="right")
        self.v_forget = tk.BooleanVar(value=bool(self.s.get("forget_off", True)))
        ttk.Checkbutton(fg, text="Forget stations off air for more than", variable=self.v_forget).pack(side="right")
        for v in (self.v_forget, self.v_forget_h):
            v.trace_add("write", lambda *a: self._changed())

        def place_forget_row(_ev=None):
            # same row as the buttons when it fits, a row of its own in a narrow window
            inline = fg.winfo_manager() and fg.pack_info().get("in") == row
            need = row.winfo_reqwidth() + (0 if inline else fg.winfo_reqwidth() + 10)
            fits = need <= f.winfo_width() - 4
            if fits and not inline:
                fg.pack(in_=row, side="right", padx=(0, 10))
                row2.pack_forget()  # empty it would keep its old height: a blank row under the buttons
            elif not fits and (inline or not fg.winfo_manager()):
                row2.pack(side="bottom", fill="x", before=row)
                fg.pack(in_=row2, side="right", pady=(4, 0))

        fg.pack(in_=row, side="right", padx=(0, 10))
        f.bind("<Configure>", place_forget_row, add="+")
        return f

    def _forget_hours(self):
        try:
            return max(1, min(72, int(float(self.v_forget_h.get()))))
        except (ValueError, tk.TclError):
            return int(self.s.get("forget_hours", 6))

    def _forget_off(self):
        if not self.s.get("forget_off", True) or self.cmds is None:
            return  # subscriptions not known yet: they must not go
        h = int(self.s.get("forget_hours", 6))
        keep = {cid for cid in list(self.dir.stations) if self.cmds and self.cmds.subscribed(cid)}
        keep |= self._playing_cid()
        gone = self.dir.forget_off(h, keep)
        if gone:
            self.log(f"Forgot {len(gone)} station(s) off air for more than {h} h: {', '.join(gone)}")

    def _tab_chat(self, nb):
        """RRC Chat: the player as a peer in a room (the station's, offered with Join, or any other)."""
        import station_rrc as sr
        f = ttk.Frame(nb, padding=6)
        s = self.s
        self.v_ch_on = tk.BooleanVar(value=bool(s.get("chat_on")))
        self.v_ch_hub = tk.StringVar(value=s.get("chat_hub") or "")
        self.v_ch_room = tk.StringVar(value=s.get("chat_room") or "")
        self.v_ch_nick = tk.StringVar(value=s.get("chat_nick") or s.get("nick") or "")

        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Checkbutton(row, text="Chat on RRC", variable=self.v_ch_on).pack(side="left")
        self.ch_state = ttk.Label(row, text="", style="Dim.TLabel")
        self.ch_state.pack(side="left", padx=10)
        self.v_ch_font = tk.StringVar(value=str(s.get("chat_size") or ui_common.CHAT_SIZE))
        ttk.Combobox(row, textvariable=self.v_ch_font, values=[str(n) for n in range(8, 21)], width=3,
                     state="readonly").pack(side="right")
        ttk.Label(row, text="Text size").pack(side="right", padx=(0, 6))
        self.v_ch_font.trace_add("write", lambda *a: self._chat_font())

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(4, 0))
        ttk.Label(row, text="Hub").pack(side="left")
        self.ch_hub_cb = ttk.Combobox(row, textvariable=self.v_ch_hub, width=46, postcommand=self._chat_hub_list)
        self.ch_hub_cb.pack(side="left", padx=(6, 0))
        self.ch_hub_cb.bind("<<ComboboxSelected>>", lambda e: self.v_ch_hub.set(sr.hub_hash(self.v_ch_hub.get())))
        ttk.Button(row, text="Save", command=self._chat_hub_save).pack(side="left", padx=(6, 0))
        ttk.Button(row, text="Forget", command=self._chat_hub_forget).pack(side="left", padx=(4, 0))
        ttk.Label(row, text="Room  #").pack(side="left", padx=(12, 0))
        ttk.Entry(row, textvariable=self.v_ch_room, width=18).pack(side="left")
        ttk.Label(row, text="Nick").pack(side="left", padx=(12, 4))
        ttk.Entry(row, textvariable=self.v_ch_nick, width=18).pack(side="left")
        ttk.Label(row, text="empty = Your name", style="Dim.TLabel").pack(side="left", padx=4)

        # the station on now has a room: offered here, joined only with the button
        self.ch_offer = ttk.Frame(f)
        self.ch_offer_lbl = ttk.Label(self.ch_offer, text="")
        self.ch_offer_lbl.pack(side="left")
        ttk.Button(self.ch_offer, text="Join", command=self._chat_join_station).pack(side="left", padx=(10, 0))
        self.ch_offer_at = None

        self._chat_font()
        self.ch_view = ui_common.ChatView(f, self._chat_menu)
        self.ch_box = self.ch_view.box
        self.ch_box.pack(fill="both", expand=True, pady=(6, 0))
        self.ch_text = self.ch_view.text

        row = ttk.Frame(f)  # before the text: a short tab squeezes the text, not the input
        row.pack(side="bottom", fill="x", pady=(4, 0), before=self.ch_box)
        self.v_ch_say = tk.StringVar()
        entry = ttk.Entry(row, textvariable=self.v_ch_say)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Return>", lambda e: self._chat_send())
        ttk.Button(row, text="Send", command=self._chat_send).pack(side="left", padx=(6, 0))

        self.ch_shown = 0  # last line seq on screen (0 after a theme change: the lines come back)
        self._ch_job = None
        self.v_ch_on.trace_add("write", lambda *a: self._chat_changed())
        for v in (self.v_ch_hub, self.v_ch_room, self.v_ch_nick):  # typed: taken once the typing stops
            v.trace_add("write", lambda *a: self._chat_typed())
        # the nick follows Your name until it is changed here
        self.v_nick.trace_add("write", lambda *a: not self.s.get("chat_nick") and self.v_ch_nick.set(self.v_nick.get()))
        return f

    def _chat_font(self):
        """Chat text: the log font (follows the theme) at the size chosen, saved in the settings."""
        from tkinter import font as tkfont
        size = int(self.v_ch_font.get())
        base = tkfont.nametofont(ui_common.LOG_FONT).actual()
        try:
            # kept: a named font is deleted with its Python object, then size changes reach nothing
            self._ch_font = tkfont.Font(self.root, name="RadioChat", family=base["family"], size=size,
                                        weight=base["weight"], exists=False)
        except tk.TclError:
            tkfont.nametofont("RadioChat").configure(family=base["family"], size=size, weight=base["weight"])
        if self.s.get("chat_size") != size:
            self.s["chat_size"] = size
            self._changed()

    def _chat_typed(self):
        if self._ch_job:
            self.root.after_cancel(self._ch_job)
        self._ch_job = self.root.after(1200, self._chat_changed)

    def _chat_changed(self, now=False):
        import station_rrc as sr
        if self._ch_job:
            self.root.after_cancel(self._ch_job)
        self._ch_job = None
        nick = self.v_ch_nick.get().strip()[:32]
        self.s.update(chat_on=self.v_ch_on.get(), chat_hub=sr.hub_hash(self.v_ch_hub.get()),
                      chat_room=sr.norm_room(self.v_ch_room.get()),
                      chat_nick="" if nick in ("", self.v_nick.get().strip()) else nick)
        self._changed()  # saves the settings file
        self.chat.apply(now)

    def _chat_join_station(self):
        off = self.ch_offer_at
        if not off:
            return
        self.v_ch_hub.set(off[0])
        self.v_ch_room.set(off[1])
        self.v_ch_on.set(True)  # its trace applies it now
        self._chat_changed(now=True)  # also when it was already set and waiting to try again
        self.log(f"RRC chat: joining #{off[1]} on the hub {off[0]}")

    def _chat_hub_list(self):
        self.ch_hub_cb["values"] = self.chat.hub_choices()

    def _chat_hub_save(self):
        import station_rrc as sr
        h = sr.hub_hash(self.v_ch_hub.get())
        if not h:
            return self.log("Type or pick a hub address first (32 hex)")
        ch = self.chat
        name = (ch.hub_name if ch.want and ch.want[0] == h else "") or ch.heard.get(h, {}).get("name", "")
        hubs = [x for x in self.s.get("chat_hubs") or [] if sr.hub_hash(x.get("hash") if isinstance(x, dict) else x) != h]
        self.s["chat_hubs"] = [{"hash": h, "name": name}] + hubs
        self._changed()
        self.log(f"Hub {h} saved in the list" + (f" ({name})" if name else ""))

    def _chat_hub_forget(self):
        import station_rrc as sr
        h = sr.hub_hash(self.v_ch_hub.get())
        before = self.s.get("chat_hubs") or []
        self.s["chat_hubs"] = [x for x in before if sr.hub_hash(x.get("hash") if isinstance(x, dict) else x) != h]
        if len(self.s["chat_hubs"]) != len(before):
            self._changed()
            self.log(f"Hub {h} taken out of the saved list")

    def _chat_send(self):
        text = self.v_ch_say.get().strip()
        if not text:
            return
        if not self.chat.joined:
            return self.log("Not in a chat room now: " + self.chat.status_text())
        self.v_ch_say.set("")
        self.ch_view.to_end()  # your own line is always shown
        threading.Thread(target=self.chat.say, args=(text,), daemon=True).start()  # sends wait their gap: not in Tk

    def _chat_menu(self, ev):
        try:
            sel = self.ch_text.get("sel.first", "sel.last")
        except tk.TclError:
            sel = ""
        context_menu(self.root, ev, [("Copy", lambda: copy_text(self.root, sel) if sel else None),
                                     ("Clear the window", self._chat_clear)])

    def _chat_clear(self):
        self.ch_view.clear()

    def _chat_refresh(self, snap):
        ch = self.chat
        self.ch_state.configure(text=ch.status_text())
        # the station's room, while it is not the one we are in
        off = snap.get("chat") if snap["state"] == "playing" else None
        off = off if off and not (ch.want == off and ch.joined) else None
        if off != self.ch_offer_at:
            self.ch_offer_at = off
            if off:
                hub = ch.heard.get(off[0], {}).get("name", "")
                self.ch_offer_lbl.configure(text=f"{snap['name'] or 'This station'} chats in #{off[1]} on the hub "
                                                 f"{off[0]}" + (f" ({hub})" if hub else ""))
                self.ch_offer.pack(fill="x", pady=(6, 0), before=self.ch_box)
            else:
                self.ch_offer.pack_forget()
        self.ch_view.set_members(ch.members, ch.joined)
        new = ch.since(self.ch_shown)
        if new:
            self.ch_view.add(new)
            self.ch_shown = new[-1][0]

    def _tab_commands(self, nb):
        # station autoresponder commands over LXMF, no free text
        f = ttk.Frame(nb, padding=6)
        row = ttk.Frame(f)
        row.pack(fill="x")
        tk.Label(row, text="Station", bg=BG, fg=DIM, font=UI_FONT).pack(side="left")
        self.v_cmd_st = tk.StringVar()
        self.cmd_box = ttk.Combobox(row, textvariable=self.v_cmd_st, width=70, state="readonly")
        self.cmd_box.pack(side="left", padx=6, fill="x", expand=True)
        self.v_cmd_st.trace_add("write", lambda *a: setattr(self, "cmd_shown", None))
        btns = ttk.Frame(f)
        btns.pack(fill="x", pady=(6, 4))
        self.cmd_btns = []
        for c in client_lxmf.COMMANDS:
            b = ttk.Button(btns, text=c.capitalize(), command=lambda c=c: self._send_cmd(c), state="disabled")
            b.pack(side="left", padx=(0, 4))
            self.cmd_btns.append(b)
        self.cmd_btns_on = False
        self.b_ann = ttk.Button(btns, text="Announce", command=self._announce, state="disabled")
        self.b_ann.pack(side="right")
        ttk.Button(btns, text="Clear", command=self._clear_cmds).pack(side="right", padx=(0, 4))
        # admin row at the bottom: only for the stations that told us we are admin
        self.cmd_admin = ttk.Frame(f)
        tk.Label(self.cmd_admin, text="Admin", bg=BG, fg=AMBER, font=UI_FONT).pack(side="left")
        self.v_admin_cmd = tk.StringVar()
        e = ttk.Entry(self.cmd_admin, textvariable=self.v_admin_cmd)
        e.pack(side="left", padx=(6, 2), fill="x", expand=True)
        e.bind("<Return>", lambda ev: self._send_admin())
        e.bind("<Down>", lambda ev: self.admin_drop.show())
        self.admin_entry = e
        ttk.Button(self.cmd_admin, text="Commands ▾", command=lambda: self.admin_drop.toggle()).pack(side="left", padx=(0, 4))
        ttk.Button(self.cmd_admin, text="Send", command=self._send_admin).pack(side="left")
        self.cmd_admin_on = False
        wrap = ttk.Frame(f)
        wrap.pack(fill="both", expand=True)
        self.cmd_wrap = wrap
        self.cmd_text = tk.Text(wrap, bg=LCD_BG, fg=LCD, font=LOG_FONT, relief="flat", wrap="word", height=8)
        sb = ttk.Scrollbar(wrap, command=self.cmd_text.yview)
        self.cmd_text.configure(yscrollcommand=sb.set, state="disabled")
        sb.pack(side="right", fill="y")
        self.cmd_text.pack(fill="both", expand=True)
        self.cmd_text.tag_configure("out", foreground=AMBER)
        self.cmd_text.tag_configure("dim", foreground=DIM)
        self.cmd_text.tag_configure("bad", foreground=RED)
        # admin presets: a list over the whole reply box, not a popdown mixed with the replies
        self.admin_drop = ui_common.CommandList(wrap, e, self.v_admin_cmd, client_lxmf.ADMIN_PRESETS)
        self.cmd_sub = tk.Label(btns, text="", bg=BG, fg=DIM, font=UI_FONT)
        self.cmd_sub.pack(side="right", padx=8)
        self.cmd_shown = None
        self.cmd_ids = {}
        return f

    def _start_cmds(self):
        # our LXMF address goes up only with its announce stamp made (in a child process, first start only)
        try:
            if not client_lxmf.load_ready(self.client.identity):
                self.stamping = True
                self.cmds_wait = ("making the announce stamp of your LXMF address: first start only, "
                                  "a few minutes in the background")
            ok = client_lxmf.ensure_stamp(self.client.identity)
            self.stamping = False
            if not ok:
                self.cmds_wait = "could not make the announce stamp, commands are off (see Log)"
                return
            self.cmds_go = True  # the router is made by _update: LXMRouter sets signal handlers, main thread only
        except Exception as e:
            self.cmds_wait = f"commands are off: {e}"
            RNS.log(f"LXMF commands off: {e}", RNS.LOG_ERROR)

    def _make_cmds(self):
        self.cmds_go = False
        try:
            self.cmds = client_lxmf.Commands(self.client.identity, os.path.join(HERE, "storage"),
                                             self.client.listener_name, self.dir)
            self.cmds.on_notice = lambda cid, text: self.notices.put((cid, text))
        except Exception as e:
            self.cmds_wait = f"commands are off: {e}"
            RNS.log(f"LXMF commands off: {e}", RNS.LOG_ERROR)

    def _cmd_station(self):
        """Call ID of the station picked (the list shows its LXMF address, the one that gets the messages)."""
        v = self.v_cmd_st.get()
        return self.cmd_ids.get(v.rsplit(" ", 1)[-1], "") if v else ""

    def _cmd_choices(self):
        rows = [(st.name or "?", st.call_id) for st in
                sorted(list(self.dir.stations.values()), key=lambda s: (not s.on_air, -s.heard))]
        cid = self.v_call.get().strip().lower()
        if len(cid) == 32 and cid not in self.dir.stations and all(ch in "0123456789abcdef" for ch in cid):
            rows.append(("?", cid))
        out = []
        for name, c in rows:
            lx = hash_of("lxmf.delivery", c)
            self.cmd_ids[lx] = c
            out.append(f"{name}  LXMF {lx}")
        return out

    def _cmd_pick_current(self):
        """Opening the tab: the station of the Call ID field (the one playing or picked last)."""
        self.cmd_box.configure(values=self._cmd_choices())
        cid = self.v_call.get().strip().lower()
        lx = next((k for k, v in self.cmd_ids.items() if v == cid), "")
        for v in self.cmd_box.cget("values"):
            if lx and v.endswith(" " + lx):
                self.v_cmd_st.set(v)
                return
        if not self.v_cmd_st.get() and self.cmd_box.cget("values"):
            self.v_cmd_st.set(self.cmd_box.cget("values")[0])

    def _send_cmd(self, cmd):
        cid = self._cmd_station()
        if not self.cmds:
            return self.log(f"Commands not ready: {self.cmds_wait}")
        if len(cid) != 32:
            return self.log("Pick a station first")
        self.cmds.set_name(self.client.listener_name)
        self.cmds.send(cid, cmd)

    def _send_admin(self, cmd=None):
        cid = self._cmd_station()
        line = cmd or self.v_admin_cmd.get().strip()
        if not (self.cmds and len(cid) == 32 and line and self.cmds.is_admin(cid)):
            return
        self.cmds.set_name(self.client.listener_name)
        self.cmds.send(cid, line, admin=True)
        if not cmd:
            self.v_admin_cmd.set("")

    def _clear_cmds(self):
        cid = self._cmd_station()
        if self.cmds and cid:
            self.cmds.clear(cid)

    def _draw_cmds(self):
        cid = self._cmd_station()
        key = (cid, self.cmds.revision) if self.cmds else ("wait", self.cmds_wait)
        if key == self.cmd_shown:
            return
        self.cmd_shown = key
        t = self.cmd_text
        t.configure(state="normal")
        t.delete("1.0", "end")
        if not self.cmds:
            t.insert("end", f"Commands: {self.cmds_wait}\n", "dim")
            t.configure(state="disabled")
            return
        rows = self.cmds.transcript(cid) if cid else []
        if not rows:
            t.insert("end", "Send a command to the station: the reply shows here.\n"
                            "Subscribe = a message when it goes on air (while this client is open).\n", "dim")
        for r in rows:
            when = time.strftime("%d/%m %H:%M", time.localtime(r["t"]))
            if r["dir"] == "out":
                st = r.get("state", "")
                t.insert("end", f"{when}  > {r['text']}", "out")
                t.insert("end", f"   {st}\n", "bad" if st.startswith("failed") else "dim")
            else:
                t.insert("end", f"{when}  ", "dim")
                t.insert("end", r["text"] + "\n\n")
        t.see("end")
        t.configure(state="disabled")
        admin = bool(cid) and self.cmds.is_admin(cid)
        if admin != self.cmd_admin_on:
            self.cmd_admin_on = admin
            if admin:
                self.cmd_admin.pack(side="bottom", fill="x", pady=(4, 0), before=self.cmd_wrap)
            else:
                self.admin_drop.frame.place_forget()
                self.cmd_admin.pack_forget()
        sub = self.cmds.subscribed(cid) if cid else None
        # what the station said to our last subscribe/unsubscribe
        self.cmd_sub.configure(text={True: "✓ Subscribed", False: "Not subscribed"}.get(sub, ""),
                               fg=LCD if sub else DIM)

    def _playing_cid(self):
        # the station we listen to tells its state inside the call: no status request for it
        return {self.client.call_id} if self.client.call_id and self.client.state == "playing" else set()

    def _station_menu(self, ev):
        cid = self.tree.identify_row(ev.y)
        if not cid:
            return
        self.tree.selection_set(cid)
        name = self.dir.name_of(cid)
        context_menu(self.root, ev, [
            ("Listen", lambda: self._tune_selected("menu")),
            None,
            ("Copy Call ID", lambda: self.copied("Call ID", cid)),
            ("Copy LXMF address", lambda: self.copied("LXMF address", hash_of("lxmf.delivery", cid))),
            ("Copy LXST destination", lambda: self.copied("LXST destination", hash_of("lxst.telephony", cid))),
            ("Copy name", lambda: self.copied("name", name)) if name else None,
            None,
            ("Remove from favourites" if self._is_fav(cid) else "Add to favourites", lambda: self._toggle_fav(cid)),
            ("Forget", self._forget_selected),
        ])

    def _is_fav(self, cid):
        st = self.dir.stations.get(cid)
        return bool(st and st.fav)

    def _toggle_fav(self, cid):
        st = self.dir.stations.get(cid)
        if st:
            st.fav = not st.fav
            self.dir.save()
            self.dir_dirty = True
            self.log(f"{st.name or cid} {'added to' if st.fav else 'removed from'} favourites")

    def _fill_stations(self, snap):
        playing = snap["call_id"] if snap["state"] == "playing" else None
        subbed = (lambda cid: self.cmds.subscribed(cid)) if self.cmds else (lambda cid: False)
        # fixed order: favourites, subscribed, the others, each by name (on/off air moves nothing)
        order = sorted(list(self.dir.stations.values()),
                       key=lambda s: (not s.fav, not s.fav and not subbed(s.call_id), (s.name or "?").casefold(),
                                      s.call_id))
        self._fav_last = next((s.call_id for s in reversed(order) if s.fav), None)
        self._fav_next = next((s.call_id for s in order if not s.fav), None)
        keep = set()
        for st in order:
            hops = st.hops
            me = st.call_id == playing  # what we get only on the station we listen to
            rx = ", ".join(x for x in (snap["q"].replace("Audio, ", ""),
                                        f"{snap['ms']} ms" if snap["ms"] else "") if x) if me else ""
            vals = ("★" if st.fav else "☆", st.name or "?", "ON" if st.on_air else "off",
                    "✓" if subbed(st.call_id) else "", st.listeners_text, st.quality, rx,
                    f"{snap['kbps']:.1f}" if me else "", st.now_playing, st.call_id,
                    hops if hops is not None else "", st.version, ago(st.heard))
            # updated in place: scroll position and selection stay
            if self.tree.exists(st.call_id):
                if tuple(str(x) for x in self.tree.item(st.call_id, "values")) != tuple(str(x) for x in vals):
                    self.tree.item(st.call_id, values=vals)
            else:
                self.tree.insert("", "end", iid=st.call_id, values=vals)
            if self.tree.index(st.call_id) != len(keep):
                self.tree.move(st.call_id, "", len(keep))
            keep.add(st.call_id)
        old = [i for i in self.tree.get_children() if i not in keep]
        if old:
            self.tree.delete(*old)
        for cid in self.sel_back:
            if self.tree.exists(cid):
                self.tree.selection_add(cid)
        self.sel_back = ()
        self._place_fav_line()

    def _place_fav_line(self):
        # on the edge between the last favourite and the next row, only when both are visible
        a, b = getattr(self, "_fav_last", None), getattr(self, "_fav_next", None)
        try:
            ba = self.tree.bbox(a) if a and self.tree.exists(a) else ""
            bb = self.tree.bbox(b) if b and self.tree.exists(b) else ""
        except tk.TclError:
            return
        if ba and bb:
            self.fav_line.place(x=0, y=bb[1] - 1, relwidth=1, height=1)
        else:
            self.fav_line.place_forget()

    def _star_clicked(self, ev):
        # one click on the star column: favourite on/off
        if self.tree.identify_region(ev.x, ev.y) == "cell" and self.tree.identify_column(ev.x) == "#1":
            cid = self.tree.identify_row(ev.y)
            if cid:
                self._toggle_fav(cid)

    def _copy_selected(self):
        sel = self.tree.selection()
        if sel:
            self.copied("Call ID", sel[0])

    def _announce(self):
        # our LXMF address, so stations know our key before we message them
        if self.cmds and self.cmds.announce_now():
            self.log(f"Announcing LXMF address {self.cmds.address}")
            self.dir_dirty = True

    def copied(self, what, text):
        copy_text(self.root, text)
        self.flash = (f"Copied {what}: {text}", time.time() + 3)
        self.status.configure(text=self.flash[0], fg=LCD)

    def _devices(self):
        return ["default"] + rc.list_devices()

    # actions
    def play(self, why=""):
        cid = self.v_call.get().strip().lower()
        if not cid:
            return self.log("Pick a station or paste a Call ID")
        self._changed()
        p = self.client.player
        p.prefill = self._buf()
        p.device = None if self.v_dev.get() == "default" else self.v_dev.get()
        self.client.tune(cid, rc.PROFILES.get(self.v_quality.get(), 0x60), self.dir.name_of(cid), why)

    def stop(self):
        self.client.hangup()

    def next_station(self, pick_random):
        # only stations on air, never the one playing; by name, the list itself reorders as stations are heard
        cur = self.client.call_id or self.v_call.get().strip().lower()
        on = sorted((s for s in list(self.dir.stations.values()) if s.on_air),
                    key=lambda s: ((s.name or "").lower(), s.call_id))
        others = [s for s in on if s.call_id != cur]
        if not others:
            self.flash = ("No other station on air", time.time() + 3)
            self.status.configure(text=self.flash[0], fg=AMBER)
            return
        if pick_random:
            pick = random.choice(others)
        else:
            ids = [s.call_id for s in on]
            pick = on[(ids.index(cur) + 1) % len(on)] if cur in ids else others[0]
        self.v_call.set(pick.call_id)
        if self.tree.exists(pick.call_id):
            self.tree.selection_set(pick.call_id)
            self.tree.see(pick.call_id)
        self.play("Random button" if pick_random else "Next button")

    def toggle_mute(self):
        # quick pause: the call stays up, only the audio out goes silent
        p = self.client.player
        p.muted = not p.muted
        self.b_mute.configure(text=" Unmute" if p.muted else " Mute",
                              image=self.icons["unmute" if p.muted else "mute"])
        self.log("Muted" if p.muted else "Unmuted")

    def _tune_selected(self, why=""):
        sel = self.tree.selection()
        if sel:
            self.v_call.set(sel[0])
            self.play(why)

    def _tune_clicked(self, ev):
        # the row under the mouse, not the selection: the list may have been redrawn between the clicks
        cid = self.tree.identify_row(ev.y)
        if cid and self.tree.identify_column(ev.x) != "#1":  # the star column only toggles the favourite
            self.tree.selection_set(cid)
            self.v_call.set(cid)
            self.play("double click")

    def _tab_mystats(self, nb):
        f = ttk.Frame(nb, padding=6)
        self.ms_tree = ttk.Treeview(f, columns=("what", "today", "all"), show="headings", height=8)
        for c, t, w, a in (("what", "", 150, "w"), ("today", "Today", 100, "e"), ("all", "All time", 190, "e")):
            self.ms_tree.heading(c, text=t)
            self.ms_tree.column(c, width=w, anchor=a, stretch=c == "what")
        self.ms_tree.pack(side="left", fill="both", expand=True)
        self.ms_top = ttk.Treeview(f, columns=("n", "time", "name"), show="headings", height=8)
        for c, t, w, a in (("n", "Listens", 55, "e"), ("time", "Time", 75, "e"), ("name", "Most listened", 200, "w")):
            self.ms_top.heading(c, text=t)
            self.ms_top.column(c, width=w, anchor=a, stretch=c == "name")
        ui_common.keep_columns(self.ms_tree, self.s, "mystats", self._changed, "what")
        ui_common.keep_columns(self.ms_top, self.s, "mytop", self._changed, "name")
        self.ms_top.pack(side="left", fill="both", expand=True, padx=(8, 0))
        self.ms_shown = {}
        return f

    def _mystats_refresh(self):
        rows = {f"r{i}": v for i, v in enumerate(self.mystats.rows())}
        rows.update({f"t{i}": v for i, v in enumerate(self.mystats.top())})
        for iid in [k for k in self.ms_shown if k not in rows]:
            (self.ms_tree if iid[0] == "r" else self.ms_top).delete(iid)
            del self.ms_shown[iid]
        for iid, vals in rows.items():
            if self.ms_shown.get(iid) == vals:
                continue  # only the rows that changed
            tree = self.ms_tree if iid[0] == "r" else self.ms_top
            if iid in self.ms_shown:
                tree.item(iid, values=vals)
            else:
                tree.insert("", "end", iid=iid, values=vals)
            self.ms_shown[iid] = vals

    def _save_call(self):
        cid = self.v_call.get().strip().lower()
        added = self.dir.add(cid)
        if added is False:
            self.log("Save: not a Call ID (32 hex characters)")
        elif added is None:
            self.log(f"Save: {self.dir.name_of(cid) or cid} is already in the list")
        else:
            self.log(f"Saved {cid} in the stations list, asking its name and state")
            self.dir.poll(self._playing_cid())

    def _forget_selected(self):
        for cid in self.tree.selection():
            self.dir.stations.pop(cid, None)
        self.dir.save()
        self.dir_dirty = True

    def _buf(self):
        try:
            return max(0.5, min(10.0, float(self.v_buf.get())))
        except ValueError:
            return 3.0

    def _theme_pick(self, name):
        self.s["theme"] = name
        self._changed()  # saves the settings file
        if name != ui_common.THEME:
            self.root.after_idle(self._retheme, name)  # not inside the combobox's own event

    def _theme_saved(self, name):
        """From the theme editor: rebuild even when it is the theme in use (its colours changed)."""
        self.s["theme"] = name
        self._changed()
        self.root.after_idle(self._retheme, name)

    def _size_pick(self, size):
        self.s["ui_size"] = size
        self._changed()
        if size != ui_common.UI_SIZE:
            ui_common.UI_SIZE = size
            self.root.after_idle(self._retheme, ui_common.THEME)  # same rebuild as a new theme
            self.root.after_idle(lambda: self.root.minsize(ui_common.px(800), ui_common.px(600)))

    def _retheme(self, name):
        """New colours and fonts without a restart: the widgets are made again, the call and RNS go on."""
        global BADGES
        ui_common.apply_theme(name)
        g = globals()
        for k in COLOURS:
            g[k] = getattr(ui_common, k)
        BADGES = badges()
        tab, sel = self.nb.index("current"), self.tree.selection()
        cmd_st, admin = self.v_cmd_st.get(), self.v_admin_cmd.get()
        log = self.logbox.text.get("1.0", "end-1c")
        shown = [b for b in self.bars if b.winfo_ismapped()]
        for b in self.bars:
            b.pack_forget()
        for w in self.root.winfo_children():
            if w not in self.bars and not isinstance(w, tk.Menu):
                w.destroy()
        apply_style(self.root)
        self.root.configure(bg=BG)
        self._build()
        self.bars[0].configure(bg=ui_common.PANEL, fg=AMBER)
        for b in self.bars:
            b.before = self.status_row
        for b in shown:
            b.pack(fill="x", padx=8, pady=(0, 4), before=self.status_row)
        self.nb.select(tab)
        self.v_cmd_st.set(cmd_st)
        self.v_admin_cmd.set(admin)
        if log:
            self.logbox.add(log)
        self.sel_back = sel
        self.dir_dirty = True
        self.log(f"Theme {name}")

    def _changed(self):
        g = round(float(self.v_vol.get()) * 2) / 2
        self.client.player.volume_db = g
        self.client.player.level_on = self.s["leveler"] = self.v_level.get()
        self.vol_lbl.configure(text=f"{g:+.1f} dB")
        self.s.update({"call_id": self.v_call.get().strip(), "quality": self.v_quality.get(), "volume_db": g,
                       "buffer_s": self._buf(), "device": "" if self.v_dev.get() == "default" else self.v_dev.get(),
                       "autoplay": self.v_auto.get() if hasattr(self, "v_auto") else bool(self.s.get("autoplay")),
                       "nick": self.v_nick.get().strip()[:32]})
        if hasattr(self, "v_reconnect"):
            self.s["reconnect"] = self.client.reconnect = self.v_reconnect.get()
        if hasattr(self, "v_forget"):
            self.s["forget_off"], self.s["forget_hours"] = self.v_forget.get(), self._forget_hours()
        self.client.set_nick(self.s["nick"])
        try:
            with open(SETTINGS, "w", encoding="utf-8") as f:
                json.dump(self.s, f, indent=2)
        except OSError:
            pass

    def _logline(self, line):
        self.logq.put(line)
        if LOGFILE:
            try:
                LOGFILE.write(time.strftime("%Y-%m-%d ") + line + "\n")
                LOGFILE.flush()
            except Exception:
                pass

    def log(self, msg):
        self.logq.put(f"[{time.strftime('%H:%M:%S')}] {msg}")

    def _restore_geometry(self):
        # last size and place; first start wide enough for the station list
        r = self.root
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        ui_common.restore_geometry(r, self.s.get("geometry"), self.s.get("zoomed"),
                                   f"{min(1250, int(sw * 0.9))}x{min(680, int(sh * 0.9))}",
                                   (ui_common.px(800), ui_common.px(600)))
        ui_common.track_geometry(r, self._geometry_changed)

    def _geometry_changed(self, geo, zoomed):
        kv = {"zoomed": zoomed, **({"geometry": geo} if geo else {})}
        self.s.update(kv)
        ui_common.merge_json(SETTINGS, kv)

    def _save_geometry(self):
        geo, zoomed = ui_common.window_place(self.root)
        self.s["zoomed"] = zoomed
        if geo:
            self.s["geometry"] = geo

    def quit(self):
        self._save_geometry()
        self._changed()
        self.mystats.save()
        try:
            self.chat.stop()  # leaves the room
            self.client.hangup()
        except Exception:
            pass
        self.root.destroy()
        stop_children()
        os._exit(0)

    def restart(self):
        """Same interpreter and arguments as now (pythonw from the .bat, python from a terminal): the new one waits for the lock."""
        import subprocess
        env = dict(os.environ, RADIO_LXST_RESTART="1")
        try:
            subprocess.Popen([sys.executable] + sys.argv, cwd=os.getcwd(), env=env)
        except Exception as e:
            self.log(f"Restart failed: {e}")
            return
        self.quit()

    # refresh
    def _gui_error(self, exc, val, tb):
        # under pythonw nobody sees a traceback: Log tab and client.log, once per distinct error
        import traceback
        text = "".join(traceback.format_exception(exc, val, tb)).rstrip()
        seen = self.__dict__.setdefault("_errors_seen", set())
        if text in seen:
            return
        seen.add(text)
        for ln in text.splitlines():
            self._logline(f"[{time.strftime('%H:%M:%S')}] [Error]    GUI {ln}")

    def _log_drops(self, s):
        """Buffer drops, sound card gaps, full buffer: in the Log when they grow (every ~6 s), not on the display."""
        now = (s["underruns"], s["card_gaps"], s.get("overflows") or 0, s.get("concealed") or 0)
        old = getattr(self, "_drops", None)
        self._drops = now
        if not old or any(n < o for n, o in zip(now, old)):
            return  # first look or a new player: counters from zero
        what = [f"{n - o} {t}" for n, o, t in zip(now, old, ("buffer drops", "sound card gaps", "full buffer",
                                                               "lost packets filled")) if n > o]
        if what:
            self.log("Audio: " + ", ".join(what) + f" (total drops {now[0]}, card {now[1]}, full {now[2]}, lost {now[3]})")

    def _update(self):
        try:
            self._update_once()
        except Exception:
            self._gui_error(*sys.exc_info())
        finally:
            self.root.after(120, self._update)  # one error must not stop the display

    def _update_once(self):
        self.tick += 1
        snap = self.client.snapshot()
        self.snap = snap
        if self.tick % 50 == 0:
            self._log_drops(snap)
        rows = self.client.player.recent(0.13)  # every chunk since the last refresh: no peak missed
        self._feed_wave(snap, rows)
        if self.tick % 4 == 0:
            self._chat_refresh(snap)
        for i in (0, 1):
            lv = max((r[1 + i] for r in rows), default=0.0) if snap["player"] == "playing" else 0.0
            self.vu[i] = lv if lv > self.vu[i] else self.vu[i] * 0.8
        self.lyr.tick(snap)
        self._draw_lcd()

        if self.tick % 500 == 1:  # about once a minute, also right after the start
            self._forget_off()
        if self.tick % 8 == 0:
            self.dir.poll(self._playing_cid())
            self.mystats.tick(snap, list(self.dir.stations.values()))
            self._mystats_refresh()
        if self.tick % 8 == 0 or self.dir_dirty:
            self.dir_dirty = False
            st = self.dir.stations.get(snap["call_id"])
            if st is None and snap["state"] == "playing" and snap["listeners"] is not None:
                # tuned in by Call ID before hearing its announce: it goes in the list too
                st = self.dir.stations[snap["call_id"]] = rc.Station(snap["call_id"], snap["name"])
                self.dir.save()
            if st and snap["state"] == "playing" and snap["listeners"] is not None:
                # keep the list in step with what the station tells us in the call
                st.name = snap["name"] or st.name
                st.listeners, st.now_playing, st.heard = snap["listeners"], snap["track"], time.time()
                st.on_air, st.slots = True, snap["slots"]
                st.set_air(True)
                st.kbps = snap["kb"] or st.kbps
                st.version = snap["v"] or st.version
            gone = snap["state"] == "ended" or (snap["state"] == "failed" and
                                                 snap["message"] in ("station off air", "station offline"))
            if st and gone and self._marked_off != st.call_id:
                # once per hang up: later status answers (station back on air) must not be undone
                self._marked_off = st.call_id
                self.dir.mark_off(st.call_id)
            if not gone:
                self._marked_off = None
            self._fill_stations(snap)
            self.cmd_box.configure(values=self._cmd_choices())
            aw = self.cmds.announce_wait() if self.cmds else 0
            self.b_ann.configure(text=f"Announce in {hms(aw)}" if aw else "Announce",
                                 state="normal" if self.cmds and not aw else "disabled")
            if time.time() > self.flash[1]:
                self.status.configure(text=f"Reticulum {'LOST' if rns_lost() else 'ok'}   stations {len(self.dir.stations)}   "
                                           f"client {self.client.identity.hash.hex()}", fg=DIM)
                self.status_lx.configure(text=f"LXMF {self.cmds.address}" if self.cmds else "LXMF preparing...")

        if self.cmds_go:
            self._make_cmds()
        try:
            while True:
                # a station we subscribed to tells it is on air: shown for a while in the status bar and the log
                cid, text = self.notices.get_nowait()
                self.client.station_back(cid)
                name = self.dir.name_of(cid) or cid
                line = f"{ICONS['radio']} {name}: {' '.join(text.split())}"
                self.log(line)
                self.flash = (line[:120], time.time() + 30)
                self.status.configure(text=self.flash[0], fg=AMBER)
                self.status_lx.configure(text="")  # back with the address when the notice is over
                self.dir_dirty = True
        except queue.Empty:
            pass
        self._draw_cmds()
        if bool(self.cmds) != self.cmd_btns_on:
            # grey until our LXMF address is up (its announce stamp made)
            self.cmd_btns_on = bool(self.cmds)
            for b in self.cmd_btns:
                b.configure(state="normal" if self.cmd_btns_on else "disabled")
        try:
            while True:
                self.logbox.add(self.logq.get_nowait())
        except queue.Empty:
            pass

    def _effects_pick(self):
        self.s["effects"] = ui_common.EFFECTS = self.v_effects.get()
        self._changed()

    def _lcd_h(self):
        return ui_common.LCD_H + (ui_common.PWAVE_EXTRA if self.v_wave.get() else 0) + self.lyr.band_h()

    def _lyrics_layout(self):
        """Lyrics switched or moved: display height and settings follow."""
        if self.v_lyrics.get() != self.lyr.on:
            self.v_lyrics.set(self.lyr.on)
        self.lcd.configure(height=ui_common.px(self._lcd_h()))
        self._changed()

    def _wave_pick(self):
        self.s["waveform"] = self.v_wave.get()
        self._changed()
        self.lcd.configure(height=ui_common.px(self._lcd_h()))

    def _feed_wave(self, snap, rows):
        """Levels heard since the last refresh into the waveform of the track on now."""
        import math
        prog = snap["progress"]
        if not (self.v_wave.get() and prog and snap["player"] == "playing" and rows):
            return
        peak = max(max(r[1], r[2]) for r in rows)
        n = sum(r[3] for r in rows)
        mean = math.sqrt(sum(r[4] for r in rows) / n) if n else 0.0
        self.wave.add((snap["track"], prog[1]), prog[0], prog[1], peak, min(peak, mean))

    def _spectrum_pick(self):
        self.s["spectrum"] = self.v_spectrum.get()
        self._changed()  # saves the settings file
        self.spectrum = ui_common.Spectrum(rc.SAMPLE_RATE)  # starts from zero when switched on again

    def _draw_spectrum(self, c, w, text_rows, frame, on):
        """Analyser in the free space right of the first text rows, left of BUF / VOL / OUT. Off = no FFT, nothing drawn."""
        from tkinter import font as tkfont
        if not self.v_spectrum.get():
            return
        if not hasattr(self, "spectrum"):
            self.spectrum = ui_common.Spectrum(rc.SAMPLE_RATE)
        x0 = 12 + max(ui_common.text_w(ui_common.LCD_FONT, t) for t in text_rows) + 24
        keep = getattr(self, "_spec_x0", (0, 0))
        x0 = max(x0, keep[1]) if keep[0] == w else x0  # no jumping when a row gets shorter
        self._spec_x0 = (w, x0)
        s = self.snap
        title = (s["name"] or ("unknown station" if s["call_id"] else "radio-lxst"))[:30]
        top = ui_common.spectrum_top(title, x0)
        self.spectrum.draw(c, x0, top, values_x(w) - 10, ui_common.BAND_Y - 4, frame, on)
        return x0, top

    def _draw_track(self, c, y, x1, s, active):
        ui_common.draw_track(c, y, x1, s["track"], s.get("show"), active, self.tick // 2)

    def _draw_lcd(self):
        self._paint_lcd()
        ui_common.lcd_scale(self.lcd)

    def _paint_lcd(self):
        """The display at 100%: _draw_lcd grows it to the UI size."""
        c = self.lcd
        c.delete("all")
        w, h = ui_common.lcd_size(c, self._lcd_h())
        s = self.snap
        state = s["player"] if s["state"] == "playing" else s["state"]
        ui_common.draw_theme_fx(c, w, h, state == "playing")
        active = state not in ("idle",)
        col = LCD if active else LCD_DIM

        name = s["name"] or ("unknown station" if s["call_id"] else "radio-lxst")
        c.create_text(12, 18, text=name[:30], anchor="w", fill=col, font=LCD_BIG)
        text, bcol = BADGES.get(state, ("STOPPED", LCD_DIM))
        draw_badge(c, w, text, state != "idle", state == "playing" or (self.tick // 5) % 2 == 0, bcol)

        # buffer bar
        target = max(0.5, self.client.player.prefill)
        frac = min(1.0, s["buffer_s"] / (target + 4))
        x0, x1 = values_x(w), w - 108
        c.create_text(x0, 44, text=f"BUF {s['buffer_s']:.1f}s", anchor="w", fill=col, font=LCD_FONT)
        c.create_rectangle(x0, 54, x1, 60, outline=LCD_DIM)
        if active:
            c.create_rectangle(x0, 54, x0 + (x1 - x0) * frac, 60, outline="",
                               fill=AMBER if s["buffer_s"] < target / 2 else LCD)
        if self.client.player.muted:
            c.create_text(x0, 74, text="MUTE", anchor="w", fill=AMBER, font=LCD_FONT)
        else:
            lcd_value(c, x0, 74, f"VOL {self.client.player.volume_db:+5.1f}", "dB", col)
        od = self.client.player.out_db
        lcd_value(c, x0, 89, f"OUT {od:5.1f}" if od is not None else "OUT    --", "LUFS", col)
        pk = ui_common.peak_db(c, self.vu, active)
        lcd_value(c, x0, 104, f"OUT {pk:5.1f}" if pk is not None else "OUT    --", "dBFS pk", col)

        msg = s["message"] or ""
        rx = ", ".join(x for x in (s["q"].replace("Audio, ", ""), f"{s['ms']} ms" if s["ms"] else "") if x)
        lines = [
            f"CALL ID  {s['call_id'] or '-'}",
            f"STATE    {state.upper()}  {msg[:30]}" + (f"   LISTENERS {s['listeners']}" + (f"/{s['slots']}" if s['slots'] else "")
                                             if s['listeners'] is not None else ""),
            f"TIME     {hms(s['time'])}   {s['kbps']:.1f} kbit/s   HOPS {s['hops'] if s['hops'] is not None else '-'}",
            f"STATION  {'v' + s['v'].lstrip('v') if s['v'] else '-'}   QUALITY {rx[:28] or '-'}",
        ]
        for i, t in enumerate(lines):
            c.create_text(12, 44 + i * 18, text=t, anchor="w", fill=col, font=LCD_FONT, tags=("cid",) if i == 0 else ())
        pl = self.client.player
        playing = state == "playing" and max(pl.levels) > 0
        spec = self._draw_spectrum(c, w, lines, pl.spec_frame if playing else None, playing)
        ui_common.draw_separators(c, w, h, spec)
        # bottom band, full width: track row (STAMP at its end while stamping), progress bar
        ty, tx1 = ui_common.BAND_TEXT_Y, w - (92 if self.stamping else 12)
        self._draw_track(c, ty, tx1, s, active)
        wave = self.v_wave.get()
        bar = draw_progress(c, 12, w - 12, ui_common.BAND_BAR_Y + (ui_common.PWAVE_EXTRA if wave else 0),
                            s["progress"], active, s["live"], self.tick // 2)
        if wave:  # waveform of what has been heard, its own section above the bar
            ly = ui_common.BAND_SEP_Y + ui_common.PWAVE_EXTRA
            c.create_line(8, ly, w - 8, ly, fill=ui_common.mix_color(LCD_DIM, LCD_BG, 0.35))
            x0, x1 = bar or (12, w - 12)
            pos, dur = s["progress"] or (0, 0)
            self.wave.draw(c, x0, x1, ui_common.BAND_SEP_Y + ui_common.PWAVE_EXTRA // 2, 16,
                           (s["track"], dur) if s["progress"] else None, pos / dur if dur else 0,
                           state == "playing")
        if self.lyr.band_h():
            self.lyr.draw_band(c, w, ui_common.LCD_H + (ui_common.PWAVE_EXTRA if wave else 0), s, self.tick)
        draw_vu(c, w, self.vu, active)
        if self.stamping:
            on = (self.tick // 5) % 2 == 0
            c.create_rectangle(w - 84, ty - 9, w - 12, ty + 9, outline=AMBER, fill=AMBER if on else LCD_BG)
            c.create_text(w - 48, ty, text="STAMP", fill=LCD_BG if on else AMBER, font=LCD_BOLD)


def main():
    app_id("client")  # before any window, also the "already running" box
    lock = rc.lock_storage(os.path.join(HERE, "storage"))
    if lock is None and os.environ.pop("RADIO_LXST_RESTART", None):
        for _ in range(100):  # the old client is still closing
            time.sleep(0.1)
            lock = rc.lock_storage(os.path.join(HERE, "storage"))
            if lock:
                break
    if lock is None:
        print(rc.ALREADY_OPEN)
        r = tk.Tk()
        r.withdraw()
        from tkinter import messagebox
        messagebox.showinfo("radio-lxst client", rc.ALREADY_OPEN)
        r.destroy()
        sys.exit(1)
    root = tk.Tk()
    set_icon(root, "client")
    try:
        App(root)
    except Exception as e:
        import traceback
        traceback.print_exc()
        sys.exit(f"radio-lxst client could not start: {e}")
    root.mainloop()


if __name__ == "__main__":
    main()
