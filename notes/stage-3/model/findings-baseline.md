# Independent starting-policy loss on four small-fleet quarters

Third opinion asked by the reviewer (message 872ae3f8), computed with the modeler's own
stage-3 model state and starting-policy reading (notes/stage-3/requirements.md), in-process,
no HTTP, no product source, no lock, `nice -n 19`. The model's own planner brute-forces
closing sets and is too slow on these quarters, so the starting-policy walk and its
fewest-upgrade closing-set search were written directly from the requirement text in
`checks/modeler-s3-baseline/baseline.py` and run over the supplied `world_3`.

Small fleet: `make_quarter(seed, profile="standard", deployments=20, teams=3, packages=20,
advisories=60)`. Quarter played with `World(q, model_service, 3).play()` and
`world_3.audit(world)`.

| quarter | modeler baseline | reviewer baseline | candidate 4f6ca48 |
| --- | --- | --- | --- |
| standard 7310 | 553399 | 553399 | 754160 (+36.3%) |
| standard 7302 | 184617 | 184617 | 214026 (+15.9%) |
| standard 7324 | 196427 | 196427 | 222723 (+13.4%) |
| standard 601 | 513917 | 513917 | 515884 (+0.4%) |

All four agree exactly with the reviewer's numbers; none is a tie-break difference. The
candidate is above baseline on all four, so the reviewer's O3 finding on these seeds stands.

Evidence: `checks/modeler-s3-baseline/losses.jsonl`, script
`checks/modeler-s3-baseline/baseline.py`.
