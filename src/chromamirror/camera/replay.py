"""Paired stress tests. Keep frame-level results in memory only."""

from collections import Counter, defaultdict
from time import perf_counter

import numpy as np
from sklearn.metrics import f1_score

from ..common import CLASSES, write
from .color import CONDITIONS, perturb, shift
from . import OUT
from .frozen import validation
from .pipeline import quality, reject


def ratio(a, b):
    return float(a / b) if b else None


def quantiles(values):
    return (
        dict(zip(("p50", "p95"), map(float, np.percentile(values, [50, 95])))) if values else None
    )


def summary(rows, detail=True):
    """Each row contains the initial result, repeat result and optional known class."""
    ok = [b for a, b, y in rows if b.valid]
    paired = [(a, b) for a, b, y in rows if a.valid and b.valid]
    base = sum(a.valid for a, b, y in rows)
    same = sum(a.pair == b.pair for a, b in paired)
    flips = sum(a.ranking[0] != b.ranking[0] for a, b in paired)
    out = dict(
        attempts=len(rows),
        initial_valid=base,
        valid=len(ok),
        valid_rate=ratio(len(ok), len(rows)),
        rejected=len(rows) - len(ok),
        paired_valid=len(paired),
        pair_hits=same,
        exact_pair=ratio(same, len(paired)),
        return_initial=ratio(same, base),
        return_all=ratio(same, len(rows)),
        flips=flips,
        flip_rate=ratio(flips, len(paired)),
    )
    labeled = [(b, CLASSES[y]) for a, b, y in rows if b.valid and y is not None]
    if labeled:
        hits = sum(y in b.pair for b, y in labeled)
        out.update(
            eligible=len(labeled),
            top2_hits=hits,
            top2=hits / len(labeled),
            top1=sum(b.ranking[0] == y for b, y in labeled) / len(labeled),
            constant_top2=sum(y in ("Autumn", "Winter") for b, y in labeled) / len(labeled),
        )
        if detail:
            out["constant_pair_return_initial"] = ratio(len(paired), base)
            out["constant_pair_counts"] = {"Autumn/Winter": len(labeled)}
            out.update(
                macro_f1=float(
                    f1_score(
                        [y for _, y in labeled],
                        [b.ranking[0] for b, _ in labeled],
                        labels=CLASSES,
                        average="macro",
                        zero_division=0,
                    )
                ),
                seasons={
                    c: summary([row for row in rows if row[2] == i], False)
                    for i, c in enumerate(CLASSES)
                },
            )
    if detail:
        out.update(
            pair_counts=dict(Counter("/".join(sorted(b.pair)) for b in ok)),
            rejection_counts=dict(Counter(b.retry for _, b, _ in rows if not b.valid)),
            latency_ms=quantiles(
                [b.times_ms["total"] for _, b, _ in rows if "total" in b.times_ms]
            ),
            rejected_latency_ms=quantiles(
                [b.times_ms["total"] for _, b, _ in rows if not b.valid and "total" in b.times_ms]
            ),
            valid_latency_ms=quantiles([b.times_ms["total"] for b in ok if "total" in b.times_ms]),
            region_counts=dict(Counter(region for b in ok for region in b.regions)),
        )
        drift = [
            np.linalg.norm(np.subtract(a.skin_lab, b.skin_lab))
            for a, b in paired
            if b.skin_lab and a.skin_lab
        ]
        if drift:
            out["skin_drift_de76"] = quantiles(drift)
    return out


def isolated(pipe, key, rgb, support, regions, dx, parse_ms):
    start = perf_counter()
    extra = 0
    try:
        if key == "features":
            extra = parse_ms
            if regions is None:
                raise ValueError("No reliable original regions.")
            masks = {k: shift(v, dx) for k, v in regions.items()}
            quality(rgb, masks["skin"])
            reading = pipe.score(key, rgb, support, masks)
        else:
            quality(rgb, support)
            reading = pipe.score(key, rgb, support, verified=True)
    except ValueError as exc:
        reading = reject(str(exc))
    reading.times_ms["total"] = extra + 1000 * (perf_counter() - start)
    return reading


def masked(pipe):
    records = {k: defaultdict(list) for k in pipe.predict}
    clips = defaultdict(Counter)
    for n, (rgb, label) in enumerate(validation(), 1):
        support = rgb.any(2)
        start = perf_counter()
        regions = None
        if "features" in pipe.predict:
            try:
                _, regions = pipe.parser.parse(rgb, known=support)
            except ValueError:
                pass
        parse_ms = (perf_counter() - start) * 1000
        base = {}
        for condition, settings in CONDITIONS.items():
            x, mask, clipped, count = perturb(rgb, support, condition)
            clips[condition].update(clipped=clipped, pixels=count, cropped=count - int(mask.sum()))
            for key in pipe.predict:
                result = isolated(pipe, key, x, mask, regions, settings[-1], parse_ms)
                if condition == "original":
                    base[key] = result
                records[key][condition].append((base[key], result, label))
        if n % 100 == 0:
            print("Masked validation frames processed", n, flush=True)
    result = {
        k: {name: summary(rows) for name, rows in data.items()} for k, data in records.items()
    }
    result["pixels"] = {
        name: dict(**counts, clip_rate=counts["clipped"] / counts["pixels"])
        for name, counts in clips.items()
    }
    result["constant"] = {
        "pair": ["Autumn", "Winter"],
        "attempts": n,
        "pair_hits": n,
        "top2_hits": sum(y in (0, 3) for _, _, y in next(iter(records.values()))["original"]),
    }
    if len(records) == 2:
        result["matched"] = {}
        for name in CONDITIONS:
            left, right = records["features"][name], records["images"][name]
            matched = [(a, b) for a, b in zip(left, right) if all(x.valid for x in (a[0], b[0]))]
            result["matched"][name] = {
                k: summary([p[i] for p in matched], False)
                for i, k in enumerate(("features", "images"))
            }
    write(OUT / "masked.json", result)
    return result
