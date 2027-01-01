import { orderedGroups } from "../../lib/groupDisplay";
import { exportSelection } from "../../lib/collection";
import { report } from "../../lib/resultExport";
import { pair } from "../../test/answerSamples";
import { studyLog, studyTarget } from "./studyGames";
import { studyStory } from "./studyStory";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import type { GameStage, StudyResult } from "../../api/study";
import { planStudy, studyDetails } from "./presentation";
import { studyColumns, outputsFor } from "./studyCard";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { columnLabel, rateLabels } from "../../lib/studyDisplay";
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
    expect(plan.answer.outputs!.keys[0]).toBe("normalized");
    const { container } = render(
      <StudyHeadline
        result={r}
        plan={plan}
        style={style}
        wording="Points per 36 minutes"
      />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent("26.7");
      expect(card).not.toHaveTextContent("26.733");
      expect(card).toHaveTextContent("PTS/36 min");
      expect(card).not.toHaveTextContent("0.7426");
    }
    expect(studyColumns(r).slice(0, 2)).toEqual(["games", "normalized"]);
    expect(new Set(studyColumns(r))).toEqual(new Set(Object.keys(r.columns)));
    const grid = evidence(r, undefined, plan).grid;
    expect(grid.columns.find((c) => c.featured)?.name).toBe("PTS/36 min");
    expect(grid.rows[0]).toContain("26.7");
    expect(grid.columns.slice(0, 3).map((c) => c.name)).toEqual([
      "Player",
      "GP",
      "PTS/36 min",
    ]);
  },
);

it("respects the rank even when it selects an intermediate result and keeps the unscaled basis when requested", () => {
  const { r, stage } = rate();
  stage.rank = { column: "pace_base", order: "desc" };
  expect(studyColumns(r)[1]).toBe("pace_base");
  delete stage.rank;
  stage.compute!.pop();
  delete r.columns.normalized;
  expect(planStudy(r).answer.outputs?.keys).toEqual(["pace_base"]);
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

function sample() {
  const { r, stage } = rate();
  const row = r.rows[0];
  delete stage.compute;
  stage.measures = ["avg_pts"];
  stage.window = { mode: "first", size: 10 };
  r.columns = {
    games: r.columns.games,
    avg_pts: {
      label: "Points per game",
      unit: "PTS/G",
      precision: 2,
      dimension: "PTS/G",
    },
    slots: {
      label: "Clock positions",
      unit: "positions",
      dimension: "positions",
      precision: 0,
    },
  };
  row.values = {
    games: 10,
    slots: 10,
    avg_pts: 27.7,
    first_date: "2025-10-22",
    last_date: "2025-11-11",
  };
  return { r, stage, row };
}

it.each(["Classic", "Comparison", "Context", "Minimal"])(
  "keeps a player's first games on a %s scoring card and in Share",
  (style) => {
    const { r } = sample();
    const plan = planStudy(r);
    const { container } = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="PPG" />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(
        /Rae Hill.*First 10 games.*27\.7 PPG.*2025–26.*Oct 22.*Nov 11/,
      );
      if (style === "Classic")
        expect(card).toHaveTextContent(
          "Rae Hill averaged 27.7 points in his first 10 games of the 2025–26 regular season.",
        );
      expect(card).not.toHaveTextContent(/positions|stretches|1 player/i);
    }
    const data = evidence(r, undefined, plan);
    expect(data.wording).toMatch(/Rae Hill.*First 10 games.*PPG.*2025–26/);
    expect(data.grid.columns.map((c) => c.name).join(" ")).not.toMatch(
      /clock positions|games · games|appearances · positions/i,
    );
  },
);

it("distinguishes an ordered filter before and after a window, and names a short sample", () => {
  const { r, stage, row } = sample();
  stage.steps = [{ wl: "W" }];
  expect(planStudy(r).answer.single?.heading).toBe("First 10 wins");
  delete stage.steps;
  stage.window!.after = [{ wl: "W" }];
  row.values.games = 4;
  expect(planStudy(r).answer.single?.end).toContain(
    "4 wins among his first 10 games",
  );
  // The specialist remains available for results without the dated projection.
  expect(studyStory(r)).toMatchObject({
    heading: "First 10 games → Wins",
    sample: expect.stringContaining("4 games"),
  });
  stage.window = { mode: "last", size: 12, clock: "team" };
  expect(planStudy(r).story).toMatchObject({
    heading: "Last 12 team games",
    conditions: "10 of 12 available",
  });
  stage.minimums = [{ stat: "games", minimum: 4, by: ["player"] }];
  expect(planStudy(r).story?.conditions).toContain("Minimum 4 games");
  row.evidence.membership_complete = false;
  expect(planStudy(r).story).toBeUndefined();
});

it("explains opponent strength, attempts, cutoff ties and the sequence of selection without dropping the rate", () => {
  const { r, stage, row } = sample();
  stage.member = {
    stage: "opponents",
    on: { opponent: "team", season: "season" },
  };
  stage.steps = [{ last: 30 }];
  r.request.stages.unshift({
    name: "opponents",
    kind: "ratings",
    season: stage.season,
    season_type: stage.season_type,
    measures: ["off_rating"],
    rank: { column: "off_rating", order: "desc", within: ["season"], top: 6 },
  });
  r.stages.unshift({
    ...r.stages[0],
    kind: "ratings",
    name: "opponents",
    keys: ["team", "season"],
  });
  stage.measures = ["fg_pct"];
  r.columns.fg_pct = {
    unit: "fraction",
    label: "FG%",
    dimension: "fraction",
    precision: 2,
  };
  row.values.fg_pct = 2 / 5;
  row.rate_inputs.fg_pct = [16, 40];
  const plan = planStudy(r);
  expect(plan.story).toMatchObject({
    heading: "Last 30 games → Against top 6 offenses → First 10 games",
    value: "40.0%",
    unit: "FG%",
    sample: expect.stringContaining("16 of 40 attempts"),
  });
  expect(plan.standalone).toContain(
    "points scored per 100 possessions, highest first. Cutoff ties included.",
  );
  r.stages[0].rank_complete = false;
  expect(planStudy(r).story).toBeUndefined();
  r.stages[0].rank_complete = true;
  stage.member.on.opponent = "player";
  expect(planStudy(r).story).toBeUndefined();
});

it("prioritizes both requested measures over the clock, and preserves the qualifier", () => {
  const { r, stage, row } = sample();
  stage.measures.push("avg_reb");
  r.columns.avg_reb = {
    ...r.columns.avg_pts,
    label: "Rebounds per game",
    unit: "REB/G",
  };
  row.values.avg_reb = 7.62;
  stage.steps = [{ venue: "away" }];
  expect(planStudy(r).answer.single).toMatchObject({
    heading: "First 10 road games",
    readings: [
      { unit: "PPG", value: "27.7" },
      { unit: "RPG", value: "7.6" },
    ],
  });
  row.values.avg_reb = null;
  expect(planStudy(r).answer.single).toBeUndefined();
  expect(planStudy(r).story).toBeUndefined();
});

function field() {
  const { r, stage } = rate();
  delete stage.player_ids;
  stage.rank = { column: "normalized", order: "desc" };
  stage.minimums = [{ stat: "games", minimum: 30, by: ["player"] }];
  r.group_count = 5;
  r.has_more = true;
  r.complete = r.rank_complete = r.membership_complete = false;
  r.additional_possible_groups = 2;
  const row = r.rows[0];
  Object.assign(row.evidence, {
    verified_rank: 1,
    verified_tied: 1,
    position_complete: false,
    ties_complete: false,
    rank_range: [1, 3],
  });
  return { r, row };
}

it("shows a provisional position, the actual ranked output and its minimum without claiming a winner", () => {
  const { r, row } = field();
  const plan = planStudy(r);
  const { container } = render(
    <StudyHeadline result={r} plan={plan} wording="Scoring per 36 minutes" />,
  );
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent("No confirmed leader");
    expect(card).toHaveTextContent("Rank range 1–3");
    expect(card).toHaveTextContent("Ties uncertain");
    expect(card).toHaveTextContent("PTS/36 min");
    expect(card).toHaveTextContent("26.7");
    expect(card).not.toHaveTextContent("26.733");
    expect(card).toHaveTextContent(/30 games/);
    expect(card).not.toHaveTextContent(/normalized|First place confirmed/);
  }
  row.evidence.eligibility_complete = false;
  expect(studyDetails(planStudy(r)).displayed).toEqual([]);
  row.evidence.eligibility_complete = true;
  r.offset = 3;
  expect(studyDetails(planStudy(r)).displayed).toEqual([]);
});

it("can confirm first place independently of the scoring interval and the rest of the field", () => {
  const { r, row } = field();
  row.rank = row.tied = 1;
  Object.assign(row.evidence, {
    position_complete: true,
    ties_complete: true,
    rank_range: [1, 1],
    uncertain_measures: ["normalized"],
    value_ranges: { normalized: [24, 28] },
  });
  const { container } = render(
    <StudyHeadline result={r} wording="Scoring per 36 minutes" />,
  );
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent("First place confirmed");
    expect(card).toHaveTextContent("Other results may change");
    expect(card).toHaveTextContent(/24.*28/);
    expect(card).not.toHaveTextContent(/26\.733|0\.7426/);
  }
  row.evidence.ties_complete = false;
  expect(studyDetails(planStudy(r)).displayed).toEqual([]);
});

it("keeps the full rate and formats the weighted denominator identically in a card, table and graphic", () => {
  const { r, stage, row } = sample();
  stage.measures = ["ts_pct"];
  r.columns.ts_pct = {
    label: "TS%",
    unit: "fraction",
    dimension: "ts_pct",
    precision: 2,
  };
  const denominator = 725.6800000000001;
  row.values.ts_pct = 479 / denominator;
  row.rate_inputs.ts_pct = [479, denominator];
  // Incomplete population coverage keeps the detailed card.
  r.complete = false;
  const { container } = render(
    <StudyHeadline result={r} wording="True shooting" />,
  );
  expect(rateLabels(row, "ts_pct")).toEqual(["479", "725.68"]);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(/66\.0%.*479 \/ 725\.68/);
    expect(card).not.toHaveTextContent("725.6800");
  }
  expect(evidence(r).grid.rows[0]).toContain("66.0% · 479/725.68");
  expect(row.rate_inputs.ts_pct).toEqual([479, denominator]);
  row.rate_inputs.ts_pct = [0, null];
  row.evidence.rate_ranges = { ts_pct: [null, [10.00001, 10.00002]] };
  expect(rateLabels(row, "ts_pct")).toEqual(["0", "10.00001–10.00002"]);
  delete row.evidence.rate_ranges;
  expect(rateLabels(row, "ts_pct")).toEqual(["0", null]);
});

it("ranks a scoped average without treating cumulative cutoffs as co-headlines", () => {
  const { r, stage, row } = sample();
  delete stage.player_ids;
  stage.rank = { column: "avg_pts", order: "desc" };
  stage.measures.push("total_minutes");
  stage.having = [{ column: "total_minutes", op: "ge", value: 150 }];
  stage.window!.after = [{ wl: "W" }];
  row.values.games = 7;
  row.values.total_minutes = 206;
  r.columns.total_minutes = rate().r.columns.total_minutes;
  r.group_count = 84;
  r.rank_complete = true;
  r.note_info = [{ code: "short_window", count: 10 }];
  r.notes = [
    "Windows shorter than 10 positions are included with the observed size.",
  ];
  row.rank = row.tied = 1;
  Object.assign(row.evidence, {
    verified_rank: 1,
    verified_tied: 1,
    position_complete: true,
    ties_complete: true,
  });
  const { container } = render(
    <StudyHeadline result={r} wording="Highest scoring average" />,
  );
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent("Highest PPG · First 10 games → Wins");
    expect(card).toHaveTextContent(/Rae Hill.*27\.7.*7 games.*Oct.*Nov/);
    expect(card).toHaveTextContent(
      "150+ total minutes · 84 qualifying players · Shorter samples included",
    );
    expect(card).toHaveTextContent(
      "Rae Hill led with 27.7 points per game in 7 wins among his first 10 games.",
    );
    expect(card).not.toHaveTextContent(/206|Clock positions/);
  }
  stage.steps = [{ venue: "away" }];
  delete stage.window!.after;
  stage.rank.order = "asc";
  r.complete = false;
  expect(planStudy(r).story).toMatchObject({
    heading: "Lowest PPG · First 10 road games",
    coverage: expect.stringContaining("First place confirmed"),
  });
  row.evidence.ties_complete = false;
  expect(planStudy(r).story).toBeUndefined();
  row.evidence.ties_complete = true;
  row.evidence.uncertain_measures = ["avg_pts"];
  expect(planStudy(r).story).toBeUndefined();
  row.evidence.uncertain_measures = [];
  stage.opponent_ids = [7];
  expect(planStudy(r).story).toBeUndefined();
});

it.each([
  ["total_fg3m", "FG3M", 25, "made 25 threes"],
  ["avg_ftm", "FTM/G", 5.32, "made 5.3 free throws per game"],
  ["total_fga", "FGA", 158, "attempted 158 field goals"],
  ["ts_pct", "fraction", 0.6495, "had a true shooting percentage of 65.0%"],
  [
    "efg_pct",
    "fraction",
    0.468,
    "had an effective field goal percentage of 46.8%",
  ],
] as const)(
  "uses the basketball meaning of %s on a study and its graphic",
  (key, unit, n, sentence) => {
    const { r, stage, row } = sample();
    stage.measures = [key];
    delete row.values.avg_pts;
    r.columns[key] = {
      label: key,
      unit,
      precision: unit.endsWith("/G") || unit === "fraction" ? 2 : 0,
      dimension: key,
    };
    row.values[key] = n;
    const { container } = render(<StudyHeadline result={r} wording={key} />);
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(
        "Rae Hill " + sentence + " in his first 10 games",
      );
      expect(card).not.toHaveTextContent(/totaled .*made/);
    }
  },
);

function uncertain() {
  const { r, row, stage } = sample();
  r.complete = false;
  const trace = r.stages[0];
  trace.complete = false;
  trace.excluded = { unresolved: 3 };
  stage.steps = [{ stat: "minutes", min_value: 28 }];
  r.note_info = [
    { code: "excluded_support", count: 3 },
    { code: "marked_values" },
  ];
  r.notes = [
    "The supporting sample omits 3 rows with unresolved appearances or conditions.",
    "Marked values can change when unresolved records are settled.",
  ];
  row.values.avg_pts = row.values.last_date = null;
  row.context.window_size = "10 of 10";
  row.evidence.uncertain_measures = ["avg_pts", "last_date"];
  row.evidence.value_ranges = {
    avg_pts: [23.1, 23.4],
    last_date: ["2025-11-07", "2025-11-11"],
  };
  row.evidence.outcomes = [
    { last_date: "2025-11-11", avg_pts: 23.1 },
    { last_date: "2025-11-07", avg_pts: 23.4 },
  ];
  return { r, row, stage };
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps possible averages tied to their actual end dates on the %s card",
  (style) => {
    const { r } = uncertain();
    const plan = planStudy(r);
    const { container } = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="PPG" />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(
        /Rae Hill.*23.1 PPG.*Nov 11, 2025.*23.4 PPG.*Nov 7, 2025/,
      );
      expect(card).toHaveTextContent(
        /first 10 games with at least 28 minutes/i,
      );
      expect(card).toHaveTextContent(/3 games.*unresolved.*one possible/i);
      expect(card).toHaveTextContent(/2025–26/);
      expect(card).not.toHaveTextContent(
        /qualifying stretches|positions|marked values|omits 3 rows/i,
      );
    }
    expect(plan.story?.gameSample).toBeUndefined();
    expect(evidence(r, undefined, plan).wording).toContain("one possible");
  },
);

it("labels bounds as ranges and never pairs endpoints or asserts uncertain games", () => {
  const { r, row, stage } = uncertain();
  delete row.evidence.outcomes;
  row.evidence.value_ranges.avg_pts = [23.01, 23.04];
  const { container } = render(<StudyHeadline result={r} wording="PPG" />);
  expect(container).toHaveTextContent(/23.01–23.04 PPG/);
  expect(container).toHaveTextContent(/Possible range/i);
  expect(container).toHaveTextContent(/Nov 7.*Nov 11/);
  expect(planStudy(r).story?.gameSample).toBeUndefined();
  stage.window!.after = [{ wl: "W" }];
  expect(planStudy(r).story).toBeUndefined();
  delete stage.window!.after;
  row.evidence.membership_complete = false;
  expect(planStudy(r).story).toBeUndefined();
  row.evidence.membership_complete = true;
  row.values.games = 7;
  expect(planStudy(r).story).toBeUndefined();
  row.values.games = 10;
  row.evidence.value_ranges.avg_pts = [23, 12];
  expect(planStudy(r).story).toBeUndefined();
});

it("exports each supported date with its own average without changing Share's row scope", () => {
  const { r, row } = uncertain();
  row.evidence.outcomes!.push({ last_date: "2025-11-07", avg_pts: 23.2 });
  row.values.first_date = "2025-10-27";
  const plan = planStudy(r);
  const { grid } = evidence(r, undefined, plan);
  expect(grid.rows).toEqual([
    [
      "Rae Hill",
      "10",
      "23.1 · Nov 11, 2025\n23.4 · Nov 7, 2025\n23.2 · Nov 7, 2025",
      "Oct 27, 2025",
    ],
  ]);
  expect(grid.columns[2]).toMatchObject({
    name: "Possible PPG · last game",
    fixed: true,
  });
  expect(plan.story?.alternatives).toBeUndefined();
  expect(plan.story?.value).toBe("23.1–23.4");
  row.evidence.outcomes![0].last_date = "2025-11-21";
  expect(planStudy(r).story).toBeUndefined();
});

it("shows the original one-player finding over its paged drill without treating the page as the sample", () => {
  const { r, stage } = rate();
  r.stages[0].groups = 1;
  r.drill = 0;
  r.has_more = true;
  const entry = {
    stage: stage.name,
    game: {
      player_id: 9,
      player_name: "Rae Hill",
      game_id: "0022500001",
      game_date: "2026-01-14",
      team_id: 1610612754,
      team_abbr: "IND",
      opponent_team_id: 1610612753,
      opponent_team_abbr: "ORL",
      wl: "W" as const,
      venue: "home",
      pts: 21,
      reb: 9,
      ast: 4,
      stats: { season: stage.season },
    },
  };
  r.support = { count: 74, records: [entry], linked_groups: 0, links: [] };
  expect(planStudy(r).story?.gameSample?.games).toBe(74);
  const { container } = render(
    <StudyHeadline result={r} wording="Internal stage" />,
  );
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent("26.7");
    expect(el).not.toHaveTextContent("26.733");
    expect(el).toHaveTextContent("74 games");
    expect(el).not.toHaveTextContent(/Internal stage|0.7426/);
  }
  r.support.count = 1;
  expect(planStudy(r).story).toBeUndefined();
  r.support.count = 74;
  r.stages[0].groups = 2;
  expect(planStudy(r).story).toBeUndefined();
  r.stages[0].groups = 1;
  entry.game.player_id = 8;
  expect(planStudy(r).story).toBeUndefined();
  entry.game.player_id = 9;
  r.support.scope = "Some games only";
  expect(planStudy(r).story).toBeUndefined();
});

it("shares column choices across a table projection, never across a change of inputs, view or generation", () => {
  const { r } = rate();
  const a = planStudy(r).answer;
  const page = {
    ...r,
    rows: r.rows.map((row, i) => ({ ...row, drill_index: i })),
  };
  const outputs = outputsFor(page, a.outputs);
  expect(outputs).toBe(a.outputs);
  expect(studyColumns(page, undefined, outputs)[1]).toBe("normalized");
  expect(outputsFor({ ...page, generation: "changed" }, a.outputs)).not.toBe(
    outputs,
  );
  expect(
    outputsFor({ ...page, columns: { ...page.columns } }, a.outputs),
  ).not.toBe(outputs);
  const { r: changed, stage } = rate();
  stage.compute = stage.compute?.slice(0, 1);
  const second = outputsFor({ ...changed, columns: page.columns }, a.outputs);
  expect(second.ordered[0]).toBe("pace_base");
});

it("uses the typed scale of a supporting rate and the actual credit in each heading", () => {
  const { r } = rate();
  r.columns.pace_base.label = "PTS/48 min";
  r.columns.normalized.label = "PTS/100 poss";
  r.columns.total_pts.label = "Total rebounds";
  r.columns.total_minutes.label = "Offensive rebounds";
  const plan = planStudy(r);
  expect(columnLabel(r, "pace_base")).toBe("PTS/min");
  expect(columnLabel(r, "normalized")).toBe("PTS/36 min");
  expect(columnLabel(r, "total_pts")).toBe("Total points");
  expect(columnLabel(r, "total_minutes")).toMatch(/minutes/i);
  const grid = evidence(r, undefined, plan).grid;
  expect(grid.columns.map((c) => c.name)).toContain("PTS/min");
  expect(grid.columns.map((c) => c.name).join(" ")).not.toMatch(
    /48 min|100 poss|rebounds/i,
  );
});

it.each(["rate", "avg_reb", "slots", "ft_pct", "total_reb"])(
  "keeps the rate unit for a formula named %s in any style or copy",
  (id) => {
    const { r, stage } = rate(),
      row = r.rows[0];
    stage.compute!.pop();
    stage.compute![0].id = id;
    r.columns[id] = { ...r.columns.pace_base, label: id };
    row.values[id] = row.values.pace_base;
    for (const k of ["pace_base", "normalized"]) {
      delete r.columns[k];
      delete row.values[k];
    }
    const plan = planStudy(r);
    expect(plan.answer.outputs!.keys).toEqual([id]);
    expect(studyColumns(r)[1]).toBe(id);
    expect(plan.answer.measures[0].label).toBe("PTS/min");
    expect(evidence(r, undefined, plan).grid.columns[2].name).toBe("PTS/min");
    for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
      const { container } = render(
        <StudyHeadline result={r} plan={plan} style={style} wording="Result" />,
      );
      for (const card of [container, copyCard(container)]) {
        expect(card).toHaveTextContent("0.7426");
        expect(card).toHaveTextContent("PTS/min");
        expect(card).not.toHaveTextContent(/RPG|REB|FT%|clock positions/i);
      }
    }
  },
);

// A calculation-only step retains source identity and box credits. Moving
// the scale or ratio need not change the answer, its units or its drill.
function projected(index = 1) {
  const { r, stage } = rate();
  r.generation = "published";
  Object.assign(r.rows[0].values, {
    first_date: "2025-10-22",
    last_date: "2026-04-11",
  });
  const formulas = stage.compute!.splice(index);
  Object.assign(r.stages[0], {
    kind: "games",
    parents: [],
    groups: 1,
    inputs: 1,
  });
  r.request.stages.push(
    { kind: "derive", name: "work", source: stage.name, compute: formulas },
    { kind: "derive", name: "last", source: "work" },
  );
  r.stages.push(
    { ...r.stages[0], kind: "derive", name: "work", parents: [stage.name] },
    { ...r.stages[0], kind: "derive", name: "last", parents: ["work"] },
  );
  r.view = "last";
  return r;
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps minutes and headline when calculations preserve every group in %s",
  (style) => {
    const faces = new Set<string>();
    for (const index of [0, 1, 2]) {
      const r = projected(index),
        plan = planStudy(r);
      const file = evidence(r, undefined, plan);
      const { container, unmount } = render(
        <StudyHeadline
          result={r}
          plan={plan}
          style={style}
          wording="unavailable"
        />,
      );
      for (const view of [container, copyCard(container)]) {
        expect(view).toHaveTextContent(
          /Rae Hill.*26\.7.*PTS\/36 min.*2,595 minutes.*74 games.*2025–26/,
        );
        expect(view).not.toHaveTextContent(
          /0\.7426|normalized|players|groups|work/i,
        );
      }
      faces.add(container.textContent);
      expect(file.wording).toMatch(/Rae Hill.*PTS\/36 min.*2025–26/);
      expect(file.grid.rows[0].slice(0, 3)).toEqual(["Rae Hill", "74", "26.7"]);
      const item = studyLog(r, plan.story, plan.answer);
      expect(item).toMatchObject({
        total: 74,
        drill: 0,
        stage: { name: "sample" },
        result: { view: "last" },
      });
      expect(item?.fields[0]).toBe("pts");
      expect(item?.result.request).toBe(r.request);
      unmount();
    }
    expect(faces.size).toBe(1);
  },
);
it("keeps both Q4 operands and their source positions through a calculation-only projection", () => {
  const { study: r } = pair();
  const original = planStudy(r).answer;
  Object.assign(r.stages[0], {
    kind: "games",
    parents: [],
    groups: 2,
    inputs: 2,
  });
  r.request.stages.push({ kind: "derive", name: "copy", source: "base" });
  r.stages.push({
    ...r.stages[0],
    kind: "derive",
    name: "copy",
    parents: ["base"],
  });
  r.view = "copy";
  const answer = planStudy(r).answer;
  expect(answer.comparison).toBe("subjects");
  expect(answer.gaps).toEqual(original.gaps);
  expect(
    answer.ordered.map((x) => studyTarget(answer, x, x.name)?.drill),
  ).toEqual([1, 0]);
  for (const view of ["copy", "base"]) {
    const result = { ...r, view };
    const plan = planStudy(result);
    const table = orderedGroups(
      result,
      undefined,
      plan.answer.tableOrder,
    ) as StudyResult;
    expect(table.rows.map((x) => x.keys.player)).toEqual([9, 2]);
    expect(table.rows.map((x) => plan.answer.locate(x)?.drill)).toEqual([1, 0]);
    expect(evidence(table, undefined, plan).grid.rows.map((x) => x[0])).toEqual(
      ["North Park", "East Lake"],
    );
    const selected = exportSelection(table, 0, 1);
    const download = JSON.parse(report(selected, "json"));
    expect(download.result.rows).toHaveLength(1);
    expect(download.result.rows[0]).toMatchObject({
      keys: { player: 9 },
      drill_index: 1,
    });
    expect(report(selected, "csv")).toContain("North Park");
    expect(report(selected, "csv")).not.toContain("East Lake");
    const sorted = { ...result, order_by: "avg_pts" };
    expect(
      orderedGroups(sorted, undefined, planStudy(sorted).answer.tableOrder)
        .rows,
    ).toBe(result.rows);
    const partial = {
      ...result,
      rows: result.rows.slice(0, 1),
      has_more: true,
    };
    expect(orderedGroups(partial, undefined, plan.answer.tableOrder).rows).toBe(
      partial.rows,
    );
  }
});
it("does not flatten a filtered, ranked, incomplete or unrelated view", () => {
  for (const change of [
    (r: StudyResult) => {
      r.request.stages[1].having = [
        { column: "normalized", op: "ge", value: 17 },
      ];
    },
    (r: StudyResult) => {
      r.request.stages[0].rank = { column: "total_pts", order: "desc" };
    },
    (r: StudyResult) => {
      r.stages[0].groups = 2;
    },
    (r: StudyResult) => {
      r.stages[0].complete = false;
    },
    (r: StudyResult) => {
      r.stages[1].parents = ["elsewhere"];
    },
    (r: StudyResult) => {
      r.stages[1].keys = ["team"];
    },
    (r: StudyResult) => {
      r.rows[0].values.pace_base = 0.74;
    },
  ]) {
    const r = projected();
    change(r);
    expect(planStudy(r).answer.single).toBeUndefined();
  }
});

it("keeps independent rates in declaration order when one moves to a later step", () => {
  const r = projected(2),
    [source, next] = r.request.stages;
  if (source.kind !== "games" || next.kind !== "derive") throw Error();
  source.measures.push("total_ast");
  r.columns.total_ast = {
    ...r.columns.total_pts,
    label: "Assists",
    unit: "AST",
  };
  r.columns.minute2 = { ...r.columns.pace_base, unit: "AST/min" };
  r.columns.second = { ...r.columns.normalized, unit: "AST/36 min" };
  next.compute = [
    { id: "minute2", op: "ratio", args: ["total_ast", "total_minutes"] },
    { id: "second", op: "product", args: [36, "minute2"] },
  ];
  const v = r.rows[0].values;
  v.total_ast = 403;
  v.minute2 = 403 / 2595;
  v.second = v.minute2 * 36;
  const plan = planStudy(r);
  expect(plan.answer.single?.standalone).toContain(
    "Per 36 minutes · PTS · AST",
  );
  expect(plan.answer.measures.map((c) => c.label)).toEqual([
    "PTS/36 min",
    "AST/36 min",
  ]);
  expect(studyColumns(r).slice(0, 3)).toEqual([
    "games",
    "normalized",
    "second",
  ]);
  expect(
    evidence(r, undefined, plan)
      .grid.columns.slice(0, 4)
      .map((c) => c.name),
  ).toEqual(["Player", "GP", "PTS/36 min", "AST/36 min"]);
});

it("projects a separately opened games source like its standalone sample without dropping the rest of the study", () => {
  const r = projected(2);
  r.view = "sample";
  r.stages[0].cutoff = "2026-04-11";
  const direct = {
    ...r,
    request: { ...r.request, stages: r.request.stages.slice(0, 1) },
    stages: r.stages.slice(0, 1),
  };
  const active = planStudy(r);
  expect(active.answer.single?.standalone).toContain("36");
  const log = studyLog(r, active.story, active.answer);
  expect(log?.result).toBe(r);
  expect(log?.projection).toBeUndefined();
  expect(log?.stage.name).toBe("sample");
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const show = (result: StudyResult) =>
      copyCard(
        render(<StudyHeadline result={result} wording="hidden" style={style} />)
          .container,
      ).textContent;
    expect(show(r)).toBe(show(direct));
  }
  for (const change of [
    (s: StudyResult) => (s.stages[0].parents = ["missing"]),
    (s: StudyResult) => (s.stages[0].groups = 0),
    (s: StudyResult) => (s.stages[0].name = "last"),
    (s: StudyResult) => (s.stages[0].additional_possible_groups = 1),
    (s: StudyResult) => (s.stages[0].membership_complete = false),
  ]) {
    const invalid = structuredClone(r);
    change(invalid);
    expect(planStudy(invalid).answer.single).toBeUndefined();
  }
});
