"""Stage 4: amendments, withdrawals, since, late scans, known, acceptances."""

import json
import unittest

from support import Client, fleet


def world():
    client = Client()
    client.reset(fleet([{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}]))
    for version in ("1.0.0", "1.2.0", "1.4.0"):
        client.release("libz", version)
    client.advisory("A1", ranges=((None, "1.2.0"),), severity=75, day=2)
    client.scan("d1", {"libz": "1.0.0"}, day=4)
    return client


def found(client, token="ops", **query):
    text = "&".join(f"{k}={v}" for k, v in query.items())
    status, answer = client.get("/exposures?" + text, token)
    assert status == 200, answer
    return answer["exposures"]


class Amendments(unittest.TestCase):
    def setUp(self):
        self.client = world()

    def test_record_shows_amended_and_withdrawn(self):
        status, answer = self.client.post("/advisories/A1/amendments", "feed", {"day": 6, "severity": 40})
        self.assertEqual(status, 200)
        record = answer["advisory"]
        self.assertEqual((record["severity"], record["amended_day"], record["withdrawn_day"]), (40, 6, None))
        status, answer = self.client.post("/advisories/A1/withdrawal", "feed", {"day": 8})
        self.assertEqual(status, 200)
        self.assertEqual(answer["advisory"]["withdrawn_day"], 8)
        for url, body in (("amendments", {"day": 9, "severity": 10}), ("withdrawal", {"day": 9}), ("exploited", {"day": 9})):
            status, answer = self.client.post(f"/advisories/A1/{url}", "feed", body)
            self.assertEqual((status, answer["error"]["code"]), (409, "withdrawn"))

    def test_amendment_changes_the_exposure_from_its_day(self):
        self.client.post("/advisories/A1/amendments", "feed", {"day": 6, "ranges": [{"introduced": None, "fixed": "1.0.0"}]})
        self.assertEqual(found(self.client), [])
        (before,) = found(self.client, as_of=5)
        self.assertEqual(before["opened_day"], 4)
        self.client.post("/advisories/A1/amendments", "feed", {"day": 7, "ranges": [{"introduced": None, "fixed": "1.2.0"}]})
        (again,) = found(self.client)
        self.assertEqual(again["opened_day"], 7)

    def test_withdrawal_closes_the_exposure(self):
        self.client.post("/advisories/A1/withdrawal", "feed", {"day": 9})
        self.assertEqual(found(self.client), [])
        self.assertEqual(len(found(self.client, as_of=8)), 1)

    def test_validation_and_order_of_checks(self):
        post = self.client.post
        self.assertEqual(post("/advisories/A1/amendments", "feed", {"day": 6})[0], 422)
        self.assertEqual(post("/advisories/NOPE/amendments", "feed", {"day": 6, "severity": 1})[0], 404)
        self.assertEqual(post("/advisories/A1/amendments", "ops", {"day": 6, "severity": 1})[0], 403)
        post("/advisories/A1/withdrawal", "feed", {"day": 9})
        self.assertEqual(post("/advisories/A1/amendments", "feed", {"day": 1, "severity": 1})[1]["error"]["code"], "stale_time")
        self.assertEqual(post("/advisories/A1/amendments", "feed", {"day": 9, "severity": "x"})[0], 422)

    def test_idempotent(self):
        first = self.client.post("/advisories/A1/amendments", "feed", {"day": 6, "severity": 40}, key="same")
        second = self.client.post("/advisories/A1/amendments", "feed", {"day": 6, "severity": 40}, key="same")
        self.assertEqual(first, second)


class Since(unittest.TestCase):
    def setUp(self):
        self.client = world()

    def test_since(self):
        post = self.client.post
        self.assertEqual(post("/advisories/A1/exploited", "feed", {"day": 6, "since": 7})[0], 422)
        self.assertEqual(post("/advisories/A1/exploited", "feed", {"day": 6, "since": -1})[0], 422)
        self.assertEqual(post("/advisories/A1/exploited", "feed", {"day": 6, "since": 1})[1]["error"]["code"], "before_publication")
        status, answer = post("/advisories/A1/exploited", "feed", {"day": 6, "since": 3})
        self.assertEqual((status, answer["advisory"]["exploited_day"]), (200, 3))
        self.assertTrue(found(self.client, as_of=6)[0]["exploited"])


class Late(unittest.TestCase):
    def test_late_scan_window(self):
        client = world()
        client.scan("d1", {"libz": "1.0.0"}, day=30)
        self.assertEqual(client.scan("d1", {"libz": "1.0.0"}, day=16)[0], 200)
        status, answer = client.scan("d1", {"libz": "1.0.0"}, day=15)
        self.assertEqual((status, answer["error"]["code"]), (409, "stale_time"))
        self.assertEqual(client.release("libz", "1.5.0", day=29)[0], 409)
        self.assertEqual(client.get("/deployments/d1", "ops")[1]["deployment"]["last_scan_day"], 30)

    def test_late_scan_runs_only_until_the_next(self):
        client = world()
        client.scan("d1", {"libz": "1.2.0"}, day=10)
        client.scan("d1", {"libz": "1.0.0"}, day=7)  # late: runs 7..10
        (now,) = [e for e in found(client, as_of=8)]
        self.assertEqual(now["opened_day"], 4)
        self.assertEqual(found(client), [])
        status, answer = client.get("/deployments/d1", "ops")
        self.assertEqual(status, 200)


class Known(unittest.TestCase):
    def test_known(self):
        client = world()
        client.post("/advisories/A1/withdrawal", "feed", {"day": 9})
        client.scan("d1", {"libz": "1.2.0"}, day=12)
        self.assertEqual(len(found(client, as_of=8, known=8)), 1)
        self.assertEqual(len(found(client, as_of=8, known=12)), 1)
        status, answer = client.get("/exposures?as_of=8&known=7", "ops")
        self.assertEqual((status, answer["error"]["code"]), (422, "validation_failed"))
        status, answer = client.get("/exposures?as_of=8&known=13", "ops")
        self.assertEqual(status, 422)

    def test_known_hides_what_came_later(self):
        client = world()
        client.scan("d1", {"libz": "1.0.0"}, day=20)
        client.scan("d1", {"libz": "1.2.0"}, day=10)  # late
        self.assertEqual(found(client, as_of=12), [])
        self.assertEqual(len(found(client, as_of=12, known=12)), 1)
        self.assertEqual(len(found(client, as_of=12, known=19)), 1)
        self.assertEqual(found(client, as_of=12, known=20), [])
        status, summary = client.get("/summary?as_of=12&known=12", "ops")
        self.assertEqual(status, 200)


class Acceptances(unittest.TestCase):
    def setUp(self):
        self.client = world()

    def test_acceptance(self):
        post = self.client.post
        body = {"deployment_id": "d1", "advisory_id": "A1", "until": 10, "day": 5}
        status, answer = post("/acceptances", "ops", body)
        self.assertEqual(status, 201)
        self.assertEqual(answer["acceptance"], {"deployment_id": "d1", "advisory_id": "A1", "from": 5, "until": 10})
        self.client.scan("d1", {"libz": "1.0.0"}, day=12)
        (exposure,) = found(self.client, as_of=7)
        self.assertEqual((exposure["accepted_until"], exposure["overdue"]), (10, False))
        self.assertIsNone(found(self.client, as_of=11)[0]["accepted_until"])
        body = {**body, "day": 12, "until": 14}
        self.assertEqual(post("/acceptances", "ops", {**body, "until": 4})[0], 422)
        self.assertEqual(post("/acceptances", "ops", {**body, "deployment_id": "zz"})[0], 404)
        status, answer = post("/acceptances", "ops", {**body, "advisory_id": "ZZ"})
        self.assertEqual((status, answer["error"]["code"]), (409, "not_exposed"))
        self.assertEqual(post("/acceptances", "feed", body)[0], 403)

    def test_team_owns(self):
        status, _ = self.client.post("/acceptances", "team-two", {"deployment_id": "d1", "advisory_id": "A1", "until": 10, "day": 5})
        self.assertEqual(status, 404)
        status, _ = self.client.post("/acceptances", "team-one", {"deployment_id": "d1", "advisory_id": "A1", "until": 10, "day": 5})
        self.assertEqual(status, 201)

    def test_accepted_is_left_off_the_plan(self):
        self.client.scan("d1", {"libz": "1.0.0"}, day=5)
        self.client.post("/acceptances", "ops", {"deployment_id": "d1", "advisory_id": "A1", "until": 10, "day": 6})
        status, answer = self.client.post("/plans", "ops", {"day": 6, "slots": 3})
        self.assertEqual(status, 201, answer)
        self.assertEqual(answer["plan"]["upgrades"], [])


class Restart(unittest.TestCase):
    def test_hard_restart_keeps_everything(self):
        client = world()
        client.post("/advisories/A1/amendments", "feed", {"day": 6, "severity": 40})
        client.scan("d1", {"libz": "1.2.0"}, day=12)
        client.scan("d1", {"libz": "1.0.0"}, day=9)
        client.post("/acceptances", "ops", {"deployment_id": "d1", "advisory_id": "A1", "until": 10, "day": 5})
        before = (found(client), found(client, as_of=9), found(client, as_of=9, known=9))
        from support import Client as C
        again = C(client.directory)
        after = (found(again), found(again, as_of=9), found(again, as_of=9, known=9))
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
