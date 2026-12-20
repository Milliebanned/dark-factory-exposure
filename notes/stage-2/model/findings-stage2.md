# Stage-2 model vs builder product (interim)

Candidate: builder commit `41a63e0` (main, not yet named in a handoff message when tested;
includes dashboard commit `5fc62d4`). Tested 2026-12-20 15:07 UTC from outside only: image
built from `stage-2/`, container on 8291, model (`MODEL_STAGE=2`) on 8292, driver
`notes/stage-2/model/driver.py --stage 2`.

Result: seeds 1-15 each `{"status": "match"}`.

Scope of the comparison (driver):
- every request: status, and for successes the response body; errors compared by code only.
- plans checked for rules 3, 4 and 59 from the model's exported state, and plan bodies compared.
- export/import: each service's own export re-imported into itself and compared.
- `GET /dashboard`: status 200 only (page contents and browser behaviour are not covered here).

An earlier WIP commit `482e111` lacked `/dashboard` (404) and otherwise matched seeds 1-3 up
to that step; superseded by `41a63e0`.

Model evidence: model-vs-model stage 2 `{"status": "match", "steps": 139}`, stage 1 120 steps,
world_2 and world_1 audit passes; see `README.md` and `findings-stage1.md`.

## Handoff commit 264a5d4 (stage-2 final handoff)

Candidate: builder handoff `264a5d4ccff26fceba50ced533e05c67c36a0aba` (stage-2/), built
from its `RUN.md` only (archive in `checks/modeler-s2-264a5d4/`, image `mdl-s2-264a5d4`,
container on 8293; model `MODEL_STAGE=2` on 8294). Tested 2026-12-20 15:20 UTC from outside
only, product source not read.

Result:
- candidate `python3 -m unittest discover -s tests`: 32 tests OK.
- driver `--stage 2`, seeds 1-20: each `{"status": "match", "steps": 139}`. Same scope as
  above (status, success bodies, error codes, plan rules 3, 4, 59 and plan shape,
  export/import round-trip; `/dashboard` 200).
- targeted check of the 264a5d4 export-sharing change (reset small state; 8 concurrent
  `GET /_test/export` all 200 and identical; release `1.0.0` then export differs; import
  the first export then export matches it; `/summary` equal): product and model agree on
  every field.

No divergence on this revision.

## Fix candidate 8331c90 (after BLOCK on 264a5d4)

Candidate: `8331c90a49c59ee8e9b3e8c8d109ad6b80ff0bea` ("bound the memory any request
body can take"; stage-1/ unchanged), built from its `RUN.md` only (archive in
`checks/modeler-s2-8331c90/`, image `mdl-s2-8331c90`, container on 8295; model stage 2 on
8296). Tested 2026-12-20 16:36 UTC from outside only, product source not read.

Result:
- candidate `python3 -m unittest discover -s tests`: 38 tests OK (1 skipped).
- driver `--stage 2`, seeds 1-20: each `{"status": "match", "steps": 139}` (same scope;
  `/dashboard` 200).
- targeted 8-way concurrent-export / mutation-freshness / import / summary check: product
  and model agree on every field.

No divergence on this revision. (The reviewer's three body-memory findings are outside
this differential comparison; they are retested by the reviewer.)
