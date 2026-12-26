import catalog from "../api/statLines.json";
import {
  dimensions,
  type ColumnId,
  type GameRequest,
  type Dimension,
  type Floor,
  type StatLine,
} from "../api/search";

export const floorLabels = {
  games: "games",
  fga: "field goal attempts",
  fg3a: "three-point attempts",
  fta: "free throw attempts",
};
export const comparisons = {
  ge: "≥",
  gt: ">",
  le: "≤",
  lt: "<",
  eq: "=",
  ne: "≠",
};

export function primary(key: ColumnId) {
  const { metric, calculation } = catalog[key];
  return { metric, calculation } as Pick<GameRequest, "metric" | "calculation">;
}

export const measureKeys = (Object.keys(catalog) as ColumnId[]).filter((key) =>
  ["average", "total", "rate"].includes(catalog[key].calculation),
);
export function keyFor(metric: string, calculation: string) {
  return measureKeys.find(
    (k) =>
      catalog[k].metric === metric && catalog[k].calculation === calculation,
  );
}

export function attemptField(
  metric: string,
): Exclude<Floor["stat"], "games"> | undefined {
  if (metric === "fg3_pct") return "fg3a";
  if (metric === "ft_pct") return "fta";
  if (["fg_pct", "efg_pct", "fta_rate"].includes(metric)) return "fga";
}

/** Carry the same qualifying population and cutoff when a single answer becomes a line. */
export function withMeasures(
  q: GameRequest,
  measures: ColumnId[],
  showGameFloor = false,
): GameRequest {
  if (q.analysis) {
    const rank = q.analysis.rank_by;
    const index = rank ? q.analysis.measures.indexOf(rank) : -1;
    return {
      ...q,
      ...primary(measures[0]),
      analysis: {
        ...q.analysis,
        measures,
        ...(rank && !measures.includes(rank) && { rank_by: measures[index] }),
      },
    };
  }
  const group = q.group_by;
  // The engine qualifies the subject before ordinary splits, per season
  // only when season is a group. Venue, outcome, etc. must not narrow it.
  const by: Dimension[] = [q.subject ?? "player"];
  if (group === "season" || (Array.isArray(group) && group.includes("season")))
    by.push("season");
  const minimums: Floor[] = [];
  if (showGameFloor || q.minimum > 1)
    minimums.push({ stat: "games", minimum: q.minimum, by });
  const stat = attemptField(q.metric);
  if (q.min_attempts && stat)
    minimums.push({ stat, minimum: q.min_attempts, by });
  const throughRank = q.include_ties && q.limit;
  return {
    ...q,
    ...primary(measures[0]),
    minimum: 1,
    ...(q.min_attempts && { min_attempts: null }),
    ...(throughRank && { limit: null, include_ties: null }),
    analysis: {
      version: "1",
      within: [],
      minimums,
      having: [],
      measures,
      ...(q.rank && { rank_by: measures[0] }),
      ...(throughRank && { top: throughRank }),
    },
  };
}

export function sampleKeyAllowed(
  key: Dimension,
  team: boolean,
  playoffs: boolean,
) {
  return (
    key !== "lineup" &&
    (!team || !["player", "role", "position"].includes(key)) &&
    (playoffs || !["round", "series"].includes(key))
  );
}

export function cutoffLimits(key: ColumnId) {
  const spec = catalog[key];
  return {
    min: spec.metric === "plus_minus" ? -100000 : 0,
    max:
      "maximum_fraction" in spec ? (spec.maximum_fraction ?? 100000) : 100000,
  };
}

export function describeLine(line: StatLine, includeMeasures = true) {
  return [
    includeMeasures && line.measures.map((k) => catalog[k].label).join(", "),
    ...line.minimums.map(
      (m) =>
        "Minimum " +
        m.minimum +
        " " +
        floorLabels[m.stat] +
        " per " +
        m.by.map((k) => dimensions[k].toLowerCase()).join(" per "),
    ),
    line.having.length > 0 &&
      "After grouping · " +
        line.having
          .map(
            (t) =>
              catalog[t.column].label +
              " " +
              comparisons[t.op] +
              " " +
              t.value +
              (catalog[t.column].unit === "fraction" ? " (fraction)" : ""),
          )
          .join(" and "),
    line.rank_by &&
      "Rank by " +
        catalog[line.rank_by].label +
        (line.within.length
          ? " within each " +
            line.within.map((k) => dimensions[k].toLowerCase()).join(" and ")
          : " overall"),
    line.top && "Through rank " + line.top + " including ties",
  ]
    .filter(Boolean)
    .join(" · ");
}
