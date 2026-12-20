"""Tk renderer and input controller. The booth's upper center is always black
while comparing. The operator's window is never placed on the mirror by code.
"""
import math
from time import monotonic
from .session import LOADING, VOTING, MODEL, label, tint
from .assets import PALETTES

W, H = 1200, 760
BLACK, PAPER, WHITE = "#000000", "#FBF7EE", "#FFFFFF"
BACK, TILE, EDGE, SUB = "#101414", "#202728", "#415151", "#B9C7C4"
MINT, GOLD, RED, BLUE = "#9BE4BF", "#FFD58E", "#FFAB94", "#ACC7FF"
DARK = "#142724"
INV = "#F7F5ED"
DEEP = "#143B35"
MUTED = "#476560"
PINE = "#156A58"


def mix(a, b, p):
    return "#" + "".join(f"{round((1-p)*int(a[i:i+2],16)+p*int(b[i:i+2],16)):02x}"
                         for i in (1, 3, 5))


def shade(c, a):
    return mix(c, WHITE if a > 0 else BLACK, abs(a))


def fabric_color(k, warm=False):
    return tint(PALETTES[k]["colors"][2], warm)


class Scene:
    """A fixed design grid for Tk, layout tests and printable previews."""
    def __init__(self, bg):
        self.bg = bg
        self.items = []
        self.buttons = []

    def box(self, x, y, w, h, color, radius=0):
        self.items.append(("box", x, y, w, h, color, radius))

    def text(self, x, y, title, size=20, color=PAPER, align="center", face="regular"):
        self.items.append(("text", x, y, title, size, color, align, face))

    def qr(self, x, y, side, k):
        self.items.append(("qr", x, y, side, k))

    def button(self, x, y, w, h, txt, action, fill=TILE, ink=PAPER, size=20):
        self.box(x, y, w, h, fill, 10)
        self.text(x + w/2, y + h/2, txt, size, ink, face="bold")
        self.buttons.append((x, y, w, h, action, txt))

    def logo(self, light=False):
        for i,c in enumerate(("#DA6A49", "#F2B33D", "#829ED0", "#36A48A")):
            self.box(43+i*10, 32+abs(1.5-i)*4, 8, 33-abs(1.5-i)*8, c, 3)
        self.text(98, 48, "ChromaMirror", 27, DEEP if light else PAPER, "w", "serifbold")


def cloth(d, x, y, w, h, color, tag, folds=6):
    """A stylized, pleated swatch for the simulation only."""
    d.box(x, y, w, h, color)
    n = round(w/3)
    for i in range(n):
        z = i/n
        t = 2*math.pi*(folds*z + .08*math.sin(10*z) + .035*math.sin(29*z))
        brightness = .058*math.sin(t) - .18*max(0, math.cos(t))**4 + .018*math.cos(2*t)
        col = shade(color, brightness + (.014 if i % 2 else 0.))
        d.box(x+i*w/n, y, w/n+.45, h, col)
    for j in range(0,17):
        d.box(x, y+j, w, 1.2, shade(color, -.52*(1-j/17)**2))
    for i in range(9, int(w)-9, 13):
        d.box(x+i, y+h-13, 7, 1.4, shade(color, .41))
    d.box(x, y+h-4, w, 4, shade(color, -.35))
    d.box(x+15, y+19, 64, 44, INV, 5)
    d.text(x+47, y+41, tag, 22, DARK, face="bold")


def roller(d, ids, warm):
    # All roller graphics are explicitly confined to the screen simulation.
    x, y, w, h = 278, 180, 644, 238
    if len(ids) > 1:
        x, w = 180, 840
    d.box(x-21, y-19, w+42, h+38, "#080B0B", 16)
    d.box(x-10, y-10, w+20, h+20, "#414747", 10)
    d.box(x-3, y-7, w+6, h+14, "#838682", 6)
    for i,k in enumerate(ids):
        piece = w / len(ids)
        cloth(d, x+i*piece, y, piece, h, fabric_color(k, warm), k, 4 if len(ids)>1 else 8)
    for cx in (x-21, x+w+5):
        d.box(cx, y+16, 16, h-32, "#323A39", 5)
        for yy in (y+28, y+h-36):
            d.box(cx+4, yy, 8, 8, "#A4AAA5", 4)


def details(d, s):
    k = s.result_id
    headline = "Your two picks"
    if s.first in s.pair and k:
        headline = "You kept your pick." if s.first == k else "You changed your pick."
    d.text(65, 151, headline, 43, PAPER, "w", "serif")
    d.text(65, 214, "NEUTRAL LIGHT", 16, BLUE, "w", "bold")
    d.text(65, 254, label(s.first), 27, PAPER, "w", "bold")
    d.text(434, 214, "WARM LIGHT", 16, GOLD, "w", "bold")
    d.text(434, 254, label(s.second), 27, PAPER, "w", "bold")
    d.box(65, 297, 694, 1, EDGE)
    if k:
        a = PALETTES[k]
        d.text(65, 351, a["season"] + "-inspired palette", 34, MINT, "w", "serif")
        d.text(65, 397, "Built from your second pick, " + a["name"] + ".", 21, SUB, "w")
        for i,c in enumerate(a["colors"]):
            d.box(65+138*i, 437, 139, 79, c)
            d.text(134+138*i, 541, c, 17, SUB, face="bold")
        d.qr(841, 194, 258, k)
        d.text(970, 495, "Keep these colors", 24, PAPER, face="bold")
        d.text(970, 533, "Scan for plain text", 19, SUB)
        d.text(970, 561, "Works offline", 17, MINT)
    else:
        d.text(65, 366, "No single favorite? That works too.", 34, MINT, "w", "serif")
        d.text(65, 426, "What changed more for you, the fabric or the light?", 23, PAPER, "w")
        d.text(65, 475, "Try a new pair next time.", 21, SUB, "w")
    d.text(600, 593, "Fabric reflects some colors more than others. The light changes which colors reach your eyes."
           if s.booth else "This demo added a warm tint. A real fabric can reflect different colors under a different lamp.",
           19, SUB)
    d.button(311, 630, 294, 64, "How did the AI do?", "ai")
    d.button(621, 630, 268, 64, "Done", "done", MINT, DARK)


def story(d, s):
    condition = s.condition
    counts = MODEL[condition]
    a = condition == "brighter"
    d.text(600, 152, "Can light fool a neural network?", 44, PAPER, face="serif")
    d.text(600, 212, "We changed the brightness of 565 validation images. Would the model suggest the same pair?", 21, SUB)
    d.text(600, 277, "BRIGHTER COPIES    +0.5 EV" if a else "DARKER COPIES    −0.5 EV",
           18, GOLD if a else BLUE, face="bold")
    colors = (MINT, GOLD, RED)
    x = 105
    for val, color in zip(counts, colors):
        if val:
            width = val/sum(counts)*990
            d.box(x, 311, width, 52, color)
            x += width
    for i, n in enumerate(counts):
        x = 252 + i*348
        d.text(x, 422, str(n), 44, colors[i], face="bold")
        d.text(x, 471, ("Same two palettes", "Different pair", "No usable repeat")[i], 21, PAPER)
    d.text(600, 532, "In the brighter copies, some pixels lost detail." if a else
           "All 565 darker copies were usable, but 34 returned a different pair.", 21, SUB)
    d.text(600, 577, "Your fabrics rotated in a preset order. The app took no photo of you.", 20, MINT)
    d.button(152, 631, 220, 60, "Back to picks", "back")
    d.button(389, 631, 422, 60, "Try darker copies" if a else "Try brighter copies", "contrast", MINT, DARK)
    d.button(828, 631, 220, 60, "Done", "done")


def visitor(s):
    p = s.phase
    d = Scene(BLACK if s.booth else BACK)
    d.logo()
    d.text(602, 48, "MIRROR   /   REAL FABRIC" if s.booth else "SCREEN SIMULATION", 16, MINT, face="bold")
    if "cancel" in s.actions():
        d.button(1008, 25, 151, 46, "Start over", "cancel", TILE, PAPER, 17)
    else:
        d.text(1156, 48, "UIUC    /    EOH 2027", 17, SUB, "e", "bold")
    d.box(42, 88, 1116, 1, EDGE)
    d.box(42, 710, 1116, 1, EDGE)
    d.text(45, 736, "ChromaMirror    /    Engineering Open House", 16, SUB, "w")
    d.text(1155, 736, "No camera    /    No photo saved" if p != "ai" else
           "MobileNetV3-Small    /    CP03 validation", 16, SUB, "e")
    if p == "result":
        details(d, s)
        return d
    if p == "ai":
        story(d, s)
        return d
    if p == "check":
        d.text(600, 528, "Getting the mirror ready", 42, PAPER, face="serif")
        d.text(600, 599, "Please wait while the host clears the fabric and checks the light.", 23, SUB)
        return d
    if p == "home":
        if not s.booth:
            d.text(600, 129, "FIRST    " + label(s.pair[0]) + "          THEN    " + label(s.pair[1]), 19, SUB, face="bold")
            roller(d, s.pair, False)
        d.text(600, 494, "Can light change your pick?", 47, PAPER, face="serif")
        d.text(600, 554, "Watch the mirror as two fabrics pass under your chin, one at a time." if s.booth else
               "Compare two fabrics on screen, then try the same pair with a warm tint.", 22, SUB)
        d.button(437, 606, 326, 75, "Start comparison", "start", MINT, DARK, 23)
        return d

    a, b = s.pair
    current = s.current
    voting = p in VOTING
    switching = p == "switch"
    waiting = p in LOADING
    stage = "2   /   2     WARM LIGHT" if s.warm else "1   /   2     NEUTRAL LIGHT"
    if switching:
        stage = "LIGHT CHANGE" if s.booth else "TRY A WARM TINT"
    d.text(600, 126, stage, 20, GOLD if s.warm or switching else BLUE, face="bold")
    if not s.booth:
        roller(d, (current,), s.warm)
    if waiting:
        d.text(600, 494, "Next up   /   " + label(s.target), 41, PAPER, face="serif")
        d.text(600, 566, "Keep looking in the mirror. Your host is moving the fabric.", 23, SUB)
        d.text(600, 646, "WAITING FOR THE FABRIC TAG", 17, MINT, face="bold")
    elif switching:
        d.text(600, 490, "Watch " + PALETTES[b]["name"] + " as the light changes.", 39, PAPER, face="serif")
        d.text(600, 551, "Same fabric, same position. Will you pick the same one?", 22, SUB)
        if s.booth:
            d.text(600, 642, "YOUR HOST WILL CHANGE THE LAMP", 18, GOLD, face="bold")
        else:
            d.button(437, 606, 326, 75, "Try warm light", "warm", GOLD, DARK, 23)
    elif voting:
        d.text(600, 477, "Which do you prefer now?" if s.warm else "Which fabric do you prefer?", 40, PAPER, face="serif")
        d.text(600, 533, ("In the mirror now    " if s.booth else "On screen now    ") + label(current), 20, SUB)
        for i,k in enumerate(s.pair):
            x = 87+i*326
            d.button(x, 584, 312, 82, str(i+1) + "     " + label(k), "pick:"+k, TILE, PAPER, 21)
            d.box(x+12, 600, 5, 50, fabric_color(k) if not s.booth else MINT, 2)
        d.button(742, 584, 220, 82, "Both equally", "pick:tie", TILE, PAPER, 19)
        d.button(976, 584, 137, 82, "Skip", "pick:skip", TILE, PAPER, 19)
    else:
        d.text(600, 493, label(current), 46, PAPER, face="serif")
        d.text(600, 552, ("Did this fabric change when the light warmed up?" if s.warm else
                           "Look in the mirror. Remember this fabric before moving on." if s.booth else
                           "Remember this first fabric. The next one will take its place."), 22, SUB)
        d.button(410, 606, 380, 75, "Next fabric", "next", MINT, DARK, 23)
    return d


def host(s):
    d = Scene(INV)
    p, a, b = s.phase, *s.pair
    d.logo(True)
    d.text(1150, 47, "HOST CONTROLS    /    MANUAL", 18, DEEP, "e", "bold")
    d.box(45, 87, 1110, 1, "#C8D5CD")
    d.text(52, 129, "LAST CONFIRMED" if p in LOADING else "FABRIC SLOT", 16, MUTED, "w", "bold")
    d.text(52, 173, label(s.current) if s.current else ("Check slot" if p=="check" else "Empty"), 26, DARK, "w", "bold")
    d.text(490, 129, "LAMP", 16, MUTED, "w", "bold")
    d.text(490, 173, "Check lamp" if p=="check" else "Switching" if p=="switch" else
           "Warm" if s.warm else "Neutral", 26, DARK, "w", "bold")
    d.text(880, 129, "PAIR IN ORDER", 16, MUTED, "w", "bold")
    d.text(880, 173, "Pending" if p=="check" else a+"   /   "+b, 26, DARK, "w", "bold")
    d.box(45, 212, 1110, 1, "#C8D5CD")

    def title(t, line):
        d.text(600, 275, t, 38, DEEP, face="serifbold")
        d.text(600, 334, line, 21, MUTED)
    if p == "check":
        title("Clear the slot and set neutral light.", "Check both by eye. This app cannot move the fabric or control the lamp.")
        d.button(320, 425, 560, 82, "Slot empty and lamp neutral", "ready", PINE, WHITE, 24)
    elif p in LOADING:
        title("Position " + label(s.target) + ".", "Keep the light fixed. Read the tag in the slot, then choose that tag below.")
        n = len(s.ids)
        cols = min(4, n)
        for i,k in enumerate(s.ids):
            row, col = divmod(i, cols)
            x = 600 - cols*131 + col*262
            y = 381+row*81
            d.button(x, y, 249, 68, label(k), "tag:"+k, "#DDE9E2", DEEP, 20)
            d.box(x+4, y+10, 6, 48, fabric_color(k))
        d.button(472, 552, 256, 49, "No matching tag", "tag:other", "#E0E3DE", DARK, 18)
        if s.warning:
            d.text(600, 632, s.warning, 20, "#982D15", face="bold")
    elif p == "switch":
        title("Keep " + b + " in place.", "Change only the lamp. Check that the light is warm and the tag still matches.")
        d.button(306, 422, 588, 80, b + " still in place and warm light on", "warm", PINE, WHITE, 23)
    elif p in VOTING:
        title("Which fabric do they prefer?", "The visitor can choose on the mirror or say a name. Press 1 or 2 for their pick.")
        for i,k in enumerate(s.pair):
            d.button(250+357*i, 395, 340, 83, str(i+1)+"     "+label(k), "pick:"+k, PINE, WHITE, 22)
        d.button(333, 502, 260, 60, "Both equally", "pick:tie", "#DAE6DF", DARK)
        d.button(607, 502, 260, 60, "Skip", "pick:skip", "#DAE6DF", DARK)
    elif p in ("show_a","show_b","home"):
        if p=="home":
            title("Ready for a visitor.", "Set out the two tags above. Start with a clear slot and neutral light.")
        else:
            title("Let the visitor look at " + s.current + ".", "Keep the fabric still until the visitor asks for the next one.")
        d.button(408, 423, 384, 76, "Start comparison" if p=="home" else "Next fabric",
                 "start" if p=="home" else "next", PINE, WHITE, 22)
    else:
        title("Let the visitor explore.", "The palette comes from their second choice. The AI panel uses earlier test data.")
        if p == "result":
            d.button(275, 415, 314, 75, "How did the AI do?", "ai", "#DAE6DF", DARK)
            d.button(606, 415, 314, 75, "Done", "done", PINE, WHITE)
        else:
            for i,(txt,action) in enumerate([("Back to picks","back"), ("Change brightness","contrast"), ("Done","done")]):
                d.button(169+i*293, 415, 276, 75, txt, action, PINE, WHITE)
    if p != "check":
        d.button(910, 651, 244, 52, "Stop and reset", "cancel", "#F4DFD4", "#823619", 18)
    d.box(45, 715, 1110, 1, "#C8D5CD")
    d.text(50, 737, f"Completed   {s.completed}       In 60–120 s   {s.in_target}       Total   {s.total_seconds:.0f} s",
           16, MUTED, "w", "bold")
    d.text(1150, 737, "Esc to stop    /    F on mirror for full screen", 16, MUTED, "e")
    return d


def qr_rectangles(x, y, side, k):
    """Render whole modules on the pixel grid, with a four-module quiet zone."""
    rows = PALETTES[k]["qr"]
    unit = max(1, int(side/(len(rows)+8)))
    n = unit*(len(rows)+8)
    x, y = round(x+(side-n)/2), round(y+(side-n)/2)
    yield x, y, n, n, "#FFFFFF"
    for row, bits in enumerate(rows):
        start = None
        for col, v in enumerate(bits + "0"):
            if v == "1" and start is None:
                start = col
            elif v == "0" and start is not None:
                yield x+(4+start)*unit, y+(4+row)*unit, (col-start)*unit, unit, BLACK
                start = None


def between(old, new, action, fraction):
    """Animate only simulated fabric. Keep the rollers fixed and clip the textile."""
    p = max(0., min(1., fraction))
    p = p*p*(3-2*p)
    view = Scene(new.bg)
    view.buttons = [b for b in new.buttons if b[4] == "cancel"]
    def fabric_item(t):
        return (278 <= t[1] < 922 and 180 <= t[2] < 418 and
                (t[0] != "box" or t[2]+t[4] <= 418))
    first = [t for t in old.items if fabric_item(t)]
    second = [t for t in new.items if fabric_item(t)]
    view.items = [t for t in new.items if not fabric_item(t) and (t[2] < 450 or t[2]>=710)]
    if action == "warm":
        for orig, dest in zip(first, second, strict=True):
            if dest[0] == "box":
                view.items.append((*dest[:5], mix(orig[5], dest[5], p), dest[6]))
            else:
                view.items.append(dest)
    else:
        for group, offset in [(first, -238*p), (second, 238*(1-p))]:
            for t in group:
                top = t[2]+offset
                if t[0] == "box":
                    h = min(418, top+t[4])-max(180, top)
                    if h>0:
                        view.box(t[1], max(180, top), t[3], h, t[5], min(t[6], h/2))
                elif 197 < top < 401:
                    view.items.append((t[0], t[1], top, *t[3:]))
    view.text(600, 519, "Changing the tint…" if action=="warm" else "Moving the fabric…", 29, SUB, face="serif")
    return view


class Surface:
    def __init__(self, app, window, operator):
        import tkinter as tk
        self.app, self.window, self.operator = app, window, operator
        self.width, self.height = (880, 560) if operator else (1120, 710)
        self.focus = None
        self.full = False
        self.held = set()
        self.scene = None
        window.title("ChromaMirror  /  Host" if operator else "ChromaMirror  /  Mirror" if app.s.booth
                     else "ChromaMirror  /  Screen simulation")
        sw, sh = window.winfo_screenwidth(), window.winfo_screenheight()
        window.geometry(f"{min(self.width,sw-70)}x{min(self.height,sh-97)}")
        window.minsize(740 if operator else 820, 480 if operator else 520)
        self.c = tk.Canvas(window, highlightthickness=0, takefocus=1, bg=INV if operator else BLACK)
        self.c.pack(fill="both", expand=True)
        self.c.bind("<Configure>", self.resize)
        self.c.bind("<Button-1>", self.click)
        self.c.bind("<Motion>", self.hover)
        window.bind("<KeyPress>", self.key)
        window.bind("<KeyRelease>", lambda e:self.held.discard(e.keysym))
        window.bind("<FocusOut>", lambda e:self.held.clear())
        window.protocol("WM_DELETE_WINDOW", app.close)
        self.c.focus_set()

    def resize(self, e):
        self.width, self.height = e.width, e.height
        if self.scene:
            self.draw(self.scene)

    def rect(self, x, y, w, h, color, r):
        if not r:
            self.c.create_rectangle(x,y,x+w,y+h,fill=color,outline="",width=0)
            return
        r = min(w/2, h/2, r)
        self.c.create_polygon(x+r,y, x+w-r,y, x+w,y, x+w,y+r, x+w,y+h-r, x+w,y+h,
                              x+w-r,y+h, x+r,y+h, x,y+h, x,y+h-r, x,y+r, x,y,
                              smooth=True, splinesteps=14, outline="", fill=color)

    def draw(self, scene):
        self.scene = scene
        f = self.scale = min(self.width/W, self.height/H)
        ox = self.ox = (self.width-W*f)/2
        oy = self.oy = (self.height-H*f)/2
        self.c.delete("all")
        self.c.configure(bg=scene.bg, cursor="")
        for op, x, y, *data in scene.items:
            x, y = ox + x*f, oy + y*f
            if op == "box":
                w,h,fill,r = data
                self.rect(x,y,w*f,h*f,fill,r*f)
            elif op == "text":
                txt, size, color, align, face = data
                family = "Georgia" if "serif" in face else "Helvetica"
                weight = "bold" if "bold" in face else "normal"
                self.c.create_text(x,y,text=txt, font=(family,-max(1,round(f*size)),weight),
                                   fill=color, anchor=align)
            elif op == "qr":
                for xx,yy,w,h,fill in qr_rectangles(x,y,data[0]*f,data[1]):
                    self.rect(xx, yy, w, h, fill, 0)
        self.outline()

    def outline(self):
        self.c.delete("highlight")
        for x,y,w,h,k,_ in self.scene.buttons:
            if k == self.focus:
                a = self.ox+self.scale*x
                b = self.oy+self.scale*y
                self.c.create_rectangle(a-4,b-4,a+w*self.scale+4,b+h*self.scale+4,
                                        width=3, outline=PINE if self.operator else GOLD, tags="highlight")

    def hit(self, e):
        if not self.scene or not self.scale:
            return None
        x, y = (e.x-self.ox)/self.scale, (e.y-self.oy)/self.scale
        for a,b,w,h,k,_ in self.scene.buttons:
            if a<=x<=a+w and b<=y<=b+h:
                return k
        return None

    def hover(self, e):
        self.c.configure(cursor="hand2" if self.hit(e) else "")

    def click(self, e):
        self.c.focus_set()
        action = self.hit(e)
        if action:
            self.app.dispatch(action, self.operator)

    def key(self, e):
        k = e.keysym
        s = self.app.s
        if k in ("f","F") and not self.operator and k not in self.held:
            self.held.add(k)
            self.full = not self.full
            self.window.attributes("-fullscreen", self.full)
            return "break"
        if k in ("Escape", "Return", "KP_Enter", "space", "1", "2", "KP_1", "KP_2"):
            if k in self.held:
                return "break"
            self.held.add(k)
        if not self.scene:
            return "break"
        keys = [b[4] for b in self.scene.buttons]
        action = None
        if k == "Escape":
            action = "cancel"
        elif keys and k in ("Tab", "Right", "Down", "ISO_Left_Tab", "Up", "Left"):
            step = -1 if k in ("ISO_Left_Tab", "Up", "Left") or e.state & 1 else 1
            if self.focus is None or self.focus not in keys:
                first = next((a for a in keys if a != "cancel"),keys[0])
                self.focus = first if step == 1 else keys[-1]
            else:
                self.focus = keys[(keys.index(self.focus)+step) % len(keys)]
            self.outline()
        elif k in ("1","2","KP_1","KP_2") and s.phase in VOTING:
            action = "pick:" + s.pair[int(k[-1])-1]
        elif k in ("Return", "KP_Enter", "space"):
            if self.focus in keys:
                action = self.focus
            else:
                action = next((x for x in ("start","next","done","warm") if x in keys and
                               not (s.booth and x == "warm")), None)
        if action in keys:
            self.app.dispatch(action, self.operator)
        return "break"


class App:
    def __init__(self, root, station):
        import tkinter as tk
        self.root, self.s = root, station
        self.last_press = -float("inf")
        self.busy = False
        self.animation = None
        self.mirror = Surface(self, root, False)
        self.operator = Surface(self, tk.Toplevel(root), True) if station.booth else None
        self.repaint()
        self.timer = root.after(250, self.tick)

    def repaint(self):
        self.mirror.focus = None
        self.mirror.draw(visitor(self.s))
        if self.operator:
            self.operator.focus = None
            self.operator.draw(host(self.s))

    def stop(self):
        if self.animation is not None:
            self.root.after_cancel(self.animation)
        self.animation = None
        self.busy = False

    def tick(self):
        if self.s.expire():
            self.stop()
            self.repaint()
        self.timer = self.root.after(250, self.tick)

    def close(self):
        self.stop()
        self.root.after_cancel(self.timer)
        self.s.clear()
        self.root.destroy()

    def dispatch(self, action, operator):
        if self.s.expire():
            self.stop()
            self.repaint()
            return
        if action not in self.s.actions(operator):
            return
        now = monotonic()
        if self.busy and action != "cancel":
            return
        if action != "cancel" and now - self.last_press < .28:
            return
        self.stop()
        self.last_press = now
        before = self.mirror.scene
        if not self.s.act(action, operator):
            self.repaint()
            return
        if self.s.booth or action not in ("next", "warm"):
            self.repaint()
            return
        after = visitor(self.s)
        self.mirror.focus = None
        self.busy = True
        duration = .68 if action=="warm" else .43
        def step():
            self.animation = None
            t = (monotonic()-now)/duration
            if t < 1:
                self.mirror.draw(between(before, after, action, t))
                self.animation = self.root.after(16, step)
            else:
                self.busy = False
                self.last_press = monotonic() - .12
                self.repaint()
        step()
