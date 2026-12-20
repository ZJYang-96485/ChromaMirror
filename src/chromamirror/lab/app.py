"""Local ChromaMirror launcher. Serve only the self-contained exhibit."""

import argparse
import sys
import subprocess
from pathlib import Path
from threading import Thread
import webbrowser
from wsgiref.simple_server import make_server, WSGIRequestHandler, WSGIServer
from socketserver import ThreadingMixIn

PAGE = Path(__file__).resolve().parents[3] / "ChromaMirror.html"
HOST = "127.0.0.1"
HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-store",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "X-Content-Type-Options": "nosniff",
}


def create_app(page):
    """One read-only route, no asset directory, analytics or request log."""

    def serve(env, start):
        if env["PATH_INFO"] != "/":
            start("404 Not Found", [])
            return []
        if env["REQUEST_METHOD"] not in ("GET", "HEAD"):
            start("405 Method Not Allowed", [("Allow", "GET, HEAD")])
            return []
        start("200 OK", [*HEADERS.items(), ("Content-Length", str(len(page)))])
        return [page] if env["REQUEST_METHOD"] == "GET" else []

    return serve


class LocalServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        return connection, address


def open_lab(url):
    if sys.platform == "darwin" and Path("/Applications/Google Chrome.app").is_dir():
        if subprocess.run(["open", "-a", "Google Chrome", url], check=False).returncode == 0:
            return
    webbrowser.open(url)


class Quiet(WSGIRequestHandler):
    def handle(self):
        # Browsers may preconnect and then never send a request on that socket.
        try:
            super().handle()
        except (TimeoutError, ConnectionResetError, BrokenPipeError):
            return

    def log_request(self, *args):
        pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-open", action="store_true", help="Print the address without opening a browser."
    )
    args = parser.parse_args(argv)
    try:
        app = create_app(PAGE.read_bytes())
    except OSError as err:
        parser.error(f"Run ./cp041 build first. {err}")
    try:
        server = make_server(HOST, 0, app, server_class=LocalServer, handler_class=Quiet)
    except OSError as err:
        print(f"Local server unavailable ({err}). Open the standalone file.")
        print(PAGE)
        if not args.no_open:
            webbrowser.open(PAGE.as_uri())
        return
    with server:
        url = f"http://{HOST}:{server.server_port}/"
        print(f"ChromaMirror  {url}   Press Ctrl+C to stop.", flush=True)
        if not args.no_open:
            Thread(target=open_lab, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
