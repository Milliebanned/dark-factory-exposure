"""What a request body may cost, so that no body can take the process past its memory.

Three things bound it. A body over its size limit is read and dropped. Only so many large
bodies are held at once, and they are processed one at a time. And the process caps its
own address space below the container's memory, so a body whose parsed form needs more
than that fails to allocate (answered 422) instead of getting the container killed.
"""

import resource
import sys
import threading

MEGABYTE = 1024 * 1024
MAX_BODY = 8 * MEGABYTE
MAX_EXPORT = 400 * MEGABYTE  # an export byte for byte as this service wrote it
MAX_REWRITTEN_EXPORT = 250 * MEGABYTE  # one a client has parsed and written again
MAX_CONTAINERS = 4_000_000
MAX_ITEMS = 12_000_000
DRAIN_LIMIT = 2048 * MEGABYTE  # past this the connection is closed unread
CEILING = 2560 * MEGABYTE  # address space, inside a 3 GiB container

LARGE = MEGABYTE // 4  # above this a body counts against the shared budget
BUDGET = 64 * MEGABYTE  # a body over MAX_BODY takes all of it
IDLE_SECONDS = 5  # longest silence while a large body is arriving
SLOW_SECONDS = 5  # a large body still arriving after this is refused unread


def cap_memory():
    """Make an allocation past CEILING raise MemoryError. Linux only: elsewhere it is not honoured."""
    if not sys.platform.startswith("linux"):
        return
    hard = resource.getrlimit(resource.RLIMIT_AS)[1]
    ceiling = CEILING if hard == resource.RLIM_INFINITY else min(CEILING, hard)
    resource.setrlimit(resource.RLIMIT_AS, (ceiling, hard))


class Budget:
    """Bytes of large bodies in memory at once; a request waits for its share."""

    def __init__(self, total):
        self.total = self.free = total
        self.changed = threading.Condition()
        self.working = threading.Lock()  # one large body is processed at a time

    def take(self, size):
        size = self.total if size > MAX_BODY else min(size, self.total)
        with self.changed:
            while self.free < size:
                self.changed.wait()
            self.free -= size
        return Share(self, size)

    def give_back(self, size):
        with self.changed:
            self.free += size
            self.changed.notify_all()


class Share:
    """One request's part of the budget; releasing it twice is harmless."""

    def __init__(self, budget=None, size=0):
        self.budget, self.size = budget, size

    def release(self):
        if self.size:
            self.budget.give_back(self.size)
            self.size = 0
