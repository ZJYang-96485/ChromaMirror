"""Explicit sRGB, D65/2-degree Lab and reference-card arithmetic."""

import numpy as np

from ..audit import FEATURES, REGIONS

XYZ = np.array(
    [
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ]
)
WHITE = np.array([0.95047, 1.0, 1.08883])
LEVELS = np.arange(256) / 255.0
DECODE = np.where(LEVELS <= 0.04045, LEVELS / 12.92, ((LEVELS + 0.055) / 1.055) ** 2.4)
CONDITIONS = {
    "original": (0, 1.0, 1.0, 0),
    "minus_half": (-0.5, 1.0, 1.0, 0),
    "plus_half": (0.5, 1.0, 1.0, 0),
    "minus_one": (-1, 1.0, 1.0, 0),
    "plus_one": (1, 1.0, 1.0, 0),
    "red_gain": (0, 1.1, 0.9, 0),
    "blue_gain": (0, 0.9, 1.1, 0),
    "left": (0, 1.0, 1.0, -8),
    "right": (0, 1.0, 1.0, 8),
    "combined": (0.5, 1.1, 0.9, 8),
}
MILD = ("minus_half", "plus_half", "red_gain", "blue_gain", "left", "right")


def encode(linear):
    x = np.clip(linear, 0, 1)
    return np.rint(
        255 * np.where(x <= 0.0031308, 12.92 * x, 1.055 * x ** (1 / 2.4) - 0.055)
    ).astype(np.uint8)


def lab(rgb):
    xyz = DECODE[rgb] @ XYZ.T / WHITE
    d = 6 / 29
    x, y, z = np.where(xyz > d**3, np.cbrt(xyz), xyz / (3 * d * d) + 4 / 29).T
    return np.column_stack([116 * y - 16, 500 * (x - y), 200 * (y - z)])


def feature_vector(rgb, masks):
    values = {}
    for region in REGIONS:
        pixels = rgb[masks[region]]
        if len(pixels) < 20:
            if region == "skin":
                raise ValueError("Face the light and move closer.")
            continue
        l, a, b = lab(pixels).T
        # Signed arctangent convention in [-90,90], not an atan2 quadrant.
        ita = np.rad2deg(np.arctan((l - 50) / np.where(np.abs(b) < 1e-8, 1e-8, b)))
        for channel, v in zip(("L", "a", "b", "ITA", "Chroma"), (l, a, b, ita, np.hypot(a, b))):
            values[f"{channel}_mean_{region}"] = v.mean()
            values[f"{channel}_std_{region}"] = v.std(ddof=0)
    return np.array([values.get(key, np.nan) for key in FEATURES])


def shift(x, dx):
    if not dx:
        return x
    out = np.zeros_like(x)
    if dx > 0:
        out[:, dx:] = x[:, :-dx]
    else:
        out[:, :dx] = x[:, -dx:]
    return out


def perturb(rgb, mask, key):
    ev, r, b, dx = CONDITIONS[key]
    lut = DECODE[:, None] * (2.0**ev) * np.array([r, 1, b])
    colors = encode(lut)
    adjusted = np.stack([colors[rgb[:, :, c], c] for c in range(3)], axis=-1)
    adjusted[~mask] = 0
    clipped = np.logical_or.reduce([lut[rgb[:, :, c], c] > 1 for c in range(3)]) & mask
    return shift(adjusted, dx), shift(mask, dx), int(clipped.sum()), int(mask.sum())


def neutral_gains(gray, target=0.18):
    """Estimate gains using only a measured neutral patch, never the stress parameters."""
    if gray.ndim != 3 or gray.shape[2] != 3 or gray.size < 12:
        raise ValueError("Fill the guide with a matte gray reference.")
    linear = DECODE[gray].reshape(-1, 3)
    med = np.median(linear, axis=0)
    if med.min() < 0.025 or med.max() > 0.8 or np.max(linear.std(0) / med) > 0.18:
        raise ValueError("Light the gray card evenly and remove glare.")
    return target / med


def correct(rgb, gains):
    lut = encode(DECODE[:, None] * gains)
    return np.stack([lut[rgb[:, :, i], i] for i in range(3)], axis=-1)


def check_patches():
    colors = np.array(
        [
            [220, 70, 40],
            [55, 115, 195],
            [60, 185, 80],
            [105, 100, 105],
            [195, 180, 100],
            [35, 45, 60],
        ],
        np.uint8,
    )
    gain = np.array([0.82, 0.92, 1.13])
    card = np.tile(encode(0.18 * gain), (20, 20, 1))
    seen = encode(DECODE[colors] * gain)
    fixed = correct(seen[None], neutral_gains(card))[0]
    return dict(
        held_out=len(colors),
        mean_delta_e76_before=float(np.linalg.norm(lab(colors) - lab(seen), axis=1).mean()),
        mean_delta_e76_after=float(np.linalg.norm(lab(colors) - lab(fixed), axis=1).mean()),
    )
