"""Fetch the fixed public snapshot. Never trust a returned directory without a manifest."""

import hashlib
import json
import os
from pathlib import PurePosixPath
import re
import time

import requests

from .common import CFG, IMAGES, RUN, read, sha, write

REPO = "menes000/armocromia-12-season"
REV = "a65d0615b24c0d4ba1e8df446f7adcc653a4e501"
INDEX = IMAGES / ".pinned.json"
INDEX_DIGEST = "c63be0b4d209579399d0d9aa033711e82cd9190543565bbb489a696e424d0bea"


class HubSession(requests.Session):
    """Respect Hub rate windows on both API and file requests."""

    def send(self, request, **kwargs):
        for attempt in range(4):
            resp = super().send(request, **kwargs)
            if resp.status_code != 429 or attempt == 3:
                return resp
            delay = re.search(r"t=(\d+)", resp.headers.get("RateLimit", ""))
            seconds = int(delay[1] if delay else resp.headers.get("Retry-After", 300))
            resp.close()
            if seconds > 600:
                resp.raise_for_status()
            print(f"Hub rate limit, waiting {seconds+3}s", flush=True)
            time.sleep(seconds + 3)


def inventory(offline):
    if not INDEX.exists() and not offline:
        from huggingface_hub import HfApi

        record = HfApi().dataset_info(REPO, revision=REV, files_metadata=True, timeout=45)
        if record.sha != REV:
            raise ValueError("Wrong revision")
        files = {}
        for item in record.siblings:
            name = item.rfilename
            if name.startswith(("train/", "test/")) or name == "README.md":
                files[name] = item.lfs.sha256 if item.lfs else item.blob_id
        write(INDEX, {"revision": REV, "files": files})
    index = read(INDEX, {})
    if index.get("revision") != REV:
        raise ValueError("Missing pinned Hub index")
    files = index["files"]
    if hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest() != INDEX_DIGEST:
        raise ValueError("Unexpected Hub manifest")
    if len(files) != 4711 or "README.md" not in files:
        raise ValueError("Incomplete Hub index")
    for name in files:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or (IMAGES / name).is_symlink():
            raise ValueError("Unsafe Hub path")
    return files


def valid(file, digest):
    if not file.is_file():
        return False
    if len(digest) == 64:
        return sha(file) == digest
    body = file.read_bytes()
    return hashlib.sha1(f"blob {len(body)}\0".encode() + body).hexdigest() == digest


def fetch(offline=False):
    if not offline:
        os.environ["HF_HUB_DISABLE_XET"] = "1"
        from huggingface_hub import configure_http_backend, snapshot_download

        configure_http_backend(backend_factory=HubSession)
    files = inventory(offline)
    for attempt in range(4):
        missing = [n for n, digest in files.items() if not valid(IMAGES / n, digest)]
        write(RUN / "snapshot.json", {"revision": REV, "remaining": len(missing)})
        if not missing:
            return [IMAGES / n for n in sorted(files)]
        if offline or attempt == 3:
            raise ValueError("Incomplete or damaged snapshot")
        try:
            corrupt = any((IMAGES / n).exists() for n in missing)
            patterns = missing if corrupt else ["train/**", "test/**", "README.md"]
            snapshot_download(
                repo_id=REPO,
                repo_type="dataset",
                revision=REV,
                local_dir=IMAGES,
                max_workers=CFG["workers"],
                force_download=corrupt,
                allow_patterns=patterns,
                etag_timeout=30,
            )
        except requests.RequestException as exc:
            if attempt == 2 or getattr(exc.response, "status_code", 0) in (401, 403):
                raise
            time.sleep(3 * (attempt + 1))


if __name__ == "__main__":
    print(len(fetch()), "files verified")
