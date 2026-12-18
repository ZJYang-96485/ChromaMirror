"""Access only public auxiliary files or an explicitly authorized export."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
from zipfile import ZipFile

import requests

from .common import DATA, RUN, read, sha, write
from .download import download, members

DAST = "48c4d9aee9ca0ca5e288b82dcb136927ece04b39"
TORONTO = "https://www.dgp.toronto.edu/~donovan/cfcolor/"
ROBO = "capstonea-9fv4r/personal-color"
FIG = {"perrett_2021": "14596905", "perrett_2023": "20795986"}
PINNED = {
    "imagenet": "047dcff4addef86ea5bc2eff13c9614dc11f47ab1160d0a71a25e7db994f4e1f",
    "toronto": "47c07095642cfab3c2eeab366a5d152b07783cbb5af390cbfda7d7c13db4b54c",
    "dast": "96cfc50fe4d0c48f937235f2c4cea0f2a8e0e4868e514a0ad673575458b3526e",
}
WEIGHTS = DATA / "imagenet/mobilenet_v3_small-047dcff4.pth"


def date():
    return datetime.now(timezone.utc).date().isoformat()


def failure(exc):
    status = getattr(getattr(exc, "response", None), "status_code", None)
    return type(exc).__name__ + (f" HTTP {status}" if status else "")


def manifest(paths):
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(f"{p.as_posix()} {sha(p)}\n".encode())
    return {
        "files": len(paths),
        "bytes": sum(p.stat().st_size for p in paths),
        "manifest_sha256": h.hexdigest(),
    }


def archive(path, key):
    with ZipFile(path) as z:
        files = [f for f in members(z) if not f.is_dir() and "__MACOSX" not in f.filename]
        counts = Counter(Path(f.filename).suffix.lower() or "other" for f in files)
        info = {
            "formats": dict(sorted(counts.items())),
            "uncompressed_bytes": sum(f.file_size for f in files),
        }
        if key == "dast":
            headers, measurements = set(), 0
            for file in files:
                if file.filename.endswith(".cmf"):
                    lines = z.read(file).decode("latin1").splitlines()
                    headers.update(c.strip() for c in lines[2].split("\t"))
                    measurements += len(lines[3:])
                elif file.filename.endswith(".csv"):
                    info["metadata_rows"] = len(z.read(file).splitlines())
            info.update(colorimeter_fields=sorted(headers), measurements=measurements)
        if key == "toronto":
            from io import BytesIO
            from scipy.io import whosmat

            info["ratings_shapes"] = {
                name: shape
                for f in files
                if f.filename.endswith(".mat")
                for name, shape, _ in whosmat(BytesIO(z.read(f)))
                if name in ("testRatings", "train_vec", "test_vec", "probe_vec")
            }
        return info


def fetch_one(key, offline=False):
    root = DATA / key
    state = RUN / f"{key}.json"
    prior = read(state, {})
    if (
        offline
        and key == "capstonea"
        and not (root / "export.zip").is_file()
        and prior.get("status") == "gated"
    ):
        print(key, "gated (offline)", flush=True)
        return
    info = {}
    hashes = read(root / ".hashes.json", {})
    paths, errors = [], []

    def collect(url, path, size=None, md5=None):
        digest = download(
            url,
            path,
            size=size,
            digest=PINNED.get(key, hashes.get(path.name)),
            offline=offline or not url,
            kind=path.suffix[1:],
        )
        if md5 and hashlib.md5(path.read_bytes()).hexdigest() != md5:
            raise ValueError("Figshare checksum")
        hashes[path.name] = digest
        write(root / ".hashes.json", hashes)
        paths.append(path)

    try:
        if key == "imagenet":
            collect("https://download.pytorch.org/models/" + WEIGHTS.name, WEIGHTS)
        elif key in FIG:
            api = f"https://api.figshare.com/v2/articles/{FIG[key]}/versions/1"
            info.update(
                source=api,
                revision="1",
                terms="Public v1. No license value in v1 API. Verify reuse before distribution.",
            )
            meta = DATA / f"{key}.json"
            if not meta.exists() and not offline:
                download(api, meta, limit=2_000_000)
            rec = read(meta)
            if (
                not rec
                or str(rec["id"]) != FIG[key]
                or not rec["is_public"]
                or rec.get("is_embargoed")
            ):
                raise ValueError("Missing or nonpublic record")
            if rec["version"] != 1 or not rec["files"]:
                raise ValueError("Wrong or empty version")
            for file in rec["files"]:
                ext = Path(file["name"]).suffix.lower()
                if ext not in (".csv", ".xlsx") or file["is_link_only"]:
                    continue
                try:
                    if (
                        file["download_url"]
                        != f"https://ndownloader.figshare.com/files/{int(file['id'])}"
                    ):
                        raise ValueError("Unexpected file link")
                    collect(
                        file["download_url"],
                        root / (str(file["id"]) + ext),
                        file["size"],
                        file["computed_md5"],
                    )
                except Exception as exc:
                    errors.append(failure(exc))
            info["formats"] = dict(Counter(p.suffix for p in paths))
        else:
            if key == "dast":
                url = f"https://raw.githubusercontent.com/dasec/DAST-SkinTone-database/{DAST}/example-data.zip"
                info.update(
                    source=url,
                    revision=DAST,
                    terms="Public example only. Full set by request. Calibration only.",
                )
            elif key == "toronto":
                url = TORONTO + "cfcolor.zip"
                info.update(
                    source=TORONTO,
                    revision="linked cfcolor.zip",
                    terms="Retain original copyright notice and link. Preference research only.",
                )
            elif key == "capstonea":
                info.update(
                    source=f"https://universe.roboflow.com/{ROBO}/dataset/1",
                    revision="1",
                    terms="CC BY 4.0 as listed. Overlap and provenance review pending.",
                    source_images=230,
                    augmented_version_files=531,
                )
                url = None
                if not offline and not (root / "export.zip").exists():
                    response = requests.get(
                        f"https://api.roboflow.com/{ROBO}/1/folder",
                        params={"api_key": os.getenv("ROBOFLOW_API_KEY")},
                        timeout=30,
                    )
                    response.raise_for_status()
                    url = response.json()["export"]["link"]
            path = root / ("export.zip" if key == "capstonea" else url.split("/")[-1])
            collect(url, path)
            info.update(archive(path, key))
    except Exception as exc:
        errors.append(failure(exc) + (f" ({exc})" if type(exc) is ValueError else ""))
    status = ("partial" if errors else "acquired") if paths else "unavailable"
    if key == "capstonea" and not paths and any(e.endswith(("401", "403")) for e in errors):
        status = "gated"
    info.update(status=status, errors=errors, **manifest(paths))
    info["access_date"] = (
        prior["access_date"] if prior.get("manifest_sha256") == info["manifest_sha256"] else date()
    )
    write(state, info)
    print(key, status, errors, flush=True)


def extras(offline=False):
    with ThreadPoolExecutor(4) as pool:
        list(
            pool.map(
                lambda k: fetch_one(k, offline), ["imagenet", "dast", "toronto", "capstonea", *FIG]
            )
        )
