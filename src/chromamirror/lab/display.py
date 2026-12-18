"""Scalable, local Tk display. Coordinates use a 1220 x 700 design grid."""

import tkinter as tk
from ..camera.rehearsal import SWATCHES
from ..camera.screen import lit
from .table import EIGHT, FOUR, blend, palette, cards, OUT

INK = "#182E38"
BG = "#FAF7EF"
GREEN = "#096558"
MUTED = "#475E65"
LINE = "#C9CEC6"


class Display:
    def __init__(self, root, exhibit):
        self.root, self.e = root, exhibit
        self.canvas = tk.Canvas(root, bg=BG, highlightthickness=0, takefocus=1)
        self.canvas.pack(fill="both", expand=True)
        self.editing = False
        self.index = 0
        self.buttons = []
        self.width, self.height = 1220, 700
        self.canvas.bind("<Configure>", lambda e: self.draw(e.width, e.height))
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<Motion>", self.hover)
        root.bind("<Key>", self.key)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self.draw()
        self.canvas.focus_set()
        self.tick()

    def quit(self):
        self.e.clear()
        self.root.destroy()

    def tick(self):
        if self.e.expire():
            self.index = 0
            self.draw()
        self.root.after(300, self.tick)

    def xy(self, x, y):
        return self.ox + x * self.s, self.oy + y * self.s

    def box(self, x, y, w, h, color, edge="", **kw):
        return self.canvas.create_rectangle(
            *self.xy(x, y),
            *self.xy(x + w, y + h),
            fill=color,
            outline=edge,
            width=max(1, self.s),
            **kw,
        )

    def text(self, x, y, label, size=20, anchor="center", color=INK, bold=False, serif=False):
        font = (
            "Georgia" if serif else "Helvetica",
            -round(self.s * size),
            "bold" if bold else "normal",
        )
        return self.canvas.create_text(
            *self.xy(x, y), text=label, anchor=anchor, fill=color, font=font
        )

    def button(self, x, y, w, title, call, primary=False, h=50):
        fill = GREEN if primary else "#FFFFFF"
        self.box(x, y, w, h, fill, fill if primary else LINE)
        item = self.text(
            x + w / 2, y + h / 2, title, 18, color="white" if primary else INK, bold=True
        )
        self.buttons.append((x, y, w, h, title, call, item))

    def focus(self):
        self.canvas.delete("focus")
        if self.buttons:
            self.index %= len(self.buttons)
            x, y, w, h, *_ = self.buttons[self.index]
            self.canvas.create_rectangle(
                *self.xy(x - 4, y - 4),
                *self.xy(x + w + 4, y + h + 4),
                outline="#B84619",
                width=max(2, round(self.s * 3)),
                tags="focus",
            )

    def hit(self, event):
        for i, (x, y, w, h, *_) in enumerate(self.buttons):
            a, b = self.xy(x, y)
            if a <= event.x <= a + w * self.s and b <= event.y <= b + h * self.s:
                return i

    def hover(self, event):
        self.canvas.configure(cursor="hand2" if self.hit(event) is not None else "")

    def click(self, event):
        i = self.hit(event)
        if i is not None:
            self.invoke(i)

    def invoke(self, i):
        self.index = 0
        self.buttons[i][5]()
        self.draw()

    def key(self, event):
        key = event.keysym
        if key == "Escape":
            self.cancel()
            self.draw()
        elif key in ("Tab", "Right", "Down", "Left", "Up", "ISO_Left_Tab"):
            self.index += -1 if event.state & 1 or key in ("Left", "Up", "ISO_Left_Tab") else 1
            self.focus()
        elif key in ("space", "Return", "KP_Enter") and self.buttons:
            self.invoke(self.index)
        return "break"

    def cancel(self):
        self.index = 0
        self.editing = False
        self.e.clear()

    def finish(self):
        self.e.clear(True)
        self.draw()
        self.root.update_idletasks()
        if not self.e.needs_neutral:
            self.e.ready()

    def neutral(self):
        self.e.needs_neutral = False
        self.draw()
        self.root.update_idletasks()
        self.e.ready(confirmed=True)

    def setup(self):
        self.editing = True
        self.draft = set(self.e.station.ids)
        self.lamp = self.e.station.lamp
        self.generated = False

    def toggle(self, k):
        self.draft.symmetric_difference_update({k})
        self.generated = False

    def choose_inventory(self, ids):
        self.draft = set(ids)
        self.generated = False

    def save(self):
        self.e.setup(self.draft, self.lamp)
        self.editing = False

    def print_cards(self):
        cards(self.draft, OUT / "cards.html")
        self.generated = True

    def setup_screen(self):
        self.text(610, 122, "Which fabrics are on the table?", 39, serif=True)
        self.text(
            610, 168, "Select at least two. Match each ID to the tag on the fabric.", color=MUTED
        )
        self.button(334, 203, 168, "Four fabrics", lambda: self.choose_inventory(FOUR))
        self.button(516, 203, 170, "All eight", lambda: self.choose_inventory(EIGHT))
        self.button(
            700,
            203,
            206,
            "Lamp" if self.lamp else "Simulation",
            lambda: setattr(self, "lamp", not self.lamp),
            True,
        )
        for i, k in enumerate(EIGHT):
            x, y = 65 + 275 * (i % 4), 286 + 102 * (i // 4)
            _, name, code = SWATCHES[k]
            self.button(
                x,
                y,
                254,
                ("✓  " if k in self.draft else "") + k + "  " + name,
                lambda k=k: self.toggle(k),
                k in self.draft,
                68,
            )
            self.box(x, y + 60, 254, 10, code)
        self.text(
            610,
            496,
            (
                "Lamp requires manual changes and confirmation."
                if self.lamp
                else "Simulation changes screen colors only."
            ),
            color=MUTED,
        )
        if len(self.draft) >= 2:
            self.button(326, 534, 275, "Save table setup", self.save, True)
            self.button(619, 534, 275, "Prepare cut-out cards", self.print_cards)
        if self.generated:
            self.text(610, 614, "Open runs/cp03/cards.html and print at 100%.", 17)
        self.button(1020, 23, 144, "Cancel", self.cancel)

    def swatch(self, x, k):
        season, name, code = SWATCHES[k]
        code = lit(code, self.e.visit.warm)
        self.box(x + 6, 219, 508, 223, "#E6E2D9")
        self.box(x, 213, 508, 223, "white")
        self.box(x, 213, 508, 143, code)
        # Woven illustration with contrasting stitched edges.
        for i in range(2, 508, 5):
            self.box(x + i, 213, 1, 143, blend(code, "#FFFFFF", 0.075))
        for i in range(3, 143, 5):
            self.box(x, 213 + i, 508, 1, blend(code, "#14252D", 0.08))
        self.box(x + 10, 223, 488, 123, "", blend(code, "#FFFFFF", 0.58), dash=(5, 5))
        self.text(x + 24, 396, k, 40, "w", INK, True)
        self.text(x + 118, 396, name, 31, "w", INK, False, True)
        self.text(x + 482, 396, season, 17, "e", MUTED)

    def takeaway(self):
        v = self.e.visit
        k = v.choice
        if k in SWATCHES:
            season, name, code = SWATCHES[k]
            self.text(610, 142, "Your color to take home", 40, serif=True)
            self.box(270, 189, 680, 202, "white", LINE, dash=(6, 4))
            self.text(310, 236, k + "   " + name, 34, "w", INK, True)
            self.text(910, 235, season, 21, "e", MUTED)
            for i, color in enumerate(palette(k)):
                self.box(310 + 120 * i, 278, 120, 60, color)
            self.text(
                610,
                365,
                "Illustrative palette   /   Ask for the matching " + k + " card.",
                17,
                color=MUTED,
            )
        else:
            self.text(
                610,
                211,
                {
                    "same": "Both felt alike",
                    "neither": "Neither this time",
                    "skip": "Thanks for exploring",
                }[k],
                44,
                serif=True,
            )
            self.text(610, 310, "You can compare colors without choosing one.", 23)
        self.text(
            610,
            448,
            "Fabric reflects the light that falls on it, so a different lamp can change the color you see.",
            21,
        )
        self.text(610, 491, "Try another pair and see what changes.", 20, color=GREEN, bold=True)
        self.button(441, 548, 338, "Finish and reset", self.finish, True)

    def main(self):
        e = self.e
        v = e.visit
        stage = e.phase
        if e.needs_neutral and stage == "home":
            self.text(610, 239, "Return the lamp to neutral", 48, serif=True)
            self.text(
                610, 327, "Lower the fabrics and check the actual lamp before continuing.", 22
            )
            self.button(425, 404, 370, "Operator · Neutral confirmed", self.neutral, True)
            return
        if stage == "result":
            self.takeaway()
        else:
            pair = e.station.pair if stage == "home" else v.visible
            lamp = e.station.lamp
            title, sub = {
                "home": (
                    "If only the light changes, will your pick change?",
                    "Hold up these two fabrics in neutral light.",
                ),
                "arrange": (
                    "What do you predict?",
                    "Compare in neutral light. Swap sides or explore another fabric on the right.",
                ),
                "switch": (
                    "Keep the fabrics still",
                    (
                        "Operator, switch the lamp to warm. Stay in the same position."
                        if lamp
                        else "Stay in position. The next step simulates warm light on the screen."
                    ),
                ),
                "pick": (
                    "Which do you prefer now?",
                    (
                        "Real lamp · Warm confirmed by operator"
                        if lamp
                        else "Screen simulation · Warm tint only"
                    ),
                ),
            }[stage]
            if stage == "arrange" and len(e.station.ids) == 2:
                sub = "Compare in neutral light. Swap sides and make a prediction."
            self.text(610, 126, title, 39 if stage == "home" else 44, serif=True)
            self.text(610, 174, sub, 20, color=MUTED)
            self.swatch(84, pair[0])
            self.swatch(628, pair[1])
            if stage == "home":
                self.button(447, 497, 326, "Start comparison   →", e.start, True, h=62)
                self.text(
                    610, 603, "No camera  ·  No sign-in  ·  About 90 seconds", 18, color=MUTED
                )
            if stage == "arrange":
                for i, (tag, t) in enumerate(
                    [
                        ("same", "Same pick"),
                        ("different", "Different pick"),
                        ("skip", "Skip prediction"),
                    ]
                ):
                    self.button(
                        259 + 239 * i, 474, 220, t, lambda tag=tag: e.act("predict", tag), i == 0
                    )
                self.button(85, 562, 157, "Swap sides", lambda: e.act("swap"))
                rest = [k for k in e.station.ids if k not in pair]
                if rest:
                    self.text(269, 586, "Explore", 16, "w", MUTED, True)
                for i, k in enumerate(rest):
                    x = 352 + i * 131
                    self.button(x, 560, 124, k, lambda k=k: e.act("explore", k))
                    self.box(x, 602, 124, 8, SWATCHES[k][2])
                    self.text(x + 62, 625, SWATCHES[k][1], 16, color=MUTED)
            if stage == "switch":
                self.button(
                    404,
                    500,
                    412,
                    "Operator · Warm lamp confirmed" if lamp else "Simulate warm light",
                    lambda: e.act("confirm" if lamp else "simulate"),
                    True,
                )
                self.text(610, 591, "No lamp is connected to this display.", 18, color=MUTED)
            if stage == "pick":
                for i, k in enumerate(pair):
                    self.button(
                        84 + 544 * i,
                        467,
                        508,
                        "Choose " + k + "  ·  " + SWATCHES[k][1],
                        lambda k=k: e.act("choose", k),
                        True,
                    )
                for i, (key, title) in enumerate(
                    [("same", "Same to me"), ("neither", "Neither"), ("skip", "No choice")]
                ):
                    self.button(
                        273 + i * 229, 555, 216, title, lambda key=key: e.act("choose", key)
                    )
        self.button(
            1018,
            22,
            145,
            "Setup" if stage == "home" else "Reset",
            self.setup if stage == "home" else self.cancel,
        )

    def draw(self, width=None, height=None):
        if width:
            self.width, self.height = width, height
        self.s = min(self.width / 1220, self.height / 700)
        self.ox, self.oy = (self.width - 1220 * self.s) / 2, (self.height - 700 * self.s) / 2
        self.canvas.delete("all")
        self.buttons = []
        for i, k in enumerate(FOUR):
            self.box(56 + 18 * (i % 2), 30 + 18 * (i // 2), 16, 16, SWATCHES[k][2])
        self.text(108, 47, "ChromaMirror", 26, "w", INK, True, True)
        self.text(321, 48, "FABRIC LAB    /    03", 15, "w", GREEN, True)
        marker = (
            "OPERATOR SETUP"
            if self.editing
            else ("MANUAL LAMP" if self.e.station.lamp else "SCREEN SIMULATION")
        )
        self.text(989, 48, marker, 15, "e", GREEN, True)
        self.box(56, 89, 1108, 1, LINE)
        if self.editing:
            self.setup_screen()
        else:
            self.main()
        self.box(56, 642, 1108, 1, LINE)
        self.text(
            56,
            670,
            "Tab or arrows to move   ·   Enter to select   ·   Esc to reset",
            16,
            "w",
            MUTED,
        )
        self.text(1164, 670, "UIUC   /   Engineering Open House 2027", 16, "e", MUTED)
        self.focus()


def launch(exhibit):
    root = tk.Tk()
    root.title("ChromaMirror  /  Fabric lab")
    root.geometry(
        f"{min(1220,root.winfo_screenwidth()-60)}x{min(700,root.winfo_screenheight()-95)}"
    )
    root.minsize(900, 520)
    Display(root, exhibit)
    root.mainloop()
