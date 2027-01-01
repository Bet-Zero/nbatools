# Architecture

The website, data tools and HTTP status endpoints work independently.
The statistics engine runs in Python. The local interpreter translates English
into a typed request or asks for clarification.

## Responsibilities

| Location | Responsibility |
| --- | --- |
| `src/nbatools/data/` | Local and read-only R2 access, manifests, cache, identity, participation, validation and basketball datasets |
| `pipeline/` | Source acquisition, processing, staging, generation management and recovery drills |
| `statistics/` | Reusable measurements, sample selection, conditions, streaks and playoff rules |
| `engine/` | Structured requests, ordered selection, grouping, ranking and bounded views |
| `interpretation/` | Local translation of human questions into those requests |
| `http/` and root `api/` | Common HTTP handlers and protections, local FastAPI and Vercel adapters |
| `cli/` | Both search inputs, data operations and local server startup |
| `operations/` and root `tools/` | Readiness, monitoring, recovery, source captures and offline maintenance |
| `frontend/` | English and structured controls, answer views, browser storage, links and exports |

Paths in the table are relative to `src/nbatools/` unless marked otherwise.
Request deadlines are shared across storage and transport. Data acquisition
and validation must run with neither a search engine nor a language service.

## Updating the served generation

The [daily worker](../tools/daily_worker.py) restores its verified predecessor
from private storage. Acquisition binds the core boxes and current-season
evidence to one immutable source revision. The worker rebuilds the affected
tables together. It checks the source, manifest, independent backup and
answers before the [conditional switch](../tools/daily_publication.py).
A private journal distinguishes a pending change from a completed switch
whose response was lost. Only the protected update task can resolve it.
The HTTP runtime has no writer.

Each production request follows the R2 pointer and retains the selected
manifest for the whole request. Missing pointers, unverified manifests and
fixed production selections fail closed. A protected preview instead requires
both a deployment-scoped generation and its manifest digest. It cannot store
feedback or select the active pointer. See [operations](data.md#daily-operation).

## Statistical execution

Pass a [PlayerGameRequest](../src/nbatools/engine/models.py) to
[execute](../src/nbatools/engine/player_games.py). The [examples](../tools/player_game_examples.py)
and [focused checks](development.md#player-game-checks) use this boundary.
Structured input bypasses English interpretation.

1. Bind one generation. Read the selected season or inclusive range, competition
   and subject. Validate the complete game, team and player identities before
   applying filters. Historical indexes are lossless projections. A changed
   dependency invalidates the index. Apply verified clock corrections after
   either reader. Build standings, playoff rounds, rest and participation
   evidence from the surrounding history.
2. Select player appearances or team sides. The default basis is a whole game.
   A period uses its own box. Clutch credits, on/off intervals and five-player
   units each require a separate verified source. Reject an incompatible grain.
3. Apply ordered steps and three-valued logic. Inclusive bounds are the default.
   A threshold can belong to the subject, their team or the opponent. A named
   participant can have a role, position, rookie status and thresholds on one
   appearance. A last-N step takes each subject's newest remaining games by date
   and game ID. Failure or uncertainty breaks an adjacent run.
4. Keep the full selected sample in `matched`. Qualify per subject before a
   split, or per subject-season for season groups. `qualified` describes the
   eligible rows, counting a game only once per subject across overlapping
   windows. Report player performances, people, team games and NBA games
   separately. Compute group ratios from matching inputs. The [statistics guide](statistics.md)
   defines units and exceptions.
5. Rank unrounded numeric values, including all peers in competition ranks
   (1, 1, 3). Report tie sizes. Limit the view last. A drill preserves the
   group's original `answer_value` and full sample, with `value` holding games.
   Supporting facts include the actual measurements used in filters and
   `participants` on the requested side. `appearance_team_abbr` identifies a
   player who appeared for the other team.
6. A known empty sample has zero performances and no average. Show exclusions
   and notes. `complete=false` flags uncertainty about the answer. A verified
   zero contribution can leave a total exact while the appearance count remains
   uncertain. `context_only` prevents an overall record being interpreted as
   missed games. A required source with no usable evidence raises
   `EvidenceUnavailable`.

## Presenting a Search answer

[answerFor](../frontend/src/components/explore/answer.ts) adapts a game
result or a named stage to the same facts. Use the resolved request, typed
measure keys and original sample references. Keep grouping, filter order,
qualification, rank certainty, value bounds and evidence together. A single
qualifier is still a field. A visible page cannot establish a leader.

[Presentation](../frontend/src/components/explore/presentation.ts) connects
these decisions to Inline, Board and Research. Choose the finding before
style or density. Use the same readings and verified gaps in cards, tables,
charts and graphics. Keep source numbers in CSV and JSON. Sorting and
selection must retain the original drill identity and generation. Trend
points use actual games. They need not have the same units as a summary
per 36 minutes. See the [Search review standard](product.md#search-review-standard).

Both result types carry `club` on the row. Only a single verified club
over the selected sample supplies its ID, abbreviation and first and last
seasons. An explicit null rules out guessing from visible games, a portrait
or a player's current team. Sorting and loading another page must leave
the choice unchanged. Display and export permissions are independent.

A tie can extend beyond the first page. Use the verified rank and tie
size for the lead, the listed samples for examples and `group_club`
for identity across the ranked selection. Never infer a sole leader,
a shared club or a denominator from the first visible row.

Attach a [coded note](../src/nbatools/notes.py) where a method or coverage
decision is made. Each entry in `note_info` describes the same position
in `notes`, including after a follow-up. Use its code, measure or participant
and count alongside the sample proof. Never match the wording. Keep unknown
and older notes readable and never grant a restricted shortcut on a
missing annotation. Raw notes remain in the explanation and data files.

A single performance can carry the game's date, teams and result on
either contract. On a game high or low, `performance` also identifies one
matching appearance, its position in the full sample and how many times
the mark was reached. The example never changes the scope of the drill,
establishes a rank or resolves an uncertain value. For explicit game
selections, both contracts can supply `identities.games` before filters.
Describe the original selection only when every requested game has one
consistent identity. Keep the qualifying count with its own result.

On a newly opened study link, a condition on a scorer in a
team record query can supply only a player ID. A unique
`{id, name}` for that condition in the same generation's identities is
sufficient. Otherwise disclose the unresolved participant. Neither case
warrants guessing from the wording or requesting more games.

For a Pacers record conditioned on Haliburton's assists and turnovers,
the study drill may include team totals but omit `participants`. Only
matching player credits belong in the log. The verified full-game box
can show the player's numbers when opened.

## Current HTTP behavior

The public paths are in [the HTTP contract](../contracts/public_http_routes.json).
Both transports share safe errors, deadlines, input limits and rate controls.

- `GET /health` reports the running service version. `/freshness` and `/readiness`
  evaluate data separately. A healthy service can have overdue games.
- `GET /routes` lists available search operations.
- `POST /structured-query` accepts the typed request directly or inside
  `{"request": ..., "page_size": 20}`. The `result` includes its resolved request,
  generation, cutoff, full samples and at most 50 groups. Pass the generation
  back for a subsequent offset or a zero-based group index in `drill`. In a
  drill, offset pages the supporting games. Ordinary pages include at most
  five games per log and 100 IDs per numeric row. A changed generation gives
  HTTP 409. A version never selects storage.
  `{"identities":{"season":"2025-26","season_type":"Regular Season"}}`
  returns bounded names and IDs, including optional per-team suggestions
  for participation splits. Those suggestions are prompts only. The engine
  resolves the search and checks participation against the selected sample.
  Autocomplete waits for a pause in typing. Restoring focus to a draft
  does not fetch names. Quick edit uses existing IDs until the name fields
  open. Closed research steps wait for the first expansion to load editors.
  Revisiting a Search step uses its session snapshot. Running a Saved or
  Recent question checks the latest data again. A fixed definition can
  reuse its complete first page only after a fresh `GET /freshness` confirms
  the generation. Relative English and explicit refreshes run again.
- Identical in-flight reads share a transport until the last reader cancels.
  The tab keeps up to eight complete first pages for 90 seconds
  (64,000 serialized characters each) and eight season directories for two
  minutes. A resolved English stat line is used only for edits to that answer.
  Switching columns does not reset the 90 seconds. A new English search
  always goes to interpretation. A pinned edit can select an engine column for one
  player or team if the original sample, totals, opposite split and signed
  difference all support that exact column. It never calculates averages
  from rounded labels or raw logs. New definitions, qualifications, missing
  columns and uncertain cases still go to the server.
- A signed teammate split adds `split_difference` (`with_minus_without` or
  `without_minus_with`) to a whole-game request for one player and one
  measure. Omit it for ordinary splits and one-sided questions. Keep the
  teammate in `split_by_player`. In a complete two-row result, read
  `differences.primary` or `differences[request.analysis.measures[0]]`.
  This is always source row 0 minus row 1. Orient it by both rows'
  `group.presence` (`with`, `without`) before sorting. A missing key,
  partial page or uncertain sample cannot establish a signed answer.
- Game logs open from one page in newest-first order. An additional page
  is requested when moving past the loaded games. Sorting, filtering and
  full-sample exports require every page. The browser reuses up to six
  complete named logs of at most 100 games for five minutes after a drill.
  Reuse requires matching
  generation, cutoff, subject, ordered conditions and complete ordered
  game IDs, plus coverage of the new measures. A generation change clears
  reusable answer, log, directory and box entries.
  For a simple with/without question, a first drill (`drill: 0`, no offset)
  can opt in with `pair_logs: true`. The server derives the opposite
  condition and returns its own `counterpart` drill only if both complete
  logs fit in the requested game page. The second page size is the first
  page's unused capacity. No extra games are sent on the initial search.
- `{"interpret":"…"}` on the same endpoint resolves wording for review without
  executing a search. An unresolved follow-up sends
  `{"interpret":"…","previous":{…}}` with the last resolved request.
  “Against Boston” replaces a single opponent and “by month” can add a
  grouping. The browser checks the returned definition and generation before
  running it as a structured search. Local edits such as a change of stat
  need no interpretation request. Ambiguous windows and multi-step edits
  can require clarification. A clarification, rejected edit or data change
  preserves the previous answer and history. The server keeps no conversation state.
- `{"box":{…}}` checks the generation, season, season type
  and game ID before returning a paired final box. An optional `nearby` list
  batches up to three adjacent game IDs in the same scope. A separate
  single-game call with `include_inactive` checks additional participation
  evidence. Neither operation writes data.
- A study page can supply `order_by` with an available column, prefixed by
  `-` for descending. Sorting precedes paging, with unknowns last. Use each
  row's original `drill_index` to inspect it. Sorting leaves ranks, upstream
  results and eligibility unchanged.
- `POST /query` takes `{"query":"…"}`. Both modes share the generation,
  Detroit request day, execution, deadline and response. Both accept an optional
  `page_size` of 1–50 (default 20). The browser requests 25 by default and
  combines two bounded responses for a 100-row page. Sharing a card needs
  no extra rows. When a table spans multiple pages, Table, Both and full
  data exports reuse the table's checked rows. Returning to Card pauses
  any collection started by Share and keeps its progress. Full exports collect
  pages serially, checking generation, cutoff, definition, scope and offsets.
  Ambiguity or an unsupported question
  returns `clarification` or `unsupported`. Invalid inputs and missing sources
  use `validation_error` and `missing_evidence`. See `/routes` for the request schema.
- Stored feedback uses separate credentials and is disabled by default. Admin
  review requires an explicit local opt-in and authentication. No public admin
  endpoint or development fixtures are exposed.

The shared admission limits are 4 KiB for English and 8 KiB for structured
requests. Maximum JSON depth, total object members and total array items are
4/64/20 and 12/192/128 respectively. The typed request independently caps
ordered steps at 32, predicate nodes at 48, predicate depth at four and
each ID selection at 64. Validate enough room for the resolved drill request.
There are three concurrent slots and a process-local ten-per-minute client
limit. Bulk table and log continuations consult the last ten query response
times in this tab. When the window is full, Resume waits for space for the
remaining pages, up to one window. The browser keeps verified rows and
does not replay requests automatically. Other tabs can still use slots.
The server's admission checks and retry delays remain authoritative.
A timeout keeps its slot until work exits. When an admitted R2
connection or read times out, both search paths return HTTP 504 so callers
can retry. A slow read cannot establish missing basketball evidence.

On a protected preview, successful native searches include
`X-NBATools-Candidate-Qualification`. The admitted call records the first
verified manifest, cache state before opening it, an opaque worker ID, search
number, elapsed work and Linux process peak memory. Only the existing preview
environment can select a pin. A request header cannot enable diagnostics.
Compare the first two searches on the same worker and measure end-to-end time
separately. No data is prefetched to populate this header.

The bounded frame cache uses the data source and generation in its keys.
Defaults are 16 entries and 128 MiB. A request may prefetch authenticated
historical index files. Broad player searches spanning more than eight seasons
run on a shared worker to bound peak memory. Waiting for that worker counts
against the original deadline. See [development](development.md) for timing
and release checks.

## Versioned game analysis

[AnalysisRequest](../src/nbatools/engine/analysis.py) reuses the typed game
selection and validation, with an additional `analysis` object. Both paths
use the same pinned loader, selection, minimum evaluator, formulas, inspection,
paging and HTTP limits. `/routes` exposes both schemas. The first column
resolves the primary metric and calculation for existing summary fields.
The resolved request retains the entire analysis on every page and drill.

The named stages are selected records, eligible records, summaries, qualified
groups and optional ranked groups. Their keys, row counts and completeness
are in `stages`. All inherit the response generation, cutoff and definition
version. `columns` provides the units and input definitions. Only the
selected columns can be referenced by downstream filters and ranking.
A row's compact drill index resolves to the same ordered game IDs on that
generation. No earlier stage consumes a display page.

[Possible samples](../src/nbatools/engine/uncertainty.py) append alternatives
to the verified counts and sums for affected groups. Each independent floor
uses the original selection. A common undecided minimum links the groups
that it can change. Each ordered window limits the candidates that can
fit together. If a replacement is guaranteed, compare the verified board
separately from the possible final standings. Equivalent contributions
collapse into counts. Evaluate
the same formulas and filters on those alternatives. The [rank calculation](../src/nbatools/engine/ranking.py)
compares the best and worst positions within each peer group, using jointly
possible scores for linked groups. Only verified records can enter a drill.
The proof allows 8,192 resolutions per connected set, 100,000 additional
summaries and a work budget of two million input and rule evaluations.
When a bound is exceeded, widen inputs that could change to unknown, keep
invariant inputs and disclose the limitation. Never certify from a sample
of the alternatives.

`membership_complete` covers the analytical result before limits and paging.
`rank_complete` also requires fixed positions and tie sizes, or is null
without a ranking. `complete` additionally checks the requested values in
that result. Each row's `evidence` separates sample, measures, eligibility,
membership, position and ties. It includes `verified_rank`, `verified_tied`
and bounded ranges where available. A stat line gives a final `rank` and
`tied` only when both are settled. Equivalent legacy game rankings use the
same evidence when appearances are unresolved. Legacy numeric fields
retain verified order for compatibility. Without row evidence, treat a
partial legacy ranking as provisional. See [ranking rules](statistics.md#ranking-with-unresolved-appearances).

Version 1 accepts 1–20 distinct columns, up to eight keyed minimums and 16
calculated comparisons. It limits summaries to a million eligible records and
100,000 groups. Keep the subject in each grouping and each minimum. A
minimum can use up to four applicable game keys independently of the
summary. Peer keys must be a proper subset of the summary keys.
Existing single-measure period, lineup, event, on/off and sequence requests
retain their contract. Use named stages for new record combinations. The
frontend catalog is checked against the Python definitions in the engine tests.
Both scalar requests and named stages draw box-score credits, units and
per-game labels from the shipped `statLines.json` catalog. A new credit
can inherit these on both routes. Result columns, caller annotations and
saved links cannot register a measure. Keep special calculations and
their eligibility rules separate from these display terms.

## Named stages

[StudyRequest](../src/nbatools/engine/study/models.py) uses version "2" on
the existing query endpoints and CLI. The form and English translator submit
the same instructions. Existing requests and saved links keep their versions.
The [compiler](../src/nbatools/engine/study/schema.py) resolves names, units,
keys and backward dependencies before any data access. Each step can compute
columns, apply group tests and rank within explicit peers, in that order.

| Stage | Grain and inputs |
| --- | --- |
| games | Player or team records, optional set, date, ranges and clock, then keyed minimums and summaries |
| ratings | Verified completed season and team, preserving teams with missing scores |
| match | Unique pair or many-to-one benchmark on all right-side keys, with stage-qualified columns |
| derive | Calculations on selected rows of an earlier result |
| summary | Group by a subset of source keys and aggregate, including distinct counts and weighted means |

A games stage defaults to a full game. For period boxes set `period` to
`Q1`–`Q4`, `H1`, `H2`, `OT`, `quarters` or `halves`. The last two require
`period` in the groups and minimums. Pick one period before applying a clock.
`period_result` groups by W/L/T, while `outcome` uses the final. The
[reader](../src/nbatools/data/period_samples.py) checks the full competition
before filtering, reuses the verified partition within a request and keeps
final scores separate. For example, the CLI and `/structured-query` both
accept this question about scoring in quarters lost during wins.

```json
{"version":"2","stages":[
  {"kind":"games","name":"quarters","season":"2024-25","season_type":"Regular Season",
   "subject":"team","period":"quarters","by":["team","period"],
   "steps":[{"wl":"W"},{"stat":"margin","max_value":0,"strict_max":true}],
   "minimums":[{"stat":"games","minimum":10,"by":["team","period"]}],
   "measures":["avg_pts","avg_margin","avg_final_margin"],
   "rank":{"column":"avg_pts","order":"desc","within":["period"],"top":3}}
]}
```

The reader authenticates the original CSV on every cold or cached load,
checks its header, then reads keys, dates, period descriptors, minutes and
counts in chunks of 24,000 rows. It caches compact facts by source digest
inside the existing byte-limited cache. It checks matchups, clocks, halves,
sides, OT and later corrections against the selected final boxes. Each query
holds up to four reconciled partitions. A file over 64 MiB or 250,000 rows
needs a smaller verified partition. Across stages the worker stops before
joining more than 300,000 selected period records. Choosing individual
players or periods reduces this total after competition-wide verification.
The guard bounds the sample before further game filters. It never truncates.

For a single competition with explicit `game_ids`, set `basis` to `shots` or
`clutch`. Shot filters live under `shots`. Use `period` there for event time,
`clutch` for a late close pre-action score, `assisted_by` for player IDs or `zone` for
`all`, `two`, `three`, `corner`, `left_corner`, `right_corner` or `above_break`.
The [reader](../src/nbatools/data/optional.py) verifies the court receipt
and dependencies, then qualifies the sequence against full boxes. The limit
is 100,000 actions per competition file before filtering. At the observed
1,750 actions in three games, one regular season would be roughly 718,000.
A larger collection would need independently verifiable game partitions,
a coverage index and a bound across selected games. Filtering a competition
file after loading it would not solve that limit. Matching actions roll up to the subject and game for selection. A passer split adds one key
and restricts the records to credited makes. Keep `passer` in each minimum.
A later player sample can use `"on":{"player":"passer"}` to match those IDs.
Drilling reconstructs the contributing actions with original sequence,
clock, score, actor, location where verified and assist credit. See
[definitions](statistics.md#credited-actions-and-field-goals) and
[source limits](data.md#records-within-a-game).

The [executor](../src/nbatools/engine/study/execution.py) pins the generation
and reuses identical game selections. Each table holds unpaged keys, measured
values, availability, possible inputs and selected membership. Arithmetic
preserves ratios of counts and compares before display rounding. A summary
can collapse identical weighted totals. Large scalar sets use inclusive
bounds through later calculations and tests. A shared additive offset can
move a cutoff without changing the order within its peer set. Where correlations
cannot be retained, independent supersets of outcomes may withhold a result.
Missing evidence never shrinks the set of possible competitors.

For an unlocated period correction the reader keeps the raw credit missing
and supplies separate minimum and maximum counts where defensible. Sum
those bounds over the selected records, including each alternative sample.
The [interval code](../src/nbatools/engine/study/intervals.py) evaluates
the same measure at the corners of its input ranges. A possible zero
denominator leaves the rate open. Later formulas, tests and ranks can
use finite endpoints even when an exact value is unavailable. The missing
flag keeps either endpoint out of the answer's observed values and exports.

When several groups share a timeline, each ranking cutoff selects the winners
in that resolution, including ties. A cutoff used by another step also links
rivals in the same bounded competition. Even a fixed score can win or lose
when someone else's sample changes. A later step considers the selected set
together. One membership decision controls all the records for that key.
A milestone can therefore be assured even when its date changes.
A disputed appearance keeps the same subject, game, competition and record
scope throughout a study. The engine projects each assignment onto its own
milestone date, prefix or suffix, minimums, comparisons and ranking. A
milestone never reached supplies no games. The first assignment excludes
disputed appearances and supplies the drill and any provisional positions.
Changing fields have null point values. The API can also show up to eight
joint outcomes for up to eight changing columns when fully enumerated.
Request version 2 is unchanged. Study definition 2.1 identifies these
uncertainty rules and the corrected action and period evidence.

Use `view` to open a named stage, or omit it for the last. A drill index refers
to the unpaged order of that stage. Retain parent indices and reconstruct
game evidence on inspection. Results list up to eight unmatched examples per
side, five possible additions and twelve contributing groups. Page through
the actual stages and records for the rest. Group and record pages use the
same generation precondition and admission limits as stat lines.

All studies share the history worker. The public request budget applies
to the resolved instructions with navigation fields reserved. Limits include
12 connected steps, 70 season/competition reads, two million source records,
100,000 groups per table, three million values per step and five million
across steps. Additive rolling and running appearance samples reuse slices
of a single ordered index and prefix sums of counts. For a rolling window,
disputes separated by enough verified turns never affect the same endpoint.
Each connected region can resolve up to eight independent disputed turns.
For large top sets, fixed windows strictly worse than all relevant cutoffs
and rank bounds can be removed before building groups. Tied windows stay.
Other clocks, detailed splits and post-window tests use up to eight decisions
per subject. If a subject exceeds the bound, withhold that subject and
identify the omission. Independent within-subject results remain usable.
Across subjects, show the requested cutoff among evaluated groups and
withhold any positions or percentiles a missing competitor could affect.
The limits remain 300,000 chronology records and 400,000 window references.
Join already summarized alternatives on shared decisions within the existing
8,192-resolution and 100,000-addition budgets. Charge only consistent pairs.
Bindings allow two million record and reference combinations. If a cutoff
cannot be linked, position bounds still apply to the original table. Set or
date filters withhold the subjects that need an unresolved reference.
If expansions exceed the budget, isolate costly subjects before allocating
them. Keep equally expensive subjects together. A base request too large
even without alternatives still requires narrower scope.
No prepared data, publication path or runtime service was added.
