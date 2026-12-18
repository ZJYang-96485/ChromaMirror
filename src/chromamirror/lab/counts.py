"""Fixed denominators and private, anonymous histogram arithmetic."""

from collections import Counter
from dataclasses import dataclass, field
import json
import math
import re
from pathlib import Path

from ..camera.rehearsal import Trial, agreement
from ..common import read, write
from . import OUT


def audit():
    doc = read(Path("docs/cp02-metrics.json"))
    results = {}
    for condition in doc["mild"]:
        s = doc["masked"]["images"][condition]
        n = s["initial_valid"]
        hits = s["pair_hits"]
        changed = s["paired_valid"] - hits
        rejected = n - s["paired_valid"]
        if (
            n != 565
            or s["attempts"] != 567
            or min(hits, changed, rejected) < 0
            or hits + changed + rejected != 565
            or rejected > s["rejected"]
        ):
            raise ValueError("Broken CP02 cohort")
        results[condition] = dict(
            same=hits,
            changed=changed,
            rejected=rejected,
            shortfall=max(0, 509 - hits),
            all_rejected=s["rejected"],
            jointly_valid=s["paired_valid"],
            ceiling=s["paired_valid"] / n,
        )
    return results


def percentile(bins, pct):
    needed = math.ceil(sum(bins.values()) * pct / 100)
    if not needed:
        return None
    for k in sorted(bins, key=int):
        needed -= bins[k]
        if needed <= 0:
            return int(k) / 100


def difference(current, previous):
    """Subtract additive counts only, including sparse histogram buckets."""
    if isinstance(current, dict):
        if not set(previous) <= set(current):
            raise ValueError("Snapshot is newer than totals.")
        return {
            k: difference(v, previous.get(k, {} if isinstance(v, dict) else 0))
            for k, v in current.items()
        }
    if isinstance(current, list):
        return [
            difference(v, p) for v, p in zip(current, previous or [0] * len(current), strict=True)
        ]
    if not isinstance(current, int) or current < previous:
        raise ValueError("Counter decreased or is not additive.")
    return current - previous


def rates(raw):
    n = raw.get("testers", 0)
    if not n:
        return dict(testers=0, status="pending")
    attempts = raw["attempts"]
    scans = 5 * n
    valid = attempts - raw["failures"]
    first = scans - raw["retries"]
    if not (
        attempts == scans + raw["retries"]
        and 0 <= first <= valid <= scans
        and valid
        == raw["pairs_valid"]
        == sum(raw["latency_10ms_bins"].values())
        == sum(raw["display_10ms_bins"].values())
        and sum(raw["pairs_of_five"]) == sum(raw["firsts_of_five"]) == n
    ):
        raise ValueError("Inconsistent pilot counts")
    result = dict(
        testers=n,
        scans=scans,
        attempts=attempts,
        retries=raw["retries"],
        first_pass_usable=first / scans,
        usable_per_attempt=valid / attempts,
        final_usable=valid / scans,
        retry_successes=valid - first,
        pair_five_of_five=raw["pairs_of_five"][5] / n,
        first_five_of_five=raw["firsts_of_five"][5] / n,
        first_pass_pair_five_of_five=raw["initial_pairs_of_five"][5] / n,
        first_pass_first_five_of_five=raw["initial_firsts_of_five"][5] / n,
    )
    for k, name in (("latency", "valid"), ("display", "display")):
        for pct in (50, 95):
            result[f"{name}_p{pct}_seconds_upper"] = percentile(raw[k + "_10ms_bins"], pct)
    return result


def merge(total, values):
    for k, v in values.items():
        if isinstance(v, dict):
            merge(total.setdefault(k, {}), v)
        elif isinstance(v, list):
            prev = total.get(k, [0] * len(v))
            total[k] = [a + b for a, b in zip(prev, v, strict=True)]
        else:
            total[k] = total.get(k, 0) + v


@dataclass
class PilotTrial(Trial):
    initial_pairs: list = field(default_factory=list)
    initial_firsts: list = field(default_factory=list)
    display: Counter = field(default_factory=Counter)
    diagnostics: Counter = field(default_factory=Counter)

    def record(self, single, result, seconds, retry):
        if not retry:
            self.initial_pairs.append(result.pair)
            self.initial_firsts.append(result.ranking[0] if result.valid else None)
        repeat = not result.valid and not retry
        self.add(single, result, seconds, retry, finish=not repeat)
        return repeat

    def displayed(self, seconds):
        self.display[math.ceil(seconds * 100)] += 1

    def counts(self, options):
        if len(self.pairs) != 5 or len(self.initial_pairs) != 5:
            raise ValueError("Five independent scans required")
        counts = dict(
            testers=1,
            attempts=self.attempts,
            retries=self.retries,
            failures=self.failures,
            matches=self.matches,
            comparable=self.comparable,
            diagnostics=dict(self.diagnostics),
        )
        for key in (
            "pairs",
            "firsts",
            "single_pairs",
            "single_firsts",
            "initial_pairs",
            "initial_firsts",
        ):
            votes = getattr(self, key)
            counts[key + "_of_five"] = [int(i == agreement(votes)) for i in range(6)]
            counts[key + "_valid"] = sum(bool(v) for v in votes)
        for key in ("exposure_lock", "white_balance_lock"):
            counts[key + "_" + getattr(options, key)] = 1
        for key, bins in (("latency", self.delays), ("display", self.display)):
            counts[key + "_10ms_bins"] = {str(k): v for k, v in bins.items()}
        rates(counts)
        return counts

    def save(self, options, folder=OUT):
        path = folder / options.mode / "physical_images.json"
        # Preserve CP02 fields, but exclude derived rates when accumulating.
        raw = additive(read(path, {}))
        merge(raw, self.counts(options))
        write(path, {**raw, **rates(raw)})
        self.__init__()


def additive(data):
    derived = set(rates(data)) - {"testers", "attempts", "retries"}
    return {k: v for k, v in data.items() if k not in derived}


def interrupted(mode, folder=OUT):
    path = folder / mode / "incomplete.json"
    write(path, {"incomplete": 1 + read(path, {}).get("incomplete", 0)})


def totals(args, folder=OUT):
    base = folder / args.mode
    current = additive(read(base / "physical_images.json", {}))
    incomplete = read(base / "incomplete.json", {"incomplete": 0})
    name = args.snapshot or args.since
    if name is not None:
        if not re.fullmatch("[a-zA-Z0-9_-]{1,36}", name):
            raise SystemExit("Choose a short anonymous batch label.")
        path = base / "snapshots" / (name + ".json")
        if args.snapshot is not None:
            if path.exists():
                raise SystemExit("Snapshot already exists.")
            write(path, dict(completed=current, interrupted=incomplete))
        else:
            old = read(path)
            if old is None:
                raise SystemExit("Unknown snapshot.")
            current = difference(current, old["completed"])
            incomplete = difference(incomplete, old["interrupted"])
    print(
        json.dumps(
            dict(mode=args.mode, **incomplete, summary=rates(current), counts=current), indent=2
        )
    )
