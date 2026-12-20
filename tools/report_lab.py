"""Summarize completed visible Chrome runs. Uses only the Python standard library."""

from datetime import datetime
from hashlib import sha256
from html import escape
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs/cp041"
DOCS = ROOT / "docs"
INK, GREEN, RUST, LIGHT, MUTED = "#193434", "#006958", "#ae482b", "#e2e9e5", "#476262"


def read(name):
    return json.loads((RUNS / f"{name}.json").read_text())


class Chart:
    def __init__(self, title, description, height=434):
        self.svg = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="1040" height="{height}" '
            f'viewBox="0 0 1040 {height}" role="img" aria-labelledby="title desc">',
            f'<title id="title">{escape(title)}</title><desc id="desc">{escape(description)}</desc>',
            '<rect width="100%" height="100%" fill="#faf9f5"/>',
            '<g font-family="Arial, sans-serif">',
        ]
        self.text(36, 45, title, 29, bold=True)
        self.text(36, 79, description, 18, MUTED)

    def text(self, x, y, value, size=18, color=INK, anchor="start", bold=False):
        self.svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                        f'text-anchor="{anchor}" font-weight="{700 if bold else 400}">'
                        f'{escape(str(value))}</text>')

    def bar(self, x, y, w, h, color):
        self.svg.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" '
                        f'rx="{min(4, h/2)}" fill="{color}"/>')

    def save(self, name):
        (DOCS / f"figures/cp04_1-{name}.svg").write_text("\n".join([*self.svg, "</g></svg>", ""]))


def latency(run):
    chart = Chart("How quickly does the screen respond?",
                  f"{run['visits']} visits in Chrome   /   Event to second animation frame in ms   /   Shorter is faster")
    for x, label in [(488, "Samples"), (610, "Median"), (730, "p95"), (850, "p99"), (997, "Max")]:
        chart.text(x, 128, label, 17, MUTED, "end")
    chart.text(39, 128, "Response at p95", 17, MUTED)
    scale = max(run["timings"][k]["p95"] for k in ("click", "key", "slider"))
    for i, (key, label) in enumerate([("click", "Button"), ("key", "Keyboard"), ("slider", "Slider")]):
        y = 169 + 64 * i
        row = run["timings"][key]
        chart.bar(36, y - 28, 968, 1, LIGHT)
        chart.text(39, y + 10, label, 20, bold=True)
        chart.bar(158, y - 6, 215 * row["p95"] / scale, 19, GREEN)
        chart.text(488, y + 10, f"{row['n']:,}", 20, MUTED, "end")
        for x, stat in zip((610, 730, 850, 997), ("median", "p95", "p99", "max")):
            bold = stat == "p95"
            chart.text(x, y + 10, f"{row[stat]:.1f}", 21, GREEN if bold else INK, "end", bold)
    chart.bar(36, 337, 968, 1, LIGHT)
    chart.text(38, 375, "Targets     Button p95 < 50 ms and p99 < 100 ms     /     Slider p95 < 33 ms", 19, GREEN, bold=True)
    chart.text(38, 406, "Superseded events share a frame. This proxy excludes hardware and display scanout.", 17, MUTED)
    chart.save("latency")


def intervals(run, samples):
    stats, frames = run["timings"]["frame"], run["frames"]
    assert len(samples) == stats["n"]
    budget = run["cadence"]["median"]
    counts = [sum(lo * budget < t <= hi * budget for t in samples)
              for lo, hi in [(0, 1.5), (1.5, 2.5), (2.5, 4.5), (4.5, float("inf"))]]
    assert sum(counts[1:]) == frames["delayed"]
    chart = Chart("Frame intervals during interaction",
                  f"{stats['n']:,} active intervals   /   {budget:.1f} ms resting median   /   {frames['fps']:.1f} frames per second on average")
    for i, (label, count) in enumerate(zip(("Up to 1.5 cycles", "1.5 to 2.5 cycles", "2.5 to 4.5 cycles", "Above 4.5 cycles"), counts)):
        y = 136 + i * 54
        chart.text(38, y + 6, label, 19)
        chart.bar(228, y - 10, 496, 19, LIGHT)
        chart.bar(228, y - 10, 496 * count / len(samples), 19, GREEN if not i else RUST)
        chart.text(835, y + 6, f"{count:,}", 20, INK, "end", True)
        chart.text(998, y + 6, f"{100 * count / len(samples):.3f}%", 20, MUTED, "end")
    chart.bar(36, 336, 968, 1, LIGHT)
    chart.text(38, 374, f"Median {stats['median']} ms     /     p95 {stats['p95']} ms     /     p99 {stats['p99']} ms     /     Longest {stats['max']} ms", 20, GREEN, bold=True)
    chart.text(38, 406, f"{frames['delayed']} intervals exceeded 1.5 cycles. The {frames['missedSlots']} estimated missed slots are based on callback timing.", 17, MUTED)
    chart.save("frame-times")
    return counts


def comparison(before, after):
    chart = Chart("Where did the time go?",
                  "First 100 visits per build   /   Bars share a scale within each row   /   Shorter is faster", 568)
    chart.text(843, 119, "Original", 18, MUTED, "end", True)
    chart.text(996, 119, "Revised", 18, GREEN, "end", True)
    rows = [
        ("Button handler p95", "timings", "clickJS", "ms"),
        ("Figure update p95", "timings", "draw", "ms"),
        ("Button response p95", "timings", "click", "ms"),
        ("Slider response p95", "timings", "slider", "ms"),
        ("Script p95", "resources", "scriptMsPerSec", "ms/s"),
        ("Style + layout p95", "resources", "layoutMsPerSec", "ms/s"),
        ("Browser CPU p95", "resources", "cpuPct", "%"),
    ]
    for i, (label, group, key, unit) in enumerate(rows):
        y = 156 + i * 53
        chart.bar(36, y-25, 968, 1, LIGHT)
        chart.text(38, y + 6, label, 19)
        pair = [r[group][key]["p95"] for r in (before, after)]
        for j, value in enumerate(pair):
            color = GREEN if j else MUTED
            chart.bar(277, y - 13 + j*15, 412 * value / max(pair), 10, color)
            chart.text((843, 996)[j], y + 6, f"{value:.1f} {unit}", 19, color, "end", True)
    chart.text(38, 539, "A CPU reading of 100% represents one core. Response uses two animation frames.", 17, MUTED)
    chart.save("before-after")


def main():
    before, after, run = (read(k) for k in ("original-matched", "final-matched", "final"))
    assert before["visits"] == after["visits"] == 100 and run["seconds"] >= 600
    assert before["baseline"] and not after["baseline"] and not run["baseline"]
    repeat = read("repeat")
    offline = read("verify")
    offline.pop("fullscreen", None)  # Native check runs separately without viewport overrides.
    assert offline["idleSeconds"] >= 119 and "failure" not in offline
    latency(run)
    comparison(before, after)
    counts = intervals(run, read("final-raw")["data"]["frame"])
    result = {
        "checkpoint": "CP04.1",
        "dateLocal": datetime.fromtimestamp((RUNS / "final.json").stat().st_mtime).date().isoformat(),
        "htmlSha256": sha256((ROOT / "ChromaMirror.html").read_bytes()).hexdigest(),
        "method": {
            "environment": "Visible Chrome, isolated profiles. Protocol 2. See docs/CP04_1.md.",
            "hardware": ["model", "memoryBytes", "logicalCPUs", "chip"],
            "screen": ["width", "height", "devicePixelRatio", "windowWidth", "windowHeight", "visibility"],
            "summary": "Nearest rank. Time in ms except seconds and idleSeconds. n = 0 has no percentiles.",
            "input": "Trusted click, keydown or input event timestamp to second rAF. No physical input or scanout. Superseded events before first rAF count as coalesced.",
            "draw": "Capture to observed mutation. Includes slider scheduling. No raster or paint.",
            "handler": "Event capture to bubble. Per-kind distributions have a JS suffix.",
            "dispatch": "Event timestamp to capture. svg counts direct replacements in the figure.",
            "long": "PerformanceObserver long tasks in the page during visits.",
            "startup": "Loopback process launch to second rAF after navigation in open Chrome. Includes driver overhead.",
            "inference": "Mean ms per forward pass in each batch of 100 after 50 warm-up batches.",
            "frames": "rAF gaps within 120 ms of input. Delayed above 1.5x resting median. Missed slots estimated by rounding cycle counts.",
            "resources": "Per-visit Chromium CPU time (100% per core), summed RSS and page heap in MiB. Layout includes recalc. Initial memory sample included.",
            "comparison": "Same protocol, one extra disclosure click per revised visit. The revised 100 are included in the sustained run.",
        },
        "matchedOriginal": before,
        "matchedRevised": after,
        "sustained": run,
        "repeat": repeat,
        "activeIntervalCountsByUpperCycleLimit": dict(zip(["1.5", "2.5", "4.5", "above4.5"], counts)),
        "offline": offline,
        "nativeFullscreen": read("fullscreen"),
        "qr": read("qr"),
        "tkSynthetic": {"before": read("tk-original"), "after": read("tk-updated")},
    }
    (DOCS / "cp04_1-performance.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
