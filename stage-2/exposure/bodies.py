"""The body shape of each POST operation."""

from . import validation as v
from . import versions
from .errors import invalid


def release(body):
    v.fields(body, ("package", "version", "day"))
    v.package_name(body["package"])
    v.version(body["version"])
    v.integer(body["day"])


def advisory(body):
    v.fields(body, ("advisory_id", "package", "ranges", "severity", "likelihood", "day"))
    v.identifier(body["advisory_id"])
    v.package_name(body["package"])
    for entry in v.items(body["ranges"], 1, 10):
        v.fields(entry, ("introduced", "fixed"))
        low, high = entry["introduced"], entry["fixed"]
        if low is not None:
            v.version(low)
        if high is not None:
            v.version(high)
        if low is not None and high is not None and versions.parse(low) >= versions.parse(high):
            raise invalid("introduced must be older than fixed")
    v.integer(body["severity"], 0, 100)
    v.integer(body["likelihood"], 0, 1000)
    v.integer(body["day"])


def exploited(body):
    v.fields(body, ("day",))
    v.integer(body["day"])


def scan(body):
    v.fields(body, ("day", "packages"))
    v.integer(body["day"])
    seen = set()
    for entry in v.items(body["packages"]):
        v.fields(entry, ("package", "version"))
        v.package_name(entry["package"])
        v.version(entry["version"])
        if entry["package"] in seen:
            raise invalid("package listed twice")
        seen.add(entry["package"])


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
