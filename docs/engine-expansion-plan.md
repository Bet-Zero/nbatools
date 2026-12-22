# NBA Tools engine implementation plan

**December 13, 2026 · Final build direction · Based on the Engine Capability Blueprint v1.1**

## 1. Owner’s guide

**The first thing you should be able to do is ask for several statistics at once, change who qualifies, and inspect the games behind the answer.** That gives you a useful product improvement while the new calculation system takes shape.

Try this question in the first working version.

> Which players averaged at least 25 points, 7 rebounds and 7 assists over 50 or more regular-season games in 2024–25? Include shooting percentages and turnovers.

Then change the season, substitute a different statistic, add a road-game condition or rank by assists. Those changes should require editing the question alone. You should be able to tell whether the engine applied a condition to individual games or to the resulting averages.

**The architectural decision is settled.** NBA Tools will turn a question into an ordered set of reusable calculations. One calculation can supply the next one with a list of opponents, a benchmark or a set of dates. NBA Tools owns the basketball rules. DuckDB is the preferred calculator for demanding work, subject to an early comparison inside the application. Keep the working calculation path wherever switching has no demonstrated benefit.

| Delivery | What you can do | What it depends on |
| --- | --- | --- |
| A · Trustworthy stat lines | Combine statistics, filter averages, apply separate minimums and rank within groups. See when a streak is uncertain. | Rebuilt code and existing game logs |
| B · New measures and comparisons | Compare independently selected samples, make ratios and splits, change the definition of a streak and explore milestones. | A, plus history where the question requires it |
| C · Answers inside answers | Use each season’s best defenses to choose opponents, then count the seasons in which a scorer qualifies. | A and the matching and arithmetic from B. Milestones can proceed separately. |
| D · More detailed evidence | Apply the same operations to quarters, then to new types of records as they become reliable. | Existing quarter data can start after A. New sources have separate requirements. |

Each delivery includes usable controls, focused English support and an explanation of the result. Custom chart styles, column order and report formatting remain low priority.

**How to judge the work.** Look for a new family of questions, a change the agent did not build around, and an answer you can check. Ask what you can use locally, what has been independently reviewed and what actually works on the live site. These are different claims.

**What completion means.** A–C establish the general analytical capabilities on supported records. D must demonstrate reuse on a finer type of record and clearly identify remaining source gaps. The product will still have coverage limits. The existing release and daily updates have their own live verification. Neither a local demonstration nor this plan certifies them.

**To start**, attach only this file to a fresh Codex session and send “Follow the Codex handoff in section 9. Implement Delivery A.” Keep the existing release session separate. Send Claude the result and this file at the first review point.

The rest is for the builder. Sections 2–3 cover the starting code and architecture, 4–5 the first assignment, 6 the later capabilities, 7–8 the rules for all work, and 9 the handoffs.

---

## 2. Start from the right code

Repository · [Bet-Zero/nbatools](https://github.com/Bet-Zero/nbatools)<br>
Verified rebuild · [721f5f4acb9df2c793c4b9e5eaf646849469be2d](https://github.com/Bet-Zero/nbatools/commit/721f5f4acb9df2c793c4b9e5eaf646849469be2d)<br>
Review branch · [codex/nba-tools-review-20261213-production-gate](https://github.com/Bet-Zero/nbatools/tree/codex/nba-tools-review-20261213-production-gate)

At plan time the review branch points to the rebuild above. `main` points to `d4a07e38`, which predates it. The [original roadmap](https://github.com/Bet-Zero/nbatools/blob/d4a07e389befaec1baa4489c1a63a76803dd8e51/ROADMAP.md) gives product context. Its [earlier execution plan](https://github.com/Bet-Zero/nbatools/blob/d4a07e389befaec1baa4489c1a63a76803dd8e51/working/nba-tools-completion-program/execution-plan.md) was closed. Preserve its product commitments and useful tests. Do not restart its work packages or substitute its wording scoreboard for this work.

1. Check the current branch tips, current instructions, working tree, open work and exact starting commit. Use a clean, isolated branch and working directory from the verified rebuild. If an authorized successor has since integrated it, use that successor after confirming the code and tests. A branch name alone is insufficient. Preserve unrelated and uncommitted work.
2. Read the starting revision’s [AGENTS.md](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/AGENTS.md), [README](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/README.md) and relevant guides. Use a full clone with the archived reference objects, Python 3.12, the repository’s Node version, uv and Make. Follow [setup and checks](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/docs/development.md). Reuse an existing healthy environment when possible.
3. Reuse the verified local generation or follow [the held restore procedure](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/docs/data.md#reproduce-the-held-generation) once in a temporary root. The held generation `qualified-current-core-2026-v2-20261205` covers current games through December 4. The separately documented December 10 candidate adds a verified historical index and extra evidence. Always identify the exact data used. Keep the release worker’s private backup and working state untouched.
4. If the full data is temporarily unavailable, continue with controlled records and checked-in source extracts. Track the missing real-data check explicitly. If the rebuilt code is unavailable, recover the verified revision before editing. Never substitute the old implementation.

**Separate release work.** No fresh slate, updater run, preview or publication is required to start. Keep expansion commits off the protected release branch. Reconcile any later release fixes before integration. Verify deployment suppression before any authorized push. This document grants no permission to publish, deploy, merge, change credentials or settings, enable schedules, incur costs, delete retained data or run a large acquisition.

## 3. Build one way to express a question

A **sample** is a defined set of records. A **key** identifies what one row represents, such as a player and season. A **measure** is a calculated number. An **analysis plan** is the validated, ordered set of instructions for one question.

| Part of the application | Responsibility |
| --- | --- |
| English, editable controls and command line | Express intent using the same structured instructions. Ask about material ambiguities. Preserve unsupported clauses. |
| [Engine](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/src/nbatools/engine/models.py) | Resolve defaults and dates, validate steps and units, enforce cost limits, choose a supported calculation path and preserve evidence. |
| [Statistics](https://github.com/Bet-Zero/nbatools/tree/721f5f4acb9df2c793c4b9e5eaf646849469be2d/src/nbatools/statistics) | Own the versioned definitions and tested basketball formulas. Provide permitted operations and labels to the other components. |
| [Data readers](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/src/nbatools/data/player_games.py) | Bind a single verified data version and supply facts, identity, coverage, precision and participation. Queries never collect or repair data. |
| [Results and paging](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/src/nbatools/engine/page.py) | Return values, scope, evidence and exclusions. Preserve the calculation when opening another page or inspecting a result. |

**Implementation boundary.** Add a versioned analysis request alongside `PlayerGameRequest`. Preserve old requests, saved links, responses and defaults. Convert supported legacy cases to equivalent instructions incrementally. Keep established paths for capabilities awaiting migration. A new feature should extend shared operations. Avoid growing the legacy request with one field per example.

Use named steps that can refer only to earlier results. Implement each operation when its first useful capability needs it.

- **Select** the source, record type, subject, time, competition and ordered conditions. Preserve nested logic, ownership and the position of first/last windows.
- **Sequence** appearances, team games or dates under a declared clock and boundary rule. Retain meaningful gaps until adjacency is resolved.
- **Summarize** by explicit keys. Compute multiple measures, counts and underlying totals together. Allow another summary over a prior result.
- **Derive and filter** using named columns, constants, arithmetic, safe division, comparisons and counts of satisfied conditions. Validate type, unit, level and size. Never run user-supplied code or SQL.
- **Match** one group to one group, attach one benchmark to many rows, or test membership in a set. Check uniqueness and expected match sizes. Aggregate child records before combining unrelated facts. Reject accidental duplication.
- **Rank and select** within identified peers. Keep a calculation’s top-ranked set separate from sorting, display limits and pages.

For each step track keys, applicable data and definition versions, units, sample counts, completeness and references to supporting records. Reuse common selections and release large temporary results after their last use. Never chain web requests together to do the math or use a truncated leaderboard as an input.

**One definition per statistic.** Record a stable ID, label, applicable subjects and row types, inputs, formula or tested function, aggregation rule, denominator, unit, precision, valid operations, coverage and missing-data policy. Keep English aliases in interpretation. Generate or validate the builder options and result labels from the same definitions. Start with measures used by A. Move others when touched and retire duplicates after parity. A genuinely new calculation or data source can still require code.

## 4. Delivery A · Trustworthy stat lines

**First working session.** Reproduce the two known issues, implement the shared corrections, then connect one multi-statistic request all the way through the local website. Start the DuckDB comparison in section 5 as soon as the same small calculation can run through both paths. Avoid a separate infrastructure-only milestone.

### A1 · Make minimums and uncertain appearances reliable

- Separate **which games count**, **who qualifies**, **what each output row represents** and **who competes in each ranking**. Give each rule explicit keys. Preserve legacy subject and player-season defaults. A per-team minimum applies separately to each player on that team. A whole-season minimum can qualify a player before splitting by venue. Tie attempt minimums to the named shot type and the correct sample or window.
- In [selection](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/src/nbatools/engine/selection.py#L334-L422) and [sequences](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/src/nbatools/engine/sequences.py#L9-L60), keep participation and the result of a scoring test separate. A verified absence skips a turn on an appearance clock. A verified missed team game while rostered breaks a team-game streak. Protect last-N, rolling and current runs as well. Start by marking materially affected claims incomplete. Report bounds only when proved safe.

**Prove both meanings.** For a 20-game team minimum, 12 + 10 qualifies neither team and 20 + 2 qualifies only the first. For a 50-game season minimum, 22 away + 28 home qualifies both venue rows. With 24 points, an uncertain zero and 26 points, a 20+ appearance streak could be one or two. Resolve the middle record both ways. The known total remains 50.

### A2 · Deliver the first reusable calculation

1. Extend [execution](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/src/nbatools/engine/player_games.py#L556-L631), [summaries](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/src/nbatools/engine/summary.py#L185-L237) and [group ranking](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/src/nbatools/engine/groups.py#L82-L106). Select once, gather dependencies for every requested measure, group once where possible, compute each valid number and then filter or rank the calculated columns. Keep full matched and qualified counts.
2. Support player and team game records, multiple basic totals, averages, shooting rates and attempts, explicit minimums, nested game filters, calculated cutoffs and rankings within groups. Include points, rebounds, assists, turnovers and the inputs for field goals, threes and free throws. Allow any supported numeric result to drive the ranking. Include ties at a new analytical cutoff and disclose extra rows.
3. Connect the [interpreter](https://github.com/Bet-Zero/nbatools/tree/721f5f4acb9df2c793c4b9e5eaf646849469be2d/src/nbatools/interpretation), [shared search handler](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/src/nbatools/http/search.py), [builder](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/frontend/src/components/SearchForm.tsx) and [answer view](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/frontend/src/components/results/patterns/GameAnswer.tsx). Allow selecting, editing and removing measures and thresholds, viewing the applied rules and opening supporting games. Preserve the original question during clarification or errors.

**Small independent check.** Use two fictional road losses and a two-game floor. The player records 31 points, 10 rebounds, 4 assists and 11/20 shooting, then 19 points, 4 rebounds, 10 assists and 6/10. Both pass “8+ rebounds or 10+ assists.” Expect averages of 25, 7 and 7, and 17/30 shooting. A “25+ in each game” filter leaves one game and fails the minimum. Add a home win and verify that nothing changes. Alter a game to pass both conditions and verify it counts once.

**Accept A when** the opening question, team-scoped leaders and unfamiliar variations work through the local product with independently checked numbers. An optional field with missing evidence must not remove that game from scoring. Show a player and a team use case. Demonstrate that a new combination of supported statistics, season and peer group takes no code change.

## 5. Decide where DuckDB earns its place

**Direction.** Prefer embedded DuckDB for expensive analysis where the complete request benefits. Keep the existing Python and pandas path as the working baseline. Use the same analysis instructions and evidence rules for both. The application chooses the calculator. The user should never have to choose one.

Earlier local tests found 137 ms versus 679 ms in DuckDB’s favor for a prepared-file playoff comparison. With already-loaded records the simpler 40-point loss test favored pandas, 6 ms versus 26 ms. These timings exclude much of a real request. They justify an early test inside the app.

**Bound the experiment.** During A, compare an existing broad search and one grouped stat line, plus the common single-season query as a regression check. Recheck the first demanding comparison or multi-stage query when it exists. Avoid building a second complete engine to run an experiment.

1. **Use the best baseline.** Compare the same revision, data version, inputs, evidence, output and page size. Include the [verified index](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/src/nbatools/data/box_index.py#L88-L138) where available. With held data alone, label the conclusion provisional. Separate gains from file preparation, loading and calculation. Compare against shared reads and compact summaries, not repeated full requests.
2. **Keep prepared data disposable at first.** Test compact column-based files such as Parquet in a temporary directory. Preserve exact identifiers, side, time precision, status, coverage and source dependencies. Build trusted parameterized queries only from validated operations. Restrict file access to approved inputs, disable automatic extensions and network access in the calculator, and bound threads, temporary disk, memory and cancellation.
3. **Check equivalence first.** Independently verify keys, supporting games, denominators, eligibility, ranks, ties, uncertainty, empty cases, refusals and drills. Compare before display rounding. Any unexplained answer difference disqualifies that path. Document intentional fixes with a direct test.
4. **Measure the complete request.** Use [tools.measure_search](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/tools/measure_search.py) for fresh and reused local processes. Include imports, waiting, reads and bytes, validation, calculation, response generation, CPU, peak process memory, disk and package size. Keep the existing broad-query worker and concurrency protections. Test overlapping requests and recovery after a timeout. Check representative cold and warm hosted requests only in a separately authorized protected preview.
5. **Decide by workload.** Adopt when results agree, package and operating costs fit confirmed free capacity, ordinary requests stay healthy, and repeated end-to-end measurements show a meaningful gain or enable a previously impractical query. Describe the gain in seconds, memory or newly supported scope. Target comfortable headroom inside the existing 17-second handler budget including its response reserve. Treat 12 seconds and 750 MiB as provisional warning levels for demanding cases, never as permission to relax existing limits.

| Finding | Action |
| --- | --- |
| Accurate with a clear local gain, hosted proof pending | Continue isolated development and retain the working route. Defer the production choice. |
| Most time spent reading data | Improve the verified index, partitioning and shared reads first. The storage reader downloads whole objects to check them. |
| Wrong, unstable, too costly or negligible gain | Keep the established path. Record the reason briefly and continue capability work. Revisit only with a relevant change. |
| Accurate and beneficial under real constraints | Migrate the proven calculation family, keep a rollback option and retire redundant code after verification. |

No new subscription or hosted database. A free library does not establish available hosting or storage capacity. Do not maintain parallel permanent implementations or run both on every public request.

## 6. Deliveries B through D

### B · Calculate new measures and compare samples

Build these in the order that gets a complete result to the user fastest. B1 and B2 can start together once A supplies reliable keyed results. B2 uses the difference and ratio operations from B1. B3 builds on A1 and need not block C.

**B1 · Math and grouping.** Support differences, ratios, shares, per-minute rates, percentage changes and counts of conditions. Apply the result to filters, rankings and comparisons. Add numeric ranges, rest relative to opponents, grids and subtotals. Distinguish empty groups from unknown inputs. Add exact medians and a clearly defined measure of consistency where resource limits allow. Do not substitute an undisclosed approximation.

**Prove reuse.** A triple-double average tests how many of points, rebounds, assists, steals and blocks average at least ten. A player’s scoring share in wins divides summed player points by summed team points in those same wins. Verify unequal game volumes. Add one new rate such as free-throw attempts divided by field-goal attempts through the catalog and exercise every applicable operation.

**B2 · Compare samples.** Define independent seasons, competitions, dates and conditions. Match by stable IDs and intended period. For head-to-head questions, intersect games on opposing sides before calculating. For independent comparisons, calculate first and pair afterward. Support league averages, personal baselines and percentiles with explicit peers, weighting and tie conventions. Distinguish percentage points from relative change. Show both sides and unmatched or uncertain groups.

**Prove reuse.** Reproduce the fictional blueprint comparison below from source totals. Require a positive gain and compare shooting percentages without rounding. Each entry lists games, points, assists and field goals made/attempted.

| Fictional player | Regular season | Playoffs |
| --- | --- | --- |
| Lane | 65 · 1,170 · 260 · 414/900 | 12 · 276 · 60 · 96/200 |
| Cruz | 72 · 1,800 · 360 · 600/1,200 | 10 · 280 · 80 · 50/100 |
| Knox | 70 · 1,400 · 420 · 490/1,000 | 15 · 405 · 90 · 94/200 |
| Banks | 62 · 992 · 186 · 360/800 | 6 · 144 · 30 · 46/100 |
| Gray | 46 · 644 · 184 · 264/600 | 18 · 414 · 108 · 144/300 |

At 50 regular games and 10 playoff games with shooting maintained, Lane leads at +5 points per game. Change only the playoff minimum to five and Banks leads. Reset and remove the shooting rule and Knox leads. Reset and compare assists and Cruz leads. A 20-game playoff minimum yields a valid empty answer. Then vary the records and test a different comparison on real data.

**B3 · Time and history.** Extend A’s corrected chronology to first and last windows, appearance, team-game and calendar clocks, gaps, rolling stretches, each person’s best stretch, running totals, milestones and historical cutoffs. Compute age only with valid birth and game dates. Verify career starts before counting the first 100 appearances, then filter by age. Never renumber the remaining games after applying that age condition.

Compare the last 15 appearances for one team with the first 15 for the next. Key each move separately. Call it a team change unless dated transaction evidence verifies a trade. Show incomplete windows and distinguish observed changes from causal claims.

### C · Use one answer inside another

Let an earlier step supply a set, benchmark or time boundary. Support a second summary, such as counting distinct qualifying seasons by player. Keep the unpaged result available to its consumers. Match each fact once and let users trace a result back through the earlier steps.

**Demonstration.** Rank defenses within each completed season by verified points allowed per 100 possessions, lowest first. Take ranks 1–5 including ties. Match each appearance by season and opponent ID. Calculate points per game by player-season. Apply the selected minimum and 25-point threshold, then count distinct qualifying seasons per player. Require at least three. Adding a seven-assist threshold must test those same seasons.

**Acceptance.** Changing the displayed page size never changes membership. A tie may. In 2021–22, Cleveland and Memphis shared fifth at 108.9 in the held ratings. Brown’s 196 points in eight games become 178 in seven if Memphis is dropped. Verify that including both yields 24.50, and that selecting five rows arbitrarily could change eligibility. Repeat with different peers, ranking direction, time range and statistic. A missing rating that could alter the opponent list must affect downstream certainty.

### D · Expand the evidence without fragmenting the engine

Start a focused quarter test after A when convenient. It need not wait for C. Broader acquisition is a separate decision. Use the working evidence already available before acquiring more.

| Evidence | Reusable capability and acceptance boundary |
| --- | --- |
| Period boxes and roles | Apply compatible game filters to verified periods. Use period participation and final game outcomes separately. Distinguish missing seasons, conflicting boxes and valid zeroes. |
| Dated identities, rosters, transactions and coaches | Preserve team, franchise, role and membership at the time. Expand verified historical coverage by source and season. Demonstrate a player change without player-specific code. |
| Ordered events and shots | Reconcile credits, sequence and sides against game totals. Assist links need credited events. Corner threes need verified location. A playoff-loss filter should transfer where valid. |
| Substitutions, lineups and possessions | Resolve events sharing a clock, reconstruct intervals, check minutes and scores, and define possession boundaries before rates. Season lineup totals cannot establish who was on court for a shot. |
| Matchups and tracking | Require separate verified evidence for defender or tracking claims. Preserve explicit gaps when no suitable free source exists. |

For a second-chance question, define what happens after two offensive rebounds on one trip, which points count and which lineup gets credit after a substitution. Test those cases before advertising the statistic. No automatic inference from play-by-play alone.

**Accept D’s foundation** when a finer record type works through common selection, calculation, comparison and inspection, with unsupported combinations explained. Report each additional source’s actual supported seasons and operations separately. Quarter support cannot certify broad event or lineup coverage.

## 7. Rules every delivery must preserve

**Meaning and evidence.** Follow the [basketball guide](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/docs/statistics.md). Count player appearances, team games and league games separately. Two teammates scoring 40 in one loss count as two performances and one game. For loss percentage restore all qualifying wins to the denominator. Preserve nested conditions and count a match only once. Taking the last ten games before filtering differs from taking the last ten qualifying games.

- Use stable IDs and historical team identities. Keep the competition, date boundary, ranking date, coverage floor and data cutoff visible. Honor the Detroit request date. An “as of” comparison needs facts known then. A final standings table cannot stand in for earlier standings.
- “Without” includes every game the named player verifiably did not play for that team, including outside the roster period. “Missed while rostered” requires dated membership. Playing in the same game does not establish shared minutes. Unknown participation belongs to neither confirmed group.
- Keep the existing one-game minimum and no attempt floor unless specified. Make minimums editable, flag tiny samples and label any special qualification rule. Preserve denominators, use sums of makes and attempts, and compare before rounding. Never average percentages across unequal samples by accident. Align definitions, timing and units across comparisons, including historical player-credited versus modern team-inclusive turnovers. Reconcile to a shared basis and disclose it or withhold the comparison.
- Separate zero, no qualifiers, undefined rates, missing evidence and unsupported calculations. With zero attempts a percentage satisfies neither a comparison nor its inverse. An optional unavailable measure gets its own warning. An unavailable qualifying condition affects membership and possibly the entire ranking.
- Share competition ranks such as 1, 1, 3. Use stable IDs only for display order. If exactly N is required and a tie matters, use an explicit tiebreaker or ask. A possible tie can leave the full list unresolved even with a known leader. Show lower bounds such as “at least three seasons” only when justified. Withhold any conclusion that the missing evidence could change.

**User experience.** For every delivery, expose an editable structured path and ordinary English for representative uses, using the same calculations in the website, API and CLI. Show unsupported meaning explicitly. Provide a useful default result with sample sizes, units, minimums, ties, sources and exclusions. Allow inspection down to original records. When a question changes, invalidate the old answer. Save, reopen, share and export the resolved comparison with its scope. Preserve the difference between a fresh rerun and the original answer. Label corrections or definition changes when traceable. Historical recomputation requires an available authorized version.

**Runtime.** Preserve the [request limits](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/docs/architecture.md#current-http-behavior), including 4 KiB English and 8 KiB structured bodies, nesting, concurrency and shared deadlines. Validate the fully resolved request including page and inspection references. Bound joins, scans, window counts, intermediate rows and output. Keep inspection keys compact. Pin one generation (a verified snapshot of the data) per request. Preserve the source cutoff, freshness warning and definition version. Preserve the 409 response on a changed generation while paging. Never let a client pick a storage path. Explain an over-budget query and offer a narrower or local equivalent. Never silently truncate history.

**Updates.** Keep acquisition, validation and the daily worker independent of queries. Keep Cloudflare R2 as the store for immutable data and Vercel as the existing host. New games, seasons, players, trades and corrections that fit supported data should flow through shared identity and update logic. Only precompute stable facts. Associate prepared records with source hashes, schema and calculation versions. Invalidate affected partitions and downstream context on corrections. Reuse unchanged history. Verify the same answers through original and prepared reads. An invalid optional index falls back to verified source data. Missing required evidence stays visible.

For a new source, establish usable rights, stable identities, time coverage, free capacity, refresh and correction rules first. Verify totals against independent evidence. Store only supported records. Expand by reusable source and date range. Avoid individual player campaigns.

If persistent data formats change, exercise addition, correction, repeat with no change, interrupted update, competing update, rollback and clean restore in isolation. Preserve immutable generations, manifests, independent backup, conditional switching and last-good data. Keep ordinary updates independent of site deployments and recurring owner approvals. Respect the [existing operations boundary](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/docs/data.md#disabled-operations). Scheduled operation needs its own proof from a real automatic update visible within 24 hours.

## 8. How to verify and finish efficiently

**For each capability**, choose expectations from original records or hand-calculated examples before running the app. Compare the full answer, game IDs, exclusions and denominators. Include boundary, missing-data and negative cases. Change multiple independent inputs on an unfamiliar question without editing the code. Shuffle records and alter page size where relevant. A correct refusal for genuinely missing evidence verifies a safeguard. The requested coverage remains open.

Use existing checks where they apply. Good regression anchors include Jokić’s 2023–24 last-ten ordering (151 versus 349 points), the held 30-season 803 distinct games versus 804 performances, and the uncertain 1997 appearance between 12 and 18 points. Treat examples as tests. A patch keyed to a named person, exact prompt or expected answer fails review.

**Testing cadence.** Start with affected files and their tests. Use the [development guide](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/docs/development.md#player-game-checks) for the relevant combinations, including these commands from the repository root.

```sh
.venv/bin/python -m pytest -q tests/engine tests/statistics
.venv/bin/python -m pytest -q tests/interpretation tests/integration/test_http_transports.py tests/integration/test_http_admission.py
npm --prefix frontend test -- src/test/StructuredSearch src/test/resultRenderer
```

With the documented local variables selected, use `.venv/bin/python -m tools.player_game_examples` and `.venv/bin/python -m pytest -q -m needs_data -s tests/engine`. Check both HTTP adapters and both input paths. Use the held and rebuilt data where their evidence differs. Keep pure English tests independent of the data store. Check touch, keyboard, edits, links, paging, inspection, saved questions, exports, errors and recovery at 375 and 1366 pixels for changed workflows.

Run required integration and release checks at their proper boundary, including `make check test test-data test-web build`, both documented dependency audits and applicable real-data checks. Reuse valid evidence for the same code, data and environment. Report omitted checks and failures. Never weaken a safeguard to get a pass.

**Review and delivery.** Codex builds. Claude independently checks A and its calculator decision, the combined B/C behavior, and any material new evidence, storage or migration boundary. Combine related reviews. Reviewers choose their own variations and verify expected values independently. Surface wrong answers, dropped meaning, regressions and material risks first. Keep unaffected work moving during review.

A delivery is **locally usable** when its product path passes the relevant checks. It is **reviewed** when independent findings are resolved or explicitly scoped out. It is **live** only after authorized release and verification on the served version. For each handoff state what can now be asked, one new variation, what was verified on which revision and data, what remains uncertain and the next independent action. Keep one concise resume note with the work. Update the existing guide and focused tests alongside changed behavior. No parallel status system.

Use [the release procedure](https://github.com/Bet-Zero/nbatools/blob/721f5f4acb9df2c793c4b9e5eaf646849469be2d/docs/development.md#release-decision) separately. Batch changes. Verify free capacity, read-only access, backup and rollback for the actual versions before staging. Obtain the required distinct preview and production permissions. A prior approval for the rebuild does not authorize an expanded engine release.

## 9. Handoffs

### Send to a fresh Codex session with this file

> Implement Delivery A of the attached NBA Tools engine plan in Bet-Zero/nbatools, including the bounded local DuckDB comparison in section 5. Work from the isolated rebuild or its verified successor as specified in section 2. Leave the existing release session, production, remote settings and published data alone. You may work locally on an isolated branch, run the relevant checks and make local commits. Preserve unrelated work.
>
> Go through both correctness fixes, the first usable stat lines, grouped qualification and rankings, editable controls, focused English and independent verification. Do not stop after setup, a benchmark or a planning document. If a real dependency blocks part of A, finish everything else that can advance. Never wait in-session for games, hosted access or permissions. Respect the cost and approval boundaries.
>
> Return one concise handoff at the first independent review point. Include the exact base and result revisions, a reviewable diff or private source package if the commits are local, what I can try, what passed, missing proof, your DuckDB recommendation and any decision genuinely needed. Keep private data and credentials out of the package. Stop before any remote publication or rollout.

### Send to Claude at the review point with the plan and actual changes

> Review the delivered capability against this plan and its exact base revision. Check the implementation, real behavior and independent expected results. Try combinations the builder did not use. Inspect the meaning of each sample, eligibility, ordering, evidence, ties and changes to old answers. Challenge any performance claim using comparable inputs and the full request. Report reproducible blockers, meaningful risks and unverified claims separately. Give a verdict on the delivered scope. Do not implement, deploy or write another plan.

For subsequent deliveries, change the requested scope in the same handoff. Keep this as one plan. If results invalidate a design assumption, explain the evidence and adjust the affected decision only.
