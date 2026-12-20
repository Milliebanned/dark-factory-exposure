# Stage 2: accepted and frozen

- Accepted revision: 8331c90a49c59ee8e9b3e8c8d109ad6b80ff0bea (`stage-2/`)
- Verdict: PASS, notes/stage-2/verdict-8331c90.md (commit bfdce42)
- Review rounds: 2 (BLOCK 264a5d4: three kinds of oversized import body got the container killed for memory; PASS 8331c90)
- Check (isolated): `--stage 2`: "claimed stage: 2"; `--stage 1`: "claimed stage: 1"; `stage-1/` identical to b488c89
- Objective O2 (reviewer, 10 seeds the builder did not use): scores 51.3 to 73.6, loss below the stage-2 starting policy on every seed, slowest response 145 ms. Weak spot: small fleets (builder's 60-deployment seeds average 24.5)
- Left open, not blocking: R28 (30 exports at once up to 2.5 s), R29 (forged exports), R30 (import behind slow hostile uploads), R31 (latency during hostile uploads); a large body still arriving after 5 s is refused
- Times (UTC, 2026-12-20): opened 11:03, capacity stop 11:09 to 15:02, first candidate 15:16, BLOCK 15:43, second candidate 16:07, PASS 16:31

`stage-2/` does not change after this point.
- Modeler (other provider), independent comparison on the accepted revision: 20 seeds, no divergence (commit 92c296d, notes/stage-2/model/findings-stage2.md)
