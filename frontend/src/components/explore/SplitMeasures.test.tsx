import { fireEvent, render, screen } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import type { GameResult, GameRequest } from "../../api/search";
import { newRequest } from "../../lib/search";
import { shareUrl, sharedPage, validRequest } from "../../lib/answerLink";
import { splitMeasures, splitTableColumns } from "./boardColumns";
import { MeasurePicker, SplitBasis } from "./SplitMeasures";
import QuickBoard from "./QuickBoard";
import QuickSplit from "./QuickSplit";
import { definitionText, readDefinition } from "../../lib/definitionText";
import { report } from "../../lib/resultExport";
import {
  follow,
  withMeasures,
  inline,
  splitInfo,
  splitExport,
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
    game_ids: presence === "with" ? ["1", "2", "3", "4"] : ["5", "6", "7", "8"],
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
  ["venue", ["away", "home"], ["Road", "Home"]],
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
  expect(context).toContain("Nov 1 – Nov 30, 2025");
  expect(context).toContain("For the selected team · vs the selected opponent");
  expect(
    splitConstraints({
      ...sample,
      identities: {
        players: [],
        teams: [
          { id: 12, name: "Portland", abbr: "POR" },
          { id: 14, name: "Memphis", abbr: "MEM" },
        ],
      },
    }),
  ).toContain("For Portland · vs Memphis");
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
  const requested = splitMeasures(result);
  const columns = splitTableColumns(result, requested);
  expect(columns.map((c) => c.title)).toEqual(["PPG", "APG", "FG%", "RPG"]);
  expect(columns.map((c) => c.show(result.rows[0]))).toEqual([
    "24.8",
    "6.0",
    "0.0%",
    "5.0",
  ]);
  expect(gameFields(result)).toEqual(["pts", "ast", "fg_pct"]);
  render(<SplitBasis q={stats} row={result.rows[0]} columns={requested} />);
  expect(screen.getByText("99 PTS ÷ 4 appearances = 24.8 PPG")).toBeVisible();
  expect(screen.getByText("FG% · 0 ÷ 5 = 0.0%")).toBeVisible();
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
  const requested = splitMeasures({ ...result, request: record });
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

it("reports both qualifying samples when the second row has its own request", () => {
  const first = {
    ...result,
    unit: "PPG",
    request: {
      ...stats,
      split_by_player: null,
      steps: [...stats.steps, { player_id: 11, state: "with" as const }],
    },
    definition_version: "1",
    qualified_group_count: 1,
    group_count: 1,
    notes: [],
    rows: [result.rows[0]],
    matched: result.rows[0].sample,
    qualified: result.rows[0].sample,
  };
  const second = {
    ...first,
    request: {
      ...stats,
      split_by_player: null,
      steps: [...stats.steps, { player_id: 11, state: "without" as const }],
    },
    rows: [
      {
        ...result.rows[1],
        game_ids: Array.from({ length: 9 }, (_, i) => String(i + 5)),
        sample: { ...result.rows[1].sample, performances: 9 },
      },
    ],
  };
  const joined = { ...first, counterpart: second };
  const file = splitExport(joined, splitInfo(joined).rows);
  expect(file.qualified_group_count).toBe(2);
  expect(file.rows).toHaveLength(2);
  expect(file.rows[1].sample_definition).toEqual(second.request);
  expect(report(file, "txt")).toContain("2 qualifying groups");
  const [header, a, b] = report(file, "csv").split("\r\n");
  const fields = header.split(",").map((k) => k.replaceAll('"', ""));
  for (const key of ["matched_performances", "qualified_performances"]) {
    const index = fields.indexOf(key) - fields.length;
    expect([a, b].map((r) => r.split(",").at(index))).toEqual(["4", "9"]);
  }
});

it("carries the original attempt floor into Quick edit when selecting APG", () => {
  const shooting: GameRequest = {
    ...request,
    split_by_player: null,
    metric: "fg3_pct",
    calculation: "rate",
    minimum: 7,
    min_attempts: 50,
  };
  let q = shooting;
  render(
    <QuickBoard
      result={{ ...result, request: shooting }}
      apply={(next) => (q = next)}
      edit={() => {}}
      cancel={() => {}}
    />,
  );
  const select = screen.getByLabelText("Measure");
  expect(select.querySelector('option[value="fg_pct"]')).toBeDisabled();
  fireEvent.change(select, { target: { value: "ast" } });
  expect(
    screen.getByLabelText("Minimum three-point attempts per player"),
  ).toHaveValue(50);
  fireEvent.click(screen.getByRole("button", { name: "Update answer" }));
  expect(q).toEqual(follow(shooting, "APG"));
  expect(q.analysis?.measures).toEqual(["avg_ast"]);
  expect(q.analysis?.minimums).toEqual([
    { stat: "games", minimum: 7, by: ["player"] },
    { stat: "fg3a", minimum: 50, by: ["player"] },
  ]);
});

it("keeps the explicit column units in Quick edit, resolved wording, definitions and share links", () => {
  const total = { ...request, calculation: "total" as const };
  let q: GameRequest = total;
  render(
    <QuickBoard
      result={{ ...result, request: total }}
      apply={(next) => (q = next)}
      edit={() => {}}
      cancel={() => {}}
    />,
  );
  expect(screen.getByLabelText("Measure")).toHaveValue("total_pts");
  fireEvent.change(screen.getByLabelText("Add a measure"), {
    target: { value: "avg_ast" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Update answer" }));
  expect(q).toEqual(follow(total, "Add APG"));
  const text = definitionText(q);
  expect(text).toContain("Calculate = (total_pts, avg_ast)");
  expect(readDefinition(text)).toEqual(q);
  expect(readDefinition(text.replace("total_pts", "avg_pts"))).toEqual(
    withMeasures(total, ["avg_pts", "avg_ast"]),
  );
  expect(() =>
    readDefinition(text + "\nMetric = ast\nCalculation = total"),
  ).toThrow();
  const mixed = { ...result, request: q };
  expect(wordingFor(mixed)).toContain(
    "total points and assists per game with and without Player Two Jr. in wins",
  );
  expect(sharedPage(new URL(shareUrl(mixed)).hash)?.request).toEqual(q);
  fireEvent.change(screen.getByLabelText("Measure 1"), {
    target: { value: "fta_rate" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Update answer" }));
  expect(q).toMatchObject({
    metric: "fta_rate",
    calculation: "rate",
    analysis: { measures: ["fta_rate", "avg_ast"] },
  });
});

it("renders the same per-game result for an individual question and an edited column", () => {
  const start: GameRequest = { ...request, calculation: "total" };
  for (const phrase of ["APG", "Assists per game", "Replace points with APG"]) {
    const q = follow(start, phrase)!;
    const row = {
      ...result.rows[0],
      value: 101 / 16,
      values: { avg_ast: 101 / 16 },
    };
    const requested = splitMeasures({ ...result, request: q, rows: [row] });
    expect(requested[0].get(row)).toBe(101 / 16);
    expect(requested[0].show(row)).toBe("6.3");
    expect(requested[0].title).toBe("APG");
  }
});

it("uses the ordered column key even when a total and an average share the box field", () => {
  const q = withMeasures(request, [
    "total_pts",
    "avg_pts",
    "avg_ast",
    "fg_pct",
  ]);
  const row = {
    ...result.rows[0],
    value: 99,
    values: { total_pts: 99, avg_pts: 99 / 4, avg_ast: 24 / 4, fg_pct: 0 },
  };
  const data = { ...result, request: q, rows: [row] };
  const requested = splitMeasures(data);
  expect(requested.map((c) => [c.title, c.get(row)])).toEqual([
    ["Total PTS", 99],
    ["PPG", 24.75],
    ["APG", 6],
    ["FG%", 0],
  ]);
  expect(gameFields(data)).toEqual(["pts", "ast", "fg_pct"]);
  render(<SplitBasis q={q} row={row} columns={requested} />);
  expect(screen.getByText("Total PTS · 99")).toBeVisible();
  expect(screen.getByText("24 AST ÷ 4 appearances = 6.0 APG")).toBeVisible();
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
  const requested = splitMeasures(wide);
  const shooting = splitTableColumns(wide, requested, "Shooting");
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
  const advanced = splitTableColumns(wide, requested, "Advanced");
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

it("edits a total into APG and changes the game result and teammate condition without submitting intermediate choices", () => {
  const apply = vi.fn(),
    cancel = vi.fn();
  const q: GameRequest = {
    ...request,
    calculation: "total",
    steps: [{ wl: "W" }, { venue: "away" }],
  };
  render(
    <QuickSplit
      result={{ ...result, request: q }}
      apply={apply}
      edit={vi.fn()}
      cancel={cancel}
    />,
  );
  const pick = (name: string) =>
    fireEvent.click(screen.getByRole("button", { name }));
  const update = screen.getByRole("button", { name: "Update answer" });
  expect(update).toBeDisabled();
  pick("APG");
  expect(update).toBeEnabled();
  pick("Losses");
  pick("With");
  pick("2024–25");
  expect(apply).not.toHaveBeenCalled();
  pick("Update answer");
  expect(cancel).toHaveBeenCalledOnce();
  expect(apply.mock.calls[0][0]).toMatchObject({
    metric: "ast",
    calculation: "average",
    season: "2024-25",
    player_ids: [3],
    steps: [{ wl: "L" }, { venue: "away" }, { player_id: 11, state: "with" }],
    split_by_player: null,
  });
  expect(q.steps).toEqual([{ wl: "W" }, { venue: "away" }]);
});
