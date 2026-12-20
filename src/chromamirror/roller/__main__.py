"""Launch from the kit directory or from an installed ChromaMirror checkout."""
import argparse
import sys
from .session import Session, STARTER, ALL


def main():
    p = argparse.ArgumentParser(prog="./cp04", description="ChromaMirror single-fabric rehearsal")
    p.add_argument("mode", choices=("demo", "booth"), default="demo", nargs="?")
    p.add_argument("--ids", nargs="+", default=STARTER, help="Stocked fabric tags, e.g. A1 S1")
    p.add_argument("--all", action="store_true", help="All eight fabric tags")
    args = p.parse_args()
    if args.all and args.ids is not STARTER:
        p.error("Choose --ids or --all.")
    try:
        station = Session(args.mode == "booth", ALL if args.all else args.ids)
    except ValueError as err:
        p.error(str(err))
    try:
        import tkinter as tk
    except ImportError:
        sys.exit("Use the Python 3.11+ interpreter with Tk that runs ./cp03 compare.")
    from .ui import App
    try:
        root = tk.Tk()
    except tk.TclError:
        sys.exit("Open a desktop session to run the mirror. Use ./cp04 test for headless checks.")
    App(root, station)
    root.mainloop()


if __name__ == "__main__":
    main()
