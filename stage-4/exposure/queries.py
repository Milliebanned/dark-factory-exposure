"""The read operations."""

import bisect

from . import history, packages, topology, views
from .risk import weight_on
from .state import accepted_until


def deployment(state, deployment_id, as_of=None):
    found = state.deployments[deployment_id] if as_of is None else history.at(state, deployment_id, as_of)
    return {"deployment": views.deployment(found)}


def advisory(state, advisory_id):
    return {"advisory": views.advisory(state.advisories[advisory_id])}


def exposures(state, team_id, deployment_id, ecosystem, limit, after, as_of=None):
    """Exposures open now, or at the end of `as_of`, in deployment then advisory order.

    team_id None means every team's.
    """
    if deployment_id is not None:
        ids = [deployment_id]
    else:
        ids = state.deployment_ids
    day = state.day if as_of is None else as_of
    after_deployment, after_advisory = after if after else ("", "")
    listed, has_more = [], False
    for index in range(bisect.bisect_left(ids, after_deployment), len(ids)):
        found = state.deployments[ids[index]]
        if team_id is not None and found.team_id != team_id:
            continue
        if as_of is not None:
            found = history.at(state, found.id, as_of)
        advisory_ids = _ordered(state, found, ecosystem)
        start = 0
        if found.id == after_deployment:
            start = bisect.bisect_right(advisory_ids, after_advisory)
        for position in range(start, len(advisory_ids)):
            if len(listed) == limit:
                has_more = True
                break
            listed.append(_exposure(state, found, advisory_ids[position], day))
        if has_more:
            break
    return {"exposures": listed, "has_more": has_more}


def _ordered(state, found, ecosystem):
    """A deployment's exposed advisory ids in order, of one ecosystem or of all (None)."""
    ordered = found.listing.get(ecosystem)
    if ordered is None:
        if ecosystem is None:
            ordered = sorted(found.exposures)
        else:
            ordered = [a for a in _ordered(state, found, None) if state.advisories[a].ecosystem == ecosystem]
        found.listing[ecosystem] = ordered
    return ordered


def _exposure(state, found, advisory_id, day):
    advisory = state.advisories[advisory_id]
    opened_day, fix_by = found.exposures[advisory_id]
    accepted = accepted_until(found, advisory_id, day)
    return {
        "deployment_id": found.id,
        "advisory_id": advisory_id,
        **packages.fields(advisory.package),
        "version": found.packages[advisory.package],
        "via": topology.via(state, found)[advisory.package],
        "opened_day": opened_day,
        "fix_by": fix_by,
        "exploited": _exploited(advisory, day),
        "overdue": day > fix_by and accepted is None,
        "accepted_until": accepted,
    }


def _exploited(advisory, day):
    return advisory.exploited_day is not None and advisory.exploited_day <= day


def summary(state, as_of=None):
    day = state.day if as_of is None else as_of
    open_exposures = overdue = exploited = risk = 0
    for found in state.deployments.values():
        if as_of is None and not found.accepts:
            cached = found.summary
            if cached is None or day > cached[4]:
                cached = found.summary = _totals(state, found, day)
        elif as_of is None:
            cached = _totals(state, found, day)
        else:
            cached = _totals(state, history.at(state, found.id, as_of), day)
        open_exposures += cached[0]
        overdue += cached[1]
        exploited += cached[2]
        risk += cached[3]
    return {
        "day": day,
        "open_exposures": open_exposures,
        "overdue": overdue,
        "exploited_open": exploited,
        "risk": risk,
    }


def _totals(state, found, day):
    """One deployment's totals and the last day they stay true without a write."""
    overdue = exploited = risk = 0
    good_until = float("inf")
    for advisory_id, (_opened, fix_by) in found.exposures.items():
        advisory = state.advisories[advisory_id]
        accepted = accepted_until(found, advisory_id, day) is not None
        if day > fix_by and not accepted:
            overdue += 1
        elif not accepted:
            good_until = min(good_until, fix_by)
        if _exploited(advisory, day):
            exploited += 1
        risk += weight_on(found.criticality, advisory.severity_on(day), advisory.exploited_day, fix_by, day, accepted)
    return len(found.exposures), overdue, exploited, risk, good_until
