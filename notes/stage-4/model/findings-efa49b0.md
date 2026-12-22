# Stage 4 model comparison on efa49b0

Revision compared: `efa49b0acb5847e242e894b9ed5a85e81259df0d` (builder's stage-4 commit
"replay faster", product only in `stage-4/`; this was a pre-handoff check, not yet named
the candidate). Built in a fresh clone at `/tmp/modeler-s4-efa49b0`, docker image
`mdl-s4-efa49b0`, run with `-e PORT=8080` published on 18430, over HTTP only.

Command: `checks/modeler-s4-efa49b0/run` equivalent, seeds 1-50, stage 4 driver at
result commit fd7ed8a plus the model hotfix below (uncommitted before this commit):
`driver.py --model http://127.0.0.1:19430 --product http://127.0.0.1:18430 --seed N --stage 4`.

Result: 50/50 seeds match, 376 steps each (18,800 request/response comparisons), no
divergence and no dropped connection. Logs and outputs are in `checks/modeler-s4-efa49b0/`
(not in the result repository). The lock was released at 15:32 UTC.

Model hotfix found by this run and committed with this note: `POST /deployments/{id}/scans`
returns the deployment record at the highest accepted day (current state, latest scan by
day with `last_scan_day` = highest scan day), not a replay as of the late scan's own day.
Product behavior agrees with requirements lines 61/65/131-132.

Covered by the driver: stage-1..3 contract and fuzz steps, amendments/withdrawal, exploited
`since`, late scans up to 14 days and stale beyond, `known` validation and replay cutoffs,
acceptances/expiry/plan exclusion, own export/import and post-import probes over `as_of`/`known`.
Not covered by this run: the given harness's stage-3 import floor probe, hard-kill restart,
and multi-client stress (left to the reviewer's check list).
