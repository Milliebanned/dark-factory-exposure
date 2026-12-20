# Exposure service, stage 1

Build and start (from this folder):

```sh
docker build -t exposure-stage-1 . && docker run --rm -e PORT=8080 -p 8080:8080 exposure-stage-1
```

`GET http://127.0.0.1:8080/health` answers `200` once it is ready.

State lives in `/data/exposure.db` inside the container and survives a restart of the
same container, including a hard kill. To keep it across new containers, mount a volume
at `/data`.

Tests (Python 3.12, standard library only):

```sh
python3 -m unittest discover -s tests
```

## Layout

| File | Job |
|---|---|
| `exposure/server.py`, `routes.py` | HTTP transport and routing |
| `exposure/service.py` | check order, callers, retries, reset |
| `exposure/validation.py`, `bodies.py` | request shapes |
| `exposure/commands.py`, `queries.py`, `views.py` | writes, reads, answer shapes |
| `exposure/state.py`, `storage.py`, `transfer.py` | memory, disk, export and import |
| `exposure/risk.py`, `versions.py`, `planner.py` | fix-by and weight, ranges, the daily plan |
