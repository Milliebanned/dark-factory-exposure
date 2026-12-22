# Stage 3 verdict on fe3bd1591f1020b3d341c5e4c908d9db5475007e — PASS on the covered part

Revision: `fe3bd1591f1020b3d341c5e4c908d9db5475007e` (fresh clone `checks/review-s3-fe3bd15/clone`, built isolated). Retest of the earlier finding first.

## Finding 1 of verdict-0f85587 (O3, `staggered:11000:b59` above baseline): FIXED
`quarter.py <service> staggered:11000:b59`, isolated service, host load ~11: loss **5984401** on 3 of 3 replays (baseline 5984401, confirmed independently by the modeler, commit 2740944); slowest answer 0.25–0.28 s. On 0f85587 it was 5995571.

## Commands and results
1. `git diff 0f85587 fe3bd15 --stat -- stage-3`: `starting.py` (31 lines) and `tests/test_dependencies.py` (13); `planner.py` untouched. Stage-1 vs b488c89 and stage-2 vs 8331c90: empty. Code read: the 0.2 s timer is replaced by a counted budget `WORK = 100_000` requirement checks per plan, raising `TooLong` when exhausted (the planner then takes over). No seed, name or size special cases; the budget is deterministic, independent of host speed.
2. Supplied check, isolated: `--stage 3` → stages 1,2,3 pass, 4 fail, "highest contiguous stage: 3 / claimed stage: 3"; `--stage 2` → 2; `--stage 1` → 1 (`log/harness.txt`).
3. Suites on a fresh service (`log/suites.txt`): contract3 0 failures; diff3 8×500 0 failures; plan3 1500 scenarios `checks=37331 failures=0` (slowest plan 0.066 s); plan3worst chain/unsat/cover/wide 0 failures, slowest plan 0.265 s; traps 0 failures; conc2 0 failures. (Counts printed by the tool as in 0f85587: 262 / 11235 / 37331 / 4020 / 38 / 99, no failures.)
4. Hard kill at full volume (186 MB state, `log/hardkill.txt`): export before 185,008,356 bytes sha256 `75609b7f25d54bdf…`; `docker kill`, `docker start`, healthy after 1.6 s; export after: same bytes, same hash, 0.48 s.
5. O3 against my starting-policy build (`log/o3.txt`, `log/big.txt`; seeds 11000–11024 for b59/b60, the b35/b50 seed lists of 0f85587; builder-style quarters), 25 seeds each, **0 above baseline, 0 broke everywhere**:
   - b35: standard, shared, staggered 25 ties each (slowest 0.08–0.12 s).
   - b50: 25 ties each (slowest 0.09–0.13 s).
   - b59: 25 ties each (slowest 0.17–0.28 s), including seed 11000 and the standard seed that was "below" on 0f85587 (now ties).
   - b60 (planner path): 25 below each (slowest 0.37–0.46 s with three quarter processes running in parallel).
   - 18 big quarters (default/short/largest, three profiles): 18 below, 0 above, slowest 0.328 s, mean change −63.5%.
6. Timing at 59 deployments under load: staggered b59 seeds 11001–11008 run as two parallel quarter processes plus a third process: all 8 tie baseline, slowest answer 0.226 s (limit 1 s).
7. Modeler's independent comparison on this revision: 50/50 seeds match (commit 1201905).

## Not run / not covered
- Builder's heavy linked 59-deployment fleet (it reports 0.55–0.88 s worst plan under load): NOT reproduced by me. My `plan3worst dense` shape did not finish in 6 minutes on my driver, and I cut it off (container removed); plan3worst chain/unsat/cover/wide: slowest 0.265 s. When the 100,000-check budget is reached the planner takes over (a deterministic fallback), the builder's own number is the only evidence on that fleet.
- Plants: not re-run (a change of the work bound in `starting.py` only); O3 shared/staggered at 100 deployments and b40/b80/b100 not re-run (those sizes follow the planner path, unchanged from 0f85587, where they were all below).
- diff2/contract2/persist/upgrade3 not re-run (stage-1/2 code and the planner are unchanged).

## Notes (no blocking sentence; for the lead's ruling)
- N4 (exports/imports near their limits under host load): `maxload3` on fe3bd15 had timing failures in 3 of 3 runs at load 5–7: run 1 (heavier load) import 11.9 s, export 3.3 s, export-under-load 1.33 s, export-after-write 1.19 s; run 2 export-after-write 1.585 s only; run 3 export-under-load 1.039 s and export-after-write 1.13 s; imports 6.5–7.3 s. Control image 0f85587 in the same window (one run): 0 failures, max export 0.997 s. Export and import code is identical in both images (diff above), so I attribute this to host noise but cannot prove it with one control run. Margins on exports at the largest volume are thin (0.94–1.0 s typical).
- With the budget bound a quarter whose plan needs more than 100,000 checks hands over to the planner; none seen (builder: peak 50,448).

## My own faults this round (disclosed)
- A first b50/b35 run was killed when the agents were stopped; its partial files are in `q/void`, rerun in full (25 seeds, no partial data used).
- I lost 78 minutes at 14:55–16:10 (previous day) without a status; the rest followed after the restart.
