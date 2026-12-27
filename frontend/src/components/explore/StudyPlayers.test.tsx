import SourceRecord from "../study/SourceRecord";
import type { Game } from "../../api/search";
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

function shares() {
  const stage: GameStage = {
    ...players,
    by: ["player"],
    steps: [{ wl: "W" }],
    measures: ["total_pts", "total_team_pts", "total_minutes"],
    minimums: [{ by: ["player"], minimum: 8, stat: "games" }],
    compute: [
      { op: "share", id: "portion", args: ["total_pts", "total_team_pts"] },
      { op: "per_minute", id: "rate", args: ["total_pts", "total_minutes"] },
    ],
    rank: { column: "portion", order: "desc", top: 2 },
  };
  const r = sample(
    stage,
    [
      {
        games: 10,
        total_pts: 255,
        total_team_pts: 1000,
        total_minutes: 300,
        portion: 0.255,
        rate: 0.85,
      },
      {
        games: 10,
        total_pts: 245,
        total_team_pts: 1000,
        total_minutes: 350,
        portion: 0.245,
        rate: 0.7,
      },
    ],
    {
      portion: "fraction",
      rate: "PTS/min",
      total_minutes: "min",
      total_pts: "PTS",
      total_team_pts: "PTS",
    },
  );
  return { r, stage };
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps share and per-minute outputs ahead of inputs in %s",
  (style) => {
    const { r } = shares();
    const { container } = render(
      <StudyHeadline result={r} style={style} wording="private prompt" />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(/Ray Lake.*25.5%.*0.85.*PTS\/min/);
      expect(card).toHaveTextContent(/255 of 1,000 team points.*10 wins/);
      expect(card).toHaveTextContent(/Minimum 8 wins/);
      expect(card).not.toHaveTextContent(
        /portion|total_team_pts|private prompt/,
      );
    }
  },
);
it("does not turn a different denominator, a tie or an unverified sample into a scoring leader", () => {
  for (const mutate of [
    (r: StudyResult) => {
      r.rows[0].tied = 2;
    },
    (r: StudyResult) => {
      r.rows[0].values.total_team_pts = 0;
    },
    (r: StudyResult) => {
      r.rows[0].evidence.uncertain_measures = ["portion"];
    },
    (r: StudyResult) => {
      r.rows[0].values.games = 7;
    },
    (r: StudyResult) => {
      r.request.stages[0].compute![0].args![1] = "total_minutes";
    },
  ]) {
    const { r } = shares();
    mutate(r);
    expect(planStudy(r).story).toBeUndefined();
  }
});
it("distinguishes a verified rate from the uncertain position of that player at the cutoff", () => {
  const stage: GameStage = {
    ...players,
    by: ["player"],
    measures: ["total_stl", "total_minutes"],
    compute: [
      { op: "per_minute", id: "per", args: ["total_stl", "total_minutes"] },
      { op: "product", id: "scaled", args: ["per", 48] },
    ],
    having: [{ column: "total_minutes", op: "ge", value: 900 }],
    rank: { column: "scaled", order: "desc", top: 2 },
  };
  const r = sample(
    stage,
    [{ games: 46, total_stl: 75, total_minutes: 1200, per: 0.0625, scaled: 3 }],
    {
      total_stl: "STL",
      total_minutes: "min",
      per: "STL/min",
      scaled: "STL/48 min",
    },
  );
  r.complete = r.membership_complete = r.rank_complete = false;
  const [row] = r.rows;
  row.rank = row.tied = null;
  Object.assign(row.evidence, {
    position_complete: false,
    membership_complete: false,
    ties_complete: false,
    rank_range: [1, 6],
  });
  r.additional_possible_groups = 5;
  r.possible_entrants = [
    { keys: { player: 23 }, labels: { player: "Gem Tate" } },
  ];
  r.notes = ["Unverified rounded zeros cannot supply playing time."];
  const plan = planStudy(r);
  const { container } = render(
    <StudyHeadline result={r} style="Classic" wording="private" />,
  );
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent(
      /No confirmed leader.*Ray Lake.*3.*STL\/48 min/i,
    );
    expect(el).toHaveTextContent(/Provisional rank 1–6.*Ties uncertain/);
    expect(el).toHaveTextContent(/75 steals.*1,200 minutes.*46 games/);
    expect(el).toHaveTextContent(/Minimum 900 total minutes/);
    expect(el).not.toHaveTextContent(/#1|led the|wins the|scaled/);
  }
  expect(plan.standalone).toContain("1–6");
  row.evidence.uncertain_measures = ["scaled"];
  expect(planStudy(r).story).toBeUndefined();
  row.evidence.uncertain_measures = [];
  row.evidence.eligibility_complete = false;
  expect(planStudy(r).story).toBeUndefined();
});

it("shows the evidence for each rate before unrelated box statistics", () => {
  const game = {
    game_id: "12",
    pts: 19,
    reb: 6,
    ast: 4,
    stats: {
      pts: 19,
      ast: 4,
      reb: 6,
      team_pts: 102,
      minutes: 24,
      stl: 3,
      blk: 0,
      fgm: 9,
      fga: 17,
    },
  } as unknown as Game;
  for (const [measures, match] of [
    [["total_stl", "total_minutes"], /3 STL · 24\.0 MIN/],
    [["total_blk", "total_minutes"], /0 BLK · 24\.0 MIN/],
    [
      ["total_pts", "total_team_pts", "total_minutes"],
      /19 PTS · 102 Team PTS · 24\.0 MIN/,
    ],
    [["fg_pct", "total_fga"], /9 FGM · 17 FGA/],
  ] as const) {
    const stage: GameStage = {
      ...players,
      by: ["player"],
      measures: [...measures],
    };
    const { container } = render(
      <SourceRecord
        record={{ stage: stage.name, game }}
        game={game}
        stage={stage}
      />,
    );
    expect(container.querySelector("div:nth-of-type(2)")).toHaveTextContent(
      match,
    );
  }
});
