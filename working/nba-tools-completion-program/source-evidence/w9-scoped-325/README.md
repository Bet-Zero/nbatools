# W9 fixed-cutoff current-season candidate

The owner approved delivery sequencing by qualified dataset. This candidate
stages the `2026-27` regular-season games, schedule, team and player whole-game
statistics, validated aggregations and exact-game participation. The 325 games
and 650 team sides are tied to the official completed schedule through December
3. The source timestamp is December 4 at 03:00:29 EST. The independent recheck
at December 5 at 03:15:21 EST placed that timestamp outside the 24-hour Live
limit. Both archives still matched all 325 due finals. The alternate version
still had a Final whose tipoff was later than the NBA schedule document time.
[Expiry observation](expiry-20261205T081521Z.json) ·
[Alternate archive qualification](../w9-current-281-20261129/alternate-archive-20261205/README.md)

The `0022600328` Summary V3 body supplies Philadelphia's exact-game inactive
record for LeBron James. The paired Traditional V3 body supplies the existing
importer's clock/count input. The retained receipt binds both originals. The
candidate independently qualifies all six Philadelphia misses, including three
home games, and both Lakers nonappearances for Luka Dončić. A league-wide
missed-games total still needs qualified dated club membership. The full
period and Advanced contracts stay open. [Native source receipt](source-receipt.json)

The separate Advanced comparison aligns all 7,182 player keys and 650 team
keys in the alternate native game logs with the qualified cutoff. Team minutes
match exactly. Player minutes disagree at the source precision on 6,361 rows
and every difference is at most three seconds. Player `TM_TOV_PCT` exceeds
one in 4,543 rows, while team `TM_TOV_PCT` stays between 0.040 and 0.281. The
rate units, statistical basis and season denominators still need independent
qualification. The audit admits zero Advanced records and covers whole games.
[Advanced audit](whole-game-advanced-audit.json) ·
[Replay](whole-game-advanced-audit.py)

Requests for the named season or `this season` use this data only when the
resolved query's dependencies are qualified. Each scoped result exposes the
cutoff and carries `live: false` and `full_season: false`. Windows beyond the
coverage date and unsupported datasets return an explicit unavailable result.
The candidate keeps the existing canonical data and the strict Live readiness
contract intact. The engine uses the same filter and exact-game evidence paths
for natural and structured queries.

The local candidate replay reused all 755 historical objects and added 36.
The standalone manifest is `709c018da117d56db97f4379600de7340f9bc599dba7d925949e3fefe80fbfeb`.
The proposed shared manifest is `c09e95955099e3084c9fb46c9420d9a82304011824af542a77a065ece12a058c`.
That proposal needs 37 candidate PUTs totaling 4,124,976 bytes and zero active
pointer PUTs. The hosted read-only preparation must independently confirm the
active base, hashes, inventory and storage. The same preparation tool can
replace this namespace in a new immutable generation with an advancing cutoff
or a reviewed correction. Existing readers retain their previous manifest.
[Immutable overlay](overlay/package.json) ·
[Replay](replay.py)

Use the existing isolated publication process with separate protected decisions
for candidate upload and activation. Before activation, run deployed cold and
semantic acceptance with exact manifest pinning, the release Raw QA replay and
filter sweep, and desktop/mobile checks. Preserve approved recovery and
independent restore evidence. Keep full Live qualification and unattended
operation open while source freshness and coverage are unresolved.
[Publication process](../../../../docs/operations/deployment.md#isolated-candidate-upload-and-hosted-qualification)
