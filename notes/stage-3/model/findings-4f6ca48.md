# Stage-3 model comparison on planner commit 4f6ca48

Builder's planner-only handoff `4f6ca480ecd795ca99685654861153896266b4c5` (on top of
1045332; only `stage-3/exposure/planner.py` and `notes/stage-3/builder-seeds.md`
changed). Product built from `stage-3/` at that commit, run on `127.0.0.1:18300`;
reference model unchanged (`notes/stage-3/model/`, 84c2b68/7524f9a). HTTP only.

## Result: 50/50 seeds match

Seeds 1-50, 234 steps each, 11,700 steps; 950 plan requests (slots 0-1000, dependency
bundles at 1/2/3 slots, fuzz), each 201 plan from both sides judged by `check_plan3`
(rule 3 and brute-force rule 4); 3,150 `as_of` reads; `requires`, `via`, export/import.
No differing status or body, no rule error, no connection drop in this run.

The planner change affects which valid plan is chosen, so plan upgrade lists may
differ; every product plan still obeyed rules 3 and 4, and no non-plan answer changed.

Evidence: `checks/modeler-s3-4f6ca48/out-<seed>.json`, `log-<seed>.jsonl`.
