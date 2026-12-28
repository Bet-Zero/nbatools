import { qualifyingPlayers, playerSource, teamRatings } from "./studyRoster";
import type { GameFrequency } from "./studyFrequency";
import { ratingOpponents, restricted, windowLeader } from "./studySample";
import { uncertainWindow } from "./studyWindow";
import {
  simpleSample,
  runningTarget,
  milestoneStep,
  crossingSample,
  supportingStory,
} from "./studyBoundary";
import { individualStory } from "./individualStory";
import { missedGames } from "../../lib/missedGames";
import { playerCount } from "../../lib/playerCount";
import { shootingRank } from "../../lib/shooting";
import type {
  GameStage,
  Stage,
  StudyResult,
  StudyRow,
  SummaryStage,
  Test,
} from "../../api/study";
import {
  name,
  format,
  inspectionValue,
  rateLabels,
} from "../../lib/studyDisplay";
import { amount, plural } from "../../lib/resultDisplay";
import { floorLabels, qualificationNote } from "../../lib/statLines";
import { labels } from "./split";
import { studyLabel } from "./studyCard";

export type StudySide = {
  label: string;
  count: string;
  value: string;
  unit: string;
  n: number;
  detail?: string;
  player?: number;
  line?: { value: string; unit: string }[];
};
export type StudyStory = {
  teamCount?: number;
  sourceView?: { name: string; label: string };
  sides?: [StudySide, StudySide];
  heading: string;
  gameSample?: {
    stage: GameStage;
    games: number;
    qualifier?: boolean;
    attempts?: string;
    dates?: string;
    pool?: string;
    slots?: number;
    frequency?: GameFrequency;
    position?: { value: string; unit: string };
    crossing?: { phrase: string; detail: string };
  };
  identity?: StudyRow;
  displayName?: string;
  player?: number;
  value?: string;
  unit: string;
  sample?: string;
  rates?: {
    title: string;
    entries: { row: StudyRow; value: string; sample: string }[];
  };
  qualifiers?: { names: string[]; detail: string }[];
  line?: { value: string; unit: string }[];
  detail?: string;
  tableTitle?: string;
  milestone?: string;
  sentence: string;
  conditions?: string;
  coverage?: string;
  proportion?: number;
  possibleGames?: { key: string; options?: { value: string; end: string }[] };
  alternatives?: { value: string; end: string }[];
};

const list = new Intl.ListFormat("en");
function sameSeason(
  a: GameStage,
  b: Extract<Stage, { kind: "games" | "ratings" }>,
) {
  return (
    a.season === b.season &&
    a.end_season === b.end_season &&
    a.season_type === b.season_type
  );
}
function minimums(s: GameStage) {
  if (
    s.minimums?.some(
      (m) =>
        !floorLabels[m.stat] ||
        m.by.length !== s.by?.length ||
        !m.by.every((k) => s.by?.includes(k)),
    )
  )
    return;
  return list.format(
    (s.minimums ?? []).map(
      (m) => amount(m.minimum) + " " + floorLabels[m.stat],
    ),
  );
}
function threshold(t: Test) {
  const stat = t.column.replace(/^avg_/, "");
  if (typeof t.value !== "number" || !labels[stat]) return;
  const isRate = stat.endsWith("_pct") || stat === "fta_rate";
  const value = isRate
    ? new Intl.NumberFormat("en", {
        style: "percent",
        maximumSignificantDigits: 16,
      }).format(t.value)
    : String(t.value);
  const phrase =
    t.op === "ge"
      ? value + "+"
      : (
          {
            gt: "over ",
            le: "at most ",
            lt: "under ",
            eq: "exactly ",
            ne: "anything except ",
          } as Record<string, string>
        )[t.op] + value;
  return phrase + " " + labels[stat];
}

/** Follow the links, never names assigned to the stages. Unknown restrictions
 * use the detailed card instead of silently shortening the qualification. */
function seasons(r: StudyResult, s: SummaryStage): StudyStory | undefined {
  const [metric] = s.metrics;
  const source = r.request.stages.find((x) => x.name === s.source);
  const subject = s.by[0];
  if (
    s.by.length !== 1 ||
    !["player", "team"].includes(subject) ||
    metric?.op !== "distinct" ||
    metric.column !== "season" ||
    s.metrics.length !== 1 ||
    s.compute?.length ||
    s.rank?.within?.length ||
    s.rank?.top ||
    s.rank?.percentile ||
    !r.complete ||
    !r.membership_complete ||
    r.rank_complete === false ||
    !r.group_count ||
    source?.kind !== "games" ||
    !simpleSample(source) ||
    source.player_ids?.length ||
    source.steps?.length ||
    source.period ||
    source.boundary ||
    source.window ||
    source.rank ||
    source.by?.length !== 2 ||
    !source.by.includes("season") ||
    (source.subject ?? "player") !== subject ||
    !source.by.some((k) => k === subject)
  )
    return;
  const floor = s.having?.[0];
  if (
    floor &&
    (s.having?.length !== 1 ||
      floor.column !== metric.id ||
      floor.op !== "ge" ||
      typeof floor.value !== "number")
  )
    return;
  const pool = source.member && ratingOpponents(r, source);
  if (source.member && !pool) return;
  const opponent = pool
    ? "each season’s " + pool.label + " (including ties)"
    : "";
  const tests = source.having?.map(threshold);
  const min = minimums(source);
  if (!tests?.length || tests.some((t) => !t) || min == null) return;
  const marks = list.format(tests as string[]);
  const minimum =
    min &&
    "Minimum " + min + " per season" + (pool ? " against those teams" : "");
  const basis = pool && "Teams ranked by " + pool.criterion + ".";
  const conditions =
    marks +
    (opponent ? " against " + opponent : "") +
    (minimum ? " · " + minimum : "");
  const heading = floor
    ? "At least " + plural(Number(floor.value), "season")
    : "Qualifying seasons";
  if (r.drill != null && r.support && r.rows.length === 1) {
    const row = r.rows[0],
      n = row.values[metric.id],
      e = row.evidence;
    if (
      typeof n !== "number" ||
      !Number.isSafeInteger(n) ||
      n < 0 ||
      e.uncertain_measures.length ||
      !e.membership_complete ||
      !e.position_complete ||
      !e.ties_complete ||
      r.support.scope
    )
      return;
    return {
      heading,
      identity: row,
      value: amount(n),
      unit: n === 1 ? "season" : "seasons",
      sample:
        row.rank == null
          ? undefined
          : ((row.tied ?? 0) > 1 ? "Tied for rank " : "Rank ") + row.rank,
      sentence: conditions,
      conditions: basis,
    };
  }
  if (r.drill != null || r.support) return;
  const groups = new Map<number, string[]>();
  const all =
    !r.has_more &&
    !r.offset &&
    r.rows.length === r.group_count &&
    r.rows.length <= 6;
  // A visible sort or a later page must never be presented as the full list.
  const rows = all
    ? r.rows
    : (r.leaders ?? r.rows).filter((row) => row.rank === 1);
  if (
    !rows.length ||
    (!all &&
      (s.rank?.order !== "desc" ||
        rows.length !== rows[0].tied ||
        rows.length > 5))
  )
    return;
  for (const row of rows) {
    const value = row.values[metric.id];
    if (
      typeof value !== "number" ||
      !Number.isSafeInteger(value) ||
      row.evidence.uncertain_measures.length ||
      !row.evidence.membership_complete
    )
      return;
    const players = groups.get(value) ?? [];
    players.push(name(row));
    groups.set(value, players);
  }
  const target =
    tests.length === 1
      ? "the mark"
      : tests.length === 2
        ? "both marks"
        : "all the marks";
  const qualifiers = [...groups].map(([n, names], i) => ({
    names,
    detail:
      (names.length > 1 ? " each" : "") +
      (i ? " did it in " : " met " + target + " in ") +
      plural(n, "season") +
      ".",
  }));
  return {
    heading: marks,
    value: amount(r.group_count),
    unit: (r.group_count === 1 ? subject : subject + "s") + " qualified",
    sample: opponent ? "Against " + opponent : undefined,
    qualifiers,
    sentence: qualifiers
      .map(({ names, detail }) => list.format(names) + detail)
      .join(" "),
    conditions: [floor && heading, minimum, basis].filter(Boolean).join(" · "),
    tableTitle: "Qualifying seasons",
  };
}

function milestone(r: StudyResult, s: GameStage): StudyStory | undefined {
  const bound = s.boundary,
    row = r.rows[0];
  if (
    !bound ||
    bound.on.player !== "player" ||
    Object.keys(bound.on).length !== 1 ||
    s.by?.join() !== "player" ||
    s.measures.length !== 1 ||
    !simpleSample(s) ||
    s.steps?.length ||
    s.period ||
    s.window ||
    s.member ||
    s.having?.length ||
    s.minimums?.length ||
    s.rank ||
    r.group_count !== 1 ||
    !row ||
    !r.membership_complete ||
    !row.evidence.membership_complete ||
    typeof row.values.games !== "number"
  )
    return;
  const dates = r.request.stages.find((x) => x.name === bound.stage);
  if (
    dates?.kind !== "summary" ||
    dates.by.join() !== "player" ||
    !dates.metrics.some(
      (m) =>
        m.id === bound.column && m.op === "min" && m.column === "last_date",
    )
  )
    return;
  const run = r.request.stages.find((x) => x.name === dates.source);
  if (run?.kind !== "games" || !sameSeason(s, run)) return;
  const target = runningTarget(run);
  const key = s.measures[0];
  const unit = labels[key.replace(/^avg_/, "")];
  if (!target || !key.startsWith("avg_") || !unit) return;
  const { mark } = target;
  const direction = { gt: "After", ge: "From", lt: "Before", le: "Through" }[
    bound.op
  ];
  const games = plural(row.values.games, "game");
  const outcomes = row.evidence.outcomes;
  if (outcomes?.length) {
    const options = outcomes.flatMap((o) => {
      const value = o[key],
        end = o.last_date;
      if (
        typeof value !== "number" ||
        typeof end !== "string" ||
        Object.keys(o).some((k) => k !== key && k !== "last_date")
      )
        return [];
      return [
        {
          value: inspectionValue(
            value,
            r.columns[key].unit,
            r.columns[key].precision,
          ),
          end,
        },
      ];
    });
    if (
      options.length !== outcomes.length ||
      options.length > 5 ||
      bound.op !== "lt"
    )
      return;
    return {
      identity: row,
      heading: "Before reaching " + mark,
      unit,
      sample:
        games + (options.length === 2 ? " in either case" : " in each case"),
      alternatives: options,
      sentence:
        "The last game before the milestone is uncertain, so there is no single confirmed average.",
    };
  }
  const value = row.values[key],
    date = row.context.boundary_date;
  if (
    !r.complete ||
    typeof value !== "number" ||
    typeof date !== "string" ||
    row.evidence.uncertain_measures.length
  )
    return;
  const inclusive = bound.op === "ge" || bound.op === "le";
  const sample = crossingSample(r, run, s, row, date, mark);
  return {
    gameSample: sample,
    tableTitle: sample ? "Milestone and games" : undefined,
    identity: row,
    heading: direction + " reaching " + mark,
    unit,
    value: format(
      value,
      r.columns[key].unit,
      key === "avg_pts" ? 1 : r.columns[key].precision,
    ),
    sample:
      games +
      (row.values.first_date && row.values.last_date
        ? " · " + row.values.first_date + " to " + row.values.last_date
        : ""),
    sentence:
      name(row) +
      " reached " +
      mark +
      " on " +
      date +
      ". That game is " +
      (inclusive ? "included." : "excluded."),
  };
}

export function linkedPeriod(r: StudyResult, s: GameStage) {
  const rank = s.rank;
  if (
    !rank ||
    rank.within?.length ||
    rank.percentile ||
    s.by?.join() !== "player" ||
    !s.period ||
    !simpleSample(s) ||
    s.window ||
    s.boundary ||
    s.player_ids?.length ||
    s.measures.length !== 1 ||
    rank.column !== s.measures[0] ||
    s.having?.length ||
    !s.member ||
    s.member.on.team !== "team" ||
    s.member.on.game !== "game" ||
    Object.keys(s.member.on).length !== 2
  )
    return;
  const before = r.request.stages.find((x) => x.name === s.member?.stage);
  if (
    before?.kind !== "games" ||
    before.subject !== "team" ||
    !before.period ||
    before.by?.join() !== "team,game" ||
    before.steps?.length !== 1 ||
    !sameSeason(s, before) ||
    !simpleSample(before) ||
    before.member ||
    before.rank ||
    before.window ||
    before.boundary ||
    before.having?.length ||
    before.minimums?.length
  )
    return;
  const test = before.steps[0];
  const final = s.steps?.[0];
  if (
    !("stat" in test) ||
    test.stat !== "margin" ||
    (test.owner && test.owner !== "subject") ||
    (s.steps?.length ?? 0) > 1 ||
    (final && !("wl" in final))
  )
    return;
  const result =
    test.max_value === 0 && test.strict_max && test.min_value == null
      ? "lost"
      : test.min_value === 0 && test.strict_min && test.max_value == null
        ? "won"
        : null;
  const min = minimums(s);
  if (!result || min == null) return;
  const scope = final ? (final.wl === "W" ? "wins" : "losses") : "games";
  const relation =
    /^Q[1-4]$/.test(s.period) &&
    /^Q[1-4]$/.test(before.period) &&
    s.period > before.period
      ? " after " + (result === "lost" ? "losing " : "winning ") + before.period
      : " when the team " + result + " " + before.period;
  return { scope, relation, min, period: s.period };
}

function periodLeader(r: StudyResult, s: GameStage): StudyStory | undefined {
  const link = linkedPeriod(r, s);
  const rank = s.rank;
  if (!link || !rank || !r.complete || !r.rank_complete) return;
  const { scope, relation, min } = link;
  const row = (r.leaders ?? r.rows).find((x) => x.rank === 1);
  if (
    !row ||
    !row.evidence.position_complete ||
    row.tied !== 1 ||
    !row.evidence.ties_complete ||
    row.evidence.uncertain_measures.length
  )
    return;
  const key = rank.column,
    col = r.columns[key];
  const v = row.values[key],
    games = row.values.games;
  if (typeof games !== "number" || typeof v !== "number" || !col) return;
  const unit = studyLabel(r, key);
  const inputs = rateLabels(row, key);
  const line =
    shootingRank(r)?.inputs(row).basis ??
    (inputs?.every((x) => x != null) ? inputs.join(" / ") : null);
  const group =
    r.group_count +
    (r.stages.find((x) => x.name === s.name)?.excluded?.below_cutoff ?? 0);
  return {
    identity: row,
    heading:
      s.period +
      " · " +
      (rank.order === "desc" ? "Highest" : "Lowest") +
      " of " +
      plural(group, "player"),
    value: format(v, col.unit, col.precision),
    unit,
    sample: plural(games, "game") + (line ? " · " + line : ""),
    sentence:
      name(row) +
      " had the " +
      (rank.order === "desc" ? "highest" : "lowest") +
      " " +
      s.period +
      " " +
      unit +
      " in " +
      scope +
      relation +
      ".",
    conditions: [
      min && "Minimum " + min + " in " + s.period,
      row.values.first_date &&
        row.values.last_date &&
        (row.values.first_date + " to " + row.values.last_date).replaceAll(
          "-",
          "‑",
        ),
    ]
      .filter(Boolean)
      .join(" · "),
  };
}
function distinctPlayers(r: StudyResult): StudyStory | undefined {
  const count = playerCount(r.request);
  if (
    !count ||
    !r.complete ||
    !r.membership_complete ||
    r.drill != null ||
    r.support ||
    r.has_more ||
    r.offset ||
    r.group_count !== r.rows.length ||
    !r.rows.length ||
    r.notes.some(
      (n) => n !== "Regular season by default." && !qualificationNote(n),
    )
  )
    return;
  const totals: { value: number; month: string }[] = [];
  for (const row of r.rows) {
    const value = row.values[count.key];
    if (
      typeof value !== "number" ||
      !Number.isSafeInteger(value) ||
      value < 0 ||
      !row.evidence.membership_complete ||
      row.evidence.uncertain_measures.length ||
      row.missing.length
    )
      return;
    const month = String(row.keys.month ?? "");
    if (count.monthly && !/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) return;
    totals.push({ value, month });
  }
  if (!count.monthly && totals.length !== 1) return;
  const best = Math.max(...totals.map((t) => t.value));
  const months = totals
    .filter((t) => t.value === best)
    .map((t) => t.month)
    .sort();
  const date = new Intl.DateTimeFormat("en", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
  const when = count.monthly
    ? list.format(months.map((m) => date.format(new Date(m + "-01T00:00:00Z"))))
    : undefined;
  return {
    heading: count.monthly ? "Most in a month" : "",
    tableTitle: count.monthly ? "Players by month" : "Players who qualified",
    value: amount(best),
    unit: best === 1 ? "player" : "players",
    sample: when,
    sourceView: count.monthly ? undefined : playerSource(r, best),
    sentence:
      plural(best, "player") +
      (count.averaged ? " averaged " : " had ") +
      count.threshold +
      (count.monthly
        ? months.length > 1
          ? " in each of those months."
          : " that month."
        : "."),
  };
}

export function studyStory(r: StudyResult): StudyStory | undefined {
  if (r.possible_entrants?.length || r.withheld?.length) return;
  const roster = teamRatings(r) ?? qualifyingPlayers(r);
  if (roster) return roster;
  const mark = milestoneStep(r);
  if (mark)
    return r.drill != null || r.support ? supportingStory(r, mark) : mark;
  if (r.request.stages.at(-1)?.name !== r.view) return;
  const stage = r.request.stages.at(-1)!;
  if (stage.kind === "summary") {
    const summary = distinctPlayers(r) ?? seasons(r, stage);
    if (summary) return summary;
  }
  if (stage.kind === "games" && !restricted(stage)) {
    const uncertain = uncertainWindow(r, stage);
    if (uncertain) return uncertain;
  }
  const individual = individualStory(r);
  if (r.drill != null || r.support)
    return supportingStory(
      r,
      individual ?? (stage.kind === "games" ? milestone(r, stage) : undefined),
    );
  if (individual) return individual;
  if (stage.kind === "games")
    return (
      windowLeader(r, stage) ?? milestone(r, stage) ?? periodLeader(r, stage)
    );
}

export function studyEvidenceTitle(r: StudyResult) {
  const stage = r.request.stages.find((s) => s.name === r.view)!;
  const fields = r.stages.find((s) => s.name === r.view)?.keys;
  if (r.support) return "Behind the answer";
  if (stage.rank?.focus_id) return "Rank and qualifying numbers";
  if (stage.kind === "ratings" && stage.player_ids?.length)
    return "Player ratings";
  if (stage.kind === "match" && missedGames(r.request))
    return "Games missed and played";
  if (stage.kind === "summary") {
    const count = playerCount(r.request);
    if (count)
      return count.monthly ? "Players by month" : "Players who qualified";
  }
  if (
    stage.kind === "summary" &&
    stage.metrics.some((m) => m.op === "distinct" && m.column === "season")
  )
    return "Qualifying seasons";
  if (stage.kind === "ratings" && stage.rank?.column === "def_rating")
    return "Defensive ratings";
  if (stage.kind === "match") return "Comparison";
  if (stage.kind === "games") {
    if (stage.period)
      return stage.period + (stage.rank ? " leaders" : " results");
    if (stage.boundary) return "Games counted";
    if (stage.window) return "Qualifying stretches";
  }
  const scope = fields?.join();
  if (scope === "player,season") return "Player seasons";
  if (scope === "team,season" || scope === "season,team") return "Team seasons";
  if (scope === "player") return stage.rank ? "Player rankings" : "Players";
  if (scope === "team") return stage.rank ? "Team rankings" : "Teams";
  return stage.name
    .replaceAll("_", " ")
    .replace(/^./, (ch) => ch.toUpperCase());
}
