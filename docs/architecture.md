# Architecture

The website, data tools and HTTP status endpoints work independently.
The engine and interpreter packages currently reserve names only.

## Responsibilities

| Location | Responsibility |
| --- | --- |
| `src/nbatools/data/` | Local and read-only R2 access, manifests, cache, identity, participation, validation and basketball datasets |
| `pipeline/` | Source acquisition, processing, staging, generation management and recovery drills |
| `statistics/` | Reusable measurements, sample selection, conditions, streaks and playoff rules |
| `engine/` | Future execution of validated, structured statistical requests |
| `interpretation/` | Future translation of human questions into those requests |
| `http/` and root `api/` | Common HTTP handlers and protections, local FastAPI and Vercel adapters |
| `cli/` | Data and operational commands and local server startup |
| `operations/` and root `tools/` | Readiness, monitoring, recovery, source captures and offline maintenance |
| `frontend/` | React components, styling, local drafts and result presentation |

Paths in the table are relative to `src/nbatools/` unless marked otherwise.
Request deadlines are shared across storage and transport. Data acquisition
and validation must run with neither a search engine nor a language service.

## Future integration

Accept explicit subjects and their roles, competition and time scope, measurements,
ordered filters and windows, grouping and output choices. Validate these against
available datasets and identify any ambiguous subjects or unsupported combinations
before calculation. Pin one data generation throughout a request.

The same eligible rows should support a count, game log and aggregate. For example,
filtering games after choosing the latest ten differs from choosing the latest ten
after filtering. This distinction belongs in the structured request. Avoid a new
route or handler per question.

An interpreter can produce a request or a clarification. Structured clients
bypass interpretation. Only the engine computes an answer. Return typed values,
units, supporting rows, sample size, scope, cutoff and relevant exclusions. The
website chooses a presentation layout without interpreting basketball questions
or recalculating totals. No execution schema or call signature is frozen yet.

## Current HTTP behavior

The public paths are in [the HTTP contract](../contracts/public_http_routes.json).
Both transports share safe errors, deadlines, input limits and rate controls.

- `GET /health` reports the running service version. `/freshness` and `/readiness`
  evaluate data separately. A healthy service can have overdue games.
- `GET /routes` returns an empty list in the routes field.
- Valid, admitted POSTs to `/query` and `/structured-query` return HTTP 503
  with `engine_unavailable`. Invalid or excessive requests can be rejected earlier.
- Stored feedback uses separate credentials and is disabled by default. Admin
  review requires an explicit local opt-in and authentication. No public admin
  endpoint or development fixtures are exposed.
