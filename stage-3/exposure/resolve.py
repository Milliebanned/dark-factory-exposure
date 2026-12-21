"""Which sets of upgrades one deployment may make together.

The rule: after all of them, every requirement of an upgraded package holds, and so does
every requirement on an upgraded package. The search starts from the upgrade that is
wanted and only ever adds a package that some requirement forces to move, so it finds a
smallest kind of set if there is any set at all: every allowed set containing the wanted
upgrade contains one the search can reach, and it costs no more slots.
"""

from .catalog import EVERY, bits

PATIENCE = 200  # search steps before working out which releases can be used at all


class _Impatient(Exception):
    pass


class Resolver:
    """One deployment's running releases and the upgrades allowed from them."""

    def __init__(self, catalog, running):
        self.catalog = catalog
        self.now = running  # package -> index of the release it runs
        self.usable = {}  # newer, offered releases that require nothing absent
        self.requirers = {}  # package -> running packages some release of which requires it
        self.near = {}
        for name, index in running.items():
            table = catalog.table(name)
            mask = table.offered & ~((2 << index) - 1)
            for own in range(index, len(table.keys)):
                for needed, _spans in table.lists[own]:
                    if needed not in running:
                        mask &= ~(1 << own)
                    else:
                        found = self.requirers.setdefault(needed, [])
                        if name not in found:
                            found.append(name)
            self.usable[name] = mask

    def neighbours(self, name):
        """The packages whose allowed releases can depend on what `name` moves to."""
        found = self.near.get(name)
        if found is None:
            found = set(self.requirers.get(name, ()))
            table = self.catalog.table(name)
            for own in range(self.now[name], len(table.keys)):
                found.update(needed for needed, _spans in table.lists[own] if needed in self.now)
            self.near[name] = found
        return found

    def alone(self, planned, name, index):
        """Whether one upgrade may be added to the planned ones by itself."""
        for needed, mask in self.catalog.needs(name, index).items():
            running = planned.get(needed, self.now.get(needed))
            if running is None or not mask >> running & 1:
                return False
        for requirer in self.requirers.get(name, ()):
            need = self.catalog.needs(requirer, planned.get(requirer, self.now[requirer])).get(name)
            if need is not None and not need >> index & 1:
                return False
        return True

    def allowed(self, planned, extra):
        """Whether the planned upgrades and these together meet every requirement."""
        chosen = {**planned, **extra}
        for name, index in chosen.items():
            for needed, mask in self.catalog.needs(name, index).items():
                running = chosen.get(needed, self.now.get(needed))
                if running is None or not mask >> running & 1:
                    return False
            for requirer in self.requirers.get(name, ()):
                need = self.catalog.needs(requirer, chosen.get(requirer, self.now[requirer])).get(name)
                if need is not None and not need >> index & 1:
                    return False
        return True

    def together(self, planned, name, targets, bought, budget, order):
        """Upgrades {package: index} to add, moving `name` to one of `targets`, or None.

        `planned` upgrades stay as they are. The set costs at most `budget` slots, where a
        (package, index) in `bought` costs none. `order` sorts a package's releases, the
        most wanted first.
        """
        search = _Search(self, planned, bought, budget, order)
        try:
            return search.start(name, targets, PATIENCE)
        except _Impatient:
            search.allowed = self._viable(planned)
            return search.start(name, targets, None)

    def _viable(self, planned):
        """For each package, the upgrades that every neighbour can still go along with."""
        viable = {name: mask for name, mask in self.usable.items() if name not in planned}
        neighbours = {name: self.neighbours(name) for name in viable}
        waiting = set(viable)
        while waiting:
            name = waiting.pop()
            kept = viable[name]
            for index in bits(viable[name]):
                if not all(self._supported(planned, viable, name, index, other) for other in neighbours[name]):
                    kept &= ~(1 << index)
            if kept != viable[name]:
                viable[name] = kept
                waiting.update(other for other in neighbours[name] if other in viable)
        return viable

    def _supported(self, planned, viable, name, index, other):
        """Whether `other` has a release, moved or not, to go with `name` at `index`."""
        need = self.catalog.needs(name, index).get(other, EVERY)
        accepting = self.catalog.accepting(other, name, index)
        if other in planned:
            return bool(need & accepting & 1 << planned[other])
        if need & accepting & 1 << self.now[other]:
            return True
        return bool(viable[other] & need & accepting)


class _Search:
    def __init__(self, resolver, planned, bought, budget, order):
        self.resolver, self.catalog = resolver, resolver.catalog
        self.planned, self.bought, self.budget, self.order = planned, bought, budget, order
        self.allowed = None
        self.steps = self.limit = 0

    def start(self, name, targets, limit):
        self.steps, self.limit = 0, limit
        mask = targets & self._candidates(name, self.planned)
        for index in self._sorted(name, mask):
            found = self._add(dict(self.planned), {}, name, index, 0)
            if found is not None:
                return found
        return None

    def _price(self, name, index):
        return 0 if (name, index) in self.bought else 1

    def _sorted(self, name, mask):
        return sorted(bits(mask), key=lambda index: (self._price(name, index), self.order(name, index)))

    def _candidates(self, name, chosen):
        """The releases `name` may still move to, given what is chosen."""
        mask = (self.resolver.usable if self.allowed is None else self.allowed).get(name, 0)
        for other, index in chosen.items():
            need = self.catalog.needs(other, index).get(name)
            if need is not None:
                mask &= need
            mask &= self.catalog.accepting(name, other, index)
            if not mask:
                break
        return mask

    def _forced(self, chosen):
        """Packages not chosen that some requirement, as things stand, obliges to move."""
        forced = set()
        now = self.resolver.now
        for name, index in chosen.items():
            for needed, mask in self.catalog.needs(name, index).items():
                if needed not in chosen and not mask >> now[needed] & 1:
                    forced.add(needed)
            for requirer in self.resolver.requirers.get(name, ()):
                if requirer not in chosen:
                    need = self.catalog.needs(requirer, now[requirer]).get(name)
                    if need is not None and not need >> index & 1:
                        forced.add(requirer)
        return forced

    def _add(self, chosen, added, name, index, spent):
        """Choose one more release and whatever it forces; None if nothing completes it."""
        self.steps += 1
        if self.limit is not None and self.steps > self.limit:
            raise _Impatient()
        spent += self._price(name, index)
        if spent > self.budget:
            return None
        chosen[name] = added[name] = index
        best, least = None, spent
        for needed in self._forced(chosen):
            mask = self._candidates(needed, chosen)
            if not mask:
                best = False
                break
            if all(self._price(needed, choice) for choice in bits(mask)):
                least += 1
            count = bin(mask).count("1")
            if best is None or (count, needed) < best[:2]:
                best = count, needed, mask
        found = None
        if best is None:
            found = dict(added)
        elif best and least <= self.budget:
            _count, needed, mask = best
            for choice in self._sorted(needed, mask):
                found = self._add(chosen, added, needed, choice, spent)
                if found is not None:
                    break
        del chosen[name], added[name]
        return found
