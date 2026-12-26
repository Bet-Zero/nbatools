import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import type { GameStage, StudyResult } from "../../api/study";
import { planStudy } from "./presentation";
import { studyColumns } from "./studyCard";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";

function rate() {
  const stage: GameStage = {
    kind: "games",
    name: "sample",
    season: "2025-26",
    season_type: "Regular Season",
    by: ["player"],
    player_ids: [9],
    measures: ["total_pts", "total_minutes"],
    compute: [
      {
        id: "pace_base",
        op: "per_minute",
        args: ["total_pts", "total_minutes"],
      },
      { id: "normalized", op: "product", args: ["pace_base", 36] },
    ],
  };
  const r = {
    request: { version: "2", stages: [stage] },
    view: stage.name,
    stages: [
      { ...stage, keys: ["player"], complete: true, membership_complete: true },
    ],
    group_count: 1,
    offset: 0,
    has_more: false,
    complete: true,
    membership_complete: true,
    rank_complete: null,
    notes: [],
    columns: {
      games: { label: "Games", unit: "games", precision: 0 },
      total_pts: { label: "Total points", unit: "PTS", precision: 0 },
      total_minutes: { label: "Minutes", unit: "min", precision: 2 },
      pace_base: { label: "pace_base", unit: "PTS/min", precision: 4 },
      normalized: { label: "normalized", unit: "PTS/36 min", precision: 3 },
    },
    rows: [
      {
        keys: { player: 9 },
        labels: { player: "Rae Hill" },
        context: {},
        rate_inputs: {},
        missing: [],
        values: {
          games: 74,
          total_pts: 1927,
          total_minutes: 2595,
          pace_base: 1927 / 2595,
          normalized: (1927 / 2595) * 36,
        },
        evidence: {
          eligibility_complete: true,
          membership_complete: true,
          uncertain_measures: [],
          value_ranges: {},
        },
      },
    ],
  } as unknown as StudyResult;
  return { r, stage };
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps the scaled result on the %s card and in the exported card and table",
  (style) => {
    const { r } = rate();
    const plan = planStudy(r);
    expect(plan.keys[0]).toBe("normalized");
    const { container } = render(
      <StudyHeadline
        result={r}
        plan={plan}
        style={style}
        wording="Points per 36 minutes"
      />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent("26.733");
      expect(card).toHaveTextContent("PTS/36 min");
      expect(card).not.toHaveTextContent("0.7426");
    }
    expect(studyColumns(r).slice(0, 2)).toEqual(["games", "normalized"]);
    expect(new Set(studyColumns(r))).toEqual(new Set(Object.keys(r.columns)));
    const grid = evidence(r, undefined, plan).grid;
    expect(grid.columns.find((c) => c.featured)?.name).toBe("PTS/36 min");
    expect(grid.rows[0]).toContain("26.733");
  },
);

it("respects the rank even when it selects an intermediate result and keeps the unscaled basis when requested", () => {
  const { r, stage } = rate();
  stage.rank = { column: "pace_base", order: "desc" };
  expect(studyColumns(r)[1]).toBe("pace_base");
  delete stage.rank;
  stage.compute!.pop();
  delete r.columns.normalized;
  expect(planStudy(r).keys).toEqual(["pace_base"]);
});

it("keeps independent outputs ahead of a chain's inputs, even through a later derived step", () => {
  const { r, stage } = rate();
  stage.measures.push("avg_reb", "total_tov");
  r.columns.avg_reb = {
    label: "Rebounds per game",
    unit: "REB/G",
    precision: 2,
    dimension: "REB/G",
  };
  r.columns.total_tov = {
    ...r.columns.total_pts,
    label: "Turnovers",
    unit: "TOV",
  };
  r.columns.efficiency = {
    ...r.columns.total_pts,
    label: "Efficiency",
    unit: "PTS/TOV",
  };
  stage.compute!.push({
    id: "efficiency",
    op: "ratio",
    args: ["total_pts", "total_tov"],
  });
  r.request.stages.push({ name: "result", kind: "derive", source: stage.name });
  r.view = "result";
  expect(studyColumns(r).slice(0, 4)).toEqual([
    "games",
    "normalized",
    "efficiency",
    "avg_reb",
  ]);
  r.order_by = "-total_pts";
  expect(studyColumns(r)[1]).toBe("normalized");
});

it("keeps an uncertain output and its range instead of substituting a certain input", () => {
  const { r } = rate();
  r.complete = false;
  r.rows[0].evidence.uncertain_measures = ["normalized"];
  r.rows[0].evidence.value_ranges.normalized = [24, 28];
  const { container } = render(
    <StudyHeadline result={r} wording="Points per 36 minutes" />,
  );
  expect(container).toHaveTextContent(/24.*28/);
  expect(container).not.toHaveTextContent("0.7426");
});
