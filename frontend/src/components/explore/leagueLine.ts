import type { Facts } from "./answer";
import { verifiedRate } from "../../lib/quantities";
import { metricLabels } from "../../api/search";
import {
  shotCounts,
  amount,
  displayUnit,
  plural,
} from "../../lib/resultDisplay";
import { competition, sampleUnit } from "./split";
import { dateSpan, sampleParts, shootingPhrase } from "./gameScope";
import { shot } from "./linePhrase";

// A pooled result can cover many appearances in the same final. A player's
// average gives each appearance equal weight. A shot rate pools attempts.
export function leagueLine(a: Facts) {
  const {
    source: r,
    rows: [x],
    measures: [measure],
    notices,
  } = a;
  if (
    "view" in r ||
    !a.whole ||
    !x?.certain ||
    !measure ||
    a.measures.length !== 1
  )
    return;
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
    q.steps.some(
      (step) =>
        !("wl" in step || "venue" in step || "stat" in step || "op" in step),
    ) ||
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
    (q.calculation !== "average" && q.calculation !== "rate")
  )
    return;
  const team = q.subject === "team",
    v = x.values[measure.key];
  const s = row.sample,
    parts = sampleParts(q.steps, r, null, team);
  if (
    !parts ||
    !v ||
    v.uncertain ||
    !s.games ||
    s.performances < s.games ||
    !Number.isSafeInteger(s.games) ||
    !Number.isSafeInteger(s.performances) ||
    s.games < 1 ||
    (team &&
      (s.performances > 2 * s.games ||
        (s.team_games != null && s.team_games !== s.performances))) ||
    typeof s.average !== "number" ||
    !Number.isFinite(s.average) ||
    v.raw !== s.average ||
    row.answer_value === null
  )
    return;
  const rate = q.calculation === "rate",
    win = rate && q.metric === "win_pct";
  const who = team ? "NBA teams" : "NBA players",
    value = v.text;
  const sampleLabel = team ? "Team games" : "Appearances";
  const sample = amount(s.games) + " " + sampleUnit(s.games, parts.noun);
  const entries = plural(s.performances, team ? "team game" : "appearance");
  const distinct = plural(s.games, "distinct game");
  const season = competition(q);
  const dates = dateSpan(q.start_date, q.end_date);
  const unit = displayUnit(r);
  const shots = shootingPhrase(q.metric, value, q.calculation);
  let lead: string,
    figure = value,
    after = "",
    basis: string | undefined;
  const conditioned = !!parts.suffix;
  // Distinct games count a final once. A threshold is applied to each
  // appearance in that final, including both sides if both qualified.
  if (rate) {
    const { numerator: n, denominator: d } = s;
    if (
      n == null ||
      d == null ||
      !verifiedRate(q.metric, v.raw, [n, d], measure.basis === "percent")
    )
      return;
    if (win) {
      if (!team || n !== s.wins || s.losses !== d - n || d !== s.performances)
        return;
      lead = who + " won ";
      figure = amount(n) + " of " + entries;
      basis = plural(n, "win") + " in " + entries;
    } else if (shot[q.metric]) {
      lead = who + " shot ";
      after = " " + shot[q.metric];
      basis = shotCounts(q.metric, amount(n), amount(d));
    } else if (shots) {
      lead = who + shots.verb;
      basis =
        q.metric === "fta_rate"
          ? amount(n) + " FTA / " + amount(d) + " FGA"
          : entries;
    } else return;
  } else {
    lead = who + (shots?.verb ?? " averaged ");
    figure = shots
      ? shots.figure.replace(" per game", "")
      : value + " " + metricLabels[q.metric].toLowerCase();
    after = !team
      ? conditioned
        ? ""
        : " per appearance"
      : shots
        ? " per game"
        : "";
    if (!team || s.performances !== s.games) basis = entries;
  }
  const separate = conditioned || win;
  const namedGames = separate && parts.noun !== "games";
  const population = win
    ? ""
    : namedGames
      ? " across " + entries
      : " in " + (separate ? entries : sample);
  const applied = [namedGames && "in " + parts.noun, parts.suffix]
    .filter(Boolean)
    .join(" ");
  const end =
    after +
    population +
    (applied ? " " + applied : "") +
    " during the " +
    season +
    (separate ? " (" + distinct + ")" : "") +
    ".";
  const qualifier = separate ? [parts.tag, distinct] : [sample];
  const span = [season, dates].filter(Boolean).join(" · ");
  const context = [...qualifier, season].filter(Boolean).join(" · ");
  return {
    x,
    title: who,
    sampleLabel,
    heading: win ? undefined : "League average",
    readings: [{ value, unit: win ? "win rate" : unit }],
    volume: win ? basis : entries,
    lead,
    figure,
    end,
    notices,
    context,
    basis,
    dates,
    showDates: !!dates,
    basisInSentence: win || (separate && basis === entries),
    standalone: [who, unit, ...qualifier, span].filter(Boolean).join(" · "),
  };
}
