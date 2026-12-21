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

## Planner change after 1045332 (planner-only commit)

Cause found on small fleets: moving a package "ahead" to the newest clean release (step 3) put deployments on a
release a later advisory then covered with no fix released (seed 607 day 37, seed 601 day 19), while the starting
policy stayed behind. Change: step 3 moves only packages some advisory has already covered (AHEAD_HISTORY = 1).
Same seeds, scores before (1045332) -> after, standard profile, 20 deployments / 3 teams / 20 packages / 60 advisories:
- seeds 601-616 before: 0.0 27.2 3.2 26.0 0.3 8.4 0.0 21.9 35.1 28.2 0.0 61.5 5.6 21.3 24.4 36.3 (mean 18.7, 3 at 0)
- seeds 601-616 after:  0.0 24.5 0.5 25.4 1.4 8.8 7.6 13.2 30.6 28.8 1.8 59.3 7.6 22.0 27.1 18.3 (mean 17.3, 1 at 0)
- seeds 617-632 (fresh) before: mean 19.9, one at 0 (seed 628); after: mean 18.2, none at 0 (lowest 1.2)
- shared, seeds 601-612: before mean 14.7 (zeros: 601, 611); after 15.5 (zero: 601; 611 0.5)
- staggered, seeds 601-612: before mean 14.9 (zeros: 601, 607, 611); after 12.8 (zero: 601; 607 5.0, 611 1.4)
- default size (200 deployments), seeds 501-506: standard 68.3 -> 68.2, shared 73.8 -> 73.7 (staggered not rerun)
Seed 601 stays at 0 in every variant tried (AHEAD off, oldest/mid/second target, history 1-3): an advisory on release
1.3.1 of lib009 with no fixed release; it cannot be avoided by a move after day 10. No policy can promise "never worse"
on every seed: the two runs diverge after day 2 and the sign flips along the quarter.
