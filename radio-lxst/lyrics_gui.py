#!/usr/bin/env python3
# radio-lxst player: lyrics in a band of the display or in a window of their own.

import os
import time
import tkinter as tk
from tkinter import ttk

import ui_common
import lyrics as L

BAND_H = 40      # display rows added by the band
OFFSET_STEP = 0.5
SCROLL_HOLD = 5  # s: after a scroll by hand the window does not follow the song


def _c(name):
    return getattr(ui_common, name)  # theme colours, current after a theme change


class LyricsUI:
    """Lyrics of what the player hears; looked up only while the option is on."""

    def __init__(self, app, storage, version):
        self.app = app
        self.s = app.s
        self.lyr = L.Lyrics(storage, version, log=app.log)
        self.cur = {"status": "skip", "text": ""}
        self.win = None
        self._shown = None   # (text, status, at) on the window
        self._line = None    # (line, estimated) highlighted on the window
        self._at = []        # text line of each lyric line on the window
        self._scrolled = 0.0
        self._results_shown = None

    # --- settings

    @property
    def on(self):
        return bool(self.s.get("lyrics"))

    @property
    def mode(self):
        m = self.s.get("lyrics_mode")
        return m if m in ("window", "both") else "band"

    @property
    def windowed(self):
        return self.mode in ("window", "both")

    @property
    def offset(self):
        try:
            return float(self.s.get("lyrics_offset", 0.0))
        except (TypeError, ValueError):
            return 0.0

    @property
    def both(self):
        """Band kept in the display while the window is open: a choice of its own, kept when the window closes."""
        b = self.s.get("lyrics_both")
        return self.s.get("lyrics_mode") == "both" if b is None else bool(b)

    def band_h(self):
        return BAND_H if self.on and self.mode in ("band", "both") else 0

    def _store(self):
        self.s["lyrics_mode"] = ("both" if self.both else "window") if self.win else "band"
        self.app._lyrics_layout()

    def set_on(self, on):
        self.s["lyrics"] = bool(on)
        if on and self.windowed:
            self.open_window()
        elif not on:
            self._close()
        self.app._lyrics_layout()

    def show_window(self):
        """WINDOW » and the menu: the window opens, Both as it was chosen."""
        self.s["lyrics"] = True
        self.open_window()
        self._store()

    def set_both(self, on):
        self.s["lyrics_both"] = bool(on)
        if self.win:
            self.v_both.set(bool(on))
        self._store()

    def set_mode(self, mode):
        self.s["lyrics"] = True
        if mode == "band":
            self._close()
            self._store()
        else:
            self.s["lyrics_both"] = mode == "both"
            self.show_window()
            self.v_both.set(mode == "both")

    def _win_closed(self):
        """Window closed: the lyrics move to the display, only the Lyrics box turns them off."""
        self.set_mode("band")

    def shift(self, d):
        self.s["lyrics_offset"] = 0.0 if d is None else round(max(-30.0, min(30.0, self.offset + d)), 1)
        self.app._changed()
        if self.win:
            self.w_off.configure(text=self._off_text())
            self._line = None

    def _off_text(self):
        o = self.offset
        return "in time" if o == 0 else f"{abs(o):.1f} s {'sooner' if o > 0 else 'later'}"

    # --- every refresh

    def tick(self, snap):
        if not self.on:
            return
        playing = snap["state"] == "playing"
        prog = snap.get("progress")
        if playing:
            self.cur = self.lyr.state(snap["track"], snap.get("show") or "", prog[1] if prog else None)
        elif self.cur.get("status") != "skip":
            self.cur = {"status": "skip", "text": ""}
        if self.win:
            self._win_update(snap)

    def _lines(self):
        """(lines, translation per line or None) of the found text: the timed rows when there are any."""
        st = self.cur
        if st.get("synced"):
            return [l for _, l in st["synced"]], st.get("synced_tr")
        return st.get("plain", []), st.get("plain_tr")

    def _where(self, snap):
        """(index of the line sung now, estimated) or None when the position is not known (streams)."""
        st = self.cur
        prog = snap.get("progress")
        if st.get("status") != "found" or not prog or snap["state"] != "playing":
            return None
        pos = prog[0] + self.offset
        if st.get("synced"):
            return L.line_at(st["synced"], pos), False
        # no times: the line in proportion to the song, intro and ending left out
        lines = st.get("plain", [])
        idx = [i for i, l in enumerate(lines) if L.is_lyric(l)]
        dur = prog[1] or 0
        if not idx or dur <= 0:
            return None
        lead, tail = min(20.0, dur * 0.1), min(25.0, dur * 0.1)
        frac = (pos - lead) / max(1.0, dur - lead - tail)
        if frac < 0:
            return -1, True
        return idx[min(len(idx) - 1, int(frac * len(idx)))], True

    def _status_text(self):
        st = self.cur.get("status")
        return {"searching": "looking on LRCLIB...", "missing": "no lyrics found",
                "instrumental": "instrumental", "error": "LRCLIB not reachable, trying again later",
                "skip": "no song to look up"}.get(st, "")

    # --- band in the display

    def draw_band(self, c, w, y0, snap, step):
        """Two rows under the progress bar: line sung now and the next one."""
        dim = _c("LCD_DIM")
        lcd = _c("LCD")
        tag = ui_common.mix_color(dim, lcd, 0.55)
        c.create_line(8, y0, w - 8, y0, fill=ui_common.mix_color(dim, _c("LCD_BG"), 0.35))
        y1, y2 = y0 + 13, y0 + 30
        st = self.cur
        where = self._where(snap)
        c.create_text(12, y1, text="LYRICS ~" if where and where[1] else "LYRICS", anchor="w", fill=tag,
                      font=ui_common.LCD_SMALL)
        c.create_text(w - 12, y1, text="WINDOW »", anchor="e", fill=tag, font=ui_common.LCD_SMALL,
                      tags=("lyr_win",))
        x0, x1 = 70, w - 84
        mid = (x0 + x1) / 2
        if st.get("status") != "found":
            c.create_text(mid, y1, text=self._status_text(), fill=dim, font=ui_common.LCD_FONT)
            return
        lines, tr = self._lines()
        if where is not None:  # sync by hand under WINDOW », the shift under LYRICS
            o = self.offset
            c.create_text(12, y2, text="SYNC" if o == 0 else f"{o:+.1f}s", anchor="w",
                          fill=tag if o == 0 else _c("AMBER"), font=ui_common.LCD_SMALL)
            for x, sym, t in ((w - 66, "−", "lyr_minus"), (w - 42, "0", "lyr_zero"), (w - 18, "+", "lyr_plus")):
                c.create_rectangle(x - 9, y2 - 7, x + 9, y2 + 7, outline=tag, fill=_c("LCD_BG"), tags=(t, "lyr_btn"))
                c.create_text(x, y2, text=sym, fill=lcd, font=ui_common.LCD_BOLD, tags=(t, "lyr_btn"))
        if where is not None:  # second row: the translation of the line, or the next line
            i = where[0]
            now = lines[i] if i >= 0 else ""
            if tr and i >= 0 and tr[i]:
                second = tr[i]
            else:
                second = next((l for l in lines[i + 1:] if L.is_lyric(l)), "")
            self._row(c, x0, x1, y1, now or "♪", lcd, ui_common.LCD_BOLD, step)
            self._row(c, x0, x1, y2, second, tag, ui_common.LCD_FONT, None)
        else:  # stream: the whole text goes by
            text = "  /  ".join(l for l in lines if L.is_lyric(l))
            self._row(c, x0, x1, y1, text, lcd, ui_common.LCD_FONT, step // 2)
            c.create_text(mid, y2, text="not synced  ·  " + st.get("src", ""), fill=tag, font=ui_common.LCD_SMALL)

    @staticmethod
    def _row(c, x0, x1, y, text, col, font, step):
        cw = max(1.0, ui_common.text_w(font, "0"))
        n = max(4, int((x1 - x0) // cw))
        if len(text) > n:
            text = ui_common.marquee(text, n, step) if step is not None else text[:n - 1] + "…"
        c.create_text((x0 + x1) / 2, y, text=text, fill=col, font=font)

    def bind(self, canvas):
        canvas.tag_bind("lyr_win", "<Button-1>", lambda ev: self.show_window())
        canvas.tag_bind("lyr_minus", "<Button-1>", lambda ev: self.shift(-OFFSET_STEP))
        canvas.tag_bind("lyr_zero", "<Button-1>", lambda ev: self.shift(None))
        canvas.tag_bind("lyr_plus", "<Button-1>", lambda ev: self.shift(OFFSET_STEP))
        tips = {"lyr_win": "Lyrics in a window", "lyr_minus": "Sync: lines 0.5 s later",
                "lyr_zero": "Sync: back in time (0)", "lyr_plus": "Sync: lines 0.5 s sooner"}
        for t, text in tips.items():
            canvas.tag_bind(t, "<Enter>", lambda ev, text=text: self._tip_show(canvas, ev, text))
            canvas.tag_bind(t, "<Leave>", lambda ev: self._tip_hide(canvas))
        canvas.bind("<Button-3>", self._band_menu, add="+")

    def _tip_show(self, canvas, ev, text):
        # the display is drawn again every refresh: Leave and Enter come in pairs, the tip stays
        job = getattr(self, "_tip_job", None)
        if job:
            canvas.after_cancel(job)
            self._tip_job = None
        canvas.configure(cursor="hand2")
        if getattr(self, "_tip", None) is not None and self._tip.winfo_exists() and self._tip_text == text:
            return
        self._tip_drop()
        self._tip_text = text
        tip = self._tip = tk.Toplevel(canvas)
        tip.wm_overrideredirect(True)
        tk.Label(tip, text=text, bg=_c("PANEL"), fg=_c("TEXT"), font=ui_common.UI_FONT, padx=6, pady=2,
                 highlightthickness=1, highlightbackground=_c("EDGE")).pack()
        tip.update_idletasks()
        x = min(ev.x_root + 12, canvas.winfo_screenwidth() - tip.winfo_reqwidth() - 4)
        tip.wm_geometry(f"+{x}+{ev.y_root + 18}")

    def _tip_hide(self, canvas):
        if not getattr(self, "_tip_job", None):
            self._tip_job = canvas.after(250, lambda: self._tip_drop(canvas))

    def _tip_drop(self, canvas=None):
        self._tip_job = None
        if canvas is not None:
            try:
                canvas.configure(cursor="")
            except tk.TclError:
                pass
        tip, self._tip = getattr(self, "_tip", None), None
        if tip is not None:
            try:
                tip.destroy()
            except tk.TclError:
                pass

    def _band_menu(self, ev):
        if not self.band_h():
            return
        _, y = ui_common.lcd_xy(ev)
        if y < self.app._lcd_h() - BAND_H:
            return
        ui_common.context_menu(self.app.root, ev, [
            ("Show in a window", lambda: self.set_mode("window")),
            ("Display and window (Both)", lambda: self.set_mode("both")),
            ("Search by hand...", lambda: (self.show_window(), self._search_open())),
            None,
            ("Lines sooner (+0.5 s)", lambda: self.shift(OFFSET_STEP)),
            ("Lines later (-0.5 s)", lambda: self.shift(-OFFSET_STEP)),
            ("Back in time (0)", lambda: self.shift(None)),
            None,
            ("Lyrics off", lambda: self.app.v_lyrics.set(False))])

    # --- window

    def open_window(self):
        if self.win:
            self.win.deiconify()
            self.win.lift()
            return
        from tkinter import font as tkfont
        BG, EDGE, LCD_BG, DIM = _c("BG"), _c("EDGE"), _c("LCD_BG"), _c("DIM")
        w = self.win = tk.Toplevel(self.app.root, bg=BG)
        w.title("Lyrics - radio-lxst player")
        try:
            ui_common.set_icon(w, "client")
        except Exception:
            pass
        w.minsize(ui_common.px(360), ui_common.px(300))
        g = self.s.get("lyrics_geom")
        w.geometry(g if isinstance(g, str) and g else f"{ui_common.px(460)}x{ui_common.px(560)}")
        w.protocol("WM_DELETE_WINDOW", self._win_closed)
        w.bind("<Configure>", self._win_moved, add="+")

        head = tk.Frame(w, bg=BG)
        head.pack(fill="x", padx=10, pady=(8, 0))
        self.w_title = tk.Label(head, text="", bg=BG, fg=_c("LCD"), font=ui_common.TITLE_FONT, anchor="w",
                                justify="left")
        self.w_title.pack(fill="x")
        self.w_info = tk.Label(head, text="", bg=BG, fg=DIM, font=ui_common.UI_FONT, anchor="w", justify="left")
        self.w_info.pack(fill="x")

        base = tkfont.nametofont(ui_common.LCD_FONT).actual()
        size = abs(base["size"]) + 2
        # kept on self: a named font goes with its Python object
        self.f_norm = tkfont.Font(w, family=base["family"], size=size)
        self.f_bold = tkfont.Font(w, family=base["family"], size=size, weight="bold")
        self.f_tr = tkfont.Font(w, family=base["family"], size=max(7, size - 2), slant="italic")
        box = self._box = tk.Frame(w, bg=EDGE, padx=2, pady=2)
        row = ttk.Frame(w)  # packed before the text: a short window squeezes the text, not the buttons
        row.pack(side="bottom", fill="x", padx=8, pady=(0, 6))
        box.pack(fill="both", expand=True, padx=8, pady=6)
        t = self.w_text = tk.Text(box, bg=LCD_BG, fg=ui_common.readable(ui_common.mix_color(_c("LCD_DIM"), _c("LCD"), 0.5), LCD_BG, 6),
                                  font=self.f_norm, wrap="word", relief="flat", bd=0, padx=14, pady=12,
                                  cursor="arrow", highlightthickness=0, spacing1=2, spacing3=2)
        sb = ttk.Scrollbar(box, orient="vertical", command=self._yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        t.tag_configure("all", justify="center")
        lcd, dimlcd = _c("LCD"), _c("LCD_DIM")
        t.tag_configure("tr", font=self.f_tr, foreground=ui_common.readable(ui_common.mix_color(dimlcd, lcd, 0.25), LCD_BG, 4.5), spacing3=8)
        t.tag_configure("cur", foreground=lcd, font=self.f_bold)
        t.tag_configure("cur_est", foreground=ui_common.mix_color(dimlcd, lcd, 0.8))
        t.tag_configure("cur_tr", foreground=ui_common.readable(ui_common.mix_color(dimlcd, lcd, 0.7), LCD_BG, 7))
        t.tag_configure("msg", foreground=DIM, justify="center")
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            t.bind(ev, lambda e: setattr(self, "_scrolled", time.monotonic()), add="+")
        t.bind("<Button-3>", lambda e: ui_common.context_menu(self.app.root, e, [
            ("Copy all", lambda: ui_common.copy_text(self.app.root, t.get("1.0", "end-1c")))]))
        t.configure(state="disabled")

        ttk.Label(row, text="Sync").pack(side="left")
        ttk.Button(row, text="-0.5 s", width=7, command=lambda: self.shift(-OFFSET_STEP)).pack(side="left", padx=(6, 0))
        ttk.Button(row, text="+0.5 s", width=7, command=lambda: self.shift(OFFSET_STEP)).pack(side="left", padx=4)
        ttk.Button(row, text="0", width=3, command=lambda: self.shift(None)).pack(side="left")
        self.w_off = ttk.Label(row, text=self._off_text(), style="Dim.TLabel")
        self.w_off.pack(side="left", padx=8)
        ttk.Button(row, text="In the display", command=lambda: self.set_mode("band")).pack(side="right")
        self.v_both = tk.BooleanVar(value=self.both)
        ttk.Checkbutton(row, text="Both", variable=self.v_both,
                        command=lambda: self.set_both(self.v_both.get())).pack(
            side="right", padx=(0, 8))
        ttk.Button(row, text="Search...", command=self._search_toggle).pack(side="right", padx=(0, 6))

        self._search_build(w)
        self._shown = self._line = None

    def _close(self):
        if self.win:
            try:
                self.s["lyrics_geom"] = self.win.geometry()
                self.win.destroy()
            except tk.TclError:
                pass
        self.win = None

    def rebuilt(self):
        """After a theme change the window went with the old widgets: made again."""
        self.win = None
        if self.on and self.windowed:
            self.app.root.after_idle(self.open_window)

    def _win_moved(self, ev):
        if self.win and ev.widget is self.win:
            self.s["lyrics_geom"] = self.win.geometry()

    def _yview(self, *a):
        self._scrolled = time.monotonic()
        self.w_text.yview(*a)

    def _win_update(self, snap):
        st = self.cur
        key = (st.get("text"), st.get("status"), st.get("at"))
        t = self.w_text
        if key != self._shown:
            self._shown, self._line = key, None
            title = st.get("title") or st.get("text") or "-"
            self.w_title.configure(text=title, wraplength=max(200, self.win.winfo_width() - 24))
            info = self._status_text()
            if st.get("status") == "found":
                info = st.get("src", "") + (", synced" if st.get("synced") else ", not synced (~ line estimated)")
                if self._lines()[1]:
                    info += ", with translation"
                if st.get("title") and L.norm(st["title"]) != L.norm(st.get("text", "")):
                    info += f"   ·   on air: {st['text']}"
            self.w_info.configure(text=info)
            t.configure(state="normal")
            t.delete("1.0", "end")
            self._at = []  # text line of each lyric line
            if st.get("status") == "found":
                rows, tr = self._lines()
                n = 1
                for i, l in enumerate(rows):
                    if i:
                        t.insert("end", "\n")
                    self._at.append(n)
                    t.insert("end", l, "all")
                    n += 1
                    if tr and tr[i]:
                        t.insert("end", "\n" + tr[i], ("all", "tr"))
                        n += 1
                if not rows:
                    t.insert("end", "(empty)", "all")
            else:
                msg = {"missing": "No lyrics found for this song.\n\nSearch... finds them by hand,\n"
                                  "or put a .lrc / .txt file named\n\"Artist - Title\" in storage/lyrics."}.get(
                    st.get("status"), self._status_text())
                t.insert("end", "\n\n" + msg, "msg")
            t.configure(state="disabled")
            t.yview_moveto(0)
            if self._search_frame.winfo_ismapped():
                self._search_fill()
        where = self._where(snap)
        if where is None or where == self._line:
            return
        self._line = where
        for tg in ("cur", "cur_est", "cur_tr"):
            t.tag_remove(tg, "1.0", "end")
        i, est = where
        if i < 0 or i >= len(self._at):
            return
        n = self._at[i]
        t.tag_add("cur_est" if est else "cur", f"{n}.0", f"{n}.end")
        tr = self._lines()[1]
        if tr and tr[i]:
            t.tag_add("cur_tr", f"{n + 1}.0", f"{n + 1}.end")
        if time.monotonic() - self._scrolled > SCROLL_HOLD:
            self._center(n)

    def _center(self, line):
        """The current line in the middle of the window."""
        t = self.w_text
        try:
            total = t.count("1.0", "end", "ypixels")[0] or 1
            y = t.count("1.0", f"{line}.0", "ypixels")
            y = y[0] if y else 0
            t.yview_moveto(max(0.0, (y - t.winfo_height() / 2 + 12) / total))
        except (tk.TclError, TypeError):
            t.see(f"{line}.0")

    # --- search by hand

    def _search_build(self, w):
        f = self._search_frame = ttk.Frame(w)
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Label(row, text="Artist").pack(side="left")
        self.v_artist = tk.StringVar()
        self.v_title = tk.StringVar()
        e1 = ttk.Entry(row, textvariable=self.v_artist, width=18)
        e1.pack(side="left", padx=(4, 8), fill="x", expand=True)
        ttk.Label(row, text="Title").pack(side="left")
        e2 = ttk.Entry(row, textvariable=self.v_title, width=22)
        e2.pack(side="left", padx=4, fill="x", expand=True)
        for e in (e1, e2):
            e.bind("<Return>", lambda ev: self._search_go())
        ttk.Button(row, text="Search", command=self._search_go).pack(side="left")
        cols = ("artist", "title", "album", "len", "sync")
        box, tree = ui_common.tree_box(f, columns=cols, show="headings", height=6)
        self.w_res = tree
        for c, h, wd in (("artist", "Artist", 100), ("title", "Title", 140), ("album", "Album", 90),
                         ("len", "Length", 55), ("sync", "Synced", 55)):
            tree.heading(c, text=h)
            tree.column(c, width=wd, anchor="e" if c == "len" else "w", stretch=c in ("artist", "title", "album"))
        box.pack(fill="both", expand=True, pady=(4, 0))
        tree.bind("<Double-Button-1>", lambda ev: tree.identify_region(ev.x, ev.y) == "cell" and self._search_use())
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(4, 0))
        ttk.Button(row, text="Use this one", command=self._search_use).pack(side="left")
        ttk.Button(row, text="Look again by itself", command=self._search_again).pack(side="left", padx=6)
        self.w_res_info = ttk.Label(row, text="", style="Dim.TLabel")
        self.w_res_info.pack(side="left", padx=6)
        ttk.Button(row, text="Close", command=self._search_toggle).pack(side="right")
        self._rows = []

    def _search_toggle(self):
        f = self._search_frame
        if f.winfo_ismapped():
            f.pack_forget()
        else:
            self._search_open()

    def _search_open(self):
        if not self.win:
            return
        f = self._search_frame
        if not f.winfo_ismapped():
            f.pack(side="bottom", fill="both", padx=8, pady=(0, 6), before=self._box)
        self._search_fill()

    def _search_fill(self):
        """Artist / title of the song on now, as best guessed."""
        cands = L.candidates(self.cur.get("text", ""))
        a, t = cands[0] if cands else ("", "")
        self.v_artist.set(a)
        self.v_title.set(t)

    def _search_go(self):
        self.lyr.search(self.v_artist.get().strip(), self.v_title.get().strip())
        self.w_res_info.configure(text="searching...")
        self._poll_results()

    def _poll_results(self):
        r = self.lyr.results
        if not self.win:
            return
        if r == "busy":
            self.app.root.after(200, self._poll_results)
            return
        tree = self.w_res
        tree.delete(*tree.get_children())
        if isinstance(r, str):
            self.w_res_info.configure(text=r)
            return
        self._rows = r or []
        for i, x in enumerate(self._rows):
            d = float(x.get("duration") or 0)
            tree.insert("", "end", iid=str(i), values=(
                x.get("artistName", ""), x.get("trackName", ""), x.get("albumName", ""),
                f"{int(d // 60)}:{int(d % 60):02d}" if d else "",
                "yes" if x.get("syncedLyrics") else ("instr." if x.get("instrumental") else "no")))
        self.w_res_info.configure(text=f"{len(self._rows)} found" if self._rows else "nothing found")

    def _search_use(self):
        sel = self.w_res.selection()
        text = self.cur.get("text")
        if not sel or not text:
            return
        self.lyr.pin(text, self._rows[int(sel[0])])
        self.app.log(f"Lyrics: chosen by hand for {text}")
        self._search_frame.pack_forget()

    def _search_again(self):
        text = self.cur.get("text")
        if text:
            self.lyr.forget(text)
            self.w_res_info.configure(text="looking again...")
