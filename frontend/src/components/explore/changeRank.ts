import { linkedMetrics } from "./linkedMetrics";
import { splitCategory } from "./groupAxes";
import { sharedPeriod, linkedConditions } from "./linkedScope";
import { ratioPhrase } from "../../lib/creditRatio";
import { terminalFields } from "../../lib/studies";
import { periodScoreDifference } from "./teamField";
import { periodResult, roundingExample } from "../../lib/quantities";

import { shot } from "./linePhrase";
import { annotation, notice } from "../../api/notes";
import { credits, creditNoun } from "../../api/metricTerms";
import type { Stage, StudyResult, StudyRow } from "../../api/study";
import { sameFields } from "../../api/sameFields";
import { plural } from "../../lib/resultDisplay";
import { dateSpan } from "../../lib/displayDates";
import { teamSubject } from "../../lib/studyTeams";
import {
  verifiedPair,
  distinguishChanges,
  qualification,
} from "./changeEvidence";
import {
  openingOrder,
  rankChart,
  pageLeaders,
  openingPositions,
  consistentOpening,
} from "./rankIntent";
import type { Facts, Sample } from "./answer";
import type { Measure } from "./answerMeasures";
import { clubName, periodName } from "./gameScope";

type Pair = NonNullable<ReturnType<typeof verifiedPair>>;
type Side = Pair["now"];
type OperandScope = Pick<Side, "scope" | "stage">;
function scopeLabel(part: OperandScope, other: OperandScope) {
  const x = part.scope,
    y = other.scope;
  const time = part.stage.season !== other.stage.season ? x.date : "";
  const type =
    part.stage.season_type !== other.stage.season_type ? x.stage : "";
  const sample = x.scopes.join(" → ");
  const changed = !sameFields(x.selection, y.selection);
  const period = part.stage.period !== other.stage.period && part.stage.period;
  return [
    time,
    type,
    period,
    changed && x.bounds,
    changed &&
      (sample || (!time && !type && !period && !x.bounds && "All games")),
  ]
    .filter(Boolean)
    .join(" · ");
}
// A matched result has two independent samples per row. A final rank is
// authoritative even when an earlier stage had unresolved rows, but its
// numerical claim still requires verified inputs on every displayed side.
function changeShape(r: StudyResult, s: Stage) {
  if (
    s.kind !== "match" ||
    s.name !== r.view ||
    s.mode === "benchmark" ||
    s.rank?.focus_id ||
    s.rank?.percentile ||
    s.rank?.weight ||
    !s.compute?.length ||
    !r.generation ||
    !r.membership_complete ||
    (s.rank
      ? !r.rank_complete
      : r.rank_complete != null || r.group_count < 2) ||
    r.support ||
    r.drill != null ||
    r.request.stages.length !== 3 ||
    r.request.stages.at(-1) !== s ||
    r.stages?.length !== 3 ||
    r.possible_entrants?.length ||
    r.additional_possible_groups ||
    r.withheld?.length
  )
    return;
  const terminals = terminalFields([], s.compute);
  if (terminals.length !== 1 || (s.rank && s.rank.column !== terminals[0]))
    return;
  const subject = s.on.find((k) => k === "player" || k === "team");
  const split = s.on.find((k) => k !== subject);
  const within = s.rank?.within ?? [];
  if (
    (split &&
      (!["outcome", "role", "venue"].includes(split) ||
        s.on.length !== 2 ||
        within.join() !== split)) ||
    (!split && (s.on.length !== 1 || within.length))
  )
    return;
  if (
    (split || !s.rank) &&
    (!r.complete || r.offset || r.has_more || r.rows.length !== r.group_count)
  )
    return;
  if (
    (subject !== "player" && subject !== "team") ||
    (subject === "team" && split === "role") ||
    s.left === s.right ||
    r.stages.some(
      (t) =>
        t.keys.join() !== s.on.join() ||
        (t.name === s.name &&
          (!t.membership_complete || t.additional_possible_groups)) ||
        (t.name === s.name &&
          (t.complete !== r.complete ||
            t.kind !== "match" ||
            (s.rank ? !t.rank_complete : t.rank_complete != null))),
    )
  )
    return;
  return { s, subject, split } as const;
}

export function changePlan(r: StudyResult, stage: Stage) {
  const shape = changeShape(r, stage);
  if (!r.rows.length || !shape) return;
  const { s, subject, split } = shape;
  const fields = new Map<
    StudyRow,
    NonNullable<ReturnType<typeof verifiedPair>>
  >();
  // The engine may repeat a leader outside its sorted page, with an
  // independent object and no drill. Validate both copies, but never
  // insert the summary in the visible collection or its denominator.
  for (const part of [r.rows, r.leaders ?? []]) {
    const ids = new Set<string>();
    for (const row of part) {
      const id = row.keys[subject];
      const part = split ? splitCategory(split, row.keys[split]) : "";
      const key = String(id) + ":" + part;
      if (
        typeof id !== "number" ||
        !Number.isSafeInteger(id) ||
        ids.has(key) ||
        !row.labels[subject] ||
        part == null ||
        (!s.rank && (row.rank != null || row.tied != null))
      )
        return;
      const v = verifiedPair(r, s, row);
      if (!v) return;
      ids.add(key);
      fields.set(row, v);
    }
  }
  const close = distinguishChanges(fields.values());
  const bounded = [...fields.values()].some((f) => !f.gap);
  if (
    !r.complete &&
    (!bounded ||
      !r.stages.some(
        (t) => t.kind === "games" && !t.complete && t.excluded?.unresolved > 0,
      ))
  )
    return;
  const field = fields.get(r.rows[0])!,
    { now, base, relative, rate } = field;
  if (now.scope.side !== subject || base.scope.side !== subject) return;
  const requested = (side: Side) =>
    (subject === "player" ? side.stage.player_ids : side.stage.team_ids) ?? [];
  if (!sameFields(requested(now), requested(base))) return;
  const description = changeDescription(field, split);
  if (!description) return;
  const { axis, from, to, scope, labels, dated } = description;
  const keys = [field.id, base.ref, now.ref];
  const measures = keys.map(
    (key): Measure & { read: (row: StudyRow) => Sample["values"][string] } => {
      const change = key === field.id,
        col = r.columns[key];
      return {
        key,
        unit: col.unit,
        label: labels[key],
        precision: col.precision,
        metric: change ? "" : now.stat.metric,
        derived: change,
        basis: change
          ? relative
            ? "relative"
            : rate
              ? "points"
              : now.basis
          : now.basis,
        read(row) {
          const f = fields.get(row);
          if (!f) return { raw: null, text: "Unavailable", uncertain: true };
          const part = key === f.now.ref ? f.now : f.base;
          return {
            raw: row.values[key] as number | null,
            range: row.evidence.value_ranges[key] as
              | [number, number]
              | undefined,
            text: change ? f.value : part.value,
            uncertain: !!row.evidence.value_ranges[key],
            inputs: change ? undefined : part.inputs,
          };
        },
      };
    },
  );
  const first = base.stage.season < now.stage.season ? base.stage : now.stage;
  const term = {
    season: first.season,
    end_season:
      base.stage.season < now.stage.season
        ? now.stage.season
        : base.stage.season,
    season_type: first.season_type,
  };
  const last = r.stages.find((t) => t.name === r.view);
  if (!last || last.groups !== r.group_count) return;
  const below = last.excluded?.below_cutoff;
  // The engine can settle the final ranks despite omissions in an
  // earlier population. Its wider field size still needs separate proof.
  const sourceOpen = (t: StudyResult["stages"][number]) =>
    !t.membership_complete || !!t.additional_possible_groups;
  const wider =
    r.stages.some(
      (t) =>
        (sourceOpen(t) &&
          !(
            r.complete &&
            t.name !== s.name &&
            notice(t, "settled_inputs") &&
            notice(r, "settled_stage", (n) => n.key === t.name)
          )) ||
        notice(t, "wider_qualification"),
    ) || !!notice(r, "wider_qualification");
  const size =
    !wider &&
    !r.stages.some(sourceOpen) &&
    below != null &&
    Number.isSafeInteger(below) &&
    below >= 0
      ? r.group_count + below
      : undefined;
  return {
    fields,
    close,
    bounded,
    size,
    wider,
    subject,
    split,
    axis,
    stage: s,
    from,
    to,
    scope,
    keys,
    labels,
    measures,
    dated,
    term,
    requested: requested(now),
    label(row: StudyRow) {
      const text = String(row.labels[subject]);
      return subject === "team" ? teamSubject(row.keys.team, text, term) : text;
    },
  } as const;
}

function changeDescription(
  field:
    | Pair
    | (NonNullable<ReturnType<typeof linkedMetrics>>[number] & {
        rules: Pair["rules"];
      }),
  split?: string,
) {
  const { now, base, relative, rate } = field;
  const dated = now.stage.season !== base.stage.season;
  const from = scopeLabel(base, now),
    to = scopeLabel(now, base);
  if (!from || !to || from === to) return;
  const common = sameFields(now.scope.selection, base.scope.selection);
  const sameRules = sameFields(now.scope.requirements, base.scope.requirements);
  const rules = sameRules
    ? now.scope.qualification
    : [base, now]
        .map(
          (x, i) =>
            x.scope.qualification &&
            (i ? to : from) + " · " + x.scope.qualification,
        )
        .filter(Boolean)
        .join(" · ");
  const axis =
    split === "outcome"
      ? now.stage.period || base.stage.period
        ? "final result"
        : "result"
      : split;
  const scope = [
    !dated && now.scope.date,
    now.stage.period === base.stage.period &&
      sharedPeriod(now.stage.period, true),
    now.stage.season_type === base.stage.season_type && now.scope.stage,
    (now.stage.period === "H2" || base.stage.period === "H2") &&
      (now.stage.period === "OT" || base.stage.period === "OT"
        ? "Second half excludes OT"
        : "Excludes OT"),
    common && now.scope.bounds,
    common && now.scope.scopes.join(" → "),
    rules &&
      rules +
        (axis ? " per " + axis : "") +
        (sameRules
          ? " in each " +
            (dated
              ? "season"
              : now.stage.period !== base.stage.period
                ? "period"
                : "sample")
          : ""),
    ...field.rules.map((rule) => rule(from, to)),
  ]
    .filter(Boolean)
    .join(" · ");
  const name =
    field.unit +
    (relative ? " relative change" : rate ? " change (pp)" : " change");
  const labels: Record<string, string> = { [field.id]: name };
  for (const [side, key] of [
    [base, from],
    [now, to],
  ] as const) {
    labels[side.ref] = key + " · " + field.unit;
    if ("ratio" in side && side.ratio)
      for (const term of [side.ratio.top, side.ratio.bottom])
        labels[term.key] = key + " · Total " + term.name;
    if (side.stage.period)
      for (const metric of side.stage.measures) {
        if (periodResult(metric))
          labels[side.stage.name + "." + metric] =
            key +
            " · " +
            (side.stage.period !== (side === base ? now : base).stage.period
              ? ""
              : side.stage.period + " ") +
            metric.slice("period_".length);
      }
    for (const [k, t] of [
      ["games", "GP"],
      ["first_date", "First game"],
      ["last_date", "Last game"],
    ])
      labels[side.stage.name + "." + k] = key + " · " + t;
  }

  return { axis, from, to, scope, labels, dated };
}

// A complete match can be empty even if some upstream lines have
// unresolved inputs. The final result must explicitly settle those
// stages. Reuse the same direction, statistic, filters and rules, with
// no placeholder participant, fabricated row, or numeric comparison.
export function emptyChange(a: Facts) {
  const r = a.source;
  if (
    !("view" in r) ||
    !a.whole ||
    !a.complete ||
    !r.complete ||
    r.group_count ||
    r.rows.length ||
    r.leaders?.length
  )
    return;
  const stage = r.request.stages.at(-1);
  const shape = stage && changeShape(r, stage);
  if (!shape) return;
  const { s, subject, split } = shape;
  if (!s.rank) return;
  const end = r.stages.find((t) => t.name === r.view);
  if (
    !end ||
    end.groups !== 0 ||
    !Number.isSafeInteger(end.inputs) ||
    end.inputs < 0 ||
    end.inputs !== (end.excluded?.calculated_filters ?? 0) ||
    r.stages.some(
      (t) =>
        !t.membership_complete ||
        t.additional_possible_groups ||
        ((!t.complete || t.excluded?.unresolved) &&
          !(
            t.kind === "games" &&
            notice(t, "settled_inputs") &&
            notice(r, "settled_stage", (n) => n.key === t.name)
          )),
    )
  )
    return;
  const def = linkedMetrics(r, s, false, "empty")?.[0];
  if (
    !def ||
    def.now.scope.side !== subject ||
    def.now.scope.id != null ||
    def.base.scope.id != null
  )
    return;
  const rules = qualification(r, s, undefined, def);
  if (!rules) return;
  const description = changeDescription({ ...def, rules }, split);
  if (!description) return;
  const { from, to, labels, scope, axis } = description;
  const finding = [
    (s.rank.order === "desc" ? "Highest " : "Lowest ") +
      labels[def.id] +
      (axis ? " by " + axis : ""),
    from + " to " + to,
  ].join(" · ");
  const name = subject === "team" ? "teams" : "players";
  return {
    stageLabels: new Map([
      [def.base.stage.name, from],
      [def.now.stage.name, to],
      [s.name, labels[def.id]],
    ]),
    empty: {
      title: end.inputs
        ? "No " + name + " qualified"
        : "No " + name + " qualified in both samples",
      who: "",
      headings: new Map(Object.entries(labels)),
      finding,
      scope,
      notices: a.notices,
    },
  };
}

function changeEntry(
  x: Sample,
  v: NonNullable<ReturnType<typeof verifiedPair>>,
  from: string,
  to: string,
  basis = "",
) {
  const { rate, unit } = v;
  const brief = v.now.basis === "total" ? unit.replace(/^Total /, "") : unit;
  const side = (n: Side, title: string) => ({
    title,
    // Long units already sit on the change and the shared heading.
    // Avoid splitting ratio names in a narrow supporting column.
    value: n.value + (rate || brief.length > 5 ? "" : " " + brief),
    sample:
      "gameRange" in n && n.gameRange[0] !== n.gameRange[1]
        ? n.gameRange.join("–") + " games"
        : plural(n.games, "game"),
    detail:
      n.detail &&
      (shot[n.stat.metric] ? "Made/attempted · " + n.detail : n.detail),
    dates: dateSpan(n.first, n.last),
  });

  const before = side(v.base, from),
    after = side(v.now, to);
  // Keep timeline and percentage-change baselines first. For an
  // ordinary contrast, read the operands in subtraction order.
  const chronological =
    v.relative ||
    v.base.stage.season !== v.now.stage.season ||
    v.base.stage.season_type !== v.now.stage.season_type ||
    v.base.stage.period !== v.now.stage.period;
  return {
    x,
    value: v.value,
    wide: !v.gap || v.value.length > 7,
    unit:
      v.gap?.delta === 0
        ? ""
        : v.relative
          ? "relative change"
          : rate
            ? "percentage points"
            : brief,
    basis,
    sides: chronological ? [before, after] : [after, before],
  };
}
function ratioStory(
  pair: NonNullable<ReturnType<typeof verifiedPair>>,
  who: string,
) {
  const { now, base, gap } = pair;
  if (
    !gap?.delta ||
    pair.relative ||
    !("ratio" in now) ||
    !now.ratio ||
    now.ratio.share ||
    now.stage.period !== base.stage.period ||
    now.stage.season_type !== base.stage.season_type ||
    now.stage.season !== base.stage.season
  )
    return;
  const first = linkedConditions(now.scope, base.scope, true).contrast();
  const second = linkedConditions(base.scope, now.scope, true).contrast();
  if (!first || !second || first === second) return;
  return (
    who +
    " recorded " +
    gap.magnitude +
    (gap.delta > 0 ? " more " : " fewer ") +
    ratioPhrase(now.ratio, gap.magnitude) +
    " " +
    first +
    " than " +
    second +
    "."
  );
}

function commonScope(base: Side, now: Side) {
  return (
    sameFields(base.scope.selection, now.scope.selection) &&
    base.stage.period === now.stage.period
  );
}
export function changeRanking(a: Facts) {
  const plan = a.outputs?.changes,
    rank = a.rankingBy;
  if (
    !plan ||
    !rank ||
    rank.within.length > 0 ||
    (!plan.bounded && (!a.complete || a.rows.some((x) => !x.certain))) ||
    !a.generation ||
    !a.measures.length ||
    a.measures[0].key !== rank.key
  )
    return;
  const proof = openingOrder(a);
  // A display sort can leave the winner entirely off the current page.
  // A verified summary can name that leader but cannot supply a chart,
  // runner-up, drill or extra table rows.
  const summary = !proof && !plan.bounded ? pageLeaders(a) : undefined;
  const leaders = proof?.leaders ?? summary?.map((p) => p.x);
  const tied = proof?.tied ?? summary?.[0].tied;
  if (
    !leaders?.length ||
    !tied ||
    leaders.length > tied ||
    summary?.some((p) => p.tied !== tied)
  )
    return;
  const sorted = proof?.sorted ?? [];
  const { fields, subject, scope, from, to, dated } = plan;
  const read = (x: Sample) => fields.get(x.row as StudyRow)!;
  const x = leaders[0],
    f = read(x),
    { unit, rate, relative } = f;
  const high = rank.order === "desc";
  const when = from + " → " + to;
  const samePeriod = f.now.stage.period === f.base.stage.period;
  const calendar = dated
    ? f.now.stage.season > f.base.stage.season &&
      f.now.stage.season_type === f.base.stage.season_type
    : f.base.stage.season_type === "Regular Season" &&
      f.now.stage.season_type === "Playoffs";
  const laterPeriod =
    !dated &&
    f.now.stage.season_type === f.base.stage.season_type &&
    f.now.stage.period &&
    f.base.stage.period &&
    f.now.stage.period > f.base.stage.period;
  const forward =
    (calendar && samePeriod && commonScope(f.base, f.now)) ||
    (laterPeriod && sameFields(f.now.scope.selection, f.base.scope.selection));
  const order = high ? "Highest" : "Lowest";
  const up = high && (f.gap ? f.gap.delta : f.range[0]) > 0;
  const down = !high && (f.gap ? f.gap.delta : f.range[1]) < 0;
  const relativeWord = relative ? "relative " : "";
  const label =
    forward && (up || down)
      ? "Biggest " + relativeWord + (up ? "increase" : "decrease")
      : order + " " + relativeWord + (relative ? "change" : "difference");
  const total = f.now.basis === "total";
  const credit = credits[f.now.stat.metric];
  const brief = total ? unit.replace(/^Total /, "") : unit;
  const topic = total && credit ? "total " + credit : unit;
  const heading = label + " in " + topic;
  const tag = [tied > 1 ? tied + " tied for first" : "#1", heading].join(" · ");
  const suffix = relative
    ? "relative change"
    : rate
      ? "percentage points"
      : brief;
  const entries = leaders
    .slice(0, 3)
    .map((x) => changeEntry(x, read(x), from, to));
  const field = [
    plan.requested.length &&
      plural(plan.requested.length, "selected " + subject),
    plan.size && plural(plan.size, subject) + " ranked",
    rank.limit,
  ]
    .filter(Boolean)
    .join(" · ");
  const context = [scope, field].filter(Boolean).join(" · ");
  const notices = a.notices.filter((n) => {
    if (!plan.bounded) return true;
    const info = annotation(a.source, n);
    return (
      info?.code !== "marked_values" &&
      !(
        info?.code === "unresolved_stage" &&
        [f.base.stage.name, f.now.stage.name].includes(info.key ?? "")
      )
    );
  });
  if (
    plan.wider &&
    !notice(a.source, "wider_qualification") &&
    !(
      "view" in a.source &&
      a.source.stages.some((t) => {
        const line = notice(t, "wider_qualification");
        return line && notices.includes(line);
      })
    )
  )
    notices.push("Other " + subject + "s may still qualify.");
  // Near-ties elsewhere in the table should not cast doubt on the
  // change featured here.
  const close = plan.close.has(f);
  if (close && !relative)
    notices.push(
      "Ranks use unrounded changes. Similar values may round to the same number.",
    );
  if (relative)
    notices.push(
      "Percentage changes use the unrounded first sample as the baseline.",
    );
  else if (
    !close &&
    !plan.bounded &&
    leaders.some((x) => read(x).gap?.rounding)
  )
    notices.push("Differences use unrounded values.");
  const example = tied === 1 && !plan.bounded && roundingExample(f.gap, true);
  if (example) notices.push(example);
  const restricted = [f.now, f.base].some(
    (x) =>
      x.scope.requirements.floors.length || x.scope.requirements.tests.length,
  );
  const small = leaders.some((x) =>
    [read(x).base, read(x).now].some(
      (y) => y.games < 5 || (rate && y.inputs && Number(y.inputs[1]) < 10),
    ),
  );
  const warning = [
    plan.bounded &&
      "Ranks confirmed. Ranges reflect unresolved games" +
        (relative ? "." : " and use unrounded values."),
    small &&
      (rate ? "Small sample · Check games and attempts" : "Small sample"),
    !restricted && !plan.requested.length && "No minimum set",
  ]
    .filter(Boolean)
    .join(" · ");
  const second = tied === 1 && sorted[1]?.row.tied === 1 && sorted[1];
  const name =
    subject === "team" ? clubName(x.name).replace(/^the /, "The ") : x.name;
  const movement = relative ? "Relative change in " : "Change in ";
  const title = movement + unit + " · " + when;
  const who = subject === "team" ? name.replace(/^The /, "the ") : name;
  const period = f.now.stage.period;
  const annualCredit =
    credit &&
    f.now.basis === "average" &&
    samePeriod &&
    (period && period !== "quarters" && period !== "halves"
      ? periodName[period] + " " + credit
      : credit);
  const periodStory =
    tied === 1 && forward && laterPeriod && f.gap && !relative
      ? periodScoreDifference(
          { metric: f.now.stat.metric, basis: f.now.basis },
          name,
          subject === "team",
          f.now.stage.period,
          f.base.stage.period,
          f.gap,
        )
      : undefined;
  const story =
    periodStory ??
    (tied === 1 ? ratioStory(f, name) : undefined) ??
    (tied !== 1
      ? undefined
      : !f.gap
        ? name + " ranks first even though the exact change is uncertain."
        : forward &&
            (up || down) &&
            laterPeriod &&
            credit &&
            f.now.basis === "average" &&
            !relative
          ? name +
            " averaged " +
            f.gap.magnitude +
            (up ? " more " : " fewer ") +
            creditNoun(credit, Number(f.gap.magnitude)) +
            " in " +
            to +
            " than in " +
            from +
            "."
          : forward && (up || down) && annualCredit && !relative
            ? name +
              " averaged " +
              f.gap!.magnitude +
              (up ? " more " : " fewer ") +
              creditNoun(annualCredit, Number(f.gap.magnitude)) +
              (period ? " " : " per game ") +
              (dated
                ? "than in " + from
                : "in the playoffs than in the regular season") +
              "."
            : !forward && !relative && from && to
              ? "For " +
                who +
                ", the comparison is " +
                to +
                " minus " +
                from +
                "."
              : name +
                " ranked first among " +
                (plan.requested.length ? "the selected " : "qualifying ") +
                subject +
                "s for " +
                topic +
                (relative ? " relative" : "") +
                " change.");
  const standalone = [heading, when, context, warning, ...notices]
    .filter(Boolean)
    .join(" · ");
  const chart = rankChart(sorted, rank.key, (x) => x.name, true);
  return {
    entries,
    tied,
    tag,
    unit: suffix,
    standalone,
    heading: title,
    story,
    context,
    classicContext: context,
    briefContext: [
      scope,
      plan.requested.length &&
        plural(plan.requested.length, "selected " + subject),
    ]
      .filter(Boolean)
      .join(" · "),
    notices,
    warning,
    condition: !forward && !relative ? to + " minus " + from : undefined,
    conditionInStory: !forward && !relative,
    runner: second ? second.name + " · " + read(second).change : undefined,
    game: false,
    credits: "",
    partial: undefined,
    entry: undefined,
    date: undefined,
    chart,
  };
}

// The same two verified values also describe each named subject or
// each independent field. A row count alone never establishes a rank.
export function matchedOverview(a: Facts) {
  const plan = a.outputs?.changes;
  if (
    !plan ||
    plan.bounded ||
    !a.whole ||
    !a.uniqueDrills ||
    !a.complete ||
    !a.ordered.length ||
    a.ordered.some((x) => !x.certain) ||
    (plan.stage.rank && !plan.split)
  )
    return;
  const { split, from, to, fields, scope } = plan;
  const rank = a.rankingBy;
  const read = (x: Sample) => fields.get(x.row as StudyRow)!;
  const f = read(a.ordered[0]);
  if (split && (!rank || !openingPositions(a) || !consistentOpening(a))) return;
  const shown = split ? a.ordered.filter((x) => x.row.rank === 1) : a.ordered;
  if (
    !shown.length ||
    (split &&
      new Set(shown.map((x) => x.groups[split])).size !==
        new Set(a.ordered.map((x) => x.groups[split])).size)
  )
    return;
  const category = (x: Sample) =>
    split ? splitCategory(split, x.groups[split])! : "";
  const basis = (x: Sample) =>
    [
      category(x),
      split && ((x.row.tied ?? 0) > 1 ? x.row.tied + " tied for first" : "#1"),
    ]
      .filter(Boolean)
      .join(" · ");
  const entries = shown
    .slice(0, 3)
    .map((x) => changeEntry(x, read(x), from, to, basis(x)));
  const { axis } = plan;
  const ascending = rank?.order === "asc";
  const forward =
    plan.dated &&
    f.now.stage.season > f.base.stage.season &&
    commonScope(f.base, f.now) &&
    f.now.stage.season_type === f.base.stage.season_type;
  const advances =
    forward &&
    shown.every((x) =>
      ascending ? read(x).gap!.delta < 0 : read(x).gap!.delta > 0,
    );
  const request =
    (f.relative ? "relative change" : "difference") + " in " + f.unit;
  const heading = split
    ? (advances
        ? "Largest " +
          (f.relative ? "relative " : "") +
          (ascending ? "decreases" : "increases") +
          " in " +
          f.unit
        : (ascending ? "Lowest " : "Highest ") + request) +
      " by " +
      axis
    : request[0].toUpperCase() + request.slice(1);
  const subjectCount =
    plan.requested.length && !split && plan.requested.length !== shown.length
      ? shown.length +
        " of " +
        plan.requested.length +
        " selected " +
        plan.subject +
        "s qualified in both samples"
      : "";
  const condition = f.relative ? from + " → " + to : to + " minus " + from;
  const tag =
    heading +
    (entries.length < shown.length
      ? " · " +
        entries.length +
        " of " +
        shown.length +
        (split ? " leaders" : " results")
      : "");
  const context = [
    scope,
    subjectCount,
    rank?.limit && [rank.limit, axis].filter(Boolean).join(" per "),
  ]
    .filter(Boolean)
    .join(" · ");
  const notices = a.notices.slice();
  if (
    shown
      .slice(0, entries.length)
      .some((x) => plan.close.has(read(x)) || read(x).gap?.rounding)
  )
    notices.push("Differences use unrounded values.");
  if ((!f.now.scope.qualification || !f.base.scope.qualification) && split)
    notices.push(
      !f.now.scope.qualification && !f.base.scope.qualification
        ? "No minimum set"
        : "No minimum for " + (!f.base.scope.qualification ? from : to) + ".",
    );
  if (shown.some((x) => [read(x).now, read(x).base].some((n) => n.games < 5)))
    notices.push("Small sample · Check games for each side");
  const chart =
    a.ordered.length > 1 && a.ordered.length <= 16
      ? a.ordered.map((x) => ({
          x,
          label: [category(x), x.name].filter(Boolean).join(" · "),
        }))
      : undefined;
  return {
    tag,
    heading,
    condition,
    context,
    entries,
    notices,
    label(row: StudyRow) {
      const x = a.locate(row);
      return x ? [x.name, category(x)].filter(Boolean).join(" · ") : undefined;
    },
    chart,
    standalone: [heading, condition, context, ...notices]
      .filter(Boolean)
      .join(" · "),
  };
}
