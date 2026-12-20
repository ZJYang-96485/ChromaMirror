"""Guided CP03 table. No camera access, tracking, or third-party packages."""
import tkinter as tk
from time import monotonic

from ..camera.rehearsal import SWATCHES
from ..camera.screen import lit
from .display import Display as Base
from .table import EIGHT, FOUR, IDLE, palette, blend

INK, GRAY, LINE = "#182F35", "#475D61", "#CFD6D0"
TEAL, PALE, CREAM = "#0D6255", "#E3F0E9", "#FAF8F1"
RUST, GOLD = "#99401B", "#FCE8C9"
WHITE = "#FFFFFF"
NONE = ("same", "neither", "skip")
WORDS = dict(same="Both equally", neither="Neither", skip="No pick")
SIDE = ("LEFT", "RIGHT")
FADE = 0.72


def answer(k):
    if k in SWATCHES:
        return k + "   " + SWATCHES[k][1]
    return WORDS[k]


def headline(first, last):
    if first in SWATCHES and last in SWATCHES:
        return "You kept your pick." if first == last else "You changed your pick."
    if first == last == "same":
        return "A tie both times."
    return "Here are your two answers."


class Round:
    """Transient choices extend the CP03 Visit without altering its saved schema."""
    def __init__(self, exhibit):
        self.e = exhibit
        self.first = None

    def choose(self, k):
        e = self.e
        if e.phase == "arrange":
            if k not in (*e.visit.visible, *NONE):
                raise ValueError("Choose a visible swatch or pass.")
            # CP03 already knows how to freeze the order and arm the lamp interlock.
            e.act("predict", "skip")
            self.first = k
        elif e.phase == "pick":
            e.act("choose", k)
        else:
            raise ValueError("The light must be ready before voting.")

    def clear(self, completed=False):
        self.e.clear(completed)
        self.first = None


class Display(Base):
    def __init__(self, root, exhibit):
        if exhibit.station.lamp and exhibit.phase == "home":
            exhibit.needs_neutral = True
        self.session = Round(exhibit)
        self.overlay = None
        self.last_press = -10.0
        self.anim = None
        self.resume = False
        self.keyboard = False
        self.tints = []
        self.keys_down = set()
        super().__init__(root, exhibit)
        self.canvas.configure(bg=CREAM)
        root.bind("<KeyRelease>", lambda event: self.keys_down.discard(event.keysym))
        root.bind("<FocusOut>", lambda event: self.keys_down.clear())

    def stop(self):
        if self.anim is not None:
            self.root.after_cancel(self.anim)
            self.anim = None
        self.tints.clear()

    def quit(self):
        self.stop()
        self.session.clear()
        self.root.destroy()

    def tick(self):
        if self.e.expire():
            self.stop()
            self.session.first = None
            self.overlay = None
            self.resume = False
            self.index = 0
            self.draw()
        self.root.after(250, self.tick)

    def key(self, event):
        k = event.keysym
        sides = {"1": 0, "2": 1, "KP_1": 0, "KP_2": 1}
        if k in ("Return", "KP_Enter", "space", "Escape") or k in sides:
            if k in self.keys_down:
                return "break"
            self.keys_down.add(k)
        self.keyboard = True
        if k in sides:
            if self.e.phase in ("arrange", "pick") and not self.overlay and not self.editing:
                self.invoke(sides[k])
            return "break"
        if k in ("Return", "KP_Enter", "space") and self.e.phase == "switch" and not self.e.station.lamp:
            return "break"
        return super().key(event)

    def click(self, event):
        self.keyboard = False
        super().click(event)

    def focus(self):
        if self.keyboard:
            super().focus()
        else:
            self.canvas.delete("focus")

    def invoke(self, index):
        if monotonic() - self.last_press < .30 or not 0 <= index < len(self.buttons):
            return
        self.last_press = monotonic()
        self.index = 0
        self.buttons[index][5]()
        self.draw()

    def cancel(self):
        self.index = 0
        self.stop()
        self.editing = False
        self.overlay = None
        self.resume = False
        if self.e.needs_neutral and self.e.phase == "home":
            return  # Escape cannot acknowledge a physical reset.
        self.session.clear()

    def finish(self, again=False):
        self.session.clear(True)
        self.resume = again and not self.e.station.lamp
        if not self.e.needs_neutral:
            self.neutral()

    def neutral(self):
        self.e.ready(confirmed=True)
        if self.resume:
            self.e.start()
        self.resume = False

    def save(self):
        require_check = self.lamp and not self.e.station.lamp
        super().save()
        if require_check:
            self.e.needs_neutral = True

    def close_setup(self):
        self.editing = False
        self.generated = False

    def set_mode(self, lamp):
        self.lamp = lamp

    def menu(self, name):
        self.overlay = name
        self.e.deadline = self.e.clock() + IDLE

    def adjust(self, action, k=None):
        self.e.act(action, k)
        self.overlay = None

    def vote(self, k):
        self.overlay = None
        self.session.choose(k)
        if self.e.phase == "switch" and not self.e.station.lamp:
            self.fade_start = monotonic()
            self.anim = self.root.after(16, self.animate)

    def animate(self):
        self.anim = None
        if self.e.phase != "switch" or self.e.station.lamp:
            return
        p = min(1., (monotonic() - self.fade_start) / FADE)
        if p < 1:
            # Only update the canvas items representing the simulated dye.
            for item, start, end in self.tints:
                self.canvas.itemconfigure(item, fill=blend(start, end, p*p*(3-2*p)))
            self.anim = self.root.after(16, self.animate)
        else:
            self.e.act("simulate")
            self.index = 0
            self.draw()

    def button(self, x, y, w, title, call, primary=False, h=50):
        fill = TEAL if primary else WHITE
        self.box(x, y, w, h, fill, fill if primary else LINE)
        item = self.text(x+w/2, y+h/2, title, 18, color=WHITE if primary else INK, bold=True)
        self.buttons.append((x,y,w,h,title,call,item))

    def top(self):
        for i,k in enumerate(FOUR):
            self.box(48+i%2*17, 26+i//2*17, 15,15,SWATCHES[k][2])
        self.text(94,42,"ChromaMirror",27,"w",INK,True,True)
        e = self.e
        if self.editing:
            self.text(945,43,"HOST SETTINGS",15,"e",GRAY,True)
        else:
            self.box(714,22,263,41,PALE)
            self.text(845,43,"MIRROR + REAL LAMP" if e.station.lamp else "SCREEN SIMULATION",16,color=TEAL,bold=True)
        self.box(48,80,1124,1,LINE)

    def base(self, label, title, caption, warm=False):
        self.box(446,99,328,33,GOLD if warm else PALE)
        self.text(610,116,label,16,color=RUST if warm else TEAL,bold=True)
        self.text(610,168,title,40,serif=True)
        self.text(610,211,caption,21,color=GRAY)

    def fabric(self, i, k, hot=False, live=False):
        x=70+i*556
        _, name, hue = SWATCHES[k]
        lamp = self.e.station.lamp
        # The card is always a neutral identifier in physical mode.
        end = lit(hue, True) if not lamp else hue
        transition = self.e.phase == "switch" and not lamp
        def paint(a,b,w,h,u,v):
            item=self.box(a,b,w,h,v if hot else u)
            if transition and u!=v:
                self.tints.append((item,u,v))
        self.box(x+3,244,524,213,"#E5E4DC")
        self.box(x,240,524,213,WHITE,LINE)
        if lamp:
            # Small color cue, prominent identifier. The real cloth is the stimulus.
            self.box(x+1,241,522,9,hue)
            self.text(x+262,283,"YOUR "+SIDE[i],19,color=TEAL,bold=True)
            self.text(x+262,337,k,60,bold=True)
            if live:
                self.text(x+33,411,name,29,"w",INK,False,True)
                self.box(x+315,385,178,50,TEAL)
                control = self.text(x+404,410,"Pick "+k,20,color=WHITE,bold=True)
            else:
                self.text(x+262,405,name,30,serif=True)
        else:
            height=134
            paint(x+1,241,522,height,hue,end)
            for j in range(3,520,10):
                paint(x+j,241,2,height,blend(hue,WHITE,.075),blend(end,WHITE,.075))
            for j in range(4,height,8):
                paint(x+1,241+j,522,1,blend(hue,INK,.07),blend(end,INK,.07))
            self.box(x+12,252,500,height-23,"",WHITE,dash=(4,5))
            self.box(x+23,262,98,55,WHITE)
            self.text(x+72,290,k,33,color=INK,bold=True)
            self.text(x+24,414,name,30,"w",INK,False,True)
            if live:
                self.box(x+343,391,157,46,TEAL)
                control = self.text(x+421,414,"Pick "+k,19,color=WHITE,bold=True)
            else:
                self.text(x+493,414,SIDE[i],16,"e",GRAY,True)
        if live:
            self.buttons.append((x,240,524,213,"Pick "+k,lambda:self.vote(k),control))

    def pair(self, ids, hot=False, live=False):
        for i,k in enumerate(ids):
            self.fabric(i,k,hot,live)

    def setup_screen(self):
        self.text(610,121,"What will visitors look at?",34,serif=True)
        for i,(mode,title,sub) in enumerate([
            (False,"On-screen colors","Only the two screen swatches change."),
            (True,"Fabrics in a mirror","A host changes the real lamp by hand.")]):
            x=90+i*530
            selected=self.lamp==mode
            self.button(x,159,510,title+("   ✓" if selected else ""),lambda m=mode:self.set_mode(m),selected)
            self.text(x+255,234,sub,18,color=GRAY)
        self.text(90,284,"Available fabrics",22,"w",INK,True)
        self.button(704,261,176,"Starter four",lambda:self.choose_inventory(FOUR),h=41)
        self.button(891,261,239,"All eight",lambda:self.choose_inventory(EIGHT),h=41)
        for i,k in enumerate(EIGHT):
            x=90+264*(i%4)
            y=321+80*(i//4)
            self.button(x,y,248,("✓  " if k in self.draft else "")+answer(k),
                        lambda k=k:self.toggle(k),k in self.draft,h=62)
            self.box(x,y+57,248,7,SWATCHES[k][2])
        self.text(610,497,"Choose at least two. Put matching tags on the fabrics before a lamp visit.",19,color=GRAY)
        if len(self.draft)>=2:
            self.button(337,526,284,"Save setup",self.save,True,h=55)
            self.button(635,526,248,"Prepare cards",self.print_cards,h=55)
        if self.generated:
            self.text(610,610,"Print runs/cp03/cards.html at 100%.",17)
        self.button(994,20,178,"Cancel",self.close_setup,h=44)

    def host_reset(self):
        self.base("HOST   /   LIGHT CHECK","Set the lamp to neutral.","Check the real lamp before placing the two fabrics.")
        self.box(240,268,740,127,WHITE,LINE)
        self.text(610,307,"The screen does not control the lamp.",24,bold=True)
        self.text(610,354,"Tap below when the light is neutral.",20,color=GRAY)
        self.button(407,464,406,"Neutral light is on",self.neutral,True,h=65)

    def change_view(self):
        ids=self.e.visit.visible
        self.base("BEFORE YOUR FIRST PICK","Set up the pair.",
                  "Move the actual fabrics to match the new positions." if self.e.station.lamp
                  else "You can swap the sides or replace the color on the right.")
        self.pair(ids)
        rest=[k for k in self.e.station.ids if k not in ids]
        if rest:
            self.text(610,483,"Replace "+ids[1]+" on the right with",17,color=GRAY,bold=True)
            w=min(260,1060/len(rest))
            for i,k in enumerate(rest):
                x=610-len(rest)*w/2+i*w
                self.button(x,501,w-8,k+" "+SWATCHES[k][1],lambda k=k:self.adjust("explore",k),h=48)
                self.box(x,544,w-8,6,SWATCHES[k][2])
        self.button(386,573,212,"Swap sides",lambda:self.adjust("swap"))
        self.button(614,573,220,"Keep this pair",lambda:self.menu(None),True)

    def result(self):
        e = self.e
        first, last = self.session.first, e.visit.choice
        k = last if last in SWATCHES else None
        self.base("3 OF 3   /   YOUR PICKS",headline(first,last),
                  "Fabric reflects some colors of light more than others. Changing the light can change what you see."
                  if e.station.lamp else "The screen added a warm tint to the same two colors. Real fabrics can respond differently.")
        for i,a in enumerate([first,last]):
            x=105+517*i
            self.box(x,250,493,119,WHITE,LINE)
            col=SWATCHES[a][2] if a in SWATCHES else "#D9DFD9"
            self.box(x+16,266,87,87,lit(col,i==1 and not e.station.lamp and a in SWATCHES))
            self.text(x+125,286,"NEUTRAL LIGHT" if not i else ("WARM LAMP" if e.station.lamp else "WARM SCREEN"),16,"w",RUST if i else TEAL,True)
            self.text(x+125,327,answer(a),26,"w",INK,True)
        if k:
            self.text(610,405,"Your "+SWATCHES[k][1]+" palette",23,bold=True)
            for i,color in enumerate(palette(k)):
                self.box(315+i*118,428,118,54,color)
            self.text(610,510,"Your second pick sets the palette. Ask the host for card "+k+".",19,color=GRAY)
        else:
            self.text(610,446,"There is no right answer. Try a different pair if you like.",22,color=GRAY)
        self.button(617,552,248,"Done",self.finish,True,h=59)
        if not e.station.lamp:
            self.button(351,552,248,"Try another pair",lambda:self.finish(True),h=59)
        else:
            self.text(468,581,"Lower the fabrics.",18,color=GRAY)

    def main(self):
        e=self.e
        stage=e.phase
        lamp=e.station.lamp
        if stage=="home" and e.needs_neutral:
            self.host_reset()
            return
        if stage=="result":
            self.result()
            self.button(994,20,178,"Start over",self.cancel,h=44)
            return
        ids=e.station.pair if stage=="home" else e.visit.visible
        a,b=ids
        if stage=="home":
            self.base("MIRROR EXPERIMENT" if lamp else "ON-SCREEN EXPERIMENT",
                      "Can light change your favorite color?",
                      "Face the mirror. The host will place these two fabrics side by side below your chin."
                      if lamp else "Pick a swatch, watch both colors warm up, then pick again. No fabrics needed.")
            self.pair(ids)
            self.button(420,490,380,"Fabrics in place" if lamp else "Try it on screen",e.start,True,h=65)
            self.text(610,602,"Match the tags from your seat. Your host will change the lamp." if lamp
                      else "Have real fabrics and a lamp? Select Host setup.",18,color=GRAY)
        elif self.overlay=="change":
            self.change_view()
        elif stage=="switch":
            self.base("HOST   /   LAMP CHANGE" if lamp else "SCREEN   /   CHANGING LIGHT",
                      "Keep looking in the mirror." if lamp else "Watch the colors warm up.",
                      ("Keep "+a+" on your left and "+b+" on your right. Will you pick the same one?")
                      if lamp else "Keep watching the same two swatches.",True)
            self.pair(ids)
            if lamp:
                self.text(610,494,"Host, switch the real lamp to warm now.",23,bold=True)
                self.button(417,524,386,"Host confirms warm light",lambda:e.act("confirm"),True,h=59)
                self.text(610,612,"The screen shows the tags. The mirror shows the change.",17,color=GRAY)
            else:
                self.text(610,530,"Only the screen is changing.",21,color=RUST,bold=True)
        else:
            warm=stage=="pick"
            status=("2 OF 3   /   WARM LAMP" if lamp else "2 OF 3   /   WARM SCREEN") if warm else "1 OF 3   /   NEUTRAL LIGHT"
            if lamp:
                prompt=("Compare the fabrics in the mirror again. Choose a tag or say left or right." if warm
                        else "Look at the fabrics in the mirror. Choose a tag or say left or right.")
            else:
                prompt="Look at the same two colors with a warm tint. Tap your favorite." if warm else "Look at the two colors on screen. Tap either swatch to pick it."
            self.base(status,"Which do you prefer now?" if warm else "Which do you prefer in neutral light?",prompt,warm)
            self.pair(ids,hot=warm,live=True)
            for i,k in enumerate(NONE):
                self.button(303+i*208,485,198,("Skip" if k=="skip" else WORDS[k]),lambda k=k:self.vote(k))
            if not warm:
                if lamp:
                    self.text(610,557,"After you choose, keep both fabrics in place.",17,color=GRAY)
                self.button(453,580 if lamp else 565,314,"Change the pair",lambda:self.menu("change"),h=46)
            else:
                self.text(610,584,"The lamp changed. The screen tags stayed the same." if lamp
                          else "Only the two screen swatches changed.",18,color=GRAY)
        self.button(994,20,178,"Host setup" if stage=="home" else "Start over",self.setup if stage=="home" else self.cancel,h=44)

    def draw(self,width=None,height=None):
        if width:
            self.width,self.height=width,height
        self.s=min(self.width/1220,self.height/700)
        self.ox,self.oy=(self.width-1220*self.s)/2,(self.height-700*self.s)/2
        self.canvas.delete("all")
        self.buttons=[]
        self.tints.clear()
        self.top()
        if self.editing:
            self.setup_screen()
        else:
            self.main()
        self.box(48,643,1124,1,LINE)
        picking = self.e.phase in ("arrange","pick") and not self.overlay
        help_text = ("1 for left    2 for right    Tab to move    Enter to select    Esc to reset" if picking
                     else "Tab or arrows to move     Enter to select     Esc to reset")
        self.text(48,670,help_text,16,"w",GRAY)
        self.text(1172,670,"UIUC   /   Engineering Open House 2027",16,"e",GRAY)
        self.focus()


def launch(exhibit):
    root=tk.Tk()
    root.title("ChromaMirror  /  Light and fabric")
    root.geometry(f"{min(1220,root.winfo_screenwidth()-60)}x{min(700,root.winfo_screenheight()-95)}")
    root.minsize(900,520)
    Display(root,exhibit)
    root.mainloop()
