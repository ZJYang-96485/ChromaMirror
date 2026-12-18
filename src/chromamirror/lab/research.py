"""Paired validation only. No fitted parameters or frame-level output."""

from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image

from ..camera.color import CONDITIONS, MILD, perturb, correct
from ..camera.exposure import burst, load_groups, stress_frame
from ..camera.frozen import validation
from ..camera.pipeline import Pipeline
from ..camera.replay import summary, ratio
from ..common import DATA, read, write
from ..download import validate
from ..extra import PINNED
from ..models import MODELS
from . import OUT
from .counts import audit
from .measurement import check_card, clipping, measure

METHODS = ("baseline", "centered_eyes")


def fixed(rows):
    n = len(rows)
    paired = [(a, b) for a, b in rows if a.valid and b.valid]
    same = sum(a.pair == b.pair for a, b in paired)
    changed = len(paired) - same
    lost = sum(not a.valid for a, b in rows)
    rejected = sum(a.valid and not b.valid for a, b in rows)
    if same + changed + rejected + lost != n:
        raise ValueError("Broken repeat partition")
    return dict(
        n=n,
        same=same,
        changed=changed,
        rejected=rejected,
        lost_reference=lost,
        missing=lost + rejected,
        rejection_counts=dict(Counter(b.retry for a, b in rows if a.valid and not b.valid)),
        lost_counts=dict(Counter(a.retry for a, b in rows if not a.valid)),
        jointly_valid=len(paired),
        agreement=ratio(same, len(paired)),
        pair_return=ratio(same, n),
        flips=sum(a.ranking[0] != b.ranking[0] for a, b in paired),
    )


def aggregate(rows, pixels, condition):
    # A row contains both methods' clean references and both repeat readings.
    cohort = [(a, b) for a, b, y in rows if a[0].valid]
    matched = [(a, b, y) for a, b, y in rows if all(r.valid for r in a + b)]
    out = {}
    for i, name in enumerate(METHODS):
        trial = summary([(a[i], b[i], y) for a, b, y in rows])
        if "seasons" in trial:
            trial["recall"] = {k: v.get("top1") for k, v in trial.pop("seasons").items()}
        for field in ("region_counts", "latency_ms", "skin_drift_de76"):
            trial.pop(field, None)
        own = fixed([(a[i], b[i]) for a, b in cohort])
        own["return_all"] = ratio(own["same"], len(rows))
        own["constant_pair_return"] = ratio(own["jointly_valid"], len(cohort))
        if condition in MILD:
            own["shortfall"] = max(0, 509 - own["same"])
        trial.update(
            fixed=own,
            vs_original=fixed([(a[0], b[i]) for a, b in cohort]),
            matched=fixed([(a[i], b[i]) for a, b, y in matched]),
            clipping=dict(pixels[i]),
            single_pair=len(trial["pair_counts"]) == 1,
        )
        if matched and matched[0][2] is not None:
            sub = summary([(a[i], b[i], y) for a, b, y in matched])
            trial["matched"].update(
                {k: sub[k] for k in ("top1", "top2", "macro_f1", "pair_counts", "constant_top2")}
            )
            trial["matched"]["recall"] = {k: v.get("top1") for k, v in sub["seasons"].items()}
        out[name] = trial
    if "top2_hits" in out["baseline"]:
        out["label_hit_delta"] = out["centered_eyes"]["top2_hits"] - out["baseline"]["top2_hits"]
    return out


class Experiment:
    def __init__(self, pipe):
        self.pipe = pipe
        self.records = defaultdict(list)
        self.pixels = defaultdict(lambda: [Counter(), Counter()])

    def add(self, key, frame, reference=None, label=None, mask=None):
        values = tuple(
            measure(self.pipe, frame, mask, bool(i), self.pixels[key][i]) for i in range(2)
        )
        self.records[key].append((reference or values, values, label))
        return values

    def finish(self, source):
        out = {}
        for key, rows in self.records.items():
            out[key] = aggregate(rows, self.pixels[key], key)
            for field in (
                "attempts",
                "initial_valid",
                "valid",
                "paired_valid",
                "pair_hits",
                "flips",
                "pair_counts",
                "top2_hits",
                "macro_f1",
            ):
                if field not in source[key]:
                    continue
                if out[key]["baseline"][field] != source[key][field]:
                    raise ValueError(f"CP02 mismatch for {key} {field}")
        return out


def masked(pipe, prior):
    exp = Experiment(pipe)
    probes = []
    for n, (rgb, label) in enumerate(validation(), 1):
        reference = None
        support = rgb.any(2)
        for key in CONDITIONS:
            x, mask, _, _ = perturb(rgb, support, key)
            values = exp.add(key, x, reference, label, mask)
            if key == "original":
                reference = values
                if n <= 16:
                    probes.append(pipe.score("images", x, mask).probabilities)
        if n % 100 == 0:
            print("Validation frames", n, flush=True)
    cached = np.load(MODELS / "images_mobile.npy", allow_pickle=False)
    np.testing.assert_allclose(probes, cached, atol=1e-4, rtol=0)
    results = exp.finish(prior)
    return dict(
        scope="isolated foreground",
        correction="identity, no card",
        probe_max_error=float(np.max(np.abs(np.array(probes) - cached))),
        conditions=results,
    )


def dast(pipe, prior):
    exp = Experiment(pipe)
    path = DATA / "dast/example-data.zip"
    validate(path, digest=PINNED["dast"], kind="zip")
    blank = np.full((240, 320, 3), 120, np.uint8)
    blank[::4] = [150, 190, 205]
    checks = Counter()

    def negative(key, x):
        checks[key] += int(
            all(not measure(pipe, x, None, a, Counter()).valid for a in (False, True))
        )

    negative("empty", None)
    negative("no_face", blank)
    negative("blown", np.full_like(blank, 255))
    with ZipFile(path) as archive:
        groups, meta = load_groups(archive)

        def load(file):
            with Image.open(BytesIO(archive.read(file))) as im:
                return np.array(im.convert("RGB"))

        for group in groups.values():
            first, second = map(load, group["optimal"])
            negative("two_faces", np.concatenate([first, first], axis=1))
            ref = exp.add("nominal", first)
            other = exp.add("second", second, ref)
            # CP02 diagnostic only. These two frames are reused, never a retry.
            combo = []
            for a, b in zip(ref, other):
                reading = burst([a, b], min_valid=2)
                reading.times_ms["total"] = a.times_ms["total"] + b.times_ms["total"]
                combo.append(reading)
            exp.records["two_shot"].append((ref, tuple(combo), None))
            for offset in (False, True):
                exp.add("offset" if offset else "centered", stress_frame(first, offset), ref)
            for key in ("ue2", "ue1", "oe1", "oe2"):
                if group[key]:
                    exp.add(key, load(group[key][0]), ref)
    exp.pixels["two_shot"] = [a + b for a, b in zip(exp.pixels["nominal"], exp.pixels["second"])]
    return dict(
        scope="segmented skin",
        correction="identity, no card",
        inventory=meta,
        negative_rejections=dict(checks),
        conditions=exp.finish(prior),
    )


def fixtures():
    # Independently specified card and scene values, never an inverse stress transform.
    scene = np.repeat(
        np.array([[[255, 225, 170], [225, 140, 90], [140, 120, 90], [80, 75, 65]]], np.uint8),
        400,
        axis=0,
    )
    support = np.ones(scene.shape[:2], bool)
    out = {}
    for name, value in (("even", 118), ("dim", 95), ("glare", 118), ("uneven", 118)):
        card = np.full((40, 40, 3), value, np.uint8)
        if name == "glare":
            card[0, 0] = 255
        if name == "uneven":
            card[:20] = 50
        out[name] = {}
        for guided in (False, True):
            try:
                fixed_rgb = correct(scene, check_card(card, guided))
                px = clipping(scene, fixed_rgb, support)
                result = dict(
                    accepted=True,
                    **px,
                    warning=guided and max(px["before"], px["after"]) > 0.25 * px["pixels"],
                )
            except ValueError:
                result = dict(accepted=False)
            out[name]["guided" if guided else "baseline"] = result
    return out


def run():
    prior = read(Path("docs/cp02-metrics.json"))
    write(OUT / "baseline.json", audit())
    write(OUT / "card-fixtures.json", fixtures())
    pipe = Pipeline(["images"])
    try:
        write(OUT / "masked.json", masked(pipe, prior["masked"]["images"]))
        print("Validation matches CP02. Checking DAST.", flush=True)
        write(OUT / "dast.json", dast(pipe, prior["dast"]["images"]))
    finally:
        pipe.close()
    print("DAST matches CP02.")
