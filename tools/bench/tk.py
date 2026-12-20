#!/usr/bin/env python3
"""CP04 demo control benchmark.

    python3 -B -S tools/bench/tk.py /path/to/CP04

Uses the application's own Tcl-free test double, controller and UI. All event
times are synthetic, with the animation clock advanced in 16 ms steps.
Numbers are Python-side Canvas API calls, not macOS latency or display FPS.
No files, camera or ML dependencies are used by the application during this run.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
from unittest.mock import patch


def run(kit, source=None):
    sys.path.insert(0, str(kit / "src"))
    from chromamirror.roller import ui
    from chromamirror.roller.session import Session

    source = source or kit / "tests" / "test_cp04_roller.py"
    mocks = runpy.run_path(str(source))
    mock = mocks["MockWindow"]
    image_calls = Counter()

    class RecordedImage:
        serial = 0

        def __init__(self, **kw):
            self.__class__.serial += 1
            self.name = "photo" + str(self.__class__.serial)
            self.options = kw
            image_calls["create"] += 1

        def __str__(self):
            return self.name

        def width(self):
            return self.options.get("width", 0)

        def height(self):
            return self.options.get("height", 0)

        def put(self, *args, **kw):
            image_calls["put"] += 1

        def configure(self, **kw):
            self.options.update(kw)
            image_calls["configure"] += 1

        config = configure

        def blank(self):
            image_calls["blank"] += 1

        def copy(self, *args, **kw):
            image_calls["copy"] += 1
            return RecordedImage(**self.options)

    class Recorded(mock):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            self.count = Counter()
            self.ids = 0

        def create(self, name, *args, **kwargs):
            self.count["create_" + name] += 1
            self.ids += 1
            self.items.append((args, kwargs))
            return self.ids

        def create_rectangle(self, *args, **kw):
            return self.create("rectangle", *args, **kw)

        def create_text(self, *args, **kw):
            return self.create("text", *args, **kw)

        def create_polygon(self, *args, **kw):
            return self.create("polygon", *args, **kw)

        def create_line(self, *args, **kw):
            return self.create("line", *args, **kw)

        def create_oval(self, *args, **kw):
            return self.create("oval", *args, **kw)

        def create_image(self, *args, **kw):
            return self.create("image", *args, **kw)

        def delete(self, *tags):
            self.count["delete_all" if "all" in tags else "delete_subset"] += 1
            if "all" in tags:
                self.items.clear()

        def configure(self, **kw):
            self.count["configure"] += 1

        config = configure

        def itemconfigure(self, *args, **kw):
            self.count["itemconfigure"] += 1

        itemconfig = itemconfigure

        def coords(self, *args, **kw):
            self.count["coords"] += 1

        def move(self, *args):
            self.count["move"] += 1

        def tag_raise(self, *args):
            self.count["tag_raise"] += 1

        def tag_lower(self, *args):
            self.count["tag_lower"] += 1

    class Clock:
        def __init__(self):
            self.ms = 1000

        def __call__(self):
            return self.ms / 1000.0

    clock = Clock()

    class Run:
        def __init__(self):
            clock.ms = 1000
            self.root = Recorded()
            self.s = Session(False, clock=clock)
            self.app = ui.App(self.root, self.s)
            self.view = self.app.mirror
            self.c = self.view.c

        def tap(self, action, ms=450):
            x, y, w, h, *_ = next(b for b in self.view.scene.buttons if b[4] == action)
            point = (
                self.view.ox + (x + w / 2) * self.view.scale,
                self.view.oy + (y + h / 2) * self.view.scale,
            )
            self.at(*point, ms=ms)
            return point

        def at(self, x, y, ms):
            clock.ms += ms
            event = SimpleNamespace(
                x=x, y=y, x_root=x + 50, y_root=y + 50, num=1, state=0, time=clock.ms, widget=self.c
            )
            for name in ["<Button-1>", "<ButtonPress-1>", "<ButtonRelease-1>"]:
                if name in self.c.callbacks:
                    self.c.callbacks[name](event)

        def key(self, k, ms=450):
            clock.ms += ms
            event = SimpleNamespace(keysym=k, state=0, time=clock.ms, widget=self.view.window)
            for name in ["<KeyPress>", "<KeyRelease>"]:
                self.view.window.callbacks[name](event)

        def step(self):
            clock.ms += 16
            self.root.timers.pop(self.app.animation)()

        def finish(self):
            start = clock.ms
            while self.app.animation is not None:
                self.step()
                if clock.ms - start > 4000:
                    raise RuntimeError("Animation did not finish within 4 synthetic seconds")
            return clock.ms - start

        def transition(self, action):
            self.c.count.clear()
            image_calls.clear()
            self.tap(action)
            tick_ms = self.finish()
            counts = self.c.count.copy()
            return dict(
                synthetic_ms=tick_ms,
                animation_callbacks=tick_ms // 16,
                created_items=sum(v for k, v in counts.items() if k.startswith("create_")),
                canvas_calls=sum(counts.values()),
                breakdown=dict(sorted(counts.items())),
                image_calls=dict(image_calls),
            )

        def start(self):
            self.tap("start")
            self.finish()
            assert self.s.phase == "show_a"
            return self

        def neutral(self):
            self.start()
            self.tap("next")
            self.finish()
            assert self.s.phase == "neutral_vote"
            return self

        def warm(self):
            self.neutral()
            self.tap("pick:A1")
            self.tap("warm")
            self.finish()
            assert self.s.phase == "show_b"
            return self

    def selections(first):
        sample = {}
        for action in ("pick:A1", "pick:P1", "1", "2"):
            r = Run().neutral() if first else Run().warm()
            if not first:
                r.tap("next")
                r.finish()
                assert r.s.phase == "warm_vote"
            if action.startswith("pick:"):
                r.tap(action, 40)
            else:
                r.key(action, 40)
            sample[action] = (r.s.first if first else r.s.second) == (
                "A1" if action in ("1", "pick:A1") else "P1"
            )
        return sample

    def cancel(warm):
        r = Run().neutral() if warm else Run().start()
        if warm:
            r.tap("pick:A1")
        r.tap("warm" if warm else "next")
        in_flight = r.app.animation is not None
        if in_flight:
            r.step()
        r.key("Escape", 1)
        return dict(
            animated=in_flight,
            cleared=(
                r.s.phase == "home"
                and r.app.animation is None
                and not r.s.locked
                and not r.s.first
                and not r.s.second
                and not r.s.warm
            ),
        )

    def double_click(action):
        if action == "start":
            r = Run()
        elif action == "next":
            r = Run().start()
        else:
            r = Run().neutral()
            if action == "warm":
                r.tap("pick:A1")
        point = r.tap(action)
        # 5 x 16 ms animation ticks, plus a final 20 ms for the duplicate.
        for _ in range(5):
            if r.app.animation is not None:
                r.step()
            else:
                clock.ms += 16
        r.at(*point, ms=20)
        r.finish()
        return (
            r.s.phase
            == {"start": "show_a", "next": "neutral_vote", "pick:P1": "switch", "warm": "show_b"}[
                action
            ]
        )

    fake = SimpleNamespace(Toplevel=Recorded, Canvas=Recorded, PhotoImage=RecordedImage)
    with patch.dict(sys.modules, {"tkinter": fake}), patch.object(ui, "monotonic", clock):
        report = dict(
            scope="Synthetic input and 16 ms callback steps, no native window. "
            "Counts include initiating and final paint. No real latency or FPS.",
            selection_after_slide_40ms=selections(True),
            selection_after_return_40ms=selections(False),
            escape_after_slide_request=cancel(False),
            escape_after_tint_request=cancel(True),
        )
        report["same_point_double_click_100ms_no_skips"] = {
            a: double_click(a) for a in ("start", "next", "pick:P1", "warm")
        }
        report["first_key_accepted_by_post_slide_delay_ms"] = {}
        for delay in (0, 40, 100, 159, 161, 280):
            r = Run().neutral()
            r.key("1", delay)
            report["first_key_accepted_by_post_slide_delay_ms"][delay] = r.s.first == "A1"
        r = Run().warm()
        r.tap("next", 40)
        r.finish()
        report["next_after_tint_40ms"] = r.s.phase == "warm_vote"
        r = Run().start()
        r.tap("next", 100)
        r.finish()
        report["next_after_start_100ms"] = r.s.phase == "neutral_vote"
        r = Run().start()
        report["slide"] = r.transition("next")
        assert r.s.phase == "neutral_vote"
        r.tap("pick:A1")
        report["tint"] = r.transition("warm")
        assert r.s.phase == "show_b"
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    parser.add_argument("--mock-source", type=Path, help="Path to the file defining MockWindow")
    args = parser.parse_args()
    print(json.dumps(run(args.kit.resolve(), args.mock_source), indent=2))
