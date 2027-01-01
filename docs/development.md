# Development and release

Use Python 3.12, uv, Make and the Node version in `.nvmrc`. Run commands from
the repository root. `make setup` installs locked dependencies into `.venv`
and `frontend/node_modules`. Never commit local environments or data outputs.

| Command | What it verifies |
| --- | --- |
| `make check` | Python lint and formatting, frontend lint |
| `make test` | Offline source replay, data integrity, independent calculations, HTTP protections and integration |
| `make test-data` | Historical coverage, real answers, source consistency and temporary rebuilds using a [restored generation](data.md) |
| `make test-web` | React behavior including drafts, error states and result layouts with isolated inputs |
| `make build` | TypeScript and the production frontend bundle |

For a focused check run `.venv/bin/python -m pytest tests/statistics` or
`npm --prefix frontend test -- src/test/resultRenderer`. Keep real source
checks marked `needs_data`. Use controlled rows for calculations and
small independent source extracts for known answers. Keep pure
interpretation tests in `tests/interpretation/` free of NBA files and network
access. Integration tests may use an isolated restored generation.

Run `.venv/bin/nbatools-cli --help` for data operations. After building the
website, run `.venv/bin/nbatools-api` for the local website and API. For
frontend development, use `npm --prefix frontend run dev` alongside the API.
With a selected generation, the CLI accepts JSON directly or on stdin.

```sh
echo '{"season":"2025-26","season_type":"Regular Season","steps":[{"wl":"W"},{"stat":"ast","min_value":5}],"metric":"pts","calculation":"average","rank":"desc","minimum":10}' | .venv/bin/nbatools-cli structured-query -
```

The equivalent English request is
`.venv/bin/nbatools-cli query "Who averaged the most points in wins with at least five assists in 2025–26, minimum 10 such games?"`.

Pipe the same JSON into `.venv/bin/python -m tools.measure_search` for local cold
and warm response time, file opens, peak RSS and uncompressed response bytes.

In the production build, check that the first query starts one answer module
download. Block it in Chromium, wait for the calculation, unblock the file
and choose **Retry**. Search should check `/assets/manifest.json` for the same
build and request the same file with a fresh query string. Expect one
calculation, one addition to Recent when enabled, and focus on the answer.
Repeat from a shared link. Cancel a slow first load and check that the draft
remains editable. The development server has no build manifest.

## Player-game checks

Run the offline examples and negative controls with
`.venv/bin/python -m pytest -q tests/engine tests/statistics`.
After [restoring the pinned generation](data.md#reproduce-the-held-generation),
keep the three exported variables in the same shell and run both commands.

```sh
.venv/bin/python -m tools.player_game_examples
.venv/bin/python -m pytest -q -m needs_data -s tests/engine
```

The [independent check](../tests/engine/test_real_games.py) derives winners from
final scores and orders exact fractions from raw player rows.
[Additional combinations](../tests/engine/test_combinations.py) check game IDs,
window order, group limits and ties. Test supported and missing sources on the
[held and rebuilt generations](data.md). Compare the two HTTP adapters and
both inputs. In Chromium at 375 and 1366 px, verify answers, keyboard and touch,
paging, log inspection, edits, saved questions, reopened links, export scope,
zero matches, ambiguity, timeout and stale-response recovery.

To repeat the larger milestone checks without a data generation, run
`.venv/bin/python tests/engine/test_milestone_histories.py 2100 900`.
The two seeds cover 2,100 scoring and rebound trials and 900 shooting
trials. Each uses every resolution of the disputed appearances in that
fixture. Check the displayed values, IDs, rank, cutoff and later stages
against the independently enumerated histories.

### Reproduce the action sample offline

Start with the [held generation](data.md#reproduce-the-held-generation). The
[three-game extract](../tests/fixtures/verified/actions) retains 17 source
fields and all 1,750 records from the public Apache 2.0 archive. It omits
play descriptions and names. Resolve identities from the held final boxes.
The following commands create a separate local review generation in a new
directory. Allow about 410 MiB for the local copy. No network, credentials,
active pointer or other rebuild inputs are needed.

```sh
.venv/bin/python -m pytest -q tests/integration/test_review_actions.py
base="$NBATOOLS_DATA_ROOT/data/generations/$NBATOOLS_DATA_GENERATION"
work="$(mktemp -d)/actions"
generation=$(.venv/bin/python -m tools.review_actions --base "$base" --work "$work") || exit 1
(
  export DATA_SOURCE=local NBATOOLS_DATA_ROOT="$work" NBATOOLS_DATA_GENERATION="$generation"
  .venv/bin/python -m pytest -q -m needs_data tests/engine/test_action_studies.py \
    tests/engine/test_court.py::test_clutch_actors_and_before_action_margin
  .venv/bin/nbatools-cli query "Top 5 players by assisted corner threes by shooter and passer in games 0022500003 0022500622 and 0022500726"
)
```

The tool checks the held manifest and source hashes, replays the existing
normalizer, checks both sides and player credits and validates the new tree.
To verify all three projections against an independently obtained pinned
archive, add `--archive /path/to/cdnnba_2025.tar.xz` when creating a fresh
review directory. The [source notice](../tests/fixtures/verified/actions/NOTICE)
and [per-game pins](../tools/review_actions.py) identify the upstream bytes.
Without that archive all three games can be checked against their pins
and the final boxes, but the upstream extraction cannot be independently
repeated. This layer exercises actions, shots and assists only. The clocks
candidate includes additional evidence and has its own manifest.

## Performance and costs

Measure in fresh processes after a change to readers, selection, ranking or
serialization. Include the opening leaderboard, a multi-season participation
filter and a career. Use `tools.measure_search` with the same JSON the client
sends. The first call includes application imports. The second reuses process
caches. File opens include verification. Local timings cannot establish network
or platform latency.

To repeat the largest regular-season period checks, select a restored local
generation, then run each command from the repository root.

```sh
for scope in quarters halves; do
  .venv/bin/python tests/engine/period_scaling.py "$scope" | .venv/bin/python -m tools.measure_search
done
for copies in 1 2 3 4; do
  .venv/bin/python tests/engine/period_scaling.py "$copies"
done
```

The first loop uses both real seasons. The second substitutes disjoint copies
of the verified 2025–26 regular season in memory and scales the attempt floor.
Compare the normalized leaderboard hashes for one through three copies. The
fourth must stop at the 300,000-record limit. This tests expansion, memory and
ranking on controlled inputs. It cannot measure remote reads or certify other
seasons.

The query functions have 1,024 MiB and 20 seconds. The native handler allows
17 seconds including a 0.5-second response reserve. Keep serialized replies
below the [platform limit](https://vercel.com/docs/functions/limitations) and
measure actual hosted cold and warm queries before switching. Confirm the
account's remaining function, build and bandwidth allowances. Local checks
cannot verify billing headroom.

The retained measurements use local files through December 10.
The opening English question, participation filter and career query took
1.15/0.08, 1.25/0.43 and 2.29/1.67 seconds cold/warm. Their cold responses
were 22,792, 10,616 and 3,655 bytes. Peak memory was below 232 MiB across
these cases. The separate cold object-store simulation needed 7, 12 and
50 reads respectively. The broadest rate request peaked at 582,340 KiB
on its warm run and disclosed incomplete evidence.

## Release checks

CI checks PRs against `main`, the clean successor and the accepted A, B/C and D
branches. Automatic Git deployments are disabled for every branch.
Use a full clone and read-only CI.
Run the five checks above after `make setup`, then both audits.

```sh
npm --prefix frontend audit --omit=dev --audit-level=low
npm --prefix frontend audit --audit-level=low
```

The [earlier worker checks](https://github.com/Bet-Zero/nbatools/commit/506778206e48ba0365dac2b0f596cde0d5141f3b)
remain relevant. A separate **simulation** added a game and applied a later
scorer correction after restoring the worker. Both layouts and both input
paths showed Anthony Davis's assists change from 55 to 62 to 61. The current
[live archive check](data.md#start-from-the-complete-product) is independent
of that exercise.

On December 15 a clean local build ran the ten Python 3.12 handlers from
`@vercel/python` 42.0.0 with the production frontend built on Node 24. It
used a signed loopback object store with the prepared physical keys and the
real reader. The largest unpacked function was 219,233,877 bytes. The opening
search took 1.81 / 0.08 seconds cold / warm in English and 0.92 / 0.06
structured. The two-season quarter board took 4.80 / 1.40 seconds with
a 16,150-byte reply. Three concurrent replies agreed, a fourth received 429
and a subsequent request succeeded. Peak RSS was 377 MiB. A delayed storage
read returned 504 and a retry recovered. These checks cannot establish hosted
build size, placement, cache reuse, cost or speed.

## Release decision

[Production](https://nbatools.vercel.app) serves the approved rebuild.
Check [/freshness](https://nbatools.vercel.app/freshness) for the running
application, generation, manifest and cutoff. Use
[/readiness](https://nbatools.vercel.app/readiness) for overdue games.
The live R2 pointer advances independently of code. Start new work from
`main` with [read-only setup](data.md#read-only-development).

| Verified first release on December 22, 2026 | Reference |
| --- | --- |
| Application | [`7174bc35e7f38d768aaa8e42532d2291432d1926`](https://github.com/Bet-Zero/nbatools/commit/7174bc35e7f38d768aaa8e42532d2291432d1926) · [Vercel deployment](https://vercel.com/zeros-projects-686e97fc/nbatools/FMedS8kG4mHE6Pje8aBHiKXiKNkJ) |
| Production database | `daily-current-064f8f5752f138390bc82018` · 434 finals through December 21 · 990 files |
| Manifest SHA-256 | `39a936c1f4f48c47d6c399cbbd70f19a5e6f982a6ea15656cc3fb293a7e48c89` |
| Authorization and evidence | [Access checks](https://github.com/Bet-Zero/nbatools/actions/runs/51070925930) · [Protected activation](https://github.com/Bet-Zero/nbatools/actions/runs/51071847604) · [Daily maintenance](https://github.com/Bet-Zero/nbatools/actions/workflows/daily-core-refresh.yml) |

The accepted [engine and website](https://github.com/Bet-Zero/nbatools/commit/8a4b20322bbe978b4d11eb7e07912d45a6a73757)
retain their statistical behavior. The [previous checkpoint](https://github.com/Bet-Zero/nbatools/blob/72073dd91c402d2770d20719a5483cea360ed378/docs/development.md#release-decision)
records the 424-game preview. All 387 data tests passed on the new snapshot.
Ten new games and four corrected games matched the updated official logs.
The older Traditional boxes retained the original credits on the four games.
The corrected team totals agree with both team feeds.

The release staged 23 new immutable objects using 6,713,592 bytes, checked
the old answers on the rebuilt site and changed the live pointer once. The
deployment passed health, readiness and freshness checks. A clean checkout
downloaded all 990 files with ordinary read access. Repeating setup read just
the pointer. Four current and historical answers matched in the CLI, local
API and live structured searches.

All 52 recorded public requests behaved as expected, including two 422
responses for ambiguity and missing evidence. Desktop and mobile checks
covered edits, saved searches, reopened links, supporting games, paging
and exports. Independent CSV calculations confirmed the answers and
uncertainty bounds. The first English search took 2.44 seconds and its
repeat 0.28 seconds. The structured worker logged 1.91 seconds of server
time on first use during activation. Later structured requests took
0.36 and 0.26 seconds end to end. Peak process memory was 375.34 MiB.

**Daily handoff.** Enrollment and Data acceptance are complete. On December 28,
2026 the production website and registered updater were both
`e1aee1a1f03a52a462ee367bae4a2e8894854862`. The automatic update served
465 finals through December 26. Check current status again before acting.
Never repeat initialization. See [daily operation](data.md#daily-operation).

### Independent releases

A merge changes neither runtime. Keep automatic Git deployments disabled.
Record the independent verdict naming the full PR head, the merged main SHA,
the running website deployment ID and SHA, the registered updater and lineage,
the generation, manifest, cutoff and a tested rollback pair. Release decisions,
private access and changes to either runtime each require owner approval.

**First transition.** Only the exact live SHA above is a contract-free
reader of format 1. Its updater still requires that exact website. Recheck
both at review time. [Migrate the updater first](data.md#updater-only),
keeping this website live through registration, an independent restore,
a healthy monitor naming that SHA and a successful scheduled update.
A different website must wait for all four. Update Search and Deployment
Efficiency separately from current main. Obtain fresh verdicts on each
resulting head before merging.

#### Website only

1. Test the proposed and rollback websites in separate clean checkouts with
   [restored data](data.md#read-only-development). Run the [release checks](#release-checks).
   Compare relevant statistics independently with raw rows. The live samples
   can miss an incorrect unsampled metric such as true shooting percentage.
   Verify cost headroom and access to the prior working deployment.
2. Run the [read-only preflight](../tools/website_release.py) from a clean
   full-history checkout of the **registered updater**, using the exact
   `REVIEWED_CODE` in the [workflow](../.github/workflows/daily-core-refresh.yml)
   on current main. Use an already authorized GitHub session on a trusted
   host (`GH_TOKEN` if required). Use full lowercase SHAs. Set `pr` to the
   merged PR number, `website` to its main merge and `reviewed` to the
   independent verdict's PR head. Repeat with the rollback PR and its verdict.

   ```sh
   git fetch origin main
   git fetch origin "refs/pull/$pr/head"
   .venv/bin/python -m tools.website_release "$website" --reviewed "$reviewed"
   ```

3. Eligibility alone does not test the preview. Under separate authorization,
   check a protected Git preview of that merge in the existing Vercel project.
   Obtain the deployment object as JSON directly from the trusted Vercel
   control plane. Confirm Git provenance, repository, SHA, project, READY
   state, deployment ID and exact immutable URL independently. A supplied file
   cannot authenticate its origin. When the connector omits both `source`
   and `gitSource`, obtain the initial `Cloning github.com/Bet-Zero/nbatools`
   build event directly from the same deployment's build logs. Save that
   event object privately as JSON and add `--clone-event "$event_json"`
   to the preview command. Match the ref, require
   `createdAt <= event.created <= ready` and resolve the abbreviated commit
   uniquely to the approved full SHA. Both retained Git previews checked in
   December 2026 logged the clone before `buildingAt`. Use `createdAt` as
   the lower bound. Fetch the deployment by ID with Git details requested. Preserve
   every field returned. An explicit source other than `git`, including
   `api-trigger-git-deploy` or `git-deploy-hook`, stops verification even
   with a clone event. Never strip a conflicting field. Bring the provider
   record to review before changing the verifier. Stop if the deployment
   or required build log has expired. Use the current
   restored generation and the registered updater checkout. Enter only an
   existing deployment-scoped share at the hidden prompt after comparing
   the printed ID and URL. Keep
   credentials out of shell history, files and logs. Follow the owner's
   procedure for closing preview access.

   ```sh
   candidate="$NBATOOLS_DATA_ROOT/data/generations/$NBATOOLS_DATA_GENERATION"
   .venv/bin/python -m tools.website_release "$website" --reviewed "$reviewed" \
     --preview "$deployment_json" --candidate "$candidate"
   ```

   Require the installed probe to pass, including anonymous blocking, the
   built shell, pinned cold/warm English and structured replies, readiness,
   freshness and four answers calculated from raw rows. The check refreshes
   protection and CI after the preview. Repeat eligibility immediately before
   deployment. Requalify if any pin, generation or approval changes.
4. Stay outside **09:02–10:17 and 13:02–14:17 New York time** inclusive.
   Check that no publication, recovery or maintenance is outstanding, including
   delayed jobs. The gate checks both windows and active GitHub runs. It cannot
   lock Vercel and GitHub together. Keep an operator freeze on competing changes.
   With explicit approval [deploy the same Git revision](#deploy-deliberately)
   without preview overrides. Leave the updater, registration and data alone.
   Confirm the alias SHA, unchanged generation and manifest, cutoff, readiness
   and known answers. Have the owner run **verify** on main. Confirm the
   independent restore, next monitor's website SHA and next scheduled update.

**Website rollback.** Apply the same eligibility, timing and data checks to
the previous verified deployment against today's updater. With approval use
Vercel Instant Rollback, repeat live verification and watch the next runs.
Never select a website unable to read the active data. If an emergency
requires intervention during an update, involve the owner, expect a missed
slot and follow [recovery](data.md#daily-operation). A failed afternoon
update has no retry until the next morning.

#### Compatibility changes

[The contract](../contracts/website-updater.json) names the updater's
`format` and the formats `website_accepts` for stored data, status and sample
answers. Include the writer's own version. Format 1 is the legacy writer's
layout. Other missing, malformed or incompatible contracts stop the operation.

The [Foundation storage test](../tests/integration/test_release_format.py)
fingerprints selected pointer, manifest, reuse, slice, column, roster, context
and turnover definitions on both sides. It also exercises the core and context
writers against the [format 1 paths and ordered headers](../tests/integration/release_format_1.json).
It checks raw player precision, missing history, rest categories and the
standings, ratings and roster readers on generated rows. The restored-data
suite checks all 16 daily CSVs on a fully qualified generation and rebuilds
the five processed tables.
Comments, presentation, search and separate cache helpers stay outside the
fingerprint. Editing a selected method such as `_fetch` still triggers review,
even for a cache-only change. A compatible refactor does not require migration.
The updater does not compare source hashes between releases.
Inspect a changed layout with

```sh
.venv/bin/python -c 'from tests.integration.test_release_format import ROOT, fingerprint; print(fingerprint(lambda path: (ROOT / path).read_bytes()))'
```

Review every new writer, path, type and field meaning even if the digest is
unchanged. Extend the guard and mutation tests when adding storage surfaces.
Rebaseline a compatible refactor only after old/new reader and writer tests
on restored generations, borrowed objects, pending and final pointers, live
answers and rollback. For cross-version qualification set
`NBATOOLS_RELEASE_MATRIX` to two space-separated full local commit IDs with
distinct application trees (for example Search and Search plus Efficiency)
before `make test-data`. Without these the test uses main-history smoke cases.

For a breaking change add a version and fixtures. Ship and verify the dual
reader first, then [migrate the writer](data.md#updater-only). Keep both
formats readable through recovery and rollback testing. Registration can
precede publication by days. To drop a reader, add
`--active-receipt "$receipt"` to preflight and preview on an authorized host.
Use the independently restored, finalized private publication receipt and
the existing data-only reader. A GET of the active pointer must authenticate
that receipt, its generation, manifest and writer. An unchanged slot proves
no format transition. Never upload the receipt to the website or GitHub.
If evidence is unavailable or there is no overlap, stop for coordinated
recovery. Retire the legacy exception in a later reviewed migration once
both the website and its rollback target have contracts.

#### Approval, permissions and missing CI

- The operator reads GitHub's live main ref at both ends and checks ruleset
  30681507 against effective main rules. Require an active PR rule with zero
  extra approvals, strict up-to-date `checks` from GitHub Actions app 15368,
  blocked deletion and force pushes, no exclusions, an explicit empty bypass
  list and no caller bypass. GitHub [can hide bypass actors](https://docs.github.com/en/rest/repos/rules#get-a-repository-ruleset).
  Stop on missing evidence. Compare the unique merged PR head with the written
  verdict and its entire tree with the merge. GitHub cannot establish independent
  review in this single-owner repository.
- **Plan protection changes before editing the ruleset.** Adding a required
  approval or a second required check to 30681507 makes the release preflight
  refuse, including the normal updater migration check. First review, test
  and migrate an updater that verifies the transition and the new policy.
  Keep every existing protection in force. Never bypass a failed preflight.
- Each daily operation checks the website against the event's first-parent
  history, the registered updater contract and the exact latest successful
  Foundation push on main. Its only new GitHub read lists workflow runs
  (`actions: read`). It gets no reviewer token or policy privileges. The
  operator also checks the actual job and required steps. The updater pins
  the unconditional one-job workflow bytes. Review changes to CI, Makefile
  and skipped tests. Qualify any new CI digest in an updater migration first
  and retain the previously approved digest for rollback.
- **Never rerun an old Foundation run on main.** The updater uses the
  Foundation push with the highest run ID for each SHA. Rerunning it
  can make the live website or rollback target ineligible while the run
  is pending or if it fails. Reproduce failures locally or on an isolated
  branch. Renew evidence through a reviewed merge and successful Foundation
  push on the new main commit.
- This split trusts protected main, Git-only deployment and the owner's
  control over the alias. A privileged change outside the process could
  substitute another eligible main build or weaken protection between releases.
  Recheck policy and deployment history on unexpected identity changes.
  Pause releases and escalate any drift. No sampled check can observe a
  switch away and back entirely between requests.
- [GitHub retention](https://github.com/github/docs/blob/4810584fb4e8cbac9a162cda0bdcad0b35de0dea/data/reusables/actions/about-artifact-log-retention.md)
  can remove runs and checks. Verify the actual policy and run dates with
  the owner. Public repositories can retain as little as one day. Never
  assume 90 days. Track both website and rollback evidence, check regularly
  and renew well ahead through reviewed main releases with fresh push CI.
  A missing, pending, failed or inaccessible record blocks new updates.
  Preserve verified data, investigate access or outage and qualify a fresh
  compatible website if a record has expired. A badge, cached log or green
  PR cannot substitute. If the preview, rollback or legacy transition can
  no longer qualify, escalate for separately approved coordinated recovery.

### Deploy deliberately

- Git deployments remain disabled in [vercel.json](../vercel.json). Use the
  [existing Vercel project](https://vercel.com/zeros-projects-686e97fc/nbatools)
  and the exact reviewed Git commit. Never upload a local checkout or backup.
  Keep `NBATOOLS_DATA_GENERATION` and `NBATOOLS_PREVIEW_CANDIDATE_MANIFEST`
  limited to the protected preview branch. Check anonymous blocking and use
  the [preview verifier](../tools/preview_verification.py). Production has
  only the data reader, with no preview override or feedback store.
- Check [account-wide Hobby usage](https://vercel.com/zeros-projects-686e97fc/~/usage),
  deployment history, R2 Standard usage, requests and public GitHub runner
  availability. Include retries, other projects and independent restores.
  Keep additional spending at zero. Preserve a known-good pair of application
  and data versions and verify access to Instant Rollback.
- The [protected release](https://github.com/Bet-Zero/nbatools/actions/workflows/production-release.yml)
  handled the first transition only. It required owner approval on main,
  independent private recovery and verified immutable staging before
  deployment. The new application served the previous data first. The
  runner then checked the public revision and old answers, changed the
  pointer conditionally and checked the new answers. Keep the
  [original procedure](https://github.com/Bet-Zero/nbatools/blob/7174bc35e7f38d768aaa8e42532d2291432d1926/docs/development.md#deploy-deliberately)
  for recovery. Never replay that activation for a later release.
- For later changes follow [independent releases](#independent-releases).
  Verify the proposed pair and rollback pair. Never edit a scheduler pin
  alone to migrate a worker.
- Measure hosted requests in Vercel logs for that exact deployment. Match
  `public_request_complete` records by request ID and worker sample. Peak RSS
  and CPU time are cumulative per process. Use account usage for quota checks.

### Rollback

Use [website rollback](#website-only) for a compatible alias change and
the [migration procedure](data.md#install-a-reviewed-worker-migration)
for a worker reversal. Before installation an owner-approved revert PR
can withdraw a merged change. Returning to the original updater requires
its exact original website first. Prefer a forward fix after a slot.

For data or coordinated recovery, obtain authorization to stop daily
publishing before manual intervention. Preserve all versions and
private evidence. The initial rollback anchor at application revision
`4868e8bcb171ac11d1542b48340e618e8a39357b` is
`dpl_GPCV7jZKeBqZyjFsDAzKBQccCjio` with [backup 47599250351](https://github.com/Bet-Zero/nbatools/releases/tag/cloud-backup-47599250351).
The [release adapter](../tools/production_release.py) contains the exact original
pointer, ETag digest and independent answer fingerprint. All 791 R2 files
matched the recovered archive on December 22. The original pointer SHA-256 is
`fb3b1cdb58c7febf9da47974760870bbb75012b568dda37ca7d0cd7c2f14e68f`.

A failed first live check restores those bytes conditionally. The pointer
is checked immediately. The four follow-up searches wait for the remainder
of the one-minute rate window after rollback. For an interrupted
first switch dispatch the same protected workflow with `restore`, the identical
decision and a fresh account reading. Use `epoch,bytes,classA,classB`
from the [account query and usage checks](../tools/operations_storage.py).
The completed pre-release access check is disabled. Its original readings
expire after three hours. Recovery refuses a different successor. For
later updates use the [private journal](data.md#daily-operation) and that update's
own verified predecessor. Never force a pointer or reuse an old ETag.
Restore data before returning to an older incompatible application. In Vercel
use [Instant Rollback](https://vercel.com/docs/deployments/rollback-production-deployment)
to the previous production deployment. Recheck the alias, cutoff, actual
freshness and representative answers. The December 4 baseline has 82
Wembanyama blocks, a 17–5 Lakers record and 2,085 Jokić points in 2023–24.

## Expansion checkpoint

Claude passed A at `14066bbf` (identical public tree `8386032e`) and
[B/C in #855](https://github.com/Bet-Zero/nbatools/pull/855#issuecomment-7707579762)
at `4e40d5371007b5d5189e2d1b5e19aab7a716f8bb`. The owner accepted Claude's
[final pass on D and the full A–D foundation](https://github.com/Bet-Zero/nbatools/pull/857#issuecomment-7732950738)
at `67fd65353051b646e6afa6bba978519f78a3f01d`. All three required corrections
passed. Claude reproduced the held snapshot and [offline actions](#reproduce-the-action-sample-offline).
The separate clocks rebuild and hosted behavior were outside that verification.
The agreed foundation is complete. Keep [pandas](#local-calculator-comparison).

Use the [release checkpoint](#release-decision) for operations. The accepted
statistical scope and future product work are separate from deployment.

For future work, the review notes conservative bounds for omitted subjects,
extremes and disputed non-shot credits, window cost as conflicts grow,
range-only display above eight changing columns and overly broad conflict
notes. Keep full scoring verification ahead of event scoring. Validation
copy and some English period outcomes were outside the focused recheck.
[Draft #856](https://github.com/Bet-Zero/nbatools/pull/856) at `945ccc8f`
stays inactive pending confirmed included Claude access and separately
authorized, deployment-safe default-branch setup.

## Stat-line checks

Run `.venv/bin/python -m pytest -q tests/engine/test_stat_lines.py tests/interpretation/test_stat_line_language.py`
and, with the data variables set, `.venv/bin/python -m pytest -q -m needs_data tests/engine/test_real_stat_lines.py tests/integration/test_http_transports.py`.
The builder, English, CLI and structured HTTP endpoint all use the same
[analysis schema](architecture.md#versioned-game-analysis). For example, pass
this body to `.venv/bin/nbatools-cli structured-query -` on stdin.

```json
{
  "season": "2024-25", "season_type": "Regular Season",
  "group_by": ["player", "team"], "rank": "desc",
  "analysis": {
    "version": "1", "measures": ["avg_pts", "avg_reb", "total_fg3a", "fg3_pct"],
    "minimums": [{"stat": "games", "minimum": 20, "by": ["player", "team"]}],
    "having": [{"column": "avg_pts", "op": "ge", "value": 12}],
    "rank_by": "avg_pts", "within": ["team"], "top": 3
  }
}
```

### Local calculator comparison

Keep the verified index and pandas. The local experiment covers a positive
box predicate, grouped totals, unique sample pairs and opponent set matches.
Selection order, participation, group assignments, eligibility, ranking,
paging and evidence stay in the app. No alternate route, DuckDB dependency
or prepared data is added to the public runtime.

**B/C recheck.** At `44610574ced570e91ab1c20079c1801701a85f48` on
`clocks-92425ddae92e39a0e060630d`, each cell is median cold/warm seconds
from three fresh Linux processes, rotating execution order. All 72 full
response hashes matched within workloads, including uncertainty and ties.

| Workload | Index | Index + DuckDB | Parquet | Parquet + DuckDB | Response bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Playoff gains, eight seasons | 1.801 / 0.975 | 1.725 / 1.035 | 1.928 / 1.362 | 1.803 / 1.321 | 27,332 |
| Repeat qualifiers, six seasons | 1.389 / 0.855 | 1.496 / 0.975 | 1.830 / 1.089 | 1.630 / 0.972 | 3,679 |
| English wins example above | 0.916 / 0.099 | 1.008 / 0.092 | 1.015 / 0.085 | 0.923 / 0.110 | 22,792 |

Use the [playoff comparison](product.md#compare-and-calculate-locally) for 2018–19
through 2025–26 by player and season. Keep the 50/10 floors at that grain,
positive PPG gain and maintained FG%. Return the top 15 with PPG, FG%, FGA,
RPG, APG, FTA/FGA, points and 3P% on both sides. Repeat qualifiers is the
2018–19 through 2023–24 top-five defense question with both 25 PPG and 7 APG.

Index reads took 362 and 180 ms cold (5.86 and 7.51 MB of distinct files).
Pandas totals and matching took 4.8 and 4.2 ms against 34.8 and 24.8 ms with
DuckDB. The 76 ms cold gain on comparison was smaller than the difference
in import time. Indexed cold CPU seconds were 2.19/2.11 and 1.80/1.91 for
pandas/DuckDB. Median warm peak RSS grew from 244 to 294 MiB and 216 to
263 MiB. Parquet plus DuckDB reached 422 and 388 MiB. The same four modes
matched on 15 additional checks including drills, refusals, three overlapping
queries, a forced timeout and subsequent recovery. Revisit if a workload
spends material time in operations the calculator can replace.

**Delivery A baseline.** At `ed3736b2` on `clocks-92425ddae92e39a0e060630d` each cell below is median
cold/warm seconds from three fresh Linux processes, one repeat per process,
20 groups per page. The timer includes imports, validation, admission, reading,
calculation and JSON serialization. All 96 full response hashes matched within
each workload. Wall time includes local filesystem caching.

| Workload | Index | Index + DuckDB | Parquet | Parquet + DuckDB | Response bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| English wins example above | 0.830 / 0.056 | 0.793 / 0.100 | 0.883 / 0.120 | 0.829 / 0.158 | 22,792 |
| Opening stat line, structured | 0.517 / 0.041 | 0.607 / 0.068 | 0.597 / 0.067 | 0.606 / 0.077 | 8,566 |
| 40-point losses, distinct games | 3.506 / 2.555 | 3.180 / 2.506 | 4.212 / 3.654 | 3.834 / 3.664 | 3,754 |
| Playoff team leaders | 1.335 / 0.915 | 1.441 / 0.876 | 1.441 / 0.894 | 1.475 / 0.986 | 29,713 |

Both broad samples span 1996–97 through 2025–26. The playoff board uses games
with a point, grouped by player, team and season. It requires 5 games, 40 FGA
and 3 RPG, then takes the top three FG% ranks per team-season with ties. It
also returns PPG, APG, RPG, total turnovers, 3P%, FT%, 3PA and FGA. The 1,217
rows include one extra tie. With the index, median cold read time was 318 ms.
The measured predicate and reductions took 2.2 ms in pandas versus 18.2 ms in
DuckDB. Cold process CPU was 1.74 versus 1.81 seconds. On 40-point losses the
index opened 35 distinct files (18.4 MB) cold. The Parquet partition payload
was 12.1 MB, but verification, reading and type restoration took 1.51 seconds
versus 1.03 seconds for the index. Median warm peak RSS was 433, 471, 560 and
572 MiB respectively.

Four more paired trials on the indexed broad searches also matched. Across
seven pairs, the 40-point search took 3.151 / 2.529 seconds with pandas
and 3.095 / 2.506 with DuckDB. The grouped search took 1.335 / 0.872
and 1.441 / 0.892 respectively. The small difference on the loss search
was within run-to-run variation. DuckDB used about 38–48 MiB more memory
warm. The timed work only replaces a few milliseconds of arithmetic.
The A workloads excluded joins. Neither experiment replaces the whole engine with SQL.

To repeat, select the [local candidate](data.md#rebuild-the-candidate) and
run in a fresh shell with a private scratch directory. DuckDB 2.0.1 used
68 MiB installed. Preparing and comparing all 60 partitions exactly took
12.2 seconds and 14 MiB including receipts. Use the same body in every mode.
The tool reports logical source bytes and prepared payload separately.

```sh
scratch=$(mktemp -d)
uv pip install --target "$scratch/lib" duckdb==2.0.1
export PYTHONPATH="$scratch/lib"
for competition in "Regular Season" Playoffs; do
  .venv/bin/python -m tools.measure_calculator "$scratch" 1996 2025 "$competition"
done
for mode in baseline duckdb parquet parquet-duckdb; do
  .venv/bin/python -m tools.measure_search "$mode" "$scratch" < request.json
done
```

The optional tool uses one restricted connection per admitted request, one
thread, 128 MiB calculator memory, no spill and the shared deadline. It checks
partition hashes, inventory, generation, schema and definition version. All
modes agreed on drills, empty results, uncertain appearances, ties, refusals
and changed-generation errors. Three overlapping searches (both broad queries
and a common one) completed. A forced 25 ms timeout returned 504 and the
following short and broad answers matched their original digests. A direct
deadline test also interrupted active SQL. Hash and generation mismatches and
an unlisted file were refused. Hosted
latency, deployment size and free capacity remain unverified.
