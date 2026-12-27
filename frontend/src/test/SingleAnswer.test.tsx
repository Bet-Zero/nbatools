import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "../App";
import { shareUrl } from "../lib/answerLink";
import { newRequest } from "../lib/search";
import type { Game, GameResult, SearchPage } from "../api/search";
import { loadGames, gameCell } from "../components/explore/logs";
import { supportingAverage } from "../components/explore/boardColumns";
import { clearGameLogs } from "../api/logCache";

const games: Game[] = [14, 20, 15, 19, 22, 48].map((pts, i) => ({
  game_id: "002250013" + (7 - i),
  game_date: "2025-11-" + (27 - i),
  team_id: 1,
  team_abbr: "ATL",
  opponent_team_id: 2,
  opponent_team_abbr: "BOS",
  wl: "W",
  venue: "away",
  pts,
  reb: 4,
  ast: 7,
  player_id: 42,
  player_name: "Sam Wing",
  stats: {
    season: "2025-26",
    team_pts: 115,
    opp_pts: 112,
    margin: 3,
    pts,
    reb: 4,
    ast: 7,
  },
}));
const sample = {
  performances: 6,
  players: 1,
  games: 6,
  total: 138,
  average: 23,
  wins: 6,
  losses: 0,
  totals: { pts: 138, ast: 42, reb: 24, fgm: 36, stl: 7, minutes: 193 },
  start_date: games[5].game_date,
  end_date: games[0].game_date,
};
function answer(
  calculation: "games" | "average" | "count" | "rate",
): GameResult {
  const list = calculation === "games",
    rate = calculation === "rate",
    count = calculation === "count";
  const line =
    rate || calculation === "average" ? { pts: 23, ast: 7, reb: 4 } : undefined;
  const detail = rate
    ? {
        ...sample,
        numerator: 17,
        denominator: 36,
        average: 17 / 36,
        total: null,
      }
    : sample;
  return {
    request: {
      ...newRequest(),
      season: "2025-26",
      subject: "player",
      calculation,
      metric: rate ? "fg_pct" : "pts",
      player_ids: [42],
      rank: null,
      steps:
        rate || count
          ? [{ wl: "W" }, { stat: "ast", min_value: 5 }]
          : [{ last: 6 }],
    },
    page_size: 25,
    generation: "local-fan",
    cutoff: "2026-04-12",
    offset: 0,
    has_more: false,
    drill: null,
    group_count: 1,
    complete: true,
    unit: list || count ? "games" : rate ? "FG%" : "PPG",
    matched: detail,
    qualified: detail,
    notes: ["Regular season by default.", "Default season: 2025-26."],
    rows: [
      {
        player_id: 42,
        player_name: "Sam Wing",
        sample: detail,
        venue: null,
        team_abbrs: ["ATL"],
        rank: null,
        tied: 1,
        value: list ? games.slice(0, 5) : rate ? 17 / 36 : count ? 6 : 23,
        game_ids: games.slice(0, list ? 5 : 6).map((g) => g.game_id),
        line,
      },
    ],
  };
}
function open(r: GameResult, holdPage?: Promise<void>, sampleGames = games) {
  const sent: SearchPage[] = [];
  window.history.replaceState(null, "", shareUrl(r));
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (url === "/health") return Response.json({ status: "ok" });
    if (url === "/freshness")
      return Response.json({ status: "fresh", seasons: [] });
    if (url !== "/structured-query") throw Error("Unexpected API call");
    const page: SearchPage = JSON.parse(String(init.body));
    sent.push(page);
    if (page.offset && holdPage) await holdPage;
    const records = sampleGames.slice(page.offset ?? 0);
    return Response.json({
      ok: true,
      result: {
        ...r,
        page_size: page.page_size,
        offset: page.offset ?? 0,
        drill: page.drill ?? null,
        rows:
          page.drill == null
            ? r.rows
            : [
                {
                  ...r.rows[0],
                  value: records,
                  game_ids: records.map((g) => g.game_id),
                },
              ],
      },
    });
  });
  const ui = render(<App />);
  const logIds = () =>
    [...ui.container.querySelectorAll("tr[data-game]")].map((n) =>
      n.getAttribute("data-game"),
    );
  return { ui, sent, logIds };
}
// Each case represents a fresh search session, beyond the previous query window.
let at = performance.now();
const methods = HTMLDialogElement.prototype;
const show = methods.showModal,
  close = methods.close;
beforeEach(() => {
  methods.showModal = function () {
    this.open = true;
  };
  methods.close = function () {
    this.open = false;
  };
  at += 61000;
  vi.spyOn(performance, "now").mockReturnValue(at);
});
afterEach(() => {
  methods.showModal = show;
  methods.close = close;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  clearGameLogs();
  localStorage.clear();
  window.history.replaceState(null, "", "/");
});

it.each(["games", "average", "count", "rate"] as const)(
  "keeps an identified player's %s answer and the actual contributing games together",
  async (mode) => {
    const { ui, sent, logIds } = open(answer(mode));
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
      expect(card).toHaveTextContent(/17\s*(of|\/)\s*36/);
    }
    const ids = games.map((g) => g.game_id);
    await waitFor(() => expect(logIds()).toEqual(ids.slice(0, 5)));
    expect(sent.filter((p) => p.drill != null)).toHaveLength(
      mode === "games" ? 0 : 1,
    );
    expect(screen.getByText("5 of 6 games")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Show all 6 games" }));
    await waitFor(() => expect(logIds()).toEqual(ids));
    fireEvent.click(screen.getByRole("button", { name: "PTS" }));
    await waitFor(() => expect(logIds()[0]).toBe(ids[5]));
    expect(sent).toHaveLength(2);
    expect(sent[1]).toMatchObject({
      request: sent[0].request,
      generation: "local-fan",
      drill: 0,
    });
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
    /Sam Wing averaged 23.0 (points in the fourth quarter|fourth-quarter points).*6 wins/,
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

it("keeps a ranked player's games one key away and restores the GP trigger", async () => {
  const r = answer("average");
  r.request = {
    ...r.request,
    player_ids: undefined,
    steps: [],
    rank: "desc",
    limit: 1,
    include_ties: true,
  };
  r.rows[0].rank = 1;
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
});
