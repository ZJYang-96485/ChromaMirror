"""A camera-free visit and station-level counters. Only standard library imports."""

from dataclasses import dataclass
from itertools import combinations
from time import monotonic

from ..camera.rehearsal import SWATCHES, Visit
from ..common import read, write
from . import OUT

FOUR = ("A1", "P1", "S1", "W1")
EIGHT = FOUR + ("A2", "P2", "S2", "W2")
IDLE = 120


def available(ids):
    if not set(ids) <= set(SWATCHES) or len(set(ids)) < 2:
        raise ValueError("Select at least two available fabrics.")
    return tuple(k for k in EIGHT if k in ids)


def next_pair(ids, counter):
    pairs = list(combinations(available(ids), 2))
    cycle, index = divmod(counter, len(pairs))
    return pairs[index][::-1] if cycle % 2 else pairs[index]


def blend(hexcode, other, amount):
    return "#" + "".join(
        f"{round(int(hexcode[i:i+2],16)*(1-amount)+int(other[i:i+2],16)*amount):02X}"
        for i in (1, 3, 5)
    )


def palette(key):
    code = SWATCHES[key][2]
    return [
        blend(code, "#FFFFFF", 0.72),
        blend(code, "#FFFFFF", 0.38),
        code,
        blend(code, "#11172C", 0.34),
        blend(code, "#11172C", 0.62),
    ]


def cards(ids, path):
    """Static cut-outs for the whole inventory. No session- or selection-specific file."""
    cards = []
    for key in available(ids):
        season, name, _ = SWATCHES[key]
        strip = "".join(f'<i style="background:{c}"></i>' for c in palette(key))
        cards.append(
            f"<article><small>CHROMAMIRROR &nbsp; / &nbsp; {season}</small><h2>{key} &nbsp; {name}</h2><div>{strip}</div><p>Illustrative palette · Try this color under another light.</p></article>"
        )
    html = """<!doctype html><html lang="en"><meta charset="utf-8"><title>ChromaMirror fabric cards</title>
<style>@page{size:letter;margin:.48in}*{box-sizing:border-box;print-color-adjust:exact;-webkit-print-color-adjust:exact}
body{margin:0 auto;width:7.45in;color:#182e38;font:11pt Helvetica,Arial,sans-serif}
main{display:grid;grid-template-columns:1fr 1fr}article{height:2.43in;border:1px dashed #738088;padding:.24in;break-inside:avoid}
h2{font: bold 21pt Georgia,serif;margin:12px 0}small{letter-spacing:1px}div{display:flex;height:.5in}i{flex:1}
p{font-size:10pt;line-height:1.35}aside{padding:20px 0}@media print{aside{display:none}}</style>
<aside>Print on Letter paper at 100% with background graphics. Cut along the dashed lines.</aside><main>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html + "".join(cards) + "</main></html>\n", encoding="utf-8")


@dataclass
class Station:
    ids: tuple = FOUR
    lamp: bool = False
    counter: int = 0

    def __post_init__(self):
        self.ids = available(self.ids)

    @property
    def pair(self):
        return next_pair(self.ids, self.counter)


class Exhibit:
    """Keep the rotation, lamp interlock and timing totals outside the visitor record."""

    def __init__(self, station=None, folder=None, clock=monotonic):
        self.folder = folder
        self.clock = clock
        saved = read(folder / "station.json", {}) if folder else {}
        self.station = station or Station(**saved)
        self.visit = Visit()
        self.phase = "home"
        self.started = self.deadline = None
        self.prediction = None
        self.locked = ()
        self.needs_neutral = bool(saved.get("lamp"))
        self.completed = False

    def persist(self):
        if self.folder:
            write(self.folder / "station.json", vars(self.station))

    def setup(self, ids, lamp):
        if self.phase != "home" or self.needs_neutral:
            raise ValueError("Restore neutral light first.")
        ids = available(ids)
        self.station = Station(ids, lamp, self.station.counter if ids == self.station.ids else 0)
        self.persist()

    def start(self):
        if self.phase != "home" or self.needs_neutral:
            raise ValueError("Station is not ready.")
        pair = self.station.pair
        self.station.counter += 1
        self.persist()
        self.started = self.clock()
        self.deadline = self.started + IDLE
        self.visit.phase = "compare"
        self.visit.suggestion = pair
        self.visit.visible = list(pair)
        self.phase = "arrange"

    def act(self, action, value=None):
        v = self.visit
        if self.phase == "arrange" and action in ("swap", "explore"):
            if action == "explore" and value not in self.station.ids:
                raise ValueError("Fabric unavailable.")
            v.act(action, value)
        elif self.phase == "arrange" and action == "predict":
            if value not in ("same", "different", "skip"):
                raise ValueError("Invalid prediction")
            self.prediction = value
            self.locked = tuple(v.visible)
            self.phase = "switch"
            self.needs_neutral = self.station.lamp
        elif self.phase == "switch" and action == ("confirm" if self.station.lamp else "simulate"):
            if not self.station.lamp:
                v.act("light")
            self.phase = "pick"
        elif self.phase == "pick" and action == "choose":
            if value in self.locked:
                v.act("choose", value)
            elif value in ("same", "neither", "skip"):
                v.phase = "chosen"
                v.choice = value
            else:
                raise ValueError("Choose an item in view.")
            self.phase = "result"
        else:
            raise ValueError("That control is locked.")
        self.deadline = self.clock() + IDLE

    def clear(self, completed=False):
        self.completed = bool(completed and self.phase == "result")
        self.visit.reset()
        self.prediction = self.deadline = None
        self.locked = ()
        self.phase = "home"
        if not self.completed:
            self.started = None
        # A lamp may still be warm. A timeout can never confirm a hardware change.

    def ready(self, confirmed=False):
        if self.phase != "home" or (self.needs_neutral and not confirmed):
            raise ValueError("Confirm neutral lighting before reset.")
        self.needs_neutral = False
        elapsed = None
        if self.completed:
            elapsed = self.clock() - self.started
            if self.folder:
                path = self.folder / (
                    "manual_lamp.json" if self.station.lamp else "manual_simulated.json"
                )
                totals = read(path, dict(visits=0, total_seconds=0, in_target=0))
                totals["visits"] += 1
                totals["total_seconds"] = round(totals["total_seconds"] + elapsed, 3)
                totals["in_target"] += int(60 <= elapsed <= 120)
                write(path, totals)
        self.started = None
        self.completed = False
        return elapsed

    def expire(self):
        if self.deadline is not None and self.clock() >= self.deadline:
            self.clear()
            return True
        return False


def scripted():
    durations = []
    for lamp in (False, True):
        e = Exhibit(Station(lamp=lamp))
        for i in range(10):
            e.start()
            if i % 2:
                e.act("swap")
            if i % 3 == 0:
                e.act("explore", next(k for k in FOUR if k not in e.visit.visible))
            e.act("predict", ("same", "different", "skip")[i % 3])
            e.act("confirm" if lamp else "simulate")
            e.act("choose", (e.locked[0], e.locked[1], "same", "neither", "skip")[i % 5])
            e.clear(True)
            durations.append(e.ready(lamp))
            if e.visit != Visit() or e.needs_neutral or e.prediction or e.locked:
                raise RuntimeError("Incomplete reset")
    return dict(
        visits=len(durations),
        total_ms=1000 * sum(durations),
        resets=20,
        scope="Scripted state transitions including reset, no display, operator or lamp",
    )


def station_app():
    from .display import launch

    launch(Exhibit(folder=OUT))
