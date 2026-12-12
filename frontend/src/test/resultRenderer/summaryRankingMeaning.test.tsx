import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ResultRenderer from "../../components/results/ResultRenderer";
import {
  formatValue,
  formatAverageValue,
  formatProseValue,
} from "../../components/tableFormatting";
import { makeResponse } from "./helpers";

describe("summary and ranking display meaning", () => {
  it("leads with the requested average and its published sample", () => {
    render(
      <ResultRenderer
        patterns={[{ type: "entity_summary" }]}
        data={makeResponse({
          query: "Wemby blocks per game this season",
          result: {
            query_class: "summary",
            result_status: "ok",
            notes: [],
            caveats: [],
            metadata: {
              stat: "blk",
              season: "2026-27",
              current_through: "2026-12-04",
              data_scope: {
                kind: "qualified_snapshot",
                through: "2026-12-04",
                full_season: false,
                live: false,
              },
            },
            sections: {
              summary: [
                {
                  player_name: "Victor Wembanyama",
                  pts_avg: 31.409,
                  blk_avg: 3.727,
                  blk_sum: 82,
                  games: 22,
                },
              ],
            },
          },
        })}
      />,
    );
    expect(
      screen.getByText(
        /3\.7 blocks per game in the 2026-27 \(82 blocks in 22 games through Dec 4, 2026\)/,
      ),
    ).toBeVisible();
  });

  it("headlines both scoring samples instead of their wins", () => {
    render(
      <ResultRenderer
        patterns={[{ type: "comparison", subject: "player" }]}
        data={makeResponse({
          query: "Compare Luka and Shai scoring in 2023-24",
          result: {
            query_class: "comparison",
            result_status: "ok",
            notes: [],
            caveats: [],
            metadata: {
              stat: "pts",
              season: "2023-24",
              season_type: "Regular Season",
            },
            sections: {
              summary: [
                {
                  player_name: "Luka Dončić",
                  pts_avg: 33.857,
                  games: 70,
                  wins: 46,
                },
                {
                  player_name: "Shai Gilgeous-Alexander",
                  pts_avg: 30.053,
                  games: 75,
                  wins: 55,
                },
              ],
            },
          },
        })}
      />,
    );
    expect(
      screen.getByText(
        /Luka Dončić averaged 33\.9 points per game in 70 games and Shai Gilgeous-Alexander averaged 30\.1 points per game in 75 games/,
      ),
    ).toBeVisible();
  });

  it("shows the top game and labels dates across the covered career", () => {
    render(
      <ResultRenderer
        patterns={[
          {
            type: "game_log",
            mode: "player",
            sectionKey: "finder",
            preserveOrder: true,
            rawDetailTitle: "Player Game Detail",
          },
        ]}
        data={makeResponse({
          query: "Kobe highest scoring game",
          result: {
            query_class: "finder",
            result_status: "ok",
            notes: [],
            caveats: [],
            metadata: {
              stat: "pts",
              sort_by: "stat",
              scope_kind: "career",
              player_context: { player_name: "Kobe Bryant", player_id: 977 },
            },
            sections: {
              finder: [
                {
                  game_id: 20500591,
                  game_date: "2006-01-22",
                  pts: 81,
                  season: "2005-06",
                  opponent_team_name: "Toronto Raptors",
                },
                {
                  game_id: 20600977,
                  game_date: "2007-03-16",
                  pts: 65,
                  season: "2006-07",
                  opponent_team_name: "Portland Trail Blazers",
                },
              ],
            },
          },
        })}
      />,
    );
    expect(
      screen.getByText(
        /81 points vs\. Toronto Raptors on Jan 22, 2006.*covered career/,
      ),
    ).toBeVisible();
    expect(
      within(screen.getByRole("table", { name: "Game log" })).getByText(
        "Mar 16, 2007",
      ),
    ).toBeVisible();
  });

  it("names every opponent in a union without a singleton identity", () => {
    render(
      <ResultRenderer
        patterns={[{ type: "record", mode: "team_record" }]}
        data={makeResponse({
          result: {
            query_class: "summary",
            result_status: "ok",
            notes: [],
            caveats: [],
            metadata: {
              team: "NYK",
              opponent: "MIA, WAS",
              opponents: ["MIA", "WAS"],
              applied_filters: [
                { label: "Opponent", value: "MIA, WAS", kind: "team" },
              ],
            },
            sections: {
              summary: [
                {
                  team_name: "New York Knicks",
                  games: 3,
                  wins: 2,
                  losses: 1,
                  win_pct: 0.667,
                },
              ],
            },
          },
        })}
      />,
    );
    expect(screen.getByText(/against MIA or WAS/)).toBeInTheDocument();
    expect(screen.queryByText(/undefined/)).not.toBeInTheDocument();
  });

  it("names an abbreviation-only opponent without inventing a full name", () => {
    render(
      <ResultRenderer
        patterns={[{ type: "record", mode: "team_record" }]}
        data={makeResponse({
          result: {
            query_class: "summary",
            result_status: "ok",
            notes: [],
            caveats: [],
            metadata: { opponent_context: JSON.parse('{"team_abbr":"NYK"}') },
            sections: {
              summary: [
                {
                  team_name: "Boston Celtics",
                  games: 3,
                  wins: 3,
                  losses: 0,
                  win_pct: 1,
                },
              ],
            },
          },
        })}
      />,
    );
    expect(screen.getByText(/against NYK/)).toBeInTheDocument();
    expect(screen.queryByText(/undefined/)).not.toBeInTheDocument();
  });

  it.each([false, true])(
    "preserves ranked payload order including ties (ascending=%s)",
    (ascending) => {
      const rows = [
        { game_id: 1, game_date: "2024-01-01", pts: 60 },
        { game_id: 2, game_date: "2024-01-04", pts: 46 },
        { game_id: 3, game_date: "2024-01-02", pts: 46 },
      ];
      const ordered = ascending ? [rows[1], rows[2], rows[0]] : rows;
      render(
        <ResultRenderer
          patterns={[
            {
              type: "game_log",
              mode: "player",
              sectionKey: "finder",
              preserveOrder: true,
              rawDetailTitle: "Player Game Detail",
            },
          ]}
          data={makeResponse({
            result: {
              query_class: "finder",
              result_status: "ok",
              notes: [],
              caveats: [],
              metadata: {
                sort_by: "stat",
                stat: "pts",
                ascending,
                player_context: {
                  player_name: "Stephen Curry",
                  player_id: 201939,
                },
              },
              sections: { finder: ordered },
            },
          })}
        />,
      );
      const table = screen.getByRole("table", { name: "Game log" });
      const headers = within(table)
        .getAllByRole("columnheader")
        .map((x) => x.textContent);
      const pts = headers.indexOf("PTS");
      const dateColumn = headers.indexOf("Date");
      expect(
        within(table)
          .getAllByRole("row")
          .slice(1)
          .map(
            (row) => within(row).getAllByRole("cell")[dateColumn].textContent,
          ),
      ).toEqual(ordered.map((row) => `Jan ${Number(row.game_date.slice(-2))}`));
      expect(
        within(table)
          .getAllByRole("row")
          .slice(1)
          .map((row) => within(row).getAllByRole("cell")[pts].textContent),
      ).toEqual(ordered.map((row) => String(row.pts)));
      expect(
        screen.getByText(
          new RegExp(ascending ? "lowest-scoring" : "highest-scoring"),
        ),
      ).toBeInTheDocument();
    },
  );

  it("formats ratio efficiencies above 100% while retaining percentage-point fields", () => {
    expect(formatValue(1.125, "ts_pct")).toBe("112.5%");
    expect(formatAverageValue(1.125, "efg_pct_avg")).toBe("112.5%");
    expect(formatProseValue(1.125, "ts_pct_avg")).toBe("112.5%");
    expect(formatValue(28.35, "usg_pct")).toBe("28.4%");
    expect(formatValue(0.5, "fg_pct")).toBe("50.0%");
  });

  it("does not add efficiency percentages in the total row", () => {
    render(
      <ResultRenderer
        patterns={[
          { type: "entity_summary" },
          {
            type: "game_log",
            sectionKey: "game_log",
            summaryKey: "summary",
            showSummaryStrip: false,
          },
        ]}
        data={makeResponse({
          result: {
            query_class: "summary",
            result_status: "ok",
            notes: [],
            caveats: [],
            metadata: { last_n: 1, window_size: 1 },
            sections: {
              summary: [{ games: 1, pts_avg: 23, ts_pct_avg: 1.125 }],
              game_log: [
                {
                  game_id: 1,
                  game_date: "2024-04-09",
                  player_name: "Stephen Curry",
                  pts: 23,
                  ts_pct: 1.125,
                  efg_pct: 1.111,
                },
              ],
            },
          },
        })}
      />,
    );
    const table = screen.getByRole("table", { name: "Game log" });
    const total = within(table).getByText("Total").closest("tr")!;
    expect(total.textContent).not.toContain("%");
    expect(within(table).getAllByText("112.5%").length).toBeGreaterThan(0);
  });

  it.each([
    ["games_40p", "Games with 40+ PTS", "games with 40+ points"],
    ["games_pts_40+", "Games with 40+ PTS", "games with 40+ points"],
    [
      "games_ast_10+_tov_0",
      "Games with 10+ AST and 0 TOV",
      "games with 10+ assists and 0 turnovers",
    ],
  ])("explains occurrence metric %s", (metric, heading, phrase) => {
    render(
      <ResultRenderer
        patterns={[{ type: "leaderboard", layout: "player_events" }]}
        data={makeResponse({
          result: {
            query_class: "leaderboard",
            result_status: "ok",
            notes: [],
            caveats: [],
            metadata: { stat: metric },
            sections: {
              leaderboard: [
                {
                  rank: 1,
                  player_name: "Luka Dončić",
                  games_played: 70,
                  [metric]: 13,
                  season: "2023-24",
                },
              ],
            },
          },
        })}
      />,
    );
    expect(
      screen.getByRole("columnheader", { name: heading }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(new RegExp(phrase.replace(/\+/g, "\\+"))),
    ).toBeInTheDocument();
  });
});
