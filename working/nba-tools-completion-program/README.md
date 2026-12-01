# NBA Tools completion program

## Resume checkpoint

**Integration lead Codex.** Start from current `main`
and use this checkpoint as the active queue. Consult the original scope and
standing authority before changing either. [AGENTS.md](../../AGENTS.md) ·
[Adopted execution plan](execution-plan.md) ·
[Original acceptance ledger](core1-acceptance-map.json) · [Prior checkpoint](https://github.com/Bet-Zero/nbatools/blob/78aa975513f7fbe7a1bc3a85a647fd86efee85a2/working/nba-tools-completion-program/README.md)

**Verified production.** The packed Lakers–Rockets playoff snapshot
`availability-lal-hou-playoffs-2025-v1-20261128`, manifest
`7c2fd2984a3a16418f4dccd1a65df405dd5aadb486e06847b1eadf7ee587f815`,
is active. The upload used nine writes totaling 3,059,769 bytes and reused 745
objects. Activation used one conditional pointer write and zero snapshot writes.
All seven deployed answers passed, including Boston and the original Lakers
query. The 67,136,615-byte backup and separate credential-free restore verified
753 files and reran validation of the 868 packed originals and receipts. The
snapshot monitor passed for the exact generation after one policy health-latency
retry. An earlier probe stopped at release resolution while restore was still
running and made no production requests. Strict Live readiness reported the
sole well-formed blocker `new_season_not_loaded`.
[Upload](https://github.com/Bet-Zero/nbatools/releases/tag/data-publication-46245855303) ·
[Activation](https://github.com/Bet-Zero/nbatools/releases/tag/data-publication-46252410847) ·
[Backup and restore](https://github.com/Bet-Zero/nbatools/releases/tag/cloud-backup-46252410847) ·
[Monitor](https://github.com/Bet-Zero/nbatools/actions/runs/46321264251) ·
[Earlier monitor](https://github.com/Bet-Zero/nbatools/actions/runs/46320751038)

Boston is the verified rollback generation,
`availability-bos-team-2025-v1-20261128` at
`e075b2b7969ed2e068952f2c307b0b39f015b7fc2118e9fb002afc5d2f5a343b`.
Its independent restore verified 1,583 files. Preserve both older Lakers and
Cleveland recoveries as well.
[Boston](https://github.com/Bet-Zero/nbatools/releases/tag/cloud-backup-46143883973) ·
[Lakers](https://github.com/Bet-Zero/nbatools/releases/tag/cloud-backup-46126604835) ·
[Cleveland](https://github.com/Bet-Zero/nbatools/releases/tag/cloud-backup-45763092143)

**Plan status.** W0, W1, W2, W3A–C, W4A–B, W5 and W6A are complete
within the recorded Section 6 scope. The snapshot release passed all 1,907
numerical, 621 Raw QA and 521 filter comparisons. Keep the exact hosted
deadline, disk, memory and concurrency boundaries, the eight-hour snapshot
recovery policy and strict Live separation. W6B applies before moving any
retained path. The W7 participation representation and initial Lakers and
Boston slices are delivered. Apply W7 semantics at the next relevant
extension. Retention/deletion, reserved required-check settings, and wider
traffic/admission/abuse validation retain their triggers in Section 6.
[Stabilization evidence](stabilization-evidence-20261127.md) ·
[Historical bridge transition](w6a-transition.md) ·
[Return points](execution-plan.md#remaining-work-has-explicit-return-points)

**W8 now has two verified shared-object releases.** Boston reused 1,541
objects and wrote 43. The packed Lakers–Rockets release reused 745 and wrote
nine. Both passed independent production checks and clean recovery.

**W8 Golden State–Phoenix.** [PR 689](https://github.com/Bet-Zero/nbatools/pull/689)
merged at `12e60b49` and post-merge CI passed. The grouped stage qualifies all
164 requested sides. The packed `availability-gsw-phx-team-2025-v1-20261130`
candidate with manifest
`eabe82506ed6aec0eabd349ca4a358f9ff388129571164b941f5f980ed296a7d`
reuses 749 objects and plans seven PUTs totaling 5,300,190 bytes. The 68.6 MB
local backup restored all 755 files and verified the last-good rollback target.
Independent source and query checks passed. The targeted R2 run passed one
required test with zero skips. Registered read-only validation also passed at
`12e60b49`. It rechecked the active base and projected 4,485,386,865 bytes
against the existing 10 GB cap, with zero production writes.
[Candidate evidence](source-evidence/k08-structured/research/archive-2026-byte-index/golden-state-phoenix/README.md) ·
[Targeted R2](https://github.com/Bet-Zero/nbatools/actions/runs/46360964985) ·
[Registered validate](https://github.com/Bet-Zero/nbatools/actions/runs/46362511950)

**W8 next.** The protected candidate upload and its separate read-only
verification passed at `e452a2c9`. The independently rehashed durable receipt
is asset 816875220 with SHA-256
`729fcfa56f7117c0904b125ce8c0329ae28076b019faa598ca9e4ad2fbd23412`.
It binds 755 complete files, 749 reused, and the approved seven-object
write set of 5,300,190 bytes. The verifier confirmed the active pointer stayed
on the exact Lakers–Rockets base with zero pointer PUTs.
The protected preview `dpl_5E1PqzWZpVnUarF1j5P4zrbdCX1y` on pin
`c536bc6e` passed the cold query, six qualification follow-ups, and the
Lakers compatibility check. The first invocation took 5.2633 seconds end to
end and completed one appearance-data load with empty disk and frame caches.
The first link was revoked after the original page check stopped before any
query. The approved replacement link was revoked immediately after all eight
checks. Read-only activation preparation on exact main `07843399` passed.
It reverified the Lakers–Rockets base, all 755 candidate files and the
68,569,454-byte compressed backup with zero R2 writes. The protected writer in
[run 46638975958](https://github.com/Bet-Zero/nbatools/actions/runs/46638975958)
awaits owner approval for one conditional active-pointer PUT and zero snapshot
PUTs. Keep `main` at the prepared SHA until the writer finishes. The exact
[approval tuple](source-evidence/k08-structured/research/archive-2026-byte-index/golden-state-phoenix/activation-prepared-46638975958.json)
was independently rehashed from the read-only job log. Independent production
verification and clean restore follow approved activation. Group
future league scopes by overlapping games and resolve venue or occupied-side
gaps before collection. The indexed league model remains prospective. Finish
measuring recurring cadence, storage, retention and operator effort before
routine Live publication.
[Verified upload](https://github.com/Bet-Zero/nbatools/releases/tag/data-publication-46366248661) ·
[Hosted qualification](source-evidence/k08-structured/research/archive-2026-byte-index/golden-state-phoenix/hosted-qualification.json) ·
[Isolated preview branch](https://github.com/Bet-Zero/nbatools/pull/697)

**W9 scope.** The authorized first qualification scope is Philadelphia
missed-game counts and Lakers participation records. Cached source and immutable
preparation mechanics are integrated. The retained 281-game result is the prior
proved cutoff. [W9 integration](https://github.com/Bet-Zero/nbatools/pull/685) ·
[Source proof and clean replay](source-evidence/w9-current-281-20261129/README.md)

**W9 next.** [PR 690](https://github.com/Bet-Zero/nbatools/pull/690) binds the
reviewed [grouped Q1 laptop package](source-evidence/w9-current-281-20261129/grouped-q1-acquisition.zip).
The laptop returned the first TeamGameLogs Base body. Its sole count
difference was Philadelphia Q1 turnovers. The official play-by-play records
eight player turnovers and a team-only five-second violation at 7:03.
Grouped TeamGameLogs and held Advanced use the inclusive nine. The existing
player-attributed period value remains eight. The independently checked
continuation in [PR 695](https://github.com/Bet-Zero/nbatools/pull/695)
skips Team Base and keeps Player Advanced conditional on exact Player Base.
The bounded cloud attempt failed at the proxy with zero response bytes.
The [verified two-request laptop package](https://raw.githubusercontent.com/Bet-Zero/nbatools/5602ed87e9b328a1d58192ff2728d09379981193/working/nba-tools-completion-program/source-evidence/w9-current-281-20261129/grouped-q1-team-basis/player-followup-acquisition.zip)
is the remaining one-time source diagnosis.
The 286-game refresh acquired 13 changed originals (7,756,503 response bytes)
and reused 29 auxiliary bodies. Nine required raw and all five processed
families passed. Both period families still need coverage for 163 games, with
21,552 player keys and 1,956 team keys missing. The isolated API verified five
LeBron misses, two at home, and a 2–0 Lakers record without Luka at 112 points
per game. [Reviewed provisional API proof](https://github.com/Bet-Zero/nbatools/pull/691)
is held during the W8 release gates. The public readiness endpoint remains on
the historical generation.
Qualify the returned probe when available. It is a one-time source diagnosis.
The [cloud discovery PR](https://github.com/Bet-Zero/nbatools/pull/693) pins Git metadata and computes deltas without
manually assembling the mirror inventory. It reused 199 retained originals
for the 286 due finals. One newly staged 25,500-byte role original matched ten
accepted starters and the repeat fetched zero bodies. The initial all-source
plan also exposed 123 role originals without comparable cache custody and
correctly refused to stage them together. Core planning can proceed on its own.
The independent checker approved head `81ee3cfe` with 86 focused tests.
The [bounded range PR](https://github.com/Bet-Zero/nbatools/pull/696) rehearsed
the prior season's 12,173,517-byte player log on the full two-range
path. The cloud reassembled the pinned Git blob and read all 26,651 rows
within the existing request and byte budgets. Independent review passed on
`8544681e` with 88 focused tests. These rehearsals leave native
period qualification and actual Live refresh cadence open.

The later [one-command cloud cycle](https://github.com/Bet-Zero/nbatools/pull/698)
verified 296 due finals, both official sides, and 208 added player/starter
rows. It read 19 changed originals totaling 7,942,993 bytes across the core,
auxiliary and role stages. Repeat body requests were zero. The schedule
source was 26.2 hours old, outside the 24-hour target, despite complete due
coverage. The checker approved exact `94c8165a` after checking scheduled
sides, scores, sources and coverage. Verified file contents remain pinned
independently of future mirror revisions.
The [cloud period proof](https://github.com/Bet-Zero/nbatools/pull/702)
reproduced all four Lakers–Memphis period scores and 76 player-quarter clocks
from the public archive. The official rotation corroborated one play-by-play
credit conflict. The pinned index supplied all four prerequisite file types
for 295 of 296 due games, and no complete canonical period rows were accepted.
The newest sampled schedule original was about five hours old when the archive
committed it. It was 26 hours 43 minutes old at the later check. Continue
qualifying a cloud source for current cadence and Advanced period fields.
Complete source trust and full native validation, then measure
successive real manual refreshes with duplicates, reordering, late corrections,
partial failure/retry, unchanged reuse and stale detection. Preserve measured
request quotas, exact source trust, conflict checks and atomic rollback. Bind each cycle
to source as-of, immutable publication, recovery and applicable W8 economics.
Require deployed positive beta results and strict readiness/freshness with
the 24-hour recovery point and eight-hour strict Live recovery objective. The old
offline and controlled rehearsals remain useful inputs, and the exact cutoff
is historical. Do not enable unattended refresh or publication without
separate authority after cadence is proven.

**Original ledger and decisions.** K08 remains 17 PASS / 25 MISSING DATA /
4 LIVE. Requirement #33 still returns Lakers 53–29 over 82 selected-team
games. Live #5 still needs deployed acceptance. #4, #19 and #38 still require
complete dated club evidence. Official releases now anchor Davis's trades from
Los Angeles to Dallas on February 2, 2025 and from Dallas to Washington on
February 5, 2026. Verify transaction coverage through the relevant game dates
before using these anchors to resolve a game-day state.
[Dallas release](https://www.nba.com/mavs/mavs-get-ad) ·
[Washington release](https://www.nba.com/wizards/news/wizards-acquire-10-time-all-star-anthony-davis)
Use a concrete owner laptop handoff only if the reviewed
collector needs the existing laptop transport. Carry forward the remaining product and data-quality
requirements at their documented triggers. Agent 2, DQ-005, and further K12
cold-start work stay parked. The two-request W9 follow-up capture is pending.
The next owner decision is the exact W8 activation in the waiting protected run.
Substantial bulk backfills, cost
or protected-setting changes, retention deletion, and unattended operation
remain reserved.
[Original acceptance](acceptance-baseline-pr582.md) ·
[Dated coverage](data-quality/DQ-006.json) ·
[Carry-forward](checkpoint-history-20261112.md)
