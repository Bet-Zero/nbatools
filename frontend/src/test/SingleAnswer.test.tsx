import { teamTone } from "../lib/teamTone";
import { BoxLink } from "../components/explore/Games";
import { restoreDetail } from "../hooks/useDetailHistory";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { Game, GameResult } from "../api/search";
import { report } from "../lib/resultExport";
import { games, sample, answer, open } from "./singleFixture";
import { loadGames, gameCell } from "../components/explore/logs";
import {
  supportingAverage,
  requestedColumns,
} from "../components/explore/boardColumns";
import { evidence } from "../components/explore/evidence";
import { periodBounds } from "../components/explore/periodBounds";
import { periodSample } from "../components/explore/singleSample";

it.each([
  ["Black", true],
  ["Light", true],
  ["Black", false],
] as const)(
  "scopes the %s team accent (adaptive %s), limitations and cutoff to the actual answer",
  async (theme, adaptive) => {
    localStorage.setItem(
      "nbatools_preferences_v1",
      JSON.stringify({ theme, adaptive: { [theme]: adaptive } }),
    );
    const r = answer("average");
    const limitation = "Review in progress for one game.";
    r.notes.push(limitation);
    r.note_info!.push(null);
    const { ui, sent } = open(r);
    await screen.findByRole(
      "button",
      { name: "Save query" },
      { timeout: 4000 },
    );
    const card = ui.container.querySelector(".answerCard")!;
    const region = card.closest<HTMLElement>(".explore")!;
    expect(region.style.getPropertyValue("--ink")).toBe(
      adaptive ? teamTone("ATL", theme) : "var(--text-primary)",
    );
    expect(document.documentElement.style.getPropertyValue("--ink")).toBe("");
    expect(card).not.toHaveTextContent(/Data through Apr 12, 2026/);
    expect(card).toHaveTextContent(limitation);
    expect(sent).toHaveLength(1);
  },
);
it.each(["games", "average", "count", "rate"] as const)(
  "keeps an identified player's %s answer and the actual contributing games together",
  async (mode) => {
    const shooting = games.map((g, i) => {
      const fga = [3, 4, 5, 6, 8, 10][i],
        fgm = [1, 2, 2, 3, 4, 5][i];
      return { ...g, stats: { ...g.stats, fgm, fga, fg_pct: fgm / fga } };
    });
    const { ui, sent, logIds } = open(
      answer(mode),
      undefined,
      mode === "rate" ? shooting : games,
    );
    // The first render also loads the lazily bundled answer components.
    await screen.findByRole(
      "button",
      { name: "Save query" },
      { timeout: 4000 },
    );
    const card = ui.container.querySelector(".answerCard")!;
    expect(card).toHaveTextContent("Sam Wing");
    expect(card.querySelector("img[data-team=ATL]")).toBeInTheDocument();
    expect(card).not.toHaveTextContent(
      /Default season|Regular season by default/,
    );
    const lead = card.querySelector(".hero")!;
    if (mode === "games") {
      expect(lead).toHaveTextContent("23.0");
      expect(card).toHaveTextContent("6–0");
      expect(lead).not.toHaveTextContent("18.0");
    } else if (mode === "average") expect(lead).toHaveTextContent(/23.0\s*PPG/);
    else if (mode === "count") expect(lead).toHaveTextContent(/6\s*games/i);
    else {
      expect(card).toHaveTextContent(
        /Wing shot 47.2% from the field.*6 wins.*at least (5|five) assists/,
      );
      expect(card).toHaveTextContent(/17 FGM \/ 36 FGA/);
    }
    const ids = games.map((g) => g.game_id);
    await waitFor(() => expect(logIds()).toEqual(ids.slice(0, 5)));
    expect(sent.filter((p) => p.drill != null)).toHaveLength(
      mode === "games" ? 0 : 1,
    );
    expect(screen.getByText("5 of 6 games")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Show all 6 games" }));
    await waitFor(() => expect(logIds()).toEqual(ids));
    if (mode === "rate") {
      expect(screen.getByRole("button", { name: "AST" })).toBeVisible();
      expect(screen.queryByRole("button", { name: "FGM" })).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: "More stats" }));
      expect(screen.getByRole("button", { name: "FGM" })).toBeVisible();
    }
    fireEvent.click(
      screen.getByRole("button", { name: mode === "rate" ? "FGA" : "PTS" }),
    );
    await waitFor(() =>
      expect(logIds()).toEqual(
        mode === "rate"
          ? ids.toReversed()
          : games.toSorted((a, b) => b.pts! - a.pts!).map((g) => g.game_id),
      ),
    );
    expect(sent).toHaveLength(2);
    expect(sent[1]).toMatchObject({
      request: sent[0].request,
      generation: "local-fan",
      drill: 0,
    });
  },
);

it.each(["average", "games"] as const)(
  "keeps five games and the same %s summary with a one-item grouping list",
  async (mode) => {
    const result = answer(mode);
    result.request.group_by = ["player"];
    const { ui, sent, logIds } = open(result);
    await waitFor(() =>
      expect(logIds()).toEqual(games.slice(0, 5).map((g) => g.game_id)),
    );
    expect(ui.container.querySelector(".answerCard .hero")).toHaveTextContent(
      "23.0",
    );
    expect(sent).toHaveLength(mode === "average" ? 2 : 1);
    expect(
      sent.every((p) =>
        Array.isArray((p.request as GameResult["request"]).group_by),
      ),
    ).toBe(true);
  },
);
it("opens a full line from the list before paging and never invents a percentage", async () => {
  const result = answer("games");
  const { ui, sent } = open(result);
  fireEvent.click(
    await screen.findByRole("button", { name: "Full stat line" }),
  );
  const stats = ui.container.querySelector(".profileStats");
  expect(stats).toHaveTextContent("Traditional");
  expect(stats).toHaveTextContent("SPG1.2");
  expect(stats).toHaveTextContent("FGM/G6.0");
  expect(supportingAverage(result.rows[0], "fg_pct")).toBeUndefined();
  expect(
    supportingAverage({ ...result.rows[0], line: { stl: null } }, "stl"),
  ).toBeNull();
  expect(sent).toHaveLength(1);
  expect(
    gameCell(
      { ...games[0], stats: { minutes: 0, appearance_seconds: 1 } },
      "minutes",
    ),
  ).toBe("0.01667");
  ui.unmount();
});
it.each([
  "subject",
  "name",
  "team",
  "season",
  "ids",
  "date",
  "first date",
  "generation",
  "completion",
  "sample",
  "version",
])("rejects a changed %s at the first unseen game", async (change) => {
  const result = answer("games");
  const row = result.rows[0];
  const last = games[5];
  const tail = {
    ...last,
    ...(change === "name"
      ? { player_name: "Another Player" }
      : change === "team"
        ? { team_abbr: "NYK" }
        : change === "season"
          ? { stats: { ...last.stats, season: "2024-25" } }
          : change === "first date"
            ? { game_date: games[4].game_date }
            : {}),
    ...(change === "subject"
      ? { player_id: 7 }
      : change === "date"
        ? { game_date: games[0].game_date }
        : {}),
  };
  const page = {
    ...result,
    offset: 5,
    drill: 0,
    page_size: 50,
    ...(change === "version" ? { definition_version: "2" } : {}),
    ...(change === "generation"
      ? { generation: "changed" }
      : change === "completion"
        ? { complete: false }
        : {}),
    rows: [
      {
        ...row,
        ...(change === "sample" ? { sample: { ...sample, total: 10 } } : {}),
        value: [tail],
        game_ids: [change === "ids" ? "0022500666" : tail.game_id],
      },
    ],
  };
  vi.stubGlobal("fetch", async () => Response.json({ ok: true, result: page }));
  await expect(
    loadGames(
      { row, result, label: "Sam", drill: 0 },
      new AbortController().signal,
      games.slice(0, 5),
    ),
  ).rejects.toMatchObject({ code: "generation_changed" });
});

it.each(["venue", "sort"])(
  "keeps row activation out of a pending %s change",
  async (mode) => {
    let finish!: () => void;
    const delayed = new Promise<void>((ok) => {
      finish = ok;
    });
    const { ui, logIds, sent } = open(answer("games"), delayed);
    const row = await screen.findByRole("button", {
      name: /Open game 0022500137/,
    });
    if (mode === "venue")
      fireEvent.change(screen.getByLabelText("Filter log by venue"), {
        target: { value: "home" },
      });
    else fireEvent.click(screen.getByRole("button", { name: "PTS" }));
    await waitFor(() => expect(sent).toHaveLength(2));
    expect(row).toBeDisabled();
    fireEvent.click(row.closest("tr")!);
    expect(ui.container.querySelector("dialog")).toBeNull();
    finish();
    if (mode === "venue") {
      await screen.findByText("No games in this view.");
      fireEvent.change(screen.getByLabelText("Filter log by venue"), {
        target: { value: "away" },
      });
    }
    await waitFor(() =>
      expect(logIds()[0]).toBe(games[mode === "venue" ? 0 : 5].game_id),
    );
    expect(
      screen.getAllByRole("button", { name: /Open game/ })[0],
    ).toBeEnabled();
    expect(sent).toHaveLength(2);
  },
);
it.each(["games", "count"] as const)(
  "honours selected game log columns on a %s answer without an aggregate stat line",
  async (mode) => {
    const { ui, sent } = open(answer(mode));
    await screen.findByText("5 of 6 games");
    const calls = sent.length;
    fireEvent.click(screen.getByRole("button", { name: "More options" }));
    fireEvent.click(screen.getByText(/Table columns/));
    fireEvent.click(screen.getByRole("button", { name: "Shooting" }));
    expect(ui.container.querySelector(".log thead")).toHaveTextContent(
      /FGM.*FGA.*FG%.*3PM/,
    );
    expect(sent).toHaveLength(calls);
    ui.unmount();
  },
);

function halfList() {
  const r = answer("games");
  Object.assign(r.request, {
    period: "H2",
    start_date: "2025-11-01",
    end_date: "2025-11-30",
    steps: [],
  });
  r.period_measure = "games";
  r.unit = "periods";
  r.membership_complete = true;
  const periods = games.map((g) => ({
    ...g,
    stats: {
      ...g.stats,
      period: "H2",
      team_pts: 44,
      opp_pts: 60,
      final_team_pts: 105,
      final_opp_pts: 99,
    },
  }));
  r.rows[0].value = periods.slice(0, 5);
  r.rows[0].evidence = {
    sample_complete: true,
    membership_complete: true,
    eligibility_complete: true,
    uncertain_measures: [],
    position_complete: null,
    ties_complete: null,
    verified_rank: null,
    verified_tied: null,
    rank_range: null,
    value_ranges: {},
  };
  return { r, periods };
}

it("leads a period log with verified totals and reuses the embedded games, never the first five as the denominator", async () => {
  const { r, periods } = halfList();
  const { ui, sent, logIds } = open(r, undefined, periods);
  await screen.findByRole("button", { name: "Save query" }, { timeout: 4000 });
  const card = ui.container.querySelector(".answerCard")!;
  expect(card).toHaveTextContent(
    /Sam Wing.*2nd half totals.*138\s*PTS.*24\s*REB.*42\s*AST/i,
  );
  expect(card).toHaveTextContent(
    /averaged 23.0 second-half points in 6 games during November 2025/,
  );
  expect(card).not.toHaveTextContent(/2025-11-|periods|6–0/);
  const ids = periods.map((g) => g.game_id);
  await waitFor(() => expect(logIds()).toEqual(ids.slice(0, 5)));
  const log = ui.container.querySelector(".singleLog")!;
  expect(log).toHaveTextContent(/Final.*105–99/);
  expect(sent).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Show all 6 games" }));
  await waitFor(() => expect(logIds()).toEqual(ids));
  expect(sent).toHaveLength(2);
});

it("declines missing, disputed, duplicated and wrong-period prefixes", () => {
  const { r, periods } = halfList();
  expect(periodSample(r)).toBeDefined();
  expect(
    periodSample({
      ...r,
      note_info: undefined,
      notes: ["The affected period is unknown."],
    }),
  ).toBeUndefined();
  expect(
    periodSample({
      ...r,
      note_info: [{ code: "period_conflict" }],
      notes: ["The affected period is unknown."],
    }),
  ).toBeUndefined();
  expect(periodSample({ ...r, membership_complete: false })).toBeUndefined();
  const row = r.rows[0];
  row.value = games.slice(0, 5);
  expect(periodSample(r)).toBeUndefined();
  row.value = periods.slice(0, 5);
  row.evidence!.uncertain_measures = ["total_ast"];
  expect(periodSample(r)).toBeUndefined();
  row.evidence!.uncertain_measures = [];
  row.game_ids[2] = row.game_ids[1];
  expect(periodSample(r)).toBeUndefined();
});

it("gives a non-scoring credit the first slot in a log and a natural full-sample sentence", async () => {
  const r = answer("games");
  r.request.metric = "stl";
  const s = { ...r.qualified, total: 7, average: 7 / 6 };
  r.matched = r.qualified = r.rows[0].sample = s;
  const steals = [2, 1, 0, 0, 1, 3];
  const lines = games.map((g, i) => ({
    ...g,
    stats: { ...g.stats, stl: steals[i] },
  }));
  r.rows[0].value = lines.slice(0, 5);
  const { ui, sent } = open(r, undefined, lines);
  await screen.findByRole("button", { name: "Save query" });
  const card = ui.container.querySelector(".answerCard")!;
  expect(card).toHaveTextContent(
    /STL by game.*Latest 3.*2\s*Nov 27.*1\s*Nov 26.*0\s*Nov 25.*Sam Wing had 7 steals in his last 6 games/,
  );
  // The supporting averages still describe the entire sample.
  expect(
    requestedColumns(r)
      .slice(0, 2)
      .map((c) => [c.title, c.show(r.rows[0])]),
  ).toEqual([
    ["SPG", "1.2"],
    ["PPG", "23.0"],
  ]);
  expect(ui.container.querySelector(".singleLog thead")).toHaveTextContent(
    /STL.*PTS/,
  );
  expect(sent).toHaveLength(1);
});

it("shows the requested credit first for period game logs and declines a contradictory total", async () => {
  const { r, periods } = halfList();
  r.request.metric = "ast";
  r.qualified =
    r.matched =
    r.rows[0].sample =
      { ...r.qualified, total: 42, average: 7 };
  expect(periodSample(r)).toBeDefined();
  const broken = { ...r.rows[0], sample: { ...r.qualified, total: 41 } };
  expect(periodSample({ ...r, rows: [broken] })).toBeUndefined();
  const { ui, sent } = open(r, undefined, periods);
  await screen.findByRole("button", { name: "Save query" });
  expect(ui.container.querySelector(".answerCard")).toHaveTextContent(
    /2nd half totals.*42\s*AST.*138\s*PTS.*averaged 7.0 second-half assists in 6 games/i,
  );
  expect(ui.container.querySelector(".singleLog thead")).toHaveTextContent(
    /AST.*PTS/,
  );
  expect(sent).toHaveLength(1);
});

it("keeps the requested period and full-game outcome distinct in a directly accessible game log", async () => {
  const r = answer("average");
  r.request.period = "Q4";
  r.request.steps = [{ wl: "W" }];
  r.unit = "PTS / Q4";
  delete r.rows[0].line;
  const periods = games.map((g) => ({
    ...g,
    stats: {
      ...g.stats,
      period: "Q4",
      team_pts: 22,
      opp_pts: 34,
      final_team_pts: 102,
      final_opp_pts: 99,
    },
  }));
  const { ui, logIds, sent } = open(r, undefined, periods);
  await screen.findByRole("button", { name: "Save query" }, { timeout: 4000 });
  const card = ui.container.querySelector(".answerCard")!;
  expect(card).toHaveTextContent(
    /Sam Wing averaged 23.0 (points in the fourth quarter|fourth-quarter points).*6 full-game wins/,
  );
  await waitFor(() =>
    expect(logIds()).toEqual(games.slice(0, 5).map((g) => g.game_id)),
  );
  const log = ui.container.querySelector(".singleLog")!;
  expect(log).toHaveTextContent("Q4");
  expect(log).toHaveTextContent("102–99");
  expect(log).not.toHaveTextContent("22–34");
  expect(log).toHaveTextContent("Final");
  fireEvent.click(screen.getByRole("button", { name: "Full stat line" }));
  expect(ui.container.querySelector(".researchEvidence")).toHaveTextContent(
    "Total PTS",
  );
  expect(screen.getByText("Q4 totals")).toBeVisible();
  expect(logIds()).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Hide stats" }));
  expect(logIds()).toEqual(games.slice(0, 5).map((g) => g.game_id));
  expect(sent).toHaveLength(2);
});

it("answers a period count with the actual threshold, and rejects a drill for another period", async () => {
  const r = answer("count");
  r.request.period = "Q3";
  r.request.steps = [{ stat: "pts", min_value: 10 }];
  r.unit = "periods";
  const mismatched = games.map((g) => ({
    ...g,
    stats: { ...g.stats, period: "H2" },
  }));
  const { ui, logIds } = open(r, undefined, mismatched);
  await screen.findByRole(
    "button",
    { name: "Run on latest data" },
    { timeout: 3500 },
  );
  expect(ui.container.querySelector(".answerCard")).toHaveTextContent(
    /Sam Wing scored at least 10 points in the third quarter of 6 games/,
  );
  expect(logIds()).toHaveLength(0);
});

it.each(["games", "average"])(
  "keeps ranked %s one key away and restores the GP trigger",
  async (metric) => {
    const r = answer(metric === "games" ? "count" : "average");
    r.request = {
      ...r.request,
      player_ids: undefined,
      steps: [],
      rank: "desc",
      limit: 1,
      include_ties: true,
    };
    r.rows[0].rank = 1;
    if (metric === "games") {
      delete r.request.limit;
      delete r.request.include_ties;
      r.request.analysis = {
        version: "1",
        measures: ["games", "avg_pts"],
        rank_by: "games",
        minimums: [],
        having: [],
        within: [],
      };
      r.rows[0].line = answer("average").rows[0].line;
      r.rows[0].values = { games: 6, avg_pts: 23 };
    }
    const { sent, logIds } = open(r);
    const trigger = await screen.findByRole(
      "button",
      { name: /Game log for Sam Wing, 6 games/ },
      { timeout: 5000 },
    );
    expect(sent.filter((p) => p.drill != null)).toHaveLength(0);
    trigger.focus();
    fireEvent.click(trigger);
    await waitFor(() =>
      expect(logIds()).toEqual(games.slice(0, 5).map((g) => g.game_id)),
    );
    fireEvent.click(screen.getByRole("button", { name: "Back to results" }));
    await waitFor(() => expect(trigger).toHaveFocus());
    expect(sent.filter((p) => p.drill != null)).toHaveLength(1);
  },
);

function unresolvedPeriod() {
  const r = answer("rate");
  r.request.steps = [];
  r.complete = false;
  r.membership_complete = true;
  r.period_measure = "fg_pct";
  r.request.period = "Q2";
  r.note_info = [{ code: "period_conflict", key: "FGA" }];
  r.notes = [
    "Some 2025-26 Regular Season player period totals differ from later game credits for FGA. The affected period is unknown.",
  ];
  const row = r.rows[0];
  row.answer_value = null;
  row.value = null;
  delete row.line;
  row.sample = {
    ...row.sample,
    average: null,
    denominator: null,
    numerator: 17,
  };
  row.evidence = {
    sample_complete: true,
    eligibility_complete: true,
    membership_complete: true,
    position_complete: null,
    ties_complete: null,
    verified_rank: null,
    verified_tied: null,
    rank_range: null,
    missing: ["fg_pct"],
    uncertain_measures: ["fg_pct"],
    value_ranges: { fg_pct: [17 / 37, 17 / 36] },
    rate_ranges: { fg_pct: [null, [36, 37]] },
  };
  return r;
}
it("answers with the supported shooting range and opens the disputed games through the original drill", async () => {
  const r = unresolvedPeriod();
  const { ui, logIds, sent } = open(
    r,
    undefined,
    games.map((g) => ({
      ...g,
      stats: {
        ...g.stats,
        period: "Q2",
        final_team_pts: 104,
        final_opp_pts: 100,
        team_pts: 20,
        opp_pts: 21,
        fg_pct: null,
        fga: null,
        fga_min: 3,
        fga_max: 4,
      },
    })),
  );
  await screen.findByRole("button", { name: "Save query" }, { timeout: 3800 });
  const card = ui.container.querySelector(".answerCard")!;
  expect(card.querySelector(".hero")).toHaveTextContent(
    /Sam Wing.*2nd quarter.*FG%.*range.*45\.95%–47\.22%/i,
  );
  expect(card).toHaveTextContent(
    /Sam Wing made 17 second-quarter shots in 6 games during the 2025–26 regular season\./,
  );
  expect(card).toHaveTextContent(/36–37 attempts/);
  expect(evidence(r).grid.rows[0].slice(-2)).toEqual([
    "Within 45.95%–47.22%",
    "17 / 36–37",
  ]);
  expect(card).toHaveTextContent(/which quarter/i);
  expect(card).not.toHaveTextContent(
    /Totals ·|No exact value FG|Membership confirmed/i,
  );
  expect(screen.getByRole("table")).toHaveTextContent("Within 45.95%–47.22%");
  expect(sent).toHaveLength(1);
  expect(logIds()).toHaveLength(0);
  const inspect = screen.getByRole("button", {
    name: /View games for Sam Wing/,
  });
  expect(inspect).toHaveTextContent(/View 6 games/);
  fireEvent.click(inspect);
  await waitFor(() => expect(sent[1]?.drill).toBe(0));
  await screen.findByText("Supporting periods");
  const table = screen.getByRole("table", { name: "Supporting periods" });
  expect(table).toHaveTextContent(/W 104–100.*Q2 20–21/);
  expect(table).toHaveTextContent(/Uncertain.*3–4 FGA/);
  expect(ui.container.querySelector(".answerCard .hero")).toHaveTextContent(
    "45.95%–47.22%",
  );
});
it("keeps a provisional average separate from its supporting total", async () => {
  const r = unresolvedPeriod();
  r.request.calculation = "average";
  r.request.metric = "reb";
  r.period_measure = "avg_reb";
  r.unit = "REB / Q2";
  r.note_info = [{ code: "period_conflict", key: "REB" }];
  r.notes = [r.notes[0].replace("FGA", "REB")];
  const row = r.rows[0];
  row.sample.numerator = null;
  row.evidence = {
    ...row.evidence!,
    missing: ["avg_reb", "total_reb"],
    uncertain_measures: ["avg_reb", "total_reb"],
    rate_ranges: {},
    value_ranges: { avg_reb: [21 / 6, 23 / 6], total_reb: [21, 23] },
  };
  const { ui, sent } = open(r);
  await screen.findByRole("button", { name: "Save query" }, { timeout: 3800 });
  const card = ui.container.querySelector(".answerCard")!;
  expect(card.querySelector(".hero")).toHaveTextContent(
    /rebounds per 2nd quarter.*3\.50–3\.83/i,
  );
  expect(evidence(r).grid.rows[0].slice(-2)).toEqual([
    "Within 3.50–3.83",
    "21–23",
  ]);
  expect(card).toHaveTextContent(
    /between 21 and 23 second-quarter rebounds in 6 games/,
  );
  expect(sent).toHaveLength(1);
});

it("keeps the bounded presentation out of ordinary logs and rejects uncertain membership or a mismatched measure", () => {
  const r = unresolvedPeriod();
  expect(periodBounds(r)).toBeDefined();
  expect(periodSample(r)).toBeUndefined();
  const row = r.rows[0],
    evidence = row.evidence!;
  for (const other of [
    { ...r, membership_complete: false },
    { ...r, has_more: true },
    { ...r, period_measure: "fg3_pct" },
    { ...r, additional_possible_groups: 1 },
    { ...r, possible_entrants: ["A player"] },
    { ...r, rows: [{ ...row, player_id: 4242 }] },
    { ...r, rows: [{ ...row, answer_value: 0.55 }] },
    {
      ...r,
      rows: [{ ...row, evidence: { ...evidence, sample_complete: false } }],
    },
    {
      ...r,
      rows: [{ ...row, evidence: { ...evidence, membership_complete: false } }],
    },
    {
      ...r,
      rows: [
        { ...row, evidence: { ...evidence, eligibility_complete: false } },
      ],
    },
    {
      ...r,
      rows: [
        {
          ...row,
          evidence: {
            ...evidence,
            value_ranges: { fg_pct: [0.71, 0.41] as [number, number] },
          },
        },
      ],
    },
  ]) {
    expect(periodBounds(other)).toBeUndefined();
    expect(periodSample(other)).toBeUndefined();
  }
});

function streak() {
  const r = answer("count");
  r.request.sequence = "longest";
  r.request.steps = [{ stat: "ast", min_value: 6 }];
  r.rows[0].group = { player: 42, run: games[0].game_id };
  r.rows[0].answer_value = 6;
  return r;
}
it("opens the streak itself in the same player layout, with the condition column first", async () => {
  const r = streak();
  const { ui, logIds, sent } = open(r);
  const card = await waitFor(() => {
    const hero = ui.container.querySelector(".answerCard .singleHero");
    expect(hero).toBeVisible();
    return hero!;
  });
  expect(card).toHaveTextContent(
    /Sam Wing.*Longest streak.*6\+ AST.*6 games.*Nov 22.*Nov 27, 2025/i,
  );
  expect(ui.container.querySelector(".matchSummary")).toHaveTextContent(
    /Sam Wing.*at least 6 assists in 6 straight games during the 2025–26 regular season/,
  );
  await waitFor(() =>
    expect(logIds()).toEqual(games.slice(0, 5).map((g) => g.game_id)),
  );
  expect(ui.container.querySelector(".singleLog")).toHaveTextContent(
    /Result.*AST.*PTS/,
  );
  fireEvent.click(screen.getByRole("button", { name: "Full stat line" }));
  expect(screen.getByText("Streak totals")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Hide stats" }));
  fireEvent.click(screen.getByRole("button", { name: "Show all 6 games" }));
  expect(logIds()).toEqual(games.map((g) => g.game_id));
  expect(sent).toHaveLength(2);
});
it("never silently swaps a streak drill for a different run by the same player", async () => {
  const r = streak();
  const wrong = {
    ...r,
    drill: 0,
    page_size: 50,
    rows: [
      {
        ...r.rows[0],
        value: games,
        group: { ...r.rows[0].group, run: games[1].game_id },
      },
    ],
  };
  vi.stubGlobal("fetch", async () =>
    Response.json({ ok: true, result: wrong }),
  );
  await expect(
    loadGames(
      { result: r, drill: 0, row: r.rows[0], label: "Run" },
      new AbortController().signal,
    ),
  ).rejects.toMatchObject({ code: "generation_changed" });
});

function delayedDrill(kind: "average" | "games" = "games") {
  let finish!: () => void;
  const held = new Promise<void>((resolve) => {
    finish = resolve;
  });
  return { ...open(answer(kind), held), finish };
}

async function panel() {
  fireEvent.click(
    await screen.findByRole("button", { name: "Full stat line" }),
  );
  const dialog = within(
    await screen.findByRole("dialog", { name: "Sam Wing" }),
  );
  fireEvent.click(dialog.getByRole("button", { name: "Game log" }));
  return dialog;
}

it("protects row identities in the main log during a filter started in another view", async () => {
  const { ui, sent, finish, logIds } = delayedDrill();
  const main = await screen.findByRole("button", {
    name: /Open game 0022500137/,
  });
  const dialog = await panel();
  fireEvent.change(dialog.getByLabelText("Filter log by venue"), {
    target: { value: "home" },
  });
  await waitFor(() => expect(sent).toHaveLength(2));
  fireEvent.click(dialog.getByRole("button", { name: "Back to results" }));
  await waitFor(() => expect(ui.container.querySelector(".person")).toBeNull());
  expect(main).toBeDisabled();
  fireEvent.click(main.closest("tr")!);
  expect(window.history.state?.nbaBox).toBeFalsy();
  finish();
  await screen.findByText("No games in this view.");
  expect(logIds()).toHaveLength(0);
  expect(sent).toHaveLength(2);
});

it("restores the answer's history entry if a box loses its page to a generation change", async () => {
  const mismatch = games.map((g, i) => (i === 5 ? { ...g, player_id: 77 } : g));
  const { ui, sent } = open(answer("games"), undefined, mismatch);
  const last = await screen.findByRole("button", {
    name: /Open game 0022500133/,
  });
  const entry = window.history.state;
  fireEvent.click(last);
  expect(window.history.state?.nbaBox).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Next game" }));
  await screen.findByRole("button", { name: "Run on latest data" });
  expect(ui.container.querySelector(".finalBox")).toBeNull();
  await waitFor(() => expect(window.history.state).toEqual(entry));
  expect(sent.filter((p) => "request" in p)).toHaveLength(2);
  expect(sent.filter((p) => "box" in p)).toHaveLength(1);
});

it("stops just the optional Share selection while its first games are loading on the page", async () => {
  const { sent, signals, finish, logIds } = delayedDrill("average");
  await waitFor(() => expect(sent).toHaveLength(2));
  fireEvent.click(screen.getByRole("button", { name: "Share" }));
  const sheet = within(
    await screen.findByRole("dialog", { name: "Share answer" }),
  );
  const include = sheet.getByLabelText("Include");
  fireEvent.change(include, { target: { value: "0" } });
  fireEvent.click(sheet.getByRole("button", { name: "Stop" }));
  expect(signals[1]?.aborted).toBe(false);
  expect(sheet.getByLabelText("Include")).toHaveValue("-1");
  fireEvent.click(sheet.getByRole("button", { name: "Close" }));
  finish();
  await waitFor(() => expect(logIds()).toHaveLength(5));
  expect(sent).toHaveLength(2);
});

it.each(["Stats", "Back to panel", "Back to results", "Stop"])(
  "releases the panel's file request on %s and retains the first page",
  async (button) => {
    const { ui, signals, sent, finish } = delayedDrill();
    const dialog = await panel();
    fireEvent.click(dialog.getByRole("button", { name: "Full view" }));
    fireEvent.click(dialog.getByRole("button", { name: "Share game log" }));
    await waitFor(() => expect(sent).toHaveLength(2));
    fireEvent.click(dialog.getByRole("button", { name: button }));
    await waitFor(() => expect(signals[1]?.aborted).toBe(true));
    finish();
    await waitFor(() =>
      expect(ui.container.querySelector(".singleLog [role=alert]")).toBeNull(),
    );
    expect(
      ui.container.querySelectorAll(".singleLog tr[data-game]"),
    ).toHaveLength(5);
    expect(sent).toHaveLength(2);
  },
);

function selectedLine(
  measures: NonNullable<GameResult["request"]["analysis"]>["measures"],
) {
  const r = answer("average");
  r.request.metric = "pts";
  r.request.calculation = "count";
  r.request.analysis = {
    version: "1",
    measures,
    minimums: [],
    having: [],
    within: [],
  };
  r.identities = { players: [{ id: 42, name: "Sam Wing" }], teams: [] };
  const sampleValues: Record<string, number> = {
    games: 6,
    total_ast: 42,
    total_reb: 24,
    avg_ast: 7,
    win_pct: 1,
    wins: 6,
    losses: 0,
  };
  r.rows[0].values = Object.fromEntries(
    measures.map((k) => [k, sampleValues[k]]),
  );
  r.rows[0].value = 6;
  return r;
}
it("uses the requested box fields, never the Games placeholder, for a guided line and its chart", async () => {
  const r = selectedLine(["games", "total_ast", "total_reb", "avg_ast"]);
  const { ui, sent } = open(r);
  const chart = await screen.findByRole("button", { name: "Show chart" });
  await screen.findByText("5 of 6 games");
  expect(ui.container.querySelector(".askLine")).toHaveTextContent(
    /Games.*Total AST.*Total REB.*APG/i,
  );
  expect(ui.container.querySelector(".singleHero")).toHaveTextContent(
    /42\s*Total AST.*24\s*Total REB.*7.0\s*APG/i,
  );
  expect(ui.container.querySelector(".singleLog thead")).toHaveTextContent(
    /ResultASTREBPTS/,
  );
  fireEvent.click(chart);
  const field = screen.getByLabelText("Chart measure");
  expect(field).toHaveDisplayValue("AST");
  expect(ui.container.querySelector(".matchSummary")).toHaveTextContent(
    /ATL went 6–0 in Sam Wing’s last 6 games/,
  );
  fireEvent.click(screen.getByRole("button", { name: "Summary" }));
  for (const [k, title, value] of [
    ["total_ast", "Total AST", "42"],
    ["total_reb", "Total REB", "24"],
    ["ast", "APG", "7.0"],
    ["games", "Games", "6"],
  ]) {
    fireEvent.change(field, { target: { value: k } });
    expect(field).toHaveDisplayValue(title);
    expect(
      ui.container.querySelector(".compareBars button b"),
    ).toHaveTextContent(value);
  }
  expect(sent).toHaveLength(2);
});
it("keeps a total and its denominator when the first selected measure is Games", async () => {
  const { ui } = open(selectedLine(["games", "total_ast"]));
  await screen.findByText("5 of 6 games");
  expect(ui.container.querySelector(".matchSummary")).toHaveTextContent(
    /Sam Wing totaled 42 assists in his last 6 games/,
  );
});
it("keeps wins, losses and win percentage distinct even when they share a result field", async () => {
  const { ui } = open(selectedLine(["games", "wins", "losses", "win_pct"]));
  await screen.findByText("5 of 6 games");
  fireEvent.click(screen.getByRole("button", { name: "Show chart" }));
  fireEvent.click(screen.getByRole("button", { name: "Summary" }));
  const field = screen.getByLabelText("Chart measure");
  for (const [k, n] of [
    ["wins", "6"],
    ["losses", "0"],
    ["win_pct", "100.0%"],
  ]) {
    fireEvent.change(field, { target: { value: k } });
    expect(field).toHaveValue(k);
    expect(
      ui.container.querySelector(".compareBars button b"),
    ).toHaveTextContent(n);
  }
});

function sharedSample() {
  const r = answer("average");
  r.identities = {
    teams: [],
    players: [
      { id: 42, name: "Sam Wing" },
      { id: 18, name: "Ann Guard" },
    ],
  };
  r.request.steps = [
    { player_id: 18, conditions: [{ stat: "ast", min_value: 2 }] },
  ];
  const observed = [6, 3, 4, 2, 5, 7];
  const sample = games.map(
    (g, i): Game => ({
      ...g,
      participants: [
        {
          player_id: 18,
          player_name: "Ann Guard",
          side: "team",
          appearance_team_abbr: "ATL",
          participation: "played",
          stats: { ast: observed[i] },
        },
      ],
    }),
  );
  return { r, sample };
}
it("shows the assisting teammate next to the requested scorer and sorts that evidence rather than the scorer's assists", async () => {
  const { r, sample } = sharedSample();
  const { ui, logIds, sent } = open(r, undefined, sample);
  await screen.findByText("5 of 6 games");
  const headers = ui.container.querySelector(".singleLog thead");
  expect(headers).toHaveTextContent(/Wing\s*PTS.*Guard\s*AST/i);
  const values = () =>
    [
      ...ui.container.querySelectorAll(
        ".singleLog tr[data-game] td:nth-child(5)",
      ),
    ].map((x) => x.textContent);
  expect(values()).toEqual(["6", "3", "4", "2", "5"]);
  fireEvent.click(screen.getByRole("button", { name: /Guard.*AST/ }));
  expect(logIds()).toEqual([5, 0, 4, 2, 1].map((i) => games[i].game_id));
  expect(values()).toEqual(["7", "6", "5", "4", "3"]);
  fireEvent.click(screen.getByRole("button", { name: "More stats" }));
  expect(headers).toHaveTextContent(/Wing\s*AST/);
  fireEvent.click(screen.getAllByRole("button", { name: /Open game/ })[0]);
  expect(ui.container.querySelector(".gameReason summary")).toHaveTextContent(
    /Ann Guard.*7 AST/,
  );
  expect(sent.filter((p) => "request" in p)).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "Back to games" }));
  await waitFor(() =>
    expect(ui.container.querySelector(".finalBox")).toBeNull(),
  );
});
it("does not substitute another player's value, team totals or zero when a participant credit cannot be identified", async () => {
  const { r, sample } = sharedSample();
  const p = sample[0].participants![0];
  sample[0].participants = [];
  sample[1].participants = [{ ...p, side: "opponent" }];
  sample[2].participants = [{ ...p, appearance_team_abbr: "BOS" }];
  sample[3].participants = [p, p];
  sample[4].participants = [{ ...p, participation: "unknown" }];
  const { ui } = open(r, undefined, sample);
  await screen.findByText("5 of 6 games");
  expect(
    [
      ...ui.container.querySelectorAll(
        ".singleLog tr[data-game] td:nth-child(5)",
      ),
    ].map((x) => x.textContent),
  ).toEqual(Array(5).fill("—"));
  fireEvent.click(screen.getByRole("button", { name: /Guard.*AST/ }));
  expect(
    ui.container.querySelector(".singleLog tr[data-game] td:nth-child(5)"),
  ).toHaveTextContent("7");
});

function events(average: boolean, successes: number) {
  const r = answer("average");
  r.request.metric = "triple_double";
  r.request.calculation = average ? "average" : "total";
  r.unit = average ? "TRIPLE DOUBLE/G" : "TRIPLE DOUBLE";
  const s = {
    ...r.rows[0].sample,
    total: successes,
    average: successes / games.length,
    totals: { ...sample.totals, triple_double: successes },
  };
  r.matched = r.qualified = r.rows[0].sample = s;
  r.rows[0].value = average ? s.average : s.total;
  return {
    r,
    records: games.map((g, i) => ({
      ...g,
      stats: { ...g.stats, triple_double: i < successes ? 1 : 0 },
    })),
  };
}
it.each([0, 2, 6])(
  "presents the average of a verified yes/no stat as a frequency with its exact denominator (%s)",
  async (count) => {
    const { r, records } = events(true, count);
    const { ui, sent } = open(r, undefined, records);
    await screen.findByText("5 of 6 games");
    const answer = ui.container.querySelector(".answerCard");
    expect(answer).toHaveTextContent(/Triple-double/i);
    const json = JSON.parse(report(r, "json"));
    expect(json.display_unit).toBe("Triple-double rate");
    expect(json.result.unit).toBe("TRIPLE DOUBLE/G");
    expect(json.result.rows[0].value).toBe(count / games.length);
    expect(report(r, "csv")).toContain("Triple-double rate");
    expect(answer).toHaveTextContent(
      count === 0 ? "0.0%" : count === 6 ? "100.0%" : "33.3%",
    );
    expect(answer).toHaveTextContent(
      "Sam Wing recorded a triple-double in " + count + " of his last 6 games",
    );
    const table = ui.container.querySelector(".singleLog")!;
    expect(table).toHaveTextContent("TD");
    expect(table).not.toHaveTextContent("TRIPLE_DOUBLE");
    expect(
      [...table.querySelectorAll("tr[data-game] td:nth-child(4)")].map(
        (n) => n.textContent,
      ),
    ).toEqual(
      records.slice(0, 5).map((r) => (r.stats.triple_double ? "Yes" : "No")),
    );
    fireEvent.click(screen.getByRole("button", { name: "Show chart" }));
    expect(screen.getByLabelText("Chart measure")).toHaveDisplayValue(
      /Triple-double rate/,
    );
    expect(sent).toHaveLength(2);
  },
);
it("keeps a requested event total whole", async () => {
  const { r, records } = events(false, 2);
  const { ui } = open(r, undefined, records);
  await screen.findByText("5 of 6 games");
  expect(ui.container.querySelector(".singleHero")).toHaveTextContent(
    /2\s*Triple-doubles/,
  );
  expect(ui.container.querySelector(".matchSummary")).toHaveTextContent(
    "Sam Wing recorded 2 triple-doubles in his last 6 games",
  );
});
it("explains a team's pooled win rate using the actual wins, not a repeated percentage", async () => {
  const r = answer("rate");
  r.request.subject = "team";
  r.request.group_by = "team";
  r.request.team_ids = [1];
  delete r.request.player_ids;
  r.request.metric = "win_pct";
  r.request.steps = [];
  Object.assign(r.rows[0], {
    player_id: null,
    player_name: null,
    team_id: 1,
    team_name: "North Stars",
    value: 2 / 6,
  });
  r.unit = "Win %";
  r.rows[0].sample = {
    ...r.rows[0].sample,
    numerator: 2,
    denominator: 6,
    average: 2 / 6,
    wins: 2,
    losses: 4,
  };
  const { ui } = open(
    r,
    undefined,
    games.map((g, i) => ({
      ...g,
      player_id: null,
      player_name: null,
      wl: i < 2 ? "W" : "L",
    })),
  );
  await screen.findByText("5 of 6 games");
  const card = ui.container.querySelector(".answerCard");
  expect(card).toHaveTextContent(/33.3%\s*win rate/i);
  expect(card).toHaveTextContent("The North Stars won 2 of 6 games");
  expect(card).not.toHaveTextContent(/posted|2\/6/);
});

it("keeps Back on the answer trail during an unfinished edit", async () => {
  const { ui } = open(answer("average"));
  const first = await screen.findByRole(
    "button",
    { name: /Open game 0022500137/ },
    { timeout: 4000 },
  );
  const line = screen.getByRole("button", { name: "Full stat line" });
  const send = vi.fn(() => new Promise<Response>(() => {}));
  vi.stubGlobal("fetch", send);
  fireEvent.click(screen.getByRole("button", { name: "Quick edit" }));
  const edit = within(ui.container.querySelector<HTMLElement>(".quickEdit")!);
  fireEvent.click(edit.getByRole("button", { name: "APG" }));
  fireEvent.click(edit.getByText("Update answer"));
  await waitFor(() => expect(send).toHaveBeenCalled());
  expect(first).toBeDisabled();
  expect(line).toBeDisabled();
  fireEvent.click(first.closest("tr")!);
  expect(window.history.state?.nbaBox).toBeFalsy();
  fireEvent.click(await screen.findByRole("button", { name: "Cancel update" }));
  await waitFor(() => expect(line).toBeEnabled());
  expect(first).toBeEnabled();
  expect(send).toHaveBeenCalledOnce();
});

it("restores the same answer panel on Forward without adding an extra Back step or drill", async () => {
  const { sent } = open(answer("games"));
  const button = await screen.findByRole(
    "button",
    { name: "Full stat line" },
    { timeout: 4000 },
  );
  const state = history.state;
  fireEvent.click(button);
  const dialog = () => screen.queryByRole("dialog", { name: "Sam Wing" });
  expect(dialog()).toBeVisible();
  const entry = history.state;
  fireEvent.click(
    within(dialog()!).getByRole("button", { name: "Back to results" }),
  );
  await waitFor(() => expect(dialog()).toBeNull());
  expect(history.state).toEqual(state);
  const push = vi.spyOn(history, "pushState");
  history.forward();
  await waitFor(() => expect(history.state).toEqual(entry));
  expect(dialog()).toBeVisible();
  expect(push).not.toHaveBeenCalled();
  fireEvent.click(
    within(dialog()!).getByRole("button", { name: "Back to results" }),
  );
  await waitFor(() => expect(dialog()).toBeNull());
  expect(history.state).toEqual(state);
  expect(button).toHaveFocus();
  expect(sent).toHaveLength(1);
});

it("skips Forward into a hidden game log instead of trapping focus in an invisible dialog", async () => {
  const { ui } = open(answer("games"));
  const dialog = await panel();
  const entry = history.state;
  fireEvent.click(dialog.getAllByRole("button", { name: /Open game/ })[0]);
  fireEvent.click(await screen.findByRole("button", { name: "Back to games" }));
  await waitFor(() =>
    expect(ui.container.querySelector("dialog.finalBox")).toBeNull(),
  );
  fireEvent.click(dialog.getByRole("button", { name: "Stats" }));
  const back = vi.spyOn(history, "back");
  history.forward();
  await waitFor(() => expect(back).toHaveBeenCalled());
  await waitFor(() => expect(history.state).toEqual(entry));
  expect(ui.container.querySelector("dialog.finalBox")).toBeNull();
  fireEvent.click(dialog.getByRole("button", { name: "Back to results" }));
  await waitFor(() =>
    expect(ui.container.querySelector("dialog.person")).toBeNull(),
  );
});

it("restores the last inspected game inside a supporting record's box, even on Forward", async () => {
  const returned = vi.fn();
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  const ui = render(
    <BoxLink
      game={games[0]}
      games={games}
      result={answer("average")}
      onReturn={returned}
    />,
  );
  const pop = () => {
    if (history.state?.nbaBox) restoreDetail();
  };
  window.addEventListener("popstate", pop);
  try {
    fireEvent.click(screen.getByText("Box score"));
    // Dialog content must not inherit the width and nowrap rules of a table cell.
    expect(ui.container).not.toContainElement(screen.getByRole("dialog"));
    fireEvent.click(screen.getByRole("button", { name: "Next game" }));
    expect(screen.getByRole("dialog")).toHaveTextContent("2 of 6");
    fireEvent.click(screen.getByRole("button", { name: "Back to games" }));
    await waitFor(() => expect(returned).toHaveBeenCalledWith(1));
    history.forward();
    expect(await screen.findByRole("dialog")).toHaveTextContent("2 of 6");
    fireEvent.click(screen.getByRole("button", { name: "Back to games" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(returned).toHaveBeenCalledTimes(2);
  } finally {
    window.removeEventListener("popstate", pop);
  }
});

it("shows a verified streak length just once and keeps the dates with the player in the graphic", () => {
  const r = streak();
  const table = evidence(r).grid;
  expect(table.columns.map((c) => c.name)).toEqual(["Player", "Games"]);
  expect(table.columns[1].featured).toBe(true);
  expect(table.rows).toEqual([["Sam Wing\nNov 22 – Nov 27, 2025", "6"]]);
  expect(evidence(answer("count")).grid.columns.map((c) => c.name)).toEqual([
    "Player",
    "Games",
  ]);
  // A displayed count that differs from GP is not a duplicate.
  r.rows[0].answer_value = 2;
  const distinct = evidence(r).grid;
  expect(distinct.rows[0].slice(1)).toEqual(["6", "2"]);
  r.rows[0].answer_value = 6;
  r.complete = false;
  expect(evidence(r).grid.columns.map((c) => c.name)).toContain("GP");
});

it("labels the overtime denominator in a graphic and does not count the same games twice", () => {
  const r = answer("average");
  r.request.period = "OT";
  r.unit = "PTS / overtime game";
  const table = evidence(r).grid;
  expect(table.columns.map((c) => c.name)).toEqual([
    "Player",
    "OT games",
    "PTS / overtime game",
  ]);
  expect(table.rows[0][1]).toBe("6");
  const c = answer("count");
  c.request.period = "OT";
  c.unit = "periods";
  const count = evidence(c).grid;
  expect(count.columns.map((x) => x.name)).toEqual(["Player", "OT games"]);
  expect(count.rows[0][1]).toBe("6");
  c.unit = "overtime games";
  expect(evidence(c).grid.columns.map((x) => x.name)).toEqual([
    "Player",
    "OT games",
  ]);
  c.request.period = "Q4";
  c.unit = "periods";
  expect(evidence(c).grid.columns.map((x) => x.name)).toEqual([
    "Player",
    "Q4 games",
  ]);
  c.rows[0] = { ...c.rows[0], value: 2 };
  expect(evidence(c).grid.columns.length).toBe(3);
});

it("labels neutral games explicitly and excludes them from a road filter without a new search", async () => {
  const rows = games.map((g, i) => (i === 2 ? { ...g, venue: "neutral" } : g));
  const { logIds, sent, ui } = open(answer("average"), undefined, rows);
  await waitFor(() => expect(logIds()).toHaveLength(5), { timeout: 4000 });
  const row = ui.container.querySelector(
    'tr[data-game="' + games[2].game_id + '"]',
  )!;
  expect(row).toHaveTextContent("Neutral");
  const filter = screen.getByRole("combobox", { name: "Filter log by venue" });
  fireEvent.change(filter, { target: { value: "away" } });
  await waitFor(() =>
    expect(logIds()).toEqual(
      rows.filter((g) => g.venue === "away").map((g) => g.game_id),
    ),
  );
  fireEvent.change(filter, { target: { value: "neutral" } });
  await waitFor(() => expect(logIds()).toEqual([games[2].game_id]));
  fireEvent.change(filter, { target: { value: "" } });
  await waitFor(() =>
    expect(logIds()).toEqual(rows.slice(0, 5).map((g) => g.game_id)),
  );
  expect(sent).toHaveLength(2);
});

it.each([
  {
    steps: [{ wl: "W" as const }, { stat: "ast" as const, min_value: 5 }],
    match: /5\+ AST|at least 5 assists|Assists ≥ 5/,
  },
  {
    steps: [{ last: 8 }, { wl: "W" as const }],
    match: /last 8 games.*wins|wins.*among.*last 8 games|up to 8 games.*wins/i,
  },
  {
    steps: [{ wl: "W" as const }, { last: 6 }],
    match: /last 6 wins|wins → Last 6 games/i,
  },
])(
  "keeps the qualifying conditions and window order in every chart view ($steps)",
  async ({ steps, match }) => {
    const r = answer("average");
    r.request.steps = steps;
    const { ui, sent } = open(r);
    await screen.findByText("5 of 6 games");
    fireEvent.click(screen.getByRole("button", { name: "Show chart" }));
    const chart = ui.container.querySelector(".chart") as HTMLElement;
    for (const tab of ["Trend", "Summary", "Distribution"]) {
      fireEvent.click(within(chart).getByText(tab));
      expect(chart).toHaveTextContent(match);
      expect(chart.textContent?.match(/Sam Wing/g)).toHaveLength(1);
      expect(chart).not.toHaveTextContent(/PPG overall/);
    }
    expect(sent).toHaveLength(2);
  },
);

it("keeps the data cutoff separate from the question's calendar interval", async () => {
  const r = answer("average");
  Object.assign(r.request, {
    start_date: "2026-01-01",
    end_date: "2026-01-31",
    steps: [],
  });
  const { ui } = open(r);
  await screen.findByText("5 of 6 games");
  expect(ui.container.querySelector(".matchSummary")).toHaveTextContent(
    "during January 2026",
  );
  expect(ui.container.querySelector(".answerCard")).not.toHaveTextContent(
    "Data through",
  );
  fireEvent.click(screen.getByRole("button", { name: "What counted?" }));
  expect(ui.container).toHaveTextContent("Data through Apr 12, 2026");
});

it("keeps weighted shooting math available behind the real attempt totals without another search", async () => {
  const r = answer("rate");
  r.request.metric = "ts_pct";
  r.unit = "TS%";
  const row = r.rows[0];
  row.value = 138 / 230.8;
  Object.assign(row.sample, {
    total: null,
    average: row.value,
    numerator: 138,
    denominator: 230.8,
    totals: { ...sample.totals, fga: 100, fta: 35 },
  });
  const { ui, sent } = open(r);
  await screen.findByText("5 of 6 games");
  const card = ui.container.querySelector(".answerCard");
  expect(card).toHaveTextContent(/59.8%.*100 FGA · 35 FTA/);
  expect(card).not.toHaveTextContent("230.8");
  fireEvent.click(screen.getByRole("button", { name: "What counted?" }));
  fireEvent.click(screen.getByText("Calculation details"));
  expect(ui.container.querySelector(".measureBasis")).toHaveTextContent(
    /TS% · Points .*0.44 × FTA.*138 ÷ 230.8 = 59.8%/,
  );
  expect(sent).toHaveLength(2);
});

it("explains that a filter after a window does not establish how many games entered it", async () => {
  const r = answer("average");
  r.request.steps = [{ last: 10 }, { wl: "W" }];
  const { ui, sent } = open(r);
  await screen.findByText("5 of 6 games");
  fireEvent.click(screen.getByRole("button", { name: "What counted?" }));
  expect(ui.container.querySelector(".sampleNotes")).toHaveTextContent(
    /up to 10 games.*6 games matched.*before filtering/i,
  );
  expect(sent).toHaveLength(2);
});
it("describes the same recent games once when switching between the chart and summary", async () => {
  const { ui, sent } = open(answer("average"));
  await screen.findByText("5 of 6 games");
  fireEvent.click(screen.getByRole("button", { name: "Show chart" }));
  const chart = ui.container.querySelector(".chart") as HTMLElement;
  for (const tab of ["Trend", "Summary"]) {
    fireEvent.click(within(chart).getByText(tab));
    expect(chart).toHaveTextContent(/Last 6 games/i);
    expect(chart.textContent?.match(/6\s+games/g)).toHaveLength(1);
  }
  expect(sent).toHaveLength(2);
});

it("names a short opponent window and keeps the actual number of games", async () => {
  const r = answer("average");
  r.request.steps = [{ ids: [2], side: "opponent" }, { last: 9 }];
  r.identities = {
    teams: [{ id: 2, name: "Boston Celtics", abbr: "BOS" }],
    players: [],
  };
  const { ui } = open(r);
  await screen.findByText("5 of 6 games");
  fireEvent.click(screen.getByRole("button", { name: "Show chart" }));
  const chart = ui.container.querySelector(".chart")!;
  expect(chart).toHaveTextContent(/up to 9/i);
  expect(chart).toHaveTextContent(/6 games against (?:the )?Boston Celtics/);
});

it("features the plotted club stat instead of a named player's qualifying credit in a team record", async () => {
  const { r, sample } = sharedSample();
  r.request = {
    ...r.request,
    subject: "team",
    group_by: "team",
    team_ids: [1],
    player_ids: undefined,
    calculation: "record",
    metric: "pts",
  };
  const record = r.rows[0];
  Object.assign(record, {
    player_id: null,
    player_name: null,
    team_id: 1,
    team_name: "North Stars",
    value: 1,
  });
  record.line = { pts: 115, ast: 25, reb: 40 };
  record.sample = {
    ...record.sample,
    teams: 1,
    team_games: 6,
    totals: { pts: 690, ast: 150, reb: 240 },
  };
  r.matched = r.qualified = record.sample;
  r.unit = "W–L";
  const { ui, sent } = open(
    r,
    undefined,
    sample.map((g) => ({
      ...g,
      player_id: null,
      player_name: null,
      pts: 115,
      ast: 25,
      reb: 40,
      stats: { ...g.stats, pts: 115, ast: 25, reb: 40 },
    })),
  );
  await screen.findByText("5 of 6 games");
  expect(
    ui.container.querySelector(".singleLog th.featured"),
  ).toHaveTextContent(/Guard.*AST/);
  fireEvent.click(screen.getByRole("button", { name: "Show chart" }));
  const el = ui.container.querySelector(".chart") as HTMLElement;
  const chart = within(el);
  fireEvent.click(chart.getByText("Trend"));
  expect(chart.getByRole("heading")).toHaveTextContent("Final margin by game");
  fireEvent.change(chart.getByLabelText("Chart measure"), {
    target: { value: "pts" },
  });
  expect(chart.getByRole("heading")).toHaveTextContent("Team points by game");
  fireEvent.change(chart.getByLabelText("Chart measure"), {
    target: { value: "ast" },
  });
  fireEvent.change(chart.getByLabelText("Inspect game"), {
    target: { value: games[0].game_id },
  });
  expect(el.querySelector("th.featured")).toHaveTextContent(/ATL.*AST/);
  expect(el.querySelector("td.featured")).toHaveTextContent("25");
  expect(el.querySelector("thead")).toHaveTextContent(/Guard.*AST/);
  expect(el.querySelector("tbody")).toHaveTextContent("6");
  expect(sent).toHaveLength(2);
});

it.each(["wins", "losses"] as const)(
  "keeps the first five eligible games for a standalone %s credit",
  async (key) => {
    const r = answer("count");
    Object.assign(r.request, {
      metric: "win_pct",
      calculation: key,
      steps: [{ stat: "ast", min_value: 5 }],
    });
    r.unit = key;
    r.rows[0].value = r.rows[0].answer_value = sample[key];
    const { ui, logIds, sent } = open(r);
    await screen.findByRole(
      "button",
      { name: "Save query" },
      { timeout: 4000 },
    );
    expect(ui.container.querySelector(".answerCard")).toHaveTextContent(
      sample[key] + " of 6 games",
    );
    await waitFor(() =>
      expect(logIds()).toEqual(games.slice(0, 5).map((g) => g.game_id)),
    );
    fireEvent.click(screen.getByRole("button", { name: "Show chart" }));
    expect(await screen.findByLabelText("Chart measure")).toHaveDisplayValue(
      key === "wins" ? "Wins" : "Losses",
    );
    expect(ui.container.querySelector(".chart")).not.toHaveTextContent(/Win %/);
    expect(sent.filter((p) => p.drill != null)).toHaveLength(1);
  },
);

it("leads a shooting game list with the actual pooled rate and each game's credit", async () => {
  const r = answer("games");
  r.request.metric = "fg_pct";
  const records = games.map((g, i) => ({
    ...g,
    stats: {
      ...g.stats,
      fgm: [0, 1, 3, 3, 0, 5][i],
      fga: [0, 3, 5, 7, 4, 6][i],
    },
  }));
  r.rows[0].sample = {
    ...sample,
    total: null,
    numerator: 12,
    denominator: 25,
    average: 12 / 25,
    totals: { ...sample.totals, fgm: 12, fga: 25 },
  };
  r.rows[0].value = records.slice(0, 5);
  const { ui, logIds, sent } = open(r, undefined, records);
  await waitFor(() => expect(logIds()).toHaveLength(5), { timeout: 4500 });
  const card = ui.container.querySelector(".answerCard")!;
  expect(card.querySelector(".hero")).toHaveTextContent(/48\.0%\s*FG%/);
  expect(card).toHaveTextContent(/12 FGM \/ 25 FGA/);
  const rows = ui.container.querySelectorAll("tr[data-game]");
  expect(rows[1]).toHaveTextContent("33.3%");
  expect(rows[4]).toHaveTextContent("0.0%");
  expect(sent).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Show chart" }));
  expect(await screen.findByLabelText("Chart measure")).toHaveDisplayValue(
    "FG%",
  );
  await waitFor(() =>
    expect(sent.filter((p) => p.drill != null)).toHaveLength(1),
  );
  expect(records.some((g) => "fg_pct" in g.stats)).toBe(false);
});
it("never replaces a shooting null or a bounded credit with a calculated value", () => {
  const fg = (values: Record<string, number | null>) =>
    gameCell({ ...games[0], stats: { fgm: 2, fga: 4, ...values } }, "fg_pct");
  expect(fg({})).toBe("50.0%");
  for (const x of [
    { fg_pct: null },
    { fg_pct_min: 0 },
    { fg_pct_max: 1 },
    { fgm: null },
    { fgm: 5 },
    { fga: 0, fgm: 0 },
    { fgm_min: 1 },
  ] as Record<string, number | null>[])
    expect(fg(x)).not.toBe("50.0%");
  expect(fg({ fgm: 0 })).toBe("0.0%");
});

function periodShots() {
  const { r, periods } = halfList();
  r.request.metric = "fg_pct";
  const records = periods.map((g, i) => ({
    ...g,
    stats: {
      ...g.stats,
      fgm: [0, 1, 3, 3, 0, 5][i],
      fga: [0, 3, 5, 7, 4, 6][i],
    },
  }));
  r.rows[0].sample = {
    ...sample,
    total: null,
    numerator: 12,
    denominator: 25,
    average: 12 / 25,
    totals: { ...sample.totals, fgm: 12, fga: 25 },
  };
  r.rows[0].value = records.slice(0, 5);
  r.qualified = r.matched = r.rows[0].sample;
  return { r, records };
}
it("keeps the verified shooting basis, dates, final result and five embedded rows together for a half-game log", async () => {
  const { r, records } = periodShots();
  const { ui, sent, logIds } = open(r, undefined, records);
  await screen.findByRole("button", { name: "Save query" });
  const card = ui.container.querySelector(".answerCard")!;
  expect(card).toHaveTextContent(
    /Sam Wing.*2nd half.*48\.0%\s*FG%.*12 FGM \/ 25 FGA/i,
  );
  expect(card).toHaveTextContent(
    /shot 48\.0% from the field.*second half.*6 games.*November 2025/i,
  );
  expect(card).not.toHaveTextContent(/6–0|periods/);
  expect(logIds()).toEqual(records.slice(0, 5).map((g) => g.game_id));
  const log = ui.container.querySelector(".singleLog")!;
  expect(log).toHaveTextContent(/Final.*FG%.*FGM.*FGA/);
  const rows = log.querySelectorAll("tr[data-game]");
  expect(rows[0]).not.toHaveTextContent(/0\.0%/);
  expect(rows[1]).toHaveTextContent("33.3%");
  expect(rows[4]).toHaveTextContent("0.0%");
  expect(sent).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Show chart" }));
  expect(await screen.findByLabelText("Chart measure")).toHaveDisplayValue(
    "FG%",
  );
  await waitFor(() =>
    expect(sent.filter((q) => q.drill != null)).toHaveLength(1),
  );
  expect(sent).toHaveLength(2);
});
it("uses the same per-game rate in the evidence and CSV without editing original period stats", () => {
  const { r, records } = periodShots();
  const before = JSON.stringify(r);
  const grid = evidence(r).grid;
  const col = grid.columns.findIndex((c) => c.name === "FG%");
  expect(col).toBeGreaterThan(0);
  expect(grid.rows.map((row) => row[col])).toEqual([
    "—",
    "33.3%",
    "60.0%",
    "42.9%",
    "0.0%",
  ]);
  const csv = report(r, "csv");
  expect(csv.split("\n")[0]).toContain('"fg_pct"');
  expect(csv).toContain(String(1 / 3));
  expect(JSON.stringify(r)).toEqual(before);
  expect(records[1].stats).not.toHaveProperty("fg_pct");
});
it("does not promote a contradictory period game-log percentage or overwrite explicit missing and disputed inputs", () => {
  const { r, records } = periodShots();
  const row = r.rows[0];
  expect(periodSample(r)).toBeDefined();
  for (const invalid of [
    { numerator: 11 },
    { denominator: 24 },
    { average: 0.4799 },
    { totals: { ...row.sample.totals, fgm: 13 } },
  ]) {
    expect(
      periodSample({
        ...r,
        rows: [{ ...row, sample: { ...row.sample, ...invalid } }],
      }),
    ).toBeUndefined();
  }
  Object.assign(records[1].stats, { fg_pct: null });
  Object.assign(records[2].stats, { fga_min: 4, fga_max: 6 });
  const grid = evidence(r).grid;
  const col = grid.columns.findIndex((c) => c.name === "FG%");
  expect(grid.rows.slice(1, 3).map((row) => row[col])).toEqual(["—", "—"]);
  expect(report(r, "csv")).not.toContain(String(1 / 3));
});
it("can lead a period appearance log with verified fractional minutes without treating an unknown clock as zero", async () => {
  const { r, periods } = halfList();
  r.request.metric = "minutes";
  const minutes = 48.5;
  r.qualified =
    r.matched =
    r.rows[0].sample =
      {
        ...sample,
        average: minutes / 6,
        total: minutes,
        totals: { ...sample.totals, minutes },
      };
  periods.forEach((g, i) =>
    Object.assign(g.stats, { minutes: i === 5 ? 8.5 : 8 }),
  );
  expect(periodSample(r)).toBeDefined();
  const { ui, sent, logIds } = open(r, undefined, periods);
  await screen.findByRole("button", { name: "Save query" });
  const card = ui.container.querySelector(".answerCard")!;
  expect(card).toHaveTextContent(/2nd half totals.*48\.5\s*MIN/i);
  expect(card).toHaveTextContent(
    /averaged 8\.1 second-half minutes in 6 games/i,
  );
  expect(logIds()).toHaveLength(5);
  expect(sent).toHaveLength(1);
  const row = r.rows[0];
  for (const value of [
    null,
    0,
    -1,
    48.6,
    Number.NaN,
    Number.POSITIVE_INFINITY,
  ]) {
    const totals = { ...row.sample.totals, minutes: value };
    expect(
      periodSample({
        ...r,
        rows: [{ ...row, sample: { ...row.sample, totals } }],
      }),
    ).toBeUndefined();
  }
});

it("describes the shooting period, basis and actual sample even when the log has no attempts", async () => {
  const { r, records } = periodShots();
  for (const g of records) Object.assign(g.stats, { fga: 0, fgm: 0 });
  const s = r.rows[0].sample;
  Object.assign(s, {
    numerator: 0,
    denominator: 0,
    average: null,
    totals: { ...s.totals, fgm: 0, fga: 0 },
  });
  expect(periodSample(r)).toBeDefined();
  const { ui, logIds, sent } = open(r, undefined, records);
  await screen.findByRole("button", { name: "Save query" });
  const card = ui.container.querySelector(".answerCard")!;
  expect(card).toHaveTextContent(
    /FG%.*no (field goal )?attempts in the second half across 6 games/i,
  );
  expect(card).not.toHaveTextContent(/0\.0%/);
  expect(logIds()).toHaveLength(5);
  expect(sent).toHaveLength(1);
});
it("explains an efficiency percentage over a dated half-game sample in the sentence", async () => {
  const { r, records } = periodShots();
  r.request.metric = "efg_pct";
  for (const g of records)
    Object.assign(g.stats, { fg3m: g.stats.fgm === 0 ? 0 : 1 });
  const s = r.rows[0].sample;
  Object.assign(s, {
    numerator: 14,
    denominator: 25,
    average: 14 / 25,
    totals: { ...s.totals, fg3m: 4 },
  });
  const { ui } = open(r, undefined, records);
  await screen.findByRole("button", { name: "Save query" });
  expect(ui.container.querySelector(".answerCard")).toHaveTextContent(
    /effective field goal percentage of 56\.0% in the second half across 6 games/i,
  );
});

it("checks true shooting with integer weights while keeping the published denominator", () => {
  const { r } = periodShots();
  r.request.metric = "ts_pct";
  const s = r.rows[0].sample;
  const pts = 621,
    fga = 437,
    fta = 166;
  const exact = (25 * pts) / (50 * fga + 22 * fta),
    volume = 2 * (fga + 0.44 * fta);
  expect(exact).not.toEqual(pts / volume);
  Object.assign(s, {
    numerator: pts,
    denominator: volume,
    average: exact,
    totals: { ...s.totals, pts, fga, fta },
  });
  expect(periodSample(r)).toBeDefined();
  const column = requestedColumns(r)[0];
  expect(column.get(r.rows[0])).toBe(exact);
  expect(column.show(r.rows[0])).toBe("60.9%");
  s.average = pts / volume;
  expect(periodSample(r)).toBeUndefined();
  expect(column.get(r.rows[0])).toBeUndefined();
});

it.each(["plus_minus", "game_score"] as const)(
  "names a %s period log without promoting unrelated credits when the whole-sample credit is absent",
  async (metric) => {
    const { r, periods } = halfList();
    r.request.metric = metric;
    const source = r.rows[0];
    const next = {
      ...source.sample,
      average: null,
      total: null,
      totals: { ...source.sample.totals, [metric]: null },
    };
    source.sample = r.matched = r.qualified = next;
    expect(periodSample(r)).toBeUndefined();
    expect(requestedColumns(r)[0].metric).toBe(metric);
    const { ui, sent } = open(r, undefined, periods);
    await screen.findByRole("button", { name: "Save query" });
    const card = ui.container.querySelector(".answerCard");
    expect(card).toHaveTextContent(
      metric === "plus_minus" ? /Plus\/minus/i : /Game Score/i,
    );
    expect(card).toHaveTextContent(/6\s*games.*unavailable.*2025/i);
    expect(card).not.toHaveTextContent(/138|6–0|42 AST|PPG|periods/i);
    expect(sent).toHaveLength(1);
    expect(ui.container.querySelector(".singleLog")).toBeNull();
  },
);
