import { columnLabel } from "../../lib/studyDisplay";
import AnswerChart from "./AnswerChart";
import { evidence } from "./evidence";
import { planStudy } from "./presentation";
import StudyAnswer from "../study/StudyAnswer";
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
  expect(container.querySelector(".hero")).toHaveTextContent(
    /8.5\+ RPG and 16\+ PPG.*3 players qualified.*top 7 defenses/i,
  );
  expect(container).toHaveTextContent(
    "Rae Hill and Lee Green each met both marks in 3 seasons. Jules King did it in 2 seasons.",
  );
  expect(container).toHaveTextContent(
    "Against each season’s top 7 defenses (including ties)",
  );
  for (const card of [container, copyCard(container)]) {
    expect(
      Array.from(card.querySelectorAll(".qualifiers b"), (n) => n.textContent),
    ).toEqual(["Rae Hill", "Lee Green", "Jules King"]);
    const qualifier = card.querySelector(".qualifiers")?.textContent;
    expect(qualifier).toContain("3\u00a0seasons");
    expect(qualifier?.replaceAll("\u00a0", " ")).toBe(studyStory(r)?.sentence);
    expect(card).toHaveTextContent(
      "Minimum 11 games per season against those teams",
    );
    expect(card).toHaveTextContent("fewest points allowed per 100 possessions");
  }
  const lower = structuredClone(r);
  const opponents = lower.request.stages[0];
  if (opponents.kind === "ratings") {
    opponents.measures = ["off_rating"];
    opponents.rank = { ...opponents.rank!, column: "off_rating", order: "asc" };
  }
  expect(planStudy(lower).standalone).toMatch(
    /bottom 7 offenses.*fewest points scored per 100 possessions/,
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
    "Nov 9, 2020. That game is excluded.",
  );
  if (last.kind === "games" && last.boundary) last.boundary.op = "ge";
  expect(studyStory(r)?.sentence).toContain(
    "Nov 9, 2020. That game is included.",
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
  r.note_info = [{ code: "default_regular" }, null];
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
  const linked = structuredClone(r);
  const timed = linked.request.stages[1];
  timed.rank!.top = 3;
  linked.note_info!.push({ code: "period_link" });
  linked.notes.push("The team and game were joined.");
  Object.assign(linked.rows[0].values, {
    first_date: "2024-10-26",
    last_date: "2025-04-13",
  });
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const card = render(
      <StudyHeadline result={linked} wording="" style={style} />,
    ).container;
    for (const view of [card, copyCard(card)]) {
      expect(view).toHaveTextContent(/Minimum 12 field goal attempts in Q2/);
      expect(view).toHaveTextContent(/Through rank 3 including ties/i);
      expect(view).toHaveTextContent(/Oct 26, 2024 – Apr 13, 2025/);
      expect(view).not.toHaveTextContent(/were joined|2024[-‑]10/);
      expect(view).toHaveTextContent(warning);
    }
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
    "Players averaging 8+ assists per game in wins against BOS · NBA · 2025–26 regular season",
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
  r.note_info = [{ code: "qualifications" }];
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

function teamMean(column: string, value: number) {
  const source = { season: "2023-24", season_type: "Playoffs" as const };
  const r = example(
    [
      { name: "clubs", kind: "ratings", ...source, measures: [column] },
      {
        name: "league",
        kind: "summary",
        source: "clubs",
        by: ["season"],
        metrics: [{ id: "result", op: "mean", column, weight: "equal" }],
      },
    ],
    [{ result: value }],
  );
  r.columns = {
    result: {
      label: "Result",
      dimension: column,
      unit: column === "pace" ? "possessions/48" : "PTS/100",
      precision: 2,
      denominator: "equal",
    },
  };
  Object.assign(r.stages[0], {
    keys: ["season", "team"],
    groups: 16,
    complete: true,
    membership_complete: true,
  });
  Object.assign(r.stages[1], {
    keys: ["season"],
    groups: 1,
    complete: true,
    membership_complete: true,
  });
  Object.assign(r.rows[0], {
    keys: { season: source.season },
    labels: { season: source.season },
    rank: null,
    tied: null,
  });
  r.rows[0].evidence.eligibility_complete = true;
  return r;
}

it.each([
  ["pace", 99.814, "99.81 possessions per 48 minutes"],
  [
    "off_rating",
    111.459,
    "scored an average of 111.46 points per 100 possessions",
  ],
  [
    "def_rating",
    110.6,
    "allowed an average of 110.6 points per 100 possessions",
  ],
  ["net_rating", -0.19, "−0.19 points per 100 possessions"],
] as const)(
  "explains the equal-team %s average and links to the actual field",
  (k, n, fact) => {
    const r = teamMean(k, n);
    const { container } = render(
      <StudyHeadline result={r} wording="hidden question" />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(fact);
      expect(card).toHaveTextContent("All 16 teams count equally");
      expect(card).toHaveTextContent("2023–24 Playoffs");
      expect(card).not.toHaveTextContent(
        /1 group|weighted by|hidden question/i,
      );
    }
    expect(
      evidence(r, undefined, planStudy(r))
        .grid.columns.slice(0, 2)
        .map((c) => c.name),
    ).toEqual(["Season", "Teams"]);
    expect(studyStory(r)?.sourceView).toEqual({
      name: "clubs",
      label: "View 16 teams",
    });
  },
);

it("keeps a changed basis, selected field or uncertain value out of an equal-team league average", () => {
  for (const change of [
    (r: StudyResult) => {
      r.columns.result.unit = "fraction";
    },
    (r: StudyResult) => {
      r.stages[0].complete = false;
    },
    (r: StudyResult) => {
      r.rows[0].evidence.uncertain_measures = ["result"];
    },
    (r: StudyResult) => {
      r.rows[0].keys.season = "2021-22";
    },
    (r: StudyResult) => {
      r.request.stages[0].rank = { column: "pace", order: "desc", top: 8 };
    },
    (r: StudyResult) => {
      const s = r.request.stages[1];
      if (s.kind === "summary") s.metrics[0].weight = "games";
    },
  ]) {
    const r = teamMean("pace", 100);
    change(r);
    expect(studyStory(r)).toBeUndefined();
  }
});

function clubRatings() {
  const r = teamMean("pace", 98);
  r.view = "clubs";
  r.stages.forEach((s) => {
    s.notes = [];
  });
  r.unmatched = {};
  r.possible_entrants = [];
  r.group_count = 16;
  r.rows[0].keys = { season: "2023-24", team: 9 };
  r.rows[0].labels = { season: "2023-24", team: "BAY" };
  r.rows[0].context = {
    games_played: 7,
    wins: 3,
    losses: 4,
    as_of_date: "2024-06-17",
  };
  r.rows[0].values = { pace: 97.27 };
  r.cutoff = "2024-06-17";
  r.columns = {
    pace: {
      label: "Pace",
      unit: "possessions/48",
      dimension: "pace",
      precision: 1,
    },
  };
  r.has_more = true;
  r.offset = 0;
  r.page_size = 1;
  return r;
}
it("keeps the team, games and record in view without repeating the common season and date on each row", () => {
  const r = clubRatings();
  const { container } = render(
    <StudyAnswer
      result={r}
      onOpen={() => {}}
      onPage={() => {}}
      tools={() => null}
    />,
  );
  const rows = container.querySelector("tbody")!;
  expect(rows).toHaveTextContent("BAY");
  expect(rows).toHaveTextContent("7 GP · 3–4");
  expect(rows).not.toHaveTextContent("2024-06-17");
  expect(rows).toHaveTextContent("97.3");
  const g = evidence(r, undefined, planStudy(r)).grid;
  expect(g.columns.map((c) => c.name)).toEqual([
    "Season · Team",
    "GP",
    "W–L",
    "Pace · possessions/48",
  ]);
  expect(g.rows[0]).toContain("3–4");
  expect(studyStory(r)?.sentence).toContain("per 48 minutes");
});
it("keeps the reported rating available with a selected, verified team's own game count", () => {
  const r = clubRatings();
  r.has_more = false;
  r.drill = 0;
  r.support = {
    count: 1,
    links: [],
    linked_groups: 0,
    records: [{ stage: r.view, rating: structuredClone(r.rows[0]) }],
  };
  const { container } = render(
    <>
      <StudyHeadline result={r} wording="hidden question" />
      <StudyAnswer
        result={r}
        onOpen={() => {}}
        onPage={() => {}}
        tools={() => null}
      />
    </>,
  );
  expect(container).toHaveTextContent(/BAY.*97.3.*7 games/);
  expect(container).toHaveTextContent(
    "BAY averaged 97.3 possessions per 48 minutes.",
  );
  const disclosure = container.querySelector("details")!;
  expect(disclosure).toHaveTextContent(/Reported rating.*97.27/);
  expect(container).not.toHaveTextContent("Supporting records · 1");
  expect(container.textContent).toContain("per\u00a048\u00a0minutes");
});

it("retains each rating date when the common cutoff does not describe the team", () => {
  const r = clubRatings();
  r.rows[0].context.as_of_date = "2024-06-10";
  const { container } = render(
    <StudyAnswer
      result={r}
      onOpen={() => {}}
      onPage={() => {}}
      tools={() => null}
    />,
  );
  expect(container.querySelector("tbody")).toHaveTextContent(
    "Through Jun 10, 2024",
  );
  expect(container.querySelector("tbody")).toHaveTextContent("Wins 3");
});

function verifiedCounts(monthly = false) {
  const r = countsByMonth(monthly);
  r.notes = ["Separate scoring correction pending."];
  r.generation = "test";
  r.cutoff = "2026-04-12";
  r.columns = {
    total: {
      ...r.columns.times,
      label: "N",
      unit: "players",
      dimension: "distinct:player",
    },
  };
  for (const x of r.rows) x.evidence.eligibility_complete = true;
  for (const [i, s] of r.stages.entries()) {
    Object.assign(s, {
      keys: [...(i ? [] : ["player"]), ...(monthly ? ["month"] : [])],
      groups: i ? r.rows.length : monthly ? 16 : 9,
      inputs: i ? r.rows.length : 210,
      complete: true,
      membership_complete: true,
    });
  }
  return r;
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "bases distinct counts and source access on the stages, independently of notes in %s",
  (style) => {
    const r = verifiedCounts();
    for (const [prefix, code] of [
      ["", null],
      ["Default season: 2025-26.", { code: "default_season" }],
      ["Checking totals over selected games.", null],
    ] as const) {
      const changed = {
        ...r,
        notes: prefix ? [prefix, ...r.notes] : r.notes,
        note_info: prefix ? [code, ...r.notes.map(() => null)] : undefined,
      };
      const plan = planStudy(changed);
      expect(plan.story?.sourceView).toEqual({
        name: "games",
        label: "View 9 players",
      });
      const { container } = render(
        <StudyHeadline
          result={changed}
          plan={plan}
          style={style}
          wording="unrelated"
        />,
      );
      for (const v of [container, copyCard(container)]) {
        expect(v).toHaveTextContent("9 players");
        expect(v).toHaveTextContent(/8\+ assists per game in wins against BOS/);
        expect(v).toHaveTextContent("Separate scoring correction pending.");
        expect(v).toHaveTextContent("No minimum games set");
        expect(v).not.toHaveTextContent(/1 group|unrelated|Default season/);
      }
      expect(evidence(changed, undefined, plan).grid.columns.at(-1)?.name).toBe(
        "Players",
      );
    }
  },
);

it("requires complete, consistent, distinct player membership and a verifiable column for a definite count", () => {
  for (const bad of [
    (r: StudyResult) => (r.additional_possible_groups = 1),
    (r: StudyResult) => (r.stages[0].membership_complete = false),
    (r: StudyResult) => (r.stages[1].additional_possible_groups = 2),
    (r: StudyResult) => (r.stages[0].groups = 18),
    (r: StudyResult) => (r.stages[0].inputs = 8),
    (r: StudyResult) =>
      (r.rows[0].evidence.outcomes = [{ total: 9 }, { total: 10 }]),
    (r: StudyResult) => (r.rows[0].evidence.eligibility_complete = false),
    (r: StudyResult) => (r.columns.total.dimension = "distinct:team"),
  ]) {
    const r = verifiedCounts();
    r.notes = [];
    bad(r);
    expect(studyStory(r)).toBeUndefined();
    const plan = planStudy(r);
    expect(plan.story?.sourceView).toBeUndefined();
    const { container } = render(
      <StudyHeadline result={r} plan={plan} wording="ignored" />,
    );
    expect(container).not.toHaveTextContent(
      /9 players averaged|1 group|All groups/,
    );
    for (const v of [container, copyCard(container)]) {
      expect(v).toHaveTextContent(/Count unconfirmed/);
      expect(v).toHaveTextContent(/8\+ assists per game in wins against BOS/);
    }
  }
});

it("preserves a true population of zero when a complete source produced no count row", () => {
  const r = verifiedCounts();
  r.stages[0].groups = r.stages[1].groups = r.group_count = 0;
  r.stages[1].inputs = 0;
  r.stages[0].excluded = { calculated_filters: r.stages[0].inputs };
  r.rows = [];
  const plan = planStudy(r);
  expect(plan.story?.sourceView).toBeUndefined();
  const { container } = render(
    <StudyHeadline result={r} plan={plan} wording="ignored" />,
  );
  expect(container).toHaveTextContent("0 players");
  expect(container).toHaveTextContent(
    "8+ assists per game in wins against BOS",
  );
  expect(container).not.toHaveTextContent(/0 groups|no qualifying groups/i);
  const saved = evidence(r, undefined, plan);
  expect(saved.label).toMatch(
    /0 players averaged 8\+ assists.*No minimum games/,
  );
  expect(saved.grid.rows).toEqual([["0"]]);
  expect(r.rows).toEqual([]);
  expect(
    evidence({ ...r, generation: "new" }, undefined, plan).grid.rows,
  ).toEqual([]);
  r.stages[0].inputs = 0;
  expect(studyStory(r)).toBeUndefined();
  expect(evidence(r, undefined, planStudy(r)).grid.rows).toEqual([]);
});

it("gives an exhaustive monthly count precedence over a generic grouped excerpt", () => {
  const r = verifiedCounts(true);
  const [s] = r.request.stages;
  if (s.kind !== "games") throw Error();
  s.measures = ["fg3_pct"];
  s.having = [{ column: "fg3_pct", op: "ge", value: 0.4 }];
  s.steps = [];
  s.opponent_ids = [];
  Object.assign(r.stages[1], { parents: [s.name] });
  for (const x of r.rows) Object.assign(x, { rank: null, tied: null });
  const plan = planStudy(r);
  expect(plan.story?.value).toBe("6");
  expect(plan.standalone).toContain("No attempt minimum");
  for (const style of [
    "Classic",
    "Minimal",
    "Comparison",
    "Context",
  ] as const) {
    const { container } = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="" />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent("December 2025 and January 2026");
      expect(el).toHaveTextContent("No attempt minimum");
      expect(el).toHaveTextContent("at least 40% from three");
    }
  }
  const { container } = render(<AnswerChart answer={plan.answer} />);
  expect(container).toHaveTextContent("No attempt minimum");
  r.has_more = true;
  expect(planStudy(r).story?.value).toBeUndefined();
});

it("carries the threshold, distinct headcounts and readable month labels into the chart and table without inventing zero months", () => {
  const r = verifiedCounts(true);
  r.rows[1].keys.month = r.rows[1].labels.month = "2025-10";
  const plan = planStudy(r);
  expect(plan.story?.value).toBe("6");
  const grid = evidence(r, undefined, plan).grid;
  expect(grid.columns.map((c) => c.name)).toEqual(["Month", "Players"]);
  expect(grid.rows.map((x) => x[0])).toEqual([
    "Jan 2026",
    "Oct 2025",
    "Dec 2025",
  ]);
  const { container } = render(<AnswerChart answer={plan.answer} />);
  expect(container).toHaveTextContent(
    /8\+ assists per game in wins against BOS/,
  );
  expect(container).toHaveTextContent(/Oct 2025.*4.*Dec 2025.*6.*Jan 2026.*6/);
  expect(container).toHaveTextContent(/Nov 2025/);
  expect(container.querySelectorAll(".chartBar")).toHaveLength(3);
  const a = r.request.stages[0];
  if (a.kind !== "games") throw Error();
  a.by = ["month", "player"];
  expect(planStudy(r).story?.value).toBe("6");
  r.rows[1].keys.month = r.rows[2].keys.month;
  expect(studyStory(r)).toBeUndefined();
});

it("explains a verified denominator only when every player considered is accounted for", () => {
  const r = verifiedCounts();
  r.stages[0].excluded = { calculated_filters: 201 };
  for (const style of ["Context", "Comparison"]) {
    const { container } = render(
      <StudyHeadline result={r} wording="" style={style} />,
    );
    expect(container).toHaveTextContent("210 players");
  }
  r.stages[0].inputs = 225;
  const { container } = render(
    <StudyHeadline result={r} wording="" style="Context" />,
  );
  expect(container).not.toHaveTextContent("225 players");
});

it("describes a partial page of monthly counts without declaring a peak", () => {
  const r = verifiedCounts(true);
  r.rows = r.rows.slice(0, 2);
  r.has_more = true;
  const { container } = render(<StudyHeadline result={r} wording="" />);
  expect(container).toHaveTextContent("Showing 2 of 3 months");
  expect(container).toHaveTextContent("8+ assists per game");
  expect(container).not.toHaveTextContent(
    /Most in a month|3 groups|count unconfirmed/i,
  );
});

it("names a distinct headcount in the sort control and metric definitions without its formula ID", () => {
  const r = verifiedCounts(true);
  Object.assign(r, { unmatched: {}, possible_entrants: [], withheld: [] });
  for (const stage of r.stages)
    Object.assign(stage, { notes: [], parents: [] });
  const plan = planStudy(r);
  const { container } = render(
    <StudyAnswer
      result={r}
      answer={plan.answer}
      tools={(x) => x}
      onOpen={() => {}}
      onPage={() => {}}
    />,
  );
  expect(
    container.querySelector("button[data-column=total]"),
  ).toHaveAccessibleName("Sort by Players");
  expect(columnLabel(r, "total")).toBe("Players");
});

function qualifyingMonths() {
  const r = verifiedCounts(true);
  r.view = r.stages[0].name;
  r.columns = {
    games: {
      ...r.columns.total,
      label: "Games",
      unit: "games",
      dimension: "games",
    },
    avg_ast: {
      ...r.columns.total,
      label: "Assists per game",
      unit: "AST/G",
      dimension: "AST/G",
      precision: 2,
    },
  };
  r.group_count = 16;
  r.has_more = true;
  r.stages[0].excluded = { calculated_filters: 194 };
  const ids = [1, 1, 2];
  r.rows.forEach((row, i) => {
    row.keys.player = ids[i];
    row.labels.player = i < 2 ? "Lee Fair" : "Rae King";
    row.rank = null;
    row.tied = null;
    row.values = { games: 2, avg_ast: i + 8 };
  });
  return r;
}

it("makes a page of qualifying player-months evidence for the count instead of ranking the first names on the page", () => {
  const r = qualifyingMonths();
  const plan = planStudy(r);
  for (const style of ["Classic", "Comparison", "Context", "Minimal"]) {
    const { container } = render(
      <StudyHeadline result={r} plan={plan} wording="unused" style={style} />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(/3 months/i);
      expect(card).toHaveTextContent("8+ assists per game in wins against BOS");
      expect(card).toHaveTextContent(/players? can (appear|qualify)/i);
      expect(card).toHaveTextContent("Separate scoring correction pending");
      expect(card).not.toHaveTextContent(
        /Lee Fair|Rae King|groups|16 players|unranked/i,
      );
    }
  }
  const grid = evidence(r, undefined, plan).grid;
  expect(grid.columns[0].name).toBe("Player · Month");
  expect(grid.rows.map((x) => x[0])).toEqual([
    "Lee Fair · Jan 2026",
    "Lee Fair · Nov 2025",
    "Rae King · Dec 2025",
  ]);
  r.offset = 13;
  r.has_more = false;
  expect(planStudy(r).story).toEqual(plan.story);
});

it("does not infer a definitive month count from incomplete membership or inconsistent group metadata", () => {
  for (const damage of [
    (r: StudyResult) => (r.membership_complete = false),
    (r: StudyResult) => (r.stages[0].groups = 3),
    (r: StudyResult) => (r.stages[1].groups = 2),
    (r: StudyResult) => (r.rows[0].evidence.uncertain_measures = ["avg_ast"]),
    (r: StudyResult) => (r.rows[0].keys.month = r.rows[1].keys.month),
  ]) {
    const r = qualifyingMonths();
    damage(r);
    const { container } = render(<StudyHeadline result={r} wording="" />);
    expect(container).not.toHaveTextContent(/3 months|16 players|16 groups/i);
    expect(container).toHaveTextContent(/unconfirmed|cannot confirm/i);
    expect(container).toHaveTextContent(
      "8+ assists per game in wins against BOS",
    );
  }
});

it("takes a selected month from its distinct count and verified links, never the size of a page of appearances", () => {
  const r = verifiedCounts(true);
  r.rows = r.rows.slice(0, 1);
  r.drill = 0;
  r.has_more = true;
  const link = qualifyingMonths().rows[0];
  r.support = {
    records: [],
    count: 120,
    linked_groups: 6,
    links: [{ stage: "games", row: link }],
  };
  expect(planStudy(r).story).toMatchObject({
    heading: "January 2026",
    unit: "players",
    value: "6",
    sentence: expect.stringContaining(
      "8+ assists per game in wins against BOS",
    ),
  });
  link.keys.month = "2025-12";
  expect(planStudy(r).story?.value).toBeUndefined();
  link.keys.month = "2026-01";
  r.support.linked_groups = 120;
  expect(planStudy(r).story?.value).toBeUndefined();
});

it("describes the selected month and player in its linked evidence and requested columns on its image", () => {
  const r = verifiedCounts(true);
  r.rows = r.rows.slice(0, 1);
  r.drill = 0;
  r.has_more = true;
  Object.assign(r, { unmatched: {}, possible_entrants: [], withheld: [] });
  for (const stage of r.stages)
    Object.assign(stage, { notes: [], parents: [] });
  r.page_size = 25;
  const member = qualifyingMonths().rows[0];
  member.values = {
    ...member.values,
    first_date: "2026-01-11",
    last_date: "2026-01-23",
  };
  r.support = {
    records: [
      {
        stage: "games",
        game: {
          game_id: "id",
          game_date: "2026-01-11",
          venue: "away",
          player_name: "Lee Fair",
          player_id: 1,
          wl: "W",
          team_id: 1610612752,
          team_abbr: "NYK",
          opponent_team_id: 1610612738,
          opponent_team_abbr: "BOS",
          pts: 17,
          reb: 3,
          ast: 5,
        },
      },
    ],
    count: 120,
    linked_groups: 6,
    links: [{ stage: "games", row: member }],
  };
  const plan = planStudy(r);
  const file = evidence(r, undefined, plan);
  expect(file.wording).toContain("January 2026");
  expect(file.grid.columns.slice(0, 5).map((c) => c.name)).toEqual([
    "Date",
    "Player",
    "Matchup",
    "Result",
    "AST",
  ]);
  expect(file.grid.rows[0][1]).toBe("Lee Fair");
  expect(file.grid.rows[0][4]).toBe("5");
  const { container } = render(
    <StudyAnswer
      result={r}
      answer={plan.answer}
      tools={(x) => x}
      onOpen={() => {}}
      onPage={() => {}}
    />,
  );
  expect(container).toHaveTextContent(
    /Qualifying players · 6.*Lee Fair.*8.0.*assists per game/i,
  );
  expect(container).toHaveTextContent(/Jan 11.*5 AST/);
  expect(container).not.toHaveTextContent(/2026-01-11|Contributing groups/i);
  for (const wrong of [
    { generation: "changed" },
    {
      support: {
        ...r.support,
        records: [{ ...r.support.records[0], stage: "other" }],
      },
    },
  ]) {
    const bad = evidence({ ...r, ...wrong }, undefined, plan);
    expect(bad.grid.columns[0].name).not.toBe("Date");
  }
});

it.each([true, false])(
  "keeps exact population and roster when omitted records cannot change membership (complete=%s)",
  (complete) => {
    const r = verifiedCounts();
    const [source] = r.stages;
    source.excluded.unresolved = 2;
    source.complete = complete;
    const plan = planStudy(r);
    expect(plan.story).toMatchObject({
      value: "9",
      unit: "players",
      sourceView: { name: "games", label: "View 9 players" },
    });
    for (const style of ["Classic", "Minimal", "Comparison", "Context"]) {
      const { container } = render(
        <StudyHeadline
          result={r}
          plan={plan}
          style={style}
          wording="ignored"
        />,
      );
      for (const card of [container, copyCard(container)]) {
        expect(card).toHaveTextContent("9 players");
        expect(card).toHaveTextContent(/NBA · 20\d\d–\d\d regular season/i);
        expect(card).not.toHaveTextContent(/unconfirmed/i);
      }
    }
    expect(evidence(r, undefined, plan).grid.rows.flat()).toContain("9");
  },
);

it("requires explicit consistent proof before promoting a population with excluded records", () => {
  for (const fault of [
    "source",
    "eligibility",
    "members",
    "count",
    "totals",
    "stage",
    "missing",
    "keys",
    "absentKeys",
    "summary",
    "input",
    "unknown",
  ]) {
    const r = verifiedCounts();
    const [s, t] = r.stages;
    const e = r.rows[0].evidence;
    s.excluded.unresolved = 2;
    if (fault === "source") Reflect.set(s, "membership_complete", "false");
    if (fault === "eligibility") Reflect.set(e, "eligibility_complete", null);
    if (fault === "members") Reflect.set(e, "membership_complete", "false");
    if (fault === "count") {
      Reflect.deleteProperty(s, "groups");
      r.rows[0].values.total = 49999;
    }
    if (fault === "totals") Reflect.set(s, "inputs", -1);
    if (fault === "stage") Reflect.set(s, "groups", "9");
    if (fault === "missing") Reflect.deleteProperty(e, "eligibility_complete");
    if (fault === "keys") Reflect.set(s, "keys", ["player", "player"]);
    if (fault === "summary") Reflect.deleteProperty(t, "membership_complete");
    if (fault === "absentKeys") Reflect.deleteProperty(s, "keys");
    if (fault === "input") t.inputs = 0;
    if (fault === "unknown") s.additional_possible_groups = null;
    const p = planStudy(r);
    expect(p.story?.sourceView, fault).toBeUndefined();
    expect(p.answer.tally?.chart, fault).toBeUndefined();
  }
});

it("carries an uncertain distinct count as a range without certifying the roster", () => {
  const r = verifiedCounts();
  r.stages[0].membership_complete = false;
  r.complete = r.stages[1].complete = r.stages[0].complete = false;
  r.rows[0].values.total = null;
  r.rows[0].evidence.uncertain_measures = ["total"];
  r.rows[0].evidence.value_ranges = { total: [8, 9] };
  const plan = planStudy(r);
  expect(plan.story?.sourceView).toBeUndefined();
  const { container } = render(
    <StudyHeadline result={r} plan={plan} wording="ignored" />,
  );
  for (const card of [container, copyCard(container)])
    expect(card).toHaveTextContent("8–9 players");
});

it.each([
  ["team", "wins", 50, "9 teams had 50+ wins"],
  ["player", "fg3_pct", 0.4, "9 players shot at least 40% from three"],
] as const)(
  "presents a verified %s headcount, not the number of summary rows",
  (subject, key, value, expected) => {
    const r = verifiedCounts();
    const [s, t] = r.request.stages;
    if (s.kind !== "games" || t.kind !== "summary") throw Error();
    Object.assign(s, {
      subject,
      by: [subject],
      steps: [],
      opponent_ids: [],
      measures: subject === "team" ? ["wins", "losses"] : [key],
      having: [{ column: key, op: "ge", value }],
    });
    t.metrics[0].column = subject;
    r.stages[0].keys = [subject];
    Object.assign(r.columns.total, {
      unit: subject + "s",
      dimension: "distinct:" + subject,
    });
    const plan = planStudy(r);
    expect(plan.story?.sourceView?.label).toBe("View 9 " + subject + "s");
    const { container } = render(
      <StudyHeadline result={r} plan={plan} wording="ignored" />,
    );
    for (const card of [container, copyCard(container)])
      expect(card).toHaveTextContent(expected);
  },
);

it("retains a proved peak beyond uncertain months, never guessing at a potential tie", () => {
  const r = verifiedCounts(true);
  r.complete =
    r.stages[0].membership_complete =
    r.stages[0].complete =
    r.stages[1].complete =
      false;
  const uncertain = r.rows[1];
  uncertain.values.total = null;
  uncertain.evidence.uncertain_measures = ["total"];
  uncertain.evidence.value_ranges = { total: [4, 5] };
  r.notes = ["Earlier uncertainty", "Other warning", "Another stage"];
  r.note_info = [
    { code: "unresolved_stage", key: r.request.stages[0].name },
    null,
    { code: "unresolved_stage", key: "another" },
  ];
  const peak = planStudy(r).story;
  expect(peak?.notices).toEqual(["Other warning", "Another stage"]);
  expect(peak).toMatchObject({
    heading: "Most in a month",
    value: "6",
    sample: "December 2025 and January 2026",
  });
  expect(peak?.coverage).toContain("November 2025: 4–5");
  expect(peak?.coverage).toMatch(/unresolved games/i);
  r.notes[2] = "Changed wording for marked values";
  r.note_info[2] = { code: "marked_values" };
  expect(evidence(r, undefined, planStudy(r))).toMatchObject({
    captionNotes: [
      "Unresolved records in an earlier sample may affect this answer.",
    ],
  });
  uncertain.evidence.value_ranges.total = [4, 6];
  expect(planStudy(r).story?.value).toBeUndefined();
  r.additional_possible_groups = 1;
  uncertain.evidence.value_ranges.total = [2, 4];
  expect(planStudy(r).story?.value).toBeUndefined();
});

it("preserves qualifying membership independently of values and never infers a population from a clean page", () => {
  const r = qualifyingMonths();
  const [s, t] = r.request.stages;
  if (s.kind !== "games" || t.kind !== "summary") throw Error();
  s.by = ["player"];
  t.by = [];
  r.stages[0].keys = ["player"];
  r.stages[1].keys = [];
  r.stages[1].groups = 1;
  r.complete = r.stages[0].complete = false;
  r.rows = r.rows.slice(0, 1);
  const row = r.rows[0];
  row.keys = { player: 1 };
  row.values.games = null;
  row.evidence.uncertain_measures = ["games"];
  row.evidence.value_ranges = { games: [2, 3] };
  expect(planStudy(r).story).toMatchObject({ value: "16", unit: "players" });
  r.stages[0].membership_complete = false;
  expect(planStudy(r).story?.value).toBeUndefined();
});

function qualifiersForCount() {
  const r = qualifyingMonths();
  const [s, t] = r.request.stages;
  if (s.kind !== "games" || t.kind !== "summary") throw Error();
  s.by = ["player"];
  t.by = [];
  r.stages[0].keys = ["player"];
  r.stages[1].keys = [];
  r.stages[1].groups = 1;
  r.stages[0].excluded.unresolved = 2;
  r.additional_possible_groups = r.stages[0].additional_possible_groups = 0;
  r.rows = r.rows.slice(0, 1);
  const row = r.rows[0];
  row.keys = { player: 1 };
  row.labels = { player: "Lee Fair" };
  r.notes = [
    "2 records with unknown conditions",
    "No impact on the total",
    "An independent warning.",
  ];
  r.note_info = [
    { code: "excluded_support", count: 2 },
    { code: "settled_inputs" },
    null,
  ];
  r.stages[0].notes = [...r.notes];
  r.stages[0].note_info = [...r.note_info];
  return { r, s, t, row };
}
it("ties membership disclosures to the requested qualification and the completeness of the current figures", () => {
  const { r, row } = qualifiersForCount();
  function check(partial: boolean) {
    const { container, unmount } = render(
      <StudyHeadline result={r} wording="unused" />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(
        "16 players averaged 8+ assists per game in wins against BOS.",
      );
      expect(el).toHaveTextContent("No minimum games set");
      expect(el).toHaveTextContent("An independent warning.");
      if (partial)
        expect(el).toHaveTextContent("2 records with unknown conditions");
      else
        expect(el).not.toHaveTextContent("2 records with unknown conditions");
    }
    unmount();
  }
  check(false);
  r.stages[0].excluded.unresolved = 3;
  check(true);
  r.stages[0].excluded.unresolved = 2;
  r.complete = r.stages[0].complete = false;
  row.values.avg_ast = null;
  row.evidence.uncertain_measures = ["avg_ast"];
  row.evidence.value_ranges = { avg_ast: [8, 9] };
  check(true);
});
it("carries the absence of an attempt floor across a pooled count and its list", () => {
  for (const r of [verifiedCounts(), qualifiersForCount().r]) {
    const s = r.request.stages[0];
    if (s.kind !== "games") throw Error();
    s.measures = ["fg3_pct"];
    s.having = [{ column: "fg3_pct", op: "ge", value: 0.4 }];
    if (r.view === s.name) {
      r.columns.fg3_pct = {
        label: "3P%",
        unit: "fraction",
        dimension: "fg3_pct",
        precision: 3,
      };
      r.rows[0].values = { games: 2, fg3_pct: 0.5 };
    }
    const story = planStudy(r).story;
    expect(story?.sentence).toContain("shot at least 40% from three");
    expect(story?.conditions).toContain("No attempt minimum");
    s.minimums = [{ stat: "fg3a", minimum: 35, by: ["player"] }];
    expect(planStudy(r).story?.conditions || "").not.toContain(
      "No attempt minimum",
    );
  }
});
it("does not attach a reported-minutes qualification to win counts on the team list", () => {
  const { r, s, t, row } = qualifiersForCount();
  s.subject = "team";
  s.steps = [];
  s.opponent_ids = [];
  s.by = ["team"];
  s.measures = ["wins", "losses"];
  s.having = [{ column: "wins", op: "ge", value: 20 }];
  t.metrics[0].column = "team";
  r.stages[0].keys = ["team"];
  row.keys = { team: 9 };
  row.labels = { team: "BAY" };
  row.values = { wins: 20, losses: 2 };
  r.columns = {
    wins: { label: "Wins", unit: "games", precision: 0, dimension: "games" },
    losses: {
      label: "Losses",
      unit: "games",
      precision: 0,
      dimension: "games",
    },
  };
  r.notes = ["Reworded clock warning"];
  r.note_info = [{ code: "reported_team_clock" }];
  const show = () =>
    render(<StudyHeadline result={r} wording="unused" />).container;
  expect(show()).not.toHaveTextContent("Team minutes");
  s.steps = [{ stat: "minutes", min_value: 240 }];
  expect(show()).toHaveTextContent("Team minutes");
});
function emptyMilestone(reached: boolean, direct = false) {
  const r = example(direct ? crossing.slice(0, 1) : crossing, []);
  r.generation = "clock";
  r.identities = { players: [{ id: 17, name: "River Breeze" }], teams: [] };
  for (const [i, s] of r.request.stages.entries()) {
    if (s.kind === "games") {
      s.player_ids = [17];
      delete s.end_season;
    }
    if (i === 2 && s.kind === "games") s.boundary!.op = "gt";
    const met = Number(reached);
    Object.assign(r.stages[i], {
      keys: i ? ["player"] : ["player", "window"],
      groups: i === 2 ? 0 : met,
      inputs: i === 0 ? 32 : i === 1 ? met : 0,
      parents: i ? [r.stages[i - 1].name] : [],
      complete: true,
      membership_complete: true,
      rank_complete: i ? null : true,
      excluded: i
        ? {}
        : {
            calculated_filters: 32 - met,
            unresolved: 0,
            undefined_rank: 0,
            below_cutoff: 0,
          },
    });
  }
  return r;
}
it.each([
  [false, true],
  [false, false],
  [true, false],
])(
  "distinguishes a target reached=%s from a missing date without inventing a game (direct=%s)",
  (reached, direct) => {
    const r = emptyMilestone(reached, direct),
      p = planStudy(r);
    expect(p.answer.layout).toBe("empty");
    for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
      const el = render(
        <StudyHeadline plan={p} result={r} wording="ignore" style={style} />,
      ).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent("River Breeze");
        expect(card).toHaveTextContent("2019–20");
        expect(card).toHaveTextContent("250 rebounds");
        if (!direct) expect(card).toHaveTextContent("APG");
        expect(card).toHaveTextContent(
          reached ? /No games after/i : /did not reach/i,
        );
        expect(card).not.toHaveTextContent(
          /player 17|last date|scope|window|0\.0|on Apr|→/i,
        );
      }
    }
    expect(p.standalone).toContain("250 rebounds");
  },
);
it("does not infer a missed target from the last stage alone", () => {
  for (const bad of [
    "stale",
    "source",
    "side",
    "name",
    "filter",
    "period",
    "zero",
    "counterpart",
  ]) {
    const r = emptyMilestone(true),
      [s, d, t] = r.request.stages;
    if (s.kind !== "games" || d.kind !== "summary" || t.kind !== "games")
      throw Error();
    if (bad === "stale") r.stages[0].complete = false;
    if (bad === "source") d.source = "other";
    if (bad === "side") t.boundary!.op = "ge";
    if (bad === "name") r.identities!.players[0].id = 21;
    if (bad === "filter") t.steps = [{ wl: "L" }];
    if (bad === "period") t.season = "2021-22";
    if (bad === "zero") r.stages[0].groups = 0;
    if (bad === "counterpart") r.stages[1].groups = 0;
    expect(planStudy(r).answer.emptyScope ?? "", bad).not.toMatch(
      /did not reach|no games after/i,
    );
  }
});

it.each(["def_rating", "off_rating", "index"])(
  "follows a computed rating through selection and its source, independent of ID %s",
  (id) => {
    const r = example(seasons, [{ times: 3 }, { times: 2 }]);
    const team = r.request.stages[0];
    if (team.kind !== "ratings") throw Error();
    team.measures = ["net_rating"];
    team.compute = [{ id, op: "difference", args: [115, "net_rating"] }];
    team.rank!.column = id;
    for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
      const body = render(
        <StudyHeadline result={r} wording="" style={style} />,
      ).container;
      for (const card of [body, copyCard(body)]) {
        expect(card).not.toHaveTextContent(
          /defense|offense|defensive|offensive|points (allowed|scored) per 100/i,
        );
        expect(card).toHaveTextContent(
          /115 (minus|−) net rating.*lowest first/i,
        );
        expect(card).toHaveTextContent(/7 .*ties/i);
      }
    }
    expect(planStudy(r).standalone).not.toMatch(
      /defense|offense|points allowed|points scored/i,
    );
    const nested = example([team], [{ [id]: 110.9, net_rating: 4.1 }]);
    const col = { unit: "PTS/100", precision: 1, dimension: "net_rating" };
    nested.columns = {
      [id]: { ...col, label: id },
      net_rating: { ...col, label: "Net rating" },
    };
    Object.assign(nested.rows[0], {
      keys: { season: "2023-24", team: 22 },
      labels: { season: "2023-24", team: "BOS" },
    });
    nested.stages[0].keys = ["season", "team"];
    const label = columnLabel(nested, id);
    expect(label).toMatch(/115 (minus|−) net rating/i);
    const content = render(
      <StudyHeadline result={nested} wording="" />,
    ).container;
    expect(content).toHaveTextContent(/115 (minus|−) net rating.*110.9/i);
    expect(content).not.toHaveTextContent(
      /defensive|offensive|def_rating|off_rating/,
    );
    expect(
      evidence(nested).grid.columns.some((c) => c.name.includes(label)),
    ).toBe(true);
  },
);

it.each([3, 2])(
  "names the whole team's games and credits only the %i appearances in a player's share",
  (n) => {
    const spec = {
      season: "2023-24",
      season_type: "Regular Season" as const,
      team_ids: [1610612748],
      measures: ["total_pts"],
    };
    const r = example(
      [
        {
          ...spec,
          kind: "games",
          name: "part",
          by: ["player", "team"],
          player_ids: [1],
        },
        {
          ...spec,
          kind: "games",
          name: "whole",
          subject: "team",
          by: ["team"],
        },
        {
          kind: "match",
          name: "both",
          left: "part",
          right: "whole",
          mode: "benchmark",
          on: ["team"],
          compute: [
            {
              id: "credit",
              op: "share",
              args: ["part.total_pts", "whole.total_pts"],
            },
          ],
        },
      ],
      [
        {
          "part.total_pts": n * 20,
          "part.games": n,
          "whole.total_pts": 300,
          "whole.games": 3,
          credit: (n * 20) / 300,
        },
      ],
    );
    r.columns = Object.fromEntries(
      Object.keys(r.rows[0].values).map((key) => {
        const unit =
          key === "credit"
            ? "fraction"
            : key.endsWith("games")
              ? "games"
              : "PTS";
        return [key, { label: key, unit, precision: 2, dimension: unit }];
      }),
    );
    for (const stage of r.stages)
      Object.assign(stage, {
        complete: true,
        membership_complete: true,
        groups: 1,
      });
    Object.assign(r.rows[0], {
      keys: { team: 1610612748, player: 1 },
      labels: { player: "Rae Hill", team: "MIA" },
      rank: null,
    });
    r.rows[0].evidence.eligibility_complete = true;
    for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
      const v = render(
        <StudyHeadline result={r} wording="" style={style} />,
      ).container;
      for (const card of [v, copyCard(v)]) {
        expect(card).toHaveTextContent(
          n === 3 ? /all 3 team games/ : /2 of 3 team games/,
        );
        expect(card).not.toHaveTextContent(/player missed/i);
        expect(card).toHaveTextContent(n * 20 + " of 300");
      }
    }
    r.rows[0].values["part.games"] = 4;
    expect(studyStory(r)?.sentence ?? "").not.toMatch(
      /4 of 3|all 3 team games/,
    );
  },
);

function unsettledMonth(rows: boolean) {
  const r = verifiedCounts(true);
  if (rows) {
    const t = r.request.stages[1];
    if (t.kind !== "summary") throw Error();
    t.metrics = [{ op: "count", id: "total" }];
    r.columns.total.unit = r.columns.total.dimension = "rows";
  }
  r.complete = r.membership_complete = false;
  r.notes = [
    "The source had an unresolved game.",
    "The group could change.",
    "Separate note.",
  ];
  r.note_info = [
    { code: "unresolved_stage", key: "games" },
    { code: "changing_membership" },
    { code: "other" },
  ];
  for (const s of r.stages) s.complete = s.membership_complete = false;
  r.rows[0].values.total = 2;
  const e = r.rows[1].evidence;
  e.membership_complete = e.eligibility_complete = false;
  return r;
}
it.each([true, false])(
  "preserves a confirmed month when another may disappear (row count %s)",
  (rows) => {
    const r = unsettledMonth(rows);
    for (const reversed of [false, true]) {
      if (reversed) r.rows.reverse();
      const plan = planStudy(r);
      expect(plan.answer.tally?.chart).toBeUndefined();
      expect(plan.story?.sourceView).toBeUndefined();
      for (const style of ["Classic", "Context", "Minimal", "Comparison"]) {
        const v = render(
          <StudyHeadline result={r} plan={plan} style={style} wording="" />,
        ).container;
        for (const card of [v, copyCard(v)]) {
          expect(card).toHaveTextContent(/January 2026.*2 players/);
          expect(card).toHaveTextContent(/December 2025.*6 players/);
          expect(card).toHaveTextContent(/November 2025.*4.*provisional/i);
          expect(card).toHaveTextContent(
            /8\+ assists per game in wins against BOS/,
          );
          expect(card).toHaveTextContent("Separate note.");
          expect(card).not.toHaveTextContent(
            /earlier sample|The group could change|Most in|peak|Count unconfirmed|0 players/,
          );
        }
      }
      const grid = evidence(r, undefined, plan).grid;
      expect(
        grid.rows.some((x) => /Feb|Jan/.test(x[0]) && x.includes("2")),
      ).toBe(true);
    }
  },
);
it("does not assign a confirmed month to a missing or conflicting count", () => {
  for (const bad of ["key", "missing", "value", "membership", "field"]) {
    const r = unsettledMonth(false);
    const x = r.rows[0];
    if (bad === "key") x.keys.month = r.rows[1].keys.month;
    if (bad === "missing") x.missing.push("total");
    if (bad === "value") x.evidence.value_ranges.total = [1, 2];
    if (bad === "membership") x.evidence.membership_complete = false;
    if (bad === "field") r.columns.total.unit = "teams";
    const plan = planStudy(r);
    expect(plan.story?.heading).not.toMatch(/January 2026/);
    expect(plan.answer.tally?.chart).toBeUndefined();
  }
});

it("names the one-game sample once on a linked opponent card without dropping other warnings", () => {
  const team = { ...seasons[0], end_season: undefined, season: "2023-24" };
  const r = example(
    [
      team,
      {
        name: "shot",
        season: "2023-24",
        season_type: "Regular Season",
        kind: "games",
        player_ids: [1],
        member: {
          stage: "opposition",
          on: { opponent: "team", season: "season" },
        },
        by: ["player"],
        measures: ["avg_ast"],
      },
    ],
    [{ games: 1, avg_ast: 11 }],
  );
  r.stages.forEach((s) =>
    Object.assign(s, {
      complete: true,
      membership_complete: true,
      rank_complete: true,
      groups: 1,
    }),
  );
  Object.assign(r.rows[0], { rank: null, tied: null });
  r.rows[0].evidence.eligibility_complete = true;
  r.notes = ["Exactly one appearance.", "Still verify these boxes."];
  r.note_info = [{ code: "one_game" }, null];
  for (const style of ["Classic", "Comparison", "Minimal", "Context"]) {
    const body = render(
      <StudyHeadline result={r} wording="" style={style} />,
    ).container;
    for (const card of [body, copyCard(body)]) {
      expect(card).toHaveTextContent(/1 game/);
      expect(card).toHaveTextContent("Still verify these boxes.");
      expect(card).not.toHaveTextContent("Exactly one appearance.");
    }
  }
  r.has_more = true;
  r.group_count = 2;
  expect(planStudy(r).answer.notices).toContain("Exactly one appearance.");
});
