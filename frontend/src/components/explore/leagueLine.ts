import { metricLabels, type GameResult } from "../../api/search";
import {
  amount,
  displayUnit,
  plural,
  valueText,
} from "../../lib/resultDisplay";
import { seasonSpan } from "../../lib/search";
import { dateSpan, sampleParts, shootingPhrase } from "./gameScope";
import { shot } from "./linePhrase";

// A pooled result can cover many appearances in the same final. A player's
// average gives each appearance equal weight. A shot rate pools attempts.
export function leagueLine(r: GameResult) {
  const {
    request: q,
    rows: [row],
  } = r;
  if (
    q.group_by !== "all" ||
    q.analysis ||
    q.matchup ||
    q.period ||
    q.sequence ||
    q.court_minutes ||
    q.split_by_player ||
    q.split_difference ||
    (q.basis && q.basis !== "game") ||
    q.rank ||
    q.minimum > 1 ||
    q.min_attempts ||
    [q.player_ids, q.team_ids, q.opponent_ids, q.game_ids].some(
      (ids) => ids?.length,
    ) ||
    q.steps.some((step) => !("wl" in step || "venue" in step)) ||
    !r.complete ||
    r.display_complete === false ||
    r.excluded ||
    r.drill != null ||
    r.offset ||
    r.has_more ||
    r.group_count !== 1 ||
    r.rows.length !== 1 ||
    !row ||
    row.evidence?.sample_complete === false ||
    row.evidence?.uncertain_measures.length ||
    row.player_id ||
    row.team_id ||
    !row.sample.games ||
    row.sample.performances < row.sample.games ||
    (q.calculation !== "average" && q.calculation !== "rate")
  )
    return;
  const s = row.sample,
    parts = sampleParts(q.steps, r);
  if (
    !parts ||
    typeof s.average !== "number" ||
    !Number.isFinite(s.average) ||
    (row.answer_value ?? row.value) !== s.average ||
    row.answer_value === null
  )
    return;
  const team = q.subject === "team",
    rate = q.calculation === "rate";
  const who = team ? "NBA teams" : "NBA players";
  const value = valueText(r, row);
  const sample =
    amount(s.games) +
    " " +
    (s.games === 1 ? parts.noun.replace(/(loss)es$|s$/, "$1") : parts.noun);
  const season =
    seasonSpan(q).replaceAll(/(\d{4})-/g, "$1–") +
    " " +
    q.season_type.toLowerCase();
  const dates = dateSpan(q.start_date, q.end_date);
  const unit = displayUnit(r);
  const shots = shootingPhrase(q.metric, value, q.calculation);
  let claim: string;
  let basis: string;
  if (rate) {
    if (s.numerator == null || !s.denominator || s.denominator <= 0) return;
    if (shot[q.metric]) {
      claim = " shot " + value + " " + shot[q.metric];
      basis = amount(s.numerator) + " of " + amount(s.denominator);
    } else if (shots) {
      claim = shots.verb + shots.figure;
      basis = plural(s.performances, team ? "team game" : "appearance");
    } else if (q.metric === "fta_rate") {
      claim = " had a free throw rate of " + value;
      basis = amount(s.numerator) + " FTA / " + amount(s.denominator) + " FGA";
    } else return;
  } else {
    const stat = metricLabels[q.metric].toLowerCase();
    claim = shots
      ? shots.verb + shots.figure.replace(" per game", "")
      : " averaged " + value + " " + stat;
    if (!team) claim += " per appearance";
    else if (shots) claim += " per game";
    basis = plural(s.performances, team ? "team game" : "appearance");
  }
  const span = [season, dates].filter(Boolean).join(" · ");
  return {
    who,
    sampleLabel: team ? "Team games" : "Appearances",
    value,
    unit,
    basis: team && !rate && s.performances === s.games ? undefined : basis,
    sentence: who + claim + " in " + sample + " during the " + season + ".",
    scope: sample + " · " + span,
    dates,
  };
}
