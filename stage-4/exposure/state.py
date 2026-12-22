"""The in-memory picture of the fleet, built only from stored records.

A record is (kind, key, value). `apply` is the single way the picture changes, so what
is in memory after a write is what a restart or an import rebuilds. A value of None
removes the record (only exposures are ever removed).
"""

import bisect
from contextlib import contextmanager

from . import packages, versions
from .risk import fix_by

# Load order: a record may refer to records of an earlier kind.
KINDS = (
    "meta",
    "team",
    "token",
    "deployment",
    "freeze",
    "release",
    "yank",
    "advisory",
    "exposure",
    "plan",
    "name",
    "history",
    "mark",
    "ev",
)


class Deployment:
    def __init__(self, deployment_id):
        self.id = deployment_id
        self.team_id = None
        self.criticality = 0
        self.windows = []
        self.packages = {}  # package -> version text
        self.last_scan_day = None
        self.exposures = {}  # advisory_id -> (opened_day, fix_by)
        self.freezes = set()  # (first day, last day)
        self.summary = None  # cached totals, see queries.summary
        self.listing = {}  # cached sorted advisory ids by ecosystem, see queries.exposures
        self.via = None  # cached top-level packages, see topology.via
        self.history = ([], [])  # (days, entries), see history
        self.accepts = {}
        self.numbered = None  # (packages, their numbers), see State._numbered

    def frozen(self, day):
        return any(first <= day <= last for first, last in self.freezes)


class Advisory:
    def __init__(self, advisory_id, value):
        self.id = advisory_id
        self.package = value["package"]
        self.ecosystem = packages.split(self.package)[0]
        self.ranges = value["ranges"]
        self.bounds = versions.intervals(self.ecosystem, value["ranges"])
        self.severity = value["severity"]
        self.likelihood = value["likelihood"]
        self.published_day = value["published_day"]
        self.exploited_day = value["exploited_day"]
        self.amended_day = value.get("amended_day")
        self.withdrawn_day = value.get("withdrawn_day")
        self.severity_days = [value["published_day"]]  # the days a severity took effect
        self.severities = [value["severity"]]  # and the severities themselves

    def severity_on(self, day):
        return self.severities[max(0, bisect.bisect_right(self.severity_days, day) - 1)]

    def amend(self, day, ranges, severity, ecosystem):
        if ranges is not None:
            self.ranges = ranges
            self.bounds = versions.intervals(ecosystem, ranges)
        if severity is not None:
            self.severity = severity
            self.severity_days.append(day)
            self.severities.append(severity)
        self.amended_day = day

    def record(self):
        return {
            "package": self.package,
            "ranges": self.ranges,
            "severity": self.severity,
            "likelihood": self.likelihood,
            "published_day": self.published_day,
            "exploited_day": self.exploited_day,
            "amended_day": self.amended_day,
            "withdrawn_day": self.withdrawn_day,
        }

    def contains(self, version):
        return versions.contains(self.bounds, version)


class Package:
    def __init__(self):
        self.releases = []  # sorted (version key, text as released)
        self.yanked = set()  # version keys
        self.requires = {}  # version key -> [(required package, range spans)]
        self.advisories = {}  # advisory_id -> Advisory
        self.changed()

    def changed(self):
        """Drop what the planner derived from the releases and advisories."""
        self.targets = {}
        self.ranking = None
        self.hits = {}  # version key -> advisories containing it


class State:
    def __init__(self):
        self.day = 0
        self.floor = 0  # the earliest day the past can be read for
        self.names = {}  # number -> (package, version text) or (advisory_id,), see history
        self.numbers = {}
        self.catalog = None  # cached release tables, see catalog
        self.teams = set()
        self.tokens = {}  # token digest -> {"role", "team_id", "active"}
        self.deployments = {}
        self.deployment_ids = []  # sorted
        self.releases = {}  # (package, version key) -> version text as released
        self.packages = {}
        self.advisories = {}
        self.planned_days = set()
        self.seq = 0  # requests accepted
        self.marks = []  # (seq, day) of each request that raised the highest day
        self.imported = 0  # the highest day a document taken over recorded
        self.keys = {}  # (package, version text) -> version key

    def package(self, name):
        found = self.packages.get(name)
        if found is None:
            found = self.packages[name] = Package()
        return found

    def apply(self, records):
        events = []
        for kind, key, value in records:
            if kind == "ev":
                events.append((value["day"], key, value))
            else:
                getattr(self, "_apply_" + kind)(key, value)
        events.sort(key=lambda event: event[:2])  # by day, then by the order accepted
        for day, key, value in events:
            getattr(self, "_event_" + value["op"])(day, value)

    def _apply_meta(self, key, value):
        if key == "floor":
            self.floor = value
        elif key == "seq":
            self.seq = value
        elif key == "import":
            self.imported = value
        else:
            self.day = value

    def _apply_mark(self, key, value):
        self.marks.append((int(key), value))

    def _apply_team(self, key, value):
        self.teams.add(key)

    def _apply_token(self, key, value):
        self.tokens[key] = value

    def _apply_deployment(self, key, value):
        deployment = self.deployments.get(key)
        if deployment is None:
            deployment = self.deployments[key] = Deployment(key)
            bisect.insort(self.deployment_ids, key)
        deployment.team_id = value["team_id"]
        deployment.criticality = value["criticality"]
        deployment.windows = value["windows"]
        deployment.packages = value["packages"]
        deployment.last_scan_day = value["last_scan_day"]
        deployment.summary = None
        deployment.via = None
        if not deployment.history[0]:
            self._remember(deployment, 0)

    def _apply_release(self, key, value):
        name, text = key.split(" ")
        version = versions.parse(packages.split(name)[0], text)
        self.releases[name, version] = text
        package = self.package(name)
        bisect.insort(package.releases, (version, text))
        if value.get("requires"):
            ecosystem = packages.split(name)[0]
            package.requires[version] = [
                (packages.identity(ecosystem, entry["package"]), versions.intervals(ecosystem, [entry["range"]]))
                for entry in value["requires"]
            ]
        package.changed()
        self.catalog = None

    def _apply_yank(self, key, value):
        name, text = key.split(" ")
        package = self.package(name)
        package.yanked.add(versions.parse(packages.split(name)[0], text))
        package.changed()
        self.catalog = None

    def _apply_freeze(self, key, value):
        deployment_id, first, last = key.split("/")
        self.deployments[deployment_id].freezes.add((int(first), int(last)))

    def _apply_advisory(self, key, value):
        advisory = Advisory(key, value)
        known = key in self.advisories
        self.advisories[key] = advisory
        package = self.package(advisory.package)
        package.advisories[key] = advisory
        package.changed()
        if known:
            for deployment in self.deployments.values():
                deployment.summary = None

    def _apply_exposure(self, key, value):
        deployment_id, advisory_id = key.split("/")
        deployment = self.deployments[deployment_id]
        if value is None:
            deployment.exposures.pop(advisory_id, None)
        else:
            deployment.exposures[advisory_id] = (value["opened_day"], value["fix_by"])
        deployment.summary = None
        deployment.listing = {}

    def _apply_plan(self, key, value):
        self.planned_days.add(int(key))

    def _apply_name(self, key, value):
        number, value = int(key), tuple(value)
        self.names[number] = value
        self.numbers[value] = number

    def _apply_history(self, key, value):
        deployment_id, day = key.rsplit("/", 1)
        day = int(day)
        criticality, windows, last_scan_day, items, exposures = value
        entry = (criticality, windows, last_scan_day, tuple(items), tuple(exposures))
        days, entries = self.deployments[deployment_id].history
        position = bisect.bisect_left(days, day)
        if position < len(days) and days[position] == day:
            entries[position] = entry
        else:
            days.insert(position, day)
            entries.insert(position, entry)


    # -- requests, applied in the order of their days -----------------------

    def _key(self, name, text):
        found = self.keys.get((name, text))
        if found is None:
            found = self.keys[name, text] = versions.parse(packages.split(name)[0], text)
        return found

    def _number(self, value):
        number = self.numbers.get(value)
        if number is None:
            number = len(self.names)
            self.names[number] = value
            self.numbers[value] = number
        return number

    def _numbered(self, deployment):
        """The numbers of what the deployment runs, kept while it runs the same."""
        held = deployment.numbered
        if held is None or held[0] != deployment.packages:
            held = deployment.numbered = (
                dict(deployment.packages),
                tuple(self._number(item) for item in deployment.packages.items()),
            )
        return held[1]

    def _remember(self, deployment, day):
        """The deployment as it stands, as its entry for the end of `day`."""
        exposures = []
        for advisory_id, (opened, _due) in deployment.exposures.items():
            exposures += (self._number((advisory_id,)), opened)
        entry = (
            deployment.criticality,
            deployment.windows,
            deployment.last_scan_day,
            self._numbered(deployment),
            tuple(exposures),
        )
        days, entries = deployment.history
        position = bisect.bisect_left(days, day)
        if position < len(days) and days[position] == day:
            entries[position] = entry
        else:
            days.insert(position, day)
            entries.insert(position, entry)

    def _changed(self, deployment):
        deployment.summary = None
        deployment.listing = {}
        deployment.via = None

    def _holds(self, deployment, advisory):
        if advisory.withdrawn_day is not None:
            return False
        text = deployment.packages.get(advisory.package)
        return text is not None and advisory.contains(self._key(advisory.package, text))

    def _settle(self, deployment, advisory, day):
        """Open or close the deployment's exposure to one advisory, as of `day`. True if it changed."""
        open_now = advisory.id in deployment.exposures
        if not open_now and advisory.package not in deployment.packages:
            return False
        holding = self._holds(deployment, advisory)
        if holding and not open_now:
            deployment.exposures[advisory.id] = (day, fix_by(advisory.severity, day))
        elif open_now and not holding:
            del deployment.exposures[advisory.id]
        else:
            return False
        self._changed(deployment)
        return True

    def _event_scan(self, day, value):
        deployment = self.deployments[value["deployment_id"]]
        before = deployment.packages
        deployment.packages = value["packages"]
        deployment.last_scan_day = day if deployment.last_scan_day is None else max(deployment.last_scan_day, day)
        for name in before.keys() | deployment.packages.keys():
            if before.get(name) == deployment.packages.get(name):
                continue  # the same release: what it holds is settled already
            package = self.packages.get(name)
            for advisory in (package.advisories.values() if package else ()):
                self._settle(deployment, advisory, day)
        self._changed(deployment)
        self._remember(deployment, day)

    def _event_advisory(self, day, value):
        advisory = Advisory(value["advisory_id"], value["record"])
        self.advisories[advisory.id] = advisory
        package = self.package(advisory.package)
        package.advisories[advisory.id] = advisory
        package.changed()
        self._reopen(advisory, day)

    def _reopen(self, advisory, day):
        """Settle every deployment's exposure to an advisory whose coverage changed."""
        for deployment in self.deployments.values():
            if self._settle(deployment, advisory, day):
                self._remember(deployment, day)

    def _event_amend(self, day, value):
        advisory = self.advisories[value["advisory_id"]]
        advisory.amend(day, value.get("ranges"), value.get("severity"), advisory.ecosystem)
        self.package(advisory.package).changed()
        for deployment in self.deployments.values():
            for advisory_id in [a for a in deployment.exposures if a == advisory.id]:
                opened = deployment.exposures[advisory_id][0]
                deployment.exposures[advisory_id] = (opened, fix_by(advisory.severity, opened))
            self._changed(deployment)
        if "ranges" in value:
            self._reopen(advisory, day)

    def _event_withdraw(self, day, value):
        advisory = self.advisories[value["advisory_id"]]
        advisory.withdrawn_day = day
        package = self.package(advisory.package)
        package.advisories.pop(advisory.id, None)
        package.changed()
        self._reopen(advisory, day)

    def _event_exploited(self, day, value):
        self.advisories[value["advisory_id"]].exploited_day = value.get("since", day)
        for deployment in self.deployments.values():
            deployment.summary = None

    def _event_accept(self, day, value):
        deployment = self.deployments[value["deployment_id"]]
        deployment.accepts.setdefault(value["advisory_id"], []).append((value["from"], value["until"]))
        self._changed(deployment)

    def _event_change(self, day, value):
        deployment = self.deployments[value["deployment_id"]]
        for name in ("criticality", "windows"):
            if name in value:
                setattr(deployment, name, value[name])
        self._changed(deployment)
        self._remember(deployment, day)


def accepted_until(deployment, advisory_id, day):
    """The highest `until` among the acceptances covering `day`, or None."""
    found = None
    for first, last in deployment.accepts.get(advisory_id, ()):
        if first <= day <= last and (found is None or last > found):
            found = last
    return found


@contextmanager
def without_accepted(state, day):
    """The state with each exposure accepted on `day` left off, for the length of the block."""
    held = []
    for deployment in state.deployments.values():
        if deployment.accepts:
            left = {a: e for a, e in deployment.exposures.items() if accepted_until(deployment, a, day) is None}
            if len(left) != len(deployment.exposures):
                held.append((deployment, deployment.exposures))
                deployment.exposures = left
    try:
        yield
    finally:
        for deployment, exposures in held:
            deployment.exposures = exposures


def deployment_record(deployment, **changes):
    record = {
        "team_id": deployment.team_id,
        "criticality": deployment.criticality,
        "windows": deployment.windows,
        "packages": deployment.packages,
        "last_scan_day": deployment.last_scan_day,
    }
    record.update(changes)
    return record
