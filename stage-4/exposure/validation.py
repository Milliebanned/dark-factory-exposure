"""Request body and field checks. Every failure is 422 validation_failed."""

import json
import re

from . import limits, packages, versions
from .errors import invalid

_PACKAGE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")


# No body this service takes is nested more than eight deep. The limit is checked before
# parsing because the parser recurses in C, and on a small thread stack deep nesting ends
# the process instead of raising.
MAX_DEPTH = 32

_NOT_STRUCTURE = bytes(sorted(set(range(256)) - set(b'[]{}"')))
_BLOCK = 64 * 1024  # the scan works on copies of this size, whatever the size of the body


def _too_deep(raw, start, end):
    if raw.count(b"[", start, end) + raw.count(b"{", start, end) <= MAX_DEPTH:
        return False
    depth, in_string, carry = 0, 0, b""
    for at in range(start, end, _BLOCK):
        block = carry + raw[at : min(at + _BLOCK, end)]
        # A backslash left over at the end escapes the first byte of the next block.
        carry = b"\\" if (len(block) - len(block.rstrip(b"\\"))) % 2 else b""
        if carry:
            block = block[:-1]
        if b"\\" in block:
            block = block.replace(b"\\\\", b"").replace(b'\\"', b"")
        # Only brackets and quotes matter. Dropping two adjacent quotes leaves every other
        # byte on the same side of a string.
        parts = block.translate(None, _NOT_STRUCTURE).replace(b'""', b"").split(b'"')
        for byte in b"".join(parts[in_string::2]):
            if byte in b"[{":
                depth += 1
                if depth > MAX_DEPTH:
                    return True
            else:
                depth -= 1
                if depth < 0:  # not JSON: the parser stops here and goes no deeper
                    return False
        in_string ^= (len(parts) - 1) & 1
    return False


def _reject_constant(_text):
    raise ValueError("not JSON")


def _too_many(raw, start, end):
    if end - start <= limits.MAX_CONTAINERS:
        return False
    containers = raw.count(b"{", start, end) + raw.count(b"[", start, end)
    return containers > limits.MAX_CONTAINERS or raw.count(b",", start, end) > limits.MAX_ITEMS


def parse_json(raw, start=0, end=None):
    """The value of a body, or of a span of it; None stands for a body that was not kept."""
    if raw is None:
        raise invalid("body is too large")
    end = len(raw) if end is None else end
    if _too_many(raw, start, end):
        raise invalid("body holds too many values")
    if _too_deep(raw, start, end):
        raise invalid("body is nested too deeply")
    try:
        # Decoded straight from the buffer, without first copying the span out of it.
        return json.loads(str(memoryview(raw)[start:end], "utf-8"), parse_constant=_reject_constant)
    except ValueError:
        raise invalid("body is not valid JSON") from None


def fields(value, required, optional=()):
    """An object with every required field and nothing that is not named."""
    if not isinstance(value, dict):
        raise invalid("expected an object")
    for name in required:
        if name not in value:
            raise invalid(f"missing field {name}")
    for name in value:
        if name not in required and name not in optional:
            raise invalid("unknown field")
    return value


def integer(value, low=0, high=None):
    if type(value) is not int or value < low or (high is not None and value > high):
        raise invalid("expected an integer in range")
    return value


def string(value):
    if not isinstance(value, str) or not value:
        raise invalid("expected a non-empty string")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise invalid("expected valid text") from None
    return value


def is_id(value):
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def identifier(value):
    if not is_id(value):
        raise invalid("expected an id")
    return value


def package_name(value):
    if not isinstance(value, str) or _PACKAGE.fullmatch(value) is None:
        raise invalid("expected a package name")
    return value


def ecosystem(entry):
    """The ecosystem an object names; `plain` when it names none."""
    value = entry.get("ecosystem", "plain")
    if not isinstance(value, str) or value not in versions.ECOSYSTEMS:
        raise invalid("unknown ecosystem")
    return value


def package(entry):
    """The identity of the package named by an object's `ecosystem` and `package`."""
    return packages.identity(ecosystem(entry), package_name(entry["package"]))


def version(ecosystem_name, value):
    """The key of a version written the way its ecosystem writes it."""
    key = versions.parse(ecosystem_name, value)
    if key is None:
        raise invalid("not a version of this ecosystem")
    return key


def items(value, low=0, high=None):
    if not isinstance(value, list) or len(value) < low or (high is not None and len(value) > high):
        raise invalid("expected a list of the allowed length")
    return value


def windows(value):
    items(value, low=1)
    for day in value:
        integer(day, 0, 6)
    if len(set(value)) != len(value):
        raise invalid("windows must be distinct")
    return value
