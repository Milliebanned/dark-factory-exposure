# Stage 1 rulings (lead). Settled before the first handoff; new ones are appended.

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
