# Architecture

The website, data tools and HTTP status endpoints work independently.
The player-game engine runs in Python. Local English interpretation produces a typed request or asks for clarification.

## Responsibilities

| Location | Responsibility |
| --- | --- |
| `src/nbatools/data/` | Local and read-only R2 access, manifests, cache, identity, participation, validation and basketball datasets |
| `pipeline/` | Source acquisition, processing, staging, generation management and recovery drills |
| `statistics/` | Reusable measurements, sample selection, conditions, streaks and playoff rules |
| `engine/` | Structured player-game requests, execution and results |
| `interpretation/` | Local translation of human questions into those requests |
| `http/` and root `api/` | Common HTTP handlers and protections, local FastAPI and Vercel adapters |
| `cli/` | Data and operational commands and local server startup |
| `operations/` and root `tools/` | Readiness, monitoring, recovery, source captures and offline maintenance |
| `frontend/` | React components, styling, local drafts and result presentation |

Paths in the table are relative to `src/nbatools/` unless marked otherwise.
Request deadlines are shared across storage and transport. Data acquisition
and validation must run with neither a search engine nor a language service.

## Structured player games

Pass a [PlayerGameRequest](../src/nbatools/engine/models.py) to
`nbatools.engine.execute`. See the [runnable examples](../tools/player_game_examples.py)
and [proof commands](development.md#player-game-checks). This internal boundary
can evolve independently of the website and any future interpreter.

- Choose one season and competition, player IDs or the league, and a metric
  (`pts`, `ast` or `reb`). The [reader](../src/nbatools/data/player_games.py)
  pins a generation, checks coverage and file hashes, reconciles team scores
  and attaches results and venue by game and team. The cutoff is the latest
  final in the partition, even when no game matches.
- The [engine](../src/nbatools/engine/player_games.py) applies steps in order.
  Thresholds are inclusive. Windows take each player's latest appearances by
  date then game ID. Multiple IDs compare separate samples. A Pydantic
  validation error signals an invalid request. Missing evidence, including
  unresolved appearances that could enter a window or survive selection,
  raises `EvidenceUnavailable`. A known empty sample has zero performances
  and an undefined average.
- `matched` covers all selected player performances. `qualified` covers those
  from players meeting the minimum, before any venue split. Neutral games
  keep their own group. Each row includes the full group sample and game IDs.
  The row value is a game list, count, total or unrounded per-game average.
- Numeric results support competition ranks (1, 1, 3). Equal values share
  rank and report the tie size, ordered by player ID then venue. A limit caps
  numeric rows or the newest games per list after calculation. It leaves
  `group_count`, ranks, supporting IDs and sample figures intact.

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
- `POST /query` takes `{"query":"…"}`. Both modes share the generation,
  Detroit request day, execution, deadline and response. Unresolved meaning
  returns `clarification` or `unsupported`. See `/routes` for the request schema.
- Stored feedback uses separate credentials and is disabled by default. Admin
  review requires an explicit local opt-in and authentication. No public admin
  endpoint or development fixtures are exposed.
