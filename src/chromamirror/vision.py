"""MobileNetV3-Small on verified masked images, with two exact geometric views."""

import time

import numpy as np
import torch
from torch import nn

from .audit import image_frame, rgb_image
from .common import CFG, RUN, sha
from .extra import WEIGHTS
from .models import criterion, device, mobile, partitions, prior, record, save

MEAN = [0.485, 0.456, 0.406]
STD = [0.229, 0.224, 0.225]
SCHEMA = {"shape": [3, 224, 224], "mode": "RGB", "scale": 255, "mean": MEAN, "std": STD}


def pixels(path):
    from PIL import Image

    with Image.open(path) as im:
        return torch.from_numpy(np.array(rgb_image(im))).permute(2, 0, 1)


def transform(batch, flips=None):
    if flips is not None:
        batch = torch.where(flips[:, None, None, None], batch.flip(3), batch)
    batch = batch.float() / 255
    return (batch - batch.new_tensor(MEAN)[None, :, None, None]) / batch.new_tensor(STD)[
        None, :, None, None
    ]


def configure(net, tune):
    net.requires_grad_(False).eval()
    net.classifier[-1].requires_grad_()
    net.classifier[-2].train()
    if tune:
        # Preserve the running statistics, including in the unfrozen layers.
        net.features[-2:].requires_grad_()


def embed(net, batch):
    return net.classifier[:2](net.avgpool(net.features(batch)).flatten(1))


def encoded(net, data, dev, flip=False):
    with torch.no_grad():
        batches = []
        for chunk in data.split(CFG["batch"]):
            x = transform(chunk.flip(3) if flip else chunk).to(dev)
            batches.append(embed(net, x).cpu())
        return torch.cat(batches)


def validate(net, data, dev, cached=None):
    net.eval()
    with torch.no_grad():
        if cached is not None:
            return net.classifier[-1](cached.to(dev)).softmax(1).cpu().numpy()
        return torch.cat(
            [net(transform(x).to(dev)).softmax(1).cpu() for x in data.split(CFG["batch"])]
        ).numpy()


def cpu_state(net):
    return {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}


def train():
    start = time.perf_counter()
    parts, digest = partitions("images")
    df = image_frame()
    y = df.target.to_numpy()
    seed, dev = CFG["image_seed"], device()
    torch.manual_seed(seed)
    net = mobile(pretrained=True).eval().to(dev)
    prior_name, prior_stats = prior("images", y, parts, digest, "fit")
    fit, val = parts["fit"], parts["validation"]
    train_data = torch.stack([pixels(df.path[i]) for i in fit])
    validation = torch.stack([pixels(df.path[i]) for i in val])
    labels = torch.tensor(y[fit], dtype=torch.long)
    weights = (len(fit) / (4 * torch.bincount(labels))).to(dev)
    resume = RUN / "vision_resume.pt"
    stamp = {"split_sha256": digest, "config": CFG, "imagenet_sha256": sha(WEIGHTS)}
    state = dict(curve=[], best=(-1, -np.inf), elapsed=0.0)
    if resume.exists():
        saved = torch.load(resume, weights_only=True, map_location="cpu")
        if saved["stamp"] == stamp:
            state = saved
            net.load_state_dict(state["current"])
    offset = state["elapsed"]
    head_epochs = CFG["head_epochs"]
    first = len(state["curve"])
    if first < head_epochs:
        print("Extracting frozen features", dev, flush=True)
        original = encoded(net, train_data, dev)
        mirror = encoded(net, train_data, dev, flip=True)
        val_features = encoded(net, validation, dev)
    for epoch in range(first, head_epochs + CFG["tune_epochs"]):
        tune = epoch >= head_epochs
        configure(net, tune)
        if epoch == first or epoch == head_epochs:
            if epoch == head_epochs:
                net.load_state_dict(state["best_state"])
            lr = CFG["lr"] * (0.1 if tune else 1)
            optimizer = torch.optim.AdamW([p for p in net.parameters() if p.requires_grad], lr=lr)
            if epoch == first and epoch not in (0, head_epochs):
                optimizer.load_state_dict(state["optimizer"])
        torch.manual_seed(seed + epoch + 1)
        total = torch.zeros((), device=dev)
        for idx in torch.randperm(len(fit)).split(CFG["batch"]):
            optimizer.zero_grad(set_to_none=True)
            flips = torch.rand(len(idx)) < 0.5
            if tune:
                logits = net(transform(train_data[idx], flips).to(dev))
            else:
                batch = torch.where(flips[:, None], mirror[idx], original[idx])
                logits = net.classifier[2:](batch.to(dev))
            loss = nn.functional.cross_entropy(logits, labels[idx].to(dev), weight=weights)
            loss.backward()
            optimizer.step()
            total += loss.detach() * len(idx)
        p = validate(net, validation, dev, None if tune else val_features)
        score = criterion(y[val], p)
        state["curve"].append(
            dict(
                phase="tune" if tune else "head",
                loss=total.item() / len(fit),
                validation_f1=score[0],
                validation_loss=-score[1],
            )
        )
        if score > state["best"]:
            state.update(best=score, epoch=epoch + 1, best_state=cpu_state(net))
        state.update(
            stamp=stamp,
            current=cpu_state(net),
            optimizer=optimizer.state_dict(),
            elapsed=offset + time.perf_counter() - start,
        )
        tmp = resume.with_suffix(".tmp")
        torch.save(state, tmp)
        tmp.replace(resume)
        print(epoch + 1, dev, score, round(state["elapsed"], 2), flush=True)
    net.load_state_dict(state["best_state"])
    probe = validate(net, validation[:16], dev)
    name = "images_mobile"
    save(
        name,
        dict(
            **stamp,
            kind="mobile",
            weights=state["best_state"],
            epoch=state["epoch"],
            seed=seed,
            input=SCHEMA,
            optimizer="AdamW",
            class_weights=weights.cpu()
        ),
        probe,
    )
    stats = dict(
        curve=state["curve"],
        seed=seed,
        epoch=state["epoch"],
        device=dev,
        seconds=state["elapsed"],
        validation_f1=state["best"][0],
        validation_loss=-state["best"][1],
    )
    record("images", {prior_name: prior_stats, name: stats}, {"mobile": name})
