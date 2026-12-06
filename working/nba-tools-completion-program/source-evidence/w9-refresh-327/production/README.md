# December 4 production verification and recovery

The owner-approved protected workflow activated
`qualified-current-core-2026-v2-20261205` with manifest
`e7197ef1ff629a101af686b2d70618d1cf8f70c7a41de89823e01c1d739b4957`.
One same-base conditional pointer write activated the candidate at
03:29:56 UTC. The independent read-only verifier checked all 791 files and
424,718,908 bytes, confirmed the December 3 rollback manifest and passed
all eight registered public answers. Health passed. Strict readiness returned
HTTP 503 with only `new_season_not_loaded`.
[Protected workflow](https://github.com/Bet-Zero/nbatools/actions/runs/47599250351) ·
[Durable publication receipt](https://github.com/Bet-Zero/nbatools/releases/tag/data-publication-47599250351) ·
[Reconciled identities and scope](verified-production.json)

The production browser returned the verified Atlanta points and Ty Jerome
turnovers. The Lakers first-quarter case shows its unavailable-statistics result
with no statistics table. All three results display their December 4 cutoff
and the appropriate coverage notices at 1280×900 and 390×844. The global badge
shows the complete-season endpoint's date. The separately reviewed badge change
labels that season while retaining the scoped cutoff.
[Browser receipt](browser/report.json) ·
[Team desktop](browser/case-1-1280.png) · [Team mobile](browser/case-1-390.png) ·
[Player desktop](browser/case-2-1280.png) · [Player mobile](browser/case-2-390.png) ·
[Period desktop](browser/case-6-1280.png) · [Period mobile](browser/case-6-390.png) ·
[Freshness label change](https://github.com/Bet-Zero/nbatools/pull/722)

The durable independent backup measured 69,225,804 bytes with archive SHA-256
`1f7a5e31ab7e5676ed257c6cc1ac4793cb83d6d5e634b15f8263ba2aa5deda3b`.
A separate runner downloaded that archive from the release, restored and
verified all 791 files without R2 credentials or writes, and exercised the
historical production loader. The production snapshot monitor passed all three
cases against the exact independently verified generation and again recorded
strict Live as failed.
[Durable backup](https://github.com/Bet-Zero/nbatools/releases/tag/cloud-backup-47599250351) ·
[Backup receipt](backup-receipt.json) · [Restore receipt](restore-receipt.json) ·
[Production monitor](https://github.com/Bet-Zero/nbatools/actions/runs/47604600884) ·
[Monitor receipt](monitor-receipt.json)

## Coverage still open

The deployed acceptance covers the eight registered answers, historical
compatibility and the explicit availability states above. It leaves the
broader Maxey–Embiid split outside the active package. Four retained Final
Boxes qualify that exact seven-game sample for a future reviewed generation.
The original literal-current-season question requires dated membership and
participation through its current boundary.
[Participation proof](https://github.com/Bet-Zero/nbatools/pull/719)

Independent follow-up reproduced inherited Finder rounding in exact team-minute
summaries and minute filters. The 356 affected team sides span 257 games.
Detroit on October 20 returns 239 against an exact 240-minute team total.
The held incumbent and alternate player totals and the native team-game clock
agree across all 654 sides. Record this as an open production accuracy defect
and carry the reviewed exact replacements into the next eligible immutable
package. Existing whole-game turnover restrictions, explicit cutoffs and the
original field coverage requirements apply.

The retained-period replay now uses the exact 327-final denominator. It records
26,634 missing player quarter/half keys and 2,448 missing team keys, across 204
games with no retained period rows. Both new games lack native period rows.
Native Advanced, exact overtime windows and player overtime population remain
separate requirements. Scorer and grouped Q1 witnesses retain their exact
scope. [Exact period coverage](period-coverage-327.json)

Routine operations still need measured successful source arrivals and sustained
monitoring coverage. The next alternate update returned 328 finals but retained
an NBA source clock that predates the new final's tipoff. Reject that clock
and keep the body as an observed failure. No grouped-stat bodies were requested.
[Routine prerequisites](routine-operation.md) ·
[Changed but incoherent source](alternate-identity-0337-qualification.json)
