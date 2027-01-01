import { finalCount, countMatches } from "./outcome";
import { periodsFor } from "./appearance";
import { creditWarning } from "./periodBounds";
import { satisfied } from "./linkedScope";
import { rankVolume, percentileReadings, focusedFields } from "./peerField";
import { sampleCategory } from "./groupAxes";
import {
  selectedField,
  openingPositions,
  pageLeaders,
  meetsMinimums,
} from "./rankIntent";
import { reportable, ratingNotes } from "./seasonRating";
import { gameMinimum } from "./answerScope";
import { studyTeam } from "../../lib/studyTeams";
import { tagged } from "../../api/notes";
import { coveredOrderNote } from "./answerNotes";
import { plural } from "../../lib/resultDisplay";
import { timeLabel } from "../../lib/groupDisplay";
import type { Facts, Sample } from "./answer";
import { confirmedTargets } from "./targetCount";
import {
  section,
  axisName,
  partitionedOrder,
  separateLeaders,
} from "./rankInterval";

// A season rating and a per-club player credit use the same independent
// rank groups. Validate each placement and tie before naming any leaders.
// Exclusions below a proved cutoff are retained as supporting notes.
export function groupedLeaders(a: Facts) {
  const {
    source: r,
    scope: q,
    report,
    subject,
    rankingBy: rank,
    measures: [c],
  } = a;
  const s = report?.stage ?? (q && "kind" in q ? q : undefined);
  const focus = s?.rank?.focus_id;
  const axes = a.by.filter((k) => k !== subject);
  const personal = rank?.within.length === 1 && rank.within[0] === subject;
  const joint = axes.length > 1;
  if (
    !rank ||
    !axes.length ||
    new Set(a.by).size !== a.by.length ||
    (personal
      ? joint || focus || report || axes[0] === "month" || axes[0] === "season"
      : rank.within.length !== axes.length ||
        axes.some((k) => !rank.within.some((field) => field === k))) ||
    (joint &&
      (focus ||
        report ||
        a.period ||
        axes.some((k) => ["team", "period", "period_result"].includes(k)))) ||
    a.purpose !== "ranking" ||
    !c ||
    c.key !== rank.key ||
    (!focus && !a.confirmed && (!a.complete || !a.verifiedRows)) ||
    !a.validRecords ||
    !r.rank_complete ||
    !r.membership_complete ||
    !a.by.includes(subject) ||
    (a.ids.length && (focus || report)) ||
    !rank.includeTies ||
    ("view" in r
      ? r.support ||
        r.request.stages.length !== 1 ||
        r.stages.some(
          (s) =>
            (!focus && !s.complete) ||
            !s.rank_complete ||
            !s.membership_complete,
        )
      : r.context_only ||
        !r.request.analysis ||
        r.request.court_minutes ||
        r.request.matchup ||
        r.request.sequence ||
        r.request.split_by_player)
  )
    return;
  if (
    s &&
    ((s.rank?.weight && !s.rank.percentile) ||
      (s.compute?.length &&
        ((!c.quotient && !c.targets?.length) || s.compute.length !== 1)))
  )
    return;
  const selected = a.ids.length ? selectedField(a) : undefined;
  if (
    a.ids.length &&
    (!selected || !a.ids.every((id) => Number.isSafeInteger(id) && id > 0))
  )
    return;
  const key: string = joint
    ? new Intl.ListFormat("en").format(axes.map((k) => axisName(a, k)))
    : axes[0];
  if (
    axes.some(
      (k) =>
        ![
          "period",
          "season",
          "team",
          "venue",
          "outcome",
          "role",
          "conference",
          "division",
          "position",
          "period_result",
          "opponent",
          "round",
          "series",
          "month",
        ].includes(k),
    )
  )
    return;
  const periods = periodsFor(a.period);
  if (key === "season") {
    if (!report || !reportable(a) || s?.having?.length) return;
  } else if (
    !q ||
    (key === "period"
      ? !periods
      : key === "team" && (subject !== "player" || q.period)) ||
    (axes.includes("role") && subject !== "player") ||
    (key === "period_result" && (!q.period || periods)) ||
    ("kind" in q &&
      (q.shots ||
        q.window ||
        q.member ||
        q.grid ||
        q.subtotals?.length ||
        q.bands?.length ||
        q.boundary ||
        q.opposed)) ||
    (q.basis && q.basis !== "game") ||
    q.game_ids?.length ||
    ![
      "count",
      "total",
      "average",
      "fraction",
      "median",
      "deviation",
      "ratio",
    ].includes(c.basis)
  )
    return;
  const summary = !focus ? pageLeaders(a) : undefined;
  const active = summary ?? openingPositions(a);
  if (!focus && !active) return;
  const labels = new Map<Sample, string>(),
    unique = new Set<string>();
  const volume = (x: Sample) => rankVolume(c, x);
  const rows = summary ? [...a.rows, ...summary.map((p) => p.x)] : a.rows;
  const percentiles = s?.rank?.percentile
    ? percentileReadings(a, rows)
    : undefined;
  if (s?.rank?.percentile && !percentiles) return;
  for (const x of rows) {
    const id = x.groups[key],
      pair = JSON.stringify([x.drill < 0, axes.map((k) => x.groups[k]), x.id]),
      row = x.row;
    if (
      !x.id ||
      !x.name ||
      (a.ids.length && !a.ids.includes(x.id)) ||
      unique.has(pair) ||
      x.groups[subject] !== x.id ||
      ("keys" in row && !row.labels[subject])
    )
      return;
    unique.add(pair);
    if (key === "season") {
      labels.set(x, timeLabel("season", String(id)));
      continue;
    }
    const read = (k: string) =>
      k === "games"
        ? x.games
        : "keys" in row
          ? row.values[k]
          : x.values[k]?.raw;
    if (
      !x.games ||
      !x.dates ||
      !meetsMinimums(a, x) ||
      (finalCount(c) && !countMatches(x, c)) ||
      (c.targets &&
        (!s ||
          s.kind !== "games" ||
          !("keys" in row) ||
          !confirmedTargets(s, row, c.key, c.targets))) ||
      a.having.some((t) => {
        const v = typeof t.value === "number" ? t.value : read(t.value);
        return typeof v !== "number" || !satisfied(read(t.column), t.op, v);
      }) ||
      a.floors.some((f) => {
        const n = read("total_" + f.stat);
        return (
          f.by.length === a.by.length &&
          f.by.every((k) => a.by.includes(k)) &&
          n != null &&
          (typeof n !== "number" || n < f.minimum)
        );
      }) ||
      ((c.basis === "fraction" || c.quotient) && !volume(x))
    )
      return;
    if (joint) {
      const parts = axes.map((k) => sampleCategory(a, x, k));
      if (parts.some((v) => !v)) return;
      labels.set(x, parts.join(" · "));
    } else if (key === "period") {
      if (typeof id !== "string" || !periods?.includes(id)) return;
      labels.set(x, id);
    } else if (key === "period_result") {
      if (id !== "W" && id !== "L" && id !== "T") return;
      labels.set(x, a.period + " " + { W: "won", L: "lost", T: "tied" }[id]);
    } else if (key !== "team") {
      const text = sampleCategory(a, x, key);
      if (!text) return;
      labels.set(x, text);
    } else {
      if (
        typeof id !== "number" ||
        !q ||
        ("sample" in row && row.team_id != null && id !== row.team_id)
      )
        return;
      const team = studyTeam(id, q);
      const label = "keys" in row ? row.labels.team : team;
      if (!label || typeof label !== "string" || (team && team !== label))
        return;
      labels.set(x, label);
    }
  }
  const entry = section(a, key, labels, false, a.confirmed, !!personal);
  if (focus) return focusedFields(a, entry, axisName(a, key), percentiles);
  if (!active) return;
  const set = partitionedOrder(a, entry, active);
  if (!set) return;
  const unit = c.rating
    ? c.metric === "pace"
      ? "Poss/48"
      : "PTS/100"
    : c.label;
  const first = set.firsts.flat();
  const small = first.filter((x) => x.games && x.games < 5);
  const low =
    small.length === 1 && first.length > 3
      ? "Small sample · " +
        entry.get(small[0]).when +
        " · " +
        plural(small[0].games!, "game")
      : undefined;
  return separateLeaders(a, { entry, ...set }, set.ordered, {
    warning: [
      a.confirmed?.warning,
      low ||
        (first.some(
          (x) =>
            x.games! < 5 ||
            (c.basis === "fraction" &&
              Number(x.values[c.key].inputs?.[1]) < 10),
        ) &&
          "Small sample"),
      !report &&
        c.basis === "average" &&
        !gameMinimum(a) &&
        "No minimum games set",
    ]
      .filter(Boolean)
      .join(" · "),
    notices: report
      ? ratingNotes(a)
      : a.notices
          .filter(
            (n) =>
              !tagged(r, n, "one_game") &&
              !(
                a.confirmed &&
                (tagged(r, n, "rows_settled") ||
                  coveredOrderNote(r, n, a.confirmed.excluded))
              ),
          )
          .map((n) => creditWarning(r, n, a.period, true)),
    volume: (x) => volume(x) ?? "",
    percentiles,
    selected,
    unit,
  });
}
