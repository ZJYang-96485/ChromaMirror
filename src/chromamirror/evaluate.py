"""Read frozen checkpoints and verify against independent held-out predictions."""

import os
import subprocess
import sys
from time import perf_counter_ns

import numpy as np
import torch

from .audit import features, image_frame
from .common import RUN, read, write
from .models import MODELS, partitions, restore, reusable, scores


def offline():
    def guard(event, args):
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
            raise PermissionError("Network disabled for reload")

    os.environ["HF_HUB_OFFLINE"] = "1"
    sys.addaudithook(guard)


def batch(df, rows, pack):
    if pack["kind"] == "prior":
        return torch.empty((len(rows), 0))
    if pack["kind"] == "mobile":
        from .vision import pixels, transform, SCHEMA

        if SCHEMA != pack["input"]:
            raise ValueError("Schema mismatch")
        return transform(torch.stack([pixels(df.path[i]) for i in rows]))
    return torch.tensor(df.iloc[rows][pack["columns"]].to_numpy(dtype=float))


def latency(predict, x):
    times = []
    for _ in range(10):
        predict(x)
    for _ in range(100):
        start = perf_counter_ns()
        predict(x)
        times.append((perf_counter_ns() - start) / 1e6)
    median, p95 = np.percentile(times, [50, 95])
    return dict(cpu_median_ms=float(median), cpu_p95_ms=float(p95))


def summary(results):
    groups = {}
    for group in ("skin", "full"):
        for prefix in (f"pilot_{group}_mlp", f"strict_{group}_torch"):
            runs = [v for k, v in results.items() if k.startswith(prefix)]
            if len(runs) > 1:
                groups[prefix] = {
                    key: {
                        "mean": float(np.mean([v[key] for v in runs])),
                        "sd": float(np.std([v[key] for v in runs], ddof=1)),
                    }
                    for key in ("top1", "top2", "macro_f1")
                }
    return groups


@torch.inference_mode()
def run(family, verify=False):
    df = features() if family == "features" else image_frame()
    parts, digest = partitions(family)
    state = read(RUN / f"{family}_train.json")
    if not state or not state["selected"] or not reusable(family):
        raise ValueError("Run training before evaluation")
    result = {}
    for name in state["runs"]:
        pack, predict = restore(name, digest)
        if verify:
            subset = "test" if pack.get("partition") == "published_train" else "validation"
            rows = parts[subset][:16]
            x = batch(df, rows, pack)
            p = predict(x).numpy()
            expected = np.load(MODELS / f"{name}.npy", allow_pickle=False)
            scores(df.target.to_numpy()[rows], p)
            tol = 1e-4 if pack["kind"] == "mobile" else 1e-5
            np.testing.assert_allclose(p, expected, atol=tol, rtol=0)
            result[name] = dict(
                max_abs_error=float(np.abs(p - expected).max()),
                tolerance=tol,
                **latency(predict, x[:1]),
            )
        else:
            rows = parts["test"]
            p = np.concatenate(
                [
                    predict(batch(df, rows[i : i + 64], pack)).numpy()
                    for i in range(0, len(rows), 64)
                ]
            )
            result[name] = scores(df.target.to_numpy()[rows], p)
    if verify:
        write(RUN / f"{family}_verify.json", result)
    else:
        write(RUN / f"{family}_eval.json", dict(test=result, across_seeds=summary(result)))
    print(family, "verified" if verify else "evaluated", len(result), flush=True)


def verify_in_subprocess(family):
    subprocess.run([sys.executable, "-m", "chromamirror.evaluate", family, "verify"], check=True)


if __name__ == "__main__":
    offline()
    run(sys.argv[1], "verify" in sys.argv)
