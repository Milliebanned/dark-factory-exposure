# Stage 1 ledger (source: exposure spec stage-1.md; section numbers in brackets)

## Invariants, for all operations incl. concurrent requests and retries
1. [§1.1] What a deployment runs is what its latest scan reported. Nothing else changes it (not a plan).
2. [§1.2] A deployment is exposed to an advisory exactly while it runs the advisory's package at a version inside one of its ranges.
3. [§1.3] A plan upgrades only deployments whose windows include the plan's day, only packages the deployment runs, only to a released version newer than the one it runs; at most `slots` upgrades; at most one per deployment+package.
4. [§1.4] A plan makes fewer than `slots` upgrades only when no further upgrade allowed by line 3 would close an open exposure.
5. [§1.5] An exposure's fix_by day is set when it opens and never changes.
6. [§1] Days are integers; all arithmetic is exact. Teams and deployments exist before they can be referenced (no other way to create them than reset/import).

## Delivery and limits
7. [§2] HTTP service with a Dockerfile and a RUN.md whose command builds and starts it without manual setup. Listens on env PORT inside the container.
8. [§2] 2 vCPU, 3 GiB memory; first healthy response within 60 s of start; no outbound network at run time.
9. [§2] Up to 50 requests in flight.
10. [§2] Data volume: 20 teams, 300 deployments, 100 packages, 3,000 releases, 600 advisories, 30 packages per deployment, 180 days.
11. [§2] Every request answers within 1 s at that volume; POST /_test/reset and /_test/import within 10 s.
12. [§2] State survives a container restart, including a hard kill: every response already sent stays true afterwards.

## Days, versions, names
13. [§3] Every state-changing request carries integer `day` >= 0; the service never uses its own clock.
14. [§3] A `day` lower than the highest accepted day is `409 stale_time` and changes nothing. Equal is accepted.
15. [§3] The highest accepted day rises only with a 200 or 201 response.
16. [§3] Day d is in a deployment's windows when d mod 7 is one of its `windows`.
17. [§3] A version is MAJOR.MINOR.PATCH: non-negative integers of at most 9 digits, no leading zero (`0` allowed), nothing else; compared numerically per component. Other text where a version is expected is `422 validation_failed`.
18. [§3] Range {"introduced": v|null, "fixed": v|null}: inside iff (introduced null or v >= introduced) and (fixed null or v < fixed). When both given, introduced < fixed (else 422).
19. [§3] Package name ^[a-z0-9][a-z0-9-]{0,63}$; team/deployment/advisory ids ^[A-Za-z0-9_.:-]{1,64}$; every ordering by name or id is character-by-character string order.

## Runtime contract
20. [§4] GET /health returns 200 once ready.
21. [§4] Every error is {"error":{"code":"<code>","message":"<text>"}} with the stated status.
22. [§4] Malformed body, missing field, wrong type, out-of-range value, or an unnamed field in the body or any object inside it: `422 validation_failed`.
23. [§4] Unknown id in a path: `404 not_found`.
24. [§4] Check order, first failure answers: token (401), permission (403), path ids (404), body (422), repeated key (§12), stale_time (409), state the request needs.
25. [§4] POST /_test/reset replaces all state with the body and returns 204; an invalid body is 422 and changes nothing.
26. [§4] Reset body: teams[{team_id,token}], deployments[{deployment_id,team_id,criticality,windows}], feed_token, scanner_token, ops_token. Ids and tokens unique non-empty strings; criticality integer 1..5; windows non-empty list of distinct integers 0..6; each deployment's team_id is a listed team.
27. [§4] After reset the highest accepted day is 0 and there are no releases, advisories, scans or plans.

## Callers
28. [§5] All endpoints except /health and /_test/* need `Authorization: Bearer <token>`; missing or unknown token `401 unauthenticated`; known token not allowed `403 forbidden`.
29. [§5] feed may: publish releases and advisories, flag exploited. Nothing else.
30. [§5] scanner may: report scans. Nothing else.
31. [§5] team may: read its own deployments and their exposures. Another team's deployment is `404 not_found`.
32. [§5] ops may: ask for plans, change deployments, give new tokens, read every deployment, exposure, advisory and the summary.
33. [§5] POST /tokens (ops) body: `token`, `day`, and exactly one of `role` (feed|scanner) or `team_id`; anything else 422. -> 200 {"token":{...named caller..., "day":n}}; the token is not repeated in the answer.
34. [§5] Unknown team in /tokens is `404 not_found`.
35. [§5] A token any caller holds or has held is `409 token_taken`.
36. [§5] After a new token the caller's old token is unknown (401) and the new one acts as that caller.

## Releases
37. [§6] POST /releases (feed) {package, version, day} -> 201 {"release":{package,version,day}}.
38. [§6] A package exists once it has a release. Same package+version again: `409 already_released`.

## Advisories
39. [§7] POST /advisories (feed) {advisory_id, package, ranges, severity, likelihood, day}; 1..10 ranges; severity integer 0..100; likelihood integer 0..1000; the package need not be released.
40. [§7] Known advisory_id: `409 already_exists`.
41. [§7] 201 {"advisory":{advisory_id, package, ranges, severity, likelihood, published_day, exploited_day:null}}.
42. [§7] POST /advisories/{id}/exploited (feed) {day} -> 200 {"advisory":{...,exploited_day}}; already flagged `409 already_exploited`.
43. [§7] GET /advisories/{id} (ops) -> {"advisory":{...}}.

## Deployments and scans
44. [§8] POST /deployments/{id}/scans (scanner) {day, packages:[{package,version}]} -> 200 {"deployment":{...}}; the list replaces everything the deployment runs; empty list = runs nothing.
45. [§8] A package listed twice in one scan: 422.
46. [§8] A package+version never released: `409 unknown_release`.
47. [§8] GET /deployments/{id} (own team, ops) -> {"deployment":{deployment_id, team_id, criticality, windows, packages (in package order), last_scan_day (null before first scan)}}.
48. [§8] POST /deployments/{id}/changes (ops) {day, criticality?, windows?} with at least one of the two, each valid as in line 26 -> 200 {"deployment":{...}}.
49. [§8] From the change's day the record, weights and later plans use the new values; fix_by of already-open exposures does not move.

## Exposures
50. [§9] An exposure = deployment x advisory; opens the day line 2 starts to hold (through a scan or through the advisory's publication), closes the day it stops.
51. [§9] A closed exposure that holds again is a new exposure (new opened_day and fix_by). One that keeps holding across scans (even with a changed version) is the same exposure.
52. [§9] Record: {deployment_id, advisory_id, package, version (running), opened_day, fix_by, exploited, overdue}.
53. [§9] fix_by = opened_day + 7 (severity >= 90), +30 (70..89), +90 (40..69), +180 (< 40).
54. [§9] exploited = the advisory has an exploited_day. overdue = highest accepted day > fix_by.
55. [§9] GET /exposures -> {"exposures":[...],"has_more":bool}, open exposures ordered by deployment_id then advisory_id; team sees only its own, ops sees all.
56. [§9] Query: deployment_id (filter), limit 1..500 default 100, after = "<deployment_id>/<advisory_id>" (continue with exposures sorting after it).
57. [§9] Unknown or another team's deployment_id: `404 not_found`. limit outside range or after not two ids joined by "/": 422.

## Plans
58. [§10] POST /plans (ops) {day, slots} -> 201 {"plan":{day, slots, upgrades:[{deployment_id,package,version}]}}; slots integer 0..1000.
59. [§10] Plan obeys lines 3 and 4 (rule 4 is mandatory even if a closing upgrade opens another exposure).
60. [§10] One plan per day: a second for the same day is `409 already_planned`.
61. [§10] An upgrade closes an exposure when the advisory's ranges do not contain the upgrade's version. A plan changes nothing a deployment runs or any exposure.

## Risk and summary
62. [§11] Weight on day d = criticality x severity x (10 if exploited_day <= d else 1) x (5 if d > fix_by else 1), with the criticality on day d.
63. [§11] GET /summary (ops) -> {day, open_exposures, overdue, exploited_open, risk} as of the highest accepted day; risk = sum of weights of open exposures on that day.

## Retries
64. [§12] POST /releases, /advisories, /advisories/{id}/exploited, /deployments/{id}/scans, /deployments/{id}/changes, /tokens, /plans require `Idempotency-Key` of 1..200 characters; missing or invalid: 422.
65. [§12] Keys are scoped to the caller, not its token (kept across a new token).
66. [§12] Same key + same body: the first response again (status and body), changing nothing, including when the first response was a refusal.
67. [§12] Same key with a different body or on a different path: `409 idempotency_key_reuse`.
68. [§12] A repeat is recognised before stale_time, and after a container restart.

## State transfer
69. [§13] GET /_test/export returns a JSON document; POST /_test/import restores from it and returns 204: teams, deployments, tokens (current and past), releases, advisories, scans, changes, exposures, plans, highest accepted day, completed idempotent responses. Afterwards the service behaves as the exporter would.
70. [§13] Import of a document the service did not produce: `422 validation_failed`, changes nothing.

## Constraint on the work
71. [intro] Built from the requirements only; no source, API docs or schemas from existing products in this domain.

## Objective (measured)
O1. [§11, §14] Lower the quarter's loss below the baseline on every seed. Baseline: the starting policy of §14. Measuring tool: challenges/exposure/test/world_1.py (make_quarter(seed), World(q, Http(url), 1).play(), then audit(world)) and held.quarter_score(loss, start_loss) from held.py. Zero rule breaks, zero misreports, every response under 1 s; any one scores the quarter 0.
