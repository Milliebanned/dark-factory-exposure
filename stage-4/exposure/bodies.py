"""The body shape of each POST operation."""

from . import validation as v
from .errors import invalid


def release(body):
    v.fields(body, ("package", "version", "day"), ("ecosystem", "requires"))
    v.package(body)
    ecosystem = v.ecosystem(body)
    v.version(ecosystem, body["version"])
    v.integer(body["day"])
    if "requires" in body:
        _requirements(ecosystem, body["package"], body["requires"])


def _requirements(ecosystem, own, value):
    """Up to ten other packages of the same ecosystem, each once, with a range of versions."""
    named = {own}
    for entry in v.items(value, 0, 10):
        v.fields(entry, ("package", "range"))
        name = v.package_name(entry["package"])
        if name in named:
            raise invalid("a requirement names another package, once")
        named.add(name)
        _range(ecosystem, entry["range"])


def _range(ecosystem, value):
    v.fields(value, ("introduced", "fixed"))
    low, high = value["introduced"], value["fixed"]
    low = None if low is None else v.version(ecosystem, low)
    high = None if high is None else v.version(ecosystem, high)
    if low is not None and high is not None and low >= high:
        raise invalid("introduced must be older than fixed")


def advisory(body):
    v.fields(body, ("advisory_id", "package", "ranges", "severity", "likelihood", "day"), ("ecosystem",))
    v.identifier(body["advisory_id"])
    v.package(body)
    ecosystem = v.ecosystem(body)
    for entry in v.items(body["ranges"], 1, 10):
        _range(ecosystem, entry)
    v.integer(body["severity"], 0, 100)
    v.integer(body["likelihood"], 0, 1000)
    v.integer(body["day"])


def exploited(body):
    v.fields(body, ("day",), ("since",))
    day = v.integer(body["day"])
    if "since" in body:
        v.integer(body["since"], 0, day)


def amendment(body, ecosystem):
    v.fields(body, ("day",), ("ranges", "severity"))
    v.integer(body["day"])
    if "ranges" not in body and "severity" not in body:
        raise invalid("nothing to amend")
    if "ranges" in body:
        for entry in v.items(body["ranges"], 1, 10):
            _range(ecosystem, entry)
    if "severity" in body:
        v.integer(body["severity"], 0, 100)


def withdrawal(body):
    v.fields(body, ("day",))
    v.integer(body["day"])


def acceptance(body):
    v.fields(body, ("deployment_id", "advisory_id", "until", "day"))
    v.identifier(body["deployment_id"])
    v.identifier(body["advisory_id"])
    day = v.integer(body["day"])
    v.integer(body["until"], day)


def scan(body):
    v.fields(body, ("day", "packages"))
    v.integer(body["day"])
    seen = set()
    for entry in v.items(body["packages"]):
        v.fields(entry, ("package", "version"), ("ecosystem",))
        package = v.package(entry)
        v.version(v.ecosystem(entry), entry["version"])
        if package in seen:
            raise invalid("package listed twice")
        seen.add(package)


def yank(body):
    v.fields(body, ("package", "version", "day"), ("ecosystem",))
    v.package(body)
    v.version(v.ecosystem(body), body["version"])
    v.integer(body["day"])


def freeze(body):
    v.fields(body, ("deployment_id", "from", "until", "day"))
    v.identifier(body["deployment_id"])
    day = v.integer(body["day"])
    start = v.integer(body["from"], day)
    v.integer(body["until"], start)


def change(body):
    v.fields(body, ("day",), ("criticality", "windows"))
    v.integer(body["day"])
    if "criticality" not in body and "windows" not in body:
        raise invalid("nothing to change")
    if "criticality" in body:
        v.integer(body["criticality"], 1, 5)
    if "windows" in body:
        v.windows(body["windows"])


def token(body):
    v.fields(body, ("token", "day"), ("role", "team_id"))
    v.string(body["token"])
    v.integer(body["day"])
    if ("role" in body) == ("team_id" in body):
        raise invalid("name exactly one of role and team_id")
    if "role" in body and body["role"] not in ("feed", "scanner"):
        raise invalid("unknown role")
    if "team_id" in body:
        v.identifier(body["team_id"])


def plan(body):
    v.fields(body, ("day", "slots"))
    v.integer(body["day"])
    v.integer(body["slots"], 0, 1000)


def reset(body):
    v.fields(body, ("teams", "deployments", "feed_token", "scanner_token", "ops_token"))
    teams, tokens = set(), []
    for team in v.items(body["teams"]):
        v.fields(team, ("team_id", "token"))
        if v.identifier(team["team_id"]) in teams:
            raise invalid("duplicate team_id")
        teams.add(team["team_id"])
        tokens.append(v.string(team["token"]))
    deployments = set()
    for entry in v.items(body["deployments"]):
        v.fields(entry, ("deployment_id", "team_id", "criticality", "windows"))
        if v.identifier(entry["deployment_id"]) in deployments:
            raise invalid("duplicate deployment_id")
        deployments.add(entry["deployment_id"])
        if v.identifier(entry["team_id"]) not in teams:
            raise invalid("unknown team_id")
        v.integer(entry["criticality"], 1, 5)
        v.windows(entry["windows"])
    for name in ("feed_token", "scanner_token", "ops_token"):
        tokens.append(v.string(body[name]))
    if len(set(tokens)) != len(tokens):
        raise invalid("tokens must be unique")
