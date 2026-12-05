# December 5 alternate source, scorer corrections and release sequencing

This receipt continues the [December 5 incumbent trace](../README.md#december-5-refresh-and-revision-cohort) at main `dffc1bfa`. The original hashes, prior exceptions and original acceptance ledger remain the reference. The copied incumbent schedule, GameFinder and PlayerGameLogs match the pins in the prior receipt.

## Archive source qualification

The selected Cloud instance reported the exact host rule as enforced. The bounded anonymous schedule request returned HTTP 200 for the public `nba/raw/stats/2027/schedule.json.gz` object. The first compressed body was 333,476 bytes. Retain its exact compressed and decoded hashes and treat CDN Date, ETag and Last-Modified as transport metadata. The publisher uses NBA Stats ScheduleLeagueV2 and reserializes its response. [Pinned publisher source](https://github.com/llimllib/nba_data/blob/0fb0914fc27b31586dccb02f6e8a9081038ef796/pipeline/stats.py#L226-L292)

At 1:48 a.m. Detroit time the alternate schedule agreed on the exact 325 due finals, both sides and scores. It reported 327 finals and had one additional future schedule ID. Two previously scheduled Cup games had final scores, and a future Cup slot received an away team. The source's literal timestamp appeared 5h18m old. It was 8:30 p.m. Detroit time, an hour before the listed 9:30 p.m. Spurs–Mavericks tipoff, even though the same body reported Dallas 122, San Antonio 129 as final. Multiple per-game source wrappers also declare NBA timestamps at or before their own game's scheduled tipoff. Treat that chronology as unresolved. The alternate schedule is ineligible for strict freshness despite its nominal age. The retained-schedule reader has a targeted correction for this evidence failure. [Clock change](https://github.com/Bet-Zero/nbatools/pull/708)

At 2:08 a.m. Detroit time a second request returned the identical compressed
body and the same NBA timestamp. The intervening scheduled 2:05 a.m. dispatch
completed its gate and skipped the updater. The incumbent pinned original
reaches 24 hours at 3:00:29 a.m. Detroit time. The two captures establish the
same chronology failure after a polling opportunity and do not qualify a
changed publication or continuous freshness through the incumbent gap.
[Intervening publisher run](https://github.com/llimllib/nba_data/actions/runs/47492249913)

The sampled alternate wrappers contained zero Traditional period windows in 20 exact games. The archive's collector requests isolated Traditional windows only when it cannot determine a period's starters. Its raw player and team Advanced files returned whole-game requests with `Period: null`. They do not establish one regulation-quarter, half or overtime Advanced row. The alternate archive is usable as field-scoped corroboration in this receipt. Its native period coverage and authoritative freshness remain unqualified. [Pinned publisher's per-game request construction](https://github.com/llimllib/nba_data/blob/0fb0914fc27b31586dccb02f6e8a9081038ef796/pipeline/rotations.py#L1098-L1127)

## Whole-game count reconciliation

The alternate base logs shared all 650 incumbent team keys and all 7,182 player keys in the due population. Fourteen of the 22 previously flagged cells have exact corroboration from newer per-game scorer and event bodies, subject to the field basis recorded in `qualification.json`. This includes both Philadelphia steal credits and Miami's 15 player-attributed turnovers. The alternate TeamGameLogs reports 17 for Miami because it includes the two team-only shot-clock events. Team minutes and turnovers from these endpoints require their own basis and must not be copied wholesale.

The existing read-only workflow captured two official gamebooks and measured W8 storage at the exact active manifest. Both selectors ran and passed with zero skips. The scorer boxes and event witnesses in `gamebook-reconciliation.json` corroborate the other eight changed values. The Clippers and Kris Dunn have 23/34 and 4/4 defensive/total rebounds respectively. The two older 7:03 event rows describe one award in the official scorer's sequence. Orlando has 19 player-attributed turnovers and 20 including the shot-clock violation. Desmond Bane has two. Detroit has eight steals and Javonte Green has two. Both log versions and the differing older box/event originals remain evidence. The newer incumbent values already contain these reviewed corrections. No canonical data writes were performed. [Read-only workflow](https://github.com/Bet-Zero/nbatools/actions/runs/47491587026)

The complete population comparison also found three previously unrecorded
stat differences. A single reviewed follow-up selector captured both exact
official scorer books, with zero skips. The scorer confirms Chicago with
34 defensive and 42 total rebounds against Indiana, matching the incumbent.
It credits Jalen Suggs with five turnovers against New York, including a
fourth-quarter 4:22 bad pass absent from the older event original. Orlando
has 16 player-attributed turnovers in that game. The alternate team total
of 17 includes the team-only turnover. Separately, the existing score-pair
normalizer already converts Toronto's anomalous source plus-minus to −16,
verified by the exact 102–118 final. [Follow-up run](https://github.com/Bet-Zero/nbatools/actions/runs/47492447474)

[Local turnover correction](suggs-tov-correction.json) stages the two exact
source-backed changes in new core copies. Native whole-game builders ran and
all other raw team/player values and keys matched. The dependent Q4/H2
period counts and rates require requalification. The new count was not fed
into the held rates; no candidate or production data was written.

The four official books supplied 24 quarter and half Base windows across four games. The captured clocks and scores reconcile across players, sides, quarter totals, halves and final scores within the established source precision. These are additional independent witnesses for Base scope. They supply no native Advanced windows and no complete canonical period rows.

## W8 and W9 delivery consequences

The exact active-generation R2 read found 4,475,386,869 physical bytes. With the approved 10,000,000-byte reserve, 5,514,613,131 bytes remain under the 10 GB cap. The read took 12 listing requests and rechecked the pointer and manifest. It measured the existing base. The first qualified W9 candidate is still needed for recurring physical increments, same-base upload/rollback receipts and an independent restore. Keep every physical origin required by active, last-good and retained manifests.

At the December 5 1:48 a.m. Detroit cutoff, the production monitor's rolling 30-day records show 314 scheduled runs of 360 expected. There were 41 successes, 272 failures and one cancellation. The 46 missing run records are separate from failures. Production health passed directly and strict readiness reported `new_season_not_loaded` for the current 2026–27 season. [Rolling monitor history](https://github.com/Bet-Zero/nbatools/actions/workflows/production-monitor.yml?query=event%3Aschedule)

Native retained-input coverage for the complete 325-game incumbent population passes the four whole-game core datasets. With the exact previously held period files, the native required ledger still lacks 26,406 player and 2,424 team quarter/half keys across 202 games. The exact source-listed overtime population and full Player Advanced remain separate requirements. These are a later denominator, compared with 163 games missing at the prior 286-game cutoff.

The existing full-season readiness receipt requires raw and processed completion for the whole slice, and production activation would make 2026–27 the default season for general queries. These are genuine dependencies of the shared public route. They are wider than the input dependencies of the two named full-game participation journeys. Recommend qualifying those journeys first in isolation at an explicit cutoff, with verified exact-game participation or dated membership as applicable, a focused deployed test and source-specific limitations. Bring an exact scoped delivery proposal for protected owner authorization only after it passes. Do not route general queries to that candidate or mark full Live complete. Preserve the original period, historical, freshness, recovery and public acceptance requirements.

For full Live, carry the conflict and source clock checks through successive manual cycles. Bind the actual source timestamp to the release and observe expiry as well as the existing due-game lag. Current deployed readiness checks due-game coverage, and the refresh observer separately measures the source clock. A passing coverage check during a quiet schedule interval cannot prove a fresh original. For a protected candidate, retain exact-deployment desktop/mobile checks, same-base atomic activation and rollback, a durable backup, a separate clean restore, the 24-hour recovery point and eight-hour recovery time. An unattended schedule requires demonstrated cadence, a real W8 increment and explicit authority.

## Replay from retained originals

Run from the repository root with project dependencies installed. Expand `incumbent-originals.zip` and `alternate-originals.zip` to the same new directory. Pass the capture filenames from `captures.json` to the first command. The replays run offline and leave production untouched.

```sh
PYTHONPATH=src:. python <this-folder>/replay.py <originals> <parent>/core-reconciliation-20261205.json schedule-first.json.gz schedule-second.json.gz
PYTHONPATH=src:. python <this-folder>/period-coverage.py <originals> <new-local-stage> <output-receipt>
PYTHONPATH=src:. python <this-folder>/gamebook-reconciliation.py <this-folder>/official-gamebooks-actions.zip <originals> <this-folder>/qualification.json
PYTHONPATH=src:. python <this-folder>/gamebook-reconciliation.py <this-folder>/cross-archive-gamebooks-actions.zip <originals> <this-folder>/qualification.json --cross-archive
PYTHONPATH=src:. python <this-folder>/stage-turnover-correction.py <originals> <new-comparison-stage> <this-folder>/cross-archive-reconciliation.json <output-receipt>
```

The final offline replay used the repository lock and Python 3.12.14. The
exact hosted artifacts are retained alongside the source ZIPs. Independent
review replayed the original 22 field reconciliations directly from retained
JSON and independently extracted official PDF text.
