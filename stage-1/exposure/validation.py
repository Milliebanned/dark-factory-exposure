"""Request body and field checks. Every failure is 422 validation_failed."""

import json
import re

from . import versions
from .errors import invalid

_PACKAGE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")


def _reject_constant(_text):
    raise ValueError("not JSON")


def parse_json(raw):
    try:
        return json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except (ValueError, RecursionError):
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


def version(value):
    if versions.parse(value) is None:
        raise invalid("expected MAJOR.MINOR.PATCH")
    return value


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
