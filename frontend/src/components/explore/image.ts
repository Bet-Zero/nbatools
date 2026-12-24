/** Make a self-contained image of the actual card and table at export width.
 * Only public answer elements are copied. No forms, links, menus or remote art.
 */
export type ImageColumn = { name: string; fixed?: boolean; featured?: boolean };
export type Grid = { columns: ImageColumn[]; rows: string[][] };
export type ImageScope = "Card" | "Table" | "Both";
function chunk<T>(list: T[], size: number) {
  return Array.from({ length: Math.ceil(list.length / size) }, (_, i) =>
    list.slice(i * size, i * size + size),
  );
}
export function panels(grid: Grid, scope: ImageScope) {
  if (scope === "Card") return [{ columns: [], rows: [] }];
  const fixed = grid.columns.filter((c) => c.fixed);
  const groups = chunk(
    grid.columns.filter((c) => !c.fixed),
    4,
  );
  if (!groups.length) groups.push([]);
  return chunk(grid.rows, 16).flatMap((rows) =>
    groups.map((group) => {
      const columns = [...fixed, ...group];
      const positions = columns.map((c) => grid.columns.indexOf(c));
      return { columns, rows: rows.map((row) => positions.map((i) => row[i])) };
    }),
  );
}
