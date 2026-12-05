#!/usr/bin/env python3
# radio-lxst lyrics: looked up by the player itself on LRCLIB (never sent by the station), kept in a local cache;
# the user's own .lrc / .txt files in storage/lyrics come first.

import os
import re
import json
import time
import bisect
import difflib
import hashlib
import threading
import urllib.error
import urllib.parse
import urllib.request

API = "https://lrclib.net/api"
HOME = "https://github.com/fr33n0w/radio-lxst"
MISS_DAYS = 3      # a track not found is asked again after this (LRCLIB grows)
RETRY_S = 120      # network error: asked again after this
MIN_TRACK_S = 45   # shorter files are jingles and idents: no lookup
MAX_DIFF_S = 10    # LRCLIB track length this far from ours at most, or its timing is not ours
CACHE_KEEP = 3000  # cache files kept, the oldest misses go first

_NOISE = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")  # (Remastered 2011), [Official Video], (feat. X)
_FEAT = re.compile(r"\s+(feat\.?|ft\.?|featuring)\s+.*$", re.I)
_TAIL = re.compile(r"\s+-\s+(\d{4}\s+)?(remaster(ed)?|live|radio edit|single version|mono|stereo|"
                   r"official( music)? video|lyrics?( video)?|hq|hd)\b.*$", re.I)
_TRACKNO = re.compile(r"^\s*(\d{1,3}|[a-d]\d{1,2})\s*[\.\-_)]\s*", re.I)
_EXT = re.compile(r"\.(mp3|flac|ogg|opus|m4a|aac|wav|wma)$", re.I)
_LRC_TIME = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[\.:](\d{1,3}))?\]")


def clean(s):
    """Title or artist without the extras that make a search miss."""
    s = _EXT.sub("", str(s or "")).replace("_", " ")
    s = _TAIL.sub("", s)
    s = _NOISE.sub("", s)
    s = _FEAT.sub("", s)
    return " ".join(s.split()).strip(" -")


def norm(s):
    """Lower case letters and digits only: for comparing names."""
    return re.sub(r"[^0-9a-z]+", " ", clean(s).lower()).strip()


def track_text(track, show=""):
    """What the station says is on, without the show name and the live prefix; "" = nothing to look up."""
    t = str(track or "").strip()
    if show and t.startswith(show + " | "):
        t = t[len(show) + 3:]
    if t == "Live streaming" or t in ("-", "live stream"):
        return ""
    if t.startswith("Live streaming - "):
        t = t[len("Live streaming - "):]
    return t.strip()


def candidates(text):
    """[(artist, title)] to try, best guess first; artist "" = only a free search."""
    t = _TRACKNO.sub("", _EXT.sub("", text.replace("_", " ")))
    parts = [p.strip() for p in re.split(r"\s+[-–]\s+", t) if p.strip()]
    if parts and re.fullmatch(r"\d{1,3}", parts[0]):
        parts = parts[1:]
    if len(parts) < 2:
        return [("", clean(t))] if clean(t) else []
    out = [(clean(parts[0]), clean(" - ".join(parts[1:])))]
    if len(parts) > 2:  # "Album - Artist - Title" or "Artist - Album - Title"
        out.append((clean(parts[-2]), clean(parts[-1])))
        out.append((clean(parts[0]), clean(parts[-1])))
    out.append((clean(parts[-1]), clean(" - ".join(parts[:-1]))))  # streams that send Title - Artist
    seen, res = set(), []
    for a, b in out:
        if a and b and (a, b) not in seen:
            seen.add((a, b))
            res.append((a, b))
    return res


def parse_lrc(text):
    """[(seconds, line)] sorted, from LRC text; [] when it has no times."""
    rows, offset = [], 0.0
    for raw in str(text or "").splitlines():
        m = re.match(r"\[offset:\s*([+-]?\d+)\]", raw.strip(), re.I)
        if m:
            offset = int(m.group(1)) / 1000.0  # positive = the lines come sooner
            continue
        times, pos = [], 0
        for m in _LRC_TIME.finditer(raw):
            if m.start() != pos:
                break
            frac = m.group(3) or "0"
            times.append(int(m.group(1)) * 60 + int(m.group(2)) + int(frac) / (10 ** len(frac)))
            pos = m.end()
        if times:
            line = raw[pos:].strip()
            line = re.sub(r"<\d{1,3}:\d{1,2}(?:[\.:]\d{1,3})?>", "", line).strip()  # enhanced LRC word times
            rows += [(max(0.0, t - offset), line) for t in times]
    rows.sort(key=lambda r: r[0])
    return rows


def plain_of(text):
    """Plain lines of an LRC or plain text (times and tags out)."""
    synced = parse_lrc(text)
    if synced:
        return [l for _, l in synced]
    return [l.rstrip() for l in str(text or "").splitlines() if not re.match(r"^\[[a-z]+:.*\]$", l.strip(), re.I)]


def line_at(synced, pos):
    """Index of the line sung at pos, -1 before the first."""
    return bisect.bisect_right([t for t, _ in synced], pos) - 1


_TR_HEAD = re.compile(r"^[\[\(]?\s*(english( translation| version| lyrics)?|translation|translated|in english|"
                      r"traduzione|traducci[oó]n|tradu[cç][aã]o|traduction|[uü]bersetzung)\s*:?\s*[\]\)]?\s*:?$", re.I)
_TAG = re.compile(r"^\[[^\]]*\]$")  # [Chorus], [Verse 2], a title in brackets


def is_lyric(line):
    return bool(line.strip()) and not _TAG.match(line.strip())


def _blocks(lines):
    """Lyric lines grouped by stanza, as [[index, ...]], tags and empty stanzas out."""
    out, cur = [], []
    for i, l in enumerate(lines):
        if not l.strip():
            if cur:
                out.append(cur)
            cur = []
        elif is_lyric(l):
            cur.append(i)
    if cur:
        out.append(cur)
    return out


def split_translation(lines):
    """(original lines, translation per line or None): a translation after a header like [English] is paired
    line by line with the original; when the two do not match it stays where it is."""
    head = next((i for i, l in enumerate(lines) if i and _TR_HEAD.match(l.strip())), None)
    if head is None:
        return lines, None
    orig, tr = lines[:head], lines[head + 1:]
    while orig and not orig[-1].strip():
        orig.pop()
    ob, tb = _blocks(orig), _blocks(tr)
    trans = [""] * len(orig)
    flat_o, flat_t = [i for b in ob for i in b], [i for b in tb for i in b]
    if flat_o and len(flat_o) == len(flat_t):
        pairs = zip(flat_o, flat_t)
    elif ob and len(ob) == len(tb):
        pairs = [p for bo, bt in zip(ob, tb) if len(bo) == len(bt) for p in zip(bo, bt)]
    else:
        return lines, None
    n = 0
    for io, it in pairs:
        trans[io] = tr[it].strip()
        n += 1
    return (orig, trans) if n else (lines, None)


def split_synced(rows):
    """(rows, translation per row or None): LRC files with the translation as a second line at the same time."""
    out, trans, n = [], [], 0
    for t, l in rows:
        if out and t == out[-1][0] and l and out[-1][1] and not trans[-1]:
            trans[-1] = l
            n += 1
        else:
            out.append((t, l))
            trans.append("")
    if n < 0.4 * max(1, sum(1 for _, l in out if l)):
        return rows, None
    return out, trans


def lyric_shape(synced, plain):
    """Fields of a found state: synced rows and plain lines, each with its translation when there is one."""
    synced, s_tr = split_synced(synced)
    plain, p_tr = split_translation(plain)
    return {"synced": synced, "synced_tr": s_tr, "plain": plain, "plain_tr": p_tr}


def _same(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


class Lyrics:
    """Lookups in a thread; the GUI asks state() at every refresh and gets what is known so far."""

    def __init__(self, storage, version, log=None):
        self.cache_dir = os.path.join(storage, "lyrics_cache")
        self.user_dir = os.path.join(storage, "lyrics")
        self.ua = f"radio-lxst/{version} ({HOME})"
        self.log = log or (lambda m: None)
        self.states = {}  # key -> {"status": searching|found|missing|error|skip, ...}
        self._want = None
        self._ev = threading.Event()
        self._lock = threading.Lock()
        self.results = None  # manual search: None = none asked, "busy", [rows] or "error: ..."
        for d in (self.cache_dir, self.user_dir):
            try:
                os.makedirs(d, exist_ok=True)
            except OSError:
                pass
        threading.Thread(target=self._worker, daemon=True).start()
        threading.Thread(target=self._prune, daemon=True).start()

    # --- what the GUI uses

    @staticmethod
    def key(text):
        return hashlib.sha1(norm(text).encode()).hexdigest()[:20] if text else ""

    def state(self, track, show, dur):
        """{"status": ..., "text": track text, ...} of the track on now, a lookup started when it is new."""
        text = track_text(track, show)
        if not text:
            return {"status": "skip", "text": ""}
        if dur and dur < MIN_TRACK_S:
            return {"status": "skip", "text": text}
        k = self.key(text)
        with self._lock:
            st = self.states.get(k)
            if st is None or (st["status"] == "error" and time.time() - st["at"] > RETRY_S):
                st = self.states[k] = {"status": "searching", "text": text, "at": time.time()}
                self._want = (k, text, dur)
                self._ev.set()
            return st

    def search(self, artist, title, query=""):
        """Manual search in a thread, rows in self.results."""
        self.results = "busy"

        def run():
            try:
                if query or not (artist or title):
                    rows = self._get("search", q=query or f"{artist} {title}".strip())
                else:
                    rows = self._get("search", track_name=title, artist_name=artist) if title else \
                        self._get("search", q=artist)
                self.results = [r for r in (rows or []) if isinstance(r, dict)][:50]
            except Exception as e:
                self.results = f"error: {e}"
        threading.Thread(target=run, daemon=True).start()

    def pin(self, text, row):
        """The user's choice for this track: kept, never asked again."""
        k = self.key(text)
        entry = self._entry_of(row, text)
        entry["pinned"] = True
        self._save(k, entry)
        with self._lock:
            self.states[k] = self._state_of(entry, text)

    def forget(self, text):
        """Drops what is known of a track: asked again now (Search again after a miss)."""
        k = self.key(text)
        try:
            os.remove(os.path.join(self.cache_dir, k + ".json"))
        except OSError:
            pass
        with self._lock:
            self.states.pop(k, None)

    # --- lookups

    def _worker(self):
        while True:
            self._ev.wait()
            with self._lock:
                want, self._want = self._want, None
                self._ev.clear()
            if not want:
                continue
            k, text, dur = want
            try:
                st = self._lookup(k, text, dur)
            except Exception as e:
                st = {"status": "error", "text": text, "error": str(e)[:120], "at": time.time()}
                self.log(f"Lyrics: {text}: {e}")
            with self._lock:
                self.states[k] = st

    def _lookup(self, k, text, dur):
        own = self._user_file(text)
        if own:
            return own
        entry = self._load(k)
        if entry and (entry.get("found") or entry.get("pinned") or time.time() - entry.get("t", 0) < MISS_DAYS * 86400):
            return self._state_of(entry, text)
        row = self._find(text, dur)
        entry = self._entry_of(row, text) if row else {"found": False}
        self._save(k, entry)
        st = self._state_of(entry, text)
        self.log(f"Lyrics: {text}: " + ({"found": "found" + (", synced" if st.get("synced") else ""),
                                          "instrumental": "instrumental"}.get(st["status"], "not found")))
        return st

    def _find(self, text, dur):
        cands = candidates(text)
        if dur:
            for a, t in cands[:2]:  # exact match first: LRCLIB answers it from its own index
                if not a:
                    continue
                try:
                    r = self._get("get", artist_name=a, track_name=t, duration=int(round(dur)))
                    if isinstance(r, dict) and (r.get("syncedLyrics") or r.get("plainLyrics") or r.get("instrumental")):
                        return r
                except _NotFound:
                    pass
        for a, t in cands:
            rows = self._get("search", track_name=t, artist_name=a) if a else self._get("search", q=t)
            best = self._best(rows, a, t, dur)
            if best:
                return best
        if cands and cands[0][0]:  # names in an odd form: one free search with all of it
            a, t = cands[0]
            return self._best(self._get("search", q=f"{a} {t}"), a, t, dur)
        return None

    @staticmethod
    def _best(rows, artist, title, dur):
        good = []
        for r in rows or []:
            if not isinstance(r, dict) or not (r.get("syncedLyrics") or r.get("plainLyrics") or r.get("instrumental")):
                continue
            name = _same(r.get("trackName", ""), title)
            if name < 0.6:
                continue
            if artist and _same(r.get("artistName", ""), artist) < 0.5:
                continue
            diff = abs(float(r.get("duration") or 0) - dur) if dur and r.get("duration") else None
            if diff is not None and diff > MAX_DIFF_S:
                continue
            good.append(((0 if r.get("syncedLyrics") else 1), diff if diff is not None else 0, -name, r))
        good.sort(key=lambda g: g[:3])
        return good[0][3] if good else None

    def _get(self, what, **params):
        url = f"{API}/{what}?" + urllib.parse.urlencode({k: v for k, v in params.items() if v not in ("", None)})
        req = urllib.request.Request(url, headers={"User-Agent": self.ua, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                if what == "get":
                    raise _NotFound()
                return []
            raise

    # --- user files and cache

    def _user_file(self, text):
        """storage/lyrics/<Artist - Title>.lrc or .txt (or the name the station shows)."""
        want = {norm(text)} | {norm(f"{a} - {t}") for a, t in candidates(text) if a}
        try:
            names = os.listdir(self.user_dir)
        except OSError:
            return None
        for n in names:
            stem, ext = os.path.splitext(n)
            if ext.lower() in (".lrc", ".txt") and norm(stem) in want:
                try:
                    with open(os.path.join(self.user_dir, n), encoding="utf-8-sig", errors="replace") as f:
                        body = f.read()
                except OSError:
                    continue
                return {"status": "found", "text": text, "title": stem, "src": "your file",
                        **lyric_shape(parse_lrc(body), plain_of(body)), "at": time.time()}
        return None

    @staticmethod
    def _entry_of(row, text):
        return {"found": True, "id": row.get("id"), "artist": row.get("artistName", ""),
                "title": row.get("trackName", ""), "duration": row.get("duration"),
                "instrumental": bool(row.get("instrumental")),
                "synced": row.get("syncedLyrics") or "", "plain": row.get("plainLyrics") or ""}

    @staticmethod
    def _state_of(entry, text):
        if not entry.get("found"):
            return {"status": "missing", "text": text, "at": time.time()}
        title = " - ".join(x for x in (entry.get("artist"), entry.get("title")) if x)
        if entry.get("instrumental") and not (entry.get("synced") or entry.get("plain")):
            return {"status": "instrumental", "text": text, "title": title, "src": "LRCLIB", "at": time.time()}
        shape = lyric_shape(parse_lrc(entry.get("synced")), plain_of(entry.get("plain") or entry.get("synced")))
        return {"status": "found", "text": text, "title": title, "src": "LRCLIB" + (", chosen" if entry.get("pinned") else ""),
                **shape, "at": time.time()}

    def _load(self, k):
        try:
            with open(os.path.join(self.cache_dir, k + ".json"), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _save(self, k, entry):
        entry["t"] = time.time()
        try:
            tmp = os.path.join(self.cache_dir, k + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(entry, f, ensure_ascii=False)
            os.replace(tmp, os.path.join(self.cache_dir, k + ".json"))
        except OSError:
            pass

    def _prune(self):
        try:
            files = [os.path.join(self.cache_dir, n) for n in os.listdir(self.cache_dir) if n.endswith(".json")]
            if len(files) <= CACHE_KEEP:
                return
            files.sort(key=lambda p: (os.path.getsize(p) > 40, os.path.getmtime(p)))  # misses are the small ones
            for p in files[:len(files) - CACHE_KEEP]:
                os.remove(p)
        except OSError:
            pass


class _NotFound(Exception):
    pass
