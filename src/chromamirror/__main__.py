"""Local entry point. Training branches do not depend on auxiliary providers."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import platform
import sys
import time

from . import audit, evaluate, sources
from .common import RUN, write
from .extra import extras, failure
from .models import device, reusable, seal


def train(family):
    if reusable(family):
        return "validated cache"
    if family == "features":
        from .tabular import train as fit
    else:
        from .vision import train as fit
    fit()
    seal(family)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        nargs="?",
        default="all",
        choices=["all", "acquire", "audit", "features", "images", "evaluate", "verify", "report"],
    )
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--only", choices=["features", "images"])
    args = parser.parse_args()
    action = args.action
    if args.offline:
        evaluate.offline()
    summary = dict(
        action=action,
        offline=args.offline,
        python=platform.python_version(),
        platform=f"{platform.system()} {platform.mac_ver()[0] or platform.release()} {platform.machine()}",
        device=device(),
        stages={},
    )
    errors = []
    RUN.mkdir(parents=True, exist_ok=True)

    def stage(name, operation):
        start = time.perf_counter()
        try:
            value = operation()
            status = value.get("status", "ok") if isinstance(value, dict) else value or "ok"
            if status in ("unavailable", "partial"):
                errors.append(name)
        except Exception as exc:
            import traceback

            with (RUN / (name + ".log")).open("w") as log:
                traceback.print_exc(file=log)
            status = failure(exc)
            print("See", RUN / (name + ".log"), file=sys.stderr)
            errors.append(name)
        summary["stages"][name] = {"status": status, "seconds": time.perf_counter() - start}
        write(RUN / "summary.json", summary)
        print(name, status, flush=True)
        return name not in errors

    families = [args.only] if args.only else ["features", "images"]
    with ThreadPoolExecutor(3) as pool:
        futures = {}
        if action in ("all", "acquire"):
            if "images" in families:
                futures["images"] = pool.submit(sources.masked, args.offline)
            if "features" in families:
                futures["features"] = pool.submit(sources.lumina, args.offline)
            if args.only is None:
                stage("original", sources.deep)
                futures["extras"] = pool.submit(extras, args.offline)
            elif args.only == "images":
                from .extra import fetch_one

                futures["extras"] = pool.submit(fetch_one, "imagenet", args.offline)
        for family in families:
            if family in futures:
                stage("acquire_" + family, futures[family].result)
                if family == "images":
                    stage("extras", futures.pop("extras").result)
            if action in ("all", "audit"):
                check = audit.audit_features if family == "features" else audit.audit_images
                if not stage("audit_" + family, check):
                    continue
            if action in ("all", family):
                if not stage("train_" + family, lambda: train(family)):
                    continue
            if action in ("all", "evaluate"):
                if not stage("evaluate_" + family, lambda: evaluate.run(family)):
                    continue
            if action in ("all", "verify"):
                stage("verify_" + family, lambda: evaluate.verify_in_subprocess(family))
        if "extras" in futures:
            stage("extras", futures["extras"].result)
    sources.inventory()
    if action in ("all", "report"):
        from .report import report

        stage("report", report)
    if errors:
        sys.exit("Incomplete stages in " + str(RUN / "summary.json"))


if __name__ == "__main__":
    main()
