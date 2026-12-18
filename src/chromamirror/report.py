"""Aggregate-only exports. Local identifiers and sample predictions stay in runs/."""

import platform
import os

os.environ.setdefault("XDG_CACHE_HOME", os.path.abspath(".cache"))
import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.ticker import PercentFormatter, MaxNLocator
import numpy as np

from .common import CFG, CLASSES, RUN, read, write
from .sources import inventory
from .models import reusable

BLUE, TEAL, ORANGE = "#234577", "#04786E", "#AD4C21"
INK = "#172B3A"
plt.rcParams.update(
    {
        "font.size": 13,
        "axes.titlesize": 16,
        "axes.titleweight": "bold",
        "axes.titlepad": 14,
        "text.color": INK,
        "axes.labelcolor": INK,
        "xtick.color": INK,
        "ytick.color": INK,
        "axes.edgecolor": "#BAC6D2",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "svg.fonttype": "none",
        "svg.hashsalt": "chromamirror-cp01",
    }
)


def export(fig, folder, name):
    path = folder / f"{name}.svg"
    fig.savefig(path, bbox_inches="tight", pad_inches=0.25, metadata={"Date": None})
    path.write_text("\n".join(line.rstrip() for line in path.read_text().splitlines()) + "\n")
    plt.close(fig)


def matrix(ax, values, title):
    cm = np.array(values)
    rel = cm / np.maximum(cm.sum(1, keepdims=True), 1)
    edges = np.arange(5) - 0.5
    ax.pcolormesh(edges, edges, rel, cmap="Blues", vmin=0, vmax=1)
    ax.invert_yaxis()
    ax.set_aspect("equal")
    for i, j in np.ndindex(cm.shape):
        ax.text(
            j,
            i,
            str(cm[i, j]),
            va="center",
            ha="center",
            fontsize=16,
            color="white" if rel[i, j] >= 0.65 else INK,
        )
    ax.set(xticks=range(4), yticks=range(4), yticklabels=CLASSES, xlabel="Predicted season")
    ax.set_xticklabels(CLASSES, rotation=25, ha="right")
    ax.set_title(title)
    ax.tick_params(length=0, pad=8)


def panels(n, width, height):
    fig, axes = plt.subplots(1, n, figsize=(n * width, height), layout="constrained", squeeze=False)
    fig.get_layout_engine().set(wspace=0.05)
    return fig, axes[0]


def figures(metrics, inv, folder):
    folder.mkdir(parents=True, exist_ok=True)
    families = list(metrics)
    labels = {"features": "Lumina features", "images": "Masked portraits"}
    fig, axes = panels(len(families), 6.3, 4.6)
    for ax, key in zip(axes, families):
        counts = inv["lumina" if key == "features" else "masked_faces"]["audit"]["counts"]
        for j, (part, color) in enumerate(zip(("fit", "validation", "test"), (BLUE, TEAL, ORANGE))):
            bars = ax.bar(
                np.arange(4) + (j - 1) * 0.29,
                counts[part],
                width=0.275,
                color=color,
                label=part.capitalize(),
            )
            ax.bar_label(bars, padding=3, fontsize=12, rotation=90)
        ax.set(xticks=range(4), xticklabels=CLASSES, ylabel="Examples", ylim=(0, 1200))
        ax.set_title(labels[key])
        ax.legend(ncols=3, frameon=False, fontsize=12, loc="upper center")
    export(fig, folder, "balance")

    selected = []
    if "features" in families:
        chosen = metrics["features"]["selected"]
        selected.extend(
            [("features", chosen["skin"], "Skin MLP"), ("features", chosen["full"], "Full MLP")]
        )
    if "images" in families:
        selected.append(("images", "images_mobile", "MobileNetV3-Small"))
    fig, axes = panels(len(families), 7.5, 5.3)
    for ax, key in zip(axes, families):
        rows = [(key + "_fit_prior", "Frequency")]
        if key == "features":
            rows.extend(
                [("strict_skin_logit", "Skin logistic"), ("strict_full_logit", "Full logistic")]
            )
        rows.extend((name, title) for group, name, title in selected if group == key)
        y = np.arange(len(rows))
        for j, (stat, color) in enumerate(zip(("top1", "top2"), (BLUE, TEAL))):
            values = np.array([metrics[key]["test"][name][stat] for name, _ in rows]) * 100
            bars = ax.barh(
                y + (j - 0.5) * 0.34, values, height=0.31, label="Top " + str(j + 1), color=color
            )
            ax.bar_label(bars, fmt="%.1f%%", padding=4, fontsize=12)
        ax.set(
            yticks=y,
            yticklabels=[title for _, title in rows],
            xlim=(0, 104),
            ylim=(len(rows) - 0.4, -1.25),
        )
        ax.legend(ncols=2, frameon=False, loc="upper left")
        ax.xaxis.set_major_formatter(PercentFormatter())
        ax.set_title(labels[key] + " · held-out accuracy")
    export(fig, folder, "performance")

    fig, axes = panels(len(selected), 5.3, 5.2)
    for ax, (key, name, title) in zip(axes, selected):
        matrix(ax, metrics[key]["test"][name]["confusion"], title)
    axes[0].set_ylabel("Assigned season")
    export(fig, folder, "confusion")

    fig, axes = panels(len(selected), 5.5, 4.4)
    for ax, (key, name, title) in zip(axes, selected):
        stats = metrics[key]["runs"][name]
        curve = stats["curve"]
        epochs = np.arange(1, len(curve) + 1)
        ax.plot(epochs, [row["loss"] for row in curve], color=BLUE, label="Training", lw=2)
        ax.plot(
            epochs, [row["validation_loss"] for row in curve], color=TEAL, label="Validation", lw=2
        )
        ax.axvline(stats["epoch"], color=ORANGE, ls="--", label="Selected", lw=1.8)
        ax.set_title(title)
        ax.xaxis.set_major_locator(MaxNLocator(6, integer=True))
        ax.set(xlabel="Epoch", ylabel="Cross-entropy")
        ax.legend(frameon=False, fontsize=12)
    export(fig, folder, "curves")


def report():
    inv = inventory()
    metrics = {}
    for family, key in [("features", "lumina"), ("images", "masked_faces")]:
        if "audit" not in inv[key] or not reusable(family):
            continue
        results = [read(RUN / f"{family}_{stage}.json") for stage in ("train", "eval", "verify")]
        if (
            all(results)
            and results[0]["runs"].keys() == results[1]["test"].keys() == results[2].keys()
        ):
            metrics[family] = {**results[0], **results[1], "reload": results[2]}
    folder = RUN / "report"
    write(folder / "inventory.json", inv)
    write(
        folder / "metrics.json",
        dict(
            classes=CLASSES,
            config=CFG,
            python=platform.python_version(),
            system=platform.system(),
            release=platform.mac_ver()[0] or platform.release(),
            machine=platform.machine(),
            **metrics,
        ),
    )
    if metrics:
        figures(metrics, inv, folder / "figures")
