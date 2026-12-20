"""Offline WSGI and launcher checks. Do not bind sockets or open a browser."""

from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch
from wsgiref.util import setup_testing_defaults

from chromamirror.lab import app as launcher

HTML = b"<!doctype html><title>ChromaMirror</title>"


def request(app, method, path):
    env = {"REQUEST_METHOD": method, "PATH_INFO": path}
    setup_testing_defaults(env)
    start = MagicMock()
    stream = app(env, start)
    try:
        response = b"".join(stream)
    finally:
        if hasattr(stream, "close"):
            stream.close()
    status, headers = start.call_args.args[:2]
    return status[:3], dict(headers), response


class LaunchTests(unittest.TestCase):
    def test_unused_preconnection_closes_quietly(self):
        handler = object.__new__(launcher.Quiet)
        handler.rfile = MagicMock()
        for error in (TimeoutError, ConnectionResetError, BrokenPipeError):
            handler.rfile.readline.side_effect = error
            handler.handle()
        handler.rfile.readline.side_effect = ValueError
        with self.assertRaises(ValueError):
            handler.handle()

    def test_only_the_exhibit_is_served(self):
        app = launcher.create_app(HTML)
        status, headers, body = request(app, "GET", "/")
        self.assertEqual((status, body), ("200", HTML))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("camera=()", headers["Permissions-Policy"])
        self.assertEqual(request(app, "HEAD", "/")[2], b"")
        self.assertEqual(request(app, "POST", "/")[0], "405")
        for path in ("/webui/app.py", "/static/engine.js", "/../", "/favicon.ico"):
            self.assertEqual(request(app, "GET", path)[0], "404")

    def test_macos_prefers_chrome_and_falls_back(self):
        with patch.object(launcher.sys, "platform", "darwin"), patch.object(
            Path, "is_dir", return_value=True
        ), patch.object(launcher.subprocess, "run") as run, patch.object(
            launcher.webbrowser, "open"
        ) as fallback:
            url = "http://127.0.0.1:49231/"
            run.return_value.returncode = 0
            launcher.open_lab(url)
            run.assert_called_once_with(["open", "-a", "Google Chrome", url], check=False)
            fallback.assert_not_called()
            run.return_value.returncode = 1
            launcher.open_lab(url)
            fallback.assert_called_once_with(url)

    def test_loopback_browser_policy_and_file_fallback(self):
        with patch.object(Path, "read_bytes", return_value=HTML), patch.object(
            launcher, "make_server"
        ) as serve, patch.object(launcher, "Thread") as thread, patch.object(
            launcher.webbrowser, "open"
        ) as browser, patch(
            "builtins.print"
        ):
            server = serve.return_value
            server.server_port = 45891
            launcher.main(["--no-open"])
            self.assertEqual(serve.call_args.args[:2], ("127.0.0.1", 0))
            server.serve_forever.assert_called_once()
            thread.assert_not_called()
            launcher.main([])
            self.assertEqual(thread.call_args.kwargs["args"], ("http://127.0.0.1:45891/",))
            thread.return_value.start.assert_called_once()
            serve.side_effect = PermissionError()
            launcher.main(["--no-open"])
            browser.assert_not_called()
            launcher.main([])
            browser.assert_called_once_with(launcher.PAGE.as_uri())


if __name__ == "__main__":
    unittest.main()
