"""The in-memory picture of the fleet, built only from stored records.

A record is (kind, key, value). `apply` is the single way the picture changes, so what
is in memory after a write is what a restart or an import rebuilds. A value of None
removes the record (only exposures are ever removed).
"""

import bisect

from . import packages, versions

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

    def record(self):
        return {
            "package": self.package,
            "ranges": self.ranges,
            "severity": self.severity,
            "likelihood": self.likelihood,
            "published_day": self.published_day,
            "exploited_day": self.exploited_day,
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

    def package(self, name):
        found = self.packages.get(name)
        if found is None:
            found = self.packages[name] = Package()
        return found

    def apply(self, records):
        for kind, key, value in records:
            getattr(self, "_apply_" + kind)(key, value)

    def _apply_meta(self, key, value):
        if key == "floor":
            self.floor = value
        else:
            self.day = value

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
