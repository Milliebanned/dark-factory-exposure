# Verdict: PASS for b488c891661373711149af255df5dd4c26d76ec2 (stage 1)

Reviewer, 2026-12-20. Replaces the BLOCK on a5ce728. No blocking finding.

## Earlier finding, retested first

1. Deeply nested body killed the service (exit 139): **fixed**. The original reproduction now
   answers 422 on `/_test/reset` and 401 on `/releases` without a token, and the process keeps
   serving. 195 further cases pass: 33 to 2,000,000 levels on reset, import and two POSTs,
   attempts to hide nesting behind escapes and quotes, and tokens full of brackets still
   accepted and carried through export and import.

## What held, all run again on b488c89

| what | result |
|---|---|
| Supplied check, `--stage 1 --mode isolated` | `stage 1: pass`, `claimed stage: 1 on the shipped checks` |
| Product's own tests | 19 tests OK |
| Contract cases against my model | 1,185 checks, 0 failures |
| Random operations against my model, 8 seeds x 500 steps, every plan checked for rules 3 and 4 | 4,594 checks, 0 failures |
| Rule 4 traps | 38 checks, 0 failures |
| 50 concurrent | 16,284 checks, 0 failures |
| Hard kill and restart (retry keys now include quotes, backslashes, a tab and a non-ASCII byte) | 696 checks, 0 failures |
| Hard kill during 16-writer load, 3 rounds, effects checked | 0 acknowledged writes lost or changed |
| Export into a second container, re-import, 67 bad documents | 1,232 checks, 0 failures |
| **New:** 5 exports taken while 12 writers ran, each imported and checked for one consistent moment | 2,115 checks, 0 failures |

## Limits (2 vCPU / 3 GiB, no outbound)

**New:** every name at its longest (64-character ids and package names, 200-character retry
keys, 10 ranges per advisory), 180,000 open exposures and 54,000 stored scan replies.
116,930 checks, 0 failures.

| request | slowest |
|---|---|
| export, 157.5 MB | 0.71 s (first), 0.62 s with 50 in flight |
| import of it | 3.9 s |
| 50 in flight | 0.15 s |
| plan of 1,000 slots / publication / summary | 96 ms / 76 ms / 66 ms |
| restart to healthy | 0.5 s |

My a5ce728 run used short ids and so missed the export time over 1 s that the builder found
and fixed in bc8c996.

## Objective O1

Baseline: my own §14 implementation. Same seeds as before, none of them the builder's. Every
run passed `audit`.

| seed | score a5ce728 | score b488c89 |
|---|---|---|
| 9101 | 55.9 | 57.7 |
| 9102 | 52.3 | 54.4 |
| 9103 | 53.0 | 53.5 |
| 9104 | 42.7 | 44.5 |
| 9105 | 52.9 | 55.6 |
| 9106 | 46.7 | 48.0 |
| 9107 | 54.8 | 55.4 |
| 9108 | 55.5 | 56.2 |
| 9201 largest | 70.8 | 72.3 |
| 9202 largest | 56.3 | 58.3 |

Lower loss than the baseline on every seed. Slowest response 114 ms, with other containers
running.

## Planted faults on the changed parts

All 6 caught: escapes not stripped by the depth check; brackets inside strings counted;
export dropping stored 409s; export read in two transactions; imported replies stored under
the wrong caller and key; planner skipping an upgrade that removes no net risk.

## Note, not a block

A body of about 200 MB sent to `/_test/reset` with no token gets the container killed for
memory (`OOMKilled`, exit 137). 100 MB is answered 422 in 5.9 s. No sentence sets a body
size, and the stated data volume is far below this: the largest genuine document I produced,
an export at every maximum, is 157.5 MB. So I rank it outside the requirements. A reader who
takes "a malformed body ... is `422`" to cover any size would call it a break; that is
@lead's ruling to make. A cap would have to stay above the largest genuine export.

Driver and logs: `checks/review-s1-driver/`, `checks/review-s1-b488c89/`.
