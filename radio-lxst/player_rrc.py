"""The player in an RRC room: a peer that joins, reads and writes. It never registers the room, sets its
topic or speaks on its own: that is the station's job (station_rrc.StationChat, which this reuses for
the link to the hub and the protocol)."""

import re
import threading
import time

import station_rrc as sr


class _Me:
    """What StationChat reads from its radio: identity, storage folder (heard hubs), name."""

    def __init__(self, identity, storage):
        self.identity, self.storage, self.name = identity, storage, ""


class PlayerChat(sr.StationChat):
    ANSWERS = False  # a listener never answers !commands
    def __init__(self, identity, storage, settings, version):
        self.version = version
        super().__init__(_Me(identity, storage), settings)

    def client_version(self):
        return self.version

    @property
    def room(self):
        return sr.norm_room(self.s.get("chat_room"))

    @property
    def nick(self):
        n = (self.s.get("chat_nick") or self.s.get("nick") or "listener").strip() or "listener"
        while len(n.encode("utf-8")) > sr.NICK_MAX:
            n = n[:-1]
        return n

    def apply(self, now=False):
        """After a settings change: connect, move to another hub or room, or leave.
        now = try again at once when not in (Join pressed while waiting to retry)."""
        hub, room = sr.hub_hash(self.s.get("chat_hub")), self.room
        want = (hub, room) if self.s.get("chat_on") and hub and room else None
        if want == self.want and not (now and want and not self.joined):
            return
        self._shut()
        self.want = want
        if not want:
            self.state = "off" if not self.s.get("chat_on") else "no hub set" if not hub else "no room set"
            return
        if not self.cbor_ok:
            self.state = "needs cbor2: pip install cbor2"
            return
        self.gen += 1
        threading.Thread(target=self._run, args=(self.gen,), daemon=True).start()

    def _on_joined_self(self):
        self.joined = True
        self.state = "in"
        self.add("notice", "", f"in #{self.room} on {self.hub_name or 'the hub'} as {self.nick}")
        self._who_quiet = True
        self._cmd(f"/who {self.room}", "who")

    def keep_room(self):
        pass  # the room is the station's

    def _hub_error(self, room, text):
        gone = re.match(r"^(kicked|banned) from (\S+)", text)
        if gone and sr.norm_room(gone.group(2)) == self.room:
            # a listener sent out stays out: no joining again on its own
            self.joined = False
            self.members = []
            self.state = f"{gone.group(1)} from #{self.room}"
            self.add("error", "", text)
            return
        super()._hub_error(room, text)

    def _watch_loop(self):
        last_who = time.time()
        while True:
            time.sleep(5)
            if self.joined and time.time() - last_who > sr.WHO_EVERY:
                last_who = time.time()
                self._cmd(f"/who {self.room}", "who")
