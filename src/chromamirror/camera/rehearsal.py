"""Per-visit state machine and anonymous, completed five-scan tallies."""

from collections import Counter
from dataclasses import dataclass, field
import math
from time import monotonic

from ..common import read, write
from . import OUT

# Local demonstration swatches. No claim of measured textile reflectance.
SWATCHES = {
    "A1": ("Autumn", "Terracotta", "#AC5235"),
    "A2": ("Autumn", "Olive", "#777E43"),
    "P1": ("Spring", "Sunflower", "#F5BB35"),
    "P2": ("Spring", "Coral", "#FA765B"),
    "S1": ("Summer", "Cornflower", "#829ED0"),
    "S2": ("Summer", "Heather", "#B986AB"),
    "W1": ("Winter", "Pine", "#066257"),
    "W2": ("Winter", "Berry", "#9C1257"),
}


@dataclass
class Visit:
    phase: str = "idle"
    suggestion: tuple = ()
    visible: list = field(default_factory=list)
    warm: bool = False
    choice: str = ""
    expires: float = 0.0

    def reset(self):
        self.__init__()

    def start(self, seasons, now=None):
        if self.phase != "idle" or len(set(seasons)) != 2:
            raise ValueError("Reset before starting a new comparison.")
        initial = tuple(next(k for k, v in SWATCHES.items() if v[0] == s) for s in seasons)
        self.suggestion = initial
        self.visible = list(initial)
        self.phase = "compare"
        self.expires = (monotonic() if now is None else now) + 120

    def act(self, action, value=None):
        if self.phase != "compare":
            raise ValueError("No active comparison")
        if action == "swap":
            self.visible.reverse()
        elif action == "light":
            self.warm = not self.warm
        elif action == "explore" and value in SWATCHES:
            if value not in self.visible:
                self.visible[1] = value
        elif action == "choose" and value in self.visible:
            self.choice = value
            self.phase = "chosen"
        else:
            raise ValueError("Invalid control")

    def timed_out(self, now):
        if self.expires and now >= self.expires:
            self.reset()
            return True
        return False


def agreement(values):
    return max(Counter(v for v in values if v).values(), default=0)


@dataclass
class Trial:
    # Only transient anonymous votes remain across resets within one five-scan trial.
    pairs: list = field(default_factory=list)
    firsts: list = field(default_factory=list)
    single_pairs: list = field(default_factory=list)
    single_firsts: list = field(default_factory=list)
    attempts: int = 0
    retries: int = 0
    failures: int = 0
    delays: Counter = field(default_factory=Counter)
    matches: int = 0
    comparable: int = 0

    def add(self, single, combined, seconds, retry=False, finish=True):
        self.attempts += 1
        self.retries += int(retry)
        if combined.valid:
            self.delays[math.ceil(seconds * 100)] += 1
        else:
            self.failures += 1
        if not finish:
            return
        if len(self.pairs) >= 5:
            raise ValueError("Trial complete")
        for r, pairs, tops in (
            (single, self.single_pairs, self.single_firsts),
            (combined, self.pairs, self.firsts),
        ):
            pairs.append(r.pair)
            tops.append(r.ranking[0] if r.valid else None)
        if single.valid and combined.valid:
            self.comparable += 1
            self.matches += int(single.pair == combined.pair)

    def save(self, options, folder=OUT):
        if len(self.pairs) != 5:
            raise ValueError("Five independent scans required")
        path = folder / f"physical_{options.path}.json"
        totals = read(path, {})

        def count(name, n):
            totals[name] = totals.get(name, 0) + n

        count("testers", 1)
        for k in ("attempts", "retries", "failures", "matches", "comparable"):
            count(k, getattr(self, k))
        for k in ("pairs", "firsts", "single_pairs", "single_firsts"):
            votes = getattr(self, k)
            totals.setdefault(k + "_of_five", [0] * 6)[agreement(votes)] += 1
            count(k + "_valid", sum(bool(v) for v in votes))
        for field_name in ("exposure_lock", "white_balance_lock"):
            count(field_name + "_" + getattr(options, field_name), 1)
        bins = totals.setdefault("latency_10ms_bins", {})
        for k, v in self.delays.items():
            bins[str(k)] = bins.get(str(k), 0) + v
        totals["usable_per_attempt"] = 1 - totals["failures"] / totals["attempts"]
        totals["final_usable"] = totals["pairs_valid"] / (totals["testers"] * 5)
        for pct in (50, 95):
            needed = math.ceil(sum(bins.values()) * pct / 100)
            for k in sorted(bins, key=int):
                needed -= bins[k]
                if needed <= 0:
                    totals[f"valid_p{pct}_seconds_upper"] = int(k) / 100
                    break
        write(path, totals)
        self.__init__()
