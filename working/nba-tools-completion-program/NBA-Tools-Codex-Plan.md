# NBA Tools | Codex execution plan

**Start with the Lakers’ two missing losses. Finish when a fan can trust the answer and the site stays current on its own.**

[Bet-Zero/nbatools](https://github.com/Bet-Zero/nbatools) · [Live site](https://nbatools.vercel.app) · December 12, 2026 · Starting point [#837](https://github.com/Bet-Zero/nbatools/pull/837)

## Start Codex

Give each session this same brief and **one** of the instructions below. Use separate worktrees or cloud sessions. **Recommended setup is two sessions** so the seven-day trial can start immediately.

| Setup | First session | Second session | Third session |
| --- | --- | --- | --- |
| One | `SOLO — Execute all sections. Start the data trial early.` | | |
| Two | `LEAD — Execute Core, Website and Finish. DATA is assigned separately.` | `DATA — Execute Daily updates only.` | |
| Three | `LEAD — Execute Core and Finish. SITE and DATA are assigned separately.` | `DATA — Execute Daily updates only.` | `SITE — Execute Website only.` |

If no role is specified, use **SOLO** after checking for active work. SOLO assumes all lead duties. In any setup, give the owner a result as soon as the basketball fixes are live. Do not hold them for the end of the trial.

### Instructions for every session

Execute your assignment through testing, review and permitted merge. Skip work already proven on the current version. Do not turn this brief into another planning task or create another copy in the repo.

1. Read `AGENTS.md`, then the **Resume checkpoint** in `working/nba-tools-completion-program/README.md`. Check live `main`, open PRs, local changes and other sessions’ files. Follow current owner decisions in `ROADMAP.md` and `docs/reference/query_guide.md`. Preserve newer work.
2. Start the first failing example in your section. **Wording work is closed** at 256/261. Only 50 cases checked even an answer field or row count. Check the actual numbers and games. Fix wording again only for a real user miss. Leave parked PRs #726 and #462 alone.
3. Work in parallel within the boundaries below. Put your role in the existing PR description so other sessions can find your work. Use that PR and automatic checks for handoffs. If a dependency crosses boundaries, name the missing field, example and expected result there. Continue independent work. No owner coordination required.

| Session | Owns | Coordination |
| --- | --- | --- |
| LEAD or SOLO | Shared Python logic, answer fields, core tests, integration and release | Only this session replaces the existing one-screen Resume checkpoint at a meaningful handoff. |
| SITE | React answer rendering and its tests, using existing fields | Shared response changes, freshness badge and final release |
| DATA | Collection, staged candidate, automated checks, isolated trial workflow and related tests | Shared coverage rules, query behavior, monitoring integration and any production switch |

With one session, reproduce Kleber, get the read-only schedule running early, then finish Core and Website. If trial setup stalls, continue the answer fixes immediately. Use isolated workers if available. With multiple sessions, merge independent fixes as soon as each passes. Refresh from main before touching a shared dependency. Never have two sessions edit the same contract, workflow or checkpoint.

## Core · LEAD

### 1. Fix which games count

Run [Lakers with Maxi Kleber](https://nbatools.vercel.app/?q=Lakers+record+with+Maxi+Kleber+in+2025-26) and the equivalent without him. Compare the game lists to his 43 appearances. The reviewed site returned **20–21 and 33–8**. Both still add to 53–29, so checking the team total alone misses the bug.

| Season and team | With | Without | Games to check by ID |
| --- | --- | --- | --- |
| 2025–26 Lakers · Maxi Kleber | 20–23 | 33–6 | `0022500855`, 1 second · `0022501038`, 9 seconds |
| 2024–25 Clippers · Cam Christie | 10–3 | 40–29 | `0022400596`, scored in 27 seconds |
| 2021–22 Warriors · Draymond Green | 34–12 | 19–17 | `0022100604` |
| 1996–97 Lakers playoffs · Kobe Bryant | 4–5 | No qualifying games | `0049600008`, scored two points |

- Start at `src/nbatools/commands/_box_score_participation.py`. Compare [published game logs](https://github.com/Bet-Zero/nbatools/releases/tag/cloud-backup-47599250351) to [exact box scores](https://github.com/sportsdataverse/hoopR-nba-stats-raw/tree/39448cada4a15d324a64f787062d0a17f399ee4a/nba_stats/json/boxscoretraditionalv3) by game, team and player ID. Source folders use the season’s ending year.
- Fix the shared rule once. Follow the guide’s same-team official time requirement for rounded-zero rows. Distinguish a proven appearance, explicit DNP and unresolved evidence. Preserve complete-box rules and disclose excluded games. If exact evidence is missing in production, prove the fix on a staged copy and identify the smallest approved data change needed. Keep live status open until verified.
- Test a scoreless appearance, an omitted row, incomplete totals, trades, the opponent, two players required together, teammate stats, games missed, last-N checks and splits. Use a bulk comparison for affected rows. No player-specific rules or manual tour of 3,813 zero-minute rows.

**Pass when** the game IDs, answers and displayed samples agree across those four pairs and independent controls. Keep Cleveland 2024–25 with LeVert **33–5**, without **31–13** including **16–5 home / 15–8 road**, and “LeVert out” **8–5 with two uncertain dates**. “Without” includes post-trade games. “Out” means while on the team. Rest requires a documented reason.

### 2. Close the original core promises

Use `working/nba-tools-completion-program/core1-acceptance-map.json` and `tools/core1_acceptance_view.py`. Correct obsolete expectations and verdict logic together. Run `python tools/core1_acceptance_view.py` against pinned real data after the fixes. Keep its output in automatic logs.

- Preserve **12 groups, all 46 K08 IDs, 49 written prompts and two structured checks**. Exercise every variant, including #26’s Boston/New York opponent union and #39–40’s distinct meanings. For #46 verify and use the replacement `test_record_without_player_never_on_the_team_says_so` in `tests/test_record_queries.py`. Retain explicit historical seasons and test moving defaults separately.
- Exercise the 24 Davis entries in one run. They include Reaves, LeBron, scoring thresholds, game lists and team records. Preserve each condition. For the 2025–26 Lakers, “without Davis” gives **53–29**. “Davis out” should explain he never played for them that season and show the team record. A generic empty result fails. Never label all 82 games as rostered absences.
- Separate correct, wrong, missing evidence and awaiting current data. A pending case, skipped check, missing test or refusal cannot make a supported request pass. Check values even for cases labeled “Live”. Verify the actual site separately from the in-process runner.

**Pass when** all 12 group results and every original case are accounted for, every answerable failure is fixed and independently checked, and each blocked case names its missing fact. Report the number passed separately. Keep Core open until pending cases pass on the site. If a real missing fact blocks a case, route it to the right data path and keep shipping the others. Continue Website and Daily updates meanwhile.

## Website · SITE or assigned lead

Start in `frontend/src/components/results/patterns/` with `EntitySummaryResult.tsx`, `ComparisonResult.tsx` and `GameLogResult.tsx`. Use the engine’s requested metric, scope and sample. Keep calculations in Python. Supply a minimal failing example to LEAD if a field is missing.

| Ask | What must be obvious on the first screen |
| --- | --- |
| Wemby blocks per game this season | **3.7 blocks per game** from 82 in 22 through December 4. Recalculate the expectation from raw rows when the cutoff moves. |
| Compare Luka and Shai scoring in 2023–24 | **Dončić 33.9 PPG in 70 games vs Gilgeous-Alexander 30.1 in 75**. Wins must not determine the headline. |
| Kobe highest scoring game | **81 vs Toronto, January 22, 2006**. Label the career search accurately. Include years on dates across seasons. |

**Pass when** all three and a different example of each pattern work on desktop and a narrow phone screen without scrolling sideways to discover the answer. Check the caveat, game details and a reopened link or saved search. Run `npm --prefix frontend ci`, then `run build`, `run lint` and `test` with the same prefix. Hand off the merged change and live examples. Stop there.

## Daily updates · DATA

**Start the seven-day clock as soon as a real scheduled, read-only run works.** Reuse `tools/readiness_refresh.py`, `tools/cloud_refresh.py` and the existing season pipeline. Refer to `working/nba-tools-completion-program/routine-data-lane.md`. Use existing authorized read paths or a verified public backup matched to the active inventory. No new secret reader, production upload, switch, cleanup or settings change during the trial.

### 1. Prove the pipeline catches up

Replay the December 4 generation `qualified-current-core-2026-v2-20261205` against [the December 10 source snapshot](https://github.com/sportsdataverse/hoopR-nba-stats-raw/tree/39448cada4a15d324a64f787062d0a17f399ee4a/nba_stats/json). Keep these dated tests separate from moving live expectations.

| Test | Required result |
| --- | --- |
| Catch-up | **327 → 355** regular-season finals, 710 team rows, 7,844 player rows. Include Dallas–Portland `0022601228` missing from the old schedule. Lakers **17–5 → 18–6**. |
| Corrections | Preserve the confirmed **3 turnovers for Ty Jerome on Nov 29** and **2 for Walter Clayton Jr. on Dec 2**. Detect a later revision without silently reverting either. |
| Last night | At a simulated December 11 Detroit date, find **Austin Reaves, 34 points** across the 13 games of December 10. Keep Cup-only events separate. |
| Failure and recovery | A duplicate, missing side, partial slate, lost game or failed check keeps the last good version and identifies the cause. A rerun with unchanged inputs makes no new version. A missed day catches up. |

### 2. Run unattended without publishing

- Start around **9 a.m. Eastern** with a same-day retry for late arrivals. Recent archive updates arrived after 8 a.m. Use an automated schedule on main so work continues after the session ends. A run counts only if it actually collects, builds, checks and reports that day’s candidate. If scheduling is blocked, finish the replay and checks and identify the precise missing permission. Never count replays as observed days.
- Reconcile schedule, game IDs, competition, teams, finals, scores, unique players, player totals and changed prior rows. Compare about ten representative answers to independently computed source values. Include a record, a leader, a player line, yesterday and a participation split. Keep one actionable alert per unresolved incident.
- Hand the lead seven dated run results from automatic logs with arrival times, latest complete slate, gaps, retries, run cost and projected storage. Account for days off. Test delayed input and recovery even if the week is clean. A broken day requires a fix and successful retest. **Stop before enabling writes.** Leave the scheduled job running for the trial, with the next review date and run link in the PR. No idle chat session or daily owner action.

## Finish · LEAD or SOLO

### While the trial runs

Take over the trial workflow only after DATA hands it off. Use distinct changes for integrating shared rules and for enabling publication.

1. Integrate merged work. Make `/readiness`, `/freshness`, the badge and monitor agree on games due under the **24-hour** rule. A day off is fine. An overdue final must be visible. Show the real date range. Distinguish “last seven days” from “last seven games”. Never silently move a requested calendar window.
2. Ensure ordinary box-score answers keep working without optional reports. Check `_qualified_query.py`, current-season tests, backup and monitoring against a routine candidate without per-update paperwork. Retain exact-time and reported-reason requirements. Preserve old versions. Retire a dependency only after its replacement passes.
3. Limit automated changes to the current schedule, games and existing team/player box-score formats. Reject out-of-scope changes automatically. Prepare the existing all-at-once switch, stale-candidate protection, post-switch checks, rollback, automatic backup and monthly clean restore. Rehearse on isolated copies. Dry-run retention of the newest four versions including active and previous. Protect **every referenced file** across retained versions. The reviewed edition reused 781 of 791 files. Measure current space and growth before proposing deletion.

### One owner decision, then proof on the site

After the successful week and rehearsal, bring one recommendation covering scoped writer permissions, permitted daily changes, cost, rollback and exact retention/deletion scope. **Wait for explicit authorization before enabling writes or deleting anything.** Keep new data types, historical changes and structural migrations on the existing protected path. Keep runtime access read-only, public feedback storage off and overage at $0.

Only once the owner authorizes the exact scope, enable the approved routine workflow on main. Verify the catch-up and **one subsequent real slate arriving automatically**. Check the served version, cutoff, representative answers, monitor, backup and clean restore. Hold or roll back a failed switch under the approved procedure.

**Release check, once on the integrated version.** Run `R2 Real-Data Validation` with `scope: full`, inspect Raw QA and dropped filters even on green, run `make question-scoreboard`, deployment smoke and live desktop/mobile checks. Recheck pending Core cases. Distinguish merged, deployed and verified. Do not call the release complete while a promised core answer is wrong or unverified. Separate honest empty samples from missing ratings, rookie eligibility or late games. Never change the questions just to reach 261.

## How to spend time

- One PR per logical fix. Reproduce, fix the shared cause, test, obtain independent review where required, pass blocking CI on the exact head and merge. For answers, a separate reviewer chooses different wording and calculates expectations from source rows. Start review early. A session cannot review its own fix.
- Use focused tests and targeted real-data checks per affected calculation under `docs/operations/deployment.md`. Use the existing `r2-validation` route. Pin reviewed SHA, generation and applicable manifest hash. Limit each request to 20 tests and 20 Raw QA cases. Serialize shared validation runs across sessions. Cancelled, empty or skipped checks do not pass. Use the existing `codex/*-production-gate` branch pattern when no preview is needed.
- Use PR descriptions and automatic logs. Run `make docs-governance` and `git diff --check` for documentation changes. No new status system, receipts, sweeping cleanup, rewrite or per-player PRs. If the same cause recurs a third time, fix its shared representation. Report only **Now answers / Still wrong or missing / Next / Needed from you**. Escalate genuine owner decisions under `AGENTS.md` with one recommendation.

**Stop this assignment** when the live answers, core checks and automatic update proof pass. If only elapsed time or an owner decision remains, record what will resume the work and the next eligible check in the existing checkpoint. Do not fill the wait with new projects.

## After this release · keep out of the current work

1. **Language comparison.** Test one $0 alternative on a frozen set of real interpretation failures and controls. Run one comparison. Keep it only if it fixes a recurring problem without new silent errors or unacceptable delay. With no such failures, park it. A model may translate into a validated request only.
2. **Next calculation.** Count and list games where two players each satisfy their own condition. LeBron and Davis both scored 30+ in **four** 2023–24 regular-season games (Dec 12, Jan 5, Feb 29, Apr 12). Embiid and Maxey did it **eight** times. Check opponents, teammates and combined totals separately.
3. **Next data.** Verify ratings and standings for all 30 teams at one cutoff, then rookie eligibility including players who left team rosters. Use protected publication. Require a newly answerable live question for each addition. Leave builders, profiles, branding and speculative data work parked.
