"""The HTTP transport: read the request, ask the routes, write the answer."""

import socketserver
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import limits
from .errors import ApiError, invalid, not_found
from .routes import Page, dispatch
from .storage import canonical

DRAIN_LIMIT = 2048 * limits.MEGABYTE
# The dashboard loads nothing from anywhere but this service.
POLICY = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:"


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 256

    def __init__(self, address, service):
        super().__init__(address, Handler)
        self.service = service
        self.budget = limits.Budget(limits.BUDGET)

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
        held = 0
        try:
            chunked = "chunked" in self.headers.get("Transfer-Encoding", "").lower()
            limit = limits.MAX_EXPORT if self.path.startswith("/_test/import") else limits.MAX_BODY
            length = None if chunked else self._content_length()
            expected = limit if chunked else (length if length <= limit else 0)
            if expected > limits.LARGE:
                held = self.server.budget.take(expected)
            raw = self._read_chunks(limit) if chunked else self._read_body(length, limit)
            if held:
                with self.server.budget.working:
                    status, body = dispatch(self.server.service, self.command, self.path, self.headers, raw)
                    del raw
            else:
                status, body = dispatch(self.server.service, self.command, self.path, self.headers, raw)
        except ApiError as error:
            status, body = error.status, canonical(error.body()).encode("ascii")
        except (ConnectionError, TimeoutError):
            raise
        except Exception:
            traceback.print_exc()
            status = 500
            body = canonical(ApiError(500, "internal_error", "unexpected failure").body()).encode("ascii")
        finally:
            if held:
                self.server.budget.give_back(held)
        self._answer(status, body)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _serve

    def _content_length(self):
        length = self.headers.get("Content-Length", "0").strip()
        if not (length.isascii() and length.isdigit()) or int(length) > DRAIN_LIMIT:
            self.close_connection = True
            raise invalid("bad Content-Length")
        return int(length)

    def _read_body(self, length, limit):
        """The body, or None after discarding one that is over the limit."""
        if length <= limit:
            return self.rfile.read(length)
        while length:
            piece = self.rfile.read(min(length, limits.MEGABYTE))
            if not piece:
                break
            length -= len(piece)
        return None

    def _read_chunks(self, limit):
        chunks, total = [], 0
        try:
            while True:
                size = int(self.rfile.readline(1024).split(b";")[0], 16)
                total += size
                if size < 0 or total > DRAIN_LIMIT:
                    raise ValueError
                if size == 0:
                    break
                while size:
                    piece = self.rfile.read(min(size, limits.MEGABYTE))
                    if not piece:
                        raise ValueError
                    size -= len(piece)
                    if total <= limit:
                        chunks.append(piece)
                    else:
                        chunks.clear()
                self.rfile.readline(1024)
            while self.rfile.readline(8192) not in (b"\r\n", b"\n", b""):
                pass
        except ValueError:
            self.close_connection = True
            raise invalid("bad chunked body") from None
        return b"".join(chunks) if total <= limit else None

    def _answer(self, status, body):
        self.send_response(status)
        if status != 204:
            if isinstance(body, Page):
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Security-Policy", POLICY)
            else:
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
