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
