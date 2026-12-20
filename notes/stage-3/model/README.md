# Exposure independent reference model (stages 1, 2 and 3)

Written from `notes/stage-3/requirements.md`, `ledger.md` and `rulings.md` (which carry
the stage-1 and stage-2 text and rulings) only. It does not read product source.

## Files

- `versions.py` — version parsers and orders for plain, wren, heron, crane.
- `model.py` — HTTP service with the stage-1/2 endpoints plus release `requires`,
  top-level `via`, `as_of` history for exposures, summary and deployments, the stage-3
  plan rules (rule 3 with requirements, rule 4 by exact smallest closing sets) and the
  stage-3 starting policy. `MODEL_STAGE=1|2|3` selects the service shape (default 3).
- `driver.py` — seeded differential driver: sends the same sequence of operations to the
  model and a product URL, compares status and body (error code only), checks plan rules
  for plans that differ, and round-trips export/import. For stage 3 it adds release
  `requires` (valid and invalid), dependency scans, `as_of` history queries with bad
  values, plans at 1, 2, 3 slots on a dependency graph, same-day history changes and
  post-import history. `check_plan3` validates rule 3 and rule 4; rule 4 is judged by
  brute-force enumeration of all sets of upgrades on the small driver states
  (`brute_set_closes`), independent of the model's own `find_min_set` policy search.

## Run the model

    PORT=8200 python3 model.py                  # stage 3 (default)
    MODEL_STAGE=2 PORT=8200 python3 model.py    # stage 2
    MODEL_STAGE=1 PORT=8200 python3 model.py    # stage 1

## Run the driver

    python3 driver.py --model http://127.0.0.1:8200 --product http://127.0.0.1:8300 \
        --seed 1 --stage 3 --log /tmp/driver-seed1.jsonl

## Checked (model alone)

- model-vs-model stage 3 seeds 1-20: `{"status":"match","steps":234}` each; stage 2 seed
  1-2 `139` steps; stage 1 seed 1 `120` steps. Stage-3 extra plans use fresh days so
  earlier seeded plans never collide.
- Dependency example (app/worker require libz): plans with slots 0/1 leave the exposure
  open (no set fits), slots 2 close it with `{app 2.0.0, libz 1.2.0}`, slots 3 add
  `worker 2.0.0` for the second exposure; `via` is `["app","worker"]`.
- `check_plan3` rejects a plan that leaves an allowed closing set unused (rule 4) and
  one whose upgraded `libz 1.2.0` breaks `app 1.0.0`'s requirement (rule 3).
- Importing a stage-2 model export into stage 3 sets the history floor to its highest
  day: `as_of` below is 422 on summary, exposures and deployment; the floor survives the
  service's own export/import; the imported state serves history at and above it.
