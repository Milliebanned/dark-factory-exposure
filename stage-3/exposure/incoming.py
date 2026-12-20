"""Read a request body in memory proportional to its size, however it is sent."""

import time

from . import limits


class TooSlow(Exception):
    """A large body was still arriving at its deadline; the rest is left unread."""


class _Kept:
    """The bytes held so far, in one buffer; None once the body has been dropped."""

    def __init__(self, limit, share, length):
        self.body, self.limit, self.share = bytearray(), limit, share
        # Only a large body keeps others waiting, so only it has a deadline.
        self.deadline = time.monotonic() + limits.SLOW_SECONDS if share.size else float("inf")
        if length is not None and length > limit:
            self.drop()

    def add(self, piece):
        if time.monotonic() > self.deadline:
            raise TooSlow()
        if self.body is None:
            return
        if len(self.body) + len(piece) > self.limit:
            self.drop()
            return
        try:
            self.body += piece
        except MemoryError:  # dropped like an oversized one, so that it still gets an answer
            self.drop()

    def drop(self):
        self.body = None
        self.share.release()


def read(stream, length, limit, share):
    """The body, or None for one that is over the limit; `length` is None if chunked.

    A dropped body is still read to its end, so that the client gets its answer. Raises
    TooSlow, and ValueError for chunked framing that cannot be followed.
    """
    kept = _Kept(limit, share, length)
    if length is None:
        _chunks(stream, kept)
    else:
        _take(stream, length, kept)
    return kept.body


def _take(stream, size, kept):
    """Move `size` bytes from the stream; False if it ends first."""
    while size:
        piece = stream.read1(min(size, limits.MEGABYTE))
        if not piece:
            return False
        size -= len(piece)
        kept.add(piece)
    return True


def _chunks(stream, kept):
    total = 0
    while True:
        size = int(stream.readline(1024).split(b";")[0], 16)
        total += size
        if size < 0 or total > limits.DRAIN_LIMIT:
            raise ValueError("bad chunk size")
        if size == 0:
            break
        if not _take(stream, size, kept):
            raise ValueError("chunk cut short")
        stream.readline(1024)
    while stream.readline(8192) not in (b"\r\n", b"\n", b""):
        pass
