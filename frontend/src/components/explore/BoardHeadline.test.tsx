import { render, screen } from "@testing-library/react";
import { it, expect } from "vitest";
import { newRequest, describeScope } from "../../lib/search";
import type { GameResult } from "../../api/search";
import { requestedColumns, tableColumns, gap } from "./boardColumns";
import { BoardHeadline } from "./BoardHeadline";
import { valueText } from "../../lib/resultDisplay";

const data = {
  request: {
    ...newRequest(),
    rank: null,
    player_ids: [2, 1],
    analysis: {
      measures: ["avg_pts", "avg_minutes", "fg_pct"],
      minimums: [],
      having: [],
      within: [],
    },
  },
  group_count: 2,
  comparison: {
    first: 2,
    second: 1,
    differences: { avg_pts: 0, avg_minutes: 0.001, fg_pct: -0.1 },
  },
  rows: [2, 1].map((id, i) => ({
    player_id: id,
    player_name: i ? "West" : "Near",
    values: {
      avg_pts: 17,
      fg_pct: i ? 0.5 : 0.4,
      avg_minutes: i ? 22 : 22.001,
    },
    sample: { performances: i ? 3 : 2 },
    line: {
      pts: 17,
      minutes: 22,
      fg_pct: i ? 0.5 : 0.4,
      fgm: 4,
      fga: i ? 8 : 10,
    },
  })),
  notes: [],
} as unknown as GameResult;
it("labels direction and units, preserves the requested order, and distinguishes tiny gaps from ties", () => {
  const cols = requestedColumns(data);
  render(
    <BoardHeadline
      columns={cols}
      result={data}
      heading="Comparison"
      total={2}
      style="Classic"
    />,
  );
  expect(screen.getByText("Near minus West")).toBeVisible();
  expect(screen.getByText("−10.00 pp")).toBeVisible();
  expect(screen.getByText("+<0.01")).toBeVisible();
  expect(screen.getAllByText("Tie")).toHaveLength(1);
  expect(gap(cols[0], 4.02)).toBe("+4.0");
  expect(gap(cols[0], -0.003)).toBe("−<0.1");
  expect(gap(cols[1], null)).toBe("Unavailable");
  expect(gap(cols[1], 0)).toBe("Tie");
  expect(screen.getByText("3 games")).toBeVisible();
  expect(screen.getByText("2 games")).toBeVisible();
  expect(tableColumns(data, cols, "Shooting", []).map((c) => c.title)).toEqual([
    "PPG",
    "MPG",
    "FG%",
    "FGM/G",
    "FGA/G",
  ]);
});
it("does not assign a value or a win to an unavailable comparison", () => {
  const one = { ...data, comparison: undefined, rows: data.rows.slice(0, 1) };
  render(
    <BoardHeadline
      columns={requestedColumns(one)}
      result={one}
      heading="Comparison"
      total={1}
      style="Classic"
    />,
  );
  expect(screen.getByText(/No qualifying sample/)).toHaveTextContent(
    "No difference calculated.",
  );
  expect(screen.queryByText(/minus/)).toBeNull();
});

it("labels only reciprocal opposing appearances as meetings, keeping samples in operand order", () => {
  const sides = [1, 2].map((player_id) => ({
    player_id,
    side: "opponent" as const,
  }));
  const request = {
    ...data.request,
    season: "2020-21",
    end_season: "2023-24",
    steps: [{ op: "or" as const, conditions: sides }],
  };
  render(
    <BoardHeadline
      result={{ ...data, request, rows: data.rows.slice().reverse() }}
      columns={requestedColumns(data)}
      heading="Comparison"
      total={2}
      style="Classic"
    />,
  );
  expect(screen.getByText("Near minus West")).toBeVisible();
  expect(screen.getByText(/Both appeared/)).toHaveTextContent(
    "2020-21 through 2023-24",
  );
  expect(screen.getByText(/Small sample/)).toHaveTextContent("Near and West");
  expect(
    describeScope({
      ...request,
      steps: [
        { op: "or", conditions: [sides[0], { ...sides[1], state: "without" }] },
      ],
    }),
  ).not.toContain("Head to head");
  expect(describeScope({ ...request, player_ids: [1, 3] })).not.toContain(
    "Head to head",
  );
});

it("keeps a measured zero, no attempts, and missing evidence distinct", () => {
  const shots = {
    ...data,
    unit: "FG%",
    request: {
      ...data.request,
      metric: "fg_pct",
      calculation: "rate",
      analysis: undefined,
    },
    comparison: undefined,
    rows: data.rows.map((r, i) => ({
      ...r,
      value: i ? null : 0,
      sample: { ...r.sample, numerator: 0, denominator: i ? 0 : 5 },
    })),
  } as GameResult;
  render(
    <BoardHeadline
      result={shots}
      columns={requestedColumns(shots)}
      heading="Comparison"
      total={2}
      style="Classic"
    />,
  );
  for (const label of ["0/5", "0.00%", "Undefined", "0/0 · No attempts"])
    expect(screen.getByText(label)).toBeVisible();
  const empty = shots.rows[1];
  expect(
    valueText(shots, {
      ...empty,
      sample: { ...empty.sample, denominator: null },
    }),
  ).toBe("Missing");
});
