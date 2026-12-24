import { it, expect } from "vitest";
import { copyCard } from "./snapshot";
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

it("exports both series and their difference without including private controls", () => {
  const card = document.createElement("article");
  card.innerHTML = `
    <div class="hero"><div class="barTrack"><span>33.5</span></div>
      <div class="barTrack"><span>23.3</span></div>
      <details>Private label</details><button>Private choice</button></div>
    <div class="differences">First minus second +10.2 PPG</div>
    <form>Private draft</form><footer>Season and coverage</footer>`;
  const exported = copyCard(card);
  expect(exported.querySelectorAll(".barTrack > span")).toHaveLength(2);
  expect(exported.textContent).toContain("First minus second +10.2 PPG");
  expect(exported.textContent).toContain("Season and coverage");
  expect(exported.textContent).not.toContain("Private");
  expect(card.querySelector("details")).not.toBeNull();
});
