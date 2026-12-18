"""Synthetic fixtures only. No network or third-party records."""

import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
import pandas as pd
import torch

from chromamirror import audit, download, evaluate, models, tabular, vision
from chromamirror.common import CLASSES, sha


class OfflineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        evaluate.offline()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            download.download("https://example.invalid", self.root / "missing", offline=True)

    def test_reject_invalid_payloads(self):
        file = self.root / "input"
        for body in (
            b"",
            b"<html>login",
            b" <!DOCTYPE html>",
            b"version https://git-lfs.github.com/spec/v1",
        ):
            file.write_bytes(body)
            with self.assertRaises((ValueError, FileNotFoundError)):
                download.validate(file)
        file.write_bytes(b"fixture")
        with self.assertRaises(ValueError):
            download.validate(file, digest="0" * 64)
        with self.assertRaises(ValueError):
            download.validate(file, size=8)

    def test_cache_hit_and_damaged_input(self):
        path = self.root / "table"
        path.write_bytes(b"fixture")
        digest = sha(path)
        with patch("requests.get", side_effect=AssertionError("network used")):
            self.assertEqual(download.download("unused", path, digest=digest), digest)
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                download.download("unused", path, digest=digest, offline=True)

    def test_unsafe_archive(self):
        path = self.root / "unsafe.zip"
        for bad in ("../escape", "/absolute", "path\\..\\other"):
            with ZipFile(path, "w") as f:
                f.writestr(bad, "fixture")
            with self.assertRaises(ValueError):
                download.validate(path, kind="zip")

    def test_schema(self):
        expected = {
            f"{c}_{s}_{r}"
            for c in ["L", "a", "b", "ITA", "Chroma"]
            for s in ["std", "mean"]
            for r in ["skin", "eye", "hair"]
        }
        self.assertEqual(set(audit.FEATURES), expected)
        self.assertEqual(len(audit.FEATURES), 30)
        self.assertTrue(all(f.endswith("_skin") for f in audit.FEATURES[:10]))
        self.assertEqual(CLASSES, ["Autumn", "Spring", "Summer", "Winter"])
        self.assertEqual(
            [audit.label(s) for s in ("Autumn_Deep", "spring_light", "summer_soft", "winter_cool")],
            list(range(4)),
        )
        for bad in ("Spring", "Spring_Deep", "unknown_light"):
            with self.assertRaises(ValueError):
                audit.label(bad)

    def test_split(self):
        df = pd.DataFrame(
            dict(
                target=np.arange(104) % 4,
                partition=["train"] * 100 + ["test"] * 4,
                season_subtype=["s"] * 104,
            )
        )
        keys = list(range(104))
        keys[1] = keys[100]
        keys[4] = keys[5]
        ids = [None] * 104
        ids[2] = ids[3] = "group"
        self.assertIsNone(audit.subject(float("nan")))
        self.assertIsNone(audit.subject(" unknown "))
        args = (df, keys, ids, [(6, 7), (8, 100)])
        split, stats = audit.make_split(*args)
        self.assertEqual(audit.make_split(*args)[0], split)
        self.assertEqual(split["test"], [100, 101, 102, 103])
        self.assertEqual(stats["excluded_training"], 2)
        self.assertEqual(stats["near_across_test"], 1)
        a, b = set(split["fit"]), set(split["validation"])
        self.assertFalse(a & b)
        self.assertEqual(a | b, set(range(100)) - {1, 8})
        for pair in ({2, 3}, {4, 5}, {6, 7}):
            self.assertTrue(pair <= a or pair <= b)
        self.assertGreater(len(b), 10)
        self.assertEqual(audit.near_pairs([0, 15, 31, 0], [0, 1, 2, 0]), [(0, 1), (1, 2), (1, 3)])

    def test_preprocessing(self):
        values = np.array([[1.0, np.nan], [3.0, 4.0], [1e6, 20.0]])
        x, params = tabular.preprocess(values, [0, 1])
        np.testing.assert_array_equal(params["median"].numpy(), [2, 4])
        np.testing.assert_array_equal(x[:2], [[-1, 0], [1, 0]])

    def test_scores(self):
        stats = models.scores(
            np.array([0, 2]), np.array([[0.5, 0.2, 0.2, 0.1], [0.4, 0.1, 0.3, 0.2]])
        )
        self.assertEqual(stats["top2"], 1)
        self.assertEqual(stats["top1"], 0.5)
        for bad in (np.ones((2, 4)), np.ones((2, 2)), np.full((2, 4), np.nan)):
            with self.assertRaises((ValueError, AssertionError)):
                models.scores(np.arange(2), bad)

    def test_reload(self):
        with patch.object(models, "MODELS", self.root), torch.inference_mode():
            net = models.mlp(10).eval()
            x = torch.randn(16, 10, dtype=torch.float64)
            p = net(x.float()).softmax(1).numpy()
            models.save(
                "example",
                dict(
                    weights=net.state_dict(),
                    kind="torch",
                    columns=audit.FEATURES[:10],
                    split_sha256="ok",
                    median=torch.zeros(10),
                    mean=torch.zeros(10),
                    scale=torch.ones(10),
                ),
                p,
            )
            pack, predict = models.restore("example", "ok")
            np.testing.assert_allclose(predict(x).numpy(), p)
            with self.assertRaises(ValueError):
                models.restore("example", "changed")

    @unittest.skipUnless(importlib.util.find_spec("torchvision"), "optional vision dependencies")
    def test_vision(self):
        from PIL import Image

        pixels = np.zeros((224, 224, 3), dtype=np.uint8)
        pixels[1:10, :10, :] = (190, 130, 50)
        path = self.root / "synthetic.png"
        Image.fromarray(pixels).save(path)
        _, _, black, rgb, mode = audit.image_info(path)
        self.assertEqual(mode, "RGB")
        self.assertGreater(black, 0)
        np.testing.assert_allclose(rgb, [190, 130, 50])
        batch = vision.pixels(path)[None]
        rgba = Image.fromarray(pixels).convert("RGBA")
        rgba.save(path)
        torch.testing.assert_close(vision.pixels(path), batch[0])
        self.assertEqual(audit.image_info(path)[-1], "RGBA")
        rgba.putalpha(100)
        rgba.save(path)
        with self.assertRaises(ValueError):
            vision.pixels(path)
        norm = vision.transform(batch)
        self.assertEqual(norm.shape, (1, 3, 224, 224))
        torch.testing.assert_close(norm.flip(3), vision.transform(batch, torch.tensor([True])))
        net = models.mobile()
        vision.configure(net, False)
        self.assertFalse(
            any(m.training for m in net.modules() if isinstance(m, torch.nn.BatchNorm2d))
        )
        self.assertTrue(all(not p.requires_grad for p in net.features.parameters()))
        self.assertTrue(all(p.requires_grad for p in net.classifier[-1].parameters()))
        with torch.no_grad():
            net.eval()
            torch.testing.assert_close(net(norm), net.classifier[-1](vision.embed(net, norm)))
        Image.fromarray(pixels[:10]).save(path)
        with self.assertRaises(ValueError):
            audit.image_info(path)

    @unittest.skipUnless(importlib.util.find_spec("torchvision"), "optional vision dependencies")
    def test_image_resume(self):
        # Exercise both phases and the offline restore path on tiny synthetic inputs.
        parts = {
            "fit": list(range(8)),
            "validation": list(range(8, 24)),
            "test": list(range(24, 40)),
        }
        frame = pd.DataFrame(dict(target=np.arange(40) % 4, path=np.arange(40)))
        model_dir = self.root / "models"
        initial = models.mobile()

        def data(i):
            return torch.full((3, 224, 224), i + 25, dtype=torch.uint8)

        with (
            patch.object(vision, "RUN", self.root),
            patch.object(models, "RUN", self.root),
            patch.object(models, "MODELS", model_dir),
            patch.object(vision, "device", return_value="cpu"),
            patch.object(vision, "image_frame", return_value=frame),
            patch.object(vision, "pixels", side_effect=data),
            patch.object(vision, "WEIGHTS", Path(__file__)),
            patch.object(vision, "mobile", return_value=initial),
            patch.object(vision, "partitions", return_value=(parts, "fixture")),
            patch.dict(vision.CFG, head_epochs=1, tune_epochs=1),
            patch("builtins.print"),
        ):
            vision.train()
            before = sha(self.root / "vision_resume.pt")
            vision.train()
            self.assertEqual(before, sha(self.root / "vision_resume.pt"))
            pack, predict = models.restore("images_mobile", "fixture")
            expected = np.load(model_dir / "images_mobile.npy")
            x = vision.transform(torch.stack([data(i) for i in parts["validation"]]))
            with torch.no_grad():
                np.testing.assert_allclose(predict(x).numpy(), expected, atol=1e-5)
            self.assertEqual(pack["classes"], CLASSES)


if __name__ == "__main__":
    unittest.main()
