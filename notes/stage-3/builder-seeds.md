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

## Small fleets follow the starting policy (second planner commit)

4f6ca48 was blocked: on 20-deployment quarters about 1 seed in 10 ended above the starting policy
(reviewer's 11 of 98). Findings: (1) the two runs diverge after a few days and the sign of the difference flips,
so no per-day rule (net gain, dominance, "baseline when it fits") removed it: tried hnet 6/64 above, hdom 6/64,
hfit 5/64, no ahead / no ride 7/64 and 8/64 (64 small seeds, 601-632 and 7300-7331). (2) Rate by fleet size with
my planner: 20 deployments 6/64 (9%), 30 deployments 2/24, 40 deployments 1/36, 60 deployments 0/36, 80 deployments 0/16,
default size 0 (reviewer: 18 of 18 below). (3) My own copy of the starting policy differed from the reviewer's and the
modeler's by up to 2% (tie-breaks of the sets "with the fewest upgrades"); a copy using the search order of the
requirements' reading (first broken requirement, releases oldest first, size grown one by one) reproduces the
reviewer's losses to the digit: standard 7310 553399, 7302 184617, 7324 196427, 601 513917; shared 7408 357792,
7402 486008; staggered 7408 367417, 7402 674231, 7409 242718.
Change: `exposure/starting.py` is that policy; `planner.plan` returns it when the fleet has at most
`SMALL_FLEET = 30` deployments (falls back to the planner when a search takes over 0.2 s). Result: on 20-deployment
quarters the loss equals the starting policy's on every seed: standard 601-632, 7300-7331, 9300-9339 (104 seeds),
shared and staggered 601-632 + 7300-7331 (64 each): 0 above, 0 below (score 0, a tie). Cost: small fleets no longer
gain (mean was 18 before). Fleets of 31-59 deployments keep the planner (rate above baseline about 3% at 40).
Default size is unchanged (not rerun: the code path is the same).

## Gate moved to 59 deployments (R42: held fleets may be any size up to 300)

Planner vs the starting policy (starting.py), standard profile, 60 seeds each (10000-10059), teams 3,
packages n/2+10, advisories 3n, 90 days; "above" = loss over the starting policy's:
- 35 deployments: 1 of 60 above (+0.8%), planner mean gain 27.1
- 40: 2 of 60 above (+6.5%, +15.6%), mean gain 29.0
- 45: 0 of 60, mean gain 37.1
- 50: 1 of 60 above (+3.4%), mean gain 39.6
- 59: 0 of 60, mean gain 50.4
Earlier runs (other seeds): 60 deployments 0/36, 80 deployments 0/16, default size (200) 0 above in 18 reviewer quarters.
Rule from the lead: any size with an above-baseline quarter gets the starting policy; so SMALL_FLEET = 59.

## The fallback counts work, not seconds (after the 0f85587 block)

Block: staggered 59 deployments seed 11000 ended 0.2% above the starting policy because the 0.2 s time bound
fired (the policy needs 0.2-0.26 s on some days at 59 deployments) and the planner took over; a scratch copy with a
longer bound tied. A time bound makes the result depend on how busy the machine is.
Change: `starting.WORK = 100_000` requirement checks per plan, counted (deterministic); beyond it the planner takes over.
Measured peak per plan, 6 seeds each (11010-11015; 11000-11002 for the first): staggered 59 deployments 50448, shared 59
40842, standard 59 10951, staggered 50 7985, standard 40 2957, shared 20 1789; no plan came near 100000.
Time of a plan at the bound: heavy 59-deployment, 30-package, linked stress fleet worst 0.55 s (was 0.33 s with the time bound).
Product == starting policy on staggered 59 deployments seeds 11000-11005.
