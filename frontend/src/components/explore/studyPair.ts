import type { GameStage, StudyResult, StudyRow } from "../../api/study";
import { metricLabels, type Metric } from "../../api/search";
import {
  amount,
  plural,
  basketballNumber,
  distinctLabels,
} from "../../lib/resultDisplay";
import { labels, sampleCount } from "./split";
import { gapMagnitude } from "./boardColumns";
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
  const label =
    noun === "games"
      ? "Full season"
      : noun.charAt(0).toUpperCase() + noun.slice(1);
  return { noun, label, minimum: min?.minimum ?? 1 };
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
      a.noun !== b.noun ||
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
    a.noun === b.noun ||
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
  const short = (label: string) =>
    label === "Full season" ? "Season" : label.replace(/ games$/, "");
  const games = (label: string) =>
    label === "Wins" || label === "Losses" ? label : short(label) + " GP";
  const label = league ? (a.minimum > 1 ? "Field" : "League") : b.label;
  const captions: Record<string, string> = {
    [ga]: league ? "GP" : games(a.label),
    [left]: league ? unit : short(a.label) + " " + unit,
    [right]: short(label) + " " + unit,
    [gb]: league ? (rate ? "Total attempts" : "Appearances") : games(label),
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

function above(value: number, unit: string, rate: boolean) {
  const { value: n, small } = gapMagnitude(unit, value);
  return value === 0
    ? "matched"
    : (small ? "less than " : "") +
        n +
        " " +
        (rate ? "percentage points" : unit) +
        (value > 0 ? " above" : " below");
}
export function verifiedSubject(row: StudyRow) {
  const e = row.evidence;
  return typeof row.keys.player === "number" &&
    typeof row.labels.player === "string" &&
    e.eligibility_complete &&
    e.membership_complete &&
    !e.uncertain_measures.length &&
    !row.missing.length &&
    !row.context.empty &&
    !e.outcomes?.length
    ? row.labels.player
    : undefined;
}

export function comparisonStory(
  r: StudyResult,
  row: StudyRow,
): StudyStory | undefined {
  const pair = comparisonBasis(r),
    who = verifiedSubject(row);
  if (!pair || !who) return;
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
    ids,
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
    (ids?.length && ids[0] !== row.keys.player) ||
    (diff === 0 ? x !== y : diff > 0 ? x <= y : x >= y)
  )
    return;
  if (
    rate &&
    [left, ...(league ? [] : [right])].some(
      (k) => !(Number(row.rate_inputs[k]?.[1]) > 0),
    )
  )
    return;
  const count = sampleCount(n, a.noun),
    basis = league
      ? plural(m, slot(weight).slice(0, -1))
      : sampleCount(m, b.noun);
  const display = distinctLabels([x, y], rate);
  const first = display.get(x) ?? basketballNumber(x, rate),
    second = display.get(y) ?? basketballNumber(y, rate);
  const subject = metricLabels[metric].toLowerCase();
  const field = label === "League" ? "league average" : "qualifying average";
  const stat = rate ? unit : subject + " per game";
  const gap = above(diff, unit, rate);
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
  const extra = league && a.noun !== "games" ? a.label + " only" : "";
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
  if (!league && !match.rank && !ids?.length) return;
  if (!match.rank) {
    const shot = (key: string) => {
      const p = row.rate_inputs[key];
      return rate && p?.[0] != null && p[1] != null
        ? amount(p[0]) + " of " + amount(p[1])
        : undefined;
    };
    return {
      sides: [
        {
          label: league ? who : a.label,
          count,
          value: first,
          unit,
          detail: shot(left),
          n: x,
        },
        {
          label: league ? label + " average" : b.label,
          count: basis,
          value: second,
          unit,
          detail: shot(right),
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
  const measure = gapMagnitude(unit, diff);
  const refined = studyPrecision(r)?.labels.get(diff);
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
    : b.noun === "games"
      ? `${lead} and averaged ${reference} across all ${basis}.`
      : `${lead} and ${second} in ${basis}.`;
  return {
    identity: row,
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
  const labels = distinctLabels(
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
  return labels.size ? { key, labels } : undefined;
}

// Support rows are stage records, not necessarily distinct player-games.
// A league baseline may reuse the same stage or count a player's games
// again in a separate population. Don't subtract to infer missing games.
export function comparisonEvidence(r: StudyResult) {
  if (
    r.drill == null ||
    !r.support ||
    r.support.scope ||
    r.rows.length !== 1 ||
    !r.membership_complete ||
    !r.complete
  )
    return;
  const pair = comparisonBasis(r),
    row = r.rows[0],
    who = verifiedSubject(row);
  if (!pair || !who) return;
  const { a, b, first, other, label, league, ga, gb, weight } = pair;
  const n = row.values[ga],
    m = row.values[gb],
    total = r.support.count;
  if (typeof n !== "number" || typeof m !== "number" || n <= 0 || m <= 0)
    return;
  const field = label === "League" ? "League" : "Qualifiers";
  if (!league) {
    if (total !== n + m) return;
    return {
      note:
        `${sampleCount(n, a.noun)} and ${sampleCount(m, b.noun)} for ${who}.` +
        (a.noun === "games" || b.noun === "games"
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
      : `${count}, plus ${field === "League" ? "the league" : "all qualifiers"} including those games. Each player appearance counts separately.`,
    label: (stage: string, id?: number | null) =>
      stage === first.name && (!shared || id === row.keys.player)
        ? "Player"
        : stage === other.name
          ? field
          : undefined,
  };
}
