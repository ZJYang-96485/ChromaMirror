"""Local CP02 launcher. Only an explicit operator action may open a device."""

import argparse
import sys

from ..common import write
from . import OUT


def replay(only):
    from .frozen import NAMES, verify
    from .color import check_patches
    from .exposure import dast
    from .pipeline import Pipeline
    from .replay import masked

    import torch

    torch.set_num_threads(1)
    errors = {}

    def stage(name, func):
        try:
            value = func()
            write(OUT / (name + ".json"), value)
            print(name, "ok", flush=True)
            return True
        except Exception as exc:
            errors[name] = str(exc) if isinstance(exc, FileNotFoundError) else type(exc).__name__
            print(name, errors[name], file=sys.stderr)
            return False

    active = [k for k in NAMES if stage(k + "_verified", lambda: verify(k))]
    stage("patches", check_patches)
    if active and only != "verify":
        try:
            pipe = Pipeline(active)
        except Exception as exc:
            errors["parser"] = (
                str(exc) if isinstance(exc, FileNotFoundError) else type(exc).__name__
            )
            print("Raw-frame processing unavailable.", errors["parser"], file=sys.stderr)
            pipe = None
        if pipe and only in ("raw", "all"):
            stage("dast", lambda: dast(pipe))
        if only in ("masked", "all"):
            if pipe:
                stage("masked", lambda: masked(pipe))
            elif "images" in active:
                stage("masked", lambda: masked(Pipeline(["images"], parse=False)))
        if pipe:
            pipe.close()
    file = "status.json" if only == "all" else f"status_{only}.json"
    write(OUT / file, dict(scope=only, verified=active, errors=errors))
    if errors:
        raise SystemExit(f"Incomplete CP02 stages. See {OUT/file}.")


def main():
    parser = argparse.ArgumentParser()
    cmd = parser.add_subparsers(dest="action", required=True)
    cmd.add_parser("setup", help="Download pinned MediaPipe weights only")
    check = cmd.add_parser("replay", help="Offline verification and stress experiments")
    check.add_argument("--only", choices=("verify", "masked", "raw", "all"), default="all")
    cmd.add_parser("report")
    cmd.add_parser("compare", help="Camera-free swatch comparison")
    camera = cmd.add_parser("camera", help="Local, adult opt-in rehearsal")
    camera.add_argument("--adult-consent", action="store_true", required=True)
    camera.add_argument("--device", type=int, default=0)
    camera.add_argument("--path", choices=("features", "images"), default="images")
    for name in ["exposure", "white-balance"]:
        camera.add_argument(
            "--" + name + "-lock", choices=("locked", "unavailable", "unknown"), default="unknown"
        )
    args = parser.parse_args()
    if args.action == "setup":
        from .pipeline import assets

        print("Verified", len(assets(download=True)), "local assets")
        return
    if args.action == "compare":
        from .screen import show

        show(None)
        return
    from ..evaluate import offline

    offline()
    if args.action == "replay":
        replay(args.only)
    elif args.action == "report":
        from .report import render

        render()
    else:
        from .screen import show

        show(args)


if __name__ == "__main__":
    main()
