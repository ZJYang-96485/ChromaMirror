import hashlib
import json
import os
from pathlib import Path
import tomllib

CFG = tomllib.loads(Path("configs/cp01.toml").read_text())
DATA = Path(CFG["data"])
RUN = Path(CFG["run"])
CLASSES = ["Autumn", "Spring", "Summer", "Winter"]
TABLE = DATA / "lumina/features_30_per_region.csv"
IMAGES = DATA / "masked_faces"
for k, v in {
    "HF_HUB_DISABLE_TELEMETRY": "1",
    "HF_HUB_DISABLE_PROGRESS_BARS": "1",
    "HF_HUB_DOWNLOAD_TIMEOUT": "45",
    "WANDB_MODE": "disabled",
    "TORCH_HOME": ".cache/torch",
    "MPLCONFIGDIR": ".cache/mpl",
}.items():
    os.environ[k] = v


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def read(path, default=None):
    return json.loads(path.read_text()) if path.is_file() else default
