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
feedback or select the active pointer. See [operations](data.md#disabled-operations).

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
  returns bounded names and IDs for the form.
- `POST /query` takes `{"query":"…"}`. Both modes share the generation,
  Detroit request day, execution, deadline and response. Unresolved meaning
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
limit. A timeout keeps its slot until work exits.

The bounded frame cache uses the data source and generation in its keys.
Defaults are 16 entries and 128 MiB. A request may prefetch authenticated
historical index files. Broad player searches spanning more than eight seasons
run on a shared worker to bound peak memory. Waiting for that worker counts
against the original deadline. See [development](development.md) for timing
and release checks.
