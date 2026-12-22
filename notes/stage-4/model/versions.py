import re
from functools import cmp_to_key

ECOSYSTEMS = ("plain", "wren", "heron", "crane")
NUMBER = re.compile(r"^(0|[1-9][0-9]{0,8})$")
WREN_ID = re.compile(r"^[0-9A-Za-z-]+$")


def valid_number(text):
    return isinstance(text, str) and bool(NUMBER.match(text))


def _split_dotted(text):
    parts = text.split(".")
    if any(p == "" for p in parts):
        return None
    return parts


def parse_plain(text):
    parts = _split_dotted(text)
    if parts is None or len(parts) != 3:
        return None
    if not all(valid_number(p) for p in parts):
        return None
    return ("plain", tuple(int(p) for p in parts))


def parse_wren(text):
    if len(text) > 64:
        return None
    build = None
    if "+" in text:
        core_pre, build = text.split("+", 1)
        if "+" in build:
            return None
        ids = _split_dotted(build)
        if ids is None or not all(WREN_ID.match(i) for i in ids):
            return None
    else:
        core_pre = text
    pre = None
    core = core_pre
    if "-" in core_pre:
        core, pre = core_pre.split("-", 1)
        ids = _split_dotted(pre)
        if ids is None or not all(WREN_ID.match(i) for i in ids):
            return None
        parsed_pre = []
        for i in ids:
            if i.isdigit():
                if not valid_number(i):
                    return None
                parsed_pre.append((1, int(i), ""))
            else:
                parsed_pre.append((0, 0, i))
        pre = parsed_pre
    base = parse_plain(core)
    if base is None:
        return None
    return ("wren", base[1], pre)


def parse_heron(text):
    if len(text) > 64:
        return None
    m = re.match(r"^(?:([0-9]+)!)?([0-9]+(?:\.[0-9]+){0,4})(?:(a|b|rc)([0-9]+)|\.(post|dev)([0-9]+))?$", text)
    if not m:
        return None
    epoch, release, ab, abn, pd, pdn = m.groups()
    epoch = epoch if epoch is not None else "0"
    if not valid_number(epoch):
        return None
    rel = release.split(".")
    if not all(valid_number(p) for p in rel):
        return None
    if ab is not None:
        if not valid_number(abn):
            return None
        kind, num = {"a": 1, "b": 2, "rc": 3}[ab], int(abn)
    elif pd is not None:
        if not valid_number(pdn):
            return None
        kind, num = {"dev": 0, "post": 5}[pd], int(pdn)
    else:
        kind, num = 4, 0
    return ("heron", int(epoch), [int(p) for p in rel], kind, num)


def parse_crane(text):
    if len(text) > 64:
        return None
    epoch = 0
    rest = text
    if ":" in rest:
        head, rest = rest.split(":", 1)
        if not valid_number(head):
            return None
        epoch = int(head)
    if "-" in rest:
        upstream, revision = rest.split("-", 1)
        if "-" in revision:
            return None
    else:
        upstream, revision = rest, "0"
    for part in (upstream, revision):
        if part == "" or not re.match(r"^[0-9A-Za-z.+~]+$", part):
            return None
        if any(len(run) > 9 for run in re.findall(r"[0-9]+", part)):
            return None
    if not upstream[0].isdigit():
        return None
    return ("crane", epoch, upstream, revision)


PARSERS = {
    "plain": parse_plain,
    "wren": parse_wren,
    "heron": parse_heron,
    "crane": parse_crane,
}


def parse_version(ecosystem, text):
    if not isinstance(text, str) or len(text) > 64:
        return None
    return PARSERS[ecosystem](text)


def _cmp(a, b):
    return (a > b) - (a < b)


def _cmp_list(a, b):
    for x, y in zip(a, b):
        c = _cmp(x, y)
        if c:
            return c
    return _cmp(len(a), len(b))


def _wren_pre_cmp(a, b):
    if a is None and b is None:
        return 0
    if a is None:
        return 1
    if b is None:
        return -1
    for x, y in zip(a, b):
        if x[0] != y[0]:
            return _cmp(x[0], y[0])
        if x[0] == 1:
            c = _cmp(x[1], y[1])
        else:
            c = _cmp(x[2], y[2])
        if c:
            return c
    return _cmp(len(a), len(b))


def _crane_part_tokens(text):
    out = []
    i = 0
    n = len(text)
    while i < n:
        j = i
        while j < n and not text[j].isdigit():
            j += 1
        nd = text[i:j]
        k = j
        while k < n and text[k].isdigit():
            k += 1
        out.append((nd, text[j:k]))
        i = k
    if not out:
        out.append(("", ""))
    return out


def _nd_char_rank(ch):
    if ch is None:
        return (1, 0)
    if ch == "~":
        return (0, 0)
    if ch.isalpha():
        return (2, ord(ch))
    if ch == ".":
        return (3, 0)
    if ch == "+":
        return (4, 0)
    return (5, ord(ch))


def _nd_cmp(a, b):
    for i in range(max(len(a), len(b))):
        ca = a[i] if i < len(a) else None
        cb = b[i] if i < len(b) else None
        c = _cmp(_nd_char_rank(ca), _nd_char_rank(cb))
        if c:
            return c
    return 0


def _crane_part_cmp(a, b):
    ta = _crane_part_tokens(a)
    tb = _crane_part_tokens(b)
    for i in range(max(len(ta), len(tb))):
        nda, da = ta[i] if i < len(ta) else ("", "")
        ndb, db = tb[i] if i < len(tb) else ("", "")
        c = _nd_cmp(nda, ndb)
        if c:
            return c
        c = _cmp(int(da) if da else 0, int(db) if db else 0)
        if c:
            return c
    return 0


def compare_parsed(a, b):
    eco = a[0]
    if eco != b[0]:
        raise ValueError("mixed ecosystems")
    if eco == "plain":
        return _cmp_list(a[1], b[1])
    if eco == "wren":
        c = _cmp_list(a[1], b[1])
        if c:
            return c
        return _wren_pre_cmp(a[2], b[2])
    if eco == "heron":
        c = _cmp(a[1], b[1])
        if c:
            return c
        la, lb = a[2], b[2]
        width = max(len(la), len(lb))
        la = la + [0] * (width - len(la))
        lb = lb + [0] * (width - len(lb))
        c = _cmp_list(la, lb)
        if c:
            return c
        c = _cmp(a[3], b[3])
        if c:
            return c
        return _cmp(a[4], b[4])
    if eco == "crane":
        c = _cmp(a[1], b[1])
        if c:
            return c
        c = _crane_part_cmp(a[2], b[2])
        if c:
            return c
        return _crane_part_cmp(a[3], b[3])
    raise ValueError("unknown ecosystem")


def compare_versions(ecosystem, a_text, b_text):
    a = parse_version(ecosystem, a_text)
    b = parse_version(ecosystem, b_text)
    if a is None or b is None:
        raise ValueError("invalid version")
    return compare_parsed(a, b)


def sort_versions(ecosystem, texts):
    parsed = [(parse_version(ecosystem, t), t) for t in texts]
    parsed.sort(key=cmp_to_key(lambda x, y: compare_parsed(x[0], y[0])))
    return [t for _, t in parsed]
