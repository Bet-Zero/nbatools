# NBA Tools completion program

## Resume checkpoint · 2026-12-12

### Now answers

- Core is merged. On the held December 4 generation, the Lakers went **20–23 with Maxi Kleber and 33–6 without him**. All 12 original groups were checked. Eleven passed, and participation passed **42 of 46** with zero wrong answers. The historical check covered all 49 written prompts and two structured checks. [Short appearances](https://github.com/Bet-Zero/nbatools/pull/842) · [Original questions](https://github.com/Bet-Zero/nbatools/pull/848) · [Exact read-only checks](https://github.com/Bet-Zero/nbatools/actions/runs/48953417509)
- The merged website shows Wemby's 3.7 blocks per game, Luka's 33.9 PPG versus Shai's 30.1, and Kobe's 81-point game up front. Six answers passed on a local production build at desktop and phone widths, including reopened links. [Website](https://github.com/Bet-Zero/nbatools/pull/843)
- DATA's manual trial reached 355 finals through December 10. An isolated switch and rollback agreed on a day off and an overdue final. Answers without optional reports, the backup, a credential-free restore of 765 files and the four-version retention dry run passed. [Kickoff](https://github.com/Bet-Zero/nbatools/actions/runs/48947914144) · [Freshness](https://github.com/Bet-Zero/nbatools/pull/845) · [Calendar dates](https://github.com/Bet-Zero/nbatools/pull/846) · [Retention](https://github.com/Bet-Zero/nbatools/pull/847) · [Monthly restore](https://github.com/Bet-Zero/nbatools/pull/850)

### Still wrong or missing

- Production still serves data through **December 4**. The last live scoreboard was **256 of 261**. Vercel rejected a new build at its daily cap, so the merged answers and layout still need live verification. Participation IDs **4, 5, 19 and 38** need a complete current slate and independent moving-season checks. Current ratings and rookie eligibility still need their protected data work. [Held deployment](https://vercel.com/zeros-projects-686e97fc/nbatools/AvV2CYfnGnt8rFzHaDDjuUSRAqN2) · [Acceptance list](core1-acceptance-map.json)
- Three staged short appearances need protected publication of the exact Traditional and Summary packets. They are Cam Christie `0022400596` (27 seconds), Draymond Green `0022100604` (7) and Kobe Bryant `0049600008` (45). Isolated source replay passed all three. [Historical qualification](https://github.com/Bet-Zero/nbatools/pull/844) · [Pinned archive source](https://github.com/sportsdataverse/hoopR-nba-stats-raw/tree/39448cada4a15d324a64f787062d0a17f399ee4a/nba_stats/json)

### Next

1. **December 13 after 08:00 UTC** is the earliest Vercel retry. Check protection settings and what the alias serves. Use the intentional production route for a green integrated revision if the deployment is still held. Check the Core answers and six website examples on the live desktop and phone layouts. [Deployment runbook](../../docs/operations/deployment.md)
2. DATA owns the read-only trial until handoff. First scheduled check is **December 12 at 14:17 UTC** with an 18:17 retry. **December 18 at 14:17 UTC** is the earliest seven-date review if every scheduled date passes. Take over after handoff. Check actual storage and seven run reports before bringing one recommendation. [Daily trial logs](https://github.com/Bet-Zero/nbatools/actions/workflows/daily-data-trial.yml) · [Trial design](routine-data-lane.md)
3. With scope approved, verify catch-up and the next real automatic slate, served version, cutoff, answers, monitor, backup and clean restore. On that integrated release, run full R2 Validation, inspect Raw QA and the filter sweep, and run the scoreboard, deployment smoke and live browser checks. Recheck all pending Core cases. Keep #726 and #462 parked. [Execution plan](NBA-Tools-Codex-Plan.md) · [Prior checkpoint](https://github.com/Bet-Zero/nbatools/blob/6b62b23cab0fc352df90042431df20369a248f0f/working/nba-tools-completion-program/README.md)

### Needed from you

Nothing now. After seven successful scheduled dates and DATA handoff, one decision covers the exact current-season writer scope, measured cost, rollback and retention or deletion. Historical publication stays on its protected path.
