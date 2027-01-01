import { sampleAxis } from "./sampleAxis";
import { fixtureEvidence } from "./rankEvent";
import { groupedTally } from "./countedOutcome";
import { courtScope } from "./court";
import { gridSamples } from "./gridSamples";
import { fixtureLabel, sharedFixture } from "./performance";
import { cutoffGroup, openingOrder, selectedField } from "./rankIntent";
import { boxAverages } from "./linePhrase";
import { matchupStat } from "../../lib/search";
import { missingPeriods } from "../../lib/groupDisplay";
import { tagged, additionsNote, excludedNote } from "../../api/notes";
import { appearanceGroups, plural } from "../../lib/resultDisplay";
import { validPage } from "./answerField";
import { scopeParts } from "./answerScope";
import {
  possibleAdditions,
  exclusionSummary,
  missingRest,
} from "./answerNotes";
import { sampleCategory, splitAxes, splitPreview } from "./groupAxes";
import { sharedArt } from "./artwork";
import { observedCount, observedCells } from "./provisional";
import type { Facts, Sample } from "./answer";

const list = new Intl.ListFormat("en");
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function orderLabel(
  a: Facts,
  rank: NonNullable<ReturnType<typeof openingOrder>>,
  appearances: boolean,
  verified: boolean,
) {
  const { source: r, rankingBy: order, rows } = a;
  const stopped = !r.has_more && rank.tied > rows.length;
  const low = a.rank === "asc";
  const limit = cutoffGroup(a, rank.sorted, "result");
  const short = order?.cutoff && r.group_count < order.cutoff && !r.has_more;
  const top =
    appearances && !short && !limit && order?.includeTies && order.cutoff;
  const sort = stopped
    ? low
      ? "Fewest"
      : "Most"
    : top
      ? (low ? "Lowest " : "Top ") + top + " with ties"
      : low
        ? "Lowest first"
        : "Highest first";
  return [
    verified && "Provisional",
    sort,
    rank.tied > 1 && rank.tied + " tied for first",
    stopped
      ? "Only " + rows.length + " returned"
      : short && appearances
        ? rows.length + " returned of " + order.cutoff + " requested"
        : !top && (limit ?? order?.limit),
  ]
    .filter(Boolean)
    .join(" · ");
}

// A partial field or page can report individual observations. Only the
// verified order can establish a rank, and that order may itself be provisional.
export function observedField(a: Facts) {
  const { source: r, scope: q, coverage, rows, measures, subject, ids } = a;
  const grid = gridSamples(a);
  const joint =
    q && "calculation" in q && q.split_by_player ? splitAxes(a) : undefined;
  const court = grid && courtScope(a);
  const axis =
    !a.rank && a.purpose === "linked" && ids.length !== 1
      ? sampleAxis(a)
      : undefined;
  const moving = axis?.frame.clock ? axis : undefined;
  const by = moving?.frame.fields ?? grid?.fields ?? a.by;
  const { excluded: n, additional } = coverage;
  const tally = groupedTally(a);
  const dated =
    by.includes("game") ||
    (q?.game_ids?.length === 1 && by.includes(subject) && !moving && !grid);
  const pooled = !by.includes(subject);
  const events = dated && !pooled ? fixtureEvidence(a) : undefined;
  const oneFixture = dated && !pooled && q?.game_ids?.length === 1;
  const matchup = oneFixture ? sharedFixture(rows) : undefined;
  if (oneFixture && !matchup) return;
  const mixed = dated && pooled && ids.length > 1;
  const appearances =
    !tally && pooled && !("view" in r) && appearanceGroups(r.request);
  const verified =
    !r.complete && !("view" in r) && rows.every((x) => !x.row.evidence);
  const placeable =
    appearances &&
    (a.complete
      ? a.verifiedRows
      : verified && coverage.rank == null && !additional);
  const rank =
    a.rank && ((((dated && pooled) || tally) && a.complete) || placeable)
      ? openingOrder(a)
      : undefined;
  if (
    dated &&
    ((pooled ? !ids.length : !events) ||
      (r.complete && (!a.complete || !a.verifiedRows)) ||
      (a.rank && !rank))
  )
    return;
  if (
    !q ||
    (!grid && !moving && a.purpose !== "breakdown" && !rank) ||
    (r.complete === false
      ? !n || !Number.isSafeInteger(n) || n < 1
      : !moving && !dated && !grid && !tally && !appearances) ||
    !a.generation ||
    !a.uniqueDrills ||
    !a.validRecords ||
    (a.rank && !rank) ||
    r.drill != null ||
    (a.period && !events && !moving && !grid) ||
    (!validPage(a) && !rank) ||
    !rows.length ||
    !by.length ||
    new Set(by).size !== by.length ||
    by.length > (grid || events || moving ? 4 : 3) ||
    new Set(ids).size !== ids.length ||
    (!court &&
      ((q.basis && q.basis !== "game") || (!dated && q.game_ids?.length))) ||
    a.having.length ||
    !measures.length ||
    measures.some(
      (c) =>
        c.outcome ||
        c.extreme ||
        c.derived ||
        c.perMinutes ||
        !["total", "count", "fraction", "average"].includes(c.basis),
    )
  )
    return;
  if (
    pooled &&
    !tally &&
    ((ids.length && !dated) || (!appearances && by.length !== 1) || "view" in r)
  )
    return;
  if (!pooled && by.length === 1 && ids.length) return;
  if ("view" in r) {
    if (
      !("kind" in q) ||
      r.support ||
      r.withheld?.length ||
      r.request.stages.length !== 1 ||
      r.stages.length !== 1 ||
      r.stages[0].groups !== r.group_count ||
      r.stages[0].name !== r.view ||
      !r.stages[0].excluded ||
      r.stages[0].excluded.withheld_subjects ||
      (r.stages[0].additional_possible_groups ?? 0) !== (additional ?? 0) ||
      q.member ||
      q.opposed ||
      q.boundary ||
      (!court && q.shots) ||
      (q.window && !moving) ||
      (!grid &&
        !moving &&
        (q.grid || q.subtotals?.length || q.bands?.length)) ||
      q.compute?.length
    )
      return;
  } else if (
    !("calculation" in q) ||
    r.context_only ||
    r.counterpart ||
    q.matchup ||
    q.sequence ||
    (q.split_by_player &&
      (!joint?.peer || q.split_difference || ids.length !== 1)) ||
    q.court_minutes ||
    (q.limit && !rank) ||
    q.analysis?.top ||
    q.analysis?.within?.length ||
    q.calculation === "games"
  )
    return;
  if (
    (additional != null &&
      (!Number.isSafeInteger(additional) || additional < 0)) ||
    (coverage.possible?.length ?? 0) > (additional ?? 0)
  )
    return;
  const axes = moving
    ? [moving.title]
    : dated
      ? ["game"]
      : by.filter((k) => k !== subject);
  const named = ids.length === 1 && axes.length > 0;
  // The verified matchup and date stay attached to the card. Evidence
  // labels retain the row's full date and opponent when it stands alone.
  const uniform = !!matchup && !named && !rank;
  const compact = (x: Sample) =>
    [
      x.name,
      subject === "player" && x.performance?.team_abbr,
      x.performance?.wl,
      events?.details.get(x)?.attributesLine,
    ]
      .filter(Boolean)
      .join(" · ");
  const labels = axes.map(
    (k) => grid?.title(k) ?? (k === "outcome" ? "result" : k),
  );
  const caption =
    joint?.caption ??
    [...(!pooled && !named ? [subject] : []), ...labels].map(cap).join(" · ");
  const who = named ? rows[0].name : undefined;
  const names = new Map<number, string>(),
    parts = new Map<number, string>(),
    seen = new Set<string>();
  const observations = rows.flatMap((x) => {
    const { row } = x,
      e = row.evidence;
    const keys = JSON.stringify([
      ...by.map((k) => x.groups[k]),
      joint && x.groups.presence,
    ]);
    if (
      seen.has(keys) ||
      (appearances &&
        ("keys" in row ||
          row.player_id != null ||
          Object.keys(x.groups).length !== by.length ||
          (by.includes("team") &&
            (x.groups.team !== row.team_id ||
              !row.team_id ||
              (q.team_ids?.length && !q.team_ids.includes(row.team_id)))) ||
          (by.includes("opponent") &&
            q.opponent_ids?.length &&
            !q.opponent_ids.includes(Number(x.groups.opponent))) ||
          (!r.complete && !verified))) ||
      !Number.isSafeInteger(x.drill) ||
      x.drill < 0 ||
      x.drill >= r.group_count ||
      (!pooled &&
        (!x.id ||
          !x.name ||
          x.id !== x.groups[subject] ||
          (ids.length && !ids.includes(x.id)) ||
          (named && x.name !== who))) ||
      (!rank && row.rank != null) ||
      row.missing?.length ||
      (e &&
        (!e.eligibility_complete ||
          !e.membership_complete ||
          ("outcomes" in e && e.outcomes?.length))) ||
      ("keys" in row
        ? !e || (!grid && row.context.empty) || !row.labels[subject]
        : !("calculation" in q) || (!r.complete && !!e !== !!q.analysis))
    )
      return [];
    const event = dated
      ? fixtureLabel(x, a, pooled, events?.details.get(x)?.attributesLine)
      : undefined;
    if (dated && !event) return [];
    const values = moving
      ? [moving.name(x)]
      : joint
        ? [joint.name(x)]
        : axes.map((k) =>
            event
              ? (event.part ?? event.label)
              : grid
                ? grid.cell(x, k)
                : sampleCategory(a, x, k, true),
          );
    if (!values.every(Boolean)) return [];
    const part = values.join(" · ");
    const label =
      event?.label ??
      [!pooled && (!grid || !named) && x.name, part]
        .filter(Boolean)
        .join(" · ");
    const empty = grid?.empty.has(x);
    const total = empty
        ? { gp: "0", range: false, count: "No games" }
        : observedCount(x, false, pooled),
      readings = empty
        ? Object.fromEntries(
            measures.map((c) => [
              c.key,
              {
                value: "No games",
                unit: c.label,
                possible: false,
                unbounded: false,
                inputs: "",
              },
            ]),
          )
        : observedCells(x, measures);
    if (
      !label ||
      !total ||
      !readings ||
      measures.some(
        (m) =>
          m.metric === "games" &&
          !x.values[m.key].uncertain &&
          x.values[m.key].raw !== x.games,
      )
    )
      return [];
    if (tally) readings[measures[0].key].inputs = tally.detail(x);
    seen.add(keys);
    if (dated && !mixed)
      for (const c of measures) {
        if (
          c.basis === "average" &&
          boxAverages.has(c.metric) &&
          Number.isSafeInteger(x.values[c.key].raw)
        )
          readings[c.key].value = String(x.values[c.key].raw);
      }
    parts.set(x.drill, joint?.name(x, true) ?? part);
    names.set(x.drill, label);
    return [
      {
        x,
        label: uniform ? compact(x) : label,
        ...total,
        gp: r.complete && x.games ? String(x.games) : total.gp,
        readings,
      },
    ];
  });
  if (observations.length !== rows.length) return;
  const byName =
    joint?.title ??
    list.format([
      ...(pooled || named ? [] : [subject]),
      ...(moving?.frame.labels ?? labels),
    ]);
  const featured = dated
    ? measures.map((c) => ({
        ...c,
        label:
          c.basis === "total" ||
          (c.basis === "average" && boxAverages.has(c.metric))
            ? (mixed && c.basis === "average" ? "Avg " : "") +
              matchupStat(c.metric)
            : c.label,
      }))
    : measures;
  const role = appearances && a.steps.length === 1 && a.steps[0];
  const groupName =
    role && "field" in role && role.field === "role" && role.side !== "opponent"
      ? role.value === "bench"
        ? "Bench"
        : role.value === "starter"
          ? "Starter"
          : undefined
      : undefined;
  const heading = [
    groupName,
    a.period,
    list.format(
      featured.map((c) =>
        a.period && c.basis === "average" && !dated && boxAverages.has(c.metric)
          ? "Avg " + matchupStat(c.metric)
          : c.label,
      ),
    ) +
      " by " +
      (matchup && !named ? subject : byName),
  ]
    .filter(Boolean)
    .join(" ");
  const key = axes.length === 1 ? axes[0] : undefined;
  const time = key === "month" || key === "season" ? key : undefined;
  const samples =
    !dated && ids.length > 1
      ? ids.flatMap((id) => observations.filter((o) => o.x.id === id))
      : observations;
  if (dated && !rank)
    samples.sort((p, q) => p.x.dates![0].localeCompare(q.x.dates![0]));
  if (moving?.priority) {
    const order = moving.priority;
    samples.sort((p, q) => order(p.x) - order(q.x));
  } else if (joint?.priority) {
    const order = joint.priority;
    samples.sort((p, q) => order(p.x) - order(q.x));
  } else if (time && a.whole && (named || tally) && !rank)
    samples.sort((p, q) =>
      String(p.x.groups[time]).localeCompare(String(q.x.groups[time])),
    );
  const gaps =
    time && (named || tally) && a.whole && !rank
      ? missingPeriods(
          time,
          samples.map(({ x }) => {
            const [year, month] = String(x.groups[time]).split("-").map(Number);
            return { order: time === "month" ? year * 12 + month : year };
          }),
          undefined,
          "",
          a.complete ? q : undefined,
        ).detail
      : undefined;
  // Alternate the preview when one subject would fill it alone. Keep
  // all table positions and selection references in their original order.
  const preview = (count: number) => {
    if (grid) return grid.preview(samples, count);
    if (joint?.peer) {
      const paired = splitPreview(a, samples);
      if (paired)
        return paired.points.slice(0, paired.paired && count < 4 ? 2 : count);
    }
    if (dated || moving || rank)
      return rank
        ? rank.sorted.slice(0, count).map((x) => index.get(x.row)!)
        : samples.slice(0, count);
    if (ids.length < 2 || samples.length <= count)
      return samples.slice(0, count);
    const lanes = ids.map((id) => samples.filter((o) => o.x.id === id));
    const shown = [];
    for (let k = 0; shown.length < count; k++) {
      for (const lane of lanes)
        if (lane[k] && shown.length < count) shown.push(lane[k]);
    }
    return shown;
  };
  const summary = exclusionSummary(a);
  const note =
    n && (summary?.text ?? plural(n, "unresolved " + subject + "-game record"));
  const warnings = court?.notes ?? a.notices;
  const captionNotes = warnings.filter(
    (t) =>
      (grid && tagged(r, t, "grid", "subtotals", "bands")) ||
      (moving && tagged(r, t, "window_dates", "bands")) ||
      (rank && verified && tagged(r, t, "provisional_order")) ||
      summary?.lines.includes(t) ||
      (n && excludedNote(r, t, n)) ||
      tagged(
        r,
        t,
        "marked_values",
        "verified_values",
        "one_game",
        "sample_limit",
        "unknown_inputs",
      ) ||
      additionsNote(r, t, additional) ||
      (additional && tagged(r, t, "changing_membership")),
  );
  const notices = warnings.filter((t) => !captionNotes.includes(t));
  const countLabel = mixed
    ? subject === "team"
      ? "Teams"
      : "Players"
    : pooled
      ? subject === "player"
        ? tally
          ? "Player games"
          : "Appearances"
        : "Team games"
      : "GP";
  const warning = [
    rank && verified && "Verified appearances only",
    rank && a.shooting?.absence,
    mixed &&
      (subject === "team"
        ? "One row per game. Both sides count when both selected teams qualify."
        : measures.some((m) => m.basis === "average")
          ? "A shared game averages the selected players who appeared."
          : "One row per game, including all selected appearances."),
    moving?.frame.denominator,
    moving?.frame.explanation,
    gaps,
    note,
    additional && possibleAdditions(a),
    missingRest(a.steps),
  ]
    .filter(Boolean)
    .join(" · ");
  const ranges = samples.some(
    (s) => s.range || Object.values(s.readings).some((v) => v.possible),
  );
  const tag = rank
    ? orderLabel(a, rank, !!appearances, verified)
    : r.complete
      ? moving
        ? "By end date"
        : grid || tally || appearances
          ? "Breakdown"
          : (matchup ?? "Individual games")
      : "Partial coverage" +
        (verified
          ? appearances
            ? " · Verified appearances only"
            : " · Verified games only"
          : ranges
            ? " · Possible ranges"
            : "");
  const splits = axes.length
    ? { names, parts, caption, guide: "", by: byName }
    : undefined;
  const scope = court
    ? [...court.scope, ...court.details]
    : scopeParts(a, uniform ? "fixture" : groupName ? "briefRank" : "all");
  if (tally?.distinctPlayers)
    scope.push("Players count once per row, even across multiple games.");
  const peer = joint?.peer && "With and without " + joint.peer;
  if ((moving || dated) && ids.length > 1)
    scope.push(selectedField(a) ?? plural(ids.length, "selected " + subject));
  const noun = moving
    ? (moving.frame.labels?.length ?? 0) > 1
      ? "split"
      : moving.key === "date"
        ? "end date"
        : "stretch"
    : dated
      ? pooled
        ? "game"
        : "performance"
      : joint || axes.length > 1
        ? "split"
        : axes.length && named
          ? labels[0]
          : pooled
            ? labels[0]
            : subject + (axes.length ? " split" : "");
  const shownName =
    (dated || moving) &&
    ids.length > 1 &&
    !mixed &&
    new Set(rows.map((x) => x.id)).size === 1
      ? rows[0].name
      : undefined;
  const onPage =
    (dated || moving) && !matchup && !a.whole && !rank
      ? " · By date on this page"
      : "";
  const line = (shown: number) =>
    rank && !r.has_more && !a.whole
      ? shown < rank.sorted.length
        ? "Showing " + shown + " of " + rank.sorted.length + " returned"
        : ""
      : grid
        ? [
            shown < r.group_count &&
              "Showing " + shown + " of " + plural(r.group_count, "row"),
            grid.subtotal && "Subtotals include the same games",
            grid.empty.size > 0 && "Empty cells have no verified games",
          ]
            .filter(Boolean)
            .join(" · ")
        : (shown < r.group_count ? "Showing " + shown + " of " : "") +
          plural(r.group_count, noun) +
          onPage +
          (shownName ? " · " + shownName + " only" : "");
  const standalone = [
    who,
    heading,
    peer,
    tag,
    ...scope,
    grid?.subtotal && "Subtotals include the same games",
    warning,
    ...notices,
  ]
    .filter(Boolean)
    .join(" · ");
  const orderedGrid =
    grid && a.whole && grid.detail.size
      ? [
          ...grid.preview(samples, samples.length),
          ...samples.filter((o) => !grid.detail.has(o.x)),
        ].map((o) => o.x)
      : undefined;
  const index = new Map(observations.map((s) => [s.x.row, s]));
  const forRow = (row: Sample["row"]) => {
    const x = a.locate(row);
    return x && index.get(x.row);
  };
  const get = (x: Sample) => forRow(x.row);
  const one =
    appearances &&
    a.complete &&
    a.whole &&
    !rank &&
    samples.length === 1 &&
    measures.length === 1 &&
    !samples[0].x.values[measures[0].key].uncertain
      ? samples[0]
      : undefined;
  const solo = one && {
    who: by.length === 1 && by[0] === "team" ? one.x.name : one.label,
    art: one.x.art,
    tag: groupName,
    readings: [
      { unit: measures[0].label, value: one.readings[measures[0].key].value },
    ],
    basis: [
      measures[0].metric !== "games" && plural(one.x.games!, "appearance"),
      "sample" in one.x.row &&
        one.x.row.sample.games &&
        plural(one.x.row.sample.games, "game"),
      one.readings[measures[0].key].inputs,
    ]
      .filter(Boolean)
      .join(" · "),
  };
  return {
    who,
    clock: moving?.frame.clock,
    orderedGrid,
    peer,
    searchLabel: [who, heading, peer, ...scope].filter(Boolean).join(" · "),
    dated,
    ranked: !!rank,
    mixed,
    art: named
      ? (a.groupIdentity ??
        (a.whole
          ? sharedArt(grid ? rows.filter((x) => !grid.empty.has(x)) : rows)
          : { person: rows[0].art.person }))
      : undefined,
    tag,
    warning,
    notices,
    countLabel,
    appearances,
    solo,
    caption: uniform
      ? [
          cap(subject),
          subject === "player" && "Team",
          a.period ? "Final W–L" : "W–L",
        ]
          .filter(Boolean)
          .join(" · ")
      : caption,
    grid: !!grid,
    tally,
    volume:
      tally?.volume ??
      (appearances ? (x: Sample) => plural(x.games!, "appearance") : undefined),
    captionNotes,
    preview,
    verified,
    forRow,
    get,
    title: (k: string) => featured.find((c) => c.key === k)?.label,
    listing: {
      heading,
      line,
      featured,
      scope,
      splits,
      standalone,
      chart:
        (tally ||
          (appearances &&
            a.complete &&
            a.verifiedRows &&
            (!rank || rank.tied === rank.leaders.length))) &&
        a.whole &&
        r.complete &&
        rows.length > 1 &&
        rows.length <= 24
          ? (rank?.sorted ?? samples.map((s) => s.x))
          : grid &&
              a.whole &&
              r.complete &&
              grid.detail.size > 1 &&
              grid.detail.size <= 24 &&
              [...grid.detail].every(
                (x) =>
                  x.certain &&
                  measures.every((m) => !x.values[m.key].uncertain),
              )
            ? orderedGrid?.filter((x) => grid.detail.has(x))
            : undefined,
      drills: undefined,
    },
  };
}
