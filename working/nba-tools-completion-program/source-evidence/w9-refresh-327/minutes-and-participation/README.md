# Exact team minutes and Maxey–Embiid correction

The December 4 production snapshot inherits rounded team totals in the NBA
LeagueGameFinder representation. An exact team-minute summary or threshold can
therefore use a rounded total. Detroit's October 20 game returned 239 rather
than 240 minutes and was omitted at the 240-minute threshold. This affects
356 game sides across 257 games. Independent replay re-opened the immutable
December 4 manifest and all three retained native witnesses. The incumbent
and alternate player totals and the alternate native team game clocks agree
on the exact totals of all 654 sides. Each side's elapsed time agrees with
its opponent. The reconciliation retains every old value and proposed change.
[Exact clock reconciliation](team-minutes-reconciliation-327.json) ·
[Independent replay](reconcile_team_minutes_327.py) ·
[Runtime controls](runtime-controls.json)

Both retained schedules label Phoenix–Golden State `0022600111` as overtime.
The independent clocks and official quarter counts establish 48 minutes and a
non-tied fourth-quarter terminal score, 131–122. The separate status-text
exception is retained in the receipt. This packet replaces the two affected
minute values and preserves the original schedule source bytes. Exact native
quarter, half and overtime acceptance remain separate. The 14 genuine overtime
games agree across the three whole-game clocks.

The combined packet applies the independently reproduced Maxey–Embiid importer
and exact team-minute cells to the active v2 base. The team statistics CSV has
only the 356 reviewed minute changes and the existing derived datasets
reproduced byte for byte. It verifies Detroit's exact value, the 240-minute
filter, the seven-game Maxey split, the current Atlanta result and the prior
Lakers record. The official clock and December 4 cutoff are preserved. Team
turnover counts, period statistics and Advanced rates retain their existing
qualification limits. The ZIP is identical to the local replay. The registered
candidate identity is separate from the scratch generation.
[Original participation proof](../embiid-followup/README.md) ·
[Local combined proof](local-combined-proof.json) ·
[Candidate packet](packet/package.json)

The existing read-only R2 workflow passed one executed numerical selector,
with zero skips. It authenticated the exact active v2 base before and after
verification. The 805-file candidate reuses 787 objects and proposes 19
candidate PUTs totaling 658,790 bytes, including its manifest. The bucket
projection is 4,493,910,794 bytes after reserve against the 10 GB limit.
[Authenticated validation](authenticated-validation.json) ·
[Read-only workflow](https://github.com/Bet-Zero/nbatools/actions/runs/47605503642)
