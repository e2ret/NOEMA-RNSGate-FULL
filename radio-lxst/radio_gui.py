#!/usr/bin/env python3
# radio-lxst GUI: a small broadcast console in the spirit of the old Winamp source plugins.

import os
import sys
import faulthandler
import json
import time
import queue
import threading
import tkinter as tk
import math
from tkinter import ttk, filedialog
from tkinter import font as tkfont

import RNS
import radio_lxst as rl
import bpm
import radio_client as rc
import station_lxmf as sl
import station_ctl as ctl
import station_stats as sstats
import master_tab
import ui_common
# --remote [HASH]: the remote control window of a station running elsewhere, no station here
REMOTE = None
if "--remote" in sys.argv:
    _i = sys.argv.index("--remote")
    REMOTE = sys.argv[_i + 1] if _i + 1 < len(sys.argv) and not sys.argv[_i + 1].startswith("-") else ""
    del sys.argv[_i:_i + (2 if REMOTE else 1)]
# theme before the names below are taken: it applies at start
ui_common.apply_theme(ui_common.theme_from(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else
                                           os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")))
from ui_common import (app_id, stop_children, set_icon, lcd_value, values_x, LCD_BOLD, BG, EDGE, LCD_BG, DIM, LCD, LCD_DIM, AMBER, UI_FONT, TITLE_FONT, LCD_FONT, LCD_BIG, hms,
                       apply_style, volume_scale, draw_vu, draw_badge, draw_progress, LogBox, copy_text, context_menu, hash_of, update_banner, about_tab, rns_watch, usage_watch, rns_lost)

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "settings.json")
DEFAULTS = ctl.DEFAULTS  # same settings.json keys as the headless station
BEAT_CHOICES = ctl.BEAT_CHOICES  # beatmix length in beats
# Playlist Sort menu: (label, key, reverse), None = separator
PL_SORTS = (
    ("Title A-Z", "name", False), ("Title Z-A", "name", True), None,
    ("BPM low to high", "bpm", False), ("BPM high to low", "bpm", True), None,
    ("Shortest first", "len", False), ("Longest first", "len", True), None,
    ("Most played", "plays", True), ("Least played", "plays", False), None,
    ("Not played yet first", "fresh", False),
    ("Played longest ago first", "last", False), ("Played most recently first", "last", True), None,
    ("Randomize list", "random", False),
)

def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            raw = json.load(f)
        rl.migrate_settings(raw)
        s.update(raw)
    except Exception:
        pass
    for k in ("identity", "folder", "rnsconfig"):  # same rule as radio_lxst --settings
        s[k] = rl.settings_path(s[k], os.path.dirname(SETTINGS))
    return s


class App:
    def __init__(self, root):
        self.root = root
        self.s = load_settings()
        self.logq = queue.Queue()
        self.tick = 0
        self.vu = [0.0, 0.0]
        self.lim_now = 0.0  # limiter dB since the last refresh
        self.lim_marks = (None, set())  # (track, thousandths where the limiter acted)
        self.flash = ("", 0)

        root.title(f"RADIO-LXST STATION v{rl.__version__}")
        root.configure(bg=BG)
        root.minsize(720, 590)
        ui_common.UI_SIZE = ui_common.ui_size_from(self.s.get("ui_size"))
        apply_style(root)

        cfg = self.s["rnsconfig"] or None
        RNS.Reticulum(configdir=cfg, loglevel=RNS.LOG_NOTICE)
        RNS.logtimefmt = "%H:%M:%S"
        RNS.logdest = RNS.LOG_CALLBACK
        RNS.logcall = self._log_line
        rl.set_frame_ms(int(self.s["frame_ms"]))
        rl.set_phone_60(self.s["phone_60"])
        self.radio = rl.Radio(rl.load_identity(self.s["identity"]), self.s["name"],
                              storage=os.path.dirname(os.path.abspath(self.s["identity"])),
                              lxmf_on=bool(self.s["lxmf_on"]))
        self.radio.show_name = ctl.show_clean(self.s.get("show_name"))
        self.radio.hide_titles = bool(self.s.get("hide_titles"))
        self.radio.master.configure(self.s)
        self._apply_announce()

        self.late_peak = 0.0
        self._build()
        # admin commands by LXMF: the terminal's command set, run on the GUI's own state
        self.ctl_st = ctl.Station(self.radio.storage, self.s, bpm=self._bpm(), pl_cache=self.pl_cache)
        self.ctl_st.radio = self.radio
        self._jg_info()
        if self.radio.page is None:
            self.ctl_st.start_page()
        if self.radio.chat is None:
            self.ctl_st.start_chat()
            if self.s["chat_room"] and not self.v_ch_room.get():
                self.v_ch_room.set(self.s["chat_room"])  # the room just fixed from the name: saved with the tab
        self.ctl_st.saves = True  # the widgets' traces save what a command changes
        self.ctl_st.restart_fn = lambda notify, new_id=False: self.root.after(0, lambda: self.restart(notify, new_id))
        self.ctl_st.identity_path = self.s["identity"]
        self.ctl_st.shutdown_fn = lambda: self.root.after(0, self.quit)
        self.radio.admin_run = self._admin_run
        import station_remote
        self.radio.remote = station_remote.Remote(self.radio, self.ctl_st, self._admin_run)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        ui_common.restore_geometry(root, self.s.get("geometry"), self.s.get("zoomed"), None)
        ui_common.track_geometry(root, self._geometry_changed)
        self.log(f"radio-lxst {rl.__version__} ready, identity {self.radio.identity_hash}")
        self.bars = (update_banner(root, self.status_row, rl.__version__, self.log), rns_watch(root, self.status_row))
        self._resume = None
        was_on_air = self._restart_load()
        if self.s.get("auto_start") or was_on_air:
            root.after(500, self.go_on_air)
        self._update()

    def _restart_load(self):
        """After Restart: the old station's announce times, so the new one sends none it would not have sent. On air then?"""
        d = rl.restart_load(self.radio)
        if not d:
            return False
        if d.get("track"):
            self._resume = (d["track"], float(d.get("pos") or 0))
        self.log("Restarted with the new identity" if d.get("new_identity") else
                 "Restarted: on air again without a new announce")
        return bool(d.get("on_air"))

    def _build(self):
        r = self.root
        top = tk.Frame(r, bg=BG)
        top.pack(fill="x", padx=8, pady=(8, 0))
        tk.Label(top, text="radio-lxst", bg=BG, fg=LCD, font=TITLE_FONT).pack(side="left")
        tk.Label(top, text="  internet radio over Reticulum", bg=BG, fg=DIM, font=UI_FONT).pack(side="left")
        ttk.Button(top, text="Remote control...", command=open_remote).pack(side="left", padx=(16, 0))
        self.v_size = tk.StringVar(value=ui_common.UI_SIZE)
        sz = ttk.Combobox(top, textvariable=self.v_size, values=list(ui_common.UI_SIZES), width=5, state="readonly")
        sz.pack(side="right")
        sz.bind("<<ComboboxSelected>>", lambda e: self._size_pick(self.v_size.get()))
        tk.Label(top, text="UI size", bg=BG, fg=DIM, font=UI_FONT).pack(side="right", padx=(12, 4))
        self.v_theme = tk.StringVar(value=ui_common.THEME)
        ttk.Button(top, text="Edit", width=5, command=lambda: ui_common.theme_editor(self.root, self._theme_saved)).pack(
            side="right", padx=(4, 0))
        cb = ttk.Combobox(top, textvariable=self.v_theme, values=list(ui_common.THEMES), width=14, state="readonly")
        cb.configure(postcommand=lambda: cb.configure(values=ui_common.theme_names()))
        cb.pack(side="right")
        cb.bind("<<ComboboxSelected>>", lambda e: self._theme_pick(self.v_theme.get()))
        tk.Label(top, text="Theme", bg=BG, fg=DIM, font=UI_FONT).pack(side="right", padx=(12, 4))
        self.v_spectrum = tk.BooleanVar(value=bool(self.s.get("spectrum", True)))
        ttk.Checkbutton(top, text="Spectrum", variable=self.v_spectrum, command=self._spectrum_pick,
                        style="Bar.TCheckbutton").pack(side="right")
        self.v_wave = tk.BooleanVar(value=bool(self.s.get("waveform", True)))
        ttk.Checkbutton(top, text="Waveform", variable=self.v_wave, command=self._wave_pick,
                        style="Bar.TCheckbutton").pack(side="right", padx=(0, 8))
        self.v_effects = tk.BooleanVar(value=bool(self.s.get("effects", True)))
        ui_common.EFFECTS = self.v_effects.get()
        ttk.Checkbutton(top, text="Effects", variable=self.v_effects, command=self._effects_pick,
                        style="Bar.TCheckbutton").pack(side="right", padx=(0, 8))

        # LCD display + VU meters
        lcd_wrap = tk.Frame(r, bg=EDGE, padx=2, pady=2)
        lcd_wrap.pack(fill="x", padx=8, pady=6)
        self.lcd = tk.Canvas(lcd_wrap, height=ui_common.px(self._lcd_h()), bg=LCD_BG, highlightthickness=0)
        self.lcd.pack(fill="x")
        self.lcd.wide = True  # badge and VU fill their columns
        self.lcd.bind("<Configure>", lambda e: self._draw_lcd())

        bar = tk.Frame(r, bg=BG)
        bar.pack(fill="x", padx=8)
        # icons drawn in each button's text colour (rebuilt with the theme)
        self.icons = ui_common.button_icons((("play", "Air"), ("stop", "Stop"), ("next", "Next"), ("restart", "Restart")))
        self.b_air = ttk.Button(bar, text=" On air", image=self.icons["play"], compound="left", style="Air.TButton",
                                command=self.go_on_air)
        self.b_stop = ttk.Button(bar, text=" Stop", image=self.icons["stop"], compound="left", style="Stop.TButton",
                                 command=self.stop)
        # same as Next track now in Playlist (asks first when Ask before changing is on)
        self.b_next = ttk.Button(bar, text=" Next track now", image=self.icons["next"], compound="left",
                                 style="Next.TButton", command=self.next_now)
        self.b_ann = ttk.Button(bar, text="Announce now", command=self.announce_now)
        self.b_copy = ttk.Button(bar, text="Copy call ID", command=self.copy_id)
        self.b_admin = ttk.Button(bar, text="Set admin", command=self._admin_toggle)
        self.b_restart = ttk.Button(bar, text=" Restart", image=self.icons["restart"], compound="left",
                                    style="Restart.TButton", command=self.restart_ask)
        # the whole master DSP on/off (MASTER OUT tab); limiter and normalize are not part of it
        # width of the longer text: on and off take the same room, nothing moves or gets cut
        f = tkfont.nametofont(ttk.Style().lookup("TButton", "font") or "TkDefaultFont")
        self.b_master = ttk.Button(bar, text="Master DSP off", command=self.master_toggle,
                                   width=-(math.ceil(f.measure("Master DSP off") / max(1, f.measure("0"))) + 1))
        self.master_button()
        for b in (self.b_air, self.b_stop, self.b_next, self.b_ann, self.b_copy, self.b_admin, self.b_restart, self.b_master):
            b.pack(side="left", padx=(0, 6))
        # the window never narrower than the buttons (theme and system fonts differ), measured with the
        # longest Announce text: on air it counts down and the last button got squeezed
        self.b_ann.configure(text="Announce in 00:00")
        bar.update_idletasks()
        self.root.minsize(max(ui_common.px(720), bar.winfo_reqwidth() + 16), ui_common.px(590))
        self.b_ann.configure(text="Announce now")
        # admins: LXMF addresses that can send station commands by message, row under the buttons
        self.admin_row = tk.Frame(r, bg=BG)
        tk.Label(self.admin_row, text="Admin LXMF address", bg=BG, fg=DIM, font=UI_FONT).pack(side="left")
        self.v_admin_hash = tk.StringVar()
        ttk.Entry(self.admin_row, textvariable=self.v_admin_hash, width=34).pack(side="left", padx=6)
        ttk.Button(self.admin_row, text="Add", command=lambda: self._admin_edit("add")).pack(side="left", padx=(0, 4))
        ttk.Button(self.admin_row, text="Remove", command=lambda: self._admin_edit("remove")).pack(side="left", padx=(0, 4))
        ttk.Button(self.admin_row, text="Close", command=self._admin_toggle).pack(side="left")
        self.admin_list = tk.Label(r, text="", bg=BG, fg=LCD, font=UI_FONT, justify="left", anchor="w")
        # inline confirm for Stop, row under the buttons (no popup)
        self.bar = bar
        self.stop_ask = tk.Frame(r, bg=BG)
        tk.Label(self.stop_ask, text="Stop streaming? Listeners will be cut off.", bg=BG, fg=AMBER,
                 font=UI_FONT).pack(side="left")
        ttk.Button(self.stop_ask, text="Stop", command=self._stop_go).pack(side="left", padx=(8, 4))
        ttk.Button(self.stop_ask, text="Cancel", command=self._stop_ask_hide).pack(side="left")
        self._stop_ask_job = None
        self.next_ask = tk.Frame(r, bg=BG)
        tk.Label(self.next_ask, text="Skip to the next track on air?", bg=BG, fg=AMBER, font=UI_FONT).pack(side="left")
        ttk.Button(self.next_ask, text="Next track", command=self._next_go).pack(side="left", padx=(8, 4))
        ttk.Button(self.next_ask, text="Cancel", command=self._next_hide).pack(side="left")
        self._next_job = None
        self.restart_row = tk.Frame(r, bg=BG)
        self.restart_lbl = tk.Label(self.restart_row, text="", bg=BG, fg=AMBER, font=UI_FONT)
        self.restart_lbl.pack(side="left")
        ttk.Button(self.restart_row, text="Restart", command=self.restart).pack(side="left", padx=(8, 4))
        ttk.Button(self.restart_row, text="Cancel", command=self._restart_hide).pack(side="left")
        self._restart_job = None

        # output volume + limiter, live
        mix = tk.Frame(r, bg=BG)
        mix.pack(fill="x", padx=8, pady=(8, 0))
        self.v_gain = tk.DoubleVar(value=float(self.s["gain_db"]))
        self.v_lim = tk.BooleanVar(value=bool(self.s["limiter_on"]))
        self.v_ceil = tk.StringVar(value=str(self.s["limiter_ceiling_db"]))
        # controls packed from the right (last = next to the slider), the slider takes the rest
        tk.Label(mix, text="VOLUME", bg=BG, fg=DIM, font=UI_FONT).pack(side="left")
        lo, hi = rl.NORM_LUFS
        self.v_norm = tk.BooleanVar(value=bool(self.s["norm_on"]))
        self.v_norm_lufs = tk.StringVar(value=str(max(lo, min(hi, int(self.s["norm_lufs"])))))
        tk.Label(mix, text="LUFS", bg=BG, fg=DIM, font=UI_FONT).pack(side="right")
        ttk.Spinbox(mix, values=list(range(lo, hi + 1)), width=4, textvariable=self.v_norm_lufs,
                    state="readonly").pack(side="right", padx=4)
        ttk.Checkbutton(mix, text="Normalize", variable=self.v_norm, style="Bar.TCheckbutton").pack(
            side="right", padx=(12, 4))
        tk.Label(mix, text="dB", bg=BG, fg=DIM, font=UI_FONT).pack(side="right")
        ttk.Spinbox(mix, from_=-12, to=0, increment=0.5, width=5, textvariable=self.v_ceil).pack(
            side="right", padx=4)
        tk.Label(mix, text="ceiling", bg=BG, fg=DIM, font=UI_FONT).pack(side="right")
        ttk.Checkbutton(mix, text="Limiter", variable=self.v_lim, style="Bar.TCheckbutton").pack(
            side="right", padx=(12, 4))
        self.gain_lbl = tk.Label(mix, text="", bg=BG, fg=LCD, font=LCD_FONT, width=8, anchor="w",
                                 cursor="hand2")
        self.gain_lbl.pack(side="right")
        self.gain_lbl.bind("<Double-Button-1>", lambda e: self.v_gain.set(0.0))
        volume_scale(mix, self.v_gain, length=170).pack(side="left", fill="x", expand=True, padx=6)
        for v in (self.v_gain, self.v_lim, self.v_ceil, self.v_norm, self.v_norm_lufs):
            v.trace_add("write", lambda *a: self._mix_changed())
        self._mix_changed()

        nb = ttk.Notebook(r)
        self.nb = nb
        nb.pack(fill="both", expand=True, padx=8, pady=8)
        nb.add(self._tab_listeners(nb), text="Listeners")
        nb.add(self._tab_chat(nb), text="RRC Chat")
        nb.add(self._tab_input(nb), text="Input")
        nb.add(self._tab_playlist(nb), text="Playlist")
        nb.add(self._tab_schedule(nb), text="Schedule")
        nb.add(self._tab_output(nb), text="Settings")
        nb.add(self._tab_replies(nb), text="Replies")
        nb.add(self._tab_page(nb), text="NomadNet")
        nb.add(self._tab_stats(nb), text="Stats")
        nb.add(self._tab_log(nb), text="Log")
        nb.add(about_tab(nb, "radio-lxst", rl.__version__, "station"), text="About")
        self.mtab = master_tab.MasterTab(self, nb)
        nb.add(self.mtab.frame, text="MASTER OUT")
        nb.enable_traversal()

        # usage in its own label beside status: placed inside it, every status redraw hid it on Windows
        self.status_row = tk.Frame(r, bg=BG)
        # packed before the tabs: a short window squeezes the lists, the status line stays
        self.status_row.pack(side="bottom", fill="x", padx=10, pady=(0, 6), before=nb)
        self.usage = tk.Label(self.status_row, text="", bg=BG, fg=DIM, font=UI_FONT)
        self.usage.pack(side="right")
        self.status = tk.Label(self.status_row, text="", bg=BG, fg=DIM, font=UI_FONT, anchor="w")
        self.status.pack(side="left", fill="x", expand=True)
        usage_watch(r.winfo_toplevel(), self.usage)
        # click on the CALL ID line of the display copies it
        self.lcd.tag_bind("cid", "<Button-1>", lambda ev: self.copy_id())
        self.lcd.tag_bind("mon", "<Button-1>", lambda ev: self.toggle_monitor())
        self._seek_bar = None
        self.lcd.bind("<Button-1>", self._seek_click, add="+")
        self.lcd.bind("<Motion>", lambda ev: self.lcd.configure(cursor="hand2" if self._on_bar(ev) else ""))

    def _on_bar(self, ev):
        sb = self._seek_bar
        x, y = ui_common.lcd_xy(ev)
        if not sb or not sb[0][0] <= x <= sb[0][1]:
            return False
        by = self._bar_y()
        return abs(y - by) <= 8 or (sb[2] and WAVE_Y - WAVE_HALF - 3 <= y <= by)

    def _seek_click(self, ev):
        if not self._on_bar(ev):
            return
        (bx0, bx1), dur, _ = self._seek_bar
        src = self.radio.source
        if src and getattr(src, "folder", None) and hasattr(src, "seek"):
            src.seek((ui_common.lcd_xy(ev)[0] - bx0) / max(1, bx1 - bx0) * dur)

    def _tab_listeners(self, nb):
        f = ttk.Frame(nb, padding=6)
        cols = ("id", "user", "app", "sub", "profile", "time", "kbps", "lost")
        box, self.tree = ui_common.tree_box(f, columns=cols, show="headings", height=8)
        for c, t, w in (("id", "Listener", 255), ("user", "Name", 110), ("app", "Client", 100), ("sub", "Sub", 36),
                        ("profile", "Quality", 140), ("time", "Time", 70), ("kbps", "kbit/s", 55),
                        ("lost", "Lost", 40)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="center" if c == "sub" else
                             ("w" if c in ("id", "user", "app", "profile") else "e"))
        ui_common.keep_columns(self.tree, self.s, "listeners_fit", self.save)
        box.pack(fill="both", expand=True)
        self.tree.bind("<Button-3>", self._listener_menu)
        self.tree.bind("<Control-c>", lambda ev: self._copy_listener())
        self.lst_info = ttk.Label(f, text="", style="Dim.TLabel")
        self.lst_info.pack(anchor="w", pady=(6, 0))
        return f

    # Schedule: shows at set times (station_schedule, run by ctl_st so the terminal station has it too)
    def _sched(self):
        st = getattr(self, "ctl_st", None)
        return st.schedule if st else None

    def _tab_schedule(self, nb):
        import station_schedule as sch
        f = ttk.Frame(nb, padding=6)
        self.sch_status = ttk.Label(f, text="", style="Dim.TLabel")
        self.sch_status.pack(anchor="w", pady=(0, 6))
        cols = ("on", "days", "start", "end", "show", "path")
        box, self.sch_tree = ui_common.tree_box(f, columns=cols, show="headings", height=8)
        for c, t, w in (("on", "On", 36), ("days", "Days", 110), ("start", "Start", 60), ("end", "End", 90),
                        ("show", "Show name", 160), ("path", "File or folder", 320)):
            self.sch_tree.heading(c, text=t)
            self.sch_tree.column(c, width=w, anchor="center" if c in ("on", "start", "end") else "w")
        ui_common.keep_columns(self.sch_tree, self.s, "schedule_fit", self.save)
        box.pack(fill="both", expand=True)
        self.sch_tree.bind("<Double-Button-1>", lambda ev: self._sch_edit(self._sch_sel()))
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(6, 0))
        for text, cmd in (("Add...", lambda: self._sch_edit(None)), ("Edit...", lambda: self._sch_edit(self._sch_sel())),
                          ("Remove", self._sch_remove), ("On / Off", self._sch_toggle),
                          ("Start now", self._sch_now), ("End show now", self._sch_stop)):
            ttk.Button(row, text=text, command=cmd).pack(side="left", padx=(0, 4))
        ttk.Label(f, text="At its start time the show goes on air with a crossfade (only while on air), then the "
                          "station goes back to its own source: a folder goes on with the track after the one the show "
                          "cut (that same track again if it had just started). End: at a time, or when the file (every track of a folder, once) has played. "
                          f"Days: {', '.join(sch.DAYS)}.",
                  style="Dim.TLabel", wraplength=ui_common.px(860), justify="left").pack(anchor="w", pady=(8, 0))
        self._sch_ver = -1
        return f

    def _sch_sel(self):
        sel = self.sch_tree.selection()
        sc = self._sched()
        if not sel or sc is None:
            return None
        with sc.lock:
            return next((dict(e) for e in sc.entries if e["id"] == sel[0]), None)

    def _sch_fill(self):
        import station_schedule as sch
        sc = self._sched()
        if sc is None or not hasattr(self, "sch_tree"):
            return
        st = sc.status()
        self.sch_status.configure(text=st[:1].upper() + st[1:])
        if sc.version == self._sch_ver:
            return
        self._sch_ver = sc.version
        sel = self.sch_tree.selection()
        self.sch_tree.delete(*self.sch_tree.get_children())
        with sc.lock:
            rows = [dict(e) for e in sc.entries]
        for e in rows:
            self.sch_tree.insert("", "end", iid=e["id"], values=(
                "✓" if e["on"] else "", sch.days_text(e["days"]), e["start"], e["end"] or "its end",
                e["show"], e["path"]))
        keep = [i for i in sel if self.sch_tree.exists(i)]
        if keep:
            self.sch_tree.selection_set(keep)

    def _sch_remove(self):
        e, sc = self._sch_sel(), self._sched()
        if e and sc:
            sc.remove(e["id"])
            self.log(f"Schedule: removed {sc.label(e)}")

    def _sch_toggle(self):
        e, sc = self._sch_sel(), self._sched()
        if e and sc:
            sc.set_on(e["id"], not e["on"])
            self.log(f"Schedule: {sc.label(e)} {'off' if e['on'] else 'on'}")

    def _sch_now(self):
        e, sc = self._sch_sel(), self._sched()
        if e and sc:
            self.log(f"Schedule: {sc.start_show(e, 'by hand')}")

    def _sch_stop(self):
        sc = self._sched()
        if sc:
            self.log(f"Schedule: {sc.end_show('by hand')}")

    def _sch_edit(self, e):
        import station_schedule as sch
        sc = self._sched()
        if sc is None:
            return
        e = e or {"days": list(range(7)), "start": "21:00", "end": "22:00", "path": "", "show": "",
                  "shuffle": False, "on": True}
        top = tk.Toplevel(self.root)
        top.title("Edit show" if e.get("id") else "New show")
        top.configure(bg=BG)
        top.transient(self.root)
        f = ttk.Frame(top, padding=10)
        f.pack(fill="both", expand=True)
        v_days = [tk.BooleanVar(value=d in e["days"]) for d in range(7)]
        v_start = tk.StringVar(value=e["start"])
        v_end_mode = tk.StringVar(value="time" if e["end"] else "finish")
        v_end = tk.StringVar(value=e["end"] or "22:00")
        v_path = tk.StringVar(value=e["path"])
        v_show = tk.StringVar(value=e["show"])
        v_shuffle = tk.BooleanVar(value=e["shuffle"])
        v_on = tk.BooleanVar(value=e["on"])

        ttk.Label(f, text="Days").grid(row=0, column=0, sticky="w")
        dr = ttk.Frame(f)
        dr.grid(row=0, column=1, sticky="w", pady=2)
        for d, v in enumerate(v_days):
            ttk.Checkbutton(dr, text=sch.DAYS[d], variable=v).pack(side="left")
        for text, days in (("Daily", range(7)), ("Mon-Fri", range(5)), ("Weekend", (5, 6))):
            ttk.Button(dr, text=text, width=8,
                       command=lambda days=days: [v.set(i in days) for i, v in enumerate(v_days)]).pack(side="left", padx=(6, 0))
        ttk.Label(f, text="Start").grid(row=1, column=0, sticky="w")
        sr = ttk.Frame(f)
        sr.grid(row=1, column=1, sticky="w", pady=2)
        ttk.Entry(sr, textvariable=v_start, width=7).pack(side="left")
        ttk.Label(sr, text="HH:MM, the track on air fades out", style="Dim.TLabel").pack(side="left", padx=6)
        ttk.Label(f, text="End").grid(row=2, column=0, sticky="w")
        er = ttk.Frame(f)
        er.grid(row=2, column=1, sticky="w", pady=2)
        ttk.Radiobutton(er, text="at", variable=v_end_mode, value="time").pack(side="left")
        ttk.Entry(er, textvariable=v_end, width=7).pack(side="left", padx=(2, 12))
        ttk.Radiobutton(er, text="when it has played (the file, or every track of the folder once)",
                        variable=v_end_mode, value="finish").pack(side="left")
        ttk.Label(f, text="Play").grid(row=3, column=0, sticky="w")
        pr = ttk.Frame(f)
        pr.grid(row=3, column=1, sticky="we", pady=2)
        ttk.Entry(pr, textvariable=v_path, width=52).pack(side="left", fill="x", expand=True)
        ttk.Button(pr, text="File...", command=lambda: v_path.set(filedialog.askopenfilename(
            parent=top, title="Show file") or v_path.get())).pack(side="left", padx=(4, 0))
        ttk.Button(pr, text="Folder...", command=lambda: v_path.set(filedialog.askdirectory(
            parent=top, title="Show folder") or v_path.get())).pack(side="left", padx=(4, 0))
        ttk.Label(f, text="Show name").grid(row=4, column=0, sticky="w")
        nr = ttk.Frame(f)
        nr.grid(row=4, column=1, sticky="w", pady=2)
        ttk.Entry(nr, textvariable=v_show, width=30).pack(side="left")
        ttk.Label(nr, text="the transmission name during the show (empty = unchanged)",
                  style="Dim.TLabel").pack(side="left", padx=6)
        orow = ttk.Frame(f)
        orow.grid(row=5, column=1, sticky="w", pady=2)
        ttk.Checkbutton(orow, text="Shuffle (folder)", variable=v_shuffle).pack(side="left")
        ttk.Checkbutton(orow, text="On", variable=v_on).pack(side="left", padx=(12, 0))
        err = tk.Label(f, text="", bg=BG, fg=AMBER, font=UI_FONT, anchor="w")
        err.grid(row=6, column=0, columnspan=2, sticky="w", pady=(6, 0))

        def save():
            days = [d for d, v in enumerate(v_days) if v.get()]
            if not days:
                return err.configure(text="Choose at least one day")
            path = v_path.get().strip()
            if not sch.show_paths(path):
                return err.configure(text="No audio file there: choose a file or a folder with tracks")
            try:
                new = sc.put({"id": e.get("id"), "days": days, "start": v_start.get(),
                              "end": v_end.get() if v_end_mode.get() == "time" else "", "path": path,
                              "show": v_show.get(), "shuffle": v_shuffle.get(), "on": v_on.get()})
            except ValueError as ex:
                return err.configure(text=f"{ex} (times as HH:MM)")
            self.log(f"Schedule: {'changed' if e.get('id') else 'added'} {sc.label(new)}")
            top.destroy()
        br = ttk.Frame(f)
        br.grid(row=7, column=1, sticky="e", pady=(8, 0))
        ttk.Button(br, text="Save", command=save).pack(side="left")
        ttk.Button(br, text="Cancel", command=top.destroy).pack(side="left", padx=(6, 0))

    # RRC chat
    NP_LABELS = {"off": "off", "track": "each track", "every": "every N min"}

    def _tab_chat(self, nb):
        import station_rrc as sr
        f = ttk.Frame(nb, padding=6)
        s = self.s
        self.v_ch_on = tk.BooleanVar(value=bool(s["chat_on"]))
        self.v_ch_hub = tk.StringVar(value=s["chat_hub"])
        self.v_ch_room = tk.StringVar(value=s["chat_room"])
        self.v_ch_topic = tk.StringVar(value=s["chat_topic"])
        self.v_ch_lock = tk.BooleanVar(value=bool(s["chat_topic_lock"]))
        self.v_ch_np = tk.StringVar(value=self.NP_LABELS.get(s["chat_np"], "off"))
        self.v_ch_np_min = tk.StringVar(value=str(s["chat_np_min"]))
        self.v_ch_greet = tk.BooleanVar(value=bool(s["chat_greet"]))
        self.v_ch_cmds = tk.BooleanVar(value=bool(s.get("chat_cmds", True)))

        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Checkbutton(row, text="Join a chat room on an RRC hub", variable=self.v_ch_on).pack(side="left")
        self.ch_state = ttk.Label(row, text="", style="Dim.TLabel")
        self.ch_state.pack(side="left", padx=10)
        self.v_ch_font = tk.StringVar(value=str(s.get("chat_size") or ui_common.CHAT_SIZE))
        size = ttk.Combobox(row, textvariable=self.v_ch_font, values=[str(n) for n in range(8, 21)], width=3,
                            state="readonly")
        size.pack(side="right")
        ttk.Label(row, text="Text size").pack(side="right", padx=(0, 6))
        self.v_ch_font.trace_add("write", lambda *a: self._chat_font())

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(4, 0))
        ttk.Label(row, text="Hub", width=6).pack(side="left")
        self.ch_hub_cb = ttk.Combobox(row, textvariable=self.v_ch_hub, width=58, postcommand=self._chat_hub_list)
        self.ch_hub_cb.pack(side="left")
        self.ch_hub_cb.bind("<<ComboboxSelected>>", lambda e: self.v_ch_hub.set(sr.hub_hash(self.v_ch_hub.get())))
        ttk.Button(row, text="Save", command=self._chat_hub_save).pack(side="left", padx=(6, 0))
        ttk.Button(row, text="Forget", command=self._chat_hub_forget).pack(side="left", padx=(4, 0))
        ttk.Label(row, text="Room  #").pack(side="left", padx=(12, 0))
        room = ttk.Entry(row, textvariable=self.v_ch_room, width=20)
        room.pack(side="left")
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
        ttk.Combobox(row, textvariable=self.v_ch_np, values=list(self.NP_LABELS.values()), width=12,
                     state="readonly").pack(side="left", padx=6)
        self.ch_np_sb = ttk.Spinbox(row, from_=sr.NP_MIN, to=240, increment=5, width=4, textvariable=self.v_ch_np_min)
        self.ch_np_sb.pack(side="left")
        ttk.Label(row, text="min", style="Dim.TLabel").pack(side="left", padx=(2, 0))
        ttk.Checkbutton(row, text="Say when a listener tunes in", variable=self.v_ch_greet).pack(side="left", padx=(14, 0))
        ttk.Label(row, text="(only with someone in the room)", style="Dim.TLabel").pack(side="left", padx=4)

        self._chat_font()
        self.ch_view = ui_common.ChatView(f, self._chat_menu)
        self.ch_view.box.pack(fill="both", expand=True, pady=(6, 0))
        self.ch_text = self.ch_view.text

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(4, 0))
        self.v_ch_say = tk.StringVar()
        self.ch_entry = ttk.Entry(row, textvariable=self.v_ch_say)
        self.ch_entry.pack(side="left", fill="x", expand=True)
        self.ch_entry.bind("<Return>", lambda e: self._chat_send())
        ttk.Button(row, text="Send", command=self._chat_send).pack(side="left", padx=(6, 0))

        self.ch_shown = 0  # last line seq on screen
        self._ch_job = None
        for v in (self.v_ch_on, self.v_ch_lock, self.v_ch_np, self.v_ch_np_min, self.v_ch_greet, self.v_ch_cmds):
            v.trace_add("write", lambda *a: self._chat_changed())
        for v in (self.v_ch_hub, self.v_ch_room, self.v_ch_topic):  # typed: taken once the typing stops
            v.trace_add("write", lambda *a: self._chat_typed())
        self._chat_hint()
        return f

    def _chat_font(self):
        """Chat text: the log font (follows the theme) at the size chosen, saved in the settings."""
        from tkinter import font as tkfont
        size = int(self.v_ch_font.get())
        base = tkfont.nametofont(ui_common.LOG_FONT).actual()
        try:
            self._ch_font = tkfont.Font(self.root, name="RadioChat", family=base["family"], size=size,
                                        weight=base["weight"], exists=False)
        except tk.TclError:
            tkfont.nametofont("RadioChat").configure(family=base["family"], size=size, weight=base["weight"])
        if self.s.get("chat_size") != size:
            self.s["chat_size"] = size
            self.save()

    def _chat_hint(self):
        import station_rrc as sr
        self.ch_room_hint.configure(text="" if self.v_ch_room.get().strip() else
                                    f"empty = #{sr.room_for(self.s.get('name'))}")

    def _chat_typed(self):
        self._chat_hint()
        if self._ch_job:
            self.root.after_cancel(self._ch_job)
        self._ch_job = self.root.after(1200, self._chat_changed)

    def _chat_changed(self):
        import station_rrc as sr
        self._ch_job = None
        if self.v_ch_on.get() and not sr.norm_room(self.v_ch_room.get()):
            self.v_ch_room.set(sr.room_for(self.s.get("name")))  # fixed now: a new station name keeps the room
        np_mode = {v: k for k, v in self.NP_LABELS.items()}.get(self.v_ch_np.get(), "off")
        self.s.update(chat_on=self.v_ch_on.get(), chat_hub=sr.hub_hash(self.v_ch_hub.get()),
                      chat_room=sr.norm_room(self.v_ch_room.get()), chat_topic=self.v_ch_topic.get().strip()[:200],
                      chat_topic_lock=self.v_ch_lock.get(), chat_np=np_mode, chat_greet=self.v_ch_greet.get(),
                      chat_cmds=self.v_ch_cmds.get())
        try:  # typed half-way: only a whole valid number is taken
            m = int(self.v_ch_np_min.get())
            if m >= sr.NP_MIN:
                self.s["chat_np_min"] = m
        except ValueError:
            pass
        self.save()
        if self.radio.chat:
            self.radio.chat.apply()

    def _chat_hub_list(self):
        ch = self.radio.chat
        self.ch_hub_cb["values"] = ch.hub_choices() if ch else []

    def _chat_hub_save(self):
        import station_rrc as sr
        h = sr.hub_hash(self.v_ch_hub.get())
        if not h:
            return self.log("Type or pick a hub address first (32 hex)")
        ch = self.radio.chat
        name = (ch.hub_name if ch and ch.want and ch.want[0] == h else "") or \
            (ch.heard.get(h, {}).get("name", "") if ch else "")
        hubs = [x for x in self.s.get("chat_hubs") or [] if sr.hub_hash(x.get("hash") if isinstance(x, dict) else x) != h]
        self.s["chat_hubs"] = [{"hash": h, "name": name}] + hubs
        self.save()
        self.log(f"Hub {h} saved in the list" + (f" ({name})" if name else ""))

    def _chat_hub_forget(self):
        import station_rrc as sr
        h = sr.hub_hash(self.v_ch_hub.get())
        before = self.s.get("chat_hubs") or []
        self.s["chat_hubs"] = [x for x in before if sr.hub_hash(x.get("hash") if isinstance(x, dict) else x) != h]
        if len(self.s["chat_hubs"]) != len(before):
            self.save()
            self.log(f"Hub {h} taken out of the saved list")

    def _chat_send(self):
        ch = self.radio.chat
        text = self.v_ch_say.get().strip()
        if not text:
            return
        if not ch or not ch.joined:
            return self.log("Not in the chat room now: " + (ch.status_text() if ch else "off"))
        self.v_ch_say.set("")
        self.ch_view.to_end()  # your own line is always shown
        threading.Thread(target=ch.say, args=(text,), daemon=True).start()  # sends wait their gap: not in Tk

    def _chat_menu(self, ev):
        try:
            sel = self.ch_text.get("sel.first", "sel.last")
        except tk.TclError:
            sel = ""
        context_menu(self.root, ev, [("Copy", lambda: copy_text(self.root, sel) if sel else None),
                                     ("Clear the window", self._chat_clear)])

    def _chat_clear(self):
        self.ch_view.clear()

    def _chat_refresh(self):
        ch = self.radio.chat
        if not ch:
            return
        self.ch_state.configure(text=ch.status_text())
        self.ch_view.set_members(ch.members, ch.joined)
        new = ch.since(self.ch_shown)
        if new:
            self.ch_view.add(new)
            self.ch_shown = new[-1][0]

    def _chat_sync(self):
        """After a command by message: the tab shows what the settings say now."""
        s = self.s
        for var, val in ((self.v_ch_on, bool(s["chat_on"])), (self.v_ch_hub, s["chat_hub"]), (self.v_ch_room, s["chat_room"]),
                         (self.v_ch_topic, s["chat_topic"]), (self.v_ch_lock, bool(s["chat_topic_lock"])),
                         (self.v_ch_np, self.NP_LABELS.get(s["chat_np"], "off")), (self.v_ch_np_min, str(s["chat_np_min"])),
                         (self.v_ch_greet, bool(s["chat_greet"])), (self.v_ch_cmds, bool(s.get("chat_cmds", True)))):
            if var.get() != val:
                var.set(val)

    def _tab_input(self, nb):
        f = ttk.Frame(nb, padding=10)
        self.v_mode = tk.StringVar(value=self.s["mode"])
        self.v_url = tk.StringVar(value=self.s["url"])
        self.v_folder = tk.StringVar(value=self.s["folder"])
        self.v_shuffle = tk.BooleanVar(value=self.s["shuffle"])
        self.v_input = tk.StringVar(value=self.s["input_device"])

        ttk.Radiobutton(f, text="Existing stream (Icecast, Shoutcast, Zeno, any http audio)",
                        variable=self.v_mode, value="url").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Entry(f, textvariable=self.v_url, width=60).grid(row=1, column=0, columnspan=3, sticky="we",
                                                               padx=(20, 0), pady=(2, 12))
        ttk.Radiobutton(f, text="Folder playlist, subfolders included (mp3, ogg, opus, flac, wav, m4a)",
                        variable=self.v_mode, value="folder").grid(row=2, column=0, columnspan=3, sticky="w")
        e = ttk.Entry(f, textvariable=self.v_folder, width=50)
        e.grid(row=3, column=0, columnspan=2, sticky="we", padx=(20, 6), pady=2)
        # the playlist reads the folder once it is set, not while typing it
        e.bind("<Return>", lambda ev: self._set_pl_folder())
        e.bind("<FocusOut>", lambda ev: self._set_pl_folder())
        self.pl_folder = self.s["folder"]
        ttk.Button(f, text="Browse...", command=self.browse).grid(row=3, column=2, sticky="w")
        ttk.Checkbutton(f, text="Shuffle every round", variable=self.v_shuffle).grid(row=4, column=0, sticky="w",
                                                                                       padx=(20, 0), pady=4)
        self.b_skip = ttk.Button(f, text="Next track", command=self.skip)
        self.b_skip.grid(row=4, column=1, sticky="w", pady=4)
        opts = ttk.Frame(f)
        opts.grid(row=5, column=0, columnspan=3, sticky="w", padx=(20, 0), pady=(0, 4))
        self.v_fade_on = tk.BooleanVar(value=self.s["fade_on"])
        self.v_fade = tk.StringVar(value=str(self.s["fade_s"]))
        self.v_mix_on = tk.BooleanVar(value=self.s["mix_on"])
        self.v_mix = tk.StringVar(value=str(self.s["mix_s"]))
        self.v_trim = tk.BooleanVar(value=self.s["trim_silence"])
        for text, on, val in (("Fade in/out", self.v_fade_on, self.v_fade), ("Mix tracks", self.v_mix_on, self.v_mix)):
            ttk.Checkbutton(opts, text=text, variable=on).pack(side="left")
            sb = ttk.Spinbox(opts, from_=1, to=30, increment=1, width=3, textvariable=val)
            sb.pack(side="left", padx=(4, 2))
            sb.bind("<FocusOut>", lambda e, v=val, k=("fade_s" if val is self.v_fade else "mix_s"): v.set(str(self.s[k])))
            ttk.Label(opts, text="s", style="Dim.TLabel").pack(side="left", padx=(0, 14))
        ttk.Checkbutton(opts, text="Remove gaps (silence between tracks)", variable=self.v_trim).pack(side="left")
        bm = ttk.Frame(f)
        bm.grid(row=6, column=0, columnspan=3, sticky="w", padx=(20, 0), pady=(0, 4))
        self.v_beat_on = tk.BooleanVar(value=self.s["beat_on"])
        self.v_beat_n = tk.StringVar(value=str(self.s["beat_n"]))
        ttk.Checkbutton(bm, text="Beatmix (experimental)", variable=self.v_beat_on).pack(side="left")
        sb = ttk.Spinbox(bm, values=BEAT_CHOICES, width=4, textvariable=self.v_beat_n, state="readonly")
        sb.pack(side="left", padx=(4, 2))
        ttk.Label(bm, text="beats", style="Dim.TLabel").pack(side="left", padx=(0, 16))
        self.v_loop_out = tk.BooleanVar(value=self.s["loop_out"])
        self.v_loop_in = tk.BooleanVar(value=self.s["loop_in"])
        self.v_loop_n = tk.StringVar(value=str(self.s["loop_n"]))
        self.v_loop_times = tk.StringVar(value=str(self.s["loop_times"]))
        ttk.Checkbutton(bm, text="Loop out", variable=self.v_loop_out).pack(side="left")
        ttk.Checkbutton(bm, text="Loop in", variable=self.v_loop_in).pack(side="left", padx=(8, 0))
        ttk.Spinbox(bm, values=rl.LOOP_CHOICES, width=3, textvariable=self.v_loop_n, state="readonly").pack(
            side="left", padx=(8, 2))
        ttk.Label(bm, text="beats  x", style="Dim.TLabel").pack(side="left")
        ttk.Spinbox(bm, values=rl.LOOP_TIMES, width=3, textvariable=self.v_loop_times, state="readonly").pack(
            side="left", padx=(4, 0))
        ttk.Label(f, text="Beatmix needs a BPM on both tracks (else Mix/Fade); Mix wins over Fade; "
                          "applies from the next track",
                  style="Dim.TLabel").grid(row=7, column=0, columnspan=3, sticky="w", padx=(20, 0))
        jg = ttk.Frame(f)
        jg.grid(row=8, column=0, columnspan=3, sticky="w", padx=(20, 0), pady=(10, 2))
        self.v_jg_on = tk.BooleanVar(value=bool(self.s["jingle_on"]))
        self.v_jg_every = tk.StringVar(value=str(self.s["jingle_every"]))
        self.v_jg_min = tk.StringVar(value=str(self.s["jingle_min"]))
        self.v_jg_order = tk.StringVar(value=self.s["jingle_order"])
        self.v_jg_show = tk.BooleanVar(value=bool(self.s["jingle_show"]))
        self.v_jg_folder = tk.StringVar(value=self.s["jingle_folder"])
        ttk.Checkbutton(jg, text="Jingles every", variable=self.v_jg_on).pack(side="left")
        sb = ttk.Spinbox(jg, from_=1, to=99, increment=1, width=3, textvariable=self.v_jg_every)
        sb.pack(side="left", padx=(4, 2))
        sb.bind("<FocusOut>", lambda e: self.v_jg_every.set(str(self.s["jingle_every"])))
        ttk.Label(jg, text="tracks or", style="Dim.TLabel").pack(side="left", padx=(0, 4))
        sb = ttk.Spinbox(jg, from_=1, to=240, increment=5, width=4, textvariable=self.v_jg_min)
        sb.pack(side="left", padx=(0, 2))
        sb.bind("<FocusOut>", lambda e: self.v_jg_min.set(str(self.s["jingle_min"])))
        ttk.Label(jg, text="min on a stream", style="Dim.TLabel").pack(side="left", padx=(0, 14))
        ttk.Radiobutton(jg, text="By name", variable=self.v_jg_order, value="name").pack(side="left")
        ttk.Radiobutton(jg, text="Random", variable=self.v_jg_order, value="random").pack(side="left", padx=(8, 14))
        ttk.Checkbutton(jg, text="Show in playlist", variable=self.v_jg_show).pack(side="left")
        e = ttk.Entry(f, textvariable=self.v_jg_folder, width=50)
        e.grid(row=9, column=0, columnspan=2, sticky="we", padx=(20, 6), pady=2)
        e.bind("<Return>", lambda ev: self._jg_apply())
        e.bind("<FocusOut>", lambda ev: self._jg_apply())
        ttk.Button(f, text="Browse...", command=self._jg_browse).grid(row=9, column=2, sticky="w")
        self.jg_info = ttk.Label(f, text="", style="Dim.TLabel")
        self.jg_info.grid(row=10, column=0, columnspan=3, sticky="w", padx=(20, 0))
        ttk.Radiobutton(f, text="Line input (mic, sound card, VB-Cable, SDR app, Loopback = what the PC plays)",
                        variable=self.v_mode, value="line").grid(row=11, column=0, columnspan=3, sticky="w",
                                                                   pady=(12, 0))
        self.cb_input = ttk.Combobox(f, textvariable=self.v_input, width=50, state="readonly")
        self.cb_input.grid(row=12, column=0, columnspan=2, sticky="we", padx=(20, 6), pady=2)
        self.cb_input.bind("<<ComboboxSelected>>", lambda e: self.v_mode.set("line"))
        ttk.Button(f, text="Refresh", command=self.refresh_inputs).grid(row=12, column=2, sticky="w")
        self.in_info = ttk.Label(f, text="", style="Dim.TLabel")
        self.in_info.grid(row=13, column=0, columnspan=3, sticky="w", pady=(14, 0))
        row = ttk.Frame(f)
        row.grid(row=14, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.b_switch = ttk.Button(row, text="Switch now", style="Air.TButton", command=self.switch_source)
        self.b_switch.pack(side="left")
        ttk.Label(row, text="  changes the source on air, listeners stay connected", style="Dim.TLabel").pack(
            side="left")
        f.columnconfigure(1, weight=1)
        self.refresh_inputs()
        for v in (self.v_mode, self.v_url, self.v_folder, self.v_shuffle, self.v_input):
            v.trace_add("write", lambda *a: self.save())
        for v in (self.v_shuffle, self.v_fade_on, self.v_fade, self.v_mix_on, self.v_mix, self.v_trim,
                  self.v_beat_on, self.v_beat_n, self.v_loop_out, self.v_loop_in, self.v_loop_n, self.v_loop_times):
            v.trace_add("write", lambda *a: self._apply_folder_opts())
        for v in (self.v_jg_on, self.v_jg_every, self.v_jg_min, self.v_jg_order, self.v_jg_show):
            v.trace_add("write", lambda *a: self._jg_apply())
        self._jg_info()
        return f

    def _jg_browse(self):
        d = filedialog.askdirectory(title="Jingle folder", initialdir=self.v_jg_folder.get() or None)
        if d:
            self.v_jg_folder.set(os.path.normpath(d))
            self._jg_apply()

    def _jg_apply(self):
        was = bool(self.s.get("jingle_on"))
        self.save()
        jg = self.ctl_st.jingles
        if self.s["jingle_on"] and not was:
            jg.reset()  # switched on: the first one after N tracks from now
        jg.version += 1
        self._jg_info()

    def _jg_info(self):
        jg = getattr(getattr(self, "ctl_st", None), "jingles", None)
        if jg is None or not hasattr(self, "jg_info"):
            return
        d, n = jg.folder(), len(jg.files())
        text = ("Choose a folder of jingles (mp3, ogg, opus, flac, wav, m4a)" if not d else
                f"Folder not found: {d}" if not os.path.isdir(d) else
                "No audio files in this folder" if not n else
                f"{n} jingle{'' if n == 1 else 's'}, played between the tracks of the folder playlist, "
                f"or every {jg.minutes()} min on a stream")
        if self.jg_info.cget("text") != text:
            self.jg_info.configure(text=text)

    def _tab_playlist(self, nb):
        f = ttk.Frame(nb, padding=6)
        if not hasattr(self, "pl_cache"):  # kept when the theme rebuilds the widgets: the source plays from it
            self.pl_cache = {}   # folder -> Playlist
        self.pl_drawn = None     # (playlist, version) on screen
        self.pl_air = None       # (path on air, paths mixing) as drawn
        self.pl_iid = {}         # tree row -> path
        self.pl_rows = {}        # path -> tree row
        self._drag = None
        head = ttk.Frame(f)
        head.pack(fill="x", pady=(0, 4))
        self.v_confirm = tk.BooleanVar(value=self.s["confirm_play"])
        self.v_confirm.trace_add("write", lambda *a: self.save())
        ttk.Checkbutton(head, text="Ask before changing track on air", variable=self.v_confirm).pack(side="right")
        self.pl_info = ttk.Label(head, text="", style="Dim.TLabel")
        self.pl_info.pack(side="left")
        find = ttk.Frame(head)  # same row: info, search, ask before changing
        find.pack(side="left", padx=(16, 8))
        ttk.Label(find, text="Search").pack(side="left")
        self.v_pl_find = tk.StringVar()
        self.pl_find = ttk.Entry(find, textvariable=self.v_pl_find, width=28)
        self.pl_find.pack(side="left", padx=(6, 4))
        ttk.Button(find, text="✕", width=3, command=self._pl_find_clear).pack(side="left")
        self.pl_found = ttk.Label(find, text="", style="Dim.TLabel")
        self.pl_found.pack(side="left", padx=8)
        self.pl_words = []
        self._pl_refilter = False
        self._pl_find_job = None
        self.v_pl_find.trace_add("write", lambda *a: self._pl_find_later())
        self.pl_find.bind("<Escape>", lambda e: self._pl_find_clear())
        self.pl_find.bind("<Return>", lambda e: self._pl_find_now())
        self.pl_tab = f
        f.bind_all("<Control-f>", lambda e: self._pl_find_focus())
        box = ttk.Frame(f)
        box.pack(fill="both", expand=True)
        self.pl_tree = ttk.Treeview(box, columns=("n", "track", "len", "bpm", "gain", "ok", "plays", "last"),
                                    show="headings", height=8, selectmode="extended")
        for c, text, w, anchor in (("n", "#", 50, "e"), ("ok", "Played", 50, "center"), ("plays", "Plays", 45, "e"),
                                   ("last", "Last played", 110, "w"), ("bpm", "BPM", 55, "e"),
                                   ("gain", "Gain dB", 60, "e"),
                                   ("len", "Length", 60, "e")):
            self.pl_tree.heading(c, text=text)
            self.pl_tree.column(c, width=w, anchor=anchor, stretch=False)
        self.pl_tree.heading("track", text="Track (drag to move)")
        self.pl_tree.bind("<Control-a>", lambda e: (self.pl_tree.selection_set(self.pl_tree.get_children()), "break")[1])
        self.pl_tree.column("track", width=420, anchor="w")
        self.pl_tree.tag_configure("air", foreground=LCD, font=LCD_BOLD)
        self.pl_tree.tag_configure("mix", foreground=AMBER, font=LCD_BOLD)
        self.pl_tree.tag_configure("jingle", foreground=DIM)
        self.pl_jg, self.pl_jg_key = [], None  # jingle rows drawn: [(after track index, name, on air)]
        arrows = ttk.Frame(box)
        arrows.pack(side="right", fill="y", padx=(4, 0))
        for text, step in (("▲", -1), ("▼", 1)):
            ttk.Button(arrows, text=text, width=3, command=lambda s=step: self._pl_move(s)).pack(fill="x", pady=(0, 4))
        # tracks from anywhere: they stay in their folders, only the list keeps them
        for text, cmd in (("+ Files", self._pl_add_files), ("+ Folder", self._pl_add_folder),
                          ("+ Playlist", self._pl_add_playlist), ("+ Jingle", self._pl_add_jingle),
                          ("Remove", self._pl_remove), ("Clear", self._pl_clear)):
            ttk.Button(arrows, text=text, width=10, command=cmd).pack(fill="x", pady=(8 if text == "+ Files" else 0, 4))
        ui_common.auto_scrollbars(box, self.pl_tree)
        self.pl_tree.pack(side="left", fill="both", expand=True)  # last: a narrow window squeezes the list, not the buttons
        self.pl_tree.bind("<ButtonPress-1>", self._pl_press)
        self.pl_tree.bind("<B1-Motion>", self._pl_motion)
        self.pl_tree.bind("<ButtonRelease-1>", self._pl_release)
        ui_common.keep_columns(self.pl_tree, self.s, "playlist", self.save, fill="track")  # after the drag bindings
        self.pl_tree.bind("<Double-Button-1>", lambda e: self.pl_tree.identify_region(e.x, e.y) == "cell"
                          and self._pl_play_now(), add="+")
        ui_common.cell_tip(self.pl_tree, "track")
        play = (("Play now", self._pl_play_now), ("Queue next", self._pl_play_next),
                ("Next track now", self._pl_skip), ("Set unplayed", self._pl_unplayed))
        sort = tuple(s and (s[0], lambda k=s[1], r=s[2]: self._pl_sort(k, r)) for s in PL_SORTS)
        tools = (("Shuffle", lambda: self._pl_do("shuffle_now")), ("Sort", sort),
                 ("Detect BPM", self._pl_detect_bpm), ("Rescan", lambda: self._pl_do("rescan")))
        for buttons in (play, tools):
            row = ttk.Frame(f)
            row.pack(fill="x", pady=(6, 0))
            for i, (text, cmd) in enumerate(buttons):  # same widths in both rows: columns line up
                row.columnconfigure(i, weight=1, uniform="pl")
                if callable(cmd):
                    w = ttk.Button(row, text=text, command=cmd)
                else:  # a tuple of choices = drop-down
                    w = ttk.Menubutton(row, text=text)
                    menu = tk.Menu(w, tearoff=0)
                    for item in cmd:
                        if item is None:
                            menu.add_separator()
                        else:
                            menu.add_command(label=item[0], command=item[1])
                    w["menu"] = menu
                w.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0))
        self.pl_hint = ttk.Label(f, text="Double click = play now, Queue next = after the track on air. The order is saved.\n"
                                         "Played = since the station started, Last played is kept.",
                                 style="Dim.TLabel")
        self.pl_hint.pack(anchor="w", pady=(6, 0))
        # inline question / notice for Play now (no pop-up windows)
        self.pl_ask = ttk.Frame(f)
        btns = ttk.Frame(self.pl_ask)
        btns.pack(side="right")  # first: a long text cannot squeeze the buttons
        self.pl_ask_no = ttk.Button(btns, text="Cancel", command=self._pl_ask_hide)
        self.pl_ask_no.pack(side="right")
        self.pl_ask_yes = ttk.Button(btns, text="Play")
        self.pl_ask_yes.pack(side="right", padx=(0, 4))
        # width=1: the text never asks for room, it wraps in what the bar has (else wrap and width chase each other)
        self.pl_ask_text = ttk.Label(self.pl_ask, text="", width=1)
        self.pl_ask_text.pack(side="left", fill="x", expand=True)

        def wrap(e):
            w = max(100, e.width - btns.winfo_reqwidth() - 8)
            if str(self.pl_ask_text.cget("wraplength")) != str(w):
                self.pl_ask_text.configure(wraplength=w)
        self.pl_ask.bind("<Configure>", wrap)
        self._pl_ask_job = None
        return f

    # playlist
    def _playlist_for(self, folder):
        folder = os.path.abspath(folder)
        pl = self.pl_cache.get(folder)
        if pl is None:
            pl = self.pl_cache[folder] = rl.Playlist(folder, os.path.join(self.radio.storage, rl.PLAYLIST_FILE),
                                                     self.v_shuffle.get(), scan=False)
            threading.Thread(target=pl.rescan, daemon=True).start()  # a big folder must not freeze the GUI
        pl.shuffle = self.v_shuffle.get()
        return pl

    def _playlist(self):
        """The playlist on air, else the one of the folder set in Input."""
        src = self.radio.source
        if self.radio.on_air and src is not None and getattr(src, "playlist", None):
            return src.playlist
        folder = (self.pl_folder or "").strip()
        return self._playlist_for(folder) if folder and os.path.isdir(folder) else None

    def _set_pl_folder(self):
        self.pl_folder = self.v_folder.get().strip()

    def _pl_paths(self):
        return [self.pl_iid[i] for i in self.pl_tree.selection() if i in self.pl_iid]

    def _pl_refresh(self):
        if self._drag is not None:
            return
        pl = self._playlist()
        src = self.radio.shown_source
        air = getattr(src, "now_path", None) if self.radio.on_air else None
        t = self.pl_tree
        if pl is None:
            if self.pl_drawn is not None:
                t.delete(*t.get_children())
                self.pl_drawn, self.pl_iid, self.pl_rows = None, {}, {}
            self.pl_info.configure(text="Choose a folder in Input to see its tracks here")
            return
        bv = self._bpm().version
        d = self.pl_drawn
        if d and d[0] is pl and d[1] == pl.version and d[2] != bv:
            # only new BPM results: update those rows, no full redraw
            done = self._bpm().done_since(d[2])
            if done is not None:
                rows = self.pl_rows
                for p in done:
                    iid = rows.get(p)
                    if iid:
                        n = "▶" if self.pl_air and p == self.pl_air[0] else int(iid[1:]) + 1
                        t.item(iid, values=self._pl_row(pl, p, n))
                self.pl_drawn = (pl, pl.version, bv)
                self._pl_info(pl, src)
        jgs = self._pl_jingles(pl, src)
        if self.pl_drawn != (pl, pl.version, bv) or self._pl_refilter or jgs != self.pl_jg:
            self._pl_refilter = False
            self.pl_jg = jgs
            jat = {}
            for k, slot in enumerate(jgs if not self.pl_words else ()):  # a search shows tracks only
                jat.setdefault(slot[0], []).append((k, slot))

            def jingle_rows(after):
                for k, (_, name, on) in jat.get(after, ()):
                    t.insert("", "end", iid=f"j{k}", values=("▶" if on else "♪", f"♪ {name}",) + ("",) * 6,
                             tags=("air",) if on else ("jingle",))
            keep = set(self._pl_paths())
            top = t.yview()[0]  # a remove or a move must not scroll the list back to the track on air
            t.delete(*t.get_children())
            self.pl_iid = {}
            sel = []
            words = self.pl_words
            self.pl_total = 0
            jingle_rows(-1)
            for i, p in enumerate(pl.items()):
                self.pl_total += 1
                if words:
                    name = pl.rel(p).lower()
                    if not all(w in name for w in words):
                        continue
                iid = f"t{i}"
                self.pl_iid[iid] = p
                t.insert("", "end", iid=iid, values=self._pl_row(pl, p, i + 1))
                if p in keep:
                    sel.append(iid)
                jingle_rows(i)
            if sel:
                t.selection_set(sel)
            self.pl_rows = {p: iid for iid, p in self.pl_iid.items()}
            t.yview_moveto(top)
            new_list = not d or d[0] is not pl or d[1] != pl.version
            self.pl_drawn, self.pl_air = (pl, pl.version, bv), None
            if pl.scanned and new_list:
                self._bpm().want(pl.items())  # stats every file: only when the list changed
            self._pl_info(pl, src)
            self.pl_found.configure(text=f"{len(self.pl_iid)} of {self.pl_total} tracks" if words else "")
        mixed = set(src.mixing_paths()) if air and hasattr(src, "mixing_paths") else set()
        state = (air, frozenset(mixed))
        if state != self.pl_air:
            old_air, old_mixed = self.pl_air or (None, frozenset())
            touch = {old_air, air} | old_mixed | mixed
            for iid, p in self.pl_iid.items():
                if p in touch:
                    tag = ("mix",) if p in mixed else ("air",) if p == air else ()
                    t.item(iid, values=self._pl_row(pl, p, "▶" if p == air else int(iid[1:]) + 1), tags=tag)
                    if p == air and p != getattr(self, "_pl_seen_air", None):
                        t.see(iid)  # only when a new track goes on air
            self._pl_seen_air = air
            self.pl_air = state

    def _pl_jingles(self, pl, src):
        """Jingle rows of the list, worked out again only when something they depend on changed."""
        jg = getattr(getattr(self, "ctl_st", None), "jingles", None)
        if jg is None:
            return []
        live = self.radio.on_air and src is not None and getattr(src, "playlist", None) is pl
        key = (id(pl), pl.version, jg.version, live, pl.current, live and src.jingle_on_air,
               int(time.monotonic() // 5),  # jingles added to or taken from the folder
               tuple(self.s.get(k) for k in ("jingle_on", "jingle_show", "jingle_every", "jingle_order")))
        if key != self.pl_jg_key:
            self.pl_jg_key = key
            self.pl_jg_new = jg.slots(pl, src if live else None)
        return self.pl_jg_new

    def _pl_find_later(self):
        if self._pl_find_job:
            self.root.after_cancel(self._pl_find_job)
        self._pl_find_job = self.root.after(250, self._pl_find_now)

    def _pl_find_now(self):
        self._pl_find_job = None
        words = self.v_pl_find.get().lower().split()
        if words == self.pl_words:
            return
        back = self.pl_words and not words
        self.pl_words, self._pl_refilter = words, True
        self._pl_refresh()
        if not words:
            self.pl_found.configure(text="")
        if back:  # whole list again: on the track on air
            air = self.pl_rows.get(self.pl_air[0]) if self.pl_air else None
            if air:
                self.pl_tree.see(air)

    def _pl_find_clear(self):
        self.v_pl_find.set("")
        self._pl_find_now()

    def _pl_find_focus(self):
        try:
            self.nb.select(self.pl_tab)
        except Exception:
            pass
        self.pl_find.focus_set()
        self.pl_find.select_range(0, "end")

    def _pl_info(self, pl, src):
        on = "on air" if src is not None and getattr(src, "playlist", None) is pl else "not on air"
        if pl.scanned:
            nf = pl.folder_count()
            n = f"{getattr(self, 'pl_total', len(self.pl_iid))} tracks in {nf} folder{'' if nf == 1 else 's'}"
        else:
            n = "scanning..."
        left = self._bpm().pending()
        self.pl_info.configure(text=f"{n}  ({on})" + (f"   BPM: {left} to analyse" if left else ""))

    def _pl_row(self, pl, path, n):
        now, last = pl.played(path)
        if last:
            fmt = "%H:%M" if time.strftime("%Y%m%d", time.localtime(last)) == time.strftime("%Y%m%d") else "%d/%m/%y %H:%M"
            last = time.strftime(fmt, time.localtime(last))
        dur = (self._bpm().get(path) or {}).get("dur")
        length = (f"{int(dur // 60)}:{int(dur % 60):02d}" if dur < 3600 else hms(dur)) if dur else ""
        jg = getattr(getattr(self, "ctl_st", None), "jingles", None)
        name = ("♪ " if jg and jg.is_jingle(path) else "") + pl.rel(path)
        return (n, name, length, self._pl_bpm(path), self._pl_gain(path), "✓" if now else "",
                pl.plays.get(path) or "", last or "")

    def _pl_gain(self, path):
        """Normalize gain of the track, empty when Normalize is off."""
        target = self.radio.norm_lufs
        if target is None:
            return ""
        lufs = (self._bpm().get(path) or {}).get("lufs")
        if lufs is None:
            return "..." if self._bpm().waiting(path) else "?"
        return f"{rl.norm_gain_db(target, lufs):+.1f}"

    def _pl_sort(self, key, reverse):
        pl = self._playlist()
        if not pl:
            return
        if key == "random":
            return pl.shuffle_now()
        cache = self._bpm()
        keys = {
            "name": None,
            "bpm": lambda p: (cache.get(p) or {}).get("bpm"),
            "len": lambda p: (cache.get(p) or {}).get("dur") or None,
            "plays": lambda p: pl.plays.get(p, 0),
            "fresh": lambda p: int(pl.played(p)[0]),
            "last": lambda p: pl.last_played.get(p, 0),
        }
        pl.sort_now(key=keys[key], reverse=reverse)

    def _bpm(self):
        if getattr(self, "bpm", None) is None:
            self.bpm = bpm.BpmCache(os.path.join(self.radio.storage, bpm.BPM_FILE))
        return self.bpm

    def _pl_bpm(self, path):
        r = self._bpm().get(path)
        if r is None or (self._bpm().waiting(path) and "dur" in r):  # no dur yet = only the length is missing
            return "..."
        return f"{r['bpm']:.1f}" if r.get("bpm") else "?"

    def _pl_detect_bpm(self):
        paths = self._pl_paths()
        if paths:
            self._bpm().want(paths, force=True)
            self.log(f"BPM: analysing {len(paths)} track(s) again")

    def _pl_unplayed(self):
        pl, paths = self._playlist(), self._pl_paths()
        if pl and paths:
            pl.set_unplayed(paths)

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
        pl = self.pl_drawn[0] if self.pl_drawn else None
        if drag and self._dragged and pl:
            pl.set_order([self.pl_iid[i] for i in self.pl_tree.get_children() if i in self.pl_iid])
            self.pl_tree.selection_set(drag)

    def _pl_do(self, what):
        pl = self._playlist()
        if pl and what == "rescan":
            threading.Thread(target=pl.rescan, daemon=True).start()
        elif pl:
            getattr(pl, what)()

    def _pl_add(self, paths, note=None):
        pl = self._playlist()
        if not pl:
            self._pl_ask_show("Choose a folder in Input first: added tracks go into its playlist.")
            return
        if paths:
            self.log(note or f"Playlist: added {', '.join(paths)}")
            threading.Thread(target=pl.add, args=(list(paths),), daemon=True).start()  # a big folder is scanned

    def _pl_add_playlist(self):
        if not self._playlist():
            return self._pl_add([])
        exts = " ".join("*" + e for e in rl.PLAYLIST_EXTS)
        path = filedialog.askopenfilename(title="Add the tracks of a playlist file",
                                          filetypes=[("Playlists", exts), ("All files", "*")])
        if not path:
            return
        try:
            files, skipped = rl.read_playlist(path)
        except OSError as e:
            return self._pl_ask_show(f"Can't read {os.path.basename(path)}: {e}")
        note = "Playlist: imported " + rl.playlist_report(os.path.basename(path), files, skipped)
        if not files:
            self.log(note)
            return self._pl_ask_show(f"No usable tracks in {os.path.basename(path)}"
                                     + (" (" + ", ".join(f"{n} {k}" for k, n in skipped.items()) + ")" if skipped else ""))
        self._pl_add(files, note)

    def _pl_add_files(self):
        exts = " ".join("*" + e for e in rl.AUDIO_EXTS)
        self._pl_add(filedialog.askopenfilenames(title="Add tracks to the playlist",
                                                 filetypes=[("Audio", exts), ("All files", "*")]))

    def _pl_add_folder(self):
        d = filedialog.askdirectory(title="Add a folder to the playlist")
        self._pl_add([d] if d else [])

    def _pl_add_jingle(self):
        """A jingle of the folder at random, in the list after the selected track (moved like a track)."""
        pl = self._playlist()
        if not pl:
            return self._pl_add([])
        jg = self.ctl_st.jingles
        if not jg.files():
            return self._pl_ask_show("Choose a jingle folder in Input first (Jingles every ... tracks).")
        paths = self._pl_paths()
        if not paths:
            return self._pl_ask_show("Select a track, then press + Jingle again: the jingle goes after it.")
        items = pl.items()
        after = max(paths, key=lambda p: items.index(p) if p in items else -1)
        f = jg.random_new(items)
        at = pl.insert_after(f, after)
        self.log(f"Playlist: jingle {jg.name(f)} added at {at}, after {pl.rel(after)}")

    def _pl_remove(self):
        pl, paths = self._playlist(), self._pl_paths()
        jg = getattr(getattr(self, "ctl_st", None), "jingles", None)
        jrows = [self.pl_jg[int(i[1:])] for i in self.pl_tree.selection()
                 if i.startswith("j") and int(i[1:]) < len(self.pl_jg)]
        if pl and jg and jrows:
            src = self.radio.shown_source if self.radio.on_air else None
            for after, name, _ in jrows:
                err = jg.remove_at(pl, after, src)
                self.log(f"Jingle {name}: {err}" if err else f"Playlist: removed jingle {name}")
        if pl and paths:
            pl.remove(paths)  # only from the list, the files stay on disk
            self.log(f"Playlist: removed {pl.rel(paths[0])}" + (f" (+{len(paths) - 1})" if len(paths) > 1 else ""))

    def _pl_clear(self):
        pl = self._playlist()
        if pl and pl.items():
            self._pl_ask_show("Clear the whole list? Files stay on disk, + Folder brings them back.",
                              self._pl_clear_go, "Clear")

    def _pl_clear_go(self):
        self._pl_ask_hide()
        pl = self._playlist()
        if pl:
            pl.clear()
            self.log("Playlist: cleared")

    def _pl_move(self, delta):
        pl, paths = self._playlist(), self._pl_paths()
        if self.pl_words:
            self.pl_found.configure(text="Clear the search to move tracks")
            return
        if pl and paths:
            pl.move(paths, delta)

    def _pl_play_next(self):
        pl, paths = self._playlist(), self._pl_paths()
        if pl and paths:
            pl.play_next(paths)
            self.log(f"Next: {pl.rel(paths[0])}" + (f" (+{len(paths) - 1})" if len(paths) > 1 else ""))

    def _pl_play_now(self):
        pl, paths = self._playlist(), self._pl_paths()
        if not (pl and paths):
            return
        if self._pl_other_on_air():
            return
        go = lambda: self._pl_start(pl, paths[0])
        if not self.radio.on_air:  # always asked: going on air by mistake is worse
            self._pl_ask_show(f"The station is off air. Start streaming with {pl.rel(paths[0])} ?", go, "Go on air")
        elif self.v_confirm.get():
            self._pl_ask_show(f"Play now on air: {pl.rel(paths[0])} ?", go)
        else:
            self._pl_start(pl, paths[0])

    def _pl_skip(self):
        if not (self.radio.on_air and getattr(self.radio.source, "folder", None)):
            return
        if self.v_confirm.get():
            self._pl_ask_show("Skip to the next track on air ?", self._pl_skip_go)
        else:
            self.skip()

    def _pl_skip_go(self):
        self._pl_ask_hide()
        self.skip()

    def _pl_other_on_air(self):
        """On air with a stream or line input: Play now does nothing, just says so."""
        if self.radio.on_air and not getattr(self.radio.source, "folder", None):
            self._pl_ask_show("On air with a stream or line input: use On air in Input to switch to the folder")
            return True
        return False

    def _pl_start(self, pl, path):
        self._pl_ask_hide()
        if self._pl_other_on_air():
            return
        pl.play_now(path)
        self.log(f"Playing now: {pl.rel(path)}")
        src = self.radio.source
        if self.radio.on_air and getattr(src, "playlist", None) is pl:
            src.skip()
        elif not self.radio.on_air:
            self.v_folder.set(pl.folder)
            self.v_mode.set("folder")
            self.go_on_air()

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

    def _tab_output(self, nb):
        f = ttk.Frame(nb, padding=10)
        self.v_name = tk.StringVar(value=self.s["name"])
        self.v_frame = tk.IntVar(value=int(self.s["frame_ms"]))
        self.v_ann_start = tk.BooleanVar(value=self.s["announce_on_start"])
        self.v_ann_every = tk.StringVar(value=str(self.s["announce_every_min"]))

        ttk.Label(f, text="Station name").grid(row=0, column=0, sticky="w")
        row = ttk.Frame(f)
        row.grid(row=0, column=1, columnspan=2, sticky="w", pady=2)
        ttk.Entry(row, textvariable=self.v_name, width=36).pack(side="left")
        self.v_slots = tk.StringVar(value=str(self.s["slots"]))
        ttk.Label(row, text="Listener slots").pack(side="left", padx=(16, 4))
        sb = ttk.Spinbox(row, from_=0, to=99, increment=1, width=4, textvariable=self.v_slots)
        sb.pack(side="left")
        sb.bind("<FocusOut>", lambda e: self.v_slots.set(str(self.radio.slots)))
        ttk.Label(row, text="0 = no limit; when full new callers get BUSY", style="Dim.TLabel").pack(
            side="left", padx=4)

        self.v_show = tk.StringVar(value=self.s.get("show_name") or "")
        self._show_job = None
        ttk.Label(f, text="Transmission name").grid(row=1, column=0, sticky="w")
        row = ttk.Frame(f)
        row.grid(row=1, column=1, columnspan=2, sticky="w", pady=2)
        ttk.Entry(row, textvariable=self.v_show, width=36).pack(side="left")
        ttk.Button(row, text="Off", width=5, command=lambda: self.v_show.set("")).pack(side="left", padx=(6, 0))
        ttk.Label(row, text='show or playlist, live: "NAME | track"; empty = off',
                  style="Dim.TLabel").pack(side="left", padx=8)
        self.v_show.trace_add("write", lambda *a: self._show_later())
        self.v_hide = tk.BooleanVar(value=bool(self.s.get("hide_titles")))
        ttk.Checkbutton(row, text="Hide titles", variable=self.v_hide,
                        command=self._hide_changed).pack(side="left", padx=(4, 0))
        self.hide_warn = ttk.Label(row, text="", style="Dim.TLabel", foreground=AMBER)
        self.hide_warn.pack(side="left", padx=6)
        self._hide_warn()

        ttk.Label(f, text="Quality").grid(row=2, column=0, sticky="nw", pady=(10, 0))
        ttk.Radiobutton(f, text="Steady: 120 ms packets, up to 28 kbit/s (best on slow paths)",
                        variable=self.v_frame, value=120).grid(row=2, column=1, columnspan=2, sticky="w", pady=(10, 0))
        ttk.Radiobutton(f, text="High: 60 ms packets, up to 56 kbit/s (needs a smooth path)",
                        variable=self.v_frame, value=60).grid(row=3, column=1, columnspan=2, sticky="w")

        ttk.Label(f, text="Announce").grid(row=4, column=0, sticky="w", pady=(10, 0))
        ttk.Checkbutton(f, text="when going on air", variable=self.v_ann_start).grid(
            row=4, column=1, sticky="w", pady=(10, 0))
        self.v_auto = tk.BooleanVar(value=self.s.get("auto_start", False))
        ttk.Checkbutton(f, text="Go on air when the program starts", variable=self.v_auto).grid(
            row=4, column=2, sticky="w", pady=(10, 0))
        self.v_auto.trace_add("write", lambda *a: self._output_changed())
        row = ttk.Frame(f)
        row.grid(row=5, column=1, columnspan=2, sticky="w")
        ttk.Label(row, text="every").pack(side="left")
        sb = ttk.Spinbox(row, values=(0, 20, 30, 45, 60, 90, 120, 180, 240, 360, 720), width=5,
                         textvariable=self.v_ann_every)
        sb.pack(side="left", padx=4)
        sb.bind("<FocusOut>", lambda e: self.v_ann_every.set(str(self.radio.announce_every_min)))
        ttk.Label(row, text=f"minutes (0 = off, min {rl.ANNOUNCE_MIN_EVERY}; "
                            f"at most one announce every {rl.ANNOUNCE_MIN_GAP // 60} min)").pack(side="left")
        self.ann_info = ttk.Label(f, text="", style="Dim.TLabel")
        self.ann_info.grid(row=6, column=1, columnspan=2, sticky="w")

        ttk.Label(f, text="Identity").grid(row=7, column=0, sticky="nw", pady=(14, 0))
        node = RNS.Destination.hash(self.radio.identity, "nomadnetwork", "node").hex()
        for i, (lbl, val) in enumerate((("Call ID (dial this)", self.radio.identity_hash),
                                         ("LXST destination", self.radio.dest.hash.hex()),
                                         ("LXMF address", self.radio.lxmf_hash),
                                         ("NomadNet node", node))):
            ttk.Label(f, text=lbl, style="Dim.TLabel").grid(row=7 + i, column=1, sticky="w",
                                                            pady=(14 if i == 0 else 2, 0))
            e = ttk.Entry(f, width=36)
            e.insert(0, val)
            e.state(["readonly"])
            e.configure(cursor="hand2")
            e.bind("<Button-1>", lambda ev, l=lbl, v=val: self.copied(l.split(" (")[0], v))
            e.grid(row=7 + i, column=2, sticky="w", pady=(14 if i == 0 else 2, 0))
        self.id_row = ttk.Frame(f)
        f.columnconfigure(3, weight=1)  # the wide identity rows push this empty column, not the addresses
        self.id_row.grid(row=11, column=1, columnspan=3, sticky="w", pady=(4, 0))
        for text, cmd in (("Export...", self._id_export), ("Copy base32", self._id_copy),
                          ("Import...", self._id_import), ("Paste", self._id_paste), ("New", self._id_new)):
            ttk.Button(self.id_row, text=text, command=cmd).pack(side="left", padx=(0, 4))
        ttk.Label(self.id_row, text=self.s["identity"], style="Dim.TLabel").pack(side="left", padx=(6, 0))
        self.id_ask = ttk.Frame(f)
        self.id_ask_lbl = ttk.Label(self.id_ask, text="", foreground=AMBER, wraplength=ui_common.px(460))
        self.id_ask_lbl.pack(anchor="w")
        btns = ttk.Frame(self.id_ask)
        btns.pack(anchor="w", pady=(4, 0))
        ttk.Button(btns, text="Replace and restart", command=self._id_apply).pack(side="left", padx=(0, 4))
        ttk.Button(btns, text="Cancel", command=self._id_hide).pack(side="left")
        self._id_new_ident = None
        self.v_phone60 = tk.BooleanVar(value=bool(self.s["phone_60"]))
        ttk.Checkbutton(f, text="Phones always get 60 ms packets (LXST standard)",
                        variable=self.v_phone60).grid(row=12, column=1, columnspan=2, sticky="w", pady=(12, 0))

        ttk.Label(f, text="Monitor").grid(row=13, column=0, sticky="w", pady=(14, 0))
        self.v_mon_dev = tk.StringVar(value=self.s["monitor_device"] or "Default")
        mrow = ttk.Frame(f)
        mrow.grid(row=13, column=1, columnspan=2, sticky="w", pady=(14, 0))
        self.cb_mon = ttk.Combobox(mrow, textvariable=self.v_mon_dev, width=34, state="readonly",
                                   values=["Default"] + rc.list_devices())
        self.cb_mon.pack(side="left")
        self.cb_mon.bind("<<ComboboxSelected>>", lambda e: self._monitor_device_changed())
        ttk.Label(f, text="Headphones to hear what goes on air: MON on the display.", style="Dim.TLabel").grid(
            row=14, column=1, columnspan=2, sticky="w")

        ttk.Label(f, text="LXMF").grid(row=15, column=0, sticky="w", pady=(14, 0))
        self.v_lxmf = tk.BooleanVar(value=bool(self.s["lxmf_on"]))
        self.v_lxmf_every = tk.StringVar(value=str(self.s["lxmf_every_h"]))
        ttk.Checkbutton(f, text="Autoresponder + on-air message to subscribers", variable=self.v_lxmf).grid(
            row=15, column=1, columnspan=2, sticky="w", pady=(14, 0))
        row = ttk.Frame(f)
        row.grid(row=16, column=1, columnspan=2, sticky="w")
        ttk.Label(row, text="announce the LXMF address every").pack(side="left")
        sb = ttk.Spinbox(row, values=(1, 2, 3, 4, 6, 8, 12, 24), width=4, textvariable=self.v_lxmf_every)
        sb.pack(side="left", padx=4)
        sb.bind("<FocusOut>", lambda e: self.v_lxmf_every.set(str(self.radio.lxmf_every_h)))
        ttk.Label(row, text=f"hours (min {rl.LXMF_MIN_EVERY_H}); off = no LXMF address, one announce less").pack(
            side="left")
        self.v_lxmf_admin = tk.BooleanVar(value=bool(self.s.get("lxmf_admin", True)))
        ttk.Checkbutton(f, text="Admin commands by message from the addresses in Set admin (help lists them)",
                        variable=self.v_lxmf_admin).grid(row=17, column=1, columnspan=2, sticky="w", pady=(4, 0))
        self.v_remote_shut = tk.BooleanVar(value=bool(self.s.get("remote_shutdown", False)))
        ttk.Checkbutton(f, text="The remote control window can shut the station down",
                        variable=self.v_remote_shut).grid(row=18, column=1, columnspan=2, sticky="w", pady=(2, 0))
        for v in (self.v_name, self.v_frame, self.v_phone60, self.v_ann_start, self.v_ann_every, self.v_lxmf, self.v_lxmf_every,
                  self.v_slots, self.v_lxmf_admin, self.v_remote_shut):
            v.trace_add("write", lambda *a: self._output_changed())
        return f

    def _tab_replies(self, nb):
        # LXMF autoresponder texts: the commands are fixed, what they answer is ours (link stays fixed)
        f = ttk.Frame(nb, padding=6)
        self.rep_text = dict(sl.DEFAULT_REPLIES, **sl.load_replies(self.radio.storage))
        self.rep_saved = dict(self.rep_text)
        self.rep_cur = None
        left = ttk.Frame(f)
        left.pack(side="left", fill="y")
        self.rep_list = tk.Listbox(left, width=33, height=11, bg=LCD_BG, fg=LCD, selectbackground=EDGE,
                                   font=LCD_FONT, relief="flat", activestyle="none", exportselection=False)
        rsb = ttk.Scrollbar(left, command=self.rep_list.yview)
        self.rep_list.configure(yscrollcommand=rsb.set)
        rsb.pack(side="right", fill="y")
        self.rep_list.pack(fill="y", expand=True)
        self.rep_list.bind("<<ListboxSelect>>", lambda ev: self._rep_pick())
        right = ttk.Frame(f)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        self.rep_edit = tk.Text(right, bg=LCD_BG, fg=LCD, insertbackground=LCD, font=LCD_FONT, relief="flat",
                                wrap="word", height=7, undo=True)
        self.rep_edit.pack(fill="both", expand=True)
        self.rep_edit.bind("<<Modified>>", self._rep_typed)
        self.rep_ph = tk.Label(right, text="", bg=BG, fg=DIM, font=UI_FONT, anchor="w", justify="left", wraplength=ui_common.px(520))
        self.rep_ph.pack(fill="x", pady=(4, 0))
        # list rows: None = section title
        self.rep_rows = [None] + [k for k, _ in sl.REPLY_LABELS] + [None] + [k for k, _ in sl.RRC_LABELS]
        self.rep_titles = ("── LXMF messages ──", "── RRC chat room ──")
        row = ttk.Frame(right)
        row.pack(fill="x", pady=(4, 0))
        ttk.Button(row, text="Save", command=self._rep_save).pack(side="left")
        ttk.Button(row, text="Default", command=self._rep_default).pack(side="left", padx=6)
        self.rep_state = tk.Label(row, text="", bg=BG, fg=DIM, font=UI_FONT, anchor="w")
        self.rep_state.pack(side="left", padx=6)
        self._rep_fill()
        self.rep_list.selection_set(1)
        self._rep_pick()
        return f

    def _rep_fill(self):
        sel = self.rep_list.curselection()
        labels = dict(sl.ALL_LABELS)
        titles = iter(self.rep_titles)
        self.rep_list.delete(0, "end")
        for i, key in enumerate(self.rep_rows):
            if key is None:
                self.rep_list.insert("end", next(titles))
                self.rep_list.itemconfigure(i, foreground=AMBER, selectforeground=AMBER, selectbackground=LCD_BG)
                continue
            mark = "*" if self.rep_text[key] != self.rep_saved[key] else (
                "+" if self.rep_saved[key] != sl.DEFAULT_REPLIES[key] else " ")
            self.rep_list.insert("end", f"{mark} {labels[key]}")
        for i in sel:
            self.rep_list.selection_set(i)

    def _rep_pick(self):
        sel = self.rep_list.curselection()
        if not sel:
            return
        i = sel[0]
        if self.rep_rows[i] is None:  # a section title: the first reply under it
            self.rep_list.selection_clear(0, "end")
            i += 1
            self.rep_list.selection_set(i)
        self.rep_cur = self.rep_rows[i]
        rrc = self.rep_cur.startswith("rrc_")
        ph = sl.RRC_PLACEHOLDERS + sl.RRC_EXTRA.get(self.rep_cur, ()) if rrc else sl.PLACEHOLDERS
        self.rep_ph.configure(text="Placeholders: " + " ".join("{" + p + "}" for p in ph)
                              + ("   One line in the room." if rrc else ""))
        self.rep_edit.delete("1.0", "end")
        self.rep_edit.insert("1.0", self.rep_text[self.rep_cur])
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
        unsaved = sum(self.rep_text[k] != self.rep_saved[k] for k, _ in sl.ALL_LABELS)
        custom = sum(self.rep_saved[k] != sl.DEFAULT_REPLIES[k] for k, _ in sl.ALL_LABELS)
        self.rep_state.configure(text=(f"{unsaved} not saved   " if unsaved else "") +
                                 f"{custom} custom   (+ custom, * changed; link and !link are fixed)",
                                 fg=AMBER if unsaved else DIM)

    def _rep_default(self):
        if self.rep_cur:
            self.rep_edit.delete("1.0", "end")
            self.rep_edit.insert("1.0", sl.DEFAULT_REPLIES[self.rep_cur])

    def _rep_save(self):
        keys = [k for k, _ in sl.ALL_LABELS]
        try:
            kept = sl.save_replies(self.radio.storage, {k: self.rep_text[k] for k in keys})
        except OSError as e:
            return self.log(f"Replies not saved: {e}")
        for k in keys:
            if not self.rep_text[k].strip():
                self.rep_text[k] = sl.DEFAULT_REPLIES[k]  # empty = default
        self.rep_saved = dict(self.rep_text)
        if self.radio.lx:
            self.radio.lx.reload_replies()
        if self.radio.chat:
            self.radio.chat.reload_replies()
        self._rep_pick()
        self._rep_fill()
        self.log(f"Replies saved ({len(kept)} custom)")

    # NomadNet page: settings live in self.s (the page reads them at each request)
    def _tab_page(self, nb):
        import station_page as sp
        f = ttk.Frame(nb, padding=10)
        f.columnconfigure(1, weight=1)
        s = self.s
        self.v_pg_node = tk.BooleanVar(value=bool(s["page_node"]))
        self.v_pg_name = tk.StringVar(value=s.get("page_name", ""))
        self.v_pg_file_on = tk.BooleanVar(value=bool(s["page_file_on"]))
        self.v_pg_file = tk.StringVar(value=s["page_file"])
        self.v_pg_colors = tk.StringVar(value=s["page_colors"])
        self.v_pg_stats = tk.BooleanVar(value=bool(s["page_stats"]))
        self.v_pg_top = tk.BooleanVar(value=bool(s.get("page_top")))
        self.v_pg_center = tk.BooleanVar(value=bool(s.get("page_center_all")))
        self.v_pg_chat = tk.BooleanVar(value=bool(s.get("page_chat", True)))
        self.v_pg_every = tk.StringVar(value=str(sp.announce_min(s.get("page_announce_min"))))

        ttk.Checkbutton(f, text="Serve the station page as a NomadNet node", variable=self.v_pg_node).grid(
            row=0, column=0, columnspan=2, sticky="w")
        node = RNS.Destination.hash(self.radio.identity, "nomadnetwork", "node").hex()
        row = ttk.Frame(f)
        row.grid(row=1, column=0, columnspan=3, sticky="w", padx=(22, 0))
        ttk.Label(row, text="Node address", style="Dim.TLabel").pack(side="left")
        e = ttk.Entry(row, width=36)
        e.insert(0, node)
        e.state(["readonly"])
        e.configure(cursor="hand2")
        e.bind("<Button-1>", lambda ev: self.copied("node address", node))
        e.pack(side="left", padx=6)
        self.pg_served = ttk.Label(row, text="", style="Dim.TLabel")
        self.pg_served.pack(side="left")
        self.pg_stamp = ttk.Label(row, text="", style="Dim.TLabel")
        self.pg_stamp.pack(side="left", padx=(10, 0))
        row = ttk.Frame(f)
        row.grid(row=2, column=0, columnspan=3, sticky="w", padx=(22, 0), pady=(2, 0))
        ttk.Label(row, text="Node name", style="Dim.TLabel").pack(side="left")
        ttk.Entry(row, textvariable=self.v_pg_name, width=36).pack(side="left", padx=(16, 6))
        ttk.Label(row, text="empty = the station name in capitals", style="Dim.TLabel").pack(side="left")
        row = ttk.Frame(f)
        row.grid(row=3, column=0, columnspan=3, sticky="w", padx=(22, 0), pady=(2, 0))
        ttk.Label(row, text="Announce every", style="Dim.TLabel").pack(side="left")
        sb = ttk.Spinbox(row, values=(60, 120, 180, 240, 360, 480, 720, 1440), width=5, textvariable=self.v_pg_every)
        sb.pack(side="left", padx=4)
        sb.bind("<FocusOut>", lambda e: self.v_pg_every.set(str(sp.announce_min(self.s.get("page_announce_min")))))
        ttk.Label(row, text=f"min (min {sp.ANNOUNCE_MIN}), on air or not. One more stamp at the first start. "
                            "NomadNet, MeshChat and rBrowser open it at the node address.",
                  style="Dim.TLabel").pack(side="left")

        row = ttk.Frame(f)
        row.grid(row=4, column=0, columnspan=3, sticky="we", pady=(10, 0))
        ttk.Checkbutton(row, text="Also write it to a file every minute", variable=self.v_pg_file_on).pack(side="left")
        ttk.Entry(row, textvariable=self.v_pg_file, width=44).pack(side="left", padx=6, fill="x", expand=True)
        ttk.Button(row, text="Browse", command=self._pg_browse).pack(side="left")
        ttk.Label(f, text="For a NomadNet node of yours: a .mu file in its pages folder.", style="Dim.TLabel").grid(
            row=5, column=0, columnspan=3, sticky="w", padx=(22, 0))

        row = ttk.Frame(f)
        row.grid(row=6, column=0, columnspan=3, sticky="w", pady=(10, 0))
        ttk.Label(row, text="Colours").pack(side="left")
        cb = ttk.Combobox(row, textvariable=self.v_pg_colors, values=list(sp.PALETTES), width=10, state="readonly")
        cb.pack(side="left", padx=6)
        ttk.Checkbutton(row, text="Show the station stats", variable=self.v_pg_stats).pack(side="left", padx=(12, 0))
        ttk.Checkbutton(row, text="Most played", variable=self.v_pg_top).pack(side="left", padx=(8, 0))
        ttk.Checkbutton(row, text="RRC chat", variable=self.v_pg_chat).pack(side="left", padx=(8, 0))
        ttk.Checkbutton(row, text="Centre the whole page", variable=self.v_pg_center).pack(side="left", padx=(8, 0))
        self.pg_mode = ttk.Label(row, text="", style="Dim.TLabel")
        self.pg_mode.pack(side="left", padx=(16, 0))

        ttk.Label(f, text="About the station").grid(row=7, column=0, sticky="nw", pady=(10, 0))
        self.pg_about = tk.Text(f, bg=LCD_BG, fg=LCD, insertbackground=LCD, font=LCD_FONT, relief="flat",
                                wrap="word", height=4, undo=True)
        self.pg_about.grid(row=8, column=0, columnspan=3, sticky="we")
        self.pg_about.insert("1.0", s["page_about"])
        self.pg_about.edit_modified(False)
        self.pg_about.bind("<<Modified>>", self._pg_about_typed)
        self._pg_about_job = None

        ttk.Label(f, text="Interfaces on the page (one hop to the station)").grid(
            row=9, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.pg_ifaces = ttk.Frame(f)
        self.pg_ifaces.grid(row=10, column=0, columnspan=3, sticky="we")
        self._pg_iface_rows()

        row = ttk.Frame(f)
        row.grid(row=11, column=0, columnspan=3, sticky="w", pady=(12, 0))
        ttk.Button(row, text="Preview", command=self._pg_preview).pack(side="left")
        ttk.Button(row, text="Edit page...", command=self._pg_edit).pack(side="left", padx=6)
        self.pg_auto_btn = ttk.Button(row, text="Use the automatic page", command=lambda: self._pg_set(page_custom=False))
        self.pg_auto_btn.pack(side="left")
        for v in (self.v_pg_node, self.v_pg_name, self.v_pg_file_on, self.v_pg_file, self.v_pg_colors, self.v_pg_stats,
                  self.v_pg_top, self.v_pg_chat, self.v_pg_center, self.v_pg_every):
            v.trace_add("write", lambda *a: self._pg_changed())
        self._pg_mode()
        return f

    def _pg_iface_rows(self):
        import station_page as sp
        for w in self.pg_ifaces.winfo_children():
            w.destroy()
        self.pg_if_vars = {}
        have = sp.interfaces()
        if not have:
            ttk.Label(self.pg_ifaces, text="No TCP or RNode interface in the RNS config.",
                      style="Dim.TLabel").pack(anchor="w")
            return
        want = self.s.get("page_ifaces") or {}
        for i in have:
            w = want.get(i["name"]) or {}
            show, host = tk.BooleanVar(value=bool(w.get("show"))), tk.StringVar(value=w.get("host", ""))
            row = ttk.Frame(self.pg_ifaces)
            row.pack(fill="x", pady=1)
            ttk.Checkbutton(row, text=i["name"], variable=show, width=24).pack(side="left")
            ttk.Label(row, text=i["detail"], style="Dim.TLabel", width=40).pack(side="left")
            label = {"TCP": "public address", "Client": "other address"}.get(i["kind"], "note")
            ttk.Label(row, text=label, style="Dim.TLabel").pack(side="left")
            ttk.Entry(row, textvariable=host, width=24).pack(side="left", padx=4)
            self.pg_if_vars[i["name"]] = (show, host)
            for v in (show, host):
                v.trace_add("write", lambda *a: self._pg_changed())

    def _pg_set(self, **kv):
        self.s.update(kv)
        self.save()
        self._pg_mode()

    def _pg_mode(self):
        import station_page as sp
        custom = self.s["page_custom"] and sp.load_custom(self.radio.storage) is not None
        self.pg_mode.configure(text="Page: edited by hand" if custom else "Page: automatic")
        self.pg_auto_btn.state(["!disabled"] if custom else ["disabled"])

    def _pg_changed(self):
        import station_page as sp
        ifaces = {n: {"show": v[0].get(), "host": v[1].get().strip()} for n, v in self.pg_if_vars.items()}
        node_was = self.s["page_node"]
        self.s.update(page_node=self.v_pg_node.get(), page_name=self.v_pg_name.get().strip()[:48], page_file_on=self.v_pg_file_on.get(),
                      page_file=self.v_pg_file.get().strip(), page_colors=self.v_pg_colors.get(),
                      page_stats=self.v_pg_stats.get(), page_top=self.v_pg_top.get(), page_chat=self.v_pg_chat.get(),
                      page_center_all=self.v_pg_center.get(), page_ifaces=ifaces)
        try:  # typed half-way (e.g. "3" of 360): only a whole valid number is taken
            m = int(self.v_pg_every.get())
            if m >= sp.ANNOUNCE_MIN:
                self.s["page_announce_min"] = m
        except ValueError:
            pass
        self.save()
        page = self.radio.page
        if page and node_was != self.s["page_node"]:
            page.apply()
            if self.s["page_node"]:
                self.log(f"NomadNet page on, node {page.node_hash}: announced once its stamp is ready")

    def _pg_about_typed(self, ev=None):
        if not self.pg_about.edit_modified():
            return
        self.pg_about.edit_modified(False)
        if self._pg_about_job:
            self.root.after_cancel(self._pg_about_job)
        self._pg_about_job = self.root.after(800, self._pg_about_save)

    def _pg_about_save(self):
        self._pg_about_job = None
        self.s["page_about"] = self.pg_about.get("1.0", "end-1c").strip()[:2000]
        self.save()

    def _pg_browse(self):
        path = filedialog.asksaveasfilename(title="Station page file", defaultextension=".mu",
                                            initialfile=os.path.basename(self.v_pg_file.get()) or "radio.mu",
                                            filetypes=[("Micron page", "*.mu"), ("All files", "*.*")])
        if path:
            self.v_pg_file.set(os.path.normpath(path))
            if self.radio.page:
                self.radio.page.write_file()

    def _pg_sync(self):
        """After a command by message: the tab shows what the settings say now."""
        s = self.s
        for var, key in ((self.v_pg_node, "page_node"), (self.v_pg_name, "page_name"), (self.v_pg_file_on, "page_file_on"), (self.v_pg_file, "page_file"),
                         (self.v_pg_colors, "page_colors"), (self.v_pg_stats, "page_stats"), (self.v_pg_top, "page_top"),
                         (self.v_pg_chat, "page_chat"), (self.v_pg_center, "page_center_all")):
            if var.get() != s.get(key, key == "page_chat"):
                var.set(s.get(key, key == "page_chat"))
        if self.v_pg_every.get() != str(s.get("page_announce_min", 360)):
            self.v_pg_every.set(str(s.get("page_announce_min", 360)))
        if self.pg_about.get("1.0", "end-1c").strip() != s["page_about"] and self.root.focus_get() is not self.pg_about:
            self.pg_about.delete("1.0", "end")
            self.pg_about.insert("1.0", s["page_about"])
            self.pg_about.edit_modified(False)
        self._pg_iface_rows()
        self._pg_mode()

    def _pg_preview(self, text=None):
        import station_page as sp
        if self._pg_about_job:
            self.root.after_cancel(self._pg_about_job)
            self._pg_about_save()
        try:
            page = sp.fill(text, sp.values(self.radio, self.s)) if text is not None else sp.render(self.radio, self.s)
        except Exception as e:
            return self.log(f"Preview failed: {e}")
        top = tk.Toplevel(self.root)
        top.title("NomadNet page preview")
        top.configure(bg="#000000")
        t = tk.Text(top, bg="#000000", fg="#dddddd", font=("Consolas", 10) if os.name == "nt" else ("DejaVu Sans Mono", 10),
                    relief="flat", width=90, height=40, wrap="none", padx=10, pady=8)
        t.pack(fill="both", expand=True)
        ui_common.micron_to_text(t, page, width=88)
        t.configure(state="disabled")

    def _pg_edit(self):
        import station_page as sp
        top = tk.Toplevel(self.root)
        top.title("Edit the station page (micron)")
        top.configure(bg=BG)
        top.geometry("900x640")
        txt = tk.Text(top, bg=LCD_BG, fg=LCD, insertbackground=LCD, relief="flat", wrap="none", undo=True,
                      font=("Consolas", 10) if os.name == "nt" else ("DejaVu Sans Mono", 10))
        txt.pack(fill="both", expand=True, padx=8, pady=(8, 4))
        txt.insert("1.0", sp.load_custom(self.radio.storage) or sp.template(self.s))
        tk.Label(top, text="Placeholders, filled at each request: " + " ".join("{" + p + "}" for p in sp.PLACEHOLDERS),
                 bg=BG, fg=DIM, font=UI_FONT, anchor="w", justify="left", wraplength=ui_common.px(860)).pack(fill="x", padx=8)
        state = tk.Label(top, text="", bg=BG, fg=DIM, font=UI_FONT, anchor="w")
        row = ttk.Frame(top)
        row.pack(fill="x", padx=8, pady=6)

        def save_use():
            try:
                sp.save_custom(self.radio.storage, txt.get("1.0", "end-1c") + "\n")
            except OSError as e:
                state.configure(text=f"Not saved: {e}", fg=AMBER)
                return
            self._pg_set(page_custom=True)
            state.configure(text="Saved: this page is served now", fg=LCD)
            self.log("NomadNet page edited by hand saved and in use")

        def automatic():
            txt.delete("1.0", "end")
            txt.insert("1.0", sp.template(self.s))
            state.configure(text="Automatic page loaded: Save to use it as your starting point", fg=DIM)
        ttk.Button(row, text="Save and use", command=save_use).pack(side="left")
        ttk.Button(row, text="Preview", command=lambda: self._pg_preview(txt.get("1.0", "end-1c"))).pack(side="left", padx=6)
        ttk.Button(row, text="Start from the automatic page", command=automatic).pack(side="left")
        ttk.Button(row, text="Close", command=top.destroy).pack(side="right")
        state.pack(fill="x", padx=8, pady=(0, 6))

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
        # fixed width: the second click lands on the same button
        self.st_clear = ttk.Button(row, text="Clear most played", width=22, command=self._stats_clear_top)
        self.st_clear.pack(side="left")
        self._st_clear_job = None
        # top listeners under most played: name and listening time, all time (only who sent a name)
        fbox, self.st_fans = ui_common.tree_box(right, columns=("t", "name"), show="headings", height=4)
        self.st_fans.heading("t", text="Listened")
        self.st_fans.heading("name", text="Top listeners")
        self.st_fans.column("t", width=80, anchor="e", stretch=False)
        self.st_fans.column("name", width=190, anchor="w")
        ui_common.keep_columns(self.st_fans, self.s, "fans", self.save, "name")
        fbox.pack(side="bottom", fill="both", expand=True, pady=(6, 0))
        self.st_fans_shown = None
        top = ttk.Frame(right)
        top.pack(side="top", fill="both", expand=True)
        self.st_top = ttk.Treeview(top, columns=("n", "name"), show="headings", height=5)
        self.st_top.heading("n", text="Plays")
        self.st_top.heading("name", text="Most played")
        self.st_top.column("n", width=50, anchor="e", stretch=False)
        self.st_top.column("name", width=220, anchor="w")
        ui_common.keep_columns(self.st_tree, self.s, "stats", self.save, "what")
        ui_common.keep_columns(self.st_top, self.s, "top", self.save, "name")
        sb2 = ttk.Scrollbar(top, orient="vertical", command=self.st_top.yview)
        self.st_top.configure(yscrollcommand=sb2.set)
        sb2.pack(side="right", fill="y")
        self.st_top.pack(side="left", fill="both", expand=True)
        self.st_shown = {}      # row label -> values on screen
        self.st_top_key = None  # tracks count when the top list was read
        return f

    def _stats_refresh(self):
        v = self.radio.stats.view()
        for i, vals in enumerate(sstats.rows(v["run"], v["all"])):
            iid = f"r{i}"
            if self.st_shown.get(iid) != vals:  # only the rows that changed
                if iid in self.st_shown:
                    self.st_tree.item(iid, values=vals)
                else:
                    self.st_tree.insert("", "end", iid=iid, values=vals)
                self.st_shown[iid] = vals
        try:  # a clear by message changes the base file
            cleared = os.path.getmtime(os.path.join(self.radio.storage, sstats.TOP_BASE_FILE))
        except OSError:
            cleared = 0
        if self.st_top_key != (v["all"]["tracks"], cleared):
            self.st_top_key = (v["all"]["tracks"], cleared)
            self.st_top.delete(*self.st_top.get_children())
            for n, _, name in sstats.top_tracks(self.radio.storage):
                self.st_top.insert("", "end", values=(n, name))
        fans = [(sl.short_time(sec), name) for name, sec in self.radio.stats.top_listeners(20)]
        if fans != self.st_fans_shown:  # minutes change it, not every refresh
            self.st_fans_shown = fans
            t = self.st_fans
            kids = t.get_children()
            for i, vals in enumerate(fans):
                if i < len(kids):
                    if tuple(t.item(kids[i], "values")) != tuple(str(x) for x in vals):
                        t.item(kids[i], values=vals)
                else:
                    t.insert("", "end", values=vals)
            if len(kids) > len(fans):
                t.delete(*kids[len(fans):])

    def _stats_clear_top(self):
        """Two clicks: the first asks, the second (within 15 s, like Stop) clears."""
        if self._st_clear_job is None:
            self.st_clear.configure(text="Click again to clear")
            self.log("Click again within 15 s: most played starts from zero, here and on the NomadNet page")
            self._st_clear_job = self.root.after(15000, self._stats_clear_reset)
            return
        self.root.after_cancel(self._st_clear_job)
        self._stats_clear_reset()
        sstats.clear_top(self.radio.storage)
        self.st_top_key = None
        self._stats_refresh()
        self.log("Most played cleared: counting again from now")

    def _stats_clear_reset(self):
        self._st_clear_job = None
        self.st_clear.configure(text="Clear most played")

    def _tab_log(self, nb):
        f = ttk.Frame(nb, padding=4)
        self.logbox = LogBox(f)
        return f

    # actions
    def _make_source(self):
        if self.v_mode.get() == "url":
            url = self.v_url.get().strip()
            if not url:
                self.log("Set a stream URL in Input first")
                return None
            return rl.Source(url=url, jingles=self.ctl_st.jingles)
        if self.v_mode.get() == "line":
            dev = self.v_input.get().strip()
            if not dev:
                self.log("Choose an input device in Input first")
                return None
            return rl.LineSource(dev)
        folder = self.v_folder.get().strip()
        if not os.path.isdir(folder):
            self.log("Choose an existing folder in Input first")
            return None
        self._set_pl_folder()
        pl = self._playlist_for(folder)
        resume, self._resume = self._resume, None
        if resume:  # after Restart: the track that was on air, from where it was
            pl.play_now(resume[0])
        return rl.Source(folder=folder, playlist=pl, resume=resume, bpm_of=self._bpm().get,
                         mix_log=os.path.join(self.radio.storage, rl.MIX_LOG_FILE),
                         norm=lambda: self.radio.norm_lufs, jingles=self.ctl_st.jingles, **self._folder_opts())

    def _folder_opts(self):
        return {"shuffle": self.v_shuffle.get(), "fade": self.s["fade_s"] if self.v_fade_on.get() else 0,
                "mix": self.s["mix_s"] if self.v_mix_on.get() else 0, "trim": self.v_trim.get(),
                "beats": self.s["beat_n"] if self.v_beat_on.get() else 0,
                "loop_out": self.s["loop_out"], "loop_in": self.s["loop_in"], "loop_n": self.s["loop_n"],
                "loop_times": self.s["loop_times"]}

    def _apply_folder_opts(self):
        self.save()
        src = self.radio.source
        if src is not None and getattr(src, "folder", None):
            for k, v in self._folder_opts().items():
                setattr(src, k, v)

    def go_on_air(self):
        self.save()
        if self.radio.on_air:
            # already on air: change the source live, listeners stay connected
            return self.switch_source()
        rl.set_frame_ms(int(self.v_frame.get()))
        src = self._make_source()
        if src:
            self.radio.name = self.v_name.get().strip() or "radio-lxst"
            self.radio.start(src)

    def switch_source(self):
        self.save()
        src = self._make_source()
        if src:
            o = self._folder_opts()
            self.radio.switch_source(src, o["mix"] or o["fade"])  # crossfade like between tracks

    def next_now(self):
        if not (self.radio.on_air and getattr(self.radio.source, "folder", None)):
            return
        if not self.v_confirm.get():
            return self.skip()
        self._stop_ask_hide()
        self._restart_hide()
        self.next_ask.pack(fill="x", padx=8, pady=(4, 0), after=self.bar)
        if self._next_job:
            self.root.after_cancel(self._next_job)
        self._next_job = self.root.after(15000, self._next_hide)

    def _next_go(self):
        self._next_hide()
        self.skip()

    def _next_hide(self):
        if self._next_job:
            self.root.after_cancel(self._next_job)
            self._next_job = None
        self.next_ask.pack_forget()

    def stop(self):
        if not self.radio.on_air:
            return
        self._restart_hide()
        self._next_hide()
        self.stop_ask.pack(fill="x", padx=8, pady=(4, 0), after=self.bar)
        if self._stop_ask_job:
            self.root.after_cancel(self._stop_ask_job)
        self._stop_ask_job = self.root.after(15000, self._stop_ask_hide)

    def _stop_go(self):
        self._stop_ask_hide()
        if self.radio.on_air:
            self.radio.stop()
            threading.Thread(target=self.radio.going_off, daemon=True).start()

    def _stop_ask_hide(self):
        if self._stop_ask_job:
            self.root.after_cancel(self._stop_ask_job)
            self._stop_ask_job = None
        self.stop_ask.pack_forget()

    def restart_ask(self):
        self._stop_ask_hide()
        self._next_hide()
        self.restart_lbl.configure(text="Restart the station? Listeners will be cut off for a few seconds, no new announce."
                                   if self.radio.on_air else "Restart the station?")
        self.restart_row.pack(fill="x", padx=8, pady=(4, 0), after=self.bar)
        if self._restart_job:
            self.root.after_cancel(self._restart_job)
        self._restart_job = self.root.after(15000, self._restart_hide)

    def _restart_hide(self):
        if self._restart_job:
            self.root.after_cancel(self._restart_job)
            self._restart_job = None
        self.restart_row.pack_forget()

    def restart(self, notify=None, new_identity=False):
        """Same interpreter and arguments as now: the new station waits for the lock of this one."""
        import subprocess
        self._restart_hide()
        self.restarting = True
        self.radio.room_notice("rrc_restart")
        rl.restart_save(self.radio, notify, new_identity)
        try:
            subprocess.Popen([sys.executable] + sys.argv, cwd=os.getcwd(), env=dict(os.environ, RADIO_LXST_RESTART="1"))
        except Exception as e:
            self.log(f"Restart failed: {e}")
            return
        self.log("Restarting")
        self.quit()

    def announce_now(self):
        self.radio.name = self.v_name.get().strip() or "radio-lxst"
        if not self.radio.announce():
            self.log(f"Announce not sent: one every {rl.ANNOUNCE_MIN_GAP // 60} min at most, "
                     f"next in {hms(self.radio.announce_wait())}")

    def _theme_pick(self, name):
        self.s["theme"] = name
        self.save()
        if name != ui_common.THEME:
            self.root.after_idle(self._retheme, name)  # not inside the combobox's own event

    def _theme_saved(self, name):
        """From the theme editor: rebuild even when it is the theme in use (its colours changed)."""
        self.s["theme"] = name
        self.save()
        self.root.after_idle(self._retheme, name)

    def _size_pick(self, size):
        self.s["ui_size"] = size
        self.save()
        if size != ui_common.UI_SIZE:
            ui_common.UI_SIZE = size
            self.root.after_idle(self._retheme, ui_common.THEME)  # same rebuild as a new theme

    def _retheme(self, name):
        """New colours and fonts without a restart: the widgets are made again, audio, RNS and listeners go on."""
        self.save()  # the new widgets start from the settings
        ui_common.apply_theme(name)
        g = globals()
        for k in ("BG", "EDGE", "LCD_BG", "DIM", "LCD", "LCD_DIM", "AMBER"):
            g[k] = getattr(ui_common, k)
        for job in (self._stop_ask_job, self._restart_job, self._pl_ask_job, self._next_job):
            if job:
                self.root.after_cancel(job)
        tab = self.nb.index("current")
        log = self.logbox.text.get("1.0", "end-1c")
        admin_open, admin_hash = self.admin_row.winfo_ismapped(), self.v_admin_hash.get()
        pl_sel = [self.pl_iid[i] for i in self.pl_tree.selection() if i in self.pl_iid]
        pl_y = self.pl_tree.yview()[0]
        rep = (self.rep_text, self.rep_saved, self.rep_cur)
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
        if log:
            self.logbox.add(log)
        if admin_open:
            self._admin_toggle()
            self.v_admin_hash.set(admin_hash)
        self.rep_text, self.rep_saved, self.rep_cur = rep
        self._rep_fill()
        if self.rep_cur in self.rep_rows:
            self.rep_list.selection_clear(0, "end")
            self.rep_list.selection_set(self.rep_rows.index(self.rep_cur))
            self._rep_pick()
        self._pl_refresh()
        rows = [self.pl_rows[p] for p in pl_sel if p in self.pl_rows]
        if rows:
            self.pl_tree.selection_set(rows)
        self.pl_tree.yview_moveto(pl_y)
        self._draw_lcd()
        self.log(f"Theme {name}")

    # admins
    def _admin_toggle(self):
        if self.admin_row.winfo_ismapped():
            self.admin_row.pack_forget()
            self.admin_list.pack_forget()
            return
        after = self.stop_ask if self.stop_ask.winfo_ismapped() else self.bar
        self.admin_row.pack(fill="x", padx=8, pady=(4, 0), after=after)
        self.admin_list.pack(fill="x", padx=8, after=self.admin_row)
        self._admin_show(self.ctl_st.c_admin([]))

    def _admin_show(self, lines, warn=False):
        if not self.v_lxmf_admin.get():
            lines = list(lines) + ["Admin commands are off: Settings, LXMF"]
        self.admin_list.configure(text="\n".join(lines), fg=AMBER if warn else LCD)

    def _admin_edit(self, what):
        try:
            out = self.ctl_st.run(f"admin {what} {self.v_admin_hash.get().strip()}")
        except ctl.CtlError as e:
            return self._admin_show([str(e)], warn=True)
        self.v_admin_hash.set("")
        self.log(out[0] if out and " is " in out[0] else f"Admin {what}: done")
        self._admin_show(self.ctl_st.c_admin([]))

    def _log_line(self, line):
        self.logq.put(line)
        st = getattr(self, "ctl_st", None)
        if st:
            st.add_log(line)  # log N by message

    def _admin_run(self, line, who):
        """From the LXMF thread: the command runs in the Tk thread, the reply comes back here."""
        done, res = threading.Event(), {}

        def job():
            try:
                res["out"] = self._admin_exec(line, who)
            except Exception as e:
                res["err"] = e
            done.set()
        self.root.after(0, job)
        if not done.wait(60):
            raise ctl.CtlError("the station window did not answer in 60 s")
        if "err" in res:
            raise res["err"]
        return res["out"]

    def _admin_exec(self, line, who):
        self.save()  # settings = what the widgets show
        try:
            return self.ctl_st.run(line, who, remote=True)
        finally:
            self._sync_widgets(dict(self.s))
            if line.split()[:1] and line.split()[0].lower() == "reply":
                self._rep_reload()

    def _rep_reload(self):
        # a reply changed by message: shown here too, unless that one is being edited
        new = dict(sl.DEFAULT_REPLIES, **sl.load_replies(self.radio.storage))
        for k in new:
            if self.rep_text.get(k) == self.rep_saved.get(k):
                self.rep_text[k] = new[k]
        self.rep_saved = new
        if self.rep_cur and self.rep_text[self.rep_cur] == new[self.rep_cur]:
            self._rep_pick()
        self._rep_fill()

    def _sync_widgets(self, want):
        """Widgets back in line with the settings a command changed; their traces apply and save them."""
        names = {"gain_db": "v_gain", "limiter_on": "v_lim", "limiter_ceiling_db": "v_ceil", "norm_on": "v_norm",
                 "norm_lufs": "v_norm_lufs", "name": "v_name", "show_name": "v_show", "hide_titles": "v_hide", "frame_ms": "v_frame", "phone_60": "v_phone60",
                 "announce_on_start": "v_ann_start", "announce_every_min": "v_ann_every", "lxmf_on": "v_lxmf",
                 "lxmf_every_h": "v_lxmf_every", "lxmf_admin": "v_lxmf_admin", "remote_shutdown": "v_remote_shut", "slots": "v_slots",
                 "auto_start": "v_auto", "mode": "v_mode", "url": "v_url", "folder": "v_folder",
                 "input_device": "v_input", "shuffle": "v_shuffle", "fade_on": "v_fade_on", "fade_s": "v_fade",
                 "mix_on": "v_mix_on", "mix_s": "v_mix", "trim_silence": "v_trim", "beat_on": "v_beat_on",
                 "beat_n": "v_beat_n", "loop_out": "v_loop_out", "loop_in": "v_loop_in", "loop_n": "v_loop_n",
                 "loop_times": "v_loop_times", "jingle_on": "v_jg_on", "jingle_every": "v_jg_every", "jingle_min": "v_jg_min",
                 "jingle_order": "v_jg_order", "jingle_show": "v_jg_show", "jingle_folder": "v_jg_folder"}
        want = dict(want, monitor_device=want.get("monitor_device") or "Default")
        names["monitor_device"] = "v_mon_dev"
        for key, attr in names.items():
            var = getattr(self, attr, None)
            if var is None or key not in want:
                continue
            v = want[key]
            if isinstance(var, tk.BooleanVar):
                v = bool(v)
            elif isinstance(var, tk.IntVar):
                v = int(v)
            elif isinstance(var, tk.DoubleVar):
                v = float(v)
            else:
                v = "" if v is None else str(v)
            try:
                same = var.get() == v
            except tk.TclError:
                same = False
            if not same:
                var.set(v)
        self.save()
        self.pl_drawn = None  # playlist commands: redraw
        self._pg_sync()
        self._chat_sync()
        self.mtab.sync()

    def master_button(self):
        on = bool(self.s.get("master_on", True))
        self.b_master.configure(text="Master DSP on" if on else "Master DSP off",
                                style="MasterOn.TButton" if on else "MasterOff.TButton")

    def master_toggle(self):
        self.mtab.v["master_on"].set(not self.s.get("master_on", True))  # the tab applies, saves, greys, calls back

    def copy_id(self):
        self.copied("Call ID", self.radio.identity_hash)

    def copied(self, what, text):
        copy_text(self.root, text)
        self.flash = (f"Copied {what}: {text}", time.time() + 3)
        self.status.configure(text=self.flash[0], fg=LCD)

    def _id_msg(self, text, colour=None):
        self.flash = (text, time.time() + 5)
        self.status.configure(text=text, fg=colour or LCD)
        self.log(text)

    def _id_export(self):
        h = self.radio.identity_hash
        path = filedialog.asksaveasfilename(title="Export the station identity", initialfile=f"identity_{h}",
                                            filetypes=(("Identity file", "*"), ("Base32 text", "*.txt")))
        if not path:
            return
        try:
            if path.lower().endswith(".txt"):
                with open(path, "w", encoding="ascii", newline="\n") as f:
                    f.write(rl.identity_text(self.radio.identity) + "\n")
            else:
                self.radio.identity.to_file(path)
        except OSError as e:
            return self._id_msg(f"Export failed: {e}", AMBER)
        self._id_msg(f"Identity {h} exported to {path}: keep it private")

    def _id_copy(self):
        copy_text(self.root, rl.identity_text(self.radio.identity))
        self._id_msg("Copied the identity as base32: keep it private")

    def _id_import(self):
        path = filedialog.askopenfilename(title="Import a station identity")
        if not path:
            return
        try:
            with open(path, "rb") as f:
                data = f.read(4097)
        except OSError as e:
            return self._id_msg(f"Import failed: {e}", AMBER)
        self._id_offer(rl.identity_parse(data) if len(data) <= 4096 else None, os.path.basename(path))

    def _id_paste(self):
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            text = ""
        self._id_offer(rl.identity_parse(text[:4096]), "the clipboard")

    def _id_new(self):
        self._id_ask(RNS.Identity(), "Make a new identity")

    def _id_offer(self, ident, where):
        if ident is None:
            return self._id_msg(f"No identity in {where} (raw 64 bytes, hex, base32 or base64)", AMBER)
        if ident.hash == self.radio.identity.hash:
            return self._id_msg(f"{where} holds the identity already in use", AMBER)
        self._id_ask(ident, f"Use identity {ident.hash.hex()} from {where}")

    def _id_ask(self, ident, what):
        self._id_new_ident = ident
        self.id_ask_lbl.configure(text=f"{what}? Call ID, LXMF and node address change, listeners must find "
                                       f"the new one. The old identity goes to {rl.IDENTITY_BACKUPS}. "
                                       "The new one makes its announce stamps first: on air after a few minutes.")
        self.id_row.grid_remove()
        self.id_ask.grid(row=11, column=1, columnspan=3, sticky="w", pady=(4, 0))
        if getattr(self, "_id_job", None):
            self.root.after_cancel(self._id_job)
        self._id_job = self.root.after(30000, self._id_hide)

    def _id_hide(self):
        if getattr(self, "_id_job", None):
            self.root.after_cancel(self._id_job)
            self._id_job = None
        self._id_new_ident = None
        self.id_ask.grid_remove()
        self.id_row.grid()

    def _id_apply(self):
        ident, path = self._id_new_ident, self.s["identity"]
        self._id_hide()
        if ident is None:
            return
        try:
            bak = rl.identity_replace(path, ident)
        except OSError as e:
            return self._id_msg(f"Identity not changed: {e}", AMBER)
        self.log(f"Identity {self.radio.identity_hash} saved in {bak}" if bak else "No old identity file to back up")
        self.log(f"New identity {ident.hash.hex()}, restarting")
        self.restart(new_identity=True)

    def _listener_menu(self, ev):
        row = self.tree.identify_row(ev.y)
        if not row:
            return
        self.tree.selection_set(row)
        lid = self.tree.item(row, "values")[0]
        if len(lid) != 32:
            return
        context_menu(self.root, ev, [
            ("Copy listener ID", lambda: self.copied("listener ID", lid)),
            ("Copy listener LXMF address", lambda: self.copied("listener LXMF address", hash_of("lxmf.delivery", lid))),
            None,
            ("Kick (can call again)", lambda: self._kick(lid, False)),
            ("Ban (kept out, unban CALLID to let back in)", lambda: self._kick(lid, True)),
        ])

    def _kick(self, lid, ban):
        cut = self.radio.kick(lid, ban=ban)
        self.log(f"{'Banned' if ban else 'Kicked'} {lid}" + ("" if cut else " (not listening now)"))

    def _copy_listener(self):
        sel = self.tree.selection()
        if sel:
            lid = self.tree.item(sel[0], "values")[0]
            if len(lid) == 32:
                self.copied("listener ID", lid)

    def skip(self):
        if self.radio.source and self.radio.source.folder:
            self.radio.source.skip()

    def refresh_inputs(self):
        devs = rl.list_inputs()
        cur = self.v_input.get()
        if cur and cur not in devs:
            devs.append(cur)  # keep the saved one even if unplugged now
        self.cb_input["values"] = devs

    def browse(self):
        d = filedialog.askdirectory(initialdir=self.v_folder.get() or HERE)
        if d:
            self.v_folder.set(os.path.normpath(d))
            self.v_mode.set("folder")
            self._set_pl_folder()

    # local monitor
    def _monitor_device(self):
        d = self.v_mon_dev.get()
        return "" if d == "Default" else d

    def toggle_monitor(self):
        if self.radio.monitor:
            self.radio.monitor.stop()
            self.radio.monitor = None
            self.log("Monitor off")
            return
        dev = self._monitor_device()
        src = self.radio.source
        if isinstance(src, rl.LineSource) and src.device.startswith("Loopback: "):
            if src.device[len("Loopback: "):] == (dev or rl.default_output_name()):
                self.log("Monitor not started: it would play into the same device the input records (feedback)")
                return
        mon = rc.monitor_player(dev or None)
        mon.start()
        self.radio.monitor = mon
        self.log(f"Monitor on: {dev or 'default output'}")

    def _monitor_device_changed(self):
        self.save()
        if self.radio.monitor:  # restart on the new device
            self.toggle_monitor()
            self.toggle_monitor()

    def _apply_announce(self):
        self.radio.announce_on_start = bool(self.s["announce_on_start"])
        try:
            self.radio.announce_every_min = int(self.s["announce_every_min"])
        except (TypeError, ValueError):
            pass
        self.s["announce_every_min"] = self.radio.announce_every_min
        try:
            self.radio.lxmf_every_h = int(self.s["lxmf_every_h"])
        except (TypeError, ValueError):
            pass
        self.s["lxmf_every_h"] = self.radio.lxmf_every_h
        try:
            self.radio.slots = max(0, min(99, int(self.s["slots"])))
        except (TypeError, ValueError):
            pass
        self.s["slots"] = self.radio.slots
        if bool(self.s["lxmf_on"]) != self.radio.lxmf_on:
            self.radio.lxmf_on = bool(self.s["lxmf_on"])
        self.radio.admin_on = bool(self.s.get("lxmf_admin", True))

    def _mix_changed(self):
        g = round(float(self.v_gain.get()) * 2) / 2
        self.radio.gain_db = g
        self.gain_lbl.configure(text=f"{g:+.1f} dB")
        self.radio.limiter_on = bool(self.v_lim.get())
        try:
            self.radio.limiter.ceiling_db = max(-12.0, min(0.0, float(self.v_ceil.get())))
        except ValueError:
            pass
        norm = int(self.v_norm_lufs.get()) if self.v_norm.get() else None
        if norm != self.radio.norm_lufs:
            self.radio.norm_lufs = norm
            self.pl_drawn = None  # Gain column follows the new target
        self.save()

    def _show_later(self):
        if self._show_job:
            self.root.after_cancel(self._show_job)
        self._show_job = self.root.after(800, self._show_changed)

    def _show_changed(self):
        self._show_job = None
        show = ctl.show_clean(self.v_show.get())
        if show == self.radio.show_name:
            return
        self.radio.show_name = show
        self.save()
        self.log(f"Transmission name: {show}" if show else "Transmission name off")
        self._hide_warn()

    def _hide_changed(self):
        on = self.v_hide.get()
        self.radio.hide_titles = on
        self.save()
        self.log("Titles hidden: listeners see only the transmission name" if on else "Titles shown")
        self._hide_warn()
        if on and not self.radio.show_name:
            from tkinter import messagebox
            messagebox.showwarning("Hide titles", "There is no transmission name: listeners will see no title "
                                   "at all, and !now / !last will not answer.\n\nSet a transmission name to show one.",
                                   parent=self.root)

    def _hide_warn(self):
        if hasattr(self, "hide_warn"):
            self.hide_warn.configure(text="no transmission name: no title at all"
                                     if self.v_hide.get() and not ctl.show_clean(self.v_show.get()) else "")

    def _output_changed(self):
        self.save()
        self._apply_announce()
        if self.v_phone60.get() != rl.PHONE_60:
            rl.set_phone_60(self.v_phone60.get())
            self.log(f"Phones get {'60 ms packets always' if rl.PHONE_60 else 'the station quality'}")
        if int(self.v_frame.get()) != rl.PACKET_MS:
            rl.set_frame_ms(int(self.v_frame.get()))  # live: our clients get the new packets from the next one
            self.log(f"Quality: {'Steady' if rl.PACKET_MS >= 120 else 'High'}, {rl.PACKET_MS} ms packets")
        if not self.radio.on_air:
            self.radio.name = self.s["name"]

    def save(self):
        try:
            every = int(self.v_ann_every.get())
        except (ValueError, AttributeError):
            every = self.s["announce_every_min"]
        every = max(rl.ANNOUNCE_MIN_EVERY, every) if every > 0 else 0
        try:
            lx_every = max(rl.LXMF_MIN_EVERY_H, int(self.v_lxmf_every.get()))
        except (ValueError, AttributeError):
            lx_every = self.s["lxmf_every_h"]
        try:
            slots = max(0, min(99, int(self.v_slots.get())))
        except (ValueError, AttributeError):
            slots = self.s["slots"]
        secs = {}
        for k, var in (("fade_s", "v_fade"), ("mix_s", "v_mix")):
            try:
                secs[k] = max(1, min(30, int(float(getattr(self, var).get()))))
            except (ValueError, AttributeError):
                secs[k] = self.s[k]
        try:
            self.s.update(secs)
            self.s.update({"fade_on": self.v_fade_on.get(), "mix_on": self.v_mix_on.get(),
                           "trim_silence": self.v_trim.get(), "beat_on": self.v_beat_on.get()})
            n = self.v_beat_n.get()
            self.s["beat_n"] = int(n) if n.isdigit() and int(n) in BEAT_CHOICES else self.s["beat_n"]
            self.s.update(loop_out=self.v_loop_out.get(), loop_in=self.v_loop_in.get())
            for k, var, ok in (("loop_n", self.v_loop_n, rl.LOOP_CHOICES), ("loop_times", self.v_loop_times, rl.LOOP_TIMES)):
                v = var.get()
                self.s[k] = int(v) if v.isdigit() and int(v) in ok else self.s[k]
            self.s["confirm_play"] = self.v_confirm.get()
            v = self.v_jg_every.get().strip()
            m = self.v_jg_min.get().strip()
            self.s["jingle_min"] = max(1, min(240, int(m))) if m.isdigit() else self.s["jingle_min"]
            self.s.update(jingle_on=self.v_jg_on.get(), jingle_show=self.v_jg_show.get(),
                          jingle_folder=self.v_jg_folder.get().strip(),
                          jingle_order=self.v_jg_order.get() if self.v_jg_order.get() in rl.JINGLE_ORDERS else "name",
                          jingle_every=max(1, min(99, int(v))) if v.isdigit() else self.s["jingle_every"])
        except AttributeError:
            pass
        try:
            self.s.update({
                "name": self.v_name.get(), "show_name": ctl.show_clean(self.v_show.get()), "hide_titles": self.v_hide.get(), "mode": self.v_mode.get(), "url": self.v_url.get(),
                "folder": self.v_folder.get(), "shuffle": self.v_shuffle.get(),
                "input_device": self.v_input.get(), "monitor_device": self._monitor_device(),
                "frame_ms": int(self.v_frame.get()), "phone_60": self.v_phone60.get(), "announce_on_start": self.v_ann_start.get(),
                "announce_every_min": every, "auto_start": self.v_auto.get(),
                "gain_db": self.radio.gain_db, "limiter_on": self.radio.limiter_on,
                "limiter_ceiling_db": self.radio.limiter.ceiling_db,
                "norm_on": self.v_norm.get(), "norm_lufs": int(self.v_norm_lufs.get()),
                "lxmf_on": self.v_lxmf.get(), "lxmf_every_h": lx_every, "slots": slots,
                "lxmf_admin": self.v_lxmf_admin.get(), "remote_shutdown": self.v_remote_shut.get(),
            })
        except AttributeError:
            return  # widgets not built yet
        try:
            with open(SETTINGS, "w", encoding="utf-8") as f:
                json.dump(self.s, f, indent=2)
        except OSError as e:
            self.log(f"Could not save settings: {e}")

    def log(self, msg):
        self.logq.put(f"[{time.strftime('%H:%M:%S')}] {msg}")

    def _geometry_changed(self, geo, zoomed):
        kv = {"zoomed": zoomed, **({"geometry": geo} if geo else {})}
        self.s.update(kv)
        ui_common.merge_json(SETTINGS, kv)

    def quit(self):
        geo, zoomed = ui_common.window_place(self.root)
        self.s.update({"zoomed": zoomed, **({"geometry": geo} if geo else {})})
        self.save()
        try:
            self.radio.stats.save()
        except Exception:
            pass
        try:
            if self.radio.monitor:
                self.radio.monitor.stop()
            if self.radio.on_air and not getattr(self, "restarting", False):
                self.radio.room_notice("rrc_off_air")
            self.radio.stop() if self.radio.on_air else None
        except Exception:
            pass
        try:
            if self.radio.chat:
                self.radio.chat.stop()  # leaves the room: the others see it go
        except Exception:
            pass
        try:
            self.radio.remote.close()
        except Exception:
            pass
        time.sleep(0.3)  # let audio threads leave WASAPI before exit
        self.root.destroy()
        stop_children()
        os._exit(0)

    # refresh
    def _update(self):
        self.tick += 1
        snap = self.radio.snapshot()
        self.snap = snap
        rows = self.radio.meter_recent(0.13)  # every frame since the last refresh: no peak missed
        self.lim_now = max((r[3] for r in rows), default=0.0)
        for i in (0, 1):
            lv = max((r[1 + i] for r in rows), default=0.0)
            self.vu[i] = lv if lv > self.vu[i] else self.vu[i] * 0.8
        self._lim_mark(snap)
        self._draw_lcd()

        if self.tick % 4 == 0:
            self.mtab.tick(snap)
            self._sch_fill()
        if self.tick % 4 == 0 and self.radio.page:
            pg = self.radio.page
            if pg.visits.total:
                self.pg_served.configure(text=f"visits today {pg.visits.today}, total {pg.visits.total}")
            st = pg.stamp_text() if self.s["page_node"] else ""
            self.pg_stamp.configure(text=st, foreground=AMBER if pg.stamp_state in ("waiting", "calculating") else LCD)
        if self.tick % 4 == 0:
            # rows updated in place (iid = listener id): selection and right-click menu survive the refresh
            keep = []
            for row in snap["rows"]:
                sub = "✓" if row["sub"] else ""
                if row["state"] == "listening":
                    vals = (row["id"], row["user"], row["app"], sub, row["profile"], hms(row["time"]),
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
            self.lst_info.configure(text=f"Peak {snap['peak']}   Calls {snap['calls']}   "
                                         f"Sent {RNS.prettysize(snap['bytes'])}")
            self.in_info.configure(text=f"Source: {snap['source_state']}   {snap['now_playing']}")
            na = snap["next_announce"]
            self.ann_info.configure(text=f"next announce in {hms(max(0, na))}" if na is not None else "")
            if time.time() > self.flash[1]:
                self.status.configure(text=f"Reticulum {'LOST' if rns_lost() else 'ok'}   packets {rl.PACKET_MS} ms   "
                                           f"buffer {snap['buffer_ms'] / 1000:.1f} s   "
                                           f"send late {snap['late_ms']:.0f} ms (max {self.late_peak:.0f})   "
                                           f"missing frames {self.radio.underruns}", fg=DIM)
            self.late_peak = max(self.late_peak, snap["late_ms"])  # kept: a glitch heard can be matched later
            self.radio.max_late = 0.0
            on = snap["on_air"]
            self.b_stop.state(["!disabled"] if on or snap["waiting"] else ["disabled"])
            src = self.radio.source
            self.b_skip.state(["!disabled"] if on and src and src.folder else ["disabled"])
            self.b_next.state(["!disabled"] if on and src and src.folder else ["disabled"])
            self.b_switch.state(["!disabled"] if on else ["disabled"])
            aw = snap["announce_wait"]
            self.b_ann.configure(text=f"Announce in {int(aw) // 60}:{int(aw) % 60:02d}" if aw else "Announce now")
            self.b_ann.state(["disabled"] if aw else ["!disabled"])
            self._pl_refresh()
            self._chat_refresh()
            if self.tick % 16 == 0:
                self._stats_refresh()
                self._jg_info()

        try:
            while True:
                self.logbox.add(self.logq.get_nowait())
        except queue.Empty:
            pass
        self.root.after(120, self._update)

    def _lcd_h(self):
        return ui_common.LCD_H + WAVE_EXTRA if self.v_wave.get() else ui_common.LCD_H

    def _bar_y(self):
        return ui_common.BAND_BAR_Y + WAVE_EXTRA if self.v_wave.get() else ui_common.BAND_BAR_Y

    def _effects_pick(self):
        self.s["effects"] = ui_common.EFFECTS = self.v_effects.get()
        self.save()
        self._draw_lcd()

    def _wave_pick(self):
        self.s["waveform"] = self.v_wave.get()
        self.save()
        self.lcd.configure(height=ui_common.px(self._lcd_h()))
        self._draw_lcd()

    def _spectrum_pick(self):
        self.s["spectrum"] = self.v_spectrum.get()
        self.save()
        self.spectrum = ui_common.Spectrum(rl.SAMPLE_RATE)  # starts from zero when switched on again

    def _lim_mark(self, snap):
        """Thousandths of the track on air where the limiter acted, for the waveform."""
        path = getattr(self.radio.source, "now_path", None) if snap["on_air"] and snap["progress"] else None
        if self.lim_marks[0] != path:
            self.lim_marks = (path, set())
        pos, dur = snap["progress"] or (0, 0)
        if path and dur > 0 and self.lim_now >= 0.05:
            self.lim_marks[1].add(min(999, int(pos / dur * 1000)))

    def _rrc_state(self):
        """on = in the room, wait = chat on but not in yet (connecting, kicked), off."""
        ch = self.radio.chat
        return "on" if ch and ch.joined else "wait" if ch and ch.want else "off"

    def _draw_spectrum(self, c, w, text_rows, frame, on):
        """Analyser in the free space right of the first text rows, left of VOL / LIM / OUT. Off = no FFT, nothing drawn."""
        from tkinter import font as tkfont
        if not self.v_spectrum.get():
            return
        if not hasattr(self, "spectrum"):
            self.spectrum = ui_common.Spectrum(rl.SAMPLE_RATE)
        x0 = 12 + max(ui_common.text_w(ui_common.LCD_FONT, t) for t in text_rows) + 24
        keep = getattr(self, "_spec_x0", (0, 0))
        x0 = max(x0, keep[1]) if keep[0] == w else x0  # no jumping when a row gets shorter
        self._spec_x0 = (w, x0)
        snap = getattr(self, "snap", None) or {}
        title = (self.radio.name or "radio-lxst")[:34]
        top = ui_common.spectrum_top(title, x0)
        self.spectrum.draw(c, x0, top, values_x(w) - 10, ui_common.BAND_Y - 4, frame, on,
                           gr=self.lim_now if snap.get("limiter_on") else None,
                           ceiling_db=snap.get("ceiling_db") if snap.get("limiter_on") else None)
        return x0, top

    def _draw_lcd(self):
        self._paint_lcd()
        ui_common.lcd_scale(self.lcd)

    def _paint_lcd(self):
        """The display at 100%: _draw_lcd grows it to the UI size."""
        c = self.lcd
        c.delete("all")
        w, h = ui_common.lcd_size(c, self._lcd_h())
        snap = getattr(self, "snap", None) or self.radio.snapshot()
        on = snap["on_air"]
        ui_common.draw_theme_fx(c, w, h, on)

        name = (self.radio.name or "radio-lxst")[:34]
        c.create_text(12, 18, text=name, anchor="w", fill=LCD if on else LCD_DIM, font=LCD_BIG)
        blink = (self.tick // 5) % 2 == 0
        if on and rns_lost():
            draw_badge(c, w, "WAITING", True, blink, AMBER)
        elif snap["waiting"]:
            draw_badge(c, w, "STAMPS", True, blink, AMBER)
        else:
            draw_badge(c, w, "ON AIR" if on else "OFF AIR", on, blink)

        vx = values_x(w)
        lcd_value(c, vx, 40, f"VOL {snap['gain_db']:+5.1f}", "dB", LCD if on else LCD_DIM)
        if snap["limiter_on"]:
            gr = self.lim_now if on else 0.0
            col = AMBER if gr >= 0.5 else (LCD if on else LCD_DIM)
            lcd_value(c, vx, 55, f"LIM {-gr:5.1f}" if gr >= 0.05 else "LIM    ok", "dB" if gr >= 0.05 else "", col)
        else:
            lcd_value(c, vx, 55, "LIM   off", "", LCD_DIM)
        od = snap.get("out_db")
        lcd_value(c, vx, 70, f"OUT {od:5.1f}" if od is not None else "OUT    --", "LUFS", LCD if on else LCD_DIM)
        rms = snap.get("out_rms")
        lcd_value(c, vx, 85, f"OUT {rms:5.1f}" if rms is not None else "OUT    --", "dB RMS",
                  LCD if on else LCD_DIM)
        pk = ui_common.peak_db(c, self.vu, on)
        lcd_value(c, vx, 100, f"OUT {pk:5.1f}" if pk is not None else "OUT    --", "dBFS pk",
                  LCD if on else LCD_DIM)

        lines = [
            f"CALL ID   {self.radio.identity_hash}",
            f"LISTENERS {(str(snap['listeners']) + (f'/{self.radio.slots}' if self.radio.slots else '')):<5} PEAK {snap['peak']:<3} SENT {RNS.prettysize(snap['bytes'])}",
            f"UPTIME    {hms(snap['uptime'])}   SRC {snap['source_state'].upper()}",
            f"LXMF: {'on' if self.radio.lxmf_on else 'off'}   NOMADNET: {'on' if self.s.get('page_node') else 'off'}   "
            f"RRC: {self._rrc_state()}",
        ]
        for i, t in enumerate(lines):
            c.create_text(12, 44 + i * 18, text=t, anchor="w", fill=LCD if on else LCD_DIM, font=LCD_FONT,
                          tags=("cid",) if i == 0 else ())
        spec = self._draw_spectrum(c, w, lines, self.radio.spec_frame if on and max(snap["levels"]) > 0 else None, on)
        ui_common.draw_separators(c, w, h, spec)
        # MON in its own cell under the VU column
        c.create_line(w - 102, ui_common.BAND_Y, w - 102, ui_common.BAND_SEP_Y,
                      fill=ui_common.mix_color(LCD_DIM, LCD_BG, 0.35))

        # bottom band, full width: track row with MON at its end, waveform in its own section, progress bar
        ty = ui_common.BAND_TEXT_Y
        if snap["stamps_ready"]:
            ui_common.draw_track(c, ty, w - 110, self.radio.now_playing_text(public=False) if on else snap["now_playing"],
                                 self.radio.show_name, on, self.tick // 2)
        else:
            band = (f"STAMPS  preparing {snap['stamps_done']}/{snap['stamps_total']}" +
                    (", on air when ready" if snap["waiting"] else ", first start only"))
            c.create_text((12 + w - 110) // 2, ty, text=band, fill=AMBER, font=LCD_BOLD)
        bar = draw_progress(c, 12, w - 12, self._bar_y(), snap["progress"], on, snap["live_text"], self.tick // 2,
                            mixing=snap.get("mixing") and blink)
        wave = False
        if self.v_wave.get():
            ly = ui_common.BAND_SEP_Y + WAVE_EXTRA
            c.create_line(8, ly, w - 8, ly, fill=ui_common.mix_color(LCD_DIM, LCD_BG, 0.35))
        if bar and self.v_wave.get():  # whole track above the bar, drawn when ffmpeg has read it
            src = self.radio.source
            path = getattr(src, "now_path", None) if on and snap["progress"] else None
            pos, dur = snap["progress"] or (0, 0)
            if not hasattr(self, "wave"):
                self.wave = ui_common.Waveform()
            nm = self.radio.norm_now() or {}
            gain = 10 ** ((snap["gain_db"] + nm.get("gain_db", 0.0)) / 20)
            marks = self.lim_marks[1] if self.lim_marks[0] == path else ()
            wave = self.wave.draw(c, bar[0], bar[1], WAVE_Y, WAVE_HALF, path, pos / dur if dur else 0, on,
                                  mixing=snap.get("mixing") and blink, gain=gain, marks=marks,
                                  ceiling=10 ** (snap["ceiling_db"] / 20) if snap["limiter_on"] else None)
        # click on the bar or the waveform = seek (folder track on air)
        self._seek_bar = (bar, snap["progress"][1], wave) if bar and on and snap["progress"] else None
        mon = self.radio.monitor is not None
        # centred in its cell (w-102 .. w-8), clear of the band lines
        c.create_rectangle(w - 88, ty - 7, w - 22, ty + 7, outline=LCD if mon else LCD_DIM,
                           fill=LCD if mon else LCD_BG, tags=("mon",))
        c.create_text(w - 55, ty, text="MON", fill=LCD_BG if mon else LCD_DIM, font=LCD_BOLD, tags=("mon",))
        draw_vu(c, w, self.vu, on, snap["ceiling_db"] if snap["limiter_on"] else None)


WAVE_EXTRA = ui_common.PWAVE_EXTRA  # waveform section between track row and bar, same as the player
WAVE_Y = ui_common.BAND_SEP_Y + WAVE_EXTRA // 2  # waveform centre
WAVE_HALF = 17                                   # half height: limiter ticks and head stay inside the section


def open_remote(target=""):
    """The remote control window in its own process."""
    import subprocess
    exe = sys.executable
    if os.name == "nt" and exe.lower().endswith("python.exe") and os.path.isfile(exe[:-10] + "pythonw.exe"):
        exe = exe[:-10] + "pythonw.exe"
    subprocess.Popen([exe, os.path.join(HERE, "radio_gui.py"), SETTINGS, "--remote"] + ([target] if target else []),
                     cwd=HERE)


def main():
    if REMOTE is not None:
        import remote_gui
        return remote_gui.main(SETTINGS, REMOTE)
    app_id("station")  # before any window, also the "already running" box
    storage = os.path.dirname(os.path.abspath(load_settings()["identity"]))
    lock = rl.lock_station(storage)
    if lock is None and os.environ.pop("RADIO_LXST_RESTART", None):
        for _ in range(150):  # the old station is still closing
            time.sleep(0.1)
            lock = rl.lock_station(storage)
            if lock:
                break
    if lock is None:
        print(rl.already_on(storage), flush=True)
        r = tk.Tk()
        r.withdraw()
        from tkinter import messagebox
        messagebox.showinfo("radio-lxst station", rl.already_on(storage))
        r.destroy()
        sys.exit(1)
    try:  # native crashes leave a trace even under pythonw
        path = os.path.join(storage, "station_crash.log")
        big = os.path.isfile(path) and os.path.getsize(path) > 1_000_000
        main.crash = open(path, "w" if big else "a", encoding="utf-8")
        faulthandler.enable(file=main.crash, all_threads=True)
    except OSError:
        pass
    root = tk.Tk()
    set_icon(root, "station")
    try:
        App(root)
    except Exception as e:
        import traceback
        traceback.print_exc()
        sys.exit(f"radio-lxst could not start: {e}")
    root.mainloop()


if __name__ == "__main__":
    main()
