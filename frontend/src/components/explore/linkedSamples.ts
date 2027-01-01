import { emptyChange } from "./changeRank";
import { teamOwner } from "./teamField";
import { linkedContrast } from "./sampleContrast";
import { recordPair, outcomeLabel } from "./outcome";
import { linkedRanges } from "./linkedRanges";
import { sharedPeriod, linkedConditions } from "./linkedScope";
import type { Identities } from "../../api/search";
import { sameFields } from "../../api/sameFields";
import { linkedMetrics, linkedValue } from "./linkedMetrics";
import { amount } from "../../lib/resultDisplay";
import { sameEra, seasonStart } from "../../lib/artworkEras";
import { studyTeam, teamSubject } from "../../lib/studyTeams";
import { dateSpan } from "../../lib/displayDates";
import type { Facts } from "./answer";
import { shot, nouns } from "./linePhrase";
import { sampleCount, surname } from "./split";

// The operands point to named stages, never positional matches. Only an
// unambiguous single group per source permits a shortcut to its games.
export function linkedSamples(a: Facts, names?: Identities) {
  const {
    source: r,
    rows: [x],
  } = a;
  if (!("view" in r)) return;
  if (!x && r.request.stages.at(-1)?.rank) {
    const empty = emptyChange(a);
    if (!empty) return;
    return { stageLabels: empty.stageLabels, empty: empty.empty };
  }
  const partial =
    r.complete === false &&
    r.group_count === 1 &&
    r.rank_complete !== false &&
    !r.possible_entrants?.length &&
    !r.withheld?.length &&
    !r.additional_possible_groups;
  if (
    !a.whole ||
    (!partial && !a.complete) ||
    r.group_count > 1 ||
    (r.group_count === 1 && (!x || (!partial && !x.certain))) ||
    !r.generation ||
    (!partial && !r.complete) ||
    !r.membership_complete ||
    r.support ||
    r.request.stages.length !== 3 ||
    r.stages?.length !== 3 ||
    r.stages.some(
      (s) =>
        (!partial && !s.complete) ||
        !s.membership_complete ||
        s.rank_complete === false ||
        ((r.group_count === 1 || s.name === r.view) &&
          s.groups !== r.group_count) ||
        s.additional_possible_groups ||
        (!partial && s.excluded?.unresolved),
    ) ||
    r.stages.filter((s) => s.name === r.view && s.kind === "match").length !==
      1 ||
    (r.group_count === 1 &&
      Object.values(r.unmatched ?? {}).some((v) => v.length)) ||
    Object.keys(r.unmatched ?? {}).some(
      (name) =>
        r.unmatched[name].length &&
        !r.request.stages.some((s) => s.name === name && s.kind === "games"),
    )
  )
    return;
  const match = r.request.stages[2],
    row = r.rows[0];
  if (
    match.kind !== "match" ||
    match.name !== r.view ||
    match.rank ||
    match.having?.length ||
    match.mode === "benchmark" ||
    match.left === match.right
  )
    return;
  if (
    row &&
    (row.rank != null ||
      row.context?.empty ||
      Object.keys(row.context ?? {}).some(
        (k) =>
          !r.request.stages.some(
            (s) =>
              s.kind === "games" && s.window && k === s.name + ".window_size",
          ),
      ) ||
      row.missing?.length ||
      !row.evidence ||
      (!partial && Object.keys(row.evidence.value_ranges ?? {}).length))
  )
    return;
  const defs = linkedMetrics(r, match, partial);
  if (!defs) return;
  const { now, base, relative } = defs[0];
  const { side: subject, id } = now.scope;
  if (!id) return;
  if (!row && now.unmatched && base.unmatched) return;
  const member = row ?? now.unmatched ?? base.unmatched;
  const directory =
    !member && names?.generation === r.generation
      ? names.players.filter((p) => p.id === id)
      : undefined;
  const label = member
    ? member.labels[subject]
    : subject === "team"
      ? studyTeam(id, now.stage)
      : directory?.length === 1
        ? directory[0].name
        : "Selected player · name unavailable";
  if (!label || typeof label !== "string") return;
  const who =
    subject === "team" &&
    teamSubject(id, label, now.stage) === teamSubject(id, label, base.stage)
      ? teamSubject(id, label, now.stage)
      : label;
  const commonPeriod = now.stage.period === base.stage.period;
  const commonYear = now.stage.season === base.stage.season;
  const commonType = now.stage.season_type === base.stage.season_type;
  const filters = linkedConditions(now.scope, base.scope, commonPeriod);
  const commonFilter = filters.identical;
  const sharedRequirements = sameFields(
    now.scope.requirements,
    base.scope.requirements,
  );
  const scope = [
    commonYear && now.scope.date,
    commonType && now.scope.stage,
    commonPeriod && sharedPeriod(now.stage.period),
    (now.stage.period === "H2" || base.stage.period === "H2") &&
      (now.stage.period === "OT" || base.stage.period === "OT"
        ? "Second half excludes OT"
        : "Excludes OT"),
    filters.common,
    sharedRequirements &&
      now.scope.qualification &&
      now.scope.qualification + " in each sample",
  ]
    .filter(Boolean)
    .join(" · ");
  const side = (x: typeof now) => {
    const { outcome } = filters;
    const noun = outcome ? (outcome.wl === "W" ? "wins" : "losses") : "games";
    const { date, stage } = x.scope;
    const sample = [
      !commonYear && date,
      !commonType && stage,
      !commonPeriod && x.stage.period,
      !commonFilter && filters.label(x.scope),
    ]
      .filter(Boolean)
      .join(" · ");
    const label = [
      sample,
      !sharedRequirements && (x.scope.qualification || "No sample cutoff"),
    ]
      .filter(Boolean)
      .join(" · ");
    return { noun, sample, label };
  };
  const primary = side(now),
    reference = side(base);
  if (!primary.label || !reference.label || primary.label === reference.label)
    return;
  const order = primary.label + " vs " + reference.label;
  const stageLabels = new Map([
    [now.stage.name, primary.label],
    [base.stage.name, reference.label],
    [match.name, relative ? "Relative change" : "Difference"],
  ]);
  const measures = defs.map((f) => f.unit).join(" · ");
  if (!row) {
    const missing = now.unmatched
      ? reference
      : base.unmatched
        ? primary
        : undefined;
    const which = missing?.sample || missing?.label;
    const excluded = now.unmatched ? base : now;
    const result =
      excluded.stage.steps?.length === 1 ? excluded.stage.steps[0] : undefined;
    return {
      stageLabels,
      empty: {
        // Both inputs and units are still defined when a minimum excludes
        // the pair. No numerical comparison can be made in that case.
        headings: new Map(
          defs.map((f) => [
            f.id,
            f.unit +
              " · " +
              (f.relative
                ? "Relative change"
                : f.rate
                  ? "Difference (pp)"
                  : "Difference"),
          ]),
        ),
        who,
        finding: [measures, relative && "Relative change", order]
          .filter(Boolean)
          .join(" · "),
        title: !which
          ? "Neither sample qualified"
          : !commonType && commonYear && commonPeriod && commonFilter
            ? excluded.stage.season_type === "Playoffs"
              ? "No qualifying playoff sample"
              : "No qualifying regular-season sample"
            : commonType &&
                commonYear &&
                commonPeriod &&
                !commonFilter &&
                result &&
                "wl" in result &&
                !excluded.stage.start_date &&
                !excluded.stage.end_date &&
                !excluded.stage.window
              ? "No qualifying sample in " +
                (result.wl === "W" ? "wins" : "losses")
              : "No qualifying sample for " + which,
        scope,
        notices: a.notices,
      },
    };
  }
  // A franchise ID alone cannot put two seasons in the same logo era.
  const from = seasonStart(now.stage.season),
    to = seasonStart(base.stage.season);
  const art = commonYear
    ? { ...x.art, season: now.stage.season }
    : now.scope.side === "team" &&
        from &&
        to &&
        sameEra(id, label, from, to, "mark")
      ? { ...x.art, season: from >= to ? now.stage.season : base.stage.season }
      : x.art;

  const heading = [measures, scope].filter(Boolean).join(" · ");
  const caption = [who, heading, order].join(" · ");
  if (partial) {
    const ranges = linkedRanges(
      r,
      defs,
      [primary.label, reference.label],
      a.notices,
    );
    if (!ranges) return;
    const { fields, warning } = ranges;
    const first = fields[0];
    const standalone = [
      caption,
      relative ? "Possible relative change" : "Possible ranges",
      ...fields.map((f) => f.unit + " " + f.cell),
      warning,
      ...ranges.notices,
    ].join(" · ");
    return {
      stageLabels,
      bounded: {
        ...ranges,
        shown: Math.min(2, fields.length),
        headline: fields.slice(0, 2).map((f) => ({
          value: f.value,
          unit:
            f.rate && !f.relative
              ? fields.length > 1
                ? f.unit + " · pp"
                : "percentage points"
              : f.unit,
          wide: true,
        })),
        who,
        art,
        heading,
        caption,
        scope,
        order,
        standalone,
        axis: "Sample",
        unit: first.unit,
        deltaHeading: relative ? "Relative change" : "Difference",
        tag: [
          "Partial coverage",
          relative
            ? "Relative change"
            : first.rate && fields.length === 1
              ? measures
              : "",
          "Possible range" + (fields.length > 1 ? "s" : ""),
        ]
          .filter(Boolean)
          .join(" · "),
      },
    };
  }
  const fields = defs.map((d) => linkedValue(d, row));
  if (!fields.every((f): f is NonNullable<typeof f> => !!f)) return;
  const { unit, gap, deltaLabel, value, rate } = fields[0],
    stat = now.stat;
  const many = fields.length > 1;
  // Keep both changes. Joining a verified W–L leaves room for the
  // next requested measure without replacing either operand or axis.
  const pair = fields.length > 2 ? recordPair(fields) : undefined;
  const featured = (pair?.together ?? fields).slice(0, 2);
  const record = pair && featured.includes(pair.first) ? pair : undefined;
  const allRates = many && !relative && featured.every((f) => f.rate);
  // Keep the signed request in operand order. Only the supporting
  // samples can read in calendar order, and only on the same clock.
  const endpoints =
    commonYear &&
    commonType &&
    commonPeriod &&
    sharedRequirements &&
    filters.firstSide != null;
  const values = (
    key: "now" | "base",
    index: number,
    { noun, sample, label }: typeof primary,
  ) => {
    const x = fields[0][key];
    return {
      ...x,
      scope: { ...x.scope, id },
      index,
      label,
      sample,
      count: sampleCount(x.games, noun),
      labeledCount: endpoints && !x.scope.short,
      dates: dateSpan(x.first, x.last),
      readings: fields.map((f) => f[key]),
      highlights: featured.map((f) => {
        const v = f[key];
        const joined = f === record?.first ? v.record?.value : undefined;
        return {
          key: v.key,
          raw: v.raw,
          barText: v.value,
          support: joined
            ? joined + " " + outcomeLabel("record", v.stage.period)!
            : v.detail,
          value: joined ?? v.value,
          unit: joined ? outcomeLabel("record", v.stage.period)! : v.unit,
          detail: record && v.stat.metric === "win_pct" ? undefined : v.detail,
        };
      }),
    };
  };
  const left = values("now", 0, primary),
    right = values("base", 1, reference);
  const sides =
    endpoints && filters.firstSide === 1
      ? ([right, left] as const)
      : ([left, right] as const);
  const [earlier, later] = sides;
  if (endpoints && (earlier.first > later.first || earlier.last > later.last))
    return;
  const overlap =
    endpoints && earlier.last >= later.first
      ? "The two samples overlap."
      : undefined;
  const dimension =
    !commonYear && commonFilter && commonType && commonPeriod
      ? "Season"
      : !commonType && commonYear && commonFilter && commonPeriod
        ? "Competition"
        : !commonPeriod && commonYear && commonFilter && commonType
          ? now.stage.period?.startsWith("Q")
            ? "Quarter"
            : "Half"
          : "Sample";
  const axis = sharedRequirements ? dimension : "Sample";
  const noun = nouns[stat.metric];
  const person =
    now.scope.side === "player" ? surname(who) || who : "The " + who;
  let sentence;
  if (
    !many &&
    (axis === "Quarter" || axis === "Half") &&
    now.basis === "average" &&
    ["team_pts", "opp_pts", "margin"].includes(stat.metric)
  ) {
    const team = subject === "team",
      owner = teamOwner(person, team);
    const action =
      stat.metric === "margin"
        ? "had an average scoring margin of"
        : stat.metric === "opp_pts"
          ? "allowed"
          : "scored";
    const start =
      stat.metric === "margin"
        ? owner
        : "On average, " + (team ? owner.replace(/^The /, "the ") : owner);
    sentence = [
      start,
      action,
      left.value,
      "points in",
      left.label,
      "(" + left.count + ") and",
      right.value,
      "in",
      right.label,
      "(" + right.count + ").",
    ].join(" ");
  }
  const basis = now.basis;
  const verb = basis === "total" ? "totaled" : "averaged";
  if (!many && axis === "Season" && rate && shot[stat.metric]) {
    sentence = `${person} shot ${left.value} ${shot[stat.metric]} in ${left.label} (${left.detail} over ${left.count}) and ${right.value} in ${right.label} (${right.detail} over ${right.count}).`;
  } else if (
    !many &&
    axis === "Season" &&
    !now.stage.period &&
    basis === "count" &&
    !filters.outcome
  ) {
    const action = subject === "team" ? "had" : "played in";
    const line = (side: typeof left) =>
      sampleCount(side.raw, noun) +
      " in " +
      side.label +
      " (" +
      side.count +
      ")";
    sentence =
      person + " " + action + " " + line(left) + " and " + line(right) + ".";
  } else if (
    !many &&
    axis === "Season" &&
    !now.stage.period &&
    noun &&
    (basis === "total" || basis === "average") &&
    stat.metric !== "minutes"
  ) {
    sentence = `${person} ${verb} ${left.value} ${noun} in ${left.label} (${left.count}) and ${right.value} in ${right.label} (${right.count}).`;
  }
  if (
    !many &&
    (axis === "Quarter" || axis === "Half") &&
    noun &&
    basis === "average" &&
    stat.metric !== "minutes"
  ) {
    sentence =
      person +
      " averaged " +
      left.value +
      " " +
      noun +
      " in " +
      left.label +
      " (" +
      left.count +
      ") and " +
      right.value +
      " in " +
      right.label +
      " (" +
      right.count +
      ").";
  }
  if (
    !many &&
    commonType &&
    commonYear &&
    sharedRequirements &&
    commonPeriod &&
    !now.stage.period &&
    !commonFilter &&
    basis === "average" &&
    noun &&
    stat.metric !== "minutes"
  ) {
    const l = filters.describe(now.scope, left.games),
      r = filters.describe(base.scope, right.games);
    if (l && r)
      sentence =
        person +
        " averaged " +
        left.value +
        " " +
        noun +
        " in " +
        l +
        " and " +
        right.value +
        " in " +
        r +
        ".";
  }
  // Show the basketball direction before a percentage whose sign
  // reverses it. Text-only surfaces carry both parts together.
  const directions = fields.filter((f) => f.direction);
  const explanations = [
    ...new Set(fields.flatMap((f) => (f.explanation ? [f.explanation] : []))),
  ];
  const exceptional = (inline: boolean) =>
    [
      ...directions
        .filter((f) => !inline || !featured.includes(f))
        .map((f) => f.direction),
      ...explanations,
    ].join(" ");
  const fromZero = !many && relative && !gap;
  const note = explanations.length
    ? exceptional(false)
    : relative && fields.some((f) => f.gap?.delta && f.now.basis !== "total")
      ? "Relative change uses unrounded values."
      : undefined;
  const rounding = fields.some((f) => f.gap?.rounding);
  const standalone = [
    caption,
    ...fields.map((f) =>
      many && (f.rate || f.relative) && f.gap?.delta
        ? f.unit + " " + f.change
        : f.change,
    ),
    overlap,
    note ?? (rounding ? "Differences use unrounded values." : undefined),
  ]
    .filter(Boolean)
    .join(" · ");
  return {
    stageLabels,
    linked: {
      who,
      sentence,
      insight:
        sentence || directions.length
          ? undefined
          : linkedContrast(
              person,
              featured,
              dimension,
              filters,
              commonYear && commonType && commonPeriod,
            ),
      art,
      heading,
      caption,
      note,
      cardNote: fromZero
        ? undefined
        : directions.length
          ? exceptional(true)
          : note,
      fields,
      featured,
      shown: featured.length + (record ? 1 : 0),
      headline: featured.map((f) => ({
        before: f.gap ? f.direction : "Zero baseline",
        missing: fromZero,
        value: fromZero ? "Undefined" : f.value,
        unit: many ? f.unit : f.gap?.delta !== 0 ? f.deltaLabel : "",
        wide: f.value.length > 5,
        detail:
          f === record?.first
            ? record.other.value + " " + record.other.unit.toLowerCase()
            : many && f.rate && !allRates && !f.relative && f.gap?.delta
              ? f.deltaLabel
              : undefined,
      })),
      deltaHeading: relative ? "Relative change" : "Difference",
      rounding,
      tag: many
        ? [
            relative && "Relative change",
            allRates && "Percentage points",
            scope,
          ]
            .filter(Boolean)
            .join(" · ")
        : deltaLabel === unit && gap?.delta
          ? scope
          : heading,
      scope,
      order:
        left.sample && right.sample && left.sample !== right.sample
          ? left.sample + " vs " + right.sample
          : order,
      gap,
      unit,
      relative,
      deltaLabel,
      value,
      axis,
      standalone,
      method: fields.some((f) => f.now.stat.metric === "ts_pct")
        ? "True shooting divides points by twice the sum of field goal attempts and 0.44 times free throw attempts. " +
          [left, right]
            .map((s) => {
              const ts = s.readings.find((x) => x.stat.metric === "ts_pct")!;
              return (
                s.label +
                " · " +
                ts.detail +
                " / " +
                amount(ts.inputs[1]) +
                " weighted denominator"
              );
            })
            .join(". ") +
          "."
        : undefined,
      sides,
      endpoints,
      overlap,
      operands: [left.label, right.label],
    },
  };
}
export type LinkedSamples = NonNullable<
  NonNullable<ReturnType<typeof linkedSamples>>["linked"]
>;
export type LinkedSide = LinkedSamples["sides"][number];
