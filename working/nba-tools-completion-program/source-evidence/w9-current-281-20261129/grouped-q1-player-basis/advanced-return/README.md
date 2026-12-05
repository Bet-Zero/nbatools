# Returned Player Advanced capture

The owner returned one HTTP 200 for the exact bundled Player Advanced Q1
request. The ZIP and body are retained, including the collector's stopped
state and the unchanged 0.01-second exact clock check. The body contains 34
positive player rows for games `0022600006` and `0022600007`.

The transport's numeric `MIN` is a one-decimal display. Twenty-two rows differ
from exact play-by-play clocks by one to three seconds when that display is
read as exact minutes. All 34 `MIN_SEC` displays match the accepted Player Base
rows, and exact play-by-play supplies all 34 clocks, including the two
previously reconciled subsecond substitutions. All 68 FGM and FGA cells
also match Player Base. The receipt preserves the collector's clock failure
and applies the unchanged tolerance to the exact clock evidence.

Play-by-play and Traditional data independently reproduce all 136 native
rate cells across the four tested fields at source precision. Grouped
`TM_TOV_PCT` is expressed in percentage points. The retained isolated
BoxScoreAdvanced response agrees across 14 shared fields per player. This
qualifies the narrow statistical comparison for two first quarters. The
scope supplies no canonical period rows, league-wide coverage, later
quarters or halves, or proof of scheduled 24-hour freshness.

Replay from this repository checkout with its installed NBA Tools
dependencies:

```sh
python "<this-directory>/replay_player_advanced_q1.py" . "<this-directory>/collection.zip"
```

[Returned ZIP](collection.zip) · [Reconciliation](player-advanced-q1-reconciliation.json) ·
[Replay](replay_player_advanced_q1.py)

## Accepted clock representation

The exact, previously reviewed one-job Player Advanced diagnostic now
validates both representations against the pinned independent exposure.
It checks numeric `MIN` as nearest tenth of a minute with midpoint ties
rounded up. It checks `MIN_SEC` as the corresponding nearest-second
`M:SS` display, including both subsecond witnesses. The returned sample
does not exercise a half-second tie. A wrong value in either display
fails even when it falls within three seconds of the exact clock. Other
collector paths keep the original 0.01-second check. The original stopped
receipt and the published statistical qualifications remain intact.
