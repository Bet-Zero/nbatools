import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import type { GameStage, StudyResult, StudyRow } from "../../api/study";
import { previousFocus, studyIdentities } from "../../lib/studies";
import { orderedGroups } from "../../lib/groupDisplay";
import { planStudy } from "./presentation";
import { copyCard } from "./snapshot";
import StudyHeadline from "./StudyHeadline";

const players = {
  kind: "games",
  name: "sample",
  by: ["player"],
  season: "2025-26",
  season_type: "Regular Season",
} as const;
function sample(
  stage: GameStage,
  data: Record<string, number>[],
  units: Record<string, string> = {},
) {
  const rows: StudyRow[] = data.map((values, i) => ({
    keys: { player: i + 1 },
    labels: { player: i ? "Bo Hill" : "Ray Lake" },
    values,
    rate_inputs: {},
    missing: [],
    context: {},
    rank: stage.rank ? i + 1 : null,
    tied: stage.rank ? 1 : null,
    evidence: {
      eligibility_complete: true,
      membership_complete: true,
      uncertain_measures: [],
      value_ranges: {},
      verified_rank: stage.rank ? i + 1 : null,
      verified_tied: stage.rank ? 1 : null,
      position_complete: stage.rank ? true : null,
      ties_complete: stage.rank ? true : null,
      rank_range: null,
    },
  }));
  const r = {
    request: { version: "2", stages: [stage] },
    definition_version: "2.1",
    generation: "verified",
    view: stage.name,
    complete: true,
    membership_complete: true,
    rank_complete: stage.rank ? true : null,
    group_count: data.length,
    offset: 0,
    has_more: false,
    stages: [
      {
        ...stage,
        complete: true,
        membership_complete: true,
        keys: ["player"],
        groups: data.length,
        excluded: {},
        notes: [],
      },
    ],
    columns: Object.fromEntries(
      Object.keys(data[0]).map((k) => [
        k,
        {
          label: k,
          unit:
            units[k] ??
            (k.startsWith("avg_") ? k.slice(4).toUpperCase() + "/G" : "games"),
          precision: k === "games" ? 0 : 2,
          dimension: k,
        },
      ]),
    ),
    rows,
    notes: [],
    possible_entrants: [],
  } as unknown as StudyResult;
  return r;
}
function meeting() {
  const r = sample(
    {
      ...players,
      by: ["player"],
      opposed: true,
      player_ids: [2, 1],
      measures: ["avg_pts", "avg_reb", "avg_ast", "fg_pct"],
    },
    [
      { games: 6, avg_pts: 101 / 6, avg_reb: 7, avg_ast: 3, fg_pct: 0.5 },
      { games: 6, avg_pts: 111 / 6, avg_reb: 10 / 6, avg_ast: 6, fg_pct: 0.4 },
    ],
    { fg_pct: "fraction" },
  );
  r.rows[0].rate_inputs.fg_pct = [40, 80];
  r.rows[1].rate_inputs.fg_pct = [32, 80];
  return r;
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "names both opponents in requested order and explains opposing appearances in %s",
  (style) => {
    const result = meeting();
    const plan = planStudy(result);
    const { container } = render(
      <StudyHeadline result={result} style={style} wording="private" />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/Bo Hill.*18.5.*PPG.*Ray Lake.*16.8.*PPG/);
      expect(el).toHaveTextContent(/faced each other in 6 games/);
      expect(el).not.toHaveTextContent(
        /opposing appearances only|private|shared minutes/,
      );
      if (style !== "Minimal")
        expect(el).toHaveTextContent(/1.7.*RPG.*6.0.*APG/);
      if (style === "Context") expect(el).toHaveTextContent(/40.0%.*FG/);
    }
    expect(plan.standalone).toMatch(/Bo Hill.*18.5.*Ray Lake.*16.8/);
  },
);
it("retains the opponent name in the selected player's log without importing an old value or a different season", () => {
  const r = meeting(),
    selected = {
      ...r,
      drill: 0,
      rows: r.rows.slice(0, 1),
      support: { count: 6, records: [], linked_groups: 0, links: [] },
    };
  const label = previousFocus(selected, r);
  expect(label).toEqual({ keys: { player: 2 }, labels: { player: "Bo Hill" } });
  const view = planStudy(selected, studyIdentities(selected, label));
  expect(view.story?.sentence).toMatch(/Ray Lake.*6 games against Bo Hill/);
  expect(view.standalone).toContain("Bo Hill");
  expect(
    previousFocus({ ...selected, generation: "changed" }, r),
  ).toBeUndefined();
  expect(planStudy(selected).story).toBeUndefined();
});
it("does not infer meetings, a common sample or a second identity from a row count", () => {
  for (const alter of [
    (r: StudyResult) => {
      (r.request.stages[0] as GameStage).opposed = false;
    },
    (r: StudyResult) => {
      r.rows[0].keys.player = 2;
    },
    (r: StudyResult) => {
      r.rows[0].values.games = 4;
    },
    (r: StudyResult) => {
      r.rows[1].evidence.membership_complete = false;
    },
    (r: StudyResult) => {
      r.has_more = true;
    },
  ]) {
    const r = meeting();
    alter(r);
    expect(planStudy(r).story?.sides).toBeUndefined();
  }
});

it("keeps the table in question order without mutating drill positions or overriding a user's sort", () => {
  const r = meeting();
  const displayed = orderedGroups(r);
  if (!("view" in displayed)) throw Error("study");
  expect(displayed.rows).toEqual([r.rows[1], r.rows[0]]);
  expect(displayed.rows.map((row) => r.rows.indexOf(row))).toEqual([1, 0]);
  expect(r.rows[0].labels.player).toBe("Ray Lake");
  const sorted = { ...r, order_by: "-avg_pts" };
  expect(orderedGroups(sorted)).toBe(sorted);
});
it("distinguishes no opposing appearances, a failed minimum and incomplete evidence without raw IDs", () => {
  const r = meeting(),
    stage = r.request.stages[0] as GameStage;
  const names = r.rows;
  r.rows = [];
  r.group_count = 0;
  const plan = planStudy(r, names);
  expect(plan.story?.sentence).toMatch(
    /Bo Hill and Ray Lake did not play against each other/,
  );
  expect(planStudy(r).story?.sentence).toMatch(
    /did not play against each other/,
  );
  stage.minimums = [{ by: ["player"], stat: "games", minimum: 3 }];
  expect(planStudy(r, names).story?.sentence).toMatch(/fewer than 3 games/);
  expect(planStudy(r, names).story?.value).toBe("<3");
  r.complete = false;
  expect(planStudy(r, names).story).toBeUndefined();
});
