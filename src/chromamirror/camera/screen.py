"""Local Tk rehearsal. Only an explicit button in camera mode opens a camera."""

from time import monotonic
import tkinter as tk

from .rehearsal import SWATCHES, Trial, Visit

INK = "#192C38"
PAPER = "#FAF7EF"
TEAL = "#176659"


def lit(color, warm):
    if not warm:
        return color
    return "#%02x%02x%02x" % tuple(
        min(255, round(int(color[j : j + 2], 16) * gain))
        for j, gain in ((1, 1.08), (3, 0.94), (5, 0.74))
    )


class Screen:
    def __init__(self, root, options=None):
        self.root, self.options = root, options
        self.visit = Visit()
        self.camera = self.pipe = None
        self.trial = None
        self.handle = None
        self.reset()
        root.protocol("WM_DELETE_WINDOW", self.exit)
        root.bind("<Escape>", lambda _: self.reset())
        self.tick()

    def release(self):
        if self.handle is not None:
            self.root.after_cancel(self.handle)
            self.handle = None
        if self.camera is not None:
            self.camera.release()
            self.camera = None
        self.gains = None

    def exit(self):
        self.release()
        if self.pipe:
            self.pipe.close()
        self.visit.reset()
        self.trial = None
        self.root.destroy()

    def tick(self):
        now = monotonic()
        if self.visit.timed_out(now) or (self.deadline and now >= self.deadline):
            self.reset("Session cleared after two minutes.")
        self.root.after(300, self.tick)

    def text(self, s, size=16, bold=False, color=INK, **kwargs):
        label = tk.Label(
            self.page,
            text=s,
            font=("Helvetica", size, "bold" if bold else "normal"),
            fg=color,
            bg=PAPER,
            wraplength=810,
            **kwargs,
        )
        label.pack(pady=6)
        return label

    def row(self):
        row = tk.Frame(self.page, bg=PAPER)
        row.pack(pady=6)
        return row

    def button(self, row, title, command):
        tk.Button(
            row,
            text=title,
            command=command,
            font=("Helvetica", 15, "bold"),
            padx=14,
            pady=8,
            highlightbackground=PAPER,
            fg=INK,
        ).pack(side="left", padx=6)

    def layout(self, slug, title):
        for child in self.root.winfo_children():
            child.destroy()
        self.page = tk.Frame(self.root, bg=PAPER)
        self.page.pack(expand=True, fill="both", padx=28, pady=20)
        self.text("CHROMAMIRROR     /     " + slug, 13, True, TEAL)
        self.text(title, 29, True)

    def reset(self, note=""):
        self.release()
        self.visit.reset()
        self.trial = None
        self.retry = False
        self.deadline = None
        self.layout("FABRIC LAB", "Which colors would you like to try?")
        self.text(
            "Compare two swatches, change the light and choose your favorite.\nThe choice stays with you."
        )
        row = self.row()
        for key, (_, _, code) in SWATCHES.items():
            tk.Frame(row, bg=code, width=88, height=156).pack(side="left", padx=2)
        self.button(self.row(), "Compare without a camera", self.manual)
        if self.options:
            self.text(
                "Private adult rehearsal only. Five scans with resets. No images are saved.\nOnly anonymous totals from completed trials are kept.",
                14,
            )
            self.button(self.row(), "I consent · Start five scans", self.begin)
        if note:
            self.text(note, 14, True, TEAL)

    def manual(self):
        self.visit.start(("Autumn", "Summer"))
        self.compare()

    def begin(self):
        if not self.pipe:
            from .pipeline import Pipeline

            try:
                self.pipe = Pipeline([self.options.path])
            except (OSError, ValueError, RuntimeError, ImportError):
                self.reset("Camera processing unavailable. Use the swatches or check local setup.")
                return
        self.trial = Trial()
        self.prepare()

    def prepare(self):
        self.release()
        self.visit.reset()
        self.deadline = monotonic() + 120
        number = len(self.trial.pairs) + 1
        self.layout(f"SCAN {number} OF 5", "Reset and reposition")
        self.text(
            "Return to neutral light and lower the colored fabrics.\nReposition behind the neutral drape. Use a matte 18% gray card."
        )
        self.text(
            "Place the card at the face plane, covering the center guide.\nKeep the light and camera settings fixed after calibration.",
            15,
        )
        self.button(self.row(), "Open local preview", self.open_camera)
        self.button(self.row(), "Cancel and clear", self.reset)

    def open_camera(self):
        import cv2

        self.camera = cv2.VideoCapture(self.options.device)
        if not self.camera.isOpened():
            self.reset("Camera unavailable. Check the device or use the swatches.")
            return
        self.preview()

    def frame(self):
        import cv2

        ok, bgr = self.camera.read()
        if not ok or bgr is None:
            raise OSError("Camera disconnected")
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

    @staticmethod
    def guide(w, h):
        r = min(w, h) // 12
        return w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r

    def preview(self):
        if self.handle is not None:
            self.root.after_cancel(self.handle)
            self.handle = None
        calibrating = self.gains is None
        self.layout(
            "NEUTRAL LIGHT",
            "Fill the square with gray" if calibrating else "Remove the card and hold still",
        )
        canvas = tk.Canvas(self.page, width=400, height=260, highlightthickness=0, bg=INK)
        canvas.pack(pady=6)
        self.status = self.text("Keep only one face in view during capture.", 14)
        self.button(
            self.row(),
            "Read gray card" if calibrating else "Capture five frames",
            self.calibrate if calibrating else self.capture,
        )
        self.button(self.row(), "Cancel and clear", self.reset)

        def refresh():
            from PIL import Image, ImageTk

            self.handle = None
            try:
                image = Image.fromarray(self.frame())
            except OSError:
                self.reset("Camera disconnected. Session cleared.")
                return
            image.thumbnail((400, 260))
            canvas.photo = ImageTk.PhotoImage(image)
            canvas.delete("all")
            canvas.create_image(200, 130, image=canvas.photo)
            if calibrating:
                r = min(image.size) // 12
                canvas.create_rectangle(
                    200 - r, 130 - r, 200 + r, 130 + r, outline="white", width=3
                )
            self.handle = self.root.after(60, refresh)

        refresh()

    def calibrate(self):
        from .color import neutral_gains

        try:
            frame = self.frame()
            x, y, u, v = self.guide(frame.shape[1], frame.shape[0])
            self.gains = neutral_gains(frame[y:v, x:u])
            self.preview()
        except ValueError as exc:
            self.status.configure(text=str(exc))
        except OSError:
            self.reset("Camera disconnected. Session cleared.")

    def capture(self):
        from .exposure import burst

        start = monotonic()
        try:
            readings = [
                self.pipe.scan(self.frame(), self.gains)[self.options.path] for _ in range(5)
            ]
            result = burst(readings)
        except (OSError, RuntimeError, ValueError):
            self.reset("Capture failed. Session cleared.")
            return
        finally:
            self.release()
        repeat = not result.valid and not self.retry
        self.trial.add(
            readings[0], result, monotonic() - start, retry=self.retry, finish=not repeat
        )
        self.retry = repeat
        if result.valid:
            self.visit.start(result.ranking[:2])
            self.deadline = None
            self.compare()
        else:
            self.layout("RETRY" if repeat else "SCAN MISSED", result.retry)
            self.button(
                self.row(),
                "Retry once" if repeat else "Continue",
                self.prepare if repeat else self.advance,
            )
            self.button(self.row(), "Cancel and clear", self.reset)

    def control(self, action, value=None):
        self.visit.act(action, value)
        self.compare()

    def compare(self):
        v = self.visit
        chosen = v.phase == "chosen"
        label = "Warm light" if v.warm else "Neutral light"
        title = (
            "Your choice   /   " + v.choice + "  " + SWATCHES[v.choice][1]
            if chosen
            else "Compare the two fabrics"
        )
        self.layout(label.upper() + "   ·   SIMULATION", title)
        self.text(
            "Starting swatches   "
            + "  +  ".join(v.suggestion)
            + "      /      The pair stays fixed during the light demo.",
            14,
        )
        row = self.row()
        for key in v.visible:
            season, name, code = SWATCHES[key]
            card = tk.Frame(row, bg=PAPER)
            card.pack(side="left", padx=8)
            tk.Frame(card, bg=lit(code, v.warm), width=340, height=166).pack()
            caption = f"{key}   {name}   /   {season}"
            if not chosen:
                self.button(card, "Choose " + caption, lambda k=key: self.control("choose", k))
            else:
                tk.Label(card, text=caption, bg=PAPER, fg=INK, font=("Helvetica", 15)).pack()
        if not chosen:
            row = self.row()
            self.button(row, "Swap sides", lambda: self.control("swap"))
            self.button(
                row, "Neutral light" if v.warm else "Warm light", lambda: self.control("light")
            )
            self.text("Explore another color on the right", 14)
            row = self.row()
            for key, (_, name, code) in SWATCHES.items():
                btn = tk.Button(
                    row,
                    text=key,
                    command=lambda k=key: self.control("explore", k),
                    highlightbackground=lit(code, v.warm),
                    highlightthickness=5,
                    fg=INK,
                )
                btn.pack(side="left", padx=3)
        else:
            self.text("Return the light to neutral and put the swatches down.")
            self.button(
                self.row(),
                (
                    "Finish and reset"
                    if not self.trial or len(self.trial.pairs) == 5
                    else "Reset for next scan"
                ),
                self.advance,
            )
        self.button(self.row(), "Cancel and clear", self.reset)

    def advance(self):
        self.release()
        self.visit.reset()
        if self.trial and len(self.trial.pairs) < 5:
            self.prepare()
            return
        if self.trial:
            self.trial.save(self.options)
        self.reset("Complete. Ready for the next visitor.")


def show(options):
    root = tk.Tk()
    root.title("ChromaMirror   /   Fabric lab")
    root.configure(bg=PAPER)
    root.geometry("940x700")
    root.minsize(870, 660)
    Screen(root, options)
    root.mainloop()
