import { annotation, notice } from "../../api/notes";
import { constantSubject, perSubject } from "../../lib/search";
import { inGroup } from "./appearance";
import type { GameResult, Game, ResultRow } from "../../api/search";
import { gameValue, shotMetric } from "../../lib/gameOrder";
import { logMeasures, listRate } from "./boardColumns";

// A single row of a leaderboard or an unfinished split is not a solo answer.
export function singleSubject(r: GameResult) {
  return !r.request.sequence && matchesSubject(r);
}
// A verified constant subject can identify an overall answer, but cannot
// create the explicit row keys required for drill and page reuse.
export function summarySample(r: GameResult) {
  if (r.request.group_by !== "all") return singleSample(r);
  return !!constantSubject(r) && matchesSubject(r, true) && verifiedSample(r);
}
function matchesSubject(r: GameResult, overall = false) {
  const { request: q, rows } = r,
    row = rows[0];
  const team = q.subject === "team",
    ids = team ? q.team_ids : q.player_ids;
  return !!(
    row &&
    r.group_count === 1 &&
    rows.length === 1 &&
    ids?.length === 1 &&
    (overall ||
      (ids[0] === (team ? row.team_id : row.player_id) &&
        (team ? row.team_name : row.player_name) &&
        perSubject(q))) &&
    !r.context_only &&
    !r.additional_possible_groups &&
    !r.possible_entrants?.length &&
    row.sample.performances > 0 &&
    !q.rank &&
    !q.matchup &&
    !q.court_minutes &&
    !q.split_by_player &&
    !q.analysis?.within.length &&
    !q.analysis?.rank_by &&
    (!q.basis || q.basis === "game") &&
    (["average", "rate", "record", "count", "total", "games"].includes(
      q.calculation,
    ) ||
      ((q.period || (r.complete && !r.excluded)) &&
        ["wins", "losses"].includes(q.calculation)))
  );
}

export function singleSample(r: GameResult, allowPeriod = false) {
  return (
    singleSubject(r) && (!r.request.period || allowPeriod) && verifiedSample(r)
  );
}

export function verifiedDrill(r: GameResult) {
  return singleSubject(r) && !r.request.period && verifiedSample(r, 0);
}

function verifiedSample(r: GameResult, drill?: number) {
  const evidence = r.rows[0]?.evidence;
  return (
    !r.offset &&
    !r.has_more &&
    (r.drill ?? undefined) === drill &&
    r.complete !== false &&
    r.display_complete !== false &&
    r.membership_complete !== false &&
    (!evidence ||
      (evidence.eligibility_complete &&
        evidence.membership_complete &&
        evidence.sample_complete &&
        !evidence.uncertain_measures.length))
  );
}
export function exclusionNote(r: GameResult) {
  return notice(r, "excluded_conditions", (info) => info.count === r.excluded);
}
// An incomplete answer can still identify every game that certainly
// qualified. Keep these games in Research, separate from complete samples,
// reusable metric caches, ranks, comparisons and uncertain period credits.
export function observedSample(r: GameResult) {
  const {
    request: q,
    rows: [row],
    excluded: n,
  } = r;
  if (
    !singleSubject(r) ||
    r.complete !== false ||
    !n ||
    !Number.isSafeInteger(n) ||
    n < 1 ||
    r.offset ||
    r.has_more ||
    r.drill != null ||
    r.counterpart ||
    r.membership_complete === false ||
    r.display_complete === true ||
    r.rank_complete === false ||
    r.population_note ||
    q.period ||
    q.limit ||
    q.min_attempts ||
    q.minimum !== 1 ||
    q.split_difference ||
    !exclusionNote(r) ||
    row.rank != null ||
    (row.tied ?? 1) !== 1 ||
    row.sample.games !== row.sample.performances ||
    new Set(row.game_ids).size !== row.game_ids.length ||
    row.game_ids.some((id) => !id) ||
    !row.sample.start_date ||
    !row.sample.end_date ||
    row.missing?.length
  )
    return;
  if (q.calculation === "games") {
    if (
      q.analysis ||
      !Array.isArray(row.value) ||
      !row.value.length ||
      row.answer_value != null ||
      !sameGames(r, row, row.game_ids, row.value)
    )
      return;
  } else if (
    !Number.isFinite(row.value) ||
    row.value !== row.answer_value ||
    // The answer contract identifies the first 100 games. Every later
    // page is checked against this same row and its uncertainty below.
    !Number.isSafeInteger(row.sample.performances) ||
    row.game_ids.length !== Math.min(100, row.sample.performances)
  )
    return;

  const plan = q.analysis,
    e = row.evidence;
  if (plan) {
    if (
      plan.top ||
      plan.minimums.length ||
      plan.having.length ||
      !plan.measures.length ||
      r.membership_complete !== true ||
      !e?.membership_complete ||
      !e.eligibility_complete ||
      e.sample_complete ||
      e.missing?.length ||
      plan.measures.some((k) => {
        const v = row.values?.[k],
          limits = e.value_ranges[k];
        return (
          v == null ||
          !Number.isFinite(v) ||
          (!!limits &&
            (!limits.every(Number.isFinite) || limits[0] > v || limits[1] < v))
        );
      })
    )
      return;
  } else if (
    e ||
    (q.calculation === "rate" &&
      !(row.sample.denominator != null && row.sample.denominator > 0))
  )
    return;
  return {
    result: r,
    row,
    drill: row.drill_index ?? 0,
    label: "Confirmed games",
    excluded: n,
    note: exclusionNote(r)!,
  };
}

// Reuse the same dated prefix for the card and the inline log. The seed
// never establishes the aggregate, team identity or the remaining membership.
export function embeddedGames(r: GameResult, row: ResultRow) {
  const games = row.value;
  if (
    r.request.calculation === "games" &&
    Array.isArray(games) &&
    games.length &&
    new Set(row.game_ids).size === games.length &&
    sameGames(r, row, row.game_ids, games)
  )
    return games;
}

// A game list carries only a short prefix of IDs. For longer answers the
// server also bounds the IDs on the parent row. Verify the drill itself,
// including each seam, before showing it or allowing a complete download.
export function sameGames(
  result: GameResult,
  row: ResultRow,
  ids: string[],
  batch: Game[],
  prior: Game[] = [],
) {
  return (
    ids.length === batch.length &&
    prior.length + batch.length <= row.sample.performances &&
    batch.every((game, i) => {
      const previous = i === 0 ? prior.at(-1) : batch[i - 1];
      const index = prior.length + i;
      const season = game.stats?.season;
      const { season: start, end_season: end } = result.request;
      return (
        game.game_id === ids[i] &&
        (!row.group?.game ||
          (game.game_id === row.group.game &&
            (!row.sample.wins || game.wl === "W") &&
            (!row.sample.losses || game.wl === "L") &&
            (!result.request.opponent_ids?.length ||
              result.request.opponent_ids.includes(game.opponent_team_id)))) &&
        inGroup(
          game,
          result.request.period,
          row.group,
          result.request.split_by_player,
        ) &&
        (!row.game_ids[index] || row.game_ids[index] === game.game_id) &&
        (!row.team_abbrs?.length || row.team_abbrs.includes(game.team_abbr)) &&
        (!game.player_name ||
          !row.player_name ||
          game.player_name === row.player_name) &&
        (!season || (season >= start && season <= (end ?? start))) &&
        (index !== 0 ||
          !row.sample.end_date ||
          game.game_date === row.sample.end_date) &&
        (index !== row.sample.performances - 1 ||
          !row.sample.start_date ||
          game.game_date === row.sample.start_date) &&
        (row.player_id != null
          ? game.player_id === row.player_id
          : game.team_id === row.team_id) &&
        (!previous || previous.game_date >= game.game_date) &&
        (!row.sample.start_date || game.game_date >= row.sample.start_date) &&
        (!row.sample.end_date || game.game_date <= row.sample.end_date)
      );
    })
  );
}
export function sameSample(parent: GameResult, page: GameResult) {
  const a = parent.rows[0],
    b = page.rows[0];
  const observed = observedSample(parent);
  return (
    page.group_count === 1 &&
    page.rows.length === 1 &&
    page.complete === parent.complete &&
    page.membership_complete !== false &&
    !page.context_only &&
    !page.additional_possible_groups &&
    !page.possible_entrants?.length &&
    parent.definition_version === page.definition_version &&
    (!parent.request.sequence ||
      ((parent.request.sequence === "run_count"
        ? a.group?.runs === a.value && a.group.runs === b.group?.runs
        : a.group?.run && a.group.run === b.group?.run) &&
        a.group?.[parent.request.subject ?? "player"] ===
          b.group?.[parent.request.subject ?? "player"] &&
        a.answer_value === b.answer_value)) &&
    (!a.group?.game ||
      (a.group.game === b.group?.game &&
        a.group[parent.request.subject ?? "player"] ===
          b.group?.[parent.request.subject ?? "player"] &&
        a.rank === b.rank &&
        a.tied === b.tied &&
        a.answer_value === b.answer_value &&
        page.rank_complete === parent.rank_complete &&
        page.excluded === parent.excluded &&
        JSON.stringify(a.evidence) === JSON.stringify(b.evidence))) &&
    a.player_name === b.player_name &&
    a.team_name === b.team_name &&
    JSON.stringify(a.team_abbrs) === JSON.stringify(b.team_abbrs) &&
    JSON.stringify(a.sample) === JSON.stringify(b.sample) &&
    (observed
      ? page.excluded === observed.excluded &&
        !!exclusionNote(page) &&
        page.display_complete === parent.display_complete &&
        page.membership_complete === parent.membership_complete &&
        page.rank_complete === parent.rank_complete &&
        page.population_note === parent.population_note &&
        a.answer_value === b.answer_value &&
        JSON.stringify(a.evidence) === JSON.stringify(b.evidence) &&
        JSON.stringify(a.values) === JSON.stringify(b.values) &&
        JSON.stringify(a.rate_inputs) === JSON.stringify(b.rate_inputs)
      : page.display_complete !== false &&
        (!a.evidence || !!b.evidence) &&
        (!b.evidence ||
          (b.evidence.eligibility_complete &&
            b.evidence.membership_complete &&
            b.evidence.sample_complete &&
            !b.evidence.uncertain_measures.length)))
  );
}

// Period rows carry one set of period stats per qualifying game (all
// overtimes together for OT). Unsettled credits keep the detailed table.
export function periodSample(r: GameResult) {
  return periodEvidence(r)?.target;
}
export function periodEvidence(r: GameResult) {
  const {
    request: q,
    rows: [row],
  } = r;
  if (
    !q.period ||
    q.analysis ||
    !singleSample(r, true) ||
    r.complete !== true ||
    row.evidence?.missing?.length ||
    r.rank_complete === false ||
    row.sample.performances !== row.sample.games
  )
    return;
  if (q.calculation === "games") {
    // Only the period credits verified for the whole sample may summarize
    // a log. The embedded games are a prefix, never a second denominator.
    const games = row.value;
    if (
      r.excluded ||
      r.period_measure !== "games" ||
      row.line ||
      !row.evidence ||
      r.membership_complete !== true ||
      // Never silently upgrade an older period page whose caveat lacks a code.
      r.notes.some(
        (n) =>
          !annotation(r, n) || annotation(r, n)?.code === "period_conflict",
      ) ||
      !Array.isArray(games) ||
      !games.length ||
      new Set(row.game_ids).size !== games.length ||
      !sameGames(r, row, row.game_ids, games)
    )
      return;
    // Percentages belong to all accepted appearances. Verify the
    // full-sample inputs rather than averaging the embedded percentages.
    const measures = logMeasures(q.metric);
    // A complete game list may omit the credit for the full sample.
    // Keep the verified appearance count and the detailed table. This
    // is not a verified aggregate or an ordinary reusable period log.
    if (
      !shotMetric(q.metric) &&
      row.sample.total === null &&
      row.sample.average === null &&
      row.sample.totals?.[q.metric] == null &&
      row.answer_value == null &&
      Number.isSafeInteger(row.sample.games)
    )
      return { unavailable: q.metric };
    if (
      shotMetric(q.metric)
        ? listRate(q.metric, row) === undefined
        : measures[0] !== q.metric ||
          !measures.every((key) => {
            const total = row.sample.totals?.[key];
            return (
              total != null &&
              (key === "minutes"
                ? Number.isFinite(total)
                : Number.isSafeInteger(total)) &&
              (total >= 0 || key === "plus_minus") &&
              (key !== q.metric || total === row.sample.total)
            );
          })
    )
      return;
  } else if (
    !Number.isFinite(row.value) ||
    !["average", "count", "rate", "total", "record", "wins", "losses"].includes(
      q.calculation,
    )
  )
    return;
  return {
    target: { result: r, row, drill: row.drill_index ?? 0, label: q.period },
  };
}

// A run count has one log of all games in the qualifying streaks.
// Its value is a number of streaks, never a number of games.
export function verifiedRun(q: GameResult["request"], row: ResultRow) {
  return (row.tied ?? 1) === 1 && runEvidence(q, row);
}

// A tie between subjects does not change the games inside a streak.
// A ranked list must validate the places and tie boundaries separately.
export function runEvidence(q: GameResult["request"], row: ResultRow) {
  const n = row.sample.performances;
  const count = q.sequence === "run_count";
  return (
    Number.isSafeInteger(n) &&
    n > 0 &&
    row.sample.games === n &&
    !!row.sample.start_date &&
    !!row.sample.end_date &&
    row.sample.start_date <= row.sample.end_date &&
    !row.evidence?.missing?.length &&
    typeof row.value === "number" &&
    row.value === row.answer_value &&
    row.game_ids.length === n &&
    new Set(row.game_ids).size === n &&
    (count
      ? Number.isSafeInteger(row.value) &&
        row.value > 0 &&
        row.group?.runs === row.value &&
        n >= q.minimum * row.value
      : !!row.group?.run &&
        row.group.run === row.game_ids[0] &&
        row.value === n &&
        n >= q.minimum)
  );
}

export function streakSample(r: GameResult) {
  const {
    request: q,
    rows: [row],
  } = r;
  if (
    (q.sequence !== "current" &&
      q.sequence !== "longest" &&
      q.sequence !== "run_count") ||
    q.calculation !== "count" ||
    q.period ||
    q.analysis ||
    !matchesSubject(r) ||
    !verifiedSample(r) ||
    r.complete !== true ||
    r.rank_complete === false ||
    r.excluded ||
    !verifiedRun(q, row) ||
    (q.sequence === "run_count" &&
      (row.group?.[q.subject ?? "player"] !==
        (q.subject === "team" ? row.team_id : row.player_id) ||
        r.qualified.performances !== row.sample.performances))
  )
    return;
  return {
    result: r,
    row,
    drill: row.drill_index ?? 0,
    label: q.sequence === "run_count" ? "Streaks" : "Streak",
  };
}

// A page can prove the named first-place value without containing every
// game in the tie. An unresolved tie count requires explicit row evidence
// for the position, value and eligibility of each confirmed game.
export function namedMark(r: GameResult) {
  const {
    request: q,
    rows,
    rows: [first],
  } = r;
  const team = q.subject === "team",
    subject = team ? "team" : "player";
  const ids = team ? q.team_ids : q.player_ids;
  const open = r.complete === false;
  const selected = r.drill != null;
  if (
    !first ||
    !q.rank ||
    q.limit !== 1 ||
    !q.include_ties ||
    ids?.length !== 1 ||
    !Array.isArray(q.group_by) ||
    q.group_by.join() !== subject + ",game" ||
    q.period ||
    q.sequence ||
    q.analysis ||
    q.matchup ||
    q.split_by_player ||
    q.court_minutes ||
    (q.basis && q.basis !== "game") ||
    !["total", "rate"].includes(q.calculation) ||
    r.offset ||
    r.context_only ||
    !Number.isSafeInteger(r.group_count) ||
    r.group_count < rows.length ||
    (selected
      ? !open ||
        rows.length !== 1 ||
        r.has_more ||
        !Number.isSafeInteger(r.drill) ||
        r.drill! < 0 ||
        r.drill! >= r.group_count
      : !!r.has_more !== r.group_count > rows.length) ||
    (open
      ? !r.excluded || r.display_complete !== false
      : !r.complete ||
        r.display_complete === false ||
        r.membership_complete === false ||
        r.rank_complete === false ||
        r.possible_entrants?.length ||
        r.additional_possible_groups) ||
    new Set(rows.map((x) => x.group?.game)).size !== rows.length
  )
    return;
  const supported = rows.every((x) => {
    const { sample: s, evidence: e, group } = x;
    return !!(
      group?.game &&
      group[subject] === ids[0] &&
      (team ? x.team_id : x.player_id) === ids[0] &&
      (team ? x.team_name : x.player_name) &&
      x.player_name === first.player_name &&
      x.team_name === first.team_name &&
      x.game_ids.length === 1 &&
      group.game === x.game_ids[0] &&
      s.start_date &&
      s.start_date === s.end_date &&
      s.games === 1 &&
      s.performances === 1 &&
      (q.calculation !== "rate" ||
        (s.denominator != null && s.denominator > 0)) &&
      x.rank === 1 &&
      x.tied === r.group_count &&
      Number.isFinite(x.answer_value) &&
      (selected
        ? Array.isArray(x.value) &&
          x.value.length === 1 &&
          sameGames(r, x, x.game_ids, x.value) &&
          gameValue(x.value[0], q.metric) === x.answer_value
        : x.value === first.value && x.answer_value === x.value) &&
      !x.missing?.length &&
      ((!e && !open && !r.excluded) ||
        (e?.verified_rank === 1 &&
          e.verified_tied === r.group_count &&
          e.eligibility_complete &&
          e.membership_complete &&
          e.sample_complete &&
          e.position_complete &&
          e.ties_complete === !open &&
          !e.missing?.length &&
          !e.rank_range &&
          !e.uncertain_measures.length))
    );
  });
  if (supported) return open ? "open" : "fixed";
}

// An ordinary high or low drill needs complete, verified membership.
export function gameMark(r: GameResult) {
  const mark = r.request.rank ? namedMark(r) : undefined;
  const row = r.rows[0];
  const performance =
    mark === "fixed" && r.rows.length === 1 && verifiedSample(r)
      ? { result: r, row, drill: row.drill_index ?? 0, label: "Game" }
      : undefined;
  return { mark, performance };
}

export function gameSample(r: GameResult) {
  return gameMark(r).performance;
}
