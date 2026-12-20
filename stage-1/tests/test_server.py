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

    def start(self):
        env = {**os.environ, "PORT": str(self.port), "DATA_DIR": self.directory, "PYTHONDONTWRITEBYTECODE": "1"}
        self.process = subprocess.Popen([sys.executable, "-m", "exposure"], cwd=ROOT, env=env)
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

    def test_chunked_and_expect_continue(self):
        status, _ = self.send("POST", "/_test/reset", iter([json.dumps(fleet()).encode()]))
        self.assertEqual(status, 204)
        status, _ = self.send("POST", "/_test/reset", json.dumps(fleet()), {"Expect": "100-continue"})
        self.assertEqual(status, 204)


if __name__ == "__main__":
    unittest.main()
