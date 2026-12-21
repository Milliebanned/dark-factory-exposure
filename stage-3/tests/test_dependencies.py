"""Requirements: the records, `via`, and plans against a brute-force reading of rules 3 and 4."""

import random
import unittest

import judge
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


class Plans(unittest.TestCase):
    def test_plans_obey_rules_three_and_four_on_small_random_deployments(self):
        rng = random.Random(11)
        closed = 0
        for case in range(400):
            client, world = random_world(rng)
            slots = rng.randint(0, 6)
            status, answer = client.post("/plans", "ops", {"day": 2, "slots": slots})
            self.assertEqual(status, 201, answer)
            plan = read_plan(world, answer)
            self.assertIsNone(judge.check(world, plan, slots), f"case {case}, slots {slots}, plan {plan}")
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
