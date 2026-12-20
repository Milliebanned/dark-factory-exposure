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

_ESCAPE = re.compile(rb"\\.", re.DOTALL)
_QUOTED = re.compile(rb'"[^"]*"?')  # closed or not, which keeps the scan linear
_NOT_STRUCTURE = bytes(sorted(set(range(256)) - set(b'[]{}"')))


def _too_deep(raw):
    if raw.count(b"[") + raw.count(b"{") <= MAX_DEPTH:
        return False
    if b"\\" in raw:
        raw = _ESCAPE.sub(b"", raw)
    # Only brackets and quotes matter. Dropping two adjacent quotes leaves every other
    # byte on the same side of a string, and leaves few strings for the pattern to remove.
    brackets = _QUOTED.sub(b"", raw.translate(None, _NOT_STRUCTURE).replace(b'""', b""))
    depth = 0
    for byte in brackets:
        if byte in b"[{":
            depth += 1
            if depth > MAX_DEPTH:
                return True
        else:
            depth -= 1
    return False


def _reject_constant(_text):
    raise ValueError("not JSON")


def _too_many(raw):
    if len(raw) <= limits.MAX_CONTAINERS:
        return False
    return raw.count(b"{") + raw.count(b"[") > limits.MAX_CONTAINERS or raw.count(b",") > limits.MAX_ITEMS


def parse_json(raw):
    """The value of a body; None stands for a body that was too large to keep."""
    if raw is None:
        raise invalid("body is too large")
    if _too_many(raw):
        raise invalid("body holds too many values")
    if _too_deep(raw):
        raise invalid("body is nested too deeply")
    try:
        return json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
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
