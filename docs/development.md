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

## Performance and costs

Measure in fresh processes after a change to readers, selection, ranking or
serialization. Include the opening leaderboard, a multi-season participation
filter and a career. Use `tools.measure_search` with the same JSON the client
sends. The first call includes application imports. The second reuses process
caches. File opens include verification. Local timings cannot establish network
or platform latency.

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

CI targets `main` and the clean successor. The isolated review branch has
automatic Git deployments disabled. Use a full clone and read-only CI.
Run the five checks above after `make setup`, then both audits.

```sh
npm --prefix frontend audit --omit=dev --audit-level=low
npm --prefix frontend audit --audit-level=low
```

The reviewed source tree is `aaeb995e48c1f9a062b0d7fddeb04502bd7196d9`
at the [public baseline](https://github.com/Bet-Zero/nbatools/commit/a7f70f74b5ab4abe26290e70d8502c3f99d5dd73).
The [operational revision](https://github.com/Bet-Zero/nbatools/commit/506778206e48ba0365dac2b0f596cde0d5141f3b)
passed lint, 1,828 offline tests and 339 data tests. The unchanged frontend
passed 327 tests, the production build and both audits with no advisories.
The review checkout restored all 65 references and all six historical roster
inputs. Use [data and recovery](data.md) to reproduce the candidate.

The real archive check at 02:17 UTC on December 13 found the same 355 finals
and no overdue game. It used 28 reads and produced no publication. The separate
**simulation** started from the complete product, added one game, then applied
a correction on a clean worker restored from the first update. The two passes
reused 969 and 985 of 990 files. Both verified 712 team sides, 30 standings,
7,866 roles, 3,560 starts, 493 participants, 64 rookies and 10,749 inclusive
turnovers. At 375 and 1366 px, English and the builder showed 62 then 61
assists for Anthony Davis. The starting value was 55. An independent rookie
starter comparison reproduced every qualifier, game, usage rate and rank.
Failed switches rolled back and retries reused immutable objects. The monthly
clean restore verified all 990 files and answers in 84.5 seconds.

## Release decision

**Hold production.** Keep the existing site, archive and schedules in place.
The Vercel project is on Hobby with protected previews. The account usage
response did not establish free capacity. The rollback permission check
returned HTTP 403. R2 account usage, storage class and credential scope
remain unverified. Resolve these checks before staging.

- Verify the current Vercel Hobby entitlement, permitted use, available build,
  invocation, CPU, memory and transfer quotas, preview access and rollback
  permission. This build declares 10 functions against the project's recorded
  limit of 12. Confirm remaining capacity against the 100-deployment daily
  limit immediately before staging. Use standard
  [GitHub-hosted runners](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
  on the public project. Never put private backups or captures in GitHub releases.
- Verify R2 Standard class and current account-wide usage. The
  [free tier](https://developers.cloudflare.com/r2/pricing/) includes
  10 GB-month, 1 million Class A and 10 million Class B operations. The
  [December 6 receipt](https://github.com/Bet-Zero/nbatools/releases/tag/data-publication-47610713979)
  measured 4,483,252,004 bucket bytes. This is historical evidence.
  With a 10 MB reserve, the initial stage and 62 repetitions of the measured
  5,537,581-byte daily delta would bring this example to 4,878,469,354 bytes.
  The simulated failure, recovery and retry used 29 Class A and 10,024
  Class B operations including local inventory pages. Recalculate LIST pages,
  other traffic, monitoring and retries from the actual account. Allow for
  separately protected storage of roughly 94 MB per worker backup plus
  receipts and interrupted attempts. Block if any cost or permission is unclear.

**Preview authorization.** Confirm the exact revision, generation and manifest.
For the [frozen generation](data.md#rebuild-the-candidate), the maximum against
the held inventory is 212 create-only objects including the manifest,
41,887,328 bytes across ten origins. It reuses 779 objects. For a newer
[verified successor](data.md#verify-the-first-release), use its exact preview
report. Check the held manifest and all physical origins, preserve identical
existing objects, reject conflicts and write the selected manifest last.
Authorize only those private R2 objects and one authenticated Vercel preview.
Keep the production alias and active pointer untouched. Use a read-only runtime,
`DATA_SOURCE=r2`, `NBATOOLS_DATA_GENERATION` and
`NBATOOLS_PREVIEW_CANDIDATE_MANIFEST` scoped to that preview. Leave feedback
storage off. Test cold and warm native requests, both screen sizes, the two
input paths, links, export, cutoff, readiness and answers. Pace the checks
within the public client limit. A stale preview cannot qualify for production.

**Production authorization.** After a green preview, separately approve the
exact code and compatible fresh release, protected backup, conditional
activation, rollback and scheduler handoff. Recheck the served version, prior
pointer bytes, ETag and last deployment. Build production without preview or
generation overrides. Hold traffic changes until the matching data and
rollback are available. Test the initial switch and independent restore.
The integrated offline switch against the held release returned 82, 85 then
82 Wembanyama blocks on rollback. Jokić's 2023–24 total remained 2,085.
On failure stop updates, verify the prior manifest and restore the original
pointer only if still owned. Use [Instant Rollback](https://vercel.com/docs/deployments/rollback-production-deployment)
to the immediately preceding production deployment. Verify both identities,
cutoff, answers and the actual freshness state. Never overwrite a competitor.

The [manual trial](https://github.com/Bet-Zero/nbatools/actions/runs/48947914144)
and [restore](https://github.com/Bet-Zero/nbatools/actions/runs/48955616332)
passed. The [existing monitor](https://github.com/Bet-Zero/nbatools/actions/runs/48987506543)
reported a readiness failure on the December 4 generation. Scheduled delivery
is unproven. Replace the trial, monitor and restore schedules together with the
[disabled handoff](data.md#disabled-operations) after verifying delivery,
protected storage and permissions. Preserve the manual publication environment.
Give the approved scheduled worker only inventory, reading, immutable creation and
conditional pointer access, with separate private backup access and no deletion.
The running site uses read-only credentials. Daily jobs need neither a code
deployment nor owner review. Keep retention in simulation. Accept live operation
only after the next real automatic update is visible on the website within
24 hours of game completion.
