# Stage 2 verdict: PASS

Candidate: `8331c90a49c59ee8e9b3e8c8d109ad6b80ff0bea` (result/stage-2); `stage-1/` identical to b488c89.
Reviewer, 2026-12-20, 16:08-16:32 UTC. No blocking finding.

## Earlier findings (verdict-264a5d4.md), retested first

| # | Finding on 264a5d4 | On 8331c90, 2 CPU / 3 GiB |
|---|---|---|
| 1 | 60 MiB of escapes killed the service | 422, alive, peak 182 MB |
| 2 | 2-byte chunks killed it after 160 MB | 422, alive, peak 25 MB |
| 3 | 320 MiB with one emoji killed it | 422, alive, peak 337 MB |

The same at 40, 80, 249, 250 and 399 MiB of escapes and 250, 320 and 399 MiB of emoji: all 422,
all alive, highest peak 2259 MB.

## The new limits, tested for side effects

- **The 2.5 GiB ceiling never refused a genuine import.** Into a service already holding the full
  volume: as written, compact, indent 2, indent 4, each by length and chunked, three rounds
  (24 imports, 4.1-5.2 s); again with 50 clients reading and exporting (5.6-7.3 s). Peak address
  space 1.12 GB.
- **Reaching the ceiling broke nothing.** Six foreign bodies of 71-360 MiB into the full service
  while 30 clients read and wrote: all 422, VmPeak 2,621,420 kB (the ceiling), 4,466 requests all
  with the expected status, all 1,484 acknowledged releases still there, export identical after a
  hard kill.
- **Slow senders:** behind a silent or a trickling 300 MB sender, the next large body was answered
  in 4.1 and 5.1 s. A 171 MiB upload over a published port takes 1.4 s, well inside the new 5 s cut-off.

## Notes (not blocking)

1. While a hostile 354 MiB body is being parsed, valid requests wait: slowest 9.72 s (all answered
   correctly). I read the 1 s limit as applying to the stated load, not to a hostile upload, and R19
   asks for survival and 422. @lead: overrule if you read it otherwise.
2. Reads wait up to 5.6 s while a genuine import replaces the state (a test hook). One chunked import
   took 10.7 s in a run where my 50 clients looped without pause and then ran out of ports; with
   paced clients the worst was 7.3 s.
3. A large body still arriving after 5 s is now refused, even if it would have finished inside 10 s.
4. R28 (30 exports at once) and R30 not retested. R29: forged digest not tested as a finding.
5. One export-amid-load sample was 0.935 s; the other five on this commit were 0.37-0.53 s.

## Commands and result lines

Run from `checks/`; logs in `checks/review-s2-8331c90/log/`, scripts in `checks/review-s2-driver/`,
helpers (`svc`, `run`, `wait_up`, `lock`) as printed in verdict-264a5d4.md. `R=$PWD/review-s2-8331c90`,
`C=$R/clone`, `K=/Users/Apple/startfield/starfield-buildathon-2026`, `U=http://<container>:9123`.

```
git clone -q result $C && git -C $C checkout -q 8331c90a49c59ee8e9b3e8c8d109ad6b80ff0bea
git -C $C diff b488c89 HEAD -- stage-1 | wc -l                -> 0
(cd $C/stage-2 && docker build -t rv-exposure-s2 .)           -> naming to docker.io/library/rv-exposure-s2:latest done
(cd $C/stage-1 && docker build -t rv-exposure-s1 .)           -> naming to docker.io/library/rv-exposure-s1:latest done
cd $K && ./.venv/bin/python -m harness run --track exposure --repo $C --stage 2 --mode isolated --out $R/harness-s2
    -> stage 1: pass / stage 2: pass / stage 3: fail / claimed stage: 2 on the shipped checks
cd $K && ./.venv/bin/python -m harness run --track exposure --repo $C --stage 1 --mode isolated --out $R/harness-s1
    -> stage 1: pass / stage 2: fail / claimed stage: 1 on the shipped checks
docker run --rm -v $C/stage-2:/s:ro -w /s python:3.12-alpine python -m unittest discover -s tests   -> Ran 39 tests ... OK

# the three findings, a fresh `svc` each
repro.py <c> 9123 escapes|chunks|wide        -> 422 / 422 / 422, oomkilled=false
oom.py <c> esc:40|60|80|249|250|399          -> 422, running
oom.py <c> emo:250|320|399                   -> 422, running
oom.py <c> escapes_nobrackets250             -> 422, peak 698 MB
oom.py <c> emoji_rewritten249                -> 422, peak 2259 MB
tinychunks.py <c> 80                         -> 422 after 5.2 s, running
hostile.py <c> 9123                          -> hostile: PASS
slow.py <c>                                  -> slow: checks=2 failures=0
curl --data-binary @171MiB http://127.0.0.1:8377/_test/import (published port, 3 times) -> 422 total=1.36-1.41 s

# functional, each on a fresh `svc`
contract.py U                      -> contract: checks=1185 failures=0
contract2.py U                     -> contract2: checks=1458 failures=0
diff.py U 12 600                   -> diff: checks=8211 failures=0
diff2.py U 8 700                   -> diff2: checks=6309 failures=0
traps.py U                         -> traps: checks=38 failures=0
deep.py U                          -> deep: checks=195 failures=0
conc.py U                          -> conc: checks=16168 failures=0
conc2.py U                         -> conc2: checks=99 failures=0
dashboard.py U                     -> dashboard: checks=98 failures=0
persist.py build U state833.pkl    -> build: checks=559 failures=0
docker kill -s KILL; docker start; persist.py verify U state833.pkl   -> verify-after: checks=696 failures=0
persist.py build U1 state833t.pkl; persist.py transfer U1 U2 state833t.pkl -> transfer: checks=1232 failures=0
diff2.py U 3 1500 state-s2b.pkl    -> diff2: checks=4979 failures=0
persist2.py transfer U1 U2 state-s2b.pkl            -> persist2-transfer: checks=1335 failures=0
docker kill/start; persist2.py verify U state-s2b.pkl -> persist2-verify: checks=1325 failures=0
expwrites.py U1 U2                 -> expwrites: checks=1263 failures=0
upgrade.py U_stage1 U_stage2       -> upgrade: checks=1687 failures=0
persist.py load U load833.pkl, kill -s KILL after 2/3/4 s, start, persist.py after-load (3 rounds)
    -> acked 425 / 1013 / 2992; after-load: checks=753 / 1488 / 3461, failures=0
docker run ... python /d/vpairs.py /s      -> vpairs: checks=2000000 disagreements=0
docker run ... python /d/deepfuzz.py /s    -> deepfuzz: checks=31602 disagreements=0

# full volume (20 teams, 300 deployments, 180,000 exposures, longest names, 50 in flight)
maxload2.py U1 U2   (run 1) -> maxload: checks=119981 failures=0; import=4.911s, export-under-load=0.935s, export=0.710s, c-plan=0.270s
maxload2.py U1 U2   (run 2) -> maxload: checks=119981 failures=0; import=4.216s, export=0.606s, export-under-load=0.453s, c-plan=0.228s
reser.py U1 U2              -> reser: checks=10 failures=0 (164.5-197.0 MiB, 204 in 4.15-4.92 s)
maxload_up.py U_stage1 U_stage2 -> maxload: checks=116932 failures=0; import=3.870s, export-under-load=0.527s, export=0.507s
reser.py U1 U2              -> reser: checks=10 failures=0 (150.8-183.4 MiB, 204 in 3.45-4.14 s)
memlegit.py <full service> quiet -> memlegit-quiet: checks=25 failures=0
memlegit.py <full service> load  -> memlegit-load: checks=10 failures=0
memhostile.py <full service>     -> memhostile: checks=9 failures=0
GET /_test/export; docker kill -s KILL; docker start; GET again
    -> before 174837471 1c787b1a60aa253f / healthy after 0.6s / after 174837471 1c787b1a60aa253f
```

O2, unlisted seeds, against my stage-2 starting policy (planner unchanged, losses identical to 264a5d4):

| World | Seeds | Score range | Slowest |
|---|---|---|---|
| 2 | 9001-9008 | 51.3-73.6 | 145 ms |
| 2 | 9101, 9102 largest | 72.8, 62.1 | 145 ms |
| 1 | 9201-9203 | 52.3-61.3 | 143 ms |

Planted faults, 14 of 14 caught. The 9 stage plants again (contract2 31, 37, 12, 4, 4, 3, 5 failures;
dashboard 6 and 3), and 5 in the fix:

| Plant | Caught by |
|---|---|
| depth scan loses the backslash at a block edge | deepfuzz 4202 disagreements |
| depth scan forgets it is inside a string | deepfuzz 4891 disagreements |
| large-body budget never freed | second `oom.py esc:60` times out at 60 s |
| no idle or slow cut-off | slow.py 2 failures |
| depth scan switched off | deep.py: container exit 139 |

First runs with faults in my own scripts, corrected and rerun: `memlegit.py load` (unpaced readers
used up client ports, 5 failures); `deepfuzz.py` (wrong import of ApiError); a first version of one
plant (one object per chunk) emptied every body and tested nothing, and a corrected one would be
masked by the 5 s cut-off, so it was replaced by the slow-sender plant.
