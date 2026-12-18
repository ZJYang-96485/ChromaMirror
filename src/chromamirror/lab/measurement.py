"""Shared diagnostics for the frozen MobileNet. Only count pixels on the same support."""

from collections import Counter
from time import perf_counter

from ..camera.color import neutral_gains, shift
from ..camera.pipeline import quality, reject


def check_card(patch, guided):
    gains = neutral_gains(patch)
    if guided and (patch.max() >= 254 or patch.min() <= 1):
        raise ValueError("Remove glare and shadows from the gray card.")
    return gains


def clipping(before, after, support):
    def count(x):
        return int((x[support].max(1) >= 254).sum())

    return Counter(pixels=int(support.sum()), before=count(before), after=count(after), frames=1)


def gate(rgb, support):
    try:
        quality(rgb, support)
    except ValueError:
        if support.sum() < 900:
            raise ValueError("missing_region") from None
        peaks = rgb[support].max(1)
        if (peaks >= 254).mean() > 0.25:
            raise ValueError("highlight") from None
        if (peaks <= 12).mean() > 0.35:
            raise ValueError("dark") from None
        raise ValueError("contrast") from None


def center(parser, rgb, support, region):
    clean = rgb.copy()
    clean[~support] = 0
    faces = parser.det.detect(parser.image(clean)).detections
    if len(faces) != 1 or len(faces[0].keypoints) < 2:
        raise ValueError("missing_eyes")
    midpoint = sum(p.x for p in faces[0].keypoints[:2]) / 2
    dx = round((0.5 - midpoint) * rgb.shape[1])
    if abs(dx) > 40:
        raise ValueError("missing_eyes")
    return shift(clean, dx), shift(support, dx), shift(region, dx)


def score(pipe, rgb, support, region, align, masked=False):
    gate(rgb, region)
    if align:
        rgb, support, region = center(pipe.parser, rgb, support, region)
        gate(rgb, region)
    return pipe.score("images", rgb, support, verified=masked)


def measure(pipe, frame, mask, align, pixels):
    start = perf_counter()
    try:
        if mask is None:
            try:
                rgb, parts = pipe.parser.parse(frame)
            except ValueError:
                raise ValueError("missing_region") from None
            region = parts["skin"]
            support = region | parts["hair"] | parts["eye"]
        else:
            rgb = frame
            region = support = mask
        # Neither validation corpus contains a paired reference card.
        pixels.update(clipping(rgb, rgb, region))
        reading = score(pipe, rgb, support, region, align, mask is not None)
    except ValueError as exc:
        reading = reject(str(exc))
    reading.times_ms["total"] = 1000 * (perf_counter() - start)
    return reading
