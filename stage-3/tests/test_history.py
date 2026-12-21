"""Reading the past: as_of on exposures, the summary and a deployment; importing older exports."""

import hashlib
import json
import unittest

from exposure.storage import canonical
from support import Client, fleet


def world():
    client = Client()
    client.reset(fleet([{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}]))
    for name, version in (("libz", "1.0.0"), ("libz", "1.2.0"), ("api", "1.0.0")):
        client.post("/releases", "feed", {"package": name, "version": version, "day": 0,
                                          "requires": [{"package": "libz", "range": {"introduced": None, "fixed": None}}] if name == "api" else []})
    return client


def exposures(client, **query):
    text = "&".join(f"{k}={v}" for k, v in query.items())
    status, answer = client.get("/exposures?" + text, "ops")
    return status, answer


class AsOf(unittest.TestCase):
    def setUp(self):
        client = self.client = world()
        client.post("/advisories", "feed", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.2.0"}],
                                            "severity": 75, "likelihood": 100, "day": 2})
        client.scan("d1", {"libz": "1.0.0", "api": "1.0.0"}, day=4)  # opens A1 on day 4
        client.post("/advisories/A1/exploited", "feed", {"day": 6})
        client.post("/deployments/d1/changes", "ops", {"day": 8, "criticality": 5})
        client.scan("d1", {"libz": "1.2.0", "api": "1.0.0"}, day=10)  # closes it
        client.scan("d1", {"libz": "1.0.0", "api": "1.0.0"}, day=10)  # and it holds again, as a new exposure

    def test_the_exposure_as_it_stood_then(self):
        _status, answer = exposures(self.client, as_of=5)
        (found,) = answer["exposures"]
        self.assertEqual((found["opened_day"], found["fix_by"], found["exploited"], found["overdue"]), (4, 34, False, False))
        self.assertEqual(found["via"], ["api"])
        _status, answer = exposures(self.client, as_of=7)
        self.assertTrue(answer["exposures"][0]["exploited"])
        _status, answer = exposures(self.client, as_of=10)
        self.assertEqual(answer["exposures"][0]["opened_day"], 10)  # a new exposure, same day as the old one closed
        _status, answer = exposures(self.client, as_of=3)
        self.assertEqual(answer["exposures"], [])

    def test_summary_weights_use_the_day_asked_for(self):
        _status, answer = self.client.get("/summary?as_of=5", "ops")
        self.assertEqual(answer, {"day": 5, "open_exposures": 1, "overdue": 0, "exploited_open": 0, "risk": 3 * 75})
        self.assertEqual(self.client.get("/summary?as_of=7", "ops")[1]["risk"], 3 * 75 * 10)
        _status, answer = self.client.get("/summary?as_of=9", "ops")
        self.assertEqual(answer["risk"], 5 * 75 * 10)
        _status, answer = self.client.get("/summary?as_of=10", "ops")
        self.assertEqual((answer["day"], answer["risk"]), (10, 5 * 75 * 10))
        self.assertEqual(self.client.get("/summary", "ops")[1]["risk"], 5 * 75 * 10)

    def test_deployment_as_it_stood_then(self):
        _status, answer = self.client.get("/deployments/d1?as_of=3", "ops")
        found = answer["deployment"]
        self.assertEqual((found["criticality"], found["packages"], found["last_scan_day"]), (3, [], None))
        found = self.client.get("/deployments/d1?as_of=7", "ops")[1]["deployment"]
        self.assertEqual((found["criticality"], found["last_scan_day"], found["packages"][0]["version"]), (3, 4, "1.0.0"))
        found = self.client.get("/deployments/d1?as_of=9", "ops")[1]["deployment"]
        self.assertEqual(found["criticality"], 5)

    def test_bad_values_and_order_of_checks(self):
        for bad in ("", "x", "-1", "+1", "1.0", "11", "99999999999999999999999999999999999"):
            self.assertEqual(self.client.get(f"/summary?as_of={bad}", "ops")[0], 422, bad)
            self.assertEqual(self.client.get(f"/deployments/d1?as_of={bad}", "ops")[0], 422, bad)
            self.assertEqual(exposures(self.client, as_of=bad)[0], 422, bad)
        self.assertEqual(exposures(self.client, as_of=10)[0], 200)
        self.assertEqual(exposures(self.client, as_of=0)[0], 200)
        self.assertEqual(exposures(self.client, as_of=99, limit=0)[0], 422)
        self.assertEqual(exposures(self.client, deployment_id="nope", as_of=99)[0], 422)
        self.assertEqual(self.client.get("/deployments/nope?as_of=99", "ops")[0], 404)
        self.assertEqual(self.client.get("/summary?as_of=3", "feed")[0], 403)

    def test_filters_apply_to_the_past(self):
        self.assertEqual(len(exposures(self.client, as_of=5, ecosystem="plain")[1]["exposures"]), 1)
        self.assertEqual(exposures(self.client, as_of=5, ecosystem="wren")[1]["exposures"], [])
        self.assertEqual(exposures(self.client, as_of=5, deployment_id="d1", limit=1)[1]["has_more"], False)

    def test_the_past_survives_export_and_import(self):
        before = [exposures(self.client, as_of=day)[1] for day in range(11)]
        document = self.client.service.export()
        other = Client()
        other.service.load_export(bytearray(document))
        self.assertEqual([exposures(other, as_of=day)[1] for day in range(11)], before)


def older(document, format_name):
    """What a service of an earlier stage would have exported: no history, no table."""
    value = json.loads(document)
    data = value["data"]
    data["records"] = [row for row in data["records"] if row[0] not in ("history", "name") and row[:2] != ["meta", "floor"]]
    digest = hashlib.sha256(canonical(data).encode("ascii")).hexdigest()
    return json.dumps({"data": data, "digest": digest, "format": format_name}).encode()


class Upgrades(unittest.TestCase):
    def test_an_earlier_export_continues_with_a_floor(self):
        client = world()
        client.scan("d1", {"libz": "1.0.0"}, day=4)
        client.post("/advisories", "feed", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.2.0"}],
                                            "severity": 75, "likelihood": 100, "day": 6})
        _status, first = client.post("/plans", "ops", {"day": 6, "slots": 3}, key="plan-6")
        for name in ("exposure-export-2", "exposure-export-1"):
            other = Client()
            other.service.load_export(bytearray(older(client.service.export(), name)))
            self.assertEqual(other.get("/exposures", "ops"), client.get("/exposures", "ops"))
            self.assertEqual(other.get("/summary?as_of=6", "ops")[1], client.get("/summary", "ops")[1])
            self.assertEqual(other.get("/summary?as_of=5", "ops")[0], 422)
            self.assertEqual(other.post("/plans", "ops", {"day": 6, "slots": 3}, key="plan-6")[1], first)
            other.scan("d1", {"libz": "1.2.0"}, day=7)
            self.assertEqual(other.get("/summary?as_of=6", "ops")[1]["open_exposures"], 1)
            self.assertEqual(other.get("/summary?as_of=7", "ops")[1]["open_exposures"], 0)
            again = Client()
            again.service.load_export(bytearray(other.service.export()))  # the floor survives a round trip
            self.assertEqual(again.get("/summary?as_of=5", "ops")[0], 422)
            self.assertEqual(again.get("/summary?as_of=6", "ops")[0], 200)
            again.reset()
            self.assertEqual(again.get("/summary?as_of=0", "ops")[0], 200)


if __name__ == "__main__":
    unittest.main()
