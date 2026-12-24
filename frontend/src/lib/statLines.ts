import catalog from "../api/statLines.json";
import {
  dimensions,
  type ColumnId,
  type GameRequest,
  type Dimension,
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
