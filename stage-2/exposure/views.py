"""How stored things look in an answer."""


def deployment(found):
    return {
        "deployment_id": found.id,
        "team_id": found.team_id,
        "criticality": found.criticality,
        "windows": found.windows,
        "packages": [{"package": name, "version": found.packages[name]} for name in sorted(found.packages)],
        "last_scan_day": found.last_scan_day,
    }


def advisory(found):
    return {"advisory_id": found.id, **found.record()}
