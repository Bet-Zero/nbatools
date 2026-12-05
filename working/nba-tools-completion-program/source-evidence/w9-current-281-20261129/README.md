# November 29 W9 source evidence

The held 2026–27 regular-season cutoff is November 29, 2026 at 09:09:49.954466 UTC. The last due final is on November 27. The schedule, Finder and PlayerGameLogs originals agree on 281 due finals, 562 team-game rows and 6,266 player-game rows. The official schedule has 1,228 normalized games. The archive is evidence for this cutoff. The repository's strict Live and publication gates still apply.

## Verify and replay

`current281-originals.zip` is 1,846,612 bytes. Its SHA-256 is `0ef43a75c63f17d0f36c753873da44bd39dc04f335efea990915aa88cf295a61`. Its manifest is `sources.json`, SHA-256 `e740ea15e7e01c9a73d3265b4c20a71b026cde47080ae3d4d07a928ee2d764dc`. The ZIP contains 197 distinct current source bodies (10,871,711 original bytes), 45 exact receipts and two historical processed comparison CSVs. Three Traditional V3 bodies are shared by the roles and availability packets. Their bytes occur once in the ZIP.

Run from the repo root with the locked dependencies already installed. Use a new local output directory. The code has no network path and checks the complete ZIP, byte sizes and hashes, Git blob/URL pins, exact receipt inventory and repo-relative references before admitting source bytes.

```sh
PYTHONPATH=.:src uv run --locked --offline python \
  working/nba-tools-completion-program/source-evidence/w9-current-281-20261129/replay.py \
  --sha256 0ef43a75c63f17d0f36c753873da44bd39dc04f335efea990915aa88cf295a61 \
  --output /tmp/nbatools-w9-current281
```

The clean replay used integration code `70ae96ec3c7fc531023930cc51881ca667668bef`, tree `5fdd0c295ea3a923acddd78ac519d2e8662b4d0c`, and `uv.lock` SHA-256 `9e37abdc3e4c0cf95670157638ff9e8d936470cd9376c3ca26c3005899b223f3`. It imports and rereads all 197 pinned sources through `SourceCache`, rebuilds the four core families from retained bodies, derives exact starter roles, normalizes three league summaries and 30 roster snapshots, and replays six availability game packets. It runs the existing native raw and processed validation and writes `replay-result.json` in the output directory. The clean source and pipeline run took 11.40 seconds after archive verification, with zero external requests and protected writes.

The portable `sources.json` also seeds a separate source cache using the existing `tools.readiness_refresh seed-mirror` command. Use the extracted `sources.json` as the manifest and the extracted `evidence` directory as its source root. Exact historical receipts keep their original acquisition filenames. The portable manifest maps each current source to its ZIP object and exact receipt. Prior role and period evidence, older availability originals and older roster custody use existing repo-relative ZIP references in the manifest.

## What replays

- **Core and starter roles.** The four core CSV hashes match the original native staging receipt. All 6,266 role keys and the five source-confirmed starters for each of 562 team sides match native validation. The previously qualified 123-game role CSV is preserved byte for byte before the new suffix. The archive carries the 155 newly acquired role bodies and three reused current-revision bodies.
- **Standings, Advanced and rosters.** The 30 standings and team Advanced records and 484 player Advanced records match their retained native CSV hashes. The source reports no literal snapshot timestamp. Exact GP/W/L agrees with the cutoff. Two reported minutes straddle source rounding boundaries, and independently verified rating or usage bases remain open. The 30 roster snapshots yield 529 rows. Seven played player-team identities lie outside those snapshots, and date-specific roster membership remains unknown.
- **Availability.** Six original game packets rebuild 212 exact listed rows. Three pairs are in this ZIP and three pairs are in the existing held repo archive. The retained earlier query receipt records the three provisional controls at this cutoff with source-backed dispositions. Philadelphia LeBron missed four, including two at home. The Lakers went 2–0 and scored 224 points in the two source-confirmed games without Luka. These source facts and the published readiness contract have separate gates.
- **Raw and processed validation.** Nine required raw families pass. The two period families still fail with 20,910 player and 1,896 team required keys missing under the native known-period window lattice. All five required processed families pass. Three processed CSV hashes match the earlier receipt exactly. For the other two, the older runtime used pandas 3.0.6 and NumPy 2.5.4. The locked runtime used pandas 3.1.1 and NumPy 2.5.5. The locked output hashes are recorded and checked exactly. Only the listed last-five and last-ten rolling fields differ from the preserved historical CSVs, with maximum absolute differences of 2.7e-14 for game features and 1e-14 for player-game features. The replay checks the historical bytes, affected fields, counts and measured differences.
- **Manual cycle controls and freshness.** The unchanged held-data rehearsal restored and compared 1,577 raw and processed paths in 3.30 seconds without preparing a candidate. The changed rehearsal used an earlier qualified W8 playoff payload as a control, and validated the reuse manifest in 105.86 seconds with zero production writes. The exact 281-game retained-core child replay produced the four matching files with the auxiliary stages controlled. These receipts establish local mechanics for retained inputs. Successive actual current acquisitions and publication cadence remain unverified. The frozen official schedule body had an original document time of November 28 at 08:00:25.025 UTC. The next due-game crossing for this frozen snapshot is November 29 at 22:00 UTC, when game `0022600297` becomes due. Capture time and the cutoff's complete records do not establish 24-hour source freshness.

## Resume the grouped period experiment

The exact proposal is `receipts/period/grouped-source-test.json` in the ZIP. It binds the existing independently qualified October 22 two-game Q1 oracle and full SDK request parameters. At the next appropriate manual acquisition window, qualify these two endpoint identities for the existing laptop transport. The current readiness collector's allowlist does not admit the grouped GameLogs endpoints. Test TeamGameLogs and PlayerGameLogs Q1 Base once each. Confirm both exact games, Q1 scores 18/35 and 24/27, 60 team-minutes per side, 34 exact positive player keys, and qualified counts. Only if those match, use the conditional PlayerGameLogs Advanced request once to test exact same-window clocks and explicit AST, REB, TOV and USG rate fields. Each request retains the existing 30-second and 2 MB limits. Stop on the first unexpected response, missing field or timeout. The earlier cloud filtered-endpoint timeout remains diagnosed. The existing mirror index has no period or half GameLogs original, and the held latest whole PlayerGameLogs body explicitly uses Period 0. Full quarters, halves, overtime, the unresolved period-rate work and actual Live freshness retain their current acceptance standards. [Existing period metadata](../rollover-2026-27/period-log-metadata.json) · [Data contracts](../../../../docs/reference/data_contracts.md)

The tracked-location replay report is in [verification.json](verification.json).

The [fixed grouped Q1 request](grouped-q1-request.json) carries the exact held
parameters and 4 team plus 45 listed player oracle rows. The existing standalone
collector checks each Base response before the next request. It only requests
Player Advanced after both Base checks pass. It retains failed bodies and never
retries them implicitly. The Advanced check establishes literal field presence
and clocks for diagnostic review. Rate semantics and other windows still need
source qualification.

The returned TeamGameLogs Base response covered all four sides, and 63 of 64
checked counts matched. Philadelphia's eight turnovers in Traditional equal
the turnovers charged to players. NBA play-by-play action 43 at 7:03 in Q1
charges a five-second violation to Philadelphia, taking its team-inclusive
turnovers to nine. The held Advanced response corroborates nine turnovers
over 27 possessions, with an assist-to-turnover ratio of 0.44. Retain the
source distinction when comparing counts. Leave the existing player-attributed
period values intact.
[Source and verification](grouped-q1-team-basis/verification.json)

The [exact continuation](grouped-q1-team-basis/player-followup-request.json)
holds the two unattempted PlayerGameLogs requests. It binds the qualified
team evidence and still requires the exact Player Base population, clocks and
counts before Player Advanced can run. The original collector stop and both
official originals are retained. This team's result supplies no missing
period rows.

The cloud proxy blocked Player Base before an HTTP response. Player Advanced
stayed unattempted. The [two-request acquisition package](grouped-q1-team-basis/player-followup-acquisition.zip)
uses the working acquisition-laptop launcher for this one source diagnostic.
The grouped team request is already resolved. [Cloud result](grouped-q1-team-basis/cloud-player-followup-result.json)

The [286-game core observation](current-core-286.json) used the new pinned
schedule, Finder and PlayerGameLogs originals. All 286 games due at the
24-hour cutoff had both team and player sides. The previous 562 team and 6,266
player keys retained their selected counts and clocks. The five new games
added ten team rows and 107 player rows. Three source bodies were fetched and
all three were reused when rerunning the check. The archive retains the core
bodies, cache ledger and the two whole-game source schema examples used for
the diagnostic. This is a bounded core acquisition and coverage observation.
It does not close native readiness or qualify a refresh publication.

Five additional pinned Traditional V3 originals cover the 107 new player keys.
The [role receipt and originals](current-286-additional-roles.zip) record five
explicit source starters per game side and matching final game and team scores.
This extends the retained role evidence to 286 games. It leaves the period,
aggregate freshness and publication gates open.

The [286-game auxiliary and beta delta](current-286-auxiliary-and-beta.zip)
reused 29 auxiliary originals and acquired the three changed league aggregates
and one changed roster. A second cache check needed no new requests. The 30
team Advanced and standings records agree with the new game counts and records.
The source supplies no literal snapshot timestamp. An original Summary lists
LeBron inactive for Philadelphia's added game at Houston. The retained cutoff
therefore supports five provisional misses, including two at home. The Lakers
have no added game in this cutoff. Native readiness and the deployed checks
remain separate gates.

The [286-game native verification](current-286-native-verification.json)
rebuilt all five processed families and passed nine required raw families.
The existing period validators still reject 21,552 missing player keys and
1,956 missing team keys. All three approved questions executed through the
isolated API with visible provisional status. It returned five Philadelphia
misses for LeBron, two at home, and a 2–0 Lakers record without Luka at 112
points per game. The setup and reader now apply the same explicit neutral-site
identity check. The held neutral game retains two participants and no assigned
home or away side.

## December 2 cloud batch and alternate archive

The existing SportsDataverse archive at `47a1aa0b1ec4b02ee01baf32e78314867b4a7379`
supplied 311 reported finals. The unchanged due-game policy identified 303
at the 4:28 p.m. Detroit check, all with the expected sides. The literal NBA
schedule source time was 3:00 a.m. Detroit time and the measured age was
13h28m. The core added three bodies totaling 7,648,869 bytes and repeated
with zero body requests. The eight newly reported finals, 0022600319 through
0022600326, used the standard period batch. Its 32 bodies totaled 2,343,073
bytes. All 32 quarters matched on score and clocks, with 587 positive player
clocks and 2,786 reconciled game-level player count cells. Repeat staging
made zero body requests. The diagnostic admitted zero canonical period rows.
The period receipt SHA-256 was
`d6df2078cd7f16f1360fbce0c5b604ad15abf1277d4aa810c09b55a3cc7884b5`.
These are acquisition and cache measurements. Production object growth,
retained history cost and continuous freshness still need evidence.
[Archive revision](https://github.com/sportsdataverse/hoopR-nba-stats-raw/tree/47a1aa0b1ec4b02ee01baf32e78314867b4a7379) ·
[Existing pipeline and prior replay](https://github.com/Bet-Zero/nbatools/pull/704)

The exact previous and current source versions also showed a late revision
for Orlando–Detroit `0022600306`. The new logs reduced Orlando's turnovers
from 20 to 19 and Desmond Bane's from three to two. Detroit's steals changed
from nine to eight and Javonte Green's from three to two. The independently
held Traditional box retained the earlier counts under Git blob
`6698317d32ce058340ebc4f13c1c96ebce1058c4`. Both core versions remain pinned
and the disagreement needs reconciliation before advancing release
qualification. The offline comparison retained 606 team and 6,729 player
keys, added 16 and 159, and removed none. [Comparison receipt](core-comparison-20261202.json)

Bill Mill's pinned publisher calls NBA Stats `ScheduleLeagueV2` with league
`00` and the requested season. It parses and serializes the official JSON to
`nba/raw/stats/2027/schedule.json.gz`. Compare source content and identities
with the incumbent archive. Serializer differences can change byte hashes.
The published CDN object is mutable, so retain the acquired compressed body,
decoded hash and literal NBA source timestamp. CDN Date, Age, ETag and
Last-Modified describe transport and publication. Actual freshness uses
NBA `meta.time`.
[Publisher code](https://github.com/llimllib/nba_data/blob/0fb0914fc27b31586dccb02f6e8a9081038ef796/pipeline/stats.py#L226-L292) ·
[Schedule format](https://github.com/llimllib/nba_data/blob/0fb0914fc27b31586dccb02f6e8a9081038ef796/docs/DATA_DICTIONARY.md#L589-L634)

Of 31 visible runs from December 1 at 7:05 p.m. through December 2 at
4:05 p.m. Detroit time, 13 passed both the NBA fetch and the upload steps
and 18 skipped the update job. Four logs directly recorded upload of the
exact raw schedule key, at 1:37, 2:37, 7:46 and 11:45 a.m. Detroit time on
December 2. Full runs are configured at 7:43 and 11:43 a.m. Detroit time
during standard time. The other dispatches can stop at a gate that checks
for recent missing games or events. These checks establish observed delivery
opportunities. Compare actual NBA timestamps across fetched versions,
including the existing mirror's stale window, before adopting this route.
[Workflow](https://github.com/llimllib/nba_data/blob/0fb0914fc27b31586dccb02f6e8a9081038ef796/.github/workflows/update.yml) ·
[1:37 upload](https://github.com/llimllib/nba_data/actions/runs/46825843476) ·
[2:37 upload](https://github.com/llimllib/nba_data/actions/runs/46833907537) ·
[7:46 upload](https://github.com/llimllib/nba_data/actions/runs/46883938250) ·
[11:45 upload](https://github.com/llimllib/nba_data/actions/runs/46928100021)

The alternate archive's per-game package contains PlayByPlay, whole-game
Traditional and optional Traditional period boxes. Its collector fetches
RangeType 2 windows only when the event stream leaves a period's starters
unresolved. That gives a useful cross-check for selected Base windows if
their scores, clocks and identities pass the existing validators. The
publisher's derived rotations retain a box-score disagreement flag. Its
published request inventory supplies no native Advanced period source or
systematic quarter, half and overtime coverage. Keep the required period
and Advanced checks in force.
[Period request construction](https://github.com/llimllib/nba_data/blob/0fb0914fc27b31586dccb02f6e8a9081038ef796/pipeline/rotations.py#L1098-L1127) ·
[Rotation data contract](https://github.com/llimllib/nba_data/blob/0fb0914fc27b31586dccb02f6e8a9081038ef796/docs/DATA_DICTIONARY.md#L354-L397)

The owner approved adding `basketball-data.billmill.org` to the running
Cloud instance for public read-only NBA qualification. After the settings
request was interrupted, the enforced Cloud policy still excluded the host.
The approved HTTPS connectivity check failed at CONNECT with HTTP 403 and
returned zero source bytes. After the rule is applied, fetch the exact raw
schedule with a bounded anonymous request, compare game IDs, timestamps,
sides, final scores and required due coverage to the held originals, and
recheck across a meaningful publication interval. Sample any Traditional
period wrappers against held exact windows. Adoption still needs those
direct checks.

## December 5 refresh and revision cohort

The incumbent archive at `19559587b2b2ff03414c8d1c50c42dab32816f00` covered
all 325 due finals with matching sides, 650 team rows and 7,182 player rows.
The NBA schedule was 22h04m old at the 1:04 a.m. Detroit check. Core staged
three originals totaling 7,796,386 bytes. This check preceded the incumbent's
known freshness gap. [Pinned archive](https://github.com/sportsdataverse/hoopR-nba-stats-raw/tree/19559587b2b2ff03414c8d1c50c42dab32816f00)

The cohort command selected 14 newly reported games and carried four revision
games across three sealed core observations. All 325 finals had the four
incumbent file types in the pinned inventory. The selected batch used 63
bounded body requests totaling 4,770,754 bytes and reused nine originals.
A clean replay reproduced the exact initial plan with no network use.
Warm replanning needed no bodies. With core included, this cycle consumed
12,567,140 response bytes, a transfer measure for W8 recurring operation.

The 18 selected games contained 72 regulation quarters. PlayByPlay and
Summary agreed on all period scores in 16 games. A comparison of Rotation
and PlayByPlay found 55 matching quarter clock vectors. Source checks
observed 1,256 positive rotation clocks and 6,258 whole-game player-count
cells. More cached files do not establish native period coverage. The
remaining discrepancies include event attribution, clocks and scorer
counts. The diagnostic admitted zero canonical period rows.

The reconciliation compared 22 changed whole-game fields across four games.
Orlando–Detroit remains open across the later logs. The three later revisions
include a Philadelphia steal reattribution with unchanged team totals. The
22 new values all lack joint corroboration from retained Traditional and
literal events. The receipt keeps the exact game, side, player, old
and new log values and hashes, and the supporting or conflicting source
values and action IDs. Advancing a game-level revision does not resolve
period-dependent rates. All 22 changes need correction evidence before
release qualification. [Field-level reconciliation](core-reconciliation-20261205.json)

The renewed one-host Cloud request returned `INVALID_ARGUMENT` because the
published configuration disallows the requested access. The owner's exact
authorization remains recorded. A configuration editor must add the host to
the published restricted allowlist and apply it to the running instance
before direct source qualification. Preserve the required freshness and
period gates.

Reproducible receipt SHA-256 values are `232a43ba4089e57da68421aa03db52a6f0046c14f37f5c6452ebaa8d120832cb` for the initial cohort
plan and `7803f8b8f9041e028dc56b38573126a4e936f3e74efd6d573ffc4826b25f0a7b` for the period observation.
