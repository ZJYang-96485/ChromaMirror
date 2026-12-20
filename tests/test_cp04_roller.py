"""Offline CP04 regression checks. No lamp, motor, camera or participants."""
from itertools import combinations, product
from pathlib import Path
import subprocess
import sys
import unittest

from chromamirror.roller.assets import PALETTES
from chromamirror.roller.session import ALL, IDLE, MODEL, STARTER, Session, label, tint


def visit(booth, a="A1", b="P1", first="A1", second="P1"):
    """Independent script. Columns are actor (host=True), input, expected phase."""
    if booth:
        yield True, "ready", "home"
    yield False, "start", "load_a" if booth else "show_a"
    if booth:
        yield True, "tag:" + a, "show_a"
    yield False, "next", "load_b" if booth else "neutral_vote"
    if booth:
        yield True, "tag:" + b, "neutral_vote"
    yield False, "pick:" + first, "switch"
    yield booth, "warm", "show_b"
    yield False, "next", "return_a" if booth else "warm_vote"
    if booth:
        yield True, "tag:" + a, "warm_vote"
    yield False, "pick:" + second, "result"


class RollerTests(unittest.TestCase):
    def play(self, s, script):
        for host, action, after in script:
            self.assertTrue(s.act(action, host=host))
            self.assertEqual(s.phase, after, action)

    def assert_reset(self, s):
        self.assertEqual(s.phase, "check" if s.booth else "home")
        self.assertFalse(s.locked)
        self.assertFalse(s.warning)
        for attr in ("current", "target", "first", "second", "result_id", "started", "deadline"):
            self.assertIsNone(getattr(s, attr), attr)

    def test_one_variable_changes_at_each_step(self):
        for booth in (False, True):
            s = Session(booth)
            seen = []
            for step in visit(booth):
                self.play(s, [step])
                self.assertEqual(s.pair, ("A1", "P1"))
                if s.phase in ("show_a", "neutral_vote", "switch", "show_b", "warm_vote"):
                    seen.append((s.current, s.warm))
            self.assertEqual(seen, [("A1", False), ("P1", False), ("P1", False),
                                    ("P1", True), ("A1", True)])

    def test_all_answers_in_both_modes(self):
        answers = ("A1", "P1", "tie", "skip")
        for booth, first, second in product((False, True), answers, answers):
            with self.subTest(booth=booth, first=first, second=second):
                s = Session(booth)
                self.play(s, visit(booth, first=first, second=second))
                self.assertEqual((s.first, s.second), (first, second))
                self.assertEqual(s.result_id, second if second in s.pair else None)
                s.act("done")
                self.assert_reset(s)
                self.assertEqual(s.pair, ("A1", "S1"))

    def test_hardware_actions_require_host_and_correct_stage(self):
        s = Session(booth=True)
        for step in visit(True):
            with self.subTest(phase=s.phase):
                for action in ("warm", "ready", "tag:A1", "tag:P1"):
                    with self.assertRaises(ValueError):
                        s.act(action)
                    if action != step[1] and not (
                            s.target is not None and action.startswith("tag:")):
                        with self.assertRaises(ValueError):
                            s.act(action, host=True)
                with self.assertRaises(ValueError):
                    s.act("pick:W1")  # Stocked, but outside the pair.
                if s.phase in ("check", "load_a", "load_b", "return_a", "switch"):
                    for action in ("next", "pick:A1", "done"):
                        with self.assertRaises(ValueError):
                            s.act(action)
                self.play(s, [step])

    def test_wrong_tag_and_retry_at_all_three_stops(self):
        s = Session(booth=True)
        targets = []
        for step in visit(True):
            if s.target:
                targets.append(s.target)
                state = s.phase, s.target, s.current, s.warm, s.locked
                for wrong in ("S1", "other"):
                    s.act("tag:" + wrong, host=True)
                    self.assertIn(s.target, s.warning)
                    self.assertEqual((s.phase, s.target, s.current, s.warm, s.locked), state)
            self.play(s, [step])
            self.assertFalse(s.warning)
        self.assertEqual(targets, ["A1", "P1", "A1"])

    def test_stock_rotation_and_spoken_input(self):
        for invalid in ((), ("P1",), ("A1", "A1"), ("Z9", "W1")):
            with self.assertRaises(ValueError):
                Session(ids=invalid)
        for ids in (("P2", "W2"), STARTER, ALL):
            pairs = list(combinations(ids, 2))
            s = Session(booth=True, ids=ids)
            for a, b in pairs + [pair[::-1] for pair in pairs]:
                self.assertEqual(s.pair, (a, b))
                for _, action, phase in visit(True, a, b, b, a):
                    if s.target:
                        reads = {key[4:] for key in s.actions(True) if key.startswith("tag:")}
                        self.assertEqual(reads, set(ids) | {"other"})
                    self.play(s, [(True, action, phase)])
                self.assertEqual(s.result_id, a)
                s.act("done", host=True)
            self.assertEqual(s.pair, pairs[0])

    def test_timeout_and_cancel_at_every_active_stage(self):
        for booth in (False, True):
            route = list(visit(booth)) + [(False, "ai", "ai"), (False, "contrast", "ai")]
            for stop in range(1 + int(booth), len(route) + 1):
                for expire in (False, True):
                    with self.subTest(booth=booth, phase=route[stop - 1][2], expire=expire):
                        now = 0
                        s = Session(booth, clock=lambda: now)
                        self.play(s, route[:stop])
                        if expire:
                            now = IDLE - .01
                            self.assertFalse(s.expire())
                            now = IDLE
                            self.assertFalse(s.act("done"))  # A stale press cannot advance.
                        else:
                            s.act("cancel")
                        self.assert_reset(s)
                        if booth:
                            with self.assertRaises(ValueError):
                                s.act("start")
                            s.act("ready", host=True)
                        self.assertEqual((s.completed, s.total_seconds), (0, 0))
                        self.assertEqual(s.pair, ("A1", "S1"))

    def test_elapsed_includes_operator_reset_and_counts_once(self):
        for elapsed in (59, 60, 120, 121):
            now = 10
            s = Session(booth=True, clock=lambda: now)
            self.play(s, visit(True))
            now += 50
            s.act("done")
            self.assert_reset(s)
            self.assertFalse(s.completed)
            now += elapsed - 50
            s.act("ready", host=True)
            with self.assertRaises(ValueError):
                s.act("ready", host=True)
            self.assertEqual((s.completed, s.total_seconds), (1, elapsed))
            self.assertEqual(s.in_target, int(60 <= elapsed <= 120))

    def test_data_panel_preserves_answers_and_denominator(self):
        self.assertEqual(MODEL, {"brighter": (413, 33, 119), "darker": (531, 34, 0)})
        self.assertEqual([sum(parts) for parts in MODEL.values()], [565, 565])
        s = Session()
        self.play(s, visit(False))
        s.act("ai")
        self.assertEqual(s.condition, "brighter")
        s.act("contrast")
        self.assertEqual(s.condition, "darker")
        s.act("back")
        self.assertEqual((s.phase, s.first, s.result_id), ("result", "A1", "P1"))
        s.act("ai")
        s.act("done")
        self.assert_reset(s)
        self.assertEqual(s.completed, 1)
        self.assertEqual(s.condition, "brighter")

    def test_static_palette_payloads(self):
        self.assertEqual(set(PALETTES), set(ALL))
        for tag, swatch in PALETTES.items():
            colors, rows = swatch["colors"], swatch["qr"]
            self.assertEqual(len(colors), 5)
            for col in colors:
                self.assertRegex(col, r"^#[0-9A-F]{6}$")
            self.assertEqual(tint(colors[2], False), colors[2])
            self.assertNotEqual(tint(colors[2], True), colors[2])
            self.assertIn(swatch["name"], label(tag))
            expected = "\n".join(["ChromaMirror", tag + " " + swatch["name"],
                                  swatch["season"] + "-inspired", " ".join(colors)])
            self.assertEqual(swatch["text"], expected)
            self.assertEqual(len(rows), 37)
            self.assertTrue(all(len(row) == 37 and set(row) <= {"0", "1"} for row in rows))

    def test_core_import_needs_no_display_camera_or_model(self):
        script = """import sys
from chromamirror.roller.session import Session
import chromamirror.roller.__main__
Session().act('start')
assert not {'cv2', 'numpy', 'torch', 'mediapipe', 'tkinter'}.intersection(sys.modules)
"""
        src = Path(__file__).resolve().parents[1] / "src"
        subprocess.run([sys.executable, "-B", "-S", "-c", script], cwd=src, check=True)


class InterfaceTests(unittest.TestCase):
    def inspect(self, s):
        from chromamirror.roller import ui
        for host in (False, True) if s.booth else (False,):
            view = ui.host(s) if host else ui.visitor(s)
            self.assertCountEqual([b[4] for b in view.buttons], s.actions(host))
            qrs = [t[-1] for t in view.items if t[0] == "qr"]
            expected = [s.result_id] if s.result_id and s.phase=="result" and not host else []
            self.assertEqual(qrs, expected)
            for k,x,y,*data in view.items:
                w,h = (data[0],data[1]) if k=="box" else (data[0],data[0]) if k=="qr" else (0,0)
                self.assertTrue(0<=x<=x+w<=ui.W and 0<=y<=y+h<=ui.H,(k,x,y,w,h))
                if not host and s.booth and s.phase not in ("ai","result"):
                    self.assertTrue(y+h<=155 or y>=450,(y,h,s.phase))
                    self.assertEqual(view.bg,ui.BLACK)
            for width, height in ((820,520), (1366,768), (1512,982), (1920,1080)):
                canvas = object.__new__(ui.Surface)
                canvas.scale = min(width/ui.W, height/ui.H)
                canvas.ox,canvas.oy = (width-ui.W*canvas.scale)/2,(height-ui.H*canvas.scale)/2
                canvas.scene = view
                from types import SimpleNamespace
                for x,y,w,h,act,txt in view.buttons:
                    event = SimpleNamespace(x=canvas.ox+(x+w/2)*canvas.scale,
                                            y=canvas.oy+(y+h/2)*canvas.scale)
                    self.assertEqual(canvas.hit(event),act,txt)

    def test_actions_and_clear_mirror_region(self):
        for booth in [False, True]:
            for ids in [STARTER, ALL, ("W2","S1")]:
                s = Session(booth,ids)
                a,b = s.pair
                self.inspect(s)
                for host, action, phase in visit(booth,a,b,a,b):
                    if s.target:
                        s.act("tag:other",True)
                        self.inspect(s)
                    s.act(action,host)
                    self.inspect(s)
                for action in ["ai","contrast","back","done"]:
                    s.act(action)
                    self.inspect(s)

    def test_static_swatches_cache_only_artwork_and_respect_light(self):
        from chromamirror.roller.ui import roller_items, fabric_color
        roller_items.cache_clear()
        for tag in ALL:
            art = roller_items((tag,), False)
            warm_art = roller_items((tag,), True)
            self.assertIs(art, roller_items((tag,), False))
            self.assertNotEqual(art, warm_art)
            for warm, display in ((False,art),(True,warm_art)):
                self.assertIn(fabric_color(tag,warm), [i[5] for i in display if i[0]=="box"])
                self.assertEqual([i[3] for i in display if i[0]=="text"], [tag])

    def test_qr_pixels_are_square_and_have_quiet_zone(self):
        from chromamirror.roller.ui import qr_rectangles
        for k in ALL:
            for side in (160.4, 224, 258, 370.2):
                border, *runs = qr_rectangles(41.8, 269, side, k)
                x,y,w,h,_ = border
                unit = w//45
                self.assertEqual(w,h)
                self.assertTrue(unit >= 3)
                cells = [["0"]*37 for _ in range(37)]
                for x0,y0,width,height,c in runs:
                    self.assertEqual(c, "#000000")
                    self.assertEqual(height, unit)
                    self.assertTrue(x+4*unit<=x0 and x0+width<=x+w-4*unit)
                    self.assertTrue(y+4*unit<=y0 and y0+height<=y+h-4*unit)
                    for n in range(width//unit):
                        cells[(y0-y)//unit-4][(x0-x)//unit-4+n]="1"
                self.assertEqual(["".join(row) for row in cells],PALETTES[k]["qr"])


class MockWindow:
    """Minimal Tk recording surface for the real controller and both windows."""
    def __init__(self, *args, **kw):
        self.callbacks = {}
        self.timers = {}
        self.serial = 0
        self.items = []
        self.closed = False

    def bind(self, name, cb):
        self.callbacks[name] = cb

    protocol = bind

    def noop(self,*args,**kw):
        pass

    title = geometry = minsize = pack = configure = focus_set = attributes = noop

    def winfo_screenwidth(self):
        return 1512

    def winfo_screenheight(self):
        return 982

    def delete(self, tag):
        if tag == "all":
            self.items.clear()

    def record(self, *args, **kw):
        self.items.append((args,kw))

    create_polygon = create_rectangle = create_text = record

    def after(self, ms, callback):
        self.serial += 1
        self.timers[self.serial] = callback
        return self.serial

    def after_cancel(self, key):
        self.timers.pop(key, None)

    def destroy(self):
        self.closed = True


class ControllerTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        self.t = 1.0
        self.fake = SimpleNamespace(Toplevel=MockWindow, Canvas=MockWindow)
        self.enterContext(patch.dict(sys.modules, {"tkinter": self.fake}))
        self.enterContext(patch("chromamirror.roller.ui.monotonic", new=self.clock))

    def clock(self):
        return self.t

    def open(self, booth):
        from chromamirror.roller.ui import App
        self.s = Session(booth, clock=self.clock)
        self.root = MockWindow()
        self.app = App(self.root,self.s)
        self.v = self.app.mirror
        self.h = self.app.operator

    def key(self, view, which, release=True, delay=.45):
        from types import SimpleNamespace
        self.t += delay
        ev = SimpleNamespace(keysym=which, state=0)
        view.window.callbacks["<KeyPress>"](ev)
        if release:
            view.window.callbacks["<KeyRelease>"](ev)

    def tap(self, view, key, delay=.45):
        from types import SimpleNamespace
        self.t += delay
        btn = next(b for b in view.scene.buttons if b[4]==key)
        x,y,w,h = btn[:4]
        event = SimpleNamespace(x=view.ox+(x+w/2)*view.scale,y=view.oy+(y+h/2)*view.scale)
        view.c.callbacks["<Button-1>"](event)

    def click_at(self, view, x, y, delay=.04):
        from types import SimpleNamespace
        self.t += delay
        event = SimpleNamespace(x=view.ox+x*view.scale,y=view.oy+y*view.scale)
        view.c.callbacks["<Button-1>"](event)

    def test_booth_clicks_and_keys_keep_windows_in_sync(self):
        self.open(True)
        self.key(self.v,"Return")
        self.assertEqual(self.s.phase,"check")
        self.tap(self.h,"ready")
        self.key(self.v,"Return")
        self.tap(self.h,"tag:S1")
        self.assertTrue(self.s.warning)
        self.tap(self.h,"tag:A1")
        self.tap(self.v,"next")
        self.tap(self.h,"tag:P1")
        self.key(self.h,"1")
        self.key(self.h,"Return")
        self.assertEqual(self.s.phase,"switch")
        self.tap(self.h,"warm")
        self.tap(self.v,"next")
        self.tap(self.h,"tag:A1")
        self.key(self.v,"2")
        self.assertEqual(self.s.result_id,"P1")
        self.tap(self.h,"ai")
        self.tap(self.v,"contrast")
        self.tap(self.h,"back")
        self.tap(self.v,"done")
        self.key(self.h,"Escape")
        self.assertEqual(self.s.phase,"check")
        self.tap(self.h,"ready")
        self.assertEqual(self.s.completed,1)
        self.assertFalse(self.s.first)
        self.assertIsNone(self.s.result_id)
        self.app.close()
        self.assertTrue(self.root.closed)

    def test_demo_blocked_input_regression(self):
        # Both picks can come from keys or clicks immediately after Next.
        for first, second, method in product(("1","2"), ("1","2"), ("key","tap")):
            with self.subTest(first=first, second=second, method=method):
                self.open(False)
                def pick(key):
                    if method=="key":
                        self.key(self.v,key,delay=.04)
                    else:
                        self.tap(self.v,"pick:"+self.s.pair[int(key)-1],delay=.04)
                self.tap(self.v,"start")
                self.tap(self.v,"next",delay=.10)
                self.assertEqual(self.s.phase,"neutral_vote")
                pick(first)
                self.assertEqual(self.s.first,self.s.pair[int(first)-1])
                self.tap(self.v,"warm",delay=.04)
                self.assertTrue(self.s.warm)
                self.tap(self.v,"next",delay=.04)
                pick(second)
                self.assertEqual(self.s.result_id,self.s.pair[int(second)-1])
                self.assertTrue(any(t[0]=="qr" for t in self.v.scene.items))
                self.assertEqual(list(self.root.timers),[self.app.timer])
                self.tap(self.v,"done",delay=.04)
                self.assertEqual(self.s.phase,"home")
                self.assertFalse(any(t[0]=="qr" for t in self.v.scene.items))

    def test_same_spot_repeat_never_votes_or_changes_the_lamp(self):
        self.open(False)
        self.click_at(self.v,600,642)
        self.click_at(self.v,603,644)
        self.assertEqual(self.s.phase,"show_a")
        self.click_at(self.v,600,642,delay=.20)
        self.click_at(self.v,601,642)
        self.assertEqual(self.s.phase,"neutral_vote")
        self.assertIsNone(self.s.first)
        self.tap(self.v,"pick:P1",delay=.04)
        self.click_at(self.v,569,625)
        self.assertEqual(self.s.phase,"switch")
        self.assertFalse(self.s.warm)
        self.key(self.v,"Return",delay=.01)
        self.assertTrue(self.s.warm)

    def test_held_keys_are_suppressed_but_distinct_events_work(self):
        self.open(False)
        self.key(self.v,"Return",release=False)
        self.key(self.v,"Return",delay=.4)
        self.assertEqual(self.s.phase,"show_a")
        self.key(self.v,"Return",delay=.01)
        self.key(self.v,"KP_1",delay=.01)
        self.assertEqual(self.s.first,"A1")
        self.key(self.v,"space",delay=.01)
        self.key(self.v,"space",delay=.01)
        self.key(self.v,"KP_2",delay=.01)
        self.assertEqual(self.s.result_id,"P1")

    def test_no_global_lockout_between_windows(self):
        self.open(True)
        self.tap(self.h,"ready")
        self.tap(self.v,"start",delay=.01)
        self.tap(self.h,"tag:A1",delay=.01)
        self.tap(self.v,"next",delay=.01)
        self.tap(self.h,"tag:P1",delay=.01)
        self.key(self.v,"2",delay=.01)
        self.assertEqual(self.s.phase,"switch")
        self.assertEqual(self.s.first,"P1")
        self.key(self.v,"Return",delay=.01)
        self.assertFalse(self.s.warm)
        self.tap(self.h,"warm",delay=.01)
        self.assertTrue(self.s.warm)
        self.key(self.h,"Escape",delay=.01)
        self.assertEqual(self.s.phase,"check")

    def test_abort_after_cut_and_idle_on_lamp(self):
        self.open(False)
        self.tap(self.v,"start")
        self.tap(self.v,"next")
        self.assertEqual(self.s.phase,"neutral_vote")
        self.key(self.v,"Escape",delay=.01)
        self.assertEqual(self.s.phase,"home")
        self.assertFalse(self.app.busy)
        self.assertIsNone(self.app.animation)
        self.open(True)
        self.tap(self.h,"ready")
        self.tap(self.v,"start")
        self.tap(self.h,"tag:A1")
        self.tap(self.v,"next")
        self.tap(self.h,"tag:P1")
        self.key(self.v,"1")
        self.tap(self.h,"warm")
        self.t += 121
        self.root.timers.pop(self.app.timer)()
        self.assertEqual(self.s.phase,"check")
        self.assertIsNone(self.s.first)
        self.assertEqual(self.v.scene.buttons,[])
        self.assertEqual([b[4] for b in self.h.scene.buttons],["ready"])


if __name__ == "__main__":
    unittest.main()
