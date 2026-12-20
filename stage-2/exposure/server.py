"""The HTTP transport: read the request, ask the routes, write the answer."""

import socketserver
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .errors import ApiError, invalid, not_found
from .routes import dispatch
from .storage import canonical

MAX_BODY = 512 * 1024 * 1024


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 256

    def __init__(self, address, service):
        super().__init__(address, Handler)
        self.service = service

    def server_bind(self):
        # HTTPServer looks up the host's name here, which can stall without a network.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    wbufsize = -1
    timeout = 75

    def _serve(self):
        try:
            raw = self._read_body()
            status, body = dispatch(self.server.service, self.command, self.path, self.headers, raw)
        except ApiError as error:
            status, body = error.status, canonical(error.body()).encode("ascii")
        except (ConnectionError, TimeoutError):
            raise
        except Exception:
            traceback.print_exc()
            status = 500
            body = canonical(ApiError(500, "internal_error", "unexpected failure").body()).encode("ascii")
        self._answer(status, body)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _serve

    def _read_body(self):
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            return self._read_chunks()
        length = self.headers.get("Content-Length", "0").strip()
        if not (length.isascii() and length.isdigit()) or int(length) > MAX_BODY:
            self.close_connection = True
            raise invalid("bad Content-Length")
        return self.rfile.read(int(length))

    def _read_chunks(self):
        chunks, total = [], 0
        try:
            while True:
                size = int(self.rfile.readline(1024).split(b";")[0], 16)
                total += size
                if size < 0 or total > MAX_BODY:
                    raise ValueError
                if size == 0:
                    break
                chunks.append(self.rfile.read(size))
                self.rfile.readline(1024)
            while self.rfile.readline(8192) not in (b"\r\n", b"\n", b""):
                pass
        except ValueError:
            self.close_connection = True
            raise invalid("bad chunked body") from None
        return b"".join(chunks)

    def _answer(self, status, body):
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if status != 204 and self.command != "HEAD":
            self.wfile.write(body)

    def handle_expect_100(self):
        super().handle_expect_100()
        self.wfile.flush()
        return True

    def send_error(self, code, message=None, explain=None):
        """Requests the base class rejects get the same error envelope."""
        error = not_found("unknown route") if code == 501 else invalid("malformed request")
        self.close_connection = True
        self.command = self.command or "GET"
        self._answer(error.status, canonical(error.body()).encode("ascii"))

    def log_message(self, format, *args):
        pass
