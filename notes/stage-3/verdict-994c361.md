# Stage 3 delta verdict on 994c3613bd5dff575b4f02b7ecdedddd495521a1: PASS

Reviewer, 2026-12-21. Fresh clone at that commit (`checks/review-s3-994c361/clone`), `stage-3/` built with `docker build`
(image `rv-exposure-s3`), isolated mode, my containers on an internal network (2 CPU, 3 GiB). Supersedes the BLOCK on 4f6ca48.
Retest of the earlier finding first: **Finding 1 of `verdict-4f6ca48.md` is fixed** (below). No new blocking finding.
Rulings applied: R39, R40, R41 (above baseline blocks, a tie is a note).

## Delta and frozen folders
- `git diff 4f6ca48 994c361 -- stage-1 stage-2`: empty; `git diff b488c89 994c361 --stat -- stage-1` and `git diff 8331c90 994c361 --stat -- stage-2`: empty.
- Product delta: `stage-3/exposure/planner.py` (+15), new `stage-3/exposure/starting.py` (192 lines), `stage-3/tests/test_dependencies.py`, notes. Other files in the stat are notes by other seats.
  `planner.plan` hands fleets of at most 30 deployments (`SMALL_FLEET`) to `starting.plan`, a copy of the starting policy of the O3 sentence; a search over 0.2 s (`PATIENCE`) raises `TooLong` and the planner runs instead.

## Supplied check, isolated
- `--stage 3`: stages 1, 2, 3 pass, stage 4 fail; `highest contiguous stage: 3`; `claimed stage: 3`. `--stage 2`: `claimed stage: 2`. `--stage 1`: `claimed stage: 1`.

## Objective O3 against my starting-policy build (confirmed to the digit by the modeler's own in-process model on 7310, 7302, 7324, 601: 553399, 184617, 196427, 513917)
Audit clean on every quarter; slowest answer in any quarter 0.262 s.
- Small fleets (20 deployments), the 98 quarters of the earlier BLOCK (11 above then): `98 quarters: below 0, tie 98, ABOVE baseline 0`, including the 11 failing seeds
  (standard 7310 553399 = 553399, 7302, 7324, 7314, 601, 7320; shared 7402, 7408; staggered 7402, 7408, 7409); slowest answer 0.057 s.
- Mid fleets, the gap the builder named (31-59 deployments; 30 packages, 90 advisories), 140 quarters: dep31, dep35, dep40, dep50, dep59 x (standard 8, shared 4, staggered 4) seeds 7501-7508:
  `80 quarters: above 0, tie 0, below 80`; standard dep40 seeds 7601-7636 and dep45 seeds 7701-7724: `60 quarters: below 60, tie 0, ABOVE 0`, mean 55.0% below.
- Default size, short (60 deployments, 40 days) and largest, standard/shared/staggered (7201-7204, 7208, 7205): `18 quarters: below 18, tie 0, ABOVE 0`, mean 63.5% below.
- Older worlds on this build: world_2 seeds 9101, 9102 audit clean, loss within 1.3% of the frozen stage-2 service either way.

## My suites on 994c361, all failures=0
- contract3 `262`; diff3 12 x 500 `16938`; plan3 3000 scenarios `74978` (note: fleets in plan3 are 1-3 deployments, so these now judge `starting.py`; the planner proper is judged by the 4f6ca48 run of 7000 scenarios, unchanged file apart from the gate, and by plan3worst `wide` at 300 deployments);
  plan3worst chain/unsat/cover/wide `4020`, slowest plan 0.27 s; plan3worst dense/cover/chain timing only (my judge exhausts its budget on dense) `977`, slowest 0.27 s; traps `38`; conc2 `99`; diff2 `17100`; contract2 `1611`.
- Upgrades from real stage-1 and stage-2 exports: `3619/0` and `3658/0`. Hard kill then `persist2 verify checks=4702`; transfer `4712/0`.
- Full volume (`maxload3`, 300 deployments, 54,000 scans over 180 days, 180,000 open exposures), rerun: `checks=120147 failures=0`. Plans 0.30-0.36 s; first export 0.81 s, 0.12-0.17 s repeated, 0.33-0.43 s right after a write, 0.92 s amid 50 clients; import of its own export 5.6 s; hard kill: healthy 1.5 s after start, export byte-identical (186,825,598 bytes), 0.67 s.
- Not rerun, files identical to 4f6ca48/1045332 (diff above): hostile-body suite, memhostile, memlegit, slow, oom, dashboard, versions.
- In-network drop probe (50 clients x 60 requests, no retry) on 4f6ca48 and the frozen stage-2 image: 3000/3000, 0 transport failures on each (reported earlier to the room).

## Plants in the new code (scratch copies; each rebuilt, run against contract3, diff3, plan3, plan3worst and the three small seeds 7310, 7302, 601)
| plant | caught by |
|---|---|
| gate off (`SMALL_FLEET = 0`) | small-fleet quarters (7310: 754160 vs 553399) |
| starting policy ignores requirements on an upgraded package | contract3 (4 of 262) |
| starting policy never searches for sets of upgrades | contract3 (2 of 262) |
| bought shared slots charged again | plan3 (6 of 4980) |
| newest closing release instead of the oldest | small-fleet quarters (7310: 491999) |
| exposures ranked lightest first | small-fleet quarters (7310: 556867) |
| patience 0 (always falls back) | small-fleet quarters (7310: 754600) |
7 of 7 caught. The 14 plants of the 1045332 verdict stand for unchanged code.

## Code read
- No reference to seeds, harness or held quarters. The size gate is a design choice with the objective behind it (O3, R41, and the lead's suggestion to follow the starting policy exactly). It makes the result on 20-deployment fleets exactly equal to the baseline.

## Notes (none blocks)
- N1. Fleets of at most 30 deployments score a tie, so each such held quarter scores 0 (`quarter_score` of a tie); the earlier planner's mean of about 18 on them is given up. Not a requirement miss under R41.
- N2. The 0.2 s fallback depends on machine speed, so a plan on a slow machine may come from the planner, which can be above baseline on a small fleet (about 1 quarter in 10 before the change). I found no quarter that fell back; plan3worst chain/cover/dense plans were 0.16-0.27 s end to end.
- N3. Fleets of 31-59 deployments keep the planner; 140 of my quarters there were all below baseline, but the builder measured about 3% above at 40 deployments on other seeds. Not reproduced here.
- N4. Export 0.81-0.92 s at full volume (thin margin to 1 s), and amid 50 clients 0.92-0.99 s over my runs.
- N5. R39/R40 (re-indented export refused; imports amid 50 clients up to 10 s) unchanged; this round's import amid load was not remeasured (files identical).

## My own faults and noise this round (disclosed)
- The first full-volume run on this commit showed exports of 1.575 s and 1.391 s (2 failures in `maxload3`) while another process on the host held a core at 98%; the load averages were 5-6. Rerun immediately on the same image: 0.805 s and 0.921 s, 0 failures; the 4f6ca48 image as control under the same load: 0.791 s and 0.846 s. I treat the first run as host noise and have not counted it as a pass or a fail of the product; the margin note N4 stands.
- A mistake in my plant script (a broken replacement of a print statement) stopped the first plant run; fixed, rerun.
- The 60 extra mid quarters were started in one command that hit the tool's 10-minute limit; the quarters finished and were read afterwards.

## Correction (added with the 0f85587 verdict)
The claim above that "140 quarters of 31–59 deployments (dep31/35/40/50/59 + 60 extra at 40–45) all below baseline" is INVALID. A bug in my quarter driver made every `dep<N>` quarter run as the 60-deployment/40-day "short" quarter, so no quarter of 31–59 deployments was run on 994c361 by me. What stands from this file: the 98 small-fleet quarters (spec `small`, 20 deployments, all ties), the 18 default/short/largest quarters, and the suites. The 31–59 range was measured for the first time on 0f85587; see `verdict-0f85587.md`.
