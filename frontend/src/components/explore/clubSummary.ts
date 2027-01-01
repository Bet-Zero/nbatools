import { nouns } from "./linePhrase";
import { asPercent } from "../../lib/search";
import { satisfied } from "./linkedScope";
import { ordinalLabel } from "../../lib/resultDisplay";
import { teamSubject } from "../../lib/studyTeams";
import { annotation, tagged } from "../../api/notes";
import type { StudyResult, Test } from "../../api/study";
import type { ClubSeries } from "../../lib/clubSeries";
import { seasonLabel, shortDate } from "../../lib/displayDates";
import {
  timeLabel,
  periodsInOrder,
  missingPeriods,
} from "../../lib/groupDisplay";
import { comparisons } from "../../lib/statLines";
import { studyTeam } from "../../lib/studyTeams";
import { amount, plural } from "../../lib/resultDisplay";
import type { Facts, Sample } from "./answer";
import { validPage } from "./answerField";
import { fixtureLabel, summaryMark } from "./summaryMark";
import { warningNotes } from "./answerNotes";
import { summaryOrder } from "./groupSummary";
import { sampleParts } from "./gameScope";
import { splitCategory } from "./groupAxes";
import { clubFinding, clubContrast, performanceHeading } from "./clubNarrative";

// The denominator is the number of team games with matching credits,
// never the number of appearances or the number of games in a drill.
function qualifies(t: Test, series: ClubSeries, withinGame = false) {
  if (typeof t.value !== "number" || !Number.isFinite(t.value)) return;
  const column = series.columns.get(t.column);
  const name = withinGame
    ? column && (nouns[column.metric] ?? column.unit)
    : t.column === series.games
      ? "games"
      : column?.label
          .replace("Total ", "")
          .replace(/^Bench /, "bench ")
          .replace(/^Starter /, "starter ")
          .replace(/^Opponent /, "opponent ");
  if (!name) return;
  const value =
    !withinGame && column?.basis === "fraction"
      ? asPercent.format(t.value)
      : Number.isInteger(t.value)
        ? amount(t.value)
        : String(t.value);
  const floor =
    t.op === "ge"
      ? withinGame
        ? value + "+"
        : "Minimum " + value
      : comparisons[t.op] + " " + value;
  return floor + " " + name;
}
function conditions(r: StudyResult, series: ClubSeries) {
  const { source: q, stage: t } = series,
    w = q.window;
  const sample = sampleParts(series.steps, r, undefined, true);
  if (!sample) return;
  const scope = [seasonLabel(q)];
  const spoken: string[] = [];
  let direct: string | undefined;
  const inSentence = new Set<string>();
  function add(label: string, speech?: string) {
    scope.push(label);
    if (speech) {
      spoken.push(speech);
      inSentence.add(label);
    }
  }
  if (q.start_date) scope.push("From " + shortDate(q.start_date));
  if (q.end_date) scope.push("Through " + shortDate(q.end_date));
  if (q.opponent_ids?.length) {
    const names = q.opponent_ids.map((id) => studyTeam(id, q));
    if (names.some((n) => !n)) return;
    add(
      "vs " + names.join(", "),
      series.axis === "team"
        ? "against " + new Intl.ListFormat("en").format(names as string[])
        : undefined,
    );
  }
  if (w) {
    if (
      !w.size ||
      !["first", "last"].includes(w.mode) ||
      (w.clock && w.clock !== "appearance") ||
      w.min_age ||
      w.max_age ||
      w.max_gap ||
      w.reset === "career"
    )
      return;
    const after = sampleParts(w.after ?? [], r, undefined, true);
    if (!after) return;
    const start =
      (w.mode === "first" ? "First " : "Last ") +
      w.size +
      " " +
      sample.noun +
      (w.reset === "season" ? " each season" : "");
    const window = [start, sample.suffix].filter(Boolean).join(" ");
    if (w.after?.length && !after.qualifiers && after.tag) {
      const phrase =
        after.noun + " among the " + window[0].toLowerCase() + window.slice(1);
      add(phrase[0].toUpperCase() + phrase.slice(1), "in " + phrase);
    } else {
      add(
        window,
        !w.after?.length
          ? "in the " + window[0].toLowerCase() + window.slice(1)
          : undefined,
      );
      if (w.after?.length)
        scope.push("Then " + (after.tag || after.suffix) + " only");
    }
  } else if (sample.tag || sample.suffix) {
    // Do not credit a defending team's conditions to the offense. A
    // predicate on individual appearances is not a team-game test.
    const group = sample.noun;
    if (!sample.qualifiers) {
      const site =
        sample.tag === "road"
          ? "on the road"
          : sample.tag === "home"
            ? "at home"
            : undefined;
      const attack = series.axis === "opponent";
      if (attack) direct = " " + (site ?? "in " + group);
      add(
        group[0].toUpperCase() + group.slice(1),
        site
          ? (attack ? "when the defending team was " : "") + site
          : attack
            ? "in the defending team’s " + group
            : "in " + group,
      );
    } else if (
      q.subject === "team" ||
      series.steps.every((s) => !("stat" in s || "op" in s))
    ) {
      add(
        sample.tag || sample.suffix,
        series.axis === "team"
          ? ["in " + group, sample.suffix].filter(Boolean).join(" ")
          : undefined,
      );
    } else add("Player appearances · " + (sample.tag || sample.suffix));
  }
  for (const minimum of q.minimums ?? []) {
    if (
      minimum.stat !== "games" ||
      !["team", "team,season"].includes(minimum.by.join())
    )
      return;
    scope.push(
      "Minimum " +
        plural(minimum.minimum, "game") +
        (minimum.by.length === 2 ? " per season" : ""),
    );
  }
  for (const item of t.having ?? []) {
    const text = qualifies(item, series);
    if (!text) return;
    scope.push(text);
  }
  if (series.tests) {
    const values = series.tests.map((x) => qualifies(x, series, true));
    if (!values.every(Boolean)) return;
    if (!series.role) return;
    scope.push(series.role + " combined for " + values.join(" and "));
  }
  return {
    scope,
    when: spoken.length ? " " + spoken.reverse().join(" ") : "",
    direct,
    inSentence,
  };
}

export function clubStageLabels(series?: ClubSeries) {
  if (!series) return;
  const { source, axis, role, grain, box, stage } = series;
  const labels = new Map<string, string>();
  if (axis === "opponent") {
    labels.set(source.name, "Defending teams");
    labels.set(box.name, "Opponent box scores");
    labels.set(stage.name, "Opponent production");
  } else {
    labels.set(source.name, "Team schedule");
    labels.set(
      box.name,
      role === "Bench"
        ? "Bench appearances"
        : role
          ? "Starting lineup"
          : "Player appearances",
    );
    labels.set(
      grain.name,
      role === "Bench"
        ? "Bench totals by game"
        : role
          ? "Starter totals by game"
          : "Totals by game and role",
    );
    labels.set(
      stage.name,
      stage.kind === "games"
        ? "Qualifying team games"
        : role === "Bench"
          ? "Bench production"
          : role
            ? "Starter production"
            : "Production by role",
    );
  }
  return labels;
}
function labels(series: ClubSeries, rows: Sample[]) {
  const { axis, source, stage, box } = series;
  const keys = stage.by!.filter((k) => k !== axis);
  const names = new Map<number, string>(),
    seen = new Set<string>();
  const fixed = source.team_ids?.length === 1 && keys.length > 0;
  const caption = [
    ...(fixed ? [] : ["Team"]),
    ...keys.map((k) =>
      k === "outcome" ? "Result" : k[0].toUpperCase() + k.slice(1),
    ),
  ].join(" · ");
  for (const x of rows) {
    const row = x.row;
    if (
      !("keys" in row) ||
      !x.id ||
      !x.name ||
      x.id !== row.keys[axis] ||
      Object.keys(x.groups).length !== keys.length + 1 ||
      (source.team_ids?.length && !source.team_ids.includes(x.id))
    )
      return;
    const id = studyTeam(x.id, source);
    if (!id || row.labels[axis] !== id) return;
    const signature = JSON.stringify(stage.by!.map((k) => x.groups[k]));
    if (seen.has(signature)) return;
    seen.add(signature);
    const extra: string[] = [];
    for (const k of keys) {
      const v = x.groups[k];
      if (v == null) return;
      if (k === "game") {
        const game = fixtureLabel(
          {
            keys: row.keys,
            labels: row.labels,
            performance: row.performance,
            games: x.games,
          },
          { ...box, subject: "team" },
          axis === "opponent",
        );
        extra.push(game ?? "Game details unavailable");
      } else if (k === "opponent" && typeof v === "number") {
        const opponent = studyTeam(v, source);
        if (!opponent || opponent !== row.labels.opponent) return;
        extra.push("vs " + opponent);
      } else if ((k === "month" || k === "season") && typeof v === "string")
        extra.push(timeLabel(k, v));
      else {
        const part = splitCategory(k, v);
        if (!part) return;
        extra.push(part === "Starter" ? "Starters" : part);
      }
    }
    names.set(x.drill, [!fixed && id, ...extra].filter(Boolean).join(" · "));
  }
  return { names, caption, keys, fixed };
}

function seriesNotices(r: StudyResult, a: Facts, byGame: boolean) {
  return warningNotes(r).filter(
    (n) =>
      !tagged(
        r,
        n,
        "combined_appearances",
        "opponent_box",
        "team_average",
        "allowed_average",
      ) &&
      !(
        tagged(r, n, "reported_team_clock") &&
        !a.measures.some((c) => c.metric === "minutes")
      ) &&
      !(tagged(r, n, "one_game") && byGame),
  );
}

export function emptySeries(a: Facts) {
  const series = a.outputs?.series,
    r = a.source;
  if (
    !series ||
    !("view" in r) ||
    !a.complete ||
    !r.complete ||
    !r.membership_complete ||
    !a.generation ||
    r.group_count !== 0 ||
    r.offset ||
    r.has_more ||
    r.drill != null ||
    r.support ||
    a.rows.length ||
    r.stages.at(-1)?.complete !== true ||
    r.stages.at(-1)?.groups !== 0
  )
    return;
  const scope = conditions(r, series);
  if (!scope) return;
  const q = series.source;
  const subjects = (q.team_ids ?? []).map((id) =>
    teamSubject(id, studyTeam(id, q) ?? "", q),
  );
  if (subjects.some((k) => !k)) return;
  return {
    title: series.stage.rank ? "No qualifying teams" : "No qualifying games",
    who: subjects.join(" and "),
    finding: a.measures.map((m) => m.label).join(" · "),
    scope: scope.scope.join(" · "),
    notices: seriesNotices(r, a, false),
  };
}

export function clubSummary(a: Facts) {
  const series = a.outputs?.series,
    r = a.source;
  if (
    !series ||
    !("view" in r) ||
    !a.generation ||
    !a.uniqueDrills ||
    (r.drill == null
      ? !!r.support || !validPage(a)
      : !r.support ||
        a.rows.length !== 1 ||
        a.rows[0].drill !== r.drill ||
        r.support.scope_kind === "possible_history") ||
    !a.rows.length ||
    !a.measures.length
  )
    return;
  const { stage: t, axis, role, grain } = series;
  const rank = t.rank;
  if (
    !a.complete ||
    rank?.within?.length ||
    rank?.focus_id ||
    r.stages.length !== r.request.stages.length ||
    r.stages.at(-1)?.groups !== r.group_count ||
    r.stages.some((entry, i) => {
      const q = r.request.stages[i];
      return (
        !("by" in q) ||
        entry.kind !== q.kind ||
        entry.name !== q.name ||
        entry.keys.join() !== q.by?.join() ||
        (entry.parents ?? []).join() !== (i ? r.stages[i - 1].name : "") ||
        (!entry.complete &&
          !r.notes.some(
            (n) =>
              tagged(r, n, "settled_stage") && annotation(r, n)?.key === q.name,
          ))
      );
    })
  )
    return;
  const parts = labels(series, a.rows);
  const context = conditions(r, series);
  if (!context || !parts) return;
  const { scope, when, inSentence } = context;
  const { names, caption, keys, fixed } = parts;
  const timed = keys.find((k) => k === "month" || k === "season");
  const byGame = keys.includes("game");
  let games = 0;
  for (const x of a.rows) {
    const row = x.row;
    if (
      !("keys" in row) ||
      t.having?.some(
        (test) =>
          typeof test.value !== "number" ||
          !satisfied(row.values[test.column], test.op, test.value),
      ) ||
      // A season floor precedes the split. Never apply it to a smaller
      // subgroup or to a count of the qualifying games alone.
      (axis === "opponent" &&
        !keys.some((k) => k !== "season") &&
        series.source.minimums?.some(
          (f) => f.by.length === keys.length + 1 && (x.games ?? 0) < f.minimum,
        )) ||
      row.context.empty ||
      !x.certain ||
      !x.games ||
      x.games < 1 ||
      !Number.isSafeInteger(x.games) ||
      row.missing.includes(series.games) ||
      (byGame && x.games !== 1) ||
      a.measures.some(
        (c) =>
          !x.values[c.key] ||
          (x.values[c.key].uncertain && !x.values[c.key].noAttempts),
      )
    )
      return;
    games += x.games;
  }
  const total = r.stages.find((m) => m.name === grain.name)!.groups;
  if (
    games > total ||
    (a.whole && !rank && !t.having?.length && games !== total)
  )
    return;
  const drill = r.drill != null;
  // A later page, a selected sample or a user sort cannot elect a new
  // winner. Report only the positions established on those exact rows.
  const selected = drill || !!(rank && (r.offset || (r.order_by && !a.whole)));
  if (
    selected &&
    rank &&
    a.rows.some((x) => {
      const { evidence: e, rank, tied } = x.row;
      return (
        !e?.position_complete ||
        !e.ties_complete ||
        !rank ||
        rank !== e.verified_rank ||
        !tied ||
        tied !== e.verified_tied ||
        rank + tied - 1 > r.group_count
      );
    })
  )
    return;
  const order = selected ? a.rows : summaryOrder(a, timed);
  if (!order) return;
  const m = a.measures[0];
  const unit = keys.length === 1 ? keys[0] : "team";
  const lead = order[0],
    tied = lead.row.tied ?? 0;
  const leaders =
    rank && !selected ? order.filter((x) => x.row.rank === 1) : [];
  const first = selected
    ? order.length === 1
      ? lead
      : undefined
    : rank
      ? leaders.length === 1 && tied === 1
        ? lead
        : undefined
      : a.whole && order.length === 1
        ? lead
        : undefined;
  const who = (x: Sample) => x.name;
  const record = t.kind === "games" && t.measures.includes("win_pct");
  const rec = (x: Sample) => {
    const w = x.values.wins?.raw,
      l = x.values.losses?.raw;
    if (
      w == null ||
      l == null ||
      w + l !== x.games ||
      !Number.isSafeInteger(w) ||
      !Number.isSafeInteger(l) ||
      Math.min(w, l) < 0 ||
      w / x.games !== x.values.win_pct?.raw
    )
      return;
    return amount(w) + "–" + amount(l);
  };
  if (record && a.rows.some((x) => !rec(x))) return;
  const direction = rank && (rank.order === "desc" ? "Highest" : "Lowest");
  const meta = r.stages.at(-1)!;
  const eligible =
    meta.inputs === meta.groups + (meta.excluded.below_cutoff ?? 0) &&
    !meta.excluded.undefined_rank
      ? meta.inputs
      : undefined;
  const directionLabel = m.extreme
    ? direction + " single-game " + m.extreme
    : direction;
  const tag =
    selected && rank
      ? first
        ? (tied > 1 ? "Tied for " : "") +
          ordinalLabel(lead.row.rank!) +
          (eligible ? " of " + plural(eligible, unit) : "") +
          (rank.order === "asc" ? " · Low to high" : " · High to low")
        : "Selected " + plural(order.length, unit)
      : rank
        ? tied > 1
          ? plural(tied, unit) + " tied for first"
          : [
              directionLabel,
              eligible && eligible > 1
                ? "1st of " + plural(eligible, unit)
                : "1st place",
            ].join(" · ")
        : record
          ? "Team record"
          : series.tests
            ? "Games meeting the condition"
            : m.extreme
              ? "Single-game " + m.extreme
              : axis === "opponent"
                ? "Opponent production"
                : role
                  ? role + " combined"
                  : undefined;
  const marked = (x: Sample, k: string) =>
    "keys" in x.row ? summaryMark(r, x.row, k) : undefined;
  const mark = first ? marked(first, m.key) : undefined;
  const detail = (x: Sample, key: string) => {
    const v = x.values[key];
    return v?.inputs?.every((n) => n != null)
      ? v.inputs.map((n) => amount(n)).join(" / ")
      : undefined;
  };
  const performance = performanceHeading(a, series, byGame);
  const description =
    performance ??
    (record
      ? "Team record"
      : series.tests
        ? "Qualifying games"
        : a.measures.map((c) => c.label).join(" and "));
  const captionLine =
    description +
    (performance && (!keys.length || (byGame && fixed && keys.length === 1))
      ? ""
      : keys.length
        ? " by " + caption.toLowerCase()
        : !first || (rank && !drill)
          ? " by team"
          : "");
  const heading = [
    (fixed || (first && !rank) || drill) && lead.name,
    captionLine,
  ]
    .filter(Boolean)
    .join(" · ");
  if (rank && !selected && tied > 1 && !performance)
    scope.push(direction + " first");
  if (drill && r.support) {
    const who =
      series.axis === "team" && t.kind === "summary"
        ? "player appearance"
        : "team box score";
    scope.push(plural(r.support.count, who));
  }
  if (rank?.top && rank.top > 1 && a.rankingBy?.limit)
    scope.push(a.rankingBy.limit);
  if (timed && fixed && keys.length === 1 && a.whole && !rank && !drill) {
    const points = periodsInOrder(timed, order, (x) => x.groups[timed]);
    if (!points) return;
    const detail = missingPeriods(
      timed,
      points,
      undefined,
      "",
      a.complete ? series.source : undefined,
    ).detail;
    if (detail) scope.push(detail);
  }

  const notices = seriesNotices(r, a, byGame);
  const basis = first
    ? [
        keys.length && names.get(first.drill),
        !byGame && m.metric !== "games" && plural(first.games!, "game"),
        detail(first, m.key),
      ]
        .filter(Boolean)
        .join(" · ")
    : undefined;
  const readings = first
    ? record
      ? [{ value: rec(first)!, unit: "W–L" }]
      : a.measures.slice(0, 3).map((c) => ({
          value: first.values[c.key].text,
          unit: c.extreme ? c.label.replace(/High |Low /, "") : c.label,
        }))
    : undefined;
  const line = (n: number) =>
    !drill && n < r.group_count
      ? "Showing " + n + " of " + plural(r.group_count, unit)
      : "";
  const standalone = [
    heading,
    drill && keys.length && names.get(lead.drill),
    rank && (drill ? tag : !performance && direction + " first"),
    ...scope.filter((v) => v !== direction + " first"),
    ...notices,
  ]
    .filter(Boolean)
    .join(" · ");
  return {
    tag,
    possible: () => undefined,
    notices,
    first,
    basis,
    mark,
    marked,
    ranked: !!rank,
    supporting: (k: string) => !!rank && k !== rank.column,
    story: first
      ? clubFinding(first, series, a, when, context.direct)
      : clubContrast(series, a, when),
    order,
    rec,
    leaders,
    who,
    record: undefined,
    club: {
      readings,
      detail,
      banner: fixed
        ? { art: a.team ? lead.art : undefined, name: lead.name, captionLine }
        : undefined,
      afterStory: scope.filter((s) => !inSentence.has(s)),
      showGames: !byGame && !m.extreme && m.metric !== "games",
    },
    listing: {
      heading,
      line,
      scope,
      standalone,
      splits: {
        category: unit,
        by: unit,
        caption,
        names,
        parts: names,
        guide: "",
        peer: undefined,
      },
      chart: order.length > 1 && order.length <= 32 ? order : undefined,
      featured: undefined,
      drills: undefined,
    },
  };
}
