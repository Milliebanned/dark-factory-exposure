# Stage 3 delta verdict on 0f85587171c637d8de5a8aad65815ce4123b9e3a — BLOCK

Revision: `0f85587171c637d8de5a8aad65815ce4123b9e3a` (fresh clone, `checks/review-s3-0f85587/clone`, built isolated).
Verdict: **BLOCK** — one finding (O3, R41/R42): a seed above the starting policy's loss.

## Finding 1 (blocking): fleets of 59 deployments can fall back to the planner and lose more than the starting policy
Requirement: ledger O3 / lead R41–R42 — "loss below the stage-3 starting policy on every seed and profile … a seed above the starting policy's loss BLOCKS … held quarters can have any fleet size up to 300 deployments, so 31–59 occurs; O3 applies at every size."
Reproduction (3 of 3 replays, isolated service, host load ~12):
`quarter.py <service> staggered:11000:b59` (builder-style quarter: 59 deployments, 3 teams, 39 packages, 177 advisories, staggered profile, seed 11000)
- candidate 0f85587: loss **5995571** (slowest answer 0.208 / 0.232 / 0.223 s)
- starting-policy build (my baseline, confirmed against the modeler's on 4 other seeds): loss **5984401**
- candidate with `PATIENCE = 60.0` in `starting.py` (scratch copy `checks/review-s3-0f85587/plants/patient`, not in the repo): loss **5984401** (tie), slowest 0.259 s.
Cause (confirmed by the patience experiment): at 59 deployments the starting policy needs 0.2–0.26 s on some days; `starting.plan` raises `TooLong` after `PATIENCE = 0.2`, `planner.plan` falls back to `_Plan`, whose choices cost more over the quarter. The gate (`SMALL_FLEET = 59`) is therefore not enough at the top of its range, and the result depends on host load (a grader on slower or busier hardware will fall back more often, at any size close to the gate, not only 59). Standard b59 shows the same mechanism in the other direction.
Suggestion (builder's choice, not a requirement): make the starting-policy path complete rather than time out — e.g. raise `PATIENCE` towards the answer limit (answers were ≤0.26 s with unlimited patience), or lower the gate where the starting policy no longer finishes quickly, and re-measure at 50–59 on a loaded host.

## Commands and results
Diff: `git diff 994c361 0f85587` = `SMALL_FLEET` 30→59 in `stage-3/exposure/planner.py`, docstring, `notes/stage-3/builder-seeds.md` only. `git diff 994c361 HEAD -- stage-1 stage-2` empty; stage-1 vs b488c89 and stage-2 vs 8331c90 empty.
- Supplied check, isolated: `harness run --track exposure --repo clone --stage 3 --mode isolated` → stages 1,2,3 pass, 4 fail; "highest contiguous stage: 3 / claimed stage: 3". `--stage 2` → claimed 2; `--stage 1` → claimed 1 (`log/harness.txt`).
- Suites: contract3 `checks=262 failures=0`; diff3 8×500 `11235/0`; plan3 1500 scenarios `37331/0`; plan3worst `4020/0` (slowest plan 0.33 s); traps `38/0`; conc2 `99/0`.
- Hard kill at full volume: healthy 1.6 s after restart, export byte-identical (186,825,538 bytes), 0.57 s. maxload3 `checks=120147`, failures only in timing under host load (see notes).
- Small fleets (spec `small`, 20 deployments, 98 quarters; `log/small.txt`): standard 64 tie / 0 above, shared 17 tie / 0 above, staggered 17 tie / 0 above; slowest answer 0.201 s.
- 18 default/short/largest quarters (`log/big.txt`): 18 below baseline, 0 above, 0 broke; slowest 0.375 s; mean change −63.5%.
- O3 at builder-style sizes against my starting-policy build (`log/o3-all.txt` plus below; `q/o3-*.jsonl`), seeds not in builder's list unless stated:
  - standard b35/b40/b50, builder's seeds 10000–10059: 60 tie each at b35 and b40; b50 59 tie + 1 below (10039, 6268628 vs 6273339, a 0.2 s fallback); 0 above.
  - b35: shared 25 tie, staggered 25 tie (seeds 11000–11024), 0 above. b50: shared 25 tie, staggered 25 tie, 0 above.
  - b59 (seeds 11000–11024): shared 25 tie 0 above; standard 24 tie + 1 below, 0 above; **staggered 24 tie + 1 ABOVE (11000)** = Finding 1.
  - b60, b80 (60/80 deployments, planner path): standard, shared, staggered 25 seeds each, all below, 0 above. standard b100: 21 compared (baseline slow), all below, 0 above. Slowest answers 0.17–0.18 s.
  - NOT run: shared and staggered at 100 deployments, standard b100 beyond 21 seeds, 36–58 other than 40 and 50.
- Timings: export 0.81–1.04 s at full volume under load (control image same), import 5.6–6.8 s alone (one 10.2 s under heavy contention): notes N4 / R40, unchanged by this revision.

## Notes (no blocking sentence)
- The earlier PASS on 994c361 and the claim about 31–59 deployments: corrected in `verdict-994c361.md` (driver bug on my side).
- Plants: the gate-constant change is a one-constant diff covered by the 994c361 plant q1 (gate off), 7/7 caught; not re-run here.
- diff2/contract2/persist/upgrade3 were not re-run on this revision (files unchanged vs 994c361, where they passed).

## My own faults this round (disclosed)
- Quarter driver size bug (all `dep<N>`/first `b<N>` results voided, `q/void*`).
- Several quarter processes shared one service (401 errors) — voided, rerun alone (standard big 18/18 and small 98/98 above are the clean reruns).
- One 1.066 s answer (b50, 10038) while ~12 of my containers ran: replayed 3× alone, slowest 0.02–0.03 s, same loss.
- Two commands refused by the auto-mode classifier (parallel launch after I had said no containers; bulk container removal); removed containers by exact name afterwards. Lock released; my containers removed.
