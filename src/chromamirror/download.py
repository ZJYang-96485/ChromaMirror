"""Bounded, atomic downloads. Keep payloads and raw hashes out of reports."""

import time
from pathlib import PurePosixPath
from zipfile import ZipFile
import stat

import requests

from .common import DATA, TABLE, sha

PIN = "63d3338078c27a3b2a89b340e0ad38d8f2c46388"
LUMINA = "nypoclary/armocromia-classical-ml"
TABLES = {
    TABLE: (2209486, "e678969686cc4893930ddb79401f58707d99bfa6e6d22a2bb0105d7dc4b30c9f"),
    DATA
    / "lumina/features_10_merged.csv": (
        728359,
        "d1ce98658a60a6c2f456bca889a001c354901ee950c118d9ac2051284d96caf4",
    ),
}


def members(z):
    files = z.infolist()
    if len(files) > 50000 or sum(f.file_size for f in files) > 2_000_000_000:
        raise ValueError("Oversized archive")
    for f in files:
        p = PurePosixPath(f.filename.replace("\\", "/"))
        if (
            p.is_absolute()
            or ".." in p.parts
            or ":" in f.filename
            or stat.S_ISLNK(f.external_attr >> 16)
            or f.file_size > 400_000_000
        ):
            raise ValueError("Unsafe archive")
    return files


def validate(path, size=None, digest=None, kind=None):
    if not path.is_file() or not path.stat().st_size:
        raise FileNotFoundError("Missing payload")
    if size is not None and path.stat().st_size != size:
        raise ValueError("Unexpected size")
    with path.open("rb") as f:
        head = f.read(4096).lstrip().lower()
    if (
        head.startswith((b"<", b"version https://git-lfs", b"sign in", b"login"))
        or b"<html" in head
        or b"<!doctype html" in head
    ):
        raise ValueError("HTML, login or LFS pointer")
    actual = sha(path)
    if digest and actual != digest:
        raise ValueError("SHA-256 mismatch")
    if kind in ("zip", "xlsx"):
        with ZipFile(path) as z:
            if not members(z) or z.testzip():
                raise ValueError("Invalid archive")
            if kind == "xlsx" and "xl/workbook.xml" not in z.namelist():
                raise ValueError("Not an Excel workbook")
    return actual


def download(
    url, path, *, size=None, digest=None, offline=False, headers=None, limit=500_000_000, kind=None
):
    if offline:
        return validate(path, size, digest, kind)
    if path.exists() and digest:
        try:
            return validate(path, size, digest, kind)
        except (ValueError, OSError):
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    for attempt in range(3):
        try:
            with requests.get(url, headers=headers, stream=True, timeout=(10, 60)) as resp:
                resp.raise_for_status()
                if "text/html" in resp.headers.get("Content-Type", ""):
                    raise ValueError("HTML response")
                with tmp.open("wb") as f:
                    for chunk in resp.iter_content(65536):
                        if f.tell() + len(chunk) > limit:
                            raise ValueError("Too large")
                        f.write(chunk)
            actual = validate(tmp, size, digest, kind)
            tmp.replace(path)
            return actual
        except requests.RequestException as exc:
            if attempt == 2 or getattr(exc.response, "status_code", 0) in (401, 403, 404):
                raise
            time.sleep(2**attempt)
        finally:
            tmp.unlink(missing_ok=True)


def table(path, offline=False):
    try:
        return download(
            f"https://raw.githubusercontent.com/{LUMINA}/{PIN}/data/{path.name}",
            path,
            size=TABLES[path][0],
            digest=TABLES[path][1],
            offline=offline,
        )
    except requests.RequestException:
        return download(
            f"https://api.github.com/repos/{LUMINA}/contents/data/{path.name}?ref={PIN}",
            path,
            size=TABLES[path][0],
            digest=TABLES[path][1],
            headers={"Accept": "application/vnd.github.raw+json"},
        )
