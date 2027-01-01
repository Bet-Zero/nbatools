import { gameFieldSpec } from "./studyGameField";
import type { ColumnId } from "../api/search";
import type { Aggregate, GameStage, StudyResult, StudyRow } from "../api/study";
import { perGameLabels } from "../api/metricTerms";
import catalog from "../api/statLines.json";
import { sampleKeys } from "./search";

const columns = {
  player: "Players",
  team: "Teams",
  month: "Months",
  season: "Seasons",
  game: "Games",
  opponent: "Opponents",
  outcome: "Results",
  venue: "Venues",
  role: "Roles",
};
type Grain = keyof typeof columns;
function grain(key: string): key is Grain {
  return Object.hasOwn(columns, key);
}

export function grainPlural(key: string) {
  return grain(key) ? columns[key] : undefined;
}
const aggregateNames = {
  mean: "Mean",
  median: "Median",
  sd: "Standard deviation",
  min: "Lowest",
  max: "Highest",
  sum: "Sum",
};
export function aggregateName(
  op: keyof typeof aggregateNames,
  weight?: string,
) {
  return op === "mean" && weight ? "Weighted" : aggregateNames[op];
}

export function summaryStat(s: GameStage, key: string) {
  if (key === "games") return "Games";
  if (!s.measures.includes(key)) return;
  const stat = catalog[key as ColumnId];
  if (!stat) return gameFieldSpec(s, key)?.label;
  return stat.calculation === "average"
    ? (perGameLabels[stat.metric] ?? stat.label)
    : stat.label;
}

// A summary count measures the key removed by the reduction. It is not
// necessarily a game count, or even a count of distinct players.
export function summaryTerms(
  r: StudyResult,
  view = r.view,
  owners: string[] = [],
) {
  const stages = r.request.stages;
  const t = stages.find((x) => x.name === view);
  if (t?.kind !== "summary") return;
  const s = stages.find((x) => x.name === t.source);
  const columnAt = (id: string) => r.columns[[...owners, id].join(".")];
  if (
    (view === r.view && stages.length !== 2) ||
    s?.kind !== "games" ||
    t.by?.length !== 1 ||
    s.rank ||
    s.period ||
    s.shots ||
    s.window ||
    s.grid ||
    s.boundary ||
    s.member ||
    s.opposed ||
    s.bands?.length ||
    s.subtotals?.length ||
    s.compute?.length ||
    (s.basis && s.basis !== "game")
  )
    return;
  const by = sampleKeys(s);
  const rest = by.filter((k) => !t.by.some((d) => d === k));
  const over = rest[0];
  if (
    rest.length !== 1 ||
    by.length !== t.by.length + 1 ||
    new Set([...t.by, over]).size !== by.length ||
    !grain(over) ||
    !t.by.every(grain)
  )
    return;
  const subject = s.subject ?? "player";
  if (
    over === "game" &&
    !t.by.includes(subject) &&
    (subject === "player" ? s.player_ids : s.team_ids)?.length !== 1
  )
    return;
  const timed =
    over === "month" ? "monthly" : over === "season" ? "season" : undefined;
  const metric = (m: Aggregate) => {
    const { id, op, column, weight } = m;
    const col = columnAt(id);
    if (!col || (col.denominator ?? null) !== (weight ?? null)) return;
    if (op === "count" || op === "distinct") {
      if (
        weight ||
        (op === "count"
          ? column != null || col.unit !== "rows"
          : column !== over || col.unit !== over + "s")
      )
        return;
      return { label: columns[over], source: m };
    }
    if (!column) return;
    const stat = catalog[column as ColumnId] as
      | (typeof catalog)[ColumnId]
      | undefined;
    const extra = !stat ? gameFieldSpec(s, column) : undefined;
    const basis = stat?.calculation ?? extra?.basis;
    const input = summaryStat(s, column);
    if (
      !input ||
      col.unit !== (column === "games" ? "games" : (stat?.unit ?? extra?.unit))
    )
      return;
    const weightLabel = weight && summaryStat(s, weight);
    if (weight && (!weightLabel || op !== "mean")) return;
    const term = aggregateName(op, weight);
    const statName = basis === "total" ? input.replace(/^Total /, "") : input;
    const total =
      op === "sum" && ["wins", "losses", "total"].includes(basis ?? "");
    const extreme = op === "max" || op === "min";
    const label =
      extreme && (timed || over === "game") && basis === "total"
        ? (op === "max" ? "Most " : "Fewest ") + statName + " in a " + over
        : total
          ? input
          : term +
            " " +
            (timed ? timed + " " : "") +
            (over === "player" && op !== "sum" && op !== "mean"
              ? "player "
              : "") +
            statName;
    return {
      label,
      source: m,
      stat,
      method:
        weightLabel &&
        (over === "player" && weight === "games"
          ? input + " weighted by player appearances"
          : input +
            " weighted by " +
            weightLabel.toLowerCase().replace(/^total /, "")),
    };
  };
  const fields = new Map(t.metrics.map((m) => [m.id, metric(m)]));
  const count = t.metrics.find((m) => m.op === "count")?.id;
  const sum = (k: string) =>
    t.metrics.find((m) => m.column === k && m.op === "sum")?.id;
  const win = sum("wins"),
    loss = sum("losses");
  const f = t.compute?.[0],
    col = f && columnAt(f.id);
  // Only the sum of wins divided by the count of individual games
  // represents a win percentage. A general ratio retains its own unit.
  const record =
    !owners.length &&
    view === r.view &&
    over === "game" &&
    count &&
    win &&
    loss &&
    f &&
    t.compute?.length === 1 &&
    f.op === "ratio" &&
    f.args?.length === 2 &&
    f.args[0] === win &&
    f.args[1] === count &&
    col?.unit === "W/rows" &&
    col.denominator === count &&
    [win, loss, count].every((k) => fields.get(k))
      ? {
          key: f.id,
          win,
          loss,
          count,
          verified(x: StudyRow) {
            const w = x.values[win],
              l = x.values[loss],
              n = x.values[count],
              p = x.values[f.id];
            return (
              [win, loss, count, f.id].every(
                (k) =>
                  !x.missing?.includes(k) &&
                  !x.evidence.uncertain_measures.includes(k) &&
                  !x.evidence.value_ranges[k],
              ) &&
              typeof w === "number" &&
              Number.isSafeInteger(w) &&
              w >= 0 &&
              typeof l === "number" &&
              Number.isSafeInteger(l) &&
              l >= 0 &&
              n === w + l &&
              n > 0 &&
              typeof p === "number" &&
              Math.abs(p - w / n) <= 1e-12
            );
          },
        }
      : undefined;
  const field = (key: string) => fields.get(key);
  const caption = (key: string) =>
    key === record?.key ? "Win %" : field(key)?.label;
  return {
    source: s,
    stage: t,
    over,
    field,
    caption,
    record,
    count,
    axis: t.by[0],
  };
}
