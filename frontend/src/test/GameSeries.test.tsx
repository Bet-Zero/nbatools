import { previousField } from "../lib/studies";
import StudyAnswer from "../components/study/StudyAnswer";
import { localStudyPage } from "../lib/collection";
import AnswerChart from "../components/explore/AnswerChart";
import { studyLog } from "../components/explore/studyGames";
import { solo } from "./answerSamples";
import StudyHeadline from "../components/explore/StudyHeadline";
import { planStudy } from "../components/explore/presentation";
import { answerFor } from "../components/explore/answer";
import type { StudyResult } from "../api/study";
import { expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { answer, games, open } from "./singleFixture";
import type { GameResult } from "../api/search";
import { GameHeadline } from "../components/results/patterns/GameAnswer";
import { orderedGroups } from "../lib/groupDisplay";
import { byGame } from "../lib/gameSeries";
import { exportSelection, extend } from "../lib/collection";
import { collectionPageSize } from "../api/collectionBudget";
import { report } from "../lib/resultExport";
import { evidence } from "../components/explore/evidence";
import { copyCard } from "../components/explore/snapshot";

function series(): GameResult {
  const r = answer("average");
  r.request = {
    ...r.request,
    steps: [],
    group_by: ["player", "game"],
    start_date: "2025-11-01",
    end_date: "2025-11-30",
    period: "H1",
  };
  r.unit = "PTS / H1";
  r.group_count = games.length;
  r.period_measure = "avg_pts";
  r.membership_complete = true;
  r.rows = [2, 5, 1, 4, 0, 3].map((i) => {
    const g = games[i],
      pts = g.pts!;
    return {
      ...r.rows[0],
      line: undefined,
      group: { player: 42, game: g.game_id },
      game_ids: [g.game_id],
      value: pts,
      answer_value: pts,
      sample: {
        ...r.matched,
        games: 1,
        performances: 1,
        start_date: g.game_date,
        end_date: g.game_date,
        wins: 1,
        losses: 0,
        total: pts,
        average: pts,
        totals: { pts },
      },
      evidence: {
        sample_complete: true,
        uncertain_measures: [],
        eligibility_complete: true,
        membership_complete: true,
        position_complete: null,
        ties_complete: null,
        verified_rank: null,
        verified_tied: null,
        rank_range: null,
        value_ranges: {},
      },
    };
  });
  return r;
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps the subject and the latest game credits in %s and its graphic",
  (style) => {
    const result = series();
    const { container } = render(
      <article>
        <GameHeadline result={result} style={style} />
      </article>,
    );
    const card = container.querySelector("article")!;
    for (const node of [card, copyCard(card)]) {
      expect(node).toHaveTextContent(
        /Sam Wing.*H1 PTS by game.*14\s*Nov 27.*20\s*Nov 26.*15\s*Nov 25/i,
      );
      expect(node).toHaveTextContent(/6 games.*November 2025/);
      expect(node).not.toHaveTextContent(
        /by player and game|2025-11-|14\.0|undefined/i,
      );
      if (style === "Classic")
        expect(node).toHaveTextContent(
          /averaged 23.0 points in the first half/,
        );
    }
  },
);

it("orders a complete list by date without renumbering games or changing the drill", async () => {
  const r = series();
  const original = r.rows.map((x) => x.game_ids[0]);
  const sorted = orderedGroups(r) as GameResult;
  expect(sorted.rows.map((x) => x.game_ids[0])).toEqual(
    games.map((x) => x.game_id),
  );
  expect(sorted.rows.map((x) => x.drill_index)).toEqual([4, 2, 0, 5, 3, 1]);
  expect(r.rows.map((x) => x.game_ids[0])).toEqual(original);
  const file = evidence(sorted);
  expect(file.grid.columns.map((c) => c.name)).toEqual([
    "Game",
    "H1 PTS",
    "Final",
  ]);
  expect(file.grid.rows[0]).toEqual(["2025-11-27", "14", "Win"]);
  expect(report(sorted, "txt")).toContain("H1 PTS 14 ·");
  expect(file.wording).toMatch(/Sam Wing.*H1 PTS.*November 2025/);
  const { sent } = open(r);
  const table = await screen.findByRole("table", { name: "Game results" });
  expect(within(table).getAllByRole("row")[1]).toHaveTextContent(
    /Nov 27, 2025.*14.*Win/,
  );
  fireEvent.click(within(table).getByRole("button", { name: "H1 PTS" }));
  await within(table).findByRole("columnheader", { name: /H1 PTS/ });
  expect(within(table).getAllByRole("row")[1]).toHaveTextContent(
    /Nov 22, 2025.*48/,
  );
  expect(sent).toHaveLength(1);
});

it("leaves a page in source order and never calls its endpoints the latest games", () => {
  const r = series();
  r.has_more = true;
  r.rows = r.rows.slice(0, 2);
  expect(orderedGroups(r)).toBe(r);
  expect(answerFor(r).series?.summary).toMatchObject({
    kind: "byGame",
    examples: [],
    summary: { value: "23.0" },
  });
});

it("keeps the pooled rate when the latest games have no attempts, and still shows a real zero", () => {
  const r = series();
  r.request.metric = "ft_pct";
  r.request.calculation = "rate";
  r.period_measure = "ft_pct";
  r.unit = "FT%";
  const shots = (n: number, d: number) => ({
    numerator: n,
    denominator: d,
    average: d ? n / d : null,
    total: null,
  });
  r.rows.forEach((row, i) => {
    const { start_date } = row.sample;
    const attempts = start_date! >= "2025-11-26" ? 0 : 2;
    row.sample = { ...row.sample, ...shots(i < 2 ? 1 : 0, attempts) };
    row.value = row.answer_value = row.sample.average;
  });
  r.qualified = { ...r.qualified, ...shots(2, 8) };
  expect(answerFor(r).series?.summary).toMatchObject({
    kind: "byGame",
    examples: [],
    summary: {
      value: "25.0%",
      unit: "overall",
      basis: "2 of 8 · No attempts in the latest 2 games",
    },
  });
  // This auxiliary field isn't the one checked against makes / attempts.
  r.rows[0].sample.average = 0.125;
  expect(answerFor(r).series?.credits.get(0)?.text).toBe("50.0%");
  const last = r.rows[4];
  last.sample = { ...last.sample, ...shots(0, 2) };
  last.value = last.answer_value = 0;
  r.qualified = { ...r.qualified, ...shots(2, 10) };
  expect(answerFor(r).series?.summary).toMatchObject({
    kind: "byGame",
    rateBasis: "Overall · 20.0% (2/10)",
    examples: [
      { value: "0.0%", makes: "0/2" },
      { value: "—", makes: "No attempts" },
    ],
  });
});

it("keeps rank, duplicate IDs, uncertain groups and unrelated subjects out of the game overview", () => {
  const r = series();
  expect(
    byGame({ ...r, request: { ...r.request, rank: "desc" } }),
  ).toBeUndefined();
  expect(
    byGame({ ...r, rows: [r.rows[0], ...r.rows.slice(0, 5)] }),
  ).toBeUndefined();
  expect(byGame({ ...r, membership_complete: false })).toBeUndefined();
  expect(
    byGame({ ...r, request: { ...r.request, player_ids: [41] } }),
  ).toBeUndefined();
  r.rows[0].evidence!.uncertain_measures = ["avg_pts"];
  expect(byGame(r)).toBeUndefined();
});

it("keeps a single verified game with its final, withholds a mismatched box, and distinguishes no attempts from missing the shot", () => {
  const r = series(),
    row = r.rows[0],
    g = games[2];
  r.drill = 0;
  r.rows = [row];
  const credit = {
    ...g,
    stats: {
      ...g.stats,
      period: "H1",
      final_team_pts: 100,
      final_opp_pts: 92,
      fgm: 0,
      fga: 0,
    },
  };
  row.value = [credit];
  expect(answerFor(r).selected).toMatchObject({
    kind: "selection",
    heading: "Nov 25, 2025",
    measure: { value: "15", basis: "Final · @ BOS · W 100–92" },
  });
  credit.stats.final_team_pts = 87;
  expect(answerFor(r).selected).toMatchObject({
    measure: { basis: "Final · @ BOS · W" },
  });
  credit.stats.final_team_pts = 100;
  r.request.steps = [{ wl: "W" }, { last: 3 }];
  expect(answerFor(r).selected).toMatchObject({
    detail: expect.stringMatching(/Full-game wins → Last 3/),
  });
  r.request.steps = [];
  row.value = [{ ...credit, player_id: 999 }];
  expect(answerFor(r).selected).toBeUndefined();
  row.value = [credit];
  r.request.metric = "fg_pct";
  r.request.calculation = "rate";
  r.unit = "FG%";
  r.period_measure = "fg_pct";
  row.sample = {
    ...row.sample,
    numerator: 0,
    denominator: 0,
    total: null,
    average: null,
  };
  row.answer_value = null;
  expect(answerFor(r).selected).toMatchObject({
    kind: "selection",
    sentence: "Sam Wing attempted no field goals in the first half.",
    measure: { value: "—" },
  });
  row.sample.denominator = 3;
  row.answer_value = 0;
  expect(answerFor(r).selected).toBeUndefined();
  credit.stats.fga = 3;
  expect(answerFor(r).selected).toMatchObject({
    kind: "selection",
    measure: { value: "0.0%" },
  });
});

it("honors a non-scoring game list through sorting, date selection and a restricted download", () => {
  const r = series();
  r.unit = "games";
  r.request.calculation = "games";
  r.request.metric = "ast";
  r.request.period = null;
  r.period_measure = undefined;
  r.qualified = { ...r.qualified, total: 42, average: 7 };
  r.matched = r.qualified;
  for (const row of r.rows) {
    const g = games.find((g) => g.game_id === row.group?.game)!;
    const ast = g.pts === 14 ? 8 : g.pts === 15 ? 6 : 7;
    row.value = [{ ...g, ast, stats: { ...g.stats, ast } }];
    row.answer_value = undefined;
    row.sample = {
      ...row.sample,
      total: ast,
      average: ast,
      totals: { pts: g.pts!, ast },
    };
  }
  const sorted = orderedGroups(r, {
    column: "value",
    label: "AST",
    ascending: false,
  }) as GameResult;
  expect(answerFor(sorted).series?.summary).toMatchObject({
    kind: "byGame",
    label: "AST",
    sentence: expect.stringContaining("42 assists"),
  });
  const file = evidence(sorted);
  expect(file.grid.rows[0]).toEqual(["2025-11-27\n@ BOS", "8", "Win"]);
  expect(file.label).toMatch(/Sorted by AST desc/);
  const one = exportSelection(sorted, 0, 1);
  const text = report(one, "txt");
  expect(text).toMatch(/opponent team abbr BOS/);
  expect(text).toMatch(/group answer 1 · AST 8 · value 8/);
  expect(text).not.toContain(games[1].game_id);
  const csv = report(one, "csv");
  expect(csv).toContain('"game_date"');
  expect(csv).toContain('"BOS"');
  expect(csv.split("\r\n")).toHaveLength(2);
  expect(JSON.parse(report(one, "json"))).toMatchObject({
    display_unit: "AST",
    result: {
      rows: [
        { drill_index: 4, value: [{ game_id: games[0].game_id, ast: 8 }] },
      ],
    },
  });
  const drill = { ...r, drill: 4, rows: [sorted.rows[0]] };
  expect(answerFor(drill).selected).toMatchObject({
    measure: { value: "8", unit: "AST" },
  });
  const box = sorted.rows[0].value;
  if (Array.isArray(box)) box[0].ast = 0;
  expect(byGame(sorted)).toBeUndefined();
});

it("rejects conflicting aggregate credits and an overlap across otherwise valid pages", async () => {
  const r = series();
  expect(
    byGame({ ...r, qualified: { ...r.qualified, average: 999 } }),
  ).toBeUndefined();
  const first = { ...r, rows: r.rows.slice(0, 3), has_more: true };
  const next = {
    ...r,
    rows: r.rows.slice(2, 5),
    offset: 3,
    page_size: collectionPageSize,
  };
  vi.stubGlobal("fetch", async () => Response.json({ ok: true, result: next }));
  await expect(extend(first, new AbortController().signal)).rejects.toThrow(
    /selection changed/,
  );
  next.rows = r.rows.slice(3);
  await expect(
    extend(first, new AbortController().signal),
  ).resolves.toMatchObject({
    rows: r.rows.map(({ game_ids }) => ({ game_ids })),
    has_more: false,
  });
});

function namedSeries() {
  const { study, s } = solo(true, false),
    game = series(),
    sample = study.rows[0];
  const dates = {
    start_date: game.request.start_date,
    end_date: game.request.end_date,
  };
  s.by = ["player", "game"];
  Object.assign(s, dates, { period: "H1", player_ids: [42] });
  study.columns.avg_pts.unit = "PTS/H";
  Object.assign(study.stages[0], {
    inputs: 6,
    groups: 6,
    excluded: {},
    keys: s.by,
    period: "H1",
  });
  Object.assign(study, {
    cutoff: "2026-04-12",
    support: null,
    drill: null,
    page_size: 25,
  });
  study.stages[0].notes = [];
  study.group_count = 6;
  study.rows = game.rows.map((x) => {
    const id = x.game_ids[0];
    return {
      ...sample,
      labels: { player: "Sam Wing", game: id },
      keys: { player: 42, game: id },
      values: {
        first_date: x.sample.start_date!,
        last_date: x.sample.end_date!,
        games: 1,
        avg_pts: x.sample.total!,
      },
    };
  });
  return { game, study, s };
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "reads a games stage as the same dated performance series in %s",
  (style) => {
    const { study, game } = namedSeries();
    const { container } = render(
      <article>
        <StudyHeadline result={study} style={style} wording="Other" />
      </article>,
    );
    for (const el of [
      container,
      copyCard(container.querySelector("article")!),
    ]) {
      expect(el).toHaveTextContent(
        /Sam Wing.*H1 PTS by game.*14\s*Nov 27.*20\s*Nov 26.*15\s*Nov 25/i,
      );
      if (style === "Classic")
        expect(el).toHaveTextContent(/averaged 23.0 points in the first half/);
      expect(el).toHaveTextContent(/6 games.*November 2025/);
      expect(el).not.toHaveTextContent(
        /groups|002250|14\.0|undefined|unranked/i,
      );
    }
    expect(answerFor(game).layout).toBe("series");
    expect(answerFor(study).layout).toBe("series");
  },
);
it("orders named games and retains source ordinals, not row offsets, in the evidence", () => {
  const { study } = namedSeries();
  const ordered = orderedGroups(study) as StudyResult;
  expect(ordered.rows.map((x) => x.drill_index)).toEqual([4, 2, 0, 5, 3, 1]);
  const plan = planStudy(study),
    file = evidence(ordered, undefined, plan);
  expect(file.grid.columns.map((x) => x.name)).toEqual(["Game", "H1 PTS"]);
  expect(file.grid.rows[0]).toEqual(["2025-11-27", "14"]);
  const sorted = localStudyPage(study, {
    request: study.request,
    generation: study.generation,
    view: study.view,
    order_by: "-avg_pts",
  })!;
  const byPoints = evidence(sorted, undefined, planStudy(sorted));
  expect(byPoints.label).toContain("Sorted by H1 PTS ↓");
  expect(byPoints.grid.rows[0]).toEqual(["2025-11-22", "48"]);
  expect(file.wording).toMatch(/Sam Wing.*H1 PTS.*November 2025/);
});
it("names the sample on a first page without claiming a latest date or inferring an average", () => {
  const { study } = namedSeries();
  study.rows = study.rows.slice(0, 2);
  study.has_more = true;
  const { container } = render(
    <StudyHeadline result={study} style="Classic" wording="Other" />,
  );
  expect(container).toHaveTextContent(/Sam Wing.*H1 PTS by game.*6\s*games/i);
  expect(container).not.toHaveTextContent(/groups|002250|latest|averaged/i);
  expect(container).toHaveTextContent(/Examples.*15\s*Nov 25.*48\s*Nov 22/);
  expect(orderedGroups(study)).toBe(study);
});
it("withholds a whole series when IDs, stage, dates, completeness or measurements disagree", () => {
  for (const change of [
    (r: StudyResult) => (r.rows[0].keys.game = r.rows[1].keys.game),
    (r: StudyResult) =>
      (r.rows[0].values.first_date = r.rows[1].values.first_date),
    (r: StudyResult) => (r.rows[0].values.games = 2),
    (r: StudyResult) => (r.rows[0].values.avg_pts = 8.5),
    (r: StudyResult) => (r.rows[0].evidence.uncertain_measures = ["avg_pts"]),
    (r: StudyResult) => (r.stages[0].excluded.unresolved = 1),
    (r: StudyResult) => (r.membership_complete = false),
    (r: StudyResult) => (r.rows[0].keys.player = 2),
    (r: StudyResult) => (r.rows[1].values.avg_pts = null),
    (r: StudyResult) => r.request.stages.push(r.request.stages[0]),
  ]) {
    const { study } = namedSeries();
    change(study);
    expect(answerFor(study).layout).not.toBe("series");
  }
});

it("keeps game identity across pages and refuses a duplicated game or changed edition", async () => {
  const { study: r } = namedSeries();
  const first = { ...r, rows: r.rows.slice(0, 3), has_more: true };
  const next = {
    ...r,
    offset: 3,
    page_size: collectionPageSize,
    rows: r.rows.slice(2, 5),
  };
  vi.stubGlobal("fetch", async () => Response.json({ ok: true, result: next }));
  const join = () => extend(first, new AbortController().signal);
  await expect(join()).rejects.toThrow(/selection changed/);
  next.rows = r.rows.slice(3);
  next.generation = "other";
  await expect(join()).rejects.toMatchObject({ code: "generation_changed" });
  next.generation = r.generation;
  const data = await join();
  expect(answerFor(data).series?.summary).toMatchObject({
    summary: { value: "23.0" },
    examples: [{ value: "14" }, { value: "20" }, { value: "15" }],
  });
});

it("opens a verified point with the same period, player, date, score and original record", () => {
  const { study } = namedSeries();
  const g = {
    ...games[2],
    stats: {
      ...games[2].stats,
      period: "H1",
      final_team_pts: 100,
      final_opp_pts: 92,
    },
    team_id: 1610612737,
  };
  study.drill = 0;
  study.rows = study.rows.slice(0, 1);
  study.support = {
    count: 1,
    links: [],
    linked_groups: 0,
    records: [{ stage: study.view, game: g, context: {}, links: [] }],
  };
  const plan = planStudy(study);
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const { container } = render(
      <StudyHeadline result={study} style={style} wording="Other" />,
    );
    for (const c of [container, copyCard(container)]) {
      expect(c).toHaveTextContent(
        /Sam Wing.*Nov 25, 2025.*15\s*H1 PTS.*Final · @ BOS · W 100–92/,
      );
      expect(c).not.toHaveTextContent(/002250|2025-11|supporting record/);
      if (style === "Classic")
        expect(c).toHaveTextContent(/scored 15 points in the first half/);
    }
  }
  expect(studyLog(study, plan.story, plan.answer)?.initial?.[0].game).toBe(g);
  expect(evidence(study, undefined, plan).grid.rows[0]).toContain("15");
  for (const change of [
    { player_id: 1 },
    { game_id: games[1].game_id },
    { pts: 10 },
    { stats: { ...g.stats, period: "H2" } },
  ]) {
    study.support.records[0].game = { ...g, ...change };
    const bad = planStudy(study);
    expect(bad.answer.layout).toBeUndefined();
    expect(studyLog(study, bad.story, bad.answer)).toBeUndefined();
  }
});

it("keeps one credit per date when that same credit arrives as a named column", async () => {
  const r = series();
  delete r.request.period;
  delete r.period_measure;
  r.unit = "PPG";
  r.request.analysis = {
    version: "1",
    measures: ["avg_pts"],
    minimums: [],
    having: [],
    within: [],
  };
  for (const row of r.rows) row.values = { avg_pts: row.answer_value };
  const sorted = orderedGroups(r) as GameResult;
  const file = evidence(sorted);
  expect(file.grid.columns.map((c) => c.name)).toEqual([
    "Game",
    "PTS",
    "Final",
  ]);
  expect(file.grid.rows[0]).toEqual(["2025-11-27", "14", "Win"]);
  const { sent } = open(r);
  const table = await screen.findByRole(
    "table",
    { name: "Game results" },
    { timeout: 5000 },
  );
  expect(within(table).getAllByRole("columnheader")).toHaveLength(3);
  expect(table.querySelectorAll("tbody [data-featured]")).toHaveLength(6);
  expect(within(table).getAllByRole("row")[1]).toHaveTextContent(
    /Nov 27, 2025.*14Win/,
  );
  fireEvent.click(within(table).getByRole("button", { name: "PTS" }));
  await within(table).findByRole("columnheader", { name: /PTS/ });
  expect(within(table).getAllByRole("row")[1]).toHaveTextContent(
    /Nov 22, 2025.*48/,
  );
  expect(sent).toHaveLength(1);
});

it.each(["game", "study"] as const)(
  "binds the game and subject by key on %s, and drills by source position",
  (kind) => {
    const r = namedSeries()[kind];
    if ("view" in r) {
      const s = r.request.stages[0];
      if (s.kind !== "games") throw Error();
      s.by = ["game", "player"];
      r.stages[0].keys = [...s.by];
    } else r.request.group_by = ["game", "player"];
    const request = structuredClone(r.request);
    const a = answerFor(r);
    expect(a.layout).toBe("series");
    const { container } = render(
      "view" in r ? (
        <StudyHeadline result={r} style="Classic" wording="hidden" />
      ) : (
        <GameHeadline result={r} style="Classic" />
      ),
    );
    for (const e of [container, copyCard(container)]) {
      expect(e).toHaveTextContent(
        /Sam Wing.*H1 PTS by game.*14\s*Nov 27.*20\s*Nov 26/,
      );
      expect(e).not.toHaveTextContent(/groups|002250|unranked/i);
    }
    const first = orderedGroups(r).rows[0];
    expect(first.drill_index).toBe(4);
    expect(a.locate(first)?.row).toBe(r.rows[4]);
    expect(r.request).toEqual(request);
    if ("view" in r) {
      r.stages[0].keys = ["player"];
      expect(answerFor(r).series).toBeUndefined();
    }
  },
);

function windowShots() {
  const { study, s, game } = namedSeries();
  const measures = ["fg3_pct", "total_fg3a", "total_fg3m"] as const;
  const by = ["opponent", "game", "player"] as const;
  delete s.period;
  delete study.stages[0].period;
  s.by = [...by];
  study.stages[0].keys = s.by;
  s.steps = [{ venue: "home" }];
  s.window = { mode: "first", size: 6 };
  s.measures = [...measures];
  for (const [i, k] of measures.entries())
    study.columns[k] = {
      ...study.columns.avg_pts,
      unit: ["fraction", "FG3A", "FG3M"][i],
    };
  delete game.request.period;
  delete game.period_measure;
  game.unit = "3P%";
  Object.assign(game.request, {
    calculation: "rate",
    metric: "fg3_pct",
    group_by: [...by],
    steps: [{ venue: "home" }, { last: 6 }],
    analysis: {
      version: "1",
      measures: [...measures],
      minimums: [],
      within: [],
      having: [],
    },
  });
  for (const [i, row] of study.rows.entries()) {
    const g = game.rows[i];
    const opponent = i % 2 ? 1610612738 : 1610612748;
    const date = g.sample.start_date!;
    const fg3a = date === "2025-11-22" ? 0 : 4,
      fg3m = fg3a ? i % 3 : 0;
    const fg3_pct = fg3a ? fg3m / fg3a : null;
    const values = { fg3_pct, total_fg3a: fg3a, total_fg3m: fg3m };
    row.keys.opponent = opponent;
    row.labels.opponent = i % 2 ? "BOS" : "MIA";
    row.values = {
      first_date: date,
      last_date: date,
      games: 1,
      slots: 6,
      ...values,
    };
    row.rate_inputs = { fg3_pct: [fg3m, fg3a] };
    g.group!.opponent = opponent;
    g.sample = {
      ...g.sample,
      totals: { fg3a, fg3m },
      numerator: fg3m,
      denominator: fg3a,
      total: null,
      average: fg3_pct,
    };
    g.value = g.answer_value = fg3_pct;
    g.values = values;
    g.rate_inputs = { fg3_pct: [fg3m, fg3a] };
  }
  game.qualified = {
    ...game.qualified,
    total: null,
    average: 5 / 20,
    numerator: 5,
    denominator: 20,
    totals: { fg3a: 20, fg3m: 5 },
  };
  return { game, s, study };
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps games, opponents and the first qualifying window together in %s",
  (style) => {
    const { study } = windowShots();
    const sorted = orderedGroups(study) as StudyResult;
    expect(sorted.rows.map((x) => x.drill_index)).toEqual([1, 3, 5, 0, 2, 4]);
    const plan = planStudy(study);
    expect(plan.answer.layout).toBe("series");
    const { container } = render(
      <StudyHeadline
        result={study}
        plan={plan}
        wording="unrelated text"
        style={style}
      />,
    );
    for (const view of [container, copyCard(container)]) {
      expect(view).toHaveTextContent(/Sam Wing.*3P% by game.*Nov 22.*Nov 23/i);
      expect(view).toHaveTextContent(/first 6 home games/i);
      expect(view).toHaveTextContent(/25\.0%/);
      expect(view).not.toHaveTextContent(
        /002250|positions|stretch|groups|unrelated|latest/i,
      );
    }
    const file = evidence(sorted, undefined, plan);
    expect(file.grid.rows[0].join(" ")).toMatch(
      /2025-11-22.*BOS.*No attempts/s,
    );
    expect(file.grid.rows[2].join(" ")).toMatch(
      /2025-11-24.*BOS.*50\.0%.*2\/4/s,
    );
    expect(file.wording).toMatch(/first 6 home games/i);
  },
);
it("preserves the same shooting sample in reverse input order, including a zero, without manufacturing a rate for zero attempts", () => {
  for (const reverse of [false, true]) {
    const { study, s, game } = windowShots();
    if (reverse) {
      s.measures.reverse();
      game.request.analysis!.measures.reverse();
      game.request.metric = "fg3m";
      game.request.calculation = "total";
      for (const row of game.rows) {
        row.value =
          row.answer_value =
          row.sample.total =
            row.values!.total_fg3m!;
        row.sample.average = row.sample.total;
        row.sample.numerator = row.sample.denominator = null;
      }
      Object.assign(game.qualified, {
        average: 5 / 6,
        total: 5,
        numerator: null,
        denominator: null,
      });
    }
    delete s.window;
    s.steps = game.request.steps;
    for (const row of study.rows) delete row.values.slots;
    for (const result of [study, game]) {
      const answer = answerFor(result);
      expect(answer.layout).toBe("series");
      expect(answer.series?.summary?.summary).toMatchObject({
        value: "25.0%",
        unit: "3P%",
      });
      expect(answer.series?.credits.get(1)?.raw).toBe(null);
      expect(answer.series?.credits.get(0)?.raw).toBe(0);
      const file = evidence(
        orderedGroups(result),
        undefined,
        undefined,
        undefined,
        answer,
      );
      expect(file.grid.rows[0].join(" ")).toMatch(
        /2025-11-27.*MIA.*25.0%.*1\/4/s,
      );
      expect(file.grid.rows[5].join(" ")).toMatch(
        /2025-11-22.*BOS.*No attempts/s,
      );
    }
  }
});
it("keeps every requested per-game credit without repeating the GP or adding window metadata", () => {
  const { study, s, game } = namedSeries();
  s.measures = ["avg_pts", "avg_reb", "total_ast"];
  study.columns.avg_reb = { ...study.columns.avg_pts, unit: "REB/half" };
  study.columns.total_ast = { ...study.columns.avg_pts, unit: "AST" };
  for (const [i, row] of study.rows.entries()) {
    const g = game.rows[i];
    g.values = { avg_pts: g.sample.total!, avg_reb: i, total_ast: 8 };
    g.sample.totals = { ...g.sample.totals, reb: i, ast: 8 };
    Object.assign(row.values, g.values);
  }
  delete game.request.period;
  delete game.period_measure;
  game.unit = "PPG";
  game.request.analysis = {
    version: "1",
    measures: ["avg_pts", "avg_reb", "total_ast"],
    minimums: [],
    within: [],
    having: [],
  };
  for (const result of [study, game]) {
    const tag = "view" in result ? "H1 " : "";
    const a = answerFor(result);
    expect(a.layout).toBe("series");
    const { grid } = evidence(
      orderedGroups(result),
      undefined,
      undefined,
      undefined,
      a,
    );
    expect(grid.columns.map((c) => c.name).slice(0, 4)).toEqual([
      "Game",
      tag + "PTS",
      tag + "REB",
      tag + "AST",
    ]);
    expect(grid.rows[0].slice(0, 4)).toEqual(["2025-11-27", "14", "4", "8"]);
    expect(a.series?.standalone).toMatch(/PTS.*REB.*AST/);
    const { container } = render(
      "view" in result ? (
        <StudyHeadline result={result} style="Classic" wording="unrelated" />
      ) : (
        <GameHeadline result={result} style="Classic" />
      ),
    );
    for (const view of [container, copyCard(container)]) {
      expect(view).toHaveTextContent(
        /Nov 27.*14\s*(H1 )?PTS.*4\s*(H1 )?REB.*8\s*(H1 )?AST/,
      );
      expect(view).toHaveTextContent(/6 games/i);
    }
    const chart = render(<AnswerChart answer={a} />);
    const choose = within(chart.container).getByRole("combobox", {
      name: "Chart statistic",
    });
    fireEvent.change(choose, { target: { value: "total_ast" } });
    expect(chart.container).toHaveTextContent(/Nov 27, 2025.*8 (H1 )?AST/);
    expect(chart.container).not.toHaveTextContent(/14 (H1 )?PTS/);
  }
});
it("withholds dated formula shortcuts for conflicting credits, dimensions, positions or clocks", () => {
  for (const mutate of [
    (r: ReturnType<typeof windowShots>) => {
      r.s.window!.clock = "team";
    },
    (r: ReturnType<typeof windowShots>) => {
      r.s.window!.after = [{ wl: "W" }];
    },
    (r: ReturnType<typeof windowShots>) => {
      r.study.rows[0].values.slots = 5;
    },
    (r: ReturnType<typeof windowShots>) => {
      delete r.study.rows[1].keys.opponent;
    },
    (r: ReturnType<typeof windowShots>) => {
      r.study.rows[0].values.total_fg3a = 3;
    },
    (r: ReturnType<typeof windowShots>) => {
      r.study.rows[0].values.total_fg3m = 1;
    },
  ]) {
    const each = windowShots();
    mutate(each);
    expect(answerFor(each.study).series).toBeUndefined();
  }
  const { game } = windowShots();
  game.rows[2].sample.totals!.fg3a = 44;
  expect(answerFor(game).series).toBeUndefined();
});

it("retains every verified credit when the selected date opens its single game log, with no repeat evidence load", async () => {
  const r = series(),
    row = r.rows[0];
  r.drill = 0;
  r.rows = [row];
  delete r.request.period;
  delete r.period_measure;
  r.unit = "PPG";
  r.request.analysis = {
    version: "1",
    measures: ["avg_pts", "total_ast"],
    minimums: [],
    within: [],
    having: [],
  };
  const g = {
    ...games[2],
    ast: 8,
    stats: {
      ...games[2].stats,
      ast: 8,
      final_team_pts: 100,
      final_opp_pts: 92,
    },
  };
  row.sample.totals = { ...row.sample.totals, ast: 8 };
  row.value = [g];
  row.values = { avg_pts: 15, total_ast: 8 };
  const a = answerFor(r);
  expect(a.layout).toBe("selected");
  expect(
    evidence(r, undefined, undefined, undefined, a).grid.rows[0].slice(-2),
  ).toEqual(["15", "8"]);
  const { sent } = open(r, undefined, [g]);
  expect(
    await screen.findByText(/Game log$/i, {}, { timeout: 5000 }),
  ).toBeInTheDocument();
  const line = document.querySelector("tr[data-game]");
  expect(line).toHaveAttribute("data-game", g.game_id);
  expect(line).toHaveTextContent(/15.*8/);
  expect(sent).toHaveLength(1);
});

it("keeps a changed edition or view out of a prepared series download", () => {
  const { game, study } = namedSeries();
  const g = answerFor(game);
  const old = planStudy(study);
  for (const changed of [
    { ...study, generation: "another" },
    { ...study, cutoff: "1998-06-01" },
    { ...study, drill: 1 },
    { ...study, request: structuredClone(study.request) },
  ]) {
    expect(evidence(changed, undefined, old)).toEqual(evidence(changed));
  }
  const changedGame = { ...game, cutoff: "2001-01-31" };
  expect(
    evidence(changedGame, undefined, undefined, undefined, g).label,
  ).not.toBe("By game");
});

it("only reuses the verified dates for the same result object", () => {
  for (const r of [series(), namedSeries().study]) {
    const plan = answerFor(r);
    const first = orderedGroups(r, undefined, plan.tableOrder);
    expect(first.rows.map((row) => row.drill_index)).toEqual([
      4, 2, 0, 5, 3, 1,
    ]);
    const next = structuredClone(r);
    next.generation = "refresh";
    if ("view" in next) next.rows[0].keys.game = next.rows[1].keys.game;
    else next.rows[0].game_ids = [];
    expect(orderedGroups(next, undefined, plan.tableOrder)).toBe(next);
    expect(answerFor(next).series).toBeUndefined();
  }
});

it("announces the same shooting measure and actual date key as the dated cells", () => {
  const { study } = windowShots();
  study.columns.fg3_pct.label = "FT%";
  const a = answerFor(study);
  Object.assign(study, {
    unmatched: {},
    withheld: [],
    possible_entrants: [],
    notes: [],
  });
  const { container } = render(
    <StudyAnswer
      result={study}
      tools={(x) => x}
      answer={a}
      onOpen={vi.fn()}
      onPage={vi.fn()}
    />,
  );
  const th = container.querySelector("button[data-column=fg3_pct]");
  expect(th).toHaveTextContent("3P%");
  expect(th).toHaveAccessibleName("Sort by 3P%");
});

function rankedDrills() {
  const { study, s } = namedSeries();
  const r = series();
  const g = {
    ...games[2],
    team_id: 1610612737,
    stats: {
      ...games[2].stats,
      period: "H1",
      final_team_pts: 100,
      final_opp_pts: 92,
    },
  };
  r.rows = r.rows.slice(0, 1);
  study.rows = study.rows.slice(0, 1);
  for (const data of [r, study]) {
    data.drill = 1;
    data.rank_complete = true;
    const x = data.rows[0];
    x.rank = 2;
    x.tied = 1;
    Object.assign(x.evidence!, {
      verified_rank: 2,
      verified_tied: 1,
      position_complete: true,
      ties_complete: true,
    });
  }
  s.rank = { column: "total_pts", order: "desc" };
  s.measures = ["total_pts"];
  s.by = ["player", "game", "opponent"];
  study.stages[0].keys = s.by;
  study.stages[0].rank_complete = true;
  delete s.player_ids;
  study.columns.total_pts = {
    label: "Intermediate caption",
    unit: "PTS",
    dimension: "PTS",
    precision: 0,
  };
  delete study.columns.avg_pts;
  study.rows[0].keys.opponent = g.opponent_team_id;
  study.rows[0].labels.opponent = "BOS";
  delete study.rows[0].values.avg_pts;
  study.rows[0].values.total_pts = g.pts!;
  study.support = {
    count: 1,
    links: [],
    linked_groups: 0,
    records: [{ stage: study.view, game: g, context: {}, links: [] }],
  };
  r.request.rank = "desc";
  r.request.calculation = "total";
  r.request.player_ids = [];
  r.request.group_by = ["player", "game", "opponent"];
  r.rows[0].group!.opponent = g.opponent_team_id;
  r.rows[0].value = [g];
  r.unit = "PTS";
  r.period_measure = "total_pts";
  return { r, study, g };
}

it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "opens the actual ranked box as a dated performance in %s",
  (style) => {
    const { r, study } = rankedDrills();
    expect(answerFor(r).selected?.readings).toEqual(
      answerFor(study).selected?.readings,
    );
    for (const result of [r, study]) {
      const a = answerFor(result);
      const x = a.selected;
      expect(x?.who).toBe("Sam Wing");
      expect(a.ranking).toBeUndefined();
      const ui = render(
        "view" in result ? (
          <StudyHeadline result={result} style={style} wording="unused" />
        ) : (
          <GameHeadline result={result} style={style} />
        ),
      ).container;
      for (const card of [ui, copyCard(ui)]) {
        expect(card).toHaveTextContent("Sam Wing");
        expect(card).toHaveTextContent(/Nov 25, 2025/);
        expect(card).toHaveTextContent(/#2|Rank 2/);
        expect(card).toHaveTextContent(/15 H1 PTS/);
        expect(card).toHaveTextContent(/BOS.*100–92/);
        expect(card).not.toHaveTextContent(
          /002250|supporting record|Intermediate|groups/,
        );
      }
      const graphic = evidence(result, undefined, undefined, undefined, a);
      expect(graphic.wording).toMatch(/#2|Rank 2/);
      if ("view" in result)
        expect(studyLog(result, undefined, a)).toMatchObject({
          id: 42,
          initial: result.support!.records,
        });
    }
  },
);
it("withholds a ranked credit when the game, reported rank, result basis, team or player disagrees", () => {
  for (const edit of [
    "rank",
    "game",
    "points",
    "credit",
    "position",
    "team",
    "player",
    "day",
    "period",
    "ambiguous",
  ]) {
    const { r, study, g } = rankedDrills();
    if (edit === "game") g.game_id = "other";
    if (edit === "credit") {
      r.rows[0].answer_value = 190;
      study.rows[0].values.total_pts = 190;
    }
    if (edit === "position") {
      for (const d of [r, study]) {
        d.rows[0].rank = 10;
        d.rows[0].evidence!.verified_rank = 10;
      }
    }
    if (edit === "points") g.pts = 600;
    if (edit === "day") g.game_date = "2025-11-20";
    if (edit === "player") g.player_id = 99;
    if (edit === "team") g.opponent_team_id = 500;
    if (edit === "period") g.stats.period = "Q2";
    if (edit === "rank") {
      r.rows[0].evidence!.verified_rank = 3;
      study.rows[0].evidence.verified_rank = 3;
    }
    if (edit === "ambiguous") {
      study.support!.count = 2;
      r.has_more = true;
    }
    expect(answerFor(r).selected, edit).toBeUndefined();
    expect(answerFor(study).selected, edit).toBeUndefined();
  }
});

it("keeps a scoped player ranking on a drill even when the unopened name is missing", () => {
  const { study } = rankedDrills();
  const stage = study.request.stages[0];
  if (stage.kind !== "games") throw Error();
  stage.player_ids = [81, 42];
  const parent = structuredClone(study);
  parent.drill = null;
  parent.support = null;
  parent.rows.unshift({
    ...parent.rows[0],
    labels: { player: "Zara Hall", game: "left" },
    keys: { player: 81, game: "left" },
  });
  parent.rows.push({ ...parent.rows[0], keys: { player: 81, game: "more" } });
  const cold = answerFor(study);
  expect(cold.selected?.scope).toMatch(
    /Among 2 selected players.*name unavailable/i,
  );
  expect(cold.selected?.scope).not.toContain("81");
  expect(studyLog(study, undefined, cold)?.id).toEqual(42);
  const names = previousField(study, parent);
  const opened = planStudy(study, undefined, names).answer;
  expect(opened.selected?.scope).toContain("Among Zara Hall and Sam Wing");
  expect(opened.selected?.game).toBe(study.support!.records[0].game);
  for (const edit of [
    "generation",
    "cutoff",
    "step",
    "disagreement",
    "other view",
  ]) {
    const bad = structuredClone(parent);
    if (edit === "generation") bad.generation = "prior";
    if (edit === "cutoff") bad.cutoff = "2025-12-01";
    if (edit === "step" && bad.request.stages[0].kind === "games")
      bad.request.stages[0].steps = [{ wl: "W" }];
    if (edit === "disagreement")
      bad.rows[2].labels = { player: "Wrong", game: "more" };
    if (edit === "other view") bad.view = "side";
    expect(previousField(study, bad), edit).toBeUndefined();
  }
});

function provisionalDrill() {
  const { r, study, g } = rankedDrills();
  r.request.limit = study.request.stages[0].rank!.top = 4;
  r.request.include_ties = true;
  r.excluded = study.stages[0].excluded.unresolved = 16;
  r.display_complete =
    study.stages[0].complete =
    study.stages[0].rank_complete =
    study.stages[0].membership_complete =
      false;
  for (const x of [r, study]) {
    x.complete = x.membership_complete = x.rank_complete = false;
    x.additional_possible_groups = 3;
    x.note_info = [{ code: "provisional_rank" }];
    x.notes = [
      "Showing the top 4 ranks on verified inputs. Ranks, ties or membership may change.",
    ];
    const row = x.rows[0];
    Object.assign(row.evidence!, {
      position_complete: false,
      ties_complete: false,
      rank_range: [2, 5],
      membership_complete: false,
    });
    if ("keys" in row) row.rank = row.tied = null;
  }
  return { r, study, g };
}
it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "keeps a verified game from a provisional ranking in perspective in %s",
  (style) => {
    const { r, study, g } = provisionalDrill();
    for (const x of [r, study]) {
      const a = answerFor(x);
      expect(a.ranking).toBeUndefined();
      expect(a.selected?.game).toBe(g);
      expect(a.selected?.readings[0]).toMatchObject({
        unit: "H1 PTS",
        value: "15",
      });
      expect(a.selected?.standalone).toMatch(
        /verified.*#2.*2–5.*16 unresolved/is,
      );
      const ui = render(
        "view" in x ? (
          <StudyHeadline result={x} style={style} wording="unused" />
        ) : (
          <GameHeadline result={x} style={style} />
        ),
      ).container;
      for (const c of [ui, copyCard(ui)]) {
        expect(c).toHaveTextContent(/Sam Wing.*#2.*Nov 25, 2025/i);
        expect(c).toHaveTextContent(/Provisional rank 2–5/i);
        expect(c).toHaveTextContent(
          /may fall|place on the list|stay on the list/i,
        );
        expect(c).not.toHaveTextContent(
          /groups|verified inputs|00225|place confirmed/i,
        );
      }
      const graphic = evidence(x, undefined, undefined, undefined, a);
      expect(graphic.wording).toContain("2–5");
      expect(graphic.grid.rows).toHaveLength(1);
    }
  },
);
it("preserves the certainty of a selected place and uncertainty in its tie", () => {
  const { r, study } = provisionalDrill();
  for (const x of [r, study]) {
    const row = x.rows[0];
    row.rank = 2;
    Object.assign(row.evidence!, {
      position_complete: true,
      rank_range: null,
      membership_complete: true,
    });
    const a = answerFor(x);
    expect(a.selected?.standalone).toMatch(/#2.*tie.*uncertain/is);
    expect(a.selected?.standalone).not.toMatch(/provisional rank|first place/i);
  }
});
it.each([
  "game",
  "measure",
  "rank",
  "proof",
  "side",
  "credit",
  "date",
  "unknown",
  "cutoff",
])(
  "declines a contradictory or unsupported selected provisional performance · %s",
  (edit) => {
    const { r, study, g } = provisionalDrill();
    if (edit === "game") g.game_id = "conflict";
    if (edit === "side") g.opponent_team_id = 42;
    if (edit === "date") g.game_date = "2025-11-24";
    if (edit === "credit") {
      Object.assign(g.stats, { pts: 77 });
      g.pts = 77;
    }
    for (const x of [r, study]) {
      const e = x.rows[0].evidence!;
      if (edit === "measure") e.uncertain_measures = ["total_pts"];
      if (edit === "rank") e.rank_range = [1, 1];
      if (edit === "proof") e.eligibility_complete = false;
      if (edit === "unknown") e.verified_tied = null;
      if (edit === "cutoff") e.verified_rank = 8;
      expect(answerFor(x).selected).toBeUndefined();
    }
  },
);

function assistList() {
  const r = answer("games");
  r.request.metric = "ast";
  r.request.steps = [{ last: 8 }, { venue: "away" }];
  r.rows[0].value = games.slice(0, 5).map((g, i) => {
    const ast = [5, 12, 3, 10, 4][i];
    return { ...g, ast, stats: { ...g.stats, ast } };
  });
  r.matched =
    r.qualified =
    r.rows[0].sample =
      { ...r.qualified, total: 42, average: 7 };
  return r;
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "identifies games from the most recent appearances before filtering in %s",
  (style) => {
    const result = assistList();
    const { container, rerender } = render(
      <article>
        <GameHeadline result={result} style={style} />
      </article>,
    );
    const card = container.querySelector("article")!;
    for (const node of [card, copyCard(card)]) {
      expect(node).toHaveTextContent(
        /AST by game.*Latest 3.*5\s*Nov 27.*12\s*Nov 26.*3\s*Nov 25/i,
      );
      expect(node).toHaveTextContent(/recent appearances.*up to 8.*→ road/i);
      expect(node).toHaveTextContent(/6 road games/i);
      expect(node).toHaveTextContent(/2025–26 regular season/);
      expect(node).not.toHaveTextContent(/last 8 road|PPG|RPG/i);
      if (style === "Classic")
        expect(node).toHaveTextContent(/Sam Wing had 42 assists/i);
    }
    const reverse = assistList();
    reverse.request.steps = [{ venue: "away" }, { last: 6 }];
    rerender(
      <article>
        <GameHeadline result={reverse} style={style} />
      </article>,
    );
    for (const node of [card, copyCard(card)]) {
      expect(node).toHaveTextContent(/last 6 road games/i);
      expect(node).not.toHaveTextContent(/→|up to 8/i);
    }
  },
);

it("retains the requested upper bound when there are fewer than that many road appearances", () => {
  const r = assistList();
  r.request.steps = [{ venue: "away" }, { last: 10 }];
  const a = answerFor(r).single!;
  expect(a.heading).toMatch(/AST by game/);
  expect(a.conditions).toMatch(/up to 10 road games/i);
  expect(a.context).toMatch(/6 road games/i);
  expect(a.end).not.toMatch(/last 10/);
});

it("never presents an unverified prefix as individual game credits", () => {
  for (const fault of [
    "ids",
    "credit",
    "negative",
    "excess",
    "date",
    "team",
    "uncertain",
  ]) {
    const r = assistList();
    const row = r.rows[0];
    if (!Array.isArray(row.value)) throw Error();
    const g = row.value[1];
    if (fault === "ids") row.game_ids[1] = row.game_ids[0];
    if (fault === "credit") g.stats!.ast = 1;
    if (fault === "negative") g.stats!.ast = g.ast = -1;
    if (fault === "excess") g.stats!.ast = g.ast = 42;
    if (fault === "date") g.game_date = "2025-11-25";
    if (fault === "team") {
      r.request.team_ids = [9999];
    }
    if (fault === "uncertain") g.stats!.ast_max = 13;
    expect(answerFor(r).single?.heading ?? "", fault).not.toMatch(/Latest 3/i);
  }
});

it("retains the appearance clock and the subsequent venue filter on both dated result formats", () => {
  const { game, study, s } = namedSeries();
  delete s.period;
  delete study.stages[0].period;
  delete game.request.period;
  delete game.period_measure;
  delete game.request.start_date;
  delete game.request.end_date;
  delete s.start_date;
  delete s.end_date;
  study.columns.avg_pts.unit = "PPG";
  game.unit = "PPG";
  game.request.steps = s.steps = [{ last: 8 }, { venue: "away" }];
  for (const r of [game, study]) {
    const series = answerFor(r).series!;
    expect(series.summary?.heading).toMatch(/PTS by game.*Latest 3/i);
    expect(series.summary?.sentence).toMatch(/6 road games/);
    expect(series.summary?.scope).toMatch(
      /recent appearances.*up to 8.*→ Road/,
    );
    expect(series.standalone).toMatch(/recent appearances.*up to 8.*→ Road/);
  }
});

it("does not use one franchise ID or the first evidence page as a club proof", () => {
  const r = series();
  const proof = {
    team_id: 1610612737,
    team_abbr: "ATL",
    first_season: "2025-26",
    last_season: "2025-26",
  };
  r.qualified.teams = 1;
  r.rows = r.rows.slice(0, 2);
  r.has_more = true;
  r.page_size = 2;
  for (const row of r.rows) row.club = { ...proof };
  const unproven = answerFor(r);
  expect(unproven.series?.art).toEqual({ person: 42 });
  expect(unproven.team).toBeUndefined();
  r.group_club = { ...proof, subject: "player", id: 42 };
  expect(answerFor(r).series?.art).toMatchObject({ team: "ATL", person: 42 });
  r.rows[0].club = null;
  expect(answerFor(r).series?.art).toEqual({ person: 42 });
});

it.each(["team", "player"] as const)(
  "binds a constant %s without using the first displayed game as a roster",
  (subject) => {
    const r = series(),
      team = subject === "team",
      id = team ? 1610612737 : 42,
      name = team ? "Atlanta Hawks" : "Sam Wing";
    r.request.subject = subject;
    r.request.group_by = ["game"];
    r.request.player_ids = team ? undefined : [id];
    r.request.team_ids = team ? [id] : undefined;
    r.identities = {
      players: team ? [] : [{ id, name }],
      teams: team ? [{ id, name, abbr: "ATL" }] : [],
    };
    r.qualified.teams = 1;
    for (const row of r.rows) {
      row.group = { game: row.game_ids[0] };
      row.sample.teams = 1;
      row.player_name = row.player_id = null;
      row.team_id = row.team_name = null;
      row.club = {
        team_id: 1610612737,
        team_abbr: "ATL",
        first_season: "2025-26",
        last_season: "2025-26",
      };
    }
    const a = answerFor(r);
    expect(a.layout).toBe("series");
    expect(a.series?.who).toBe(name);
    expect(a.series?.art).toMatchObject({ team: "ATL" });
    expect(a.rows.every((x, i) => x.row === r.rows[i] && x.id === id)).toBe(
      true,
    );
    for (const style of ["Minimal", "Classic", "Comparison", "Context"]) {
      const view = render(
        <GameHeadline result={r} answer={a} style={style} />,
      ).container;
      for (const el of [view, copyCard(view)]) {
        expect(el).toHaveTextContent(name);
        expect(el).toHaveTextContent(/14\s*Nov 27/);
      }
    }
    expect(r.request.group_by).toEqual(["game"]);
    expect(r.rows[0].group).toEqual({ game: r.rows[0].game_ids[0] });
    r.rows[0].sample[team ? "teams" : "players"] = 2;
    expect(byGame(r)).toBeUndefined();
    r.rows[0].sample[team ? "teams" : "players"] = 1;
    r.rows[0].group![subject] = id + 1;
    expect(byGame(r)).toBeUndefined();
    delete r.rows[0].group![subject];
    delete r.identities;
    expect(byGame(r)).toBeUndefined();
  },
);
it("displays a named overall sample without relabelling pooled players or enabling an unverified drill", () => {
  const r = answer("average");
  r.request.group_by = "all";
  r.identities = { players: [{ id: 42, name: "Sam Wing" }], teams: [] };
  r.rows[0].group = {};
  r.rows[0].player_id = r.rows[0].player_name = null;
  expect(answerFor(r).single?.x.name).toBe("Sam Wing");
  r.request.player_ids = [42, 43];
  expect(answerFor(r).single).toBeUndefined();
});

it("uses the franchise span across the relocation without admitting a conflicting game", () => {
  const { study, s } = namedSeries();
  const id = 1610612760;
  Object.assign(s, {
    season: "2007-08",
    end_season: "2008-09",
    subject: "team",
    team_ids: [id],
    player_ids: undefined,
    by: ["team", "game"],
    start_date: null,
    end_date: null,
  });
  Object.assign(study, { cutoff: "2009-04-15" });
  study.stages[0].keys = s.by!;
  const clubs = ["SEA", "OKC"].map((team_abbr, i) => {
    const season = i ? s.end_season! : s.season;
    return {
      team_id: id,
      team_abbr,
      first_season: season,
      last_season: season,
    };
  });
  study.stages[0].sample_clubs = clubs;
  study.rows.forEach((row, i) => {
    const club = clubs[+(i >= 3)];
    const date = (i >= 3 ? "2008" : "2007") + "-11-2" + i;
    row.keys = { team: id, game: row.keys.game };
    row.labels = { team: club.team_abbr, game: row.labels.game };
    row.values.first_date = row.values.last_date = date;
    row.club = club;
  });
  const a = answerFor(study);
  expect(a.series?.who).toBe("SEA/OKC");
  expect(a.series?.art.team).toBeUndefined();
  expect(a.series?.standalone).toContain("SEA/OKC");
  study.rows[0].labels.team = "OKC";
  expect(answerFor(study).series).toBeUndefined();
});
