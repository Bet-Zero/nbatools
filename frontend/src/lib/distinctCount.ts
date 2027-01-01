import { seasonLabel } from "./displayDates";
import { perGameLabels } from "../api/metricTerms";
import { sampleKeys } from "./search";
import type { StudyRequest, StudyResult } from "../api/study";
import catalog from "../api/statLines.json";
import { aggregateThreshold } from "./statLines";
import { studyTeam } from "./studyTeams";

// Game totals can be unsettled even after the engine has proved
// the full set of qualifying subjects.
export function certifiedMembers(r: StudyResult) {
  const [stage] = r.request.stages;
  const source = r.stages.find((s) => s.name === stage.name);
  return (
    !!source &&
    source.membership_complete === true &&
    source.additional_possible_groups !== null &&
    r.additional_possible_groups !== null &&
    !source.additional_possible_groups &&
    source.rank_complete !== false &&
    r.membership_complete === true &&
    !r.possible_entrants?.length &&
    !r.withheld?.length &&
    !r.additional_possible_groups
  );
}

// Exactly one source record per member and period. Counting rows
// is equivalent to counting distinct identities only at this grain.
export function cohort(q: StudyRequest) {
  const [games, count] = q.stages;
  if (games.kind !== "games") return;
  const subject: "team" | "player" = games.subject ?? "player";
  const who = subject === "team" ? "Teams" : "Players";
  if (
    q.stages.length !== 2 ||
    count.kind !== "summary" ||
    count.source !== games.name ||
    !count.metrics.length ||
    count.having?.length ||
    count.compute?.length ||
    count.rank ||
    (games.basis ?? "game") !== "game" ||
    games.window ||
    games.boundary ||
    games.member ||
    games.period ||
    games.shots ||
    games.bands?.length ||
    games.grid ||
    games.opposed ||
    games.rank ||
    games.compute?.length ||
    games.subtotals?.length ||
    games.minimums?.length ||
    games.player_ids?.length ||
    games.game_ids?.length ||
    games.team_ids?.length ||
    games.start_date ||
    games.end_date ||
    !games.having?.length
  )
    return;
  const monthly = count.by.join() === "month";
  if (
    (count.by.length && !monthly) ||
    sampleKeys(games).join() !== (monthly ? subject + ",month" : subject) ||
    !games.having.every((t) => games.measures.includes(t.column)) ||
    (monthly && subject === "team")
  )
    return;
  // Auxiliary measures (for example losses alongside wins) are not
  // additional conditions. Only the actual predicates qualify a member.
  const shots: Record<string, string> = {
    fg_pct: "from the field",
    fg3_pct: "from three",
    ft_pct: "from the line",
  };
  const [test] = games.having;
  const shooting =
    games.having.length === 1 && Object.hasOwn(shots, test.column);
  const averaged = games.having.every(
    (t) => catalog[t.column as keyof typeof catalog]?.calculation === "average",
  );
  const terms = games.having.map((t) => {
    const stat = catalog[t.column as keyof typeof catalog];
    if (!stat || typeof t.value !== "number" || !Number.isFinite(t.value))
      return;
    const compared = (n: string) =>
      ({
        ge: "at least ",
        gt: "more than ",
        le: "at most ",
        lt: "less than ",
        eq: "exactly ",
        ne: "anything but ",
      })[t.op] + n;
    if (stat.unit === "fraction") {
      const pct = compared(Number((100 * t.value).toPrecision(15)) + "%");
      return shooting ? pct + " " + shots[t.column] : stat.label + " of " + pct;
    }
    if (["wins", "losses", "games"].includes(t.column))
      return (
        (t.op === "ge" ? t.value + "+" : compared(String(t.value))) +
        " " +
        t.column
      );
    return aggregateThreshold(t);
  });
  if (terms.some((t) => !t)) return;
  const action = averaged ? " averaged " : shooting ? " shot " : " had ";
  const label =
    who + (averaged ? " averaging " : shooting ? " shooting " : " with ");
  const teams = (games.opponent_ids ?? []).map((id) => studyTeam(id, games));
  if (teams.some((t) => !t)) return;
  const against = teams.length
    ? " against " +
      new Intl.ListFormat("en", { type: "disjunction" }).format(
        teams as string[],
      )
    : "";
  let venue = "",
    outcome = "";
  for (const step of games.steps ?? []) {
    if ("wl" in step && !outcome) outcome = step.wl === "W" ? "wins" : "losses";
    else if ("venue" in step && !venue)
      venue = step.venue === "away" ? "road" : step.venue;
    else return;
  }
  const where =
    venue || outcome
      ? " in " + [venue, outcome || "games"].filter(Boolean).join(" ")
      : "";
  const threshold =
    new Intl.ListFormat("en").format(terms as string[]) + where + against;
  const timeframe = "NBA · " + seasonLabel(games);
  return {
    games,
    count,
    timeframe,
    subject,
    who,
    label,
    action,
    monthly,
    averaged,
    minimum: shooting
      ? "No attempt minimum"
      : averaged && subject === "player"
        ? "No minimum games set"
        : undefined,
    threshold,
    title: label + threshold + (monthly ? " by month" : "") + " · " + timeframe,
  } as const;
}

type Members = NonNullable<ReturnType<typeof cohort>>;
export function cohortMetric(c: Members, id: string) {
  const m = c.count.metrics.find((x) => x.id === id);
  if (!m) return;
  const { op, column, weight } = m;
  if (op === "count" || op === "distinct") {
    if (weight || (op === "count" ? column != null : column !== c.subject))
      return;
    return {
      op,
      label: c.who,
      unit: op === "count" ? "rows" : c.subject + "s",
      key: id,
    } as const;
  }
  if (
    !column ||
    !c.games.measures.includes(column) ||
    (weight &&
      (op !== "mean" ||
        weight !== "games" ||
        !c.games.measures.includes(weight)))
  )
    return;
  const stat = catalog[column as keyof typeof catalog];
  if (!stat) return;
  const name =
    stat.calculation === "average"
      ? (perGameLabels[stat.metric] ?? stat.label)
      : stat.label;
  const term = {
    mean: weight ? "Game-weighted mean" : "Mean",
    median: "Median",
    sd: "Standard deviation",
    min: "Lowest",
    max: "Highest",
    sum: "Sum",
  }[op];
  return {
    op,
    label: term + " · " + name,
    name,
    term,
    unit: stat.unit,
    key: id,
    weight,
  } as const;
}

export function distinctCount(q: StudyRequest) {
  const c = cohort(q);
  if (!c || c.count.metrics.length !== 1) return;
  const m = cohortMetric(c, c.count.metrics[0].id);
  if (!m || "term" in m) return;
  return { ...c, key: m.key, rowCount: m.op === "count" };
}
