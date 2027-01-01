import { sameFields } from "../api/sameFields";
import type {
  GameStage,
  StudyResult,
  StudyRow,
  SummaryStage,
} from "../api/study";
import type { ColumnId } from "../api/search";
import catalog from "../api/statLines.json";
import { boxUnit, perGameLabels } from "../api/metricTerms";
import { verifiedShots, scaleValue } from "./quantities";
import { peerLabels } from "./resultDisplay";

// Two ways to get one team's production for a game. Each player's
// contribution is added once, or the opponent's box is joined by game AND
// side. Stage and column names are local identifiers, never semantic hints.
function sameKeys(a: string[] | undefined, b: string[]) {
  return (
    !!a &&
    a.length === b.length &&
    new Set(a).size === a.length &&
    b.every((k) => a.includes(k))
  );
}
function ordinary(s: GameStage) {
  return !(
    s.player_ids?.length ||
    s.game_ids?.length ||
    s.opposed ||
    s.shots ||
    s.period ||
    s.grid ||
    s.subtotals?.length ||
    s.bands?.length ||
    s.boundary ||
    s.having?.length ||
    s.compute?.length ||
    (s.basis && s.basis !== "game")
  );
}
function sameGames(s: GameStage, t: GameStage, other = false) {
  return (
    s.season === t.season &&
    s.season_type === t.season_type &&
    s.end_season === t.end_season &&
    s.start_date === t.start_date &&
    s.end_date === t.end_date &&
    sameFields(s.team_ids ?? [], (other ? t.opponent_ids : t.team_ids) ?? []) &&
    sameFields(
      s.opponent_ids ?? [],
      (other ? t.team_ids : t.opponent_ids) ?? [],
    )
  );
}

function entries(
  stages: StudyResult["request"]["stages"],
  end: SummaryStage | GameStage,
) {
  const parent = stages.at(-2),
    s = stages.at(-3),
    schedule = stages.at(-4);
  if (
    (stages.length !== 3 && stages.length !== 4) ||
    s?.kind !== "games" ||
    !ordinary(s) ||
    s.rank ||
    !parent ||
    parent.rank ||
    parent.compute?.length ||
    (end.kind === "summary"
      ? end.source !== parent.name
      : end.member?.stage !== parent.name)
  )
    return;
  if (parent.kind === "games") {
    if (
      end.kind !== "summary" ||
      schedule ||
      s.subject !== "team" ||
      s.member ||
      s.window ||
      s.measures.join() !== "games" ||
      parent.subject !== "team" ||
      parent.member?.stage !== s.name ||
      !sameFields(parent.member.on, { opponent: "team", game: "game" }) ||
      parent.steps?.length ||
      parent.minimums?.length ||
      parent.window ||
      !ordinary(parent) ||
      !sameGames(s, parent, true) ||
      !end.by.includes("opponent") ||
      end.by.includes("team") ||
      !sameKeys(s.by, [
        ...new Set(["team", "game", ...end.by.filter((k) => k !== "opponent")]),
      ]) ||
      !sameKeys(parent.by, [...s.by!, "opponent"])
    )
      return;
    return {
      axis: "opponent" as const,
      source: s,
      box: parent,
      grain: parent,
      steps: s.steps ?? [],
      role: undefined,
      input: (k: string) => k,
    };
  }
  if (
    parent.kind !== "summary" ||
    parent.source !== s.name ||
    parent.count_empty ||
    s.subject === "team" ||
    s.minimums?.length ||
    s.window ||
    !parent.by.includes("team") ||
    !parent.by.includes("game") ||
    !sameKeys(s.by, ["player", ...parent.by]) ||
    !parent.metrics.length ||
    parent.metrics.some(
      (m) =>
        m.op !== "sum" ||
        !m.column ||
        m.weight ||
        !s.measures.includes(m.column),
    )
  )
    return;
  const roles = new Set(
    (s.steps ?? []).flatMap((step) =>
      "field" in step && step.field === "role" && step.side !== "opponent"
        ? [step.value]
        : [],
    ),
  );
  const role = [...roles][0];
  if (
    roles.size > 1 ||
    (role != null && role !== "bench" && role !== "starter") ||
    (!role && !parent.by.includes("role"))
  )
    return;
  const filters =
    s.steps?.filter(
      (step) =>
        !("field" in step && step.field === "role" && step.side !== "opponent"),
    ) ?? [];
  if (schedule) {
    if (
      schedule.kind !== "games" ||
      !ordinary(schedule) ||
      schedule.subject !== "team" ||
      schedule.rank ||
      schedule.minimums?.length ||
      schedule.member ||
      !schedule.window ||
      schedule.measures.join() !== "games" ||
      !sameGames(s, schedule) ||
      !sameKeys(schedule.by, [
        "team",
        "game",
        ...(parent.by.includes("season") ? ["season"] : []),
      ]) ||
      s.member?.stage !== schedule.name ||
      !sameFields(s.member.on, { team: "team", game: "game" }) ||
      filters.length
    )
      return;
  } else if (s.member) return;
  if (end.kind === "games") {
    if (
      schedule ||
      !role ||
      filters.length ||
      end.subject !== "team" ||
      !ordinary(end) ||
      end.minimums?.length ||
      end.steps?.length ||
      end.window ||
      !sameGames(s, end) ||
      !sameFields(end.member?.on, { team: "team", game: "game" }) ||
      !sameKeys(parent.by, ["team", "game"]) ||
      !parent.having?.length
    )
      return;
  } else if (
    parent.having?.length ||
    !end.by.includes("team") ||
    !sameKeys(parent.by, [...new Set([...end.by, "game"])])
  )
    return;
  return {
    axis: "team" as const,
    source: schedule ?? s,
    box: s,
    grain: parent,
    steps: schedule?.steps ?? filters,
    role:
      role === "bench" ? "Bench" : role === "starter" ? "Starters" : undefined,
    input: (k: string) => parent.metrics.find((m) => m.id === k)?.column,
  };
}

export type ClubColumn = {
  key: string;
  metric: string;
  label: string;
  unit: string;
  basis: "total" | "average" | "fraction" | "value";
  extreme?: "low" | "high";
  made?: string;
  attempts?: string;
};

function box(s: GameStage, k?: string) {
  if (!k || !s.measures.includes(k)) return;
  const c = catalog[k as ColumnId];
  if (
    c?.calculation === "total" &&
    c.inputs.length === 1 &&
    c.inputs[0] === c.metric
  )
    return c;
}

export function clubSeries(r: StudyResult) {
  const stages = r.request.stages,
    t = stages.at(-1);
  if (
    !t ||
    t.name !== r.view ||
    (t.kind !== "games" && t.kind !== "summary") ||
    stages.length < 3 ||
    !t.by?.length ||
    t.rank?.percentile ||
    t.rank?.weight
  )
    return;
  const basis = entries(stages, t);
  if (!basis) return;
  const { grain, axis, input } = basis;
  const columns = new Map<string, ClubColumn>();
  const prefix =
    axis === "opponent"
      ? "Opponent "
      : basis.role === "Bench"
        ? "Bench "
        : basis.role
          ? "Starter "
          : "";
  if (t.kind === "games") {
    if (
      grain.kind !== "summary" ||
      !t.by.includes("team") ||
      !(
        sameKeys(t.measures, ["games"]) ||
        sameKeys(t.measures, ["wins", "losses", "win_pct"])
      )
    )
      return;
    for (const condition of grain.having ?? []) {
      const c = box(basis.box, input(condition.column));
      if (
        !c ||
        typeof condition.value !== "number" ||
        !Number.isFinite(condition.value)
      )
        return;
      columns.set(condition.column, {
        key: condition.column,
        metric: c.metric,
        unit: c.unit,
        label: prefix + boxUnit(c.unit),
        basis: "total",
      });
    }
    return {
      ...basis,
      stage: t,
      columns,
      games: "games",
      outputs: t.measures,
      tests: grain.having,
    };
  }
  if (t.count_empty) return;
  const games = t.metrics.filter(
    (m) => m.op === "count" && !m.column && !m.weight,
  );
  if (games.length !== 1 || r.columns[games[0].id]?.unit !== "rows") return;
  const perFixture = t.by.includes("game");
  for (const m of t.metrics) {
    if (m === games[0]) continue;
    const col = r.columns[m.id],
      c = m.column && box(basis.box, input(m.column));
    if (
      !c ||
      !col ||
      col.unit !== c.unit ||
      col.denominator ||
      m.weight ||
      !["min", "max", "sum", "mean"].includes(m.op)
    )
      return;
    const average = m.op === "mean" && !perFixture;
    const extreme =
      m.op === "min" ? "low" : m.op === "max" ? "high" : undefined;
    const unit = average
      ? (perGameLabels[c.metric] ?? boxUnit(c.unit) + "/G")
      : boxUnit(c.unit);
    const qualifier =
      average || perFixture
        ? ""
        : extreme
          ? extreme === "high"
            ? "High "
            : "Low "
          : "Total ";
    columns.set(m.id, {
      key: m.id,
      metric: c.metric,
      label:
        (qualifier === "Total "
          ? qualifier + prefix.toLowerCase()
          : prefix + qualifier) + unit,
      unit,
      basis: average ? "average" : extreme ? "value" : "total",
      extreme,
    });
  }
  const used = new Set<string>();
  for (const f of t.compute ?? []) {
    if (f.op !== "ratio" || f.args?.length !== 2) return;
    const [made, attempts] = f.args;
    if (
      typeof made !== "string" ||
      typeof attempts !== "string" ||
      made === attempts
    )
      return;
    const a = columns.get(made),
      b = columns.get(attempts),
      col = r.columns[f.id];
    if (
      !a ||
      !b ||
      !col ||
      col.denominator !== attempts ||
      !t.metrics
        .filter((m) => m.id === made || m.id === attempts)
        .every((m) => m.op === "sum") ||
      col.unit !== r.columns[made].unit + "/" + r.columns[attempts].unit
    )
      return;
    const rate = ["fg_pct", "fg3_pct", "ft_pct"]
      .map((k) => catalog[k as ColumnId])
      .find((c) => sameFields(c.inputs, [a.metric, b.metric]));
    if (!rate) return;
    columns.set(f.id, {
      key: f.id,
      metric: rate.metric,
      label: prefix + rate.label,
      unit: "fraction",
      basis: "fraction",
      made,
      attempts,
    });
    used.add(made);
    used.add(attempts);
  }
  const outputs = [...columns.keys()].filter((k) => !used.has(k));
  if (!outputs.length || (t.rank && !outputs.includes(t.rank.column))) return;
  if (t.rank)
    outputs.sort(
      (a, b) => Number(b === t.rank!.column) - Number(a === t.rank!.column),
    );
  return {
    ...basis,
    stage: t,
    columns,
    games: games[0].id,
    outputs,
    tests: undefined,
  };
}
export type ClubSeries = NonNullable<ReturnType<typeof clubSeries>>;

export function seriesReading(r: StudyResult, c: ClubColumn) {
  const { key, basis, made, attempts } = c;
  const labels = peerLabels(
    basis === "fraction" || basis === "average"
      ? r.rows.filter((x) => x.rank == null || x.rank <= 10)
      : [],
    (x) => (typeof x.values[key] === "number" ? x.values[key] : undefined),
    basis === "fraction",
  );
  return (row: StudyRow) => {
    const v = row.values[key];
    const data = (k: string) =>
      typeof row.values[k] === "number" ? row.values[k] : null;
    const inputs: [number | null, number | null] | undefined =
      made && attempts ? [data(made), data(attempts)] : undefined;
    const empty = inputs?.[0] === 0 && inputs[1] === 0 && v === null;
    if (
      [key, made, attempts].some(
        (k) =>
          k &&
          (row.missing.includes(k) ||
            row.evidence.uncertain_measures.includes(k) ||
            row.evidence.value_ranges[k]),
      ) ||
      (!empty &&
        (typeof v !== "number" ||
          !Number.isFinite(v) ||
          (v < 0 && c.metric !== "plus_minus") ||
          (inputs
            ? !verifiedShots(inputs, v)
            : basis !== "average" &&
              c.metric !== "minutes" &&
              !Number.isSafeInteger(v))))
    )
      return;
    return {
      text:
        typeof v === "number"
          ? (labels?.(row, v) ?? scaleValue(v, c.extreme ? "total" : basis))
          : "No attempts",
      inputs,
    };
  };
}
