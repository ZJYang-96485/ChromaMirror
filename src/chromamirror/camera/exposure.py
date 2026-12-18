"""Within-camera exposure comparisons on the official public DAST example."""

from collections import defaultdict
import csv
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile

import numpy as np
from PIL import Image

from ..common import DATA, write
from ..download import validate
from ..extra import PINNED
from . import OUT
from .pipeline import ranked, reject
from .replay import summary


def burst(readings, min_valid=3):
    kept = [r for r in readings if r.valid]
    if len(kept) < min_valid:
        return reject(next((r.retry for r in readings if r.retry), "Hold still and retry."))
    combined = ranked(
        np.mean([r.probabilities for r in kept], axis=0), all(r.verified for r in kept), {}
    )
    if len(readings) == 5 and sum(r.pair == combined.pair for r in kept) < 3:
        return reject("Hold still under steady neutral light and retry.")
    return combined


def key(path):
    path = PurePosixPath(path)
    if path.name.endswith("-0.jpg"):
        path = path.with_name(path.name[:-6] + ".jpg")
    return path.parts[-4:]


def load_groups(archive):
    paths = [n for n in archive.namelist() if n.endswith(".jpg")]
    by_key = {key(n): n for n in paths}
    if len(by_key) != len(paths):
        raise ValueError("Ambiguous archive keys")
    metadata = next(n for n in archive.namelist() if n.endswith(".csv"))
    rows = list(csv.reader(archive.read(metadata).decode().splitlines(), delimiter=";"))
    if {key(r[3]) for r in rows} != set(by_key) or len(rows) != len(paths):
        raise ValueError("Unmatched DAST records")
    groups = defaultdict(lambda: defaultdict(list))
    missing = 0
    for row in rows:
        who, cam, level = row[0], row[8], row[9]
        if not who or not cam or not level:
            missing += 1
            continue
        groups[who, cam][level].append(by_key[key(row[3])])
    matched = {k: g for k, g in groups.items() if g["optimal"]}
    meta = dict(
        files=len(rows),
        subjects=len({r[0] for r in rows}),
        cameras=len({r[8] for r in rows if r[8]}),
        paired_groups=len(matched),
        paired_subjects=len({k[0] for k in matched}),
        paired_cameras=len({k[1] for k in matched}),
        missing_metadata=missing,
        no_nominal=len(rows)
        - missing
        - sum(len(fs) for g in matched.values() for fs in g.values()),
    )
    return matched, meta


def stress_frame(frame, offset):
    h, w = frame.shape[:2]
    canvas = np.full((h, w * 2, 3), 144, np.uint8)
    if offset:
        canvas[::40, :, :] = [75, 90, 135]
        canvas[:, ::50, :] = [190, 178, 120]
    x = round(w * (0.85 if offset else 0.5))
    canvas[:, x : x + w] = frame
    return canvas


def dast(pipe):
    path = DATA / "dast/example-data.zip"
    validate(path, digest=PINNED["dast"], kind="zip")
    records = {k: defaultdict(list) for k in pipe.predict}
    checks = defaultdict(int)
    nonface = np.full((240, 320, 3), 120, np.uint8)
    nonface[::4] = [150, 190, 205]
    for name, img in (("empty", None), ("no_face", nonface), ("blown", np.full_like(nonface, 255))):
        checks[name + "_rejected"] = int(all(not r.valid for r in pipe.scan(img).values()))
    with ZipFile(path) as archive:
        groups, meta = load_groups(archive)

        def rgb(file):
            with Image.open(BytesIO(archive.read(file))) as im:
                return np.array(im.convert("RGB"))

        for group in groups.values():
            first, second = map(rgb, group["optimal"])
            # Duplicate a nominal frame into a two-person layout. No identity matching.
            double = pipe.scan(np.concatenate([first, first], axis=1))
            checks["two_faces_rejected"] += int(all(not r.valid for r in double.values()))
            checks["two_faces_attempts"] += 1
            initial = pipe.scan(first)
            repeat = pipe.scan(second)
            conditions = {
                "nominal": initial,
                "second": repeat,
                "centered": pipe.scan(stress_frame(first, False)),
                "offset": pipe.scan(stress_frame(first, True)),
            }
            for level in ("ue2", "ue1", "oe1", "oe2"):
                if group[level]:
                    conditions[level] = pipe.scan(rgb(group[level][0]))
            for model, base in initial.items():
                for condition, values in conditions.items():
                    records[model][condition].append((base, values[model], None))
                # A two-shot simulation, not an independent physical five-scan trial.
                combined = burst([base, repeat[model]], min_valid=2)
                combined.times_ms["total"] = (
                    base.times_ms["total"] + repeat[model].times_ms["total"]
                )
                records[model]["two_shot"].append((base, combined, None))
    result = {
        k: {condition: summary(rows) for condition, rows in vals.items()}
        for k, vals in records.items()
    }
    result["inventory"] = meta
    result["negative_controls"] = dict(checks)
    write(OUT / "dast.json", result)
    return result
