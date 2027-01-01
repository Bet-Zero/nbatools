import type { Answer } from "./answer";
import { rankedRate } from "./studyRates";
import { meetings } from "./studyMeetings";
import type { Identity, Stage, StudyResult, StudyRow } from "../../api/study";
import type { StudyStory } from "./studyStory";
import { comparisonStory } from "./studyPair";

// Use the same leader proof as the study table. Never identify a winner
// from the visible sort order or presume a pinned row is still eligible.
export function studyFinding(
  r: StudyResult,
  s: Stage,
  leaders: StudyRow[],
  unsafe: boolean,
  overview?: Identity[],
  outputs?: Answer["outputs"],
): StudyStory | undefined {
  // A drill pages individual records. Its one aggregate row still describes
  // the whole selected sample, even on page two of the evidence.
  const selected =
    r.drill != null &&
    r.support &&
    !r.support.scope &&
    r.rows.length === 1 &&
    r.drill >= 0 &&
    r.drill < r.group_count
      ? r.rows[0]
      : undefined;
  if (
    s.name !== r.request.stages.at(-1)?.name ||
    (!selected && (r.drill != null || r.support || r.offset)) ||
    s.rank?.focus_id ||
    s.rank?.within?.length ||
    s.rank?.percentile ||
    s.rank?.weight ||
    r.withheld?.length
  )
    return;
  if (s.kind === "games" && s.rank) {
    const rate = rankedRate(r, s, leaders, unsafe, selected);
    if (rate) return rate;
  }
  const benchmark = s.kind === "match" && outputs?.pair;
  if (
    !benchmark &&
    (unsafe ||
      r.stages.some(
        (x) =>
          !x.complete || !x.membership_complete || x.rank_complete === false,
      ))
  )
    return;
  if (s.kind === "games" && s.opposed)
    return meetings(r, s, selected, overview);
  if (!r.rows.length || !r.group_count) return;
  if (selected) {
    const e = selected.evidence;
    if (
      s.rank &&
      (!r.rank_complete ||
        s.rank.order !== "desc" ||
        !selected.rank ||
        selected.rank !== e.verified_rank ||
        !e.position_complete ||
        selected.tied !== 1 ||
        e.verified_tied !== 1 ||
        !e.ties_complete)
    )
      return;
    if (s.kind === "match")
      return comparisonStory(r, selected, outputs, unsafe);
    return;
  }
  const row = s.rank
    ? leaders.length === 1 &&
      s.rank.order === "desc" &&
      leaders[0].tied === 1 &&
      leaders[0].evidence.verified_rank === 1 &&
      leaders[0].evidence.verified_tied === 1 &&
      r.rank_complete
      ? leaders[0]
      : undefined
    : r.group_count === 1 && r.rows.length === 1 && !r.has_more
      ? r.rows[0]
      : undefined;
  if (!row) return;
  if (s.kind === "match") return comparisonStory(r, row, outputs, unsafe);
}
