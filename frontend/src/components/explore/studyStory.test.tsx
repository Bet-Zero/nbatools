import { copyCard } from "./snapshot";
import { studyTitle } from "../../lib/studies";
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Stage, StudyResult } from "../../api/study";
import StudyHeadline from "./StudyHeadline";
import { studyStory } from "./studyStory";

const season = {
  season: "2019-20",
  end_season: "2023-24",
  season_type: "Regular Season" as const,
};
const seasons: Stage[] = [
  {
    kind: "ratings",
    name: "opposition",
    ...season,
    measures: ["def_rating"],
    rank: { column: "def_rating", order: "asc", within: ["season"], top: 7 },
  },
  {
    kind: "games",
    ...season,
    name: "successes",
    member: { stage: "opposition", on: { opponent: "team", season: "season" } },
    by: ["player", "season"],
    measures: ["avg_reb", "avg_pts"],
    having: [
      { column: "avg_reb", op: "ge", value: 8.5 },
      { column: "avg_pts", op: "ge", value: 16 },
    ],
    minimums: [{ stat: "games", minimum: 11, by: ["player", "season"] }],
  },
  {
    kind: "summary",
    name: "names",
    source: "successes",
    by: ["player"],
    metrics: [{ id: "times", op: "distinct", column: "season" }],
    rank: { column: "times", order: "desc" },
    having: [{ column: "times", op: "ge", value: 2 }],
  },
];

function example(stages: Stage[], values: Record<string, number | null>[]) {
  return {
    request: { version: "2", stages: structuredClone(stages) },
    view: stages.at(-1)?.name,
    complete: true,
    membership_complete: true,
    rank_complete: true,
    stages: stages.map(({ name, kind }) => ({
      name,
      kind,
      keys: ["player"],
      excluded: {},
    })),
    columns: {
      times: { label: "Times", unit: "seasons", precision: 0 },
      avg_ast: { label: "Assists per game", unit: "AST/G", precision: 2 },
    },
    group_count: values.length,
    offset: 0,
    has_more: false,
    notes: [],
    rows: values.map((value, i) => ({
      keys: { player: i + 1 },
      labels: { player: ["Rae Hill", "Lee Green", "Jules King"][i] },
      values: value,
      rank: 1,
      tied: 1,
      context: {},
      rate_inputs: {},
      missing: [],
      evidence: {
        uncertain_measures: [],
        value_ranges: {},
        membership_complete: true,
        position_complete: true,
        ties_complete: true,
      },
    })),
  } as unknown as StudyResult;
}
it("groups every linked qualifier by its own count using stage references and the actual thresholds", () => {
  const r = example(seasons, [{ times: 3 }, { times: 3 }, { times: 2 }]);
  const { container } = render(
    <StudyHeadline result={r} wording="This is the question." />,
  );
  expect(container).toHaveTextContent("3 players qualified");
  expect(container).toHaveTextContent(
    "Rae Hill and Lee Green each met the mark in 3 seasons. Jules King did it in 2.",
  );
  expect(container).toHaveTextContent(
    "8.5+ RPG and 16+ PPG against each season’s top 7 defenses (including ties) · Minimum 11 games per season",
  );
  expect(container).toHaveTextContent("At least 2 seasons");
  expect(screen.queryByText("This is the question.")).toBeNull();
  expect(studyStory(example(seasons, [{ times: 4 }]))?.unit).toBe(
    "player qualified",
  );
});
it("does not claim completeness from a page or truncate a tie or an unrelated filter", () => {
  const r = example(seasons, [{ times: 5 }, { times: 3 }]);
  expect(studyStory({ ...r, complete: false })).toBeUndefined();
  expect(
    studyStory({ ...r, has_more: true, group_count: 8, offset: 6 }),
  ).toBeUndefined();
  r.rows[0].tied = 3;
  expect(studyStory({ ...r, has_more: true, group_count: 8 })).toBeUndefined();
  const games = r.request.stages[1];
  if (games.kind === "games") games.steps = [{ venue: "away" }];
  expect(studyStory(r)).toBeUndefined();
});

const crossing: Stage[] = [
  {
    name: "rolling",
    kind: "games",
    ...season,
    by: ["player"],
    measures: ["total_reb"],
    window: { mode: "running" },
    having: [{ column: "total_reb", op: "ge", value: 250 }],
    rank: { column: "last_date", order: "asc", top: 1, within: ["player"] },
  },
  {
    name: "first",
    kind: "summary",
    by: ["player"],
    source: "rolling",
    metrics: [{ id: "start", op: "min", column: "last_date" }],
  },
  {
    name: "sample",
    kind: "games",
    ...season,
    by: ["player"],
    measures: ["avg_ast"],
    boundary: {
      stage: "first",
      on: { player: "player" },
      column: "start",
      op: "lt",
    },
  },
];
it("keeps the date and value linked for every alternative, without inventing an exact mean", () => {
  const r = example(crossing, [{ avg_ast: null, games: 7 }]);
  r.complete = false;
  const e = r.rows[0].evidence;
  e.outcomes = [
    { last_date: "2022-01-02", avg_ast: 12 / 7 },
    { last_date: "2022-01-06", avg_ast: 15 / 7 },
  ];
  e.uncertain_measures = ["avg_ast", "last_date"];
  const out = studyStory(r);
  expect(out).toMatchObject({
    heading: "Before reaching 250 rebounds",
    alternatives: [
      { end: "2022-01-02", value: "1.71" },
      { end: "2022-01-06", value: "2.14" },
    ],
  });
  expect(out?.value).toBeUndefined();
  expect(studyStory({ ...r, membership_complete: false })).toBeUndefined();
});
it("distinguishes the crossing game from the next game", () => {
  const r = example(crossing, [{ games: 20, avg_ast: 90 / 20 }]);
  const last = r.request.stages[2];
  r.rows[0].context.boundary_date = "2020-11-09";
  expect(studyStory(r)?.sentence).toContain(
    "2020-11-09. That game is excluded.",
  );
  if (last.kind === "games" && last.boundary) last.boundary.op = "ge";
  expect(studyStory(r)?.sentence).toContain(
    "2020-11-09. That game is included.",
  );
  expect(studyStory(r)?.value).toBe("4.5");
});
it("separates the final outcome, earlier quarter margin, metric and minimum", () => {
  const stages: Stage[] = [
    {
      name: "baseline",
      ...season,
      kind: "games",
      subject: "team",
      period: "Q1",
      measures: ["avg_margin"],
      by: ["team", "game"],
      steps: [{ stat: "margin", max_value: 0, strict_max: true }],
    },
    {
      name: "final",
      ...season,
      kind: "games",
      period: "Q2",
      by: ["player"],
      measures: ["fg_pct"],
      member: { stage: "baseline", on: { team: "team", game: "game" } },
      steps: [{ wl: "L" }],
      minimums: [{ stat: "fga", minimum: 12, by: ["player"] }],
      rank: { order: "desc", column: "fg_pct" },
    },
  ];
  const r = example(stages, [{ fg_pct: 7 / 12, games: 4 }]);
  r.columns.fg_pct = {
    ...r.columns.times,
    label: "FG%",
    unit: "fraction",
    precision: 2,
  };
  r.rows[0].rate_inputs.fg_pct = [7, 12];
  expect(studyStory(r)).toMatchObject({
    value: "58.3%",
    sample: "4 games · 7 of 12 attempts",
    unit: "FG%",
    sentence: "Rae Hill had the highest Q2 FG% in losses after losing Q1.",
    conditions: "Minimum 12 field goal attempts in Q2",
  });
  const warning =
    "Some 2019-20 Regular Season player period totals differ from later game credits for FGA. The affected period is unknown.";
  r.notes = ["Regular season by default.", warning];
  const { container } = render(
    <article>
      <StudyHeadline result={r} wording="Q2 leaders" />
    </article>,
  );
  const card = container.querySelector("article")!;
  for (const view of [card, copyCard(card)]) {
    expect(view).toHaveTextContent(warning);
    expect(view).not.toHaveTextContent("Regular season by default.");
    expect(view).toHaveTextContent("7 of 12 attempts");
  }
  r.rows[0].tied = 2;
  expect(studyStory(r)).toBeUndefined();
  for (const value of [
    r,
    { ...r, rows: [], group_count: 0 },
    { ...r, complete: false, rank_complete: false },
  ]) {
    const view = render(
      <StudyHeadline result={value} wording="Internal stage chain" />,
    ).container;
    expect(view).toHaveTextContent("Q2 FG% in losses after losing Q1");
    expect(view).toHaveTextContent("Minimum 12 field goal attempts in Q2");
    expect(view).not.toHaveTextContent(/Internal stage chain|had the highest/);
    if (!value.rows.length)
      expect(view).toHaveTextContent("No qualifying players");
  }
});

it("tells the selected player's story without counting the drill as the whole field", () => {
  const r = example(seasons, [{ times: 5 }]);
  r.drill = 2;
  r.rows[0].tied = 2;
  r.support = { count: 77, linked_groups: 5, records: [], links: [] };
  expect(studyStory(r)).toMatchObject({
    value: "5",
    unit: "seasons",
    sample: "Tied for rank 1",
    sentence: expect.stringContaining("8.5+ RPG"),
  });
  r.rows[0].evidence.position_complete = false;
  expect(studyStory(r)).toBeUndefined();
  r.rows[0].evidence.position_complete = true;
  r.support.scope = "Incomplete supporting history";
  expect(studyStory(r)).toBeUndefined();
});

function countsByMonth(monthly: boolean) {
  const stages: Stage[] = [
    {
      kind: "games",
      name: "games",
      season: "2025-26",
      season_type: "Regular Season",
      by: monthly ? ["player", "month"] : ["player"],
      measures: ["avg_ast"],
      having: [{ column: "avg_ast", op: "ge", value: 8 }],
      steps: [{ wl: "W" }],
      opponent_ids: [1610612738],
    },
    {
      kind: "summary",
      name: "qualified",
      source: "games",
      by: monthly ? ["month"] : [],
      metrics: [{ id: "total", op: "distinct", column: "player" }],
    },
  ];
  const r = example(
    stages,
    monthly ? [{ total: 6 }, { total: 4 }, { total: 6 }] : [{ total: 9 }],
  );
  for (const [index, row] of r.rows.entries()) {
    row.keys = monthly
      ? { month: ["2026-01", "2025-11", "2025-12"][index] }
      : {};
    row.labels = { ...row.keys };
  }
  return r;
}

it("reports the distinct count and tied peak months without summing players or exposing franchise IDs", () => {
  const r = countsByMonth(false);
  expect(studyTitle(r.request)).toBe(
    "Players averaging 8+ assists per game in wins against BOS · 2025-26 regular season",
  );
  expect(studyStory(r)).toMatchObject({
    value: "9",
    unit: "players",
    sentence: "9 players averaged 8+ assists per game in wins against BOS.",
  });
  const monthly = countsByMonth(true);
  expect(studyStory(monthly)).toMatchObject({
    heading: "Most in a month",
    sample: "December 2025 and January 2026",
    value: "6",
    sentence:
      "6 players averaged 8+ assists per game in wins against BOS in each of those months.",
  });
  expect(studyStory({ ...monthly, has_more: true })).toBeUndefined();
  expect(studyStory({ ...monthly, complete: false })).toBeUndefined();
  monthly.rows[0].evidence.uncertain_measures.push("total");
  expect(studyStory(monthly)).toBeUndefined();
});

it("uses the detailed view for counts with extra restrictions and preserves historical opponent names", () => {
  const r = countsByMonth(false);
  const source = r.request.stages[0];
  if (source.kind !== "games") throw Error("Expected game source");
  source.season = "2006-07";
  source.end_season = "2008-09";
  source.opponent_ids = [1610612760];
  expect(studyTitle(r.request)).toContain("against SEA/OKC");
  source.minimums = [{ stat: "games", by: ["player"], minimum: 15 }];
  expect(studyStory(r)).toBeUndefined();
  expect(studyTitle(r.request)).toContain("Against SEA/OKC");
  expect(studyTitle(r.request)).toContain("15");
  source.minimums = [];
  source.opponent_ids = [1234];
  expect(studyStory(r)).toBeUndefined();
});

it("leads with the number of players meeting aggregate thresholds, preserving all conditions in graphics", () => {
  const r = countsByMonth(false);
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error("game source");
  s.measures = ["total_blk", "total_stl"];
  s.having = [
    { column: "total_blk", op: "ge", value: 100 },
    { column: "total_stl", op: "gt", value: 75 },
  ];
  r.notes = [
    "Testing totals over the selected games before ranking or counting. Counting each qualifying player once. A positive threshold without a comparison means at least that amount.",
  ];
  expect(studyTitle(r.request)).toContain(
    "Players with 100+ total blocks and > 75 total steals in wins against BOS",
  );
  const { container } = render(<StudyHeadline result={r} wording="Leaders" />);
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent("9 players");
    expect(el).toHaveTextContent(
      "9 players had 100+ total blocks and > 75 total steals in wins against BOS.",
    );
    expect(el).toHaveTextContent(
      "100+ total blocks and > 75 total steals in wins against BOS",
    );
    expect(el).not.toHaveTextContent(/All groups|averaged/);
  }
  r.rows[0].values.total = 0;
  expect(studyStory(r)).toMatchObject({ value: "0", unit: "players" });
  r.rows[0].evidence.uncertain_measures.push("total");
  expect(studyStory(r)).toBeUndefined();
});

it("gives a verified personal milestone the same player average and immediate evidence as an ordinary window", () => {
  const r = example(crossing, [{ games: 4, avg_ast: 7.25 }]);
  for (const s of r.request.stages) {
    if (s.kind === "games") {
      s.player_ids = [1];
      s.end_season = undefined;
      s.season = "2025-26";
    }
    if (s.kind === "games" && s.boundary) s.boundary.op = "gt";
  }
  r.stages.forEach((step) => {
    step.complete = true;
    step.membership_complete = true;
    step.rank_complete = true;
  });
  const row = r.rows[0];
  row.evidence.eligibility_complete = true;
  Object.assign(row.values, {
    first_date: "2026-01-15",
    last_date: "2026-01-26",
  });
  row.context.boundary_date = "2026-01-13";
  const story = studyStory(r);
  expect(story?.gameSample?.games).toBe(4);
  const { container } = render(
    <StudyHeadline result={r} wording="Private question" style="Classic" />,
  );
  for (const card of [container, copyCard(container)]) {
    expect(card.querySelector(".singleHero")).toHaveTextContent(
      /Rae Hill.*2025–26.*7.3\s*APG/,
    );
    expect(card).toHaveTextContent(
      /Rae Hill averaged 7.3 assists in 4 games after reaching 250 rebounds on Jan 13, 2026/,
    );
    expect(card).not.toHaveTextContent("Private question");
  }
  row.context.boundary_date = "2026-01-15";
  expect(studyStory(r)?.gameSample).toBeUndefined();
  row.context.boundary_date = "2026-01-13";
  r.stages[0].complete = false;
  expect(studyStory(r)?.gameSample).toBeUndefined();
});

function achieved(view: string) {
  const r = example(crossing, [{}]);
  r.view = view;
  for (const stage of r.request.stages) {
    if (stage.kind === "games") {
      stage.player_ids = [1];
      stage.season = "2025-26";
      stage.end_season = undefined;
    }
  }
  for (const s of r.stages) {
    Object.assign(s, {
      complete: true,
      membership_complete: true,
      rank_complete: true,
      groups: 1,
    });
  }
  Object.assign(r.stages[0], { keys: ["player", "window"] });
  const row = r.rows[0];
  row.evidence.eligibility_complete = true;
  const end = "2026-01-13";
  const date = { label: "Date", unit: "date", precision: 0, dimension: "date" };
  if (view === "rolling") {
    row.keys.window = "0022500123";
    row.labels.window = "0022500123";
    Object.assign(row.context, { window_start: "2025-10-23", window_end: end });
    Object.assign(row.values, {
      games: 32,
      slots: 32,
      total_reb: 253,
      first_date: "2025-10-23",
      last_date: end,
    });
    r.columns = {
      games: { ...date, label: "Games", unit: "games" },
      total_reb: { ...date, label: "Total rebounds", unit: "REB" },
      first_date: { ...date, label: "First date" },
      last_date: { ...date, label: "Last date" },
      slots: { ...date, label: "Clock positions", unit: "positions" },
    };
    Object.assign(row.evidence, { verified_tied: 1, verified_rank: 1 });
  } else {
    row.rank = null;
    row.tied = null;
    row.values.start = end;
    r.columns = { start: { ...date, label: "Start" } };
  }
  return r;
}
it("keeps a verified milestone understandable before and after it becomes the cutoff date", () => {
  for (const view of ["rolling", "first"]) {
    const r = achieved(view);
    const story = studyStory(r);
    expect(story?.tableTitle).toMatch(/milestone/i);
    if (view === "rolling") {
      expect(story?.gameSample?.games).toBe(32);
    } else expect(story?.gameSample).toBeUndefined();
    const { container } = render(
      <StudyHeadline
        result={r}
        wording="How many assists after the milestone?"
      />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent("Rae Hill");
      expect(el).toHaveTextContent("250 rebounds");
      expect(el).toHaveTextContent(/Jan 13.*2026/);
      if (view === "rolling") {
        expect(el).toHaveTextContent("253");
        expect(el).toHaveTextContent(/32 games/);
      }
      expect(el).not.toHaveTextContent(
        /Window|0022500123|Qualifying|rank 1|Clock positions|lowest first|How many assists/i,
      );
    }
  }
});
it.each(["rolling", "first"])(
  "never treats a later crossing or uncertain date as a verified first in %s",
  (view) => {
    const r = achieved(view),
      run = r.request.stages[0];
    if (run.kind !== "games" || !run.rank) throw Error();
    run.rank.order = "desc";
    expect(studyStory(r)).toBeUndefined();
    run.rank.order = "asc";
    r.rows[0].keys.player = 2;
    expect(studyStory(r)).toBeUndefined();
    r.rows[0].keys.player = 1;
    r.rows[0].evidence.uncertain_measures = [
      view === "rolling" ? "total_reb" : "start",
    ];
    expect(studyStory(r)).toBeUndefined();
    r.rows[0].evidence.uncertain_measures = [];
    r.stages[0].complete = false;
    expect(studyStory(r)).toBeUndefined();
  },
);

it("keeps an earlier date meaningful over its linked records without taking a count from a different step", () => {
  const r = achieved("first"),
    source = achieved("rolling").rows[0];
  const entry = {
    stage: "rolling",
    game: {
      player_id: 1,
      player_name: "Rae Hill",
      game_id: String(source.keys.window),
      game_date: String(source.values.last_date),
      team_id: 1610612754,
      team_abbr: "IND",
      opponent_team_id: 1610612753,
      opponent_team_abbr: "ORL",
      wl: "W" as const,
      venue: "home",
      pts: 21,
      reb: 9,
      ast: 4,
      stats: { season: "2025-26" },
    },
  };
  r.drill = 0;
  r.has_more = true;
  r.support = {
    count: 32,
    records: [entry],
    linked_groups: 1,
    links: [{ stage: "rolling", row: source }],
  };
  expect(studyStory(r)?.sentence).toContain("250 rebounds");
  expect(studyStory(r)?.sentence).toContain("32 games");
  source.values.last_date = "2026-01-14";
  expect(studyStory(r)).toBeUndefined();
  source.values.last_date = "2026-01-13";
  source.keys.player = 2;
  expect(studyStory(r)).toBeUndefined();
});
