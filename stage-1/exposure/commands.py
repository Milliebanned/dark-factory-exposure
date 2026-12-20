"""The state-changing operations.

Each takes the current state and a validated body and returns (status, answer, records).
None of them mutates the state: the caller stores the records and then applies them.
State refusals are raised as ApiError.
"""

from . import planner, views
from .errors import conflict, not_found
from .risk import fix_by
from .state import Advisory, deployment_record
from .tokens import digest
from .versions import parse


def release(state, body, _target):
    name, version, day = body["package"], body["version"], body["day"]
    if (name, version) in state.releases:
        raise conflict("already_released")
    answer = {"release": {"package": name, "version": version, "day": day}}
    return 201, answer, [("release", f"{name} {version}", {"day": day})]


def advisory(state, body, _target):
    advisory_id, day = body["advisory_id"], body["day"]
    if advisory_id in state.advisories:
        raise conflict("already_exists")
    record = {
        "package": body["package"],
        "ranges": body["ranges"],
        "severity": body["severity"],
        "likelihood": body["likelihood"],
        "published_day": day,
        "exploited_day": None,
    }
    published = Advisory(advisory_id, record)
    records = [("advisory", advisory_id, record)]
    opened = {"opened_day": day, "fix_by": fix_by(published.severity, day)}
    for deployment in state.deployments.values():
        running = deployment.packages.get(published.package)
        if running is not None and published.contains(parse(running)):
            records.append(("exposure", f"{deployment.id}/{advisory_id}", opened))
    return 201, {"advisory": views.advisory(published)}, records


def exploited(state, body, advisory_id):
    current = state.advisories[advisory_id]
    if current.exploited_day is not None:
        raise conflict("already_exploited")
    record = {**current.record(), "exploited_day": body["day"]}
    answer = {"advisory": {"advisory_id": advisory_id, **record}}
    return 200, answer, [("advisory", advisory_id, record)]


def scan(state, body, deployment_id):
    day = body["day"]
    running = {}
    for entry in body["packages"]:
        if (entry["package"], entry["version"]) not in state.releases:
            raise conflict("unknown_release")
        running[entry["package"]] = entry["version"]

    holding = {}
    for name, text in running.items():
        version = parse(text)
        for advisory_id, found in state.packages[name].advisories.items():
            if found.contains(version):
                holding[advisory_id] = found

    deployment = state.deployments[deployment_id]
    records = [("deployment", deployment_id, deployment_record(deployment, packages=running, last_scan_day=day))]
    for advisory_id in deployment.exposures:
        if advisory_id not in holding:
            records.append(("exposure", f"{deployment_id}/{advisory_id}", None))
    for advisory_id, found in holding.items():
        if advisory_id not in deployment.exposures:
            opened = {"opened_day": day, "fix_by": fix_by(found.severity, day)}
            records.append(("exposure", f"{deployment_id}/{advisory_id}", opened))

    answer = views.deployment(deployment)
    answer["packages"] = [{"package": name, "version": running[name]} for name in sorted(running)]
    answer["last_scan_day"] = day
    return 200, {"deployment": answer}, records


def change(state, body, deployment_id):
    deployment = state.deployments[deployment_id]
    changes = {name: body[name] for name in ("criticality", "windows") if name in body}
    record = deployment_record(deployment, **changes)
    answer = views.deployment(deployment)
    answer.update(changes)
    return 200, {"deployment": answer}, [("deployment", deployment_id, record)]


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
    made = {"day": day, "slots": slots, "upgrades": planner.plan(state, day, slots)}
    record = {"slots": slots, "upgrades": made["upgrades"]}
    return 201, {"plan": made}, [("plan", str(day), record)]
