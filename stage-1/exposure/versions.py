"""MAJOR.MINOR.PATCH versions and the half-open ranges advisories use."""

import re

_PART = r"(0|[1-9][0-9]{0,8})"
_VERSION = re.compile(rf"{_PART}\.{_PART}\.{_PART}")


def parse(text):
    """Return the comparable tuple for a version, or None if the text is not one."""
    if not isinstance(text, str):
        return None
    match = _VERSION.fullmatch(text)
    if match is None:
        return None
    return int(match[1]), int(match[2]), int(match[3])


def intervals(ranges):
    """Turn advisory range objects into (introduced, fixed) tuples or None."""
    return tuple(
        (
            None if r["introduced"] is None else parse(r["introduced"]),
            None if r["fixed"] is None else parse(r["fixed"]),
        )
        for r in ranges
    )


def contains(bounds, version):
    for introduced, fixed in bounds:
        if (introduced is None or version >= introduced) and (fixed is None or version < fixed):
            return True
    return False
