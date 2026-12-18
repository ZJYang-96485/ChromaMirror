"""CP02 fixtures use no camera, external services or participant images."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from chromamirror.audit import FEATURES
from chromamirror.common import read
from chromamirror.camera import color, pipeline
from chromamirror.camera.exposure import burst
from chromamirror.camera.frozen import frozen
from chromamirror.camera.pipeline import ranked, reject
from chromamirror.camera.rehearsal import Visit, Trial
from chromamirror.camera.replay import summary


def vote(index):
    return ranked(np.roll([0.6, 0.3, 0.08, 0.02], index), False, {"total": 2})


class CP02(unittest.TestCase):
    def test_transfer_and_lab(self):
        np.testing.assert_array_equal(color.encode(color.DECODE), np.arange(256))
        patches = np.array(
            [[0, 0, 0], [255, 255, 255], [255, 0, 0], [0, 255, 0], [0, 0, 255]], np.uint8
        )
        ref = [
            [0, 0, 0],
            [100, 0, 0],
            [53.24, 80.09, 67.20],
            [87.73, -86.18, 83.18],
            [32.30, 79.19, -107.86],
        ]
        np.testing.assert_allclose(color.lab(patches), ref, atol=0.02)
        self.assertLess(color.check_patches()["mean_delta_e76_after"], 1)
        with self.assertRaises(ValueError):
            color.neutral_gains(np.zeros((20, 20, 3), np.uint8))

    def test_mask_feature_order(self):
        frame = np.full((60, 60, 3), (255, 0, 0), np.uint8)
        frame[:20] = 0
        mask = np.ones((60, 60), bool)
        mask[:10] = False
        categories = np.full(mask.shape, 3, np.uint8)
        categories[:20] = 1
        masks = pipeline.regions(categories, mask, np.array([[14, 32], [47, 32]]))
        self.assertEqual(masks["hair"].sum(), 600)
        self.assertTrue(masks["eye"].any())
        self.assertFalse((masks["eye"] & masks["skin"]).any())
        x = color.feature_vector(frame, masks)
        self.assertEqual(len(x), 30)
        self.assertAlmostEqual(x[FEATURES.index("L_mean_skin")], 53.24, places=2)
        self.assertEqual(x[FEATURES.index("L_mean_hair")], 0)
        self.assertAlmostEqual(x[FEATURES.index("Chroma_mean_skin")], 104.55, places=2)
        self.assertAlmostEqual(x[FEATURES.index("ITA_mean_skin")], 2.76, places=2)
        masks["hair"][:] = False
        self.assertTrue(np.isnan(color.feature_vector(frame, masks)[10:20]).all())

    def test_linear_perturbations(self):
        x = np.full((24, 24, 3), 128, np.uint8)
        keep = np.ones(x.shape[:2], bool)
        keep[:3] = False
        a, m, clipped, total = color.perturb(x, keep, "plus_one")
        self.assertEqual(total, 21 * 24)
        self.assertEqual(clipped, 0)
        self.assertTrue((a[m] == 176).all())
        self.assertTrue((a[~m] == 0).all())
        for key in color.CONDITIONS:
            y, s, *_ = color.perturb(x, keep, key)
            np.testing.assert_array_equal(y, color.perturb(x, keep, key)[0])
            self.assertFalse(y[~s].any())
        self.assertFalse(color.shift(x, 8)[:, :8].any())

    def test_no_guess(self):
        for frame in (
            None,
            np.ones((32, 32)),
            np.zeros((250, 250, 3), np.uint8),
            np.full((500, 500, 3), 255, np.uint8),
        ):
            with self.assertRaises(ValueError):
                pipeline.check_frame(frame)
        p = pipeline.Parser.__new__(pipeline.Parser)
        p.image = lambda x: x
        for count in [0, 2]:
            p.det = SimpleNamespace(detect=lambda x: SimpleNamespace(detections=[None] * count))
            with self.assertRaises(ValueError):
                p.parse(np.full((224, 224, 3), 128, np.uint8))
        with self.assertRaises(ValueError):
            pipeline.quality(
                np.full((224, 224, 3), [255, 89, 34], np.uint8), np.ones((224, 224), bool)
            )

    def test_pair_denominators(self):
        a = vote(0)
        reverse = ranked(np.array([0.3, 0.6, 0.08, 0.02]), False, {"total": 3})
        bad = reject("retry", {"total": 1})
        stats = summary([(a, reverse, 0), (a, bad, 0), (bad, a, 3)])
        self.assertEqual(stats["pair_hits"], 1)
        self.assertEqual(stats["flip_rate"], 1)
        self.assertEqual(stats["exact_pair"], 1)
        self.assertEqual(stats["return_initial"], 0.5)
        self.assertEqual(stats["return_all"], 1 / 3)
        self.assertEqual(stats["eligible"], 2)
        self.assertIsNone(summary([(a, bad, None)])["flip_rate"])
        self.assertFalse(burst([bad, a, a]).valid)
        self.assertFalse(burst([vote(i % 4) for i in range(5)]).valid)
        self.assertTrue(burst([a, a, a, bad, bad]).valid)
        self.assertEqual(burst([a, reverse, a, bad]).pair, a.pair)

    def test_camera_free_and_reset(self):
        with patch("cv2.VideoCapture", side_effect=AssertionError), patch(
            "torch.load", side_effect=AssertionError
        ):
            visit = Visit()
            visit.start(("Autumn", "Summer"), now=5)
            fixed = visit.suggestion
            visit.act("swap")
            visit.act("explore", "W2")
            visit.act("light")
            self.assertTrue(visit.warm)
            self.assertEqual(visit.suggestion, fixed)
            visit.act("choose", "W2")
            self.assertTrue(visit.timed_out(125))
            self.assertEqual(visit, Visit())
            visit.start(("Winter", "Spring"))
            self.assertNotIn("W2", visit.visible)
            visit.reset()
            self.assertEqual(visit, Visit())

    def test_trial_counts_no_inheritance(self):
        trial = Trial()
        bad = reject("retry")
        trial.add(bad, bad, 0.2, finish=False)
        for i in range(5):
            v = vote(0) if i else ranked(np.array([0.3, 0.6, 0.08, 0.02]), False, {})
            trial.add(v, v, 1.5, retry=i == 0)
        options = SimpleNamespace(
            path="features", exposure_lock="unknown", white_balance_lock="locked"
        )
        with TemporaryDirectory() as d:
            trial.save(options, Path(d))
            result = read(Path(d) / "physical_features.json")
            self.assertEqual(result["pairs_of_five"][5], 1)
            self.assertEqual(result["firsts_of_five"][4], 1)
            self.assertEqual(result["attempts"], 6)
            self.assertEqual(result["failures"], 1)
            self.assertEqual(result["retries"], 1)
            self.assertEqual(result["valid_p95_seconds_upper"], 1.5)
            self.assertEqual(trial, Trial())
            for _ in range(5):
                trial.add(bad, bad, 1)
            trial.save(options, Path(d))
            self.assertEqual(read(Path(d) / "physical_features.json")["pairs_of_five"][0], 1)

    @unittest.skipUnless(
        Path("runs/cp01/models/strict_full_torch_2.pt").is_file(),
        "local research checkpoint absent",
    )
    def test_frozen_reload(self):
        import torch

        with torch.inference_mode():
            pack, run = frozen("features")
            x = torch.zeros(1, 30, dtype=torch.float64)
            x[:, 10:] = torch.nan
            p = run(x)
            self.assertEqual(pack["columns"], FEATURES)
            self.assertAlmostEqual(float(p.sum()), 1, places=5)
            torch.testing.assert_close(p, frozen("features")[1](x))
