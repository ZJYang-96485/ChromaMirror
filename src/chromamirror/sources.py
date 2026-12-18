"""Keep access decisions and validation independent by source."""

from collections import Counter

import pandas as pd

from . import snapshot
from .audit import check_counts
from .common import DATA, IMAGES, RUN, read, write
from .download import LUMINA, PIN, TABLES, table
from .extra import FIG, date, failure, manifest

KEYS = ["lumina", "masked_faces", "deep_armocromia", "dast", "capstonea", "toronto", *FIG]
TERMS = "Scientific research only. No exhibition permission established."


def register(key, paths, source, revision, terms, errors, **extra):
    destination = RUN / f"{key}.json"
    status = ("partial" if paths else "unavailable") if errors else "acquired"
    prior = read(destination, {})
    values = manifest(paths)
    accessed = (
        prior["access_date"]
        if prior.get("manifest_sha256") == values["manifest_sha256"]
        else date()
    )
    info = dict(
        status=status,
        source=source,
        revision=revision,
        terms=terms,
        access_date=accessed,
        errors=errors,
        **extra,
        **values,
    )
    write(destination, info)
    return info


def lumina(offline):
    files, errors, counts = [], [], {}
    for path in TABLES:
        try:
            table(path, offline)
            frame = pd.read_csv(path)
            check_counts(frame, 4008)
            counts[path.stem] = dict(Counter(frame.partition))
            files.append(path)
        except Exception as exc:
            errors.append(f"{path.stem} {failure(exc)}")
    return register(
        "lumina",
        files,
        "https://github.com/" + LUMINA,
        PIN,
        "MIT repository. Derivative use treated conservatively. " + TERMS,
        errors,
        partitions=counts,
    )


def masked(offline):
    errors = []
    try:
        files = snapshot.fetch(offline)
    except Exception as exc:
        errors.append(failure(exc))
        try:
            index = snapshot.inventory(True)
        except ValueError:
            index = {}
        files = [IMAGES / n for n, h in index.items() if snapshot.valid(IMAGES / n, h)]
    return register(
        "masked_faces",
        files,
        "https://huggingface.co/datasets/" + snapshot.REPO,
        snapshot.REV,
        TERMS + " No commercial use. CelebA terms may also apply.",
        errors,
        partitions=dict(
            Counter(f.relative_to(IMAGES).parts[0] for f in files if f.suffix.lower() == ".png")
        ),
    )


def deep():
    files = [p for p in (DATA / "deep_armocromia").rglob("*") if p.is_file() and not p.is_symlink()]
    info = register(
        "deep_armocromia",
        files,
        "https://github.com/lorenzo-stacchio/Deep-Armocromia",
        "ECCV 2024 release",
        TERMS,
        [] if files else ["Password request pending"],
    )
    if not files:
        info.update(status="gated")
        write(RUN / "deep_armocromia.json", info)
    return info


def inventory():
    sources = {key: read(RUN / f"{key}.json", {"status": "unavailable"}) for key in KEYS}
    for key, family in [("lumina", "features"), ("masked_faces", "images")]:
        audit = read(RUN / f"{family}_audit.json")
        if audit and (
            sources[key]["status"] == "acquired"
            or (key == "lumina" and "features_30_per_region" in sources[key].get("partitions", {}))
        ):
            sources[key]["audit"] = audit
    write(RUN / "inventory.json", sources)
    return sources
