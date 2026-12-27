import type { StudyResult, StudyRow } from "../../api/study";
import { missedGames } from "../../lib/missedGames";
import { ratings, singleRating } from "../../lib/studies";
import { describeStep } from "../../lib/search";
import { amount, plural } from "../../lib/resultDisplay";
import { format } from "../../lib/studyDisplay";
import { floorLabels } from "../../lib/statLines";
import { dateSpan, sampleParts } from "./gameScope";
import { shootingRank } from "../../lib/shooting";
import { labels, sampleCount } from "./split";
import { focusPool } from "./studyContext";
import { sampleStory } from "./studySample";
import type { StudyStory } from "./studyStory";

// Keep the detailed presentation for restricted samples or a value which
// could change. In particular, zero games and unavailable evidence differ.
export function individualStory(r: StudyResult): StudyStory | undefined {
  if (
    !r.complete ||
    !r.membership_complete ||
    r.rank_complete === false ||
    r.group_count !== 1 ||
    r.rows.length !== 1 ||
    (!r.support && (r.offset || r.has_more))
  )
    return;
  const [row] = r.rows;
  const e = row.evidence;
  if (
    !e.eligibility_complete ||
    !e.membership_complete ||
    e.uncertain_measures.length ||
    row.missing.length ||
    row.context.empty
  )
    return;
  const rating = singleRating(r.request);
  if (
    rating &&
    rating.player_ids?.length === 1 &&
    !rating.end_season &&
    row.keys.player === rating.player_ids[0] &&
    row.labels.player
  ) {
    const [key] = rating.measures;
    const score = row.values[key],
      games = row.context.games_played;
    if (
      typeof score !== "number" ||
      typeof games !== "number" ||
      !r.columns[key]
    )
      return;
    const value = score.toFixed(r.columns[key].precision);
    const phrase =
      key === "off_rating"
        ? "Points scored"
        : key === "def_rating"
          ? "Points allowed"
          : "Point differential";
    return {
      identity: row,
      displayName: String(row.labels.player),
      heading: ratings[key],
      value: (key === "net_rating" && score > 0 ? "+" : "") + value,
      unit: "PTS/100",
      sample: plural(games, "game"),
      sentence:
        phrase +
        " per 100 team possessions with " +
        row.labels.player +
        " on the floor.",
    };
  }
  const a = missedGames(r.request);
  if (a) {
    const { source } = a;
    if (
      source.game_ids ||
      source.team_ids ||
      source.opponent_ids ||
      source.start_date ||
      source.end_date ||
      r.stages.some((s) => !s.complete || !s.membership_complete)
    )
      return;
    const n = row.values[a.eligible],
      missed = row.values[a.missed],
      played = row.values[a.played],
      rate = row.values[a.rate];
    if (
      typeof n !== "number" ||
      n <= 0 ||
      typeof missed !== "number" ||
      typeof played !== "number" ||
      typeof rate !== "number" ||
      !r.columns[a.rate]
    )
      return;
    return {
      heading: "Games missed",
      player: a.player,
      value: format(rate, r.columns[a.rate].unit, r.columns[a.rate].precision),
      unit: "",
      sample: amount(missed) + " missed · " + amount(played) + " played",
      sentence:
        amount(missed) +
        " of " +
        plural(n, "game") +
        " missed. Only appearances and verified rostered absences count.",
      conditions: a.filters.map((f) => describeStep(f)).join(" · "),
    };
  }
  return sampleStory(r, row) ?? focusStory(r, row);
}

function focusStory(r: StudyResult, row: StudyRow): StudyStory | undefined {
  const e = row.evidence;
  const [s] = r.request.stages;
  if (
    r.request.stages.length !== 1 ||
    s.kind !== "games" ||
    !s.rank?.focus_id ||
    s.rank.within?.length ||
    s.rank.percentile ||
    s.rank.weight ||
    s.rank.top ||
    r.additional_possible_groups ||
    !r.rank_complete ||
    !e.ties_complete ||
    !e.position_complete ||
    row.rank == null ||
    row.rank < 1 ||
    row.rank !== e.verified_rank ||
    !row.tied ||
    row.tied !== e.verified_tied ||
    r.stages.some(
      (m) => !m.complete || !m.membership_complete || m.rank_complete === false,
    ) ||
    s.player_ids?.length ||
    s.team_ids?.length ||
    s.grid ||
    s.subtotals?.length ||
    s.by?.join() !== (s.subject ?? "player") ||
    s.end_season ||
    s.having?.length ||
    s.compute?.length ||
    s.period ||
    s.window ||
    s.steps?.some((step) => "player_id" in step || "ids" in step) ||
    s.member ||
    s.boundary ||
    s.bands?.length ||
    s.shots ||
    s.opposed ||
    s.game_ids ||
    s.opponent_ids ||
    s.start_date ||
    s.end_date ||
    (s.basis && s.basis !== "game") ||
    s.measures.length !== 1 ||
    s.measures[0] !== s.rank.column ||
    !/^(?:(?:total|avg)_(?:pts|reb|ast|blk|stl|fg3m|opp_pts|tov|minutes|oreb|dreb|fgm|fga|ftm|fta|fg3a)|(?:fg|fg3|ft|ts|efg)_pct)$/.test(
      s.rank.column,
    )
  )
    return;
  const key = s.subject ?? "player";
  if (
    row.keys[key] !== s.rank.focus_id ||
    !row.labels[key] ||
    s.minimums?.some((m) => m.by.join() !== key || !floorLabels[m.stat])
  )
    return;
  const field = s.rank.column,
    col = r.columns[field],
    total = row.values[field],
    games = row.values.games;
  const scope = sampleParts(s.steps ?? [], {});
  if (
    !col ||
    typeof total !== "number" ||
    !Number.isFinite(total) ||
    typeof games !== "number" ||
    !Number.isSafeInteger(games) ||
    games < 1 ||
    !scope
  )
    return;
  const shooting = shootingRank(r);
  const { first_date: a, last_date: b } = row.values;
  const pool = focusPool(r, s);
  const average = field.startsWith("avg_");
  const unit =
    field === "total_fg3m"
      ? "3PM"
      : ((average ? labels[field.slice(4)] : labels[field]) ?? col.unit);
  const value = format(total, col.unit, col.precision);
  const quantity = shooting ? value : [value, unit].join(" ");
  const sampleLabel = [sampleCount(games, scope.noun), scope.suffix]
    .filter(Boolean)
    .join(" ");
  const conditions = [
    s.minimums?.length
      ? "Minimum " +
        s.minimums
          .map(
            (m) =>
              amount(m.minimum) +
              (m.stat === "games" ? " " : " total ") +
              floorLabels[m.stat],
          )
          .join(" and ")
      : average && key === "player"
        ? "No minimum games set"
        : undefined,
    s.rank.order === "asc" && "Lowest first",
    row.tied > 1 && plural(row.tied, key) + " tied for this rank",
  ]
    .filter(Boolean)
    .join(" · ");
  return {
    heading: (field.startsWith("total_") ? "Total " + unit : unit) + " rank",
    identity: row,
    value: (row.tied > 1 ? "T-" : "#") + row.rank,
    unit: pool ? "of " + pool : "",
    sample: quantity + " · " + sampleLabel,
    conditions,
    sentence:
      (pool ? pool + " ranked" : "All qualifying " + key + "s ranked") +
      ", " +
      (s.rank.order === "desc" ? "highest" : "lowest") +
      " first.",
    gameSample: {
      stage: s,
      games,
      dates:
        typeof a === "string" && typeof b === "string"
          ? dateSpan(a, b)
          : undefined,
      attempts: shooting?.inputs(row).basis,
      position: { value, unit },
    },
  };
}
