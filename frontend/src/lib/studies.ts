import { missedGames } from "./missedGames";
import { studyTeam } from "./studyTeams";
import { playerCount } from "./playerCount";
import { describeStep } from "./search";
import type {
  Identity,
  SearchResult,
  StudyResult,
  StudyRequest,
  Stage,
  Formula,
  Test,
} from "../api/study";
import { measures, sourceLabel, scopedMeasures, isAction } from "./records";
import { comparisons } from "./statLines";

export { measures };
export const ratings: Record<string, string> = {
  def_rating: "Defensive rating",
  off_rating: "Offensive rating",
  net_rating: "Net rating",
  pace: "Pace",
};
export const playerRatings = Object.entries(ratings).filter(
  ([key]) => key !== "pace",
);
export function singleRating(q: StudyRequest) {
  const [s] = q.stages;
  if (
    q.stages.length === 1 &&
    s.kind === "ratings" &&
    s.player_ids?.length &&
    s.measures.length === 1 &&
    !s.having?.length &&
    !s.compute?.length &&
    !s.rank
  )
    return s;
}
export const operations: Record<Formula["op"], string> = {
  difference: "Difference",
  ratio: "Ratio",
  change: "Relative change",
  share: "Share",
  per_minute: "Per minute",
  count_if: "Count conditions met",
  sum: "Sum",
  product: "Multiply",
};
export const modes = {
  first: "First",
  last: "Last",
  rolling: "Rolling",
  running: "Running totals",
  before_move: "Last before a team change",
  after_move: "First after a team change",
};
export const clocks = {
  appearance: "Appearances",
  team: "Team games",
  calendar: "Calendar days",
};
export const keysFor = (s: Stage, prev: Map<string, Shape>) => {
  switch (s.kind) {
    case "games":
      return [
        ...(s.by?.length ? s.by : [s.subject ?? "player"]),
        ...(s.bands ?? []).map((b) => b.id),
        ...(s.window?.mode.endsWith("_move") ? ["move"] : []),
        ...(s.window && ["running", "rolling"].includes(s.window.mode)
          ? ["window"]
          : []),
        ...(s.window?.max_gap && ["first", "last"].includes(s.window.mode)
          ? ["stretch"]
          : []),
      ];
    case "ratings":
      return ["season", s.player_ids ? "player" : "team"];
    case "summary":
      return s.by;
    case "match":
      return prev.get(s.left)?.keys ?? [];
    default:
      return prev.get(s.source)?.keys ?? [];
  }
};
export interface Shape {
  keys: string[];
  columns: string[];
  labels: Record<string, string>;
  base: string[];
}
export function shapes(stages: Stage[]) {
  const map = new Map<string, Shape>();
  for (const s of stages) {
    const keys = keysFor(s, map);
    const base = Array.from(
      new Set(
        s.kind === "games"
          ? [
              "games",
              ...s.measures,
              ...(s.rank?.column === "age_days" &&
              s.measures.includes("avg_age") &&
              keys.includes("player") &&
              keys.includes("game") &&
              !s.subtotals?.length &&
              !s.compute?.some((f) => f.id === "age_days")
                ? ["age_days"]
                : []),
              ...(s.measures.includes("avg_gap") ? ["intervals"] : []),
              "first_date",
              "last_date",
              ...(s.window ? ["slots"] : []),
            ]
          : s.kind === "ratings"
            ? s.measures
            : s.kind === "match"
              ? [s.left, s.right].flatMap((name) =>
                  (map.get(name)?.columns ?? []).map((k) => name + "." + k),
                )
              : s.kind === "summary"
                ? s.metrics.map((m) => m.id)
                : (map.get(s.source)?.columns ?? []),
      ),
    );
    const columns = [
      ...base,
      ...(s.compute ?? []).map((f) => f.id),
      ...(s.rank?.percentile ? ["percentile"] : []),
    ];
    const labels =
      s.kind === "games"
        ? scopedMeasures(s)
        : s.kind === "derive"
          ? (map.get(s.source)?.labels ?? {})
          : s.kind === "match"
            ? Object.fromEntries(
                [s.left, s.right].flatMap((name) =>
                  Object.entries(map.get(name)?.labels ?? {}).map(
                    ([k, label]) => [name + "." + k, name + " · " + label],
                  ),
                ),
              )
            : {};
    map.set(s.name, { keys, columns, base, labels });
  }
  return map;
}
export function readable(label: string) {
  const parts = label.split(".");
  const key = parts.pop()!;
  return [
    ...parts,
    Object.hasOwn(measures, key)
      ? measures[key]
      : Object.hasOwn(ratings, key)
        ? ratings[key]
        : key.replaceAll("_", " "),
  ].join(" · ");
}
function testLabel(test: Test, labels: Record<string, string> = {}) {
  return [
    labels[test.column] ?? readable(test.column),
    comparisons[test.op],
    typeof test.value === "string"
      ? (labels[test.value] ?? readable(test.value))
      : test.value,
  ].join(" ");
}
export function describeStage(
  stage: Stage,
  shape?: Shape,
  overview?: Identity[],
  scopeOnly = false,
) {
  const labels =
    shape?.labels ?? (stage.kind === "games" ? scopedMeasures(stage) : {});
  const showTest = (test: Test) => testLabel(test, labels);
  const parts: string[] = [];
  if (!scopeOnly && "season" in stage)
    parts.push(
      [stage.season, stage.end_season].filter(Boolean).join(" through ") +
        " " +
        stage.season_type.toLowerCase(),
    );
  if (stage.kind === "games") {
    const s = stage;
    if (s.period || isAction(s)) parts.push(sourceLabel(s));
    if (!scopeOnly)
      parts.push(
        (s.by?.length ? s.by : [s.subject ?? "player"])
          .map((k) => k.replaceAll("_", " "))
          .join(" × "),
      );
    for (const [text, key, items] of [
      ["Players", "player", s.player_ids],
      ["Teams", "team", s.team_ids],
      ["Opponents", "opponent", s.opponent_ids],
      ["Games", "game", s.game_ids],
    ] as const) {
      if (!items?.length) continue;
      const labels = items.map((id) => {
        const identity = overview?.find((r) => r.keys[key] === id);
        return (
          identity?.labels[key] ??
          ((key === "team" || key === "opponent") && typeof id === "number"
            ? studyTeam(id, s)
            : null)
        );
      });
      parts.push(
        labels.every((v) => v != null)
          ? (key === "opponent" ? "Against " : "") + labels.join(", ")
          : text + " " + items.join(", "),
      );
    }
    if (s.start_date) parts.push("From " + s.start_date);
    if (s.end_date) parts.push("Through " + s.end_date);
    if (s.steps?.length)
      parts.push(
        s.steps
          .map((step) => describeStep(step, undefined, s.period))
          .join(" → "),
      );
    if (s.opposed) parts.push("Opposing appearances only");
    if (s.member)
      parts.push(
        (scopeOnly ? "Matched by " : "Members of " + s.member.stage + " by ") +
          Object.entries(s.member.on)
            .map(([key, other]) => (key === other ? key : key + " → " + other))
            .join(", "),
      );
    if (s.boundary)
      parts.push(
        "Game date " +
          comparisons[s.boundary.op] +
          " " +
          (scopeOnly
            ? readable(s.boundary.column)
            : s.boundary.stage + "." + s.boundary.column),
      );
    if (s.window) {
      const w = s.window;
      parts.push(
        [
          modes[w.mode],
          w.size,
          clocks[w.clock ?? "appearance"],
          w.reset ?? "sample",
        ]
          .filter(Boolean)
          .join(" "),
      );
      if (w.after?.length)
        parts.push(
          "Then " +
            w.after
              .map((step) => describeStep(step, undefined, s.period))
              .join(" → "),
        );
      if (w.max_gap) parts.push("Break after " + w.max_gap + " days");
      if (w.min_age || w.max_age)
        parts.push(
          "Age " +
            (w.min_age ?? "any") +
            " to " +
            (w.max_age ?? "any") +
            " after counting",
        );
    }
    for (const m of s.minimums ?? [])
      parts.push(
        "Minimum " + m.minimum + " " + m.stat + " by " + m.by.join(" × "),
      );
    for (const b of s.bands ?? [])
      parts.push(b.stat + " breaks at " + b.cuts.join(", "));
    if (s.subtotals?.length)
      parts.push("Subtotals across " + s.subtotals.join(", "));
  }
  if (stage.kind === "ratings" && stage.player_ids)
    parts.push(
      stage.player_ids
        .map(
          (id) =>
            overview?.find((row) => row.keys.player === id)?.labels.player ??
            "Player " + id,
        )
        .join(", "),
    );
  if (stage.kind === "summary" && stage.count_empty)
    parts.push("Count a verified empty sample as zero");
  if (!scopeOnly && "measures" in stage) {
    const shown = stage.measures.filter(
      (key) =>
        !(stage.rank?.focus_id && stage.rank.column === key) &&
        (!overview ||
          !stage.compute?.some((f) => f.tests?.some((t) => t.column === key))),
    );
    if (shown.length)
      parts.push(shown.map((key) => labels[key] ?? readable(key)).join(", "));
  }
  if (stage.kind === "match" && stage.on)
    parts.push(
      (scopeOnly ? "Compared by " : stage.left + " + " + stage.right + " by ") +
        (stage.on.join(" × ") || "global benchmark"),
    );
  if (scopeOnly && stage.kind === "summary")
    for (const metric of stage.metrics) {
      if (metric.weight)
        parts.push(
          readable(metric.column ?? metric.id) +
            " weighted by " +
            readable(metric.weight),
        );
    }
  if (!scopeOnly && "source" in stage) parts.push("From " + stage.source);
  if (!scopeOnly && stage.kind === "summary" && overview) {
    parts.push(
      stage.metrics
        .map(
          (m) =>
            m.op +
            " of " +
            (m.column ? readable(m.column) : "rows") +
            (m.weight ? " weighted by " + readable(m.weight) : ""),
        )
        .join(", "),
    );
  } else if (!scopeOnly && stage.kind === "summary")
    for (const m of stage.metrics)
      parts.push(
        [m.id, "=", m.op, m.column, m.weight && "weighted by " + m.weight]
          .filter(Boolean)
          .join(" "),
      );
  for (const f of stage.compute ?? []) {
    if (scopeOnly && f.op !== "count_if") continue;
    if (overview) {
      if (f.op === "count_if" && f.tests?.length) {
        const [test] = f.tests;
        // A single game is the observation, not an additional threshold.
        if (
          scopeOnly &&
          stage.kind === "games" &&
          stage.by?.includes("game") &&
          f.tests.length === 1 &&
          test.column === "games" &&
          test.op === "eq" &&
          test.value === 1
        )
          continue;
        parts.push(
          (scopeOnly ? "" : f.tests.length > 1 ? "Count met · " : "") +
            f.tests.map(showTest).join(", "),
        );
      } else {
        const [first, second] = (f.args ?? []).map((k) =>
          typeof k === "string" ? readable(k) : k,
        );
        parts.push(
          f.op === "share"
            ? first + " / " + second
            : f.op === "difference"
              ? first + " minus " + second
              : operations[f.op] + " (" + first + ", " + second + ")",
        );
      }
      continue;
    }
    parts.push(
      f.id +
        " = " +
        operations[f.op] +
        " (" +
        (f.tests?.map(showTest).join(", ") ?? f.args?.join(", ")) +
        ")",
    );
  }
  parts.push(...(stage.having ?? []).map(showTest));
  if (stage.rank) {
    const r = stage.rank;
    const focusKey =
      shape?.keys.find((k) => !r.within?.includes(k)) ??
      (stage.kind === "games" ? (stage.subject ?? "player") : "team");
    const focus =
      r.focus_id &&
      (overview?.find((row) => row.keys[focusKey] === r.focus_id)?.labels[
        focusKey
      ] ??
        ((focusKey === "team" &&
          "season" in stage &&
          studyTeam(r.focus_id, stage)) ||
          focusKey + " " + r.focus_id));
    parts.push(
      [
        focus
          ? focus + " · Rank among all qualifiers by"
          : r.top === 1
            ? "Top rank with ties ·"
            : r.top
              ? "Top " + r.top + " ranks with ties ·"
              : "All ranks ·",
        labels[r.column] ?? readable(r.column),
        r.weight && "weighted by " + readable(r.weight),
        r.order === "asc" ? "lowest first" : "highest first",
        r.within?.length ? "within " + r.within.join(" × ") : null,
      ]
        .filter(Boolean)
        .join(" "),
    );
  }
  return parts.join(" · ");
}
/** Only include conditions feeding this view. Formula definitions, column lists
 * and internal stage names remain in the inspectable definition. */
export function contributingStages(r: StudyResult) {
  const used = new Set([r.view]);
  const stages = r.request.stages.slice(
    0,
    r.request.stages.findIndex((s) => s.name === r.view) + 1,
  );
  for (const s of [...stages].reverse()) {
    if (!used.has(s.name)) continue;
    if ("source" in s) used.add(s.source);
    if (s.kind === "match") {
      used.add(s.left);
      used.add(s.right);
    }
    if (s.kind === "games") {
      if (s.member) used.add(s.member.stage);
      if (s.boundary) used.add(s.boundary.stage);
    }
  }
  return stages.filter((s) => used.has(s.name));
}
export function studyScope(
  r: StudyResult,
  overview: Identity[] = r.rows,
  rankLabel?: string,
) {
  const stages = contributingStages(r);
  const map = shapes(stages);
  const view = map.get(r.view),
    rank = stages.at(-1)?.rank;
  if (view && rank && rankLabel) view.labels[rank.column] = rankLabel;
  return stages
    .map((s) => describeStage(s, map.get(s.name), overview, true))
    .filter(Boolean)
    .join(" → ");
}

export function sampleScope(stage: Stage, shape?: Shape) {
  if (
    stage.kind !== "games" ||
    stage.period ||
    isAction(stage) ||
    stage.window ||
    stage.steps?.length ||
    stage.opposed ||
    stage.bands?.length ||
    stage.boundary ||
    stage.compute?.length ||
    stage.start_date ||
    stage.end_date ||
    stage.team_ids ||
    stage.player_ids ||
    stage.opponent_ids ||
    stage.game_ids
  )
    return describeStage(stage, shape);
  const period = [stage.season, stage.end_season]
    .filter(Boolean)
    .join(" through ");
  const parts = [period + " " + stage.season_type.toLowerCase()];
  if (stage.member)
    parts.push(
      "Matched " +
        Object.keys(stage.member.on).join(" and ") +
        " to " +
        stage.member.stage,
    );
  for (const m of stage.minimums ?? [])
    parts.push(
      "Minimum " + m.minimum + " " + m.stat + " per " + m.by.join(" × "),
    );
  if (stage.having?.length)
    parts.push(...stage.having.map((t) => testLabel(t)));
  else parts.push(stage.measures.map(readable).join(", "));
  if (stage.rank) return describeStage(stage, shape);
  return parts.join(" · ");
}
export function emptyPlayerRank(r: StudyResult) {
  const [stage] = r.request.stages;
  if (
    !r.rows.length &&
    r.request.stages.length === 1 &&
    stage.kind === "games" &&
    (stage.subject ?? "player") === "player" &&
    stage.rank?.focus_id
  )
    return { source: stage, player: stage.rank.focus_id };
}

// A floor edit can leave no row to label. A meeting drill only returns
// one player. Keep a matching name, never a value, rank or sample.
export function previousFocus(
  next: SearchResult,
  previous: SearchResult,
  label?: Identity,
): Identity | undefined {
  if (
    !("view" in next && "view" in previous) ||
    !next.generation ||
    next.generation !== previous.generation
  )
    return;
  const player = emptyPlayerRank(next)?.player ?? meetingOpponent(next);
  if (!player) return;
  const source =
    previous.rows.find((row) => row.keys.player === player) ?? label;
  if (
    source?.keys.player !== player ||
    typeof source.labels.player !== "string"
  )
    return;
  return { keys: { player }, labels: { player: source.labels.player } };
}

function meetingOpponent(r: StudyResult) {
  const [stage] = r.request.stages;
  if (
    r.request.stages.length !== 1 ||
    stage?.kind !== "games" ||
    !stage.opposed ||
    r.drill == null ||
    r.rows.length !== 1 ||
    stage.player_ids?.length !== 2
  )
    return;
  const player = r.rows[0].keys.player;
  if (typeof player === "number" && stage.player_ids.includes(player))
    return stage.player_ids.find((id) => id !== player);
}
export function studyIdentities(r: StudyResult, label?: Identity): Identity[] {
  if (label && !r.rows.length) return [label];
  return label?.keys.player != null && label.keys.player === meetingOpponent(r)
    ? [...r.rows, label]
    : r.rows;
}

export function studyTitle(
  q: StudyRequest,
  overview?: Identity[],
  playerName?: string,
) {
  const attendance = missedGames(q);
  if (
    attendance &&
    !attendance.source.start_date &&
    !attendance.source.end_date &&
    !attendance.source.team_ids &&
    !attendance.source.opponent_ids &&
    !attendance.source.game_ids
  ) {
    const { source, player } = attendance;
    return [
      "Games missed by " + (playerName ?? "player " + player),
      [source.season, source.end_season].filter(Boolean).join(" through ") +
        " " +
        source.season_type,
      ...attendance.filters.map((f) => describeStep(f)),
    ].join(" · ");
  }
  // Retain the active sample and ordering without the internal step name.
  const [first] = q.stages;
  if (q.stages.length === 1 && (first.rank?.focus_id || singleRating(q)))
    return describeStage(first, shapes(q.stages).get(first.name), overview);
  const count = playerCount(q);
  if (count) return count.title;
  const map = shapes(q.stages);
  return q.stages
    .map(
      (s) =>
        (overview ? readable(s.name) : s.name) +
        " · " +
        describeStage(s, map.get(s.name), overview),
    )
    .join(" → ");
}

export type Options = string[] | Record<string, string>;
export function options(
  items: Options,
  labels: Record<string, string> = {},
): Record<string, string> {
  return Array.isArray(items)
    ? Object.fromEntries(
        items.map((item) => [item, labels[item] ?? readable(item)]),
      )
    : items;
}
export function changed<T>(items: T[], i: number, value?: T) {
  return value === undefined
    ? items.filter((_, j) => j !== i)
    : items.map((v, j) => (j === i ? value : v));
}

/** Stage references are structural. A label edit must not detach later steps. */
export function renameStep(stages: Stage[], index: number, name: string) {
  const copy = structuredClone(stages);
  const old = copy[index].name;
  copy[index].name = name;
  const ref = (id: string) => (id === old ? name : id);
  const column = (key: string) => {
    const pieces = key.split(".");
    const last = pieces.pop()!;
    return [...pieces.map(ref), last].join(".");
  };
  const operand = (value: string | number) =>
    typeof value === "string" ? column(value) : value;
  const test = (item: Test) => ({
    ...item,
    column: column(item.column),
    value: operand(item.value),
  });
  for (const s of copy.slice(index + 1)) {
    if (s.kind === "games") {
      if (s.member) s.member.stage = ref(s.member.stage);
      if (s.boundary) {
        s.boundary.stage = ref(s.boundary.stage);
        s.boundary.column = column(s.boundary.column);
      }
    }
    if (s.kind === "match") {
      s.left = ref(s.left);
      s.right = ref(s.right);
    }
    if ("source" in s) s.source = ref(s.source);
    if (s.kind === "summary")
      for (const m of s.metrics) {
        if (m.column) m.column = column(m.column);
        if (m.weight) m.weight = column(m.weight);
      }
    if (s.rank) {
      s.rank.column = column(s.rank.column);
      if (s.rank.weight) s.rank.weight = column(s.rank.weight);
    }
    if (s.having) s.having = s.having.map(test);
    for (const f of s.compute ?? []) {
      if (f.args) f.args = f.args.map(operand);
      if (f.tests) f.tests = f.tests.map(test);
    }
  }
  return copy;
}
