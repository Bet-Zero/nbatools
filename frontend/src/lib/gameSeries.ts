import type { GameResult, ResultRow } from "../api/search";
import { groups, matchupStat } from "./search";
import { gameStat } from "./resultDisplay";
import { gameValue } from "./gameOrder";

// One subject, one row per game. Keep the original grouping, including
// the ordinal used by the server for drills. A rank is a different question.
export function byGame(r: GameResult, includeSelection = false) {
  const q = r.request,
    subject = q.subject ?? "player";
  const team = subject === "team",
    ids = team ? q.team_ids : q.player_ids;
  const s = r.qualified;
  if (
    groups(q).join() !== subject + ",game" ||
    (r.drill != null &&
      (!includeSelection ||
        r.drill < 0 ||
        r.drill >= r.group_count ||
        r.offset ||
        r.has_more ||
        r.rows.length !== 1)) ||
    q.rank ||
    q.analysis ||
    q.sequence ||
    q.matchup ||
    q.split_by_player ||
    q.court_minutes ||
    (q.basis && q.basis !== "game") ||
    q.limit ||
    q.minimum > 1 ||
    q.min_attempts ||
    !["average", "total", "rate", "games"].includes(q.calculation) ||
    ids?.length !== 1 ||
    !r.complete ||
    r.rank_complete === false ||
    r.context_only ||
    r.excluded ||
    r.membership_complete === false ||
    r.display_complete === false ||
    r.additional_possible_groups ||
    r.possible_entrants?.length ||
    !r.rows.length ||
    r.group_count !== s.games ||
    s.games !== s.performances ||
    s.games !== r.matched.games ||
    s.performances !== r.matched.performances ||
    (team ? s.teams : s.players) !== 1
  )
    return;
  const list = q.calculation === "games";
  const metric = q.metric;
  const shooting = q.calculation === "rate";
  if (shooting && !["fg_pct", "fg3_pct", "ft_pct"].includes(metric)) return;
  if (
    r.drill == null &&
    !shooting &&
    (s.total == null ||
      s.total !== s.totals?.[metric] ||
      !Number.isFinite(s.total) ||
      (q.calculation === "average" && s.average !== s.total / s.games))
  )
    return;
  const raw = (row: ResultRow) =>
    list
      ? row.sample.totals?.[metric]
      : Array.isArray(row.value)
        ? row.answer_value
        : row.value;
  const seen = new Set<string>();
  for (const row of r.rows) {
    const { sample, group, evidence: e, game_ids } = row;
    const value = raw(row);
    const g = group?.game;
    if (
      typeof g !== "string" ||
      !g ||
      seen.has(g) ||
      game_ids.length !== 1 ||
      game_ids[0] !== g ||
      row.rank != null ||
      (!list &&
        r.drill == null &&
        row.answer_value !== undefined &&
        row.answer_value !== value) ||
      group?.[subject] !== ids[0] ||
      (team ? row.team_id : row.player_id) !== ids[0] ||
      !(team ? row.team_name : row.player_name) ||
      !sample.start_date ||
      sample.start_date !== sample.end_date ||
      sample.games !== 1 ||
      sample.performances !== 1 ||
      (r.drill == null && !list && Array.isArray(row.value)) ||
      (q.period && !e) ||
      (e &&
        (!e.sample_complete ||
          !e.membership_complete ||
          !e.eligibility_complete ||
          e.uncertain_measures.length ||
          e.missing?.length))
    )
      return;
    seen.add(g);
    if (list || r.drill != null) {
      const value = row.value;
      if (
        !Array.isArray(value) ||
        value.length !== 1 ||
        value[0].game_id !== g ||
        value[0].game_date !== sample.start_date ||
        (value[0].stats?.period ?? null) !== (q.period ?? null) ||
        (team ? value[0].team_id : value[0].player_id) !== ids[0] ||
        (!shooting && gameValue(value[0], metric) !== sample.totals?.[metric])
      )
        return;
    }
    if (shooting) {
      const { numerator: a, denominator: b } = sample;
      if (
        a == null ||
        b == null ||
        a < 0 ||
        b < a ||
        !Number.isSafeInteger(a) ||
        !Number.isSafeInteger(b) ||
        value !== (b ? a / b : null)
      )
        return;
    } else if (
      !Number.isFinite(value) ||
      value !== sample.total ||
      value !== sample.totals?.[metric]
    )
      return;
  }
  // On a full page, check the same sample behind the card against every
  // game credit. A thin page can never establish the overall figure.
  if (r.drill == null && r.rows.length === r.group_count) {
    const sum = (field: "total" | "numerator" | "denominator") =>
      r.rows.reduce((n, row) => n + row.sample[field]!, 0);
    if (
      shooting
        ? sum("numerator") !== s.numerator ||
          sum("denominator") !== s.denominator
        : Number.isSafeInteger(s.total) && sum("total") !== s.total
    )
      return;
  }
  const unit = shooting
    ? r.unit
    : metric === "minutes"
      ? "MIN"
      : matchupStat(metric);
  return {
    unit,
    label: [q.period, unit].filter(Boolean).join(" "),
    shooting,
    raw,
    opponent: (row: ResultRow) => {
      const g = Array.isArray(row.value) && row.value[0];
      if (!g || !g.opponent_team_abbr) return;
      return (
        (g.venue === "away" ? "@ " : "vs ") +
        g.opponent_team_abbr +
        (g.venue === "neutral" ? " (neutral)" : "")
      );
    },
    value: (row: ResultRow) => gameStat(metric, raw(row)),
  };
}

export const latestGames = { column: "name", label: "Date", ascending: false };
