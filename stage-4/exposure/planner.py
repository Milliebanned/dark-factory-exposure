"""Chooses the day's upgrades.

The rules fix what a plan may contain: per deployment a set of upgrades that go together
(see resolve), at most `slots` slots in all, and no slot left empty while some allowed set
would still close an exposure. Upgrades of one `wren`, `heron` or `crane` package to one
version share a slot; an upgrade of a `plain` package takes its own.

The plan is built in three steps.

1. Options are bought, best first, by the risk they remove for each slot they cost. An
   option is one upgrade, or the smallest set of upgrades that makes one allowed. The target
   of an upgrade is the newer release carrying the least known risk, the newest on a tie.
   An advisory that may still be flagged exploited counts for more than its severity; an
   exposure that is overdue, or will be before the deployment can next be upgraded, counts
   for more; a deployment that waits longer for its next chance goes a little earlier; a fix
   in a package that collects many advisories tends not to last, so it counts for a little
   less.
2. While slots remain, every deployment is searched exactly for any allowed set that closes
   an exposure and fits what is left, whatever it opens, until none does (rule 4).
3. Slots left after that move unexposed packages to the newest release with no known
   advisory, but only packages some advisory has already covered; the rest stay on the
   release they run, which is the starting policy's choice and keeps a quarter from losing
   to a fresh advisory on the newest release. Deployments ride a slot already bought at
   no cost.
"""

import heapq
from itertools import count

from . import starting
from .catalog import bits, catalog_of, index_of
from .packages import split
from .resolve import Resolver

LIKELIHOOD_BOOST = 1.0  # how much a likelihood of 1000 adds to a not yet exploited advisory
OVERDUE_SOON = 2.0
WAIT_OFFSET = 30
HISTORY_DISCOUNT = 0.3
LONGEST_WAIT = 60
SMALL_FLEET = 59  # a fleet this small gets the starting policy, see plan()
AHEAD_HISTORY = 1  # a package moves ahead only after an advisory has covered some release of it

CLOSING, AHEAD = 0, 1  # options that close something are all bought before any other


def plan(state, day, slots):
    """The day's upgrades.

    On a fleet of SMALL_FLEET deployments or fewer the plan is the starting policy's: with
    slots to spare for nearly every exposure the order of buying hardly matters, what is
    left is a bet on which release the next advisory will cover, and a plan that differs
    from the starting policy loses that bet on about one quarter in ten at 20 deployments and
    on a few in a hundred up to 50, without winning it by enough on the others. Larger fleets
    get the planner below.
    """
    if slots == 0:
        return []
    if len(state.deployments) <= SMALL_FLEET:
        try:
            return starting.plan(state, day, slots)
        except starting.TooLong:
            pass  # a search that long: the planner below is bounded
    return _Plan(state, day, slots).run()


class _Info:
    """What the planner needs to know about one package, once per plan."""

    def __init__(self, plan, name):
        self.package = plan.state.packages[name]
        self.table = plan.catalog.table(name)
        self.plain = split(name)[0] == "plain"
        self.spans = {}  # advisory id -> mask of the releases it covers
        self.hits = {}  # release index -> advisories covering it
        self.risks = {}
        self.closing = {}
        self.moves = {}
        self.clean = None  # the newest release no advisory covers, as an index
        for index in range(len(self.table.keys) - 1, -1, -1):
            if self.table.offered >> index & 1 and not self.hit(index):
                self.clean = index
                break
        self.discount = max(1, len(self.package.advisories)) ** HISTORY_DISCOUNT

    def hit(self, index):
        found = self.hits.get(index)
        if found is None:
            key = self.table.keys[index]
            found = self.hits[index] = tuple(a for a in self.package.advisories.values() if a.contains(key))
        return found

    def rank(self, index):
        """Smaller is better: known risk, then the newest."""
        risk = self.risks.get(index)
        if risk is None:
            risk = self.risks[index] = round(sum(_value(a) for a in self.hit(index)), 6)
        return risk, -index

    def closing_from(self, current):
        """The offered newer releases that close something for a deployment running `current`."""
        found = self.closing.get(current)
        if found is None:
            inside = -1
            for advisory in self.hit(current):
                if advisory.id not in self.spans:
                    self.spans[advisory.id] = self.table.within(advisory.bounds)
                inside &= self.spans[advisory.id]
            found = self.closing[current] = (
                0 if not self.hit(current) else self.table.offered & ~((2 << current) - 1) & ~inside
            )
        return found

    def ranked(self, current):
        found = self.moves.get(current)
        if found is None:
            found = self.moves[current] = sorted(bits(self.closing_from(current)), key=self.rank)
        return found

    def move(self, current, target):
        """(advisories closed, advisories opened) by going from one release to another."""
        before, after = self.hit(current), self.hit(target)
        return [a for a in before if a not in after], [a for a in after if a not in before]


class _Dep:
    """One deployment's part in a plan."""

    def __init__(self, plan, deployment):
        self.plan = plan
        self.found = deployment
        self.id = deployment.id
        catalog = plan.catalog
        self.running = {name: index_of(catalog, name, text) for name, text in deployment.packages.items()}
        self.planned = {}
        self.wait = _wait(deployment, plan.day)
        self.resolver = None
        self.stamp = {}

    def resolve(self):
        if self.resolver is None:
            self.resolver = Resolver(self.plan.catalog, self.running)
        return self.resolver

    def alone(self, name, index):
        if not self.plan.linked:
            return True
        return self.resolve().alone(self.planned, name, index)

    def neighbours(self, name):
        return self.resolve().neighbours(name) if self.plan.linked else ()

    def bundle(self, name, targets, budget):
        """Upgrades {package: index} that make a move of `name` to one of `targets` allowed."""
        if not self.plan.linked:
            return {name: bits_first(targets)}
        order = lambda other, index: self.plan.info(other).rank(index)  # noqa: E731
        return self.resolve().together(self.planned, name, targets, self.plan.bought, budget, order)

    def gain(self, name, current, target):
        """The ranking value of moving one package; negative when it opens more than it closes."""
        info = self.plan.info(name)
        closed, opened = info.move(current, target)
        gain = -sum(_value(a) for a in opened)
        for advisory in closed:
            if advisory.id in self.found.exposures:  # not one accepted for the day
                gain += _value(advisory) * _urgency(self.found.exposures[advisory.id][1], self.plan.day, self.wait)
        if gain > 0:
            gain /= info.discount
        return self.found.criticality * gain * (WAIT_OFFSET + self.wait)

    def stake(self, name):
        """How much is at risk from advisories yet to come."""
        history = 1.0 + sum(_value(a) for a in self.plan.info(name).package.advisories.values())
        return self.found.criticality * history


def bits_first(mask):
    return next(bits(mask))


class _Plan:
    def __init__(self, state, day, slots):
        self.state, self.day, self.remaining = state, day, slots
        self.catalog = catalog_of(state)
        self.linked = any(package.requires for package in state.packages.values())
        self.infos = {}
        self.bought = set()  # (package, index) of the shared slots taken
        self.deps = [
            _Dep(self, d)
            for d in map(state.deployments.get, state.deployment_ids)
            if day % 7 in d.windows and not d.frozen(day)
        ]
        self.ticket = count()
        self.groups = {}  # (package, index) -> {deployment id: gain} of single upgrades sharing a slot
        self.in_groups = {}  # package -> its keys in groups
        self.heap = []

    def info(self, name):
        found = self.infos.get(name)
        if found is None:
            found = self.infos[name] = _Info(self, name)
        return found

    # -- steps ------------------------------------------------------------

    def run(self):
        self._buy(CLOSING)
        self._exhaust()
        self._buy(AHEAD)
        self._ride()
        listed = []
        for dep in self.deps:
            for name, index in dep.planned.items():
                ecosystem, plain_name = split(name)
                text = self.catalog.table(name).texts[index]
                listed.append({"deployment_id": dep.id, "ecosystem": ecosystem, "package": plain_name, "version": text})
        return listed

    def _buy(self, tier):
        """Buy options of one tier, best first, until the slots or the options run out."""
        self.heap, self.groups, self.in_groups = [], {}, {}
        if self.remaining <= 0:
            return
        by_id = {dep.id: dep for dep in self.deps}
        for dep in self.deps:
            for name in dep.running:
                self._offer(tier, dep, name)
        for key in list(self.groups):
            self._push_group(tier, key)
        while self.heap and self.remaining > 0:
            _tier, _score, _ticket, kind, payload, stamp = heapq.heappop(self.heap)
            if kind == "group":
                key = payload
                members = self.groups.get(key)
                if members is None or stamp != self._sum(members):
                    continue
                if self._price(*key) > self.remaining:
                    continue
                for dep_id in list(members):
                    self._take(tier, by_id[dep_id], {key[0]: key[1]})
                self.groups.pop(key, None)
                continue
            dep, name, upgrades = payload
            if dep.stamp.get(name) != stamp or any(other in dep.planned for other in upgrades):
                continue
            if self.linked and not dep.resolve().allowed(dep.planned, upgrades):
                continue
            if self._cost(upgrades) > self.remaining:
                continue
            self._take(tier, dep, upgrades)

    def _sum(self, members):
        return round(sum(members.values()), 6)

    def _offer(self, tier, dep, name):
        """Put the options of one deployment's package into the heap or its group."""
        dep.stamp[name] = next(self.ticket)
        if name in dep.planned:
            return
        current = dep.running[name]
        info = self.info(name)
        if tier == CLOSING:
            options = self._closing_options(dep, name, info, current)
        else:
            options = self._ahead_options(dep, name, info, current)
        for upgrades in options:
            value = sum(dep.gain(other, dep.running[other], index) for other, index in upgrades.items())
            if tier == AHEAD:
                value = dep.stake(name)
            cost = self._cost(upgrades)
            if len(upgrades) == 1 and not info.plain and not self.linked_with(dep, name):
                key = name, upgrades[name]
                self.groups.setdefault(key, {})[dep.id] = value
                self.in_groups.setdefault(name, set()).add(key)
                continue
            if cost == 0:
                score = float("-inf")
            else:
                score = -value / cost
            heapq.heappush(self.heap, (tier, score, next(self.ticket), "one", (dep, name, upgrades), dep.stamp[name]))

    def linked_with(self, dep, name):
        """Whether this package's upgrades can be tied to others on its deployment."""
        return self.linked and bool(dep.neighbours(name))

    def _push_group(self, tier, key):
        members = self.groups[key]
        total = self._sum(members)
        cost = self._price(*key)
        score = float("-inf") if cost == 0 else -total / cost
        heapq.heappush(self.heap, (tier, score, next(self.ticket), "group", key, total))

    def _closing_options(self, dep, name, info, current):
        ranked = info.ranked(current)
        if not ranked:
            return []
        options = []
        single = next((index for index in ranked if dep.alone(name, index)), None)
        if single is not None:
            options.append({name: single})
        best = info.rank(ranked[0])[0]
        if single is None:
            top = sum(1 << index for index in ranked if info.rank(index)[0] == best)
            for targets in (top, info.closing_from(current)):
                found = dep.bundle(name, targets, self.remaining)
                if found:
                    if found not in options:
                        options.append(found)
                    break
        return options

    def _ahead_options(self, dep, name, info, current):
        if info.hit(current) or info.clean is None or info.clean <= current:
            return []
        if len(info.package.advisories) < AHEAD_HISTORY:
            return []
        if not dep.alone(name, info.clean):
            return []
        return [{name: info.clean}]

    def _price(self, name, index):
        if not self.info(name).plain and (name, index) in self.bought:
            return 0
        return 1

    def _cost(self, upgrades):
        return sum(self._price(name, index) for name, index in upgrades.items())

    def _take(self, tier, dep, upgrades):
        """Add upgrades to the plan and offer again what they may have changed."""
        self.remaining -= self._cost(upgrades)
        touched = set()
        for name, index in upgrades.items():
            if not self.info(name).plain:
                self.bought.add((name, index))
            dep.planned[name] = index
            dep.stamp[name] = next(self.ticket)
            self._leave(dep, name)
            touched.update(dep.neighbours(name))
        changed = set(upgrades)
        for name in touched:
            if name not in dep.planned:
                self._leave(dep, name)
                self._offer(tier, dep, name)
                changed.add(name)
        for name in changed:
            for key in list(self.in_groups.get(name, ())):
                if key in self.groups:
                    self._push_group(tier, key)

    def _leave(self, dep, name):
        """Take a deployment out of the shared-slot groups of one package."""
        for key in list(self.in_groups.get(name, ())):
            members = self.groups.get(key)
            if members is not None:
                members.pop(dep.id, None)
                if not members:
                    del self.groups[key]
                    self.in_groups[name].discard(key)

    def _exhaust(self):
        """Rule 4: while slots remain, add any allowed set that closes an exposure."""
        changed = True
        while changed and self.remaining > 0:
            changed = False
            for dep in self.deps:
                for name in dep.running:
                    if self.remaining <= 0:
                        return
                    if name in dep.planned:
                        continue
                    found = self._any_set(dep, name)
                    if found:
                        self._apply(dep, found)
                        changed = True

    def _any_set(self, dep, name):
        info = self.info(name)
        current = dep.running[name]
        closing = info.closing_from(current)
        if not closing:
            return None
        singles = [index for index in info.ranked(current) if dep.alone(name, index)]
        if singles:
            index = min(singles, key=lambda i: (self._price(name, i), info.rank(i)))
            if self._price(name, index) <= self.remaining:
                return {name: index}
            return None
        return dep.bundle(name, closing, self.remaining)

    def _apply(self, dep, upgrades):
        self.remaining -= self._cost(upgrades)
        for name, index in upgrades.items():
            if not self.info(name).plain:
                self.bought.add((name, index))
            dep.planned[name] = index

    def _ride(self):
        """Deployments take a shared slot that is already bought, at no cost."""
        for name, index in sorted(self.bought):
            for dep in self.deps:
                current = dep.running.get(name)
                if current is None or name in dep.planned or current >= index:
                    continue
                if not (self.catalog.table(name).offered >> index & 1) or not dep.alone(name, index):
                    continue
                info = self.info(name)
                closed, opened = info.move(current, index)
                gain = dep.gain(name, current, index) if closed else None
                if (gain is not None and gain > 0) or (not info.hit(current) and not opened):
                    dep.planned[name] = index


def _value(advisory):
    if advisory.exploited_day is not None:
        return advisory.severity * 10.0
    return advisory.severity * (1.0 + LIKELIHOOD_BOOST * advisory.likelihood / 1000.0)


def _urgency(fix_by, day, wait):
    if day > fix_by:
        return 5.0
    if day + wait > fix_by:
        return 1.0 + OVERDUE_SOON
    return 1.0


def _wait(deployment, day):
    """Days until the next day this deployment may be upgraded again."""
    for later in range(day + 1, day + LONGEST_WAIT):
        if later % 7 in deployment.windows and not deployment.frozen(later):
            return later - day
    return LONGEST_WAIT
