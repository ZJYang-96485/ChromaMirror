"""Publish only offline aggregates. Local pilot counters are outside this allowlist."""

from ..camera.color import MILD
from ..common import write, read
from ..report import plt, export, INK, TEAL, BLUE, ORANGE
from . import OUT
from .counts import audit

LABELS = ("−0.5 EV", "+0.5 EV", "Red gain", "Blue gain", "Left 8 px", "Right 8 px")
GOLD = "#F5B846"
GRAY = "#506271"


def header(fig, title, description):
    fig.text(
        0.02,
        0.97,
        "CHROMAMIRROR     /     CP03      •      OFFLINE VALIDATION",
        color=TEAL,
        weight="bold",
        size=11,
    )
    fig.text(0.02, 0.88, title, size=22, weight="bold")
    fig.text(0.02, 0.816, description, color=GRAY, size=13)


def outcomes(folder, baseline):
    fig = plt.figure(figsize=(12, 6))
    header(
        fig,
        "What changed on the second reading?",
        "Frozen MobileNet   /   565 originally usable portraits per condition   /   509 matches needed for 90%",
    )
    ax = fig.add_axes([0.02, 0.1, 0.96, 0.67])
    ax.set(xlim=(-120, 930), ylim=(-0.8, 6.2))
    ax.axis("off")
    for x, t, color in [
        (613, "Same", TEAL),
        (705, "Changed", "#865A00"),
        (816, "Rejected", ORANGE),
        (913, "Gap", INK),
    ]:
        ax.text(x, 5.65, t, ha="center", weight="bold", color=color, size=12)
    for y, key, label in zip(reversed(range(6)), MILD, LABELS):
        row = baseline[key]
        ax.text(-118, y, label, va="center", weight="bold")
        left = 0
        for k, x, c in [("same", 613, TEAL), ("changed", 705, GOLD), ("rejected", 816, ORANGE)]:
            width = row[k]
            ax.barh(y, width, 0.56, left=left, color=c)
            left += width
            ax.text(x, y, str(width), ha="center", va="center")
        ax.text(913, y, str(row["shortfall"]), ha="center", va="center", weight="bold")
    ax.plot([509, 509], [-0.4, 5.4], color=INK, ls="--", lw=1.7)
    fig.text(
        0.02,
        0.05,
        "Dashed line marks the target. Gap counts additional matches needed. Every rejection is a miss.",
        size=12,
        color=GRAY,
    )
    export(fig, folder, "cp03-outcomes")


def framing(folder, masked, dast):
    fig = plt.figure(figsize=(12, 7.2))
    header(
        fig,
        "Does centering the eyes preserve the pair?",
        "Each bar counts matches to the stated reference. Missing detections stay in the denominator.",
    )
    colors = (BLUE, TEAL, ORANGE)
    for left, rows, n, title in [
        (0.025, masked, 565, "Masked portraits   /   565 frames"),
        (0.535, dast, 5, "Raw DAST   /   5 groups"),
    ]:
        keys, labels = (
            (("left", "right"), ("Left 8 px", "Right 8 px"))
            if n == 565
            else (("centered", "offset"), ("Wider, centered", "Wider, offset"))
        )
        ax = fig.add_axes([left, 0.17, 0.44, 0.526])
        ax.set(xlim=(0, 1.25), ylim=(-0.6, 8.3))
        ax.axis("off")
        ax.set_title(title, loc="left", fontsize=15)
        for key, label, top in zip(keys, labels, (7.8, 3.45)):
            row = rows[key]
            ax.text(0, top, label, weight="bold", va="center", size=13)
            for j, (method, reference) in enumerate(
                (
                    ("baseline", "fixed"),
                    ("centered_eyes", "fixed"),
                    ("centered_eyes", "vs_original"),
                )
            ):
                value = row[method][reference]["same"]
                y = top - 1 - j
                ax.barh(y, 1, 0.65, color="#E9EEF0")
                ax.barh(y, value / n, 0.65, color=colors[j])
                ax.text(1.04, y, f"{value}/{n}", va="center", weight="bold", size=12)
    for x, txt, c in zip(
        (0.02, 0.287, 0.616),
        ("Frozen crop", "Centered vs. own pair", "Centered vs. frozen pair"),
        colors,
    ):
        fig.text(x, 0.105, "■  " + txt, color=c, weight="bold", size=13)
    fig.text(
        0.02,
        0.034,
        "DAST uses three subjects and two cameras. Wider backgrounds are simulated on the same nominal photographs.",
        size=12,
        color=GRAY,
    )
    export(fig, folder, "cp03-framing")


def render():
    dest = OUT / "report"
    dest.mkdir(parents=True, exist_ok=True)
    data = {"baseline": audit()}
    for key in ("masked", "dast", "card-fixtures", "scripted", "layout"):
        data[key] = read(OUT / (key + ".json"))
        if not data[key]:
            raise SystemExit(
                "Missing " + key + " aggregate. Run the corresponding offline check first."
            )
    masked = data["masked"]["conditions"]
    dast = data["dast"]["conditions"]
    for key, prior in data["baseline"].items():
        row = masked[key]["baseline"]["fixed"]
        if any(row[k] != prior[k] for k in ("same", "changed", "rejected", "shortfall")):
            raise ValueError("Changed CP02 baseline")
    data["method"] = dict(
        checkpoint="images_mobile",
        reference_commit="f745bfff53ecab9cb002c2a14c16be9fdeb49670",
        fixed="CP02 clean-valid cohort, within-method comparison. Lost references and rejected repeats both miss.",
        vs_original="Same cohort, frozen CP02 reference for both methods",
        matched="Both methods valid on reference and repeat",
        target=0.9,
        minimum=509,
        mild=list(MILD),
    )
    data["physical"] = {
        "manual": "pending",
        "baseline": "pending",
        "guided": "pending",
        "scope": "Offline report only. Operator counters are local and excluded.",
    }
    outcomes(dest, data["baseline"])
    framing(dest, masked, dast)
    write(dest / "cp03-metrics.json", data)
    print("Offline aggregates and charts in", dest)
