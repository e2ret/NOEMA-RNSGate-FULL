# radio-lxst headless control: the GUI's actions as text commands, over a local channel only.
# Linux/Mac: Unix socket ctl.sock in the identity folder (owner only, nc -U works).
# Windows (or a path too long for a socket): 127.0.0.1 + a token in ctl.json, readable by the owner.

import os
import sys
import json
import math
import re
import time
import shlex
import socket
import select
import secrets
import threading
from collections import deque

import RNS
import radio_lxst as rl
import bpm as bpmdet
import master as mastering
import station_lxmf as sl
import station_stats
import station_schedule as sched

HERE = os.path.dirname(os.path.abspath(__file__))
CTL_SOCK = "ctl.sock"
CTL_INFO = "ctl.json"
LOG_KEEP = 1000
BEAT_CHOICES = (8, 16, 32, 64, 128)
# station settings, same keys as the GUI settings.json
DEFAULTS = {
    "name": "radio-lxst", "show_name": "", "hide_titles": False, "mode": "url", "url": "", "folder": "", "shuffle": False, "input_device": "",
    "frame_ms": 60, "announce_on_start": True, "announce_every_min": 120,
    "identity": os.path.join(HERE, "storage", "identity"), "rnsconfig": "", "auto_start": False,
    "gain_db": 0.0, "limiter_on": True, "limiter_ceiling_db": -2.0, "monitor_device": "",
    "lxmf_on": True, "lxmf_every_h": 3, "lxmf_admin": True, "slots": 0, "remote_shutdown": False,
    "fade_on": False, "fade_s": 3, "mix_on": False, "mix_s": 5, "trim_silence": False, "beat_on": False, "beat_n": 32,
    "loop_out": False, "loop_in": False, "loop_n": 8, "loop_times": 4,
    "jingle_on": False, "jingle_folder": "", "jingle_every": 4, "jingle_min": 30, "jingle_order": "name", "jingle_show": True,
    "confirm_play": False, "phone_60": True, "norm_on": False, "norm_lufs": -14,
    "page_node": False, "page_name": "", "page_file_on": False, "page_file": "", "page_about": "", "page_custom": False,
    "page_colors": "Sunset", "page_stats": True, "page_top": False, "page_chat": True, "page_center_all": False, "page_ifaces": {}, "page_announce_min": 360,
    "chat_on": False, "chat_hub": "", "chat_hubs": [], "chat_room": "", "chat_topic": "", "chat_topic_lock": True,
    "chat_np": "off", "chat_np_min": 15, "chat_greet": False, "chat_cmds": True, "chat_size": 11, "spectrum": True,
    "announce_120": True,  # file already moved to the 0.8 announce default (radio_lxst.migrate_settings)
    **mastering.DEFAULTS,
}
SORTS = {"name": "title", "bpm": "BPM", "len": "length", "plays": "times played", "fresh": "not played yet first",
         "last": "last played", "random": "random"}

HELP = """\
Station
  help [SECTION]             all of it, or one section: station source folder playlist output master page chat replies
  status                     what is on air, listeners, settings
  onair | start              go on air (on air: switch to the source set)
  stop                       go off air, listeners are cut off
  announce                   announce now (one every 10 min at most)
  id                         call ID and addresses
  identity                   addresses and the identity file
  identity export FILE       save it (FILE.txt = base32; relative = identity folder): keep it private
  identity import FILE|TEXT  use another one (raw, hex, base32, base64), the old one goes to identity_backups, restart
  identity new               a new identity, the old one goes to identity_backups, restart
  listeners                  who is listening, numbered for kick/ban
  kick N|CALLID              cut a listener off (can call again)
  ban N|CALLID | unban CALLID | banned   keep a listener out (banned = the list)
  restart                    restart the station: no new announce, the track on air goes on
  version                    this version, and the one on GitHub
  stats                      statistics, this run and all time, most played tracks, top listeners
  stats clear top            most played starts again from zero (the playlist keeps its play counts)
  log [N]                    last N log lines (default 30)
  follow                     new log lines as they come (Enter to stop)
  watch [S]                  status every S seconds (default 5, Enter to stop)
  audiocheck [S]             master out every S seconds (default 2): peaks, LUFS, limiter, normalize
  admin                      LXMF addresses that can send these commands by message
  admin add HASH | admin remove HASH   (set-admin HASH = admin add)
  remote                     what the remote control window may do
  remote shutdown on|off     let it shut the station down (terminal only, never by LXMF)
  save FILE                  write all settings to FILE (start later with --settings FILE)
  shutdown                   stop the station and quit the program
  quit                       close this connection, the station keeps going
Source
  source                     the source set
  source url URL | source folder PATH | source input DEVICE
  folders                    folders used before, numbered: source folder N (also remote and LXMF)
  inputs                     input devices
  switch                     put the source set on air now, listeners stay
  next                       next track (folder)
  seek M:SS                  jump in the track on air (folder)
Folder options (from the next track)
  shuffle on|off   fade on|off|SEC   mix on|off|SEC   trim on|off
  beatmix on|off|BEATS (8 16 32 64 128)   loop out on|off   loop in on|off
  loop beats 4|8|16   loop times 4|8|16
  jingles                    settings and the next one to play
  jingles on|off   jingles every N (1-99 tracks)   jingles order name|random
  jingles folder PATH        audio files played between the tracks (read again as they change)
  jingles show on|off        in the list as tracks (numbered, moved like them), or a clean list
  jingles remove N           take out the jingle after track N, or skip the next one there
  jingles add N              a jingle at random from the folder after track N, in the list
  jingles minutes N          stream URL: a jingle every N minutes (1-240), the stream goes down under it
Playlist (TRACKS = numbers from list, 3-7, 2,5,9 or part of a name)
  list [FROM [COUNT]]        tracks, > = on air, ~ = mixing, * = played since start
  find TEXT                  tracks with TEXT in the name
  play TRACK                 play now (off air: goes on air with the folder)
  queue TRACKS               play after the track on air
  remove TRACKS              out of the list, files stay on disk
  clear yes                  empty the list (files stay, add the folder to get it back)
  move TRACKS up|down [N] | move TRACK to POS
  add PATH                   add a file or a folder from anywhere
  import PLAYLIST            add the tracks of a .m3u .m3u8 .pls .xspf .wpl .asx (skips URLs, missing, not supported)
  added                      files and folders added
  unadd N|PATH               forget an added file or folder
  unplayed TRACKS            clear the played mark
  reshuffle                  shuffle the list now
  sort KEY [desc]            KEY: name bpm len plays fresh last random
  bpm TRACKS                 analyse the BPM again
  rescan                     read the folder again
  confirm on|off             ask before Play now / Next track changes the track on air (GUI)
Schedule (shows at set times, while on air)
  schedule                   the list and what is on / next
  schedule add DAYS HH:MM END PATH [SHOW NAME]   DAYS daily|mon-fri|sat-sun|mon,wed,...;
                             END HH:MM or "end" (when the file / every track of the folder has played)
  schedule remove|on|off N   schedule now N (start it now)   schedule stop (back to the station source)
Output
  volume DB (-24..12)   limiter on|off   ceiling DB (-12..0)   normalize on|off|LUFS (-18..-8)
  show TEXT | show off       transmission name, before the track: "SHOW | track" (live)
  hide on|off                hide titles: listeners, chat, LXMF see only the show name
  name TEXT   slots N (0 = no limit)   quality steady|high (live)   phone60 on|off
  announce start on|off   announce every MIN (0 = off, min 20)   autostart on|off (GUI)
  lxmf on|off   lxmf every HOURS   lxmf admin on|off (commands by message from the admins)
  monitor on|off   monitor device NAME|default   outputs
Master out (before volume and limiter, live)
  master                     the chain and what it does now
  master on|off              the whole master DSP (limiter and normalize stay as they are)
  master presets | master preset NAME   a ready chain: Light Balanced Clear Modern Tape master Vinyl Soft Dance
                             Rock Ambient Talk CD quality Radio broadcast Streaming platform Multipurpose
  master lowcut on|off   master highcut on|off   (30 Hz, 20 kHz)
  master mono on|off|HZ (60..200)   bass in mono under HZ (default 120)
  master width PERCENT (0..200)   stereo width, 100 = as it is, 0 = mono
  master eq on|off | master eq PRESET | master eq G1 G2 G3 G4 G5 G6 G7   (60 150 400 1k 3k 6k 12k Hz, -12..12 dB)
                             presets: Flat Warm Bright Loudness Bass boost Voice Fix MP3
  master leveler on|off | master leveler target LUFS (-24..-8) | range DB (1..18) | speed slow|medium|fast
  master comp on|off | master comp PRESET (Gentle Radio Punchy Heavy)
  master comp thr DB | ratio N | attack MS | release MS | makeup DB   (any of them, one line)
  master comp bands 1|3      one compressor, or three bands (150 Hz, 3 kHz) with their own settings
  master mb PRESET (Gentle Radio Clear Loud) | master mb low|mid|high thr DB ratio N gain DB
  master deess on|off|DB (-50..-10)   de-esser threshold (default -30)
  master sat on|off | master sat DRIVE (0..100)
  master set KEY VALUE       one setting by name, VALUE as JSON (what the remote window sends)
NomadNet page
  page                       page state, node address
  page on|off                serve it as a NomadNet node
  page announce MIN          minutes between node announces (default 360, min 60)
  page name TEXT | page name default   node name (default: the station name in capitals)
  page file on|off | page file PATH   also write it to a .mu file (PATH from the terminal only)
  page text TEXT             the About text (\\n = new line), page text clear
  page colors NAME           Sunset Ocean Neon Forest Amber Rainbow Ice Mono
  page center all|header     centre the whole page, or only the header and the footer
  page stats on|off   page top on|off (most played)   page chat on|off   page auto|custom (custom = the page edited by hand)
  page ifaces                interfaces of the RNS config
  page iface NAME on|off [ADDRESS]   show one (TCP server needs its public address, host or host:port)
  page show                  the page as served
RRC chat room
  chat                       room state, hub, who is in, last lines
  chat on|off                join the room on the hub
  chat hub HASH              the RRC hub (rrc.hub address)
  chat hubs                  hubs saved and heard
  chat hub save|forget [HASH]   keep a hub in the list or take it out (no HASH = the hub set)
  chat room NAME | chat room default   room name (default: the station name, letters and digits)
  chat topic TEXT | chat topic default   topic (default: the station name)
  chat lock on|off           only the station changes the topic
  chat np off|track|MIN      now playing in the room: never, each track, every MIN minutes (min 5)
  chat greet on|off          a line when a listener tunes in
  chat cmds on|off           answer !commands in the room (!help lists them)
  chat say TEXT              write in the room as the station (/... = hub command)
Replies (LXMF autoresponder and RRC room lines)
  replies                    keys, + = custom
  reply KEY                  show it
  reply KEY TEXT             set it (\\n = new line), reply KEY default = back to default"""


READ_ONLY = {"help", "status", "id", "listeners", "log", "list", "find", "added", "inputs", "outputs", "replies", "folders",
             "version", "banned"}
READ_ONLY_BARE = {"stats", "source", "volume", "name", "show", "hide", "schedule", "transmission", "admin", "page", "chat", "master",
                  "remote"}  # read only without arguments
# not by LXMF: quitting, paths on the station's disk, who is admin
REMOTE_BLOCKED = {"shutdown", "save", "add", "import", "unadd", "admin", "set_admin", "identity", "remote"}
REMOTE_BARE = {"admin", "remote"}  # blocked only with arguments
STREAMS = {"watch", "follow", "audiocheck"}  # keep sending until Enter: terminal only


HELP_KEYS = {"station": "Station", "source": "Source", "folder": "Folder", "playlist": "Playlist",
             "output": "Output", "schedule": "Schedule", "master": "Master", "page": "NomadNet", "nomadnet": "NomadNet",
             "chat": "RRC", "rrc": "RRC", "replies": "Replies", "reply": "Replies"}
HELP_INDEX = ("Station commands by LXMF (admin), one section at a time:\n"
              "  help station   help source   help folder   help playlist   help output\n"
              "  help schedule   help master   help page   help chat   help replies\n"
              "Also: info / link / subscribe / unsubscribe")


def help_section(text, key):
    """One section of the help (its title and lines), by a word: help master, help chat..."""
    want = HELP_KEYS.get(key.lower())
    if want is None:
        raise CtlError("help SECTION: " + " ".join(k for k in HELP_KEYS if k not in ("nomadnet", "rrc", "reply")))
    out, on = [], False
    for line in text.split("\n"):
        if line and not line.startswith(" "):
            on = line.split()[0] == want
        if on:
            out.append(line)
    return "\n".join(out)


def remote_help(header=True):
    keep = []
    for l in HELP.split("\n"):
        w = l.split()
        if w and w[0].replace("-", "_") in REMOTE_BLOCKED | STREAMS | {"quit"}:
            continue
        if w[:1] == ["source"] and "folder" in l:
            l = "  source url URL | source folder N|PATH (from folders) | source input DEVICE"
        keep.append(l)
    return ("Station commands by LXMF (admin). Also: info / link / subscribe / unsubscribe\n" if header else "") \
        + "\n".join(keep)


class CtlError(Exception):
    pass


def split_line(line):
    """Words, "quoted words" kept together; no backslash escapes (Windows paths)."""
    lex = shlex.shlex(line, posix=True)
    lex.whitespace_split = True
    lex.escape = ""
    lex.commenters = ""
    try:
        return list(lex)
    except ValueError as e:
        raise CtlError(f"cannot read the command: {e}")


def _onoff(v):
    v = (v or "").lower()
    if v in ("on", "yes", "1", "true"):
        return True
    if v in ("off", "no", "0", "false"):
        return False
    raise CtlError("say on or off")


def _num(v, lo, hi, kind=float):
    try:
        x = kind(v)
    except (TypeError, ValueError):
        raise CtlError(f"not a number: {v}")
    if not lo <= x <= hi:
        raise CtlError(f"{v} is out of range {lo}..{hi}")
    return x


def _secs(v):
    try:
        parts = [float(p) for p in v.split(":")]
    except ValueError:
        raise CtlError(f"time as M:SS or seconds, not {v}")
    t = 0.0
    for p in parts:
        t = t * 60 + p
    return t


SHOW_MAX = 48


def show_clean(v):
    return " ".join(str(v or "").split())[:SHOW_MAX]


def _mmss(s):
    s = int(s or 0)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class Station:
    """What the GUI keeps in its widgets, for a station without GUI: settings, playlists, BPM cache."""

    def __init__(self, storage, s, settings_file=None, bpm=None, pl_cache=None):
        self.radio = None  # set once made: its log lines are caught from the start
        self.s = s
        self.settings_file = settings_file
        self.saves = False  # True = the GUI saves every change itself
        self.restart_fn = None  # (notify LXMF hash or None, new_identity) -> restarts the station
        self.shutdown_fn = None  # GUI: closes the window; None = stop_all
        self.storage = storage
        self.identity_path = os.path.join(storage, "identity")  # the file the station runs on
        self.resume = None  # (track, position) to start from after a restart
        self.asker = None  # LXMF hash of the admin running the command now
        self.log_lines = deque(maxlen=LOG_KEEP)
        self.log_seq = 0
        self.pl_cache = {} if pl_cache is None else pl_cache  # the GUI passes its own
        self.bpm = bpm or bpmdet.BpmCache(os.path.join(storage, bpmdet.BPM_FILE))
        self.jingles = rl.Jingles(s)  # one for every folder source: the count goes on across a switch
        self.lock = threading.RLock()
        self.stop_all = threading.Event()
        self.schedule = sched.Scheduler(self)  # shows at set times, once the radio is set

    # log
    def add_log(self, line):
        self.log_lines.append(line)
        self.log_seq += 1

    # settings
    def set(self, **kv):
        """Change settings now and in the --settings file (only these keys: the rest stays as written)."""
        self.s.update(kv)
        if not self.settings_file:
            return
        try:
            with open(self.settings_file, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        d.update(kv)
        self._write(self.settings_file, d)

    @staticmethod
    def _write(path, d):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f, indent=2)
        os.replace(tmp, path)

    def saved_note(self):
        return "" if self.settings_file or self.saves else " (until restart: station started without --settings)"

    # source
    def playlist_for(self, folder):
        folder = os.path.abspath(folder)
        pl = self.pl_cache.get(folder)
        if pl is None:
            pl = self.pl_cache[folder] = rl.Playlist(folder, os.path.join(self.radio.storage, rl.PLAYLIST_FILE),
                                                     self.s["shuffle"])
        pl.shuffle = self.s["shuffle"]
        return pl

    def playlist(self):
        """The playlist on air, else the one of the folder set."""
        src = self.radio.source
        if self.radio.on_air and src is not None and getattr(src, "playlist", None):
            return src.playlist
        folder = (self.s["folder"] or "").strip()
        return self.playlist_for(folder) if folder and os.path.isdir(folder) else None

    def folder_opts(self):
        s = self.s
        return {"shuffle": s["shuffle"], "fade": s["fade_s"] if s["fade_on"] else 0,
                "mix": s["mix_s"] if s["mix_on"] else 0, "trim": s["trim_silence"],
                "beats": s["beat_n"] if s["beat_on"] else 0, "loop_out": s["loop_out"], "loop_in": s["loop_in"],
                "loop_n": s["loop_n"], "loop_times": s["loop_times"]}

    def apply_folder_opts(self):
        src = self.radio.source
        if src is not None and getattr(src, "folder", None):
            for k, v in self.folder_opts().items():
                setattr(src, k, v)
            if src.playlist:
                src.playlist.shuffle = self.s["shuffle"]
        self.want_bpm()

    def want_bpm(self):
        # BPM and loudness only when something uses them (a Pi has better things to do)
        pl = self.playlist()
        if pl and (self.s["beat_on"] or self.s["norm_on"]):
            self.bpm.want(pl.items())

    def make_source(self):
        s = self.s
        if s["mode"] == "url":
            if not s["url"].strip():
                raise CtlError("no stream URL set: source url URL")
            return rl.Source(url=s["url"].strip(), jingles=self.jingles)
        if s["mode"] == "line":
            if not s["input_device"].strip():
                raise CtlError("no input device set: source input DEVICE (see inputs)")
            return rl.LineSource(s["input_device"].strip())
        folder = s["folder"].strip()
        if not os.path.isdir(folder):
            raise CtlError(f"folder not found: {folder or '(none set)'}")
        pl = self.playlist_for(folder)
        resume, self.resume = self.resume, None
        if resume:  # after a restart: the track that was on air, from where it was
            pl.play_now(resume[0])
        src = rl.Source(folder=folder, playlist=pl, resume=resume, bpm_of=self.bpm.get,
                        mix_log=os.path.join(self.radio.storage, rl.MIX_LOG_FILE),
                        norm=lambda: self.radio.norm_lufs, jingles=self.jingles, **self.folder_opts())
        self.want_bpm()
        return src

    def apply_output(self):
        r, s = self.radio, self.s
        r.announce_on_start = bool(s["announce_on_start"])
        r.announce_every_min = int(s["announce_every_min"])
        r.lxmf_every_h = int(s["lxmf_every_h"])
        r.slots = max(0, min(99, int(s["slots"])))
        if bool(s["lxmf_on"]) != r.lxmf_on:
            r.lxmf_on = bool(s["lxmf_on"])
        r.admin_on = bool(s.get("lxmf_admin", True))
        r.gain_db = max(-24.0, min(12.0, float(s["gain_db"])))
        r.limiter_on = bool(s["limiter_on"])
        r.limiter.ceiling_db = max(-12.0, min(0.0, float(s["limiter_ceiling_db"])))
        lo, hi = rl.NORM_LUFS
        r.norm_lufs = max(lo, min(hi, int(s["norm_lufs"]))) if s["norm_on"] else None
        r.master.configure(s)
        rl.set_frame_ms(int(s["frame_ms"]))  # quality, live
        rl.set_phone_60(s["phone_60"])
        r.show_name = show_clean(s.get("show_name"))
        r.hide_titles = bool(s.get("hide_titles"))
        if not r.on_air:
            r.name = s["name"] or "radio-lxst"

    def go_on_air(self):
        r = self.radio
        if r.on_air:
            return self.switch()
        if r.pending_source is not None:
            return "already waiting for the stamps, on air when ready"
        src = self.make_source()
        rl.set_frame_ms(int(self.s["frame_ms"]))
        r.name = self.s["name"] or "radio-lxst"
        r.start(src)
        return "on air" if r.on_air else "preparing stamps, on air when ready"

    def switch(self):
        if not self.radio.on_air:
            raise CtlError("off air: onair to start")
        src = self.make_source()
        o = self.folder_opts()
        self.radio.switch_source(src, o["mix"] or o["fade"])
        return f"switching to {rl.source_label(src)}"

    # one command line -> reply lines
    def run(self, line, who="terminal", remote=False):
        raw = re.match(r"\s*(chat\s+say|chat\s+topic|page\s+text|page\s+name|master\s+set\s+\w+|show|transmission|name|reply\s+\w+)"
                       r"\s+(.*\S)\s*$", line, re.I | re.S)
        args = raw.group(1).split() + [raw.group(2)] if raw else split_line(line)  # free text: kept as typed
        if not args:
            return []
        cmd, a = args[0].lower(), args[1:]
        fn = getattr(self, "c_" + cmd.replace("-", "_"), None)
        if fn is None:
            raise CtlError(f"unknown command: {cmd} (help lists them)")
        if remote:
            if cmd == "help":  # by LXMF the whole help is over a message's size: an index, then one section
                if a:
                    return help_section(remote_help(header=False), a[0]).split("\n")
                return (HELP_INDEX if who.startswith("LXMF") else remote_help()).split("\n")
            low = [w.lower() for w in a]
            # the remote window (who "remote ...") may shut down when the owner allowed it from the terminal
            link_off = cmd == "shutdown" and not a and who.startswith("remote ") and self.s.get("remote_shutdown")
            if (cmd.replace("-", "_") in REMOTE_BLOCKED and (a or cmd not in REMOTE_BARE) and not link_off) \
                    or (cmd == "source" and low[:1] == ["folder"] and not self.known_folder(" ".join(a[1:]))) \
                    or (cmd == "page" and low[:1] == ["file"] and len(a) > 1 and low[1] not in ("on", "off")) \
                    or (cmd == "schedule" and low[:1] == ["add"]):
                raise CtlError(f"{line.strip()}: only from the station's terminal")
            if cmd == "lxmf" and [w for w in low if w != "admin"][:1] in (["off"], ["no"], ["0"], ["false"]):
                raise CtlError(f"{line.strip()}: only from the station's terminal (it would cut this channel)")
        if not (cmd in READ_ONLY or (cmd in READ_ONLY_BARE and not a) or (cmd == "reply" and len(a) == 1)):
            RNS.log(f"Control ({who}): {line.strip()}", RNS.LOG_NOTICE)
        w = who.split()
        with self.lock:
            self.asker = w[1] if len(w) > 1 and w[0] == "LXMF" else None
            out = fn(a)
        if out is None:
            return []
        return out.split("\n") if isinstance(out, str) else list(out)

    # station
    def c_help(self, a):
        return help_section(HELP, a[0]) if a else HELP

    def c_status(self, a):
        r, s = self.radio, self.s
        snap = r.snapshot()
        if snap["waiting"]:
            state = f"PREPARING STAMPS {snap['stamps_done']}/{snap['stamps_total']}, on air when ready"
        else:
            state = "ON AIR " + _mmss(snap["uptime"]) if snap["on_air"] else "OFF AIR"
        out = [f"{r.name}  {state}"]
        src = r.shown_source
        if src is not None:
            out.append(f"source   {rl.source_label(src)} ({snap['source_state']})")
            np_ = r.now_playing_text(public=False) + ("  (hidden)" if r.hide_titles else "")
            pr = snap["progress"]
            out.append(f"playing  {np_}" + (f"  {_mmss(pr[0])} / {_mmss(pr[1])}" if pr else "")
                       + ("  MIXING" if snap["mixing"] else ""))
        else:
            out.append(f"source   {self._source_set()} (set, not on air)")
        out.append(f"listeners {snap['listeners']}" + (f"/{r.slots}" if r.slots else "") +
                   f"  peak {snap['peak']}  calls {snap['calls']}  sent {RNS.prettysize(snap['bytes'])}")
        out.append(f"buffer {snap['buffer_ms'] / 1000:.1f} s  packets {rl.PACKET_MS} ms  "
                   f"send late max {snap['late_ms']:.0f} ms (since the last status)")
        r.max_late = 0.0
        out.append(f"volume {r.gain_db:+.1f} dB  limiter " +
                   (f"on {r.limiter.ceiling_db:.1f} dB (now -{snap['reduction_db']:.1f})" if r.limiter_on else "off") +
                   "  normalize " + (f"{r.norm_lufs} LUFS" if r.norm_lufs is not None else "off"))
        comp = f"3 bands {s['master_mb']}" if int(s["master_comp_bands"]) == 3 else f"comp {s['master_comp']}"
        on = [n for k, n in (("master_low_cut", "low cut"), ("master_high_cut", "high cut"), ("master_eq_on", f"eq {s['master_eq']}"),
                             ("master_mono_bass", "mono bass"), ("master_agc_on", "leveler"), ("master_deess_on", "de-esser"),
                             ("master_comp_on", comp), ("master_sat_on", "saturator")) if s.get(k)]
        if s.get("master_width", 100) != 100:
            on.append(f"width {s['master_width']}%")
        if on and s.get("master_on", True):
            pre = s.get("master_preset", "Custom")
            out.append("master   " + (f"{pre}: " if pre != "Custom" else "") + ", ".join(on))
        out.append("folder   " + self._folder_opts_text())
        if s.get("jingle_on"):
            out.append("jingles  " + self._jingles_text())
        na = snap["next_announce"]
        out.append(f"announce every {r.announce_every_min} min" + (f", next in {_mmss(max(0, na))}" if na is not None else "")
                   + (f", now allowed in {_mmss(snap['announce_wait'])}" if snap["announce_wait"] else "")
                   + f"  at on air {'on' if r.announce_on_start else 'off'}")
        out.append(f"lxmf {'on, every ' + str(r.lxmf_every_h) + ' h' if r.lxmf_on else 'off'}  "
                   f"admin {'on' if r.admin_on else 'off'} ({len(sl.load_admins(r.storage))})  "
                   f"monitor {'on' if r.monitor else 'off'}")
        return out

    def audiocheck(self, seconds):
        """Master out over the last seconds: peaks, loudness, limiter, normalize."""
        r = self.radio
        t = time.strftime("[%H:%M:%S]")
        rows = r.meter_recent(seconds) if r.on_air else []
        if not rows:
            return [f"{t} off air" if not r.on_air else f"{t} on air, no audio yet"]

        def dbfs(v):
            return f"{20 * math.log10(v):5.1f}" if v > 1e-5 else " -inf"
        st = r.out_lufs()
        lu = bpmdet.lufs_of(sum(x[4] for x in rows) / len(rows))
        silent = sum(1 for x in rows if not x[1] and not x[2])
        out = [f"{t} peak L {dbfs(max(x[1] for x in rows))}  R {dbfs(max(x[2] for x in rows))} dBFS   "
               f"loudness {st:.1f} LUFS (3 s)" if st is not None else f"{t} peak L  -inf  R  -inf dBFS   loudness --"]
        rms = r.out_rms()
        out[0] += (f", {lu:.1f} LUFS ({seconds:g} s)" if lu is not None and seconds != 3 else "") + \
            (f", {rms:.1f} dB RMS (3 s)" if rms is not None else "") + \
            f"   volume {r.gain_db:+.1f} dB" + (f"   silent/gaps {silent * 100 // len(rows)}%" if silent else "")
        if r.limiter_on:
            act = [x[3] for x in rows if x[3] >= 0.05]
            out.append(f"  limiter on, ceiling {r.limiter.ceiling_db:.1f} dB: " +
                       (f"acting {len(act) * 100 / len(rows):.0f}% of the time, up to -{max(act):.1f} dB" if act else "idle"))
        else:
            out.append("  limiter off (peaks over 0 dBFS are clipped)")
        nm = r.norm_now()
        if r.norm_lufs is None:
            out.append("  normalize off")
        elif nm is None:
            out.append(f"  normalize {r.norm_lufs} LUFS: not for this source (folder tracks only)")
        elif nm["lufs"] is None:
            out.append(f"  normalize {nm['target']} LUFS: track loudness not measured yet, gain 0")
        else:
            g = nm["gain_db"]
            out.append(f"  normalize {nm['target']} LUFS: track {nm['lufs']:.1f} LUFS, " +
                       ("at the target, gain 0" if abs(g) < 0.05 else f"acting, gain {g:+.1f} dB") +
                       (f" (max boost, {nm['target'] - nm['lufs'] - g:.1f} dB short)" if nm["capped"] else "") +
                       (f" (set {r.norm_lufs}: from the next track)" if r.norm_lufs != nm["target"] else ""))
        return out

    def c_stats(self, a):
        if [w.lower() for w in a] == ["clear", "top"]:
            station_stats.clear_top(self.radio.storage)
            return "most played cleared: counting again from now"
        if a:
            raise CtlError("stats | stats clear top")
        v = self.radio.stats.view()
        out = station_stats.text(v["run"], v["all"])
        top = station_stats.top_tracks(self.radio.storage)
        if top:
            out += ["", "Most played"] + [f"{n:>5}x  {name}" for n, _, name in top]
        fans = self.radio.stats.top_listeners(10)
        if fans:
            out += ["", "Top listeners (who sent a name)"] + [f"{station_stats.dur(sec):>9}  {name}" for name, sec in fans]
        return out

    def _folder_opts_text(self):
        s = self.s
        bits = [f"shuffle {'on' if s['shuffle'] else 'off'}",
                f"fade {str(s['fade_s']) + ' s' if s['fade_on'] else 'off'}",
                f"mix {str(s['mix_s']) + ' s' if s['mix_on'] else 'off'}",
                f"trim {'on' if s['trim_silence'] else 'off'}",
                f"beatmix {str(s['beat_n']) + ' beats' if s['beat_on'] else 'off'}"]
        if s["beat_on"] and (s["loop_out"] or s["loop_in"]):
            which = "+".join(w for w, on in (("out", s["loop_out"]), ("in", s["loop_in"])) if on)
            bits.append(f"loop {which} {s['loop_n']} beats x {s['loop_times']}")
        return "  ".join(bits)

    def _source_set(self):
        s = self.s
        return {"url": f"stream {s['url'] or '(none)'}", "folder": f"folder {s['folder'] or '(none)'}",
                "line": f"input {s['input_device'] or '(none)'}"}.get(s["mode"], s["mode"])

    def c_onair(self, a):
        return self.go_on_air()

    c_start = c_onair

    def c_stop(self, a):
        r = self.radio
        if not r.on_air and r.pending_source is None:
            return "already off air"
        was_on = r.on_air
        r.stop()
        if was_on:
            r.going_off()
        return "off air"

    def c_announce(self, a):
        r = self.radio
        if a:
            return self._announce_set(a)
        if not r.on_air:
            r.name = self.s["name"] or "radio-lxst"
        if r.announce():
            return "announcing"
        return (f"held: one announce every {rl.ANNOUNCE_MIN_GAP // 60} min at most, "
                f"sent by itself in {_mmss(r.announce_wait())}")

    def _announce_set(self, a):
        if a[0] == "start" and len(a) == 2:
            self.set(announce_on_start=_onoff(a[1]))
            self.apply_output()
            return f"announce when going on air: {'on' if self.s['announce_on_start'] else 'off'}" + self.saved_note()
        if a[0] == "every" and len(a) == 2:
            m = int(_num(a[1], 0, 10080, int))
            m = max(rl.ANNOUNCE_MIN_EVERY, m) if m else 0
            self.set(announce_every_min=m)
            self.apply_output()
            return (f"announce every {m} min" if m else "periodic announce off") + self.saved_note()
        raise CtlError("announce | announce start on|off | announce every MIN")

    def c_id(self, a):
        r = self.radio
        return [f"call ID            {r.identity_hash}",
                f"LXST destination   {r.dest.hash.hex()}",
                f"station directory  {r.station.hash.hex()}",
                f"LXMF address       {r.lxmf_hash}" + ("" if r.lxmf_on else " (LXMF off)")]

    def _id_file(self, name):
        """A relative path goes in the identity folder: the station may run from another folder than this terminal."""
        return os.path.abspath(os.path.join(self.storage, os.path.expanduser(name)))

    def c_identity(self, a):
        r, path = self.radio, self.identity_path
        sub = a[0].lower() if a else ""
        if not a:
            return self.c_id([]) + [f"identity file      {path}"]
        if sub == "export" and len(a) == 2:
            dst = self._id_file(a[1])
            if os.path.exists(dst):
                raise CtlError(f"{dst} exists already: give a new file name")
            if dst.lower().endswith(".txt"):
                with open(dst, "w", encoding="ascii", newline="\n") as f:
                    f.write(rl.identity_text(r.identity) + "\n")
            else:
                r.identity.to_file(dst)
            return f"identity {r.identity_hash} exported to {dst}: keep it private"
        if sub == "import" and len(a) >= 2:
            src = self._id_file(a[1]) if len(a) == 2 else ""
            if src and os.path.isfile(src):
                with open(src, "rb") as f:
                    data = f.read(4097)
                ident = rl.identity_parse(data) if len(data) <= 4096 else None
            else:
                ident = rl.identity_parse(" ".join(a[1:]))
            if ident is None:
                raise CtlError("no identity there: a file, or text in raw hex, base32 or base64")
            if ident.hash == r.identity.hash:
                raise CtlError("that is the identity already in use")
            return self._id_swap(ident)
        if sub == "new" and len(a) == 1:
            return self._id_swap(RNS.Identity())
        raise CtlError("identity | identity export FILE | identity import FILE|TEXT | identity new")

    def _id_swap(self, ident):
        if self.restart_fn is None:
            raise CtlError("this station cannot restart itself")
        bak = rl.identity_replace(self.identity_path, ident)
        RNS.log(f"Identity {self.radio.identity_hash} saved in {bak}", RNS.LOG_NOTICE)

        def go():
            time.sleep(1)  # the reply goes out first
            self.restart_fn(None, True)
        threading.Thread(target=go, daemon=True).start()
        return [f"old identity saved in {bak}", f"new identity {ident.hash.hex()}, restarting: new Call ID and "
                "addresses, announce stamps made first (a few minutes)"]

    def c_listeners(self, a):
        snap = self.radio.snapshot()
        if not snap["rows"]:
            return "no listeners"
        out = []
        for n, row in enumerate(snap["rows"], 1):
            name = f" ({row['user']})" if row["user"] else ""
            sub = "  subscribed" if row["sub"] else ""
            if row["state"] == "listening":
                out.append(f"{n}  {row['id']}{name}  {row['app']}  {row['profile']}  {_mmss(row['time'])}  {row['kbps']:.1f} kbit/s"
                           f"  lost {row['lost']}{sub}")
            else:
                out.append(f"{n}  {row['id']}{name}  {row['app']}  {row['state']}{sub}")
        return out

    def _call_id(self, a, what):
        """N from the listeners list, or a call ID (32 hex)."""
        if len(a) != 1:
            raise CtlError(f"{what} N|CALLID (N from listeners)")
        v = a[0].strip("<>").lower()
        if v.isdigit():
            rows = self.radio.snapshot()["rows"]
            if not 1 <= int(v) <= len(rows):
                raise CtlError(f"no listener {v}: listeners lists them")
            v = rows[int(v) - 1]["id"]
        if len(v) != 32 or any(c not in "0123456789abcdef" for c in v):
            raise CtlError("CALLID = the listener's identity hash, 32 hex characters")
        return v

    def c_kick(self, a):
        cid = self._call_id(a, "kick")
        hit = self.radio.kick(cid)
        return f"kicked {', '.join(hit)}" if hit else f"{cid} is not listening"

    def c_ban(self, a):
        cid = self._call_id(a, "ban")
        if cid == self.radio.identity_hash:
            raise CtlError("that is this station")
        hit = self.radio.kick(cid, ban=True)
        return f"banned {cid}" + (f", cut off: {', '.join(hit)}" if hit else "")

    def c_unban(self, a):
        cid = self._call_id(a, "unban")
        return f"unbanned {cid}" if self.radio.unban(cid) else f"{cid} is not banned"

    def c_banned(self, a):
        return sorted(self.radio.banned) or "nobody banned"

    def c_restart(self, a):
        if self.restart_fn is None:
            raise CtlError("this station cannot restart itself")
        notify = self.asker

        def go():
            time.sleep(1)  # the reply is queued first
            rl.restart_flush(self.radio)
            self.restart_fn(notify)
        threading.Thread(target=go, daemon=True).start()
        return ("restarting: listeners cut off for a few seconds, no new announce"
                + (", you get a message when it is back" if notify else ""))

    # NomadNet page
    def start_page(self):
        """Once the radio is set: the page node, on if the settings say so."""
        import station_page
        self.radio.page = station_page.PageNode(self.radio, self.s)
        self.radio.page.apply(startup=True)

    def start_chat(self):
        """Once the radio is set: the RRC room, joined if the settings say so."""
        import station_rrc
        self.radio.chat = station_rrc.StationChat(self.radio, self.s)
        if self.s.get("chat_on") and not self.s.get("chat_room"):
            self.set(chat_room=self.radio.chat.room)  # fixed now: a new station name keeps the room
        self.radio.chat.apply()

    def chat_state(self, lines=8):
        import station_rrc as sr
        ch, s = self.radio.chat, self.s
        out = [f"RRC chat {'on' if s['chat_on'] else 'off'}: {ch.status_text()}",
               f"hub {sr.hub_hash(s['chat_hub']) or '(none)'}  room #{ch.room}"
               + ("" if s.get("chat_room") else " (from the station name)"),
               f"topic {ch.topic_wanted()}" + (" (locked)" if s.get("chat_topic_lock", True) else "")
               + (f", on the hub now: {ch.topic}" if ch.joined and ch.topic != ch.topic_wanted() else ""),
               "now playing " + {"off": "off", "track": "each track"}.get(s.get("chat_np"), f"every {s.get('chat_np_min')} min")
               + f", greet new listeners {'on' if s.get('chat_greet') else 'off'}"
               + f", !commands {'on' if s.get('chat_cmds', True) else 'off'}"]
        if ch.joined:
            out.append("in the room: " + (", ".join(n for n, _ in ch.members) or "-"))
        for _, t, kind, nick, text in list(ch.lines)[-lines:]:
            who = {"msg": f"<{nick}> ", "me": f"<{nick}> ", "auto": f"<{nick}> ", "action": f"* {nick} ",
                   "join": f"{nick} ", "part": f"{nick} "}.get(kind, "-- ")
            out.append(f"{time.strftime('%H:%M', time.localtime(t))} {who}{text}")
        return out

    def c_chat(self, a):
        import station_rrc as sr
        s, ch = self.s, self.radio.chat
        low = [w.lower() for w in a]
        if not a:
            return self.chat_state()
        k = low[0]
        if k in ("on", "off") and len(a) == 1:
            self.set(chat_on=k == "on")
            if k == "on" and not s.get("chat_room"):
                self.set(chat_room=ch.room)  # fixed now: a new station name keeps the room
            ch.apply()
            return f"RRC chat {k}" + ("" if sr.hub_hash(s["chat_hub"]) or k == "off" else ": set the hub (chat hub HASH)")
        if k == "hub" and len(a) == 2 and low[1] not in ("save", "forget"):
            h = sr.hub_hash(a[1])
            if not h:
                raise CtlError("chat hub HASH: the hub's rrc.hub address, 32 hex")
            self.set(chat_hub=h)
            ch.apply()
            return f"hub {h}"
        if k == "hubs" and len(a) == 1:
            return ch.hub_choices() or ["no hub saved or heard yet"]
        if k == "hub" and len(a) in (2, 3) and low[1] in ("save", "forget"):
            h = sr.hub_hash(a[2] if len(a) == 3 else s["chat_hub"])
            if not h:
                raise CtlError("chat hub save|forget [HASH]: no hub set, give its address")
            hubs = [x for x in s.get("chat_hubs") or [] if sr.hub_hash(x.get("hash") if isinstance(x, dict) else x) != h]
            if low[1] == "forget":
                if len(hubs) == len(s.get("chat_hubs") or []):
                    return f"hub {h} was not in the saved list"
                self.set(chat_hubs=hubs)
                return f"hub {h} taken out of the saved list"
            name = (ch.hub_name if ch.want and ch.want[0] == h else "") or ch.heard.get(h, {}).get("name", "")
            self.set(chat_hubs=[{"hash": h, "name": name}] + hubs)
            return f"hub {h} saved in the list" + (f" ({name})" if name else "")
        if k == "room" and len(a) >= 2:
            r = "" if low[1] == "default" else sr.norm_room(" ".join(a[1:]))
            self.set(chat_room=r)
            ch.apply()
            return f"room #{ch.room}"
        if k == "topic" and len(a) >= 2:
            self.set(chat_topic="" if low[1] == "default" and len(a) == 2 else " ".join(a[1:])[:200])
            ch.apply()
            return f"topic {ch.topic_wanted()}" + ("" if ch.owner or not ch.joined else " (not the station's room: not set)")
        if k == "lock" and len(a) == 2 and low[1] in ("on", "off"):
            self.set(chat_topic_lock=low[1] == "on")
            ch.apply()
            return f"topic lock {low[1]}"
        if k == "np" and len(a) == 2:
            if low[1] in ("off", "track"):
                self.set(chat_np=low[1])
            else:
                try:
                    m = max(sr.NP_MIN, int(low[1]))
                except ValueError:
                    raise CtlError("chat np off|track|MIN")
                self.set(chat_np="every", chat_np_min=m)
            return "now playing " + {"off": "off", "track": "each track"}.get(s["chat_np"], f"every {s['chat_np_min']} min")
        if k == "greet" and len(a) == 2 and low[1] in ("on", "off"):
            self.set(chat_greet=low[1] == "on")
            return f"greet new listeners {low[1]}"
        if k == "cmds" and len(a) == 2 and low[1] in ("on", "off"):
            self.set(chat_cmds=low[1] == "on")
            ch.apply()  # the topic says it
            return f"!commands in the room {low[1]}"
        if k == "say" and len(a) >= 2:
            if not ch.joined:
                raise CtlError("not in the room now: " + ch.status_text())
            threading.Thread(target=ch.say, args=(" ".join(a[1:]),), daemon=True).start()  # waits its gap: not in Tk
            return "sent"
        raise CtlError("chat | chat on|off | chat hub HASH | chat hubs | chat hub save|forget [HASH] | chat room NAME|default | "
                       "chat topic TEXT|default | chat lock on|off | chat np off|track|MIN | chat greet on|off | chat cmds on|off | chat say TEXT")

    def page_state(self):
        import station_page as sp
        pg, s = self.radio.page, self.s
        out = [f"NomadNet node {'on' if s['page_node'] else 'off'}: {pg.node_hash}"
               + (f", {pg.served} pages served" if pg.served else "")
               + (f"  ({pg.stamp_text()})" if s["page_node"] and pg.stamp_text() else ""),
               f"node name {pg.node_name()}" + ("" if s.get("page_name") else " (the station name)"),
               f"page file {'on' if s['page_file_on'] else 'off'}: {s['page_file'] or '(no path)'}"
               + (f" (error: {pg.file_error})" if pg.file_error else ""),
               f"page {'edited by hand' if s['page_custom'] else 'automatic'}, colors {s['page_colors']}, "
               f"stats {'on' if s['page_stats'] else 'off'}, most played {'on' if s.get('page_top') else 'off'}, "
               f"centred {'all' if s.get('page_center_all') else 'header and footer'}",
               f"announce every {pg.every_min} min" + (
                   f", last {time.strftime('%H:%M', time.localtime(self.radio.last_page_announce))}"
                   if self.radio.last_page_announce else ""),
               f"visits today {pg.visits.today}, total {pg.visits.total}",
               "about: " + ((s["page_about"] or "(empty)").replace("\n", " / ")[:120])]
        shown = [n for n, v in (s.get("page_ifaces") or {}).items() if v.get("show")]
        out.append("interfaces shown: " + (", ".join(shown) or "none"))
        if s["page_custom"] and sp.load_custom(self.radio.storage) is None:
            out.append("no page edited by hand yet: the automatic one is served")
        return out

    def c_page(self, a):
        import station_page as sp
        s = self.s
        low = [w.lower() for w in a]
        if not a:
            return self.page_state()
        k = low[0]
        if k in ("on", "off") and len(a) == 1:
            self.set(page_node=k == "on")
            self.radio.page.apply()
            if k == "on":
                return [f"NomadNet page on: node {self.radio.page.node_hash}",
                        "announced once its stamp is ready (first time only: a few minutes), page shows where it is"]
            return "NomadNet page off"
        if k == "file":
            if len(a) == 2 and low[1] in ("on", "off"):
                if low[1] == "on" and not s["page_file"]:
                    raise CtlError("no file set: page file PATH (from the station's terminal)")
                self.set(page_file_on=low[1] == "on")
                if low[1] == "on":
                    ok = self.radio.page.write_file()
                    return f"page file on: {s['page_file']}" + ("" if ok else f" (not written: {self.radio.page.file_error})")
                return "page file off"
            if len(a) >= 2:
                path = os.path.abspath(os.path.expanduser(" ".join(a[1:])))
                self.set(page_file=path)
                return f"page file {path}" + ("" if s["page_file_on"] else " (page file on to write it)")
            raise CtlError("page file on|off | page file PATH")
        if k == "name" and len(a) >= 2:
            name = " ".join(a[1:]).strip()
            self.set(page_name="" if name.lower() == "default" else name[:48])
            return f"node name {self.radio.page.node_name()} (sent with the next announce)"
        if k == "text":
            text = " ".join(a[1:])
            text = "" if text.lower() == "clear" else text.replace("\\n", "\n")[:2000]
            self.set(page_about=text)
            return "about text cleared" if not text else f"about text set ({len(text)} characters)"
        if k in ("colors", "colours") and len(a) == 2:
            name = {n.lower(): n for n in sp.PALETTES}.get(low[1])
            if not name:
                raise CtlError("colors: " + " ".join(sp.PALETTES))
            self.set(page_colors=name)
            return f"page colors {name}"
        if k == "stats" and len(a) == 2:
            self.set(page_stats=_onoff(a[1]))
            return f"page stats {'on' if s['page_stats'] else 'off'}"
        if k == "top" and len(a) == 2:
            self.set(page_top=_onoff(a[1]))
            return f"most played on the page {'on' if s['page_top'] else 'off'}" + \
                (" (with the station stats)" if s["page_top"] and not s["page_stats"] else "")
        if k == "chat" and len(a) == 2:
            self.set(page_chat=_onoff(a[1]))
            return f"RRC chat on the page {'on' if s['page_chat'] else 'off'}"
        if k in ("center", "centre") and len(a) == 2 and low[1] in ("all", "header"):
            self.set(page_center_all=low[1] == "all")
            return "page centred: " + ("all of it" if s["page_center_all"] else "header and footer only")
        if k == "announce" and len(a) == 2:
            try:
                m = int(a[1])
            except ValueError:
                raise CtlError(f"page announce MIN (min {sp.ANNOUNCE_MIN})")
            self.set(page_announce_min=sp.announce_min(m))
            return f"node announced every {s['page_announce_min']} min"
        if k in ("auto", "custom") and len(a) == 1:
            if k == "custom" and sp.load_custom(self.radio.storage) is None:
                raise CtlError("no page edited by hand yet (Edit page in the station window)")
            self.set(page_custom=k == "custom")
            return f"page {'edited by hand' if k == 'custom' else 'automatic'}"
        if k == "ifaces":
            have = sp.interfaces()
            if not have:
                return "no TCP or RNode interface in the RNS config"
            want = s.get("page_ifaces") or {}
            return [f"{'+' if (want.get(i['name']) or {}).get('show') else '-'} {i['name']}: {i['detail']}"
                    + (f"  address {want[i['name']].get('host')}" if (want.get(i['name']) or {}).get('host') else "")
                    for i in have] + ["+ = shown on the page"]
        if k == "iface" and len(a) >= 3:
            on = _onoff(a[-1]) if low[-1] in ("on", "off") else None
            host = None
            if on is None and len(a) >= 4 and low[-2] in ("on", "off"):
                on, host = _onoff(a[-2]), a[-1]
                name = " ".join(a[1:-2])
            elif on is not None:
                name = " ".join(a[1:-1])
            else:
                raise CtlError("page iface NAME on|off [ADDRESS]")
            names = {i["name"].lower(): i for i in sp.interfaces()}
            i = names.get(name.lower())
            if not i:
                raise CtlError(f"no interface {name}: page ifaces lists them")
            want = {n: dict(v) for n, v in (s.get("page_ifaces") or {}).items()}
            cur = want.setdefault(i["name"], {})
            cur["show"] = on
            if host is not None:
                cur["host"] = host
            self.set(page_ifaces=want)
            note = ""
            if on and i["kind"] == "TCP" and not cur.get("host"):
                note = " (not shown until it has its public address: page iface NAME on HOST[:PORT])"
            return f"{i['name']} {'shown' if on else 'hidden'}" + note
        if k == "show":
            return sp.render(self.radio, s)
        raise CtlError("page | page on|off | page file on|off|PATH | page text TEXT | page colors NAME | "
                       "page stats on|off | page top on|off | page chat on|off | page center all|header | page announce MIN | page auto|custom | page ifaces | page iface NAME on|off [ADDRESS] | page show")

    def c_version(self, a):
        import update_check
        import LXMF
        try:
            from importlib.metadata import version
            lxst = version("lxst")  # the package has no __version__
        except Exception:
            lxst = "?"
        out = [f"radio-lxst {rl.__version__}  (Python {sys.version.split()[0]}, RNS {RNS.__version__}, "
               f"LXMF {getattr(LXMF, '__version__', '?')}, LXST {lxst}, {sys.platform})"]
        last = update_check.LAST  # checked in the background every 12 h
        v = last.get("v")
        if not last:
            out.append("GitHub: not checked yet")
        elif v is None:
            out.append("GitHub: not reachable at the last check")
        elif update_check.newer(v, rl.__version__):
            out.append(f"GitHub: {v} is out, {update_check.REPO_URL}")
        else:
            out.append(f"GitHub: {v}, up to date")
        return out

    def c_log(self, a):
        n = int(_num(a[0], 1, LOG_KEEP, int)) if a else 30
        return list(self.log_lines)[-n:] or "log empty"

    def c_save(self, a):
        if len(a) != 1:
            raise CtlError("save FILE")
        path = os.path.abspath(os.path.expanduser(a[0]))
        try:
            self._write(path, self.s)
        except OSError as e:
            raise CtlError(f"not saved: {e}")
        return f"saved to {path}, start with --settings {path}"

    def c_admin(self, a):
        storage = self.radio.storage
        admins = set(sl.load_admins(storage))
        if a:
            if len(a) != 2 or a[0].lower() not in ("add", "remove", "del"):
                raise CtlError("admin | admin add HASH | admin remove HASH")
            h = a[1].strip("<>").lower()
            if len(h) != 32 or any(c not in "0123456789abcdef" for c in h):
                raise CtlError("HASH = the LXMF address, 32 hex characters (Sideband: My Identity, LXMF address)")
            if a[0].lower() == "add":
                if h in admins:
                    return f"{h} is already admin"
                admins.add(h)
            elif h not in admins:
                return f"{h} is not admin"
            else:
                admins.discard(h)
            try:
                sl.save_admins(storage, admins)
            except OSError as e:
                raise CtlError(f"not saved: {e}")
            if self.radio.lx:
                self.radio.lx.admins = set(admins)
                if self.radio.lxmf_on:
                    self.radio.lx.admin_notice(h, a[0].lower() == "add")
        out = [f"admin: {sl.who(bytes.fromhex(h))}" for h in sorted(admins)] or ["no admins"]
        if admins and not self.radio.lxmf_on:
            out.append("LXMF is off: lxmf on to take commands by message")
        return out

    def c_set_admin(self, a):
        if len(a) != 1:
            raise CtlError("set-admin HASH")
        return self.c_admin(["add", a[0]])

    def c_shutdown(self, a):
        def go():
            time.sleep(1.5)  # the reply reaches a remote asker first
            (self.shutdown_fn or self.stop_all.set)()
        threading.Thread(target=go, daemon=True).start()
        return "shutting down"

    def c_remote(self, a):
        if a:
            if len(a) != 2 or a[0].lower() != "shutdown":
                raise CtlError("remote | remote shutdown on|off")
            self.set(remote_shutdown=_onoff(a[1]))
        return ("remote control window: everything but terminal-only commands, folders from the folders list; "
                f"shutdown {'allowed' if self.s.get('remote_shutdown') else 'not allowed'}") + (self.saved_note() if a else "")

    def remember_folder(self, path):
        """Kept in the settings (newest first, 20 at most): a remote can go back to it."""
        path = os.path.abspath(path)
        old = [p for p in self.s.get("folders_known") or [] if isinstance(p, str)]
        if old[:1] != [path]:
            self.set(folders_known=([path] + [p for p in old if p != path])[:20])

    def known_folders(self):
        """The folder set, the ones used before, the ones with a saved playlist: what a remote may pick."""
        out = []
        cur = self.s.get("folder") or ""
        if cur and os.path.isdir(cur):
            out.append(os.path.abspath(cur))
            if os.path.abspath(cur) not in (self.s.get("folders_known") or []):
                self.remember_folder(cur)
        for p in self.s.get("folders_known") or []:
            if isinstance(p, str) and os.path.abspath(p) not in out and os.path.isdir(p):
                out.append(os.path.abspath(p))
        try:
            with open(os.path.join(self.storage, rl.PLAYLIST_FILE), encoding="utf-8") as f:
                saved = json.load(f).get("folders", {})
        except (OSError, ValueError, AttributeError):
            saved = {}
        for p in sorted(saved, key=lambda k: saved[k].get("t", 0) if isinstance(saved[k], dict) else 0, reverse=True):
            p = os.path.abspath(p)
            if p not in out and os.path.isdir(p):
                out.append(p)
        return out

    def known_folder(self, arg):
        """Path of N or of a path in known_folders(), None otherwise."""
        arg = arg.strip()
        known = self.known_folders()
        if arg.isdigit():
            return known[int(arg) - 1] if 1 <= int(arg) <= len(known) else None
        p = os.path.abspath(os.path.expanduser(arg)) if arg else ""
        return p if p in known else None

    def c_folders(self, a):
        known = self.known_folders()
        if not known:
            return "no folders yet: source folder PATH from the terminal"
        cur = os.path.abspath(self.s["folder"]) if self.s.get("folder") else ""
        src = self.radio.source
        air = os.path.abspath(src.folder) if self.radio.on_air and src is not None and getattr(src, "folder", None) else ""
        return [f"{i:>2}  {p}" + ("  (on air)" if p == air else "  (set)" if p == cur else "")
                for i, p in enumerate(known, 1)]

    # source
    def c_source(self, a):
        if not a:
            return self._source_set() + ("  (on air: " + rl.source_label(self.radio.source) + ")"
                                         if self.radio.on_air and self.radio.source else "")
        kind, rest = a[0].lower(), " ".join(a[1:]).strip()
        if not rest:
            raise CtlError("source url URL | source folder PATH | source input DEVICE")
        if kind == "url":
            self.set(mode="url", url=rest)
        elif kind == "folder":
            path = self.known_folder(rest) if rest.isdigit() else os.path.abspath(os.path.expanduser(rest))
            if path is None:
                raise CtlError(f"no folder {rest}: folders lists them")
            if self.s.get("folder") and os.path.isdir(self.s["folder"]):
                self.remember_folder(self.s["folder"])
            self.remember_folder(path)
            if not os.path.isdir(path):
                raise CtlError(f"folder not found: {path}")
            self.set(mode="folder", folder=path)
            self.playlist_for(path)
        elif kind in ("input", "line"):
            self.set(mode="line", input_device=rest)
        else:
            raise CtlError("source url URL | source folder PATH | source input DEVICE")
        what = "switch to put it on air now" if self.radio.on_air else "onair to start"
        return f"source set: {self._source_set()} ({what})" + self.saved_note()

    def c_inputs(self, a):
        return rl.list_inputs() or "no input devices found"

    def c_switch(self, a):
        return self.switch()

    def c_next(self, a):
        src = self.radio.source
        if not (self.radio.on_air and src is not None and src.folder):
            raise CtlError("next works with a folder on air")
        src.skip()
        return "next track"

    def c_seek(self, a):
        src = self.radio.source
        if not (self.radio.on_air and src is not None and src.folder and hasattr(src, "seek")):
            raise CtlError("seek works with a folder on air")
        if len(a) != 1:
            raise CtlError("seek M:SS")
        t = _secs(a[0])
        src.seek(t)
        return f"seek to {_mmss(t)} (see the log if a mix is playing)"

    # folder options
    def _folder_set(self, **kv):
        self.set(**kv)
        self.apply_folder_opts()
        return "folder  " + self._folder_opts_text() + self.saved_note()

    def c_shuffle(self, a):
        return self._folder_set(shuffle=_onoff(a[0] if a else ""))

    def _secs_opt(self, a, on_key, s_key):
        if not a:
            raise CtlError("on, off or seconds (1-30)")
        if a[0].replace(".", "").isdigit():
            return self._folder_set(**{on_key: True, s_key: int(_num(a[0], 1, 30))})
        return self._folder_set(**{on_key: _onoff(a[0])})

    def c_fade(self, a):
        return self._secs_opt(a, "fade_on", "fade_s")

    def c_mix(self, a):
        return self._secs_opt(a, "mix_on", "mix_s")

    def c_trim(self, a):
        return self._folder_set(trim_silence=_onoff(a[0] if a else ""))

    def _jingles_text(self):
        s, jg = self.s, self.jingles
        n = len(jg.files())
        d = jg.folder()
        head = (f"on, every {jg.every()} tracks or {jg.minutes()} min on a stream, {jg.order()}" if s.get("jingle_on") else "off") + \
            f", {'shown' if s.get('jingle_show', True) else 'hidden'} in the playlist"
        where = (f"{d} ({n} file{'' if n == 1 else 's'})" if d and os.path.isdir(d) else
                 f"{d} (not found)" if d else "no folder set")
        nxt = jg.upcoming(1) if s.get("jingle_on") and n else []
        left = max(0, jg.every() - jg.count)
        pl = self.playlist() if jg.listed() else None
        if pl is not None:
            hit = jg.next_listed(pl)
            nxt, left = ([hit[0]], hit[1]) if hit else ([], 0)
        return f"{head}  folder {where}" + (f"  next: {jg.name(nxt[0])} after {left} track{'' if left == 1 else 's'}"
                                            if nxt else "")

    def c_jingles(self, a):
        usage = "jingles on|off | every N (1-99) | folder PATH | order name|random | show on|off | remove N | add N | minutes N"
        if not a:
            return "jingles  " + self._jingles_text()
        k, rest = a[0].lower(), " ".join(a[1:]).strip()
        if k in ("on", "off") and len(a) == 1:
            if k == "on" and not self.jingles.files():
                raise CtlError("no audio files in the jingle folder: jingles folder PATH first")
            if k == "on" and not self.s.get("jingle_on"):
                self.jingles.reset()
            self.set(jingle_on=k == "on")
        elif k == "every" and rest.isdigit():
            self.set(jingle_every=int(_num(rest, 1, 99)))
        elif k == "folder" and rest:
            path = os.path.abspath(os.path.expanduser(rest))
            if not os.path.isdir(path):
                raise CtlError(f"folder not found: {path}")
            self.set(jingle_folder=path)
        elif k in ("minutes", "min") and rest.isdigit():
            self.set(jingle_min=int(_num(rest, 1, 240)))
        elif k == "order" and rest.lower() in rl.JINGLE_ORDERS:
            self.set(jingle_order=rest.lower())
        elif k == "show" and rest:
            self.set(jingle_show=_onoff(rest))
        elif k == "remove" and rest.isdigit():
            pl = self._pl()
            n = int(rest)
            if n > len(pl.items()):
                raise CtlError(f"no track {n}: the list has {len(pl.items())}")
            src = self.radio.source if self.radio.on_air else None
            err = self.jingles.remove_at(pl, n - 1, src)
            if err:
                raise CtlError(err)
            return f"removed the jingle after track {n}" if n else "removed the jingle before the first track"
        elif k == "add" and rest.isdigit():
            pl, n = self._pl(), int(rest)
            items = pl.items()
            if not 1 <= n <= len(items):
                raise CtlError(f"no track {n} (1..{len(items)})")
            f = self.jingles.random_new(items)
            if not f:
                raise CtlError("no audio files in the jingle folder: jingles folder PATH first")
            at = pl.insert_after(f, items[n - 1])
            return f"jingle {self.jingles.name(f)} added at {at}, after {pl.rel(items[n - 1])}"
        else:
            raise CtlError(usage)
        self.jingles.version += 1
        return "jingles  " + self._jingles_text() + self.saved_note()

    c_jingle = c_jingles

    def c_beatmix(self, a):
        if not a:
            raise CtlError(f"beatmix on|off|BEATS {BEAT_CHOICES}")
        if a[0].isdigit():
            n = int(a[0])
            if n not in BEAT_CHOICES:
                raise CtlError(f"beats: one of {BEAT_CHOICES}")
            return self._folder_set(beat_on=True, beat_n=n)
        return self._folder_set(beat_on=_onoff(a[0]))

    def c_loop(self, a):
        if len(a) == 2 and a[0] in ("out", "in"):
            return self._folder_set(**{"loop_" + a[0]: _onoff(a[1])})
        if len(a) == 2 and a[0] in ("beats", "times"):
            ok = rl.LOOP_CHOICES if a[0] == "beats" else rl.LOOP_TIMES
            if not a[1].isdigit() or int(a[1]) not in ok:
                raise CtlError(f"loop {a[0]}: one of {ok}")
            return self._folder_set(**{"loop_n" if a[0] == "beats" else "loop_times": int(a[1])})
        raise CtlError("loop out on|off | loop in on|off | loop beats 4|8|16 | loop times 4|8|16")

    # playlist
    def _pl(self):
        pl = self.playlist()
        if pl is None:
            raise CtlError("no folder: source folder PATH first")
        return pl

    def _tracks(self, pl, a, one=False):
        """Numbers (1-based), ranges 3-7, lists 2,5 or part of a name -> paths."""
        items = pl.items()
        if not a:
            raise CtlError("which track? a number from list, or part of its name")
        out = []
        text = " ".join(a)
        tokens = text.replace(",", " ").split()
        ranges = []
        for t in tokens:
            lo, _, hi = t.partition("-")
            if not (lo.isdigit() and (hi.isdigit() or (not hi and "-" not in t))):
                ranges = None
                break
            ranges.append((t, int(lo), int(hi or lo)))
        if ranges:
            for t, lo, hi in ranges:
                if not (1 <= lo <= hi <= len(items)):
                    raise CtlError(f"no track {t} (1..{len(items)})")
                out += items[lo - 1:hi]
        else:
            low = text.lower()
            out = [p for p in items if low in pl.rel(p).lower()]
            if not out:
                raise CtlError(f"no track with '{text}' in the name")
            if one and len(out) > 1:
                raise CtlError(f"{len(out)} tracks match '{text}', use the number:\n" +
                               "\n".join(self._row(pl, p, items.index(p) + 1) for p in out[:20]))
        if one and len(out) != 1:
            raise CtlError("one track only")
        return out

    def _row(self, pl, p, n):
        src = self.radio.shown_source
        air = getattr(src, "now_path", None) if self.radio.on_air else None
        mixing = set(src.mixing_paths()) if air and hasattr(src, "mixing_paths") else set()
        mark = "~" if p in mixing else ">" if p == air else "*" if pl.played(p)[0] else " "
        r = self.bpm.get(p) or {}
        dur = _mmss(r["dur"]) if r.get("dur") else ""
        b = f"{r['bpm']:.1f}" if r.get("bpm") else ""
        return f"{n:>4} {mark} {'♪ ' if self.jingles.is_jingle(p) else ''}{pl.rel(p)}" + (f"  [{dur}" + (f" {b} BPM" if b else "") + "]" if dur or b else "")

    def c_list(self, a):
        pl = self._pl()
        live = getattr(self.radio.source, "playlist", None) is pl and self.radio.on_air
        self.jingles.plan(pl, live=live)
        items = pl.items()
        start = int(_num(a[0], 1, max(1, len(items)), int)) if a else 1
        count = int(_num(a[1], 1, 100000, int)) if len(a) > 1 else len(items)
        on = "on air" if getattr(self.radio.source, "playlist", None) is pl and self.radio.on_air else "not on air"
        out = [f"{len(items)} tracks in {pl.folder} ({on})" if pl.scanned else "scanning..."]
        out += [self._row(pl, p, i + 1) for i, p in enumerate(items) if start - 1 <= i < start - 1 + count]
        return out

    def c_find(self, a):
        pl = self._pl()
        items = pl.items()
        low = " ".join(a).lower()
        hits = [self._row(pl, p, i + 1) for i, p in enumerate(items) if low in pl.rel(p).lower()]
        return hits or f"no track with '{low}' in the name"

    def c_play(self, a):
        pl = self._pl()
        path = self._tracks(pl, a, one=True)[0]
        r = self.radio
        if r.on_air and not getattr(r.source, "folder", None):
            raise CtlError("on air with a stream or line input: source folder PATH, then switch")
        pl.play_now(path)
        if r.on_air and getattr(r.source, "playlist", None) is pl:
            r.source.skip()
            return f"playing now: {pl.rel(path)}"
        if r.on_air:
            raise CtlError("that folder is not on air: switch first")
        self.set(mode="folder", folder=pl.folder)
        return f"{self.go_on_air()}, starting with {pl.rel(path)}"

    def c_queue(self, a):
        pl = self._pl()
        paths = self._tracks(pl, a)
        pl.play_next(paths)
        return f"next: {pl.rel(paths[0])}" + (f" (+{len(paths) - 1})" if len(paths) > 1 else "")

    def c_remove(self, a):
        pl = self._pl()
        paths = self._tracks(pl, a)
        pl.remove(paths)
        return f"removed from the list: {pl.rel(paths[0])}" + (f" (+{len(paths) - 1})" if len(paths) > 1 else "") + \
            " (files stay on disk)"

    def c_clear(self, a):
        pl = self._pl()
        if a != ["yes"]:
            raise CtlError(f"empties the list of {len(pl.items())} tracks (files stay on disk): clear yes")
        n = len(pl.items())
        pl.clear()
        return f"list cleared: {n} track(s) out, add {pl.folder} brings the folder back"

    def c_move(self, a):
        pl = self._pl()
        if len(a) >= 3 and a[-2] == "to":
            path = self._tracks(pl, a[:-2], one=True)[0]
            items = pl.items()
            pos = int(_num(a[-1], 1, len(items), int))
            rest = [p for p in items if p != path]
            pl.set_order(rest[:pos - 1] + [path] + rest[pos - 1:])
            return f"{pl.rel(path)} now at {pos}"
        steps = 1
        if len(a) >= 3 and a[-1].isdigit() and a[-2] in ("up", "down"):
            steps, a = int(a[-1]), a[:-1]
        if len(a) < 2 or a[-1] not in ("up", "down"):
            raise CtlError("move TRACKS up|down [N] | move TRACK to POS")
        paths = self._tracks(pl, a[:-1])
        for _ in range(min(steps, len(pl.items()))):
            pl.move(paths, -1 if a[-1] == "up" else 1)
        items = pl.items()
        return f"{pl.rel(paths[0])} now at {items.index(paths[0]) + 1}"

    def c_add(self, a):
        pl = self._pl()
        path = os.path.abspath(os.path.expanduser(" ".join(a).strip()))
        if not a or not os.path.exists(path):
            raise CtlError(f"not found: {path}")
        n0 = len(pl.items())
        pl.add([path])
        self.want_bpm()
        return f"added {path}: {len(pl.items()) - n0} track(s) more"

    def c_import(self, a):
        pl = self._pl()
        rl = sys.modules[type(pl).__module__]  # radio_lxst, also when it runs as __main__
        path = os.path.abspath(os.path.expanduser(" ".join(a).strip()))
        if not a or not os.path.isfile(path):
            raise CtlError(f"import PLAYLIST_FILE ({' '.join(rl.PLAYLIST_EXTS)}), not found: {path}")
        try:
            files, skipped = rl.read_playlist(path)
        except OSError as e:
            raise CtlError(f"can't read {path}: {e}")
        if files:
            pl.add(files)
            self.want_bpm()
        return "imported " + rl.playlist_report(os.path.basename(path), files, skipped)

    def c_added(self, a):
        pl = self._pl()
        with pl.lock:
            pl._load_lists()
            extra = list(pl.extra)
        if not extra:
            return "nothing added from outside the folder"
        return [f"{i + 1:>3}  {p}" + ("" if os.path.exists(p) else "  (missing now)") for i, p in enumerate(extra)]

    def c_unadd(self, a):
        pl = self._pl()
        with pl.lock:
            pl._load_lists()
            extra = list(pl.extra)
        arg = " ".join(a).strip()
        if arg.isdigit() and 1 <= int(arg) <= len(extra):
            path = extra[int(arg) - 1]
        else:
            path = os.path.abspath(os.path.expanduser(arg)) if arg else ""
            if path not in extra:
                raise CtlError("unadd N|PATH, N from added")
        n0 = len(pl.items())
        pl.remove_added(path)
        return f"forgot {path}: {n0 - len(pl.items())} track(s) less (files stay on disk)"

    def c_unplayed(self, a):
        pl = self._pl()
        paths = self._tracks(pl, a)
        pl.set_unplayed(paths)
        return f"{len(paths)} track(s) marked not played"

    def c_reshuffle(self, a):
        self._pl().shuffle_now()
        return "list shuffled"

    def c_sort(self, a):
        pl = self._pl()
        if not a or a[0] not in SORTS:
            raise CtlError("sort KEY [desc], KEY: " + " ".join(SORTS))
        key, rev = a[0], len(a) > 1 and a[1] in ("desc", "reverse", "z-a")
        if key == "random":
            pl.shuffle_now()
            return "list shuffled"
        cache = self.bpm
        keys = {"name": None,
                "bpm": lambda p: (cache.get(p) or {}).get("bpm"),
                "len": lambda p: (cache.get(p) or {}).get("dur") or None,
                "plays": lambda p: pl.plays.get(p, 0),
                "fresh": lambda p: int(pl.played(p)[0]),
                "last": lambda p: pl.last_played.get(p, 0)}
        pl.sort_now(key=keys[key], reverse=rev)
        return f"sorted by {SORTS[key]}" + (" (reverse)" if rev else "")

    def c_bpm(self, a):
        pl = self._pl()
        paths = self._tracks(pl, a)
        self.bpm.want(paths, force=True)
        return f"BPM: analysing {len(paths)} track(s) again"

    def c_confirm(self, a):
        if not a:
            return f"confirm {'on' if self.s.get('confirm_play') else 'off'}"
        self.set(confirm_play=_onoff(a[0]))
        return f"confirm {'on' if self.s['confirm_play'] else 'off'}" + self.saved_note()

    def c_rescan(self, a):
        pl = self._pl()
        n0 = len(pl.items())
        pl.rescan()
        self.want_bpm()
        return f"{len(pl.items())} tracks ({len(pl.items()) - n0:+d})"

    # output
    def c_volume(self, a):
        if not a:
            return f"volume {self.radio.gain_db:+.1f} dB"
        g = round(_num(a[0], -24, 12) * 2) / 2
        self.set(gain_db=g)
        self.apply_output()
        return f"volume {g:+.1f} dB" + self.saved_note()

    def c_limiter(self, a):
        self.set(limiter_on=_onoff(a[0] if a else ""))
        self.apply_output()
        return f"limiter {'on' if self.s['limiter_on'] else 'off'}" + self.saved_note()

    def c_ceiling(self, a):
        c = _num(a[0] if a else "", -12, 0)
        self.set(limiter_ceiling_db=c)
        self.apply_output()
        return f"limiter ceiling {c:.1f} dB" + self.saved_note()

    def c_normalize(self, a):
        if not a:
            raise CtlError(f"normalize on|off|LUFS ({rl.NORM_LUFS[0]}..{rl.NORM_LUFS[1]})")
        if a[0].lstrip("-").isdigit():
            self.set(norm_on=True, norm_lufs=int(_num(a[0], rl.NORM_LUFS[0], rl.NORM_LUFS[1], int)))
        else:
            self.set(norm_on=_onoff(a[0]))
        self.apply_output()
        self.want_bpm()
        return ("normalize " + (f"{self.s['norm_lufs']} LUFS" if self.s["norm_on"] else "off")
                + " (from the next track)" + self.saved_note())

    def _master_set(self, a):
        """master set KEY VALUE: one master setting by name, VALUE as JSON of the same type as its default."""
        if len(a) < 2 or a[0] not in mastering.DEFAULTS:
            raise CtlError("master set KEY VALUE, KEY: " + " ".join(mastering.DEFAULTS))
        key, ref = a[0], mastering.DEFAULTS[a[0]]
        try:
            val = json.loads(" ".join(a[1:]))
        except ValueError:
            raise CtlError("master set KEY VALUE: VALUE as JSON (true, 3.5, \"Gentle\", [0, 1, 2])")
        num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
        ok = (isinstance(ref, bool) and isinstance(val, bool)) or (num(ref) and num(val)) or \
            (isinstance(ref, str) and isinstance(val, str) and len(val) <= 40) or \
            (isinstance(ref, list) and isinstance(val, list) and len(val) == len(ref) and all(num(x) for x in val))
        if not ok:
            raise CtlError(f"master set {key}: wrong type, like {json.dumps(ref)}")
        self.set(**{key: int(round(val)) if isinstance(ref, int) and not isinstance(ref, bool) else val})
        self.apply_output()
        return f"master {key} {json.dumps(self.s[key])}" + self.saved_note()

    def c_master(self, a):
        s = self.s
        if a and a[0].lower() == "presets":
            return [f"{n:18} {d}" for n, (d, _) in mastering.CHAIN_PRESETS.items()]
        if a and a[0].lower() in ("on", "off"):
            self.set(master_on=_onoff(a[0]))
            self.apply_output()
            return self.master_lines() + ([self.saved_note().strip()] if self.saved_note() else [])
        if a and a[0].lower() == "set":
            return self._master_set(a[1:])
        if a and a[0].lower() == "preset":
            name = " ".join(a[1:]).lower()
            hit = next((n for n in mastering.CHAIN_PRESETS if n.lower() == name), None)
            if hit is None:
                raise CtlError("presets: " + ", ".join(mastering.CHAIN_PRESETS))
            self.set(**mastering.preset_settings(hit))
            self.apply_output()
            return self.master_lines() + ([self.saved_note().strip()] if self.saved_note() else [])
        if a:
            self.set(master_preset="Custom")  # any single change: no longer the preset
            what, rest = a[0].lower(), a[1:]
            if what in ("lowcut", "highcut"):
                self.set(**{"master_low_cut" if what == "lowcut" else "master_high_cut": _onoff(rest[0] if rest else "")})
            elif what == "eq":
                self.set(**self._master_eq(rest))
            elif what in ("leveler", "agc"):
                self.set(**self._master_agc(rest))
            elif what == "comp":
                self.set(**self._master_comp(rest))
            elif what == "mono":
                if rest and rest[0].isdigit():
                    self.set(master_mono_bass=True, master_mono_hz=int(_num(rest[0], *mastering.MONO_HZ, int)))
                else:
                    self.set(master_mono_bass=_onoff(rest[0] if rest else ""))
            elif what == "width":
                self.set(master_width=int(_num(rest[0] if rest else "", 0, 200, int)))
            elif what == "deess":
                if rest and rest[0].lstrip("-").isdigit():
                    self.set(master_deess_on=True, master_deess_thr=int(_num(rest[0], -50, -10, int)))
                else:
                    self.set(master_deess_on=_onoff(rest[0] if rest else ""))
            elif what == "mb":
                self.set(**self._master_mb(rest))
            elif what == "sat":
                if rest and rest[0].isdigit():
                    self.set(master_sat_on=True, master_sat_drive=int(_num(rest[0], 0, 100, int)))
                else:
                    self.set(master_sat_on=_onoff(rest[0] if rest else ""))
            else:
                raise CtlError("master lowcut|highcut|mono|width|eq|leveler|deess|comp|mb|sat ... (help lists them)")
            self.apply_output()
        return self.master_lines() + ([self.saved_note().strip()] if a and self.saved_note() else [])

    def _master_eq(self, a):
        if not a:
            raise CtlError("master eq on|off|PRESET|7 gains")
        if len(a) == 1 and a[0].lower() in ("on", "off"):
            return {"master_eq_on": _onoff(a[0])}
        name = " ".join(a).lower()
        for k, g in mastering.EQ_PRESETS.items():
            if k.lower() == name:
                return {"master_eq_on": True, "master_eq": k, "master_eq_gains": list(g)}
        if len(a) == len(mastering.EQ_BANDS):
            r = mastering.EQ_RANGE
            return {"master_eq_on": True, "master_eq": "Custom", "master_eq_gains": [_num(v, -r, r) for v in a]}
        raise CtlError("presets: " + ", ".join(mastering.EQ_PRESETS) + f" or {len(mastering.EQ_BANDS)} gains in dB")

    def _master_agc(self, a):
        if not a:
            raise CtlError("master leveler on|off|target LUFS|range DB|speed slow|medium|fast")
        if a[0].lower() in ("on", "off"):
            return {"master_agc_on": _onoff(a[0])}
        kv, i = {}, 0
        while i < len(a):
            k = a[i].lower()
            v = a[i + 1] if i + 1 < len(a) else ""
            if k == "target":
                kv["master_agc_target"] = int(_num(v, -24, -8, int))
            elif k == "range":
                kv["master_agc_range"] = int(_num(v, 1, 18, int))
            elif k == "speed":
                if v.lower() not in mastering.AGC_SPEEDS:
                    raise CtlError("speed slow|medium|fast")
                kv["master_agc_speed"] = v.lower()
            else:
                raise CtlError(f"not a leveler setting: {a[i]}")
            i += 2
        return kv

    def _master_mb(self, a):
        if not a:
            raise CtlError("master mb PRESET | master mb low|mid|high thr DB ratio N gain DB")
        for k, bands in mastering.MB_PRESETS.items():
            if k.lower() == a[0].lower() and len(a) == 1:
                return {"master_comp_on": True, "master_comp_bands": 3, "master_mb": k,
                        "master_mb_thr": [float(b[0]) for b in bands], "master_mb_ratio": [b[1] for b in bands],
                        "master_mb_gain": [float(b[2]) for b in bands]}
        names = [n.lower() for n in mastering.MB_NAMES]
        if a[0].lower() not in names:
            raise CtlError("presets: " + ", ".join(mastering.MB_PRESETS) + "; or low|mid|high thr DB ratio N gain DB")
        b = names.index(a[0].lower())
        keys = {"thr": ("master_mb_thr", -48, 0), "threshold": ("master_mb_thr", -48, 0),
                "ratio": ("master_mb_ratio", 1, 20), "gain": ("master_mb_gain", -6, 18)}
        kv, i = {"master_comp_on": True, "master_comp_bands": 3, "master_mb": "Custom"}, 1
        while i < len(a):
            k = keys.get(a[i].lower())
            if not k:
                raise CtlError("band settings: thr ratio gain")
            vals = list(kv.get(k[0]) or self.s[k[0]])
            vals[b] = round(_num(a[i + 1] if i + 1 < len(a) else "", k[1], k[2]), 1)
            kv[k[0]] = vals
            i += 2
        return kv

    def _master_comp(self, a):
        if not a:
            raise CtlError("master comp on|off|PRESET|bands 1|3|thr DB ratio N attack MS release MS makeup DB")
        if len(a) == 1 and a[0].lower() in ("on", "off"):
            return {"master_comp_on": _onoff(a[0])}
        if a[0].lower() == "bands":
            if (a[1:] or [""])[0] not in ("1", "3"):
                raise CtlError("master comp bands 1|3")
            return {"master_comp_on": True, "master_comp_bands": int(a[1])}
        for k, (thr, ratio, att, rel, mk) in mastering.COMP_PRESETS.items():
            if k.lower() == a[0].lower() and len(a) == 1:
                return {"master_comp_on": True, "master_comp_bands": 1, "master_comp": k, "master_comp_thr": float(thr), "master_comp_ratio": ratio,
                        "master_comp_attack": att, "master_comp_release": rel, "master_comp_makeup": float(mk)}
        keys = {"thr": ("master_comp_thr", -48, 0), "threshold": ("master_comp_thr", -48, 0),
                "ratio": ("master_comp_ratio", 1, 20), "attack": ("master_comp_attack", 0.5, 200),
                "release": ("master_comp_release", 10, 2000), "makeup": ("master_comp_makeup", -6, 18)}
        kv, i = {"master_comp_on": True, "master_comp": "Custom"}, 0
        while i < len(a):
            k = keys.get(a[i].lower())
            if not k:
                raise CtlError("presets: " + ", ".join(mastering.COMP_PRESETS) + "; or thr ratio attack release makeup")
            kv[k[0]] = round(_num(a[i + 1] if i + 1 < len(a) else "", k[1], k[2]), 1)
            i += 2
        return kv

    def master_lines(self):
        s, r = self.s, self.radio
        st = r.master.state() if r and r.on_air else {}
        onoff = lambda v: "on" if v else "off"
        head = f"master DSP {onoff(s['master_on'])}   preset {s['master_preset']}"
        if not s["master_on"]:
            return [head + "   (limiter and normalize still work)"]
        gains = " ".join(f"{g:+g}" for g in s["master_eq_gains"])
        out = [head, f"low cut {onoff(s['master_low_cut'])} ({mastering.LOW_CUT_HZ} Hz)   "
               f"high cut {onoff(s['master_high_cut'])} ({mastering.HIGH_CUT_HZ // 1000} kHz)   "
               f"mono bass {onoff(s['master_mono_bass'])} ({s['master_mono_hz']} Hz)   width {s['master_width']}%",
               f"eq {onoff(s['master_eq_on'])}  {s['master_eq']}  [{gains}] dB",
               f"leveler {onoff(s['master_agc_on'])}  target {s['master_agc_target']} LUFS  range +-{s['master_agc_range']} dB  "
               f"speed {s['master_agc_speed']}" + (f"  (now {st['agc_db']:+.1f} dB)" if st.get("agc_db") is not None else ""),
               f"comp {onoff(s['master_comp_on'])}  {s['master_comp']}  thr {s['master_comp_thr']:g} dB  ratio {s['master_comp_ratio']:g}  "
               f"attack {s['master_comp_attack']:g} ms  release {s['master_comp_release']:g} ms  makeup {s['master_comp_makeup']:+g} dB"
               + (f"  (now -{st['comp_db']:.1f} dB)" if st.get("comp_db") is not None else "")
               + ("  [1 band]" if int(s["master_comp_bands"]) != 3 else "  [3 bands]"),
               f"3 bands  {s['master_mb']}  " + "  ".join(
                   f"{n.lower()} {t:g}/{r:g}:1/{g:+g}" for n, t, r, g in
                   zip(mastering.MB_NAMES, s["master_mb_thr"], s["master_mb_ratio"], s["master_mb_gain"]))
               + "  (thr/ratio/gain)" + (("  (now " + " ".join(f"-{v:.1f}" for v in st["mb_db"]) + " dB)")
                                         if st.get("mb_db") else ""),
               f"de-esser {onoff(s['master_deess_on'])}  threshold {s['master_deess_thr']} dB"
               + (f"  (now -{st['deess_db']:.1f} dB)" if (st.get("deess_db") or 0) >= 0.05 else ""),
               f"saturator {onoff(s['master_sat_on'])}  drive {s['master_sat_drive']}"]
        if st:
            out.append(f"master out costs {st['ms']:.1f} ms a frame")
        return out

    def c_name(self, a):
        name = " ".join(a).strip()
        if not name:
            return self.radio.name
        self.set(name=name)
        self.apply_output()
        return f"name {name}" + (" (on air: from the next onair)" if self.radio.on_air else "") + self.saved_note()

    def c_show(self, a):
        show = show_clean(" ".join(a))
        if not a:
            return f"show {self.radio.show_name}" if self.radio.show_name else "show off (no transmission name)"
        if show.lower() in ("off", "none", "clear"):
            show = ""
        self.set(show_name=show)
        self.apply_output()
        return (f"show {show}" if show else "show off") + self.saved_note()

    c_transmission = c_show

    def c_schedule(self, a):
        sc = self.schedule
        if not a:
            with sc.lock:
                rows = [f"{i}) {sc.label(e)}  {e['path']}" for i, e in enumerate(sc.entries, 1)]
            return "\n".join([sc.status()] + (rows or ["(empty: schedule add ...)"]))
        what = a[0].lower()
        if what == "add":
            if len(a) < 5:
                raise CtlError("schedule add DAYS HH:MM END PATH [SHOW NAME]")
            if not sched.show_paths(a[4]):
                raise CtlError(f"no audio file in {a[4]}: a file, or a folder with tracks")
            try:
                e = sc.put({"days": a[1], "start": a[2], "end": "" if a[3].lower() == "end" else a[3],
                            "path": a[4], "show": " ".join(a[5:])})
            except ValueError as ex:
                raise CtlError(str(ex))
            return f"scheduled: {sc.label(e)}"
        if what == "stop":
            return sc.end_show("by command")
        if len(a) < 2:
            raise CtlError(f"schedule {what} N")
        e = sc.find(" ".join(a[1:]))
        if e is None:
            raise CtlError(f"no show {' '.join(a[1:])} (schedule lists them)")
        if what == "remove":
            sc.remove(e["id"])
            return f"removed: {sc.label(e)}"
        if what in ("on", "off"):
            sc.set_on(e["id"], what == "on")
            return sc.label(e)
        if what == "now":
            return sc.start_show(e, "by command")
        raise CtlError("schedule add|remove|on|off|now|stop")

    def c_hide(self, a):
        if not a:
            return f"hide {'on' if self.radio.hide_titles else 'off'}"
        on = a[0].lower() in ("on", "yes", "1", "true")
        self.set(hide_titles=on)
        self.apply_output()
        warn = " - no show name: listeners see no title (set one with: show NAME)" \
            if on and not self.radio.show_name else ""
        return f"hide {'on' if on else 'off'}{warn}" + self.saved_note()

    def c_slots(self, a):
        n = int(_num(a[0] if a else "", 0, 99, int))
        self.set(slots=n)
        self.apply_output()
        return (f"{n} listener slots" if n else "no listener limit") + self.saved_note()

    def c_quality(self, a):
        q = (a[0] if a else "").lower()
        if q not in ("steady", "high"):
            raise CtlError("quality steady (120 ms, up to 28 kbit/s) | high (60 ms, up to 56 kbit/s)")
        self.set(frame_ms=120 if q == "steady" else 60)
        self.apply_output()
        return f"quality {q}" + self.saved_note()

    def c_phone60(self, a):
        self.set(phone_60=_onoff(a[0] if a else ""))
        self.apply_output()
        return f"phones always get 60 ms packets: {'on' if self.s['phone_60'] else 'off'}" + self.saved_note()

    def c_autostart(self, a):
        self.set(auto_start=_onoff(a[0] if a else ""))
        return f"GUI goes on air at start: {'on' if self.s['auto_start'] else 'off'}" + self.saved_note()

    def c_lxmf(self, a):
        if len(a) == 2 and a[0] == "admin":
            self.set(lxmf_admin=_onoff(a[1]))
            self.apply_output()
            return f"LXMF admin commands {'on' if self.s['lxmf_admin'] else 'off'}" + self.saved_note()
        if len(a) == 2 and a[0] == "every":
            h = int(_num(a[1], rl.LXMF_MIN_EVERY_H, 168, int))
            self.set(lxmf_every_h=h)
            self.apply_output()
            return f"LXMF address announced every {h} h" + self.saved_note()
        self.set(lxmf_on=_onoff(a[0] if a else ""))
        self.apply_output()
        return f"LXMF {'on' if self.s['lxmf_on'] else 'off'}" + self.saved_note()

    def c_monitor(self, a):
        r = self.radio
        if len(a) >= 2 and a[0] == "device":
            dev = " ".join(a[1:]).strip()
            self.set(monitor_device="" if dev.lower() == "default" else dev)
            if r.monitor:
                self._monitor(False)
                self._monitor(True)
            return f"monitor device {self.s['monitor_device'] or 'default'}" + self.saved_note()
        on = _onoff(a[0] if a else "")
        return self._monitor(on)

    def _monitor(self, on):
        r = self.radio
        if not on:
            if r.monitor:
                r.monitor.stop()
                r.monitor = None
            return "monitor off"
        if r.monitor:
            return "monitor already on"
        import radio_client as rc
        dev = self.s["monitor_device"]
        src = r.source
        if isinstance(src, rl.LineSource) and src.device.startswith("Loopback: "):
            if src.device[len("Loopback: "):] == (dev or rl.default_output_name()):
                raise CtlError("not started: it would play into the device the input records (feedback)")
        mon = rc.monitor_player(dev or None)
        mon.start()
        r.monitor = mon
        return f"monitor on: {dev or 'default output'}"

    def c_outputs(self, a):
        import radio_client as rc
        return rc.list_devices() or "no output devices found"

    # replies
    def c_replies(self, a):
        saved = sl.load_replies(self.radio.storage)
        return [f"{'+' if k in saved else ' '} {k:<20} {label}" for k, label in sl.ALL_LABELS] + \
               ["placeholders: " + " ".join("{" + p + "}" for p in sl.PLACEHOLDERS),
                "rrc_ keys (room lines): " + " ".join("{" + p + "}" for p in sl.RRC_PLACEHOLDERS)]

    def c_reply(self, a):
        keys = [k for k, _ in sl.ALL_LABELS]
        if not a or a[0] not in keys:
            raise CtlError("reply KEY [TEXT|default], KEY: " + " ".join(keys))
        key = a[0]
        saved = sl.load_replies(self.radio.storage)
        if len(a) == 1:
            return saved.get(key, sl.DEFAULT_REPLIES[key]).replace("\n", "\\n")
        text = " ".join(a[1:])
        if text == "default":
            saved.pop(key, None)
        else:
            saved[key] = text.replace("\\n", "\n")
        try:
            kept = sl.save_replies(self.radio.storage, dict(sl.DEFAULT_REPLIES, **saved))
        except OSError as e:
            raise CtlError(f"not saved: {e}")
        if self.radio.lx:
            self.radio.lx.reload_replies()
        if self.radio.chat:
            self.radio.chat.reload_replies()
        return f"reply {key} " + ("back to default" if key not in kept else "saved") + f" ({len(kept)} custom)"


# local channel
class Server:
    """Text lines in, reply lines out (two spaces in front), then 'ok' or 'err REASON'."""

    def __init__(self, station, storage):
        self.st = station
        self.storage = storage
        self.info_path = os.path.join(storage, CTL_INFO)
        self.sock_path = os.path.join(storage, CTL_SOCK)
        self.token = None
        self.sock = None

    def start(self):
        self._clean()
        if hasattr(socket, "AF_UNIX") and os.name != "nt" and len(self.sock_path.encode()) < 100:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            old = os.umask(0o177)  # socket file for the owner only
            try:
                s.bind(self.sock_path)
            finally:
                os.umask(old)
            info = {"unix": self.sock_path}
            where = f"nc -U {self.sock_path}"
        else:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("127.0.0.1", 0))
            self.token = secrets.token_hex(16)
            info = {"port": s.getsockname()[1], "token": self.token}
            where = f"127.0.0.1:{info['port']}, token in {self.info_path}"
        s.listen(4)
        self.sock = s
        fd = os.open(self.info_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(info, f)
        threading.Thread(target=self._accept, daemon=True).start()
        return where

    def _clean(self):
        for p in (self.sock_path, self.info_path):
            try:
                os.remove(p)
            except OSError:
                pass

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass
        self._clean()

    def _accept(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._client, args=(c,), daemon=True).start()

    @staticmethod
    def _send(c, lines, end):
        data = "".join(f"  {l}\n" for l in lines) + end + "\n"
        c.sendall(data.encode("utf-8", "replace"))

    def _client(self, c):
        f = c.makefile("r", encoding="utf-8", errors="replace", newline="\n")
        try:
            if self.token:
                first = f.readline().strip()
                if first != f"auth {self.token}":
                    self._send(c, [], "err auth TOKEN first (token in ctl.json)")
                    return
            self._send(c, [f"radio-lxst {rl.__version__} station {self.st.radio.name}, help lists the commands"], "ok")
            for line in f:
                line = line.strip()
                if not line:
                    continue
                cmd = line.split()[0].lower()
                if cmd in ("quit", "exit", "bye"):
                    self._send(c, ["bye"], "ok")
                    return
                if cmd in STREAMS:
                    self._stream(c, cmd, line.split()[1:])
                    continue
                try:
                    self._send(c, self.st.run(line), "ok")
                except CtlError as e:
                    msg = str(e).split("\n")
                    self._send(c, msg[1:], "err " + msg[0])
                except Exception as e:
                    RNS.log(f"Control command '{line}' failed: {e}", RNS.LOG_ERROR)
                    self._send(c, [], f"err failed: {e}")
        except OSError:
            pass
        finally:
            try:
                c.close()
            except OSError:
                pass

    def _stream(self, c, cmd, a):
        """watch / follow / audiocheck until the client sends a line or goes away."""
        try:
            every = max(1.0, float(a[0])) if cmd != "follow" and a else 2.0 if cmd == "audiocheck" else 5.0
        except ValueError:
            self._send(c, [], f"err {cmd} [SECONDS]")
            return
        seq = self.st.log_seq
        next_t = 0.0
        while not self.st.stop_all.is_set():
            if cmd != "follow" and time.monotonic() >= next_t:
                first = not next_t
                next_t = time.monotonic() + every
                if cmd == "watch":
                    with self.st.lock:
                        lines = [time.strftime("[%H:%M:%S]")] + self.st.c_status([])
                elif first:
                    lines = [f"audiocheck every {every:g} s, values of the last {every:g} s (Enter to stop)"]
                else:
                    lines = self.st.audiocheck(every)
                c.sendall("".join(f"  {l}\n" for l in lines).encode("utf-8", "replace"))
            elif cmd == "follow" and self.st.log_seq != seq:
                new = min(self.st.log_seq - seq, LOG_KEEP)
                seq = self.st.log_seq
                lines = list(self.st.log_lines)[-new:]
                c.sendall("".join(f"  {l}\n" for l in lines).encode("utf-8", "replace"))
            r, _, _ = select.select([c], [], [], 0.3)
            if r:
                break  # Enter (or the line itself) stops it; the reader reads that line and skips it if empty
        self._send(c, [], "ok")


# client side: radio_lxst.py --ctl [COMMAND]
def _open(storage):
    """Socket to the running station; OSError if there is none."""
    try:
        with open(os.path.join(storage, CTL_INFO), encoding="utf-8") as f:
            info = json.load(f)
    except ValueError as e:
        raise OSError(e)
    if "unix" in info:
        c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        c.connect(info["unix"])
    else:
        c = socket.create_connection(("127.0.0.1", info["port"]), timeout=10)
        c.settimeout(None)
        c.sendall(f"auth {info['token']}\n".encode())
    return c


def _connect(storage):
    if not os.path.isfile(os.path.join(storage, CTL_INFO)):
        sys.exit(f"no station running with {storage} (or started without the control channel)")
    try:
        return _open(storage)
    except OSError as e:
        sys.exit(f"cannot reach the station ({e}): is it running?")


def query(storage, line):
    """Reply lines of one command to the running station, None if it is not running or says err."""
    try:
        c = _open(storage)
        c.settimeout(10)
        f = c.makefile("r", encoding="utf-8", errors="replace", newline="\n")
        c.sendall((line + "\n").encode("utf-8"))
        out, greeted = [], False
        for l in f:
            l = l.rstrip("\n")
            if l == "ok" and not greeted:
                greeted, out = True, []
            elif l == "ok":
                c.close()
                return out
            elif l.startswith("err"):
                break
            else:
                out.append(l[2:] if l.startswith("  ") else l)
        c.close()
    except OSError:
        pass
    return None


def _reply(f, show=True):
    """Print reply lines until ok / err; True if ok."""
    for line in f:
        line = line.rstrip("\n")
        if line == "ok":
            return True
        if line.startswith("err"):
            print(line[4:] or "error", file=sys.stderr)
            return False
        if show:
            print(line[2:] if line.startswith("  ") else line, flush=True)
    print("the station closed the connection", file=sys.stderr)
    return False


def _one(c, f, line):
    c.sendall((line + "\n").encode("utf-8"))
    if line.split()[0].lower() in STREAMS:
        try:
            return _reply(f)
        except KeyboardInterrupt:
            c.sendall(b"\n")
            return _reply(f)
    return _reply(f)


def ctl_main(storage, words):
    c = _connect(storage)
    f = c.makefile("r", encoding="utf-8", errors="replace", newline="\n")
    if not _reply(f, show=not words):
        sys.exit(1)
    if words:
        line = " ".join(f'"{w}"' if (not w or any(ch.isspace() for ch in w)) else w for w in words)
        ok = _one(c, f, line)
        c.close()
        sys.exit(0 if ok else 1)
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line.split()[0].lower() in ("quit", "exit", "bye"):
            break
        _one(c, f, line)
        if line.split()[0].lower() == "shutdown":
            break
    c.close()
