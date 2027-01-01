import { answerFor } from "../components/explore/answer";
import {
  fileReadings,
  comparisonTable,
} from "../components/explore/answerTable";
import { orderedGroups } from "../lib/groupDisplay";
import { report } from "../lib/resultExport";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { games, answer, open } from "./singleFixture";

function paired(mode: "games" | "count") {
  const r = answer(mode);
  r.request.player_ids = [42, 88];
  r.request.group_by = "player";
  r.request.steps = [{ stat: "ast", min_value: 5 }];
  r.request.metric = "ast";
  r.group_count = 2;
  const sam = r.rows[0];
  sam.group = { player: 42 };
  const jo = games.slice(0, 3).map((g) => ({
    ...g,
    game_id: "X" + g.game_id,
    player_id: 88,
    player_name: "Jo Guard",
  }));
  r.rows = [
    {
      ...sam,
      group: { player: 88 },
      player_id: 88,
      player_name: "Jo Guard",
      sample: {
        ...sam.sample,
        performances: 3,
        games: 3,
        wins: 3,
        start_date: jo[2].game_date,
      },
      value: mode === "games" ? jo : 3,
      game_ids: jo.map((g) => g.game_id),
    },
    sam,
  ];
  return { r, jo };
}

it("opens a game list in request order, reuses each verified preview and restores a deliberate collapse", async () => {
  const { r, jo } = paired("games");
  const { ui, sent, logIds } = open(r);
  const first = await screen.findByRole(
    "button",
    { name: "View games for Sam Wing" },
    { timeout: 4500 },
  );
  // Let the answer region receive focus on search completion first.
  await new Promise(requestAnimationFrame);
  expect(ui.container.querySelector(".hero")).toHaveTextContent(/5\+ AST/i);
  expect(ui.container.querySelector(".gameCue")).toHaveTextContent(
    /5\+ AST.*Select a player for games/i,
  );
  expect(first).toHaveAttribute("aria-expanded", "true");
  expect(logIds()).toEqual(games.slice(0, 5).map((g) => g.game_id));
  fireEvent.click(first);
  expect(logIds()).toEqual([]);
  const next = screen.getByRole("button", { name: "View games for Jo Guard" });
  fireEvent.click(next);
  expect(logIds()).toEqual(jo.map((g) => g.game_id));
  fireEvent.click(first);
  expect(logIds()).toEqual(games.slice(0, 5).map((g) => g.game_id));
  expect(sent).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Hide games" }));
  await waitFor(() => expect(logIds()).toEqual([]));
  expect(first).toHaveFocus();
});
it("leaves counts collapsed without fetching game lists", async () => {
  const { r } = paired("count");
  const { sent, logIds } = open(r);
  const first = await screen.findByRole("button", {
    name: "View games for Sam Wing",
  });
  expect(first).toHaveAttribute("aria-expanded", "false");
  expect(logIds()).toEqual([]);
  expect(sent).toHaveLength(1);
});
it("does not expose a preview with another subject's credits", async () => {
  const { r } = paired("games");
  r.rows[1].value = (r.rows[1].value as typeof games).map((g) => ({
    ...g,
    player_id: 88,
  }));
  const { sent, logIds } = open(r);
  const first = await screen.findByRole("button", {
    name: "View games for Sam Wing",
  });
  expect(first).toHaveAttribute("aria-expanded", "false");
  expect(logIds()).toEqual([]);
  expect(sent).toHaveLength(1);
});

function shootingLogs() {
  const { r } = paired("games");
  r.request.metric = "fg_pct";
  for (const row of r.rows) {
    const n = row.sample.games!;
    const fgm = n === 3 ? 6 : 1;
    const fga = 10;
    row.sample = {
      ...row.sample,
      total: null,
      average: fgm / fga,
      numerator: fgm * n,
      denominator: fga * n,
      totals: { ...row.sample.totals, fgm: fgm * n, fga: fga * n },
    };
    row.value = (row.value as typeof games).map((g) => ({
      ...g,
      stats: { ...g.stats, fgm, fga },
    }));
  }
  return r;
}
it("carries a pair of pooled shooting logs through the card, sorted evidence and one-row export", async () => {
  const r = shootingLogs();
  const a = answerFor(r);
  expect(a.measures[0]).toMatchObject({
    label: "FG%",
    metric: "fg_pct",
    basis: "fraction",
  });
  expect(a.ordered.map((x) => x.values.primary.raw)).toEqual([0.1, 0.6]);
  const sorted = orderedGroups(
    r,
    { column: "sample_average", ascending: false, label: "FG%" },
    a.tableOrder,
  );
  const grid = comparisonTable(sorted, a)!.grid;
  expect(grid.columns.map((c) => c.name).slice(0, 3)).toEqual([
    "Player",
    "GP",
    "FG%",
  ]);
  expect(grid.rows[0].slice(0, 3)).toEqual([
    "Jo Guard",
    "3",
    expect.stringContaining("60.0%"),
  ]);
  const one = { ...r, rows: r.rows.slice(0, 1) };
  const csv = report(one, "csv", "One log", fileReadings(one, a));
  expect(csv).toContain('"60.0%"');
  expect(csv).not.toContain('"10.0%"');
  const { ui, sent, logIds } = open(r);
  await screen.findByRole("button", { name: "View games for Sam Wing" });
  const card = ui.container.querySelector(".answerCard");
  expect(card).toHaveTextContent(
    /Sam Wing.*6 (?:GP|games).*10\.0%.*Jo Guard.*3 (?:GP|games).*60\.0%/i,
  );
  expect(card).not.toHaveTextContent(/more games/i);
  expect(logIds()).toEqual(games.slice(0, 5).map((g) => g.game_id));
  const first = screen.getByRole("button", { name: "View games for Sam Wing" });
  const table = within(first.closest("table")!);
  const detail = () =>
    first.closest("tr")!.nextElementSibling!.querySelector(".sampleEvidence");
  expect(first).toHaveAttribute("aria-expanded", "true");
  expect(detail()).toHaveAttribute("id", first.getAttribute("aria-controls"));
  const sort = within(
    first.closest("table")!.querySelector("thead")!,
  ).getByRole("button", { name: "FG%" });
  fireEvent.click(sort);
  expect(table.getAllByRole("row")[1]).toHaveTextContent(/Jo Guard.*60\.0%/);
  expect(detail()).toHaveTextContent("Sam Wing");
  fireEvent.click(sort);
  expect(table.getAllByRole("row")[1]).toHaveTextContent(/Sam Wing.*10\.0%/);
  expect(logIds()).toEqual(games.slice(0, 5).map((g) => g.game_id));
  expect(sent).toHaveLength(1);
});
it("keeps counts of qualifying performances separate from pooled log summaries and declines conflicting inputs", () => {
  expect(answerFor(paired("games").r).measures[0].metric).toBe("games");
  const r = shootingLogs();
  r.rows[0].sample.numerator = 15;
  expect(answerFor(r).measures[0].metric).toBe("games");
});
it("keeps an undefined shooting rate beside a verified rate without inferring a gap", async () => {
  const r = shootingLogs();
  const x = r.rows[1];
  x.sample = {
    ...x.sample,
    numerator: 0,
    denominator: 0,
    average: null,
    totals: { ...x.sample.totals, fgm: 0, fga: 0 },
  };
  x.value = (x.value as typeof games).map((g) => ({
    ...g,
    stats: { ...g.stats, fgm: 0, fga: 0 },
  }));
  const a = answerFor(r);
  expect(a.measures[0].metric).toBe("fg_pct");
  expect(a.ordered[0].values.primary.noAttempts).toBe("No attempts");
  expect(a.gaps.size).toBe(0);
  const { ui } = open(r);
  await screen.findByRole("button", { name: "View games for Sam Wing" });
  const card = ui.container.querySelector(".answerCard");
  expect(card).toHaveTextContent(/Sam Wing.*No attempts.*Jo Guard.*60\.0%/i);
  expect(card).not.toHaveTextContent(/led|no verified difference/i);
});
it("uses verified pooled credits for a log comparison, including compound conditions", () => {
  const r = shootingLogs();
  r.request.steps = [
    {
      op: "or",
      conditions: [
        { stat: "ast", min_value: 5 },
        { stat: "reb", min_value: 10 },
      ],
    },
  ];
  const a = answerFor(r);
  expect(a.measures[0].metric).toBe("fg_pct");
  expect(a.gaps.get("primary")?.delta).toBe(-0.5);
});
it("keeps qualifying counts for generic points logs with other thresholds and for minutes without reliable clocks", () => {
  const { r } = paired("games");
  for (const metric of ["pts", "minutes"] as const) {
    r.request.metric = metric;
    if (metric === "minutes") r.request.steps = [];
    for (const row of r.rows) {
      const total = metric === "minutes" ? 0 : row.sample.performances * 20;
      row.sample = {
        ...row.sample,
        average: total / row.sample.performances,
        total,
        totals: { ...row.sample.totals, [metric]: total },
      };
    }
    expect(answerFor(r).measures[0].metric).toBe("games");
  }
});
it("keeps small differences in paired log averages visible across both rows", () => {
  const { r } = paired("games");
  r.request.steps = [];
  r.request.metric = "pts";
  for (const [i, row] of r.rows.entries()) {
    const total = 600 + i;
    row.sample = {
      ...row.sample,
      games: 30,
      performances: 30,
      average: total / 30,
      total,
      totals: { ...row.sample.totals, pts: total },
    };
  }
  const a = answerFor(r);
  expect(a.ordered[0].values.primary.text).not.toBe(
    a.ordered[1].values.primary.text,
  );
});

it.each([
  ["margin", -9, "Margin/G", "−1.5"],
  ["game_score", 27.1, "Avg Game Score", "4.5"],
  ["combined_pts", 1122, "Combined PTS/G", "187.0"],
  ["opp_pts", 672, "Opp PTS/G", "112.0"],
] as const)(
  "answers a named %s game list from the whole sample before evidence paging",
  (metric, total, label, display) => {
    const r = answer("games"),
      row = r.rows[0];
    r.request.metric = metric;
    row.sample = {
      ...row.sample,
      total,
      average: Math.round(total * 10) / 60,
      totals: { ...row.sample.totals, [metric]: total },
    };
    row.log_metric = metric;
    const a = answerFor(r);
    expect(a.measures.map((m) => m.metric)).toEqual([metric]);
    expect(a.measures[0].label).toEqual(label);
    expect(a.ordered[0].values.primary.text).toBe(display);
    if (metric === "combined_pts") {
      expect(a.single?.heading).toContain("Both teams combined");
      expect(a.single?.standalone).toContain("Both teams combined");
    }
    expect(report(r, "csv", "Named log", fileReadings(r, a))).toContain(label);
  },
);
it("uses the certified full-game usage percentages as percentages for both players and withholds conflicting operands", () => {
  const { r } = paired("games");
  r.request.metric = "usg_pct";
  r.request.steps = [];
  for (const [i, row] of r.rows.entries()) {
    row.log_metric = "usg_pct";
    row.sample = {
      ...row.sample,
      total: null,
      average: 25 + i,
      numerator: 500 + 20 * i,
      denominator: 2000,
    };
  }
  const a = answerFor(r);
  expect(a.measures[0]).toMatchObject({
    metric: "usg_pct",
    label: "Est. USG%",
    basis: "percent",
  });
  expect(a.ordered[0].values.primary.text).toBe("26.0%");
  expect(a.gaps.get("primary")?.delta).toBe(1);
  r.rows[1].sample.denominator = 0;
  expect(answerFor(r).gaps.get("primary")).toBeUndefined();
  r.rows[1].sample.denominator = 2000;
  delete r.rows[0].log_metric;
  const partial = answerFor(r);
  expect(partial.measures[0].metric).toBe("usg_pct");
  expect(partial.gaps.size).toBe(0);
  expect(partial.ordered.map((s) => s.values.primary.text)).toEqual([
    "26.0%",
    "Unavailable",
  ]);
});
it("presents a double-double game log as events per appearance with no guessed count", () => {
  const r = answer("games"),
    row = r.rows[0];
  r.request.metric = "double_double";
  row.log_metric = "double_double";
  row.sample = {
    ...row.sample,
    total: 3,
    average: 0.5,
    totals: { ...row.sample.totals, double_double: 3 },
  };
  const a = answerFor(r);
  expect(a.measures[0]).toMatchObject({
    metric: "double_double",
    basis: "fraction",
  });
  expect(a.ordered[0].values.primary).toMatchObject({
    raw: 0.5,
    inputs: [3, 6],
  });
});
