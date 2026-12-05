"""MASTER OUT tab of the station: the master chain (master.py) plus the limiter and Normalize of the volume row."""
import tkinter as tk
from tkinter import ttk

import numpy as np

import master as mastering
import radio_lxst as rl
import ui_common as U

CURVE_W, CURVE_H = 360, 56
EQ_LABELS = ("60", "150", "400", "1k", "3k", "6k", "12k")
# key, label, unit, low, high, step
COMP_FIELDS = (("master_comp_thr", "Threshold", "dB", -48, 0, 1), ("master_comp_ratio", "Ratio", ": 1", 1, 20, 0.5),
               ("master_comp_makeup", "Makeup", "dB", -6, 18, 0.5))
TIME_FIELDS = (("master_comp_attack", "Attack", "ms", 0.5, 200, 1), ("master_comp_release", "Release", "ms", 10, 2000, 10))
MB_FIELDS = (("master_mb_thr", -48, 0, 1), ("master_mb_ratio", 1, 20, 0.5), ("master_mb_gain", -6, 18, 0.5))
LIMITS = {"master_agc_target": (-24, -8), "master_agc_range": (1, 18), "master_mono_hz": mastering.MONO_HZ,
          "master_deess_thr": (-50, -10), **{c[0]: (c[3], c[4]) for c in COMP_FIELDS + TIME_FIELDS}}
INTS = {"master_agc_target", "master_agc_range", "master_mono_hz", "master_deess_thr", "master_sat_drive", "master_width"}
BANDS = ("1 band", "3 bands")
GR_W = 90


def _num(v, lo, hi):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError, tk.TclError):
        return None


def _bar(c, db, full=12):
    c.delete("all")
    if db is not None:
        w = int(c.cget("width"))
        c.create_rectangle(w - min(w, db / full * w), 0, w, U.px(12), fill=U.RED, width=0)


class MasterTab:
    def __init__(self, app, nb):
        self.app, self.s = app, app.s
        self._job = None
        self._quiet = False  # widgets set from code: no Custom, no save loop
        f = self.frame = ttk.Frame(nb, padding=(10, 8))
        f.columnconfigure(1, weight=1)
        self.v = {}
        top = ttk.Frame(f)
        top.grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(top, text="Master DSP", variable=self._var("master_on", tk.BooleanVar)).pack(side="left")
        ttk.Label(top, text="Preset").pack(side="left", padx=(16, 4))
        self.v_chain = tk.StringVar(value=self.s.get("master_preset") or "Custom")
        cb = ttk.Combobox(top, textvariable=self.v_chain, values=list(mastering.CHAIN_PRESETS) + ["Custom"],
                          state="readonly", width=17)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self._chain_picked())
        self.chain_desc = ttk.Label(top, text="", style="Dim.TLabel")
        self.chain_desc.pack(side="left", padx=(10, 0))
        self.cost = tk.Label(f, text="", bg=U.PANEL, fg=U.DIM, font=U.UI_FONT, anchor="e")
        self.cost.grid(row=0, column=1, sticky="e")
        left, right = ttk.Frame(f), ttk.Frame(f)
        left.grid(row=1, column=0, sticky="nw", padx=(0, 18), pady=(4, 0))
        right.grid(row=1, column=1, sticky="nw", pady=(4, 0))
        self.sides = (left, right)
        self._filters(left)
        self._eq(left)
        self._limiter(left)
        self._agc(right)
        self._deess(right)
        self._comp(right)
        self._sat(right)
        for k, var in self.v.items():
            var.trace_add("write", lambda *a, k=k: self._changed(k))
        self._show_bands()
        self._draw_curve()
        self._on_state()

    # building
    def _title(self, p, text, pady=(0, 1)):
        tk.Label(p, text=text, bg=U.PANEL, fg=U.AMBER, font=U.UI_FONT).pack(anchor="w", pady=pady)

    def _var(self, key, kind):
        v = self.v[key] = kind(value=self.s[key])
        return v

    def _spin(self, p, key, lo, hi, inc, width=5, var=None):
        if var is None:
            val = self.s[key]
            var = self.v[key] = tk.StringVar(value=f"{val:g}" if isinstance(val, float) else str(val))
        sb = ttk.Spinbox(p, width=width, textvariable=var, from_=lo, to=hi, increment=inc)
        if key:
            sb.bind("<FocusOut>", lambda e: self._set_quiet(key, self.s[key]))
        return sb

    def _now(self, p):
        lbl = ttk.Label(p, text="", style="Dim.TLabel")
        lbl.pack(side="left", padx=(12, 0))
        return lbl

    def _filters(self, p):
        self._title(p, "Filters and stereo")
        row = ttk.Frame(p)
        row.pack(anchor="w")
        ttk.Checkbutton(row, text=f"Low cut {mastering.LOW_CUT_HZ} Hz", variable=self._var("master_low_cut", tk.BooleanVar)).pack(side="left")
        ttk.Checkbutton(row, text=f"High cut {mastering.HIGH_CUT_HZ // 1000} kHz",
                        variable=self._var("master_high_cut", tk.BooleanVar)).pack(side="left", padx=(16, 0))
        row = ttk.Frame(p)
        row.pack(anchor="w", pady=(2, 0))
        ttk.Checkbutton(row, text="Mono bass under", variable=self._var("master_mono_bass", tk.BooleanVar)).pack(side="left")
        self._spin(row, "master_mono_hz", *mastering.MONO_HZ, 10, 4).pack(side="left", padx=(4, 0))
        ttk.Label(row, text="Hz").pack(side="left", padx=(3, 12))
        ttk.Label(row, text="Width").pack(side="left")
        v = self.v["master_width"] = tk.DoubleVar(value=float(self.s["master_width"]))
        sc = ttk.Scale(row, from_=0, to=200, length=U.px(84), variable=v)
        sc.pack(side="left", padx=4)
        sc.bind("<Double-Button-1>", lambda e: v.set(100.0))
        self.width_lbl = tk.Label(row, text="", bg=U.PANEL, fg=U.LCD, font=U.UI_FONT, width=5, anchor="w")
        self.width_lbl.pack(side="left")

    def _eq(self, p):
        self._title(p, "EQ", pady=(8, 1))
        row = ttk.Frame(p)
        row.pack(anchor="w")
        ttk.Checkbutton(row, text="EQ", variable=self._var("master_eq_on", tk.BooleanVar)).pack(side="left")
        ttk.Label(row, text="Preset").pack(side="left", padx=(16, 4))
        self.v_eq_preset = tk.StringVar(value=self.s["master_eq"])
        cb = ttk.Combobox(row, textvariable=self.v_eq_preset, values=list(mastering.EQ_PRESETS) + ["Custom"],
                          state="readonly", width=11)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self._eq_preset())
        ttk.Label(row, text="double click = 0", style="Dim.TLabel").pack(side="left", padx=(10, 0))
        bands = ttk.Frame(p)
        bands.pack(anchor="w", pady=(4, 0))
        self.v_bands, self.band_lbl = [], []
        gains = list(self.s["master_eq_gains"]) + [0] * 7
        for i, name in enumerate(EQ_LABELS):
            col = ttk.Frame(bands)
            col.grid(row=0, column=i, padx=4)
            v = tk.DoubleVar(value=float(gains[i]))
            lbl = tk.Label(col, text="", bg=U.PANEL, fg=U.LCD, font=U.UI_FONT, width=5)
            lbl.pack()
            sc = ttk.Scale(col, from_=mastering.EQ_RANGE, to=-mastering.EQ_RANGE, orient="vertical", length=U.px(58), variable=v)
            sc.pack()
            sc.bind("<Double-Button-1>", lambda e, v=v: v.set(0.0))
            ttk.Label(col, text=name, style="Dim.TLabel").pack()
            v.trace_add("write", lambda *a: self._band_moved())
            self.v_bands.append(v)
            self.band_lbl.append(lbl)
        self.curve = tk.Canvas(p, width=U.px(CURVE_W), height=U.px(CURVE_H), bg=U.LCD_BG, highlightthickness=1,
                               highlightbackground=U.EDGE)
        self.curve.pack(anchor="w", pady=(4, 0))
        self._band_labels()

    def _limiter(self, p):
        a = self.app
        p = self.lim_sec = ttk.Frame(p)  # stays usable with the master off
        p.pack(anchor="w", fill="x")
        lo, hi = rl.NORM_LUFS
        self._title(p, "Limiter and Normalize (as in the volume row)", pady=(8, 1))
        row = ttk.Frame(p)
        row.pack(anchor="w")
        ttk.Checkbutton(row, text="Limiter", variable=a.v_lim).pack(side="left")
        ttk.Label(row, text="ceiling").pack(side="left", padx=(16, 4))
        ttk.Spinbox(row, from_=-12, to=0, increment=0.5, width=5, textvariable=a.v_ceil).pack(side="left")
        ttk.Label(row, text="dB").pack(side="left", padx=4)
        self.lim_now = self._now(row)
        row = ttk.Frame(p)
        row.pack(anchor="w", pady=(2, 0))
        ttk.Checkbutton(row, text="Normalize", variable=a.v_norm).pack(side="left")
        ttk.Label(row, text="target").pack(side="left", padx=(16, 4))
        ttk.Spinbox(row, values=list(range(lo, hi + 1)), width=4, textvariable=a.v_norm_lufs, state="readonly").pack(side="left")
        ttk.Label(row, text="LUFS per track", style="Dim.TLabel").pack(side="left", padx=4)

    def _agc(self, p):
        self._title(p, "Leveler (AGC): the last 3 s to the target")
        row = ttk.Frame(p)
        row.pack(anchor="w")
        ttk.Checkbutton(row, text="Leveler", variable=self._var("master_agc_on", tk.BooleanVar)).pack(side="left")
        ttk.Label(row, text="target").pack(side="left", padx=(16, 4))
        self._spin(row, "master_agc_target", -24, -8, 1, 4).pack(side="left")
        ttk.Label(row, text="LUFS   range ±").pack(side="left", padx=4)
        self._spin(row, "master_agc_range", 1, 18, 1, 4).pack(side="left")
        ttk.Label(row, text="dB").pack(side="left", padx=4)
        row = ttk.Frame(p)
        row.pack(anchor="w", pady=(2, 0))
        ttk.Label(row, text="speed").pack(side="left", padx=(0, 4))
        v = self.v["master_agc_speed"] = tk.StringVar(value=self.s["master_agc_speed"])
        ttk.Combobox(row, textvariable=v, values=list(mastering.AGC_SPEEDS), state="readonly", width=7).pack(side="left")
        self.agc_now = self._now(row)

    def _deess(self, p):
        self._title(p, "De-esser: sharp S sounds, above 4.5 kHz", pady=(8, 1))
        row = ttk.Frame(p)
        row.pack(anchor="w")
        ttk.Checkbutton(row, text="De-esser", variable=self._var("master_deess_on", tk.BooleanVar)).pack(side="left")
        ttk.Label(row, text="threshold").pack(side="left", padx=(16, 4))
        self._spin(row, "master_deess_thr", -50, -10, 1, 4).pack(side="left")
        ttk.Label(row, text="dB").pack(side="left", padx=4)
        self.deess_now = self._now(row)

    def _comp(self, p):
        row = ttk.Frame(p)
        row.pack(anchor="w", pady=(8, 1))
        tk.Label(row, text="Compressor", bg=U.PANEL, fg=U.AMBER, font=U.UI_FONT).pack(side="left")
        self.comp_now = self._now(row)
        row = ttk.Frame(p)
        row.pack(anchor="w")
        ttk.Checkbutton(row, text="Compressor", variable=self._var("master_comp_on", tk.BooleanVar)).pack(side="left")
        self.v_bands_mode = tk.StringVar(value=BANDS[1] if int(self.s["master_comp_bands"]) == 3 else BANDS[0])
        cb = ttk.Combobox(row, textvariable=self.v_bands_mode, values=BANDS, state="readonly", width=8)
        cb.pack(side="left", padx=(12, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self._bands_picked())
        ttk.Label(row, text="Preset").pack(side="left", padx=(12, 4))
        self.v_comp_preset = tk.StringVar()
        self.preset_cb = ttk.Combobox(row, textvariable=self.v_comp_preset, state="readonly", width=9)
        self.preset_cb.pack(side="left")
        self.preset_cb.bind("<<ComboboxSelected>>", lambda e: self._comp_preset())
        self.comp_box = ttk.Frame(p)
        self.comp_box.pack(anchor="w", fill="x")
        # one band
        self.one = ttk.Frame(self.comp_box)
        cells = ttk.Frame(self.one)
        cells.pack(anchor="w", pady=(3, 0))
        for i, (key, name, unit, lo, hi, inc) in enumerate(COMP_FIELDS):
            ttk.Label(cells, text=name).grid(row=0, column=3 * i, sticky="w", padx=(0 if i == 0 else 12, 4))
            self._spin(cells, key, lo, hi, inc, 5).grid(row=0, column=3 * i + 1)
            ttk.Label(cells, text=unit, style="Dim.TLabel").grid(row=0, column=3 * i + 2, sticky="w", padx=(3, 0))
        self.gr = tk.Canvas(self.one, width=U.px(300), height=U.px(10), bg=U.LCD_BG, highlightthickness=1, highlightbackground=U.EDGE)
        self.gr.pack(anchor="w", pady=(4, 0))
        # three bands
        self.three = ttk.Frame(self.comp_box)
        g = ttk.Frame(self.three)
        g.pack(anchor="w", pady=(3, 0))
        for c, t in enumerate(("", "Threshold dB", "Ratio", "Gain dB", "GR")):
            ttk.Label(g, text=t, style="Dim.TLabel").grid(row=0, column=c, sticky="w", padx=(0, 8))
        cross = ("< 150 Hz", "150 Hz - 3 kHz", "> 3 kHz")
        self.v_mb, self.mb_gr = [], []
        for b, name in enumerate(mastering.MB_NAMES):
            ttk.Label(g, text=f"{name}  {cross[b]}").grid(row=b + 1, column=0, sticky="w", padx=(0, 8))
            vs = []
            for c, (key, lo, hi, inc) in enumerate(MB_FIELDS):
                v = tk.StringVar(value=f"{float(self.s[key][b]):g}")
                v.trace_add("write", lambda *a: self._mb_changed())
                self._spin(g, None, lo, hi, inc, 5, var=v).grid(row=b + 1, column=c + 1, sticky="w", padx=(0, 8), pady=1)
                vs.append(v)
            self.v_mb.append(vs)
            gr = tk.Canvas(g, width=U.px(GR_W), height=U.px(10), bg=U.LCD_BG, highlightthickness=1, highlightbackground=U.EDGE)
            gr.grid(row=b + 1, column=4, sticky="w")
            self.mb_gr.append(gr)
        # times: both modes
        row = ttk.Frame(p)
        row.pack(anchor="w", pady=(3, 0))
        for i, (key, name, unit, lo, hi, inc) in enumerate(TIME_FIELDS):
            ttk.Label(row, text=name).pack(side="left", padx=(0 if i == 0 else 12, 4))
            self._spin(row, key, lo, hi, inc, 5).pack(side="left")
            ttk.Label(row, text=unit, style="Dim.TLabel").pack(side="left", padx=(3, 0))
        self.times_note = ttk.Label(row, text="", style="Dim.TLabel")
        self.times_note.pack(side="left", padx=(10, 0))

    def _sat(self, p):
        self._title(p, "Saturator: soft, warm peaks", pady=(8, 1))
        row = ttk.Frame(p)
        row.pack(anchor="w")
        ttk.Checkbutton(row, text="Saturator", variable=self._var("master_sat_on", tk.BooleanVar)).pack(side="left")
        ttk.Label(row, text="drive").pack(side="left", padx=(16, 4))
        v = self.v["master_sat_drive"] = tk.DoubleVar(value=float(self.s["master_sat_drive"]))
        ttk.Scale(row, from_=0, to=100, length=U.px(160), variable=v).pack(side="left")
        self.sat_lbl = tk.Label(row, text="", bg=U.PANEL, fg=U.LCD, font=U.UI_FONT, width=4)
        self.sat_lbl.pack(side="left", padx=(6, 0))

    # changes
    def _three(self):
        return self.v_bands_mode.get() == BANDS[1]

    def _show_bands(self):
        three = self._three()
        (self.one.pack_forget if three else self.three.pack_forget)()
        (self.three if three else self.one).pack(anchor="w")
        names = mastering.MB_PRESETS if three else mastering.COMP_PRESETS
        self.preset_cb.configure(values=list(names) + ["Custom"])
        self._quiet = True
        try:
            self.v_comp_preset.set(self.s["master_mb"] if three else self.s["master_comp"])
        finally:
            self._quiet = False
        self.times_note.configure(text="low x2, high x0.5" if three else "")

    def _bands_picked(self):
        self._show_bands()
        if not self.v["master_comp_on"].get():
            self.v["master_comp_on"].set(True)
        self._later()

    def _set_quiet(self, key, value):
        self._quiet = True
        try:
            var = self.v[key]
            if isinstance(var, tk.DoubleVar):
                var.set(float(value))
            else:
                var.set(f"{value:g}" if isinstance(var, tk.StringVar) and isinstance(value, float) else value)
        finally:
            self._quiet = False

    def _changed(self, key):
        if self._quiet:
            return
        if key == "master_on":
            self._apply()
            self._on_state()
            return
        if key in ("master_comp_thr", "master_comp_ratio", "master_comp_makeup") and not self._three():
            self.v_comp_preset.set("Custom")
        self._later()

    def _mb_changed(self):
        if self._quiet:
            return
        if self._three():
            self.v_comp_preset.set("Custom")
        self._later()

    def _band_moved(self):
        self._band_labels()
        if self._quiet:
            return
        g = self._gains()
        if tuple(g) != tuple(mastering.EQ_PRESETS.get(self.v_eq_preset.get(), ())):
            self.v_eq_preset.set("Custom")
        self._draw_curve()
        self._later()

    def _band_labels(self):
        for v, lbl in zip(self.v_bands, self.band_lbl):
            g = round(v.get() * 2) / 2
            lbl.configure(text=f"{g:+g}" if g else "0")

    def _gains(self):
        return [round(v.get() * 2) / 2 for v in self.v_bands]

    def _eq_preset(self):
        g = mastering.EQ_PRESETS.get(self.v_eq_preset.get())
        if g is None:
            return
        self._quiet = True
        try:
            for v, x in zip(self.v_bands, g):
                v.set(float(x))
            if not self.v["master_eq_on"].get():
                self.v["master_eq_on"].set(True)
        finally:
            self._quiet = False
        self._band_labels()
        self._draw_curve()
        self._later()

    def _comp_preset(self):
        name = self.v_comp_preset.get()
        self._quiet = True
        try:
            if self._three():
                p = mastering.MB_PRESETS.get(name)
                if p is None:
                    return
                for vs, band in zip(self.v_mb, p):
                    for v, x in zip(vs, band):
                        v.set(f"{float(x):g}")
            else:
                p = mastering.COMP_PRESETS.get(name)
                if p is None:
                    return
                thr, ratio, att, rel, mk = p
                for key, x in (("master_comp_thr", thr), ("master_comp_ratio", ratio), ("master_comp_attack", att),
                               ("master_comp_release", rel), ("master_comp_makeup", mk)):
                    self.v[key].set(f"{x:g}")
            if not self.v["master_comp_on"].get():
                self.v["master_comp_on"].set(True)
        finally:
            self._quiet = False
        self._later()

    def _chain_picked(self):
        d = mastering.preset_settings(self.v_chain.get())
        if d is None:
            return
        self.s.update(d)
        self.sync()
        self.app.radio.master.configure(self.s)
        self.app.save()

    def _on_state(self):
        """Master off: its controls greyed (limiter and normalize stay), the main button follows."""
        on = bool(self.v["master_on"].get())
        stack = list(self.sides)
        while stack:
            w = stack.pop()
            if w is self.lim_sec:
                continue
            stack.extend(w.winfo_children())
            if isinstance(w, (ttk.Checkbutton, ttk.Spinbox, ttk.Combobox, ttk.Scale, ttk.Label)):
                w.state(["!disabled"] if on else ["disabled"])
        d = mastering.CHAIN_PRESETS.get(self.v_chain.get())
        self.chain_desc.configure(text=(d[0] if d else "your own settings") if on else
                                  "off: nothing here touches the sound, limiter and normalize still work")
        upd = getattr(self.app, "master_button", None)
        if upd:
            upd()

    def _later(self):
        if not self._quiet and self.v_chain.get() != "Custom":
            self.v_chain.set("Custom")  # a change by hand: no longer the preset
            self.chain_desc.configure(text="your own settings")
        if self._job:
            self.frame.after_cancel(self._job)
        self._job = self.frame.after(150, self._apply)

    def _apply(self):
        self._job = None
        s = self.s
        for key, var in self.v.items():
            try:
                val = var.get()
            except tk.TclError:
                continue
            if isinstance(var, tk.StringVar) and key != "master_agc_speed":
                val = _num(val, *LIMITS[key])
                if val is None:
                    continue
            if key in INTS:
                val = int(round(val))
            s[key] = val
        s["master_preset"] = self.v_chain.get()
        s["master_eq"] = self.v_eq_preset.get()
        s["master_eq_gains"] = self._gains()
        s["master_comp_bands"] = 3 if self._three() else 1
        s["master_mb" if self._three() else "master_comp"] = self.v_comp_preset.get()
        for c, (key, lo, hi, _) in enumerate(MB_FIELDS):
            vals = list(s[key])
            for b in range(3):
                x = _num(self.v_mb[b][c].get(), lo, hi)
                if x is not None:
                    vals[b] = x
            s[key] = vals
        self.app.radio.master.configure(s)
        self.app.save()
        self._draw_curve()

    def sync(self):
        """Back in line with the settings (a command changed them)."""
        s = self.s
        self._quiet = True
        try:
            for key, var in self.v.items():
                v = s.get(key)
                if isinstance(var, tk.BooleanVar):
                    v = bool(v)
                elif isinstance(var, tk.DoubleVar):
                    v = float(v)
                elif isinstance(v, float):
                    v = f"{v:g}"
                if str(var.get()) != str(v):
                    var.set(v)
            for var, g in zip(self.v_bands, s["master_eq_gains"]):
                if abs(var.get() - g) > 1e-6:
                    var.set(float(g))
            self.v_eq_preset.set(s["master_eq"])
            for c, (key, *_) in enumerate(MB_FIELDS):
                for b in range(3):
                    t = f"{float(s[key][b]):g}"
                    if self.v_mb[b][c].get() != t:
                        self.v_mb[b][c].set(t)
            self.v_bands_mode.set(BANDS[1] if int(s["master_comp_bands"]) == 3 else BANDS[0])
            self.v_chain.set(s.get("master_preset") or "Custom")
        finally:
            self._quiet = False
        self._on_state()
        self._show_bands()
        self._band_labels()
        self._draw_curve()

    # drawing
    def _draw_curve(self):
        c = self.curve
        c.delete("all")
        w, h = CURVE_W, CURVE_H
        top = 5
        db = lambda d: top + (h - top - 13) * (0.5 - d / 30)  # +-15 dB
        for d in (12, 0, -12):
            y = db(d)
            c.create_line(26, y, w - 4, y, fill=U.mix_color(U.LCD_DIM, U.LCD_BG, 0.5 if d else 0.0))
            c.create_text(22, y, text=f"{d:+d}" if d else "0", anchor="e", fill=U.LCD_DIM, font=U.LOG_FONT)
        f0, f1 = 20, 22000
        xs = np.arange(28, w - 4)
        fr = f0 * (f1 / f0) ** ((xs - 28) / (w - 32))
        for f, t in ((100, "100"), (1000, "1k"), (10000, "10k")):
            x = 28 + (w - 32) * np.log(f / f0) / np.log(f1 / f0)
            c.create_text(x, h - 6, text=t, fill=U.LCD_DIM, font=U.LOG_FONT)
        eq_on = bool(self.v["master_eq_on"].get())
        d = mastering.response_db(fr, bool(self.v["master_low_cut"].get()), bool(self.v["master_high_cut"].get()),
                                  self._gains() if eq_on else None)
        pts = []
        for x, y in zip(xs, np.clip(d, -15, 15)):
            pts += [float(x), db(float(y))]
        active = eq_on or self.v["master_low_cut"].get() or self.v["master_high_cut"].get()
        c.create_line(*pts, fill=U.LCD if active else U.LCD_DIM, width=U.px(2))
        U.lcd_scale(c)  # drawn at 100%

    def tick(self, snap):
        m = snap.get("master") or {}
        if m.get("off"):
            m = {}
        agc, cmp_, de, mb = m.get("agc_db"), m.get("comp_db"), m.get("deess_db"), m.get("mb_db")
        self.agc_now.configure(text=(f"now {agc:+.1f} dB" + (f"  (in {m['agc_in']:.1f} LUFS)" if m.get("agc_in") is not None else ""))
                               if agc is not None else ("off" if not self.v["master_agc_on"].get() else "off air"))
        self.comp_now.configure(text=f"GR {cmp_:.1f} dB" if cmp_ is not None else
                                ("GR " + " / ".join(f"{v:.1f}" for v in mb) + " dB" if mb else ""))
        _bar(self.gr, cmp_)
        for b, c in enumerate(self.mb_gr):
            _bar(c, mb[b] if mb else None)
        self.deess_now.configure(text=f"now -{de:.1f} dB" if de and de >= 0.05 else "")
        lim = snap.get("reduction_db") if snap.get("limiter_on") and snap.get("on_air") else None
        self.lim_now.configure(text=f"now -{lim:.1f} dB" if lim else "")
        self.sat_lbl.configure(text=str(int(round(self.v["master_sat_drive"].get()))))
        self.width_lbl.configure(text=f"{int(round(self.v['master_width'].get()))}%")
        self.cost.configure(text=f"{m['ms']:.1f} ms a frame" if m else "")
