# Stage 1 check list (reviewer)

Written before any product code existed or was read. Sources: `requirements.md`, `ledger.md`
(lines 1-71, O1), `rulings.md` (R1-R12), the quarter simulator `world_1.py` and `held.py`
(measuring tools), participant guide "The Exposure score".

## How a candidate is run

- Fresh clone of the result repository under `checks/<run>/`, check out the named commit, build
  `stage-1/` by following its `RUN.md` with no extra setup.
- Supplied check: `python -m harness run --track exposure --repo <clone> --stage 1 --mode isolated`.
  Target line `claimed stage: 1`.
- Own probes: container started as `--cpus 2 --memory 3g --memory-swap 3g -e PORT=<p>` on an
  `--internal` Docker network (no outbound), probes sent from a second container on that
  network. `<p>` is not the Dockerfile's default. Names `rv-*`, ports 83xx, one heavy job at
  a time under `checks/.lock`.
- Oracle: my own model of the rules in the check driver (not the product's, not the
  supplied simulator's alone). Every response is compared whole: status, body, error code.

## A. Contract, order, validation

| id | ledger | how it is shown to hold |
|----|--------|-------------------------|
| A1 | 7, 8, 20 | RUN.md command works from the clone; `GET /health` 200 within 60 s of start; listens on the given PORT. |
| A2 | 21, R10 | Every non-2xx of every probe is `{"error":{"code","message"}}` with the named code; unknown route and wrong method on a known path are 404 `not_found`; no HTML or plain-text error, no 500 anywhere. |
| A3 | 22 | Every POST: empty body, non-JSON, invalid UTF-8, array/string/number/null at top, deeply nested JSON, `NaN`/`Infinity`, each field missing, each field wrong type, each field out of range, one unnamed field at top and inside every nested object (team, deployment, range, package entry): 422, nothing changes. |
| A4 | R6 | Integer fields refuse `true`, `"1"`, `1.0`, `1e2`, `-1`; `day` = 10^15 and 10^15+3 work exactly (fix_by, window `d mod 7`, overdue, summary); values beyond 2^63 never give 500. |
| A5 | 17 | Accept `0.0.0`, `999999999.999999999.999999999`. Refuse `01.0.0`, `1.00.0`, `1.0`, `1.0.0.0`, `1.0.0-a`, `v1.0.0`, `+1.0.0`, `-1.0.0`, leading/trailing space, **trailing newline**, non-ASCII digits, 10 digits, number instead of string: in releases, both range ends and scans. `1.10.0` > `1.9.0` > `1.2.99` in ranges and plans. |
| A6 | 19 | Package names: 64 chars ok, 65, empty, `-a`, `A`, `a_b`, `a.b`, `a\n` refused. Ids: `.`, `..`, `a:b`, `A_1.x-y`, 64 chars ok in reset, advisory, paths (raw request, also `%3A`); 65, space, `/`, non-ASCII, trailing newline refused. |
| A7 | 24, R1, R2 | Pairs of faults in one request, the earlier one answers: bad token + bad body = 401; wrong role + unknown id + bad body = 403; unknown id + bad body = 404; bad body + used key = 422; used key + stale day = replay or reuse; new key + stale day + state refusal = `stale_time`. Missing / empty / 201-char `Idempotency-Key` = 422 on all seven POSTs, after 401/403/404; 1 and 200 chars work; key on a GET ignored. |
| A8 | 25, 26, 27, R5 | Reset: 204; each invalid variant (criticality 0, 6, windows empty/duplicate/7/-1, unlisted team, duplicate team or deployment id, any two equal tokens across teams and roles, empty token) is 422 and the previous state stays intact; team id may equal a deployment id; empty lists accepted; after reset no releases, advisories, scans, plans, keys or token history remain and day is 0. |
| A9 | 28 | No header, `Basic x`, `Bearer `, unknown token: 401 on every endpoint except `/health` and `/_test/*`. |
| A10 | 29-32 | Full matrix of 4 callers x every endpoint: allowed set exact, all else 403 (including team on `/summary`, `/advisories/{unknown}`). Team reading another team's deployment or its exposures: 404. |
| A11 | 33-36, R4 | `/tokens`: both or neither of role/team_id, role `ops`/`team`, missing day: 422; unknown team 404; token held now or ever by anyone (also own current, also ops) 409 `token_taken`; answer has exactly `team_id` or `role` plus `day`, no token; old token 401, new one acts; stale_time before 404 before token_taken. |

## B. Releases, advisories, scans, exposures

| id | ledger | how |
|----|--------|-----|
| B1 | 37, 38 | 201 body exact; duplicate 409 `already_released`; releases accepted out of version order. |
| B2 | 39-43 | 1 and 10 ranges ok, 0 and 11 422; `introduced >= fixed` 422; both null ok; a range missing a key 422; unreleased package ok; duplicate id 409 `already_exists` even for another package; exploited: 404, 409 `already_exploited`, body exact; GET exact. |
| B3 | 1, 44-47 | Scan replaces the list; empty list; same package twice 422; one unknown release among good ones = 409 `unknown_release` and nothing changes; more than 30 packages accepted (R7); record exact, packages in string order (`a-1`, `a1`, `aa`); `last_scan_day` null then updated even by an identical scan. |
| B4 | 2, 50, 51 | Opens by scan and by later publication (opened_day = that day); range edges (`introduced` inside, `fixed` outside, gaps between ranges); closes by scan; reopen gets new opened_day and fix_by (also close and reopen on one day); version change while still inside keeps opened_day, updates version. |
| B5 | 5, 49, 53 | fix_by at severity 0, 39, 40, 69, 70, 89, 90, 100; unmoved by exploited flag, change, rescan, restart, import. |
| B6 | 52, 54 | `overdue` false when day == fix_by, true at fix_by+1, driven by the highest accepted day from any endpoint; `exploited` follows the flag; record fields exact. |
| B7 | 55-57, R9 | Order is (deployment_id, advisory_id) as a pair, not the joined string: ids `a`, `a.b`, `a-b`, `A`, `d10`, `d2`; paging with every `limit` walks the whole list once; `has_more` false when the last page is exactly full; `after` naming a pair that does not exist; `after` with `deployment_id`; limit 0, 501, `-1`, `1.5`, `+1`, `abc`, non-ASCII digit 422; `after` `a`, `a/`, `/b`, `a/b/c` 422; bad limit with unknown deployment_id = 422; unknown params ignored; team list holds only its own. |
| B8 | 48, 49 | Change: day alone, null values, bad values 422; windows kept in given order (R8); weights and next plan use new values; earlier fix_by unmoved. |

## C. Days, plans, weights

| id | ledger | how |
|----|--------|-----|
| C1 | 13-16 | Equal day accepted, lower 409 and nothing changes; a refused request (409, 404, 422) with a higher day does not raise the highest day; a replay does not either; no request uses the wall clock (day 0 works after day 10^6 reset). |
| C2 | 3, 59 | Every plan checked by my oracle: window (after changes), package run, released and newer, <= slots, one per deployment+package. |
| C3 | 4, 59, 61 | Fewer than `slots` only if no unused pair on an in-window deployment has any newer release outside any of its open advisories' ranges. Traps: the only closing version opens another exposure; needs a major jump; released out of order; gap between two ranges; two advisories where one version closes only one; a skewed package with thousands of releases. |
| C4 | 58, 60, 61 | slots 0 and 1000 ok, -1 and 1001 422; second plan same day 409 `already_planned`; older day `stale_time`; a plan changes no record or exposure. |
| C5 | 62, 63 | Summary equals oracle after mixed flags, overdue, changes; big numbers exact; empty fleet all zeros. |

## D. Retries, restart, transfer

| id | ledger | how |
|----|--------|-----|
| D1 | 64-68, R1, R3 | Each of the seven POSTs replayed: same status and body, no second effect; replay of each stored refusal (stale_time, already_*, unknown_release, unknown team, token_taken) after the state has changed so it would now succeed; 422/401/403/path-404 does not use the key; reordered keys/whitespace = same body; changed value or changed array order or other path = 409 `idempotency_key_reuse`; same key by feed and scanner and ops independent; key kept across new token; replay after a later day is not `stale_time`. |
| D2 | 9 | 50 concurrent: same key+body (one effect, identical answers); same release, same plan day, same new token from distinct keys (exactly one success); concurrent scans and publications (final exposures equal oracle); mixed days (highest day never falls, no accept below a completed higher day); export during writes imports to a consistent state. 50 idle keep-alive connections do not block a new request. |
| D3 | 12, 68 | `docker kill -s KILL` then start: all GETs byte-equal (as JSON), replays identical, stale_time, token history, already_planned hold. Kill repeatedly during a write load: every acknowledged write is present, every unacknowledged one is wholly present or wholly absent and a retry with the same key applies it exactly once. Healthy within 60 s with full-volume state. |
| D4 | 69, 70, R11 | Export, import into a second fresh container: every GET, replay and next plan behave alike (history, keys, tokens, days, fix_by); import over newer state removes the newer. Refused with 422 and no change: `{}`, `[]`, text, truncated, one value edited, one entry removed, foreign document. |

## E. Limits at full volume (20 teams, 300 deployments, 100 packages, 3,000 releases, 600 advisories, 30 packages each, 180 days)

| id | ledger | how |
|----|--------|-----|
| E1 | 10, 11 | Worst case: every deployment runs 30 packages and the advisories cover them (up to about 180,000 open exposures). Time every endpoint: publication, scan, change, plan (slots 1000), summary, exposures (limit 500, late `after`), GETs: each under 1 s; reset, import under 10 s; **export under 1 s** (it has no 10 s allowance). |
| E2 | 10, 11 | 180-day history with a daily scan of every deployment and a daily plan (about 54,000 stored responses): same timings; export size and time; import accepts its own large export. |
| E3 | 9, 11 | 50 in flight, mixed reads and writes at full volume: slowest response under 1 s. |
| E4 | 8 | Peak memory under 3 GiB during E1-E3 (no OOM kill); no outbound call needed. |

## F. Objective (O1)

Seeds that builder did not list, at least five default quarters plus two `largest()`:
`make_quarter(seed)` played by `World(...).play()` then `audit()`, against the candidate and
against a §14 baseline of my own (checked against modeler's on one seed). Record loss of
both, `held.quarter_score`, slowest response. Any seed not below the baseline, any rule
break, misreport or response over 1 s blocks.

## G. Code read

Constants or branches tied to the simulator or supplied checks (id or package name patterns,
slot numbers, its severity/exploit distributions or seeds), special cases with no requirement
behind them, wall clock in rules, floating point in weights, outbound calls, anything copied
from an existing product (71), secrets or tokens in logs.

## Plants (at least five, in a scratch copy; recorded with the verdict)

Candidates, chosen to fit the code that exists: equal day refused or refusal raising the day;
paging by joined string; `overdue` at `>=`; rule 4 skipping a target that opens another
exposure; refusals not stored under the key; reopened exposure keeping its old fix_by; token
history lost on restart or export; a write answered before it is durable.
