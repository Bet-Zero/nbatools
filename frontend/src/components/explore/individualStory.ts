import type { Outputs } from "./studyCard";
import type { StudyResult } from "../../api/study";
import { missedGames } from "../../lib/missedGames";
import { ratings, singleRating } from "../../lib/studies";
import { describeStep } from "../../lib/search";
import { amount, plural } from "../../lib/resultDisplay";
import { format } from "../../lib/studyDisplay";
import { individualRow, sampleStory } from "./studySample";
import type { StudyStory } from "./studyStory";

// Keep the detailed presentation for restricted samples or a value which
// could change. In particular, zero games and unavailable evidence differ.
export function individualStory(
  r: StudyResult,
  outputs?: Outputs,
): StudyStory | undefined {
  const row = individualRow(r);
  if (!row) return;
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
  return sampleStory(r, row, outputs);
}
