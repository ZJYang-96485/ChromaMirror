"""Exercise the private UI with a fake video backend and no inference hardware."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import tkinter as tk

import numpy as np

from chromamirror.camera.pipeline import ranked, reject
from chromamirror.lab.pilot import Pilot
from chromamirror.common import read


class Device:
    def __init__(self, *args):
        self.active = True
        self.reads = 0

    def isOpened(self):
        return self.active

    def release(self):
        self.active = False

    def read(self):
        self.reads += 1
        return self.active, np.full((240, 320, 3), 118, np.uint8)

    def get(self, key):
        return 0


def check():
    options = SimpleNamespace(
        mode="guided", device=0, exposure_lock="unknown", white_balance_lock="unknown"
    )
    with TemporaryDirectory() as tmp, patch(
        "cv2.VideoCapture", side_effect=Device
    ) as opened, patch("chromamirror.lab.pilot.Pipeline"), patch(
        "chromamirror.lab.pilot.inspect_frame"
    ) as scan:
        folder = Path(tmp)
        root = tk.Tk()
        root.withdraw()
        app = Pilot(root, options, folder)

        def bounds():
            root.update_idletasks()
            w, h = app.page.winfo_reqwidth() + 56, app.page.winfo_reqheight() + 40
            assert w <= 900 and h <= 640, (w, h)

        bounds()
        app.open_camera()
        app.begin()
        bounds()
        assert not opened.called
        opened.side_effect = OSError("missing device")
        app.open_camera()
        assert app.camera is app.trial is None
        opened.side_effect = Device
        app.begin()
        app.open_camera()
        camera = app.camera
        camera.active = False
        app.calibrate()
        assert app.trial is app.gains is app.camera is None
        app.begin()
        app.open_camera()
        camera = app.camera
        app.deadline = 1
        app.tick()
        assert not camera.active and app.camera is app.trial is None
        app.begin()
        app.open_camera()
        app.calibrate()
        camera = app.camera
        scan.side_effect = [reject("highlight")]
        app.capture()
        bounds()
        assert not camera.active and not app.retry and app.trial.attempts == 0
        assert app.trial.diagnostics["warnings"] == 1
        for i in range(6):
            app.open_camera()
            bounds()
            camera = app.camera
            app.calibrate()
            bounds()
            assert app.gains is not None
            count = camera.reads

            reading = (
                reject("dark") if i == 0 else ranked(np.array([0.5, 0.3, 0.1, 0.1]), False, {})
            )
            scan.side_effect = [None] + [reading] * 5
            app.capture()
            bounds()
            assert camera.reads == count + 6 and not camera.active
            assert app.camera is app.gains is app.handle is app.card_settings is None
            if i == 0:
                assert app.retry
                app.prepare()
            else:
                app.advance()
        assert app.trial is None and app.started is None and not app.retry
        counts = read(folder / "guided/physical_images.json")
        assert counts["retries"] == 1 and counts["attempts"] == 6
        assert counts["first_pass_usable"] == 0.8 and counts["pair_five_of_five"] == 1
        assert read(folder / "guided/incomplete.json") == {"incomplete": 3}
        app.begin()
        app.open_camera()
        camera = app.camera
        app.manual()
        assert not camera.active and app.in_manual and app.trial is app.pipe is None
        root.destroy()
        print("Synthetic pilot UI passed. No real devices used.")


if __name__ == "__main__":
    check()
