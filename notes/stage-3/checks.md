# Stage 3 check list (reviewer)

Written before any stage-3 product code was opened. Sources: the three stage texts, `ledger.md`
(lines 1-120, O1-O3), `rulings.md` (R1-R38), and `world_3.py` as a measuring tool only.

## How a candidate is run

- Fresh clone at the named commit under `checks/review-s3-<commit>/`; `stage-3/` built by its own
  `RUN.md`. `git diff <frozen> <commit>` must be empty for `stage-1/` (b488c89) and `stage-2/` (8331c90).
- Supplied check three times: `--stage 3` says `claimed stage: 3`; `--stage 2` and `--stage 1` still
  claim theirs.
- My probes: 2 CPU / 3 GiB, internal Docker network, frozen stage-1 and stage-2 images for upgrades.
- Every command goes into the verdict with its result line.

## Line 4 judge

`checks/review-s3-driver/judge.py`. `brute()` tries every combination of one deployment's releases;
`search()` branches only on what a broken requirement forces, so it can judge plans at any size.
`judge_test.py`: 60,000 random deployments, 21,842 solvable, 3,015 needing several upgrades,
0 disagreements (including slot cost 0 for slots already bought, yanks, upgrades already in the plan).

## A. Stages 1 and 2 carried over (lines 1-103)

The whole stage-2 set against `stage-3/`: contract and check order, random comparison, concurrency,
restart, kill under load, transfer and damaged documents, hostile bodies (R19, every earlier crash:
escapes, tiny chunks, wide text, slow senders, at the memory ceiling with traffic), dashboard at
390/768/1280.

## B. `requires` (104-106, R33)

201 record shows `requires` (`[]` when none or omitted) in order and text given. 422: null, non-list,
11 entries, missing or extra field (an `ecosystem` inside too), own name, repeated name, range without
both keys, introduced not older than fixed in that ecosystem's order, bound of another ecosystem's
form. Unreleased required package accepted. Omitted and `[]` are different bodies for a key (R3).
Same release again with other requirements 409.

## C. `via` (111, 112, R32)

Compared on every exposure in random fleets: chains, diamonds, cycles (empty list), a required
package not run, broken requirements still followed, ecosystem of the same name kept apart, version
respelled in a scan, yanked release still supplying its requirements.

## D. Plans (3, 4, 107-110, R24, R34, R35)

- Every plan of random dependency-heavy fleets (mixed ecosystems, shared slots, yanks, freezes,
  slots 0 to beyond demand) judged: rule 3 both directions on the versions after all upgrades;
  no install of an absent package; rule 4 by the judge.
- Constructed cases: the lead's clients-and-library example with 2 and 3 slots; a set needing 5+
  upgrades; a set that fits only because a slot is already bought (cost 0); a set blocked by an
  upgrade already in the plan; an already broken requirement between untouched packages; closing
  that opens another exposure.
- Worst cases at volume, each plan under 1 s: 30 packages per deployment in lock-step chains,
  unsatisfiable chains, root-and-clause (set-cover) shapes with slots one short, dense random
  requirements, 300 different deployments at once, 50 requests in flight.

## E. Reading the past (113-118, R36-R38)

- Oracle keeps the fleet at the end of every day; every `as_of` from 0 to today compared for
  exposures (with `ecosystem`, `limit`, `after`, `deployment_id`, team token), summary and every
  deployment, again after later writes, restart, export and import.
- Same-day open and close absent; same-day close and reopen shows the new run; a later request on
  the same day changes that day; days with no request; criticality and windows as then; exploited,
  overdue and weight as of that day.
- 422: above the highest accepted day, negative, `+1`, `1.0`, `1e0`, spaces, empty, huge; order
  limit, after, as_of before the 404; path 404 first on a deployment; team scoping unchanged.

## F. Upgrades (94, 95, 119, 120, R27, R37)

From the frozen stage-1 and stage-2 images: import 204, every read equal (plus `via`), every stored
reply replays unchanged (no `requires` added), `as_of` below the document's highest day 422 on all
three reads, floor kept through this service's own export/import, cleared by reset; then
dependencies work on the imported releases. Damaged documents of all three formats 422.

## G. Limits (8-12, R16, R19, R28)

Full volume with history: 300 deployments, 180 days of changing scans (54,000), 3,000 releases with
10 requirements each, 600 advisories, longest names. Every request under 1 s including `as_of` at
early, middle and latest days, `limit=500`, plan, and export; reset and import under 10 s, also the
largest stage-1, stage-2 and stage-3 exports and re-serialised copies; memory under the ceiling;
restart healthy within 60 s; 50 in flight.

## H. Objective O3 (O1, O2)

`world_3`, every profile: at least four default quarters and one largest per profile, seeds not in
`builder-seeds.md`, against my own stage-3 starting policy, with `audit`. A few `world_2` and
`world_1` quarters against `stage-3/`. Any seed not below the baseline, rule break, misreport or
response over 1 s blocks.

## I. Code read and plants

No branch shaped to the simulator or checks; no copied source; no outbound calls. At least five
plants in the stage-3 changes: rule 4 searching only single upgrades; rule 3 ignoring requirements
*on* an upgraded package; slot cost ignoring bought slots; `via` following only holding
requirements; `as_of` using today's overdue, exploited or criticality; history floor ignored;
duplicate requirement accepted.
