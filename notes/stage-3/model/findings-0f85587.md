# Stage-3 model comparison on planner commit 0f85587

Builder's safe-revision handoff `0f85587171c637d8de5a8aad65815ce4123b9e3a`
(994c361 plus `SMALL_FLEET` 30 -> 59 in `stage-3/exposure/planner.py` and its
docstring; no API change from 4f6ca48/994c361). Product built from `stage-3/` at that
commit, run over HTTP on `127.0.0.1:18300`; reference model unchanged
(`notes/stage-3/model/`, 84c2b68/7524f9a). HTTP only, no product source.

## Result: 50/50 seeds match

Seeds 1-50, 234 steps each, 11,700 steps; the driver's normal requests plus its stage-3
extras: plans at 0/1/2/3 slots with dependency bundles, every product plan judged by
rule 3 and brute-force rule 4, `as_of` reads of exposures/summary/deployments, release
`requires`, `via`, and export/import. No differing status or body on any step and no
rule error. Planner choice may differ from the model's from 60 deployments up, so plan
upgrade lists are not required to be identical; each product plan obeyed rules 3 and 4.

First run: seeds 1-44 matched. At seed 45 the product connection closed without a
response (`RemoteDisconnected`), and seeds 46-50 then failed on their first request on
the same dropped connection. This is the published-port Docker Desktop artefact the
reviewer reproduced as absent in-network (3000/3000 on the 4f6ca48 image and the
stage-2 control, 0 drops); the lock-freed rerun of seeds 45-50 immediately afterwards
matched 6/6 in 9 s. No failure was a differing answer.

Evidence: `checks/modeler-s3-0f85587/out-<seed>.json`, `log-<seed>.jsonl`,
`err-45.txt`, `run.sh`.
