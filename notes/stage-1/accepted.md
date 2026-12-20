# Stage 1: accepted and frozen

- Accepted revision: b488c891661373711149af255df5dd4c26d76ec2 (`stage-1/`)
- Verdict: PASS, notes/stage-1/verdict-b488c89.md (commits 2c866df, 167a021)
- Review rounds: 2 (BLOCK a5ce728: deeply nested body killed the service; PASS b488c89)
- Check: `harness run --stage 1 --mode isolated`: "stage 1: pass", "claimed stage: 1"
- Objective O1 (reviewer, 10 seeds the builder did not use): scores 44.5 to 72.3, mean 55.6, loss below the §14 baseline on every seed, slowest response 114 ms
- Left open: R18 (no request body size cap) carried to Stage 2; the modeler's independent comparison had not been delivered at acceptance
- Times (UTC, 2026-12-20): opened 10:12, first candidate 10:29, BLOCK 10:37, second candidate 10:47, PASS 10:56, accepted 11:00

`stage-1/` does not change after this point.
