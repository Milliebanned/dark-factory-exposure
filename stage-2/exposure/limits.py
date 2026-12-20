"""What a request body may cost, so that no body can exhaust the container's memory.

A genuine export at the largest volumes is a few hundred megabytes at most; every other
body is far smaller. Parsed JSON costs much more memory than its text, so the number of
objects, arrays and items is bounded too, and large bodies are handled one at a time.
"""

import threading

MEGABYTE = 1024 * 1024
MAX_BODY = 8 * MEGABYTE
MAX_EXPORT = 400 * MEGABYTE  # an export byte for byte as this service wrote it
MAX_REWRITTEN_EXPORT = 250 * MEGABYTE  # one a client has parsed and written again
MAX_CONTAINERS = 4_000_000
MAX_ITEMS = 12_000_000

LARGE = MEGABYTE // 4  # above this a body counts against the shared budget
BUDGET = 600 * MEGABYTE


class Budget:
    """Bytes of large bodies in memory at once; a request waits for its share."""

    def __init__(self, total):
        self.total = self.free = total
        self.changed = threading.Condition()
        self.working = threading.Lock()  # one large body is processed at a time

    def take(self, size):
        size = min(size, self.total)
        with self.changed:
            while self.free < size:
                self.changed.wait()
            self.free -= size
        return size

    def give_back(self, size):
        with self.changed:
            self.free += size
            self.changed.notify_all()
