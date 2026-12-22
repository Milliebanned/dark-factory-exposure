"""How each ecosystem writes and orders versions, and the half-open advisory ranges.

`parse` turns a version into a key. Two texts name the same version exactly when their
keys are equal, and an older version has a smaller key.
"""

import re
from functools import lru_cache

MAX_LENGTH = 64

_NUMBER = r"(?:0|[1-9][0-9]{0,8})"
_PLAIN = re.compile(rf"({_NUMBER})\.({_NUMBER})\.({_NUMBER})")
_IDENTIFIERS = r"[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*"
_WREN = re.compile(rf"({_NUMBER})\.({_NUMBER})\.({_NUMBER})(?:-({_IDENTIFIERS}))?(?:\+{_IDENTIFIERS})?")
_HERON = re.compile(
    rf"(?:({_NUMBER})!)?({_NUMBER}(?:\.{_NUMBER}){{0,4}})(?:(a|b|rc|\.post|\.dev)({_NUMBER}))?"
)
_CRANE = re.compile(rf"(?:({_NUMBER}):)?([0-9][0-9A-Za-z.+~]*)(?:-([0-9A-Za-z.+~]+))?")


def _plain(text):
    match = _PLAIN.fullmatch(text)
    return match and (int(match[1]), int(match[2]), int(match[3]))


def _wren(text):
    match = _WREN.fullmatch(text)
    if match is None:
        return None
    core = int(match[1]), int(match[2]), int(match[3])
    if match[4] is None:
        return (*core, 1, ())
    identifiers = []
    for identifier in match[4].split("."):
        if identifier.isdigit():
            if re.fullmatch(_NUMBER, identifier) is None:
                return None
            identifiers.append((1, int(identifier)))  # numeric is newer than alphanumeric
        else:
            identifiers.append((0, identifier))
    return (*core, 0, tuple(identifiers))


_HERON_SUFFIX = {".dev": 0, "a": 1, "b": 2, "rc": 3, None: 4, ".post": 5}


def _heron(text):
    match = _HERON.fullmatch(text)
    if match is None:
        return None
    release = [int(part) for part in match[2].split(".")]
    while release and release[-1] == 0:  # a shorter release is followed by zeros
        release.pop()
    return int(match[1] or 0), tuple(release), _HERON_SUFFIX[match[3]], int(match[4] or 0)


_CRANE_RUNS = re.compile(r"([^0-9]*)([0-9]*)")
_END = ((0,), 0)


def _crane_rank(character):
    if character == "~":
        return -1
    if character == ".":
        return 200
    if character == "+":
        return 201
    return ord(character)  # letters, all above the end of a run (0) and below "."


def _crane_part(part):
    """Alternating (non-digit run, digit run) pairs, closed by an empty pair."""
    pairs = [
        ((*map(_crane_rank, letters), 0), int(digits or 0))
        for letters, digits in _CRANE_RUNS.findall(part)
        if letters or digits
    ]
    return (*pairs, _END)


def _crane(text):
    match = _CRANE.fullmatch(text)
    if match is None:
        return None
    upstream, revision = match[2], match[3] or "0"
    if re.search(r"[0-9]{10}", upstream) or re.search(r"[0-9]{10}", revision):
        return None
    return int(match[1] or 0), _crane_part(upstream), _crane_part(revision)


_PARSERS = {"plain": _plain, "wren": _wren, "heron": _heron, "crane": _crane}
ECOSYSTEMS = tuple(_PARSERS)


@lru_cache(maxsize=65536)
def _cached(ecosystem, text):
    return _PARSERS[ecosystem](text)


def parse(ecosystem, text):
    """The key of a version of this ecosystem, or None if the text is not one."""
    if not isinstance(text, str) or len(text) > MAX_LENGTH:
        return None
    return _cached(ecosystem, text)


def intervals(ecosystem, ranges):
    """Turn advisory range objects into (introduced, fixed) keys or None."""
    return tuple(
        (
            None if r["introduced"] is None else parse(ecosystem, r["introduced"]),
            None if r["fixed"] is None else parse(ecosystem, r["fixed"]),
        )
        for r in ranges
    )


def contains(bounds, version):
    for introduced, fixed in bounds:
        if (introduced is None or version >= introduced) and (fixed is None or version < fixed):
            return True
    return False
