import { it, expect } from "vitest";
import { copyCard, remainingContext } from "./snapshot";
import { panelSize, panels } from "./image";
import { tabular } from "../../lib/resultExport";

it("does not duplicate a protected date or sample on the graphic and keeps unmatched caveats", () => {
  const details = ["Data through Jun 1, 2026", "8 wins", "Partial coverage"];
  expect(
    remainingContext("8\u00a0wins Data through Jun\u00a01,\u00a02026", details),
  ).toBe("Partial coverage");
  expect(remainingContext("", details)).toBe(details.join(" · "));
});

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

it("carries rank evidence across column panels and allows for long status labels", () => {
  const grid = {
    columns: [
      { name: "#", fixed: true },
      { name: "Group", fixed: true },
      { name: "Sample", fixed: true },
      { name: "FG%", rankBy: true },
      { name: "PPG" },
      { name: "RPG" },
      { name: "APG" },
      { name: "+/−" },
    ],
    rows: [
      [
        "Possible 10–18",
        "Player",
        "25 verified",
        "53.06–54%",
        "3.1",
        "1.2",
        "0.2",
        "-0.6",
      ],
    ],
  };
  const [first, second] = panels(grid, "Table");
  expect(first.columns).toHaveLength(7);
  expect(second.rows[0]).toEqual([...grid.rows[0].slice(0, 4), "-0.6"]);
  const size = panelSize(first);
  expect(size.cells[0]).toBeGreaterThanOrEqual(120);
  expect(
    panelSize({ ...first, rows: [["Bounds 1–62"]] }).cells[0],
  ).toBeGreaterThanOrEqual(104);
  expect(size.width).toBeGreaterThan(600);
  expect(panelSize({ ...first, rows: [["12="]] }).cells[0]).toBeLessThan(60);
});

it("reserves room for full game dates even on the last partial panel", () => {
  const grid = {
    columns: [{ name: "Date", fixed: true }, { name: "PTS" }],
    rows: Array.from({ length: 17 }, () => ["2025-11-30", "38"]),
  };
  const pages = panels(grid, "Both");
  expect(pages.map((page) => page.rows.length)).toEqual([16, 1]);
  for (const page of pages)
    expect(panelSize(page).cells[0]).toBeGreaterThanOrEqual(110);
});

it("keeps supporting dates and shot volume readable on a shared period leaderboard", () => {
  expect(
    panelSize({
      columns: [{ name: "Final", fixed: true }],
      rows: [["W 112–103"]],
    }).cells[0],
  ).toBeGreaterThanOrEqual(92);
  const layout = panelSize({
    columns: [
      { name: "GP", fixed: true },
      { name: "eFG%", rankBy: true },
      { name: "Last Date", date: true },
    ],
    rows: [["9", "74.42%\n32 weighted makes · 43 FGA", "2025-11-04"]],
  });
  expect(layout.cells[1]).toBeGreaterThanOrEqual(110);
  expect(layout.cells[2]).toBeGreaterThanOrEqual(110);
});

it("starts a new panel for a shooting family that would otherwise be split", () => {
  const metrics = [
    "pts",
    "reb",
    "ast",
    "fgm",
    "fga",
    "fg_pct",
    "fg3m",
    "fg3a",
    "fg3_pct",
  ];
  const grid = {
    columns: metrics.map((metric) => ({ name: metric, metric })),
    rows: [metrics],
  };
  expect(panels(grid, "Both").map((p) => p.rows[0])).toEqual([
    ["pts", "reb", "ast"],
    ["fgm", "fga", "fg_pct"],
    ["fg3m", "fg3a", "fg3_pct"],
  ]);
});

it("keeps thumbnail identity with its row across horizontal and vertical panels", () => {
  const art = Array.from({ length: 17 }, (_, i) => ({
    kind: "thumbnail" as const,
    column: "Player",
    person: i + 1,
  }));
  const grid = {
    columns: [
      { name: "Player", fixed: true },
      ...["a", "b", "c", "d", "e"].map((name) => ({ name })),
    ],
    rows: art.map((x) => [String(x.person), "1", "2", "3", "4", "5"]),
    art,
  };
  const pages = panels(grid, "Both");
  expect(pages).toHaveLength(4);
  for (const page of pages) {
    expect(
      ("art" in page ? page.art : [])?.map((x) => String(x.person)),
    ).toEqual(page.rows.map((row) => row[0]));
  }
});

it("allows whole words in long measure headers while bounding custom names", () => {
  const grid = {
    columns: ["PPG", "Appearances", "Total possessions", "Long".repeat(90)].map(
      (name) => ({ name }),
    ),
    rows: [],
  };
  const { cells } = panelSize(grid);
  expect(cells[0]).toBe(0);
  expect(cells[1]).toBeGreaterThanOrEqual(106);
  expect(cells[2]).toEqual(cells[1]);
  expect(cells[3]).toBeLessThanOrEqual(144);
});

it("substitutes an ordinary team badge only for restricted primary team marks", () => {
  const card = document.createElement("article");
  card.innerHTML = `<div class="hero">
    <div class="matchArt singleClub"><img class="clubMark" data-team="NYK" data-local-art="unavailable"></div>
    <div class="matchArt"><img class="clubMark" data-team="PHI" data-local-art="unavailable"></div>
    <div class="matchArt"><img class="clubMark" data-team="invalid" data-local-art="unavailable"></div>
    <img class="teamWatermark" data-team="NYK" data-local-art="unavailable">
    <h2><img class="clubMark" data-team="NYK" data-local-art="unavailable">Team results</h2>
  </div>`;
  const exported = copyCard(card);
  expect(
    [...exported.querySelectorAll(".crest")].map((n) => n.textContent),
  ).toEqual(["NYK", "PHI"]);
  expect(exported.querySelector("h2")).toHaveTextContent(/^Team results$/);
  expect(exported.querySelector("img")).toBeNull();
  expect(exported.innerHTML).not.toContain("unavailable");
  expect(card.querySelectorAll("img")).toHaveLength(5);
});

it("keeps the league sample and appearance heading intact in a phone graphic", () => {
  const { cells } = panelSize({
    columns: [
      { name: "League", fixed: true },
      { name: "Appearances", fixed: true },
      { name: "3P%", featured: true },
    ],
    rows: [["NBA players", "2000", "31.2%"]],
  });
  expect(cells[0]).toBeGreaterThanOrEqual(100);
  expect(cells[1]).toBeGreaterThanOrEqual(104);
});

it("keeps the season and competition together in a player-count graphic", () => {
  const { cells } = panelSize({
    columns: [
      { name: "Season", fixed: true },
      { name: "Players", featured: true },
    ],
    rows: [["2025–26 Regular Season", "17"]],
  });
  expect(cells[0]).toBeGreaterThanOrEqual(185);
});

it("fits fixed group labels as whole words even when other columns use automatic widths", () => {
  const { cells } = panelSize({
    columns: [
      "Competition",
      "Opponent",
      "Role",
      "Qualification",
      "Unusual".repeat(50),
    ].map((name) => ({ name, fixed: true })),
    rows: [],
  });
  expect(cells[0]).toBeGreaterThanOrEqual(105);
  expect(cells[1]).toBeGreaterThanOrEqual(82);
  expect(cells[2]).toBeLessThan(90);
  expect(cells[3]).toBeGreaterThanOrEqual(119);
  expect(cells[4]).toBeLessThanOrEqual(144);
});

it("sizes a statistic for its signed change as well as the short column heading", () => {
  const grid = {
    columns: [
      { name: "3P%", summary: "−0.8 percentage points" },
      { name: "AST", summary: "+3" },
    ],
    rows: [["45.6%", "3"]],
  };
  expect(panelSize(grid).cells[0]).toBeGreaterThanOrEqual(100);
});

it("reserves space for confirmed and possible games and adjacent percentage ranges", () => {
  const grid = {
    columns: [
      { name: "GP", fixed: true },
      { name: "FT%" },
      { name: "Sample", fixed: true },
    ],
    rows: [
      [
        "Possible 52–53",
        "Possible 32.82%–32.91% · 104–107/316–326",
        "65 verified",
      ],
    ],
  };
  const { cells } = panelSize(grid);
  expect(cells[0]).toBeGreaterThanOrEqual(80);
  expect(cells[1]).toBeGreaterThanOrEqual(126);
  expect(cells[2]).toBeGreaterThanOrEqual(80);
  expect(panelSize({ ...grid, rows: [["13", "35.3%", "8"]] }).cells[0]).toBe(
    48,
  );
});

it("fits withheld readings and game counts alongside possible intervals", () => {
  const { cells } = panelSize({
    columns: [
      { name: "GP", fixed: true },
      { name: "RPG", featured: true },
    ],
    rows: [
      ["Unresolved", "Unresolved"],
      ["47–56", "Possible 4.4–4.7"],
    ],
  });
  expect(Math.min(...cells)).toBeGreaterThanOrEqual(100);
});

it("allocates a full qualifier even when a short nonfixed range is the ranked measure", () => {
  const cells = panelSize({
    columns: [{ name: "Games", rankBy: true }, { name: "3PM" }],
    rows: [["Possible 82–83", "9–13"]],
  }).cells;
  expect(cells[0]).toBeGreaterThanOrEqual(84);
  expect(cells[1]).toBeGreaterThanOrEqual(64);
});

it("pastes a signed credit as a number and still quotes a formula", () => {
  expect(
    tabular(
      ["±/G"],
      [["+4.2"], ["−1.7"], ["+1,204"], ["−1,204"], ["+1+2"], ["−1.7 pp"]],
    ).split("\r\n"),
  ).toEqual(['"±/G"', "4.2", "-1.7", "1204", "-1204", '"\'+1+2"', '"−1.7 pp"']);
});
