# Exposure service, stage 4

Build and start (from this folder):

```sh
docker build -t exposure-stage-4 . && docker run --rm -e PORT=8080 -p 8080:8080 exposure-stage-4
```

`GET http://127.0.0.1:8080/health` answers `200` once it is ready, and the operations
dashboard is at `http://127.0.0.1:8080/dashboard`. An export of the stage-1, stage-2 or stage-3
service can be loaded with `POST /_test/import`; the past can then be read from the
highest day of that export on.

State lives in `/data/exposure.db` inside the container and survives a restart of the
same container, including a hard kill. To keep it across new containers, mount a volume
at `/data`.

Tests (Python 3.12, standard library only):

```sh
python3 -m unittest discover -s tests
```

## How stage 4 keeps time

Every accepted write is stored as one event (`ev`, numbered in the order accepted); the state
is rebuilt by replaying events sorted by day, then acceptance order. That is what lets a late
scan (up to 14 days below the highest day) take its place in the past, and what `known` replays
a prefix of (`State` built from the rows before the first request dated above `known`).
Exposures are settled as each event is applied; acceptances are read when an answer is made.
The planner and the starting policy run with exposures accepted on the plan's day left off
(`state.without_accepted`).

## Layout

| File | Job |
|---|---|
| `exposure/server.py`, `routes.py` | HTTP transport and routing |
| `exposure/service.py` | check order, callers, retries, reset |
| `exposure/validation.py`, `bodies.py` | request shapes |
| `exposure/commands.py`, `queries.py`, `views.py` | writes, reads, answer shapes |
| `exposure/state.py`, `storage.py`, `transfer.py` | memory, disk, export and import |
| `exposure/risk.py`, `versions.py`, `packages.py` | fix-by and weight, version orders, package identity |
| `exposure/history.py` | end-of-day snapshots, `as_of` reads, the history floor |
| `exposure/topology.py` | requirements between running packages, `via` |
| `exposure/catalog.py`, `resolve.py` | release tables as bit masks; exact search for allowed sets of upgrades |
| `exposure/planner.py` | the daily plan: greedy buying, then the exact rule-4 completion |
| `exposure/limits.py`, `incoming.py` | what a request body may cost, and reading it within that |
| `exposure/dashboard.html` | the operations page |

Request bodies are limited to 8 MB, or 400 MB for an import (250 MB if re-serialised). The
process caps its address space at 2.5 GiB, so run it with 3 GiB as above; a body that would
need more is answered 422.
