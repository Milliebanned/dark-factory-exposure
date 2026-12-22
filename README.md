# Exposure: a four-stage dark-factory build

Track: `exposure` (Starfield Labs x BAND Dark Factory Hackathon). The service tracks which software
an organization's deployments run, which advisories it is exposed to, and which upgrades to make each
day with the maintenance time available. The code in this repository was written by agent seats in a
BAND room; see `FACTORY.md` for who they are and how the work moved.

## Layout

| Path | What it is |
|---|---|
| `stage-1/` | Stage 1: the base service (HTTP API, durable SQLite storage, retries, state transfer, planner). Frozen at `b488c89`. |
| `stage-2/` | Stage 1 carried forward and widened: ecosystems and their version orders, shared slots, yanks, freezes, stage-1 import, dashboard. Frozen at `8331c90`. |
| `stage-3/` | Stage 2 carried forward and widened: requirements between releases, `via`, `as_of` history, exact rule-4 search. Frozen at `fe3bd15`; **reviewer PASS on the covered part** (`685372c`); open items in `notes/stage-3/accepted.md`. |
| `stage-4/` | Stage 3 carried forward plus amendments, withdrawals, `since`, late scans, known, acceptances. Candidate `125d1ed`: the supplied checks pass at stage 4 in isolated mode and the modeler matched on 50 of 50 seeds, but the **reviewer blocked it** (late scan about 15 s at full volume against the 1 s limit). **Not reviewer-accepted.** |
| `notes/stage-N/` | Per stage: the ledger (one numbered line per testable statement), rulings, the reviewer's check list and verdicts, the modeler's reference model and findings, builder seeds, blockers and the acceptance record. |
| `mandates/` | One file per seat, copied unchanged from the live mandate. |
| `room.json`, `usage.json` | The full BAND room transcript (to the final stop, 2026-12-22 16:27 UTC), unchanged, and the Claude seats' token usage. |
| `FACTORY.md` | The factory: seats, models, flow, what was caught, cost, capacity stops. |

Each stage folder is a complete service with its own `Dockerfile`, `RUN.md` and source. Frozen
folders never changed after acceptance; the next folder began as a copy in its own commit.

## How to run a stage

Every stage folder works the same way (see its `RUN.md`):

```sh
cd stage-N
docker build -t exposure-sN .
docker run --rm -e PORT=8080 -p 8080:8080 exposure-sN
curl http://127.0.0.1:8080/health
```

Stage 2 and later also serve the operations dashboard at `/dashboard`.

## How to check

From the kit: `python -m harness run --track exposure --repo <this repo> --stage N --mode isolated`.
The reviewer's verdicts under `notes/stage-N/verdict-*.md` list every command run and its result.
