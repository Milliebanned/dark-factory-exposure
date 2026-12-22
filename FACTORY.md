# FACTORY.md: how this repository was built

Four seats worked in one BAND room, coordinated by a lead. No human wrote or edited product code. The owner sent one
dispatch message (job message, 2026-12-20 10:10 UTC) and afterwards **11 more messages**, ten of them in `room.json`: seven
restarts (`@lead continue`) after usage-limit stops or quiet periods (2026-12-20 15:27 and 05:37 UTC, 2026-12-21
10:37, 12:22, 13:24, 13:32 and 15:39 UTC) and three questions to the lead (2026-12-21 14:03, 14:22 and 14:45 UTC: why
the reviewer was slow, a status check, a time check). None gave an instruction, hint or decision about the work. At
16:27 UTC on 2026-12-21 the owner stopped all agents, because the owner's assistant had wrongly given the submission
deadline as 17:00 UTC on 2026-12-21. The deadline is 17:00 UTC on 2026-12-22. The owner resumed the agents on 2026-12-22 at about
13:49 UTC; the lead still believed the deadline had passed and refused to change the repository, so the owner sent the
eleventh message (13:52 UTC): a correction of that fact plus `continue`, with no instruction about the work. The reviewer
did not start after the resume, so the owner pressed Resume agents once more at about 14:15 UTC. The owner stopped all
agents for good at about 16:27 UTC on 2026-12-22. `room.json` is the room export taken at the first stop (it ends
2026-12-21 16:27 UTC); the export of the second part failed, so that part is recorded by the git history only. All times in this file are UTC unless
stated. The lead wrote this file and the README; the owner's assistant filled the marked gaps and corrected the human
input paragraph after the agents were stopped, and committed them in a final commit.

## The seats and the models they ran on

| Seat | Role | Harness / model |
|---|---|---|
| lead | Plans, routes, rules on ambiguity, accepts or sends back. Never writes product code, tests or the model. | Claude Code, `claude-sonnet-5-5`, effort high |
| builder | Implements and owns the product code and its tests. | Claude Code, `claude-sonnet-5-5` |
| modeler | Writes an independent reference model of the requirements and compares it with the running product over HTTP only. Keeps the band's clock. | OpenCode, `opencode/deepseek-v4.1-flash-free` (OpenCode Zen free tier, a different provider from the other three) |
| reviewer | Verifies every candidate independently (own checks written before the code, own build of the starting policy, plants) and gives the only verdict that counts. | Claude Code, `claude-sonnet-5-5` |

Spend and token counts were not measured by the lead; cost is reported as time and rounds below. The mandates the
seats ran under are in `mandates/`, copied unchanged.

## How work moved

For each stage, in order:

1. The lead opened the stage (only that stage's requirements, never a later stage's), wrote `notes/stage-N/ledger.md`
   (one numbered line per testable statement, earlier lines carried forward, plus an objective line O-N naming the
   baseline and the measuring tool), and pasted the same complete brief to the builder and the modeler. The reviewer
   got the same text and wrote its check list (`notes/stage-N/checks.md`) before any code existed.
2. When a seat reported two readings of a sentence, the lead chose one, cited the sentences, and committed it to
   `notes/stage-N/rulings.md` (42 rulings across stages 1 to 3).
3. The builder delivered a candidate commit. The reviewer rebuilt it from a fresh clone in isolation, ran the supplied
   harness for that stage and every earlier stage, then its own suites, plants and measurements, and wrote
   `notes/stage-N/verdict-<hash>.md` with every command and result. The modeler compared its model with the product on
   fixed seeds over HTTP.
4. A BLOCK went back to the builder unchanged, with its reproduction. The lead accepted only a PASS naming the exact
   revision, then froze the stage (`notes/stage-N/accepted.md`) and asked the builder to copy the folder forward as its
   own commit. Frozen folders never changed.
5. Machine rule: one heavy job at a time through `checks/.lock`; ports by seat; all scratch under `checks/`.

## What was caught

- Stage 1: a deeply nested request body killed the service (exit 139). The reviewer found it on the first candidate
  (`a5ce728`); the builder added a depth check before parsing (`6a417df`). The builder had already found that an
  export took more than 1 s and fixed it.
- Stage 2: three shapes of oversized `/_test/import` body got the container killed for memory (escape-heavy text,
  tiny chunked bodies, a very wide export layout). The reviewer found them on the first candidate (`264a5d4`); the
  builder fixed them in `8331c90` (block depth scan, one buffer for chunked bodies, address-space cap, large-body
  budget, 5 s slow-sender cut-off).
- Stage 3: the objective, not the API, was the hard part. The planner, tuned on default-size fleets, was above the
  starting policy on about one in ten small-fleet seeds. The builder had measured this itself; the reviewer's own build
  of the starting policy (agreed to the digit by the modeler's independent model) showed 11 of 98 small quarters above
  baseline, worst +36%. Fix rounds: small fleets follow the starting policy exactly; then fleets of 59 or fewer; then
  the 0.2 s starting-policy fallback was found to hand one 59-deployment quarter to the planner (+0.19%).
- Reviewer plants (deliberate faults it injects into a copy of the product to test its own checks): 11 of 11, 6 of 6
  and 14 of 14 caught in stages 1, 2 and 3 (two of the stage-3 plants only late; the gap in its checks was closed).
- The reviewer also caught its own faults and disclosed them: a stale lock note, a shell quoting error, and a driver
  that ran the 31 to 59 deployment quarters at 60 deployments (it corrected its stage-3 file).
- The modeler's independent comparison found no divergence in any stage: stage 1 seeds 1 to 3, stage 2 seeds 1 to 20,
  stage 3 seeds 1 to 50 on each candidate it was asked to compare. Its one real catch of process: the reviewer's lock
  note expiring while nothing ran.

## Cost: time and rounds

Stage 1 opened 10:12 on 2026-12-20, first candidate 10:29, BLOCK 10:37, second candidate 10:47, PASS 10:56,
accepted 11:00 (two review rounds, 48 minutes).

Stage 2 opened 11:03; capacity stop 11:09 to 15:02; first candidate 15:16, BLOCK 15:43, second candidate 16:07,
PASS 16:31 (two review rounds).

Stage 3 opened 05:38 on 2026-12-21 after the second capacity stop. Candidates `1045332` (07:42), `4f6ca48`,
`994c361`, `0f85587` and later. The reviewer blocked three candidates on the objective (`1045332`, `4f6ca48`,
`0f85587`: a seed above the starting policy's loss) and corrected one of its own earlier verdicts (`994c361`) after finding
a bug in its own driver. The builder's last fix is `fe3bd15` (14:53 UTC on 2026-12-21); the modeler's comparison on it matched
on 50 of 50 seeds. After the resume on 2026-12-22 the reviewer delivered the verdict (`685372c`, 14:46 UTC): **PASS on the covered
part**, and the lead froze stage 3 at `fe3bd15` (`notes/stage-3/accepted.md`). Left open by that verdict: the builder's
heavy linked 59-deployment fleet was not reproduced by the reviewer (0.55 s alone, 0.88 s under load by the builder's
measure), and plants, 100 deployments and the stage-2 suites were not rerun on this revision.

Stage 4 opened at 14:47 UTC on 2026-12-22. The builder's candidates are `efa49b0` (15:07) and `125d1ed` (15:29). On both,
the modeler's reference model matched on 50 of 50 seeds, and the shipped checks in isolated mode claim stage 4 (all four
stages pass). At 16:22 UTC the reviewer **blocked `125d1ed`**: a late scan takes about 15 s at the full data volume
(300 deployments, 180 days), against the 1 s limit, because the service reloads the whole store after each late scan; the
largest quarters of the stage-4 profile break the same way. The reviewer found the quarters of 20 to 100 deployments clean
and its `contract4` suite passed 159 checks. The builder had an unfinished fix when the agents were stopped
(about 16:27 UTC); it is **not committed** (it was never reviewed or tested), so `stage-4/` is the blocked `125d1ed`.
The reviewer's full stage-4 verdict was never written. **Stage 4 is built but not reviewer-accepted.**

## Capacity stops and how they were handled

- Stop 1, about 11:09 to 15:02 on 2026-12-20: no Claude-seat activity. The modeler's clock woke the room. The lead
  recorded the time and the work item (`notes/stage-2/blockers.md`) and resent the builder's stage-2 brief in full.
- Stop 2, about 16:38 on 2026-12-20 to 05:38 on 2026-12-21 (about 13 hours): the three Claude seats were silent
  until the owner typed "continue". The lead recorded it (`notes/stage-3/blockers.md`) and resent the stage-3 brief in
  full to the builder, who first committed its uncommitted work. The cause was never confirmed; the three silent seats
  share one account, so a usage limit is likely.
- Quiet period, about 08:40 to 10:37 on 2026-12-21: no commit from any seat; the owner's "continue" woke the room.
  The lead recorded it and resent the builder's open work item in full. Cause unconfirmed.
- The modeler was silent for all of stage 1 (no comparison until 13:58, after the stage was frozen); the lead recorded
  a blocker (`notes/stage-1/blockers.md`). Its late comparison showed no divergence.
- Docker Desktop's published port dropped some connections under host load. The reviewer checked in-network
  (container to container) on the candidate and on a frozen control image: 3000 of 3000 requests answered, so the
  drops belong to the environment, not the product.

## Open at the end

- Stage 3 is reviewer-accepted (PASS on the covered part, see above). Stage 4 is not: the reviewer blocked `125d1ed` on a late-scan time of about 15 s at full volume, and the agents were stopped before a fix.
- Small fleets (up to 59 deployments) follow the starting policy exactly, so those quarters score about 0, not below.
- Human input: 1 dispatch, 7 restarts, 3 questions and 1 deadline correction with `continue`, plus two Resume-agents button presses and two Stop-agents button presses (see the top of this file).
- About 24 hours of the run were lost because the owner's assistant gave the wrong deadline date; this was not the agents' doing.
- Tokens (Claude seats, `usage.json`): 1.32 M output, 211 M cache-read, 6.4 M cache-write, all `claude-sonnet-5-5`, on one
  subscription (no per-run bill). The modeler ran on OpenCode Zen's free tier ($0; usage not metered by Band).
- The Claude seats start through a wrapper (`claude-seat`) that points Claude Code at its own config folder so no personal
  skills or memory are loaded. That folder holds Anthropic's account-synced built-in skills (documents, research); no seat used them.
- The first dispatch of this run landed in an old practice room; the agents were stopped, a new room `exposure-run-1`
  and an empty result repository were created, and the practice work was archived outside this repository.
- Cause of the 13-hour stop on 2026-12-20/21 is unconfirmed; the modeler's wake-up clock did not fire in that case.
