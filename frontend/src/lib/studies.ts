import { studyTeam } from "./studyTeams";
import { playerCount } from "./playerCount";
import { describeStep } from "./search";
import type {
  Identity,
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
      return ["season", "team"];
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
) {
  const labels =
    shape?.labels ?? (stage.kind === "games" ? scopedMeasures(stage) : {});
  const showTest = (test: Test) => testLabel(test, labels);
  const parts: string[] = [];
  if ("season" in stage)
    parts.push(
      [stage.season, stage.end_season].filter(Boolean).join(" through ") +
        " " +
        stage.season_type.toLowerCase(),
    );
  if (stage.kind === "games") {
    const s = stage;
    if (s.period || isAction(s)) parts.push(sourceLabel(s));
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
        "Members of " +
          s.member.stage +
          " by " +
          Object.entries(s.member.on)
            .map(([key, other]) => (key === other ? key : key + " → " + other))
            .join(", "),
      );
    if (s.boundary)
      parts.push(
        "Game date " +
          comparisons[s.boundary.op] +
          " " +
          s.boundary.stage +
          "." +
          s.boundary.column,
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
  if ("measures" in stage) {
    const shown = stage.measures.filter(
      (key) =>
        !overview ||
        !stage.compute?.some((f) => f.tests?.some((t) => t.column === key)),
    );
    if (shown.length)
      parts.push(shown.map((key) => labels[key] ?? readable(key)).join(", "));
  }
  if (stage.kind === "match")
    parts.push(
      stage.left +
        " + " +
        stage.right +
        " by " +
        (stage.on.join(" × ") || "global benchmark"),
    );
  if ("source" in stage) parts.push("From " + stage.source);
  if (stage.kind === "summary" && overview) {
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
  } else if (stage.kind === "summary")
    for (const m of stage.metrics)
      parts.push(
        [m.id, "=", m.op, m.column, m.weight && "weighted by " + m.weight]
          .filter(Boolean)
          .join(" "),
      );
  for (const f of stage.compute ?? []) {
    if (overview) {
      if (f.op === "count_if" && f.tests?.length) {
        parts.push(
          (f.tests.length > 1 ? "Count met · " : "") +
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
    parts.push(
      [
        r.top === 1
          ? "Top rank with ties ·"
          : r.top
            ? "Top " + r.top + " ranks with ties ·"
            : "All ranks ·",
        labels[r.column] ?? readable(r.column),
        r.order === "asc" ? "lowest first" : "highest first",
        r.within?.length ? "within " + r.within.join(" × ") : null,
      ]
        .filter(Boolean)
        .join(" "),
    );
  }
  return parts.join(" · ");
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
export function studyTitle(q: StudyRequest, overview?: Identity[]) {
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
