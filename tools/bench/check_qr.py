"""Check actual Chrome canvas exports after ./cp041 verify. No capture device."""

import json
from pathlib import Path
import cv2
from chromamirror.roller.assets import PALETTES

folder = Path("runs/cp041")
detector = cv2.QRCodeDetector()
for tag, row in PALETTES.items():
    image = cv2.imread(str(folder / f"qr-{tag}.png"), cv2.IMREAD_GRAYSCALE)
    assert image is not None and image.shape == (225, 225)
    text, _, _ = detector.detectAndDecode(image)
    expected = f"ChromaMirror\n{tag} {row['name']}\n{row['season']}-inspired\n" + " ".join(
        row["colors"]
    )
    if text != expected or text != row["text"]:
        raise ValueError(f"Wrong QR payload for {tag}")
print("All eight browser-rendered QR codes match the CP04 text palettes.")
(folder / "qr.json").write_text(
    json.dumps({"decoder": "OpenCV " + cv2.__version__, "exact": len(PALETTES)})
)
