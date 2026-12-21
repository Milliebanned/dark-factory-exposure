# Builder seeds, stage 3 (tuning only on these)

Measuring: `world_3.make_quarter(seed, profile=...)`, loss against my own starting-policy copy (scratch `checks/bld-s3/baseline3.py`, same §14 walk with rule 3 and set additions).

- Default size (200 deployments, 90 days), seeds 501-506, profiles standard / shared / staggered:
  mean score standard 68.3, shared 73.8, staggered 75.4; slowest call 84 ms.
- Small fleets (deployments=20, teams=3, packages=20, advisories=60), seeds 601-606, standard: mean 10.9;
  seed 601 and 605 are not clearly below the baseline. Tried variants (no AHEAD, no free rides, oldest tie-break,
  no likelihood boost, no history discount): none beat the current policy; left for stage 4.
- Short quarters (60 deployments, 40 days), seeds 1-3: mean 49.6.
- Judge (independent brute force of rules 3 and 4, `tests/judge.py`): seeds 11 (400 cases in the test), 100-105 and 200-205 (300 cases each) — 0 differences.
- Full volume (`checks/bld-s3/vol3.py`): rng seed 5, 180 days x 300 deployments x 30 packages, 3000 releases with 0-3 requirements, 600 advisories, 60 plans.
