# Verdict: PASS for b488c891661373711149af255df5dd4c26d76ec2 (stage 1)

Reviewer, 2026-12-20. Replaces the BLOCK on a5ce728. No blocking finding.

## Earlier finding, retested first

1. Deeply nested body killed the service (exit 139): **fixed**. The original reproduction now
   answers 422 on `/_test/reset` and 401 on `/releases` without a token, and the process keeps
   serving. 195 further cases pass: 33 to 2,000,000 levels on reset, import and two POSTs,
   attempts to hide nesting behind escapes and quotes, and tokens full of brackets still
   accepted and carried through export and import.

## What held, all run again on b488c89

| what | result |
|---|---|
| Supplied check, `--stage 1 --mode isolated` | `stage 1: pass`, `claimed stage: 1 on the shipped checks` |
| Product's own tests | 19 tests OK |
| Contract cases against my model | 1,185 checks, 0 failures |
| Random operations against my model, 8 seeds x 500 steps, every plan checked for rules 3 and 4 | 4,594 checks, 0 failures |
| Rule 4 traps | 38 checks, 0 failures |
| 50 concurrent | 16,284 checks, 0 failures |
| Hard kill and restart (retry keys now include quotes, backslashes, a tab and a non-ASCII byte) | 696 checks, 0 failures |
| Hard kill during 16-writer load, 3 rounds, effects checked | 0 acknowledged writes lost or changed |
| Export into a second container, re-import, 67 bad documents | 1,232 checks, 0 failures |
| **New:** 5 exports taken while 12 writers ran, each imported and checked for one consistent moment | 2,115 checks, 0 failures |

## Limits (2 vCPU / 3 GiB, no outbound)

**New:** every name at its longest (64-character ids and package names, 200-character retry
keys, 10 ranges per advisory), 180,000 open exposures and 54,000 stored scan replies.
116,930 checks, 0 failures.

| request | slowest |
|---|---|
| export, 157.5 MB | 0.71 s (first), 0.62 s with 50 in flight |
| import of it | 3.9 s |
| 50 in flight | 0.15 s |
| plan of 1,000 slots / publication / summary | 96 ms / 76 ms / 66 ms |
| restart to healthy | 0.5 s |

My a5ce728 run used short ids and so missed the export time over 1 s that the builder found
and fixed in bc8c996.

## Objective O1

Baseline: my own §14 implementation. Same seeds as before, none of them the builder's. Every
run passed `audit`.

| seed | score a5ce728 | score b488c89 |
|---|---|---|
| 9101 | 55.9 | 57.7 |
| 9102 | 52.3 | 54.4 |
| 9103 | 53.0 | 53.5 |
| 9104 | 42.7 | 44.5 |
| 9105 | 52.9 | 55.6 |
| 9106 | 46.7 | 48.0 |
| 9107 | 54.8 | 55.4 |
| 9108 | 55.5 | 56.2 |
| 9201 largest | 70.8 | 72.3 |
| 9202 largest | 56.3 | 58.3 |

Lower loss than the baseline on every seed. Slowest response 114 ms, with other containers
running.

## Planted faults on the changed parts

All 6 caught: escapes not stripped by the depth check; brackets inside strings counted;
export dropping stored 409s; export read in two transactions; imported replies stored under
the wrong caller and key; planner skipping an upgrade that removes no net risk.

## Note, not a block

A body of about 200 MB sent to `/_test/reset` with no token gets the container killed for
memory (`OOMKilled`, exit 137). 100 MB is answered 422 in 5.9 s. No sentence sets a body
size, and the stated data volume is far below this: the largest genuine document I produced,
an export at every maximum, is 157.5 MB. So I rank it outside the requirements. A reader who
takes "a malformed body ... is `422`" to cover any size would call it a break; that is
@lead's ruling to make. A cap would have to stay above the largest genuine export.

Lead's ruling R18: a body size cap is not a Stage 1 requirement and does not block; it becomes
a hardening item when Stage 2 opens.

Driver and logs: `checks/review-s1-driver/`, `checks/review-s1-b488c89/`.

## Commands and result lines

Added after the verdict at lead's request. Nothing was rerun. Result lines are copied from the
saved logs, or from the command output where no log was saved (marked *).

```sh
W=/Users/Apple/startfield/band-work
R=$W/checks/review-s1-b488c89
D=$W/checks/review-s1-driver
KIT=/Users/Apple/startfield/starfield-buildathon-2026
```

Two shell helpers (`$D/sh.sh`) stand for these commands:

```sh
# svc NAME [IMAGE]   (IMAGE defaults to rv-exposure-s1), then wait for /health
docker rm -f NAME
docker network create --internal rv-net        # if missing
docker run -d --name NAME --network rv-net --cpus 2 --memory 3g --memory-swap 3g -e PORT=9123 IMAGE

# run TAG SCRIPT ARGS...
docker run --rm --name rv-run-TAG --network rv-net -v $D:/d -w /d -e PYTHONDONTWRITEBYTECODE=1 \
  --entrypoint python df-harness-runner:latest SCRIPT ARGS...
```

### Clone, build, crash retest

```sh
git clone -q $W/result $R/clone && cd $R/clone && git checkout -q b488c891661373711149af255df5dd4c26d76ec2 && git rev-parse HEAD
```
`b488c891661373711149af255df5dd4c26d76ec2` *

```sh
cd $R/clone/stage-1 && docker build -q -t rv-exposure-s1 .
docker run -d --name rv-s1-repro -p 127.0.0.1:8301:8080 -e PORT=8080 rv-exposure-s1
python3 -I -c 'import http.client
for p in ("/_test/reset","/releases"):
    c=http.client.HTTPConnection("127.0.0.1",8301,timeout=5); c.request("POST",p,b"["*20000); r=c.getresponse(); print(p,r.status,r.read()[:90])'
docker inspect -f '{{.State.Status}}' rv-s1-repro
```
`/_test/reset 422 b'{"error":{"code":"validation_failed","message":"body is nested too deeply"}}'` *
`/releases 401 b'{"error":{"code":"unauthenticated","message":"missing or unknown token"}}'` *
`running` *

```sh
svc rv-s1; run dp deep.py http://rv-s1:9123
```
`deep: checks=195 failures=0 tags=[]` *

### Supplied check and product tests

```sh
cd $KIT && PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m harness run --track exposure --repo $R/clone --stage 1 --mode isolated --out $R/harness
```
`stage 1: pass` * / `claimed stage: 1 on the shipped checks` * / `8 passed, 1 warning in 0.34s`
(`harness/stage-1.log`)

```sh
cd $R/clone/stage-1 && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
```
`Ran 19 tests in 1.416s` / `OK` *

### Contract, random comparison, traps, concurrency

```sh
svc rv-s1; svc rv-s1b; svc rv-s1c
run c contract.py http://rv-s1:9123      > $R/contract.txt
run df diff.py http://rv-s1b:9123 8 500  > $R/diff.txt
run tp traps.py http://rv-s1c:9123       > $R/traps.txt
svc rv-s1; run cc conc.py http://rv-s1:9123 > $R/conc.txt
```
`contract: checks=1185 failures=0 tags=[]` (this script's own nested bodies stop at 1,000
levels; `deep.py` above covers the greater depths)
`diff: checks=4594 failures=0 tags=[]`
`traps: checks=38 failures=0 tags=[]`
`conc: checks=16284 failures=0 tags=[]`

### Restart, transfer, hard kill, export during writes

```sh
svc rv-s1; run pa persist.py build http://rv-s1:9123 state.pkl
docker kill -s KILL rv-s1; docker start rv-s1; run pa persist.py verify http://rv-s1:9123 state.pkl
```
`build: checks=559 failures=0 tags=[]` / `verify-after: checks=696 failures=0 tags=[]`

```sh
svc rv-t1; svc rv-t2; run pt persist.py build http://rv-t1:9123 state2.pkl
run pt persist.py transfer http://rv-t1:9123 http://rv-t2:9123 state2.pkl
```
`export 200 0.006s 137358 bytes` / `transfer: checks=1232 failures=0 tags=[]`

```sh
for round in 1 2 3; do
  svc rv-k
  docker run -d --name rv-k-ld --network rv-net -v $D:/d -w /d -e PYTHONDONTWRITEBYTECODE=1 \
    --entrypoint python df-harness-runner:latest persist.py load http://rv-k:9123 load.pkl
  sleep $((round+1)); docker kill -s KILL rv-k; docker wait rv-k-ld; docker logs rv-k-ld; docker rm rv-k-ld
  docker start rv-k; run kv persist.py after-load http://rv-k:9123 load.pkl
done
```
`load: sent 513 acked 497` / `after-load: checks=869 failures=0 tags=[]`
`load: sent 1633 acked 1617` / `after-load: checks=2097 failures=0 tags=[]`
`load: sent 3699 acked 3683` / `after-load: checks=4163 failures=0 tags=[]`

```sh
svc rv-e1; svc rv-e2; run ew expwrites.py http://rv-e1:9123 http://rv-e2:9123
```
`expwrites: checks=2115 failures=0 tags=[]`

### Full volume, longest names

```sh
svc rv-s1; svc rv-s1b; run m maxload.py http://rv-s1:9123 http://rv-s1b:9123 > $R/maxload.txt
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' rv-s1 rv-s1b
docker kill -s KILL rv-s1; docker start rv-s1     # then wait for /health
```
`summary {'day': 179, 'exploited_open': 45000, 'open_exposures': 180000, 'overdue': 0, 'risk': 87224382}`
`export: 200 0.713s 157.5 MB` / `import: 204 3.896s` / `export-under-load: 200 0.623s 157.6 MB`
`maxload: checks=116930 failures=0 tags=[]`
`rv-s1 66.73MiB / 3GiB` * / `rv-s1b 175.6MiB / 3GiB` * / `rv-s1 healthy after 0.5s` *

### Objective

```sh
svc rv-q1; svc rv-q2; svc rv-q3; svc rv-q4
run q1 quarter.py http://rv-q1:9123 9101 9102 9103           > $R/q-cand1.txt
run q2 quarter.py http://rv-q2:9123 9104 9105 9106           > $R/q-cand2.txt
run q3 quarter.py http://rv-q3:9123 9107 9108                > $R/q-cand3.txt
run q4 quarter.py http://rv-q4:9123 9201:largest 9202:largest > $R/q-cand4.txt
# baseline, run during the a5ce728 review; it does not depend on the candidate
run b1 quarter.py baseline 9101 9102 9103 9104
run b2 quarter.py baseline 9105 9106 9107 9108
run b3 quarter.py baseline 9201:largest
run b4 quarter.py baseline 9202:largest
```

| seed | baseline loss | candidate loss | candidate slowest (s) |
|---|---|---|---|
| 9101 | 68712241 | 29063062 | 0.113 |
| 9102 | 74595034 | 34036200 | 0.052 |
| 9103 | 79488910 | 36948503 | 0.034 |
| 9104 | 84959427 | 47144263 | 0.112 |
| 9105 | 79311338 | 35224967 | 0.052 |
| 9106 | 57717574 | 30032909 | 0.031 |
| 9107 | 63644916 | 28359659 | 0.114 |
| 9108 | 88162674 | 38580960 | 0.052 |
| 9201:largest | 241724520 | 67050846 | 0.113 |
| 9202:largest | 264589152 | 110206019 | 0.025 |

### Planted faults

```sh
python3 -I $R/plants/plant.py
for i in 1 2 3 4 6 8; do docker build -q -t rv-plant-q$i $R/plants/q$i; done
# each against its own svc ... rv-plant-qN containers
run d1 deep.py URL; run d2 deep.py URL
run t3 persist.py build URL q3.pkl; run t3 persist.py transfer URL URL2 q3.pkl
run e4 expwrites.py URL URL2
run t6 persist.py build URL q6.pkl; run t6 persist.py transfer URL URL2 q6.pkl
run p8 traps.py URL
```
`q1: SERVICE DIED /_test/reset esc-quote`, `deep: checks=121 failures=1 tags=['crash']`
`q2: deep: checks=195 failures=10 tags=['heavy-token-new', 'heavy-token-reset']`
`q3: transfer: checks=1232 failures=2 tags=['imported-final', 'imported-replay']`
`q4: expwrites: checks=1453 failures=52 tags=['effect', 'scan-state']`
`q6: transfer: checks=1232 failures=279 tags=['imported-final', 'imported-replay']`
`q8: traps: checks=38 failures=2 tags=['plan-rules', 'traps']`

### Very large body

```sh
svc rv-s1; run big bigbody.py | tee $R/bigbody.txt
docker inspect -f 'oom={{.State.OOMKilled}} {{.State.Status}} exit={{.State.ExitCode}}' rv-s1
```
`50 MB -> 422 2.7 s` / `100 MB -> 422 5.9 s` / `200 MB -> no response: RemoteDisconnected`
`oom=true exited exit=137` *
