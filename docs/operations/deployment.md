# Deployment

How the site is built, configured, checked and kept healthy. Data versions and
publication are in [data](data.md); rollback and backups are in
[recovery](recovery.md). The longer history of this manual is in Git (before
2026-12-06).

## Services

- **Vercel** project `nbatools` (ID `prj_luTVKSLCFRQP3BYwk93XETz9WwCy`) serves
  the React frontend and the Python API functions. Production is
  `https://nbatools.vercel.app`; monitor that alias, never a build-specific
  `nbatools-<build>-…` host, which goes `410 Gone` when its deployment is
  removed.
- **Cloudflare R2** bucket `nbatools-data`, endpoint
  `https://<R2_ACCOUNT_ID>.r2.cloudflarestorage.com`, region `auto`.
- **GitHub Actions** runs CI, the production monitor, real-data validation and
  protected publication.

Cost limit: the current fixed plans with **$0 metered overage**. Anything that
would add cost needs B.

## Environment variables

Local values live in the gitignored repo-root `.env`; production values in the
Vercel project. Never commit or log them.

- `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`: a bucket-scoped
  **read-only** key. The deployed site only reads data.
- `R2_BUCKET_NAME=nbatools-data` and `DATA_SOURCE=r2` are committed in
  `vercel.json`.
- Query feedback and admin variables (`QUERY_FEEDBACK_*`,
  `NBATOOLS_ADMIN_*`) stay unset; the feature is switched off
  ([query feedback](query_feedback.md)).
- Readiness lag exception, only with B's approval, all three together and for
  at most 24 hours: `NBATOOLS_READINESS_EXCEPTION_REASON`,
  `NBATOOLS_READINESS_EXCEPTION_CREATED_AT`,
  `NBATOOLS_READINESS_EXCEPTION_EXPIRES_AT`. It can only clear the
  `active_season_lag` blocker. Remove it after the next good update.

## Request limits

The API enforces: 4 KiB `/query` and 8 KiB `/structured-query` bodies; JSON
depth 4; at most 30 seasons per request; three concurrent queries; 10 queries
per client per rolling minute; a 20-second limit per request. A `429` response
is JSON with `Retry-After`. These counters are per instance, not a global quota.

## How code deploys

Vercel builds intentional releases with `npm --prefix frontend ci && npm --prefix frontend run build`.
The Vite bundle lands in `src/nbatools/ui/dist/`, the static output directory.
Python runs on 3.12 with the versions pinned in `uv.lock`. Anything a Vercel
entrypoint imports must be a core dependency in `pyproject.toml`, not an extra.
Function bundles exclude `data/`, `frontend/`, `tests/`, `docs/` and evidence;
the site reads data from R2, never from the bundle.

Skipping builds: `ignoreCommand` runs `node tools/delivery_scope.mjs vercel`,
comparing the last successful deployment with the new commit. It skips the
build only when every change is to files the build never reads: tests, task
evidence, AGENTS/ROADMAP/the checkpoint, Markdown under `docs/operations`,
`docs/reference` and `docs/audits`, and one browser-test helper. Anything else,
mixed changes and unclear history all build. If the build starts reading one of
those paths, remove it from the list in the same change. Set the build variable
`NBATOOLS_FORCE_BUILD=1` to force an environment-only redeploy.
**Intentional releases (owner decision, 2026-12-12).** The Git integration is
retained but `git.deploymentEnabled: false` disables automatic deployments.
The Hobby deployment allowance is shared across projects. Do not deploy for
docs, intermediate commits, routine data refreshes or unused previews.

1. Merge independently reviewed changes through normal blocking CI on main.
   Keep developing and testing locally or in GitHub Actions even if Vercel is
   quota-blocked. Record merged versus live separately in the existing checkpoint.
2. The lead groups ready changes, pins the exact main commit, verifies its CI
   and the existing full real-data release checks, and checks the current
   production deployment and account quota before requesting one deployment.
3. Create a production deployment explicitly from that Git SHA on main using
   Vercel's Create Deployment action or authenticated deployment API. Do not
   redeploy an older build by accident, force retries, or deploy unreviewed code.
   Confirm the served SHA, run deployment smoke and desktop/mobile checks, and
   retain the last good deployment on failure. A quota error means defer, not
   retry repeatedly. No new credential is required for the connected Vercel
   route; if unavailable, use the dashboard or seek the smallest access fix.
4. Aim for 2–5 intentional production deployments per active day at most, fewer
   when practical; coordinate with other projects sharing the allowance. A
   genuine urgent fix can be released separately. Keep daily data publication
   independent of Vercel builds. No paid upgrade or quota bypass.

No new secret-bearing GitHub workflow is necessary: existing CI and R2 validation
are the release checks; the explicit Vercel action is the deployment step.


Keep the Vercel function entrypoints (10 in `vercel.json` today) under the
Hobby plan's 12-function limit.
`/review`, `/visual-qa` and `/api/dev/fixtures` are local-only and have no
Vercel entrypoints.

## GitHub Actions secrets

R2 keys are **environment** secrets, never repository secrets, so ordinary CI
stays secret-free:

| Environment | Secrets | Used by | Access |
| --- | --- | --- | --- |
| `r2-validation` | `R2_VALIDATION_ACCOUNT_ID`, `R2_VALIDATION_ACCESS_KEY_ID`, `R2_VALIDATION_SECRET_ACCESS_KEY` | `r2-real-data-validation.yml`, `r2-publication-readonly.yml` | Read-only |
| `r2-publication` | the publication write key | `r2-data-publication.yml` writer jobs | Write; `main` only, B must approve each run, no admin bypass |

The workflows map the secret names to the variable names the engine reads
(`R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, fixed by
`REQUIRED_R2_ENV_VARS` in `src/nbatools/data_source.py`). Only the two
read-only workflows above read the validation secrets, and the publication
workflow only forwards them; `tests/test_r2_validation_workflow_policy.py`
enforces this, because a duplicate reader once failed on every run and was
mistaken for a broken key. If a job can't see them,
check that it declares the environment, and that they were saved as Actions
secrets on `Bet-Zero/nbatools` under those names. Never print the secrets
context to diagnose it. Don't re-create these environments or keys.

## Real-data checks

`R2 Real-Data Validation` (`.github/workflows/r2-real-data-validation.yml`)
runs Raw QA, the filter sweep and `needs_data` tests against a pinned
generation with the read-only key.

- **Full** (manual dispatch, `scope: full`): everything, about 45 minutes. Once
  per release.
- **Targeted**, for one change: push a new branch
  `r2-validation/<task>-<short-sha>` whose only extra commit changes
  `.github/r2-validation-request.json`, with the parent being the reviewed
  commit:

  ```json
  {
    "schema_version": 1,
    "reviewed_sha": "<40-character reviewed commit>",
    "generation": "<immutable generation id>",
    "tests": ["tests/<real_data_test>.py::test_<case>"],
    "raw_qa_cases": ["<case id>"]
  }
  ```

  At most 20 tests and 20 Raw QA cases; add `manifest_sha256` for a generation
  that shares files with an earlier one. A targeted run reports in minutes and
  proves only that change. Delete the branch after the run.

A skipped required test, an empty selection or a cancelled run is not a pass.
To ask the live site questions without any key, use Raw QA's `--site` option
([testing questions](testing_questions.md)).

## Monitoring

- **Production Monitor** (`.github/workflows/production-monitor.yml`) checks
  health, readiness and one query on `https://nbatools.vercel.app` every two
  hours, with one retry for network and latency failures. See
  [observability](observability.md).
- **Deployment smoke**, after a production change or domain move:

  ```bash
  .venv/bin/python tools/deployment_smoke.py --base-url https://nbatools.vercel.app \
      --output outputs/deployment_smoke/<label>.json
  ```

  It checks `/`, `/health`, `/freshness`, `/readiness` (must be `200` and
  `ready`) and a set of queries, including an R2-backed conference check.
  `/health` and `/freshness` don't replace `/readiness`.

## Adding a data-backed feature

Before a feature that needs new data counts as shipped: its data contract is
written, the R2 files it needs are listed, a generation containing them is
published ([data](data.md)), the live site answers its questions, and a
question whose data is missing returns a clean `no_data` or `unsupported`
instead of a broader answer.

## Custom domain (not done)

Choose the domain, attach it in Vercel with the DNS records Vercel gives,
verify HTTPS and readiness, then point the monitor at it and run the deployment
smoke.
