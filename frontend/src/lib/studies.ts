import { grainPlural, aggregateName } from "./summaryTerms";
import type { ClubSeries } from "./clubSeries";
import { asPercent, selectionTitle } from "./search";
import type { Identities } from "../api/search";
import { namesFor, playerName as nameOf } from "./search";
import { openedSource } from "./studyGames";
import { sameFields } from "../api/sameFields";
import { boxCredits } from "./boxCredits";
import catalog from "../api/statLines.json";
import { missedGames } from "./missedGames";
import { studyTeam } from "./studyTeams";
import { distinctCount } from "./distinctCount";
import { describeStep } from "./search";
import type {
  Identity,
  SearchResult,
  StudyResult,
  StudyRequest,
  Stage,
  SummaryStage,
  Formula,
  Test,
} from "../api/study";
import { measures, sourceLabel, scopedMeasures, isAction } from "./records";
import { comparisons } from "./statLines";

// In a calculation-only chain, introducing another step does not
// promote its formula over independent outputs declared earlier.
export function terminalFields(base: string[], formulas: Formula[]) {
  const inputs = new Set(
    formulas.flatMap((f) => [
      ...(f.args ?? []),
      ...(f.tests ?? []).map((t) => t.column),
    ]),
  );
  return [...formulas.map((f) => f.id), ...base].filter(
    (id) => !inputs.has(id),
  );
}

export { measures };
export const ratings: Record<string, string> = {
  def_rating: "Defensive rating",
  off_rating: "Offensive rating",
  net_rating: "Net rating",
  pace: "Pace",
};
// Formula IDs are opaque, even if one happens to be a catalog ID.
// This is the only path from a ratings column to a named NBA measure.
export function measuredRating(stage: Stage, key: string) {
  return stage.kind === "ratings" &&
    stage.measures.includes(key) &&
    !stage.compute?.some((f) => f.id === key) &&
    Object.hasOwn(ratings, key)
    ? key
    : undefined;
}

export function ratingExpression(stage: Stage, key: string) {
  if (stage.kind !== "ratings") return;
  const formula = stage.compute?.find((f) => f.id === key);
  if (!formula?.args || formula.args.length !== 2) return;
  const [a, b] = formula.args.map((v) =>
    typeof v === "number" && Number.isFinite(v)
      ? String(v)
      : typeof v === "string" && measuredRating(stage, v)
        ? ratings[v].toLowerCase()
        : undefined,
  );
  if (!a || !b) return;
  switch (formula.op) {
    case "difference":
      return a + " minus " + b;
    case "sum":
      return a + " plus " + b;
    case "product":
      return a + " × " + b;
    case "ratio":
      return a + " ÷ " + b;
  }
}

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
      return s.by ?? [];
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
  fractional?: Set<string>;
}
export function shapes(stages: Stage[], series?: ClubSeries) {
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
        : s.kind === "summary"
          ? aggregateLabels(
              s,
              stages.find((t) => t.name === s.source),
              map.get(s.source),
            )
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
    const shape: Shape = {
      keys,
      columns,
      base,
      labels: stageLabels(s, labels),
    };
    if (series && s === series.stage && s.kind === "summary") {
      shape.labels[series.games] = "Team games";
      for (const [k, col] of series.columns) {
        shape.labels[k] = col.label;
        if (col.basis === "fraction") (shape.fractional ??= new Set()).add(k);
      }
    }
    map.set(s.name, shape);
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
// A reduction can name a sum "avg_pts" or a maximum "games".
// Follow the actual argument even outside the richer single-axis layouts.
function aggregateLabels(
  s: SummaryStage,
  parent: Stage | undefined,
  input: Shape | undefined,
) {
  const labels: Record<string, string> = {};
  if (!input || !parent) return labels;
  const removed = input.keys.filter((k) => !s.by?.includes(k));
  const grain =
    removed.length === 1 && !("subtotals" in parent && parent.subtotals?.length)
      ? grainPlural(removed[0])
      : undefined;
  for (const { id, op, column, weight } of s.metrics) {
    if (op === "count") {
      labels[id] = grain ?? "Samples";
      continue;
    }
    if (!column) continue;
    if (op === "distinct") {
      labels[id] = grainPlural(column) ?? "Distinct " + readable(column);
      continue;
    }
    const f = parent.compute?.find((x) => x.id === column);
    if (op === "sum" && f?.op === "count_if" && f.tests?.length === 1) {
      labels[id] =
        (grain ?? "Samples") +
        " with " +
        testLabel(f.tests[0], input.labels, parent, input.fractional);
      continue;
    }
    const label = input.labels[column] ?? readable(column);
    const native =
      parent.kind === "games" &&
      !f &&
      parent.measures.includes(column) &&
      Object.hasOwn(catalog, column)
        ? catalog[column as keyof typeof catalog].calculation
        : undefined;
    const total = native === "total";
    const credit = total ? label.replace(/^Total /, "") : label;
    const text = credit.replace(/^[A-Z](?=[a-z])/, (v) => v.toLowerCase());
    labels[id] =
      op === "sum" && (total || native === "wins" || native === "losses")
        ? label
        : aggregateName(op, weight) + " " + text;
  }
  return labels;
}

// Bind calculated fields to the exact stage, even when a local ID
// happens to match the name of a native measure.
function stageLabels(s: Stage, base: Record<string, string>) {
  const labels = { ...base };
  for (const f of s.compute ?? []) {
    const expression = ratingExpression(s, f.id);
    if (expression) {
      labels[f.id] = expression;
      continue;
    }
    const unit = boxCredits(s, f.id)?.unit;
    if (f.op === "count_if" && f.tests?.length) labels[f.id] = "Targets met";
    else if (unit) labels[f.id] = unit;
    else if (
      s.kind === "summary" ||
      Object.hasOwn(measures, f.id) ||
      Object.hasOwn(ratings, f.id)
    ) {
      const args = f.args?.map((x) =>
        typeof x === "string" ? (labels[x] ?? readable(x)) : x,
      );
      const expression =
        args?.length === 2 && f.op === "ratio"
          ? args.join(" / ")
          : operations[f.op] + (args ? " (" + args.join(", ") + ")" : "");
      labels[f.id] = expression.length > 140 ? operations[f.op] : expression;
    }
  }
  return labels;
}
export function testLabel(
  test: Test,
  labels: Record<string, string> = {},
  stage?: Stage,
  fractional?: ReadonlySet<string>,
) {
  const native =
    !stage || (stage.kind === "games" && stage.measures.includes(test.column));
  const rate =
    fractional?.has(test.column) ||
    (native &&
      catalog[test.column as keyof typeof catalog]?.unit === "fraction");

  return [
    labels[test.column] ?? readable(test.column),
    comparisons[test.op],
    typeof test.value === "string"
      ? (labels[test.value] ?? readable(test.value))
      : rate
        ? asPercent.format(test.value)
        : test.value,
  ].join(" ");
}
// A group may appear repeatedly (rolling windows, for example).
// Only a single consistent label can stand for the same player elsewhere.
function overviewNames(rows?: Identity[]) {
  if (!rows) return;
  const identities = new Map<number, string>();
  for (const { keys, labels } of rows) {
    const id = keys?.player;
    if (typeof id !== "number" || typeof labels?.player !== "string") continue;
    const name = labels.player.trim();
    if (!name || /^\d+$/.test(name)) continue;
    identities.set(
      id,
      identities.has(id) && identities.get(id) !== name ? "" : name,
    );
  }
  return {
    players: Array.from(identities, ([id, name]) => ({ id, name })),
    teams: [],
  };
}

export function percentileMethod(rank: NonNullable<Stage["rank"]>) {
  if (!rank.percentile) return "";
  return rank.weight
    ? "Percentiles weighted by " + readable(rank.weight).toLowerCase()
    : "Percentiles give each qualifier equal weight";
}
export function describeStage(
  stage: Stage,
  shape?: Shape,
  overview?: Identity[],
  scopeOnly = false,
) {
  const labels =
    shape?.labels ??
    stageLabels(stage, stage.kind === "games" ? scopedMeasures(stage) : {});
  const showTest = (test: Test) =>
    testLabel(test, labels, stage, shape?.fractional);
  const named = overviewNames(overview);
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
    ] as const) {
      if (!items?.length) continue;
      if (key === "player" && s.player_ids && named) {
        parts.push(namesFor(s.player_ids, "players", named));
        continue;
      }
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
    if (s.game_ids?.length) parts.push(selectionTitle(s.game_ids));
    if (s.start_date) parts.push("From " + s.start_date);
    if (s.end_date) parts.push("Through " + s.end_date);
    if (s.steps?.length)
      parts.push(
        s.steps.map((step) => describeStep(step, named, s.period)).join(" → "),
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
              .map((step) => describeStep(step, named, s.period))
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
    parts.push(namesFor(stage.player_ids, "players", named));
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
          typeof k === "string" ? (labels[k] ?? readable(k)) : k,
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
      (named && focusKey === "player"
        ? namesFor([r.focus_id], "players", named)
        : (overview?.find((row) => row.keys[focusKey] === r.focus_id)?.labels[
            focusKey
          ] ??
          ((focusKey === "team" &&
            "season" in stage &&
            studyTeam(r.focus_id, stage)) ||
            focusKey + " " + r.focus_id)));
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
        r.order === "asc" ? "lowest first" : "highest first",
        r.within?.length
          ? "within " + r.within.map((k) => k.replaceAll("_", " ")).join(" × ")
          : null,
        r.percentile && "· " + percentileMethod(r),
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
  overview: Identity[] = studyIdentities(r),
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
    parts.push(...stage.having.map((t) => testLabel(t, shape?.labels, stage)));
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

export function emptySubject(r: StudyResult) {
  if (r.rows.length || r.group_count) return;
  const stage =
    r.request.stages.length === 1 ? r.request.stages[0] : openedSource(r);
  if (
    stage?.kind === "games" &&
    stage.name === r.view &&
    !stage.rank?.focus_id &&
    (stage.subject ?? "player") === "player" &&
    stage.player_ids?.length === 1
  )
    return stage.player_ids[0];
}

// A ranked performance drill can omit everyone else in the selected
// field. Carry only unambiguous names, never another game's facts.
export function previousField(
  next: SearchResult,
  previous: SearchResult,
): import("../api/search").Identities | undefined {
  if (
    !("view" in next && "view" in previous) ||
    next.drill == null ||
    previous.drill != null ||
    next.view !== previous.view ||
    !next.generation ||
    next.generation !== previous.generation ||
    next.cutoff !== previous.cutoff ||
    next.definition_version !== previous.definition_version
  )
    return;
  const [s] = next.request.stages;
  if (
    next.request.stages.length !== 1 ||
    s?.kind !== "games" ||
    !s.rank ||
    !s.by?.some((k) => k === "game" || k === "season" || k === "month") ||
    !s.player_ids ||
    s.player_ids.length < 2 ||
    !sameFields(next.request, previous.request)
  )
    return;
  const selected = new Set(s.player_ids);
  const field = new Map<number, string>();
  for (const { keys, labels } of [...next.rows, ...previous.rows]) {
    const id = keys.player,
      name = labels.player;
    if (
      typeof id !== "number" ||
      !selected.has(id) ||
      typeof name !== "string" ||
      !name.trim() ||
      (field.has(id) && field.get(id) !== name)
    )
      return;
    field.set(id, name);
  }
  if (field.size > 1)
    return {
      generation: next.generation,
      players: Array.from(field, ([id, name]) => ({ id, name })),
      teams: [],
    };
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
  const player =
    emptyPlayerRank(next)?.player ??
    emptySubject(next) ??
    meetingOpponent(next);
  if (!player) return;
  const unmatched =
    openedSource(next) && sameFields(previous.request, next.request)
      ? Object.values(previous.unmatched ?? {})
          .flat()
          .filter((x) => x.keys.player === player)
      : [];
  const source =
    previous.rows.find((row) => row.keys.player === player) ??
    (unmatched.length === 1 ? unmatched[0] : label);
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
// Response identities travel with the resolved request and generation.
// A warm directory can fill omissions, never replace, disambiguate or
// assign a club to someone identified by the result.
export function studyDirectory(
  r: StudyResult,
  supplied?: Identities | null,
): Identities | undefined {
  if (!r.generation) return;
  const other = supplied?.generation === r.generation ? supplied : undefined;
  if (!r.identities) return other;
  const { players, teams } = r.identities;
  const known = new Set(players.map((p) => p.id));
  return {
    generation: r.generation,
    teams,
    players: other
      ? [...players, ...other.players.filter((p) => !known.has(p.id))]
      : players,
  };
}

export function studyIdentities(r: StudyResult, label?: Identity): Identity[] {
  if (r.generation && r.identities?.players.length) {
    const supplied = r.identities;
    const extra: Identity[] = [];
    const seen = new Set(r.rows.map((row) => row.keys.player));
    for (const { id } of supplied.players) {
      const name = nameOf(supplied, id);
      if (name && !seen.has(id))
        extra.push({ keys: { player: id }, labels: { player: name } });
    }
    if (
      label &&
      !seen.has(label.keys.player) &&
      !supplied.players.some((p) => p.id === label.keys.player)
    )
      extra.push(label);
    return extra.length ? [...r.rows, ...extra] : r.rows;
  }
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
      "Games missed by " +
        (playerName ?? namesFor([player], "players", overviewNames(overview))),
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
  const count = distinctCount(q);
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
