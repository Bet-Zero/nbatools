import { sourceCutoff } from "../../lib/studyGames";
import { seasonLabel, coveredSeason } from "../../lib/displayDates";
import catalog from "../../api/statLines.json";
import { keyFor } from "../../lib/statLines";
import type { Facts } from "./answer";
import type { GameRequest, Sample, Metric } from "../../api/search";
import { type GameResult } from "../../api/search";
import { sampleKeys } from "../../lib/search";
import {
  shotCounts,
  amount,
  basketballNumber,
  displayUnit,
  plural,
} from "../../lib/resultDisplay";
import { timeLabel } from "../../lib/groupDisplay";
import { clubName, dateCondition, dateSpan, sampleParts } from "./gameScope";
import { boxAverage, boxCount, shot, verifiedShots } from "./linePhrase";
import { sampleCount } from "./split";

export const attempts = (metric: string) =>
  metric === "ft_pct"
    ? "free throws"
    : metric === "fg3_pct"
      ? "threes"
      : "field goals";
// A breakdown describes the entire qualified sample. After selecting a
// group it describes only that row's sample, even on a later page of games.
// Never sum a page, average month averages, or infer a record from endpoints.
function measure(r: GameResult, s: GameResult["qualified"]) {
  return aggregate(r.request, displayUnit(r), s);
}
export type Totals = Pick<
  Sample,
  | "total"
  | "average"
  | "wins"
  | "losses"
  | "games"
  | "teams"
  | "team_games"
  | "numerator"
  | "denominator"
  | "totals"
>;
export function aggregate(
  q: Pick<GameRequest, "metric" | "calculation" | "subject">,
  unit: string,
  s: Totals,
) {
  const { wins: w, losses: l, total, average, numerator, denominator } = s;
  if (
    q.calculation === "record" &&
    typeof w === "number" &&
    typeof l === "number" &&
    Number.isSafeInteger(w) &&
    Number.isSafeInteger(l) &&
    w >= 0 &&
    l >= 0 &&
    w + l === s.games &&
    s.team_games === s.games &&
    s.teams === 1
  ) {
    const value = w + "–" + l;
    return {
      value,
      unit,
      raw: w / (w + l),
      phrase: (q.subject === "team" ? " went " : "’s team went ") + value,
    };
  }
  if (q.calculation === "rate" && shot[q.metric] && average != null) {
    const credits = [numerator, denominator];
    if (!verifiedShots(credits, average)) return;
    const key = keyFor(q.metric, "rate");
    if (
      !key ||
      catalog[key].inputs.some(
        (input, i) =>
          s.totals && input in s.totals && s.totals[input] !== credits[i],
      )
    )
      return;
    const value = basketballNumber(average, true);
    return {
      value,
      unit,
      raw: average,
      phrase: " shot " + value + " " + shot[q.metric],
      basis: shotCounts(q.metric, amount(credits[0]), amount(credits[1])),
    };
  }
  if (
    total == null ||
    !Number.isFinite(total) ||
    s.totals?.[q.metric] !== total
  )
    return;
  if (
    q.calculation === "total" ||
    (q.calculation === "average" && s.games === 1 && average === total)
  ) {
    const count = boxCount(q.metric, total);
    if (count)
      return {
        value:
          q.calculation === "total" ? amount(total) : basketballNumber(total),
        unit,
        raw: total,
        phrase: count.verb + count.figure,
      };
  }
  if (
    q.calculation === "average" &&
    average != null &&
    Number.isFinite(average) &&
    s.games &&
    average === total / s.games
  ) {
    const value = basketballNumber(average);
    const action = boxAverage(q.metric, value);
    const phrase = action && action.verb + action.figure;
    if (phrase) return { value, unit, raw: average, phrase };
  }
}

function selectedLabel(r: GameResult) {
  const {
    request: q,
    rows: [row],
  } = r;
  const [subject, key] = sampleKeys(q);
  const games = row.value;
  if (
    sampleKeys(q).length !== 2 ||
    subject !== (q.subject ?? "player") ||
    row.group?.[subject] !==
      (subject === "team" ? row.team_id : row.player_id) ||
    !Array.isArray(games) ||
    !games.length ||
    games.length !== row.game_ids.length ||
    games.some(
      (g, i) =>
        g.game_id !== row.game_ids[i] ||
        (subject === "team"
          ? g.team_id !== row.team_id
          : g.player_id !== row.player_id),
    )
  )
    return;
  const group = row.group?.[key];
  if (
    key === "month" &&
    typeof group === "string" &&
    /^\d{4}-(0[1-9]|1[0-2])$/.test(group) &&
    [
      row.sample.start_date,
      row.sample.end_date,
      ...games.map((g) => g.game_date),
    ].every((d) => d?.slice(0, 7) === group)
  )
    return timeLabel(key, group);
  if (
    key === "season" &&
    typeof group === "string" &&
    /^\d{4}-\d{2}$/.test(group) &&
    group >= q.season &&
    group <= (q.end_season ?? q.season) &&
    games.every((g) => g.stats?.season === group)
  )
    return timeLabel(key, group);
  if (
    key === "opponent" &&
    typeof group === "number" &&
    games[0].opponent_team_abbr &&
    games.every(
      (g) =>
        g.opponent_team_id === group &&
        g.opponent_team_abbr === games[0].opponent_team_abbr,
    )
  )
    return "vs " + games[0].opponent_team_abbr;
}

export function groupSample(r: GameResult, who: string) {
  const {
    request: q,
    rows: [row],
    drill,
  } = r;
  const selected = drill != null;
  const s = selected ? row.sample : r.qualified;
  const team = q.subject === "team",
    ids = team ? q.team_ids : q.player_ids;
  // A named single measure can carry exactly the same qualified
  // population as the scalar. A floor, group test, second output or
  // rank changes that claim, even when this page looks identical.
  const { analysis } = q;
  const n = s.games;
  if (
    !n ||
    n !== s.performances ||
    q.sequence ||
    q.period ||
    q.minimum > 1 ||
    q.min_attempts ||
    q.limit ||
    q.rank ||
    (analysis &&
      (!r.complete ||
        r.membership_complete === false ||
        r.display_complete === false ||
        analysis.measures.length !== 1 ||
        analysis.measures[0] !== keyFor(q.metric, q.calculation) ||
        analysis.rank_by ||
        analysis.top ||
        analysis.minimums.length ||
        analysis.having.length ||
        analysis.within.length)) ||
    ids?.length !== 1 ||
    (team ? s.teams : s.players) !== 1 ||
    r.rows.some((x) => (team ? x.team_id : x.player_id) !== ids[0]) ||
    // With no post-selection cuts, these are two accounts of the
    // same games. Do not choose between contradictory primary figures.
    (!selected &&
      (n !== r.matched.games ||
        n !== r.matched.performances ||
        (
          [
            "average",
            "total",
            "numerator",
            "denominator",
            "wins",
            "losses",
          ] as const
        ).some((k) => r.matched[k] !== undefined && s[k] !== r.matched[k])))
  )
    return;
  const m = measure(r, s);
  if (!m) return;
  const by = sampleKeys(q)
    .filter((k) => k !== (q.subject ?? "player"))
    .join();
  const summary = groupDescription(
    q,
    r.identities,
    m,
    who,
    n,
    by,
    r.group_count,
    sourceCutoff(r),
    selected,
  );
  if (!summary || summary.kind === "overall") return summary;
  if (drill == null) return;
  const label = selectedLabel(r);
  if (
    !label ||
    r.rows.length !== 1 ||
    drill < 0 ||
    drill >= r.group_count ||
    row.answer_value !== m.raw
  )
    return;
  return { ...summary, heading: label };
}

function groupDescription(
  q: Pick<
    GameRequest,
    | "subject"
    | "player_ids"
    | "team_ids"
    | "opponent_ids"
    | "game_ids"
    | "start_date"
    | "end_date"
    | "steps"
    | "season"
    | "end_season"
    | "season_type"
    | "calculation"
  >,
  identities: GameResult["identities"],
  m: NonNullable<ReturnType<typeof aggregate>>,
  who: string,
  n: number,
  by: string,
  group_count: number,
  cutoff: string | undefined,
  selected = false,
) {
  const team = q.subject === "team";
  const title =
    (team ? clubName(who).replace(/^the /, "The ") : who) +
    m.phrase +
    (!selected && m.basis ? " (" + m.basis + ")" : "");
  const parts =
    !q.opponent_ids?.length &&
    (!selected || (!q.start_date && !q.end_date)) &&
    !q.game_ids?.length &&
    !(team ? q.player_ids : q.team_ids)?.length &&
    sampleParts(q.steps, { identities });
  if (!parts)
    return selected
      ? undefined
      : {
          kind: "overall" as const,
          line: title + " in " + plural(n, "qualifying game"),
        };
  const counted = [sampleCount(n, parts.noun), parts.suffix]
    .filter(Boolean)
    .join(" ");
  const field =
    !selected && by === "opponent"
      ? " against " + plural(group_count, "opponent")
      : "";
  const line = title + " in " + counted + field;
  if (selected) {
    const when = by === "season" ? q.season_type.toLowerCase() : seasonLabel(q);
    return {
      kind: "selection" as const,
      who,
      scope: counted + " · " + when,
      sentence: line + " during the " + when + ".",
      measure: m,
    };
  }
  const value = m.value + (q.calculation === "record" ? "" : " " + m.unit);
  const dates = dateCondition(q);
  return {
    kind: "overall" as const,
    line: line + (dates ? " " + dates : ""),
    dates,
    context: [
      "Overall",
      value + " in " + counted + field,
      m.basis,
      dateSpan(q.start_date, q.end_date),
      coveredSeason(q, cutoff),
    ]
      .filter(Boolean)
      .join(" · "),
  };
}

// Only complete, disjoint game identities carrying exact box credits can
// supply a missing total. A ratio pools makes and attempts, never game rates.
export function pooled(
  points: {
    raw: number | null;
    numerator?: number | null;
    denominator?: number | null;
  }[],
  metric: Metric,
  shooting: boolean,
  games = points.length,
): Totals {
  const total = shooting ? null : points.reduce((sum, x) => sum + x.raw!, 0);
  const numerator = shooting
    ? points.reduce((sum, x) => sum + x.numerator!, 0)
    : null;
  const denominator = shooting
    ? points.reduce((sum, x) => sum + x.denominator!, 0)
    : null;
  return {
    games,
    total,
    totals: { [metric]: total },
    numerator,
    denominator,
    average:
      total != null
        ? total / games
        : denominator
          ? numerator! / denominator
          : null,
  };
}

// A one-subject partition has a single month, season or opponent per
// qualifying game. Only exact credits from its entire verified population
// can replace an absent source total. Never average the displayed means.
export function partitionOverview(
  a: Facts,
  key: "month" | "season" | "opponent" | "split",
  who: string,
) {
  const {
    source: r,
    scope: q,
    measures: [m],
  } = a;
  if (
    !q ||
    !m ||
    !a.whole ||
    !a.complete ||
    a.period ||
    a.rank ||
    a.floors.length ||
    a.having.length ||
    a.measures.length !== 1 ||
    m.perMinutes ||
    m.derived ||
    m.outcome ||
    a.unresolved.length
  )
    return;
  if ("calculation" in q) {
    if (
      q.minimum > 1 ||
      q.min_attempts ||
      (q.analysis
        ? q.analysis.top ||
          q.analysis.within.length ||
          q.analysis.measures.length !== 1 ||
          q.analysis.measures[0] !== m.key
        : key !== "split" || q.metric !== m.metric || m.key !== "primary")
    )
      return;
  } else if (
    q.compute?.length ||
    q.grid ||
    q.subtotals?.length ||
    q.window ||
    q.member ||
    q.boundary ||
    q.opposed ||
    q.shots
  )
    return;
  const games = a.rows.reduce((n, x) => n + x.games!, 0);
  if ("view" in r) {
    const stage = r.stages.find((s) => s.name === r.view);
    if (
      !stage ||
      !stage.complete ||
      !stage.membership_complete ||
      stage.groups !== a.rows.length ||
      !stage.excluded ||
      Object.values(stage.excluded).some((n) => n !== 0)
    )
      return;
  } else if (
    games !== r.matched.games ||
    games !== r.qualified.games ||
    games !== r.qualified.performances ||
    games !== r.matched.performances ||
    a.rows.some((x) => x.ids?.length !== x.games) ||
    new Set(a.rows.flatMap((x) => x.ids)).size !== games
  )
    return;
  const credited = creditSummary(a, games, key);
  if (!credited) return;
  const { calculation, measure } = credited;
  const summary = groupDescription(
    { ...q, calculation, steps: a.steps },
    a.identities,
    measure,
    who,
    games,
    key,
    r.group_count,
    a.coverage.cutoff,
  );
  if (summary?.kind === "overall") return summary;
}

// Both a complete partition and one inspected row have aggregate credits.
// The games visible in a drill never become an input to this calculation.
function creditSummary(a: Facts, games: number, key?: string) {
  const [m] = a.measures;
  if (!m || m.perMinutes || m.derived || m.outcome || m.combination) return;
  const metric = m.metric as Metric;
  const shooting = m.basis === "fraction" && !!shot[metric];
  const units = m.basis === "average" || m.basis === "total";
  if (!shooting && (!units || m.metric === "minutes")) return;
  const credits = [];
  for (const x of a.rows) {
    if (
      !x.dates ||
      (key === "month" &&
        !x.dates.every((d) => d.slice(0, 7) === x.groups.month))
    )
      return;
    const v = x.values[m.key];
    if (!x.games) return;
    if (shooting && v.noAttempts && x.certain) {
      credits.push({ raw: null, numerator: 0, denominator: 0 });
      continue;
    }
    if (v.uncertain || v.raw == null) return;
    if (shooting) {
      if (!verifiedShots(v.inputs, v.raw)) return;
      credits.push({
        raw: v.raw,
        numerator: v.inputs[0],
        denominator: v.inputs[1],
      });
    } else {
      const n = m.basis === "average" ? x.games : 1;
      const total = Math.round(v.raw * n);
      if (!Number.isSafeInteger(total) || total < 0 || total / n !== v.raw)
        return;
      credits.push({ raw: total });
    }
  }
  const calculation: "average" | "rate" | "total" = shooting
    ? "rate"
    : m.basis === "total"
      ? "total"
      : "average";
  const measure = aggregate(
    { metric, calculation, subject: a.subject },
    m.label,
    pooled(credits, metric, shooting, games),
  );
  if (!measure) return;
  return { calculation, measure };
}

// Called after checking the drill identity, dates and supporting records.
// Keep each protocol's independent aggregate proof. Use the same scope,
// denominator and action as on the parent breakdown.
export function inspectionLine(a: Facts, key?: string, label?: string) {
  const {
    source: r,
    scope: q,
    rows: [x],
  } = a;
  if (
    !q ||
    !x?.games ||
    !a.complete ||
    !x.certain ||
    a.period ||
    a.rank ||
    a.unresolved.length ||
    a.floors.length ||
    a.having.length ||
    a.measures.length !== 1 ||
    (key && !["opponent", "month", "season"].includes(key))
  )
    return;
  if (!("view" in r) && key) {
    const selected = groupSample(r, x.name);
    if (selected?.kind === "selection") return selected;
    return;
  }
  if (
    "kind" in q
      ? q.window || q.compute?.length
      : q.minimum > 1 ||
        q.min_attempts ||
        q.split_by_player ||
        q.limit ||
        q.sequence ||
        q.analysis?.top ||
        q.calculation === "games"
  )
    return;
  const credited = creditSummary(a, x.games, key);
  if (!credited) return;
  const { calculation, measure } = credited;
  if (measure.raw !== x.values[a.measures[0].key].raw) return;
  const summary = groupDescription(
    { ...q, steps: a.steps, calculation },
    a.identities,
    measure,
    x.name,
    x.games,
    key ?? "",
    r.group_count,
    a.coverage.cutoff,
    true,
  );
  if (summary?.kind === "selection") return { ...summary, heading: label };
}
