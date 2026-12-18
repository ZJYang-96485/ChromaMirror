"""Serializable, data-free inference with a fixed output order."""

import hashlib
import json
import time

import numpy as np
import torch
from torch import nn
from sklearn.metrics import confusion_matrix, f1_score, log_loss, recall_score

from .common import CLASSES, CFG, RUN, read, sha, write

MODELS = RUN / "models"
torch.set_num_threads(CFG["threads"])


def device():
    if torch.cuda.is_available():
        return "cuda"
    return "mps" if torch.backends.mps.is_available() else "cpu"


def scores(y, p):
    if p.shape != (len(y), 4) or not np.isfinite(p).all() or np.any(p < 0):
        raise ValueError("Invalid scores")
    np.testing.assert_allclose(p.sum(1), 1, atol=1e-5)
    ranked = np.argsort(-p, axis=1, kind="stable")[:, :2]
    if (ranked[:, 0] == ranked[:, 1]).any():
        raise ValueError("Repeated prediction")
    pred = ranked[:, 0]
    kw = dict(labels=range(4), zero_division=0)
    return {
        "n": len(y),
        "top1": float(np.mean(y == pred)),
        "top2": float(np.mean((ranked == y[:, None]).any(1))),
        "macro_f1": float(f1_score(y, pred, average="macro", **kw)),
        "recall": recall_score(y, pred, average=None, **kw).tolist(),
        "confusion": confusion_matrix(y, pred, labels=range(4)).tolist(),
    }


def criterion(y, p):
    f1 = scores(y, p)["macro_f1"]
    normalized = p.astype(float)
    normalized /= normalized.sum(1, keepdims=True)
    return f1, -float(log_loss(y, normalized, labels=range(4)))


def mlp(dim):
    return nn.Sequential(
        nn.Linear(dim, 64),
        nn.ReLU(),
        nn.Dropout(0.2),
        nn.Linear(64, 32),
        nn.ReLU(),
        nn.Dropout(0.2),
        nn.Linear(32, 4),
    )


def mobile(pretrained=False):
    from torchvision.models import mobilenet_v3_small
    from .extra import WEIGHTS, PINNED
    from .download import validate

    net = mobilenet_v3_small(weights=None)
    if pretrained:
        validate(WEIGHTS, digest=PINNED["imagenet"])
        net.load_state_dict(torch.load(WEIGHTS, weights_only=True, map_location="cpu"))
    net.classifier[-1] = nn.Linear(net.classifier[-1].in_features, 4)
    return net


def save(name, payload, probe):
    MODELS.mkdir(parents=True, exist_ok=True)
    payload.update(classes=CLASSES, config=CFG)
    tmp = MODELS / f"{name}.tmp"
    torch.save(payload, tmp)
    tmp.replace(MODELS / f"{name}.pt")
    # Reference output from the original in-memory estimator. Local only.
    np.save(MODELS / f"{name}.npy", probe)


def restore(name, digest):
    pack = torch.load(MODELS / f"{name}.pt", map_location="cpu", weights_only=True)
    if pack["classes"] != CLASSES or pack["split_sha256"] != digest:
        raise ValueError("Incompatible checkpoint")
    kind = pack["kind"]
    if kind == "mobile":
        model = mobile()
        model.load_state_dict(pack["weights"])
        model.eval()
        return pack, lambda x: model(x).softmax(1)
    if kind == "prior":
        return pack, lambda x: pack["prior"].expand(len(x), -1)
    if kind == "torch":
        model = mlp(len(pack["columns"]))
        model.load_state_dict(pack["weights"])
        model.eval()

    def predict(x):
        data = (torch.where(x.isnan(), pack["median"], x) - pack["mean"]) / pack["scale"]
        if kind == "torch":
            return model(data.float()).softmax(1)
        for i, (weight, bias) in enumerate(pack["layers"]):
            data = (data.relu() if i else data) @ weight + bias
        return data.softmax(1)

    return pack, predict


def partitions(family):
    split = read(RUN / f"{family}_split.json")
    digest = hashlib.sha256(json.dumps(split).encode()).hexdigest()
    if digest != read(RUN / f"{family}_audit.json")["split_sha256"]:
        raise ValueError("Split changed")
    return split, digest


def record(family, runs, selected):
    write(RUN / f"{family}_train.json", {"runs": runs, "selected": selected})


def prior(family, y, parts, digest, key):
    start = time.perf_counter()
    name = f"{family}_{key}_prior"
    freq = np.bincount(y[parts[key]], minlength=4) / len(parts[key])
    save(
        name,
        {
            "prior": torch.tensor(freq),
            "kind": "prior",
            "split_sha256": digest,
            "input": "batch length",
            "partition": key,
        },
        np.tile(freq, (16, 1)),
    )
    return name, dict(
        seconds=time.perf_counter() - start,
        device="cpu",
        fixed_top_two=[CLASSES[i] for i in np.argsort(-freq, kind="stable")[:2]],
    )


def reusable(family):
    state = read(RUN / f"{family}_train.json", {})
    if not state.get("selected"):
        return False
    receipt = read(RUN / f"{family}_receipt.json", {})
    if receipt.get("config") != CFG or receipt.get("split") != partitions(family)[1]:
        return False
    return receipt["files"] == checkpoint_hashes(state)


def checkpoint_hashes(state):
    return {
        p.name: sha(p)
        for name in state["runs"]
        for ext in (".pt", ".npy")
        if (p := MODELS / (name + ext)).is_file()
    }


def seal(family):
    state = read(RUN / f"{family}_train.json")
    digests = checkpoint_hashes(state)
    if not state["selected"] or len(digests) != 2 * len(state["runs"]):
        raise ValueError("Incomplete checkpoint set")
    write(
        RUN / f"{family}_receipt.json", dict(config=CFG, split=partitions(family)[1], files=digests)
    )
    write(RUN / f"{family}_verify.json", {})
    write(RUN / f"{family}_eval.json", {})
