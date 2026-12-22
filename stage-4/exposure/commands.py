"""The state-changing operations.

Each takes the current state and a validated body and returns (status, answer, records).
None of them mutates the state: the caller stores the records and then applies them.
State refusals are raised as ApiError.
"""

from . import packages, planner, views
from .errors import conflict, not_found
from .packages import identity
from .state import Advisory, without_accepted
from .tokens import digest
from .versions import parse


def _named(body):
    """The package and version key a validated body names."""
    ecosystem = body.get("ecosystem", "plain")
    return identity(ecosystem, body["package"]), parse(ecosystem, body["version"])


def release(state, body, _target):
    name, version = _named(body)
    text, day = body["version"], body["day"]
    if (name, version) in state.releases:
        raise conflict("already_released")
    requires = body.get("requires", [])
    answer = {"release": {**packages.fields(name), "version": text, "day": day, "requires": requires}}
    record = {"day": day, "requires": requires} if requires else {"day": day}
    return 201, answer, [("release", f"{name} {text}", record)]


def yank(state, body, _target):
    name, version = _named(body)
    released = state.releases.get((name, version))
    if released is None:
        raise conflict("unknown_release")
    if version in state.packages[name].yanked:
        raise conflict("already_yanked")
    day = body["day"]
    answer = {"yank": {**packages.fields(name), "version": released, "day": day}}
    return 200, answer, [("yank", f"{name} {released}", {"day": day})]


def freeze(state, body, caller):
    deployment_id = body["deployment_id"]
    found = state.deployments.get(deployment_id)
    if found is None or (caller["role"] == "team" and found.team_id != caller["team_id"]):
        raise not_found("unknown deployment")
    answer = {"freeze": {name: body[name] for name in ("deployment_id", "from", "until", "day")}}
    return 201, answer, [("freeze", f"{deployment_id}/{body['from']}/{body['until']}", {})]


def advisory(state, body, _target):
    advisory_id, day = body["advisory_id"], body["day"]
    if advisory_id in state.advisories:
        raise conflict("already_exists")
    ecosystem = body.get("ecosystem", "plain")
    record = {
        "package": identity(ecosystem, body["package"]),
        "ranges": body["ranges"],
        "severity": body["severity"],
        "likelihood": body["likelihood"],
        "published_day": day,
        "exploited_day": None,
        "amended_day": None,
        "withdrawn_day": None,
    }
    published = Advisory(advisory_id, record)
    event = {"op": "advisory", "day": day, "advisory_id": advisory_id, "record": record}
    return 201, {"advisory": views.advisory(published)}, [("ev", None, event)]


def _live(state, advisory_id):
    current = state.advisories[advisory_id]
    if current.withdrawn_day is not None:
        raise conflict("withdrawn")
    return current


def exploited(state, body, advisory_id):
    current = _live(state, advisory_id)
    since = body.get("since", body["day"])
    if since < current.published_day:
        raise conflict("before_publication")
    if current.exploited_day is not None:
        raise conflict("already_exploited")
    record = {**current.record(), "exploited_day": since}
    event = {"op": "exploited", "day": body["day"], "advisory_id": advisory_id, "since": since}
    return 200, {"advisory": views.advisory_record(advisory_id, record)}, [("ev", None, event)]


def amend(state, body, advisory_id):
    current = _live(state, advisory_id)
    changes = {name: body[name] for name in ("ranges", "severity") if name in body}
    record = {**current.record(), **changes, "amended_day": body["day"]}
    event = {"op": "amend", "day": body["day"], "advisory_id": advisory_id, **changes}
    return 200, {"advisory": views.advisory_record(advisory_id, record)}, [("ev", None, event)]


def withdraw(state, body, advisory_id):
    current = _live(state, advisory_id)
    record = {**current.record(), "withdrawn_day": body["day"]}
    event = {"op": "withdraw", "day": body["day"], "advisory_id": advisory_id}
    return 200, {"advisory": views.advisory_record(advisory_id, record)}, [("ev", None, event)]


def accept(state, body, caller):
    deployment_id, advisory_id = body["deployment_id"], body["advisory_id"]
    found = state.deployments.get(deployment_id)
    if found is None or (caller["role"] == "team" and found.team_id != caller["team_id"]):
        raise not_found("unknown deployment")
    if advisory_id not in found.exposures:
        raise conflict("not_exposed")
    event = {"op": "accept", "day": body["day"], "deployment_id": deployment_id, "advisory_id": advisory_id,
             "from": body["day"], "until": body["until"]}
    answer = {"acceptance": {"deployment_id": deployment_id, "advisory_id": advisory_id,
                             "from": body["day"], "until": body["until"]}}
    return 201, answer, [("ev", None, event)]


def scan(state, body, deployment_id):
    day = body["day"]
    running = {}
    for entry in body["packages"]:
        name, version = _named(entry)
        if (name, version) not in state.releases:
            raise conflict("unknown_release")
        running[name] = entry["version"]
    deployment = state.deployments[deployment_id]
    last = deployment.last_scan_day
    latest = last is None or day >= last
    shown = running if latest else deployment.packages
    answer = views.deployment(deployment)
    answer["packages"] = views.running(shown)
    answer["last_scan_day"] = day if latest else last
    event = {"op": "scan", "day": day, "deployment_id": deployment_id, "packages": running}
    return 200, {"deployment": answer}, [("ev", None, event)]


def change(state, body, deployment_id):
    deployment = state.deployments[deployment_id]
    changes = {name: body[name] for name in ("criticality", "windows") if name in body}
    answer = views.deployment(deployment)
    answer.update(changes)
    event = {"op": "change", "day": body["day"], "deployment_id": deployment_id, **changes}
    return 200, {"deployment": answer}, [("ev", None, event)]


def new_token(state, body, _target):
    if "team_id" in body:
        role, team_id = "team", body["team_id"]
        if team_id not in state.teams:
            raise not_found("unknown team")
        named = {"team_id": team_id}
    else:
        role, team_id = body["role"], None
        named = {"role": role}
    fresh = digest(body["token"])
    if fresh in state.tokens:
        raise conflict("token_taken")
    records = [
        ("token", key, {**held, "active": False})
        for key, held in state.tokens.items()
        if held["active"] and held["role"] == role and held["team_id"] == team_id
    ]
    records.append(("token", fresh, {"role": role, "team_id": team_id, "active": True}))
    return 200, {"token": {**named, "day": body["day"]}}, records


def plan(state, body, _target):
    day, slots = body["day"], body["slots"]
    if day in state.planned_days:
        raise conflict("already_planned")
    with without_accepted(state, day):
        upgrades = planner.plan(state, day, slots)
    made = {"day": day, "slots": slots, "upgrades": upgrades}
    return 201, {"plan": made}, [("plan", str(day), {"slots": slots})]
