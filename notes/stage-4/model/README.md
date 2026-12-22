# Stage 4 independent reference model and seeded differential driver

`model.py` is the modeler's independent Python reference for stage 4 (extended from the
stage-3 model at `fe3bd15`), written from `notes/stage-4/requirements.md`, `ledger.md` and
`rulings.md` only (never from product source). `driver.py` is the seeded differential driver.
`versions.py` is unchanged from stage 3.

## Running
```
cd result/notes/stage-4/model
PORT=8401 MODEL_STAGE=4 python3 model.py &     # model (or product) instance
PORT=8402 MODEL_STAGE=4 python3 model.py &     # second instance for model-vs-model
python3 driver.py --model http://127.0.0.1:8401 --product http://127.0.0.1:8402 --stage 4 --seed 1
```
The driver resets both services, runs the stage-1..3 contract and fuzz steps, then the
stage-4 steps, compares every response (with plan responses checked by `check_plan` and
export/import treated specially), and prints either `{"status":"match"}` or the first mismatch.
Model-vs-model seeds 1-5 pass (376 steps each) at this commit.

## Stage-4 coverage added
- Event-sourced moments (`events`, `next_seq`) with replay for `as_of` and `known`
  (cutoff at the first accepted request whose `day` exceeds `known`; exploit flags apply to
  every covered moment from their `exploited_day`; late scans replay retroactively by logical
  day, ties by acceptance order).
- Amendments (`/advisories/{id}/amendments`) and withdrawal (`/withdrawal`): body validation,
  idempotency/replay/reuse, stale_time, withdrawn 409, range/severity effects on exposures and
  fix_by, `amended_day`/`withdrawn_day` on advisory views, history reads.
- Exploited `since`: validation, `before_publication`, already_exploited, retroactive weighted
  risk and exploited_open across as_of; 409 on withdrawn.
- Late scans up to 14 days below highest (200, highest unchanged) and 15+ days (409
  stale_time), repeated-key handling, retroactive as_of reads, known excluding requests
  accepted after the first future-day request.
- `known` validation on `/exposures` and `/summary` (requires `as_of`; range; plain digits;
  checked after as_of; ignored on `/deployments`), comparison across (as_of, known) including
  late scans/amendments/withdrawals/flags/acceptances.
- Acceptances: roles/404/409/422/stale/replay/reuse, `until < day`, `not_exposed` for unknown
  advisory or non-open exposure, accepted_until (highest covering until), weight 0, not overdue,
  expiry as_of and overlapping acceptances, plans leave accepted exposures off.
- Own export/import round trip plus post-import probes over as_of/known.

## Notes / open interpretation risks for the report
- `known` cutoff is by acceptance order of requests (highest accepted day / history of requests),
  not by the logical `day` field of a late scan. With late scans accepted after a later-day
  request, they are therefore hidden by a `known` that is below the later request's day.
- R47-R50 are applied: a late scan answers with the current deployment record; accepted
  exposures stay in lists/counts with weight and overdue 0; a closed exposure that holds again
  is a new exposure; flag refusal order is withdrawn, before_publication, already_exploited.
- Stage-3 import floor: model supports legacy stage-1..3 export payloads (`from_payload`
  reconstructs events and sets `history_floor` to the legacy highest day); the driver's own
  leg is stage-4 export -> stage-4 import, so a separate stage-3 import probe is left for the
  full check suite.
