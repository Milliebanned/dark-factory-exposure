"""Random fleets; every plan is checked against rules 3 and 4 by brute force."""

import random
import unittest

from support import Client, fleet


def number(version):
    return tuple(int(part) for part in version.split("."))


def inside(ranges, version):
    return any(
        (low is None or number(version) >= number(low)) and (high is None or number(version) < number(high))
        for low, high in ranges
    )


class PlanRules(unittest.TestCase):
    def test_random_fleets(self):
        for seed in range(60):
            with self.subTest(seed=seed):
                self.play(random.Random(seed))

    def play(self, rng):
        client = Client()
        windows = {f"d{i}": rng.sample(range(7), rng.randint(1, 4)) for i in range(5)}
        client.reset(fleet([
            {"deployment_id": d, "team_id": "t1", "criticality": rng.randint(1, 5), "windows": w}
            for d, w in windows.items()
        ]))
        releases = {p: [f"1.{i}.0" for i in range(rng.randint(1, 6))] for p in ("a", "b", "c", "d")}
        for package, versions in releases.items():
            for version in rng.sample(versions, len(versions)):
                client.release(package, version)
        running = {d: {p: rng.choice(releases[p]) for p in rng.sample(list(releases), rng.randint(0, 4))} for d in windows}
        for deployment, packages in running.items():
            client.scan(deployment, packages)
        advisories = []
        for i in range(rng.randint(0, 12)):
            points = [f"1.{n}.0" for n in range(8)]
            ranges = []
            for _ in range(rng.randint(1, 3)):
                low, high = sorted(rng.sample(range(8), 2))
                ranges.append((rng.choice([None, points[low]]), rng.choice([None, points[high]])))
            package = rng.choice(list(releases))
            self.assertEqual(client.advisory(f"A{i}", package, ranges, severity=rng.randint(0, 100))[0], 201)
            advisories.append((package, ranges))

        day, slots = rng.randint(0, 30), rng.randint(0, 12)
        status, answer = client.plan(day, slots)
        self.assertEqual(status, 201)
        upgrades = answer["plan"]["upgrades"]
        self.assertLessEqual(len(upgrades), slots)
        pairs = [(u["deployment_id"], u["package"]) for u in upgrades]
        self.assertEqual(len(pairs), len(set(pairs)))
        for u in upgrades:
            self.assertIn(day % 7, windows[u["deployment_id"]])
            current = running[u["deployment_id"]][u["package"]]
            self.assertIn(u["version"], releases[u["package"]])
            self.assertGreater(number(u["version"]), number(current))
        if len(upgrades) < slots:
            for deployment, packages in running.items():
                if day % 7 not in windows[deployment]:
                    continue
                for package, current in packages.items():
                    closable = any(
                        number(v) > number(current) and not inside(ranges, v)
                        for name, ranges in advisories
                        if name == package and inside(ranges, current)
                        for v in releases[package]
                    )
                    if closable:
                        chosen = [u for u in upgrades if (u["deployment_id"], u["package"]) == (deployment, package)]
                        self.assertEqual(len(chosen), 1, (deployment, package))
                        self.assertTrue(
                            any(
                                inside(ranges, current) and not inside(ranges, chosen[0]["version"])
                                for name, ranges in advisories
                                if name == package
                            )
                        )


if __name__ == "__main__":
    unittest.main()
