import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { StudyResult } from "../../api/study";
import { bounds } from "../../lib/studyDisplay";
import StudyHeadline from "./StudyHeadline";
import { poolLabel, sideLabel, timing } from "./studyContext";
import { evidence } from "./evidence";
import { report } from "../../lib/resultExport";

it("keeps every peer leader on a sorted page that displays none of them", () => {
  const stage = {
    name: "teams",
    kind: "games",
    season: "2025-26",
    season_type: "Regular Season",
    subject: "team",
    by: ["team", "period"],
    period: "quarters",
    measures: ["avg_pts"],
    rank: { column: "avg_pts", within: ["period"], order: "desc", top: 3 },
  };
  const row = (team: string, period: string, rank: number) => ({
    keys: {
      team: (
        {
          DAL: 1610612742,
          DEN: 1610612743,
          PHI: 1610612755,
          NYK: 1610612752,
          BOS: 1610612738,
        } as Record<string, number>
      )[team],
      period,
    },
    labels: { team, period },
    rank,
    tied: 1,
    values: { games: 2, avg_pts: rank === 1 ? 31.5 : 27 },
    context: {},
    evidence: {
      position_complete: true,
      uncertain_measures: [],
      value_ranges: {},
    },
    missing: [],
    rate_inputs: {},
  });
  const r = {
    request: { stages: [stage] },
    view: stage.name,
    stages: [{ ...stage, keys: ["team", "period"] }],
    columns: {
      avg_pts: { label: "Points per quarter", unit: "PTS/Q", precision: 2 },
    },
    complete: true,
    membership_complete: true,
    rank_complete: true,
    group_count: 12,
    offset: 3,
    has_more: true,
    rows: [row("DAL", "Q2", 3)],
    notes: [],
    leaders: ["DEN", "PHI", "NYK", "BOS"].map((club, i) =>
      row(club, "Q" + (i + 1), 1),
    ),
  } as unknown as StudyResult;
  const broken = structuredClone(r);
  Reflect.deleteProperty(broken.request.stages[0], "season");
  Object.assign(broken.rows[0].keys, { team: "not a team id" });
  const guarded = render(<StudyHeadline result={broken} wording="" />);
  expect(guarded.container).toHaveTextContent(/unavailable/i);
  expect(guarded.container).not.toHaveTextContent(/31.5/);
  guarded.unmount();
  render(<StudyHeadline result={r} wording="Highest points per quarter" />);
  expect(screen.getByText("DEN · Q1")).toBeVisible();
  expect(screen.getByText("BOS · Q4")).toBeVisible();
  expect(screen.getAllByText("31.5")).toHaveLength(4);
  expect(screen.queryByText(/DAL/)).toBeNull();
});

it("identifies the two opposing samples from their conditions", () => {
  const result = {
    view: "difference",
    request: {
      stages: [
        {
          name: "a",
          kind: "games",
          season: "2025-26",
          steps: [{ player_id: 42, side: "opponent", state: "missed" }],
        },
        {
          name: "b",
          kind: "games",
          season: "2025-26",
          steps: [{ player_id: 42, side: "opponent", state: "with" }],
        },
        { name: "difference", kind: "match", left: "a", right: "b" },
      ],
    },
  } as unknown as StudyResult;
  expect(sideLabel(result, "a")).toBe("Opponent out");
  expect(sideLabel(result, "b")).toBe("Opponent played");
});

it("uses only verified boundaries and actual window sizes, including short sides", () => {
  const result = {
    view: "compare",
    request: {
      stages: [
        {
          name: "one",
          kind: "games",
          season: "2024-25",
          window: { mode: "before_move", size: 8 },
        },
        {
          name: "two",
          kind: "games",
          season: "2024-25",
          window: { mode: "after_move", size: 12 },
        },
        { name: "compare", kind: "match", left: "one", right: "two" },
        {
          name: "more",
          kind: "games",
          boundary: { op: "gt", stage: "marker", column: "date" },
        },
      ],
    },
  } as unknown as StudyResult;
  const row = {
    context: {
      from_team: "DEN",
      to_team: "PHI",
      change_date: "2025-01-03",
      "one.window_size": "4 of 8",
      "two.window_size": "11 of 12",
    },
  } as unknown as StudyResult["rows"][number];
  expect(timing(result, row)).toEqual([
    "DEN → PHI · 2025-01-03",
    "Prior team · Last · 4 of 8 appearances",
    "New team · First · 11 of 12 appearances",
  ]);
  expect(sideLabel(result, "two")).toBe("New team");
  const direct = { ...result, view: "more" };
  expect(timing(direct, { ...row, context: {} })).toEqual([]);
  expect(
    timing(direct, { ...row, context: { boundary_date: "2025-02-01" } }),
  ).toEqual(["After 2025-02-01 · Date excluded"]);
});

it("counts the full pool and additional cutoff ties without promoting unsettled ranks", () => {
  const stage = {
    name: "pairs",
    kind: "games",
    measures: ["total_fg3m"],
    rank: { column: "total_fg3m", order: "desc", top: 5 },
  } as const;
  const result = {
    stages: [
      { ...stage, keys: ["player", "passer"], excluded: { below_cutoff: 12 } },
    ],
    group_count: 6,
    rank_complete: true,
    membership_complete: true,
  } as unknown as StudyResult;
  const request = {
    ...stage,
    season: "2024-25",
    season_type: "Regular Season" as const,
    measures: [...stage.measures],
  };
  expect(poolLabel(result, request)).toBe(
    "18 pairs ranked · Top 5 ranks · 1 extra row for ties",
  );
  expect(poolLabel({ ...result, rank_complete: false }, request)).toBe(
    "6 pairs",
  );
});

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
    stages: [{ name: "before", keys: ["player"] }],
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
    "5.15 · Last Date Feb 14, 2024",
    "4.95 · Last Date Feb 6, 2024",
  ]) {
    expect(screen.getByText("Points per game " + pair)).toBeVisible();
    expect(evidence(result).grid.rows[0].join(" ")).toContain(pair);
  }
  const text = report(result, "txt");
  expect(
    JSON.parse(report(result, "json")).result.rows[0].evidence.outcomes,
  ).toEqual([
    { avg_pts: 5.15, last_date: "2024-02-14" },
    { avg_pts: 4.95, last_date: "2024-02-06" },
  ]);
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
    stages: [{ ...stage, keys: ["player"] }],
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
        keys: { player: 203 },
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
  for (const label of ["40.0%", "50.0%", "−10.0 pp", "pp = percentage points"])
    expect(screen.getByText(label)).toBeVisible();
});

it("compares the same metric with a weighted benchmark only when both bases are verified", () => {
  const stages = [
    {
      name: "sample",
      kind: "games",
      season: "2024-25",
      season_type: "Regular Season",
      measures: ["fg_pct"],
    },
    {
      name: "total",
      kind: "summary",
      source: "sample",
      metrics: [
        { id: "average", op: "mean", column: "fg_pct", weight: "total_fga" },
        { id: "total_fga", op: "sum", column: "total_fga" },
      ],
    },
    {
      name: "comparison",
      kind: "match",
      mode: "benchmark",
      left: "sample",
      right: "total",
      compute: [
        {
          id: "delta",
          op: "difference",
          args: ["sample.fg_pct", "total.average"],
        },
      ],
    },
  ];
  const rate = {
    label: "FG%",
    unit: "fraction",
    precision: 2,
    denominator: "fga",
  };
  const result = {
    request: { stages },
    stages: stages.map((s) => ({
      ...s,
      keys: s.kind === "summary" ? [] : ["player"],
    })),
    view: "comparison",
    columns: {
      "sample.fg_pct": rate,
      "total.average": { ...rate, label: "average" },
      "total.total_fga": { label: "Attempts", unit: "FGA", precision: 0 },
      delta: { unit: "percentage points", precision: 2, label: "delta" },
    },
    complete: true,
    membership_complete: true,
    group_count: 1,
    notes: [],
    rows: [
      {
        keys: { player: 203 },
        labels: { player: "West" },
        values: {
          "sample.fg_pct": 0.4,
          "total.average": 0.5,
          "total.total_fga": 40,
          delta: -10,
        },
        rate_inputs: { "sample.fg_pct": [2, 5] },
        missing: [],
        context: {},
        evidence: { uncertain_measures: [], value_ranges: {} },
      },
    ],
  } as unknown as StudyResult;
  const { rerender } = render(
    <StudyHeadline result={result} wording="Compare" style="Comparison" />,
  );
  const scale = screen.getByLabelText("Common scale");
  expect(scale).toHaveTextContent("Selected · FG% · 40.0% · 5 FGA");
  expect(scale).toHaveTextContent("Benchmark · FG% · 50.0% · 40 FGA");
  expect(scale).toHaveTextContent("Benchmark · FG% higher");
  expect(
    [...scale.querySelectorAll<HTMLElement>(".barTrack span")].map(
      (b) => b.style.width,
    ),
  ).toEqual(["40%", "50%"]);
  expect(screen.getByText("Selected minus Benchmark")).toBeVisible();
  expect(screen.getByText("2024–25 Regular Season")).toBeVisible();
  expect(screen.getAllByText("40.0%")).toHaveLength(1);
  expect(screen.getByText("−10.0 pp")).toBeVisible();
  result.rows[0].values["total.total_fga"] = null;
  rerender(
    <StudyHeadline result={result} wording="Compare" style="Comparison" />,
  );
  expect(screen.queryByLabelText("Common scale")).toBeNull();
  result.rows[0].values["total.total_fga"] = 40;
  rerender(
    <StudyHeadline
      result={{ ...result, complete: false }}
      wording="Compare"
      style="Comparison"
    />,
  );
  expect(screen.queryByLabelText("Common scale")).toBeNull();
});

function frequency(hits: number | null, total: number | null): StudyResult {
  const stage = {
    kind: "summary",
    name: "observations",
    source: "details",
    by: ["team"],
    metrics: [
      { id: "met", op: "sum", column: "success" },
      { id: "eligible", op: "sum", column: "included" },
    ],
    compute: [{ op: "share", id: "share", args: ["met", "eligible"] }],
  };
  const column = { precision: 0, unit: "tests" };
  return {
    request: {
      version: "2",
      stages: [
        {
          name: "details",
          kind: "games",
          season: "2025-26",
          season_type: "Regular Season",
          by: ["team", "game"],
          subject: "team",
          measures: ["total_reb"],
          steps: [{ venue: "road" }],
          compute: [
            {
              id: "success",
              op: "count_if",
              tests: [{ column: "total_reb", op: "ge", value: 45 }],
            },
            {
              id: "included",
              op: "count_if",
              tests: [{ column: "games", op: "eq", value: 1 }],
            },
          ],
        },
        stage,
      ],
    },
    stages: [
      { name: "details", keys: ["team", "game"] },
      { name: stage.name, keys: ["team"] },
    ],
    view: stage.name,
    group_count: 1,
    complete: true,
    membership_complete: true,
    columns: {
      met: { ...column, label: "Matching games" },
      eligible: { ...column, label: "Eligible games" },
      share: { label: "Hit rate", unit: "fraction", precision: 2 },
    },
    rows: [
      {
        keys: { team: 6 },
        labels: { team: "BOS" },
        context: {},
        rate_inputs: {},
        values: {
          met: hits,
          eligible: total,
          share: hits != null && total ? hits / total : null,
        },
        missing: hits == null ? ["met", "share"] : [],
        evidence: {
          uncertain_measures: [],
          value_ranges: {},
          membership_complete: true,
          eligibility_complete: true,
        },
      },
    ],
    notes: [],
  } as unknown as StudyResult;
}

it("keeps both frequency counts and the threshold, distinguishing misses, undefined and missing", () => {
  const { container, rerender } = render(
    <StudyHeadline result={frequency(0, 7)} wording="Question" />,
  );
  expect(container).toHaveTextContent(
    /0.0% Hit rate.*0 Matching games of 7 Eligible games/,
  );
  expect(container).toHaveTextContent("Total rebounds ≥ 45");
  expect(container).not.toHaveTextContent(
    /Games = 1|observations|included|success/,
  );
  rerender(<StudyHeadline result={frequency(0, 0)} wording="Question" />);
  expect(container).toHaveTextContent(
    "No eligible observations · Rate undefined",
  );
  expect(container).not.toHaveTextContent("0.0%");
  rerender(<StudyHeadline result={frequency(null, 7)} wording="Question" />);
  expect(container).toHaveTextContent("Missing");
  expect(container).not.toHaveTextContent(/No eligible|0.0%/);
  const result = frequency(1, 4);
  result.rows = [];
  result.group_count = 0;
  rerender(<StudyHeadline result={result} wording="Question" />);
  expect(container).toHaveTextContent("No qualifying groups");
});

it("keeps the live range, possible entrants and qualification next to a provisional focused rank", () => {
  const r = frequency(1, 4);
  r.request.stages[1].rank = { column: "share", order: "desc", focus_id: 6 };
  r.complete = r.rank_complete = false;
  r.rows[0].evidence.position_complete = false;
  r.rows[0].evidence.rank_range = [2, 4];
  r.possible_entrants = [{ ...r.rows[0], labels: { team: "ATL" } }];
  const { container } = render(<StudyHeadline result={r} wording="Ranking" />);
  expect(container).toHaveTextContent("Provisional rank 2–4");
  expect(container).toHaveTextContent("Possible additions include ATL");
  expect(container).not.toHaveTextContent(/Rank 1|1 team ranked/);
});

it("retains range edges and denominators and never adds details to their subtotals", () => {
  const result = frequency(1, 2);
  const stage = result.request.stages[0];
  if (stage.kind !== "games") throw new Error("Game source required");
  stage.measures = ["wins"];
  stage.compute = [];
  stage.by = ["team", "outcome"];
  stage.bands = [{ id: "score", stat: "pts", cuts: [100] }];
  stage.subtotals = ["outcome"];
  result.request.stages = [stage];
  result.view = stage.name;
  result.columns = {
    games: { ...result.columns.met, label: "Games", unit: "games" },
    wins: { ...result.columns.met, label: "Wins", unit: "wins" },
  };
  result.rows = [true, false].flatMap((subtotal) =>
    ["< 100", "≥ 100"].map((score, i) => ({
      ...result.rows[0],
      context: { subtotal },
      keys: { team: 1, score, outcome: subtotal ? "All" : "W" },
      labels: { team: "BOS", score, outcome: subtotal ? "All" : "W" },
      values: { wins: 1, games: subtotal ? 5 + i : 1 },
    })),
  );
  result.group_count = result.rows.length;
  const { container } = render(
    <StudyHeadline result={result} wording="Details" />,
  );
  expect(container).toHaveTextContent(/2 ranges.*< 100.*5 GP.*≥ 100.*6 GP/);
  expect(container).not.toHaveTextContent("1 GP");
  expect(evidence(result).grid.rows).toHaveLength(4);
});
