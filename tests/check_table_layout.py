"""Explicit Tk smoke test. Never open a camera or use research dependencies."""

import sys
import tkinter as tk
from chromamirror.lab.display import Display
from chromamirror.lab.table import Exhibit, EIGHT
from chromamirror.lab import OUT
from chromamirror.common import write


def check():
    assert not any(n in sys.modules for n in ("torch", "mediapipe", "cv2", "numpy"))
    OUT.mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    root.withdraw()
    screen = [root.winfo_screenwidth(), root.winfo_screenheight()]
    app = Display(root, Exhibit())
    results = []
    for w, h in (screen, [1366, 768], [1920, 1080], [900, 520]):
        pages = []

        def inspect(phase):
            app.draw(w, h)
            root.update_idletasks()
            x, y, x2, y2 = app.canvas.bbox("all")
            assert x >= 0 and y >= 0 and x2 <= w and y2 <= h, (w, h, phase, x, y, x2, y2)
            for x, y, bw, bh, title, _, item in app.buttons:
                l, t, r, b = app.canvas.bbox(item)
                assert r - l <= bw * app.s and b - t <= bh * app.s, (w, h, title, bw, r - l)
            pages.append(phase)
            if w == 1366:
                app.canvas.postscript(
                    file=str(OUT / (phase + ".ps")),
                    width=w,
                    height=h,
                    x=0,
                    y=0,
                    pagewidth=str(w) + "p",
                    colormode="color",
                )

        def press(title):
            app.invoke(next(i for i, b in enumerate(app.buttons) if b[4] == title))

        app.e.setup(("A1", "P1", "S1", "W1"), False)
        inspect("home")
        app.key(type("Event", (), {"keysym": "Tab", "state": 0})())
        assert app.index == 1
        app.key(type("Event", (), {"keysym": "Left", "state": 0})())
        assert app.index == 0
        press("Setup")
        inspect("setup")
        press("All eight")
        press("Save table setup")
        assert app.e.station.ids == EIGHT
        press("Start comparison   →")
        inspect("arrange")
        press("Swap sides")
        press("Same pick")
        inspect("switch")
        press("Simulate warm light")
        inspect("pick")
        app.invoke(0)
        inspect("result")
        press("Finish and reset")
        assert not app.e.visit.visible
        app.e.setup(EIGHT, True)
        press("Start comparison   →")
        press("Skip prediction")
        press("Operator · Warm lamp confirmed")
        press("Neither")
        inspect("neither")
        press("Finish and reset")
        inspect("neutral")
        press("Operator · Neutral confirmed")
        app.e.setup(EIGHT, False)
        app.draw()
        press("Start comparison   →")
        app.key(type("Event", (), {"keysym": "Escape"})())
        assert app.e.phase == "home" and not app.e.visit.warm
        app.e.setup(("W2", "S2"), False)
        app.draw()
        app.key(type("Event", (), {"keysym": "Return"})())
        assert set(app.e.visit.visible) == {"W2", "S2"}
        inspect("limited")
        press("Reset")
        assert app.e.phase == "home" and not app.e.visit.visible
        results.append(dict(width=w, height=h, pages=pages))
    root.destroy()
    write(
        OUT / "layout.json",
        dict(
            screen=screen,
            canvas_checks=results,
            scope="Hidden native Tk layout, bounds and button labels",
        ),
    )
    print("Passed", screen, len(results), "canvas sizes")


if __name__ == "__main__":
    check()
