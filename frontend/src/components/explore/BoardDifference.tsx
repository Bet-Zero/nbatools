import type { GameResult, ResultRow } from "../../api/search";
import {
  gap,
  cardValue,
  name,
  explainRounding,
  type Column,
} from "./boardColumns";
import { surname } from "./split";

function shortNames(rows: ResultRow[]) {
  const names = rows.map(name);
  const short = rows.map((row, i) =>
    row.player_id ? surname(names[i]) || names[i] : names[i],
  );
  return new Set(short).size === rows.length ? short : names;
}

const nouns: Record<string, string> = {
  pts: "points",
  ast: "assists",
  reb: "rebounds",
  minutes: "minutes",
  blk: "blocks",
  stl: "steals",
  tov: "turnovers",
  fg3m: "threes",
  fgm: "field goals",
  ftm: "free throws",
};

/** Read the signed difference in the engine's operand order. A label
 * rounded to the same number on both sides isn't evidence of a tie. */
export function BoardDifference({
  result,
  columns,
  rows,
}: {
  result: GameResult;
  columns: Column[];
  rows: ResultRow[];
}) {
  const { request: q, comparison } = result;
  const [col] = columns;
  const names = shortNames(rows);
  const label = col.title === "W–L" ? "win percentage" : col.title;
  if (rows.length > 2 && columns.length === 1) {
    const values = rows.map(col.get);
    if (!values.every((v): v is number => v != null && Number.isFinite(v)))
      return null;
    const high = Math.max(...values);
    const leaders = names.filter((_, i) => values[i] === high);
    const leader = rows[values.indexOf(high)];
    if (leaders.length === rows.length)
      return (
        <p className="matchSummary">
          All {rows.length} tied in {label}.
        </p>
      );
    const winners = new Intl.ListFormat("en").format(leaders);
    if (
      col.key.startsWith("avg_") ||
      (!q.analysis && q.calculation === "average")
    )
      return (
        <p className="matchSummary">
          {winners} {leaders.length === 1 ? "led" : "tied for the lead in"} this
          group with{" "}
          <b>
            {cardValue(leader, col)} {label}
          </b>
          .
        </p>
      );
    return (
      <p className="matchSummary">
        {winners} {leaders.length === 1 ? "had" : "shared"} the highest {label}
        {col.title !== "W–L" && (
          <>
            {" "}
            at <b>{cardValue(leader, col)}</b>
          </>
        )}
        .
      </p>
    );
  }
  if (!comparison || rows.length !== 2) return null;
  const delta = comparison.differences[col.key];
  if (columns.length === 1) {
    if (rows.some((row) => !Number.isFinite(col.get(row)))) return null;
    if (delta == null || !Number.isFinite(delta))
      return (
        <p className="matchSummary">
          There’s no verified difference in {label} for {names.join(" and ")}.
        </p>
      );
  }
  if (columns.length === 1 && delta != null && Number.isFinite(delta)) {
    const [higher, lower] = delta >= 0 ? names : names.slice().reverse();
    const first = (q.subject === "team" ? "The " : "") + higher;
    const second = (q.subject === "team" ? "the " : "") + lower;
    if (!delta)
      return (
        <p className="matchSummary">
          {first} and {second} tied in <b>{label}</b>.
        </p>
      );
    if (q.subject === "team" && !q.analysis && q.calculation === "record") {
      const [a, b] = rows.map(({ sample }) => sample);
      if (
        a.performances === b.performances &&
        a.wins != null &&
        b.wins != null &&
        Math.sign(a.wins - b.wins) === Math.sign(delta)
      ) {
        const margin = Math.abs(a.wins - b.wins);
        return (
          <p className="matchSummary">
            {first} won{" "}
            <b>
              {margin} more {margin === 1 ? "game" : "games"}
            </b>{" "}
            than {second}.
          </p>
        );
      }
    }
    const magnitude = gap(col, Math.abs(delta))
      .replace(/^\+/, "")
      .replace(/^</, "less than ")
      .replace(/ pp$/, "");
    const method = q.analysis
      ? col.key.startsWith("avg_")
        ? "average"
        : col.key.startsWith("total_")
          ? "total"
          : ""
      : q.calculation;
    const noun =
      Number(magnitude) === 1
        ? nouns[col.metric]?.replace(/s$/, "")
        : nouns[col.metric];
    const description =
      col.fraction || col.percent ? (
        <>
          {first} led {second} in {label} by{" "}
          <b>
            {magnitude} percentage{" "}
            {Number(magnitude) === 1 ? "point" : "points"}
          </b>
          .
        </>
      ) : noun && (method === "average" || method === "total") ? (
        <>
          {first} {method === "average" ? "averaged" : "recorded"}{" "}
          <b>
            {magnitude} more {noun}
            {method === "average" ? " per game" : ""}
          </b>{" "}
          than {second}
          {explainRounding(rows, col, delta)
            ? ", using unrounded averages"
            : ""}
          .
        </>
      ) : (
        <>
          {first} had the higher {label} by <b>{magnitude}</b> over {second}.
        </>
      );
    return <p className="matchSummary">{description}</p>;
  }
  return (
    <div className="differences byStat">
      {columns.map((c) => {
        const delta = comparison.differences[c.key];
        const unit = c.title === "W–L" ? "Win %" : c.title;
        const leader = delta != null ? names[delta < 0 ? 1 : 0] : null;
        const amount =
          delta != null
            ? gap(c, Math.abs(delta))
                .replace(/^\+/, "")
                .replace(/^</, "less than ")
                .replace(/ pp$/, " percentage points")
            : "";
        return (
          <div key={c.key}>
            <span>{unit}</span>
            <b>
              {delta == null
                ? "Unavailable"
                : !delta
                  ? "Tie"
                  : leader + " by " + amount}
            </b>
          </div>
        );
      })}
    </div>
  );
}
