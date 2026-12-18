"""Publish only aggregate experiment results to the local run directory."""

import platform
from importlib.metadata import version

import matplotlib

matplotlib.use("Agg")
import numpy as np
from matplotlib import pyplot as plt
from matplotlib.ticker import PercentFormatter

from ..common import CLASSES, read, write
from ..report import export
from .color import MILD
from . import OUT

DISPLAY = {"features": ("Region MLP", "#A74925"), "images": ("MobileNet", "#086B68")}
LABELS = {
    "minus_half": "−0.5 EV",
    "plus_half": "+0.5 EV",
    "red_gain": "Red +10%, blue −10%",
    "blue_gain": "Blue +10%, red −10%",
    "left": "Left 8 px",
    "right": "Right 8 px",
    "minus_one": "−1 EV",
    "plus_one": "+1 EV",
    "combined": "Combined",
}


def stability(data, folder):
    fig, ax = plt.subplots(figsize=(11.2, 6.6), layout="constrained")
    y = np.arange(len(LABELS))
    ax.axvline(90, color="#536477", ls="--", lw=1.3)
    ax.axhline(5.5, color="#A8B7C0", lw=1)
    for (key, (title, color)), delta in zip(DISPLAY.items(), [-0.18, 0.18]):
        v = [100 * data[key][n]["return_initial"] for n in LABELS]
        bars = ax.barh(y + delta, v, height=0.32, color=color, label=title)
        ax.bar_label(bars, fmt="%.1f%%", padding=4, fontsize=12)
    ax.set(
        yticks=y,
        yticklabels=list(LABELS.values()),
        ylim=(8.6, -0.8),
        xlim=(0, 112),
        xlabel="Initially usable examples returning the same unordered pair",
    )
    ax.xaxis.set_major_formatter(PercentFormatter())
    ax.set_title("Shortlist stability on masked validation images", loc="left", pad=51)
    ax.legend(frameon=False, ncols=2, bbox_to_anchor=(0, 1.105), loc="upper left", borderaxespad=0)
    ax.text(90, -1.13, "90% target", ha="center", color="#536477", fontsize=12)
    export(fig, folder, "cp02-stability")


def comparison(data, folder):
    fig, axes = plt.subplots(1, 2, figsize=(13.2, 6.8), layout="constrained")
    conditions = ["original", *LABELS]
    labels = ["Original", *LABELS.values()]
    y = np.arange(len(labels))
    for (key, (title, color)), delta in zip(DISPLAY.items(), [-0.16, 0.16]):
        rows = [data[key][name] for name in conditions]
        axes[0].barh(
            y + delta, [100 * r["valid_rate"] for r in rows], height=0.29, label=title, color=color
        )
        a = [r["latency_ms"]["p50"] for r in rows]
        b = [r["latency_ms"]["p95"] for r in rows]
        axes[1].hlines(y + delta, a, b, color=color, lw=2)
        axes[1].scatter(a, y + delta, c=color, s=32, marker="o")
        axes[1].scatter(b, y + delta, c=color, s=62, marker="|", linewidths=2)
    axes[0].set_title("Usable attempts", loc="left")
    axes[0].xaxis.set_major_formatter(PercentFormatter())
    axes[0].set_xlabel("Of 567 attempts per condition")
    axes[0].legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.065), ncols=2)
    axes[1].set_title("Processing time per attempt", loc="left")
    axes[1].set_xlabel("Milliseconds   •   dot = p50, tick = p95")
    for i, ax in enumerate(axes):
        ax.set(yticks=y, yticklabels=labels if not i else [], ylim=(len(y) - 0.4, -0.65))
        ax.grid(axis="x", color="#DDE4EA")
        ax.set_axisbelow(True)
    export(fig, folder, "cp02-coverage")


def render():
    status = read(OUT / "status.json", {})
    if status.get("errors") or status.get("scope") != "all":
        raise SystemExit("Complete ./cp02 replay before exporting a combined report.")
    d = read(OUT / "masked.json")
    folder = OUT / "report"
    report = dict(
        classes=CLASSES,
        platform=[platform.system(), platform.machine(), platform.mac_ver()[0]],
        python=platform.python_version(),
        versions={
            k: version(k)
            for k in ("torch", "torchvision", "mediapipe", "opencv-contrib-python", "numpy")
        },
        mild=list(MILD),
        pair_target=0.9,
        physical="pending",
        frozen={k: read(OUT / f"{k}_verified.json") for k in DISPLAY},
        artificial_card=read(OUT / "patches.json"),
        dast=read(OUT / "dast.json"),
        masked=d,
    )
    write(folder / "cp02-metrics.json", report)
    stability(d, folder)
    comparison(d, folder)
    print("Aggregate results in", folder)
