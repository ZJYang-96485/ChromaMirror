import argparse
from . import OUT
from ..common import read, write
from .table import FOUR, EIGHT, available, cards, scripted, station_app


def main():
    parser = argparse.ArgumentParser(prog="./cp03")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("compare", help="Offline table exhibit, no camera")
    card = sub.add_parser("cards", help="Build an offline printable sheet")
    card.add_argument("--ids", nargs="+", choices=EIGHT)
    sub.add_parser("scripted", help="Run 20 software visits")
    sub.add_parser("audit", help="Audit CP02 repeat counts")
    sub.add_parser("replay", help="Replay MobileNet validation and DAST only")
    sub.add_parser("report", help="Generate aggregate charts")
    for op in ("camera", "totals"):
        command = sub.add_parser(op)
        command.add_argument("--mode", choices=("baseline", "guided"), required=True)
        if op == "camera":
            command.add_argument("--adult-consent", action="store_true", required=True)
            command.add_argument("--device", type=int, default=0)
            for prop in ("exposure", "white-balance"):
                command.add_argument(
                    "--" + prop + "-lock",
                    choices=("locked", "unknown", "unavailable"),
                    default="unknown",
                )
        else:
            group = command.add_mutually_exclusive_group()
            group.add_argument("--snapshot")
            group.add_argument("--since")
    args = parser.parse_args()
    if args.action == "compare":
        station_app()
    elif args.action == "cards":
        ids = available(args.ids or read(OUT / "station.json", {}).get("ids", FOUR))
        cards(ids, OUT / "cards.html")
        print(OUT / "cards.html", *ids)
    elif args.action == "scripted":
        result = scripted()
        write(OUT / "scripted.json", result)
        print(result)
    elif args.action == "audit":
        from .counts import audit

        result = audit()
        write(OUT / "baseline.json", result)
        print(result)
    elif args.action == "totals":
        from .counts import totals

        totals(args)
    else:
        from ..evaluate import offline

        offline()
        if args.action == "replay":
            from .research import run

            run()
        elif args.action == "report":
            from .report import render

            render()
        else:
            from .pilot import launch

            launch(args)


if __name__ == "__main__":
    main()
