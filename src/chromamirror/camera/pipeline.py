"""Single-frame research inference. No identity lookup or recording."""

from dataclasses import dataclass
from time import perf_counter

import cv2
import numpy as np
import torch

from ..common import CLASSES, DATA, sha
from ..vision import transform
from .color import correct, feature_vector
from .frozen import frozen

ASSETS = {
    "face_detector/blaze_face_short_range/float16": "b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f",
    "image_segmenter/selfie_multiclass_256x256/float32": "c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0",
}
HELP = "Use one face, centered and facing the camera."


def assets(download=False):
    paths = []
    for route, digest in ASSETS.items():
        name = route.split("/")[1] + ".tflite"
        path = DATA / "cp02" / name
        if download:
            from ..download import download as fetch

            fetch(
                "https://storage.googleapis.com/mediapipe-models/" + route + "/1/" + name,
                path,
                digest=digest,
                limit=20_000_000,
            )
        if sha(path) != digest:
            raise ValueError("Damaged local MediaPipe asset")
        paths.append(str(path))
    return paths


def check_frame(frame):
    if (
        not isinstance(frame, np.ndarray)
        or frame.dtype != np.uint8
        or frame.ndim != 3
        or frame.shape[2] != 3
        or min(frame.shape[:2]) < 96
    ):
        raise ValueError("Supply a clear RGB frame of at least 96 pixels per side.")
    if frame.max() < 24 or frame.min() > 235:
        raise ValueError("Adjust the neutral light before trying again.")


def quality(frame, support):
    if support.sum() < 900:
        raise ValueError("Move closer so your face fills the guide.")
    pixels = frame[support]
    if (pixels.max(1) >= 254).mean() > 0.25 or (pixels.max(1) <= 12).mean() > 0.35:
        raise ValueError("Adjust exposure until detail returns to the face.")
    if pixels[:, 1].std() < 6:
        raise ValueError("Hold still and focus on your face.")


def square(frame, box):
    x, y, w, h = box
    side = int(round(max(w, h) * 1.64))
    left = int(round(x + w * 0.5 - side * 0.5))
    top = int(round(y + h * 0.40 - side * 0.5))
    # Sample the requested square, with an independent in-frame support map.
    src = np.float32([[left, top], [left + side, top], [left, top + side]])
    matrix = cv2.getAffineTransform(src, np.float32([[0, 0], [224, 0], [0, 224]]))
    rgb = cv2.warpAffine(frame, matrix, (224, 224))
    support = cv2.warpAffine(np.ones(frame.shape[:2], np.uint8), matrix, (224, 224)) == 1
    return rgb, support, matrix


def regions(categories, support, eyes):
    face = (categories == 3) & support
    hair = (categories == 1) & support
    area = np.zeros(face.shape, np.uint8)
    d = np.linalg.norm(eyes[0] - eyes[1])
    if d < 18:
        raise ValueError("Look straight at the camera.")
    for pt in eyes:
        cv2.ellipse(
            area,
            tuple(np.rint(pt).astype(int)),
            (round(0.20 * d), round(0.105 * d)),
            0,
            0,
            360,
            1,
            -1,
        )
    eye = face & (area > 0)
    return dict(skin=face & ~eye, hair=hair, eye=eye)


class Parser:
    def __init__(self):
        import mediapipe as mp

        self.mp = mp
        v = mp.tasks.vision
        det, seg = assets()
        base = mp.tasks.BaseOptions
        self.det = v.FaceDetector.create_from_options(
            v.FaceDetectorOptions(
                base_options=base(model_asset_path=det), min_detection_confidence=0.55
            )
        )
        self.seg = v.ImageSegmenter.create_from_options(
            v.ImageSegmenterOptions(
                base_options=base(model_asset_path=seg),
                output_category_mask=True,
                output_confidence_masks=False,
            )
        )
        if self.seg.labels[1:4] != ["hair", "body-skin", "face-skin"]:
            raise ValueError("Unexpected segmenter output order")

    def image(self, rgb):
        return self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))

    def close(self):
        self.det.close()
        self.seg.close()

    def parse(self, frame, known=None, *, return_transform=False):
        check_frame(frame)
        h, w = frame.shape[:2]
        ratio = min(1, 512 / max(h, w))
        small = (
            cv2.resize(frame, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
            if ratio < 1
            else frame
        )
        faces = self.det.detect(self.image(small)).detections
        if len(faces) != 1:
            raise ValueError(HELP if not faces else "Keep only one person in the frame.")
        found = faces[0]
        b = found.bounding_box
        x, y, bw, bh = np.array([b.origin_x, b.origin_y, b.width, b.height]) / ratio
        if (
            min(bw, bh) < 0.17 * min(h, w)
            or x < -0.05 * bw
            or y < -0.05 * bh
            or x + bw > w + 0.05 * bw
            or y + bh > h + 0.05 * bh
        ):
            raise ValueError("Reposition so the whole face is inside the guide.")
        eyes = np.array([[p.x * w, p.y * h] for p in found.keypoints[:2]])
        if known is None:
            rgb, support, matrix = square(frame, (x, y, bw, bh))
            eyes = eyes @ matrix[:, :2].T + matrix[:, 2]
        else:
            rgb, support = frame, known
        result = self.seg.segment(self.image(rgb))
        masks = regions(result.category_mask.numpy_view().reshape(224, 224), support, eyes)
        if masks["skin"].sum() < 900:
            raise ValueError("Remove obstructions and face the light.")
        if return_transform:
            # Reuse the exact detected crop for before/after card diagnostics.
            return rgb, masks, matrix if known is None else None
        return rgb, masks


@dataclass
class Reading:
    ranking: tuple
    pair: frozenset
    probabilities: np.ndarray | None
    retry: str
    verified: bool
    times_ms: dict
    regions: tuple = ()
    skin_lab: tuple = ()

    @property
    def valid(self):
        return self.probabilities is not None


def ranked(p, verified, times, **kwargs):
    if p.shape != (4,) or not np.isfinite(p).all() or (p < 0).any() or abs(p.sum() - 1) > 1e-5:
        raise ValueError("Retry the scan.")
    labels = tuple(CLASSES[i] for i in np.argsort(-p, kind="stable"))
    return Reading(labels, frozenset(labels[:2]), p, "", verified, times, **kwargs)


def reject(message, times=None):
    return Reading((), frozenset(), None, message, False, times or {})


class Pipeline:
    def __init__(self, paths=("features", "images"), parse=True):
        torch.set_num_threads(1)
        cv2.setNumThreads(1)
        self.predict = {k: frozen(k)[1] for k in paths}
        self.parser = Parser() if parse else None

    def close(self):
        if self.parser:
            self.parser.close()

    @torch.inference_mode()
    def score(self, key, rgb, support, masks=None, verified=False):
        if key == "features":
            x = feature_vector(rgb, masks)
            data = torch.tensor(x[None], dtype=torch.float64)
            info = dict(
                regions=tuple(k for k, v in masks.items() if v.sum() >= 20),
                skin_lab=tuple(x[[0, 2, 4]]),
            )
        else:
            clean = rgb.copy()
            clean[~support] = 0
            data = transform(torch.from_numpy(clean).permute(2, 0, 1)[None])
            info = {}
        return ranked(self.predict[key](data).numpy()[0], verified, {}, **info)

    def scan(self, frame, gains=None):
        """RGB uint8 in, independent quality, retry, ranking, set and stage times per path out."""
        t = perf_counter()
        try:
            check_frame(frame)
            if gains is not None:
                frame = correct(frame, gains)
            ready = perf_counter()
            rgb, masks = self.parser.parse(frame)
            quality(rgb, masks["skin"])
            support = masks["skin"] | masks["eye"] | masks["hair"]
            parsed = perf_counter()
        except ValueError as exc:
            return {
                key: reject(str(exc), dict(total=(perf_counter() - t) * 1000))
                for key in self.predict
            }
        result = {}
        for key in self.predict:
            before = perf_counter()
            try:
                reading = self.score(key, rgb, support, masks)
            except ValueError as exc:
                reading = reject(str(exc))
            elapsed = perf_counter() - before
            reading.times_ms = dict(
                input=1000 * (ready - t),
                parse=1000 * (parsed - ready),
                infer=elapsed * 1000,
                total=(parsed - t + elapsed) * 1000,
            )
            result[key] = reading
        return result
