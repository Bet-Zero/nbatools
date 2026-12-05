# December 4 whole-game refresh evidence

This is a separate candidate based on the restored production generation
`qualified-current-core-2026-v1-20261205`. The active December 3 generation
remains the protected rollback target for this refresh. No production writes
were made in preparation.

## Bounded source qualification

The renewed incumbent and alternate NBA archives agree on all 327 final
game identities, dates, tipoffs, sides and scores, including Atlanta 107–98
Philadelphia and San Antonio 129–122 Dallas. The grouped sources agree
on all 38 new player rows and all comparable new team count fields.
Traditional game-clock evidence reconciles the two new team minutes that
were rounded in the Finder. New official source schedule clocks are
December 5 at 08:00:25 UTC and 11:30:23 UTC. The later corroborated clock
expires 24 hours after its literal source time. The fixed December 4
cutoff remains explicit. Capture and normalization times cannot move
the cutoff or refresh the official clock.

`archive-inputs.zip` retains the original source bytes, bounded response
headers, immutable mirror blob identities, exact receipt and source ledger.
It includes the incumbent mirror revision `a5d304f3a8e7e2c432d7cd756809dd3a3a432d19`.
The alternate headers retain transport status, date, length and the original
object validator. The whole-game refresh keeps the existing exact-game
appearance observations and their 26 bound files. Current participation
and membership still depend on the selected game and query.

## Official scorer corrections

The original two official PDFs and their transport receipts are retained
from the independently reviewed read-only source workflow. Both PDFs were
created after tipoff and match the exact final scores, date and team
identities. The independent checker replayed all 40 player turnover counts
in the two games and identified exactly two differences in both grouped
archives. The next generation records 3 for Ty Jerome on November 29
and 2 for Walter Clayton Jr. on December 2. The prior immutable generation
and grouped original counts are retained.

The Q1–Q4/H1/H2 scorer witnesses are 0/1/2/0/1/2 for Jerome and
0/1/0/1/1/1 for Clayton. Clayton's first-quarter book gives an explicit DNP.
These are exact scorer counts. Native period coverage and on-court rate
denominators need their own qualification. The same Memphis scorer records
13 player turnovers and 14 full-team turnovers. Both grouped player
corrections reconcile to the observed Finder team counts. The Finder and
TeamGameLogs still differ for 364 of 654 team sides, so the candidate
withholds full-team turnovers and dependent requests. Individual player
turnovers remain supported on the corrected candidate.
[Read-only acquisition](https://github.com/Bet-Zero/nbatools/actions/runs/47578011184) ·
[Official originals](official-turnover-gamebooks.zip) ·
[Replay](replay_scorer_corrections.py) ·
[Correction receipt](player-turnover-corrections.json)

## Repeatable preparation

Run `tools.refresh_qualified_slice` against a clean restore of the exact
active generation, the retained core observation, its source ledger, and
the independently captured comparison archive. Use a new output directory
and generation name. If a reviewed late correction is needed, bind its
receipt to the exact retained original and mandatory receipt hash. The
existing publication preparer and manifest-reuse planner build the
same-base candidate and compute physical writes. The staging command
does not write remotely. A replay with expired official clocks fails
qualification even if the same originals remain available for auditing.

The existing protected candidate upload, hosted verification, activation
and separate-runner recovery remain the release path. Complete period
coverage and strict Live are separate requirements. Registered monitoring
should continue checking the production generation and record skipped
schedule opportunities explicitly.

The staged generation is `qualified-current-core-2026-v2-20261205`,
shared manifest `e7197ef1ff629a101af686b2d70618d1cf8f70c7a41de89823e01c1d739b4957`.
The stager reused 781 objects totaling 421,187,284 bytes across four immutable
origin generations. It plans 11 candidate writes totaling 3,740,169 bytes,
including the manifest, with zero pointer writes in the upload stage.
The 791 logical files contain 424,718,908 data bytes. A planned byte increment
does not replace the actual read-only account inventory before publication.
[Exact staged manifest and scope receipt](staging-receipt.json)

The authenticated production snapshot monitor passed after the December 3
activation. The December 5 review observed 43 passing scheduled checks,
264 failures and one cancellation since November 6 00:00 UTC, against the
policy's 360 scheduled opportunities per 30 days. Recent runs improved
while the scheduler still missed expected intervals. Keep this gap open
for sustained W8/W9 operation. The snapshot result and independent restore
support current fixed-cutoff delivery. The operational Live requirements
still need observed repeated refresh and recovery cycles under explicit
authority. [Production monitor](https://github.com/Bet-Zero/nbatools/actions/runs/47577118609)

The existing backup tools exported a 69,225,804-byte archive from the
candidate's exact shared manifest and restored all 791 files into a clean local
destination. The end-to-end rehearsal took 252 seconds and used no R2
credentials. The protected postactivation restore is a separate release
requirement. [Local recovery receipt](local-recovery.json)

The held official books also provide 24 team quarter and half rows and
237 listed player window rows across the two games. The quarter and half
scoring totals and displayed minute denominators reconcile to each final.
The partial scorer evidence admits zero canonical period rows.
[Scorer window receipt](scorer-period-witnesses.json)

Authenticated read-only preparation verified the production base before and
after composing the frozen package. Its storage listing projects
4,493,252,007 bytes including reserve against the 10,000,000,000-byte cap.
The still-open Raw QA case IDs exactly match the December 3 candidate.
“Who scored the most points last night?” now has a verified result for
December 4: Victor Wembanyama led with 40. The retained no-data expectation
predates that cutoff. The replay checks the official clock at and just past
expiry while holding all 327 then-due games. A future observed freshness cycle
still requires a new coherent source arrival.
[Authenticated preparation](https://github.com/Bet-Zero/nbatools/actions/runs/47579061693) ·
[Verification summary](read-only-qualification.json)
