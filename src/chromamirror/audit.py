"""Source-specific checks, duplicate components and reproducible group holdouts."""

from collections import Counter
import hashlib
from itertools import combinations
import json

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit

from .common import CFG, CLASSES, IMAGES, RUN, TABLE, write
from .download import table
from .snapshot import fetch

REGIONS = ("skin", "hair", "eye")
FEATURES = [
    f"{channel}_{stat}_{region}"
    for region in REGIONS
    for channel in ("L", "a", "b", "ITA", "Chroma")
    for stat in ("mean", "std")
]
SUBTYPES = {
    "autumn": {"deep", "soft", "warm"},
    "spring": {"bright", "light", "warm"},
    "summer": {"light", "soft", "cool"},
    "winter": {"cool", "bright", "deep"},
}


def label(subtype):
    season, style = subtype.lower().split("_", 1)
    if style not in SUBTYPES.get(season, set()):
        raise ValueError("Unknown subtype")
    return CLASSES.index(season.title())


def check_counts(df, train):
    if df.partition.value_counts().to_dict() != {"train": train, "test": 912}:
        raise ValueError("Unexpected published partitions")
    df["target"] = df.season_subtype.map(label)
    if list(df.season) != [CLASSES[i] for i in df.target] or df.season_subtype.nunique() != 12:
        raise ValueError("Invalid season mapping")


def features(path=TABLE):
    table(path, offline=True)
    df = pd.read_csv(path)
    check_counts(df, 4008)
    if path == TABLE:
        df[FEATURES] = df[FEATURES].apply(pd.to_numeric, errors="raise")
        if np.isinf(df[FEATURES].to_numpy()).any():
            raise ValueError("Nonfinite feature")
    return df


def subject(value):
    if pd.isna(value):
        return None
    key = " ".join(value.casefold().split())
    return None if key in ("", "-", "unknown", "anonymous", "none", "na", "n/a") else key


def make_split(df, duplicates, identities, near=()):
    """Connect exact repeats and known subjects before excluding cross-test copies."""
    y = df.target.to_numpy()
    train = np.flatnonzero(df.partition == "train")
    test = np.flatnonzero(df.partition == "test")
    parents = list(range(len(df)))

    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    def join(i, j):
        parents[root(i)] = root(j)

    for field in (duplicates, identities):
        seen = {}
        for i, key in enumerate(field):
            if key is not None:
                join(i, seen.setdefault(key, i))
    # Exclude every training component reaching a test record, even through
    # a perceptual flag. No subjective identity matching is needed.
    for i, j in near:
        join(i, j)
    test_groups = {root(i) for i in test}
    keep = np.array([i for i in train if root(i) not in test_groups], dtype=int)
    held = set(test)
    groups = [root(i) for i in keep]
    frac = CFG["validation"]
    target = np.bincount(y[keep], minlength=4) * frac
    sampler = GroupShuffleSplit(n_splits=128, test_size=frac, random_state=CFG["split_seed"])

    def imbalance(pair):
        actual = np.bincount(y[keep[pair[1]]], minlength=4)
        return np.sum(abs(actual - target) / np.maximum(target, 1))

    a, b = min(sampler.split(keep, groups=groups), key=imbalance)
    parts = dict(published_train=train, fit=keep[a], validation=keep[b], test=test)
    split = {k: v.tolist() for k, v in parts.items()}
    test_keys = {duplicates[i] for i in test}
    stats = {
        "split_sha256": hashlib.sha256(json.dumps(split).encode()).hexdigest(),
        "counts": {k: np.bincount(y[v], minlength=4).tolist() for k, v in parts.items()},
        "subtypes": {
            p: dict(sorted(Counter(df.season_subtype.iloc[v]).items()))
            for p, v in (("train", train), ("test", test))
        },
        "exact_extra_copies": len(df) - len(set(duplicates)),
        "train_exact_in_test": sum(duplicates[i] in test_keys for i in train),
        "excluded_training": len(train) - len(keep),
        "near_pairs": len(near),
        "near_within_train": sum(i not in held and j not in held for i, j in near),
        "near_within_test": sum(i in held and j in held for i, j in near),
        "near_across_test": sum((i in held) != (j in held) for i, j in near),
    }
    return split, stats


def audit_features():
    df = features()
    ids = [subject(x) for x in df.person_name]
    # Preserve the full row's NaN pattern in an exact numeric fingerprint.
    keys = [row.tobytes() for row in df[FEATURES].to_numpy(dtype="<f8")]
    split, stats = make_split(df, keys, ids)
    stats.update(
        missing={
            r: int(df[FEATURES[n * 10 : n * 10 + 10]].isna().any(axis=1).sum())
            for n, r in enumerate(REGIONS)
        },
        unknown_ids={p: sum(ids[i] is None for i in split[p]) for p in ("published_train", "test")},
        distinct_known_keys=len(set(ids) - {None}),
        skin_extra_copies=int(df[FEATURES[:10]].duplicated().sum()),
    )
    write(RUN / "features_split.json", split)
    write(RUN / "features_audit.json", stats)
    return stats


def rgb_image(im):
    if im.size != (224, 224) or im.format != "PNG":
        raise ValueError("Unexpected dimensions or format")
    if im.mode == "RGB":
        return im
    if im.mode == "RGBA" and im.getextrema()[3] == (255, 255):
        return im.convert("RGB")
    raise ValueError("Unsupported image mode or transparency")


def image_info(path):
    from PIL import Image
    from scipy.fft import dctn

    with Image.open(path) as original:
        im = rgb_image(original)
        data = np.asarray(im)
        mask = ~data.any(axis=-1)
        if mask.all():
            raise ValueError("Empty mask foreground")
        gray = im.convert("L").resize((32, 32), Image.Resampling.LANCZOS)
        freq = dctn(np.asarray(gray, dtype=float), norm="ortho")[:8, :8].ravel()[1:]
        phash = int.from_bytes(np.packbits(freq > np.median(freq)).tobytes(), "big")
        return (
            hashlib.sha256(data.tobytes()).hexdigest(),
            phash,
            float(mask.mean()),
            data[~mask].mean(axis=0),
            original.mode,
        )


def near_pairs(hashes, exact):
    # At Hamming distance <=4 at least one of five disjoint bands is identical.
    candidates = set()
    for shift in range(0, 64, 13):
        buckets = {}
        for i, h in enumerate(hashes):
            buckets.setdefault((h >> shift) & 8191, []).append(i)
        for bucket in buckets.values():
            for i, j in combinations(bucket, 2):
                if exact[i] != exact[j] and (hashes[i] ^ hashes[j]).bit_count() <= 4:
                    candidates.add((i, j))
    return sorted(candidates)


def image_frame():
    files = fetch(offline=True)
    rows = []
    for path in files:
        if path == IMAGES / "README.md":
            continue
        p, subtype, _ = path.relative_to(IMAGES).parts
        rows.append((p, subtype, CLASSES[label(subtype)], str(path)))
    df = pd.DataFrame(rows, columns=["partition", "season_subtype", "season", "path"])
    check_counts(df, 3798)
    return df


def audit_images():
    df = image_frame()
    exact, perceptual, masks, colors, modes = zip(*(image_info(p) for p in df.path))
    near = near_pairs(perceptual, exact)
    split, stats = make_split(df, exact, [None] * len(df), near)
    stats.update(
        decoded=len(df),
        format="224x224 PNG, RGB after dropping fully opaque alpha",
        original_modes={
            p: dict(Counter(modes[i] for i in df.index[df.partition == p]))
            for p in ("train", "test")
        },
        without_black=sum(m == 0 for m in masks),
        mean_black=float(np.mean(masks)),
        mean_unmasked_rgb=np.mean(colors, axis=0).tolist(),
        exact_file_extra_copies=len(df)
        - len(
            set(
                h
                for name, h in json.loads((IMAGES / ".pinned.json").read_text())["files"].items()
                if name != "README.md"
            )
        ),
    )
    write(RUN / "near_pairs.json", near)
    write(RUN / "images_split.json", split)
    write(RUN / "images_audit.json", stats)
    return stats
