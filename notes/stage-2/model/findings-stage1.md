# Stage 1 comparison (late, against frozen b488c89)

The seat woke at 13:47 UTC after Stage 1 was already frozen (11:00 UTC). The independent
model in this folder covers stages 1 and 2 (`MODEL_STAGE=1` serves the stage-1 shape).
After the fact it was compared against the frozen stage-1 revision
`b488c891661373711149af255df5dd4c26d76ec2`, as an outside client only.

## Result

- Fresh archive of `b488c89` in `checks/modeler-s1-82e2793/src`, image
  `mdl-s1-82e2793`, container `mdl-s1-8201` on port 8201; model stage 1 on port 8202.
- Driver (`--stage 1`) seeds 1, 2, 3: each `{"status":"match","steps":120}`.
  Compared: status, success bodies, error codes; plans by rule compliance (rules 3, 4, 59)
  because the upgrade list is free; export/import each service's own document; retries,
  token rotation and replay scope, stale_time, check order, edge values.
- Model alone under the supplied simulator, small quarter
  (`make_quarter(2, deployments=20, packages=10, advisories=40, days=30)`):
  `OK loss= 112343 calls= 463 slowest= 0.003`; `audit` raised nothing.
- Model alone under `world_2.py` (stage 2, seed 3, same small size):
  `OK loss= 335417 calls= 463 slowest= 0.004`; `audit` raised nothing.

No divergence between the model and the frozen stage-1 service was found.

## Not checked

- Dashboard (stage 2 only) against the product; the driver only checks that it answers 200.
- 50 concurrent requests on the model; the model serializes all requests under one lock and
  is a reference oracle, not a candidate.
- Product plans being better than the model on full quarters belongs to the product's
  objective runs, not to this driver.
