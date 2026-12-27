import type {
  Boundary,
  GameStage,
  StudyResult,
  StudyRow,
  Support,
} from "../../api/study";
import { shortDate } from "./gameScope";

function onSide(value: unknown, end: string, op: Boundary["op"]) {
  if (typeof value !== "string" || !/^\d{4}-\d\d-\d\d$/.test(value))
    return false;
  return op === "lt"
    ? value < end
    : op === "le"
      ? value <= end
      : op === "gt"
        ? value > end
        : value >= end;
}

// Only a complete, first crossing for the same individual admits a
// direct game log. Other studies retain their linked evidence and ranges.
export function crossingSample(
  r: StudyResult,
  run: GameStage,
  s: GameStage,
  row: StudyRow,
  date: string,
  mark: string,
) {
  const b = s.boundary;
  const id = row.keys.player,
    n = row.values.games;
  if (
    !b ||
    typeof id !== "number" ||
    !row.labels.player ||
    !r.complete ||
    !r.membership_complete ||
    r.additional_possible_groups ||
    r.rank_complete === false ||
    r.stages.length !== 3 ||
    r.stages.some(
      (x) => !x.complete || !x.membership_complete || x.rank_complete === false,
    ) ||
    r.rows.length !== 1 ||
    r.has_more ||
    r.offset ||
    !row.evidence.eligibility_complete ||
    row.missing?.length ||
    (s.end_season && s.end_season !== s.season) ||
    s.player_ids?.length !== 1 ||
    s.player_ids[0] !== id ||
    run.player_ids?.length !== 1 ||
    run.player_ids[0] !== id ||
    run.by?.join() !== "player" ||
    run.rank?.column !== "last_date" ||
    run.rank.order !== "asc" ||
    run.rank.within?.join() !== "player" ||
    run.rank.top !== 1 ||
    run.rank.weight ||
    run.rank.percentile ||
    run.window?.size ||
    (run.window?.clock && run.window.clock !== "appearance") ||
    typeof n !== "number" ||
    !Number.isSafeInteger(n) ||
    n <= 0 ||
    shortDate(date) === date ||
    !onSide(row.values.first_date, date, b.op) ||
    !onSide(row.values.last_date, date, b.op)
  )
    return;
  const inclusive = b.op === "ge" || b.op === "le";
  const when = shortDate(date);
  const phrase =
    b.op === "gt"
      ? "after reaching "
      : b.op === "lt"
        ? "before reaching "
        : b.op === "ge"
          ? "starting with the game when he reached "
          : "through the game when he reached ";
  return {
    stage: s,
    games: n,
    crossing: {
      phrase: phrase + mark + " on " + when,
      detail: when + " game " + (inclusive ? "included" : "excluded"),
    },
  };
}

// A linked appearance is not interchangeable with its parent milestone.
// Match the player's own boundary and enforce the original strictness.
export function matchesBoundary(s: GameStage, row: StudyRow, entry: Support) {
  const b = s.boundary;
  if (!b) return true;
  const date = row.context?.boundary_date;
  const links = entry.links?.filter((x) => x.stage === b.stage);
  if (
    typeof date !== "string" ||
    links?.length !== 1 ||
    !onSide(entry.game?.game_date, date, b.op)
  )
    return false;
  const point = links[0].row;
  return (
    point.keys.player === row.keys.player &&
    point.values[b.column] === date &&
    point.evidence?.eligibility_complete &&
    point.evidence.membership_complete &&
    !point.evidence.uncertain_measures.includes(b.column) &&
    !point.missing?.includes(b.column)
  );
}
