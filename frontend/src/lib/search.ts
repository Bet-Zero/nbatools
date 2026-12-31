import type { PeriodScope } from "../api/study";
import { describeLine } from "./statLines";
import { dateSpan } from "./displayDates";
import {
  contexts,
  periods,
  sequences,
  sources,
  dimensions,
  metricLabels,
  type GameRequest,
  type GameResult,
  type Matchup,
  type WinRank,
  type Metric,
  type Step,
} from "../api/search";

export const calculationLabels = {
  average: "Per game",
  total: "Total",
  count: "Count",
  games: "Game log",
  high: "High",
  low: "Low",
  rate: "Rate",
  record: "Win–loss record",
  wins: "Wins",
  losses: "Losses",
  distinct_games: "Distinct NBA games",
  team_games: "Team games",
  distinct_players: "Distinct players",
  series_wins: "Series won",
  series_losses: "Series lost",
  series_count: "Completed series",
  titles: "Championships",
  appearances: "Seasons with appearances",
  drought: "Longest playoff drought",
};

export function calculationLabel(
  calculation: GameRequest["calculation"],
  period?: GameRequest["period"],
  metric?: Metric,
) {
  if (calculation === "average" && metric && winContext.has(metric))
    return "Average per team game";
  if (calculation === "high" || calculation === "low") {
    const basis =
      period === "OT" ? "Overtime game" : period ? "Period" : "Game";
    return basis + " " + calculation;
  }
  if (period && calculation === "average")
    return period === "OT" ? "Per OT game" : "Per period";
  return calculationLabels[calculation];
}
export const groupLabels = {
  ...dimensions,
  player_venue: "Player and venue",
  all: "All matches",
};

export const ratings = new Set<Metric>([
  "off_rating",
  "def_rating",
  "net_rating",
  "pace",
]);
export const advanced = new Set<Metric>([
  "usg_pct",
  "ast_pct",
  "reb_pct",
  "tov_pct",
]);
// Show the basis of the returned rate. Only the engine evaluates these measures.
export const rateBasis: Partial<Record<Metric, string>> = {
  fta_rate: "Free throws attempted / field goals attempted",
  fg_pct: "Field goals made / attempted",
  fg3_pct: "Threes made / attempted",
  ft_pct: "Free throws made / attempted",
  efg_pct: "Field goals made plus half of threes made / field goal attempts",
  ts_pct: "Points / twice the sum of FGA and 0.44 × FTA",
  win_pct: "Wins / decided team games",
  usg_pct:
    "Player actions / (minute share × team actions). Minute share is player minutes / (team minutes ÷ 5)",
  ast_pct: "Assists / teammate field goals estimated from minute share",
  reb_pct: "Rebounds / rebounds by both teams adjusted for minutes",
  tov_pct: "Turnovers / player actions",
};
export const canSetAttempts = new Set<Metric>([
  "fg_pct",
  "fg3_pct",
  "ft_pct",
  "efg_pct",
  "fta_rate",
]);
export const rates = new Set<Metric>([
  ...canSetAttempts,
  ...advanced,
  "ts_pct",
  "win_pct",
]);
export const winContext = new Set<Metric>(["standing_pct", "pregame_pct"]);
export const percentages = new Set<Metric>([...rates, ...winContext]);
export const playerOnly = new Set<Metric>([
  "plus_minus",
  "game_score",
  "double_double",
  "triple_double",
  "experience_years",
  ...advanced,
]);
export const postseason = new Set<GameRequest["calculation"]>([
  "series_wins",
  "series_losses",
  "series_count",
  "titles",
  "drought",
]);
export const individual = new Set(["role", "position", "rookie"]);
export const independent = new Set<GameRequest["calculation"]>([
  "games",
  "count",
  "wins",
  "losses",
  "record",
  "distinct_games",
  "team_games",
  "distinct_players",
  "appearances",
  ...postseason,
]);
export const negative = new Set<Metric>([
  "game_score",
  "margin",
  "final_margin",
  "plus_minus",
  "rest_advantage",
  "net_rating",
]);

export function groups(request: GameRequest) {
  const by = request.group_by;
  return Array.isArray(by)
    ? by
    : by === "all"
      ? []
      : by === "player_venue"
        ? (["player", "venue"] as const)
        : [by];
}

/** Group rows page independently of supporting game logs. A single requested
 * game list already contains a bounded first slice supplied by the server. */
export function shownLog(result: GameResult) {
  const group = result.rows[0];
  const preview = result.drill == null;
  if (
    preview &&
    (result.request.calculation !== "games" || result.group_count !== 1)
  )
    return null;
  if (!group || !Array.isArray(group.value)) return null;
  return { group, games: group.value, preview };
}

type Names = GameResult["identities"];
export function teamName(names: Names, id: number) {
  return names?.teams.find((t) => t.id === id)?.abbr || String(id);
}
export function rankedScope(rule: WinRank, date?: string | null) {
  const clock =
    rule.clock === "final"
      ? "using the final standings"
      : rule.clock === "entering"
        ? "entering each game"
        : "as of " + date;
  return (
    (rule.order === "desc" ? "Top " : "Bottom ") +
    rule.size +
    " by league win percentage " +
    clock +
    " · Cutoff ties included"
  );
}
export const matchupStat = (key: string) =>
  key === "double_double" || key === "triple_double" || key === "game_score"
    ? metricLabels[key]
    : key === "plus_minus"
      ? "±"
      : key.replace("fg3m", "3PM").replace("fg3a", "3PA").toUpperCase();
export function matchupSide(m: Extract<Matchup, { kind: "frequency" }>) {
  const stat = (key: string) =>
    key === "fg3m"
      ? "made threes"
      : key === "reb"
        ? "rebounds"
        : matchupStat(key);
  const difference = (amount = 1, exact = false) =>
    exact
      ? "exactly " + amount + " "
      : amount > 1
        ? "at least " + amount + " "
        : "";
  const second = m.lose || m.also_more;
  return (
    difference(m.margin, m.exact_margin) +
    m.direction +
    " " +
    stat(m.stat) +
    (second
      ? " and " +
        difference(m.secondary_margin, m.exact_secondary) +
        (m.lose ? "fewer " : "more ") +
        stat(second)
      : "")
  );
}
export function namesFor(
  ids: number[],
  kind: "players" | "teams",
  names?: Names,
) {
  return ids
    .map(
      (id) => names?.[kind]?.find((item) => item.id === id)?.name || "#" + id,
    )
    .join(", ");
}

export function metricLabel(metric: Metric, period?: PeriodScope | null) {
  if (period && metric === "margin") return "Period margin";
  if (period && metric === "abs_margin") return "Period margin (absolute)";
  return metricLabels[metric];
}

const asPercent = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumSignificantDigits: 17,
  useGrouping: false,
});

function threshold(metric: Metric, value?: number | null) {
  if (value == null || !percentages.has(metric)) return value;
  return advanced.has(metric) ? value + "%" : asPercent.format(value);
}

// Period filters run before a game's ordered steps. A player's latest
// appearances in that period need not be their latest full games.
export function windowSample(
  n: number,
  period?: PeriodScope | null,
  team = false,
) {
  const unit =
    period === "OT"
      ? "OT game"
      : period && !team
        ? period + " appearance"
        : "game";
  return n + " " + unit + (n === 1 ? "" : "s");
}

export function describeStep(
  step: Step,
  names?: Names,
  period?: PeriodScope | null,
  team = false,
): string {
  if ("field" in step)
    return [
      step.side === "opponent" && "Opponent",
      contexts[step.field].label,
      step.value,
    ]
      .filter(Boolean)
      .join(" ");
  if ("wl" in step) return step.wl === "W" ? "Wins" : "Losses";
  if ("last" in step) return "Last " + windowSample(step.last, period, team);
  if ("venue" in step) return step.venue;
  if ("op" in step)
    return (
      (step.op === "not" ? "Exclude " : "") +
      "(" +
      step.conditions
        .map((child) => describeStep(child, names, period))
        .join(step.op === "or" ? " OR " : " AND ") +
      ")"
    );
  if ("ids" in step)
    return (
      (step.side === "team" ? "Team " : "Opponent ") +
      namesFor(step.ids, "teams", names)
    );
  if ("player_id" in step)
    return [
      step.side === "opponent" ? "Opponent" : "Team",
      step.state === "missed" ? "games missed by" : (step.state ?? "with"),
      namesFor([step.player_id], "players", names),
      step.reason === "reported_rest" && "(reported rest)",
      step.conditions
        ?.map((child) => describeStep(child, names, period))
        .join(" AND "),
    ]
      .filter(Boolean)
      .join(" ");
  const low = threshold(step.stat, step.min_value);
  const high = threshold(step.stat, step.max_value);
  const bounds =
    low == null
      ? (step.strict_max ? "< " : "≤ ") + high
      : high == null
        ? (step.strict_min ? "> " : "≥ ") + low
        : step.max_value === step.min_value &&
            !step.strict_min &&
            !step.strict_max
          ? "= " + low
          : (step.strict_min ? "(" : "[") +
            low +
            ", " +
            high +
            (step.strict_max ? ")" : "]");
  const owner =
    step.owner === "team"
      ? "Team "
      : step.owner === "opponent"
        ? "Opponent "
        : "";
  return owner + metricLabel(step.stat, period) + " " + bounds;
}

export function seasonSpan({
  season,
  end_season,
}: Pick<GameRequest, "season" | "end_season">) {
  return end_season && end_season !== season
    ? season + " through " + end_season
    : season;
}

/** The opponent OR is a reciprocal appearance check only for exactly
 * these two players. A performance condition or roster state changes it. */
export function opposingPair(request: GameRequest, step: Step) {
  const ids = request.player_ids;
  return (
    (request.subject ?? "player") === "player" &&
    ids?.length === 2 &&
    "op" in step &&
    step.op === "or" &&
    step.conditions.length === ids.length &&
    ids.every((id) =>
      step.conditions.some(
        (s) =>
          "player_id" in s &&
          s.player_id === id &&
          s.side === "opponent" &&
          (s.state ?? "with") === "with" &&
          !s.conditions?.length &&
          !s.reason,
      ),
    )
  );
}

export function splitPhrase(q: GameRequest) {
  return q.split_difference === "with_minus_without"
    ? "With minus without"
    : q.split_difference === "without_minus_with"
      ? "Without minus with"
      : "With and without";
}
export function describeScope(
  request: GameRequest,
  names?: Names,
  identified = false,
  includeMeasures = !identified,
  featured?:
    | "streak"
    | "calendar"
    | "game"
    | "split"
    | "breakdown"
    | "opponent",
): string {
  const team = request.subject === "team";
  const by = groups(request);
  return [
    seasonSpan(request) + " " + request.season_type.toLowerCase(),
    request.period === "OT"
      ? "All overtime periods per game"
      : request.period && periods[request.period],
    request.court_minutes
      ? "Matched rotations"
      : request.basis && request.basis !== "game" && sources[request.basis],
    ...(featured === "calendar"
      ? [dateSpan(request.start_date, request.end_date)]
      : [
          request.start_date && "From " + request.start_date,
          request.end_date && "Through " + request.end_date,
        ]),
    request.court_minutes && request.player_ids?.length === 2
      ? namesFor([request.player_ids[0]], "players", names) +
        (request.court_minutes === "together"
          ? " on court with "
          : " on court without ") +
        namesFor([request.player_ids[1]], "players", names)
      : identified && !team
        ? ""
        : request.player_ids?.length
          ? (request.basis === "lineup" ? "Includes " : "") +
            namesFor(request.player_ids, "players", names)
          : !team && !request.team_ids
            ? "All players"
            : "",
    identified && team
      ? ""
      : request.team_ids?.length
        ? request.matchup && names
          ? request.team_ids.map((id) => teamName(names, id)).join(", ")
          : namesFor(request.team_ids, "teams", names)
        : team &&
          (request.matchup?.kind === "matrix" && request.matchup.ranking
            ? rankedScope(request.matchup.ranking, request.end_date)
            : "All teams"),
    featured !== "opponent" &&
      request.opponent_ids?.length &&
      "vs " + namesFor(request.opponent_ids, "teams", names),
    request.game_ids?.length && "Games " + request.game_ids.join(", "),
    request.steps
      .map((step) =>
        opposingPair(request, step)
          ? "Head to head · Both appeared for opposing teams"
          : describeStep(step, names, request.period, team),
      )
      .join(" → "),
    featured !== "streak" && request.sequence && sequences[request.sequence],
    request.width &&
      request.width +
        " games · " +
        (request.overlap === false ? "No overlap" : "Overlap allowed"),
    featured !== "split" &&
      request.split_by_player &&
      splitPhrase(request) +
        " " +
        namesFor([request.split_by_player], "players", names),
    request.matchup?.kind === "matrix"
      ? request.matchup.pair
        ? "Meetings between " +
          request.matchup.pair.map((id) => teamName(names, id)).join(" and ")
        : "Records against one another"
      : request.matchup?.kind === "frequency"
        ? [
            (request.matchup.denominator === "all"
              ? "Share of finals won by the side with "
              : request.group_by === "team"
                ? "Team records with "
                : "Win rate for the side with ") + matchupSide(request.matchup),
            request.matchup.band &&
              request.matchup.band.toUpperCase() +
                " difference at " +
                request.matchup.cuts.join(", "),
            request.matchup.denominator === "all"
              ? "All finals"
              : "Qualifying finals",
          ]
            .filter(Boolean)
            .join(" · ")
        : null,
    request.analysis && describeLine(request.analysis, includeMeasures),
    request.minimum > 1
      ? "Min. " +
        request.minimum +
        (request.period === "OT"
          ? " overtime games per "
          : request.period
            ? " periods per "
            : " games per ") +
        (request.sequence && request.sequence !== "rolling"
          ? "streak"
          : (team ? "team" : "player") +
            (by.some((k) => k === "season") ? " per season" : "") +
            (request.basis === "on_off" && !request.court_minutes
              ? " on and off"
              : ""))
      : "",
    request.min_attempts &&
      "Min. " +
        request.min_attempts +
        " attempts" +
        (request.sequence === "rolling"
          ? " per window"
          : request.sequence
            ? " per streak"
            : ""),
    !featured &&
    !request.matchup &&
    request.group_by !== (request.subject ?? "player")
      ? by.length
        ? "By " + by.map((dim) => dimensions[dim].toLowerCase()).join(" and ")
        : "All matches"
      : "",
    featured !== "game" && request.rank
      ? request.rank === "asc"
        ? "Lowest first"
        : "Highest first"
      : "",
    (featured !== "game" || (request.limit ?? 0) > 1) && request.limit
      ? request.include_ties
        ? "Through rank " + request.limit + " including ties"
        : "Display limit " + request.limit
      : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

export function describeRequest(request: GameRequest, names?: Names) {
  if (request.matchup) return describeScope(request, names);
  if (request.analysis) return "Stat lines · " + describeScope(request, names);
  return [
    ...(independent.has(request.calculation)
      ? []
      : [metricLabel(request.metric, request.period)]),
    calculationLabel(request.calculation, request.period, request.metric),
    describeScope(request, names),
  ].join(" · ");
}

export function seasonName(year: number) {
  return String(year) + "-" + String(year + 1).slice(-2);
}

export function currentSeasonYear(nowAt = new Date()) {
  const now = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/Detroit",
    year: "numeric",
    month: "numeric",
  }).formatToParts(nowAt);
  const part = (key: string) =>
    Number(now.find((item) => item.type === key)?.value);
  return part("year") - (part("month") < 8 ? 1 : 0);
}

export function newRequest(): GameRequest {
  return {
    season: seasonName(currentSeasonYear()),
    season_type: "Regular Season",
    steps: [],
    metric: "pts",
    calculation: "average",
    minimum: 1,
    group_by: "player",
    rank: "desc",
  };
}
