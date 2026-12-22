# Stage 3 ledger (stage-1 and stage-2 lines carried forward; lines marked [S3] are changed or new in stage-3.md)

## Invariants, for all operations incl. concurrent requests and retries
1. [§1.1] What a deployment runs is what its latest scan reported. Nothing else changes it (not a plan).
2. [§1.2] A deployment is exposed to an advisory exactly while it runs the advisory's package at a version inside one of its ranges.
3. [§1.3, S2, S3] A plan upgrades only deployments whose windows include the day and that are not frozen on it, only packages the deployment runs, only to a released, not yanked version newer than the running one; its upgrades take at most `slots` slots, at most one per deployment+package; and after a deployment's upgrades are carried out together, every requirement of an upgraded package holds, and so does every requirement on an upgraded package (lines 108-110).
4. [S3, replaces §1.4] A plan's upgrades take fewer than `slots` slots only when no SET of upgrades of one deployment, which line 3 allows to be added to the plan together, would close an open exposure.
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
17. [§3, S2] plain versions are MAJOR.MINOR.PATCH as in §3; the other ecosystems have their own text and order (lines 80-86). Text that is not a version of the package's ecosystem is `422 validation_failed`.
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

## Objective (measured), stage 1
O1. [§11, §14] Lower the quarter's loss below the baseline on every seed. Baseline: the starting policy of §14. Measuring tool: challenges/exposure/test/world_1.py (make_quarter(seed), World(q, Http(url), 1).play(), then audit(world)) and held.quarter_score(loss, start_loss) from held.py. Zero rule breaks, zero misreports, every response under 1 s; any one scores the quarter 0.

## Stage 2: ecosystems [S2]
72. Ecosystems are plain, wren, heron, crane. A package is (ecosystem, name): same name in two ecosystems is two packages with their own releases and advisories; one deployment may run both.
73. Releases, advisories and each scan package may carry "ecosystem"; without it the package is plain; any other value 422. Everything in §1-§14 about a package means a package in its ecosystem.
74. Every record naming a package carries "ecosystem" beside it: release, advisory, deployment packages, exposure, plan upgrade, yank.
75. A deployment's packages are ordered by ecosystem name, then package name, as strings.
76. GET /exposures takes optional `ecosystem` (only that ecosystem's exposures); any other value 422.
## Stage 2: versions [S2]
77. Where a version is expected (release, range, scan, yank), text that is not a version of the ecosystem, or longer than 64 characters: 422. Range bounds are in the advisory's ecosystem; introduced must be older than fixed in that order.
78. Versions are "the same version" when neither is older, even if written differently; every comparison uses this, and every rule about a released version means the same version, not the same text.
79. Records keep a version as the request that gave it wrote it: release as released; ranges as published; deployment packages and exposure version as the latest scan wrote them; upgrade as the plan wrote it.
80. number = non-negative decimal, at most 9 digits, no leading zero (0 allowed). Strings compare character by character.
81. wren text: MAJOR.MINOR.PATCH[-pre][+build], core parts numbers; pre and build are one or more dot-separated identifiers of [0-9A-Za-z-]; an all-digit PRE-RELEASE identifier must be a number (build identifiers are not restricted this way).
82. wren order: core numerically; no pre-release is newer than any pre-release; pre-releases identifier by identifier: numeric vs numeric as numbers, alnum vs alnum as strings, and NUMERIC IS NEWER THAN ALPHANUMERIC; a pre-release that is a prefix of a longer one is older; build metadata ignored.
83. heron text: [epoch!]release[suffix]; epoch a number (default 0); release 1..5 numbers joined by dots; suffix at most one of aN, bN, rcN, .postN, .devN (N a number); nothing else.
84. heron order: epoch; release component-wise, shorter padded with zeros; suffix .dev < a < b < rc < none < .post; same kind by number.
85. crane text: [epoch:]upstream[-revision]; epoch a number (default 0); upstream starts with a digit; upstream and revision are one or more of [0-9A-Za-z.+~]; digit runs at most 9 digits, leading zeros allowed; no revision means "0".
86. crane order: epoch, upstream, revision; a part splits into alternating (non-digit run, possibly empty; digit run, possibly empty); digit runs compare as numbers (empty = 0); non-digit runs character by character with "~" < end of run < letters (as strings) < "." < "+".
## Stage 2: plans, yanks, freezes [S2]
87. Upgrades of one wren/heron/crane package to the same version take one slot together, on any number of deployments; each plain upgrade takes its own slot.
88. POST /yanks (feed) {ecosystem?, package, version, day} -> 200 {"yank":{ecosystem, package, version, day}} naming the release as released; version not released 409 unknown_release; already yanked 409 already_yanked.
89. A yank takes an Idempotency-Key as in §12.
90. From the yank on, no plan upgrades to the yanked release. A scan may still report it.
91. POST /freezes (team for own deployments, ops) {deployment_id, from, until, day} -> 201 {"freeze":{...same four...}}.
92. from >= day and until >= from (else 422). Unknown deployment, or another team's to a team: 404 not_found. Freeze takes an Idempotency-Key.
93. A deployment is frozen on every day from..until (inclusive) of each of its freezes; a plan for such a day has no upgrade of it.
## Stage 2: upgrade from stage 1 [S2]
94. POST /_test/import also accepts a document exported by the stage-1 service (frozen stage-1/ folder); every package in it is plain; the quarter continues from where the export left it.
95. A response completed before that export is repeated exactly as it was (no added fields).
## Stage 2: dashboard [S2]
96. GET /dashboard serves a page without a token, from the service itself, loading nothing from any other host.
97. data-testid: dashboard-token (text input, ops token), dashboard-open (button, reads and shows the fleet), dashboard-refresh (button, reads again keeping token and ecosystem filter).
98. dashboard-error is visible with a message when the token is not the ops token, and no part of the fleet is shown with it; absent or hidden otherwise.
99. summary-day, summary-open-exposures, summary-overdue, summary-exploited-open, summary-risk show the five GET /summary fields as plain decimal integers.
100. exposures-ecosystem: a select with five options, values "" (every ecosystem), plain, wren, heron, crane; choosing one shows the matching exposures.
101. exposures: container whose children are the exposure rows: the first 50 of GET /exposures for the chosen ecosystem, in that order.
102. Per row: exposure-{deployment_id}/{advisory_id} with children -package ("heron libz"), -version (exposure version), -due (fix_by, plain integer), -state (exploited if exploited, else overdue if overdue, else open).
103. Before dashboard-open succeeds, no summary-* or exposure-* element is visible.

## Objective (measured), stage 2
O2. [S2 A starting policy] Lower the quarter's loss below the stage-2 starting policy (§14 with ecosystems, ecosystem version order, shared slots, no frozen deployments, no yanked releases; oldest closing version that keeps within `slots`; passed over if none; upgrade names the release as released) on every seed. Tool: challenges/exposure/test/world_2.py (make_quarter(seed), World(q, Http(url), 2).play(), audit) and held.quarter_score. Zero rule breaks, zero misreports, every response under 1 s.

## Stage 3: dependencies [S3]
104. A release may carry "requires": up to 10 requirements {package, range}, each naming another package of the same ecosystem and a range of its versions (range as line 18, in the ecosystem's order).
105. A requirement names a package other than the release's own, at most once per release; the required package need not have a release yet. Anything else is 422.
106. The release record always shows "requires" ([] when none).
107. Package A requires B on a deployment when the release of the version the deployment runs of A lists B. The requirement holds when the deployment runs B at a version inside the range.
108. Plans: all of a deployment's upgrades in a plan are carried out at the same time; requirements are judged on the versions after all of them.
109. Plans: every requirement listed by an upgraded package's new release holds afterwards (a required package the deployment does not run does not hold).
110. Plans: every requirement that any package on the deployment places on an upgraded package holds afterwards.
## Stage 3: top-level packages [S3]
111. A package a deployment runs is top-level when no other package the deployment runs requires it.
112. Every exposure gains "via": the top-level packages from which the exposure's package is reached by following requirements between packages the deployment runs, itself included when top-level; package names, in package order, no repeats; [] when none reaches it.
## Stage 3: reading the past [S3]
113. GET /exposures, GET /summary and GET /deployments/{id} accept as_of: an integer from 0 to the highest accepted day; anything else 422, checked after limit and after.
114. With as_of the answer is the fleet at the end of that day: after every request with day <= as_of and nothing later.
115. Exposures as_of: those open at the end of that day, with the version and via they had then; exploited iff exploited_day <= as_of; overdue iff as_of > fix_by.
116. Summary as_of: day = as_of; counts and risk from those exposures, with weights on that day (criticality then, exploited then, overdue then).
117. Every other query parameter of GET /exposures applies as without as_of (deployment_id, ecosystem, limit, after, team scoping).
118. Deployment as_of: criticality and windows as they were then, packages as the latest scan up to that day reported, last_scan_day that scan's day (null when none).
## Stage 3: upgrades [S3]
119. POST /_test/import also accepts a stage-2 document (and still a stage-1 one): its releases require nothing, ecosystems kept, the quarter continues, responses completed before the export are repeated exactly.
120. After importing a stage-2 document, as_of must also be at least the highest day the document records; earlier 422.

## Objective (measured), stage 3
O3. [S3 A starting policy] Lower the quarter's loss below the stage-3 starting policy (§14 where an upgrade is added only when line 3 allows it; oldest closing version that is allowed; pass over otherwise; walk again after each addition; when a walk adds nothing, take the first exposure that some allowed set of upgrades of its deployment would close, add such a set with the fewest upgrades, walk again; stop when none) on every seed and profile. Tool: challenges/exposure/test/world_3.py (make_quarter(seed, profile), world_3.PROFILES, World(q, Http(url), 3).play(), audit) and held.quarter_score. Zero rule breaks, zero misreports, every response under 1 s. Stage 3 weighs 3 of 10 and its planner carries into stage 4 (4 of 10).

## Stage 4 lines (carried: lines 1-120 above, as changed by stage 4)
121. POST /advisories/{id}/amendments (feed): body day plus at least one of ranges and severity, each as §7; 200 {"advisory": {...}}; from then the advisory has the new values; Idempotency-Key as §12.
122. POST /advisories/{id}/withdrawal (feed): body day only; 200; from then the advisory exposes nothing; Idempotency-Key as §12.
123. Amending, withdrawing or flagging a withdrawn advisory is 409 withdrawn.
124. The advisory record shows its current ranges and severity, and always carries amended_day (day of last amendment or null) and withdrawn_day (or null).
125. Exploited flag may carry since: integer 0 to the flag's day, else 422 validation_failed; since below the advisory's published_day is 409 before_publication; exploited_day becomes since (flag's day without it).
126. A deployment runs, at a moment, what its last scan up to that moment reported.
127. An advisory has, at a moment, the ranges and severity of its last amendment up to that moment (or as published); it covers nothing before publication or after withdrawal.
128. An exposure runs from the moment rule 2 starts to hold until the moment it stops; opened_day is the day of its first moment. Requests are ordered by day, same day by acceptance order.
129. Rule 5: fix_by = opened_day plus the days of §9 for the advisory's severity on the day read (highest accepted day, or as_of).
130. An open exposure is one that holds now; "reading the past" shows each day as known now, including what a late scan received afterwards says about it.
131. A scan's day may be up to 14 below the highest accepted day; lower is 409 stale_time; every other request keeps §3.
132. A scan with a lower day than another scan of the same deployment changes what the deployment runs only until the later scan; last_scan_day is the highest scan day.
133. GET /exposures and GET /summary accept known together with as_of: a day from as_of up to the highest accepted day; anything else, or known without as_of, is 422, checked after as_of.
134. With known, the response shows day as_of as the service knew it at the end of day known: as if only requests accepted before the first request with day greater than known were made.
135. POST /acceptances (team own deployments, ops): deployment_id, advisory_id, until (day at least day), day; 201 {"acceptance": {deployment_id, advisory_id, from (= day), until}}.
136. Acceptance: unknown deployment, or another team's to a team, is 404 not_found; no open exposure of that deployment to that advisory (including unknown advisory) is 409 not_exposed; idempotent as §12.
137. An exposure is accepted on a day when an acceptance of its deployment and advisory has from at most that day and until at least that day.
138. Every exposure record carries accepted_until: highest until among acceptances covering the day read, or null.
139. On a day an exposure is accepted it is not overdue and its weight (§11) is 0; rule 4 does not count an exposure accepted on the plan's day.
140. A team may fail to carry out an upgrade of a plan; the deployment then runs what it ran before; the scanner reports only a change.
141. POST /_test/import also accepts a stage-3 export: advisories never amended or withdrawn, no acceptances, the quarter continues; a response completed before the export is repeated exactly.
142. After a stage-3 import, a scan dated before the highest day the document records is 409 stale_time, and known must also be at least that day; earlier is 422.
143. Export and import carry amendments, withdrawals, late scans, acceptances, flags with since and everything needed for these lines; state survives a hard kill (§2) and export/import behave as the exporting service would.
144. Starting policy of stage 4: stage 3's with every open exposure accepted on the plan's day left off the list.

## Objective (measured), stage 4
O4. [S4 A starting policy] Lower the quarter's loss below the stage-4 starting policy (line 144) on every seed and profile (world_4: standard, shared, staggered, interrupted), small fleets included; fleets where the planner cannot be shown to beat the starting policy follow the starting policy exactly (as stage 3: starting.py). Answers within 1 s. Measuring tool: world_4.World(...).play(), audit(), held.quarter_score.
