"""Shows at set times: a file or a folder goes on air at its start time with a crossfade, then the station
goes back to its own source (a folder goes on from the track after the one cut by the show)."""
import os
import json
import time
import random
import datetime
import threading

import RNS
import radio_lxst as rl

SCHEDULE_FILE = "schedule.json"
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
SHOW_FADE_S = 3.0  # crossfade in and out of a show when the station has no fade or mix set
EMPTY_WAIT_S = 15  # a show source with nothing playable gives the air back after this
RESUME_HEARD_S = 15  # a track cut by a show before this is played again after it, else the next one


def days_text(days):
    days = sorted(set(days))
    if len(days) == 7:
        return "daily"
    if days == [0, 1, 2, 3, 4]:
        return "Mon-Fri"
    if days == [5, 6]:
        return "Sat-Sun"
    return " ".join(DAYS[d] for d in days) or "never"


def parse_days(text):
    """"daily", "mon-fri", "sat-sun" or names/numbers by comma: [0..6], Monday = 0."""
    t = text.strip().lower()
    if t in ("daily", "every", "all"):
        return list(range(7))
    if t in ("mon-fri", "weekdays"):
        return [0, 1, 2, 3, 4]
    if t in ("sat-sun", "weekend"):
        return [5, 6]
    out = []
    for part in t.replace(" ", ",").split(","):
        if not part:
            continue
        names = [d.lower() for d in DAYS]
        if part[:3] in names:
            out.append(names.index(part[:3]))
        elif part.isdigit() and 1 <= int(part) <= 7:
            out.append(int(part) - 1)
        else:
            raise ValueError(f"not a day: {part}")
    return sorted(set(out))


def parse_hhmm(text):
    h, m = text.strip().split(":")
    h, m = int(h), int(m)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(f"not a time: {text}")
    return f"{h:02d}:{m:02d}"


class ShowList(rl.Playlist):
    """The tracks of one show, in memory: never saved, never rescanned; counts the tracks picked."""

    def __init__(self, paths, shuffle=False):
        super().__init__(os.path.dirname(paths[0]) if paths else ".", store=None, shuffle=False, scan=False)
        self.extra = []
        self.order = list(paths)
        if shuffle:
            random.shuffle(self.order)
        self.scanned = True
        self.picks = 0

    def _load_lists(self, saved=None):
        if self.extra is None:
            self.extra = []

    def rescan(self):
        pass  # the list was fixed when the show started

    def next(self):
        p = super().next()
        self.picks += 1
        return p


def show_paths(path):
    if os.path.isfile(path):
        return [os.path.abspath(path)]
    if os.path.isdir(path):
        try:
            return rl.list_audio(path)
        except OSError:
            return []
    return []


class Scheduler:
    """Runs in the station (GUI or terminal): station is a station_ctl.Station with its radio set."""

    def __init__(self, station):
        self.st = station
        self.path = os.path.join(station.storage, SCHEDULE_FILE)
        self.lock = threading.RLock()
        self.entries = self._load()
        self.active = None  # {entry, src, show_before, end_t}
        self.fired = {}  # entry id -> "date HH:MM" already started
        self.version = 0  # bumped at every change: the GUI redraws on it
        threading.Thread(target=self._loop, daemon=True).start()

    # ---- the list ----
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            return [e for e in data.get("shows", []) if isinstance(e, dict) and e.get("start")]
        except Exception:
            return []

    def save(self):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                json.dump({"shows": self.entries}, f, indent=1)
            os.replace(tmp, self.path)
        except OSError as e:
            RNS.log(f"Schedule not saved: {e}", RNS.LOG_WARNING)
        self.version += 1

    def put(self, entry):
        """Add (no id) or replace (same id) a show. entry: days, start, end ("" = when it finishes),
        path (file or folder), show (name), shuffle, on."""
        e = {"id": entry.get("id") or f"{int(time.time() * 1000):x}", "on": bool(entry.get("on", True)),
             "days": parse_days(",".join(str(d + 1) for d in entry["days"])) if isinstance(entry["days"], list)
             else parse_days(entry["days"]),
             "start": parse_hhmm(entry["start"]), "end": parse_hhmm(entry["end"]) if entry.get("end") else "",
             "path": os.path.abspath(entry["path"]) if entry.get("path") else "",
             "show": str(entry.get("show") or "").strip()[:48], "shuffle": bool(entry.get("shuffle"))}
        if not e["path"]:
            raise ValueError("no file or folder for the show")
        with self.lock:
            for i, old in enumerate(self.entries):
                if old["id"] == e["id"]:
                    self.entries[i] = e
                    break
            else:
                self.entries.append(e)
            self.entries.sort(key=lambda x: (x["start"], x["days"]))
            self.save()
        return e

    def remove(self, eid):
        with self.lock:
            n = len(self.entries)
            self.entries = [e for e in self.entries if e["id"] != eid]
            if len(self.entries) != n:
                self.save()
                return True
        return False

    def set_on(self, eid, on):
        with self.lock:
            for e in self.entries:
                if e["id"] == eid:
                    e["on"] = bool(on)
                    self.save()
                    return True
        return False

    def find(self, key):
        """An entry by id, by its number in the list (1..) or by show name."""
        with self.lock:
            if key.isdigit() and 1 <= int(key) <= len(self.entries):
                return self.entries[int(key) - 1]
            for e in self.entries:
                if e["id"] == key or (e["show"] and e["show"].lower() == key.lower()):
                    return e
        return None

    @staticmethod
    def label(e):
        end = f"-{e['end']}" if e["end"] else " to its end"
        name = e["show"] or os.path.basename(e["path"].rstrip("/\\")) or e["path"]
        return f"{days_text(e['days'])} {e['start']}{end}  {name}" + ("" if e["on"] else "  (off)")

    def next_show(self, now=None):
        """(datetime, entry) of the next start, None when there is none."""
        now = now or datetime.datetime.now()
        best = None
        with self.lock:
            for e in self.entries:
                if not e["on"]:
                    continue
                h, m = map(int, e["start"].split(":"))
                for add in range(8):
                    day = now + datetime.timedelta(days=add)
                    t = day.replace(hour=h, minute=m, second=0, microsecond=0)
                    if day.weekday() in e["days"] and t > now:
                        if best is None or t < best[0]:
                            best = (t, e)
                        break
        return best

    def status(self):
        a = self.active
        if a:
            e = a["entry"]
            until = f"until {e['end']}" if e["end"] else "until it ends"
            return f"on air: {self.label(e)} ({until})"
        n = self.next_show()
        return f"next: {n[0].strftime('%a %H:%M')}  {self.label(n[1])}" if n else "no show scheduled"

    # ---- on air ----
    def _fade(self):
        o = self.st.folder_opts()
        return float(o["mix"] or o["fade"] or SHOW_FADE_S)

    def start_show(self, e, why="at its time"):
        r = self.st.radio
        if r is None or not r.on_air:
            return "off air: the show starts only while on air"
        paths = show_paths(e["path"])
        if not paths:
            RNS.log(f"Show {self.label(e)}: nothing to play in {e['path']}", RNS.LOG_WARNING)
            return f"nothing to play in {e['path']}"
        pl = ShowList(paths, e.get("shuffle"))
        src = rl.Source(folder=os.path.dirname(paths[0]), playlist=pl, bpm_of=self.st.bpm.get,
                        norm=lambda: r.norm_lufs, **{k: v for k, v in self.st.folder_opts().items() if k != "shuffle"})
        with self.lock:
            before = self.active["show_before"] if self.active else r.show_name
            resume = self.active["resume"] if self.active else self._resume_point(r.source)
            end_t = None
            if e["end"]:
                h, m = map(int, e["end"].split(":"))
                now = datetime.datetime.now()
                end_t = now.replace(hour=h, minute=m, second=0, microsecond=0)
                if end_t <= now:
                    end_t += datetime.timedelta(days=1)
            self.active = {"entry": e, "src": src, "show_before": before, "end_t": end_t, "t0": time.monotonic(),
                           "resume": resume}
        if e["show"]:
            r.show_name = e["show"]
        r.switch_source(src, self._fade())
        RNS.log(f"Show on air {why}: {self.label(e)}", RNS.LOG_NOTICE)
        self.version += 1
        return f"show on air: {self.label(e)}"

    @staticmethod
    def _resume_point(src):
        """(playlist, track) to start again after the show: the folder track cut in its first seconds (or
        picked ahead and not heard yet). None = go on with the track after it."""
        pl = getattr(src, "playlist", None)
        if not getattr(src, "folder", None) or pl is None or isinstance(pl, ShowList) or not src.now_path:
            return None
        prog = src.track_progress(clamp=False)
        return (pl, src.now_path) if prog is None or prog[0] < RESUME_HEARD_S else None

    def end_show(self, why="at its end"):
        """Back to the station's own source; a folder goes on with the track after the one the show cut."""
        with self.lock:
            a, self.active = self.active, None
        if not a:
            return "no show on air"
        r = self.st.radio
        r.show_name = a["show_before"]
        self.version += 1
        if r.source is not a["src"] or not r.on_air:
            return "show over"  # switched away by hand meanwhile: nothing to give back
        pl, path = a["resume"] or (None, None)
        if pl is not None:
            pl.play_now(path)  # before the source starts: its first pick
        try:
            src = self.st.make_source()
            if pl is not None and src.playlist is not pl:
                pl._forced = None  # another folder now: no leftover jump for later
        except Exception as e:
            RNS.log(f"Show over {why}, but the station source cannot start: {e}", RNS.LOG_ERROR)
            return f"show over, source not started: {e}"
        r.switch_source(src, self._fade())
        RNS.log(f"Show over {why}: back to {rl.source_label(src)}", RNS.LOG_NOTICE)
        return f"show over, back to {rl.source_label(src)}"

    def _finished(self, a):
        src = a["src"]
        if a["end_t"] is not None:
            return datetime.datetime.now() >= a["end_t"]
        pl = src.playlist
        if src.state in ("no audio files", "no playable files") and time.monotonic() - a["t0"] > EMPTY_WAIT_S:
            return True
        n = len(pl.order)
        if pl.picks > n:
            return True  # every track started once, the first one again: the show is over
        if pl.picks == n:
            prog = src.track_progress()
            return bool(prog and prog[1] and prog[1] - prog[0] <= self._fade() + 1)
        return False

    def _loop(self):
        while True:
            time.sleep(1)
            try:
                self._tick()
            except Exception as e:
                RNS.log(f"Schedule: {e}", RNS.LOG_ERROR)

    def _tick(self):
        r = self.st.radio
        if r is None:
            return
        a = self.active
        if a:
            if not r.on_air or (r.source is not a["src"] and r._old_source is not a["src"]):
                self.end_show("switched away")  # off air or another source by hand: just forget the show
            elif self._finished(a):
                self.end_show()
        if not r.on_air:
            return
        now = datetime.datetime.now()
        hm, today = now.strftime("%H:%M"), now.strftime("%Y-%m-%d")
        with self.lock:
            due = [e for e in self.entries if e["on"] and e["start"] == hm and now.weekday() in e["days"]
                   and self.fired.get(e["id"]) != f"{today} {hm}"]
            for e in due:
                self.fired[e["id"]] = f"{today} {hm}"
        if due:
            self.start_show(due[0])
