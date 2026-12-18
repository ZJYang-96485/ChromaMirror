"""Local, opt-in five-scan pilot. Nothing opens a device before the preview button."""

from collections import Counter
from time import monotonic
import tkinter as tk
import math

import cv2

from ..camera.color import correct
from ..camera.exposure import burst
from ..camera.pipeline import Pipeline, check_frame, reject
from ..camera.rehearsal import SWATCHES
from ..camera.screen import PAPER, Screen, TEAL
from . import OUT
from .counts import PilotTrial, interrupted
from .measurement import check_card, clipping, gate
from .table import Exhibit

MESSAGES = {
    "highlight": "Highlights are clipped. Reduce light or exposure and recalibrate.",
    "dark": "Too little detail in shadow. Check the neutral light and recalibrate.",
    "contrast": "Contrast is low. Hold still and check focus.",
    "missing_region": "Keep one unobstructed face in the center.",
    "unstable_burst": "The shortlist changed. Hold still under steady neutral light.",
}
PROPERTIES = {
    "exposure": "EXPOSURE",
    "auto_exposure": "AUTO_EXPOSURE",
    "temperature": "WB_TEMPERATURE",
    "auto_wb": "AUTO_WB",
}


def properties(cam):
    result = {}
    for name, code in PROPERTIES.items():
        prop = getattr(cv2, "CAP_PROP_" + code, None)
        try:
            value = cam.get(prop) if prop is not None else None
        except (cv2.error, AttributeError, TypeError):
            value = None
        # Many video backends return zero even for unsupported properties.
        if value is None:
            result[name] = "unsupported"
        elif not math.isfinite(value) or value in (0, -1):
            result[name] = "unknown"
        else:
            result[name] = value
    return result


def behavior(before, after):
    counts = Counter()
    for key, a in before.items():
        b = after[key]
        if "unsupported" in (a, b):
            status = "unsupported"
        elif "unknown" in (a, b):
            status = "unknown"
        else:
            status = "unchanged" if a == b else "changed"
        counts[key + "_" + status] += 1
    return counts


def inspect_frame(pipe, frame, gains, diagnostics, guided, preflight=False):
    stage = "preview_" if preflight else "frame_"
    try:
        try:
            check_frame(frame)
            rgb, parts, matrix = pipe.parser.parse(correct(frame, gains), return_transform=True)
        except ValueError:
            if frame.min() > 235:
                raise ValueError("highlight") from None
            if frame.max() < 24:
                raise ValueError("dark") from None
            raise ValueError("missing_region") from None
        raw = cv2.warpAffine(frame, matrix, (224, 224))
        skin = parts["skin"]
        for key, n in clipping(raw, rgb, skin).items():
            diagnostics[stage + key] += n
        if guided:
            gate(raw, skin)
        gate(rgb, skin)
        if preflight:
            return None
        return pipe.score("images", rgb, skin | parts["hair"] | parts["eye"])
    except ValueError as exc:
        reason = str(exc) if str(exc) in MESSAGES else "missing_region"
        diagnostics[stage + "rejected_" + reason] += 1
        return reject(reason)


def combine(readings, diagnostics):
    if len(readings) != 5:
        raise ValueError("A burst requires five fresh frames.")
    result = burst(readings)
    if not result.valid:
        reason = "unstable_burst" if sum(r.valid for r in readings) >= 3 else result.retry
        diagnostics["burst_rejected_" + reason] += 1
        return reject(reason)
    return result


class Pilot(Screen):
    def __init__(self, root, options, folder=OUT):
        self.folder = folder
        self.in_manual = False
        self.guided = options.mode == "guided"
        super().__init__(root, options)

    def discard_preview(self):
        if getattr(self, "page", None) is not None and self.root.winfo_exists():
            for widget in self.page.winfo_children():
                if isinstance(widget, tk.Canvas):
                    widget.photo = None

    def preview(self):
        self.discard_preview()
        super().preview()

    def release(self):
        if self.camera is not None:
            self.discard_preview()
        super().release()
        self.card_settings = None
        self.status = None

    def clear_trial(self):
        self.release()
        self.visit.reset()
        incomplete = self.trial is not None
        self.trial = None
        self.retry = False
        self.deadline = self.started = None
        if incomplete:
            interrupted(self.options.mode, self.folder)

    def exit(self):
        self.clear_trial()
        super().exit()

    def tick(self):
        if not self.in_manual:
            super().tick()

    def manual(self):
        from .display import Display

        self.clear_trial()
        if self.pipe:
            self.pipe.close()
            self.pipe = None
        self.in_manual = True
        self.root.unbind("<Escape>")
        self.page.destroy()
        self.root.minsize(900, 520)
        self.root.title("ChromaMirror  /  Fabric lab")
        Display(self.root, Exhibit(folder=self.folder))

    def reset(self, note=""):
        self.clear_trial()
        self.layout(
            "PRIVATE ADULT PILOT   /   " + self.options.mode.upper(),
            "Compare fabrics or volunteer for five scans",
        )
        self.text("You can use the table without a camera. Taking part is optional.")
        self.button(self.row(), "Compare without a camera", self.manual)
        self.text(
            "With your consent, a local camera checks whether a color shortlist repeats across five scans. Each scan uses a gray card, five frames and at most one retry."
        )
        self.text(
            "No images, scores or individual records are saved. We count completed trials and performance in aggregate. If you stop, only an incomplete count remains."
        )
        self.text(
            "Only adults may opt in. Press Esc at any time to clear and return here.",
            15,
            True,
            TEAL,
        )
        if note:
            self.text(note, 14, True)
        self.button(self.row(), "I am an adult and consent · Prepare first scan", self.begin)

    def begin(self):
        if self.trial is not None:
            return
        try:
            if not self.pipe:
                self.pipe = Pipeline(["images"])
        except (OSError, RuntimeError, ImportError, ValueError):
            self.reset("Camera processing unavailable. Use the fabric table.")
            return
        self.trial = PilotTrial()
        self.prepare()

    def prepare(self, note=""):
        self.release()
        self.visit.reset()
        if not self.retry and not note:
            self.started = None
        self.deadline = monotonic() + 120
        self.layout(
            f"SCAN {len(self.trial.pairs)+1} OF 5  /  "
            + ("ONE RETRY" if self.retry else "FIRST ATTEMPT"),
            "Step away, then reposition",
        )
        self.text(
            "Lower all colored fabrics. Use neutral light and a neutral drape. Keep one face in view."
        )
        self.text(
            "Fill the center guide with a matte 18% gray card at the face plane. Keep the camera settings fixed after calibration."
        )
        if note:
            self.text(note, 16, True, TEAL)
        self.button(self.row(), "Open local preview", self.open_camera)
        self.button(self.row(), "Cancel and clear", self.reset)
        self.button(self.row(), "Switch to fabric table", self.manual)

    def open_camera(self):
        if self.trial is None or self.camera is not None:
            return
        self.deadline = monotonic() + 120
        if self.started is None:
            self.started = monotonic()
        try:
            super().open_camera()
        except (OSError, cv2.error, RuntimeError):
            self.reset("Camera unavailable. Use the fabric table.")

    def frame(self):
        try:
            return super().frame()
        except (cv2.error, RuntimeError) as exc:
            raise OSError("Camera unavailable") from exc

    def calibrate(self):
        try:
            frame = self.frame()
            x, y, u, v = self.guide(frame.shape[1], frame.shape[0])
            self.gains = check_card(frame[y:v, x:u], self.guided)
            self.card_settings = properties(self.camera)
            self.deadline = monotonic() + 120
            self.preview()
        except ValueError as exc:
            self.trial.diagnostics["card_rejected"] += 1
            self.status.configure(text=str(exc))
        except OSError:
            self.reset("Camera unavailable. Session cleared.")

    def capture(self):
        trial = self.trial
        if trial is None or self.camera is None or self.gains is None:
            return
        try:
            trial.diagnostics.update(behavior(self.card_settings, properties(self.camera)))
            if self.guided:
                warning = inspect_frame(
                    self.pipe, self.frame(), self.gains, trial.diagnostics, True, True
                )
                if warning is not None:
                    trial.diagnostics["warnings"] += 1
                    self.prepare("Before capture · " + MESSAGES[warning.retry])
                    return
            start = monotonic()
            readings = [
                inspect_frame(self.pipe, self.frame(), self.gains, trial.diagnostics, self.guided)
                for _ in range(5)
            ]
            result = combine(readings, trial.diagnostics)
            elapsed = monotonic() - start
        except (OSError, RuntimeError, ValueError, cv2.error):
            self.reset("Capture failed. Session cleared.")
            return
        finally:
            self.release()
        self.retry = trial.record(readings[0], result, elapsed, self.retry)
        self.deadline = monotonic() + 120
        if result.valid:
            self.layout("CAMERA CLOSED", "Shortlist frozen")
            ids = Exhibit(folder=self.folder).station.ids
            for season in result.ranking[:2]:
                swatch = next(
                    (k + "  ·  " + SWATCHES[k][1] for k in ids if SWATCHES[k][0] == season), None
                )
                self.text(swatch or "No stocked fabric for this group", 24, True, TEAL)
            self.text(
                "You may raise the fabrics now. The camera is off. Lower them before the next scan."
            )
        else:
            self.layout("CAMERA CLOSED", "Try once more" if self.retry else "Scan missed")
            self.text(MESSAGES[result.retry])
        title = (
            "Retry once"
            if self.retry
            else ("Finish and clear" if len(trial.pairs) == 5 else "Reset for next scan")
        )
        self.button(self.row(), title, self.prepare if self.retry else self.advance)
        self.button(self.row(), "Cancel and clear", self.reset)
        self.button(self.row(), "Switch to fabric table", self.manual)
        self.root.update_idletasks()
        if result.valid:
            trial.displayed(monotonic() - self.started)
            self.started = None

    def advance(self):
        if len(self.trial.pairs) < 5:
            self.prepare()
            return
        self.trial.save(self.options, self.folder)
        self.trial = None
        self.reset("Trial complete. Camera closed and session cleared.")


def launch(options):
    if not options.adult_consent:
        raise ValueError("Adult operator required.")
    root = tk.Tk()
    root.title("ChromaMirror  /  Private adult pilot")
    root.geometry("940x660")
    root.minsize(900, 640)
    root.configure(bg=PAPER)
    pilot = Pilot(root, options)
    try:
        root.mainloop()
    finally:
        pilot.release()
