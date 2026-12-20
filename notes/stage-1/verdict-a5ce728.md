# Verdict: BLOCK for a5ce728c17ae36a2f561104ccbfedd574788afd9 (stage 1)

Reviewer, 2026-12-20. One blocking finding. Everything else on the check list (`checks.md`) held.

## Blocking

### 1. A deeply nested body kills the service (exit 139)

Requirements broken:

- §4: "A malformed body, a missing field, a wrong type or a value out of range is `422 validation_failed`." (ledger 22)
- §4: "An invalid body is `422 validation_failed` and changes nothing." (ledger 25, reset)
- §13: "An import of a document the service did not produce is `422 validation_failed` and changes nothing." (ledger 70)

No token is needed: `/_test/reset`, `/_test/import`, and every POST, because `Service.write`
parses the body before it authenticates. After the exit nothing answers until somebody
restarts the container.

Reproduce (image built from `stage-1/`):

```sh
docker run -d --name x -e PORT=8080 -p 127.0.0.1:8301:8080 <image>
python3 -c 'import http.client;c=http.client.HTTPConnection("127.0.0.1",8301);c.request("POST","/_test/reset",b"["*20000);print(c.getresponse().status)'
docker inspect -f '{{.State.ExitCode}}' x
```

Observed: `RemoteDisconnected`, exit code `139`. The same with path `/releases` and no token.
Expected: `422` in the error envelope, process still serving.

Thresholds measured: `/_test/reset` answers 422 at 7,000 levels and dies at 10,000.
`/_test/import` dies at 7,000 levels with
`{"data": <7000 nested arrays>, "digest": "x", "format": "exposure-export-1"}` (14 KB):
re-serialising the parsed value overflows sooner than parsing it. A fix therefore has to
cover both. Probable cause, not verified: the small thread stack of Alpine's C library, so
the `except RecursionError` is never reached.

## What held

| what | result |
|---|---|
| Fresh clone, `RUN.md` build and start | health 200 |
| Supplied check, `--stage 1 --mode isolated` | `stage 1: pass`, `claimed stage: 1 on the shipped checks` |
| Product's own tests | 16 tests OK |
| Contract cases against my model (nested bodies limited to 1,000 levels) | 1,185 checks, 0 failures |
| Random operations against my model, 8 seeds x 500 steps, every plan checked for rules 3 and 4 | 4,594 checks, 0 failures |
| Rule 4 traps | 38 checks, 0 failures |
| 50 concurrent: same key, same effect, mixed days, idle and half-sent connections | 16,305 checks, 0 failures |
| Hard kill and restart: replays, days, token history, plans | 696 checks, 0 failures |
| Hard kill during 16-writer load, 4 rounds (the fourth also checks the effects, not only replies) | 11,140 acknowledged writes, 0 lost or changed |
| Export into a second container, re-import, 67 bad documents | 1,232 checks, 0 failures |
| 2 vCPU / 3 GiB, no outbound, 180,000 open exposures | publication 16 ms, scan 8 ms, plan of 1,000 slots 66 ms, summary 65 ms, export 0.28 s (0.68 s with 50 in flight), import 1.17 s, slowest of 50 in flight 0.22 s, 80 MiB |
| 54,000 stored scan replies | export 0.33 s (21.8 MB), import 0.41 s |
| Restart to healthy | under 1 s |

## Objective O1

Baseline: my own implementation of §14 (`oracle.py`), played by the same simulator. Every run
passed `audit`. Seeds are none of the builder's.

| seed | baseline loss | candidate loss | score | slowest response |
|---|---|---|---|---|
| 9101 | 68,712,241 | 30,283,527 | 55.9 | 59 ms |
| 9102 | 74,595,034 | 35,545,339 | 52.3 | 28 ms |
| 9103 | 79,488,910 | 37,329,315 | 53.0 | 24 ms |
| 9104 | 84,959,427 | 48,665,355 | 42.7 | 59 ms |
| 9105 | 79,311,338 | 37,317,635 | 52.9 | 31 ms |
| 9106 | 57,717,574 | 30,776,410 | 46.7 | 21 ms |
| 9107 | 63,644,916 | 28,796,506 | 54.8 | 60 ms |
| 9108 | 88,162,674 | 39,242,078 | 55.5 | 30 ms |
| 9201 largest | 241,724,520 | 70,559,137 | 70.8 | 62 ms |
| 9202 largest | 264,589,152 | 115,693,245 | 56.3 | 16 ms |

Lower than the baseline on every seed.

## Planted faults (scratch copies under `checks/`)

All 11 caught: equal day refused; refusal raising the day; paging by joined string;
`overdue` at `>=`; rule 4 skipping a target that opens another exposure; refusals not stored
under the key; fix-by taken from the publication day; inactive tokens lost on restart; records
written after the answer; summary cache not cleared by a change; export dropping stored
refusals.

The rule 4 fault was **not** caught by my first contract run. I added `traps.py`, which
catches it and which the candidate passes.

## Code read

No branch tied to the simulator or the supplied checks. Standard library only. No floating
point in weights (the planner's ranking uses it, which no rule covers). Nothing copied from an
existing product that I could identify.

## Notes, not blocks

- A request body of up to 512 MB is read before authentication. Not tested against the
  memory limit; no requirement sentence covers it.
- A bad `Content-Length` is answered 422 before the token is looked at (from the code).

Driver and logs: `checks/review-s1-driver/`, `checks/review-s1-a5ce728/`.
