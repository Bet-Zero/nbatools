import { fireEvent, render, screen } from "@testing-library/react";
import { it, expect } from "vitest";
import type { GameResult, GameRequest } from "../../api/search";
import { newRequest } from "../../lib/search";
import { shareUrl, sharedPage, validRequest } from "../../lib/answerLink";
import { splitColumns } from "./boardColumns";
import { MeasurePicker, SplitBasis } from "./SplitMeasures";
import {
  follow,
  withMeasures,
  inline,
  splitInfo,
  splitConstraints,
  wordingFor,
} from "./split";
import { gameFields } from "./logs";

const request: GameRequest = {
  ...newRequest(),
  season: "2025-26",
  subject: "player",
  rank: null,
  player_ids: [3],
  split_by_player: 11,
  steps: [{ wl: "W" }],
};
const stats = withMeasures(request, ["avg_pts", "avg_ast", "fg_pct"]);
const result = {
  request: stats,
  complete: true,
  generation: "verified",
  cutoff: "2026-04-12",
  offset: 0,
  page_size: 25,
  group_count: 2,
  has_more: false,
  identities: { players: [{ id: 11, name: "Player Two Jr." }] },
  rows: ["with", "without"].map((presence) => ({
    player_name: "Test Player",
    player_id: 3,
    group: { presence },
    line: { pts: 24.75, reb: 5, ast: 6, fg_pct: 0 },
    value: 24.75,
    values: { avg_pts: 24.75, avg_ast: 6, fg_pct: 0 },
    rate_inputs: { fg_pct: [0, 5] },
    sample: { performances: 4, totals: { pts: 99, ast: 24 } },
  })),
} as unknown as GameResult;
it.each([
  ["outcome", ["L", "W"], ["Losses", "Wins"]],
  ["venue", ["away", "home"], ["Away", "Home"]],
  ["role", ["starter", "bench"], ["Starter", "Bench"]],
] as const)(
  "keeps %s partitions on their original drills with no implicit teammate",
  (by, values, names) => {
    const grouped: GameResult = {
      ...result,
      request: {
        ...stats,
        steps: [],
        split_by_player: null,
        group_by: ["player", by],
      },
      rows: result.rows.map((row, i) => ({
        ...row,
        group: { player: 3, [by]: values[i] },
      })),
    };
    expect(inline(grouped)).toBe(true);
    const info = splitInfo(grouped);
    expect(info.title).toContain("by " + by);
    expect(info.rows.map((r) => r.label)).toEqual(names);
    expect(info.rows.map((r) => r.drill)).toEqual([0, 1]);
    expect(follow(grouped.request, "compare last year")?.group_by).toEqual([
      "player",
      "season",
      by,
    ]);
    expect(inline({ ...grouped, has_more: true })).toBe(false);
    expect(
      inline({
        ...grouped,
        request: { ...grouped.request, player_ids: [3, 4] },
      }),
    ).toBe(false);
    expect(
      inline({
        ...grouped,
        request: { ...grouped.request, steps: [{ player_id: 11 }] },
      }),
    ).toBe(false);
  },
);

it("keeps the common date, team and performance limits on both sides and through edits", () => {
  const q: GameRequest = {
    ...request,
    start_date: "2025-11-01",
    end_date: "2025-11-30",
    team_ids: [12],
    opponent_ids: [14],
    steps: [{ wl: "W" }, { stat: "pts", min_value: 11 }],
  };
  const sample = { ...result, request: q };
  expect(inline(sample)).toBe(true);
  const context = splitConstraints(sample);
  expect(context).toContain("From 2025-11-01 through 2025-11-30");
  expect(context).toContain("For #12 · vs #14");
  expect(context).toContain("11");
  expect(splitInfo(sample).title).toContain(context);
  expect(wordingFor(sample)).toContain("Through 2025-11-30");
  expect(follow(q, "assists instead")).toEqual({ ...q, metric: "ast" });
  expect(follow(q, "compare last year")).toBeNull();
  expect(
    inline({ ...sample, request: { ...q, steps: [...q.steps, { last: 10 }] } }),
  ).toBe(false);
});
it("keeps both sides and the measure order through sharing, cell formatting and individual game fields", () => {
  expect(validRequest(stats)).toBe(true);
  expect(sharedPage(new URL(shareUrl(result)).hash)?.request).toEqual(stats);
  expect(inline(result)).toBe(true);
  expect(splitInfo(result).rows.map((r) => r.label)).toEqual([
    "With Two",
    "Without Two",
  ]);
  const { columns, requested } = splitColumns(result, "Compact", []);
  expect(columns.map((c) => c.title)).toEqual(["PPG", "APG", "FG%", "RPG"]);
  expect(columns.map((c) => c.show(result.rows[0]))).toEqual([
    "24.8",
    "6.00",
    "0.00%",
    "5.0",
  ]);
  expect(gameFields(result)).toEqual(["pts", "ast", "fg_pct"]);
  render(<SplitBasis q={stats} row={result.rows[0]} columns={requested} />);
  expect(screen.getByText("99 PTS ÷ 4 appearances = 24.8 PPG")).toBeVisible();
  expect(screen.getByText("FG% · 0 ÷ 5 = 0.00%")).toBeVisible();
});
it("edits the first column and its summary together, keeping the sample and avoiding duplicates", () => {
  let applied: GameRequest = stats;
  const view = render(
    <MeasurePicker q={stats} change={(q) => (applied = q)} />,
  );
  fireEvent.change(screen.getByLabelText("Measure 1"), {
    target: { value: "total_reb" },
  });
  expect(applied).toMatchObject({
    calculation: "total",
    metric: "reb",
    analysis: { measures: ["total_reb", "avg_ast", "fg_pct"] },
    steps: [{ wl: "W" }],
    split_by_player: 11,
  });
  view.rerender(<MeasurePicker q={applied} change={(q) => (applied = q)} />);
  fireEvent.click(screen.getByRole("button", { name: "Remove Total REB" }));
  expect(applied).toEqual(withMeasures(request, ["avg_ast", "fg_pct"]));
  expect(follow(applied, "include assists")).toBeNull();
  expect(follow(applied, "add points")).toEqual(
    withMeasures(request, ["avg_ast", "fg_pct", "avg_pts"]),
  );
  expect(follow(stats, "change points to assists")).toBeNull();
  expect(follow(stats, "replace points with rebounds")).toEqual(
    withMeasures(request, ["avg_reb", "avg_ast", "fg_pct"]),
  );
});
it("preserves totals and distinguishes a team record from points", () => {
  const total = { ...request, calculation: "total" as const };
  expect(follow(total, "add assists")).toEqual(
    withMeasures(request, ["total_pts", "total_ast"]),
  );
  const record: GameRequest = {
    ...request,
    subject: "team",
    player_ids: null,
    team_ids: [99],
    group_by: "team",
    calculation: "record",
  };
  const { requested } = splitColumns(
    { ...result, request: record },
    "Compact",
    [],
  );
  expect(requested[0].title).toBe("W–L");
  expect(
    requested[0].show({
      ...result.rows[0],
      sample: { ...result.rows[0].sample, wins: 4, losses: 0 },
    }),
  ).toBe("4–0");
  expect(follow(record, "add points")).toBeNull();
  expect(inline({ ...result, complete: false })).toBe(false);
});

it("carries shooting columns to the games and keeps the calculation basis explicit", () => {
  const wide = {
    ...result,
    request,
    rows: result.rows.map((r) => ({
      ...r,
      line: { ...r.line, fg3m: 2.5, fg3a: 5, fg3_pct: 0.5, fta_rate: 0.25 },
    })),
  };
  const shooting = splitColumns(wide, "Shooting", []).columns;
  expect(shooting.map((c) => c.title)).toEqual([
    "PPG",
    "FG%",
    "3PM/G",
    "3PA/G",
    "3P%",
  ]);
  expect(
    gameFields(
      wide,
      "pts",
      shooting.map((c) => c.metric),
    ),
  ).toEqual(["pts", "fg_pct", "fg3m", "fg3a", "fg3_pct"]);
  const advanced = splitColumns(wide, "Advanced", []).columns;
  expect(advanced.at(-1)!.description).toContain(
    "Free throws attempted / field goals attempted",
  );
  expect(advanced.at(-1)!.show(wide.rows[0])).toBe("25.0%");
  expect(follow(request, "Free throw attempt rate")).toMatchObject({
    metric: "fta_rate",
    calculation: "rate",
  });
  expect(gameFields(wide, "pts", ["pts", "fta_rate"], "fg3m")).toEqual([
    "pts",
    "fta_rate",
    "fg3m",
  ]);
});
