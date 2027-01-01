import { historicalTeam, studyTeam } from "./studyTeams";
import {
  appearanceWindow,
  dateKeys,
  gameOpponent,
  datedFields,
} from "./datedCredits";
import type { StudyResult, StudyRow } from "../api/study";
import catalog from "../api/statLines.json";
import type { Metric } from "../api/search";
import type { GameResult, ResultRow } from "../api/search";
import { constantSubject, sampleKeys, matchupStat } from "./search";
import { gameStat } from "./resultDisplay";
import { gameValue } from "./gameOrder";

export function gameCredit(row: ResultRow, metric: Metric, list: boolean) {
  return list
    ? row.sample.totals?.[metric]
    : Array.isArray(row.value)
      ? row.answer_value
      : row.value;
}

// One subject, one row per game. Keep the original grouping, including
// the ordinal used by the server for drills. A rank is a different question.
export function byGame(r: GameResult, includeSelection = false) {
  const q = r.request,
    subject = q.subject ?? "player";
  const team = subject === "team",
    ids = team ? q.team_ids : q.player_ids;
  const s = r.qualified;
  const by = sampleKeys(q);
  const implied =
    by.includes("game") && !by.includes(subject)
      ? constantSubject(r)
      : undefined;
  const a = q.analysis;
  const line =
    a && a.measures.length > 1 ? datedFields(a.measures, q.period) : undefined;
  const key = a?.measures[0];
  if (
    a &&
    (!key ||
      (a.measures.length !== 1 && !line) ||
      a.rank_by ||
      a.within.length ||
      a.top ||
      a.minimums.length ||
      a.having.length ||
      catalog[key]?.metric !== q.metric ||
      catalog[key]?.calculation !== q.calculation)
  )
    return;
  if (
    !dateKeys(implied?.by ?? by, subject) ||
    (r.drill != null &&
      (!includeSelection ||
        r.drill < 0 ||
        r.drill >= r.group_count ||
        r.offset ||
        r.has_more ||
        r.rows.length !== 1)) ||
    q.rank ||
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
  const paired = ["fg_pct", "fg3_pct", "ft_pct"].includes(metric);
  const shooting =
    q.calculation === "rate" || (q.calculation === "average" && paired);
  if (shooting && !paired) return;
  if (
    r.drill == null &&
    !shooting &&
    (s.total == null ||
      s.total !== s.totals?.[metric] ||
      !Number.isFinite(s.total) ||
      (q.calculation === "average" && s.average !== s.total / s.games))
  )
    return;
  const raw = (row: ResultRow) => gameCredit(row, metric, list);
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
      (key &&
        (row.missing?.includes(key) ||
          row.values?.[key] !== value ||
          (shooting &&
            (row.rate_inputs?.[key]?.[0] !== sample.numerator ||
              row.rate_inputs?.[key]?.[1] !== sample.denominator)))) ||
      (!list &&
        r.drill == null &&
        row.answer_value !== undefined &&
        row.answer_value !== value) ||
      (line && !line.valid(row)) ||
      (by.includes("opponent") && !gameOpponent(group?.opponent, q)) ||
      (!implied &&
        (group?.[subject] !== ids[0] ||
          (team ? row.team_id : row.player_id) !== ids[0] ||
          !(team ? row.team_name : row.player_name))) ||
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
        (group?.opponent != null &&
          value[0].opponent_team_id !== group.opponent) ||
        (line && !line.valid(row, value[0])) ||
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
    line,
    clock: undefined,
    metric: q.metric,
    calculation: shooting ? ("rate" as const) : q.calculation,
    key,
    unit,
    label: [q.period, unit].filter(Boolean).join(" "),
    shooting,
    raw,
    opponent: (row: ResultRow) => {
      const g = Array.isArray(row.value) && row.value[0];
      if (!g || !g.opponent_team_abbr)
        return gameOpponent(row.group?.opponent, q);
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

// A named game stage can also be one verified box credit per date.
// Its first page says how many games qualified, never their mean.
export function studySeries(r: StudyResult, selected = false) {
  if (selected) {
    const s = r.support;
    if (
      r.drill == null ||
      r.drill < 0 ||
      r.drill >= r.group_count ||
      r.offset ||
      r.has_more ||
      r.rows.length !== 1 ||
      !s ||
      s.count !== 1 ||
      s.records.length !== 1 ||
      s.linked_groups ||
      s.links.length ||
      s.scope
    )
      return;
  } else if (r.drill != null || r.support) return;
  const q = r.request?.stages?.[0],
    stage = r.stages?.[0];
  const clock = q?.kind === "games" ? appearanceWindow(q) : undefined;
  if (
    !stage ||
    r.request.stages.length !== 1 ||
    q?.kind !== "games" ||
    q.name !== r.view ||
    !q.by ||
    !dateKeys(q.by, q.subject ?? "player") ||
    (q.basis && q.basis !== "game") ||
    q.member ||
    q.opposed ||
    q.boundary ||
    q.having?.length ||
    q.minimums?.length ||
    q.rank ||
    q.compute?.length ||
    q.bands?.length ||
    q.grid ||
    q.shots ||
    q.subtotals?.length ||
    (q.window &&
      (!clock ||
        r.group_count > clock.size ||
        (q.end_season && q.end_season !== q.season))) ||
    q.period === "quarters" ||
    q.period === "halves" ||
    !r.complete ||
    !r.membership_complete ||
    r.rank_complete === false ||
    r.possible_entrants?.length ||
    r.withheld?.length ||
    r.additional_possible_groups ||
    !r.rows.length ||
    r.stages.length !== 1 ||
    stage.name !== q.name ||
    stage.keys.join() !== q.by.join() ||
    !stage.complete ||
    !stage.membership_complete ||
    stage.rank_complete === false ||
    stage.additional_possible_groups ||
    stage.groups !== r.group_count ||
    stage.inputs !== r.group_count ||
    Object.values(stage.excluded).some(Boolean)
  )
    return;
  const subject = q.subject ?? "player",
    ids = subject === "player" ? q.player_ids : q.team_ids;
  const line = datedFields(q.measures, q.period);
  if (!line || q.measures.some((k) => !r.columns[k]) || ids?.length !== 1)
    return;
  const { metric, calculation, unit, key, shooting, label } = line.fields[0];
  const seen = new Set<string>(),
    ordinals = new Set<number>(),
    franchise =
      subject === "team" && historicalTeam(ids[0], q, stage.sample_clubs),
    who = franchise || r.rows[0].labels[subject];
  if (!who || typeof who !== "string") return;
  for (const [index, row] of r.rows.entries()) {
    const ordinal = row.drill_index ?? r.offset + index;
    if (
      (r.order_by && row.drill_index == null) ||
      !Number.isSafeInteger(ordinal) ||
      ordinal < 0 ||
      ordinal >= r.group_count ||
      ordinals.has(ordinal)
    )
      return;
    ordinals.add(ordinal);
    const id = row.keys.game,
      date = row.values.first_date,
      e = row.evidence;
    if (
      typeof id !== "string" ||
      !id ||
      seen.has(id) ||
      (row.labels[subject] !== who &&
        !(
          franchise &&
          row.club?.team_id === ids[0] &&
          row.club.first_season === row.club.last_season &&
          row.club.team_abbr === row.labels.team &&
          franchise.split("/").includes(row.club.team_abbr) &&
          studyTeam(ids[0], {
            season: row.club.first_season,
            season_type: q.season_type,
          }) === row.club.team_abbr
        )) ||
      row.keys[subject] !== ids[0] ||
      row.values.games !== 1 ||
      (clock && row.values.slots !== r.group_count) ||
      (q.by.includes("opponent") &&
        !gameOpponent(row.keys.opponent, q, row.labels.opponent)) ||
      !line.valid(row) ||
      row.rank != null ||
      row.context.empty ||
      typeof date !== "string" ||
      !Number.isFinite(Date.parse(date)) ||
      new Date(date).toISOString().slice(0, 10) !== date ||
      !/^\d{4}-\d\d-\d\d$/.test(date) ||
      date !== row.values.last_date ||
      !e?.membership_complete ||
      !e.eligibility_complete ||
      e.uncertain_measures.length ||
      row.missing.length
    )
      return;
    seen.add(id);
  }
  return {
    line,
    clock,
    key,
    who,
    metric,
    calculation,
    unit,
    shooting,
    period: q.period,
    label,
    value: (row: StudyRow) => gameStat(metric, row.values[key]),
  };
}
