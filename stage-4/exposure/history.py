"""Each deployment as it stood at the end of every day on which it changed.

One entry per (deployment, day) holds the whole of it: criticality, windows, the day of its
latest scan, what it ran and which exposures were open. A later request of the same day
replaces the entry, so it always shows the day's end. Packages and advisory ids are stored
once, in a numbered table, and entries hold the numbers.
"""

import bisect

from .risk import fix_by
from .state import Deployment


def extend(state, records, day):
    """`records` plus the entries for every deployment they change, at the end of `day`."""
    changed, exposed = {}, {}
    for kind, key, value in records:
        if kind == "deployment":
            changed[key] = value
        elif kind == "exposure":
            deployment_id, advisory_id = key.split("/")
            exposed.setdefault(deployment_id, {})[advisory_id] = value
    numbers = _Numbers(state)
    entries = []
    for deployment_id in sorted({*changed, *exposed}):
        current = state.deployments.get(deployment_id)
        value = changed.get(deployment_id)
        if value is None:
            value = {
                "criticality": current.criticality,
                "windows": current.windows,
                "packages": current.packages,
                "last_scan_day": current.last_scan_day,
            }
        opened = {a: entry[0] for a, entry in current.exposures.items()} if current else {}
        for advisory_id, exposure in exposed.get(deployment_id, {}).items():
            if exposure is None:
                opened.pop(advisory_id, None)
            else:
                opened[advisory_id] = exposure["opened_day"]
        entry = [
            value["criticality"],
            value["windows"],
            value["last_scan_day"],
            [numbers.of((name, text)) for name, text in value["packages"].items()],
            [part for advisory_id, since in opened.items() for part in (numbers.of((advisory_id,)), since)],
        ]
        entries.append(("history", f"{deployment_id}/{day}", entry))
    return [*records, *numbers.added, *entries]


def seal(state):
    """Records that start the history of a fleet taken over without one, at its latest day.

    Nothing before that day can be read.
    """
    everything = [
        (
            "deployment",
            found.id,
            {
                "team_id": found.team_id,
                "criticality": found.criticality,
                "windows": found.windows,
                "packages": found.packages,
                "last_scan_day": found.last_scan_day,
            },
        )
        for found in state.deployments.values()
    ]
    made = extend(state, everything, state.day)
    return [*made[len(everything) :], ("meta", "floor", state.day)]


def at(state, deployment_id, day):
    """A deployment as it stood at the end of `day`."""
    current = state.deployments[deployment_id]
    days, entries = current.history
    criticality, windows, last_scan_day, items, exposures = entries[bisect.bisect_right(days, day) - 1]
    found = Deployment(deployment_id)
    found.team_id = current.team_id
    found.accepts = current.accepts
    found.criticality, found.windows, found.last_scan_day = criticality, windows, last_scan_day
    found.packages = dict(state.names[number] for number in items)
    for position in range(0, len(exposures), 2):
        advisory_id = state.names[exposures[position]][0]
        opened = exposures[position + 1]
        found.exposures[advisory_id] = (opened, fix_by(state.advisories[advisory_id].severity_on(day), opened))
    return found


class _Numbers:
    """The numbered table, with the rows these records add to it."""

    def __init__(self, state):
        self.state, self.fresh, self.added = state, {}, []

    def of(self, value):
        number = self.state.numbers.get(value)
        if number is None:
            number = self.fresh.get(value)
        if number is None:
            number = self.fresh[value] = len(self.state.names) + len(self.fresh)
            self.added.append(("name", str(number), list(value)))
        return number
