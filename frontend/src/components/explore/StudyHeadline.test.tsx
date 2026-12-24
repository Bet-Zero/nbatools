import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { StudyResult } from "../../api/study";
import { bounds } from "../../lib/studyDisplay";
import StudyHeadline from "./StudyHeadline";
import { evidence } from "./evidence";
import { report } from "../../lib/resultExport";

it("preserves separate end dates, null exact values and full precision in the answer and exports", () => {
  const result = {
    request: {
      version: "2",
      stages: [
        {
          name: "before",
          kind: "games",
          measures: ["avg_pts"],
          season: "2023-24",
          season_type: "Regular Season",
        },
      ],
    },
    complete: false,
    membership_complete: true,
    rank_complete: null,
    view: "before",
    stages: [{ name: "before" }],
    notes: [],
    possible_entrants: [],
    group_count: 1,
    offset: 0,
    drill: null,
    columns: {
      games: { precision: 0, unit: "games", label: "Games" },
      avg_pts: { precision: 2, unit: "PTS/G", label: "Points per game" },
      last_date: { precision: 0, unit: "date", label: "Last Date" },
    },
    rows: [
      {
        labels: { player: "A" },
        keys: { player: 12 },
        values: { avg_pts: null, last_date: null, games: 40 },
        missing: [],
        rate_inputs: {},
        context: {},
        evidence: {
          membership_complete: true,
          uncertain_measures: ["avg_pts", "last_date"],
          value_ranges: {
            avg_pts: [4.95, 5.15],
            last_date: ["2024-02-06", "2024-02-14"],
          },
          outcomes: [
            { avg_pts: 5.15, last_date: "2024-02-14" },
            { avg_pts: 4.95, last_date: "2024-02-06" },
          ],
        },
      },
    ],
  } as unknown as StudyResult;
  render(<StudyHeadline result={result} wording="Before a milestone" />);
  for (const pair of [
    "5.15 · Last Date 2024-02-14",
    "4.95 · Last Date 2024-02-06",
  ]) {
    expect(screen.getByText("Points per game " + pair)).toBeVisible();
    expect(evidence(result).grid.rows[0].join(" ")).toContain(pair);
  }
  const text = report(result, "txt");
  expect(text).toContain("minimum.avg_pts 4.95");
  expect(text).toContain("maximum.avg_pts 5.15");
  expect(text).not.toContain("value.avg_pts ");
  expect(
    JSON.parse(report(result, "json")).result.rows[0].values.avg_pts,
  ).toBeNull();
});
it("prevents apparent certainty from a rounded interval", () => {
  expect(
    bounds([0.50000011, 0.50000012], "fraction", 2).split("–")[0],
  ).not.toEqual(bounds([0.50000011, 0.50000012], "fraction", 2).split("–")[1]);
});

it("puts both operands on the card even when many measures separate them", () => {
  const stage = {
    name: "comparison",
    kind: "match",
    rank: { column: "delta" },
    compute: [
      { id: "delta", op: "difference", args: ["prior.fg_pct", "later.fg_pct"] },
    ],
  };
  const rate = { unit: "fraction", label: "FG%", precision: 2 };
  const result = {
    request: { stages: [stage] },
    stages: [stage],
    view: "comparison",
    columns: {
      "prior.fg_pct": rate,
      ...Object.fromEntries(
        ["games", "total_pts", "total_fga", "first_date", "last_date"].map(
          (k) => ["prior." + k, { unit: "games", label: k }],
        ),
      ),
      "later.fg_pct": rate,
      delta: { unit: "percentage points", label: "delta", precision: 2 },
    },
    group_count: 1,
    complete: true,
    membership_complete: true,
    rank_complete: true,
    rows: [
      {
        labels: { player: "West" },
        values: { "prior.fg_pct": 0.4, "later.fg_pct": 0.5, delta: -10 },
        evidence: { uncertain_measures: [], value_ranges: {} },
        rate_inputs: {},
        missing: [],
        context: {},
      },
    ],
    notes: [],
  } as unknown as StudyResult;
  render(<StudyHeadline result={result} wording="Compare FG%" />);
  for (const label of [
    "40.00%",
    "50.00%",
    "-10.00 pp",
    "pp = percentage points",
  ])
    expect(screen.getByText(label)).toBeVisible();
});
