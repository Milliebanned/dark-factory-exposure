# Stage 2 verdict: BLOCK

Candidate: `264a5d4ccff26fceba50ced533e05c67c36a0aba` (result/stage-2). Reviewer, 2026-12-20, 15:19-15:45 UTC.

Three findings, all against one sentence (R19, `rulings.md`): **"No request body may kill the
process. An oversized or foreign body answers 422; genuine exports at full volume, from stage 1
and stage 2, still import within 10 s."** Everything else I checked passed.

## Blocking findings

Each is one unauthenticated `POST /_test/import` on 2 CPU / 3 GiB. The container ends with
`exit=137 oomkilled=true`; nothing answers afterwards.

1. **A 60 MiB body of string escapes kills the service.** `validation._too_deep` runs
   `_ESCAPE.sub(b"", raw)` whenever a body has more than 32 `[`/`{` and a backslash. That step
   alone peaks at 1070 MiB for a 20 MiB body (`log/parsemem.log`), while `json.loads` of the same
   body peaks at 36 MiB. 40 MiB survives at a 2321 MB container peak; 60, 80, 100 and 250 MiB die.
   The same 250 MB string without the 40 brackets answers 422 at 699 MB.
2. **A chunked body in 2-byte chunks kills the service** after 160 MB of payload (48 s).
   `server._read_chunks` keeps one `bytes` object per chunk, so the byte limit does not bound
   memory.
3. **A foreign body in the export's byte layout with one non-BMP character kills the service** at
   320 MiB, under the 400 MB cap (250 MiB survives at 2518 MB). `transfer._as_written` copies the
   data (`bytes(text)`) and decodes it at 4 bytes a character. Anyone can compute the digest.

The caps on size, containers and commas do not bound any of these three costs. My earlier
`hostile.py` passed (below) while all three were present; `oom.py`, `tinychunks.py` and
`repro.py` are the checks I added.

Reproduce, self-contained (`python repro.py HOST PORT escapes|chunks|wide`, fresh container each):

```python
import hashlib, http.client, socket, sys, time
host, port, case = sys.argv[1], int(sys.argv[2]), sys.argv[3]
MB = 1024 * 1024
try:
    if case == "chunks":            # 160 MB of payload in 2-byte chunks
        s = socket.create_connection((host, port), timeout=120)
        s.sendall(b"POST /_test/import HTTP/1.1\r\nHost: x\r\nTransfer-Encoding: chunked\r\n\r\n")
        for _ in range(80):
            s.sendall(b"2\r\nab\r\n" * 1000000)
        s.sendall(b"0\r\n\r\n"); print(case, s.recv(100).split(b"\r\n")[0])
    else:
        if case == "escapes":       # 60 MiB: 40 empty arrays and one string of \n escapes
            body = b"[" + b"[]," * 40 + b'"' + b"ab\\n" * (15 * MB) + b'"]'
        else:                       # "wide": 320 MiB, export byte layout, one emoji
            data = b'"\xf0\x9f\x98\x80' + b"a" * (320 * MB) + b'"'
            body = b'{"data":' + data + b',"digest":"' + hashlib.sha256(data).hexdigest().encode() + b'","format":"exposure-export-2"}'
        c = http.client.HTTPConnection(host, port, timeout=60)
        c.request("POST", "/_test/import", body=body)
        print(case, c.getresponse().status)
except OSError as e:
    print(case, "no answer:", type(e).__name__)
except http.client.HTTPException as e:
    print(case, "no answer:", type(e).__name__)
```

Result lines (`log/repro.log`):

```
escapes no answer: RemoteDisconnected
escapes: container exited exit=137 oomkilled=true
chunks no answer: ConnectionResetError
chunks: container exited exit=137 oomkilled=true
wide no answer: RemoteDisconnected
wide: container exited exit=137 oomkilled=true
```

On the fix I will retest these three first, then variants at whatever bounds the fix sets
(both digest paths, chunked and not, several at once), then everything again.

## Notes (not blocking)

- The builder's two caps pass every genuine export. Largest stage-2 export: 164.5 MiB, 436,126
  containers (cap 4,000,000), 1,118,096 commas (cap 12,000,000). Largest stage-1: 150.8 MiB,
  435,585 and 1,113,437. Each was imported as written, compact, Python default, indent 2 and
  indent 4 (up to 197.0 MiB): all 204 in 4.9-6.2 s with identical data.
- From reading the code, not tested: a connection that declares a large `Content-Length` to the
  import route takes its share of the 600 MB body budget before it sends anything. Two idle ones
  would stall every other body above 256 KB. No requirement sentence covers this.
- R28 (30 exports at once) not retested.

## What passed

| Area | Result |
|---|---|
| Supplied check, isolated | `--stage 2`: claimed stage 2. `--stage 1`: claimed stage 1 |
| `stage-1/` against b488c89 | diff is 0 lines |
| Full volume (180,000 exposures, longest names) | every request under 1 s, 50 in flight; export 0.64-0.69 s, amid load 0.51-0.80 s; import 3.9-5.0 s |
| Restart at full volume | healthy after 0.6 s, export byte-identical |
| Stage-1 upgrade | 157.5 MB import 3.9 s; replies replayed unchanged |
| Version orders | 0 disagreements in 2,000,000 comparisons with my parser |
| Dashboard at 390/768/1280 | 98 checks, 0 failures; captures read |
| Special cases shaped to checks | none found |

O2, seeds not in `builder-seeds.md`, against my stage-2 starting policy (all below baseline):

| World | Seed | Candidate loss | Baseline loss | Score | Slowest |
|---|---|---|---|---|---|
| 2 | 9001 | 25857781 | 79788899 | 67.6 | 25 ms |
| 2 | 9002 | 16518629 | 33886069 | 51.3 | 63 ms |
| 2 | 9003 | 19958503 | 59675289 | 66.6 | 53 ms |
| 2 | 9004 | 26768100 | 75454966 | 64.5 | 43 ms |
| 2 | 9005 | 18664796 | 53121865 | 64.9 | 26 ms |
| 2 | 9006 | 18860414 | 53645299 | 64.8 | 77 ms |
| 2 | 9007 | 15490439 | 51627594 | 70.0 | 48 ms |
| 2 | 9008 | 16419208 | 62278116 | 73.6 | 21 ms |
| 2 | 9101 largest | 40619321 | 149180668 | 72.8 | 75 ms |
| 2 | 9102 largest | 70518880 | 186113580 | 62.1 | 54 ms |
| 1 | 9201 | 24420265 | 56673245 | 56.9 | 18 ms |
| 1 | 9202 | 26155055 | 54834040 | 52.3 | 52 ms |
| 1 | 9203 | 29967865 | 77393256 | 61.3 | 14 ms |

Planted faults, 9 of 9 caught:

| Plant | Caught by |
|---|---|
| wren numeric/alphanumeric order reversed | contract2 31 failures |
| crane `~` newest | contract2 37, diff2 112 |
| heron no zero padding | contract2 12 |
| no shared slots | contract2 4, diff2 4 |
| yanked release still targeted | contract2 4, diff2 229 |
| freeze end day excluded | contract2 3 |
| packages ordered by name only | contract2 5 |
| dashboard `overdue` before `exploited` | dashboard 6 |
| dashboard refresh drops the filter | dashboard 3 |

## Commands and result lines

Run from `checks/`. Logs are in `checks/review-s2-264a5d4/log/`; scripts in
`checks/review-s2-driver/`. `R=$PWD/review-s2-264a5d4`, `C=$R/clone`,
`K=/Users/Apple/startfield/starfield-buildathon-2026`, `U=http://<container>:9123`.

Helpers (`source review-s2-driver/sh.sh`):

```sh
# helpers: source sh.sh
D=/Users/Apple/startfield/band-work/checks/review-s2-driver
L=/Users/Apple/startfield/band-work/checks/.lock
lock() { mkdir $L 2>/dev/null && echo "reviewer: $1" > $L/owner || { echo "LOCK HELD: $(cat $L/owner)"; return 1; }; }
unlock() { grep -q '^reviewer' $L/owner 2>/dev/null && rm -rf $L; }
# svc <name> [image]: fresh service container on the internal network, 2 cpu / 3 GiB
svc() { docker rm -f $1 >/dev/null 2>&1; docker network inspect rv-net >/dev/null 2>&1 || docker network create --internal rv-net >/dev/null
  docker run -d --name $1 --network rv-net --cpus 2 --memory 3g --memory-swap 3g -e PORT=9123 ${2:-rv-exposure-s2} >/dev/null
  wait_up $1; }
wait_up() { run $1-wait -c "
import time,urllib.request
t=time.time()
while time.time()-t<70:
    try:
        urllib.request.urlopen('http://$1:9123/health',timeout=1); print('$1 healthy after %.1fs'%(time.time()-t)); break
    except Exception: time.sleep(0.1)
else: print('$1 NOT HEALTHY')
"; }
# run <container-name> <python args...>
run() { n=rv-run-$1; shift; docker run --rm --name $n --network rv-net -v $D:/d -w /d -e PYTHONDONTWRITEBYTECODE=1 --entrypoint python df-harness-runner:latest "$@"; }
```

The helper `run` was called with `local` names when jobs ran in parallel. The two image builds
ran while the modeler held the lock; everything after ran under mine.

```
git clone -q result $C && git -C $C checkout -q 264a5d4ccff26fceba50ced533e05c67c36a0aba
git -C $C diff b488c89 264a5d4 -- stage-1 | wc -l            -> 0
(cd $C/stage-2 && docker build -t rv-exposure-s2 .)          -> naming to docker.io/library/rv-exposure-s2:latest done
(cd $C/stage-1 && docker build -t rv-exposure-s1 .)          -> naming to docker.io/library/rv-exposure-s1:latest done
cd $K && ./.venv/bin/python -m harness run --track exposure --repo $C --stage 2 --mode isolated --out $R/harness-s2
    -> stage 1: pass / stage 2: pass / stage 3: fail / claimed stage: 2 on the shipped checks
cd $K && ./.venv/bin/python -m harness run --track exposure --repo $C --stage 1 --mode isolated --out $R/harness-s1
    -> stage 1: pass / stage 2: fail / claimed stage: 1 on the shipped checks
docker run --rm --name rv-unit -v $C/stage-2:/s:ro -w /s -e PYTHONDONTWRITEBYTECODE=1 python:3.12-alpine python -m unittest discover -s tests
    -> Ran 32 tests ... OK

# each on a fresh `svc`, then `run <tag> <script> $U ...`
contract.py U                      -> contract: checks=1185 failures=0
contract2.py U                     -> contract2: checks=1458 failures=0
diff.py U 12 600                   -> diff: checks=8211 failures=0
diff2.py U 8 700                   -> diff2: checks=6309 failures=0
traps.py U                         -> traps: checks=38 failures=0
deep.py U                          -> deep: checks=195 failures=0
conc.py U                          -> conc: checks=16284 failures=0
conc2.py U                         -> conc2: checks=99 failures=0
persist.py build U state264.pkl    -> build: checks=559 failures=0
docker kill -s KILL rv-p; docker start rv-p; persist.py verify U state264.pkl
                                   -> verify-after: checks=696 failures=0
persist.py build U1 state264t.pkl; persist.py transfer U1 U2 state264t.pkl
                                   -> transfer: checks=1232 failures=0
diff2.py U 3 1500 state-s2.pkl     -> diff2: checks=4979 failures=0
persist2.py transfer U1 U2 state-s2.pkl   -> persist2-transfer: checks=1335 failures=0
docker kill -s KILL rv-q; docker start rv-q; persist2.py verify U state-s2.pkl
                                   -> persist2-verify: checks=1325 failures=0
expwrites.py U1 U2                 -> expwrites: checks=2152 failures=0
upgrade.py U_stage1 U_stage2       -> upgrade: checks=1687 failures=0
dashboard.py U                     -> dashboard: checks=98 failures=0

# kill during 16-writer load, 3 rounds: persist.py load U load.pkl (detached), sleep 2/3/4,
# docker kill -s KILL rv-k, docker start rv-k, persist.py after-load U load.pkl
round 1 -> acked 1845, after-load: checks=2314 failures=0
round 2 -> acked 2955, after-load: checks=3430 failures=0
round 3 -> acked 4272, after-load: checks=4750 failures=0

maxload2.py U1 U2                  -> maxload: checks=119981 failures=0; slowest import=4.572s, export=0.693s, export-under-load=0.510s, c-plan=0.280s
reser.py U1 U2   (after maxload2)  -> reser: checks=10 failures=0
maxload_up.py U_stage1 U_stage2    -> maxload: checks=116932 failures=0; slowest import=3.949s, export=0.801s, export-under-load=0.745s
reser.py U1 U2   (after maxload_up)-> reser: checks=10 failures=0
# restart at full volume: maxload2.py U1 U2; GET /_test/export; docker kill -s KILL rv-m1; docker start rv-m1; GET again
before 172500296 4622d76b0d3a... / healthy after 0.6s / after 172500296 4622d76b0d3a...
docker run --rm ... python:3.12-alpine python /d/vpairs.py /s   -> vpairs: checks=2000000 disagreements=0

hostile.py rv-h 9123               -> hostile: PASS
oom.py rv-oom escapes100           -> NO ANSWER, oomkilled=true
oom.py rv-oom escapes_nobrackets250-> 422, peak 699 MB
oom.py rv-oom escapes250           -> NO ANSWER, oomkilled=true
oom.py rv-oom emoji399             -> NO ANSWER, oomkilled=true
oom.py rv-oom emoji_rewritten249   -> 422, peak 2259 MB
oom.py rv-oom esc:40               -> 422, peak 2321 MB
oom.py rv-oom esc:60 / esc:80      -> NO ANSWER, oomkilled=true
oom.py rv-oom emo:250              -> 422, peak 2518 MB
oom.py rv-oom emo:320              -> NO ANSWER, oomkilled=true
tinychunks.py rv-tc 80             -> NO ANSWER: ConnectionResetError after 48.6s, oom=true
python /l/parsemem.py              -> escape re.sub peak MiB 1070; json.loads peak MiB 36
repro.py rv-rp 9123 escapes|chunks|wide -> no answer, exit=137 oomkilled=true (all three)

# quarters: quarter.py http://rv-q?:9123 <seeds> and quarter.py baseline <seeds>, QWORLD=2 or 1
9001-9008, 9101:largest, 9102:largest (world 2), 9201-9203 (world 1) -> table above
# plants: plants/make.py clone/stage-2 plants; docker build -t rv-plant-<name> plants/<name>;
# contract2.py / diff2.py / dashboard.py against each -> table above
```

First runs with faults in my own scripts, corrected and rerun (none was a product fault):
`expwrites.py` (2045 checks, 60 failures) and the kill load (16 failures a round) expected
packages without `ecosystem`; `conc2.py` (1 failure) expected upgrades after every fixing release
was yanked; `maxload2.py` (171 failures) sent a day older than its own plan; `dashboard.py`
stopped on my own stale token after a reset.
