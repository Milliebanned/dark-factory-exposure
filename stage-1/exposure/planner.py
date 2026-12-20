"""Chooses the day's upgrades.

The rules fix what a plan may contain and that no slot may stay empty while an upgrade
would still close an exposure. Within that the planner ranks each (deployment, package)
by the risk its best upgrade removes:

* the target is the newer release carrying the least known risk, the newest on a tie,
  since later releases are the least likely to be caught by advisories yet to come;
* an advisory that may still be flagged exploited counts for more than its severity;
* an exposure that is overdue, or will be before the deployment's next window, counts
  for more;
* a deployment that waits longer for its next window goes a little earlier;
* a fix in a package that collects many advisories tends not to last, so it counts
  for a little less.

Slots left over once nothing more can be closed move unexposed packages to their newest
release, ahead of advisories yet to come.
"""

from bisect import bisect_right

from .versions import parse

LIKELIHOOD_BOOST = 1.0  # how much a likelihood of 1000 adds to a not yet exploited advisory
OVERDUE_SOON = 2.0
WAIT_OFFSET = 30
HISTORY_DISCOUNT = 0.3


def plan(state, day, slots):
    if slots == 0:
        return []
    due = [d for d in map(state.deployments.get, state.deployment_ids) if day % 7 in d.windows]
    chosen = sorted(_closing(state, due, day))[:slots]
    if len(chosen) < slots:
        chosen += sorted(_ahead(state, due))[: slots - len(chosen)]
    return [
        {"deployment_id": deployment_id, "package": name, "version": text}
        for _rank, deployment_id, name, text in chosen
    ]


def _closing(state, due, day):
    """One ranked row for every upgrade that would close an open exposure."""
    for deployment in due:
        wait = _wait(deployment.windows, day)
        for name in {state.advisories[a].package for a in deployment.exposures}:
            found = _target(state.packages[name], deployment.packages[name])
            if found is None:
                continue
            text, closed, opened = found
            gain = 0.0
            for advisory in closed:
                gain += _value(advisory) * _urgency(deployment.exposures[advisory.id][1], day, wait)
            for advisory in opened:
                gain -= _value(advisory)
            if gain > 0:
                gain /= len(state.packages[name].advisories) ** HISTORY_DISCOUNT
            yield -deployment.criticality * gain * (WAIT_OFFSET + wait), deployment.id, name, text


def _ahead(state, due):
    """Unexposed packages that are behind a release with no known advisory."""
    for deployment in due:
        exposed = {state.advisories[a].package for a in deployment.exposures}
        for name, running in deployment.packages.items():
            if name in exposed:
                continue
            package = state.packages[name]
            keys, spans, _order = _ranking(package)
            newest = len(keys) - 1
            behind = bisect_right(keys, parse(running)) <= newest
            if behind and not any(end > newest for slices in spans.values() for _start, end in slices):
                history = 1.0 + sum(_value(a) for a in package.advisories.values())
                yield -deployment.criticality * history, deployment.id, name, package.releases[-1][1]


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


def _wait(windows, day):
    """Days until the deployment's next window after this one."""
    return min((window - day - 1) % 7 + 1 for window in windows)


def _target(package, running):
    """(version text, closed advisories, opened advisories), or None if nothing closes."""
    if running not in package.targets:
        package.targets[running] = _find_target(package, running)
    return package.targets[running]


def _find_target(package, running):
    version = parse(running)
    current = [a for a in package.advisories.values() if a.contains(version)]
    keys, spans, order = _ranking(package)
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
        key, text = package.releases[index]
        closed = [a for a in current if not a.contains(key)]
        opened = [a for a in package.advisories.values() if a.contains(key) and not a.contains(version)]
        return text, closed, opened
    return None


def _ranking(package):
    """Release keys, each advisory's slices of them, and positions from best to worst."""
    if package.ranking is None:
        keys = [key for key, _text in package.releases]
        spans = {}
        steps = [0.0] * (len(keys) + 1)
        for advisory in package.advisories.values():
            value = _value(advisory)
            spans[advisory.id] = _spans(keys, advisory.bounds)
            for start, end in spans[advisory.id]:
                steps[start] += value
                steps[end] -= value
        total, risk = 0.0, []
        for step in steps[:-1]:
            total += step
            risk.append(round(total, 6))
        order = sorted(range(len(keys)), key=lambda i: (risk[i], -i))
        package.ranking = keys, spans, order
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
