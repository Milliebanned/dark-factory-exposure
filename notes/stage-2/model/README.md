# Exposure independent reference model (stages 1 and 2)

Written from `notes/stage-2/requirements.md`, `notes/stage-2/ledger.md` and
`notes/stage-2/rulings.md` only. It does not read product source.

## Files

- `versions.py` — version parsers and orders for plain, wren, heron, crane.
- `model.py` — HTTP service with all stage-1 endpoints plus yanks, freezes, ecosystems
  and a dashboard. `MODEL_STAGE=1` serves the stage-1 shape (plain only, no stage-2
  routes, no `ecosystem` field). Planner is the §14 starting policy.
- `driver.py` — seeded differential driver: sends the same sequence to the model and a
  product URL and compares status and body (error code only), checks plan rule compliance
  for plans that differ, and round-trips export/import.

## Run the model

    PORT=8200 python3 model.py                  # stage 2
    MODEL_STAGE=1 PORT=8200 python3 model.py    # stage 1

## Run the driver

    python3 driver.py --model http://127.0.0.1:8200 --product http://127.0.0.1:8300 \
        --seed 1 --stage 2 --log /tmp/driver-seed1.jsonl

`--log` writes every request step in order; the failing step index and both answers are
printed as JSON.

## Checked

- `versions.py` table of orders and accept/refuse cases for all four ecosystems.
- driver model-vs-model: stage 2 `{"status":"match","steps":139}`, stage 1
  `{"status":"match","steps":120}`.
