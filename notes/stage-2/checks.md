# Stage 2 check list (reviewer)

Written before any stage-2 product code was opened. Sources: the stage-1 and stage-2 text,
`ledger.md` (lines 1-103, O1, O2), `rulings.md` (R1-R27), and the measuring tools
`world_2.py` and `held.py`.

## How a candidate is run

- Fresh clone at the named commit under `checks/<run>/`; `stage-2/` built by its own
  `RUN.md`. `git diff b488c89 <commit> -- stage-1` must be empty.
- Supplied check twice: `--stage 2` must say `claimed stage: 2`; `--stage 1` must still claim 1.
- Own probes: `--cpus 2 --memory 3g --memory-swap 3g`, internal Docker network, PORT that is
  not the default. The frozen stage-1 image is built from the same clone for the upgrade path.
- Oracle: my stage-1 model extended for stage 2 from the text (not the supplied simulator's
  comparison functions, which I use only as a second opinion on version order).
- Every command goes into the verdict with its result line, from a saved log.

## A. Stage 1 behaviour carried over (ledger 1-71, R1-R17)

All stage-1 probes of `checks.md` rerun against `stage-2/`, with `ecosystem: plain` on every
record: contract and check order, random comparison, 50 concurrent, exports during writes,
hard kill during load, restart, transfer with mutated documents, deep and hostile bodies,
full volume with longest names.

## B. Ecosystems and versions

| id | ledger | how it is shown to hold |
|----|--------|-------------------------|
| B1 | 72-74, R20 | Absent = `plain`; `null`, `Plain`, `""`, `npm`, `1` are 422 on release, advisory, scan entry, yank. Same name in two ecosystems: separate releases, advisories, exposures, both runnable by one deployment; a release in one does not satisfy a scan in another. Every answer that names a package carries `ecosystem`. |
| B2 | 75, R25 | Deployment packages ordered by (ecosystem, name): `crane` < `heron` < `plain` < `wren`, then string order. Same (ecosystem, name) twice 422, also absent + `"plain"`; same name in two ecosystems accepted. |
| B3 | 76, R23 | `ecosystem` filter with `limit`, `after`, `deployment_id`, team token; `has_more` under the filter; empty or unknown value 422. |
| B4 | 77, 80 | Per ecosystem, accept and refuse tables at release, both range ends, scan and yank: 64 vs 65 characters; 9 vs 10 digits; leading zeros; spaces, trailing newline, non-ASCII digits, number instead of string. |
| B5 | 81, 82 | wren: `-0`, `--`, `-0a`, `-a-b`, `+01` accepted; `-01`, `-`, `+`, `..`, `_` refused. Order: release above any pre-release; **numeric newer than alphanumeric**; strings by character (`Z` < `a`, `rc10` < `rc9`); prefix older; build ignored. |
| B6 | 83, 84 | heron: 1 to 5 numbers, 6 refused; one suffix; `1.0-rc1`, `1.0post1`, `1.0rc`, `1.0a01` refused. Order `.dev < a < b < rc < none < .post`, number inside a kind, zero padding (`1` = `1.0.0`), epoch first, `0!1.0` = `1.0`. |
| B7 | 85, 86 | crane: one `-`, one `:`, upstream starts with a digit, run of 10 digits refused. Order: `~` < end < letters < `.` < `+`; digit runs numeric (`1.010` = `1.10`); empty digit run = 0 (`1a` = `1a0`); revision absent = `0` = `00`; epoch first. A generated table of several thousand pairs compared through the service. |
| B8 | 78, 79 | "Same version" across spellings: release again is 409 `already_released`; scan accepts another spelling and keeps it; rescan with a new spelling keeps the exposure and shows the new text; range with equal ends 422; advisory echoes ranges as written; yank by another spelling answers the released text; upgrade writes the released text. |

## C. Slots, yanks, freezes

| id | ledger | how |
|----|--------|-----|
| C1 | 3, 4, 59, 87, R24 | Every plan checked by my oracle: window, not frozen, runs, released and not yanked, newer in the ecosystem's order, one per deployment and package, slot cost (non-plain grouped by package and version, plain one each) <= `slots`; if cost < `slots`, no closing pair is left out. Slots 0, 1, 1000; upgrades outnumbering slots. |
| C2 | 87 | Three deployments to `heron libz 2.0` = 1 slot, a fourth to `2.1` = 2, `crane libz 2.0` = 3; `plain` never shares. |
| C3 | 88-90, R22 | Yank: feed only; 200 body; unreleased 409 `unknown_release`; twice (also respelled) 409 `already_yanked`; release again 409 `already_released`; exposures, records and summary unchanged; scan of a yanked release accepted; no later plan targets it under any spelling; rule 4 no longer demands it. |
| C4 | 91-93, R21 | Freeze: team (own) and ops, feed and scanner 403; `from < day`, `until < from`, bad types 422; unknown or other team's deployment 404 at the state step (after `stale_time`, remembered); inclusive bounds, union of freezes; no upgrade and no rule-4 debt while frozen; raises the day. |
| C5 | 64-68 | `/yanks` and `/freezes` take a key: replay, reuse, refusals stored, two teams with one key are independent, a team keeps its keys across a new token. |
| C6 | 9 | 50 concurrent: one yank wins; equal versions under different spellings released together give exactly one 201; a plan answered after a yank or freeze was answered never uses it. |
| C7 | 12, 69 | Yanks, freezes, ecosystems and spellings survive kill, restart, export and import. |

## D. Upgrade from stage 1

| id | ledger | how |
|----|--------|-----|
| D1 | 94, 95, R27 | Build state on the frozen stage-1 image (all endpoints, refusals stored, tokens rotated), export, import into stage-2: 204; every GET equals stage 1's plus `ecosystem: plain`; every stored reply replays with no added field; same key with `"ecosystem":"plain"` added is 409 reuse; days, plans, token history, fix_by hold; no yanks or freezes; then stage-2 operations continue. |
| D2 | 94, R19 | A stage-1 export at its largest (157.5 MB: longest names, 180,000 exposures, 54,000 replies) imports into stage-2 within 10 s, and the stage-2 export of it stays under 1 s. |
| D3 | 70 | Edited, truncated, foreign documents of both formats: 422, nothing changes. |

## E. Dashboard (browser, inside the internal network)

| id | ledger | how |
|----|--------|-----|
| E1 | 96 | `GET /dashboard` 200 HTML with no token; no URL to another host; no request leaves the service's origin in the browser. |
| E2 | 97, 99, 103 | All testids; nothing named `summary-*` or `exposure-*` visible before a successful open; five fields equal `GET /summary` as plain integers, also with large values. |
| E3 | 98, R26 | Wrong, empty, team and feed tokens: `dashboard-error` visible with text, no fleet; wrong token after a good open removes the fleet; good token hides the error. |
| E4 | 100-102 | Five option values; rows are the only children of `exposures`, the first 50 of `GET /exposures` for the filter, in order, by testid with ids containing `.`, `:`; `-package`, `-version`, `-due`, `-state` text, `exploited` before `overdue` before `open`. |
| E5 | 97, R26 | Refresh uses the last successful token and keeps the filter, ignores edits to the input; refused refresh clears the fleet; a slow earlier read never overwrites a later choice. |
| E6 | R26 | Captures at 390, 768, 1280 px in the states: before open, error, fleet, filtered, empty filter, longest ids and versions. No sideways scrolling; readable. |

## F. Limits (ledger 8-11, R18, R19)

Full volume as in stage 1, with four ecosystems, 64-character versions, ids and names, 10
ranges, 180,000 open exposures, many yanks and freezes, 54,000 stored replies: every request
under 1 s (export included), reset and import under 10 s, 50 in flight, memory under 3 GiB,
healthy within 60 s after restart. Plan timing with 1,000 slots, all releases in few
packages, and the largest plan answer.

Hostile bodies (R19): deep nesting; 200 MB and 1 GB; many small objects just under whatever
cap the code sets; chunked; several at once. Each answers in the error envelope and the
process stays up.

## G. Objective O2 and O1

`world_2`: at least six default quarters and two `largest`, seeds builder did not list, each
against my own stage-2 starting policy, with `audit`. `world_1` against `stage-2/` on a few
seeds as well. Any seed not below the baseline, rule break, misreport or response over 1 s
blocks.

## H. Code read and plants

No branch shaped to the simulator or supplied checks; no copied source; no outbound calls;
dashboard assets local and input escaped. At least five plants in the stage-2 changes, chosen
from: wren numeric/alphanumeric order reversed; crane `~` rank; heron padding; slots grouped
by text instead of version; yanked release targeted under another spelling; freeze bound
off by one; stage-1 import adding a field to stored replies; dashboard ignoring the filter on
refresh; `exploited`/`overdue` precedence; packages ordered by name only.
