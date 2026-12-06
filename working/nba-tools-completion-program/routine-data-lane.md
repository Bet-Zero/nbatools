# Routine data lane: design (2026-12-06)

**Goal:** new games show up on the site the next morning without anyone doing
anything, and a bad night can never break the site.

## Today

Each current-season update is assembled by hand: an agent builds a data bundle
(about 8 MB), commits it into the evidence folder with paperwork, runs the
protected publication workflow, and B clicks approve twice (upload, then switch).
The site is at December 4 because of this, not because data is missing.

## Every night, about 4 a.m. Eastern

1. **Collect.** Read the previous day's finished games from the public NBA
   stats archive on GitHub (`sportsdataverse/hoopR-nba-stats-raw`), which the
   project already uses and has checked against official numbers. GitHub's
   machines can't reach NBA servers directly; this archive is the cloud route.
   If it hasn't caught up yet, nothing changes and the next night tries again.
2. **Build.** Download the live data version and run the existing season
   pipeline for 2026-27 on top of it: schedule, games, team box scores, player
   box scores. Unchanged files are reused, so a night uploads only what changed.
   Nothing is committed to Git.
3. **Check automatically.** The first and third exist today; the others are
   new and small:
   - files are well formed: required columns, unique keys, sane numbers
     (existing raw validation and staged-version validation);
   - **new:** every box score is complete: each team's player totals equal its
     team totals (this is also the rule for who played);
   - nothing shrinks: no published game disappears, and any changed past game
     (a stat correction) is listed (the existing changed-files comparison);
   - **new:** the coverage date is the last day whose games are all final;
   - **new:** about 10 fixed questions (last night's scores for two teams, one
     player's points, a team record, a season leader) answered from the new
     version must match the archive's own box scores.
4. **Go live or keep last good.** If every check passes, switch the site to the
   new version (the existing all-or-nothing switch). If anything fails, don't
   switch: the site keeps the last good data, and the run opens or updates one
   GitHub issue saying what failed.
5. **Back up.** After a switch, the existing backup saves the version to a
   GitHub release. Keep the last 4 versions in storage with the existing prune
   command, which always keeps the active and previous versions. It refuses
   today when versions share unchanged files, so it needs a small change to
   keep files that a kept version still uses. Once a month an automatic job
   restores the latest backup on a fresh machine to prove it works.

The lane may only change current-season files of the kinds above. A new kind of
data, a change to past seasons, or a format change fails the run and goes
through the protected publication, which keeps B's approval.

## Before it can run

1. **Step 5 of the alignment pass (the data/question wall).** Today the question
   side demands per-update paperwork for current-season data (`qualified_slices`).
   It has to read ordinary tables plus the coverage date first, or every nightly
   version would need hand-made paperwork.
2. **Build the workflow and run it in shadow mode for a week:** everything except
   the switch, reporting what it would have done. This measures how soon the
   archive catches up after games and how much storage each night adds.
3. **B's one-time OK** (below). Then the lane switches the site itself.

## B's one-time decision (later, not now)

Allow the nightly workflow on `main` to switch the site's data without a
per-run approval click. In practice: a separate GitHub environment holding a
write key that only this workflow can use. The existing protected publication
and its approvals stay as they are for everything else.

- **Cost:** $0. The repository is public, so GitHub's machines are free, and
  storage stays inside R2's free 10 GB by keeping 4 versions.
- **Worst case:** a bad night fails its checks and changes nothing. If bad data
  somehow passes, one command switches back to the previous version, which is
  always kept, and every version is backed up.
- **Deleting old versions** (beyond the newest 4) is part of this OK.

## Fallback

If the archive stops updating for more than three days, the run's issue says
so. The acquisition laptop can then collect the missing days, and the same
checks and switch apply.
