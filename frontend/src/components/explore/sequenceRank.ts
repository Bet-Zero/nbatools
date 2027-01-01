import { tagged } from "../../api/notes";
import { dateSpan, validDate } from "../../lib/displayDates";
import { plural } from "../../lib/resultDisplay";
import type { Facts, Sample } from "./answer";
import { scopeParts, streakScope } from "./answerScope";
import { streakPhrase } from "./findingStory";
import { clubName } from "./gameScope";
import {
  cutoffGroup,
  openingOrder,
  rankChart,
  selectedField,
} from "./rankIntent";
import { runEvidence } from "./singleSample";

// Distinguish the longest run for each subject, their run at the
// last recorded game, all separate runs, and a count of such runs.
// Dates belong to the original rows. They do not prove continuity.
export function rankedSequence(a: Facts) {
  const {
    source: r,
    rankingBy: rank,
    subject,
    measures: [c],
  } = a;
  if (
    "view" in r ||
    !rank ||
    a.measures.length !== 1 ||
    a.by.join() !== subject ||
    !a.validRecords
  )
    return;
  const q = r.request,
    kind = q.sequence;
  const rolling = kind === "rolling",
    count = kind === "run_count",
    repeat = rolling || kind === "runs";
  if (
    !kind ||
    !q.rank ||
    q.period ||
    q.analysis ||
    q.matchup ||
    q.split_by_player ||
    q.court_minutes ||
    (q.basis && q.basis !== "game") ||
    (rolling
      ? !q.width ||
        !["average", "rate", "total", "count"].includes(q.calculation)
      : q.calculation !== "count")
  )
    return;
  const proof = openingOrder(a);
  if (!proof) return;
  const { sorted, leaders, tied } = proof;
  const labels = new Map<Sample, string>();
  const seen = new Set<string>();
  const selected = a.ids.length ? selectedField(a) : undefined;
  if (a.ids.length && !selected) return;
  for (const x of sorted) {
    const row = x.row;
    if (
      !("sample" in row) ||
      !x.id ||
      (a.ids.length && !a.ids.includes(x.id)) ||
      x.id !== x.groups[subject] ||
      !x.certain ||
      !x.name ||
      !x.dates ||
      !x.dates.every(validDate) ||
      x.dates[0] > x.dates[1] ||
      (rolling
        ? x.games !== q.width ||
          row.sample.games !== q.width ||
          row.game_ids.length !== q.width ||
          new Set(row.game_ids).size !== q.width ||
          !x.groups.window ||
          row.game_ids[0] !== x.groups.window
        : !runEvidence(q, row))
    )
      return;
    const key = [x.id, repeat && row.game_ids[0]].join("/");
    if (seen.has(key)) return;
    seen.add(key);
    labels.set(x, dateSpan(...x.dates));
  }
  const [x] = leaders,
    best = rank.order === "desc",
    current = kind === "current";
  const condition = streakScope(a).join(" · ");
  const win = condition === "wins",
    loss = condition === "losses";
  const scope = scopeParts(a, "season").join(" · ");
  const unverified = !a.complete;
  const adj = best ? "Longest" : "Shortest";
  const heading = rolling
    ? (best ? "Highest" : "Lowest") +
      " " +
      c.label +
      " over " +
      plural(q.width!, "game")
    : count
      ? (best ? "Most" : "Fewest") + " streaks"
      : current
        ? "Streaks at last game"
        : adj + (win ? " winning" : loss ? " losing" : "") + " streaks";
  const tag = [
    unverified ? "Provisional" : undefined,
    current
      ? "Streak at last game"
      : rolling || count
        ? heading
        : heading.slice(0, -1),
    tied > 1 ? tied + " tied" : !unverified ? "#1" : undefined,
  ]
    .filter(Boolean)
    .join(" · ");
  const baseUnit = count ? "streak" : rolling ? c.label : "game";
  const unit = rolling ? c.label : baseUnit + "s";
  function get(s: Sample) {
    const when = labels.get(s)!;
    return {
      kind: "interval" as const,
      name: s.name,
      when,
      label: s.name + " · " + when,
      cell: s.name + "\n" + when,
    };
  }
  const entry = {
    cue:
      "Select a " +
      (rolling ? "stretch" : count ? subject : "streak") +
      " for games",
    subject: subject === "player" ? "Player" : "Team",
    titles: new Map([[c.key, rolling ? unit : count ? "Streaks" : "Games"]]),
    get,
    identify: (row: Sample["row"]) => {
      const s = a.locate(row);
      return s && labels.has(s) ? get(s) : undefined;
    },
  };
  const entries = leaders.slice(0, 3).map((s) => ({
    x: s,
    value: s.values[c.key].text,
    unit: !rolling && s.values[c.key].raw === 1 ? baseUnit : unit,
    basis: [
      count &&
        plural(s.games!, "game") + (s.values[c.key].raw! > 1 ? " in all" : ""),
      get(s).when,
    ]
      .filter(Boolean)
      .join(" · "),
  }));
  const who =
    subject === "team" ? clubName(x.name).replace(/^the /, "The ") : x.name;
  const n = x.values[c.key],
    phrase =
      !rolling &&
      !count &&
      streakPhrase(r, { kind: "streak", who: x.name, games: x.games });
  const sentence =
    tied > 1
      ? count && n.raw! > 1
        ? "Dates span separate streaks, from the first qualifying game to the last."
        : undefined
      : rolling
        ? who +
          " recorded " +
          n.text +
          " " +
          unit +
          " across " +
          plural(x.games!, "game") +
          "."
        : count
          ? streakPhrase(r, {
              kind: "streaks",
              who: x.name,
              count: n.raw!,
            })?.concat(".")
          : phrase
            ? phrase + "."
            : who +
              " met all conditions in " +
              plural(x.games!, "consecutive game") +
              ".";
  const story =
    unverified && sentence && tied === 1
      ? "In verified games, " + sentence.replace(/^The /, "the ")
      : sentence;
  const second =
    tied === 1 && sorted[1]?.row.tied === 1 ? sorted[1] : undefined;
  const runner =
    second &&
    [get(second).label, second.values[c.key].text + " " + unit].join(" · ");
  const warning = unverified
    ? [
        "Provisional order. Missing games could change " +
          (rolling ? "the results." : "streak lengths and ranks."),
        a.coverage.excluded &&
          plural(a.coverage.excluded, "unresolved record") + " excluded.",
      ]
        .filter(Boolean)
        .join(" ")
    : undefined;
  const notices = a.notices.filter(
    (t) => !unverified || !tagged(r, t, "adjacency", "provisional_order"),
  );
  const subjectUnit = rolling ? "stretch" : repeat ? "streak" : subject;
  const cutoff =
    rank.cutoff && r.group_count > rank.cutoff && rank.cutoff !== 1
      ? cutoffGroup(a, sorted, subjectUnit) || rank.limit
      : undefined;
  const context = [
    scope,
    current && (best ? "Longest first" : "Shortest first"),
    selected && (repeat || a.ids.length > 1) && selected,
    rolling && (q.overlap ? "Overlapping stretches allowed" : "No overlap"),
    cutoff,
  ]
    .filter(Boolean)
    .join(" · ");
  const caption = [heading, condition, context].filter(Boolean).join(" · ");
  return {
    heading,
    caption,
    entries,
    entry,
    tag,
    tied,
    story,
    runner,
    warning,
    notices,
    context,
    classicContext: context,
    condition: !current && !count && (win || loss) ? undefined : condition,
    unit,
    standalone: [caption, warning].filter(Boolean).join(" · "),
    chart: unverified
      ? undefined
      : rankChart(sorted, c.key, (s) => (repeat ? get(s).label : s.name)),
    credits: "",
    game: false,
    partial: undefined,
    date:
      !repeat && !count && kind === "longest"
        ? "If streaks tie for longest, dates refer to the most recent one."
        : undefined,
  };
}
