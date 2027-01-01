import SourceRecord from "../study/SourceRecord";
import type { Game } from "../../api/search";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import type { GameStage, StudyResult, StudyRow } from "../../api/study";
import { previousFocus, studyIdentities } from "../../lib/studies";
import { orderedGroups } from "../../lib/groupDisplay";
import { evidence } from "./evidence";
import { studyColumns, studyHeader } from "./studyCard";
import { studyLog } from "./studyGames";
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
  r.note_info = [{ code: "player_clock" }];
  r.notes = ["Unverified rounded zeros cannot supply playing time."];
  const plan = planStudy(r);
  const { container } = render(
    <StudyHeadline result={r} style="Classic" wording="private" />,
  );
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent(
      /No confirmed leader.*Ray Lake.*3.*STL\/48 min/i,
    );
    expect(el).toHaveTextContent(
      /Highest verified rate.*Rank range 1–6.*Ties uncertain/,
    );
    expect(el).toHaveTextContent(/5 other players.*may miss the minimum/i);
    expect(el).toHaveTextContent(/conservative range/i);
    expect(el).toHaveTextContent("Unverified minutes");
    expect(el).toHaveTextContent("Top 2 provisional");
    expect(el).not.toHaveTextContent(/could rank ahead|Top 2 including ties/);
    expect(el).toHaveTextContent(/75 steals.*1,200 minutes.*46 games/);
    expect(el).toHaveTextContent(/Minimum 900 total minutes/);
    expect(el).not.toHaveTextContent(/#1|led the|wins the|scaled/);
  }
  expect(plan.standalone).toContain("Rank range 1–6");
  expect(evidence(r, undefined, plan).grid.rows[0][1]).toContain(
    "Top 2 spot uncertain",
  );
  expect(evidence(r, undefined, plan).grid.rows[0][0]).toBe("Bounds 1–6");
  delete r.request.stages[0].having;
  expect(planStudy(r).standalone).toContain("5 other players");
  expect(planStudy(r).standalone).not.toContain("could rank ahead");
  r.request.stages[0].rank!.order = "asc";
  expect(planStudy(r).standalone).toContain("Lowest verified rate");
  expect(evidence(r, undefined, plan).grid.rows[0][1]).toContain(
    "Bottom 2 spot uncertain",
  );
  row.evidence.uncertain_measures = ["scaled"];
  expect(planStudy(r).story).toBeUndefined();
  row.evidence.uncertain_measures = [];
  row.evidence.eligibility_complete = false;
  expect(planStudy(r).story).toBeUndefined();
});

function provisionalRates() {
  const stage: GameStage = {
    ...players,
    by: ["player"],
    measures: ["total_ast", "total_minutes"],
    compute: [
      {
        op: "per_minute",
        id: "measured",
        args: ["total_ast", "total_minutes"],
      },
    ],
    minimums: [{ stat: "games", minimum: 20, by: ["player"] }],
    rank: { column: "measured", order: "desc", top: 2 },
  };
  const r = sample(
    stage,
    [
      { games: 44, total_ast: 240, total_minutes: 1200, measured: 0.2 },
      { games: 46, total_ast: 180, total_minutes: 1200, measured: 0.15 },
    ],
    { total_ast: "AST", total_minutes: "min", measured: "AST/min" },
  );
  r.complete = r.membership_complete = r.rank_complete = false;
  r.additional_possible_groups = 8;
  for (const [i, row] of r.rows.entries()) {
    row.rank = row.tied = null;
    Object.assign(row.evidence, {
      position_complete: false,
      membership_complete: false,
      ties_complete: false,
      rank_range: [i + 1, i + 9],
    });
  }
  return r;
}
it.each(["Classic", "Context", "Minimal", "Comparison"])(
  "gives the whole requested short field equal weight when the verified rates have uncertain ranks in %s",
  (style) => {
    const r = provisionalRates();
    r.rows.reverse();
    const rankNote =
      style === "Classic"
        ? "Showing the top 2 ranks on verified inputs. Ranks, ties or membership may change."
        : "The provisional order and membership could change.";
    r.note_info = [
      ...(r.note_info ?? r.notes.map(() => null)),
      { code: "provisional_rank", key: r.view, count: 2 },
      { code: "player_clock" },
    ];
    r.notes.push(rankNote);
    r.notes.push("Unverified rounded zeros cannot supply playing time.");
    const { container } = render(
      <StudyHeadline result={r} style={style} wording="private" />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(
        /No confirmed leader.*Provisional top 2.*AST\/min/i,
      );
      expect(card).toHaveTextContent(
        /Ray Lake.*44 games.*rank range 1–9.*0\.2.*Bo Hill.*46 games.*rank range 2–10.*0\.15/i,
      );
      expect(card).toHaveTextContent(/highest verified rate/i);
      expect(card).toHaveTextContent("Minimum 20 games");
      expect(card.querySelector(".rateScope")).toHaveTextContent(
        /Minimum 20 games/,
      );
      expect(card).toHaveTextContent(
        /conservative rank ranges.*8 other players.*unverified minutes.*ties/i,
      );
      expect(card).not.toHaveTextContent(/#1|could rank ahead|private/i);
      expect(card.querySelector(".hero img")).toBeNull();
    }
    expect(r.rows[0].labels.player).toBe("Bo Hill");
    expect(planStudy(r).standalone).toMatch(
      /Provisional top 2.*AST\/min.*Minimum 20 games.*No confirmed leader.*Partial coverage.*8 other players.*Unverified minutes/i,
    );
    expect(evidence(r, undefined, planStudy(r))).toMatchObject({
      captionNotes: ["Partial coverage", rankNote],
    });
    for (const info of [
      { code: "provisional_rank", key: r.view, count: 3 },
      { code: "provisional_rank", key: "another", count: 2 },
      null,
    ]) {
      r.note_info[r.notes.indexOf(rankNote)] = info;
      const caption = evidence(r, undefined, planStudy(r));
      expect("captionNotes" in caption && caption.captionNotes).toEqual([
        "Partial coverage",
      ]);
    }
    r.notes = [];
    expect(planStudy(r).standalone).not.toContain("Unverified minutes");
  },
);
it.each([
  [{ wl: "W" }, "Wins"],
  [{ wl: "L" }, "Losses"],
  [{ venue: "away" }, "Road games"],
  [{ venue: "home" }, "Home games"],
] as const)(
  "retains the sample without a GP floor in standalone provisional tables for %s",
  (rule, label) => {
    const r = provisionalRates();
    const stage = r.request.stages[0];
    if (stage.kind !== "games") throw Error("Expected games");
    stage.minimums = [];
    stage.steps = [rule];
    const plan = planStudy(r);
    expect(plan.story?.rates).toBeDefined();
    expect(plan.standalone).toContain(label);
    expect(evidence(r, undefined, plan).wording).toContain(label);
    expect(plan.standalone).not.toContain("Minimum 1 ");
  },
);
it("never fills a short field using a subset, missing rates, uncertain eligibility or an open tie", () => {
  for (const change of [
    (r: StudyResult) => {
      r.has_more = true;
    },
    (r: StudyResult) => {
      r.group_count = 4;
    },
    (r: StudyResult) => {
      r.rows[1].evidence.eligibility_complete = false;
    },
    (r: StudyResult) => {
      r.rows[1].evidence.verified_tied = 2;
    },
    (r: StudyResult) => {
      r.rows[1].evidence.uncertain_measures = ["measured"];
    },
    (r: StudyResult) => {
      r.rows[1].values.total_minutes = 0;
    },
    (r: StudyResult) => {
      r.rows[1].values.games = 2;
    },
    (r: StudyResult) => {
      r.rows[1].keys = r.rows[0].keys;
    },
  ]) {
    const r = provisionalRates();
    change(r);
    expect(planStudy(r).story?.rates).toBeUndefined();
  }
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

function doubles(minimum = 2) {
  const measures = ["avg_pts", "avg_reb", "avg_ast", "avg_stl", "avg_blk"];
  return sample(
    {
      ...players,
      by: ["player"],
      measures,
      minimums: [{ stat: "games", minimum: 21, by: ["player"] }],
      compute: [
        {
          id: "wins",
          op: "count_if",
          tests: measures.map((column) => ({ column, op: "ge", value: 10 })),
        },
      ],
      having: [{ column: "wins", op: "ge", value: minimum }],
      rank: { column: "wins", order: "desc" },
    },
    [
      {
        games: 27,
        avg_pts: 20.123,
        avg_reb: 11.04,
        avg_ast: 12.72,
        avg_stl: 0,
        avg_blk: 1,
        wins: 3,
      },
      ...(minimum === 2
        ? [
            {
              games: 25,
              avg_pts: 8,
              avg_reb: 10.33,
              avg_ast: 11.72,
              avg_stl: 1,
              avg_blk: 1,
              wins: 2,
            },
          ]
        : []),
    ],
    { wins: "tests" },
  );
}
function withCount(source: StudyResult, count: number) {
  source.request.stages.push({
    kind: "summary",
    name: "total",
    source: "sample",
    by: [],
    metrics: [{ op: "distinct", column: "player", id: "n" }],
  });
  source.stages.push({
    ...source.stages[0],
    kind: "summary",
    name: "total",
    groups: 1,
    keys: [],
    parents: ["sample"],
  });
  const other = sample(
    { ...players, by: ["player"], measures: ["avg_pts"] },
    [{ n: count }],
    { n: "players" },
  );
  other.rows[0].keys = {};
  other.rows[0].labels = {};
  return {
    ...other,
    request: source.request,
    stages: source.stages,
    view: "total",
  };
}
it("keeps a distinct count tied to the players behind it, without guessing the names", () => {
  const source = doubles(),
    count = withCount(source, 2);
  for (const result of [source, count]) {
    const story = planStudy(result).story;
    expect(story?.sentence).toMatch(
      /2 players averaged a double-double or better/,
    );
    expect(story?.conditions).toContain("Minimum 21 games");
    expect(story?.identity).toBeUndefined();
  }
  expect(planStudy(count).story?.sourceView).toEqual({
    name: "sample",
    label: "View 2 players",
  });
  expect(studyHeader(source, "wins")).toEqual({ label: "Stats at 10+" });
  const grid = evidence(count, undefined, planStudy(count)).grid;
  expect(grid.columns[0].name).toBe("Season");
  expect(grid.rows[0][0]).toBe("2025–26 Regular Season");
  count.rows[0].values.n = 3;
  expect(planStudy(count).story).toBeUndefined();
});
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "features the actual stat line for a sole qualifying player in %s",
  (style) => {
    const result = doubles(3);
    result.notes = [
      "A minimum of 21 appearances applies.",
      "A late score is still under review.",
    ];
    result.note_info = [{ code: "qualifications" }, null];
    const plan = planStudy(result);
    const { container } = render(
      <StudyHeadline result={result} style={style} wording="private" />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/Ray Lake.*20.1.*PPG.*11.0.*RPG/);
      expect(el).toHaveTextContent(/12.7.*APG/);
      expect(el).toHaveTextContent(/only player to average a triple-double/);
      expect(el).toHaveTextContent("27 games");
      expect(el).toHaveTextContent("Minimum 21 games");
      expect(el).toHaveTextContent("A late score is still under review.");
      expect(el).not.toHaveTextContent(
        /tests|All groups|private|21 appearances/,
      );
    }
    expect(studyLog(result, plan.story)).toMatchObject({ id: 1, total: 27 });
  },
);
it("shows only double-figure averages, including a pair without points, on a selected player", () => {
  const r = doubles();
  r.drill = 1;
  r.rows = r.rows.slice(1);
  r.support = { records: [], count: 25, linked_groups: 0, links: [] };
  expect(planStudy(r).story).toMatchObject({
    line: [
      { value: "10.3", unit: "RPG" },
      { value: "11.7", unit: "APG" },
    ],
    sentence: expect.stringContaining("Bo Hill averaged a double-double"),
  });
});
it("retains exact conditions when a threshold, sample or coverage changes", () => {
  const cases: ((r: StudyResult, s: GameStage) => void)[] = [
    (_, s) => {
      s.compute![0].tests![0].value = 9;
    },
    (_, s) => {
      s.rank!.top = 1;
    },
    (_, s) => {
      s.steps = [{ stat: "ast", min_value: 3 }];
    },
    (r) => {
      r.rows[0].values.avg_ast = 9.99;
    },
    (r) => {
      r.stages[0].membership_complete = false;
    },
    (r) => {
      r.possible_entrants.push(r.rows[0]);
    },
  ];
  for (const mutate of cases) {
    const r = doubles(3);
    mutate(r, r.request.stages[0] as GameStage);
    expect(planStudy(r).story).toBeUndefined();
  }
});
it("opens the verified season player totals directly from a count and keeps the qualifying rule on the list", () => {
  const source = sample(
    {
      ...players,
      by: ["player"],
      measures: ["total_stl"],
      having: [{ column: "total_stl", op: "ge", value: 88 }],
    },
    [
      { games: 68, total_stl: 96 },
      { games: 82, total_stl: 95 },
    ],
    { total_stl: "STL" },
  );
  const count = withCount(source, 2);
  expect(planStudy(count).story?.sourceView).toEqual({
    name: "sample",
    label: "View 2 players",
  });
  expect(planStudy(source).story?.sentence).toContain(
    "2 players had 88+ total steals",
  );
  count.stages[0].additional_possible_groups = 1;
  expect(planStudy(count).story?.sourceView).toBeUndefined();
});

it("does not round a nonqualifying category up to a double-figure average", () => {
  const result = doubles();
  result.rows[1].values.avg_pts = 9.986;
  const table = evidence(result, undefined, planStudy(result)).grid;
  const column = 2 + studyColumns(result).indexOf("avg_pts");
  expect(table.rows[1][column]).toBe("9.99");
  result.rows[1].values.avg_pts = 10;
  expect(planStudy(result).story).toBeUndefined();
});

function cohortResult() {
  const source = sample(
    {
      ...players,
      by: ["player"],
      measures: ["games", "avg_pts"],
      having: [{ column: "games", op: "ge", value: 50 }],
    },
    [
      { games: 58, avg_pts: 21 },
      { games: 74, avg_pts: 20 },
    ],
  );
  const r = withCount(source, 2),
    s = r.request.stages[1];
  if (s.kind !== "summary") throw Error();
  s.metrics = [{ op: "count", id: "n" }];
  Object.assign(r.columns.n, { unit: "rows", dimension: "rows", precision: 0 });
  return { source, s, r };
}
it("counts each qualified identity once with either aggregate, including the member list", () => {
  const { source, r } = cohortResult();
  expect(planStudy(r).story?.sentence).toMatch(/2 players.*50\+ games/);
  expect(planStudy(r).story?.sourceView?.label).toBe("View 2 players");
  expect(studyHeader(r, "n").label).toBe("Players");
  expect(planStudy(source).story?.sentence).toMatch(/2 players.*50\+ games/);
  for (const alter of ["different grain", "more", "membership", "rows"]) {
    const c = structuredClone(r);
    if (alter === "different grain") c.stages[0].keys.push("team");
    if (alter === "more") c.stages[0].additional_possible_groups = 1;
    if (alter === "membership") c.stages[0].membership_complete = false;
    if (alter === "rows") c.rows[0].values.n = 7;
    expect(planStudy(c).story?.sourceView).toBeUndefined();
    expect(planStudy(c).story?.value).toBeUndefined();
  }
});
it("states the unweighted mean, field size and qualification without printing raw result keys", () => {
  const { s, r } = cohortResult();
  s.metrics.unshift({ id: "encoded", column: "avg_pts", op: "mean" });
  r.columns.encoded = {
    unit: "PTS/G",
    label: "encoded",
    precision: 2,
    dimension: "PTS/G",
  };
  r.rows[0].values.encoded = 20.5;
  expect(planStudy(r).story?.sourceView?.label).toBe("View 2 players");
  expect(studyHeader(r, "encoded").label).toMatch(/Mean.*PPG/);
  const t = render(<StudyHeadline result={r} wording="" />).container;
  expect(t).toHaveTextContent(/20\.5.*PPG.*2 players.*50\+ games.*equal/i);
  expect(t).not.toHaveTextContent(/encoded|1 group/i);
  const x = r.rows[0];
  x.values.encoded = null;
  x.evidence.uncertain_measures = ["encoded"];
  x.evidence.value_ranges.encoded = [20.451, 20.452];
  r.complete = false;
  expect(planStudy(r).story?.value).toMatch(/20\.451–20\.452/);
  expect(planStudy(r).story?.coverage).toMatch(
    /Both players qualify.*can change/,
  );
  r.stages[0].membership_complete = false;
  expect(planStudy(r).story?.value).toBeUndefined();
});

it("keeps both possible endpoints together and identifies the weight as an appearance, not an NBA game", () => {
  const { r, s } = cohortResult();
  s.metrics.unshift({
    id: "average",
    column: "avg_pts",
    op: "mean",
    weight: "games",
  });
  r.columns.average = {
    unit: "PTS/G",
    label: "average",
    precision: 2,
    dimension: "PTS/G",
  };
  const row = r.rows[0];
  row.values.average = null;
  row.evidence.value_ranges.average = [20.3311, 20.3312];
  row.evidence.uncertain_measures = ["average"];
  r.complete = false;
  const el = render(<StudyHeadline result={r} wording="" />).container;
  for (const v of [el, copyCard(el)]) {
    expect(v).toHaveTextContent(/20\.3311–20\.3312/);
    expect(v).toHaveTextContent(/Each player appearance carries equal weight/i);
    expect(v).toHaveTextContent(/Both players qualify/i);
  }
});

it.each([2, 3])(
  "keeps the excluded records distinct from the verified qualifier set (%s categories)",
  (n) => {
    const r = doubles(n);
    const stage = r.stages[0];
    stage.rank_complete = true;
    stage.excluded.unresolved = 4;
    stage.notes = r.notes = ["Four ambiguous appearances left out."];
    stage.note_info = r.note_info = [{ code: "excluded_support", count: 4 }];
    const card = () =>
      render(<StudyHeadline result={r} wording="" />).container;
    const el = card();
    for (const view of [el, copyCard(el)]) {
      expect(view).toHaveTextContent(
        /4 unresolved player.game records.*cannot change who qualified/i,
      );
      expect(view).not.toHaveTextContent("Four ambiguous");
    }
    stage.excluded.unresolved = 5;
    expect(card()).toHaveTextContent("Four ambiguous");
    stage.excluded.unresolved = 4;
    for (const prop of [
      "rank_complete",
      "membership_complete",
      "complete",
    ] as const) {
      r[prop] = false;
      expect(card()).not.toHaveTextContent(/cannot change who qualified/);
      r[prop] = true;
    }
    r.note_info = undefined;
    expect(card()).toHaveTextContent("Four ambiguous");
  },
);
