# Alignment pass (2026-12-06)

**Goal:** a person types an ordinary NBA question and gets the correct answer.
Every item below is judged only against that goal, not against what the project
currently says to do. The pass is finite: these areas, one decision each, then
it ends and product work starts.

Verdicts: **Keep** (earns its place) · **Change** (right idea, wrong size or
wiring) · **Cut** (doesn't serve the goal). Items marked **B** need the owner's
yes or no.

## 1. GitHub checks

| Item | Verdict | Reason |
| --- | --- | --- |
| Lint, docs check, website build, production security audit | **Keep** | Each takes seconds to about a minute and catches real breakage. |
| Python tests on 3 versions for every PR | **Change (B)** | The site runs on Python 3.12 only. Run 3.12 on PRs; run all three nightly. |
| A docs/ edit runs the whole fast test suite | **Change** | Only about 5 of 634 test files read docs. A doc edit should run those, taking seconds. |
| Development-only security audit, red for days | **Change** | One low-risk advisory. Fix it so the check is green; a check everyone ignores teaches ignoring. |
| Full test suite on merge and nightly | **Keep** | About 7 minutes; the safety net after merging. |
| Production monitor (is the site up and answering) | **Keep** | Simple, and it's what tells you the site broke. |
| Real-data validation workflow (611 lines) | **Change** | Keep its core job: run questions on real data. Move the backup/restore and inventory jobs into one monthly backup job. |
| One new branch per real-data check | **Change** | This has left 303 leftover branches. Delete each branch automatically after its run. |
| Protected data publication | **Keep** | Only for new kinds of data (see section 5). |

## 2. Tests (634 files)

| Group | Size | Verdict | Reason |
| --- | --- | --- | --- |
| Questions and answers: understanding wording, calculations, results, website and API | ~381 files | **Keep** | This protects the product. |
| Production safety: monitor, readiness, overload limits, safe data loading, backups | part of ~229 | **Keep** | Protects the live site. |
| One-off release paperwork: receipts, evidence pins, single-team slices, capture qualifications | most of ~229; 80 of them read the evidence folder | **Cut (B)**, in step with item 6 | They protect paperwork, not answers. Each change to evidence forces edits to these tests, which keeps the paperwork alive. Retire each one only when the code it guards is replaced. |
| Data collection | ~24 files | **Keep** | Small, and protects the data pull. |

## 3. Question-testing tools

There are seven overlapping ways to test questions: Raw QA, filter sweep,
parser-examples sweep, smoke tests, exploratory review, the synthetic query
fixture, and a document explaining how they differ.

| Item | Verdict | Reason |
| --- | --- | --- |
| Raw QA (621 questions, `make raw-query-answer-qa`) | **Keep as the one system** | It already runs questions end to end with expected answers. |
| Question scoreboard | **Change**: build it as a Raw QA slice, not an 8th system | About 100 real fan questions, scored correct / wrong / refused. Gives the baseline number. |
| Synthetic query fixture | **Keep** | Lets tests run without real data. |
| Filter sweep | **Keep** as a once-per-release check | Catches filters that silently do nothing. |
| Parser-examples sweep, smoke tests, exploratory review | **Fold into Raw QA or cut** | They duplicate Raw QA. |

## 4. Manuals and docs

The 21 manuals in `docs/operations/` total about 48,000 words, and they read
as history ("the owner authorized on…") more than instructions.

| Manuals now | Verdict | After |
| --- | --- | --- |
| deployment (7.7k words), recovery (3.6k) | **Change** | "How the site deploys and rolls back": about 1 page. "Releasing a new kind of data": about 1 page. |
| data availability, product data workflow, data publication, pipeline runbook (~9.8k) | **Change** | One data manual, about 2 pages, built around the routine lane. |
| Raw QA, validation map, filter sweep, parser sweep, smoke, exploratory review, query fixture (~9.6k) | **Change** | One "testing questions" manual, about 1 page. |
| feature promotion rules, routing guardrails (~2.7k) | **Change** | One page on how to add question support: fix shared logic and test with unfamiliar wording. |
| query feedback review and privacy (~5.5k) | **Cut** to a short note | The feature is switched off. |
| working/archive policy | **Cut** | Already one line in AGENTS.md. |
| UI guide, visual QA, observability | **Keep** for now | Not causing the problem; trim later. |
| CONTRIBUTING.md | **Change** | Keep setup and test commands; drop the CI policy that duplicates AGENTS.md. |
| `docs/reference` and `docs/architecture` (~70k words) | **Not now** | They describe behavior. Fix contradictions with the new rules as they come up. |

Result: 21 manuals and ~48k words become about 8 manuals and ~10k words.
After step 4: 9 manuals, about 11.9k words.

**Progress (step 2):** the question-testing, rules and feedback manuals are
done: 12 manuals of about 19k words became 3 of about 1.1k words, and
CONTRIBUTING's CI section is a short table. That leaves 12 manuals and about
30k words. The deployment, recovery and four data manuals (~21k words)
describe the publication process step 4 replaces, so they are rewritten
together with the routine lane in step 4 rather than twice.

**Progress (step 3):** done. Raw QA is the one system: it can now ask the live
site (`--site`), and the question scoreboard is a separate Raw QA file of 111
fan-style questions graded correct / wrong / refused / error
(`make question-scoreboard`). The parser-examples sweep, smoke tests and
exploratory review were cut. Baseline on 2026-12-06: 76 correct, 25 wrong,
10 refused, 0 errors (see the Resume checkpoint for the causes).

## 5. Data publishing

**Today:** adding a day of games is a 12-step manual release with two owner
approvals and a full backup restore each time.

**Change:** a routine lane, running nightly:

1. Collect new games.
2. Build the next data version. Unchanged files are already reused.
3. Run the automatic checks that exist today.
4. Ask about 10 real questions against a test copy.
5. If the checks pass, switch the site over. If they fail, keep the last good data and send a notice.
6. Back up automatically. Test a restore monthly.

Most of these pieces already exist; the work is mostly wiring them together and
removing the manual gates.

**Open question for the design:** NBA sources refuse cloud servers. The options
are the verified alternate archive (cloud, automatic) or the acquisition laptop
on a schedule. The one-page design will recommend one.

**B (once, later):** allow the routine job to publish without a per-run approval
click. That's a GitHub setting only you can change.

**Progress (step 4):** done. The one-page design is
[routine-data-lane.md](routine-data-lane.md). It uses the archive on GitHub
(cloud, automatic), with the laptop as a fallback. It can only run after step 5,
because today the question side demands per-update paperwork for
current-season data. The deployment and recovery manuals and the four data
manuals were rewritten as three short ones (`deployment.md`, `recovery.md`,
`data.md`). Moving the backup jobs into a monthly restore job is part of
building the lane. Deleting finished validation branches automatically moves
to step 6.

## 6. The data/question wall

The question side is meant to read published tables. In practice, about 3,300
lines across 12 files on the question side do data qualification: per-query
receipt and fingerprint checks for current-season data (`qualified_slices`,
`_qualified_query`) and per-team participation packages instead of box scores
(`_participation_observations`, `_dated_membership`, `_membership_games`,
`_team_appearances`, `_team_participation_query`,
`participation_source_packs`, `_latest_original_both`, `_original_minutes`,
`_reported_absence_reasons`, `player_membership`).

**Change:** the data side hands over two things, clean tables and one coverage
date ("data through Dec 4"). Checking that files aren't corrupted stays, once,
at load time. Who played comes from box scores (owner decision, query guide).
The per-team packages and the per-query receipt checks leave the question path,
together with their paperwork tests and tools.

This is the last alignment item and the bridge into product work, because it is
also what makes with/without work for every player.

**Progress (step 5, part 1):** the current season is an ordinary season. Its
receipt is checked once per data version (`qualified_slices.served_slices`),
then its files answer the usual paths, so "this season" is 2026-27 and "last
season" is 2025-26. The per-question gates (wording, routes, single season
only, OR and grouped questions) are gone; what stays is honest: dates after the
cutoff, datasets the season doesn't have yet, and team turnover counts the
source gives only in part are refused in plain words.

**Progress (step 5, part 2):** team records with or without a player read who
played from box scores for every team (PR #733, `_box_score_participation`);
games it can't settle are left out and counted in the answer. Player stats
with or without a teammate and "games X missed" counts (read on each team he
played for) followed in the next PR; tests that only checked the old per-game
ledger were retired. Played checks in a team's last N games and reported-reason
questions still use the old packages. Next: move those last users to box
scores, then retire the per-team participation packages with their paperwork
tests and tools.

**Progress (step 5, part 3, done 2026-12-07):** the question path no longer
reads any per-team package. Every who-played and team-on-date decision comes
from box scores (PRs #735 to #744), and the ledger filters, appearance lists,
dated membership and their tools are deleted. The question side still reads
the official reports for plain report facts: listed-only names, the exact
MM:SS behind a minutes bound, and reported reasons. The source packs
(`participation_source_packs`, `pipeline/team_appearance_coverage` and the
staging tools) are now only used by publication and backup to validate and
restore existing data versions, so they move to the routine data lane work
(roadmap milestone 2) rather than being cut here. Step 5 is done.

## 7. Clutter

| Item | Verdict | Reason |
| --- | --- | --- |
| Evidence folder: 150 MB, 1,901 files, read by 80 tests and 11 tools | **Freeze** | No new files for routine work. Its readers shrink as items 2 and 6 land; archive it later in one step. |
| 74 tool scripts (33k lines), about 25 of them one-off `qualify_*`, `prepare_*`, `audit_*`, `recover_*` scripts | **Cut** in step with item 6 | Keep the core: Raw QA, sweeps, monitor, backup, publication, delivery scope, docs governance, inventory. |
| 664 remote branches (303 validation, 255 Codex) | **Cut (B)** | Delete branches whose PRs merged or closed, and validation branches older than a week. Keep open PRs and #462. |

## Order: six steps, one PR each, then the pass ends

1. GitHub checks (section 1).
2. Manuals (section 4). The deployment, recovery and data manuals move to step 4.
3. One question-testing system plus the scoreboard baseline (section 3).
4. Routine data lane design, one page, for B's one-time OK (section 5), plus the deployment, recovery and data manuals rewritten around it.
5. The data/question wall, retiring paperwork code, tests and tools (sections 2, 6, 7).
6. Branch cleanup, any time after B's OK.

## Decisions (B, 2026-12-06: yes to all)

- **A. Yes.** Run PR tests on Python 3.12 only, with all three versions nightly.
- **B. Yes.** Retire one-off paperwork tests, tools and code as their replacements land. Production-safety tests stay.
- **C. Yes.** Delete stale branches as described in section 7.
- **D. Yes.** Go ahead with the routine-lane design. Turning it on comes later, as its own yes or no.
