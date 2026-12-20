"""How stored things look in an answer."""

from . import packages


def running(versions):
    """A deployment's packages, in ecosystem and then name order."""
    return [{**packages.fields(name), "version": versions[name]} for name in sorted(versions, key=packages.split)]


def deployment(found):
    return {
        "deployment_id": found.id,
        "team_id": found.team_id,
        "criticality": found.criticality,
        "windows": found.windows,
        "packages": running(found.packages),
        "last_scan_day": found.last_scan_day,
    }


def advisory(found):
    return advisory_record(found.id, found.record())


def advisory_record(advisory_id, record):
    return {"advisory_id": advisory_id, **record, **packages.fields(record["package"])}
