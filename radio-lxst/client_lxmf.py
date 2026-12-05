# LXMF side of the radio-lxst client: sends the station commands (help, status, subscribe...) and shows the replies.

import os
import sys
import json
import time
import threading
import subprocess

import RNS
import LXMF

COMMANDS = ("help", "info", "status", "link", "subscribe", "unsubscribe")
KEEP = 60               # lines kept per station
FIRST_SEND_DELAY = 3    # after our first announce: the station needs our key to trust the message
REPLY_WAIT = 90
ANNOUNCE_GAP = 600      # Announce button: one every 10 min at most
ADMIN_TYPE = "radiolxst.admin"  # field the station puts in what it sends to its admins
ADMIN_CMD_MAX = 500
# admin dropdown, ready to send; an UPPERCASE last word is selected to be typed over
# (every command the station takes by LXMF and from the remote window, in the order of its help)
ADMIN_PRESETS = (
    # help
    "help", "help station", "help source", "help folder", "help playlist", "help output", "help master", "help page",
    "help chat", "help replies",
    # station
    "status", "onair", "stop", "next", "seek M:SS", "announce", "id", "listeners", "kick N", "ban N", "banned",
    "unban CALLID", "restart", "version", "stats", "stats clear top", "log N",
    # source
    "source", "folders", "source folder N", "source url URL", "source input DEVICE", "inputs", "switch",
    # folder options
    "shuffle on", "shuffle off", "fade on", "fade off", "fade SEC", "mix on", "mix off", "mix SEC", "trim on", "trim off",
    "beatmix on", "beatmix off", "beatmix BEATS", "loop out on", "loop out off", "loop in on", "loop in off",
    "loop beats N", "loop times N",
    "jingles", "jingles on", "jingles off", "jingles every N", "jingles order name", "jingles order random",
    "jingles folder PATH", "jingles show on", "jingles show off", "jingles add N", "jingles minutes N",
    # playlist
    "list", "list FROM COUNT", "find TEXT", "play TRACK", "queue TRACKS", "remove TRACKS", "clear yes",
    "move TRACKS up", "move TRACKS down", "move TRACK to POS", "added", "unplayed TRACKS", "reshuffle",
    "sort name", "sort bpm", "sort len", "sort plays", "sort fresh", "sort last", "sort random", "sort KEY desc",
    "bpm TRACKS", "rescan", "confirm on", "confirm off",
    # output
    "volume DB", "limiter on", "limiter off", "ceiling DB", "normalize on", "normalize off", "normalize LUFS",
    "show TEXT", "show off", "name TEXT", "slots N", "quality steady", "quality high", "phone60 on", "phone60 off",
    "announce start on", "announce start off", "announce every MIN", "autostart on", "autostart off",
    "lxmf on", "lxmf every HOURS", "lxmf admin on", "lxmf admin off",
    "monitor on", "monitor off", "monitor device NAME", "monitor device default", "outputs",
    # master out
    "master", "master on", "master off", "master presets", "master preset NAME",
    "master lowcut on", "master lowcut off", "master highcut on", "master highcut off",
    "master mono on", "master mono off", "master mono HZ", "master width PERCENT",
    "master eq on", "master eq off", "master eq PRESET", "master eq G1 G2 G3 G4 G5 G6 G7",
    "master leveler on", "master leveler off", "master leveler target LUFS", "master leveler range DB",
    "master leveler speed SPEED",
    "master comp on", "master comp off", "master comp PRESET", "master comp thr DB", "master comp ratio N",
    "master comp attack MS", "master comp release MS", "master comp makeup DB", "master comp bands N",
    "master mb PRESET", "master mb BAND thr DB ratio N gain DB",
    "master deess on", "master deess off", "master deess DB", "master sat on", "master sat off", "master sat DRIVE",
    "master set KEY VALUE",
    # NomadNet page
    "page", "page on", "page off", "page name TEXT", "page name default", "page text TEXT", "page text clear",
    "page colors NAME", "page stats on", "page stats off", "page top on", "page top off", "page chat on",
    "page chat off", "page center all", "page center header", "page announce MIN", "page file on", "page file off",
    "page auto", "page custom", "page ifaces", "page iface NAME on", "page iface NAME off", "page show",
    # RRC chat room
    "chat", "chat on", "chat off", "chat hub HASH", "chat hubs", "chat hub save", "chat hub forget",
    "chat room NAME", "chat room default", "chat topic TEXT", "chat topic default", "chat lock on", "chat lock off",
    "chat np off", "chat np track", "chat np MIN", "chat greet on", "chat greet off", "chat cmds on", "chat cmds off",
    "chat say TEXT",
    # replies
    "replies", "reply KEY", "reply KEY TEXT", "reply KEY default")
# only from the remote window, when the station allows it (never by LXMF)
REMOTE_PRESETS = ("shutdown",)


def subscription(rows):
    """Replies come in order: each one answers the oldest command still waiting. Not by text: replies can be custom."""
    waiting, state = [], None
    for r in rows:
        if r.get("dir") == "out":
            if not str(r.get("state", "")).startswith("failed"):
                waiting.append((r.get("text"), r.get("t") or 0))
        else:
            # a command never answered must not take a later reply
            waiting = [w for w in waiting if (r.get("t") or 0) - w[1] < REPLY_WAIT]
            if not waiting:
                continue
            cmd = waiting.pop(0)[0]
            if cmd in ("subscribe", "unsubscribe"):
                state = cmd == "subscribe"
    return state


def waiting(rows, now=None):
    """Commands sent and not answered yet (the last REPLY_WAIT s)."""
    now = now or time.time()
    left = []
    for r in rows:
        if r.get("dir") == "out":
            if not str(r.get("state", "")).startswith("failed"):
                left.append(r.get("t") or 0)
        elif left:
            left.pop(0)
    return [t for t in left if now - t < REPLY_WAIT]


def _stamp_job(identity):
    T = RNS.Transport
    dh = RNS.Destination.hash(identity, "lxmf", "delivery")
    name_hash = RNS.Identity.full_hash("lxmf.delivery".encode("utf-8"))[:RNS.Identity.NAME_HASH_LENGTH // 8]
    return dh, dh + identity.get_public_key() + name_hash, min(T.STAMP_COST_CAP, float(T.DESTINATION_VALUE))


def load_ready(identity):
    """True when no announce stamp is needed or ours is on disk already."""
    if not getattr(RNS.Transport, "STAMP_DESTINATIONS", False):
        return True
    from RNS.Stamps import load_destination_stamp
    dh, material, value = _stamp_job(identity)
    return load_destination_stamp(dh, material, value) is not None


def ensure_stamp(identity):
    """Announce stamp of our LXMF address (RNS 1.6.1+), made the first time.
    On Windows and macOS RNS uses one core holding the GIL (the window freezes): there a child process
    makes it. Elsewhere RNS hashes in worker processes and this one stays free."""
    if load_ready(identity):
        return True
    from RNS.Stamps import store_destination_stamp, generate_stamp
    dh, material, value = _stamp_job(identity)
    RNS.log("Making the announce stamp of the client LXMF address (first start only, a few minutes)",
            RNS.LOG_NOTICE)
    t = time.time()
    try:
        if sys.platform in ("win32", "darwin"):
            flags = 0x00004000 | 0x08000000 if sys.platform == "win32" else 0  # below normal priority, no console
            out = subprocess.run([sys.executable, os.path.abspath(__file__), "--stamp", material.hex(), str(value)],
                                 capture_output=True, text=True, creationflags=flags, timeout=3600).stdout.split()
            stamp, got = bytes.fromhex(out[-2]), float(out[-1])
        else:
            stamp, got = generate_stamp(material, stamp_cost=value, expand_rounds=0, size=RNS.Identity.STAMPLENGTH)
            if stamp is None:
                raise RuntimeError("stamp generation aborted")
    except Exception as e:
        RNS.log(f"Announce stamp not made: {e}", RNS.LOG_ERROR)
        return False
    store_destination_stamp(dh, stamp, got)
    RNS.log(f"Announce stamp ready in {time.time() - t:.0f} s", RNS.LOG_NOTICE)
    return True


class Commands:
    """Our LXMF address (the client identity) talking to the stations' autoresponders."""

    def __init__(self, identity, storage, name="", directory=None):
        self.identity = identity
        self.directory = directory
        self.path = os.path.join(storage, "commands.json")
        self.lock = threading.Lock()
        self.lines = self._load()
        # subscriptions kept apart from the transcript: Clear empties only the transcript
        self.subs_path = os.path.join(storage, "subscriptions.json")
        self.subs = self._load_subs()
        for cid, rows in self.lines.items():
            s = subscription(rows)
            if s is not None and cid not in self.subs:
                self.subs[cid] = s
        self._save_subs()
        self.admin_path = os.path.join(storage, "admin_of.json")
        self.admin = self._load_admin()  # {call_id: True}: stations that take our admin commands
        self.revision = 0
        self.on_change = None
        self.on_notice = None  # (call_id, text): a message that answers no command, like the on-air one
        self.announced = 0
        self.router = LXMF.LXMRouter(identity=identity, storagepath=os.path.join(storage, "lxmf_client"))
        self.dest = self.router.register_delivery_identity(identity, display_name=name or None)
        self.router.register_delivery_callback(self._received)

    @property
    def address(self):
        return self.dest.hash.hex()

    def set_name(self, name):
        self.dest.display_name = name or None

    def announce(self):
        self.router.announce(self.dest.hash)
        self.announced = time.time()
        RNS.log(f"LXMF address {self.address} announced", RNS.LOG_NOTICE)

    def announce_wait(self):
        """Seconds before Announce is allowed again (one every ANNOUNCE_GAP), 0 = now."""
        return max(0, int(self.announced + ANNOUNCE_GAP - time.time())) if self.announced else 0

    def announce_now(self):
        if self.announce_wait():
            return False
        self.announced = time.time()  # blocks a double click while the thread starts
        threading.Thread(target=self.announce, daemon=True).start()
        return True

    # transcript: {call_id: [{"t", "dir", "text", "state"}]}
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            return {k: v[-KEEP:] for k, v in d.items() if isinstance(v, list) and len(k) == 32}
        except Exception:
            return {}

    def _save(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.lines, f, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def _load_admin(self):
        try:
            with open(self.admin_path, encoding="utf-8") as f:
                return {k: True for k, v in json.load(f).items() if v and len(k) == 32}
        except Exception:
            return {}

    def _set_admin(self, call_id, on):
        with self.lock:
            if bool(self.admin.get(call_id)) == on:
                return
            if on:
                self.admin[call_id] = True
            else:
                self.admin.pop(call_id, None)
            try:
                tmp = self.admin_path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self.admin, f, indent=1)
                os.replace(tmp, self.admin_path)
            except OSError:
                pass
            self.revision += 1
        RNS.log(f"Station {call_id}: {'admin commands on' if on else 'not admin'}", RNS.LOG_NOTICE)

    def is_admin(self, call_id):
        with self.lock:
            return bool(self.admin.get(call_id))

    def _load_subs(self):
        try:
            with open(self.subs_path, encoding="utf-8") as f:
                d = json.load(f)
            return {k: bool(v) for k, v in d.items() if len(k) == 32}
        except Exception:
            return {}

    def _save_subs(self):
        try:
            tmp = self.subs_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.subs, f, indent=1)
            os.replace(tmp, self.subs_path)
        except OSError:
            pass

    def _add(self, call_id, direction, text, state=""):
        line = {"t": time.time(), "dir": direction, "text": text, "state": state}
        with self.lock:
            rows = self.lines.setdefault(call_id, [])
            rows.append(line)
            del rows[:-KEEP]
            self._save()
            if direction == "in":
                s = subscription(rows)
                if s is not None and self.subs.get(call_id) is not s:
                    self.subs[call_id] = s
                    self._save_subs()
            self.revision += 1
        self._changed()
        return line

    def _set_state(self, call_id, line, state):
        with self.lock:
            line["state"] = state
            self._save()
            self.revision += 1
        self._changed()

    def _changed(self):
        if callable(self.on_change):
            try:
                self.on_change()
            except Exception:
                pass

    def transcript(self, call_id):
        with self.lock:
            return [dict(x) for x in self.lines.get(call_id, [])]

    def subscribed(self, call_id):
        """True/False from the last subscribe/unsubscribe the station answered, None if never asked."""
        s = subscription(self.transcript(call_id))
        with self.lock:
            return s if s is not None else self.subs.get(call_id)

    def clear(self, call_id):
        with self.lock:
            self.lines.pop(call_id, None)
            self._save()
            self.revision += 1
        self._changed()

    # out
    def send(self, call_id, cmd, admin=False):
        """admin: any text, for the stations that told us we are admin."""
        cmd = " ".join(cmd.split())[:ADMIN_CMD_MAX] if admin else cmd.strip().lower()
        if not cmd or (not admin and cmd not in COMMANDS):
            raise ValueError(f"unknown command {cmd!r}")
        call_id = call_id.strip().lower()
        line = self._add(call_id, "out", cmd, "sending")
        threading.Thread(target=self._send, args=(call_id, cmd, line), daemon=True).start()
        return line

    def _send(self, call_id, cmd, line):
        if not self.announced:
            self.announce()
            time.sleep(FIRST_SEND_DELAY)
        try:
            ident = RNS.Identity.recall(bytes.fromhex(call_id), from_identity_hash=True)
        except Exception:
            ident = None
        if ident is None:
            # not heard yet: its LXMF address answers a path request with its key
            lx = RNS.Destination.hash_from_name_and_identity("lxmf.delivery", bytes.fromhex(call_id))
            RNS.Transport.request_path(lx)
            t = time.time()
            while ident is None and time.time() - t < 20:
                time.sleep(1)
                ident = RNS.Identity.recall(lx)
        if ident is None:
            self._set_state(call_id, line, "failed: station unknown, no path")
            return
        out = RNS.Destination(ident, RNS.Destination.OUT, RNS.Destination.SINGLE, "lxmf", "delivery")
        m = LXMF.LXMessage(out, self.dest, cmd, desired_method=LXMF.LXMessage.OPPORTUNISTIC)
        m.register_delivery_callback(lambda msg: self._set_state(call_id, line, "delivered"))
        m.register_failed_callback(lambda msg: self._set_state(call_id, line, "failed"))
        self.router.handle_outbound(m)
        self._set_state(call_id, line, "sent")
        RNS.log(f"Command {cmd!r} sent to LXMF {out.hash.hex()} (station {call_id})", RNS.LOG_NOTICE)

    # in
    def _received(self, m):
        try:
            ident = RNS.Identity.recall(m.source_hash)
            call_id = ident.hash.hex() if ident else ""
            known = call_id and (call_id in self.lines or
                                 (self.directory is not None and call_id in self.directory.stations))
            if not known:
                RNS.log(f"LXMF from {m.source_hash.hex()} ignored: not a station we know", RNS.LOG_INFO)
                return
            if not m.signature_validated:
                RNS.log(f"LXMF from {call_id} not verified, ignored", RNS.LOG_NOTICE)
                return
            text = (m.content_as_string() or "").strip()
            notice = not waiting(self.transcript(call_id))  # not the answer to a command: the on-air message
            fields = m.fields or {}
            ftype = fields.get(LXMF.FIELD_CUSTOM_TYPE)
            ftype = ftype.decode("utf-8", "replace") if isinstance(ftype, bytes) else ftype
            if ftype == ADMIN_TYPE:
                data = fields.get(LXMF.FIELD_CUSTOM_DATA)
                self._set_admin(call_id, bool(isinstance(data, dict) and data.get("admin")))
            elif not notice:
                self._set_admin(call_id, False)  # a reply without the field: not (or no longer) admin
            self._add(call_id, "in", text[:2000])
            RNS.log(f"{'Message' if notice else 'Reply'} from {call_id}: {text[:60]!r}", RNS.LOG_NOTICE)
            if notice and callable(self.on_notice):
                self.on_notice(call_id, text)
        except Exception as e:
            RNS.log(f"Bad LXMF message: {e}", RNS.LOG_DEBUG)


if __name__ == "__main__" and len(sys.argv) == 4 and sys.argv[1] == "--stamp":
    # child of ensure_stamp(): the stamp work, away from the GUI process
    import multiprocessing
    import psutil
    from RNS.Stamps import generate_stamp

    def _orphan_watch(ppid):
        # client closed during the stamp: stop hashing instead of running on as an orphan
        while psutil.pid_exists(ppid):
            time.sleep(2)
        for p in multiprocessing.active_children():
            p.kill()
        os._exit(1)
    threading.Thread(target=_orphan_watch, args=(os.getppid(),), daemon=True).start()
    s, v = generate_stamp(bytes.fromhex(sys.argv[2]), stamp_cost=float(sys.argv[3]), expand_rounds=0,
                          size=RNS.Identity.STAMPLENGTH)
    print(s.hex(), v)
