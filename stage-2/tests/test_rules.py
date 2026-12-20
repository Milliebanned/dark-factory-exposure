import unittest

from support import Client, fleet


class Base(unittest.TestCase):
    def setUp(self):
        self.c = Client()
        self.assertEqual(self.c.reset()[0], 204)

    def code(self, answer, status, code):
        self.assertEqual((answer[0], answer[1]["error"]["code"]), (status, code), answer)

    def open_exposures(self, token="ops", query=""):
        return self.c.get("/exposures" + query, token)[1]


class Order(Base):
    def test_token_permission_path_body_in_that_order(self):
        self.code(self.c.post("/deployments/nope/scans", "bad", {}), 401, "unauthenticated")
        self.code(self.c.post("/deployments/nope/scans", "ops", {}), 403, "forbidden")
        self.code(self.c.post("/deployments/nope/scans", "scanner", {}), 404, "not_found")
        self.code(self.c.post("/deployments/d1/scans", "scanner", {}), 422, "validation_failed")

    def test_stale_time_precedes_state_and_refusals_do_not_raise_the_day(self):
        self.c.release("libz", "1.0.0", day=5)
        self.code(self.c.release("libz", "1.0.0", day=4), 409, "stale_time")
        self.code(self.c.release("libz", "1.0.0", day=9), 409, "already_released")
        self.assertEqual(self.c.release("libz", "1.0.1", day=5)[0], 201)

    def test_unknown_routes_and_methods(self):
        self.code(self.c.get("/nothing", None), 404, "not_found")
        self.code(self.c.call("DELETE", "/releases", "feed"), 404, "not_found")

    def test_bodies(self):
        base = {"package": "libz", "version": "1.0.0", "day": 0}
        for change in (
            {"version": "1.0"}, {"version": "01.0.0"}, {"version": "1.0.0\n"}, {"version": "1.0.1234567890"},
            {"day": -1}, {"day": 1.0}, {"day": True}, {"package": "Libz"}, {"extra": 1},
        ):
            self.code(self.c.post("/releases", "feed", {**base, **change}), 422, "validation_failed")
        for raw in (b"", b"[", b"[]", b'{"day":NaN}', b"\xff"):
            self.code(self.c.call("POST", "/releases", "feed", raw=raw), 422, "validation_failed")
        self.code(self.c.advisory("A", ranges=(("2.0.0", "2.0.0"),)), 422, "validation_failed")

    def test_reset_is_all_or_nothing(self):
        bad = fleet()
        bad["ops_token"] = "feed"
        self.code(self.c.reset(bad), 422, "validation_failed")
        self.assertEqual(self.c.get("/summary", "ops")[0], 200)


class Exposures(Base):
    def test_life_of_an_exposure(self):
        for version in ("1.0.0", "1.1.0", "1.10.0"):
            self.c.release("libz", version)
        self.c.scan("d1", {"libz": "1.0.0"}, day=1)
        self.c.advisory("A", severity=90, day=4)
        [seen] = self.open_exposures()["exposures"]
        self.assertEqual((seen["opened_day"], seen["fix_by"], seen["overdue"]), (4, 11, False))
        self.c.scan("d1", {"libz": "1.1.0"}, day=12)
        [seen] = self.open_exposures()["exposures"]
        self.assertEqual((seen["version"], seen["opened_day"], seen["overdue"]), ("1.1.0", 4, True))
        self.assertEqual(self.c.get("/summary", "ops")[1]["risk"], 3 * 90 * 5)
        self.c.post("/advisories/A/exploited", "feed", {"day": 12})
        self.assertEqual(self.c.get("/summary", "ops")[1]["risk"], 3 * 90 * 5 * 10)
        self.c.scan("d1", {"libz": "1.10.0"}, day=13)
        self.assertEqual(self.open_exposures()["exposures"], [])
        self.c.scan("d1", {"libz": "1.0.0"}, day=14)
        [seen] = self.open_exposures()["exposures"]
        self.assertEqual((seen["opened_day"], seen["fix_by"], seen["exploited"]), (14, 21, True))

    def test_summary_follows_the_day_and_changes(self):
        self.c.release("libz", "1.0.0")
        self.c.scan("d1", {"libz": "1.0.0"})
        self.c.advisory("A", severity=50)
        self.assertEqual(self.c.get("/summary", "ops")[1]["risk"], 150)
        self.c.post("/deployments/d1/changes", "ops", {"day": 91, "criticality": 5})
        totals = self.c.get("/summary", "ops")[1]
        self.assertEqual((totals["risk"], totals["overdue"]), (5 * 50 * 5, 1))
        self.assertEqual(self.open_exposures()["exposures"][0]["fix_by"], 90)

    def test_pages_and_visibility(self):
        self.c.release("libz", "1.0.0")
        for deployment in ("d1", "d2"):
            self.c.scan(deployment, {"libz": "1.0.0"})
        for advisory_id in ("B", "A", "a"):
            self.c.advisory(advisory_id)
        page = self.open_exposures(query="?limit=4")
        self.assertEqual([e["advisory_id"] for e in page["exposures"]], ["A", "B", "a", "A"])
        self.assertTrue(page["has_more"])
        rest = self.open_exposures(query="?limit=4&after=d2/A")
        self.assertEqual([e["advisory_id"] for e in rest["exposures"]], ["B", "a"])
        self.assertFalse(rest["has_more"])
        self.assertEqual(len(self.open_exposures("team-one")["exposures"]), 3)
        self.code(self.c.get("/exposures?deployment_id=d2", "team-one"), 404, "not_found")
        self.code(self.c.get("/deployments/d2", "team-one"), 404, "not_found")
        self.code(self.c.get("/exposures?limit=0&deployment_id=zz", "ops"), 422, "validation_failed")
        self.code(self.c.get("/exposures?after=d1", "ops"), 422, "validation_failed")


class Retries(Base):
    def test_repeat_returns_the_first_answer_even_a_refusal(self):
        body = {"package": "libz", "version": "1.0.0", "day": 3}
        first = self.c.post("/releases", "feed", body, key="one")
        self.c.release("libz", "2.0.0", day=8)
        self.assertEqual(self.c.post("/releases", "feed", body, key="one"), first)
        refused = self.c.post("/releases", "feed", body, key="two")
        self.code(refused, 409, "stale_time")
        self.assertEqual(self.c.post("/releases", "feed", body, key="two"), refused)
        self.code(self.c.post("/releases", "feed", {**body, "day": 9}, key="one"), 409, "idempotency_key_reuse")
        self.code(self.c.post("/advisories", "feed", {"day": 1}, key="one"), 422, "validation_failed")
        self.code(self.c.post("/releases", "feed", body, key=None), 422, "validation_failed")
        self.code(self.c.post("/releases", "feed", body, key="x" * 201), 422, "validation_failed")

    def test_keys_follow_the_caller_across_a_new_token(self):
        body = {"package": "libz", "version": "1.0.0", "day": 0}
        first = self.c.post("/releases", "feed", body, key="one")
        answer = self.c.post("/tokens", "ops", {"role": "feed", "token": "feed-2", "day": 0})
        self.assertEqual(answer, (200, {"token": {"role": "feed", "day": 0}}))
        self.code(self.c.post("/releases", "feed", body, key="one"), 401, "unauthenticated")
        self.assertEqual(self.c.post("/releases", "feed-2", body, key="one"), first)
        for token in ("feed", "feed-2", "ops"):
            self.code(self.c.post("/tokens", "ops", {"role": "scanner", "token": token, "day": 0}), 409, "token_taken")
        self.code(self.c.post("/tokens", "ops", {"team_id": "zz", "token": "q", "day": 0}), 404, "not_found")


class Transfer(Base):
    def test_export_import_and_restart_keep_behaviour(self):
        self.c.release("libz", "1.0.0")
        self.c.release("libz", "1.2.0")
        self.c.scan("d1", {"libz": "1.0.0"}, day=2)
        self.c.advisory("A", day=3)
        planned = self.c.post("/plans", "ops", {"day": 3, "slots": 5}, key="plan")
        document = self.c.get("/_test/export", None)[1]

        other = Client()
        self.assertEqual(other.call("POST", "/_test/import", body=document)[0], 204)
        restarted = Client(self.c.directory)
        for client in (other, restarted):
            self.assertEqual(client.post("/plans", "ops", {"day": 3, "slots": 5}, key="plan"), planned)
            self.code(client.plan(3, 5), 409, "already_planned")
            self.assertEqual(client.get("/exposures", "ops"), self.c.get("/exposures", "ops"))
            self.assertEqual(client.get("/summary", "ops"), self.c.get("/summary", "ops"))

    def test_awkward_keys_and_an_empty_service_travel(self):
        empty = self.c.get("/_test/export", None)[1]
        other = Client()
        self.assertEqual(other.call("POST", "/_test/import", body=empty)[0], 204)
        body = {"package": "libz", "version": "1.0.0", "day": 0}
        key = 'a "quoted" \\ key, \u00e9 [ {'
        first = self.c.post("/releases", "feed", body, key=key)
        document = self.c.get("/_test/export", None)[1]
        self.assertEqual(other.call("POST", "/_test/import", body=document)[0], 204)
        self.assertEqual(other.post("/releases", "feed", body, key=key), first)

    def test_an_export_is_reused_only_while_nothing_has_changed(self):
        first = self.c.get("/_test/export", None)[1]
        self.assertEqual(self.c.get("/_test/export", None)[1], first)
        self.c.release("libz", "1.0.0")
        second = self.c.get("/_test/export", None)[1]
        self.assertNotEqual(second, first)
        self.c.reset()
        self.assertEqual(self.c.get("/_test/export", None)[1], first)

    def test_foreign_or_edited_documents_change_nothing(self):
        document = self.c.get("/_test/export", None)[1]
        edited = {**document, "data": {**document["data"], "records": document["data"]["records"][1:]}}
        for bad in ({}, [], edited, {**document, "digest": "0"}, {**document, "extra": 1}):
            self.code(self.c.call("POST", "/_test/import", body=bad), 422, "validation_failed")
        self.assertEqual(self.c.get("/summary", "ops")[0], 200)


if __name__ == "__main__":
    unittest.main()
