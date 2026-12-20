"""The lamp and fabric are separate controls. An operator can only acknowledge
one change at a time. Acknowledgements are manual, never sensor measurements.
"""
from itertools import combinations
from time import monotonic
from .assets import PALETTES

STARTER = ("A1", "P1", "S1", "W1")
ALL = STARTER + ("A2", "P2", "S2", "W2")
IDLE = 120
LOADING = {"load_a": 0, "load_b": 1, "return_a": 0}
AFTER_LOAD = {"load_a": "show_a", "load_b": "neutral_vote", "return_a": "warm_vote"}
VOTING = ("neutral_vote", "warm_vote")
ANSWERS = ("tie", "skip")
# Original crop, CP03 report, same 565 initially usable validation inputs.
# Each row gives unchanged shortlist, changed shortlist, rejected repeat.
MODEL = {"brighter": (413, 33, 119), "darker": (531, 34, 0)}


def label(k):
    if k in PALETTES:
        return k + "  " + PALETTES[k]["name"]
    return {"tie": "Both equally", "skip": "No pick", None: "None"}[k]


def rotated(ids, n):
    """Show every pair once per cycle and reverse the order on the next."""
    pairs = tuple(combinations(ids, 2))
    cycle, pos = divmod(n, len(pairs))
    return pairs[pos][::-1] if cycle % 2 else pairs[pos]


def tint(color, warm):
    if not warm:
        return color
    gains = (1.08, .94, .74)
    return "#" + "".join(f"{min(255, round(int(color[i:i+2],16)*gain)):02X}"
                         for i, gain in zip((1, 3, 5), gains))


class Session:
    """In-memory station. Only visit totals, inventory and rotation survive reset."""
    def __init__(self, booth=False, ids=STARTER, clock=monotonic):
        self.booth = booth
        self.clock = clock
        self.ids = tuple(ids)
        if (not 2 <= len(self.ids) <= len(ALL) or len(set(self.ids)) != len(self.ids)
                or not set(self.ids).issubset(ALL)):
            raise ValueError("Select at least two distinct stocked IDs from " + ", ".join(ALL))
        self.counter = self.completed = self.in_target = 0
        self.total_seconds = 0.
        self._closing = None
        self.clear()

    def clear(self):
        self.phase = "check" if self.booth else "home"
        self.locked = ()
        self.current = self.first = self.second = None
        self.warm = False  # Never assume the lamp is neutral while in 'check'.
        self.started = self.deadline = None
        self.warning = ""
        self.condition = "brighter"

    @property
    def pair(self):
        return self.locked or rotated(self.ids, self.counter)

    @property
    def target(self):
        return self.pair[LOADING[self.phase]] if self.phase in LOADING else None

    @property
    def result_id(self):
        # Never turn a pass or a tie into an inferred favorite.
        return self.second if self.second in self.locked else None

    def expire(self):
        if self.deadline is not None and self.clock() >= self.deadline:
            self.clear()
            return True
        return False

    def _record(self):
        if self._closing is None:
            return
        elapsed = self.clock() - self._closing
        self.completed += 1
        self.total_seconds += elapsed
        self.in_target += int(60 <= elapsed <= 120)
        self._closing = None

    def _load(self, state):
        self.phase = state
        if not self.booth:
            self._position(self.target)

    def _position(self, tag):
        if tag != self.target:
            self.warning = f"Expected {self.target}. Reposition the fabric and read its tag again."
            return
        self.current = tag
        self.phase = AFTER_LOAD[self.phase]
        self.warning = ""

    def actions(self, host=False):
        """List exactly what this surface is permitted to do right now."""
        p = self.phase
        if host:
            if not self.booth:
                return ()
            if p == "check":
                return ("ready",)
            if p in LOADING:
                return tuple("tag:" + k for k in self.ids) + ("tag:other", "cancel")
            if p == "switch":
                return ("warm", "cancel")
            # Hosts may echo a visitor's spoken choice using the same key order.
            return self.actions(False) if p != "home" else ("start", "cancel")
        if p == "check":
            return ()
        if p == "home":
            return ("start",)
        if p in LOADING:
            return ("cancel",)
        if p in ("show_a", "show_b"):
            return ("next", "cancel")
        if p in VOTING:
            return tuple("pick:" + k for k in self.pair + ANSWERS) + ("cancel",)
        if p == "switch":
            return ("cancel",) if self.booth else ("warm", "cancel")
        if p == "result":
            return ("done", "ai", "cancel")
        if p == "ai":
            return ("back", "contrast", "done", "cancel")
        raise RuntimeError(p)

    def act(self, action, host=False):
        if self.expire():
            return False
        if action not in self.actions(host):
            raise ValueError("That action is not available on this screen.")
        p = self.phase
        if action == "cancel":
            self.clear()
        elif action == "ready":
            self._record()
            self.phase = "home"
        elif action == "start":
            self.locked = self.pair
            self.counter += 1
            self.started = self.clock()
            self._load("load_a")
        elif action.startswith("tag:"):
            self._position(action[4:])
        elif action == "next":
            self._load("load_b" if p == "show_a" else "return_a")
        elif action.startswith("pick:"):
            if p == "neutral_vote":
                self.first = action[5:]
                self.phase = "switch"
            else:
                self.second = action[5:]
                self.phase = "result"
        elif action == "warm":
            if self.current != self.pair[1]:
                raise ValueError("Hold the second tag in place through the lamp change.")
            self.warm = True
            self.phase = "show_b"
        elif action == "ai":
            self.phase = "ai"
        elif action == "back":
            self.phase = "result"
        elif action == "contrast":
            self.condition = "darker" if self.condition == "brighter" else "brighter"
        elif action == "done":
            self._closing = self.started
            self.clear()
            if not self.booth:
                self._record()
        if self.started is not None:
            self.deadline = self.clock() + IDLE
        return True
