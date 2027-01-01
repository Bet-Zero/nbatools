import { cleanup, render } from "@testing-library/react";
import { beforeEach, afterEach, vi } from "vitest";
import App from "../App";
import { shareUrl } from "../lib/answerLink";
import { newRequest } from "../lib/search";
import type { Game, GameResult, SearchPage } from "../api/search";
import { clearGameLogs } from "../api/logCache";

export const games: Game[] = [14, 20, 15, 19, 22, 48].map((pts, i) => ({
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
export const sample = {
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
export function answer(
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
    note_info: [{ code: "default_regular" }, { code: "default_season" }],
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
export function open(
  r: GameResult,
  holdPage?: Promise<void>,
  sampleGames = games,
) {
  const sent: SearchPage[] = [];
  const signals: RequestInit["signal"][] = [];
  window.history.replaceState(null, "", shareUrl(r));
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (url === "/health") return Response.json({ status: "ok" });
    if (url === "/freshness")
      return Response.json({ status: "fresh", seasons: [] });
    if (url !== "/structured-query") throw Error("Unexpected API call");
    const page: SearchPage = JSON.parse(String(init.body));
    sent.push(page);
    signals.push(init.signal);
    if (page.drill != null && holdPage) await holdPage;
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
  return { ui, sent, signals, logIds };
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
  cleanup();
  methods.showModal = show;
  methods.close = close;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  clearGameLogs();
  localStorage.clear();
  window.history.replaceState(null, "", "/");
});
