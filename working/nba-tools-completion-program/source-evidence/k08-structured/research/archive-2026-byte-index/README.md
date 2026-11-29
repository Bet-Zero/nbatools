# Reviewed 2025–26 participation archive sizes

These are the original GitHub tree API responses for the existing reviewed
SportsDataverse revision. The retained receipt pins each complete response
with SHA-256. The original tree SHA still authenticates the filenames and
Git blob digests. The extra document pin authenticates the API size fields.
Use the receipt and its independently reviewed digest with the two
`--archive-tree` flags on the existing participation planner. Extraction and
batch capture keep their existing game, request and archive safeguards.

The offline packed-recovery survey covered 1,230 regular-season games and
2,460 sides. It found 317 qualified retained sides. The held indexes supplied
1,063 remaining game pairs with matching venues and source identities.
Twelve teams have at least one unresolved venue or occupied-side evidence
gap. The other 16 new team scopes share 337 games if planned together.
Each scope still needs source-body and statistical qualification.

The next representative grouped expansion is Golden State and Phoenix.
Its 164 sides require 147 new game pairs and 294 original bodies. The indexed
payload is 5,599,739 bytes. The tightened HTTP response-body ceiling is
11,199,772 bytes. The per-response fallback would reserve 2,371,267,584 bytes.
This plan made zero source or production calls. The larger four-team
comparison and exact blocked games are preserved in the
[wave model](wave-model.json).

## Held Golden State–Phoenix inputs

[Prepared inputs](prepared-golden-state-phoenix.zip) preserve the exact
two-team plan, request, empty source manifest and league-wide survey.
The ZIP SHA-256 is
`7b482022441764890964fcf6dea2025cf45238081d3b101c4d9dff6f38bda6bf`.
The archived `plan.json` SHA-256 is
`1b9b4e1c8261fd66ee448f7d04ee09b474d046f0297cc0bbfd9bddbd432c2534`.
The archive trees and index receipt sit alongside this document. The exact
base is `availability-lal-hou-playoffs-2025-v1-20261128` with manifest
`7c2fd2984a3a16418f4dccd1a65df405dd5aadb486e06847b1eadf7ee587f815`.

Check the current active tuple and the independently restored base before
capture. From the repository root, point `index` at this directory and
`draft` at a fresh private extraction of the ZIP. Use a fresh output
outside the draft. In the next execution cycle the bounded source command is

```sh
python -m tools.capture_participation_batch \
  --plan "$draft/plan.json" \
  --plan-sha256 1b9b4e1c8261fd66ee448f7d04ee09b474d046f0297cc0bbfd9bddbd432c2534 \
  --batch 2025-26_regular_season-awaiting-originals \
  --archive-index-receipt "$index/pinned-archive-byte-index.json" \
  --archive-tree boxscoresummaryv3 "$index/archive-boxscoresummaryv3-2026-tree.json" \
  --archive-tree boxscoretraditionalv3 "$index/archive-boxscoretraditionalv3-2026-tree.json" \
  --output "$capture"
```

Keep the receipts on incomplete capture and pass their recorded attempts on
any continuation. Qualify confirmed available sources with
`tools.stage_participation_collection`, the request in the extracted batch,
and the immutable base. Compose one grouped overlay and verify exact game
sides, compatibility, incremental writes and the full restoration. Seek
separate protected upload and activation approvals for the measured candidate.
