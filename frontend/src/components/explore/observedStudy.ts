import { meetsThreshold } from "./appearance";
import type { Facts } from "./answer";
import { shortDate, validDate } from "../../lib/displayDates";
import type { Game } from "../../api/search";
import type { StudyResult } from "../../api/study";
import { sameFields } from "../../api/sameFields";

// A known subject can have an incomplete set of appearances. For a
// fixed selection with a row-local GP range, every unresolved appearance
// must account for exactly one optional game. Sliding windows, membership
// questions, multiple subjects and linked evidence keep their own drills.
export function observedStudy(a: Facts) {
  const {
    source: r,
    scope: s,
    subject,
    rows: [x],
  } = a;
  if (
    !("view" in r) ||
    !x ||
    !("keys" in x.row) ||
    !x.id ||
    !a.namedSamples ||
    a.purpose !== "single" ||
    !a.whole ||
    r.complete !== false ||
    !r.membership_complete ||
    r.support ||
    r.drill != null ||
    r.group_count !== 1 ||
    x.drill !== 0 ||
    r.rows[0] !== x.row ||
    r.request.stages.length !== 1 ||
    !s ||
    !("kind" in s) ||
    s.name !== r.view ||
    s.by?.join() !== subject ||
    s.end_season ||
    s.compute?.length ||
    s.boundary ||
    s.opposed ||
    s.member ||
    s.window ||
    s.grid ||
    s.bands?.length ||
    s.subtotals?.length ||
    r.stages[0]?.complete !== false ||
    r.stages[0].groups !== 1 ||
    r.stages[0].keys.join() !== subject ||
    r.stages[0].rank_complete === false ||
    r.stages[0].name !== s.name ||
    r.stages[0].excluded.minimum_or_keys ||
    r.stages[0].excluded.calculated_filters ||
    r.additional_possible_groups ||
    r.possible_entrants?.length ||
    Object.values(r.unmatched ?? {}).some((rows) => rows.length) ||
    s.steps?.some(
      (t) =>
        !(
          "wl" in t ||
          "venue" in t ||
          ("stat" in t && (!t.owner || t.owner === "subject"))
        ),
    )
  )
    return;
  const { values, evidence: e } = x.row;
  const g = e.value_ranges.games;
  // An explicitly missing stat can leave every appearance known. A
  // missing game instead requires the verified lower bound of the GP
  // range. In both cases the drill must retain the original uncertainty.
  const total = g ? g[0] : x.games;
  if (
    typeof total !== "number" ||
    !Number.isSafeInteger(total) ||
    total < 1 ||
    e.outcomes?.length
  )
    return;
  if (g) {
    if (
      values.games !== null ||
      !e.uncertain_measures.includes("games") ||
      typeof g[1] !== "number" ||
      !Number.isSafeInteger(g[1]) ||
      g[1] - total !== a.coverage.excluded
    )
      return;
  } else if (
    a.coverage.excluded !== 0 ||
    !x.row.missing.length ||
    e.uncertain_measures.length ||
    !e.membership_complete ||
    !e.eligibility_complete ||
    values.games !== total
  )
    return;
  // The earliest *confirmed* game is the later possible start. A missing
  // record can extend that interval but cannot move the existing games.
  function date(key: "first_date" | "last_date") {
    const d = values[key],
      range = e.value_ranges[key];
    if (!range)
      return !e.uncertain_measures.includes(key) && validDate(d)
        ? d
        : undefined;
    if (
      d != null ||
      !e.uncertain_measures.includes(key) ||
      !validDate(range[0]) ||
      !validDate(range[1]) ||
      range[0] >= range[1]
    )
      return;
    return key === "first_date" ? range[1] : range[0];
  }
  const first = date("first_date"),
    last = date("last_date");
  if (
    !first ||
    !last ||
    last < first ||
    (s.start_date && first < s.start_date) ||
    (s.end_date && last > s.end_date) ||
    last > r.cutoff
  )
    return;
  const lower = (k: "wins" | "losses") => values[k] ?? e.value_ranges[k]?.[0];
  const wins = lower("wins"),
    losses = lower("losses");
  // If the sole optional game changes the earliest or latest date, its
  // date is known without attributing a team, game ID or opponent to it.
  const early = e.value_ranges.first_date?.[0],
    late = e.value_ranges.last_date?.[1];
  const when = early ?? late;
  const extra = (key: "wins" | "losses") => {
    const pair = e.value_ranges[key];
    return (
      pair &&
      typeof pair[0] === "number" &&
      pair[1] === pair[0] + 1 &&
      e.uncertain_measures.includes(key)
    );
  };
  const outside =
    a.coverage.excluded === 1 &&
    !(early && late) &&
    validDate(when) &&
    when <= r.cutoff &&
    (!s.start_date || when >= s.start_date) &&
    (!s.end_date || when <= s.end_date)
      ? "The " +
        shortDate(when) +
        (extra("wins") && !e.value_ranges.losses
          ? " win"
          : extra("losses") && !e.value_ranges.wins
            ? " loss"
            : " game") +
        " may also qualify."
      : undefined;
  return {
    outside,
    total,
    first,
    last,
    accepts: (p: StudyResult) =>
      p.complete === false &&
      p.rank_complete === r.rank_complete &&
      !p.withheld?.length &&
      !p.additional_possible_groups &&
      !p.possible_entrants?.length &&
      sameFields(p.unmatched, r.unmatched) &&
      sameFields(p.stages, r.stages) &&
      sameFields(p.columns, r.columns) &&
      sameFields(p.notes, r.notes),
    member: (game: Game) =>
      validDate(game.game_date) &&
      game.game_date >= first &&
      game.game_date <= last &&
      (game.wl === "W" || game.wl === "L") &&
      game.stats?.season === s.season &&
      (!s.team_ids?.length || s.team_ids.includes(game.team_id)) &&
      (!s.opponent_ids?.length ||
        s.opponent_ids.includes(game.opponent_team_id)) &&
      !s.steps?.some(
        (t) => "stat" in t && !meetsThreshold(game.stats?.[t.stat], t),
      ),
    agrees: (won: number, lost: number) =>
      (wins == null || wins === won) && (losses == null || losses === lost),
  };
}
