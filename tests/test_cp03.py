"""Camera-free CP03 unit checks. All data are synthetic or checked-in aggregates."""

from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import itertools
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from chromamirror.camera.pipeline import ranked, reject
from chromamirror.camera.rehearsal import Visit
from chromamirror.common import read
from chromamirror.lab.counts import (
    PilotTrial,
    additive,
    audit,
    difference,
    interrupted,
    rates,
    totals,
)
from chromamirror.lab.measurement import center, gate
from chromamirror.lab.pilot import behavior, combine, inspect_frame, properties
from chromamirror.lab.research import fixed, fixtures
from chromamirror.lab.table import EIGHT, FOUR, Exhibit, Station, cards, next_pair, scripted


def vote(first=0):
    probabilities = np.full(4, 0.1)
    probabilities[first] = 0.5
    probabilities[(first + 1) % 2 if first < 2 else 3] = 0.3
    return ranked(probabilities, False, {})


class TableTests(unittest.TestCase):
    def test_rotation(self):
        self.assertEqual(FOUR, ("A1", "P1", "S1", "W1"))
        for ids in (FOUR, EIGHT, ("P1", "W2")):
            expected = list(itertools.combinations(ids, 2))
            n = len(expected)
            self.assertEqual([next_pair(ids, i) for i in range(n)], expected)
            self.assertEqual([next_pair(ids, i + n) for i in range(n)], [p[::-1] for p in expected])
            self.assertEqual(next_pair(ids, 2 * n), expected[0])
        for ids in [("A1",), ("W2", "W2"), ("X", "P1")]:
            with self.assertRaises(ValueError):
                Station(ids)

    def test_locked_and_neutral(self):
        e = Exhibit(Station(lamp=True))
        e.start()
        e.act("swap")
        e.act("explore", "S1")
        e.act("predict", "same")
        for action, value in [
            ("swap", None),
            ("explore", "W1"),
            ("simulate", None),
            ("choose", "S1"),
        ]:
            with self.assertRaises(ValueError):
                e.act(action, value)
        e.act("confirm")
        self.assertFalse(e.visit.warm)
        self.assertEqual(e.locked, tuple(e.visit.visible))
        self.assertEqual(e.visit.suggestion, FOUR[:2])
        e.act("choose", "neither")
        e.clear(True)
        self.assertEqual(e.visit, Visit())
        with self.assertRaises(ValueError):
            e.ready()
        with self.assertRaises(ValueError):
            e.start()
        e.ready(True)
        e.start()
        self.assertEqual(e.visit.suggestion, ("A1", "S1"))
        self.assertIsNone(e.prediction)

    def test_cancel_and_timeout(self):
        for lamp in (True, False):
            now = [2]
            e = Exhibit(Station(lamp=lamp), clock=lambda: now[0])
            e.start()
            with self.assertRaises(ValueError):
                e.act("explore", "A2")
            e.act("predict", "different")
            e.act("confirm" if lamp else "simulate")
            self.assertFalse(e.expire())
            now[0] = 122
            self.assertTrue(e.expire())
            self.assertFalse(e.expire())
            self.assertEqual(e.visit, Visit())
            self.assertEqual(e.needs_neutral, lamp)
            self.assertIsNone(e.ready(lamp))
            e.start()
            e.clear()
            self.assertEqual(e.visit, Visit())
            self.assertIsNone(e.started)

    def test_custom_inventory_duration_and_privacy(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            now = [1]
            e = Exhibit(folder=folder, clock=lambda: now[0])
            e.setup(["A2", "W1"], True)
            e.start()
            e.act("predict", "skip")
            e.act("confirm")
            e.act("choose", "A2")
            now[0] = 48
            e.clear(True)
            now[0] = 99
            self.assertEqual(e.ready(True), 98)
            self.assertEqual(
                read(folder / "manual_lamp.json"), dict(visits=1, total_seconds=98, in_target=1)
            )
            other = Exhibit(folder=folder)
            self.assertEqual(other.station.pair, ("A2", "W1"))
            self.assertTrue(other.needs_neutral)
            cards(other.station.ids, folder / "cards.html")
            html = (folder / "cards.html").read_text()
            self.assertIn("Olive", html)
            self.assertNotIn("Berry", html)
            self.assertNotIn("http", html)
            self.assertEqual(html.count("<i "), 10)

    def test_twenty(self):
        self.assertEqual(scripted()["resets"], 20)


class MeasurementTests(unittest.TestCase):
    def test_denominators(self):
        prior = audit()
        self.assertEqual(len(prior), 6)
        self.assertEqual(prior["plus_half"]["shortfall"], 96)
        for ref in prior.values():
            self.assertEqual(ref["same"] + ref["changed"] + ref["rejected"], 565)
        miss = reject("dark")
        s = fixed([(vote(), vote(1)), (vote(), vote(2)), (vote(), miss), (miss, vote())])
        self.assertEqual(s["pair_return"], 0.25)
        self.assertEqual(s["flips"], 2)
        self.assertEqual(s["lost_reference"], 1)

    def test_gate_and_card(self):
        x = np.full((40, 40, 3), 110, np.uint8)
        mask = np.ones(x.shape[:2], bool)
        for value, reason in [(110, "contrast"), (255, "highlight"), (10, "dark")]:
            with self.assertRaisesRegex(ValueError, reason):
                gate(np.full_like(x, value), mask)
        with self.assertRaisesRegex(ValueError, "missing_region"):
            gate(x, ~mask)
        x[:10] = 254
        gate(x, mask)
        x[11, 0] = 254
        with self.assertRaisesRegex(ValueError, "highlight"):
            gate(x, mask)
        tests = fixtures()
        self.assertTrue(tests["glare"]["baseline"]["accepted"])
        self.assertFalse(tests["glare"]["guided"]["accepted"])
        self.assertFalse(tests["uneven"]["baseline"]["accepted"])
        self.assertTrue(tests["dim"]["guided"]["warning"])

    def test_eye_shift_uses_only_current_pixels(self):
        rgb = np.zeros((224, 224, 3), np.uint8)
        rgb[:, 100] = 100
        support = rgb.any(2)
        points = [SimpleNamespace(x=i / 224) for i in (80, 120)]
        faces = [SimpleNamespace(keypoints=points)]
        parser = SimpleNamespace(
            det=SimpleNamespace(detect=lambda x: SimpleNamespace(detections=faces)),
            image=lambda rgb: rgb,
        )
        shifted, mask, region = center(parser, rgb, support, support)
        self.assertEqual(mask.sum(), 224)
        self.assertTrue(np.all(shifted[:, 112] == 100))
        np.testing.assert_array_equal(region, mask)
        faces.clear()
        with self.assertRaisesRegex(ValueError, "missing_eyes"):
            center(parser, rgb, support, support)

    def test_same_support_and_warning(self):
        x = np.full((224, 224, 3), 100, np.uint8)
        x[:80] = 255
        mask = np.ones(x.shape[:2], bool)
        mask[:, 112:] = False

        def parse(rgb, return_transform):
            return rgb, dict(skin=mask, hair=~mask, eye=mask), np.eye(2, 3)

        pipe = SimpleNamespace(parser=SimpleNamespace(parse=parse), score=lambda *a: vote())
        counts = Counter()
        result = inspect_frame(pipe, x, np.full(3, 0.5), counts, True, True)
        self.assertEqual(result.retry, "highlight")
        self.assertEqual(counts["preview_pixels"], 224 * 112)
        self.assertEqual(counts["preview_before"], 80 * 112)
        self.assertEqual(counts["preview_after"], 0)
        self.assertTrue(inspect_frame(pipe, x, np.full(3, 0.5), counts, False).valid)

    def test_burst(self):
        values = [vote(), vote(), vote(2), vote(2), reject("dark")]
        c = Counter()
        self.assertEqual(combine(values, c).retry, "unstable_burst")
        self.assertEqual(c["burst_rejected_unstable_burst"], 1)
        with self.assertRaises(ValueError):
            combine(values[:4], c)
        self.assertTrue(combine([vote()] * 5, c).valid)

    def test_settings_unknown(self):
        self.assertEqual(set(properties(SimpleNamespace(get=lambda key: 0)).values()), {"unknown"})
        self.assertEqual(set(properties(object()).values()), {"unsupported"})
        self.assertEqual(behavior({"exposure": 4}, {"exposure": 5}), {"exposure_changed": 1})


class TotalsTests(unittest.TestCase):
    def test_five_scans_and_retry(self):
        opts = SimpleNamespace(
            mode="baseline", exposure_lock="unknown", white_balance_lock="locked"
        )
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / "baseline/physical_images.json"

            def complete(seconds):
                t = PilotTrial()
                self.assertTrue(t.record(vote(), reject("dark"), 1, False))
                for i in range(5):
                    t.record(vote(), vote(i % 2), seconds, i == 0)
                    t.displayed(seconds + 8)
                t.save(opts, folder)
                self.assertFalse(t.pairs)
                return read(path)

            before = complete(8)
            after = complete(0.5)
            batch = difference(additive(after), additive(before))
            summary = rates(batch)
            self.assertEqual(summary["valid_p95_seconds_upper"], 0.5)
            self.assertEqual(summary["display_p95_seconds_upper"], 8.5)
            self.assertEqual(summary["pair_five_of_five"], 1)
            self.assertEqual(summary["first_five_of_five"], 0)
            self.assertEqual(summary["first_pass_pair_five_of_five"], 0)
            self.assertEqual(summary["first_pass_usable"], 0.8)
            self.assertEqual(summary["usable_per_attempt"], 5 / 6)
            self.assertEqual(summary["final_usable"], 1)
            self.assertNotIn("Autumn", json.dumps(after))
            self.assertEqual(rates(difference(batch, batch))["status"], "pending")
            with self.assertRaises(ValueError):
                difference(additive(before), additive(after))
            interrupted("guided", folder)
            self.assertEqual(read(folder / "guided/incomplete.json"), {"incomplete": 1})
            self.assertFalse((folder / "guided/physical_images.json").exists())
            self.assertEqual(read(path), after)

    def test_all_failed(self):
        trial = PilotTrial()
        miss = reject("dark")
        for i in range(5):
            trial.record(miss, miss, 0.1, False)
            trial.record(miss, miss, 0.1, True)
        raw = trial.counts(SimpleNamespace(exposure_lock="unknown", white_balance_lock="unknown"))
        self.assertIsNone(rates(raw)["valid_p95_seconds_upper"])
        self.assertEqual(rates(raw)["final_usable"], 0)

    def test_batch_and_empty_snapshot(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)

            def batch(snapshot=None, since=None):
                options = SimpleNamespace(mode="guided", snapshot=snapshot, since=since)
                with redirect_stdout(StringIO()) as result:
                    totals(options, folder)
                return json.loads(result.getvalue())

            with self.assertRaises(SystemExit):
                batch(snapshot="../invalid")
            self.assertEqual(batch(snapshot="empty")["summary"]["status"], "pending")
            with self.assertRaises(SystemExit):
                batch(snapshot="empty")
            for i in range(2):
                t = PilotTrial()
                for _ in range(5):
                    t.record(vote(), vote(), 1 + i, False)
                    t.displayed(12 + i)
                t.save(
                    SimpleNamespace(
                        mode="guided", exposure_lock="unknown", white_balance_lock="unknown"
                    ),
                    folder,
                )
                interrupted("guided", folder)
                if i == 0:
                    batch(snapshot="room")
            self.assertEqual(batch(since="empty")["summary"]["testers"], 2)
            report = batch(since="room")
            self.assertEqual(report["incomplete"], 1)
            self.assertEqual(report["summary"]["valid_p95_seconds_upper"], 2)
            self.assertEqual(report["summary"]["display_p95_seconds_upper"], 13)
            self.assertEqual(report["counts"]["testers"], 1)

    def test_no_camera_at_startup(self):
        from chromamirror.lab.__main__ import main

        with patch("cv2.VideoCapture", side_effect=AssertionError), patch(
            "sys.argv", ["cp03", "compare"]
        ), patch("chromamirror.lab.__main__.station_app") as table:
            main()
            table.assert_called_once()
