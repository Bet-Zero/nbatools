import { notice, tagged, annotation, attributed } from "../../api/notes";
import { plural } from "../../lib/resultDisplay";
import { described } from "./answerMeasures";
import { sampleContrast } from "./sampleContrast";
import { ratingLine } from "./ratingTerms";
import { creditNoun } from "../../api/metricTerms";
import { clubName } from "./gameScope";
import { surname } from "./split";
import { teamMean, gameContext } from "../../lib/gameContext";
import { teamSubject } from "../../lib/studyTeams";
import type { Identities } from "../../api/search";
import type { SearchResult } from "../../api/study";
import { groups } from "../../lib/search";
import { countMatches } from "./outcome";
import type { SampleRow } from "./logs";
import type { Sample } from "./answer";
import {
  nouns,
  shot,
  verifiedShots,
  spokenCredit,
  differenceWords,
} from "./linePhrase";
import { splitLabel } from "./answerSplit";
import { splitDifference } from "../../lib/splitDifference";
import {
  minuteRate,
  displayGap,
  verifiedChange,
  verifiedRate,
  type DisplayGap,
} from "../../lib/quantities";
import type { Facts } from "./answer";
import type { Measure } from "./answerMeasures";

export function sampleRow(
  a: Facts,
  x: Sample,
  label = x.name,
): SampleRow | undefined {
  if ("view" in a.source || !("sample" in x.row)) return;
  return {
    result: a.source,
    row: x.row,
    label,
    drill: x.drill,
    key: "group:" + x.drill,
  };
}

// A comparison can request the games themselves. Keep those lists
// attached to the original subjects, independent of the table order.
export function gameLists(
  a: Facts,
  layout: ReturnType<typeof comparisonLayout>,
) {
  if (
    layout !== "subjects" ||
    "view" in a.source ||
    a.source.request.calculation !== "games"
  )
    return;
  return a.ordered
    .map((x) => sampleRow(a, x))
    .filter((row): row is SampleRow => !!row);
}

// The engine reports group count before slicing an unranked result.
// A nonbinding cap is safe only for the full set of original operands
// with the full count of qualifying performances. Ordinary page, identity,
// completeness and credit checks still apply independently.
export function displayPopulation(
  r: import("../../api/study").SearchResult,
  rows: Sample[],
): "limited" | "full" | undefined {
  if ("view" in r || r.request.rank || r.request.limit == null) return "full";
  const limit = r.request.limit,
    population = r.qualified?.performances;
  if (
    !Number.isSafeInteger(limit) ||
    limit < 1 ||
    !r.generation ||
    !r.complete ||
    r.request.include_ties ||
    r.request.split_by_player ||
    r.counterpart ||
    r.context_only ||
    r.drill != null ||
    r.offset ||
    r.has_more ||
    !Number.isSafeInteger(population) ||
    rows.length !== Math.min(limit, r.group_count)
  )
    return;
  const represented = rows.reduce((n, x) => n + (x.games ?? 0), 0);
  if (limit >= r.group_count)
    return represented === population ? "full" : undefined;
  if (
    population > represented &&
    rows.every(
      (x, i) =>
        x.dates &&
        x.drill === i &&
        x.games &&
        x.ids &&
        x.ids.length === Math.min(100, x.games) &&
        new Set(x.ids).size === x.ids.length &&
        x.ids.every(Boolean),
    )
  )
    return "limited";
}

// First identify the requested subjects absent from the displayed rows.
// Only a verified whole population can say they failed to qualify.
export function unshownSubjects(
  r: SearchResult,
  ids: number[],
  rows: Sample[],
  subject: "player" | "team",
  identities?: Pick<Identities, "players" | "teams">,
) {
  if (
    ids.length < 2 ||
    ids.length <= rows.length ||
    new Set(ids).size !== ids.length ||
    new Set(rows.map((x) => x.id)).size !== rows.length ||
    rows.some((x) => x.id == null || !ids.includes(x.id)) ||
    r.offset ||
    r.drill != null ||
    r.has_more ||
    !r.complete ||
    !r.generation
  )
    return;
  // An absent subject can answer a game-count question numerically only
  // if every matching appearance survives into the returned groups.
  let zero: boolean;
  if ("view" in r) {
    const stage = r.request.stages.find((s) => s.name === r.view);
    const meta = r.stages?.find((s) => s.name === r.view);
    if (
      !meta?.complete ||
      !meta.membership_complete ||
      meta.additional_possible_groups ||
      meta.excluded?.unresolved ||
      meta.excluded?.withheld_subjects ||
      meta.groups !== r.group_count ||
      !r.membership_complete ||
      r.support ||
      stage?.kind !== "games" ||
      stage.rank ||
      stage.window ||
      stage.shots ||
      stage.member ||
      stage.boundary ||
      (stage.opposed &&
        (r.request.stages.length !== 1 ||
          ids.length !== 2 ||
          rows.length !== 1)) ||
      stage.grid ||
      stage.subtotals?.length ||
      stage.bands?.length
    )
      return;
    zero =
      !stage.opposed &&
      stage.measures.length === 1 &&
      stage.measures[0] === "games" &&
      !stage.compute?.length &&
      !stage.having?.length &&
      !stage.minimums?.length &&
      meta.inputs === rows.length &&
      !!meta.excluded &&
      Object.values(meta.excluded).every((n) => n === 0);
  } else {
    const q = r.request;
    if (
      q.limit != null ||
      q.rank ||
      q.split_by_player ||
      q.analysis?.within.length ||
      q.matchup ||
      q.sequence ||
      q.court_minutes ||
      r.counterpart ||
      r.context_only ||
      (r.qualified_group_count != null &&
        r.qualified_group_count !== r.group_count)
    )
      return;
    const count = rows.reduce((n, x) => n + (x.games ?? 0), 0);
    zero =
      q.calculation === "count" &&
      (!q.analysis ||
        (q.analysis.measures.length === 1 &&
          q.analysis.measures[0] === "games" &&
          !q.analysis.having.length &&
          !q.analysis.minimums.length)) &&
      q.minimum === 1 &&
      !q.min_attempts &&
      r.matched?.performances === count &&
      r.qualified?.performances === count;
  }
  const missing = ids.filter((id) => !rows.some((x) => x.id === id));
  const name = (id: number) => {
    const options = identities?.[
      subject === "player" ? "players" : "teams"
    ].filter((v) => v.id === id);
    if (options?.length === 1 && options[0].name) {
      const label = options[0].name;
      if ("view" in r && subject === "team") {
        const stage = r.request.stages.find((s) => s.name === r.view);
        if (stage?.kind === "games") return teamSubject(id, label, stage);
      }
      return label;
    }
    if (subject === "player" && ids.length === 2 && missing.length === 1)
      return "the other player (name unavailable)";
    return (
      "selected " +
      subject +
      " " +
      (ids.indexOf(id) + 1) +
      " (name unavailable)"
    );
  };
  const list = new Intl.ListFormat("en");
  return {
    zero,
    missing: list.format(missing.map(name)),
    who: ids
      .map((id) => rows.find((x) => x.id === id)?.name || name(id))
      .join(" vs. "),
  };
}

// A team entering its first game has no win percentage. The mean of
// its defined percentages is useful. It does not certify a full comparison.
// Require the coded exclusion to account for the entire omitted sample.
export function pregameSample(
  r: SearchResult,
  rows: Sample[],
  measures: Measure[],
) {
  if (
    "view" in r ||
    r.request.metric !== "pregame_pct" ||
    r.request.period ||
    !r.complete ||
    !r.generation ||
    r.display_complete === false ||
    r.context_only ||
    r.membership_complete === false ||
    r.rank_complete === false ||
    r.possible_entrants?.length ||
    r.additional_possible_groups ||
    !r.excluded ||
    !Number.isSafeInteger(r.excluded) ||
    r.excluded < 1 ||
    measures.length !== 1 ||
    measures[0].metric !== r.request.metric ||
    measures[0].basis !== "fraction" ||
    !rows.every((x) => {
      const v = x.values[measures[0].key];
      return (
        "sample" in x.row &&
        teamMean(r.request, x.row) &&
        v &&
        !v.uncertain &&
        v.raw === x.row.sample.average
      );
    }) ||
    rows.reduce((n, x) => n + (x.games ?? 0), 0) !== r.qualified?.performances
  )
    return;
  const excluded = notice(
    r,
    "excluded_context",
    (info) => info.count === r.excluded,
  );
  if (
    !excluded ||
    r.notes.some((n) => n !== excluded && tagged(r, n, "excluded_context"))
  )
    return;
  const teams = r.request.subject === "team";
  const counts = annotation(r, excluded)?.by_subject;
  let attribution = "";
  if (attributed(counts, r.excluded) && counts.length === rows.length) {
    const byID = new Map(counts);
    const names = shortNames(rows);
    if (
      new Set(names).size === rows.length &&
      new Set(rows.map((x) => x.id)).size === rows.length &&
      rows.every((x) => x.id && byID.has(x.id))
    ) {
      attribution = counts.every(([, n]) => n === 1)
        ? "one each"
        : names.map((name, i) => name + " " + byID.get(rows[i].id!)).join(", ");
    }
  }
  const reason =
    plural(r.excluded, teams ? "team game" : "appearance") +
    " excluded" +
    (attribution ? " (" + attribution + ")" : "") +
    " · no prior record in this competition.";
  const meaning = teams
    ? "Average team win percentage entering each game."
    : "Average team win percentage entering each player’s games.";
  const text = meaning + " GP counts games with a known percentage. " + reason;
  return {
    reason,
    text,
    captionNotes: r.notes.filter(
      (n) => n === excluded || tagged(r, n, "pregame", "equal_games"),
    ),
  };
}

// Question semantics and data eligibility are independent. An incomplete
// comparison remains a comparison but cannot use a definitive two-sided claim.
export function comparisonLayout(a: Facts) {
  const q = a.scope;
  if (
    a.report?.year &&
    a.subjects &&
    a.comparable &&
    !a.report.stage.having?.length &&
    a.ordered.length >= 2 &&
    a.ordered.every((x) =>
      a.measures.every(
        (m) => !x.values[m.key].uncertain && x.values[m.key].raw != null,
      ),
    )
  )
    return "subjects" as const;
  if (
    !q ||
    (!a.comparable && !a.subset) ||
    !a.ordered.length ||
    !a.measures.length ||
    !a.measures.every(described) ||
    a.measures.some(
      (c) => c.expression && a.rows.some((x) => x.values[c.key]?.uncertain),
    ) ||
    (q.basis && q.basis !== "game")
  )
    return;
  if (!("calculation" in q) && (q.shots || q.window)) return;
  if (
    a.subjects &&
    (a.ordered.length >= 2 || a.subset) &&
    ("calculation" in q
      ? [
          "average",
          "total",
          "count",
          "games",
          "high",
          "low",
          "rate",
          "record",
          "wins",
          "losses",
        ].includes(q.calculation)
      : a.measures.every(
          (c) =>
            c.basis !== "value" &&
            c.basis !== "relative" &&
            c.basis !== "points",
        ))
  )
    return "subjects" as const;
  if (
    a.purpose === "split" &&
    a.dimension !== "presence" &&
    a.ordered.every((x) => splitLabel(a, x) && x.name === a.ordered[0].name) &&
    ("calculation" in q
      ? [
          "rate",
          "average",
          "record",
          "total",
          "count",
          "wins",
          "losses",
        ].includes(q.calculation)
      : a.measures.every((c) =>
          [
            "average",
            "fraction",
            "total",
            "count",
            "record",
            "median",
            "deviation",
            "ratio",
          ].includes(c.basis),
        ))
  )
    return "dimension" as const;
}
// Compare the original group, never the currently selected names or the
// rounded labels. Equal displayed values need not represent a shared lead.
function comparisonLead(a: Facts, measure: Measure) {
  const values = a.ordered.map((x) => x.values[measure.key]);
  if (
    values.some(
      (v) =>
        v?.uncertain ||
        v?.raw == null ||
        !Number.isFinite(v.raw) ||
        (((measure.basis === "fraction" &&
          !gameContext(measure.metric)?.standing) ||
          (measure.basis === "percent" &&
            gameContext(measure.metric)?.percentage)) &&
          !verifiedRate(
            measure.metric,
            v.raw,
            v.inputs,
            measure.basis === "percent",
          )),
    )
  )
    return;
  const high = (measure.extreme === "low" ? Math.min : Math.max)(
    ...values.map((v) => v.raw!),
  );
  const leaders = values.flatMap((v, i) => (v.raw === high ? [i] : []));
  const text = values[leaders[0]].text;
  return {
    leaders,
    tied: leaders.length === values.length,
    text,
    rounding: values.some((v) => v.raw !== high && v.text === text),
  };
}

type High = NonNullable<ReturnType<typeof comparisonLead>>;

export function comparisonHighs(a: Facts) {
  if (!a.comparable || a.ordered.length < 3 || !a.subjects) return;
  const highs = new Map<string, High>();
  for (const c of a.measures) {
    const result = comparisonLead(a, c);
    if (result) highs.set(c.key, result);
  }
  return highs;
}

// A multi-person line can have a different leader for each credit.
// Join only identical leader sets and never convert higher into better.
export function highSummary(
  a: Facts,
  highs: Map<string, High>,
  columns: Measure[],
  names: string[],
  among = "",
) {
  if (new Set(names).size !== names.length) return;
  const grouped = new Map<string, { lead: High; measures: Measure[] }>();
  let rounding = false;
  for (const c of columns) {
    const lead = highs.get(c.key);
    if (!lead) continue;
    rounding ||= lead.rounding;
    const key = lead.leaders.join();
    const group = grouped.get(key);
    if (group) group.measures.push(c);
    else grouped.set(key, { lead, measures: [c] });
  }
  if (!grouped.size) return;
  const list = new Intl.ListFormat("en");
  const clauses = Array.from(grouped.values(), ({ lead, measures }) => {
    const known =
      !a.period &&
      measures.every(
        (c) =>
          !c.combination &&
          nouns[c.metric] &&
          !c.outcome &&
          c.metric !== "games" &&
          (c.basis === "average" || c.basis === "total"),
      );
    const simple =
      known &&
      measures.every(
        (c) =>
          c.basis === measures[0].basis &&
          c.perMinutes === measures[0].perMinutes,
      );
    const average = simple && measures[0].basis === "average";
    const per = measures[0].perMinutes;
    const quantity =
      known &&
      !lead.tied &&
      measures.some((c) => c.metric === "tov" || c.metric === "pf");
    const credits = simple
      ? (average ? "" : "total ") +
        list.format(measures.map((c) => nouns[c.metric])) +
        (average ? (per ? " " + minuteRate(per) : " per game") : "")
      : list.format(
          measures.map((c) =>
            !known
              ? c.label
              : c.basis === "total"
                ? "total " + nouns[c.metric]
                : nouns[c.metric] +
                  (c.perMinutes ? " " + minuteRate(c.perMinutes) : " per game"),
          ),
        );
    const who = lead.tied
      ? "All " + names.length
      : list.format(
          lead.leaders.map((i) =>
            a.subject === "team" ? clubName(names[i]) : names[i],
          ),
        );
    const verb = quantity
      ? lead.leaders.length > 1
        ? " tied for the most "
        : " had the most "
      : lead.tied
        ? " tied in "
        : lead.leaders.length > 1
          ? " tied for the lead in "
          : " led in ";
    return {
      who,
      credits,
      verb,
      tied: lead.tied,
      sole: !quantity && lead.leaders.length === 1 && measures.length === 1,
    };
  });
  const leadIndex = clauses.findIndex((c) => !c.tied);
  const start = (s: string, i = 0) =>
    among && i === leadIndex ? among + s : s.replace(/^the /, "The ");
  const text =
    clauses.length > 1 && clauses.every((c) => c.sole)
      ? list.format(
          clauses.map((c, i) =>
            i ? c.who + " in " + c.credits : start(c.who) + c.verb + c.credits,
          ),
        )
      : clauses.map((c, i) => start(c.who, i) + c.verb + c.credits).join(". ");
  return (
    text + "." + (rounding ? " The comparison uses unrounded values." : "")
  );
}

function deltaFor(
  a: Facts,
  c: Measure,
  layout: ReturnType<typeof comparisonLayout>,
) {
  const {
    source: r,
    operands: [x, y],
    generation,
  } = a;
  const first = x.values[c.key],
    second = y.values[c.key];
  if (
    !first ||
    !second ||
    first.uncertain ||
    second.uncertain ||
    first.raw == null ||
    second.raw == null
  )
    return;
  const mean = c.basis === "fraction" && gameContext(c.metric)?.standing;
  if (
    mean &&
    ("view" in r ||
      ![x, y].every((s) => "sample" in s.row && teamMean(r.request, s.row)) ||
      (!r.differences && !r.comparison))
  )
    return;
  if (
    !mean &&
    (c.basis === "fraction" ||
      (c.basis === "percent" && gameContext(c.metric)?.percentage)) &&
    [first, second].some(
      (v) => !verifiedRate(c.metric, v.raw, v.inputs, c.basis === "percent"),
    )
  )
    return;
  const count =
    c.basis === "count" && ["wins", "losses", "games"].includes(c.metric);
  if (count && !a.operands.every((x) => countMatches(x, c))) return;
  const left = first.raw,
    right = second.raw;
  const signed = (value: number | null | undefined, reverse = false) => {
    if (value == null || !Number.isFinite(value)) return;
    if (!verifiedChange(left, right, reverse ? -value : value, "absolute"))
      return;
    if (count && (reverse ? -value : value) + right !== left) return;
    if (
      c.basis === "record" &&
      (!x.record || !y.record || (reverse ? -value : value) !== left - right)
    )
      return;
    return displayGap(
      c.basis,
      reverse && value ? -value : value,
      c.label,
      c.basis === "record" ? x.record?.percent : first.text,
      c.basis === "record" ? y.record?.percent : second.text,
      c.rateDigits,
      [left, right],
      c.quotient ? [first.inputs, second.inputs] : undefined,
    );
  };
  // The game protocol omits its related line and differences on counted
  // games, periods and dimension-first groups. All three can still carry
  // the original credits of a complete, unranked two-way partition.
  // A supplied entry (including null) can never be overridden this way.
  // Game highs and lows have one scalar per complete appearance set.
  // This route has no wire gap. An explicit comparison object, even
  // an incomplete one, always retains precedence.
  if (
    c.extreme &&
    layout === "subjects" &&
    !("view" in r) &&
    !("comparison" in r) &&
    !("differences" in r) &&
    !r.counterpart &&
    !r.request.analysis &&
    !r.request.split_by_player &&
    !r.request.split_difference &&
    !r.request.limit &&
    r.drill == null &&
    [x, y].every(
      (s) =>
        "sample" in s.row &&
        s.row.answer_value === s.values[c.key].raw &&
        s.row.value === s.row.answer_value &&
        s.id &&
        s.groups[a.subject] === s.id &&
        s.games &&
        s.row.game_ids.length === Math.min(s.games, 100) &&
        new Set(s.row.game_ids).size === s.row.game_ids.length,
    )
  ) {
    return displayGap("total", left - right, c.label, first.text, second.text);
  }
  const rawPartition =
    !("view" in r) &&
    a.dimension !== "presence" &&
    !!a.dimension &&
    ((count && !r.request.analysis) ||
      !!a.period ||
      ((groups(r.request)[0] === a.dimension || !!r.request.limit) &&
        !r.rows.some((x) => x.line) &&
        !("differences" in r))) &&
    r.differences == null;
  // The game protocol has no two-row delta for a three-way venue split.
  // Compare only the named home and road samples, from raw values.
  if (a.neutral || rawPartition) {
    if (
      !layout ||
      a.period === "quarters" ||
      a.period === "halves" ||
      r.drill != null ||
      (!("view" in r) &&
        (r.counterpart ||
          r.request.split_by_player ||
          r.request.split_difference ||
          r.differences != null)) ||
      (!c.quotient &&
        !(c.expression && c.basis === "ratio") &&
        !["fraction", "average", "total", "count", "record"].includes(
          c.basis,
        )) ||
      (shot[c.metric] &&
        [first, second].some((v) => !verifiedShots(v.inputs, v.raw)))
    )
      return;
    return signed(left - right);
  }
  if (!("view" in r)) {
    const q = r.request;
    if (q.split_difference || q.split_by_player || a.dimension) {
      // Strict teammate guard applies to the original rows, including
      // missing peers, conflicting provenance and unsupported directions.
      if (a.measures.length === 1 || q.split_difference) {
        const s = splitDifference(r);
        if (
          !s ||
          s.key !== c.key ||
          s.fraction !== (c.basis === "fraction" || c.basis === "record")
        )
          return;
        // Teammate splits already follow the requested direction. Other
        // dimensions still carry row zero minus row one on the wire.
        return signed(s.delta, !s.first && x.row === r.rows[1]);
      }
      if (
        !generation ||
        !q.analysis ||
        !r.complete ||
        r.counterpart ||
        !a.dimension
      )
        return;
      // Ordinary multi-measure splits carry an entry for each requested
      // column. The server computes source row zero minus source row one.
      return signed(r.differences?.[c.key], x.row === r.rows[1]);
    }
    const comp = r.comparison;
    if (comp) {
      if (
        comp.first === comp.second ||
        ![x.id, y.id].every((id) => id === comp.first || id === comp.second)
      )
        return;
      if (
        [first, second].some((v) => v.inputs?.[1] != null && !(v.inputs[1] > 0))
      )
        return;
      return signed(comp.differences[c.key], x.id !== comp.first);
    }
    // Without a signed comparison the ordinary game contract only
    // provides comparable operands for these additional row structures.
    // A named game log has no wire delta. Only the planner's
    // full-sample summaries can supply the two raw operands.
    const logPair =
      layout === "subjects" &&
      q.calculation === "games" &&
      !q.analysis &&
      r.drill == null &&
      !r.differences &&
      !r.counterpart &&
      c.key === "primary" &&
      (c.basis === "fraction" ||
        c.basis === "average" ||
        c.basis === "percent" ||
        c.rating) &&
      [x, y].every(
        (t) =>
          "sample" in t.row &&
          Array.isArray(t.row.value) &&
          t.values[c.key].raw === t.row.sample.average,
      );
    if (!q.period && !logPair && (!count || q.analysis)) return;
  }
  // Direct study groups, period results and qualifying-game counts can
  // lack a wire difference. Never infer a requested difference, relative
  // change, winner of a field, or a comparison from a page of evidence.
  if (
    !generation ||
    !r.complete ||
    (!c.quotient &&
      !(c.expression && c.basis === "ratio") &&
      !c.rating &&
      !(c.basis === "percent" && gameContext(c.metric)?.percentage) &&
      ![
        "average",
        "count",
        "total",
        "fraction",
        "record",
        "median",
        "deviation",
      ].includes(c.basis))
  )
    return;
  return signed(left - right);
}
// A regrouped study compares aggregates, not raw player observations.
// The caller must establish the requested sides from the grouping keys.
export function studyPairGap(a: Facts, c: Measure) {
  const r = a.source;
  if (
    !("view" in r) ||
    !a.generation ||
    !a.whole ||
    !a.verifiedRows ||
    !a.complete ||
    !r.complete ||
    r.drill != null ||
    r.offset ||
    r.has_more ||
    a.rank ||
    a.operands.length !== 2 ||
    a.rows.length !== 2 ||
    a.operands[0] === a.operands[1] ||
    a.operands.some((x) => !a.rows.includes(x) || !x.games || !x.certain)
  )
    return;
  return deltaFor(a, c, undefined);
}
export function comparisons(
  a: Facts,
  layout: ReturnType<typeof comparisonLayout>,
  conflict: boolean,
) {
  const gaps = new Map<string, DisplayGap>();
  if (
    conflict ||
    !a.generation ||
    !a.source.complete ||
    !a.comparable ||
    (a.rows.length !== 2 && !a.neutral)
  )
    return gaps;
  for (const c of a.measures) {
    const gap = deltaFor(a, c, layout);
    if (gap) gaps.set(c.key, gap);
  }
  return gaps;
}

export function shortNames(rows: Sample[]) {
  const short = rows.map((x) =>
    x.art.person ? surname(x.name) || x.name : x.name,
  );
  return new Set(short).size === rows.length ? short : rows.map((x) => x.name);
}

// Connect two box credits without treating one leader as the winner
// of the comparison. The same signed operands drive the chart and margins.
export function comparisonLine(a: Facts, gaps: Map<string, DisplayGap>) {
  const { measures, ordered } = a;
  const [c] = measures;
  if (a.subjects && ordered.length === 2 && c?.rating)
    return ratingLine(a, gaps, shortNames(ordered));
  if (a.subjects && ordered.length === 2 && c?.extreme) {
    const g = gaps.get(c.key);
    if (!g) return;
    const names = shortNames(ordered).map((name) =>
      a.subject === "team"
        ? clubName(name) + (/s$/.test(name) ? "’" : "’s")
        : name + "’s",
    );
    const low = c.extreme === "low";
    const i = g.delta < 0 === low ? 0 : 1;
    const noun = nouns[c.metric];
    const quantity =
      g.magnitude +
      " " +
      (noun ? creditNoun(noun, Math.abs(g.delta)) : c.label);
    return {
      lead: g.delta
        ? names[i].replace(/^the /, "The ") + " " + c.extreme + " was "
        : "Both had the same single-game " + c.extreme + " of ",
      first: g.delta ? quantity : ordered[0].values[c.key].text + " " + c.label,
      join: "",
      second: "",
      end: g.delta ? (low ? " below " : " above ") + names[1 - i] + "." : ".",
      rounding: g.rounding,
    };
  }
  if (
    a.subjects &&
    ordered.length === 2 &&
    measures.length === 3 &&
    measures.every((m) => !m.combination && !m.outcome && gaps.has(m.key))
  ) {
    const [one, two] = shortNames(ordered).map((w) =>
      a.subject === "team" ? clubName(w) : w,
    );
    if (one === two) return;
    const line = measures.map((m) => ({ ...m, gap: gaps.get(m.key)! }));
    const tied = line.filter((m) => !m.gap.delta).map((m) => m.label);
    const changing = line.filter((m) => m.gap.delta);
    const per = measures.find((m) => !m.perMinutes) ?? c;
    const either = new Intl.ListFormat("en").format(tied);
    const wording =
      changing.length === 0
        ? "and " + two + " tied in " + either + "."
        : sampleContrast(
            "",
            "than " + two,
            changing,
            differenceWords(per, "", a.period).basis,
            0,
          );
    if (!wording) return;
    return {
      lead: "",
      first: one.replace(/^the /, "The "),
      join: " " + wording,
      second: "",
      end:
        changing.length && tied.length ? " They tied in " + either + "." : "",
      rounding: line.some((m) => m.gap.rounding),
    };
  }
  if (
    !a.subjects ||
    ordered.length !== 2 ||
    measures.length !== 2 ||
    gaps.size !== 2
  )
    return;
  const [first, second] = measures;
  const sameAction = first.basis === second.basis;
  const sameBasis = sameAction && first.perMinutes === second.perMinutes;
  if (sameBasis && first.metric === second.metric) return;
  const clauses = measures.flatMap((c) => {
    const g = gaps.get(c.key);
    if (!g || c.combination || c.outcome) return [];
    if (c.basis === "fraction" && g.rate && shot[c.metric] && !a.period)
      return [
        {
          g,
          label: c.label,
          side: g.delta < 0 ? 1 : 0,
          verb: " led in " + c.label + " by ",
          credit:
            g.magnitude +
            (Number(g.magnitude) === 1
              ? " percentage point"
              : " percentage points"),
          basis: "",
        },
      ];
    if (c.basis !== "average" && c.basis !== "total") return [];
    const w = differenceWords(c, g.magnitude, a.period);
    return w.ordinary && w.noun
      ? [
          {
            g,
            label: c.label,
            side: g.delta < 0 ? 1 : 0,
            verb: w.average ? " averaged " : " recorded ",
            credit: spokenCredit(g.magnitude) + " more " + w.noun,
            basis: w.basis || (sameAction ? "" : " in total"),
          },
        ]
      : [];
  });
  if (clauses.length !== 2) return;
  const names = shortNames(ordered).map((w) =>
    a.subject === "team" ? clubName(w) : w,
  );
  if (names[0] === names[1]) return;
  const start = (s: string) => s.replace(/^the /, "The ");
  // A shared lead in one category leaves the other as the only margin.
  const [x, y] = clauses[0].g.delta ? clauses : clauses.toReversed();
  if (!x.g.delta)
    return {
      lead: start(names[0]) + " and " + names[1] + " tied in ",
      first: clauses[0].label + " and " + clauses[1].label,
      join: "",
      second: "",
      end: ".",
      rounding: false,
    };
  const same = x.side === y.side;
  const other = names[1 - x.side];
  // Read the denominator just once for like credits, but name each
  // basis in a mixed line, including when the leader changes.
  const shared = sameBasis && !!y.g.delta;
  return {
    lead: start(names[x.side]) + x.verb,
    first: x.credit + (same && shared ? "" : x.basis),
    join: !y.g.delta
      ? (x.g.rate ? "" : " than " + other) + ". They tied in "
      : same
        ? !sameAction
          ? " and" + y.verb
          : x.g.rate
            ? " and in " + y.label + " by "
            : " and "
        : " and " + other + y.verb,
    second: y.g.delta ? y.credit + (same || !shared ? y.basis : "") : y.label,
    end:
      y.g.delta && same && !x.g.rate && !y.g.rate
        ? " than " + other + "."
        : ".",
    rounding: x.g.rounding || y.g.rounding,
  };
}

// Only equally sized team schedules justify replacing a win-rate
// comparison with the simpler statement about how many more wins.
export function winsApart(a: Facts, gaps: Map<string, DisplayGap>) {
  const [c] = a.measures;
  if (
    !a.subjects ||
    a.subject !== "team" ||
    c?.basis !== "record" ||
    !gaps.get(c.key)?.delta
  )
    return;
  const [x, y] = a.operands;
  if (x?.record && y?.record && x.games === y.games)
    return Math.abs(x.record.wins - y.record.wins);
}

// Relative change uses the server's second subject as the baseline. It
// can't be reversed by negating a percentage or sorting the displayed rows.
export function relativeChanges(a: Facts, gaps: Map<string, DisplayGap>) {
  const r = a.source;
  if (
    "view" in r ||
    !r.comparison ||
    !a.subjects ||
    a.rows.length !== 2 ||
    !gaps.size
  )
    return;
  const { first, second, relative } = r.comparison;
  const x = a.rows.find((s) => s.id === first),
    y = a.rows.find((s) => s.id === second);
  if (!x || !y || x === y || !relative) return;
  const entries = a.measures.map((c) => {
    const gap = gaps.get(c.key),
      base = y.values[c.key].raw,
      value = relative[c.key];
    let text = "Unavailable";
    if (gap && base != null && Number.isFinite(base)) {
      const delta = a.operands[0] === x ? gap.delta : -gap.delta;
      if (!base && value === null) text = "Undefined";
      else if (
        base &&
        value != null &&
        Number.isFinite(value) &&
        value === delta / base
      )
        text =
          value === 0
            ? "0%"
            : displayGap("relative", value, c.label).signed + "%";
    }
    return {
      key: c.key,
      label: c.basis === "record" ? "Win %" : c.label,
      text,
    };
  });
  return { first: x.name, second: y.name, entries };
}
