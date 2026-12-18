"""Read-only access to the exact CP01 selection. Never run a CP01 writer."""

from pathlib import Path

import numpy as np
import torch

from ..audit import FEATURES, features, label
from ..common import IMAGES, RUN, CLASSES, read, sha
from ..evaluate import batch
from ..models import MODELS, partitions, restore, scores
from ..snapshot import inventory, valid
from ..vision import SCHEMA, pixels

NAMES = {"features": "strict_full_torch_2", "images": "images_mobile"}


def frozen(family, name=None):
    split, digest = partitions(family)
    receipt = read(RUN / f"{family}_receipt.json")
    name = name or NAMES[family]
    path = MODELS / (name + ".pt")
    if digest != receipt["split"] or sha(path) != receipt["files"][path.name]:
        raise ValueError("CP01 receipt mismatch")
    return restore(name, digest)


def validation():
    index = inventory(True)
    files = sorted(n for n in index if n.endswith(".png"))
    rows = partitions("images")[0]["validation"]
    if any(not files[i].startswith("train/") for i in rows):
        raise ValueError("Expected training partition only")
    for i in rows:
        file = IMAGES / files[i]
        if not valid(file, index[files[i]]):
            raise ValueError("Validation image checksum mismatch")
        yield pixels(file).permute(1, 2, 0).numpy(), label(file.parent.name)


def prior_check(family, split, y, key):
    counts = np.bincount(y[split[key]], minlength=4)
    order = np.argsort(-counts, kind="stable")
    pack, _ = frozen(family, f"{family}_{key}_prior")
    np.testing.assert_allclose(pack["prior"].numpy(), counts / counts.sum())
    test = y[split["test"]]
    return dict(
        counts=counts.tolist(),
        classes=[CLASSES[i] for i in order[:2]],
        historical_n=len(test),
        historical_top1_hits=int((test == order[0]).sum()),
        historical_top2_hits=int(np.isin(test, order[:2]).sum()),
    )


@torch.inference_mode()
def verify(family):
    split, digest = partitions(family)
    name = NAMES[family]
    record = read(Path("docs/metrics.json"))[family]
    source = "lumina" if family == "features" else "masked_faces"
    if digest != read(Path("docs/inventory.json"))[source]["audit"]["split_sha256"]:
        raise ValueError("Split differs from CP01")
    run = record["runs"][name]
    candidates = {
        k: v
        for k, v in record["runs"].items()
        if k.startswith("strict_full_torch_") or k == "images_mobile"
    }

    def rank(r):
        return r["validation_f1"], -r["validation_loss"]

    if (
        max(candidates, key=lambda k: rank(candidates[k])) != name
        or name not in record["selected"].values()
    ):
        raise ValueError("Unexpected representative")
    pack, predict = frozen(family)
    if (
        pack["epoch"] != run["epoch"]
        or max(range(len(run["curve"])), key=lambda i: rank(run["curve"][i])) + 1 != pack["epoch"]
    ):
        raise ValueError("Selection mismatch")
    result = dict(
        checkpoint=name,
        epoch=run["epoch"],
        seed=run["seed"],
        split_sha256=digest,
        validation_f1=run["validation_f1"],
    )
    if family == "features":
        if pack["columns"] != FEATURES:
            raise ValueError("Unexpected input order")
        df = features()
        y = df.target.to_numpy()
        probe = predict(batch(df, split["validation"][:16], pack)).numpy()
        test = split["test"]
        p = predict(batch(df, test, pack)).numpy()
        hits = int((np.argsort(-p)[:, :2] == y[test, None]).any(1).sum())
        if hits != 766 or len(test) != 912:
            raise ValueError("Historical inference mismatch")
        result.update(
            historical_full_hits=hits,
            historical_full_n=len(test),
            published_train=prior_check(family, split, y, "published_train"),
        )
    else:
        from ..vision import transform

        if pack["input"] != SCHEMA:
            raise ValueError("Unexpected tensor preprocessing")
        files = sorted(n for n in inventory(True) if n.endswith(".png"))
        y = np.array([label(Path(n).parent.name) for n in files])
        # Use only existing partition labels for the historical constant baseline.
        preds = []
        for rgb, _ in validation():
            x = torch.from_numpy(rgb).permute(2, 0, 1)[None]
            preds.append(predict(transform(x)).numpy()[0])
        probe = np.array(preds[:16])
        result["validation"] = scores(y[split["validation"]], np.array(preds))
        if abs(result["validation"]["macro_f1"] - run["validation_f1"]) > 1e-6:
            raise ValueError("Validation reconstruction mismatch")
    result["fit"] = prior_check(family, split, y, "fit")
    cached = np.load(MODELS / (name + ".npy"), allow_pickle=False)
    np.testing.assert_allclose(probe, cached, atol=1e-4, rtol=0)
    result["probe_max_error"] = float(abs(probe - cached).max())
    return result
