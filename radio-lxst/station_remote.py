# Remote control of a station over a Reticulum Link: an admin's GUI sends --ctl lines and reads the display state.

import json
import os
import sys
import threading
import time
import zlib

import numpy as np
import RNS

SPEC_BANDS = 32       # analyser bands sent, the window regroups them to its width
SPEC_LO, SPEC_HI = 30.0, 22000.0
SPEC_FLOOR, SPEC_TOP = -66.0, 6.0
WAVE_BUCKETS = 1000   # waveform values per track sent to the remote
WAVE_DIR = None       # <storage>/waveforms, set by the station: envelopes kept on disk
WAVE_KEEP = 4000      # values per file on disk (the display draws at most about 1500 columns)
WAVE_FILES_MAX = 3000  # files kept, the least used go first
LOG_FIRST = 300       # log lines a new remote gets
RESULTS_KEEP = 60     # s a command result waits to be fetched
STATE_KEYS = ("on_air", "uptime", "listeners", "rows", "peak", "calls", "bytes", "buffer_ms", "source_state",
              "now_playing", "progress", "mixing", "live_text", "late_ms", "out_db", "out_rms", "gain_db",
              "limiter_on", "ceiling_db", "next_announce", "announce_wait", "stamps_ready", "stamps_done",
              "stamps_total", "waiting")
SETTING_KEYS = ("gain_db", "limiter_on", "limiter_ceiling_db", "norm_on", "norm_lufs", "master_on", "master_preset",
                "confirm_play", "page_node", "remote_shutdown", "mode", "folder")
CHAT_KEYS = ("chat_on", "chat_hub", "chat_room", "chat_topic", "chat_topic_lock", "chat_np", "chat_np_min",
             "chat_greet", "chat_cmds")
SET_KEYS = ("name", "slots", "show_name", "frame_ms", "announce_on_start", "announce_every_min", "auto_start",
            "phone_60", "monitor_device", "lxmf_on", "lxmf_every_h", "lxmf_admin", "remote_shutdown")
PAGE_KEYS = ("page_node", "page_name", "page_file_on", "page_file", "page_colors", "page_stats", "page_top",
             "page_chat", "page_center_all", "page_announce_min", "page_about", "page_custom", "page_ifaces")
PL_PATCH_MAX = 200    # analysis results sent as changed rows, more = the whole list
CHAT_FIRST = 150      # chat lines a remote gets when it opens the tab
INPUT_KEYS = ("mode", "url", "folder", "input_device", "shuffle", "fade_on", "fade_s", "mix_on", "mix_s",
              "trim_silence", "beat_on", "beat_n", "loop_out", "loop_in", "loop_n", "loop_times",
              "jingle_on", "jingle_folder", "jingle_every", "jingle_order", "jingle_show", "jingle_min")

def order_key(items):
    """Fingerprint of the track order: a remote's track numbers are valid only for the order it saw."""
    return zlib.crc32("\n".join(items).encode("utf-8", "surrogatepass"))


_edges = {}
_wins = {}


def band_levels(frame, n, rate=48000):
    """Analyser bar targets 0..1 of one frame (frames x channels): band energy, +3 dB per octave from 500 Hz."""
    x = np.asarray(frame, dtype=np.float32)
    x = x.mean(axis=1) if x.ndim > 1 else x
    if len(x) < 256:
        return [0.0] * n
    key = (n, len(x), rate)
    if key not in _edges:
        f = np.geomspace(SPEC_LO, SPEC_HI, n + 1)
        b = f * len(x) / rate
        edges = [(int(b[i]), max(int(b[i]) + 1, int(np.ceil(b[i + 1])))) for i in range(n)]
        tilt = 3.0 * np.log2(np.sqrt(f[:-1] * f[1:]) / 500.0)
        _edges[key] = (edges, tilt)
    if len(x) not in _wins:
        _wins[len(x)] = np.hanning(len(x)).astype(np.float32)
    mag = np.abs(np.fft.rfft(x * _wins[len(x)])) * (4.0 / len(x))
    edges, tilt = _edges[key]
    out = []
    for i, (a, b) in enumerate(edges):
        v = float(np.sqrt(np.square(mag[a:b]).sum())) if a < len(mag) else 0.0
        db = 20 * np.log10(v + 1e-9) + tilt[i]
        out.append(min(1.0, max(0.0, (db - SPEC_FLOOR) / (SPEC_TOP - SPEC_FLOOR))))
    return out


def envelope(path, rate=16000, block=800):
    """(peaks, means) of a whole file per block (50 ms at 16 kHz), 0..1 of full scale; None if ffmpeg fails."""
    import subprocess
    import sys
    try:
        cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-threads", "1", "-i", path,
               "-vn", "-ac", "2", "-ar", str(rate), "-f", "s16le", "pipe:1"]
        flags = (0x00004000 | getattr(subprocess, "CREATE_NO_WINDOW", 0)) if sys.platform == "win32" else 0
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=flags)
        pk, mn, rest = [], [], b""
        blk = block * 4  # 2 channels, 16 bit
        while True:
            b = p.stdout.read(blk * 64)
            if not b:
                break
            b = rest + b
            n = len(b) // blk * blk
            rest = b[n:]
            if n:
                x = np.abs(np.frombuffer(b[:n], np.int16).astype(np.int32)).reshape(-1, block * 2)
                pk.append(x.max(axis=1))
                mn.append(x.mean(axis=1))
        p.wait()
        if pk:
            return np.concatenate(pk).astype(np.float32) / 32768, np.concatenate(mn).astype(np.float32) / 32768
    except (OSError, ValueError):
        pass
    return None


_wave_lock = threading.Lock()
_wave_busy = {}  # path -> (Event, [result]): one ffmpeg per file for the display and the remote
_wave_saved = 0


def _wave_file(path):
    import hashlib
    st = os.stat(path)
    key = f"{os.path.normcase(os.path.abspath(path))}|{st.st_size}|{int(st.st_mtime)}"
    return os.path.join(WAVE_DIR, hashlib.sha1(key.encode("utf-8")).hexdigest() + ".npy")


def shrink(data, n=WAVE_KEEP):
    """(peaks, means) down to n values each, the max of each stretch."""
    if len(data[0]) <= n:
        return data
    idx = (np.arange(n) * len(data[0])) // n
    return tuple(np.maximum.reduceat(a, idx) for a in data)


def _wave_prune():
    try:
        fs = [os.path.join(WAVE_DIR, f) for f in os.listdir(WAVE_DIR) if f.endswith(".npy")]
        if len(fs) > WAVE_FILES_MAX:
            fs.sort(key=os.path.getmtime)
            for f in fs[:len(fs) - WAVE_FILES_MAX * 9 // 10]:
                os.remove(f)
    except OSError:
        pass


def cached_envelope(path):
    """envelope() of a file, from WAVE_DIR when worked out before (at most WAVE_KEEP values): no ffmpeg
    at a restart. None if ffmpeg fails."""
    global _wave_saved
    f = None
    if WAVE_DIR:
        try:
            f = _wave_file(path)
            a = np.load(f)
            os.utime(f)  # used: kept longer
            return a[0].astype(np.float32) / 65535, a[1].astype(np.float32) / 65535
        except (OSError, ValueError, IndexError):
            pass
    with _wave_lock:
        job = _wave_busy.get(path)
        mine = job is None
        if mine:
            job = _wave_busy[path] = (threading.Event(), [None])
    if not mine:
        job[0].wait(600)
        return job[1][0]
    try:
        data = envelope(path)
        if data is not None:
            data = shrink(data)
            if f:
                try:
                    os.makedirs(WAVE_DIR, exist_ok=True)
                    tmp = f + ".tmp"
                    with open(tmp, "wb") as fh:
                        np.save(fh, np.round(np.clip(np.stack(data), 0, 1) * 65535).astype(np.uint16))
                    os.replace(tmp, f)
                    _wave_saved += 1
                    if _wave_saved % 50 == 1:
                        _wave_prune()
                except OSError:
                    pass
        job[1][0] = data
        return data
    finally:
        job[0].set()
        with _wave_lock:
            _wave_busy.pop(path, None)


def buckets(data, n=WAVE_BUCKETS):
    """(peaks, means) squeezed to n values each, as bytes 0..255."""
    out = []
    for arr in data:
        idx = (np.arange(n + 1) * len(arr)) // n
        idx = np.minimum(idx[:-1], len(arr) - 1)
        out.append(bytes(np.clip(np.maximum.reduceat(arr, idx) * 255, 0, 255).astype(np.uint8)))
    return out


def _num(v):
    return float(v) if isinstance(v, (float, np.floating)) else v


class Remote:
    """Request handlers "ctl" and "state" on the station destination, for the admins (admins.json) only."""

    def __init__(self, radio, st, run):
        global sl, STREAMS
        import station_lxmf as sl  # here: the display code imports band_levels / envelope without them
        from station_ctl import STREAMS
        global WAVE_DIR
        WAVE_DIR = os.path.join(radio.storage, "waveforms")
        self.radio = radio
        self.st = st          # station_ctl.Station: settings and log
        self.run = run        # (line, who) -> reply lines, in the right thread
        self.lock = threading.Lock()
        self.results = {}     # link id -> [(id, ok, lines, time)]
        self.next_id = 0
        self.waves = {}       # path -> buckets, "" while busy, None failed
        self._admins = (None, set())
        self.seen = {}        # link id -> time of the last request: who is connected
        self.queues = {}      # link id -> commands waiting, run one after the other
        self._folders = (0.0, [])
        self._pl = (None,) * 7  # key, order, compressed rows, index, folders, ms to build, rows
        self._pl_want = None
        self._ifaces = (0.0, [], False)
        self._top = (None, [])
        radio.station.register_request_handler("ctl", response_generator=self._ctl, allow=RNS.Destination.ALLOW_ALL)
        radio.station.register_request_handler("state", response_generator=self._state, allow=RNS.Destination.ALLOW_ALL)

    def admins(self):
        path = os.path.join(self.radio.storage, sl.ADMINS_FILE)
        try:
            m = os.path.getmtime(path)
        except OSError:
            return set()
        if self._admins[0] != m:
            self._admins = (m, set(sl.load_admins(self.radio.storage)))
        return self._admins[1]

    def _who(self, ident):
        """LXMF address of an identified admin, else the error to answer."""
        if ident is None:
            return None, {"err": "identify"}
        lx = RNS.Destination.hash(ident, "lxmf", "delivery").hex()
        if lx not in self.admins():
            return None, {"err": "not admin", "lxmf": lx}
        return lx, None

    def _ctl(self, path, data, request_id, link_id, remote_identity, requested_at):
        lx, err = self._who(remote_identity)
        if err:
            return err
        order = None
        if isinstance(data, dict):  # {"line", "order"}: track numbers of the order the remote saw
            data, order = data.get("line"), data.get("order")
        line = data if isinstance(data, str) else ""
        if not line.strip():
            return {"err": "empty"}
        if line.split()[0].lower() in STREAMS:
            return {"err": "watch / follow / audiocheck: the display and the Log tab show them"}
        with self.lock:
            self.next_id += 1
            cid = self.next_id
        with self.lock:
            q = self.queues.get(link_id)
            if q is None:
                q = self.queues[link_id] = __import__("queue").Queue()
                threading.Thread(target=self._worker, args=(link_id, q), daemon=True).start()
            q.put((cid, line, lx, order))
        return {"id": cid}

    def _worker(self, link_id, q):
        """Commands of one window in the order sent (source folder, then switch)."""
        import queue
        while True:
            try:
                cid, line, lx, order = q.get(timeout=60)
            except queue.Empty:
                with self.lock:
                    if q.empty():
                        self.queues.pop(link_id, None)
                        return
                continue
            self._exec(link_id, cid, line, lx, order)

    def _exec(self, link_id, cid, line, lx, order=None):
        try:
            pl = self.st.playlist() if order is not None else None
            if pl is not None and order_key(pl.items()) != order:
                raise RuntimeError("the list changed meanwhile, try again")
            out, ok = self.run(line, f"remote {sl.who(bytes.fromhex(lx))}"), True
        except Exception as e:
            msg = str(e).split("\n")
            out, ok = msg, False
        with self.lock:
            self.results.setdefault(link_id, []).append((cid, ok, list(out), time.time()))
            self._folders = (0.0, [])  # a command may have changed them

    def _state(self, path, data, request_id, link_id, remote_identity, requested_at):
        lx, err = self._who(remote_identity)
        if err:
            return err
        data = data if isinstance(data, dict) else {}
        now = time.time()
        if link_id not in self.seen:
            RNS.log(f"Remote control: {sl.who(bytes.fromhex(lx))} connected", RNS.LOG_NOTICE)
        self.seen[link_id] = now
        for k in [k for k, t in self.seen.items() if now - t > 30]:
            self.seen.pop(k, None)
        r, st = self.radio, self.st
        snap = r.snapshot()
        out = {"v": __import__("radio_lxst").__version__,
               "snap": {k: _num(snap.get(k)) for k in STATE_KEYS}}
        rows = r.meter_recent(max(0.2, min(2.0, float(data.get("dt") or 0.5))))
        out["pk"] = (float(max((x[1] for x in rows), default=0.0)), float(max((x[2] for x in rows), default=0.0)))
        out["lim"] = float(max((x[3] for x in rows), default=0.0))
        frame = r.spec_frame if snap["on_air"] and max(snap["levels"]) > 0 else None
        out["bands"] = bytes(int(v * 255) for v in band_levels(frame, SPEC_BANDS)) if frame is not None else None
        src = r.source
        wpath = getattr(src, "now_path", None) if snap["on_air"] and snap["progress"] else None
        nm = r.norm_now() or {}
        ch = r.chat
        out["info"] = {"name": r.name, "show": r.show_name, "cid": r.identity_hash, "slots": r.slots,
                       "lxmf": bool(r.lxmf_on), "rrc": "on" if ch and ch.joined else "wait" if ch and ch.want else "off",
                       "np": r.now_playing_text(public=False) if snap["on_air"] else snap["now_playing"],
                       "folder": bool(src is not None and getattr(src, "folder", None)),
                       "norm_gain": _num(nm.get("gain_db", 0.0)), "track": os.path.basename(wpath) if wpath else None,
                       "late": r.underruns}
        out["s"] = {k: st.s.get(k) for k in SETTING_KEYS}
        if now - self._folders[0] > 5:
            self._folders = (now, st.known_folders())
        out["folders"] = self._folders[1]
        out["air_folder"] = os.path.abspath(src.folder) if snap["on_air"] and getattr(src, "folder", None) else None
        seq = data.get("log")
        if not isinstance(seq, int) or seq < 0 or seq > st.log_seq:
            seq = max(0, st.log_seq - LOG_FIRST)
        new = min(st.log_seq - seq, len(st.log_lines))
        out["log"] = list(st.log_lines)[-new:] if new > 0 else []
        out["seq"] = st.log_seq
        if wpath and data.get("wave") != os.path.basename(wpath):
            w = self._wave(wpath)
            if w:
                out["wave"] = (os.path.basename(wpath), w[0], w[1])
        with self.lock:
            res = self.results.pop(link_id, [])
            for k in [k for k, v in self.results.items() if v and now - v[-1][3] > RESULTS_KEEP]:
                self.results.pop(k, None)
        out["res"] = [(cid, ok, lines) for cid, ok, lines, _ in res]
        if data.get("tab") == "chat":
            out["chat"] = self._chat(data)
        elif data.get("tab") == "input":
            jg = st.jingles
            d = jg.folder()
            out["input"] = {"s": {k: st.s.get(k) for k in INPUT_KEYS},
                            "jingles": len(jg.files()) if d and os.path.isdir(d) else -1 if d else None}
        elif data.get("tab") == "playlist":
            out["pl"] = self._playlist(data)
        elif data.get("tab") == "master":
            import master as mastering
            ms = {k: st.s.get(k) for k in mastering.DEFAULTS}
            key = zlib.crc32(json.dumps(ms, sort_keys=True).encode("utf-8"))
            now = {k: [float(x) for x in v] if isinstance(v, (list, tuple, np.ndarray)) else _num(v)
                   for k, v in (snap.get("master") or {}).items()}
            out["master"] = {"key": key, "now": now, "red": _num(snap.get("reduction_db"))}
            if data.get("ms_key") != key:
                out["master"]["s"] = ms
        elif data.get("tab") == "stats":
            out["stats"] = self._stats(data)
        elif data.get("tab") == "page":
            out["page"] = self._page()
        elif data.get("tab") == "replies":
            saved = sl.load_replies(r.storage)
            texts = dict(sl.DEFAULT_REPLIES, **saved)
            key = zlib.crc32(json.dumps(texts, sort_keys=True).encode("utf-8"))
            out["rep"] = {"key": key, "custom": sorted(saved)}
            if data.get("rep_key") != key:
                out["rep"]["texts"] = texts
        elif data.get("tab") == "settings":
            out["set"] = {"s": {k: st.s.get(k) for k in SET_KEYS},
                          "ids": {"cid": r.identity_hash, "dest": r.dest.hash.hex(),
                                  "lxmf": r.lxmf_hash,
                                  "node": RNS.Destination.hash(r.identity, "nomadnetwork", "node").hex()}}
        return out

    def _stats(self, data):
        """Stats tab: the table always (small, it moves), most played and top listeners only when they changed."""
        import station_stats as ss
        r = self.radio
        v = r.stats.view()
        try:
            cleared = os.path.getmtime(os.path.join(r.storage, ss.TOP_BASE_FILE))
        except OSError:
            cleared = 0
        tkey = (v["all"]["tracks"], cleared)
        if self._top[0] != tkey:  # the top list is read from disk: only when a track was played or it was cleared
            self._top = (tkey, [[n, name] for n, _, name in ss.top_tracks(r.storage)])
        lists = {"top": self._top[1], "fans": [[sl.short_time(sec), name] for name, sec in r.stats.top_listeners(20)]}
        key = zlib.crc32(json.dumps(lists).encode("utf-8"))
        out = {"rows": [list(x) for x in ss.rows(v["run"], v["all"])], "key": key}
        if data.get("st_key") != key:
            out.update(lists)
        return out

    def _page(self):
        """NomadNet tab: page settings, node state, the interfaces of the RNS config (read every 10 s)."""
        import station_page as sp
        s, pg, now = self.st.s, self.radio.page, time.time()
        if now - self._ifaces[0] > 10:
            try:
                self._ifaces = (now, [{"name": i["name"], "detail": i["detail"], "kind": i["kind"]}
                                      for i in sp.interfaces()], sp.load_custom(self.radio.storage) is not None)
            except Exception:
                self._ifaces = (now, [], False)
        out = {"s": {k: s.get(k) for k in PAGE_KEYS}, "ifaces": self._ifaces[1], "has_custom": self._ifaces[2]}
        if pg is not None:
            out.update(node=pg.node_hash, served=pg.served, stamp=pg.stamp_text() if s.get("page_node") else "",
                       file_error=pg.file_error or "", visits=(pg.visits.today, pg.visits.total))
        return out

    # Playlist tab: the whole list (compressed) only when it changed, else what is on air
    def _playlist(self, data):
        st, r = self.st, self.radio
        try:
            pl = st.playlist()
        except Exception:
            pl = None
        if pl is None:
            return {"none": True}
        bpm = st.bpm
        lkey = f"{id(pl)}:{pl.version}:{r.norm_lufs}"
        key = f"{lkey}|{bpm.version}"
        if self._pl[0] != key:
            t0 = time.perf_counter()
            old = self._pl
            done = bpm.done_since(int(old[0].split("|")[1])) if old[0] and old[0].split("|")[0] == lkey else None
            if done is not None:  # only analysis results: those rows, not the whole list again
                rows, idx = old[6], old[3]
                for p in done:
                    if p in idx:
                        rows[idx[p]] = self._pl_row(pl, bpm, p)
                items = None
            else:
                items = pl.items()
                if pl.scanned and self._pl_want != (id(pl), pl.version):
                    self._pl_want = (id(pl), pl.version)
                    bpm.want(items)  # length, BPM and loudness of new tracks, as the station's own tab asks
                rows = [self._pl_row(pl, bpm, p) for p in items]
                idx = {p: i for i, p in enumerate(items)}
            blob = zlib.compress(json.dumps(rows, separators=(",", ":")).encode("utf-8"), 6)
            self._pl = (key, old[1] if items is None else order_key(items), blob, idx,
                        pl.folder_count() if pl.scanned else 0, (time.perf_counter() - t0) * 1000, rows)
        key, order, blob, idx, nf, build_ms, rows = self._pl
        src = r.shown_source
        air = getattr(src, "now_path", None) if r.on_air else None
        mixing = src.mixing_paths() if air and hasattr(src, "mixing_paths") else ()
        out = {"key": key, "order": order, "air": idx.get(air, -1), "mixing": [idx[p] for p in mixing if p in idx],
               "on": bool(r.on_air and getattr(r.source, "playlist", None) is pl), "scanned": pl.scanned,
               "folders": nf, "bpm_left": bpm.pending(), "n": len(idx), "build_ms": round(build_ms, 1)}
        jgs, jk = self._pl_jingles(pl, src if r.on_air else None)
        out["jk"] = jk
        if data.get("jg_key") != jk:  # jingle rows only when they changed
            out["jingles"] = [list(x) for x in jgs]
        rk = data.get("pl_key")
        if rk != key:
            done = None
            if isinstance(rk, str) and "|" in rk and rk.split("|")[0] == lkey and rk.split("|")[1].isdigit():
                done = bpm.done_since(int(rk.split("|")[1]))
            if done is not None and len(done) <= PL_PATCH_MAX:
                out["patch"] = [[idx[p], rows[idx[p]]] for p in done if p in idx]
            else:
                out["rows"] = blob
        return out

    def _pl_jingles(self, pl, src):
        """Jingle rows of the list [(after track index, name, on air)], worked out again only on a change."""
        jg = self.st.jingles
        live = src is not None and getattr(src, "playlist", None) is pl
        key = (id(pl), pl.version, jg.version, live, pl.current, live and src.jingle_on_air, int(time.monotonic() // 5),
               tuple(self.st.s.get(k) for k in ("jingle_on", "jingle_show", "jingle_every", "jingle_order")))
        if getattr(self, "_jg", (None,))[0] != key:
            rows = jg.slots(pl, src if live else None)
            self._jg = (key, rows, zlib.crc32(json.dumps(rows).encode("utf-8")))
        return self._jg[1], self._jg[2]

    def _pl_row(self, pl, bpm, p):
        """[name, length s, BPM, gain, played since start, plays, last played] as the station's tab shows them."""
        now, last = pl.played(p)
        b = bpm.get(p)
        waiting = bpm.waiting(p)
        btxt = "..." if b is None or (waiting and "dur" in b) else f"{b['bpm']:.1f}" if b.get("bpm") else "?"
        target = self.radio.norm_lufs
        if target is None:
            gain = ""
        elif (b or {}).get("lufs") is None:
            gain = "..." if waiting else "?"
        else:
            gain = f"{sys.modules[type(pl).__module__].norm_gain_db(target, b['lufs']):+.1f}"
        name = ("♪ " if self.st.jingles.is_jingle(p) else "") + pl.rel(p)
        return [name, round((b or {}).get("dur") or 0), btxt, gain, 1 if now else 0, pl.plays.get(p) or 0,
                int(last or 0)]

    def _chat(self, data):
        """RRC Chat tab: settings, state, new lines since chat_seq, hub list only when it changed."""
        import station_rrc as sr
        ch, s = self.radio.chat, self.st.s
        out = {"s": {k: s.get(k) for k in CHAT_KEYS},
               "room_default": sr.room_for(s.get("name") or self.radio.name)}
        if ch is None:
            out.update(status="off", joined=False, members=[], lines=[], seq=0)
            return out
        seq = data.get("chat_seq")
        if not isinstance(seq, int) or seq < 0 or seq > ch.seq:
            seq = max(0, ch.seq - CHAT_FIRST)
        out.update(status=ch.status_text(), joined=bool(ch.joined), members=[n for n, _h in ch.members],
                   lines=[list(l) for l in ch.since(seq)[-CHAT_FIRST:]], seq=ch.seq)
        hubs = ch.hub_choices()
        key = zlib.crc32("\n".join(hubs).encode("utf-8"))
        if data.get("hubs_key") != key:
            out["hubs"], out["hubs_key"] = hubs, key
        return out

    def _wave(self, path):
        with self.lock:
            if path in self.waves:
                return self.waves[path] or None
            self.waves[path] = ""
            for k in list(self.waves)[:-4]:
                self.waves.pop(k, None)

        def work():
            data = cached_envelope(path)
            with self.lock:
                self.waves[path] = buckets(data) if data else None
        threading.Thread(target=work, daemon=True).start()
        return None

    def close(self):
        """Closing or restarting: the remote windows see it at once, not after the link times out."""
        for link in list(RNS.Transport.active_links):
            if link.link_id in self.seen:
                try:
                    link.teardown()
                except Exception:
                    pass

    def connected(self):
        """Remotes heard in the last 30 s."""
        now = time.time()
        return sum(1 for t in self.seen.values() if now - t <= 30)
