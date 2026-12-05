"""The station's room on an RRC hub (rrcd): it joins, registers the room the first time, keeps its topic
and stays in as a peer. The RRC Chat tab shows the room and writes in it as the station.

Protocol of rrcd 0.3 (kc1awv): CBOR envelopes with integer keys over a Link to the hub's rrc.hub
destination, HELLO -> WELCOME, JOIN -> JOINED, MSG / NOTICE / ACTION, PING -> PONG. Hub commands are
MSG text starting with "/", the hub answers with NOTICE or ERROR.
"""

import json
import math
import os
import random
import re
import threading
import time
from collections import deque

import RNS

K_V, K_T, K_ID, K_TS, K_SRC, K_ROOM, K_BODY, K_NICK = 0, 1, 2, 3, 4, 5, 6, 7
T_HELLO, T_WELCOME = 1, 2
T_JOIN, T_JOINED, T_PART, T_PARTED = 10, 11, 12, 13
T_MSG, T_NOTICE, T_ACTION = 20, 21, 22
T_PING, T_PONG, T_ERROR = 30, 31, 40
CAP_ACTION = 1
B_WELCOME_HUB, B_WELCOME_LIMITS, L_MAX_MSG = 0, 3, 2

HEARD_FILE = "rrc_hubs.json"  # hubs heard announcing, in the storage folder: {hash: {name, t}}
HEARD_KEEP = 60
LINES_KEEP = 500
SEND_GAP = 0.4  # seconds between two packets (rrcd rate limits)
WHO_EVERY = 120  # members asked again this often (and after each join or part)
CMDS_TOPIC = " | !help for commands"
CMD_GAP = 3  # !commands: one every this many seconds per user
CMD_MAX = 20  # and this many a minute in all
PENDING_KEEP = 120  # an on-air line said when the station gets in, if it is in within this
PING_EVERY = 30  # our own keepalive to the hub
PING_MISS = 3  # unanswered pings before the link is dropped and made again
GREET_AFTER = 4  # seconds listening before the "tuned in" line (its name has come by then)
NP_MODES = ("off", "track", "every")
NP_MIN = 5
NICK_MAX = 32
ROOM_MAX = 32


def room_for(name):
    """Station name -> room name: lower case letters and digits only."""
    r = re.sub(r"[^a-z0-9]", "", str(name or "").lower())[:ROOM_MAX]
    return r or "radiolxst"


def norm_room(room):
    return re.sub(r"\s", "", str(room or "").strip().lower().lstrip("#"))[:ROOM_MAX]


def hub_hash(text):
    """The 32 hex of a hub address typed or picked from the list ("hash  name"), else ""."""
    m = re.search(r"\b[0-9a-fA-F]{32}\b", str(text or ""))
    return m.group(0).lower() if m else ""


def _hex(b):
    return bytes(b).hex() if isinstance(b, (bytes, bytearray)) else ""


class _HubAnnounces:
    aspect_filter = "rrc.hub"

    def __init__(self, chat):
        self.chat = chat

    def received_announce(self, destination_hash, announced_identity, app_data):
        name = ""
        try:
            import cbor2
            d = cbor2.loads(app_data) if app_data else {}
            name = str(d.get("hub") or "")[:48] if isinstance(d, dict) else ""
        except Exception:
            pass
        self.chat.heard_hub(destination_hash.hex(), name)


class _Waiting(dict):
    """Answers awaited, counted: two /topic asked = two answers kept out of the room lines."""

    def add(self, k):
        self[k] = self.get(k, 0) + 1

    def discard(self, k):
        if self.get(k, 0) > 1:
            self[k] -= 1
        else:
            self.pop(k, None)


class StationChat:
    ANSWERS = True  # answers !commands in the room (the player does not)

    def __init__(self, radio, settings):
        self.radio, self.s = radio, settings
        self.heard_path = os.path.join(radio.storage, HEARD_FILE)
        try:
            with open(self.heard_path, encoding="utf-8") as f:
                self.heard = json.load(f)
        except (OSError, ValueError):
            self.heard = {}
        self._heard_saved = 0
        self.lines = deque(maxlen=LINES_KEEP)  # (seq, time, kind, nick, text): msg me action notice join part error
        self.seq = 0
        self.link = None
        self.welcomed = False
        self.joined = False
        self.state = "off"
        self.hub_name = ""
        self.max_msg = 350
        self.members = []  # [(nick, hash start)] from the last /who
        self.topic = None
        self.owner = None  # True = the room is ours (registered by the station), False = someone else's
        self.hub_src = b""
        self.want = None  # (hub, room) the running loop is for
        self.gen = 0
        self.send_lock = threading.Lock()
        self.last_send = 0.0
        self.last_in = 0.0  # last packet from the hub
        self._ping_out = 0  # our pings with no PONG yet
        self.ping_ms = None
        self._who_job = None
        self._who_quiet = False  # the /who answer of the first join: no join lines from it
        self._expect = _Waiting()  # answers to our own commands, not shown: "who", "topic"...
        self.replies = None  # custom room lines from storage/replies.json, read at first use
        self._cmd_last = {}  # user hash -> time of the last !command answered
        self._cmd_times = deque()
        self._slow_until = {}  # user hash -> end of the wait already told to them
        self._pending = None  # (key, time): a line for when the station is in the room
        self.history = deque(maxlen=10)  # (time, track text) as they went on air, for !last
        try:
            import cbor2  # noqa: F401
            self.cbor_ok = True
        except ImportError:
            self.cbor_ok = False
        RNS.Transport.register_announce_handler(_HubAnnounces(self))
        threading.Thread(target=self._watch_loop, daemon=True).start()

    def client_version(self):
        from radio_lxst import __version__
        return __version__

    # settings
    @property
    def room(self):
        return norm_room(self.s.get("chat_room")) or room_for(self.s.get("name") or self.radio.name)

    @property
    def nick(self):
        n = (self.s.get("name") or self.radio.name or "radio-lxst").strip()
        while len(n.encode("utf-8")) > NICK_MAX:
            n = n[:-1]
        return n

    def topic_wanted(self):
        t = (self.s.get("chat_topic") or "").strip() or (self.s.get("name") or self.radio.name)
        if self.ANSWERS and self.s.get("chat_cmds", True) and "!help" not in t:
            t += CMDS_TOPIC  # who comes in knows the station answers
        return t

    def apply(self):
        """After a settings change: connect, move to another hub or room, or leave."""
        hub = hub_hash(self.s.get("chat_hub"))
        want = (hub, self.room) if self.s.get("chat_on") and hub else None
        if want == self.want:
            kept = (self.topic_wanted(), bool(self.s.get("chat_topic_lock", True)))
            if want and self.joined and kept != getattr(self, "_kept", None):  # np/greet changes: nothing to send
                threading.Thread(target=self.keep_room, daemon=True).start()  # _send waits: not on the UI thread
            return
        self._shut()
        self.want = want
        if not want:
            self.state = "off" if not self.s.get("chat_on") else "no hub set"
            return
        if not self.cbor_ok:
            self.state = "needs cbor2: pip install cbor2"
            return
        self.gen += 1
        threading.Thread(target=self._run, args=(self.gen,), daemon=True).start()

    def stop(self):
        self.want = None
        self._shut()
        self.state = "off"

    def _shut(self):
        self.gen += 1
        link, self.link = self.link, None
        if link is not None and self.joined:
            try:
                self._send(T_PART, self.room, link=link)
            except Exception:
                pass
        self.welcomed = self.joined = False
        self.members, self.topic, self.owner = [], None, None
        if link is not None:
            try:
                link.teardown()
            except Exception:
                pass

    # lines for the tab
    def add(self, kind, nick, text):
        self.seq += 1
        self.lines.append((self.seq, time.time(), kind, nick, text))

    def since(self, seq):
        return [l for l in list(self.lines) if l[0] > seq]

    def status_text(self):
        if self.joined:
            n = len(self.members)
            whose = "" if self.owner is None else (", registered by the station" if self.owner else ", someone else's room")
            return f"in #{self.room} on {self.hub_name or 'the hub'}, {n} in the room{whose}"
        return self.state

    # hubs heard
    def heard_hub(self, h, name):
        self.heard[h] = {"name": name, "t": int(time.time())}
        if len(self.heard) > HEARD_KEEP:
            for k in sorted(self.heard, key=lambda k: self.heard[k].get("t", 0))[:len(self.heard) - HEARD_KEEP]:
                self.heard.pop(k, None)
        if time.time() - self._heard_saved > 60:
            self._heard_saved = time.time()
            try:
                with open(self.heard_path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                    json.dump(self.heard, f)
                os.replace(self.heard_path + ".tmp", self.heard_path)
            except OSError:
                pass

    def hub_choices(self):
        """Saved hubs first, then the ones heard (latest first): "hash  name"."""
        out, seen = [], set()
        for h in self.s.get("chat_hubs") or []:
            hh = hub_hash(h.get("hash") if isinstance(h, dict) else h)
            if hh and hh not in seen:
                seen.add(hh)
                name = (h.get("name") if isinstance(h, dict) else "") or self.heard.get(hh, {}).get("name", "")
                out.append(f"{hh}  {name}".strip())
        for hh, v in sorted(self.heard.items(), key=lambda kv: -kv[1].get("t", 0)):
            if hh not in seen:
                seen.add(hh)
                name = v.get("name", "")
                out.append(f"{hh}  {name}  (heard)" if name else f"{hh}  (heard)")
        return out

    # sending
    def _send(self, t, room=None, body=None, link=None):
        import cbor2
        link = link or self.link
        if link is None or link.status != RNS.Link.ACTIVE:
            return False
        env = {K_V: 1, K_T: t, K_ID: os.urandom(8), K_TS: int(time.time() * 1000), K_SRC: self.radio.identity.hash,
               K_NICK: self.nick}
        if room is not None:
            env[K_ROOM] = room
        if body is not None:
            env[K_BODY] = body
        with self.send_lock:
            wait = SEND_GAP - (time.time() - self.last_send)
            if wait > 0:
                time.sleep(wait)
            try:
                RNS.Packet(link, cbor2.dumps(env)).send()
            except Exception as e:
                RNS.log(f"RRC chat: not sent: {e}", RNS.LOG_WARNING)
                return False
            self.last_send = time.time()
        return True

    def _cmd(self, text, quiet=None):
        if quiet:
            self._expect.add(quiet)
        return self._send(T_MSG, self.room, text)

    def say(self, text, auto=False):
        """A line from the tab (or the station's own lines): "/..." is a hub command."""
        text = str(text or "").strip()
        if not text or not self.joined:
            return False
        if text.startswith("/"):
            self.add("me", self.nick, text)
            return self._send(T_MSG, self.room, text)
        data = text.encode("utf-8")[: self.max_msg].decode("utf-8", errors="ignore")
        if self._send(T_MSG, self.room, data):
            self.add("auto" if auto else "me", self.nick, data)
            return True
        return False

    # station lines and !commands, texts from the Replies tab
    def reload_replies(self):
        import station_lxmf as sl
        self.replies = sl.load_replies(self.radio.storage)

    def line(self, key, **extra):
        """A room line from its template: one line, placeholders filled."""
        import station_lxmf as sl
        if self.replies is None:
            self.reload_replies()
        v = sl.station_values(self.radio)
        v.update(extra)
        text = sl.render(self.replies.get(key) or sl.DEFAULT_REPLIES[key], v, key)
        return " - ".join(p.strip() for p in text.splitlines() if p.strip())

    def notice(self, key):
        """A station line now; the on-air one waits for the station to be in the room."""
        if self.joined:
            self.say(self.line(key), auto=True)
        elif key == "rrc_on_air":
            self._pending = (key, time.time())

    def _command(self, src, text, nick=""):
        import station_lxmf as sl
        if not self.ANSWERS or not self.s.get("chat_cmds", True):
            return
        cmd = text[1:].split()[0].lower() if text[1:].split() else ""
        key = sl.RRC_COMMANDS.get(cmd)
        if not key:
            return  # not ours: other bots in the room use ! too
        if self.radio.hide_titles and key in ("rrc_now", "rrc_last", "rrc_top"):
            if key == "rrc_top":
                key = "rrc_top_off"
            elif not self.radio.show_name:
                return  # titles hidden and no show name: nothing to tell
            else:
                key = "rrc_now"  # the show name only, no list of tracks
        now = time.time()
        while self._cmd_times and now - self._cmd_times[0] > 60:
            self._cmd_times.popleft()
        wait = CMD_GAP - (now - self._cmd_last.get(src, 0))
        if len(self._cmd_times) >= CMD_MAX:
            wait = max(wait, 60 - (now - self._cmd_times[0]))
        if wait > 0:
            if now >= self._slow_until.get(src, 0):  # told once per wait, never a flood of these
                self._slow_until[src] = now + wait
                secs = max(1, math.ceil(wait))
                threading.Thread(target=lambda: self.say(self.line("rrc_slow", who=nick or "You", wait=secs), auto=True),
                                 daemon=True).start()
            return
        self._cmd_last[src] = now
        self._cmd_times.append(now)
        if key in ("rrc_now", "rrc_status_on") and not self.radio.on_air:
            key = "rrc_status_off"

        def answer():
            try:
                k, extra = self._extras(key)
                self.say(self.line(k, **extra), auto=True)
            except Exception as e:
                RNS.log(f"RRC chat: !{cmd} not answered: {e}", RNS.LOG_WARNING)
        threading.Thread(target=answer, daemon=True).start()

    def _extras(self, key):
        """(key, placeholders) of a !command that needs more than the station values."""
        import station_lxmf as sl
        import station_stats as ss
        r = self.radio
        if key == "rrc_last":
            past = list(self.history)
            cur = r.now_playing_text() if r.on_air else ""
            if past and cur and past[-1][1] == cur:
                past = past[:-1]  # the one on air is !now
            return key, {"last": " | ".join(t for _, t in reversed(past[-3:])) or "nothing yet"}
        if key == "rrc_top":
            if not self.s.get("page_top"):
                return "rrc_top_off", {}
            top = ss.top_tracks(r.storage, 3)
            return key, {"top": " | ".join(f"{i}) {n} ({t})" for i, (t, _, n) in enumerate(top, 1)) or "nothing yet"}
        if key == "rrc_page":
            return (key if sl.page_url(r) else "rrc_page_off"), {}
        if key == "rrc_fans":
            top = r.stats.top_listeners(3)
            return key, {"fans": " | ".join(f"{i}) {n} {sl.short_time(sec)}" for i, (n, sec) in enumerate(top, 1))
                         or "nobody yet"}
        if key == "rrc_stats":
            v = r.stats.view()
            run, tot = v["run"], v["all"]
            return key, {"run_time": sl.short_time(run["run_s"]), "run_listens": run["listens"], "run_peak": run["peak"],
                         "run_tracks": run["tracks"], "all_listens": tot["listens"], "all_peak": tot["peak"],
                         "all_tracks": tot["tracks"]}
        return key, {}

    # connecting
    def _run(self, gen):
        delay = 10
        alive = lambda: self.gen == gen  # noqa: E731
        while alive():
            try:
                if self._connect(gen) and alive():
                    delay = 10
                    why = self._keep_alive(alive)
                    if alive():
                        self.add("error", "", f"connection to the hub lost: {why}")
                        RNS.log(f"RRC chat: connection to the hub lost: {why}", RNS.LOG_NOTICE)
            except Exception as e:  # the loop must not die: it would stay silent until a restart
                self.state = f"error: {e}"
                RNS.log(f"RRC chat: error while connecting: {e}", RNS.LOG_ERROR)
            if not alive():
                return
            self.welcomed = self.joined = False
            self.members = []
            wait = delay + random.uniform(0, 5)
            if self.state != "in":
                RNS.log(f"RRC chat: {self.state}, trying again in {int(wait)} s", RNS.LOG_NOTICE)
            self.state = self.state.split(", trying again")[0] + f", trying again in {int(wait)} s"
            time.sleep(wait)
            delay = min(delay * 2, 300)

    def _keep_alive(self, alive):
        """Our own PING every PING_EVERY s while the link is up; PING_MISS unanswered = drop it and reconnect.
        Returns why the link went."""
        link = self.link
        self._ping_out, last_ping = 0, time.time()
        while alive() and self.link is link and link.status == RNS.Link.ACTIVE:
            time.sleep(1)
            if time.time() - last_ping < PING_EVERY:
                continue
            if self._ping_out >= PING_MISS:
                why = f"no answer to {self._ping_out} pings ({self._quiet_for()})"
                link.teardown()
                return why
            last_ping = time.time()
            if self._send(T_PING, body=int(last_ping * 1000), link=link):
                self._ping_out += 1
        r = getattr(link, "teardown_reason", None)
        why = {RNS.Link.TIMEOUT: "the link timed out", RNS.Link.DESTINATION_CLOSED: "the hub closed the link",
               RNS.Link.INITIATOR_CLOSED: "closed on this side"}.get(r, f"link closed (reason {r})")
        return f"{why} ({self._quiet_for()})"

    def _quiet_for(self):
        return f"last packet from the hub {int(time.time() - self.last_in)} s before" if self.last_in else "nothing heard"

    def _connect(self, gen):
        hub, room = self.want
        dest_hash = bytes.fromhex(hub)
        self.state = "looking for the hub"
        if not RNS.Transport.has_path(dest_hash):
            RNS.Transport.request_path(dest_hash)
            end = time.time() + 30
            while not RNS.Transport.has_path(dest_hash) and time.time() < end and self.gen == gen:
                time.sleep(0.3)
        hub_identity = RNS.Identity.recall(dest_hash)
        if hub_identity is None:
            self.state = "hub not found"
            return False
        dest = RNS.Destination(hub_identity, RNS.Destination.OUT, RNS.Destination.SINGLE, "rrc", "hub")
        up = threading.Event()

        def established(link):
            link.identify(self.radio.identity)
            up.set()

        self.state = "connecting to the hub"
        link = RNS.Link(dest, established_callback=established)
        link.set_packet_callback(lambda data, packet: self._packet(data, gen))
        self.link = link
        if not up.wait(30) or self.gen != gen:
            self.state = "no link to the hub"
            link.teardown()
            return False
        for _ in range(5):
            self._send(T_HELLO, body={0: "radio-lxst", 1: self.client_version(), 2: {CAP_ACTION: True}})
            end = time.time() + max(4.0, (link.rtt or 0) * 6)
            while time.time() < end and not self.welcomed and self.gen == gen:
                time.sleep(0.2)
            if self.welcomed:
                break
        if not self.welcomed:
            self.state = "the hub did not answer"
            link.teardown()
            return False
        self.state = f"joining #{room}"
        self._send(T_JOIN, room)
        end = time.time() + 30
        while time.time() < end and not self.joined and self.gen == gen and link.status == RNS.Link.ACTIVE:
            time.sleep(0.2)
        if not self.joined:
            if not self.state.startswith("not let in"):
                self.state = f"could not join #{room}"
            link.teardown()
            return False
        return True

    def _on_joined_self(self):
        self.joined = True
        self.state = "in"
        self.add("notice", "", f"in #{self.room} on {self.hub_name or 'the hub'} as {self.nick}")
        RNS.log(f"RRC chat: in #{self.room} on hub {self.want[0]} ({self.hub_name})", RNS.LOG_NOTICE)
        self._who_quiet = True
        self._cmd(f"/who {self.room}", "who")
        # the first time: the station is its founder and registers it; after that the hub says it is ours already
        self._cmd(f"/register {self.room}", "register")
        p, self._pending = self._pending, None
        if p and time.time() - p[1] < PENDING_KEEP and self.radio.on_air:
            threading.Thread(target=lambda: self.say(self.line(p[0]), auto=True), daemon=True).start()

    def keep_room(self):
        """Topic and its lock as the settings say (the station must be the room's founder)."""
        if not self.joined:
            return
        self._kept = (self.topic_wanted(), bool(self.s.get("chat_topic_lock", True)))
        self._cmd(f"/topic {self.room}", "topic")
        if self.owner:
            self._cmd(f"/mode {self.room} {'+t' if self.s.get('chat_topic_lock', True) else '-t'}", "mode")

    # receiving
    def _packet(self, data, gen):
        if gen != self.gen:
            return
        self.last_in = time.time()
        try:
            import cbor2
            env = cbor2.loads(data)
        except Exception:
            return
        if not isinstance(env, dict):
            return
        try:
            self._handle(env)
        except Exception as e:
            RNS.log(f"RRC chat: error handling type {env.get(K_T)}: {e}", RNS.LOG_WARNING)

    def _handle(self, env):
        t, body = env.get(K_T), env.get(K_BODY)
        room = norm_room(env.get(K_ROOM)) if isinstance(env.get(K_ROOM), str) else None
        src = _hex(env.get(K_SRC))
        nick = env.get(K_NICK) if isinstance(env.get(K_NICK), str) else ""
        me = self.radio.identity.hash.hex()
        if t == T_WELCOME:
            if isinstance(body, dict):
                limits = body.get(B_WELCOME_LIMITS)
                if isinstance(limits, dict) and isinstance(limits.get(L_MAX_MSG), int):
                    self.max_msg = limits[L_MAX_MSG]
                if isinstance(body.get(B_WELCOME_HUB), str):
                    self.hub_name = body[B_WELCOME_HUB][:48]
            self.hub_src = src
            self.welcomed = True
        elif t == T_PING:
            self._send(T_PONG, body=body)
        elif t == T_PONG:
            self._ping_out = 0
            if isinstance(body, int):
                self.ping_ms = max(0, int(time.time() * 1000) - body)
        elif t == T_JOINED and room == self.room:
            if not self.joined:
                self._on_joined_self()
            else:
                self._who_soon()
        elif t == T_PARTED and room == self.room:
            hashes = [_hex(h) for h in body] if isinstance(body, list) else []
            if me in hashes and not [h for h in hashes if h != me]:
                self.joined = False
            else:
                self._who_soon()
        elif t in (T_MSG, T_ACTION) and room == self.room and src != me and isinstance(body, str):
            self.add("action" if t == T_ACTION else "msg", nick or src, body)
            if t == T_MSG and body.startswith("!"):
                self._command(src, body, nick)
        elif t == T_NOTICE and isinstance(body, str):
            if src and src != self.hub_src:
                self.add("notice", nick or src, body)  # a user's notice
            else:
                self._hub_notice(room, body)
        elif t == T_ERROR and isinstance(body, str):
            self._hub_error(room, body)

    def _hub_notice(self, room, text):
        r = re.escape(self.room)
        if re.match(rf"^members in {r}: ", text):
            self._members(text.split(": ", 1)[1])
            if "who" in self._expect:
                self._expect.discard("who")
                return
            return self.add("notice", "", text)
        m = re.match(rf"^topic for {r}( is now)?: (.*)$", text)
        if m:
            topic = m.group(2)
            self.topic = None if topic in ("(none)", "(cleared)") else topic
            if not m.group(1) and "topic" in self._expect:
                self._expect.discard("topic")
                if self.owner and self.topic != self.topic_wanted():
                    self._cmd(f"/topic {self.room} {self.topic_wanted()}")
                return
            return self.add("notice", "", f"topic: {self.topic or '(none)'}")
        if text == f"registered room {self.room}":
            first = self.owner is None and "register" in self._expect
            self._expect.discard("register")
            self.owner = True
            if first:
                RNS.log(f"RRC chat: #{self.room} is the station's room", RNS.LOG_NOTICE)
            self.keep_room()
            return
        if "mode" in self._expect and re.search(r"\bmode", text):
            self._expect.discard("mode")
            return
        self.add("notice", "", text)

    def _hub_error(self, room, text):
        if text.startswith("only the room founder can register"):
            self._expect.discard("register")
            self.owner = False
            self.add("error", "", f"#{self.room} belongs to someone else: the station cannot register it or set "
                                  "its topic. Pick another room name to have one of its own.")
            return
        if text.startswith("not authorized (+t)") and "topic" in self._expect:
            self._expect.discard("topic")
            return
        gone = re.match(r"^(kicked|banned) from (\S+)", text)
        if gone and norm_room(gone.group(2)) == self.room:
            # out of its room: back in after a while (a ban is tried again every 5 minutes)
            self.joined = False
            self.members = []
            self.state = f"{gone.group(1)} from #{self.room}, joining again soon"
            self.add("error", "", text)
            gen = self.gen
            threading.Timer(15 if gone.group(1) == "kicked" else 300,
                            lambda: self.gen == gen and not self.joined and self._send(T_JOIN, self.room)).start()
            return
        if not self.joined and re.search(r"banned|invite|key|full|not allowed", text, re.I):
            self.state = f"not let in: {text[:80]}"
        self.add("error", "", text)

    def _members(self, text):
        found = []
        if text != "(none)":
            for part in text.split(", "):
                m = re.match(r"^(.*) \(([0-9a-f]{12})\)$", part)
                found.append((m.group(1), m.group(2)) if m else (part[:12], part[:12]))
        old = {h for _, h in self.members}
        if not self._who_quiet:
            me = self.radio.identity.hash.hex()[:12]
            new = {h for _, h in found}
            for n, h in found:
                if h not in old and h != me:
                    self.add("join", n, "joined")
            for n, h in self.members:
                if h not in new and h != me:
                    self.add("part", n, "left")
        self._who_quiet = False
        self.members = found

    def _who_soon(self):
        if self._who_job:
            self._who_job.cancel()
        self._who_job = threading.Timer(2.0, lambda: self._cmd(f"/who {self.room}", "who"))
        self._who_job.daemon = True
        self._who_job.start()

    # now playing, new listeners, members
    def others(self):
        me = self.radio.identity.hash.hex()[:12]
        return [m for m in self.members if m[1] != me]

    def _watch_loop(self):
        last_np, last_np_t, last_who = None, time.time(), time.time()
        greeted = {}  # link id -> True once said (or skipped)
        was_in = False
        while True:
            time.sleep(2)
            try:
                r = self.radio
                if self.joined and time.time() - last_who > WHO_EVERY:
                    last_who = time.time()
                    self._cmd(f"/who {self.room}", "who")
                np_ = r.now_playing_text() if r.on_air else ""
                np_ = "" if np_ in ("-", "") else np_
                if np_ and getattr(r.shown_source, "jingle_now", False):
                    np_ = last_np or ""  # a jingle is not a track: not said, not in the history
                if np_ and (not self.history or self.history[-1][1] != np_):
                    self.history.append((time.time(), np_))
                mode = self.s.get("chat_np") or "off"
                if not np_:
                    last_np = None
                elif mode == "track" and np_ != last_np:
                    if last_np is not None and self.joined and self.others():
                        self.say(self.line("rrc_np_show" if r.show_name else "rrc_np", now_playing=np_), auto=True)
                    last_np = np_
                elif mode == "every":
                    every = max(NP_MIN, int(self.s.get("chat_np_min") or 15)) * 60
                    if time.time() - last_np_t >= every:
                        last_np_t = time.time()
                        if self.joined and self.others():
                            self.say(self.line("rrc_np_show" if r.show_name else "rrc_np", now_playing=np_), auto=True)
                    last_np = np_
                else:
                    last_np = np_
                with r.lock:
                    lsts = [l for l in r.listeners.values() if l.state == "listening"]
                live = {l.link.link_id for l in lsts}
                for k in [k for k in greeted if k not in live]:
                    greeted.pop(k, None)
                if self.joined and not was_in:  # who was listening before the station came in is not greeted
                    greeted.update({k: True for k in live})
                was_in = self.joined
                for l in lsts:
                    k = l.link.link_id
                    if k in greeted or time.time() - l.since < GREET_AFTER:
                        continue
                    greeted[k] = True
                    if self.s.get("chat_greet") and self.joined:
                        who = l.user or "A new listener"
                        n = len(lsts)
                        self.say(self.line("rrc_greet", who=who, listeners=n), auto=True)
            except Exception as e:
                RNS.log(f"RRC chat: {e}", RNS.LOG_WARNING)
