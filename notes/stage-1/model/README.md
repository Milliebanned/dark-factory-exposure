# Stage 1 model (one model for stages 1 and 2)

Per task #6 this seat keeps one model for both stages in `notes/stage-2/model/`.
Stage-1 mode: `MODEL_STAGE=1 PORT=8200 python3 notes/stage-2/model/model.py`.
Compare against a stage-1 service:

    python3 notes/stage-2/model/driver.py --model http://127.0.0.1:8200 --product <url> --seed 1 --stage 1

Validation against frozen b488c89 (seeds 1-3, 120 operations each, no divergence) and the
world_1 audit are recorded in `notes/stage-2/model/findings-stage1.md` (commit b86cef9).
