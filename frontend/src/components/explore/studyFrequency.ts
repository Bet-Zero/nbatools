import { limits } from "./linkedRanges";
import { outcomeRange } from "../../lib/studyDisplay";
import { tagged } from "../../api/notes";
import { plural } from "../../lib/resultDisplay";
import { basketballNumber } from "../../lib/resultDisplay";
import type { StudyRow } from "../../api/study";
import type { Measure } from "./answerMeasures";
import type {
  GameStage,
  StudyResult,
  SummaryStage,
  Test,
} from "../../api/study";
import { metricLabels, type Metric, type Threshold } from "../../api/search";
import { studyTeam, teamSubject } from "../../lib/studyTeams";
import { sampleCount } from "./split";
import {
  clubName,
  conditionStat,
  sampleParts,
  thresholdAction,
} from "./gameScope";
import { warningNotes } from "./answerNotes";

export type GameFrequency = {
  matched: string;
  eligible: string | null;
  countOnly?: boolean;
  hits: number;
  rate: number;
  lead: string;
  timing: string;
};

// Resolve the links back to the per-game tests. Only a count of one
// eligible trial per game can support a game log with this denominator.
function gameTrials(s: GameStage | SummaryStage, end: SummaryStage) {
  const ratio = end.compute?.[0];
  if (
    end.metrics.length !== 2 ||
    end.metrics.some((m) => m.weight) ||
    (end.compute?.length ?? 0) > 1
  )
    return;
  // A count of per-game rows and a sum of one verified appearance
  // per game are equivalent only after checking the source grain.
  const count = end.metrics.find((m) => m.op === "count" && !m.column);
  const sum = end.metrics.find((m) => m.op === "sum");
  const [hit, base] = ratio?.args ?? [sum?.id, count?.id];
  if (
    typeof hit !== "string" ||
    typeof base !== "string" ||
    hit === base ||
    (ratio &&
      (ratio.args?.length !== 2 ||
        (ratio.op !== "share" && !(count && ratio.op === "ratio")))) ||
    (count
      ? s.kind !== "games" ||
        !s.by?.includes("game") ||
        count.id !== base ||
        sum?.id !== hit
      : !ratio || !end.metrics.every((m) => m.op === "sum"))
  )
    return;
  function input(id: string) {
    const key = end.metrics.find((m) => m.id === id)?.column;
    return s.compute?.find((c) => c.id === key && c.op === "count_if");
  }
  const success = input(hit),
    eligible = input(base);
  const test = eligible?.tests?.[0],
    match = success?.tests?.[0];
  if (
    !success ||
    !match ||
    success.tests?.length !== 1 ||
    (!count &&
      (!eligible ||
        eligible === success ||
        eligible.tests?.length !== 1 ||
        !test ||
        test.value !== 1))
  )
    return;
  const spec = {
    hit,
    base,
    ratio: ratio?.id,
    unit: ratio?.op === "ratio" ? "tests/rows" : "fraction",
    matched: "test_" + success.id,
    eligible: eligible ? "test_" + eligible.id : null,
  };
  if (s.kind === "summary") {
    // A combined output first reduces all appearances to one total per
    // team/game. Only a count of at least one appearance admits a game.
    const total = s.metrics.find((m) => m.id === match.column);
    if (
      s.metrics.length !== 2 ||
      s.compute?.length !== 2 ||
      s.metrics.some((m) => m.weight) ||
      total?.op !== "sum" ||
      !total.column ||
      test?.op !== "ge" ||
      !s.metrics.some(
        (m) => m.id === test.column && m.op === "count" && !m.column,
      )
    )
      return;
    return { ...spec, tests: [{ ...match, column: total.column }] };
  }
  if (!count && (test?.column !== "games" || test.op !== "eq")) return;
  const combined = s.compute?.find((c) => c.id === match.column);
  if (
    combined &&
    (combined.op !== "count_if" ||
      !combined.tests?.length ||
      match.op !== "eq" ||
      match.value !== combined.tests.length)
  )
    return;
  const tests = combined?.tests ?? [match];
  if (
    s.compute?.length !== 1 + Number(!count) + Number(!!combined) ||
    s.measures.some((m) => !tests.some((t) => t.column === m))
  )
    return;
  return { ...spec, tests };
}

function threshold(test: Test, stage: GameStage): Threshold | undefined {
  const { column, op, value } = test;
  const stat = column.replace(/^total_/, "") as Metric;
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    !stage.measures.includes(column) ||
    !Object.hasOwn(metricLabels, stat) ||
    !["gt", "ge", "lt", "le", "eq"].includes(op) ||
    !(
      column.startsWith("total_") ||
      ["fg_pct", "fg3_pct", "ft_pct"].includes(column)
    )
  )
    return;
  return {
    stat,
    min_value: op === "lt" || op === "le" ? null : value,
    max_value: op === "gt" || op === "ge" ? null : value,
    strict_min: op === "gt",
    strict_max: op === "lt",
  };
}

// Use a noun for the eligible sample. A game after a last-N step
// qualifies among that window, not among all such games in the season.
function population(s: GameStage, total: number, interval?: string) {
  const steps = s.steps ?? [];
  const opponent = s.opponent_ids?.[0];
  const team = s.subject === "team";
  const id = !team ? s.team_ids?.[0] : undefined;
  const club = id && studyTeam(id, s);
  const other = opponent && studyTeam(opponent, s);
  if (
    (s.opponent_ids?.length && (s.opponent_ids.length !== 1 || !other)) ||
    (!team &&
      s.team_ids?.length &&
      (s.team_ids.length !== 1 || !club || id === opponent))
  )
    return;
  const i = steps.findIndex((t) => "last" in t);
  if (interval && i >= 0) return;
  const at = steps[i];
  const size = at && "last" in at ? at.last : undefined;
  const before = i < 0 ? steps : steps.slice(0, i);
  const after = i < 0 ? [] : steps.slice(i + 1);
  if (
    ![...before, ...after].every(
      (t) => "wl" in t || "venue" in t || "stat" in t,
    ) ||
    (size != null &&
      (!Number.isSafeInteger(size) ||
        size < total ||
        (!after.length && size !== total)))
  )
    return;
  const base = sampleParts(before, {}, s.period, team),
    subset = after.length ? sampleParts(after, {}, s.period, team) : undefined;
  if (!base || (after.length && !subset)) return;
  const noun = subset?.noun ?? base.noun;
  const window =
    size && (team ? "their" : "his") + " last " + sampleCount(size, base.noun);
  const group = [
    window && !subset
      ? window
      : interval
        ? interval + " " + noun
        : sampleCount(total, noun),
    subset?.suffix,
    window && subset && "among " + window,
    base.suffix,
    club && id && "for " + clubName(teamSubject(id, club, s)),
    other && opponent && "against " + clubName(teamSubject(opponent, other, s)),
  ]
    .filter(Boolean)
    .join(" ");
  return {
    unit: "of " + noun,
    noun,
    when: size && !club && !other ? "of" : "during",
    group,
  };
}

export function frequencyStory(
  r: StudyResult,
  stage: GameStage,
  end: SummaryStage,
  perGame?: SummaryStage,
) {
  const row = r.rows[0];
  if (
    (perGame ?? stage).name !== end.source ||
    end.rank ||
    end.having?.length ||
    end.count_empty ||
    stage.window ||
    stage.member ||
    stage.minimums?.length
  )
    return;
  const role = perGame && combinedUnit(r, stage, perGame, end);
  if (perGame && !role) return;
  const subject = role ? "team" : (stage.subject ?? "player");
  const ids = subject === "team" ? stage.team_ids : stage.player_ids;
  if (
    ids?.length !== 1 ||
    ids[0] !== row.keys[subject] ||
    !row.labels[subject] ||
    (subject === "team" && stage.player_ids?.length) ||
    end.by.join() !== subject ||
    (!role && stage.by?.join() !== subject + ",game")
  )
    return;
  const spec = gameTrials(perGame ?? stage, end);
  if (!spec) return;
  const values = r.complete ? trials(r, spec, row) : undefined;
  const possible = !r.complete
    ? trialBounds(r, stage, end, spec, row)
    : undefined;
  if (
    !possible &&
    (!values ||
      r.stages.find((x) => x.name === (perGame ?? stage).name)?.groups !==
        values.games)
  )
    return;
  const { games, rate, hits } = values ?? possible!;
  const scope = role
    ? {
        unit: "of games",
        noun: "games",
        group: sampleCount(games, "games"),
        when: "during",
      }
    : population(stage, games, possible?.sample);
  const event = eventLabel(stage, spec.tests);
  if (!scope || !event) return;
  const heading = role ? role + " combined · " + event.heading : event.heading;
  const tally = possible?.tally ?? String(hits);
  const sample = (possible?.perfect ? "all " : tally + " of ") + scope.group;
  const who =
    subject === "team"
      ? clubName(teamSubject(ids[0], String(row.labels.team), stage)).replace(
          /^the /,
          "The ",
        )
      : String(row.labels.player);
  const season =
    stage.season.replace("-", "–") + " " + stage.season_type.toLowerCase();
  const lead = [who, role?.toLowerCase(), event.verb, "in"]
    .filter(Boolean)
    .join(" ");
  const timing = scope.when + " the " + season + ".";
  const value = spec.ratio
    ? (possible?.percentage ?? basketballNumber(rate!, true))
    : tally;
  const summary = {
    lead,
    timing,
    rate,
    countOnly: !spec.ratio,
    variable: !!possible,
    provisional: possible?.open,
  };
  const description = [lead, sample, timing].join(" ");
  const notices = warningNotes(r).filter(
    (n) => !possible || !tagged(r, n, "marked_values", "unresolved_stage"),
  );
  if (possible) notices.unshift(possible.reason);
  const headers = new Map([
    [spec.hit, heading],
    [spec.base, scope.noun.replace(/^./, (c) => c.toUpperCase())],
  ]);
  if (spec.ratio) headers.set(spec.ratio, "Rate");
  return {
    heading,
    summaryRate: summary,
    source: stage,
    subject,
    games: values?.games,
    notices,
    range: possible?.range,
    priority: [spec.hit, spec.base],
    headers,
    rateKey: spec.ratio,
    displayName: who.replace(/^The /, ""),
    identity: row,
    unit: spec.ratio ? scope.unit : "of " + scope.group,
    value,
    sample,
    sentence: possible
      ? [
          description,
          spec.ratio &&
            (possible.open ? "Possible rate " : "Rate ") + value + ".",
          possible.reason,
        ]
          .filter(Boolean)
          .join(" ")
      : description,
    tableTitle: "Game frequency",
    gameSample:
      role || !values
        ? undefined
        : {
            stage,
            games,
            frequency: {
              hits: values.hits,
              ...summary,
              rate: values.rate,
              matched: spec.matched,
              eligible: spec.eligible,
            },
          },
  };
}

// Only the source appearance stage can supply a player log. Validate
// a three-stage team answer without borrowing that log or its denominator.
function combinedUnit(
  r: StudyResult,
  s: GameStage,
  g: SummaryStage,
  end: SummaryStage,
) {
  const step = s.steps?.[0];
  if (
    !r.generation ||
    !singleChain(r) ||
    s.by?.slice().sort().join() !== "game,player,team" ||
    s.subject === "team" ||
    s.player_ids?.length ||
    s.team_ids?.length !== 1 ||
    s.opponent_ids?.length ||
    s.compute?.length ||
    s.measures.length !== 1 ||
    !s.measures[0].startsWith("total_") ||
    s.steps?.length !== 1 ||
    !step ||
    !("field" in step) ||
    step.field !== "role" ||
    step.side === "opponent" ||
    g.source !== s.name ||
    g.by.slice().sort().join() !== "game,team" ||
    g.having?.length ||
    g.rank ||
    g.count_empty ||
    !g.metrics.some((m) => m.op === "sum" && m.column === s.measures[0]) ||
    r.stages[0].groups < r.stages[1].groups ||
    r.stages[2].groups !== 1 ||
    end.name !== r.view ||
    r.rows[0].labels.team !== studyTeam(s.team_ids[0], s)
  )
    return;
  return step.value === "starter"
    ? "Starters"
    : step.value === "bench"
      ? "Bench"
      : undefined;
}

export function singleChain(r: StudyResult) {
  const stages = r.request.stages;
  return (
    r.stages.length === stages.length &&
    new Set(stages.map((s) => s.name)).size === stages.length &&
    r.stages.every((m, i) => {
      const s = stages[i];
      return (
        (s.kind === "games" || s.kind === "summary") &&
        m.name === s.name &&
        m.kind === s.kind &&
        m.complete &&
        m.membership_complete &&
        m.rank_complete !== false &&
        !m.additional_possible_groups &&
        Number.isSafeInteger(m.groups) &&
        m.groups > 0 &&
        m.keys.join() === s.by?.join() &&
        m.parents?.join() === (i ? stages[i - 1].name : "") &&
        Object.values(m.excluded ?? {}).every((n) => n === 0)
      );
    })
  );
}
type Trial = NonNullable<ReturnType<typeof gameTrials>>;
function consistent(r: StudyResult, spec: Trial, row: StudyRow) {
  return (
    (!spec.ratio ||
      (r.columns[spec.ratio]?.unit === spec.unit &&
        (r.columns[spec.ratio].denominator == null ||
          r.columns[spec.ratio].denominator === spec.base))) &&
    r.columns[spec.hit]?.unit === "tests" &&
    r.columns[spec.base]?.unit === (spec.eligible ? "tests" : "rows") &&
    !row.missing?.length &&
    !row.evidence.outcomes?.length &&
    row.evidence.membership_complete &&
    row.evidence.eligibility_complete &&
    !row.context.empty
  );
}

// Keep the bounds on each quantity. Dividing independent count bounds
// could turn a proven 100% into a range or imply more hits than games.
function trialBounds(
  r: StudyResult,
  s: GameStage,
  end: SummaryStage,
  spec: Trial,
  row: StudyRow,
  partition = false,
) {
  const [base, last] = r.stages;
  if (
    !consistent(r, spec, row) ||
    !r.membership_complete ||
    r.rank_complete === false ||
    r.additional_possible_groups ||
    !r.generation ||
    r.stages.length !== 2 ||
    base.name !== s.name ||
    last.name !== end.name ||
    base.kind !== "games" ||
    last.kind !== "summary" ||
    base.complete ||
    last.complete ||
    !last.membership_complete ||
    last.groups !== (partition ? r.rows.length : 1) ||
    last.additional_possible_groups ||
    base.keys.join() !== s.by?.join() ||
    last.keys.join() !== end.by.join() ||
    base.parents?.length ||
    last.parents?.join() !== s.name ||
    !Number.isSafeInteger(base.groups) ||
    base.groups < 1
  )
    return;
  const difference = base.additional_possible_groups;
  if (
    !difference ||
    difference < 1 ||
    !Number.isSafeInteger(difference) ||
    base.excluded?.unresolved !== difference
  )
    return;
  const { uncertain_measures: changing, value_ranges: ranges } = row.evidence;
  const keys = [spec.hit, spec.base, ...(spec.ratio ? [spec.ratio] : [])];
  if (
    changing.some((k) => !keys.includes(k)) ||
    Object.keys(ranges).some((k) => !keys.includes(k)) ||
    keys.some((k) => !!ranges[k] !== changing.includes(k))
  )
    return;
  const n = limits(row, spec.base),
    h = limits(row, spec.hit);
  if (
    !n ||
    !h ||
    ![...h, ...n].every(Number.isSafeInteger) ||
    n[0] < 1 ||
    n[1] <= n[0] ||
    (!partition && (n[0] !== base.groups || n[1] - n[0] !== difference)) ||
    h[0] < 0 ||
    h[0] > n[0] ||
    h[1] > n[1] ||
    h[1] - h[0] > n[1] - n[0]
  )
    return;
  const pct = spec.ratio && limits(row, spec.ratio);
  if (
    spec.ratio &&
    (!pct ||
      pct[0] < 0 ||
      pct[1] > 1 ||
      pct[1] + Number.EPSILON < Math.max(h[0] / n[0], h[1] / n[1]) ||
      pct[0] - Number.EPSILON > Math.min(h[0] / n[0], h[1] / n[1]) ||
      pct[0] + Number.EPSILON < h[0] / n[1] ||
      pct[1] - Number.EPSILON > h[1] / n[0] ||
      (h[0] === n[0] && h[1] === n[1] && pct[0] !== 1))
  )
    return;
  const range = !!pct && pct[0] !== pct[1] ? pct : undefined;
  const rate = pct && !range ? pct[0] : null;
  return {
    games: n[0],
    extra: n[1] - n[0],
    hits: h[0],
    rate,
    range,
    perfect: rate === 1,
    open: spec.ratio ? !!range : h[0] !== h[1],
    percentage: range ? outcomeRange(range, "", true) : undefined,
    sample: n.join("–"),
    tally: h[0] === h[1] ? String(h[0]) : h.join("–"),
    reason:
      plural(
        difference,
        s.subject === "team" ? "unresolved game" : "unresolved appearance",
      ) + " may change the sample.",
  };
}

function trials(r: StudyResult, spec: Trial, row: StudyRow) {
  const hits = row.values[spec.hit],
    games = row.values[spec.base];
  if (
    !consistent(r, spec, row) ||
    typeof hits !== "number" ||
    !Number.isSafeInteger(hits) ||
    hits < 0 ||
    typeof games !== "number" ||
    !Number.isSafeInteger(games) ||
    games <= 0 ||
    hits > games ||
    row.evidence.uncertain_measures.length ||
    Object.keys(row.evidence.value_ranges ?? {}).length
  )
    return;
  // Counts alone do not request a percentage. Their proportional bar
  // uses the same integer counts and never exposes another value.
  const rate = spec.ratio ? row.values[spec.ratio] : hits / games;
  if (
    typeof rate !== "number" ||
    !Number.isFinite(rate) ||
    Math.abs(rate - hits / games) > Number.EPSILON
  )
    return;
  return { games, rate, hits };
}
function eventLabel(stage: GameStage, tests: Test[]) {
  const checks = tests.map((t) => threshold(t, stage));
  if (!checks.every((t) => t !== undefined)) return;
  const tags = checks.map((t) => conditionStat(t, stage.period));
  const verb =
    checks.length === 1 && checks[0].stat === "opp_pts" && tags[0].range
      ? "allowed " +
        tags[0].range.replace(/^less than/, "fewer than") +
        " points"
      : checks.length === 1
        ? thresholdAction(checks[0])
        : "had " + new Intl.ListFormat("en").format(tags.map((t) => t.words));
  const heading = tags.map((t) => t.tag).join(" · ");
  return { heading, verb };
}

// Different subjects contribute separate samples. Only project ranges
// when the full partition accounts for every uncertain appearance.
export function trialSummary(
  r: StudyResult,
  s: GameStage,
  t: SummaryStage,
  field = false,
) {
  const spec = gameTrials(s, t);
  const event = spec && eventLabel(s, spec.tests);
  if (!spec || !event || (!spec.ratio && !field)) return;
  const key = spec.ratio ?? spec.hit;
  const data = new Map<StudyRow, import("./answerMeasures").Reading>();
  let hits = 0,
    games = 0,
    extra = 0;
  const full = !r.has_more && !r.offset && r.rows.length === r.group_count;
  const base = r.stages[0];
  if (!r.complete && (!full || !field || !base.additional_possible_groups))
    return;
  for (const row of r.rows) {
    const exact = trials(r, spec, row);
    const open =
      !exact && !r.complete ? trialBounds(r, s, t, spec, row, true) : undefined;
    const v = exact ?? open;
    if (!v) return;
    games += v.games;
    hits += v.hits;
    extra += open?.extra ?? 0;
    const total = open?.sample ?? v.games;
    const sample = open?.perfect
      ? "All " + total
      : (open?.tally ?? v.hits) + " of " + total;
    const raw = spec.ratio ? v.rate : open?.open ? null : v.hits;
    data.set(row, {
      raw,
      text: spec.ratio
        ? open?.range
          ? "Possible " + open.percentage
          : basketballNumber(v.rate!, true)
        : open?.open
          ? "Possible " + open.tally
          : String(v.hits),
      trials: spec.ratio
        ? sample
        : open?.open
          ? total + " eligible"
          : "of " + total,
      uncertain: !!open?.open,
      range: open?.range,
    });
  }
  if (
    field &&
    ((full
      ? games !== base.groups
      : games + r.group_count - r.rows.length > base.groups) ||
      extra !== (base.additional_possible_groups ?? 0))
  )
    return;
  const sample = population(s, games);
  if (!sample) return;
  const headers = new Map<string, string>();
  if (spec.ratio) headers.set(spec.ratio, "Rate");
  headers.set(spec.hit, event.heading);
  headers.set(spec.base, "Eligible games");

  const measure: Measure & {
    read: (row: StudyRow) => import("./answerMeasures").Reading;
  } = {
    key,
    metric: "frequency",
    basis: spec.ratio ? "fraction" : "count",
    unit: spec.ratio ? "fraction" : "games",
    label: event.heading,
    precision: r.columns[key].precision,
    derived: true,
    read(row) {
      return (
        data.get(row) ?? { raw: null, text: "Unavailable", uncertain: true }
      );
    },
  };
  return {
    measures: [measure],
    headers,
    games: spec.base,
    trialField: field,
    fieldWarning: extra
      ? plural(
          extra,
          s.subject === "team" ? "unresolved game" : "unresolved appearance",
        ) + " may change the game count."
      : undefined,
    finding:
      full && !field
        ? (name: string) =>
            name +
            " " +
            event.verb +
            " in " +
            hits +
            " of " +
            sample.group +
            "."
        : undefined,
  };
}
