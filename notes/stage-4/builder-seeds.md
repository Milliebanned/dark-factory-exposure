# Builder tuning seeds, stage 4

In-process, `world_4`, one process, `nice -n 19`, no HTTP, no containers (lead's permission). Planner vs the starting policy
(`planner.SMALL_FLEET` raised so `starting.py` runs at every size; WORK budget as in stage 3).

| quarter | seeds | result |
|---|---|---|
| 40 deployments, 3 teams, 30 packages, 90 advisories, 50 days; standard, shared | 1-3 | ties (starting policy followed) |
| 60 deployments, 4 teams, 40 packages, 100 advisories, 60 days; all four profiles | 1-6 | planner below on all 24 |
| 100 deployments, 5 teams, 60 packages, 150 advisories, 60 days; standard, staggered, interrupted | 1-2 | planner below on all 6 |
| default (200 deployments); shared, staggered | 1 | planner below |

Full quarters at default size, slowest answer: 0.48 s (a late scan, which replays the log); restart of a full quarter 0.2 s; `known` read 0.34 s.
Tuned nothing new in stage 4: planner and starting policy are stage 3's, with accepted exposures left off.
