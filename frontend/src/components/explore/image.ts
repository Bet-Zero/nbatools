import type { CellArt } from "../../lib/exportArtwork";
/** A standalone panel keeps the identity, sample and ranking basis in view. */
export type ImageColumn = {
  name: string;
  fixed?: boolean;
  /** Align the subject or sample caption independently of its display name. */
  identity?: boolean;
  /** Reserve room for compact sample names such as "Full-game losses". */
  fitLabel?: boolean;
  featured?: boolean;
  rankBy?: boolean;
  metric?: string;
  date?: boolean;
  endpoint?: "first_date" | "last_date";
  sideCredit?: boolean;
  paired?: boolean;
  /** Directional result for this column, kept beside either selected side. */
  summary?: string;
};
export type Grid = {
  /** Two visible samples can be the operands of a single source record. */
  comparison?: boolean;
  columns: ImageColumn[];
  art?: CellArt[];
  rows: string[][];
};
export type ImageScope = "Card" | "Table" | "Both";

// Explain missing box inputs only when the chosen rows and columns
// actually contain one. The original file still carries the source data.
export function evidenceKey(columns: ImageColumn[], rows: string[][]) {
  return columns.some(
    (c, i) => c.sideCredit && rows.some((row) => row[i] === "—"),
  )
    ? "A dash marks a team or opponent stat unavailable in the log."
    : "";
}

function chunk<T>(list: T[], size: number) {
  return Array.from({ length: Math.ceil(list.length / size) }, (_, i) =>
    list.slice(i * size, i * size + size),
  );
}
// Keep adjacent makes, attempts and accuracy together without overriding
// the order chosen by the user. Never split a trio to fill one spare cell.
function columnGroups(columns: ImageColumn[], limit: number) {
  const family = (c: ImageColumn) =>
    c.metric?.match(/^(fg3?|ft)(m|a|_pct)$/)?.[1];
  const groups: ImageColumn[][] = [[]];
  for (let i = 0; i < columns.length; ) {
    const key = family(columns[i]);
    let end = i + 1;
    while (
      key &&
      end < columns.length &&
      end - i < limit &&
      family(columns[end]) === key
    )
      end++;
    if (groups.at(-1)!.length + end - i > limit) groups.push([]);
    groups.at(-1)!.push(...columns.slice(i, end));
    i = end;
  }
  return groups;
}
// Pair the two selected dates of one sample when a single date would
// otherwise need its own panel. Column selection and data stay intact.
function pairDates(grid: Grid) {
  const { columns, rows } = grid;
  if (
    rows.length !== 1 ||
    columns.filter((c) => !c.fixed && !c.rankBy).length !== 5
  )
    return grid;
  const first = columns.findIndex((c) => c.endpoint === "first_date");
  const last = columns.findIndex((c) => c.endpoint === "last_date");
  if (first < 0 || last < 0) return grid;
  const condensed = columns.slice(),
    cells = rows[0].slice();
  condensed[first] = { name: "First / last game", date: true };
  cells[first] += "\n" + cells[last];
  condensed.splice(last, 1);
  cells.splice(last, 1);
  return { ...grid, columns: condensed, rows: [cells] };
}
export function panels(input: Grid, scope: ImageScope) {
  if (scope === "Card") return [{ columns: [], rows: [] }];
  const grid = pairDates(input);
  const fixed = grid.columns.filter((c) => c.fixed || c.rankBy);
  const groups = columnGroups(
    grid.columns.filter((c) => !fixed.includes(c)),
    fixed.some((c) => c.rankBy && !c.fixed) ? 3 : 4,
  );
  return chunk(grid.rows, 16).flatMap((rows, page) =>
    groups.map((group) => {
      const columns = [...fixed, ...group];
      const positions = columns.map((c) => grid.columns.indexOf(c));
      return {
        columns,
        ...(grid.art && {
          art: grid.art.slice(page * 16, page * 16 + rows.length),
        }),
        rows: rows.map((row) => positions.map((i) => row[i])),
      };
    }),
  );
}

export function panelSize(grid: Grid) {
  // A plain number fits a narrow rank cell. A rank range, possible tie or
  // uncertain sample needs space for whole words, even in a seven-column table.
  const widths: Record<string, number> = {
    GP: 48,
    "Confirmed GP": 98,
    Player: 142,
    Team: 122,
    Group: 120,
    Month: 116,
    Season: 200,
    Streak: 202,
    Window: 202,
    Sample: 66,
    League: 110,
    Appearances: 112,
    "Team games": 104,
    Split: 128,
    // Reserve the full ISO date and cell padding on every game-log panel.
    Date: 114,
    Opponent: 80,
    Matchup: 116,
    Result: 92,
    Final: 96,
    Game: 110,
    Step: 78,
    Record: 106,
  };
  const cells = grid.columns.map((c, i) => {
    if (c.paired) return 194;
    if (c.date) return widths.Date;
    if (c.rankBy && grid.rows.some((r) => r[i]?.includes("\n"))) return 114;
    // A fixed group or identity header needs the same word allowance as
    // a statistic. Let compact labels share any spare width. Long custom
    // labels still wrap inside the panel.
    const longest = Math.max(
      ...[c.name, c.summary ?? ""]
        .join(" ")
        .split(/\s+/)
        .map((w) => w.length),
    );
    const word = Math.min(144, 20 + 8 * longest);
    // Ranges in an otherwise compact numeric column need room for
    // whole bounds and qualifiers. Only budget for the selected panel.
    const words = grid.rows.flatMap((r) => (r[i] ?? "").split(/\s+/));
    const bound = Math.max(
      0,
      ...words.filter((v) => /\d%?–[−-]?\d/.test(v)).map((v) => v.length),
    );
    const rangeWidth = bound ? Math.min(196, 16 + 9 * bound) : 0;
    const longestValue = Math.max(0, ...words.map((v) => v.length));
    const contentWidth =
      longestValue >= 10 ? Math.min(144, 20 + 8 * longestValue) : 0;
    if (!c.fixed)
      // Setting a width for a short bound also removes the browser's
      // automatic allowance for an adjacent qualifier and the heading.
      return Math.max(
        rangeWidth,
        contentWidth,
        bound
          ? Math.max(68, word, Math.min(144, 24 + 9 * longestValue))
          : longest >= 10
            ? word
            : 0,
      );
    if (c.name === "#") {
      // Keep both ends of a provisional position on one line. The browser
      // otherwise breaks at the dash and leaves the upper bound on its own.
      const range = Math.max(
        0,
        ...grid.rows.map((r) => (/\d–\d/.test(r[i]) ? r[i].length : 0)),
      );
      if (range) return Math.max(86, 16 + 8 * range);
      return grid.rows.some((r) => /[a-z]/i.test(r[i])) ? 86 : 46;
    }
    const label = c.fitLabel
      ? Math.min(
          154,
          20 + 8 * Math.max(0, ...grid.rows.map((r) => r[i].length)),
        )
      : 0;
    const qualifier = (widths[c.name] || 76) < 80 && longestValue >= 7 ? 86 : 0;
    return Math.max(
      widths[c.name] || 76,
      word,
      label,
      qualifier,
      rangeWidth,
      contentWidth,
    );
  });
  return {
    cells,
    width: Math.max(456, 36 + cells.reduce((sum, w) => sum + (w || 87), 0)),
  };
}
