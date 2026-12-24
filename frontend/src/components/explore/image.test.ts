import { it, expect } from "vitest";
import { panels } from "./image";
import { tabular } from "../../lib/resultExport";

it("paginates both dimensions while preserving original rank, sample and every selected cell exactly once", () => {
  const grid = {
    columns: [
      "Rank",
      "Person",
      "GP",
      "PPG",
      "RPG",
      "APG",
      "STL",
      "TOV",
      "BLK",
    ].map((name, i) => ({ name, fixed: i < 3 })),
    rows: Array.from({ length: 93 }, (_, i) =>
      Array.from({ length: 9 }, (_, j) => i + "." + j),
    ),
  };
  const group = panels(grid, "Both");
  expect(group).toHaveLength(12);
  expect(group.at(-1)!.rows.at(-1)).toEqual([
    "92.0",
    "92.1",
    "92.2",
    "92.7",
    "92.8",
  ]);
  expect(
    group.flatMap((g) => g.rows.flatMap((r) => r.slice(3))).sort(),
  ).toEqual(grid.rows.flatMap((r) => r.slice(3)).sort());
  expect(panels(grid, "Card")).toHaveLength(1);
});
it("keeps malicious multiline spreadsheet strings in one quoted cell", () => {
  const tsv = tabular(["Name"], [['   =cmd\t"\n+value']]);
  expect(tsv.split("\r\n")).toHaveLength(2);
  expect(tsv).toContain('"\'   =cmd "" +value"');
});

it("keeps signed numeric data usable while neutralizing spreadsheet formulas", () => {
  expect(
    tabular(["Value"], [["-0.566"], ["-2%"], ["-2+8"]])
      .split("\r\n")
      .slice(1),
  ).toEqual(["-0.566", "-2%", '"\'-2+8"']);
});
