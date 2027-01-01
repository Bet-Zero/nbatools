import { certifiedMembers, distinctCount } from "../../lib/distinctCount";

import type { Facts } from "./answer";
import { clockBounds, plural } from "../../lib/resultDisplay";
import { seasonDashes, shortDate } from "../../lib/displayDates";
import type { ColumnId, Step } from "../../api/search";
import type { ResolvedRequest, SearchResult } from "../../api/study";
import catalog from "../../api/statLines.json";

import {
  annotation,
  notice,
  additionsNote,
  tagged,
  excludedNote,
  type NoteSource,
} from "../../api/notes";

export function turnoverDefinition(r: NoteSource, n: string) {
  return tagged(r, n, "team_turnovers", "player_turnovers");
}
export function displayNote(note: string, r?: NoteSource) {
  const info = r && annotation(r, note);
  switch (info?.code) {
    case "season_label":
    case "history":
      return seasonDashes(note);
    case "age":
      return "Age uses completed years on each game date.";
    case "standings_date":
      return info.key
        ? "Regular-season standings as of " + shortDate(info.key) + "."
        : note;
    case "equal_games":
      return "Each team game counts equally.";
    case "extra_periods":
      return "OT stats cover overtime play only. All extra periods in a game count together.";
    case "period_basis":
      return "Stats cover the period. Wins, losses and roles refer to the full game.";
    case "period_activity":
      return "Only periods with playing time or a credited play count. Time at 0:00 with a credit is unknown.";
    case "reported_team_clock":
      return "Team minutes use reported totals where exact clocks are unavailable.";
    case "player_turnovers":
      return "Only turnovers charged to individual players count.";
    case "team_turnovers":
      return "Turnovers include those charged to the team as well as to individual players.";
    case "only_finals":
      return info.key
        ? "Only finals through " + shortDate(info.key) + " are included."
        : note;
    case "unresolved_stage":
      return "Unresolved records in an earlier sample may affect this answer.";
    default:
      return note;
  }
}
// The engine attaches the same clock or turnover note to every team result
// for some seasons. Keep it near dependent values or qualifications.
// Unrecognized studies retain it. The full result never loses the note.
const clockMetrics = new Set([
  "minutes",
  "pace",
  "ast_pct",
  "reb_pct",
  "usg_pct",
]);
const turnoverMetrics = new Set(["tov", "tov_pct", "usg_pct", "game_score"]);
function usesInputs(q: ResolvedRequest, metrics: Set<string>) {
  function applies(s: Step): boolean {
    if ("stat" in s) return metrics.has(s.stat);
    // A named player's turnover ceiling tests his own box line. The
    // team's definition of turnovers cannot change that condition.
    if ("player_id" in s && metrics === turnoverMetrics)
      return !!s.conditions?.some(
        (c) => "stat" in c && c.stat !== "tov" && metrics.has(c.stat),
      );
    return "conditions" in s && !!s.conditions?.some(applies);
  }
  function usesColumn(key: string) {
    const stat = catalog[key as ColumnId];
    if (/^(avg|total)_(team_pts|opp_pts|margin)$/.test(key)) return false;
    return !stat || metrics.has(stat.metric);
  }
  if ("stages" in q)
    return q.stages.some(
      // Summaries aggregate columns already supplied by a source.
      // They cannot introduce a clock or a turnover on their own.
      (s) =>
        s.kind !== "summary" &&
        (s.kind !== "games" ||
          s.compute?.length ||
          s.measures.some(usesColumn) ||
          (s.rank &&
            (usesColumn(s.rank.column) ||
              (s.rank.weight && usesColumn(s.rank.weight)))) ||
          s.having?.some((t) => usesColumn(t.column)) ||
          s.steps?.some(applies) ||
          s.window?.after?.some(applies) ||
          s.bands?.some((b) => metrics.has(b.stat))),
    );
  const line = q.analysis;
  return !!(
    q.court_minutes ||
    q.steps?.some(applies) ||
    (line
      ? line.measures.some(usesColumn) ||
        (line.rank_by && usesColumn(line.rank_by)) ||
        line.having?.some((c) => usesColumn(c.column))
      : metrics.has(q.metric))
  );
}

// A definition about a whole ranking does not describe every member.
// Match its analysis key, not the name printed above the column.
export function undefinedRate(
  r: NoteSource,
  c: { key: string; metric: string },
) {
  return r.notes.find((n) => {
    const info = annotation(r, n);
    return (
      info?.code === "zero_attempts" &&
      (info.key === c.key || info.key === c.metric)
    );
  });
}
const method = new Set([
  "default_regular",
  "default_season",
  "scoring_average",
  "per_minutes",
  "box_basis",
  "unique_appearances",
  "possessions",
  "usage_basis",
  "regulation",
  "roles",
  "verified_team_clock",
  "verified_player_clock",
  "player_clock",
  "team_turnovers",
  "pooled_shooting",
  "threshold_rate",
  "settled_stage",
  "settled_inputs",
  "individual_rank",
  "individual_games",
  "window_dates",
]);
export function routineNote(n: string, r: SearchResult) {
  const code = annotation(r, n)?.code;
  if (!code) return false;
  const q = r.request;
  // A confirmed total doesn't automatically settle each member’s values.
  // Require both the current list and its upstream stage to be complete.
  if (
    code === "excluded_support" &&
    "view" in r &&
    r.complete &&
    r.rank_complete !== false &&
    !r.support &&
    r.drill == null &&
    r.view === r.request.stages[0].name &&
    distinctCount(r.request) &&
    certifiedMembers(r)
  ) {
    const source = r.stages.find((s) => s.name === r.view);
    const nExcluded = source?.excluded?.unresolved;
    return !!(
      source?.complete &&
      source.groups === r.group_count &&
      nExcluded &&
      nExcluded > 0 &&
      excludedNote(r, n, nExcluded) &&
      notice(source, "settled_inputs") &&
      notice(source, "excluded_support", (x) => x.count === nExcluded)
    );
  }
  if (code === "one_game" && "view" in r) {
    const stage = r.request.stages.find((s) => s.name === r.view);
    // Earlier engines also applied this to summaries with an output named
    // "games". An isolated page or an open field is never a sole sample.
    if (stage && stage.kind !== "games") return true;
    return (
      !!stage &&
      !stage.rank &&
      !r.has_more &&
      !r.offset &&
      r.drill == null &&
      r.complete &&
      r.membership_complete &&
      r.group_count === 1 &&
      r.rows.length === 1 &&
      r.rows[0].values.games === 1
    );
  }
  if (code === "reported_team_clock") return !usesInputs(q, clockMetrics);
  if (code === "player_turnovers")
    return !("matchup" in q && q.matchup) && !usesInputs(q, turnoverMetrics);
  return method.has(code);
}

// Use codes even when supporting rows are reordered or the prose is translated.
// An unfamiliar warning stays visible. All method notes remain in What counted.
const scopeMethods = new Set([
  "age",
  "standings_date",
  "equal_games",
  "period_basis",
  "period_link",
  "period_activity",
  "extra_periods",
  "pregame",
  "opposed",
  "game_threshold",
  "percentile",
  "calendar",
  "age_window",
  "roster",
  "prior_appearances",
  "rookie",
  "team_clock",
  "short_window",
  "subtotals",
  "bands",
  "population",
  "season_ratings",
  "full_seasons",
  "defense_direction",
  "separate_samples",
  "qualifications",
  "nonparticipants",
  "rows_settled",
  "common_offset",
]);
export function warningNotes(r: SearchResult, notes = r.notes ?? []) {
  return notes.filter(
    (n) =>
      !routineNote(n, r) && !scopeMethods.has(annotation(r, n)?.code ?? ""),
  );
}
export function cutoffTies(n: string, r: SearchResult) {
  const info = annotation(r, n);
  return (
    "extra_ties" in r &&
    !!r.extra_ties &&
    info?.code === "cutoff_ties" &&
    info.count === r.extra_ties
  );
}

export function coveredRankNote(r: NoteSource, n: string, excluded: number) {
  return (
    excludedNote(r, n, excluded) ||
    tagged(r, n, "rows_settled", "wider_qualification")
  );
}

// Render candidate names, not game identifiers. Keep the original
// identity (including game keys) in the data for drills and downloads.
export function entrants(a: Pick<Facts, "coverage" | "by">, limit?: number) {
  const names = a.coverage.possible ?? [];
  const visible = a.by.includes("game")
    ? names
        .map((label) =>
          label
            .split(" · ")
            .filter((k) => !/^\d{10}$/.test(k))
            .join(" · "),
        )
        .filter(Boolean)
    : names;
  return new Intl.ListFormat("en").format(
    [...new Set(visible)].slice(0, limit),
  );
}

export function conservativeRanks({ source: r, rankingBy: rank }: Facts) {
  if (!rank || !("view" in r)) return false;
  const s = r.request.stages.find((s) => s.name === r.view);
  return s?.rank?.column === rank.key && clockBounds(s);
}

// An excluded observation and a missing denominator are different
// populations. Only identify the cause for every group if the engine
// certifies their intersection, for the same per-minute ranking.
export function missingPlayingTime(a: Facts) {
  const {
    source: r,
    rankingBy: rank,
    coverage: { additional: n },
  } = a;
  if (
    !("view" in r) ||
    !rank?.measure.perMinutes ||
    rank.measure.denominator !== "total_minutes" ||
    !n ||
    !Number.isSafeInteger(n) ||
    n < 1 ||
    r.entrants_missing_minutes !== n ||
    r.entrants_without_value !== n ||
    !conservativeRanks(a)
  )
    return false;
  const stage = r.request.stages.find((s) => s.name === r.view);
  return stage?.kind === "games" && stage.measures.includes("total_minutes");
}

// A possible entrant is a competing group, not an excluded box score.
// Keep the named examples illustrative even when only some scores are missing.
export function possibleAdditions(a: Facts, empty = false, brief = false) {
  const {
    source: r,
    coverage: { additional: n },
    rankingBy: rank,
  } = a;
  const examples = entrants(a, 2);
  if (!n)
    return examples ? "Possible additions include " + examples : undefined;
  const unknown =
    "view" in r &&
    rank &&
    r.request.stages.find((s) => s.name === r.view)?.rank?.column === rank.key
      ? r.entrants_without_value
      : undefined;
  const reason =
    rank &&
    unknown &&
    Number.isSafeInteger(unknown) &&
    unknown > 0 &&
    unknown <= n
      ? " · " +
        (unknown === n && n > 1 ? "All " + unknown : unknown) +
        (unknown === 1 ? " has" : " have") +
        " no verified " +
        rank.measure.label +
        " figure"
      : "";
  // Entrants are absent from the current field. Count split records
  // separately even when they belong to the same person.
  const single = a.by.length === 1 && a.by[0] === a.subject;
  const kind = single
    ? a.subject
    : a.by.includes("game")
      ? "performance"
      : a.by.includes("venue") && a.by.length === 2 && a.by.includes(a.subject)
        ? a.subject + "–venue split"
        : "combination";
  const size = plural(n, "other " + kind);
  const conservative = !empty && conservativeRanks(a);
  if (conservative && rank && missingPlayingTime(a)) {
    if (brief && n > 2)
      return (
        "Unverified minutes prevent rates for " +
        size +
        ". Bounds include all " +
        n +
        ", so the true rank range may be narrower"
      );
    return (
      "Unverified minutes leave " +
      size +
      " without a " +
      rank.measure.label +
      " figure" +
      (examples ? ", including " + examples : "") +
      ". Conservative bounds count " +
      (n > 1 ? "all " + n : "that group") +
      ". The actual rank range may be narrower"
    );
  }
  return (
    (empty
      ? plural(n, kind) + " could qualify"
      : conservative
        ? "Conservative bounds include " + size
        : size + (rank ? " could enter the ranking" : " could qualify")) +
    (examples ? ", including " + examples : "") +
    reason +
    (conservative ? " · The actual rank range may be narrower" : "")
  );
}

// Add up only a complete, disjoint explanation of the excluded records.
// An unknown or differently scoped warning must stay on the answer.
export function exclusionSummary(a: Facts) {
  const {
    source: r,
    coverage: { excluded },
  } = a;
  if (!excluded) return;
  const parts = new Map<string, { n: string; count: number; key?: string }>();
  for (const n of a.notes) {
    const m = annotation(r, n);
    if (
      !m ||
      !["excluded_conditions", "excluded_clock", "excluded_group"].includes(
        m.code,
      )
    )
      continue;
    if (
      !m.count ||
      !Number.isSafeInteger(m.count) ||
      m.count < 1 ||
      parts.has(m.code)
    )
      return;
    if (
      m.code === "excluded_group" &&
      (!m.key ||
        !m.key
          .split(",")
          .every(
            (k) =>
              a.by.includes(k) &&
              [
                "role",
                "position",
                "division",
                "conference",
                "round",
                "series",
              ].includes(k),
          ))
    )
      return;
    parts.set(m.code, { n, count: m.count, key: m.key });
  }
  const clock = parts.get("excluded_clock"),
    conditions = parts.get("excluded_conditions"),
    group = parts.get("excluded_group");
  if (
    (!clock && !group) ||
    (clock?.count ?? 0) + (conditions?.count ?? 0) + (group?.count ?? 0) !==
      excluded
  )
    return;
  return {
    lines: [...parts.values()].map((x) => x.n),
    text:
      plural(excluded, a.subject + "-game record") +
      " excluded · " +
      [
        clock && clock.count + " without verified time",
        group &&
          group.count +
            " without a verified " +
            new Intl.ListFormat("en", { type: "disjunction" }).format(
              group.key!.split(","),
            ),
        conditions && conditions.count + " unresolved",
      ]
        .filter(Boolean)
        .join(", "),
  };
}

export function coveredOrderNote(
  r: NoteSource,
  n: string,
  excluded?: number,
  additional?: number | null,
) {
  const info = annotation(r, n);
  return (
    (excluded &&
      (coveredRankNote(r, n, excluded) ||
        (info?.code === "excluded_clock" && info.count === excluded))) ||
    additionsNote(r, n, additional) ||
    tagged(
      r,
      n,
      "provisional_order",
      "provisional_rank",
      "top_membership",
      "verified_ties",
    )
  );
}

// Rest uses the team schedule in this competition, not an individual's
// last appearance. The contract may omit a game without identifying it.
export function missingRest(steps: Step[], missing: string[] = []) {
  const has = (stat: string) =>
    missing.includes(stat) || steps.some((t) => "stat" in t && t.stat === stat);
  if (has("rest_advantage"))
    return "Rest cannot be compared in either team’s first game of the competition.";
  if (has("rest"))
    return "Rest uses the team’s schedule. Its first game has no earlier game in this competition to check.";
}
