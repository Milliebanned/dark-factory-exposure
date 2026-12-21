# Stage 3 delta verdict on 4f6ca480ecd795ca99685654861153896266b4c5: BLOCK

Reviewer, 2026-12-21. Fresh clone at that commit (`checks/review-s3-4f6ca48/clone`), `stage-3/` built with `docker build`
(image `rv-exposure-s3`), isolated mode, my own containers on an internal network (2 CPU, 3 GiB). Supersedes the file for 1045332.
Rulings applied: R39, R40, R41 (a seed whose loss is above the starting policy's blocks; a tie is a note).

## Delta and frozen folders
- `git diff 1045332 4f6ca48 --stat`: `stage-3/exposure/planner.py | 8 +++-`, `notes/stage-3/builder-seeds.md | 16 +++`; 2 files, nothing else.
  The code change: `_ahead_options` returns nothing for a package no advisory has covered (`AHEAD_HISTORY = 1`). It is a heuristic, not a special case.
- `git diff 1045332 4f6ca48 -- stage-1 stage-2` empty; `git diff b488c89 4f6ca48 --stat -- stage-1` empty; `git diff 8331c90 4f6ca48 --stat -- stage-2` empty.

## Supplied check, isolated (`harness run --track exposure --repo clone --mode isolated`)
- `--stage 3`: stages 1, 2, 3 pass, stage 4 fail. `highest contiguous stage: 3`, `claimed stage: 3`.
- `--stage 2`: `claimed stage: 2`. `--stage 1`: `claimed stage: 1`.

## My checks on 4f6ca48 (all failures=0)
- contract3 `checks=262`; diff3 12 seeds x 500 `checks=16938`; plan3 7000 scenarios `checks=175197`; plan3worst (chain, unsat, cover, wide) `checks=4020`,
  slowest plan 0.29 s; traps `38`; conc2 `99`; contract2 `1611`; diff2 `8 x 700: 17100`. (The dense random shape of plan3worst was not rerun: it exhausted my judge's search budget in
  the first verdict as well and the code under it is unchanged.)
- Full volume (`maxload3`: 300 deployments, 54,000 scans over 180 days, 3000 releases with requirements, 180,000 open exposures): `checks=120147 failures=0`.
  Plans 0.32-0.41 s; export 0.87 s first, 0.10-0.14 s repeated, 0.37-0.42 s right after a write, 0.45-0.99 s amid 50 clients (0.986 s is the closest to the 1 s limit);
  import of its own export 6.3 s; maximum amid 50 clients 0.68 s (plan).
- Hard kill (`docker kill -s KILL`) at full volume: healthy 1.6 s after start, export byte-identical (186,825,588 bytes). Smaller state: kill then `persist2 verify checks=4702 failures=0`;
  transfer to a fresh service `checks=4712 failures=0`.
- Upgrades from real stage-1 and stage-2 services into 4f6ca48: `checks=3619 failures=0` and `checks=3658 failures=0`.
- Not rerun on this commit, because every file they exercise is byte-identical to 1045332 (diff above): hostile-body suite, memhostile, memlegit, slow, oom, dashboard, versions.
  Results on 1045332 are in `verdict-1045332.md`.
- Plants: the change is one early return in a heuristic; faults there change loss only, never a rule, so the plan judge cannot see them. The objective measurement below is the check for it.
  The 14 plants of the 1045332 verdict stand for all unchanged code.

## Objective O3 against my own build of the starting policy (§14 plus the stage-3 additions, same seeds)
Audit clean on every quarter (rules, via, as_of, misreports); slowest answer in any quarter 0.327 s.
- Default size, short (60 deployments, 40 days) and largest, standard, shared and staggered, seeds 7201-7204, 7208, 7205 (18 quarters): `18 quarters: below 18, tie 0, above 0`; mean 63.5% below baseline.
- Small fleets (`deployments=20, teams=3, packages=20, advisories=60`), 98 quarters (standard 601-632, 7206, 7207, 7301-7330; shared and staggered 7206, 7207, 7401-7415):
  `below 87, tie 0, ABOVE baseline 11`.

**Finding 1 (blocking).** Ledger O3, "Lower the quarter's loss below the stage-3 starting policy ... on every seed and profile", with R41 (held quarters can be small fleets). Eleven small quarters end above the baseline:

| seed (small) | candidate loss | baseline loss | above |
|---|---|---|---|
| standard 7310 | 754160 | 553399 | +36.3% |
| standard 7302 | 214026 | 184617 | +15.9% |
| staggered 7408 | 423846 | 367417 | +15.4% |
| standard 7324 | 222723 | 196427 | +13.4% |
| staggered 7409 | 269976 | 242718 | +11.2% |
| shared 7408 | 385753 | 357792 | +7.8% |
| standard 7314 | 405674 | 383792 | +5.7% |
| staggered 7402 | 694168 | 674231 | +3.0% |
| shared 7402 | 491972 | 486008 | +1.2% |
| standard 601 | 515884 | 513917 | +0.4% |
| standard 7320 | 408105 | 407673 | +0.1% |

Reproduce: `quarter.py <url of the candidate> standard:7310:small` and `quarter.py baseline standard:7310:small` (in `checks/review-s3-driver`, run inside `df-harness-runner`);
my starting-policy build is `checks/review-s3-driver/oracle.py` (`baseline_plan`), written from §14 and the O3 sentence, and agrees with `world_3.audit` on every quarter.
Seeds 601 and 7320 (+0.4%, +0.1%) differ from the builder's own report of a tie on 601, and could move with a different tie-break in the weight order; the other nine are not near a tie.
A third opinion on the baseline was asked of the modeler (message 872ae3f8) and had not arrived when this was written; if it differs from my losses, the finding is retested on that number.
Retest on a fix: these 11 seeds, the 87 passing small seeds, the 18 default/short/largest quarters, and the plan suites.

## Notes
- N1 (R39, R40 apply, not blocks): 289 MiB re-indented export refused; imports amid 50 clients up to 10.1 s on 1045332. Not remeasured here (files identical).
- N2: the planner change helped small fleets (builder's 601-616: 3 of 16 above or at baseline before, 1 after; mine: 4 of 33 above on 1045332, 11 of 98 here with different seeds, so the two are not directly comparable), but does not remove the weakness.
- N3: export amid 50 clients 0.986 s, export first after a fresh build 0.87 s: under 1 s with little margin.

## My own faults on first runs this round (disclosed)
- A shell quote error (`$s:small` read as a zsh modifier) made a cross-check run print nothing; rerun with `${s}`.
- plan3worst dense overran its time (my judge), killed by the tool timeout; a leftover runner container of mine was removed by name.
