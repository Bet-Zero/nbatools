import { limits, differenceBand } from "./linkedRanges";
import { notice, annotation } from "../../api/notes";
import { warningNotes } from "./answerNotes";
import { outcomeRange, outcomeLabels } from "../../lib/studyDisplay";
import { linkedVolume } from "./linkedMetrics";
import type { GameStage, StudyResult, StudyRow } from "../../api/study";
import { metricLabels, type Metric } from "../../api/search";
import {
  plural,
  basketballNumber,
  distinctLabels,
} from "../../lib/resultDisplay";
import { labels, sampleCount } from "./split";
import { displayGap, verifiedChange } from "../../lib/quantities";
import type { StudyStory } from "./studyStory";

export function playerScope(s: GameStage) {
  const rules = s.steps ?? [],
    min = s.minimums?.[0];
  if (
    s.subject === "team" ||
    s.by?.join() !== "player" ||
    s.end_season ||
    s.boundary ||
    s.member ||
    s.window ||
    s.period ||
    s.shots ||
    s.start_date ||
    s.end_date ||
    s.team_ids?.length ||
    s.opponent_ids?.length ||
    s.game_ids?.length ||
    s.grid ||
    s.bands?.length ||
    s.subtotals?.length ||
    (s.basis && s.basis !== "game") ||
    rules.length > 1 ||
    (min &&
      (s.minimums!.length > 1 ||
        min.stat !== "games" ||
        min.by.join() !== "player"))
  )
    return;
  const rule = rules[0];
  const noun = !rule
    ? "games"
    : "wl" in rule
      ? rule.wl === "W"
        ? "wins"
        : "losses"
      : "venue" in rule
        ? rule.venue === "home"
          ? "home games"
          : rule.venue === "away"
            ? "road games"
            : "neutral-site games"
        : undefined;
  if (!noun) return;
  const key = !rule
    ? "season"
    : "wl" in rule
      ? rule.wl
      : "venue" in rule
        ? rule.venue
        : undefined;
  if (!key) return;
  const label = !rule
    ? "Full season"
    : noun.charAt(0).toUpperCase() + noun.slice(1);
  const short = !rule ? "Season" : label.replace(/ games$/, "");
  return {
    key,
    noun,
    label,
    short,
    games: rule && "wl" in rule ? label : short + " GP",
    minimum: min?.minimum ?? 1,
  };
}

const weights: Record<string, string> = {
  fg_pct: "total_fga",
  fg3_pct: "total_fg3a",
  ft_pct: "total_fta",
  efg_pct: "total_fga",
};
const slot = (s: string) => (s === "games" ? "appearances" : "attempts");

// A difference compares the two actual operands, in formula order. Only
// describe a league baseline when its population and weights are known.
export function comparisonBasis(r: StudyResult) {
  const stages = r.request.stages,
    match = stages.at(-1);
  if (
    match?.kind !== "match" ||
    match.name !== r.view ||
    match.compute?.length !== 1 ||
    match.rank?.focus_id ||
    match.rank?.within?.length ||
    match.rank?.percentile ||
    !match.on
  )
    return;
  const [formula] = match.compute,
    delta = formula.id;
  if (
    formula.op !== "difference" ||
    formula.args?.length !== 2 ||
    (match.rank && match.rank.column !== delta)
  )
    return;
  const [left, right] = formula.args;
  if (
    typeof left !== "string" ||
    typeof right !== "string" ||
    !r.columns[left] ||
    !r.columns[right] ||
    !r.columns[delta] ||
    r.columns[left].unit !== r.columns[right].unit
  )
    return;
  const [from, key] = left.split("."),
    [to, target] = right.split(".");
  const first = stages.find((s) => s.name === from),
    second = stages.find((s) => s.name === to);
  if (
    first?.kind !== "games" ||
    !second ||
    from === to ||
    !first.measures.includes(key)
  )
    return;
  const league = second.kind === "summary";
  const other = league ? stages.find((s) => s.name === second.source) : second;
  if (
    other?.kind !== "games" ||
    !other.measures.includes(key) ||
    first.season !== other.season ||
    first.season_type !== other.season_type ||
    [first, other].some(
      (s) =>
        s.opposed ||
        s.compute?.length ||
        s.having?.length ||
        s.rank ||
        (s.player_ids?.length ?? 0) > 1,
    )
  )
    return;
  const a = playerScope(first),
    b = playerScope(other);
  if (!a || !b) return;
  const rate = r.columns[left].unit === "fraction";
  const metric = key.replace(/^avg_/, "") as Metric;
  const unit = labels[metric],
    weight = rate ? weights[key] : "games";
  if (
    !unit ||
    !metricLabels[metric] ||
    (rate ? !weight : !key.startsWith("avg_")) ||
    r.columns[delta].unit !==
      (rate ? "percentage points" : r.columns[left].unit)
  )
    return;
  const filter = match.having?.[0];
  if (
    filter &&
    (match.having!.length !== 1 ||
      filter.column !== delta ||
      filter.value !== 0 ||
      filter.op !== "gt")
  )
    return;
  if (league) {
    const average = second.metrics.find((m) => m.id === target);
    if (
      match.mode !== "benchmark" ||
      match.left !== from ||
      match.right !== to ||
      match.on.length ||
      other.player_ids?.length ||
      a.key !== b.key ||
      a.minimum !== b.minimum ||
      second.by?.length ||
      second.compute?.length ||
      second.having?.length ||
      second.rank ||
      second.metrics.length !== 2 ||
      stages.length !== (other === first ? 3 : 4) ||
      average?.op !== "mean" ||
      average.column !== key ||
      average.weight !== weight ||
      !second.metrics.some(
        (m) => m.op === "sum" && m.id === weight && m.column === weight,
      )
    )
      return;
  } else if (
    stages.length !== 3 ||
    ![match.left, match.right].includes(from) ||
    ![match.left, match.right].includes(to) ||
    match.on.join() !== "player" ||
    key !== target ||
    a.key === b.key ||
    (first.player_ids?.join() ?? "") !== (other.player_ids?.join() ?? "")
  )
    return;
  if (
    [first, other].some((s) =>
      s.measures.some((m) => m !== key && !(league && m === weight)),
    )
  )
    return;
  const ga = from + ".games",
    gb = to + "." + (league ? weight : "games");
  if (!r.columns[ga] || !r.columns[gb]) return;
  const label = league ? (a.minimum > 1 ? "Field" : "League") : b.label;
  const captions: Record<string, string> = {
    [ga]: league ? "GP" : a.games,
    [left]: league ? unit : a.short + " " + unit,
    [right]: (league ? label : b.short) + " " + unit,
    [gb]: league ? (rate ? "Total attempts" : "Appearances") : b.games,
    [delta]: "Gap · " + (rate ? "pp" : unit),
    ...(league && rate
      ? {
          [from + "." + weight]: r.columns[from + "." + weight]?.unit.replace(
            "FG3A",
            "3PA",
          ),
        }
      : {}),
    [from + ".first_date"]: (league ? "" : a.label + " · ") + "First game",
    [from + ".last_date"]: (league ? "" : a.label + " · ") + "Last game",
    [to + ".first_date"]: b.label + " · First game",
    [to + ".last_date"]: b.label + " · Last game",
  };
  return {
    match,
    delta,
    a,
    b,
    ga,
    gb,
    left,
    right,
    league,
    leagueWide: league && a.minimum <= 1,
    rate,
    metric,
    weight,
    unit,
    label,
    captions,
    filter,
    first,
    other,
    ids: first.player_ids,
  };
}

function participant(row: StudyRow) {
  const e = row.evidence;
  return typeof row.keys.player === "number" &&
    typeof row.labels.player === "string" &&
    e.eligibility_complete &&
    e.membership_complete &&
    !row.missing.length &&
    !row.context.empty &&
    !e.outcomes?.length
    ? row.labels.player
    : undefined;
}

export function verifiedSubject(row: StudyRow) {
  return row.evidence.uncertain_measures.length ? undefined : participant(row);
}

// A complete rank can coexist with a changing weighted average. Check
// the player's fixed sample and both supplied intervals. Never assign a
// rank using rounded results or a midpoint of the league estimates.
function boundedBenchmark(
  r: StudyResult,
  row: StudyRow,
  pair: NonNullable<ReturnType<typeof comparisonBasis>>,
  who: string,
): StudyStory | undefined {
  const {
    a,
    ga,
    gb,
    left,
    right,
    delta,
    unit,
    rate,
    match,
    label,
    filter,
    weight,
    metric,
  } = pair;
  const e = row.evidence;
  const x = limits(row, left),
    y = limits(row, right),
    d = limits(row, delta);
  const n = row.values[ga],
    m = limits(row, gb);
  if (
    !pair.league ||
    !r.generation ||
    r.complete ||
    r.support ||
    r.drill != null ||
    r.offset ||
    !r.membership_complete ||
    r.additional_possible_groups ||
    r.possible_entrants?.length ||
    r.stages.some((s) => !s.membership_complete || s.rank_complete === false) ||
    (match.rank &&
      (row.rank !== 1 ||
        !r.rank_complete ||
        e.position_complete !== true ||
        !e.ties_complete)) ||
    !x ||
    x[0] !== x[1] ||
    !y ||
    y[0] === y[1] ||
    !d ||
    d[0] === d[1] ||
    !m ||
    !m.every((k) => Number.isSafeInteger(k) && k > 0) ||
    typeof n !== "number" ||
    !Number.isSafeInteger(n) ||
    n < a.minimum ||
    (!rate && m[0] < n) ||
    (filter && d[0] <= 0) ||
    ![right, delta].every((k) => e.uncertain_measures.includes(k)) ||
    e.uncertain_measures.some((k) => ![right, delta, gb].includes(k)) ||
    Object.keys(e.value_ranges).some(
      (k) => !e.uncertain_measures.includes(k),
    ) ||
    (m[0] !== m[1]) !== e.uncertain_measures.includes(gb)
  )
    return;
  const basis = rate
    ? linkedVolume(metric, row.rate_inputs[left], x[0], n, " of ")
    : undefined;
  if (rate && (!basis || y[0] < 0 || (metric !== "efg_pct" && y[1] > 1)))
    return;
  const value = differenceBand(x, y, d, "average", unit, rate);
  if (!value) return;
  const field = pair.leagueWide ? "league average" : "qualifying average";
  // Never present a long decimal as a settled answer. A short preview is
  // safe only when both limits produce the same signed reading. Retain
  // the limits in the card and on every standalone rendering.
  const gap = d.map((n) => displayGap(rate ? "points" : "average", n, unit));
  const compact =
    gap[0].signed === gap[1].signed && !gap[0].small && !gap[1].small;
  const shown = y.map((n) => basketballNumber(n, rate));
  const reference =
    shown[0] === shown[1]
      ? "about " + shown[0]
      : "between " + outcomeLabels(y, right, rate).join(" and ");
  const range = outcomeLabels(d, delta, false)
    .map((text, i) => (d[i] > 0 ? "+" : "") + text)
    .join(" to ");
  const count = sampleCount(n, a.noun);
  const volume =
    m[0] === m[1]
      ? plural(m[0], slot(weight).slice(0, -1))
      : outcomeRange(m, gb, false) + " " + slot(weight);
  const first = basketballNumber(x[0], rate);
  const covered = new Set([pair.other.name, match.right]);
  const notices = warningNotes(r).filter((text) => {
    const code = annotation(r, text);
    return !(
      code?.code === "marked_values" ||
      (code?.code === "unresolved_stage" && code.key && covered.has(code.key))
    );
  });
  return {
    identity: row,
    heading:
      (match.rank ? "#1 · " : "") + (filter ? "Above " : "Gap vs ") + field,
    value: compact ? "≈ " + gap[0].signed : value,
    unit: rate ? "pp" : unit,
    sample: [count, basis].filter(Boolean).join(" · "),
    sentence:
      who +
      (rate
        ? " shot " + first + " (" + unit + ")"
        : " averaged " +
          first +
          " " +
          metricLabels[metric].toLowerCase() +
          " per game") +
      ". The " +
      field +
      " is " +
      reference +
      (rate ? "" : " " + unit) +
      ".",
    conditions: [
      a.key !== "season" && a.label + " only",
      a.minimum > 1 && "Minimum " + plural(a.minimum, "game"),
      n < 5 && "Small sample",
      match.rank?.top && "Top " + plural(match.rank.top, "rank") + " with ties",
    ]
      .filter(Boolean)
      .join(" · "),
    coverage:
      (match.rank ? "First place confirmed. " : "") +
      "The average and gap may change." +
      (compact
        ? " Possible gap " +
          range +
          " " +
          (rate ? "percentage points" : unit) +
          "."
        : ""),

    detail: label + " average based on " + volume + ".",
    notices,
    tableTitle: unit + " vs " + field,
  };
}

export function comparisonStory(
  r: StudyResult,
  row: StudyRow,
  outputs?: { pair: ReturnType<typeof comparisonBasis> },
  unsafe = false,
): StudyStory | undefined {
  const pair = outputs ? outputs.pair : comparisonBasis(r),
    who = participant(row);
  if (!pair || !who || (pair.ids?.length && pair.ids[0] !== row.keys.player))
    return;
  if (unsafe) return boundedBenchmark(r, row, pair, who);
  if (
    !r.complete ||
    !r.membership_complete ||
    row.evidence.uncertain_measures.length ||
    r.stages.some(
      (s) =>
        !s.membership_complete ||
        s.rank_complete === false ||
        (!s.complete &&
          (s.name === r.view ||
            !notice(r, "settled_stage", (n) => n.key === s.name))),
    )
  )
    return;
  const {
    match,
    delta,
    ga,
    gb,
    left,
    right,
    rate,
    unit,
    league,
    label,
    a,
    b,
    metric,
    weight,
    filter,
  } = pair;
  const { values: v } = row;
  const x = v[left],
    y = v[right],
    n = v[ga],
    m = v[gb],
    diff = v[delta];
  if (
    typeof x !== "number" ||
    typeof y !== "number" ||
    typeof diff !== "number" ||
    typeof n !== "number" ||
    typeof m !== "number" ||
    ![x, y, diff, n, m].every(Number.isFinite) ||
    n <= 0 ||
    m <= 0 ||
    n < a.minimum ||
    (!league && m < b.minimum) ||
    (filter && diff <= 0) ||
    !verifiedChange(x, y, diff, rate ? "points" : "absolute")
  )
    return;
  const firstBasis = rate
      ? linkedVolume(metric, row.rate_inputs[left], x, n, " of ")
      : undefined,
    secondBasis =
      rate && !league
        ? linkedVolume(metric, row.rate_inputs[right], y, m, " of ")
        : undefined;
  if (rate && (!firstBasis || (!league && !secondBasis))) return;
  const count = sampleCount(n, a.noun),
    basis = league
      ? plural(m, slot(weight).slice(0, -1))
      : sampleCount(m, b.noun);
  const display = distinctLabels([x, y], rate);
  const first = display.get(x) ?? basketballNumber(x, rate),
    second = display.get(y) ?? basketballNumber(y, rate);
  const subject = metricLabels[metric].toLowerCase();
  const field = pair.leagueWide ? "league average" : "qualifying average";
  const stat = rate ? unit : subject + " per game";
  const measure = displayGap(
    rate ? "points" : "average",
    diff,
    unit,
    first,
    second,
    undefined,
    [x, y],
  );
  const gap =
    measure.magnitude + " " + measure.unit + (diff > 0 ? " above" : " below");
  const tableTitle = league ? unit + " vs " + field : unit + " comparison";
  const min = [
    a.minimum > 1 &&
      "Minimum " +
        plural(a.minimum, "game") +
        (league
          ? ""
          : a.minimum === b.minimum
            ? " in each sample"
            : " (" + a.label + ")"),
    !league &&
      b.minimum > 1 &&
      b.minimum !== a.minimum &&
      "Minimum " + plural(b.minimum, "game") + " (" + b.label + ")",
  ]
    .filter(Boolean)
    .join(" · ");
  const extra = league && a.key !== "season" ? a.label + " only" : "";
  const threshold = filter && !match.rank?.top && league && !r.support;
  const tiny = n < 5 || (!league && m < 5);
  const conditions = [
    extra,
    min,
    tiny && "Small sample",
    match.rank?.top &&
      "Top " +
        match.rank.top +
        (match.rank.top === 1 ? " rank" : " ranks") +
        " with ties",
  ]
    .filter(Boolean)
    .join(" · ");
  if (!league && !match.rank && !pair.ids?.length) return;
  if (!match.rank) {
    return {
      rounding: measure.rounding && league ? measure : undefined,
      sides: [
        {
          label: league ? who : a.label,
          count,
          value: first,
          metric,
          basis: rate ? "fraction" : "average",
          unit,
          detail: firstBasis,
          n: x,
        },
        {
          label: league ? label + " average" : b.label,
          count: basis,
          value: second,
          metric,
          basis: rate ? "fraction" : "average",
          unit,
          detail: secondBasis,
          n: y,
        },
      ],
      heading: league ? "" : who,
      unit,
      tableTitle,
      conditions,
      sentence: league
        ? diff === 0
          ? `${who} matched the ${field} in ${unit}.`
          : rate
            ? `${who}’s ${unit} was ${gap} the ${field}.`
            : `${who} averaged ${gap.replace(unit, stat)} the ${field}.`
        : `${who} ${rate ? "posted" : "averaged"} ${first} ${rate ? unit : subject} in ${count} and ${second} in ${basis}.`,
    };
  }
  const refined = studyPrecision(r)?.label(diff);
  const magnitude =
    refined?.replace(/^-/, "") ?? (measure.small ? "<" : "") + measure.value;
  const headline = diff === 0 ? "Even" : (diff > 0 ? "+" : "−") + magnitude;
  const sample = threshold
    ? plural(r.group_count, "player") + " qualified"
    : undefined;
  const reading = rate ? `${first} ${unit}` : `${first} ${subject}`;
  const reference = rate ? second : `${second} ${unit}`;
  const starter = threshold ? who + " led the group and" : who;
  const lead =
    n === 1 && !rate && metric === "pts"
      ? `${starter} scored ${x} ${x === 1 ? "point" : "points"} in ${count}`
      : `${starter} ${rate ? "posted" : "averaged"} ${reading} in ${count}`;
  const summary = league
    ? `${lead}, compared with the ${field} of ${reference}.`
    : b.key === "season"
      ? `${lead} and averaged ${reference} across all ${basis}.`
      : `${lead} and ${second} in ${basis}.`;
  return {
    identity: row,
    rounding: measure.rounding ? measure : undefined,
    heading: threshold
      ? "Above " + field
      : "#" +
        row.rank +
        " · " +
        (league ? "vs " + field : a.label + " vs " + b.label.toLowerCase()),
    value: headline,
    unit: diff === 0 ? "" : rate ? "pp" : unit,
    sample,
    sentence: summary,
    conditions,
    detail: league
      ? `${label} average based on ${basis}.`
      : measure.rounding
        ? undefined
        : "The gap uses the unrounded values.",
    tableTitle,
  };
}

// Rows outside the current page never determine a rank here. The
// population and its positions always come from the original result.
export function studyPrecision(r: StudyResult) {
  const key = r.request.stages.find((s) => s.name === r.view)?.rank?.column;
  if (!key) return;
  const unit = r.columns[key]?.unit;
  if (unit !== "fraction" && !unit?.endsWith("/G")) return;
  // Prepared readings already distinguish close values. Compute a page
  // override only if a fallback actually needs a label for this column.
  let labels: Map<number, string> | undefined;
  const label = (value: number) => {
    labels ??= distinctLabels(
      r.rows.map((row) => {
        const n = row.values[key];
        return typeof n === "number" &&
          !row.missing.includes(key) &&
          !row.evidence.uncertain_measures.includes(key)
          ? n
          : null;
      }),
      unit === "fraction",
    );
    return labels.get(value);
  };
  return { key, label };
}

// Support rows are stage records, not necessarily distinct player-games.
// A league baseline may reuse the same stage or count a player's games
// again in a separate population. Don't subtract to infer missing games.
export function comparisonEvidence(
  r: StudyResult,
  outputs?: { pair: ReturnType<typeof comparisonBasis> },
) {
  if (
    r.drill == null ||
    !r.support ||
    r.support.scope ||
    r.rows.length !== 1 ||
    !r.membership_complete ||
    !r.complete
  )
    return;
  const pair = outputs ? outputs.pair : comparisonBasis(r),
    row = r.rows[0],
    who = verifiedSubject(row);
  if (!pair || !who) return;
  const { a, b, first, other, league, ga, gb, weight } = pair;
  const n = row.values[ga],
    m = row.values[gb],
    total = r.support.count;
  if (typeof n !== "number" || typeof m !== "number" || n <= 0 || m <= 0)
    return;
  const field = pair.leagueWide ? "League" : "Qualifiers";
  if (!league) {
    if (total !== n + m) return;
    return {
      note:
        `${sampleCount(n, a.noun)} and ${sampleCount(m, b.noun)} for ${who}.` +
        (a.key === "season" || b.key === "season"
          ? " The full season includes the smaller sample."
          : ""),
      label: (stage: string) =>
        stage === first.name
          ? a.label
          : stage === other.name
            ? b.label
            : undefined,
    };
  }
  const shared = first === other;
  if (total < n || (weight === "games" && total !== m + (shared ? 0 : n)))
    return;
  const count = `${sampleCount(n, a.noun)} for ${who}`;
  return {
    note: shared
      ? `The ${field.toLowerCase()} total includes ${count}.`
      : `${count}, plus ${pair.leagueWide ? "the league" : "all qualifiers"} including those games. Each player appearance counts separately.`,
    label: (stage: string, id?: number | null) =>
      stage === first.name && (!shared || id === row.keys.player)
        ? "Player"
        : stage === other.name
          ? field
          : undefined,
  };
}
