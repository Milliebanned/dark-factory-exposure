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
