# Stage 4 check list (reviewer)

Written before any stage-4 product code was opened. Sources: `requirements.md` (stage 4 text),
`ledger.md` (lines 1-144, O4), `rulings.md` (R1-R46), stages 1-3 texts, and `world_4.py` / `held.py`
as measuring tools only (not product code).

## How a candidate is run
- Fresh clone at the named commit under `checks/review-s4-<commit>/`; `stage-4/` built by its own `RUN.md`;
  `git diff fe3bd15 <commit>` empty for `stage-1/`, `stage-2/`, `stage-3/` (frozen).
- Supplied check: `--stage 4` says `claimed stage: 4`; `--stage 3`, `--stage 2`, `--stage 1` still claim theirs (isolated).
- Probes at 2 CPU / 3 GiB on an internal network; one heavy job at a time under `checks/.lock`.
- Every command and result goes into the verdict.

## A. Stages 1-3 carried over
Stage-3 suites (contract, random comparison, concurrency, plans judged by rules 3 and 4, as_of, import of
stage-1/2 documents, hard kill, hostile bodies) against `stage-4/`, with the stage-4 changes accounted for
(late scans, accepted exposures). Stage-3 import keeps working.

## B. Amendments and withdrawals (121-124, 129, R45, R46)
- Body: `day` plus at least one of `ranges` / `severity`; neither, extra field, bad ranges (0 or 11, introduced
  not older than fixed), severity out of 0..100 or non-integer: 422. Order of checks as R45 (401, 403, 404 unknown
  advisory, 422, key, stale_time, 409 withdrawn). Idempotency-Key required, replay identical, reuse 409.
- Record shows current `ranges`, `severity`, `amended_day`, `withdrawn_day` (null otherwise), on every read of an advisory
  (including after restart/export/import).
- Exposure follows amendments: a range change opens/closes exposures on the amendment's day; a closed one that holds
  again is new; `fix_by` follows severity on the day read (`as_of` too); withdrawal exposes nothing; amend/withdraw/flag of a
  withdrawn advisory is 409 withdrawn.

## C. Exploited since (125)
`since` integer 0..flag day; booleans, strings, negative, above `day`: 422; `since` < published_day: 409 before_publication;
`exploited_day` = since or day; already flagged 409 already_exploited; weights use the new exploited_day on every day read.

## D. Late scans, moments (126-132, R44)
- Scan day 0..14 below the highest day accepted (200, highest not lowered); 15 below 409 stale_time; every other request
  below the highest stays 409. A repeated key is recognised before stale_time.
- Several scans of one deployment out of order: runs what the last scan up to the moment reported; `last_scan_day` highest;
  exposures opened/closed on the days of the scans; `opened_day` of an exposure is its first moment; days equal ordered by acceptance order.
- Reads of the past (`as_of`) show late scans retroactively; summary likewise.

## E. known (133, 134, 142)
`known` with `as_of` from `as_of` to the highest day; below, above, without `as_of`, non-integer: 422 checked after `as_of`.
Model re-plays only requests accepted before the first request with a day above `known`; compared for every (as_of, known) on
fleets with late scans, amendments, withdrawals, flags with since, acceptances; after restart, export and import.

## F. Acceptances (135-139, R45-like order)
Roles team (own deployments) and ops, feed/scanner 403; 404 unknown deployment / another team's; 409 not_exposed (no open exposure,
unknown advisory); `until` < day: 422; idempotent; `from`=day. Exposure carries `accepted_until` (highest covering until, else null);
accepted exposure is not overdue, weight 0 (risk in summary and as_of); an acceptance does not hide the exposure from lists;
plans: accepted exposures do not count for rule 4 (exact judge extended), not for the starting policy.

## G. Upgrades that fail (140)
A deployment whose scan after a plan reports the old version keeps its exposure and the same exposure (no new opened_day);
scanner reports only changes; `/plans` for the same day stays 409 already_planned.

## H. Transfer and restart (141-143)
Export/import round trip with every new kind of state (amendments, withdrawals, late scans, acceptances, since flags), compared
by the model over all as_of/known; hard kill at full volume and every earlier answer true afterwards; stage-3 export imports
(advisories unamended, no acceptances; replayed responses exact; stale_time below the highest day, `known` floor 422); stage-2 and
stage-1 exports still import.

## I. Objective O4 (144)
Own build of the stage-4 starting policy (stage-3's with every open exposure accepted on the plan's day left off); `world_4`
quarters in all four profiles (standard, shared, staggered, interrupted) at the default, small (20 deployments), 31-59 and
60-100 sizes, seeds not in builder's list; every seed at or below baseline loss, no answer above 1 s, no rule break; a seed above blocks;
a tie is a note. Where the product follows the starting policy exactly its quarters tie.

## J. Limits and hostile input
Largest names, 180 days, 600 advisories with amendments, hostile bodies, 50 in flight, `/_test/export` within 1 s at full volume,
import within 10 s, nothing kills the process; plant at least five faults in the changed parts (amendment day, withdrawal, since,
known filter, accepted exposure weight, late-scan order, failed upgrade) and show my checks catch each.

## K. Code reading
No special cases keyed to seeds or to the supplied checks; no fixed seed numbers, sizes tuned to the harness only; fallback
timers (as in stage 3) must be deterministic.
