"""Pilot replication and strictly held-out feature experiments."""

import time

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
import torch
from torch import nn

from .audit import FEATURES, features
from .common import CFG
from .models import criterion, device, mlp, partitions, prior, record, save


def preprocess(x, rows):
    fill = SimpleImputer(strategy="median").fit(x[rows])
    clean = fill.transform(x)
    scale = StandardScaler().fit(clean[rows])
    return scale.transform(clean), dict(
        median=torch.tensor(fill.statistics_),
        mean=torch.tensor(scale.mean_),
        scale=torch.tensor(scale.scale_),
    )


def train_torch(x, y, split, seed, dev):
    torch.manual_seed(seed)
    model = mlp(x.shape[1]).to(dev)
    optimizer = torch.optim.AdamW(model.parameters(), lr=CFG["lr"])
    fit, val = split["fit"], split["validation"]
    tx = torch.tensor(x, dtype=torch.float32, device=dev)
    ty = torch.tensor(y, dtype=torch.long, device=dev)
    inputs, labels = tx[fit], ty[fit]
    valid = tx[val]
    history = []
    best = (-1, -np.inf)
    for epoch in range(1, CFG["epochs"] + 1):
        model.train()
        total = torch.zeros((), device=dev)
        for idx in torch.randperm(len(fit)).split(CFG["batch"]):
            optimizer.zero_grad(set_to_none=True)
            loss = nn.functional.cross_entropy(model(inputs[idx]), labels[idx])
            loss.backward()
            optimizer.step()
            total += loss.detach() * len(idx)
        model.eval()
        with torch.no_grad():
            p = model(valid).softmax(1).cpu().numpy()
        score = criterion(y[val], p)
        history.append(
            dict(loss=total.item() / len(fit), validation_f1=score[0], validation_loss=-score[1])
        )
        if score > best:
            best, chosen = score, epoch
            state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        if epoch - chosen >= CFG["patience"]:
            break
    model.load_state_dict(state)
    with torch.no_grad():
        probe = model(tx[split["validation"][:16]]).softmax(1).cpu().numpy()
    return (
        state,
        probe,
        dict(
            seed=seed,
            device=dev,
            curve=history,
            epoch=chosen,
            validation_f1=best[0],
            validation_loss=-best[1],
        ),
    )


@threadpool_limits.wrap(limits=1, user_api="blas")
def train():
    df = features()
    split, digest = partitions("features")
    y = df.target.to_numpy()
    runs, selected = {}, {}
    dev = device()
    for key in ["published_train", "fit"]:
        pilot = key == "published_train"
        prior_name, runs_prior = prior("features", y, split, digest, key)
        runs[prior_name] = runs_prior
        for group, columns in [("skin", FEATURES[:10]), ("full", FEATURES)]:
            prefix = ("pilot" if pilot else "strict") + "_" + group
            rows = split[key]
            x, pre = preprocess(df[columns].to_numpy(dtype=float), rows)
            meta = dict(**pre, split_sha256=digest, columns=columns, partition=key)
            estimators = {"logit": LogisticRegression(max_iter=1000)}
            if pilot:
                for seed in range(5):
                    estimators[f"mlp_{seed}"] = MLPClassifier(
                        hidden_layer_sizes=(64, 32),
                        activation="relu",
                        solver="adam",
                        alpha=0.01,
                        batch_size=64,
                        max_iter=300,
                        early_stopping=True,
                        validation_fraction=0.15,
                        n_iter_no_change=15,
                        random_state=seed,
                    )
            for suffix, estimator in estimators.items():
                name = f"{prefix}_{suffix}"
                start = time.perf_counter()
                estimator.fit(x[rows], y[rows])
                stats = dict(device="cpu", seconds=time.perf_counter() - start)
                if suffix == "logit":
                    layers = [(torch.tensor(estimator.coef_.T), torch.tensor(estimator.intercept_))]
                else:
                    layers = [
                        (torch.tensor(w), torch.tensor(b))
                        for w, b in zip(estimator.coefs_, estimator.intercepts_)
                    ]
                    stats.update(
                        seed=estimator.random_state,
                        loss=estimator.loss_curve_,
                        internal_accuracy=estimator.validation_scores_,
                    )
                save(
                    name,
                    dict(**meta, kind="sklearn", layers=layers, settings=estimator.get_params()),
                    estimator.predict_proba(x[split["test" if pilot else "validation"][:16]]),
                )
                runs[name] = stats
            if not pilot:
                best = (-1, -np.inf)
                for seed in CFG["seeds"]:
                    name = f"{prefix}_torch_{seed}"
                    start = time.perf_counter()
                    state, probe, stats = train_torch(x, y, split, seed, dev)
                    stats.update(seconds=time.perf_counter() - start)
                    save(
                        name,
                        dict(
                            **meta,
                            kind="torch",
                            weights=state,
                            seed=seed,
                            epoch=stats["epoch"],
                            hidden=[64, 32],
                            dropout=0.2,
                            optimizer="AdamW",
                        ),
                        probe,
                    )
                    runs[name] = stats
                    score = (stats["validation_f1"], -stats["validation_loss"])
                    if score > best:
                        best, selected[group] = score, name
                    print(name, dev, stats["epoch"], score, flush=True)
            record("features", runs, selected)
