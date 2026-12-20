# Stage 2 rulings (lead). R1-R18 carry over from stage 1; R19 on are new.

R1. Which first responses an Idempotency-Key remembers. §4 orders the checks token, permission, path ids, body, repeated key, stale_time, state; §12 says a repeat returns the first response "including a first response that was a refusal". Ruling: only a request that passed token, permission, path ids and body validation reaches the key. Every response from that point on (stale_time, 404/409 state refusals, 200/201) is stored under (caller, key). A 401/403/path-404/body-422 is not stored and does not use up the key.
R2. Missing or invalid Idempotency-Key header is 422 at the body step (after token, permission, path ids). An Idempotency-Key on a GET is ignored.
R3. "Same body" (§12) means the same JSON value (object key order and whitespace do not matter; types do). "Same path" means the same request path.
R4. /tokens: §5 "exactly one of role, feed or scanner, and team_id" reads as: either `role` with value "feed" or "scanner", or `team_id`. Never both, never neither. Response: {"token":{"team_id":"t1","day":12}} or {"token":{"role":"feed","day":12}}. Unknown team (404) is checked before token_taken (409); both come after stale_time.
R5. Reset ids must match the §3 id pattern (else 422). team_ids are unique among teams, deployment_ids among deployments (the two may coincide); all tokens (teams, feed, scanner, ops) are unique among themselves. Empty teams/deployments lists are accepted.
R6. An integer field takes a JSON number with no fraction or exponent; booleans, strings, 4.0 and 1e2 are 422. `day` has no upper bound: any non-negative integer up to at least 10^15 must work exactly.
R7. The §2 data volumes are capacity to carry, not validation limits: the service does not refuse more than 30 packages in a scan or more than 20 teams with 422.
R8. `windows` is stored and returned in the order given.
R9. GET /exposures: unknown query parameters are ignored. Format of limit/after is checked (422) before the deployment_id lookup (404). limit is plain decimal digits.
R10. Unknown route, or a method a path does not offer, is 404 not_found in the error envelope. Every response, including unexpected failures, uses the envelope.
R11. An export carries enough to detect that the service produced it (format marker plus a digest over the content, valid in a fresh container of the same image). An edited, truncated or foreign document is 422 and changes nothing.
R12. Scratch copies, plants, temporary clones and locks go only in a new folder under /Users/Apple/startfield/band-work/checks/ (the job allows writing nowhere else outside the result repository).
R13. Idempotency-Key "1 to 200 characters" (§12): header values are octets, so each byte is one character. (From builder's handoff of a5ce728.)
R14. /tokens with a `team_id` that breaks the §3 id pattern is 422 (a value out of range, §4), not 404.
R15. A range object carries both `introduced` and `fixed` (null allowed); leaving one out is 422 ("a missing field", §4).
R16. GET /_test/export is held to 1 s: §2 gives 10 s only to reset and import.
R17. A plan may spend spare slots on packages with no open exposure, if each upgrade obeys rule 3. Rule 4 sets only a minimum. A model must not report such an upgrade as a divergence.
R18. Request body size (reviewer's note on b488c89: ~200 MB to /_test/reset gets the container killed for memory). No sentence sets a size and the §2 volumes stay far below it, so it does not block Stage 1. Hardening item for Stage 2: refuse (422) bodies above a cap that stays well above the largest genuine export (157.5 MB at stage-1 maxima).
R19. (R18, now binding) No request body may kill the process. An oversized or foreign body answers 422; genuine exports at full volume, from stage 1 and stage 2, still import within 10 s.
R20. "ecosystem" absent means plain; any other value than the four names, including null, is 422. Records always carry ecosystem, plain ones too. Omitting it and sending "plain" name the same package but are different bodies for Idempotency-Key (R3).
R21. /freezes: feed and scanner are 403. deployment_id is in the body: breaking the id pattern is 422; unknown, or another team's, is 404 at the state step (after stale_time) and is remembered under the key.
R22. /yanks: version text is validated for the ecosystem at the body step; a never-released package or version is 409 unknown_release. Yanking changes no exposure or deployment; releasing a yanked version again is 409 already_released. `day` in the answer is the yank's day.
R23. GET /exposures?ecosystem= with an empty or any other value is 422.
R24. A plan writes each upgrade's version as the release was written. With shared slots: a plan using fewer than `slots` slots must hold every closing upgrade that rule 3 allows; a plan using exactly `slots` slots owes nothing, not even upgrades that would ride a used slot.
R25. "A package listed twice" in a scan means the same (ecosystem, name); absent and "plain" count as the same.
R26. Dashboard: refresh uses the token of the last successful open and the current filter; any read refused for its token shows dashboard-error and removes the fleet; when reads overlap the latest choice wins; `exposures` has only row children. It is usable at 390, 768 and 1280 px with no sideways scrolling.
R27. Stage-1 import: a stage-1 export is recognised as the service's own; afterwards there are no yanks or freezes, and stage-1 retry keys still replay their stored response, byte-equivalent in content.
R28. Simultaneous full-volume exports (builder's known limit on 264a5d4: 30 at once took up to 2.4 s, about 4 GB to send). The §2 limits apply to every endpoint, but that time is bounded by moving the bytes, and no quarter or client role asks for many exports at once. Recorded as a known limit, not a block. A single export, and an export amid normal load at full volume, must still answer within 1 s.
