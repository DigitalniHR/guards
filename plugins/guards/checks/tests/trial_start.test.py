"""Cases of trial_start.py: a service that starts, one with a broken page, one that ends at the start."""

import contextlib
import io
import os
import socket
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import trial_start as t  # noqa: E402

SERVICE = """
import json, os
from http.server import BaseHTTPRequestHandler, HTTPServer
SPEC = {"paths": {"/good": {"get": {}}, "/bad": {"get": {}}, "/one/{id}": {"get": {}}, "/ask": {"get": {"parameters":
[{"in": "query", "required": True}]}}, "/send": {"post": {}}}}
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        code = 500 if self.path == "/bad" else 200 if self.path in ("/good", "/health", "/openapi.json") else 599
        self.send_response(code); self.end_headers(); self.wfile.write(json.dumps(SPEC).encode())
    def log_message(self, *a): pass
HTTPServer(("127.0.0.1", int(os.environ["PORT"])), H).serve_forever()
"""


def trial(*options, code=SERVICE):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with contextlib.redirect_stdout(io.StringIO()) as out:
        return t.main(["x", str(port), *options, "--", sys.executable, "-c", code]), out.getvalue()


class Trial(unittest.TestCase):
    def test_routes_without_input_only(self):
        code, out = trial("--skip", "^/bad$")
        self.assertEqual((code, out.strip()), (0, "trial start: x started, 1 pages called"))

    def test_a_broken_page_is_red(self):
        code, out = trial()
        self.assertEqual(code, 1)
        self.assertIn("GET /bad: 500", out)

    def test_a_crash_at_the_start_is_red_and_shown(self):
        code, out = trial(code="raise SystemExit('no table x')")
        self.assertEqual(code, 1)
        self.assertIn("no table x", out)


if __name__ == "__main__":
    unittest.main()
