"""Build the portable single-file exhibit without any runtime dependencies."""

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "src/chromamirror/lab"
OUT = ROOT / "ChromaMirror.html"


def bundle():
    html = (LAB / "templates/index.html").read_text(encoding="utf-8")
    modules = ["fabrics", "engine", "toy", "controls", "view", "app"]
    js = "\n".join((LAB / f"static/{name}.js").read_text(encoding="utf-8") for name in modules)
    css = (LAB / "static/lab.css").read_text(encoding="utf-8")
    for marker, data, closing in [
        ("/* APP_BUNDLE */", js, "</script"),
        ("/* STYLE */", css, "</style"),
    ]:
        if html.count(marker) != 1 or closing in data.lower():
            raise ValueError(f"Invalid inline bundle for {marker}")
        html = html.replace(marker, data)
    return html.encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    page = bundle()
    if args.check:
        if not OUT.exists() or OUT.read_bytes() != page:
            raise SystemExit("Standalone HTML is stale. Run ./cp041 build.")
        print("Standalone page matches its sources.")
    else:
        OUT.write_bytes(page)
        print(f"Wrote {OUT.name} ({len(page):,} bytes)")
