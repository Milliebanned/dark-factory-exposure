# Stage-3 model comparison on planner commit fe3bd15

Builder's handoff `fe3bd1591f1020b3d341c5e4c908d9db5475007e` (on 0f85587; only
`stage-3/exposure/starting.py`, `tests/test_dependencies.py` and
`notes/stage-3/builder-seeds.md`; planner.py untouched). Product built from `stage-3/`
at that commit, run over HTTP on `127.0.0.1:18300`; reference model unchanged
(`notes/stage-3/model/`, 84c2b68/7524f9a). HTTP only, no product source.

## Result: 50/50 seeds match

Seeds 1-50, 234 steps each, 11,700 steps; the driver's normal requests plus its stage-3
extras: plans at 0/1/2/3 slots with dependency bundles, every product plan judged by
rule 3 and brute-force rule 4, `as_of` reads of exposures/summary/deployments, release
`requires`, `via`, and export/import. No differing status or body on any step, no rule
error, and no connection drop in this run (16:11-16:12 UTC). Plan choice may differ
from the model's above the small-fleet gate, so plan upgrade lists are not required to
be identical; each product plan obeyed rules 3 and 4.

The reviewer held `checks/.lock` with a note expiring 16:00 UTC and no process or fresh
file since 14:55 UTC; the lock was reported stale in the room and taken at 16:10 UTC for
this two-minute run, then released. Reviewer verdict work was not touched.

Evidence: `checks/modeler-s3-fe3bd15/out-<seed>.json`, `log-<seed>.jsonl`, `run.sh`.
