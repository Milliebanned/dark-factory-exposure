"""Chooses the day's upgrades.

The rules fix what a plan may contain and that no slot may stay empty while an upgrade
would still close an exposure. Upgrades of one `wren`, `heron` or `crane` package to one
version share a slot, so the unit that is ranked and bought is:

* for `plain`, one upgrade of one deployment;
* elsewhere, one (package, version) together with every deployment it helps.

Units are bought highest first by the risk they remove:

* the target of an upgrade is the newer release carrying the least known risk, the newest
  on a tie, since later releases are the least likely to be caught by advisories yet to
  come;
* an advisory that may still be flagged exploited counts for more than its severity;
* an exposure that is overdue, or will be before the deployment can next be upgraded,
  counts for more;
* a deployment that waits longer for that next chance goes a little earlier;
* a fix in a package that collects many advisories tends not to last, so it counts for a
  little less.

Slots left over once nothing more can be closed move unexposed packages to the newest
release with no known advisory, and deployments ride a bought slot at no cost.
"""

import heapq
from bisect import bisect_right
from collections import Counter

from .packages import split
from .versions import parse

LIKELIHOOD_BOOST = 1.0  # how much a likelihood of 1000 adds to a not yet exploited advisory
OVERDUE_SOON = 2.0
WAIT_OFFSET = 30
HISTORY_DISCOUNT = 0.3
MAX_TARGETS = 8  # versions weighed at once for one package
LONGEST_WAIT = 60

CLOSING, AHEAD = 0, 1  # units that close something are all bought before any other


def plan(state, day, slots):
    if slots == 0:
        return []
    due = [
        d
        for d in map(state.deployments.get, state.deployment_ids)
        if day % 7 in d.windows and not d.frozen(day)
    ]
    units, groups = [], {}
    for deployment in due:
        wait = _wait(deployment, day)
        for name, running in deployment.packages.items():
            package = state.packages[name]
            ecosystem = split(name)[0]
            member = _Member(deployment, package, parse(ecosystem, running), wait, day)
            if ecosystem != "plain":
                groups.setdefault(name, {})[deployment.id] = member
                continue
            unit = _single(member, name)
            if unit is not None:
                units.append(unit)
    for name, members in groups.items():
        _offer(units, state.packages[name], name, members)

    heapq.heapify(units)
    chosen, bought = [], []
    while units and slots:
        _tier, _value_, name, deployment_id, text, takers = heapq.heappop(units)
        slots -= 1
        if takers is None:
            chosen.append((deployment_id, name, text))
            continue
        members = groups[name]
        for taker in takers:
            del members[taker]
            chosen.append((taker, name, text))
        bought.append((name, text))
        found = []
        _offer(found, state.packages[name], name, members)
        for unit in found:
            heapq.heappush(units, unit)

    for name, text in bought:  # riding a slot already bought costs nothing
        members = groups[name]
        target = parse(split(name)[0], text)
        for deployment_id, member in list(members.items()):
            if member.current >= target:
                continue
            gain = member.gain(target)
            if (gain is not None and gain > 0) or (member.best() is None and member.safe(target)):
                chosen.append((deployment_id, name, text))
                del members[deployment_id]

    listed = []
    for deployment_id, name, text in chosen:
        ecosystem, plain_name = split(name)
        listed.append(
            {"deployment_id": deployment_id, "ecosystem": ecosystem, "package": plain_name, "version": text}
        )
    return listed


def _single(member, name):
    """The unit for one `plain` upgrade, if there is one worth ranking."""
    deployment = member.deployment
    target = member.best()
    if target is not None:
        key, text = target
        return CLOSING, -member.gain(key), name, deployment.id, text, None
    clean = member.clean()
    if clean is not None:
        return AHEAD, -member.stake(), name, deployment.id, clean[1], None
    return None


def _offer(units, package, name, members):
    """Add the best unit these remaining deployments of one package can share, if any."""
    wanted = Counter(member.best() for member in members.values())
    wanted.update(member.clean() for member in members.values() if member.best() is None)
    del wanted[None]
    if not wanted:
        return
    offers = []
    for (target, text), _count in wanted.most_common(MAX_TARGETS):
        offers.append((*_unit_for(members, target), text))
    tier, value, takers, text = min(offers, key=lambda offer: (offer[0], offer[1], offer[3]))
    if takers:
        units.append((tier, value, name, "", text, takers))


def _unit_for(members, target):
    """(tier, negated value, deployments) for moving every deployment it helps to target."""
    closing, losing, ahead = {}, {}, {}
    for deployment_id, member in members.items():
        if member.current >= target:
            continue
        gain = member.gain(target)
        if gain is None:
            if member.best() is None and member.safe(target):
                ahead[deployment_id] = member.stake()
        elif gain > 0:
            closing[deployment_id] = gain
        else:
            losing[deployment_id] = gain
    if closing or losing:
        taken = closing or losing
        return CLOSING, -sum(taken.values()), [*taken, *ahead]
    return AHEAD, -sum(ahead.values()), list(ahead)


class _Member:
    """One deployment's copy of one package, as this plan sees it."""

    def __init__(self, deployment, package, current, wait, day):
        self.deployment = deployment
        self.package = package
        self.current = current
        self.wait = wait
        self.day = day
        self.gains = {}

    def best(self):
        """(key, text) of the release to move to in order to close something, or None."""
        if self.current not in self.package.targets:
            self.package.targets[self.current] = _find_target(self.package, self.current)
        return self.package.targets[self.current]

    def clean(self):
        """(key, text) of the newest release with no known advisory, if newer than this."""
        newest = _ranking(self.package)[2]
        return newest if newest is not None and newest[0] > self.current else None

    def safe(self, target):
        """Whether moving to target opens nothing."""
        return not _move(self.package, self.current, target)[1]

    def stake(self):
        """How much is at risk from advisories yet to come."""
        history = 1.0 + sum(_value(a) for a in self.package.advisories.values())
        return self.deployment.criticality * history

    def gain(self, target):
        """The ranking value of closing something by moving to target; None closes nothing."""
        if target not in self.gains:
            self.gains[target] = self._gain(target)
        return self.gains[target]

    def _gain(self, target):
        closed, opened = _move(self.package, self.current, target)
        if not closed:
            return None
        gain = -sum(_value(a) for a in opened)
        for advisory in closed:
            gain += _value(advisory) * _urgency(self.deployment.exposures[advisory.id][1], self.day, self.wait)
        if gain > 0:
            gain /= len(self.package.advisories) ** HISTORY_DISCOUNT
        return self.deployment.criticality * gain * (WAIT_OFFSET + self.wait)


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


def _hits(package, version):
    """The advisories whose ranges contain this version."""
    found = package.hits.get(version)
    if found is None:
        found = package.hits[version] = [a for a in package.advisories.values() if a.contains(version)]
    return found


def _move(package, current, target):
    """(advisories closed, advisories opened) by going from one version to another."""
    before, after = _hits(package, current), _hits(package, target)
    return [a for a in before if a not in after], [a for a in after if a not in before]


def _find_target(package, version):
    current = _hits(package, version)
    keys, spans, _clean, order, texts = _ranking(package)
    newer = bisect_right(keys, version)
    if not current or newer == len(keys):
        return None
    # A release closes something unless it lies inside every current advisory.
    stuck = spans[current[0].id]
    for advisory in current[1:]:
        stuck = _overlap(stuck, spans[advisory.id])
    for index in order:
        if index < newer or any(start <= index < end for start, end in stuck):
            continue
        return keys[index], texts[index]
    return None


def _ranking(package):
    """Over the releases that are not yanked: their keys, each advisory's slices of them,
    the newest one with no known advisory, positions from best to worst, and their texts."""
    if package.ranking is None:
        available = [(key, text) for key, text in package.releases if key not in package.yanked]
        keys = [key for key, _text in available]
        texts = [text for _key, text in available]
        spans = {}
        steps = [0.0] * (len(keys) + 1)
        covered = [0] * (len(keys) + 1)
        for advisory in package.advisories.values():
            value = _value(advisory)
            spans[advisory.id] = _spans(keys, advisory.bounds)
            for start, end in spans[advisory.id]:
                steps[start] += value
                steps[end] -= value
                covered[start] += 1
                covered[end] -= 1
        total, count, risk, clean = 0.0, 0, [], None
        for index in range(len(keys)):
            total += steps[index]
            count += covered[index]
            risk.append(round(total, 6))
            if count == 0:
                clean = available[index]
        order = sorted(range(len(keys)), key=lambda i: (risk[i], -i))
        package.ranking = keys, spans, clean, order, texts
    return package.ranking


def _overlap(left, right):
    return [
        (max(a, c), min(b, d))
        for a, b in left
        for c, d in right
        if max(a, c) < min(b, d)
    ]


def _spans(keys, bounds):
    """The advisory's ranges as merged, non-overlapping slices of the release list."""
    spans = []
    for introduced, fixed in bounds:
        start = 0 if introduced is None else _first_at_least(keys, introduced)
        end = len(keys) if fixed is None else _first_at_least(keys, fixed)
        if start < end:
            spans.append((start, end))
    spans.sort()
    merged = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _first_at_least(keys, version):
    index = bisect_right(keys, version)
    return index - 1 if index and keys[index - 1] == version else index
