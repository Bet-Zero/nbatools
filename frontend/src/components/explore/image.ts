import type { CellArt } from "../../lib/exportArtwork";
/** A standalone panel keeps the identity, sample and ranking basis in view. */
export type ImageColumn = {
  name: string;
  fixed?: boolean;
  featured?: boolean;
  rankBy?: boolean;
  metric?: string;
  date?: boolean;
  paired?: boolean;
};
export type Grid = {
  columns: ImageColumn[];
  art?: CellArt[];
  rows: string[][];
};
export type ImageScope = "Card" | "Table" | "Both";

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
export function panels(grid: Grid, scope: ImageScope) {
  if (scope === "Card") return [{ columns: [], rows: [] }];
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
    if (!c.fixed) {
      // Allow whole header words at the graphic's 14px type size. Keep a
      // bound for long custom names, which can still wrap inside a panel.
      const longest = Math.max(...c.name.split(/\s+/).map((w) => w.length));
      return longest >= 10 ? Math.min(144, 20 + 8 * longest) : 0;
    }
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
    return widths[c.name] || 76;
  });
  return {
    cells,
    width: Math.max(456, 36 + cells.reduce((sum, w) => sum + (w || 87), 0)),
  };
}
