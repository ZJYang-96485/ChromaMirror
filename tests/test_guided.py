"""Offline tests of the guided CP03 canvas, controls and original Exhibit.

Run from the checkout with PYTHONPATH=src python3 -S -m unittest discover
-s tests -p test_guided.py. No display, camera, lamp or model required.
"""
import itertools
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from chromamirror.lab.guided import Display, FADE, answer
from chromamirror.lab.table import EIGHT, FOUR, Exhibit, Station, IDLE
from chromamirror.camera.rehearsal import SWATCHES
from chromamirror.camera.screen import lit


class Root:
    def __init__(self):
        self.events = {}
        self.jobs = {}
        self.serial = 0
        self.closed = False

    def bind(self, k, f):
        self.events[k] = f

    protocol = bind

    def after(self, ms, f):
        self.serial += 1
        self.jobs[self.serial] = (ms, f)
        return self.serial

    def after_cancel(self, n):
        self.jobs.pop(n, None)

    def destroy(self):
        self.closed = True


class Canvas(Root):
    def __init__(self, parent, **kw):
        super().__init__()
        self.items = {}
        self.options = kw

    def pack(self, **kw):
        pass

    def focus_set(self):
        pass

    def configure(self, **kw):
        self.options.update(kw)

    def create(self, kind, coords, kw):
        self.serial += 1
        self.items[self.serial] = (kind, coords, kw)
        return self.serial

    def create_text(self, *coords, **kw):
        return self.create("text", coords, kw)

    def create_rectangle(self, *coords, **kw):
        return self.create("rect", coords, kw)

    def delete(self, tag):
        for n, (_, _, opts) in list(self.items.items()):
            if tag == "all" or opts.get("tags") == tag or n == tag:
                del self.items[n]

    def itemconfigure(self, n, **kw):
        self.items[n][2].update(kw)


class Walk:
    def __init__(self, station=None, folder=None):
        self.t = 10.
        self.root = Root()
        self.e = Exhibit(station, folder=folder, clock=self.clock)
        with patch("tkinter.Canvas", Canvas):
            self.app = Display(self.root, self.e)

    def clock(self):
        return self.t

    @property
    def labels(self):
        return [b[4] for b in self.app.buttons]

    @property
    def text(self):
        return [o["text"] for k, xy, o in self.app.canvas.items.values() if k == "text"]

    def center(self, b):
        x, y, w, h = b[:4]
        x, y = self.app.xy(x+w/2, y+h/2)
        return SimpleNamespace(x=x, y=y)

    def press(self, label, wait=.4):
        self.t += wait
        idx = self.labels.index(label)
        event = self.center(self.app.buttons[idx])
        with patch("chromamirror.lab.guided.monotonic", self.clock):
            self.app.click(event)

    def key(self, name, release=True):
        self.t += .4
        ev = SimpleNamespace(keysym=name, state=0)
        with patch("chromamirror.lab.guided.monotonic", self.clock):
            self.root.events["<Key>"](ev)
            if release:
                self.root.events["<KeyRelease>"](ev)

    def frame(self, delay=FADE+.01):
        self.t += delay
        ms, task = self.root.jobs.pop(self.app.anim)
        assert ms <= 20
        with patch("chromamirror.lab.guided.monotonic", self.clock):
            task()

    def expire(self):
        self.t += IDLE + 1
        self.app.tick()

    def fabric_color(self):
        # First "fabric" item for the left card, recorded in design coordinates.
        left = self.app.xy(71, 241)
        return next(opts["fill"] for k, xy, opts in self.app.canvas.items.values()
                    if k == "rect" and xy[:2] == left)


def mirror():
    w = Walk(Station(lamp=True))
    w.press("Neutral light is on")
    w.press("Fabrics in place")
    return w


class GuidedTests(unittest.TestCase):
    def test_choose_physical_from_default(self):
        w = Walk()
        w.press("Host setup")
        w.press("Fabrics in a mirror")
        w.press("Save setup")
        self.assertEqual(w.labels, ["Neutral light is on"])
        w.press("Neutral light is on")
        self.assertIn("Fabrics in place", w.labels)
        self.assertIn("YOUR LEFT", w.text)
        self.assertIn("YOUR RIGHT", w.text)

    def test_physical_flow_does_not_tint_or_auto_confirm(self):
        w = mirror()
        before = w.fabric_color()
        w.press("Pick A1")
        self.assertIsNone(w.app.anim)
        self.assertEqual(w.e.locked, ("A1", "P1"))
        w.t += 7
        w.app.tick()
        self.assertEqual(w.e.phase, "switch")
        self.assertNotIn("Pick A1", w.labels)
        self.assertEqual(before, w.fabric_color())
        w.press("Host confirms warm light")
        self.assertNotIn("Change the pair", w.labels)
        self.assertEqual(w.fabric_color(), before)
        self.assertFalse(w.e.visit.warm)
        w.press("Pick P1")
        self.assertIn("You changed your pick.", w.text)
        self.assertIn(answer("A1"), w.text)
        self.assertIn(answer("P1"), w.text)
        w.press("Done")
        self.assertEqual(w.labels, ["Neutral light is on"])
        w.press("Neutral light is on")
        self.assertIsNone(w.app.session.first)
        self.assertFalse(w.e.visit.visible)
        self.assertIn("S1", w.text)
        self.assertNotIn("P1", w.text)

    def test_animation_is_automatic_and_has_intermediate_color(self):
        w = Walk()
        w.press("Try it on screen")
        before = w.fabric_color()
        w.press("Pick P1")
        self.assertEqual(w.e.phase, "switch")
        self.assertNotIn("Host confirms warm light", w.labels)
        w.frame(.35)
        self.assertNotIn(w.fabric_color(), (before, lit(before, True)))
        w.app.draw(1366, 768)
        w.frame(.45)
        self.assertTrue(w.e.visit.warm)
        self.assertEqual(w.fabric_color(), lit(before, True))
        w.press("Pick P1")
        self.assertIn("You kept your pick.", w.text)
        w.press("Try another pair")
        self.assertEqual(w.e.phase, "arrange")
        self.assertIsNone(w.app.session.first)
        self.assertFalse(w.e.visit.warm)
        self.assertEqual(w.e.visit.visible, ["A1", "S1"])

    def test_timeout_and_cancel_keep_real_lamp_gate(self):
        for steps, cause in itertools.product(range(3), ("timeout", "Escape", "Start over")):
            with self.subTest(steps=steps, cause=cause):
                w = mirror()
                w.press("Pick A1")
                if steps:
                    w.press("Host confirms warm light")
                if steps == 2:
                    w.press("Neither")
                if cause == "timeout":
                    w.expire()
                elif cause == "Escape":
                    w.key("Escape")
                else:
                    w.press(cause)
                self.assertIsNone(w.app.session.first)
                self.assertEqual(w.e.visit.visible, [])
                self.assertEqual(w.e.visit.choice, "")
                w.key("Escape")
                self.assertEqual(w.labels, ["Neutral light is on"])
                w.press("Neutral light is on")
                self.assertIn("Fabrics in place", w.labels)

    def test_cancel_and_expire_during_fade(self):
        for escape in (False, True):
            w = Walk()
            w.press("Try it on screen")
            w.press("Pick P1")
            job = w.app.anim
            if escape:
                w.key("Escape")
            else:
                w.expire()
            self.assertNotIn(job, w.root.jobs)
            self.assertIsNone(w.app.session.first)
            self.assertFalse(w.e.needs_neutral)
            self.assertEqual(w.e.phase, "home")

    def test_all_50_answer_combinations(self):
        picks = {"Pick A1":"A1", "Pick P1":"P1", "Both equally":"same",
                 "Neither":"neither", "Skip":"skip"}
        for lamp, first, last in itertools.product((False, True), picks, picks):
            with self.subTest(lamp=lamp, first=first, last=last):
                w = mirror() if lamp else Walk()
                if not lamp:
                    w.press("Try it on screen")
                w.press(first)
                if lamp:
                    w.press("Host confirms warm light")
                else:
                    w.frame()
                w.press(last)
                self.assertEqual(w.e.phase, "result")
                self.assertEqual((w.app.session.first, w.e.visit.choice), (picks[first], picks[last]))
                self.assertIn(answer(picks[first]), w.text)
                self.assertIn(answer(picks[last]), w.text)
                self.assertEqual(any(t.endswith(" palette") for t in w.text), picks[last] in SWATCHES)
                w.press("Done")
                if lamp:
                    w.press("Neutral light is on")
                self.assertEqual(w.e.phase, "home")
                self.assertIsNone(w.app.session.first)

    def test_available_and_side_lock(self):
        w = Walk(Station(("P2","W2"), True))
        w.press("Neutral light is on")
        w.press("Fabrics in place")
        w.press("Change the pair")
        self.assertEqual(w.labels, ["Swap sides", "Keep this pair", "Start over"])
        w.press("Swap sides")
        self.assertEqual(w.labels[:2], ["Pick W2", "Pick P2"])
        with self.assertRaises(ValueError):
            w.app.vote("A1")
        w.press("Pick W2")
        self.assertEqual(w.e.locked, ("W2", "P2"))
        with self.assertRaises(ValueError):
            w.app.adjust("swap")
        w.press("Host confirms warm light")
        self.assertEqual(w.labels[:2], ["Pick W2", "Pick P2"])

    def test_inventory_and_replacement(self):
        w = Walk()
        w.press("Host setup")
        w.press("All eight")
        w.press("Save setup")
        self.assertEqual(w.e.station.ids, EIGHT)
        w.press("Try it on screen")
        w.press("Change the pair")
        w.press("W2 Berry")
        w.press("Pick W2")
        self.assertEqual(w.e.locked, ("A1", "W2"))
        w.frame()
        self.assertEqual(w.labels[:2], ["Pick A1", "Pick W2"])

    def test_double_click_and_held_key(self):
        w = mirror()
        w.press("Pick A1")
        w.press("Host confirms warm light", wait=.05)
        self.assertEqual(w.e.phase, "switch")
        w.press("Host confirms warm light")
        self.assertEqual(w.e.phase, "pick")
        w = Walk()
        w.key("Return", release=False)
        w.key("Return")
        self.assertEqual(w.e.phase, "arrange")
        w.key("Right")
        w.key("Return")
        self.assertEqual(w.app.session.first, "P1")
        w.key("Return")
        self.assertEqual(w.e.phase, "switch")
        w.frame()
        self.assertEqual(w.e.phase, "pick")

    def test_host_side_keys_follow_the_tags(self):
        w = mirror()
        w.press("Change the pair")
        w.key("1")
        self.assertIn("Swap sides", w.labels)
        w.press("Swap sides")
        w.key("1")
        self.assertEqual(w.app.session.first, "P1")
        w.key("2")
        self.assertEqual(w.e.phase, "switch")
        w.press("Host confirms warm light")
        w.key("KP_2")
        self.assertEqual(w.e.visit.choice, "A1")
        w.key("1")
        self.assertEqual(w.e.phase, "result")
        w.press("Done")
        w.key("2")
        self.assertEqual(w.labels, ["Neutral light is on"])

    def test_persistence_contains_no_selection(self):
        with TemporaryDirectory() as folder:
            place = Path(folder)
            w = Walk(Station(FOUR, True), place)
            w.press("Neutral light is on")
            w.press("Fabrics in place")
            w.press("Pick P1")
            w.press("Host confirms warm light")
            w.press("Pick A1")
            w.press("Done")
            self.assertFalse((place/"manual_lamp.json").exists())
            w.press("Neutral light is on", wait=63)
            self.assertEqual(set(p.name for p in place.iterdir()), {"station.json", "manual_lamp.json"})
            self.assertEqual(json.loads((place/"station.json").read_text()),
                             {"ids":list(FOUR), "lamp":True, "counter":1})
            stats = json.loads((place/"manual_lamp.json").read_text())
            self.assertEqual(set(stats), {"visits","total_seconds","in_target"})
            self.assertEqual(stats["in_target"], 1)
            self.assertEqual(Walk(folder=place).labels, ["Neutral light is on"])

    def test_layout_geometry_and_click_targets(self):
        for width, height in ((900,520), (1220,700), (1366,768), (1920,1080)):
            for mode in (False, True):
                w = Walk(Station(EIGHT, mode))
                def inspect():
                    w.app.draw(width, height)
                    for kind, xy, opts in w.app.canvas.items.values():
                        for x,y in zip(xy[::2], xy[1::2]):
                            self.assertTrue(0 <= x <= width and 0 <= y <= height, (kind, xy, opts))
                    for idx, btn in enumerate(w.app.buttons):
                        self.assertEqual(w.app.hit(w.center(btn)), idx)
                if mode:
                    inspect()
                    w.press("Neutral light is on")
                inspect()
                w.press("Host setup")
                inspect()
                w.press("Cancel")
                w.press("Fabrics in place" if mode else "Try it on screen")
                inspect()
                w.press("Change the pair")
                inspect()
                w.press("Keep this pair")
                w.press("Pick A1")
                inspect()
                if mode:
                    w.press("Host confirms warm light")
                else:
                    w.frame()
                inspect()
                w.press("Pick P1")
                inspect()


if __name__ == "__main__":
    unittest.main()
