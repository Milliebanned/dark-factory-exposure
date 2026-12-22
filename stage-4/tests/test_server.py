"""The real process over HTTP: envelopes, and state after a hard kill."""

import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest

from support import fleet

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Server(unittest.TestCase):
    def setUp(self):
        self.port = free_port()
        self.directory = tempfile.mkdtemp(prefix="exposure-server-")
        self.start()

    # Alpine's C library gives a thread 128 KiB of stack, far less than a developer
    # machine does, so the server is run under that limit here.
    LAUNCH = "import threading; threading.stack_size(131072); from exposure.__main__ import main; main()"

    def start(self):
        env = {**os.environ, "PORT": str(self.port), "DATA_DIR": self.directory, "PYTHONDONTWRITEBYTECODE": "1"}
        self.process = subprocess.Popen([sys.executable, "-c", self.LAUNCH], cwd=ROOT, env=env)
        for _ in range(200):
            try:
                if self.send("GET", "/health")[0] == 200:
                    return
            except OSError:
                time.sleep(0.05)
        self.fail("did not start")

    def tearDown(self):
        self.process.kill()
        self.process.wait()

    def send(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(method, path, body, headers or {})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_answers_survive_a_hard_kill(self):
        self.assertEqual(self.send("POST", "/_test/reset", json.dumps(fleet()))[0], 204)
        headers = {"Authorization": "Bearer feed", "Idempotency-Key": "k"}
        body = json.dumps({"package": "libz", "version": "1.0.0", "day": 7})
        first = self.send("POST", "/releases", body, headers)
        self.assertEqual(first[0], 201)
        self.process.kill()
        self.process.wait()
        self.start()
        self.assertEqual(self.send("POST", "/releases", body, headers), first)
        status, raw = self.send("GET", "/summary", headers={"Authorization": "Bearer ops"})
        self.assertEqual(json.loads(raw)["day"], 7)

    def test_odd_requests_get_the_envelope(self):
        for method, path, body in (("BREW", "/health", None), ("GET", "/x" * 40000, None), ("PUT", "/plans", "{}")):
            status, raw = self.send(method, path, body)
            self.assertIn(status, (404, 422))
            self.assertIn("error", json.loads(raw))

    def test_deeply_nested_bodies_are_refused_not_fatal(self):
        self.assertEqual(self.send("POST", "/_test/reset", json.dumps(fleet()))[0], 204)
        deep = "[" * 20000
        nested_import = '{"data":' + "[" * 7000 + "]" * 7000 + ',"digest":"x","format":"exposure-export-1"}'
        requests = [
            ("/_test/reset", deep, {}),
            ("/_test/import", nested_import, {}),
            ("/_test/import", '{"a":' * 50000, {}),
            ("/releases", deep, {"Authorization": "Bearer feed", "Idempotency-Key": "deep"}),
        ]
        for path, body, headers in requests:
            status, raw = self.send("POST", path, body, headers)
            self.assertEqual((status, json.loads(raw)["error"]["code"]), (422, "validation_failed"), path)
        self.assertEqual(self.send("POST", "/releases", deep)[0], 401)
        self.assertEqual(self.send("GET", "/health")[0], 200)

    def test_oversized_and_crowded_bodies_are_refused_not_fatal(self):
        self.assertEqual(self.send("POST", "/_test/reset", json.dumps(fleet()))[0], 204)
        big = b" " * (9 * 1024 * 1024)
        crowded = b"[" + b"{}," * 4_100_000 + b"{}]"
        for path, body in (("/_test/reset", big), ("/_test/import", crowded)):
            status, raw = self.send("POST", path, body)
            self.assertEqual((status, json.loads(raw)["error"]["code"]), (422, "validation_failed"), path)
        headers = {"Authorization": "Bearer feed", "Idempotency-Key": "big"}
        self.assertEqual(self.send("POST", "/releases", big, headers)[0], 422)
        self.assertEqual(self.send("POST", "/releases", big)[0], 401)
        self.assertEqual(self.send("POST", "/releases", iter([big]), headers)[0], 422)
        self.assertEqual(self.send("GET", "/health")[0], 200)

    def test_an_export_imports_as_written_or_rewritten_but_not_edited(self):
        self.assertEqual(self.send("POST", "/_test/reset", json.dumps(fleet()))[0], 204)
        status, document = self.send("GET", "/_test/export")
        self.assertEqual(status, 200)
        self.assertEqual(self.send("POST", "/_test/import", document)[0], 204)
        self.assertEqual(self.send("POST", "/_test/import", json.dumps(json.loads(document), indent=2))[0], 204)
        self.assertEqual(self.send("POST", "/_test/import", document.replace(b"t1", b"t9"))[0], 422)

    def test_dashboard_is_served_whole_without_a_token(self):
        status, page = self.send("GET", "/dashboard")
        self.assertEqual(status, 200)
        for name in ("dashboard-token", "dashboard-open", "dashboard-refresh", "dashboard-error", "exposures-ecosystem"):
            self.assertIn(f'data-testid="{name}"'.encode(), page)
        for marker in (b"http://", b"https://", b"src=", b"@import"):
            self.assertNotIn(marker, page)

    def test_brackets_inside_text_do_not_count_as_nesting(self):
        world = fleet()
        world["ops_token"] = 'quote " then ' + "[{" * 100 + " back\\slash"
        self.assertEqual(self.send("POST", "/_test/reset", json.dumps(world))[0], 204)

    def test_chunked_and_expect_continue(self):
        status, _ = self.send("POST", "/_test/reset", iter([json.dumps(fleet()).encode()]))
        self.assertEqual(status, 204)
        status, _ = self.send("POST", "/_test/reset", json.dumps(fleet()), {"Expect": "100-continue"})
        self.assertEqual(status, 204)


if __name__ == "__main__":
    unittest.main()
