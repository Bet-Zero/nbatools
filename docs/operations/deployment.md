# NBA Tools Deployment Runbook

This runbook documents the deployment-side services used by NBA Tools.

Current deployment storage target:

- Provider: Cloudflare R2
- Bucket: `nbatools-data`
- S3 endpoint pattern: `https://<R2_ACCOUNT_ID>.r2.cloudflarestorage.com`
- S3 region: `auto`

## Environment Variables

Local credentials live in the repo-root `.env` file. That file is gitignored
and must never be committed or logged.

Production credentials will live in Vercel environment variables.

Required variables:

- `R2_ACCOUNT_ID`
- `R2_ACCESS_KEY_ID`
- `R2_SECRET_ACCESS_KEY`
- `R2_BUCKET_NAME`

For the current deployment bucket, `R2_BUCKET_NAME` is `nbatools-data`.
The deployed runtime uses these credentials only for canonical-data reads, so
its token must be bucket-scoped read-only. Approved publication is an operator
workflow that uses separately controlled write authority; do not give the
deployed query runtime write access merely so an operator command can publish.

Optional query feedback variables:

- `QUERY_FEEDBACK_STORE`
- `QUERY_FEEDBACK_BUCKET_NAME`
- `QUERY_FEEDBACK_PREFIX`
- `QUERY_FEEDBACK_R2_ACCOUNT_ID`
- `QUERY_FEEDBACK_R2_ACCESS_KEY_ID`
- `QUERY_FEEDBACK_R2_SECRET_ACCESS_KEY`
- `QUERY_FEEDBACK_PUBLIC_PERSISTENCE_ENABLED`
- `QUERY_FEEDBACK_LEGAL_BASIS_APPROVED`
- `QUERY_FEEDBACK_PUBLIC_NOTICE_APPROVED`
- `QUERY_FEEDBACK_DELETION_CONTACT`
- `QUERY_FEEDBACK_LIFECYCLE_VERIFIED`
- `NBATOOLS_ADMIN_FEEDBACK_ENABLED`
- `NBATOOLS_ADMIN_TOKEN`

Query feedback persistence is a deferred optional capability, not a current
release dependency. Leave all query-feedback and admin-feedback variables
unset. Do not create a feedback bucket, token, lifecycle, legal/notice process,
or deletion channel for the current release. The public UI does not expose a
feedback submission control, and no automatic public diagnostics persist.

`QUERY_FEEDBACK_STORE=r2` selects the store but does not by itself enable
deployed persistence. Deployed storage fails closed unless all five public
privacy gates above are also satisfied. The current release intentionally
leaves them unset and keeps deployed feedback disabled. Disabled mode
returns JSON with `ok: true`, `stored: false`, and `disabled: true`; normal query
UX and `/query` responses continue unchanged. Automatic diagnostics are forced
off in all deployments and the public endpoint accepts only explicit
`user_submitted` feedback.

For a future separately approved deployment of feedback storage, use
`QUERY_FEEDBACK_BUCKET_NAME=nbatools-feedback` or another dedicated bucket and
keep `QUERY_FEEDBACK_PREFIX=query_feedback`.
Set the three `QUERY_FEEDBACK_R2_*` variables to a separate token scoped only to
that feedback bucket. The feedback store fails closed when those variables are
missing or when they alias the canonical-data access-key/secret pair; it never
falls back to `R2_ACCESS_KEY_ID` / `R2_SECRET_ACCESS_KEY`.

The May 18, 2026 preview inspection used the canonical data bucket under the
isolated `query_feedback/preview` prefix. That evidence is historical and does
not authorize current collection. If feedback is promoted later, deployed
storage stays disabled until a dedicated feedback credential tuple is
configured; no canonical-data credential fallback is accepted.

`NBATOOLS_ADMIN_FEEDBACK_ENABLED` and `NBATOOLS_ADMIN_TOKEN` apply only to the
local FastAPI operator surface. They must not be added to Vercel: the deployed
package has no `/api/admin/feedback/*` functions or rewrites. When the local
endpoints are enabled, requests must include the token in
`X-NBATools-Admin-Token`; otherwise they return a disabled `404` response. The
token gates local API access only and the frontend never receives R2
credentials.

`/review`, `/visual-qa`, and `/api/dev/fixtures` are not deployed surfaces.
They remain available through the local FastAPI development server, but their
Vercel function entrypoints and rewrites are intentionally absent. This keeps
the internal review tooling out of every public deployment and keeps the Hobby
deployment package below its 12-function ceiling. Do not restore those Vercel
entrypoints or use a public deployment for visual-corpus execution.

## Public admission and cost gate

Repository handlers enforce the approved application budgets:

- 4 KiB `/query`; 8 KiB `/structured-query`; 8 KiB `/query-feedback`
- JSON depth 4, 64 aggregate object members, 20 aggregate array elements
- the full 30-season supported range, with requests above 30 rejected
- three shared query execution slots, ten query/structured admissions per
  client/IP per rolling minute, and a 20-second response/platform duration
- 20 newly stored feedback submissions per client/IP per rolling 24 hours;
  idempotent replays do not consume another accepted slot

`429` responses are JSON and include `Retry-After`. The public query client does
not retry them automatically. Feedback retries are user-triggered and reuse one
UUID submission receipt.

The in-process counters above are not a global serverless quota. Before release,
configure equivalent request/rate/concurrency/cost controls at the Vercel edge
and verify them from outside the deployment. The approved project ceiling is the
current fixed plan cost with **$0 permitted metered overage**. If Vercel cannot
enforce that exact ceiling, leave this external gate unresolved and report the
closest enforceable alternatives to the owner; do not select one implicitly.

## Cloudflare R2 Setup

Use this process when recreating the storage setup for a future operator.

1. Sign in to Cloudflare or create a Cloudflare account.
2. Open **Storage & databases > R2** in the Cloudflare dashboard.
3. Create an R2 bucket named `nbatools-data`.
4. In the R2 account details area, create an R2 API token.
5. Choose bucket-scoped object-read permission for the deployed query runtime.
6. Scope the token to the specific `nbatools-data` bucket only.
7. Copy the generated Access Key ID and Secret Access Key immediately.
8. Store the credentials in the operator's password manager.
9. Add the variables listed above to the local `.env` file.
10. Add the same variables to Vercel project environment variables before
    enabling deployed `DATA_SOURCE=r2` reads.
11. Add the read-only validation values only to the dedicated `r2-validation`
    GitHub environment secrets, never repository secrets. See
    [GitHub Actions Secrets](#github-actions-secrets) below.

The deployed runtime token should not have account-wide R2 admin or object-write
permissions. It needs only the canonical-data reads used by query execution.
Keep approved publication credentials operator-controlled and outside the
deployed runtime. The protected manual publication workflow under review in
PR472 confines write authority to a dedicated `r2-publication` environment and
requires owner approval. It reuses the immutable publisher and existing read-only
validation workflow. See the [protected data publication procedure](data_publication.md) for setup qualification.
Do not copy write credentials into Vercel, ordinary CI, repository secrets or
Codex Cloud. No production publication is authorized merely by merging setup.

If a future owner-approved promotion enables query feedback, create a separate
bucket such as `nbatools-feedback` and a separate R2 token scoped to that
bucket. Feedback writes need
object write permission; review/export workflows need list/read permission;
mutable triage overlay review needs list/read/write permission under the
feedback prefix. Do not expose these credentials to the frontend. The browser
submits feedback only through the backend-owned `POST /query-feedback`
endpoint.

Configure that token through `QUERY_FEEDBACK_R2_ACCOUNT_ID`,
`QUERY_FEEDBACK_R2_ACCESS_KEY_ID`, and
`QUERY_FEEDBACK_R2_SECRET_ACCESS_KEY`. Do not copy the canonical-data access key
and secret into those variables.

Feedback records are minimized user reports. Common sensitive patterns are
redacted server-side; full results, accounts, client IP addresses, precise
device fingerprints, and session replay are not retained. Every raw record has
a fixed 90-day expiry and must be covered by a verified provider lifecycle rule
of 90 days or less. Conversion into a QA case, issue, or planning artifact does
not extend raw retention. See
[`query_feedback_privacy.md`](query_feedback_privacy.md). No real lifecycle or
deployed privacy configuration is currently verified.

## GitHub Actions Secrets

These credentials live in three places: the local `.env` file, the Vercel
project, and a GitHub **Environment**. The third exists because
`.github/workflows/r2-real-data-validation.yml` runs the Raw QA corpus and the
filter execution sweep against the real generation. Before it existed, those two
gates ran only on one operator's machine, undated and unretained.

### They are environment secrets, deliberately

Store the three values as secrets on the **`r2-validation` GitHub Environment**,
not as repository secrets:

- `R2_VALIDATION_ACCOUNT_ID`
- `R2_VALIDATION_ACCESS_KEY_ID`
- `R2_VALIDATION_SECRET_ACCESS_KEY`

This is the narrowest scope that works. A repository secret is readable by every
workflow in the repository; an environment secret is released only to a job that
names that environment, and `r2-real-data-validation.yml` is the only job that
does. That keeps ordinary CI secret-free, and lets the environment optionally
require owner approval before the values reach a runner.

**Do not duplicate them as repository secrets.** If the workflow cannot see
them, the cause is the environment or workflow configuration, not the scope —
widening the scope hides the fault instead of fixing it.

Every data-bearing job declares `environment: r2-validation`. The initial
`request` job deliberately has no environment or secrets: it validates the
request before project installation and before any data credential is released.
The workflow policy tests enforce both sides of this separation.

### One generation, several parallel gates

The secret-free `request` job resolves the candidate SHA once. Its resolver
comes from the fixed workflow revision, in a separate checkout, so a manually
requested candidate need not contain the new request resolver. The `preflight`
job verifies read access to one immutable generation, then the selected Raw QA,
filter sweep and required `needs_data` jobs use that exact SHA and generation.
Automatic requests name the generation explicitly; manual dispatch retains
preflight resolution of the active generation. Every data job pins
`NBATOOLS_DATA_GENERATION` from preflight rather than resolving it again.

The numerical suite is blocking. Required assertions, missing data, skips,
expected failures, empty selections and execution errors cannot become a pass.
Its uploaded JSON/JUnit evidence records selected, executed, passed and skipped
counts, failures/errors, code SHA and generation. A deliberately unselected job
in targeted mode is distinct from a skipped required test. Older manual targets
still need the strict numerical harness introduced by P0b when numerical tests
are selected; they do not need the newer automatic-request resolver.

Pinning once rather than per job is what makes the gates comparable. Resolved
independently, a publication landing mid-run would leave one gate judging a
generation another never saw, and the disagreement would read as an engine bug.

They run in parallel because run 1 proved the alternative. As sequential steps in
one job, the Raw QA corpus consumed 42m30s of a 45-minute budget, so the sweep
was cancelled at pair 54 of 521 and the data-backed tests never started.
Sequencing also buried the sweep — the highest-value trust check here — behind 43
minutes of Raw QA. Both properties are pinned:
`test_the_gates_run_in_parallel_rather_than_in_sequence` and
`test_each_gate_has_a_timeout_that_fits_its_measured_runtime`.

Measured timings, for anyone revising those budgets:

| Gate | Work | Observed |
| --- | --- | --- |
| Raw QA corpus | 361 cases | 42m30s (~7s/case over the network) |
| Filter execution sweep | 521 pairs | ~0.75s/pair, so ~7m |
| `needs_data` suite | ~1000 tests | ~13m |

Reads go to R2 over the network rather than to local disk, which is why a corpus
that runs in minutes on a laptop takes most of an hour here.

### Scope: full or targeted

Dispatch with `scope: full` (the default) at batch and merge points of
query/data work: every gate runs over the whole corpus, and full runs queue
behind each other. For a single change, dispatch `scope: targeted` with the
Raw QA case ids (`raw_qa_cases`) and `needs_data` test files or node ids
(`tests`) the change affects. A targeted run executes only those, skips the
filter sweep, and queues only behind an earlier targeted run of the same ref,
so it reports in minutes. Its run name says `targeted`; a green targeted run
is evidence for that change, not a full validation.

### Isolated candidate upload and hosted qualification

The owner authorized this split process on 2026-11-24. It supplements, rather
than bypasses, the protected publication process below. Existing packages keep
their reviewed `publish` behavior. The Cleveland package uses `validate`,
`upload_candidate`, and `activate_candidate`. Upload and activation require
separate protected approvals.

1. Run the existing **Protected R2 Data Publication** workflow on merged main
   with mode `validate`. This reads the authenticated active base, composes the
   exact Git-retained Cleveland v2 ZIP and appearance proof, validates the whole
   snapshot, checks bucket capacity, and emits the immutable approval tuple.
   No source acquisition, remote upload or active-pointer write occurs.
2. Obtain explicit owner approval for that package, base, manifest, full-copy
   storage projection and operation budget. Only then dispatch
   `upload_candidate` and request the existing `r2-publication` environment
   approval. Its writer rechecks the exact preparation, owner approval, main,
   source hashes and base; uploads only `generations/<candidate>/...`; verifies
   every object body; and leaves the active pointer unchanged. A separate
   read-only job repeats byte verification. The durable release receipt reports
   candidate status, never production publication. Failure stops the sequence;
   no automatic retry, pruning, rollback or repeated upload is authorized.
3. **Protected preview access is an execution prerequisite.** Inspect the actual
   Vercel project/deployment protections before creating a candidate-serving
   deployment. SSO and password protection were reported disabled on November
   24; do not assume protection exists, expose a public development override,
   create a bypass/share link or change settings implicitly. If no existing
   approved access route is available, stop and consolidate the owner action.
4. Once access is approved, use the existing Git deployment route with a tiny
   isolated preview branch whose versioned `vercel.json` sets only the nonsecret
   `NBATOOLS_DATA_GENERATION=<candidate>` and
   `NBATOOLS_PREVIEW_CANDIDATE_MANIFEST=<approved manifest SHA256>` environment
   values. Preserve all other deployment configuration, exclusions, protection
   and read-only runtime credentials. Bind the branch SHA, immutable deployment
   URL/ID, READY build and protection evidence. Never merge/promote this preview
   pin or assign a production alias. A pin used outside `VERCEL_ENV=preview`,
   an empty pin, or a mismatching R2 manifest fails closed. No request parameter
   can select a generation; no local data is uploaded into Vercel.

   Before requesting an approved share, run the browser preflight with the
   hosted operator's Playwright and Chromium. It checks the actual built HTML,
   configured TLS trust and visible query form. The preflight issues zero
   query POSTs. Use the public app or a local production build as the origin.

   ```sh
   uv run --with playwright==1.62.0 python -m tools.preview_verification --chromium /usr/bin/chromium
   ```

   Prefer the existing authenticated Vercel route if the operator already has
   access for that preview. For an explicitly approved deployment-scoped link,
   use the connector's agreed TTL and immutable deployment ID and revoke the
   link in the same operation's `finally` block. Pass the secret to
   `exchange_share` in memory through hidden input. The helper verifies the
   anonymous protection response, exchanges `_vercel_share` at the immutable
   hostname, and confirms that an ordinary authenticated GET returns the
   built nbatools shell. Keep link and cookie values out of receipts.

   Use `browser_context` with the same authenticated Requests session
   to render the deployed app. It uses the environment's trusted CA, keeps
   all forwarded traffic on the expected origin, blocks service workers, permits
   one query POST per fresh test context and preserves the actual response before UI assertions. Browser
   page status checks may read health and freshness. Keep the one explicit
   readiness read after the registered query sequence. Each protected run
   must record the deployment and generation identities, query IDs and body
   hashes, browser assertions and link revocation. If an interrupted run
   has passing responses, verify their bound receipts and spend only the
   unattempted query budget on the same immutable deployment.

5. On at most two fresh deployments, make the **first query POST**, before any
   readiness/query warm-up: `Cavaliers record without Caris LeVert in 2024-25`.
   Save the actual HTTP response, request/deployment identifiers and external
   monotonic elapsed time. `verify_candidate_cold_response` in
   `tools/r2_publication.py` requires the approved generation/manifest, first
   invocation, empty disk/frame caches, one completed appearance-loader miss,
   a correct positive answer (44 games, 31–13), and HTTP elapsed at most 20s.
   The preview-only response header carries worker/cache evidence through the
   existing admitted executor; it does not bypass admission or timeouts.
   Follow with at most six semantic checks: Hunter without 44–11, Curry without
   64–18, Curry WITH known-empty, Curry opposing appearances against GSW, an
   unresolved rostered case and an unqualified side. Keep total preview queries
   at most eight. Runner/TestClient timings and warm responses cannot qualify
   the hosted cold limit. Record the independent review and source expectations
   already accepted in PR633–635; do not recollect or rebuild source proof.
6. Register the passing hosted proof and the independent upload receipt in the
   reviewed package. Dispatch `activate_candidate` on main for that package.
   Read-only preparation authenticates the receipt, current base and uploaded
   manifest. It verifies the candidate objects and measures their exact
   compressed archive size under the backup limits without switching the
   pointer. The size proof is bound to the candidate and included in the
   exact operation awaiting **separate** owner approval in `r2-publication`.
   The protected writer checks the downloaded approval tuple against the
   read-only job's SHA-256 output before trusting it, verifies the uploaded bodies and
   changes only the active pointer with same-base CAS, with a budget of zero
   snapshot PUTs and one pointer PUT. Read-only verification checks both
   manifests, health and all registered public answers before the existing backup and
   separate-runner restore. For the Cleveland package, the sole
   `new_season_not_loaded` blocker is recorded as failed operational readiness
   while the historical delivery is verified on the exact active generation.
   That classification requires the complete native HTTP 503 readiness envelope
   with its single typed blocker and a healthy service. Extra blockers, invalid
   envelopes, unhealthy service and generation drift fail verification.

If activation's result is uncertain, preserve the attempt receipt and follow
the [read-only reconciliation and backup handoff](recovery.md#uncertain-protected-candidate-activation).
Keep the previous generation. Further activation or recovery writes require
their own authority.

### Candidate manifests with shared objects

`python -m tools.plan_generation_reuse` compares two pinned local manifests and
reports the candidate checksum, required origins and exact incremental writes.
A shared-object manifest references an earlier physical object at the same
logical path and only when size and SHA-256 match. Each reference names the
physical origin directly. Reuse changes the candidate manifest checksum, so
qualify and approve that exact candidate separately.

A reviewed package can opt in with `reuse_unchanged: true` for candidate-only
upload. The read-only preparation binds the full logical inventory, incremental
bytes and PUT count. The writer verifies shared bodies before staging changed
objects, and the independent verifier checks the complete logical generation.
The activation pointer still authenticates one manifest. A full backup resolves
the references and preserves a standalone archive of every logical file.

Keep all origin prefixes protected. Pruning refuses to run when shared-object
manifests exist. Plan storage and recovery with the active, previous, candidate
and referenced origin objects retained. Deploy readers that support shared
objects before qualifying a candidate that uses them.

### Packed participation originals

A reviewed team-season package can set `pack_sources: true` to compact the
original availability evidence into bounded, deterministic ZIP files. Future
packages on that base keep the old packs and add a new pack only for new
originals. The physical manifest authenticates the packs and their index. The
index preserves every original path, byte count and SHA-256. Older generations
retain their loose files and continue to load.

The planner and grouped stager reuse the exact original members when checking
held coverage. Publication and credential-free restore both authenticate the
members and run the native original-source replay in temporary storage. Hosted
appearance queries authenticate proof dependencies from the index and use the
prepared participation rows. Check packed candidate serving and restore before
requesting activation. Report the physical object count and logical source
count separately.

### Agent-initiated targeted requests

The owner authorized automatic targeted validation on 2026-10-15. An agent with
existing same-repository push access can request it without asking the owner to
use GitHub's manual dispatch UI. This extends the **same workflow**, with the
same read-only environment; it creates no token, permission, paid service or data
refresh path. Ordinary CI remains secret-free.

After independently reviewing and testing the candidate, the agent creates a
fresh `r2-validation/<task>-<candidate-short-sha>` branch at that exact candidate.
The candidate must include this workflow extension. Add one final commit changing
only `.github/r2-validation-request.json`, then push that branch normally (never
force-push another session's work). That dedicated branch/path push starts the
existing workflow automatically. The request manifest uses these required fields:

```json
{
  "schema_version": 1,
  "reviewed_sha": "<exact 40-character reviewed candidate SHA>",
  "generation": "queue-d-production-0574735-20260716",
  "tests": ["tests/<affected_real_data_test>.py::test_<required_case>"],
  "raw_qa_cases": []
}
```

Replace the illustrative selectors/SHA with actual affected requirements and the
independently reviewed revision. Use the intended immutable generation; the
example is a historical snapshot, not a freshness claim. Selectors are existing
Python files under `tests/` or individual pytest node ids, and Raw QA ids name
existing corpus cases. At least one selection is required. A misspelled node or
case, unmarked numerical selection, or required skip fails acceptance.

For a shared-object generation, add `manifest_sha256` with the exact
independently verified digest. The read-only workflow uses it to authenticate
the specified generation even when it is no longer active.

The resolver checks the push repository, full branch ref and exact pushed SHA.
The request commit must have **one parent equal to `reviewed_sha`** and change
only the manifest. It reports both the reviewed code SHA and the request SHA;
all validation jobs check out the latter, whose code is identical to its parent.
This binds evidence to the selected code but **cannot prove that independent
review occurred**. Agents remain responsible for recording the real reviewer and
findings in the candidate PR before pushing a request. A request branch is an
evidence carrier, not a replacement feature branch or a merge approval.

Automatic runs are targeted-only: no filter sweep or publication. The owner's
2026-10-17 completion-program direction additionally authorizes bounded NBA
source acquisition through these existing runners, retaining original sources
and derived evidence in the existing artifacts. This does not enable unattended
refresh, grant write credentials, or make temporary artifacts permanent storage.
The request is capped at 8 KiB, 20 numerical selectors and 20 Raw QA cases, with
no directories, globbing, shell options, duplicate selectors or unknown schema
fields. The numerical harness caps collection at 100 selected tests and runs
serially so an oversized collection aborts before test execution. Both automatic
gates have a 20-minute timeout; request/preflight budgets are 5/10 minutes. All
automatic requests share one concurrency group; running evidence is not cancelled
by newer pushes, although GitHub can replace a queued pending run. Cancellation
or timeout is incomplete evidence, never acceptance. Manual full/targeted limits
and the full Raw QA/filter-sweep backstop remain available.

Agents inspect the request, preflight and underlying selected gate conclusions,
counts and artifacts, then record the run URL, request/reviewed SHAs, generation
and any blockers in the existing checkpoint/PR. Environment protection or a real
credential failure remains an explicit access blocker; never loosen protections
or broaden credential scope to make a request run. Pushes authored with GitHub's
workflow `GITHUB_TOKEN` do not recursively start workflows; use the already
authorized agent/user repository connection, without provisioning a new token.

### Secret names versus variable names

The secret names deliberately differ from the variable names the engine reads.
The workflow maps them:

| Environment secret | Environment variable |
| --- | --- |
| `R2_VALIDATION_ACCOUNT_ID` | `R2_ACCOUNT_ID` |
| `R2_VALIDATION_ACCESS_KEY_ID` | `R2_ACCESS_KEY_ID` |
| `R2_VALIDATION_SECRET_ACCESS_KEY` | `R2_SECRET_ACCESS_KEY` |

The variable names are not negotiable — `REQUIRED_R2_ENV_VARS` in
`src/nbatools/data_source.py` fixes them. The secret names carry `VALIDATION`
because this credential is read-only and must not be confused with the
operator's write-scoped publication credential in a settings list.

`R2_BUCKET_NAME` is deliberately not a secret. It is already committed in
`vercel.json`, so the workflow sets it in plain sight; adding it as a secret as
well would imply it were sensitive.

A bucket-scoped **read-only** token is sufficient and is what this workflow
should get. Validation only calls `head_object` and `get_object`; nothing in it
writes, publishes or deletes, and `permissions: contents: read` is pinned by
`tests/test_r2_validation_workflow_policy.py`. Do not reuse the operator's
write-scoped publication credentials here.

### Exactly one workflow may read this credential

A second workflow was once added that duplicated this job against *repository*
secrets of the same purpose, which were never created. It failed on every run,
and the failures were read as a broken credential rather than as a duplicate
looking in the wrong place. Several rounds of diagnosis went by before the two
files were compared.

`test_exactly_one_workflow_reads_the_r2_credential` fails if a second workflow
references any of the three secret names. One job owns this credential; a second
copy is a defect even while it works, because the two drift and the failure
blames the credential.

### If the credential cannot be read

The workflow verifies access before anything expensive runs, and names the
missing secret without printing a value — asserted against a canary in
`test_credential_check_never_prints_a_secret_value`, rather than relying on
GitHub's log masking. When all three come back empty at once, the cause is
usually one of:

| Cause | Why it resolves to nothing |
| --- | --- |
| The job does not declare `environment: r2-validation` | An environment secret reaches only a job naming that environment |
| Saved under the wrong **tab** | *Secrets and variables* has three — Actions, Codespaces, Dependabot. Only Actions is read by a workflow |
| Saved under a **different name** | Either rename the secret or update the mapping in the job's `env` block |
| Saved on the **wrong repository** | Must be `Bet-Zero/nbatools` itself, not a fork |

Never diagnose this by enumerating the secrets context with `toJSON(secrets)`.
That is the shape of an exfiltration attempt: GitHub holds every run of such a
workflow for manual approval with no job created, so nothing it reports can be
read and the workflow becomes worth less than before.
`test_the_workflow_never_enumerates_the_secrets_context` pins this.

## Endpoint Construction

Build the S3-compatible endpoint from the account ID:

```text
https://<R2_ACCOUNT_ID>.r2.cloudflarestorage.com
```

Jurisdiction-specific buckets require jurisdiction-specific endpoints. The
current `nbatools-data` bucket uses the default endpoint pattern above.

## Read-only legacy comparison

The legacy comparison command never writes:

```bash
nbatools-cli pipeline sync-r2 --dry-run
```

Direct non-dry `pipeline sync-r2` is disabled because sequential canonical-key
writes are not generation-atomic. Use the publication workflow below for any
approved data promotion.

## Generation Publication Before Preview Smoke

Vercel preview/runtime functions use `DATA_SOURCE=r2` and do not include
`data/**` in the function bundle. After adding or changing runtime data, first
complete local validation, choose a new unique generation ID, and obtain the
required approval for remote mutation. Then publish the immutable R2
generation:

The tracked `.vercelignore` also excludes `data/`, generated evidence, local
audit workspaces, and analysis output from manual CLI source uploads. Do not
remove those exclusions or use a manual deploy that uploads local data; the
runtime reads the active immutable R2 generation instead.

```bash
.venv/bin/nbatools-cli pipeline sync-r2 --dry-run
.venv/bin/nbatools-cli pipeline publish-generation \
  --generation-id <unique-release-id> \
  --target r2
```

Publication stages and validates the full snapshot, uploads immutable
`generations/<id>/` objects, verifies size and `nbatools-sha256`, and only then
conditionally switches `metadata/active_generation.json`. A partial upload or
pointer conflict leaves the last-good generation active. Treat failed
publication or missing required generation objects as a deploy blocker.
Availability overlays additionally require canonical final-game/team matches,
per-game import digests, and the exact report reference with retained PDF bytes
and checksum receipts. `validate_staged_generation` enforces these checks before
remote writes. Stage acquired `raw/player_game_availability/` and
`raw/player_game_availability_sources/` together over the downloaded base
snapshot; preserve its core datasets and freshness dates. Use the existing
`--only-if-changed-from` base manifest protection for publication. Acquisition
artifacts alone are temporary evidence, not permanent publication.

[Cloudflare documents `If-Match` and `If-None-Match` as supported conditional
operations for S3-compatible `PutObject`](https://developers.cloudflare.com/r2/api/s3/api/);
the publisher uses those preconditions for immutable objects and pointer
compare-and-swap ownership.

The ordinary runtime/publication configuration may provide `R2_SESSION_TOKEN`
but does not require it. The isolated live-recovery drill has a stricter
boundary: it requires two distinct temporary session-token credentials, one
read/write credential scoped only to the exact drill prefix and one production
read-only credential. Both clients disable SDK retries. The live path must not
load credentials through the ordinary `.env` fallback, and credential values
must never be copied into tracked files, logs, shell output, or evidence.

For the first migration from legacy canonical R2 keys, publish the currently
trusted snapshot as a baseline generation before making further data changes.
Automated rollback to unmanifested legacy R2 keys is refused; after this
bootstrap, rollback always targets a verified immutable generation.

For opponent-conference support, the required object is:

```text
generations/<active-id>/raw/teams/team_conference_membership.csv
```

Verify it exists in R2 with a read-only head-object check before running
opponent-conference preview smoke:

```bash
.venv/bin/python - <<'PY'
import json

from nbatools.commands.pipeline.sync_r2 import create_r2_client, load_r2_config

config = load_r2_config()
client = create_r2_client(config)
pointer = json.loads(
    client.get_object(
        Bucket=config.bucket_name,
        Key="metadata/active_generation.json",
    )["Body"].read()
)
generation = pointer["generation_id"]
response = client.head_object(
    Bucket=config.bucket_name,
    Key=f"generations/{generation}/raw/teams/team_conference_membership.csv",
)
print(
    response["ContentLength"],
    response.get("LastModified"),
    response.get("Metadata", {}).get("nbatools-sha256"),
)
PY
```

Do not reuse legacy canonical-key evidence as generation proof. Capture the
current generation-prefixed length, modification time, and SHA-256 metadata
after an explicitly approved publication.

## Vercel Frontend Build

Python dependencies come from the committed `uv.lock`. Vercel chooses Python
3.12 for production. CI tests 3.12 on PRs and merges, and 3.11, 3.12 and 3.13 nightly, against the same published
dependency graph, and authenticated read-only validation uses 3.12 for locked
candidates. A manually selected historical revision predating the lock retains
its 3.11 compatibility path. That path does not establish current build parity.
Record the `uv.lock` hash, Python and uv versions, the resolved runtime package
inventory observed at build time, and the exact deployment. The lock does not
reconstruct environments from deployments built before it was committed.

Review advisory output when changing either lockfile. Preserve the blocking
production frontend audit and report the development audit separately. Check
whether any new finding affects a distributed runtime package or the build
toolchain. Keep the advisory identifiers, applicable versions and decision in the
change's PR so a later run can recheck the same scope.

### November 27, 2026 development-advisory disposition

The audit of the November 26 lock reported 12 affected dependency nodes. This
table records the direct advisories and how those dependencies are used. The
production audit reported zero findings before and after these changes.

| Dependency and locked versions | Reachability and disposition |
| --- | --- |
| Vite `8.1.5` → `8.1.6` | The configured local Vite server runs with a repository file allowlist, React middleware and API proxies. The deployment runs `vite build` and serves built assets. Patch the development-server surface, including Windows launcher cases. [GHSA-698v-4r3x-3vcv](https://github.com/advisories/GHSA-698v-4r3x-3vcv), [GHSA-r825-w8mm-5pxw](https://github.com/advisories/GHSA-r825-w8mm-5pxw), [GHSA-587h-7wmj-h5pm](https://github.com/advisories/GHSA-587h-7wmj-h5pm), [GHSA-9jrq-w75r-8gcw](https://github.com/advisories/GHSA-9jrq-w75r-8gcw), [GHSA-rq7h-c2jc-7f22](https://github.com/advisories/GHSA-rq7h-c2jc-7f22) |
| Vitest and its Mocker `4.1.11` → `4.1.12` | CI runs repository unit tests with jsdom and local development also offers watch mode. Browser-mode and Vitest UI are absent from the project's script/configuration. Apply the compatible test runner patch and its companion package updates. [GHSA-qxg6-89mg-rqv8](https://github.com/advisories/GHSA-qxg6-89mg-rqv8), [GHSA-xp26-3454-mjgp](https://github.com/advisories/GHSA-xp26-3454-mjgp) |
| Undici through jsdom `7.30.0` → `7.30.2` | jsdom supplies the local/CI test environment. The affected network-client routes are outside the shipped application. Its transitive client still runs in a developer process, so raise the existing jsdom override to the compatible patched range. [GHSA-4qv8-2p9j-2685](https://github.com/advisories/GHSA-4qv8-2p9j-2685), [GHSA-f72v-6w45-q472](https://github.com/advisories/GHSA-f72v-6w45-q472), [GHSA-xjj6-f33q-929c](https://github.com/advisories/GHSA-xjj6-f33q-929c), [GHSA-4w7w-5xrc-9h26](https://github.com/advisories/GHSA-4w7w-5xrc-9h26), [GHSA-2m5v-pch6-74hx](https://github.com/advisories/GHSA-2m5v-pch6-74hx), [GHSA-qrxm-fqhp-jwvm](https://github.com/advisories/GHSA-qrxm-fqhp-jwvm), [GHSA-9fm3-97px-rjf6](https://github.com/advisories/GHSA-9fm3-97px-rjf6), [GHSA-55wc-3pg8-jfw6](https://github.com/advisories/GHSA-55wc-3pg8-jfw6) |
| Zod through ESLint's React Hooks plugin `4.3.6` → `4.6.7` | The lint plugin uses Zod on local/CI configuration. Public query input uses the Python API. Keep the patched range scoped to this transitive lint dependency. [GHSA-mrhx-c7xc-m3w5](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5) |
| minimatch through `@typescript-eslint/typescript-estree` `10.2.5` | ESLint/TypeScript tooling reads repository glob configuration. Neither public request data nor game data provides these patterns. The fix is in `11.0.1`, outside the parent's `^10.2.2` range. Retain the advisory and retest when the parent supports a fixed version or the lint tooling begins handling externally supplied patterns. [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249) |

The fresh full-tree audit reports seven moderate dependency nodes, all from the
remaining minimatch finding and its TypeScript ESLint consumers. The full-tree
audit remains informational and reports those nodes. The production gate remains
blocking.

The proposed minimum required checks for `main` are `change-scope`, `lint`,
`docs-governance`, `frontend-security`, `frontend-verify`, and `test-fast` on
Python 3.12. The existing scope job governs intentional skips. Run `test-full`
on 3.12 after application merges and on all three versions on the scheduled
backstop. Preserve each task's authenticated data, independent review and hosted
evidence requirements. Applying repository settings remains an owner decision.

`vercel.json` disables automatic Git deployments for `r2-validation/**` and
`codex/*-production-gate`. These branches carry read-only validation requests or
browser acceptance tests; ordinary CI and the existing validation workflow still
run. Main and other feature branches remain eligible for automatic deployment,
subject to the narrow ignored-build check below.
The [Git deployment control](https://vercel.com/docs/project-configuration/git-configuration)
prevents matching automatic triggers rather than merely skipping a build. Keep
these rules when integrating older branches; existing deployments are unchanged,
and this does not establish a quota balance or reset time.

`ignoreCommand` runs `node tools/delivery_scope.mjs vercel` before a Git build.
It compares `VERCEL_GIT_PREVIOUS_SHA` (Vercel's last successful deployment on this
project/branch) with `VERCEL_GIT_COMMIT_SHA`, not `HEAD^`. Only regular, non-executable
changes to the three planning files named in `CONTRIBUTING.md`, manual Markdown
under `docs/operations`, `docs/reference` and `docs/audits` (excluded from function
bundles and never read by the frontend build), `tests/**`,
task evidence excluded by `.vercelignore`, or the exact `frontend/tools/captureCoreIdentityFindCount.mjs` helper
may skip a build. Tests are excluded from function bundles, working evidence is
excluded by `.vercelignore`, and the capture helper is invoked by browser acceptance tests,
not part of `tsc -b && vite build`. Root `README.md` feeds Python packaging;
`frontend/src/test` feeds TypeScript compilation. Neither is ignored. Runtime,
frontend, dependencies, contracts, configuration, workflow/selector changes and
unknown paths remain eligible. Mixed changes receive the conservative decision.
If build/runtime code begins consuming an allowlisted path, remove that exemption
in the same reviewed change; a previously valid input boundary is not permanent.

Missing/invalid/shallow/non-ancestor comparison history, an initial deployment,
and a same-revision redeploy all continue the build. The documented Vercel exit
protocol is 0 = ignore, 1 = build; no deployment failure is converted to success.
For a first preview, use only the deployment baseline Vercel actually supplies.
The PR merge base can be newer than the last successful build and does not
establish deploy equivalence on its own.
Existing branch suppression, production artifacts, rollback and separate data
publication controls are unchanged. An ignored build is not deployed acceptance,
does not close the first-request HTTP504, and may still create a Vercel canceled
deployment entry; no quota/reset or zero-capacity-cost claim is made. For an explicit
authorized environment-only redeploy, supply the nonsecret per-build variable
`NBATOOLS_FORCE_BUILD=1` (for example with the CLI's `--build-env` option); the
ignore command then reports an explicit forced build even at a newer docs-only
revision. This one-way override only enables builds, does not grant deployment
authority, and should not be saved as a project-wide setting. Preserve normal
release/verification gates; source equality is not environment equivalence.

For the existing ChatGPT Vercel connection, project reads and deployment lists
for `nbatools` work **without** `teamId` or `slug`. The project ID is
`prj_luTVKSLCFRQP3BYwk93XETz9WwCy`; adding its returned account ID as explicit
team scope currently returns404 for the same project. Use unscoped reads with
that existing project ID. This verified routing difference supersedes earlier
sign-in/project-grant diagnoses; do not create a new project, token or team.
The observed production deployment `dpl_4EScByrmkkY1Fw6fFaVzvhNG9n1J` is READY;
the listing also exposes a previous READY production rollback candidate. No live
rollback, protection change or additional administration-write permission was
tested. See `cloud-operations/vercel-access.json` in the completion program.

Phase N2 deploys the React UI by running the frontend build during Vercel's
project build:

```bash
npm --prefix frontend ci && npm --prefix frontend run build
```

The generated Vite bundle lands in `src/nbatools/ui/dist/`, which is also the
configured Vercel static output directory. The Python UI functions can serve
that same bundle for local production-like runs and fallback function paths.
The `frontend/` source directory remains excluded from runtime function
bundles; only the generated `ui/dist` output is needed at runtime. If the
bundle is unavailable locally, the root route intentionally falls back to the
API-only "UI bundle not built" shell.

Vercel installs the core dependencies declared by `pyproject.toml` and uses
their exact versions in `uv.lock`. The optional `api` extra is for FastAPI
development and CI. Any distribution imported by a
Vercel entrypoint or its shared handler path must therefore be declared as a
direct core dependency. In particular, `pydantic>=2.0` is direct because the
request contracts use Pydantic v2 APIs before any handler can run. The Vercel
function tests retain this packaging contract.

## Deployment Smoke Monitoring

Phase N3 adds a reusable smoke-report tool for deployed URLs. It is designed to
work against either the current Vercel `*.vercel.app` deployment or the future
custom domain by changing only the supplied base URL.

Run it like this:

```bash
./.venv/bin/python tools/deployment_smoke.py \
    --base-url https://nbatools-kn8wz220h-brents-projects-686e97fc.vercel.app \
    --output outputs/deployment_smoke/preview.json
```

The JSON report records:

- `GET /`
- `GET /health`
- `GET /freshness`
- `GET /readiness`, which must return HTTP `200`, `ready=true`, and
  `status=ready`
- `POST /query` for the canonical N3 smoke queries
- `POST /query` for `Celtics record against the East this season`, including
  the R2-backed `team_conference_membership.csv` data-path check that expects
  `team_record` / `ok` and 15 resolved East teams

Each case captures status, latency, selected deployment headers, a short body
preview, and a compact payload summary so Phase N3 and the later custom-domain
wrap-up can compare like-for-like evidence.

`/health` remains a cheap liveness check and `/freshness` remains descriptive.
Neither substitutes for `/readiness`. The default deployment smoke fails before
release acceptance when readiness returns `503`, reports any blocker, or cannot
prove an immutable active generation.

### Scheduled production monitor

Queue E adds a separate three-request monitor for ongoing best-effort coverage:

```bash
./.venv/bin/python tools/production_monitor.py \
    --base-url https://<accepted-production-host> \
    --output <evidence-path>.json
```

The `Production Monitor` GitHub Actions workflow runs the same check every two
hours against the accepted production target fixed in its tracked workflow. It
enforces the approved health/readiness/query latency and response thresholds.
Transport and latency failures receive one immediate retry; readiness and
response-contract failures fail immediately. See
[`observability.md`](observability.md) for the objective, privacy boundary,
notification channel, and synthetic delivery procedure.

The tracked target is the project's stable production alias:

```text
https://nbatools.vercel.app
```

Monitor the alias, never a deployment-specific `nbatools-<build>-...` host.
A build-specific host is deleted when its deployment is removed and then
answers HTTP `410 Gone`. The monitor correctly reports that as a failure, but
the failure describes the target rather than the service: the application can
be serving normally on the alias at the same time. That is what happened to the
retired `nbatools-fvdbt0pfv-brents-projects-686e97fc.vercel.app` target, which
produced a sustained sequence of scheduled monitor failures.

A dead target makes the monitor uninformative in both directions. It reports
failure regardless of service state, so while it is dead the schedule proves
nothing about availability — neither that the service was down nor that it was
up. Recovering the target restores the signal going forward; it does not
retroactively establish what the service was doing during the affected window.

Historical acceptance receipts still name the deployment URL that was live when
they were signed; those are evidence of a past state and are not rewritten when
the alias later points somewhere else.

Do not substitute this lightweight schedule for the eight-case release smoke.
After any production promotion or domain cutover, update the tracked workflow
target and run both a normal manual monitor dispatch and the full deployment
smoke.

### Readiness exception record

Only the named release owner, **John Matthew, project owner**, may authorize a
temporary active-season lag exception. Set all three values together:

```text
NBATOOLS_READINESS_EXCEPTION_REASON=<specific reason>
NBATOOLS_READINESS_EXCEPTION_CREATED_AT=<ISO-8601 UTC timestamp>
NBATOOLS_READINESS_EXCEPTION_EXPIRES_AT=<ISO-8601 UTC timestamp>
```

The expiry must be no more than 24 hours after creation. The application ignores
partial, malformed, future-dated, expired, or overlong records. The exception
can remove only the `active_season_lag` blocker; it cannot make failed/unknown
coverage, an untrusted playoff slice, a failed refresh, or mutable/legacy data
ready. Remove the three variables after the next successful coherent refresh or
at expiry, whichever comes first.

If the opponent-conference smoke case returns `no_data`, lacks
`metadata.opponent_team_abbrs`, or resolves fewer than 15 East teams, stop the
deploy and verify the R2 object above before treating the preview as ready.

## Data-backed Feature Promotion Checklist

This is the deployment-side gate referenced by
[`docs/operations/feature_promotion_rules.md`](feature_promotion_rules.md)
§3.8. Any data-backed feature promotion must satisfy every rule below before
it is treated as shipped. The rules exist because the project is
data-dependent and the deployed runtime reads from R2: a feature can pass
locally while failing in preview or production if a required R2 object is
missing.

The companion product-level policy lives in
[`docs/operations/feature_promotion_rules.md`](feature_promotion_rules.md);
the parser/routing half lives in
[`docs/operations/parser_routing_growth_guardrails.md`](parser_routing_growth_guardrails.md).
This section is the deployment half of the same contract.

Promotion evidence belongs in the active task's tracked working materials and
handoff receipt while the task is open. Follow
[`docs/operations/working_and_archive_policy.md`](working_and_archive_policy.md):
use the active task workspace only while work is active, promote durable facts
back into `docs`, then move completed task materials to the ignored historical
archive. The top-level `return_packages` directory is legacy ignored migration
protection only; do not use it for new deployment or promotion work.

Working principle:

```text
No data-backed feature is promoted until:
  1. the local data contract exists
  2. required R2 object keys are documented
  3. a validated immutable generation is published to R2
  4. deployment smoke checks the feature against preview/prod data access
  5. missing data returns clean no_data/unsupported behavior, not broad fallback
```

### 1. Required runtime data key list rule

Every data-backed feature promotion must list every R2 object key the
deployed runtime needs for the feature to answer correctly.

- The list lives in the promotion's per-feature contract (see
  [`feature_promotion_rules.md`](feature_promotion_rules.md)
  §4) and is reproduced in the task-scoped active-work handoff receipt while the
  task is active.
- Keys are written as full generation-relative paths
  (`raw/teams/team_conference_membership.csv`) and evidence records the active
  generation prefix, not a legacy canonical key, glob pattern, or shorthand.
- "No new R2 objects required" is a valid list entry and must be stated
  explicitly when true. Implicit "nothing changed" is not acceptable.
- If the feature depends on existing keys, those keys are still listed so
  the smoke step has a complete set to assert against.

### 2. R2 generation verification rule (head_object evidence)

Every key listed under rule 1 must be confirmed present in R2 before the
feature's deployment smoke is run.

- Run `nbatools-cli pipeline sync-r2 --dry-run` only for legacy comparison.
  After explicit remote-publication approval, use
  `pipeline publish-generation --generation-id <unique-id> --target r2`.
- For each required key, capture `head_object` evidence and record it in
  the task-scoped active-work handoff receipt: `Bucket`, generation-prefixed
  `Key`, `ContentLength`, `LastModified`, and the `nbatools-sha256` metadata
  value. Also record the active pointer generation and generation-manifest
  checksum.
- A missing or unreachable key is a deploy blocker. Do not proceed to the
  deployment smoke step until every required key returns a clean
  `head_object` response.
- The `head_object` check is read-only and must use the same credentials
  the deployed runtime will use, not a more privileged account-wide token.

### 3. Deployment smoke rule (pointed at the feature)

Every data-backed feature promotion must add at least one deployment smoke
case that exercises the feature against the deployed runtime.

- The smoke case lives in `tools/deployment_smoke.py` (see
  [Deployment Smoke Monitoring](#deployment-smoke-monitoring) above) and
  runs against the preview or production base URL via `--base-url`.
- The smoke case must assert the expected route, the expected result shape,
  and any feature-specific evidence (e.g. resolved entity counts,
  metadata keys, scope filters present in the payload).
- The smoke report is captured in `outputs/deployment_smoke/` and
  referenced from the task-scoped active-work handoff receipt.
- The smoke step runs after R2 generation verification (rule 2) and before the
  feature is treated as shipped. A smoke pass without rule-2 evidence is
  not sufficient: a transient R2 cache hit can hide a missing object.

### 4. Missing-data clean no_data / unsupported behavior rule

When a required R2 object is absent, when the feature's scope is outside
the data's coverage, or when the data is otherwise unavailable, the
deployed runtime must return a clean unsupported shape — never a broader
answer.

- Acceptable shapes at the boundary: `no_data`, `filter_not_supported`,
  `conference_coverage`, or a route-specific guided unsupported response.
- The exact expected shape for the feature is fixed by the promotion's
  per-feature contract (see
  [`feature_promotion_rules.md`](feature_promotion_rules.md)
  §4 "expected unsupported behavior").
- A smoke case must explicitly pin the missing-data behavior whenever the
  feature has a realistic missing-data path. For
  `raw/teams/team_conference_membership.csv`, the existing smoke already
  checks that opponent-conference queries return `no_data` /
  `conference_coverage` when the file is unreachable.
- A passing smoke that only covers the happy path is not enough when the
  feature has a non-trivial missing-data boundary.

### 5. No broad fallback rule

This rule is restated here as a hard deployment-side guardrail because it
is the rule most likely to be quietly relaxed by an "answer something"
reflex.

```text
No broad fallback answers for unsupported or low-confidence queries.
```

Concrete deployment-side applications:

- If a required R2 object is missing, do not widen the answer to the
  nearest larger scope (e.g. unfiltered season record) and ship it. Return
  the clean unsupported shape and treat the deploy as blocked until rule 2
  passes.
- If the feature's scope is outside the data's coverage, do not silently
  collapse the scope filter and answer the broader question. Return
  `conference_coverage` (or the feature's documented unsupported shape).
- A broad-fallback answer that smoke-passes is a worse outcome than a
  clean unsupported response that smoke-fails, because it is harder to
  detect later. Prefer the visible failure.

### 6. Worked example — `raw/teams/team_conference_membership.csv`

The opponent-conference team-record promotion is the canonical worked
example for this checklist. It is also the worked example for the parser
and product-level halves of the contract (see
[`feature_promotion_rules.md`](feature_promotion_rules.md)
§5).

#### 6.1 Required runtime data key list

```text
raw/teams/team_conference_membership.csv
```

That is the only new R2 object the opponent-conference filter requires.
All other inputs (team metadata, season game logs) already shipped under
existing keys.

#### 6.2 R2 generation verification (head_object evidence)

Use the head-object snippet from
[Generation Publication Before Preview Smoke](#generation-publication-before-preview-smoke)
above. Capture evidence for the currently active immutable generation:

```text
Bucket=nbatools-data
ActiveGeneration=<generation-id>
GenerationManifestSha256=<sha256>
Key=generations/<generation-id>/raw/teams/team_conference_membership.csv
ContentLength=<bytes>
LastModified=<timestamp>
nbatools-sha256=<sha256>
```

Any new opponent-conference promotion (new season, new mapping) must
re-capture this evidence in its task-scoped active-work handoff receipt.

#### 6.3 Deployment smoke (pointed at the feature)

Run the deployment smoke tool against the target base URL:

```bash
./.venv/bin/python tools/deployment_smoke.py \
    --base-url https://<deployment-host> \
    --output outputs/deployment_smoke/<label>.json
```

The smoke report must show the opponent-conference case (e.g. `Celtics
record against the East this season`) returning `team_record` / `ok`,
including `metadata.opponent_team_abbrs` and 15 resolved East teams. See
[Deployment Smoke Monitoring](#deployment-smoke-monitoring) above for the
full case set.

#### 6.4 Missing-data clean unsupported behavior

If `raw/teams/team_conference_membership.csv` is missing or unreachable,
the deployed runtime must return `no_data` for the opponent-conference
case. If a season outside the trusted-coverage window is requested, the
runtime must return `conference_coverage`. Neither path may degrade into a
plain unfiltered `team_record` answer.

#### 6.5 No broad fallback

For the opponent-conference family specifically, a broad fallback would
look like a plain team-record answer without an `opponent_conference`
filter applied. That is the exact wrong-route shape this checklist exists
to prevent. The smoke case asserts the filter is present in the payload;
the missing-data path asserts the clean unsupported shape; neither is
allowed to silently widen the scope.

### How this checklist is used

- When a contributor proposes a data-backed feature promotion, this
  checklist is the deployment-side bar that proposal must clear.
- When a reviewer evaluates a promotion, rules 1–5 are the minimum
  deployment-side review surface.
- When the promotion's task-scoped active-work handoff receipt is written, it
  must include the required-key list (rule 1), `head_object` evidence (rule
  2), and a reference to the deployment smoke report (rule 3); when
  applicable, it must also include the missing-data smoke evidence (rule 4).
- When a future promotion changes which R2 objects the feature needs, the
  list is re-asserted and the `head_object` evidence is re-captured. A
  promotion that reuses old evidence is not adequately gated.

## Custom-Domain Closure Checklist

Use this durable checklist for the remaining production-domain work:

- choose or purchase the final domain
- attach the domain in Vercel and copy the exact DNS records Vercel requires
- verify DNS, HTTPS, and R2-backed production readiness
- capture the deploy-on-main evidence record
- run the post-cutover custom-domain smoke pass

Record task-local DNS values, provider screenshots, and smoke notes with the
active task materials. Promote any long-lived operational changes back into
this runbook after cutover.
