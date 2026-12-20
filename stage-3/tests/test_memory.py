"""Whatever a request body holds and however it is sent, its memory stays bounded."""

import gc
import hashlib
import http.client
import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
import unittest
from unittest import mock

import support  # noqa: F401  puts the package on the path
from exposure import limits, validation
from exposure.server import Server
from exposure.service import Service
from test_server import ROOT, free_port

MEGABYTE = 1024 * 1024


def send(port, method, path, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    try:
        connection.request(method, path, body)
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def traced_peak(work):
    tracemalloc.start()
    try:
        result = work()
        return result, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


class InProcess(unittest.TestCase):
    def setUp(self):
        service = Service(os.path.join(tempfile.mkdtemp(prefix="exposure-memory-"), "db"))
        self.server = Server(("127.0.0.1", 0), service)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_a_string_full_of_escapes_is_scanned_in_little_memory(self):
        body = b"[" + b"[]," * 40 + b'"' + b"ab\\n" * MEGABYTE + b'"]'
        _, peak = traced_peak(lambda: validation.parse_json(body))
        self.assertLess(peak, 4 * len(body))

    def test_tiny_chunks_cost_no_more_than_the_bytes_they_carry(self):
        chunks = 200_000
        request = (
            b"POST /_test/import HTTP/1.1\r\nHost: x\r\nConnection: close\r\nTransfer-Encoding: chunked\r\n\r\n"
            + b"2\r\nab\r\n" * chunks
            + b"0\r\n\r\n"
        )

        def exchange():
            with socket.create_connection(("127.0.0.1", self.port), timeout=60) as sock:
                sock.sendall(request)
                return sock.recv(100)

        answer, peak = traced_peak(exchange)
        self.assertIn(b" 422 ", answer)
        self.assertLess(peak, 2 * chunks * 6)

    def test_a_silent_sender_does_not_keep_others_from_the_budget(self):
        self.assertEqual(send(self.port, "POST", "/_test/reset", json.dumps(support.fleet()))[0], 204)
        status, document = send(self.port, "GET", "/_test/export")
        large = document + b" " * (2 * limits.LARGE)
        with mock.patch.object(limits, "IDLE_SECONDS", 0.5):
            with socket.create_connection(("127.0.0.1", self.port), timeout=10) as silent:
                silent.sendall(b"POST /_test/import HTTP/1.1\r\nHost: x\r\nContent-Length: 99000000\r\n\r\n")
                time.sleep(0.2)
                started = time.monotonic()
                self.assertEqual(send(self.port, "POST", "/_test/import", large)[0], 204)
                self.assertLess(time.monotonic() - started, 5)


    def test_a_trickling_sender_is_refused_and_lets_the_next_body_in(self):
        self.assertEqual(send(self.port, "POST", "/_test/reset", json.dumps(support.fleet()))[0], 204)
        document = send(self.port, "GET", "/_test/export")[1]
        large = document + b" " * (2 * limits.LARGE)
        with mock.patch.object(limits, "SLOW_SECONDS", 0.5), mock.patch.object(limits, "IDLE_SECONDS", 1):
            with socket.create_connection(("127.0.0.1", self.port), timeout=10) as slow:
                slow.sendall(b"POST /_test/import HTTP/1.1\r\nHost: x\r\nTransfer-Encoding: chunked\r\n\r\n")
                time.sleep(0.1)
                others = []
                other = threading.Thread(target=lambda: others.append(send(self.port, "POST", "/_test/import", large)[0]))
                other.start()
                for _ in range(20):
                    slow.sendall(b"1\r\na\r\n")
                    time.sleep(0.1)
                other.join(5)
                self.assertEqual(others, [204])
                self.assertIn(b" 422 ", slow.recv(100))


class Release(unittest.TestCase):
    """A refused document is freed at once, not when the collector next gets to it."""

    def test_a_refused_import_keeps_nothing(self):
        data = b"[" + b'"b",' * 100_000 + b"0]"
        digest = hashlib.sha256(data).hexdigest().encode()
        body = b'{"data":' + data + b',"digest":"' + digest + b'","format":"exposure-export-2"}'
        client = support.Client()
        gc.disable()
        try:
            tracemalloc.start()
            self.assertEqual(client.call("POST", "/_test/import", raw=body)[0], 422)
            self.assertEqual(client.call("POST", "/releases", "feed", raw=b"[" * 100_000, key="k")[0], 401)
            kept = tracemalloc.get_traced_memory()[0]
        finally:
            tracemalloc.stop()
            gc.enable()
        self.assertLess(kept, len(body))


class Nesting(unittest.TestCase):
    """The scan works block by block; blocks must not change what it sees."""

    @staticmethod
    def depth_exceeds(text, limit):
        depth, in_string, escaped = 0, False, False
        for byte in text:
            if escaped:
                escaped = False
            elif in_string:
                escaped, in_string = byte == 0x5C, byte != 0x22
            elif byte == 0x22:
                in_string = True
            elif byte in b"[{":
                depth += 1
                if depth > limit:
                    return True
            elif byte in b"]}":
                depth -= 1
                if depth < 0:
                    return False
        return False

    def test_the_scan_agrees_with_a_byte_by_byte_reading(self):
        rng = random.Random(7)
        with mock.patch.object(validation, "MAX_DEPTH", 3):
            for _ in range(3000):
                parts = []
                for _ in range(rng.randint(1, 30)):
                    if rng.random() < 0.3:
                        parts.append(json.dumps("".join(rng.choices('[{]}"\\a', k=rng.randint(0, 6)))))
                    else:
                        parts.append(rng.choice("[[{]},:1"))
                text = "".join(parts).encode()
                with mock.patch.object(validation, "_BLOCK", rng.randint(1, 9)):
                    found = validation._too_deep(text, 0, len(text))
                self.assertEqual(found, self.depth_exceeds(text, 3), text)


@unittest.skipUnless(sys.platform.startswith("linux"), "the address space cap is Linux only")
class Ceiling(unittest.TestCase):
    """A body whose parsed form needs more than the cap is refused, not fatal."""

    CAP = 600 * MEGABYTE
    LAUNCH = f"from exposure import limits; limits.CEILING = {CAP}; from exposure.__main__ import main; main()"

    def setUp(self):
        self.port = free_port()
        env = {**os.environ, "PORT": str(self.port), "DATA_DIR": tempfile.mkdtemp(prefix="exposure-cap-")}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        self.process = subprocess.Popen([sys.executable, "-c", self.LAUNCH], cwd=ROOT, env=env)
        for _ in range(200):
            try:
                send(self.port, "GET", "/health")
                return
            except OSError:
                time.sleep(0.05)
        self.fail("did not start")

    def tearDown(self):
        self.process.kill()
        self.process.wait()

    def peak(self):
        with open(f"/proc/{self.process.pid}/status") as status:
            return next(int(line.split()[1]) * 1024 for line in status if line.startswith("VmPeak"))

    def test_wide_text_cannot_take_the_process_past_the_cap(self):
        data = b'"\xf0\x9f\x98\x80' + b"a" * (100 * MEGABYTE) + b'"'
        digest = hashlib.sha256(data).hexdigest().encode()
        body = b'{"data":' + data + b',"digest":"' + digest + b'","format":"exposure-export-2"}'
        self.assertEqual(send(self.port, "POST", "/_test/reset", json.dumps(support.fleet()))[0], 204)
        for _ in range(2):
            status, answer = send(self.port, "POST", "/_test/import", body)
            self.assertEqual((status, json.loads(answer)["error"]["code"]), (422, "validation_failed"))
        self.assertLessEqual(self.peak(), self.CAP)
        status, document = send(self.port, "GET", "/_test/export")
        self.assertEqual(send(self.port, "POST", "/_test/import", document)[0], 204)


if __name__ == "__main__":
    unittest.main()
