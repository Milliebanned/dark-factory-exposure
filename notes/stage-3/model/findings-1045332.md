# Stage-3 model comparison on product commit 1045332

Reference model at `notes/stage-3/model/` (commits 84c2b68, 7524f9a; model-vs-model
stage 1/2/3 already matched). Product: `result/stage-3/` at
`1045332dc212a9cb101508befca0a2b934ccec94`, built by its Dockerfile, run on
`127.0.0.1:18300`; model on a verified free port (`19555`). HTTP only; no product
source read. Driver: `notes/stage-3/model/driver.py --stage 3`.

## Result: 50/50 seeds match

- Seeds 1-50, 234 steps each, 11,700 steps total, 0 differing status or body.
- 950 plan requests (19 per seed): `slots` 0, 1, 2, 3, 50, 1000; the dependency graph
  with `slots` 1, 2, 3 (rule 4 needs a bundle of 2 or 3 upgrades); 12 fuzz plans per
  seed; repeat/replay, already-planned, stale and bad-slots refusals.
- Every 201 plan from both sides was judged independently by `check_plan3`:
  rule 3 (windows, freezes, yanked, newer, released text, one per deployment+package,
  shared slots for wren/heron/crane, requirements of and on upgraded packages after
  all upgrades together) and rule 4 by `brute_set_closes` (enumerates all sets of
  upgrades of one deployment). No rule error on any product or model plan.
- 3,150 `as_of` reads (exposures, summary, deployment; boundary days, bad values,
  check order, team scoping, post-import history), release `requires` valid/invalid,
  `via` in exposures, export/import round trip, reset/import refusals: equal.
- Raw evidence: `checks/modeler-s3-1045332/out-<seed>.json`, `log-<seed>.jsonl`.

## Observation (not a semantic difference)

Under host contention (reviewer's parallel containers, load average ~6) the product
intermittently closed a connection without a response: one batch had 1/50 seeds hit
`RemoteDisconnected`, another 4/50 at arbitrary requests (`POST /_test/reset`,
`GET /exposures?limit=0`, `GET /deployments/d9?as_of=x`). Each failed seed passed in
isolation, and a clean 50-seed batch at 08:02 UTC had 0 drops. Worth a look in the
reviewer's limits/concurrency check, but no answer differed.

## Rulings and model fixes

None. No difference was found; the model was not changed.
