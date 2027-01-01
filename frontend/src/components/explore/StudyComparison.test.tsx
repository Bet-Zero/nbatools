import { render } from "@testing-library/react";
import { it, expect } from "vitest";
import type {
  GameStage,
  MatchStage,
  StudyResult,
  StudyRow,
  SummaryStage,
} from "../../api/study";
import { comparisonEvidence } from "./studyPair";
import { planStudy } from "./presentation";
import { studyColumns } from "./studyCard";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
import StudyHeadline from "./StudyHeadline";

function league() {
  const player: GameStage = {
    name: "part",
    kind: "games",
    season: "2025-26",
    season_type: "Regular Season",
    player_ids: [123],
    by: ["player"],
    measures: ["fg_pct", "total_fga"],
  };
  const all: GameStage = { ...player, name: "field", player_ids: undefined };
  const baseline: SummaryStage = {
    kind: "summary",
    name: "mean",
    source: all.name,
    by: [],
    metrics: [
      { id: "rate", op: "mean", column: "fg_pct", weight: "total_fga" },
      { id: "total_fga", op: "sum", column: "total_fga" },
    ],
  };
  const pair: MatchStage = {
    kind: "match",
    name: "joined",
    mode: "benchmark",
    left: "part",
    right: "mean",
    on: [],
    compute: [
      { id: "edge", op: "difference", args: ["part.fg_pct", "mean.rate"] },
    ],
  };
  const stages = [player, all, baseline, pair];
  const row: StudyRow = {
    keys: { player: 123 },
    labels: { player: "Rae Hill" },
    context: {},
    values: {
      "part.games": 19,
      "part.fg_pct": 0.375,
      "part.total_fga": 40,
      "mean.rate": 0.4175,
      "mean.total_fga": 400,
      edge: -4.25,
    },
    rate_inputs: { "part.fg_pct": [15, 40] },
    missing: [],
    rank: null,
    tied: null,
    evidence: {
      membership_complete: true,
      eligibility_complete: true,
      uncertain_measures: [],
      position_complete: null,
      ties_complete: null,
      rank_range: null,
      verified_rank: null,
      verified_tied: null,
      value_ranges: {},
    },
  };
  const col = (label: string, unit: string) => ({ unit, label, precision: 2 });
  const r = {
    request: { version: "2", stages },
    view: "joined",
    complete: true,
    membership_complete: true,
    rank_complete: null,
    group_count: 1,
    offset: 0,
    has_more: false,
    stages: stages.map((s) => ({
      name: s.name,
      kind: s.kind,
      keys: ["player"],
      complete: true,
      membership_complete: true,
      excluded: {},
    })),
    rows: [row],
    notes: [],
    columns: {
      "part.games": col("Games", "games"),
      "part.fg_pct": { ...col("FG%", "fraction"), denominator: "fga" },
      "part.total_fga": col("Total field goal attempts", "FGA"),
      "mean.rate": col("rate", "fraction"),
      "mean.total_fga": col("total_fga", "FGA"),
      edge: col("edge", "percentage points"),
    },
  } as unknown as StudyResult;
  return { r, row, player, all, pair, baseline };
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "puts a player's rate and the pooled rate ahead of attempts in %s and the graphic",
  (style) => {
    const { r } = league();
    const plan = planStudy(r);
    const { container } = render(
      <StudyHeadline
        result={r}
        plan={plan}
        wording="private prompt"
        style={style}
      />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/Rae Hill.*19 games.*37.5%.*League.*41.8%/);
      expect(el).toHaveTextContent("FG%");
      expect(el).toHaveTextContent(/4.3 percentage points below/);
      expect(el).not.toHaveTextContent(
        /private prompt|global benchmark|Selected minus|→/,
      );
    }
    expect(studyColumns(r).slice(0, 3)).toEqual([
      "part.games",
      "part.fg_pct",
      "mean.rate",
    ]);
    expect(
      evidence(r)
        .grid.columns.slice(0, 4)
        .map((c) => c.name),
    ).toEqual(["Player", "GP", "FG%", "League FG%"]);
    expect(plan.standalone).toMatch(/Rae Hill.*37.5%.*41.8%/);
  },
);
it("uses the supplied difference at source precision, including a tiny gap and a true tie", () => {
  const { r, row } = league();
  row.values["mean.total_fga"] = 100000;
  row.values["mean.rate"] = 0.37501;
  row.values.edge = -0.001;
  expect(planStudy(r).story?.sentence).toMatch(
    /less than 0.01 percentage points below/,
  );
  row.values["mean.rate"] = 0.375;
  row.values.edge = 0;
  expect(planStudy(r).story?.sentence).toMatch(/matched/);
});
it("never names a restricted, mismatched, missing or unresolved sample as the league", () => {
  for (const change of [
    (x: ReturnType<typeof league>) => {
      x.all.team_ids = [71];
    },
    (x: ReturnType<typeof league>) => {
      x.all.season = "2022-23";
    },
    (x: ReturnType<typeof league>) => {
      x.row.values["mean.total_fga"] = 0;
    },
    (x: ReturnType<typeof league>) => {
      x.row.missing = ["mean.rate"];
    },
    (x: ReturnType<typeof league>) => {
      x.row.evidence.uncertain_measures = ["edge"];
    },
    (x: ReturnType<typeof league>) => {
      x.r.complete = false;
    },
    (x: ReturnType<typeof league>) => {
      x.baseline.metrics[0].weight = "games";
    },
    (x: ReturnType<typeof league>) => {
      x.pair.compute![0].op = "change";
    },
  ]) {
    const x = league();
    change(x);
    expect(planStudy(x.r).story?.sentence || "").not.toMatch(/league/i);
  }
});

it("names both samples in source order and keeps distinct positions distinct on screen and in exported tables", () => {
  const { r, row, pair } = league();
  const a: GameStage = {
    name: "home",
    kind: "games",
    season: "2025-26",
    season_type: "Regular Season",
    steps: [{ venue: "home" }],
    by: ["player"],
    measures: ["avg_ast"],
    minimums: [{ stat: "games", by: ["player"], minimum: 5 }],
  };
  const b: GameStage = { ...a, name: "road", steps: [{ venue: "away" }] };
  Object.assign(pair, {
    left: "road",
    right: "home",
    on: ["player"],
    mode: "pair",
    rank: { column: "gap", order: "desc", top: 2 },
    having: [{ column: "gap", op: "gt", value: 0 }],
    compute: [
      { id: "gap", op: "difference", args: ["home.avg_ast", "road.avg_ast"] },
    ],
  });
  r.request.stages = [b, a, pair];
  r.stages.splice(0, 1);
  r.stages.forEach((s, i) => (s.name = r.request.stages[i].name));
  r.group_count = 2;
  r.rank_complete = true;
  r.rows = [1, 2].map((i) => ({
    ...row,
    rank: i,
    tied: 1,
    keys: { player: i },
    labels: { player: "Player " + i },
    values: {
      "home.games": i === 1 ? 8 : 9,
      "road.games": 10,
      "home.avg_ast": i === 1 ? 41 / 8 : 46 / 9,
      "road.avg_ast": 3,
      gap: (i === 1 ? 41 / 8 : 46 / 9) - 3,
    },
    evidence: {
      ...row.evidence,
      position_complete: true,
      ties_complete: true,
      verified_rank: i,
      verified_tied: 1,
    },
  }));
  r.columns = Object.fromEntries(
    Object.keys(r.rows[0].values).map((k) => [
      k,
      {
        unit: k.endsWith("games") ? "games" : "AST/G",
        label: k,
        precision: 3,
        dimension: k,
      },
    ]),
  );
  const { container } = render(
    <StudyHeadline result={r} style="Classic" wording="private prompt" />,
  );
  expect(container).toHaveTextContent(
    /Player 1.*\+2.13.*APG.*5.1 assists in 8 home games.*3.0 in 10 road games.*Minimum 5 games in each sample/,
  );
  expect(evidence(r).grid.rows.map((values) => values[2])).toEqual([
    "2.13",
    "2.11",
  ]);
  const focus = {
    ...r,
    drill: 1,
    offset: 5,
    rows: r.rows.slice(1),
    support: { count: 19, records: [], links: [], linked_groups: 2 },
  };
  expect(planStudy(focus).story?.heading).toMatch(
    /^#2 · Home games vs road games/,
  );
  expect(planStudy(focus).story?.sentence).toMatch(
    /Player 2.*9 home games.*10 road games/,
  );
  expect(planStudy({ ...focus, drill: null }).story).toBeUndefined();
  r.rows[0].evidence.ties_complete = false;
  expect(planStudy(r).story).toBeUndefined();
});

it("keeps the two sample sizes when paging from the player into league records", () => {
  const { r } = league();
  r.drill = 0;
  r.has_more = true;
  r.support = { count: 119, records: [], links: [], linked_groups: 11 };
  for (const offset of [0, 75]) {
    expect(
      planStudy({ ...r, offset }).story?.sides?.map((x) => x.count),
    ).toEqual(["19 games", "400 attempts"]);
  }
  const evidence = comparisonEvidence(r);
  expect(evidence?.note).toMatch(/19 games for Rae Hill.*league/);
  expect(evidence?.label("field", 123)).toBe("League");
  expect(evidence?.label("part", 123)).toBe("Player");
  r.support.scope = "One possible log";
  expect(comparisonEvidence(r)).toBeUndefined();
  expect(planStudy(r).story).toBeUndefined();
});

function uncertainLeague(ranked = false) {
  const parts = league();
  const { r, row, pair } = parts;
  row.club = {
    team_abbr: "LAL",
    team_id: 1610612747,
    first_season: "2025-26",
    last_season: "2025-26",
  };
  r.generation = "test";
  r.complete = false;
  if (ranked) {
    pair.rank = { column: "edge", order: "desc", top: 1 };
    r.rank_complete = true;
    row.rank =
      row.tied =
      row.evidence.verified_rank =
      row.evidence.verified_tied =
        1;
    row.evidence.position_complete = row.evidence.ties_complete = true;
    r.stages.at(-1)!.rank_complete = true;
  }
  for (const stage of r.stages.slice(1)) stage.complete = false;
  const bands: Record<string, [number, number]> = {
    "mean.rate": [0.371, 0.372],
    "mean.total_fga": [400, 405],
    edge: [0.3, 0.4],
  };
  row.evidence.uncertain_measures = Object.keys(bands);
  row.evidence.value_ranges = bands;
  for (const k in bands) row.values[k] = null;
  r.notes = [
    "Unfamiliar warning",
    "Redrafted input caveat",
    "Further explanation",
  ];
  r.note_info = [
    null,
    { code: "unresolved_stage", key: "field" },
    { code: "marked_values" },
  ];
  return parts;
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "uses both bounded operands without exposing a stage or losing the participant on %s",
  (style) => {
    for (const ranked of [false, true]) {
      const { r } = uncertainLeague(ranked);
      const plan = planStudy(r);
      const { container } = render(
        <StudyHeadline plan={plan} result={r} style={style} wording="prompt" />,
      );
      for (const el of [container, copyCard(container)]) {
        expect(el).toHaveTextContent(/Rae Hill/);
        expect(el).toHaveTextContent(/37.5%/);
        expect(el).toHaveTextContent(/37.1%.*37.2%/);
        expect(el).toHaveTextContent(/0.3.*0.4.*(pp|percentage points)/i);
        expect(el).toHaveTextContent(/19 games/);
        expect(el).toHaveTextContent(/(may change|uncertain|provisional)/i);
        if (ranked)
          expect(el).toHaveTextContent(/(first place|rank) confirmed/i);
        expect(el).toHaveTextContent(/Unfamiliar warning/);
        expect(el).not.toHaveTextContent(
          /Redrafted|Further explanation|prompt|benchmark|stages|Selected minus|→/i,
        );
      }
      expect(evidence(r, undefined, plan).wording).toMatch(
        /Rae Hill.*league.*37.5%/i,
      );
      expect(container.querySelector("[data-initials]")).toHaveAttribute(
        "data-team",
        "LAL",
      );
    }
  },
);
it("does not accept mismatched limits, unresolved membership or an unverified position as proof", () => {
  for (const corrupt of [
    ({ row }: ReturnType<typeof league>) =>
      (row.evidence.value_ranges.edge = [0.4, 0.5]),
    ({ row }: ReturnType<typeof league>) =>
      (row.evidence.value_ranges["mean.rate"] = [0.373, 0.371]),
    ({ row }: ReturnType<typeof league>) =>
      (row.evidence.value_ranges["mean.total_fga"] = [0, 405]),
    ({ row }: ReturnType<typeof league>) =>
      (row.evidence.position_complete = false),
    ({ row }: ReturnType<typeof league>) =>
      (row.evidence.eligibility_complete = false),
    ({ r }: ReturnType<typeof league>) => (r.membership_complete = false),
    ({ row }: ReturnType<typeof league>) =>
      (row.rate_inputs["part.fg_pct"] = [17, 40]),
  ]) {
    const parts = uncertainLeague(true);
    corrupt(parts);
    expect(planStudy(parts.r).story).toBeUndefined();
  }
});
it("respects settled upstream exclusions, keeps one win separate from the whole season and flags its size", () => {
  const { r, player, all, row, pair } = league();
  player.steps = [{ wl: "W" }];
  player.measures = all.measures = ["avg_pts"];
  player.player_ids = undefined;
  pair.on = ["player"];
  pair.right = all.name;
  pair.rank = { column: "edge", order: "desc", top: 3 };
  pair.compute![0].args = ["part.avg_pts", "field.avg_pts"];
  r.request.stages = [player, all, pair];
  r.stages.splice(2, 1);
  r.stages[0].complete = false;
  r.notes = ["Different settled wording"];
  r.note_info = [{ code: "settled_stage", key: player.name }];
  r.rank_complete = true;
  row.rank =
    row.tied =
    row.evidence.verified_rank =
    row.evidence.verified_tied =
      1;
  row.evidence.position_complete = row.evidence.ties_complete = true;
  row.values = {
    "part.games": 1,
    "part.avg_pts": 26,
    "field.games": 13,
    "field.avg_pts": 154 / 13,
    edge: 26 - 154 / 13,
  };
  row.rate_inputs = {};
  r.columns = Object.fromEntries(
    Object.keys(row.values).map((k) => [
      k,
      {
        unit: k.endsWith("games") ? "games" : "PTS/G",
        label: k,
        precision: 2,
        dimension: k,
      },
    ]),
  );
  const { container } = render(<StudyHeadline result={r} wording="prompt" />);
  expect(container).toHaveTextContent(
    /Rae Hill.*\+14.2.*PPG.*scored 26 points in 1 win.*11.8.*13 games.*small sample/i,
  );
  r.note_info = [null];
  expect(planStudy(r).story).toBeUndefined();
});
