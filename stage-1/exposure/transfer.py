"""The export document: the stored rows, marked and digested.

The digest covers the canonical text of the rows, so an edited, truncated or foreign
document is refused and a reformatted copy of a genuine one is still accepted.
"""

import base64
import hashlib
import json

from .errors import invalid
from .state import KINDS, State
from .storage import canonical

FORMAT = "exposure-export-1"


def export(records, replies):
    quoted = json.dumps
    rows = ",".join(f"[{quoted(kind)},{quoted(key)},{value}]" for kind, key, value in records)
    remembered = [(*row[:5], base64.b64encode(row[5]).decode("ascii")) for row in replies]
    data = f'{{"records":[{rows}],"replies":{canonical(remembered)}}}'
    digest = hashlib.sha256(data.encode("ascii")).hexdigest()
    return f'{{"data":{data},"digest":"{digest}","format":"{FORMAT}"}}'.encode("ascii")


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
        replies = [(*row[:5], base64.b64decode(row[5], validate=True)) for row in data["replies"]]
        state = State()
        state.apply(records)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, RecursionError):
        raise refusal from None
    return state, records, replies
