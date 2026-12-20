"""Ecosystems, shared slots, yanks, freezes, and plans checked by brute force."""

import random
import unittest

from support import Client, fleet

WRITE = {"plain": "1.{}.0", "wren": "1.{}.0", "heron": "1.{}", "crane": "1.{}-1"}


class Base(unittest.TestCase):
    def setUp(self):
        self.c = Client()
        self.assertEqual(self.c.reset()[0], 204)

    def send(self, url, token, **body):
        return self.c.post(url, token, body)

    def code(self, answer, status, code):
        self.assertEqual((answer[0], answer[1]["error"]["code"]), (status, code), answer)

    def release(self, ecosystem, package, version, day=0):
        return self.send("/releases", "feed", ecosystem=ecosystem, package=package, version=version, day=day)

    def advise(self, advisory_id, ecosystem, package, fixed, severity=75, day=0):
        return self.send(
            "/advisories", "feed", advisory_id=advisory_id, ecosystem=ecosystem, package=package,
            ranges=[{"introduced": None, "fixed": fixed}], severity=severity, likelihood=0, day=day,
        )

    def run_packages(self, deployment_id, *packages, day=0):
        entries = [{"ecosystem": e, "package": p, "version": v} for e, p, v in packages]
        return self.send(f"/deployments/{deployment_id}/scans", "scanner", day=day, packages=entries)


class Ecosystems(Base):
    def test_same_name_is_two_packages_listed_by_ecosystem(self):
        self.release("wren", "libz", "1.0.0")
        self.assertEqual(self.release("crane", "libz", "1.0")[0], 201)
        self.send("/releases", "feed", package="libz", version="1.0.0", day=0)
        status, answer = self.run_packages("d1", ("wren", "libz", "1.0.0+x"), ("plain", "libz", "1.0.0"), ("crane", "libz", "0:1.0-0"))
        self.assertEqual(status, 200)
        listed = [(p["ecosystem"], p["version"]) for p in answer["deployment"]["packages"]]
        self.assertEqual(listed, [("crane", "0:1.0-0"), ("plain", "1.0.0"), ("wren", "1.0.0+x")])
        self.advise("A", "crane", "libz", "2")
        [seen] = self.c.get("/exposures?ecosystem=crane", "ops")[1]["exposures"]
        self.assertEqual((seen["ecosystem"], seen["package"], seen["version"]), ("crane", "libz", "0:1.0-0"))
        self.assertEqual(self.c.get("/exposures?ecosystem=wren", "ops")[1]["exposures"], [])
        self.code(self.c.get("/exposures?ecosystem=", "ops"), 422, "validation_failed")
        self.code(self.release(None, "libz", "3.0.0"), 422, "validation_failed")
        self.code(self.release("wren", "libz", "1.0.0+other"), 409, "already_released")

    def test_yanks_and_freezes(self):
        for version in ("1.0", "2.0", "3.0"):
            self.release("heron", "libz", version)
        self.run_packages("d1", ("heron", "libz", "1.0"))
        self.advise("A", "heron", "libz", "2.0")
        yank = {"ecosystem": "heron", "package": "libz", "version": "3", "day": 0}
        status, answer = self.c.post("/yanks", "feed", yank)
        self.assertEqual((status, answer["yank"]["version"]), (200, "3.0"))
        self.code(self.c.post("/yanks", "feed", yank), 409, "already_yanked")
        self.code(self.c.post("/yanks", "feed", {**yank, "version": "9"}), 409, "unknown_release")
        self.code(self.c.post("/yanks", "ops", yank), 403, "forbidden")

        freeze = {"deployment_id": "d1", "from": 0, "until": 2, "day": 0}
        self.code(self.c.post("/freezes", "feed", freeze), 403, "forbidden")
        self.code(self.c.post("/freezes", "team-two", freeze), 404, "not_found")
        self.code(self.c.post("/freezes", "ops", {**freeze, "until": -1}), 422, "validation_failed")
        self.assertEqual(self.c.post("/freezes", "team-one", freeze), (201, {"freeze": freeze}))
        self.assertEqual(self.c.plan(0, 5)[1]["plan"]["upgrades"], [])
        [upgrade] = self.c.plan(3, 5)[1]["plan"]["upgrades"]
        self.assertEqual(upgrade, {"deployment_id": "d1", "ecosystem": "heron", "package": "libz", "version": "2.0"})

    def test_one_version_takes_one_slot(self):
        for ecosystem in ("wren", "plain"):
            for version in ("1.0.0", "2.0.0"):
                self.release(ecosystem, "libz", version)
        for deployment in ("d1", "d2"):
            self.run_packages(deployment, ("wren", "libz", "1.0.0"), ("plain", "libz", "1.0.0"))
        self.c.post("/deployments/d2/changes", "ops", {"day": 0, "windows": [0]})
        self.advise("A", "wren", "libz", "2.0.0", severity=90)
        self.advise("B", "plain", "libz", "2.0.0", severity=10)
        upgrades = self.c.plan(0, 1)[1]["plan"]["upgrades"]
        self.assertEqual(sorted((u["deployment_id"], u["ecosystem"]) for u in upgrades), [("d1", "wren"), ("d2", "wren")])


class Transfer(Base):
    def test_yanks_and_freezes_travel_with_an_export(self):
        for version in ("1.0-1", "2.0~rc1-1", "1:0.1+a"):
            self.release("crane", "libz", version)
        self.run_packages("d1", ("crane", "libz", "1.0-1"))
        self.advise("A", "crane", "libz", "1:0.1+a")
        yank = {"ecosystem": "crane", "package": "libz", "version": "1:0.1+a", "day": 0}
        freeze = {"deployment_id": "d1", "from": 3, "until": 3, "day": 0}
        self.assertEqual(self.c.post("/yanks", "feed", yank)[0], 200)
        frozen = self.c.post("/freezes", "team-one", freeze, key="f")
        document = self.c.get("/_test/export", None)[1]
        other = Client()
        self.assertEqual(other.call("POST", "/_test/import", body=document)[0], 204)
        for client in (other, Client(self.c.directory)):
            self.assertEqual(client.post("/freezes", "team-one", freeze, key="f"), frozen)
            self.code(client.post("/yanks", "feed", yank), 409, "already_yanked")
            self.assertEqual(client.plan(3, 9)[1]["plan"]["upgrades"], [])
            self.assertEqual(client.plan(7, 9)[1]["plan"]["upgrades"], [])  # the only fix is yanked

    def test_each_team_has_its_own_retry_keys(self):
        first = self.c.post("/freezes", "team-one", {"deployment_id": "d1", "from": 1, "until": 2, "day": 0}, key="k")
        second = self.c.post("/freezes", "team-two", {"deployment_id": "d2", "from": 1, "until": 2, "day": 0}, key="k")
        self.assertEqual((first[0], second[0]), (201, 201))


def inside(ranges, n):
    return any((low is None or n >= low) and (high is None or n < high) for low, high in ranges)


class PlanRules(unittest.TestCase):
    def test_random_fleets(self):
        for seed in range(150):
            with self.subTest(seed=seed):
                self.play(random.Random(seed))

    def play(self, rng):
        client = Client()
        windows = {f"d{i}": rng.sample(range(7), rng.randint(1, 4)) for i in range(6)}
        client.reset(fleet([
            {"deployment_id": d, "team_id": "t1", "criticality": rng.randint(1, 5), "windows": w}
            for d, w in windows.items()
        ]))
        names = [(e, p) for e in WRITE for p in ("a", "b")]
        releases = {n: list(range(rng.randint(1, 6))) for n in names}
        for (ecosystem, package), numbers in releases.items():
            for n in rng.sample(numbers, len(numbers)):
                body = {"ecosystem": ecosystem, "package": package, "version": WRITE[ecosystem].format(n), "day": 0}
                self.assertEqual(client.post("/releases", "feed", body)[0], 201)
        running = {d: {n: rng.choice(releases[n]) for n in rng.sample(names, rng.randint(0, 6))} for d in windows}
        for deployment, packages in running.items():
            client.scan_entries(deployment, [
                {"ecosystem": e, "package": p, "version": WRITE[e].format(v)} for (e, p), v in packages.items()
            ])
        advisories, yanked, frozen = [], set(), set()
        for i in range(rng.randint(0, 14)):
            ecosystem, package = rng.choice(names)
            ranges = []
            for _ in range(rng.randint(1, 3)):
                low, high = sorted(rng.sample(range(8), 2))
                ranges.append((rng.choice([None, low]), rng.choice([None, high])))
            body = {
                "advisory_id": f"A{i}", "ecosystem": ecosystem, "package": package,
                "ranges": [
                    {"introduced": None if a is None else WRITE[ecosystem].format(a),
                     "fixed": None if b is None else WRITE[ecosystem].format(b)}
                    for a, b in ranges
                ],
                "severity": rng.randint(0, 100), "likelihood": rng.randint(0, 1000), "day": 0,
            }
            self.assertEqual(client.post("/advisories", "feed", body)[0], 201)
            advisories.append(((ecosystem, package), ranges))
        for name in names:
            for n in releases[name]:
                if rng.random() < 0.15:
                    body = {"ecosystem": name[0], "package": name[1], "version": WRITE[name[0]].format(n), "day": 0}
                    self.assertEqual(client.post("/yanks", "feed", body)[0], 200)
                    yanked.add((name, n))
        day, slots = rng.randint(0, 30), rng.randint(0, 10)
        for deployment in windows:
            if rng.random() < 0.15:
                body = {"deployment_id": deployment, "from": day, "until": day + 1, "day": 0}
                self.assertEqual(client.post("/freezes", "ops", body)[0], 201)
                frozen.add(deployment)
        status, answer = client.plan(day, slots)
        self.assertEqual(status, 201)

        upgrades, used, seen = answer["plan"]["upgrades"], 0, set()
        shared = set()
        for u in upgrades:
            name = (u["ecosystem"], u["package"])
            deployment = u["deployment_id"]
            self.assertNotIn((deployment, name), seen)
            seen.add((deployment, name))
            self.assertIn(day % 7, windows[deployment])
            self.assertNotIn(deployment, frozen)
            target = next(n for n in releases[name] if WRITE[name[0]].format(n) == u["version"])
            self.assertNotIn((name, target), yanked)
            self.assertGreater(target, running[deployment][name])
            if name[0] == "plain":
                used += 1
            else:
                shared.add((name, target))
        used += len(shared)
        self.assertLessEqual(used, slots)
        if used < slots:
            for deployment, packages in running.items():
                if day % 7 not in windows[deployment] or deployment in frozen:
                    continue
                for name, current in packages.items():
                    mine = [r for n, r in advisories if n == name and inside(r, current)]
                    targets = [v for v in releases[name] if v > current and (name, v) not in yanked]
                    if not any(not inside(r, v) for r in mine for v in targets):
                        continue
                    chosen = [u for u in upgrades if u["deployment_id"] == deployment and (u["ecosystem"], u["package"]) == name]
                    self.assertEqual(len(chosen), 1, (deployment, name, used, slots))
                    target = next(n for n in releases[name] if WRITE[name[0]].format(n) == chosen[0]["version"])
                    self.assertTrue(any(not inside(r, target) for r in mine))


if __name__ == "__main__":
    unittest.main()
