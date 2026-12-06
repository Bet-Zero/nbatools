# NBA Tools Documentation

Durable behavior, architecture and operational references live here. Rules for
agents are in [AGENTS.md](../AGENTS.md) and the order of work is in
[the roadmap](../ROADMAP.md).

## Start Here

1. [Owner's guide](reference/owner_guide.md) - product purpose, owner role and useful progress reporting.
2. [Quick query guide](reference/quick_query_guide.md) - examples to try.
3. [Current state](reference/current_state_guide.md) - verified shipped behavior, not the future scope limit.
4. [Query catalog](reference/query_catalog.md) - current supported phrasing and boundaries.
5. [Full query guide](reference/query_guide.md) - structured/natural query reference, including what answers mean.

## Where to start for a change

| Change | Start here | Checks |
| --- | --- | --- |
| Docs only | [AGENTS.md](../AGENTS.md) | `make docs-governance`; `git diff --check`. |
| New or wrong question | [Adding question support](operations/adding_question_support.md) | Focused tests, Raw QA cases with real-source values, review by a separate agent session. |
| Backend calculation/data | [Query service](architecture/query_service_layer.md), [data contracts](reference/data_contracts.md) | Engine tests and independent numerical checks; API checks when affected. |
| Testing questions | [Testing questions](operations/testing_questions.md) | The relevant Raw QA cases or slice. |
| Frontend | [UI guide](operations/ui_guide.md) | Build, lint and tests; look at the changed rendering. |
| Deployment/data publication | [Deployment operations](operations/deployment.md) | Configured data generation and the affected deployed checks. |

## Reference

- [Owner's guide](reference/owner_guide.md)
- [Current state](reference/current_state_guide.md)
- [Quick query guide](reference/quick_query_guide.md)
- [Query catalog](reference/query_catalog.md)
- [Full query guide](reference/query_guide.md)
- [Natural search versus deep tools](reference/natural_search_and_deep_tools_boundary.md)
- [Raw product release status](reference/raw_product_release_status.md)
- [Known issues](reference/known_issues.md)
- [Data catalog](reference/data_catalog.md)
- [Data contracts](reference/data_contracts.md)
- [Result contracts](reference/result_contracts.md)
- [Core result/table contracts](reference/result_contracts/core_result_table_contracts.md)
- [System conventions](reference/system_conventions.md)

## Architecture

- [Project conventions](architecture/project_conventions.md)
- [API layer](architecture/api_layer.md)
- [Query service](architecture/query_service_layer.md)
- [Structured results](architecture/structured_result_layer.md)
- [Design system](architecture/design_system.md)
- [Parser overview](architecture/parser/overview.md)
- [Parser specification](architecture/parser/specification.md)
- [Parser examples](architecture/parser/examples.md)
- [Leaderboard metric boundary](architecture/parser/leaderboard_metric_boundary.md)
- [Compound-event routing](architecture/parser/compound_event_routing.md)

## Operations

- [Adding question support](operations/adding_question_support.md)
- [Testing questions](operations/testing_questions.md)
- [UI guide](operations/ui_guide.md)
- [Frontend visual QA](operations/frontend_visual_qa.md)
- [Deployment](operations/deployment.md)
- [Recovery](operations/recovery.md)
- [Observability](operations/observability.md)
- [Query feedback (switched off)](operations/query_feedback.md)
- Data, to be merged into one data manual with the routine data lane:
  [data pipeline](operations/pipeline_runbook.md),
  [protected data publication](operations/data_publication.md),
  [data availability](operations/data_availability.md),
  [product/data workflow](operations/product_data_workflow.md)

## Audits

These are historical snapshots, not current readiness or new owner assignments.

- [July 15 browser review](audits/2026-07-15-browser-release-review/README.md)
- [July 19 browser review](audits/2026-07-19-browser-release-review/README.md)
- [July 21 Queue D acceptance](audits/2026-07-21-queue-d-final-acceptance/README.md)

## Documentation Rules

Use reference docs for verified behavior, architecture docs for long-lived
engineering decisions, and operations docs for repeatable procedures. Task
material stays outside `docs/` (see AGENTS.md). Update this index when adding or moving durable
docs, and run `make docs-governance` after docs changes.
