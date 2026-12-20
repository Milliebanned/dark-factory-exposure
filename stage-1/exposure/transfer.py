"""The export document: the stored rows, marked and digested.

The digest covers the canonical text of the rows, so an edited, truncated or foreign
document is refused and a reformatted copy of a genuine one is still accepted.
"""

import hashlib

from .errors import invalid
from .state import KINDS, State
from .storage import canonical

FORMAT = "exposure-export-1"


def export(records, replies):
    """The document, from the two runs of comma-separated JSON rows the store produces."""
    data = b"".join((b'{"records":[', records, b'],"replies":[', replies, b"]}"))
    digest = hashlib.sha256(data).hexdigest()
    return b"".join((b'{"data":', data, f',"digest":"{digest}","format":"{FORMAT}"}}'.encode("ascii")))


def restore(document):
    """Return (state, records, replies) from a genuine export, or refuse it."""
    refusal = invalid("not an export of this service")
    if not isinstance(document, dict) or set(document) != {"data", "digest", "format"}:
        raise refusal
    if document["format"] != FORMAT:
        raise refusal
    try:
        text = canonical(document["data"])
        if hashlib.sha256(text.encode("ascii")).hexdigest() != document["digest"]:
            raise refusal
        data = document["data"]
        records = sorted((tuple(row) for row in data["records"]), key=lambda row: KINDS.index(row[0]))
        replies = [[caller, key, path, body, status, packed] for caller, key, path, body, status, packed in data["replies"]]
        state = State()
        state.apply(records)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        raise refusal from None
    return state, records, replies
