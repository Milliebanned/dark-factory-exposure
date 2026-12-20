"""Call the service in-process, the way the HTTP layer does."""

import itertools
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from exposure.errors import ApiError  # noqa: E402
from exposure.routes import dispatch  # noqa: E402
from exposure.service import Service  # noqa: E402

_keys = itertools.count()


def fleet(deployments=None):
    return {
        "teams": [{"team_id": "t1", "token": "team-one"}, {"team_id": "t2", "token": "team-two"}],
        "deployments": deployments
        or [
            {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
            {"deployment_id": "d2", "team_id": "t2", "criticality": 1, "windows": [1]},
        ],
        "feed_token": "feed",
        "scanner_token": "scanner",
        "ops_token": "ops",
    }


class Client:
    def __init__(self, directory=None):
        self.directory = directory or tempfile.mkdtemp(prefix="exposure-test-")
        self.service = Service(os.path.join(self.directory, "db"))

    def call(self, method, url, token=None, body=None, key="fresh", raw=None):
        headers = {}
        if token:
            headers["Authorization"] = "Bearer " + token
        if method == "POST" and key is not None:
            headers["Idempotency-Key"] = f"k{next(_keys)}" if key == "fresh" else key
        if raw is None:
            raw = b"" if body is None else json.dumps(body).encode()
        try:
            status, out = dispatch(self.service, method, url, headers, raw)
        except ApiError as error:
            return error.status, error.body()
        return status, json.loads(out) if out else None

    def post(self, url, token, body, **options):
        return self.call("POST", url, token, body, **options)

    def get(self, url, token):
        return self.call("GET", url, token)

    def reset(self, body=None):
        return self.call("POST", "/_test/reset", body=body or fleet())

    def release(self, package, version, day=0):
        return self.post("/releases", "feed", {"package": package, "version": version, "day": day})

    def advisory(self, advisory_id, package="libz", ranges=((None, "1.2.0"),), severity=75, likelihood=100, day=0):
        return self.post(
            "/advisories",
            "feed",
            {
                "advisory_id": advisory_id,
                "package": package,
                "ranges": [{"introduced": low, "fixed": high} for low, high in ranges],
                "severity": severity,
                "likelihood": likelihood,
                "day": day,
            },
        )

    def scan(self, deployment_id, packages, day=0):
        body = {"day": day, "packages": [{"package": p, "version": v} for p, v in packages.items()]}
        return self.post(f"/deployments/{deployment_id}/scans", "scanner", body)

    def scan_entries(self, deployment_id, entries, day=0):
        return self.post(f"/deployments/{deployment_id}/scans", "scanner", {"day": day, "packages": entries})

    def plan(self, day, slots):
        return self.post("/plans", "ops", {"day": day, "slots": slots})
