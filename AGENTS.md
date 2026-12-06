# AGENTS.md

Rules for agents working in `Bet-Zero/nbatools` (NBA Tools, not ScoutZero).
This file stays about one page. The owner (B) reset it on 2026-12-06; earlier
rules are in Git history and do not apply unless restated here.

## Start of a session

1. Read this file, then the **Resume checkpoint** in
   `working/nba-tools-completion-program/README.md`, and take its next action.
2. Check live `main` and open PRs. Preserve newer work; never reset or
   force-push another session's branch.
3. Don't restart audits, write new plans or status systems, or ask B for test
   questions.

## The product and the main job

NBA Tools is a website where a person types an ordinary NBA statistics question
and gets the correct answer, with the subject, conditions, sample and metric
they asked for. Data covers 1996-97 onward. One Python engine serves the React
web app, API and CLI; the UI and CLI stay thin.

**The main job is understanding questions:** turning ordinary English into the
right search and the right answer. Most effort belongs there. Progress means
more questions on the **question scoreboard** (see the checkpoint) getting the
correct answer on the live site. Documents, receipts, PR count and activity are
not progress.

## Correctness rules

- Never invent a number. Missing is not zero; unknown stays unknown and is
  labeled as unknown.
- Keep what the person asked: subject, team, season, conditions, metric,
  grouping, ranking and sample. Ordinary wording, shorthand and typos should
  work. Don't drop clauses, invent metrics or force a phrase.
- A refusal is not a pass. Never turn a legitimate question into a refusal,
  skip or xfail to get green.
- Fix shared logic, not single phrases. A third patch for the same cause means
  the shared representation needs fixing.
- Expected values in tests come from real source data or controlled fixtures,
  never from the app's own output. Two engine paths agreeing is not a check.
- No rewrite. Keep the engine, result contracts, React app, immutable data
  versions and useful tests.
- An AI model may only translate a question into a validated structured
  request. It never supplies NBA values or runs unrestricted code or SQL.

## Who played (B, 2026-12-06)

- **Box scores are proof.** A team's box score for a game is complete when its
  players' totals match the team's totals for that game. In a complete box
  score, a player who isn't listed did not play for that team in that game.
- **A player's team on a date** is the team he played for in his nearest game
  before and nearest game after that date. If they agree, that is his team. If
  they differ (around a trade) or one side has no game, that stretch is unknown
  unless an official transaction date settles it, and the answer says so.
- "Team record **without** X" means the team's games in which X did not play
  for that team. "Games X **missed**" or "with X **out**" means games he didn't
  play while on that team. If he was never on the team that season, say so
  plainly and give the team's record (for example, "Anthony Davis didn't play
  for the Lakers in 2025-26; the Lakers went W–L").
- Not playing says nothing about why. Don't claim injury, rest or suspension
  without status data.

## Data: routine updates are automatic and boring

- Historical data from 1996-97 is held. Current-season games are routine
  additions, not releases.
- Routine updates (new games, or corrections to kinds of data already
  published) belong in an **automatic lane**: collect, run automatic checks, go
  live only if the checks pass, otherwise keep the last good data and flag it,
  then back up automatically. Test a restore about monthly. B approves turning
  the lane on once, not each update. Until it's on, current-season data stays
  at its last published cutoff; don't run the manual protected release for
  routine updates.
- The full protected procedure in
  [deployment.md](docs/operations/deployment.md) is only for new kinds of data
  or structural changes, and it keeps its existing owner approval.
- Don't chase small source disagreements by hand. Automatic checks flag them;
  fix what causes a wrong answer on the site and log the rest.
- Never fabricate, substitute, or relabel old data as fresh. Fixtures and
  provisional data never become published real data. New kinds of data get a
  short entry in [data_contracts.md](docs/reference/data_contracts.md).

## How work runs

- One PR per logical change: reproduce, fix, test, merge. Agents merge; B does
  not review PRs. Before merging, all blocking CI must pass on the current head.
- Checks match the risk:
  - Docs and notes: `make docs-governance` and `git diff --check`.
  - Question understanding or calculation: focused tests, blocking CI, a
    real-data check for the affected questions, and review by a separate agent
    session that picks its own wording and works out expected values itself.
  - Website: locked install, build, lint, tests, and look at the result.
  - Release: the broad checks (full Raw QA, filter sweep, desktop and mobile)
    run once per release, not per PR.
- Keep the CI checks in `.github/workflows/ci.yml`. Never suppress failures,
  weaken assertions or raise thresholds. Report skipped and failed tests
  honestly. Real-data checks use the existing R2 validation route in
  deployment.md; ordinary CI stays secret-free.
- Evidence is the PR description plus automatic logs. Don't write hand-made
  evidence files or receipts for routine work; do it only for a new data source.
- The manuals in `docs/operations/` are references for specific jobs. Where a
  manual demands more process than this file, this file wins.

## What needs B

Ask B only for: a product-meaning choice, new costs or paid services,
credentials or permissions, settings changes (Vercel, secrets, branch or
environment protection), large backfills, and deletions or other destructive
operations. Bring one recommendation and the smallest exact action. Never fake
an approval. Standing limits: $0 overage, read-only runtime credentials, public
query-feedback storage off, launch and branding are B's, and the acquisition
laptop is for collecting data only.

## Checkpoint and updates

- The Resume checkpoint is the only to-do list. Replace it rather than append;
  keep it to one screen of plain English: where things stand, the scoreboard
  number, the next action, and anything blocked.
- Updates to B use plain basketball terms: **Now answers; Still wrong or
  missing; Next; Needed from you (usually nothing)**.
- Durable docs go in `docs/`; task material in `working/`. Keep
  `working/nba-tools-completion-program/` tracked: scripts and tests read it.

## Keeping this file short

Adding a rule here means removing or merging another. Only B approves a net new
rule. When Graphify is available, use it for scoped navigation; it is never a
prerequisite.
