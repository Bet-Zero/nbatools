import { expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { answer, games, open } from "./singleFixture";
import type { GameResult } from "../api/search";
import { planGame } from "../components/explore/presentation";
import { GameHeadline } from "../components/results/patterns/GameAnswer";
import { orderedGroups } from "../lib/groupDisplay";
import { byGame } from "../lib/gameSeries";
import { exportSelection, extend } from "../lib/collection";
import { collectionPageSize } from "../api/collectionBudget";
import { report } from "../lib/resultExport";
import { evidence } from "../components/explore/evidence";
import { copyCard } from "../components/explore/snapshot";

function series(): GameResult {
  const r = answer("average");
  r.request = {
    ...r.request,
    steps: [],
    group_by: ["player", "game"],
    start_date: "2025-11-01",
    end_date: "2025-11-30",
    period: "H1",
  };
  r.unit = "PTS / H1";
  r.group_count = games.length;
  r.period_measure = "avg_pts";
  r.membership_complete = true;
  r.rows = [2, 5, 1, 4, 0, 3].map((i) => {
    const g = games[i],
      pts = g.pts!;
    return {
      ...r.rows[0],
      line: undefined,
      group: { player: 42, game: g.game_id },
      game_ids: [g.game_id],
      value: pts,
      answer_value: pts,
      sample: {
        ...r.matched,
        games: 1,
        performances: 1,
        start_date: g.game_date,
        end_date: g.game_date,
        wins: 1,
        losses: 0,
        total: pts,
        average: pts,
        totals: { pts },
      },
      evidence: {
        sample_complete: true,
        uncertain_measures: [],
        eligibility_complete: true,
        membership_complete: true,
        position_complete: null,
        ties_complete: null,
        verified_rank: null,
        verified_tied: null,
        rank_range: null,
        value_ranges: {},
      },
    };
  });
  return r;
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps the subject and the latest game credits in %s and its graphic",
  (style) => {
    const result = series();
    const { container } = render(
      <article>
        <GameHeadline result={result} style={style} />
      </article>,
    );
    const card = container.querySelector("article")!;
    for (const node of [card, copyCard(card)]) {
      expect(node).toHaveTextContent(
        /Sam Wing.*H1 PTS by game.*14\s*Nov 27.*20\s*Nov 26.*15\s*Nov 25/i,
      );
      expect(node).toHaveTextContent(/6 games.*November 2025/);
      expect(node).not.toHaveTextContent(
        /by player and game|2025-11-|14\.0|undefined/i,
      );
      if (style === "Classic")
        expect(node).toHaveTextContent(
          /averaged 23.0 points in the first half/,
        );
    }
  },
);

it("orders a complete list by date without renumbering games or changing the drill", async () => {
  const r = series();
  const original = r.rows.map((x) => x.game_ids[0]);
  const sorted = orderedGroups(r) as GameResult;
  expect(sorted.rows.map((x) => x.game_ids[0])).toEqual(
    games.map((x) => x.game_id),
  );
  expect(sorted.rows.map((x) => x.drill_index)).toEqual([4, 2, 0, 5, 3, 1]);
  expect(r.rows.map((x) => x.game_ids[0])).toEqual(original);
  const file = evidence(sorted);
  expect(file.grid.columns.map((c) => c.name)).toEqual([
    "Game",
    "H1 PTS",
    "Final",
  ]);
  expect(file.grid.rows[0]).toEqual(["2025-11-27", "14", "Win"]);
  expect(report(sorted, "txt")).toContain("H1 PTS 14 ·");
  expect(file.wording).toMatch(/Sam Wing.*H1 PTS.*November 2025/);
  const { sent } = open(r);
  const table = await screen.findByRole("table", { name: "Game results" });
  expect(within(table).getAllByRole("row")[1]).toHaveTextContent(
    /Nov 27, 2025.*14.*Win/,
  );
  fireEvent.click(within(table).getByRole("button", { name: "H1 PTS" }));
  await within(table).findByRole("columnheader", { name: /H1 PTS/ });
  expect(within(table).getAllByRole("row")[1]).toHaveTextContent(
    /Nov 22, 2025.*48/,
  );
  expect(sent).toHaveLength(1);
});

it("leaves a page in source order and never calls its endpoints the latest games", () => {
  const r = series();
  r.has_more = true;
  r.rows = r.rows.slice(0, 2);
  expect(orderedGroups(r)).toBe(r);
  expect(planGame(r)).toMatchObject({
    kind: "byGame",
    examples: [],
    summary: { value: "23.0" },
  });
});

it("keeps the pooled rate when the latest games have no attempts, and still shows a real zero", () => {
  const r = series();
  r.request.metric = "ft_pct";
  r.request.calculation = "rate";
  r.period_measure = "ft_pct";
  r.unit = "FT%";
  const shots = (n: number, d: number) => ({
    numerator: n,
    denominator: d,
    average: d ? n / d : null,
    total: null,
  });
  r.rows.forEach((row, i) => {
    const { start_date } = row.sample;
    const attempts = start_date! >= "2025-11-26" ? 0 : 2;
    row.sample = { ...row.sample, ...shots(i < 2 ? 1 : 0, attempts) };
    row.value = row.answer_value = row.sample.average;
  });
  r.qualified = { ...r.qualified, ...shots(2, 8) };
  expect(planGame(r)).toMatchObject({
    kind: "byGame",
    examples: [],
    summary: {
      value: "25.0%",
      unit: "overall",
      basis: "2 of 8 · No attempts in the latest 2 games",
    },
  });
  const last = r.rows[4];
  last.sample = { ...last.sample, ...shots(0, 2) };
  last.value = last.answer_value = 0;
  r.qualified = { ...r.qualified, ...shots(2, 10) };
  expect(planGame(r)).toMatchObject({
    kind: "byGame",
    rateBasis: "Overall · 20.0% (2/10)",
    examples: [
      { value: "0.0%", makes: "0/2" },
      { value: "—", makes: "No attempts" },
    ],
  });
});

it("keeps rank, duplicate IDs, uncertain groups and unrelated subjects out of the game overview", () => {
  const r = series();
  expect(
    byGame({ ...r, request: { ...r.request, rank: "desc" } }),
  ).toBeUndefined();
  expect(
    byGame({ ...r, rows: [r.rows[0], ...r.rows.slice(0, 5)] }),
  ).toBeUndefined();
  expect(byGame({ ...r, membership_complete: false })).toBeUndefined();
  expect(
    byGame({ ...r, request: { ...r.request, player_ids: [41] } }),
  ).toBeUndefined();
  r.rows[0].evidence!.uncertain_measures = ["avg_pts"];
  expect(byGame(r)).toBeUndefined();
});

it("keeps a single verified game with its final, withholds a mismatched box, and distinguishes no attempts from missing the shot", () => {
  const r = series(),
    row = r.rows[0],
    g = games[2];
  r.drill = 0;
  r.rows = [row];
  const credit = {
    ...g,
    stats: {
      ...g.stats,
      period: "H1",
      final_team_pts: 100,
      final_opp_pts: 92,
      fgm: 0,
      fga: 0,
    },
  };
  row.value = [credit];
  expect(planGame(r)).toMatchObject({
    kind: "selection",
    heading: "Nov 25, 2025",
    measure: { value: "15", basis: "Final · @ BOS · W 100–92" },
  });
  credit.stats.final_team_pts = 87;
  expect(planGame(r)).toMatchObject({
    measure: { basis: "Final · @ BOS · W" },
  });
  credit.stats.final_team_pts = 100;
  r.request.steps = [{ wl: "W" }, { last: 3 }];
  expect(planGame(r)).toMatchObject({
    detail: expect.stringMatching(/Wins → Last 3/),
  });
  r.request.steps = [];
  row.value = [{ ...credit, player_id: 999 }];
  expect(planGame(r)).toBeUndefined();
  row.value = [credit];
  r.request.metric = "fg_pct";
  r.request.calculation = "rate";
  r.unit = "FG%";
  r.period_measure = "fg_pct";
  row.sample = {
    ...row.sample,
    numerator: 0,
    denominator: 0,
    total: null,
    average: null,
  };
  row.answer_value = null;
  expect(planGame(r)).toMatchObject({
    kind: "selection",
    sentence: "Sam Wing attempted no field goals in the first half.",
    measure: { value: "—" },
  });
  row.sample.denominator = 3;
  row.answer_value = 0;
  expect(planGame(r)).toBeUndefined();
  credit.stats.fga = 3;
  expect(planGame(r)).toMatchObject({
    kind: "selection",
    measure: { value: "0.0%" },
  });
});

it("honors a non-scoring game list through sorting, date selection and a restricted download", () => {
  const r = series();
  r.unit = "games";
  r.request.calculation = "games";
  r.request.metric = "ast";
  r.request.period = null;
  r.period_measure = undefined;
  r.qualified = { ...r.qualified, total: 42, average: 7 };
  r.matched = r.qualified;
  for (const row of r.rows) {
    const g = games.find((g) => g.game_id === row.group?.game)!;
    const ast = g.pts === 14 ? 8 : g.pts === 15 ? 6 : 7;
    row.value = [{ ...g, ast, stats: { ...g.stats, ast } }];
    row.answer_value = undefined;
    row.sample = {
      ...row.sample,
      total: ast,
      average: ast,
      totals: { pts: g.pts!, ast },
    };
  }
  const sorted = orderedGroups(r, {
    column: "value",
    label: "AST",
    ascending: false,
  }) as GameResult;
  expect(planGame(sorted)).toMatchObject({
    kind: "byGame",
    label: "AST",
    sentence: expect.stringContaining("42 assists"),
  });
  const file = evidence(sorted);
  expect(file.grid.rows[0]).toEqual(["2025-11-27\n@ BOS", "8", "Win"]);
  const one = exportSelection(sorted, 0, 1);
  const text = report(one, "txt");
  expect(text).toMatch(/opponent team abbr BOS/);
  expect(text).toMatch(/group answer 1 · AST 8 · value 8/);
  expect(text).not.toContain(games[1].game_id);
  const csv = report(one, "csv");
  expect(csv).toContain('"game_date"');
  expect(csv).toContain('"BOS"');
  expect(csv.split("\r\n")).toHaveLength(2);
  expect(JSON.parse(report(one, "json"))).toMatchObject({
    display_unit: "AST",
    result: {
      rows: [
        { drill_index: 4, value: [{ game_id: games[0].game_id, ast: 8 }] },
      ],
    },
  });
  const drill = { ...r, drill: 4, rows: [sorted.rows[0]] };
  expect(planGame(drill)).toMatchObject({
    measure: { value: "8", unit: "AST" },
  });
  const box = sorted.rows[0].value;
  if (Array.isArray(box)) box[0].ast = 0;
  expect(byGame(sorted)).toBeUndefined();
});

it("rejects conflicting aggregate credits and an overlap across otherwise valid pages", async () => {
  const r = series();
  expect(
    byGame({ ...r, qualified: { ...r.qualified, average: 999 } }),
  ).toBeUndefined();
  const first = { ...r, rows: r.rows.slice(0, 3), has_more: true };
  const next = {
    ...r,
    rows: r.rows.slice(2, 5),
    offset: 3,
    page_size: collectionPageSize,
  };
  vi.stubGlobal("fetch", async () => Response.json({ ok: true, result: next }));
  await expect(extend(first, new AbortController().signal)).rejects.toThrow(
    /selection changed/,
  );
  next.rows = r.rows.slice(3);
  await expect(
    extend(first, new AbortController().signal),
  ).resolves.toMatchObject({
    rows: r.rows.map(({ game_ids }) => ({ game_ids })),
    has_more: false,
  });
});
