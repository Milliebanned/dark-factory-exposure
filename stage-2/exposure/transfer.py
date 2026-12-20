"""The export document: the stored rows, marked and digested.

The digest covers the canonical text of the rows, so an edited, truncated or foreign
document is refused and a reformatted copy of a genuine one is still accepted.
"""

import hashlib
import re

from . import limits
from .errors import invalid
from .state import KINDS, State
from .storage import canonical
from .validation import parse_json

FORMAT = "exposure-export-2"
# A stage-1 export has the same shape: every package in it is `plain`, and its records
# simply hold no yank and no freeze.
ACCEPTED = (FORMAT, "exposure-export-1")

_HEAD = b'{"data":'
_TAIL = re.compile(rb',"digest":"([0-9a-f]{64})","format":"exposure-export-[12]"\}\s*\Z')


def export(records, replies):
    """The document, from the two runs of comma-separated JSON rows the store produces."""
    data = b"".join((b'{"records":[', records, b'],"replies":[', replies, b"]}"))
    digest = hashlib.sha256(data).hexdigest()
    return b"".join((_HEAD, data, f',"digest":"{digest}","format":"{FORMAT}"}}'.encode("ascii")))


def restore(raw):
    """Return (state, records, replies) from a genuine export, or refuse it."""
    if raw is None:
        raise _refusal()
    try:
        data = _as_written(raw)
        if data is None:
            data = _rewritten(raw)
        records = sorted((tuple(row) for row in data["records"]), key=lambda row: KINDS.index(row[0]))
        replies = [[caller, key, path, body, status, packed] for caller, key, path, body, status, packed in data["replies"]]
        state = State()
        state.apply(records)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        # Made here, not held in a variable: an exception a frame still names keeps that
        # frame, and the parsed document with it, until the collector finds the cycle.
        raise _refusal() from None
    return state, records, replies


def _refusal():
    return invalid("not an export of this service")


def _as_written(raw):
    """The data of a document that is byte for byte as exported, checked before parsing."""
    tail = _TAIL.search(raw, max(0, len(raw) - 200))
    # The service writes ASCII only; anything else takes the path for rewritten copies.
    if not raw.startswith(_HEAD) or tail is None or not raw.isascii():
        return None
    start, end = len(_HEAD), tail.start()
    if hashlib.sha256(memoryview(raw)[start:end]).hexdigest().encode("ascii") != tail[1]:
        return None
    return parse_json(raw, start, end)


def _rewritten(raw):
    """The data of a document a client parsed and wrote again, with other spacing or order."""
    if len(raw) > limits.MAX_REWRITTEN_EXPORT:
        raise _refusal()
    document = parse_json(raw)
    if not isinstance(document, dict) or set(document) != {"data", "digest", "format"}:
        raise _refusal()
    if document["format"] not in ACCEPTED:
        raise _refusal()
    if hashlib.sha256(canonical(document["data"]).encode("ascii")).hexdigest() != document["digest"]:
        raise _refusal()
    return document["data"]
