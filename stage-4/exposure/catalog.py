"""Every package's releases in version order, with sets of them held as bit masks.

Bit i of a mask stands for the i-th release. Requirements between packages then become
masks too, and whether a set of upgrades is allowed is a few bit operations. The tables
are built as the planner asks for them and dropped when a release or a yank changes them.
"""

from bisect import bisect_left

from .versions import parse

EVERY = -1  # a mask with every bit set


class Table:
    def __init__(self, package):
        self.keys = [key for key, _text in package.releases]
        self.texts = [text for _key, text in package.releases]
        self.offered = 0  # releases that have not been yanked
        for index, key in enumerate(self.keys):
            if key not in package.yanked:
                self.offered |= 1 << index
        self.lists = [package.requires.get(key, ()) for key in self.keys]
        self.needs = [None] * len(self.keys)

    def index_of(self, key):
        return bisect_left(self.keys, key)

    def within(self, spans):
        """The releases inside any of these ranges."""
        mask = 0
        for introduced, fixed in spans:
            low = 0 if introduced is None else bisect_left(self.keys, introduced)
            high = len(self.keys) if fixed is None else bisect_left(self.keys, fixed)
            mask |= (1 << high) - (1 << low) if high > low else 0
        return mask


class Catalog:
    def __init__(self, state):
        self.state = state
        self.tables = {}
        self.accepted = {}  # (package, required) -> {release index of required: mask of package's}

    def table(self, name):
        found = self.tables.get(name)
        if found is None:
            found = self.tables[name] = Table(self.state.package(name))
        return found

    def needs(self, name, index):
        """{required package: mask of its releases that will do} for one release."""
        table = self.tables.get(name) or self.table(name)
        found = table.needs[index]
        if found is None:
            found = table.needs[index] = {
                needed: self.table(needed).within(spans) for needed, spans in table.lists[index]
            }
        return found

    def accepting(self, name, other, index):
        """The releases of `name` that accept release `index` of `other`."""
        cache = self.accepted.get((name, other))
        if cache is None:
            cache = self.accepted[name, other] = {}
        found = cache.get(index)
        if found is None:
            found = EVERY
            for own in range(len(self.table(name).keys)):
                need = self.needs(name, own).get(other)
                if need is not None and not need >> index & 1:
                    found &= ~(1 << own)
            cache[index] = found
        return found


def catalog_of(state):
    if state.catalog is None:
        state.catalog = Catalog(state)
    return state.catalog


def index_of(catalog, name, text):
    """The index of the release a deployment runs, however the scan wrote it."""
    ecosystem = name.partition(":")[0] if ":" in name else "plain"
    return catalog.table(name).index_of(parse(ecosystem, text))


def bits(mask):
    """The indices of the set bits, newest release first."""
    while mask:
        top = mask.bit_length() - 1
        yield top
        mask ^= 1 << top
