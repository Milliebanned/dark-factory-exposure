"""Requirements: the records, `via`, and plans against a brute-force reading of rules 3 and 4."""

import random
import unittest

import judge
from exposure import planner, starting
from support import Client, fleet

PACKAGES = ("a", "b", "c", "d")


def release(client, world, ecosystem, name, n, requires):
    body = {"package": name, "version": f"1.{n}.0", "day": 0, "requires": requires}
    if ecosystem != "plain":
        body["ecosystem"] = ecosystem
    status, answer = client.post("/releases", "feed", body)
    assert status == 201, answer
    world.releases.setdefault((ecosystem, name), {})[n] = [
        (entry["package"], _n(entry["range"]["introduced"]), _n(entry["range"]["fixed"])) for entry in requires
    ]


def _n(text):
    return None if text is None else int(text.split(".")[1])


def bound(n):
    return None if n is None else f"1.{n}.0"


def random_world(rng):
    client, world = Client(), judge.World()
    deployments = [{"deployment_id": f"d{i}", "team_id": "t1", "criticality": 1 + i, "windows": [0, 1, 2, 3, 4, 5, 6]} for i in range(rng.randint(1, 3))]
    client.reset(fleet(deployments))
    names = [(rng.choice(("plain", "wren")), name) for name in rng.sample(PACKAGES, rng.randint(2, 4))]
    for ecosystem, name in names:
        for n in range(rng.randint(2, 5)):
            requires = []
            others = [x for e, x in names if x != name and e == ecosystem]
            for other in rng.sample(others, min(len(others), rng.randint(0, 2))):
                low = rng.choice([None, 0, 1, 2, 3])
                high = rng.choice([None, 2, 3, 4, 5])
                if low is not None and high is not None and low >= high:
                    low = None
                requires.append({"package": other, "range": {"introduced": bound(low), "fixed": bound(high)}})
            release(client, world, ecosystem, name, n, requires)
    for ecosystem, name in names:
        for n in sorted(world.releases[(ecosystem, name)]):
            if rng.random() < 0.15:
                body = {"package": name, "version": f"1.{n}.0", "day": 0}
                if ecosystem != "plain":
                    body["ecosystem"] = ecosystem
                client.post("/yanks", "feed", body)
                world.yanked.add((ecosystem, name, n))
    for i in range(rng.randint(1, 4)):
        ecosystem, name = rng.choice(names)
        low = rng.choice([None, 0, 1])
        high = rng.choice([None, 1, 2, 3, 4])
        if low is not None and high is not None and low >= high:
            low = None
        body = {"advisory_id": f"A{i}", "package": name, "ranges": [{"introduced": bound(low), "fixed": bound(high)}],
                "severity": rng.randint(0, 100), "likelihood": rng.randint(0, 1000), "day": 0}
        if ecosystem != "plain":
            body["ecosystem"] = ecosystem
        client.post("/advisories", "feed", body)
        world.advisories.append((ecosystem, name, [(low, high)]))
    for entry in deployments:
        running = {}
        for ecosystem, name in names:
            if rng.random() < 0.8:
                running[(ecosystem, name)] = rng.choice(sorted(world.releases[(ecosystem, name)]))
        world.running[entry["deployment_id"]] = running
        packages = [{"package": name, "version": f"1.{n}.0", **({"ecosystem": e} if e != "plain" else {})} for (e, name), n in running.items()]
        status, answer = client.post(f"/deployments/{entry['deployment_id']}/scans", "scanner", {"day": 1, "packages": packages})
        assert status == 200, answer
    return client, world


def read_plan(world, answer):
    plan = {}
    for upgrade in answer["plan"]["upgrades"]:
        key = (upgrade["ecosystem"], upgrade["package"])
        assert (upgrade["deployment_id"], key) not in plan
        plan[upgrade["deployment_id"], key] = _n(upgrade["version"])
    return plan


class Requirements(unittest.TestCase):
    def test_what_a_release_may_require(self):
        client = Client()
        client.reset(fleet())
        rng = {"introduced": "1.0.0", "fixed": "2.0.0"}
        bad = [
            None, "x", {}, [{"package": "app", "range": rng}], [{"package": "b", "range": rng}, {"package": "b", "range": rng}],
            [{"package": "b", "range": rng, "ecosystem": "plain"}], [{"package": "b"}], [{"range": rng}],
            [{"package": "b", "range": {"introduced": "1.0.0"}}], [{"package": "b", "range": {"introduced": "2.0.0", "fixed": "1.0.0"}}],
            [{"package": "b", "range": {"introduced": "1.0.0", "fixed": "1.0.0"}}], [{"package": "b", "range": {"introduced": "x", "fixed": None}}],
            [{"package": "B", "range": rng}], [{"package": f"p{i}", "range": rng} for i in range(11)],
        ]
        for requires in bad:
            status, _answer = client.post("/releases", "feed", {"package": "app", "version": "1.0.0", "day": 0, "requires": requires})
            self.assertEqual(status, 422, requires)
        status, _answer = client.post("/releases", "feed", {"package": "app", "version": "1.0.0", "day": 0, "ecosystem": "wren",
                                                           "requires": [{"package": "b", "range": {"introduced": "1.0.0", "fixed": "1.2"}}]})
        self.assertEqual(status, 422)  # a bound must be a version of the release's ecosystem
        ten = [{"package": f"p{i}", "range": {"introduced": None, "fixed": None}} for i in range(10)]
        status, answer = client.post("/releases", "feed", {"package": "app", "version": "1.0.0", "day": 0, "requires": ten})
        self.assertEqual((status, answer["release"]["requires"]), (201, ten))
        status, answer = client.post("/releases", "feed", {"package": "app", "version": "1.1.0", "day": 0})
        self.assertEqual((status, answer["release"]["requires"]), (201, []))

    def test_via_follows_every_listed_requirement(self):
        client = Client()
        client.reset(fleet([{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0]}]))
        link = lambda name: [{"package": name, "range": {"introduced": "9.0.0", "fixed": None}}]  # noqa: E731
        for name, requires in (("top", link("mid")), ("other", link("mid")), ("mid", link("base")), ("base", []), ("loopa", link("loopb")), ("loopb", link("loopa")), ("alone", [])):
            client.post("/releases", "feed", {"package": name, "version": "1.0.0", "day": 0, "requires": requires})
        client.post("/releases", "feed", {"package": "base", "version": "1.1.0", "day": 0})
        for name in ("base", "loopa", "loopb", "alone"):
            client.post("/advisories", "feed", {"advisory_id": f"A-{name}", "package": name, "ranges": [{"introduced": None, "fixed": None}],
                                                "severity": 10, "likelihood": 0, "day": 0})
        client.scan("d1", {name: "1.0.0" for name in ("top", "other", "mid", "base", "loopa", "loopb", "alone")}, day=1)
        _status, answer = client.get("/exposures", "ops")
        via = {found["package"]: found["via"] for found in answer["exposures"]}
        self.assertEqual(via, {"base": ["other", "top"], "loopa": [], "loopb": [], "alone": ["alone"]})


class Plans(unittest.TestCase):
    def test_plans_obey_rules_three_and_four_on_small_random_deployments(self):
        saved, work = planner.SMALL_FLEET, starting.WORK
        self.addCleanup(setattr, planner, "SMALL_FLEET", saved)
        self.addCleanup(setattr, starting, "WORK", work)
        # the planner itself, the starting policy small fleets get, and that policy run
        # out of work, which hands the plan to the planner
        for gate, allowed in ((0, work), (saved, work), (saved, 3)):
            planner.SMALL_FLEET, starting.WORK = gate, allowed
            rng = random.Random(11)
            closed = 0
            for case in range(400):
                client, world = random_world(rng)
                slots = rng.randint(0, 6)
                status, answer = client.post("/plans", "ops", {"day": 2, "slots": slots})
                self.assertEqual(status, 201, answer)
                plan = read_plan(world, answer)
                self.assertIsNone(judge.check(world, plan, slots), f"gate {gate} work {allowed}, case {case}, slots {slots}, plan {plan}")
                closed += bool(plan)
            self.assertGreater(closed, 100)

    def test_the_example_of_the_requirements(self):
        client = Client()
        client.reset(fleet([{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]}]))
        spec = lambda low, high: {"introduced": low, "fixed": high}  # noqa: E731
        for name in ("libz", "api", "worker"):
            requires = [] if name == "libz" else [{"package": "libz", "range": spec(None, "1.1.0")}]
            client.post("/releases", "feed", {"package": name, "version": "1.0.0", "day": 0, "requires": requires})
        client.post("/releases", "feed", {"package": "libz", "version": "1.1.0", "day": 0})
        client.post("/releases", "feed", {"package": "libz", "version": "2.0.0", "day": 0})
        client.post("/releases", "feed", {"package": "api", "version": "2.0.0", "day": 0, "requires": [{"package": "libz", "range": spec("1.1.0", None)}]})
        client.post("/releases", "feed", {"package": "worker", "version": "2.0.0", "day": 0, "requires": [{"package": "libz", "range": spec("1.1.0", "2.0.0")}]})
        client.post("/advisories", "feed", {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.1.0"}], "severity": 50, "likelihood": 10, "day": 0})
        client.scan("d1", {"libz": "1.0.0", "api": "1.0.0", "worker": "1.0.0"}, day=1)
        status, answer = client.get("/exposures", "ops")
        self.assertEqual(answer["exposures"][0]["via"], ["api", "worker"])
        status, answer = client.post("/plans", "ops", {"day": 3, "slots": 2})
        self.assertEqual(answer["plan"]["upgrades"], [])
        status, answer = client.post("/plans", "ops", {"day": 4, "slots": 3})
        moved = {u["package"]: u["version"] for u in answer["plan"]["upgrades"]}
        self.assertEqual(moved, {"libz": "1.1.0", "api": "2.0.0", "worker": "2.0.0"})


if __name__ == "__main__":
    unittest.main()
