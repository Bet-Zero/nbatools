import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ResultRenderer from "../../components/results/ResultRenderer";
import { makeResponse } from "./helpers";

describe("ResultRenderer leaderboard patterns", () => {
  it("renders season leaderboards as a sentence hero and dense answer table", () => {
    const data = makeResponse({
      query: "most ppg in 2025 playoffs",
      result: {
        query_class: "leaderboard",
        result_status: "ok",
        metadata: {
          season: "2024-25",
          season_type: "Playoffs",
          interpreted_as: "most ppg by a player in 2025 playoffs",
        },
        notes: [],
        caveats: [],
        sections: {
          leaderboard: [
            {
              rank: 1,
              player_name: "Shai Gilgeous-Alexander",
              player_id: 1628983,
              team_abbr: "OKC",
              games_played: 23,
              pts_per_game: 29.913,
              season: "2024-25",
              season_type: "Playoffs",
            },
            {
              rank: 2,
              player_name: "Jalen Williams",
              player_id: 1631114,
              team_abbr: "OKC",
              games_played: 23,
              pts_per_game: 21.391,
              season: "2024-25",
              season_type: "Playoffs",
            },
          ],
        },
        current_through: "2025-06-22",
      },
    });

    render(
      <ResultRenderer
        patterns={[
          {
            type: "leaderboard",
            layout: "player_season",
            metricKey: "pts_per_game",
          },
        ]}
        data={data}
      />,
    );

    expect(
      screen.getByText(
        "Shai Gilgeous-Alexander led the NBA with 29.9 PPG in the 2025 playoffs.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Interpreted as: most ppg by a player in 2025 playoffs"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("table", { name: "Leaderboard" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "PPG" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Team" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "GP" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Jalen Williams")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Show raw table" }),
    ).not.toBeInTheDocument();
  });

  it("renders season team leaderboards with a team-first sentence and highlighted metric", () => {
    const data = makeResponse({
      query: "team assists leaders this season",
      result: {
        query_class: "leaderboard",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
        },
        notes: [],
        caveats: [],
        sections: {
          leaderboard: [
            {
              rank: 1,
              team_name: "Denver Nuggets",
              team_abbr: "DEN",
              team_id: 1610612743,
              games_played: 82,
              ast_per_game: 29.7,
              pts_per_game: 120.8,
              season: "2025-26",
              season_type: "Regular Season",
            },
          ],
        },
        current_through: "2026-04-12",
      },
    });

    render(
      <ResultRenderer
        patterns={[{ type: "leaderboard", layout: "team_season" }]}
        data={data}
      />,
    );

    expect(
      screen.getByText(
        "The Denver Nuggets had the most assists per game in the 2025-26 regular season, with 29.7 per game.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("table", { name: "Leaderboard" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "APG" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "GP" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Season Type" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("columnheader", { name: "PPG" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Show raw table" }),
    ).not.toBeInTheDocument();
  });

  it("renders lineup leaderboards as dense rows with the lineup identity", () => {
    const data = makeResponse({
      query: "best 3-man units this season",
      result: {
        query_class: "leaderboard",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
        },
        notes: [],
        caveats: [],
        sections: {
          leaderboard: [
            {
              rank: 1,
              season: "2025-26",
              season_type: "Regular Season",
              team_abbr: "BOS",
              unit_size: 3,
              lineup_id: "BOS-001",
              lineup_name: "Jayson Tatum | Jaylen Brown | Derrick White",
              player_ids: "1628369|1627759|1628401",
              player_names: "Jayson Tatum|Jaylen Brown|Derrick White",
              minute_minimum: 200,
              minutes: 240,
              off_rating: 122.1,
              def_rating: 103.6,
              net_rating: 18.5,
              pace: 99.4,
              ts_pct: 0.64,
            },
          ],
        },
        current_through: "2026-04-12",
      },
    });

    render(
      <ResultRenderer
        patterns={[
          { type: "leaderboard", layout: "lineups", metricKey: "net_rating" },
        ]}
        data={data}
      />,
    );

    expect(
      screen.getByText("Jayson Tatum / Jaylen Brown / Derrick White"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Lineup" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Team" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Net" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "ORtg" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "DRtg" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Pace" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "TS%" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("BOS-001")).not.toBeInTheDocument();
    expect(
      screen.queryByText("1628369|1627759|1628401"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("Jayson Tatum|Jaylen Brown|Derrick White"),
    ).not.toBeInTheDocument();
  });

  it("renders top player games as league-wide top performances", () => {
    const data = makeResponse({
      query: "highest scoring games this season",
      result: {
        query_class: "leaderboard",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
          stat: "pts",
          total_count: 35,
        },
        notes: [],
        caveats: [],
        sections: {
          leaderboard: [
            {
              rank: 1,
              player_name: "Bam Adebayo",
              player_id: 1628389,
              team_abbr: "MIA",
              game_date: "2026-03-10",
              game_id: 1,
              pts: 83,
              reb: 9,
              ast: 3,
              fg3m: 5,
              opponent_team_abbr: "WAS",
              is_home: 1,
              wl: "W",
            },
            {
              rank: 2,
              player_name: "Luka Doncic",
              player_id: 1629029,
              team_abbr: "LAL",
              game_date: "2026-03-19",
              game_id: 2,
              pts: 60,
              reb: 7,
              ast: 3,
              fg3m: 4,
              opponent_team_abbr: "MIA",
              is_away: 1,
              wl: "W",
            },
          ],
        },
        current_through: "2026-04-12",
      },
    });

    render(
      <ResultRenderer
        patterns={[
          {
            type: "top_performances",
            subject: "player",
            sectionKey: "leaderboard",
          },
        ]}
        data={data}
      />,
    );

    expect(
      screen.getByText(
        "Bam Adebayo had the top scoring game in the 2025-26 regular season with 83 points in a win against WAS on Mar 10.",
      ),
    ).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Top performances" });
    const rows = within(table).getAllByRole("row");
    expect(within(rows[1]).getByText("Bam Adebayo")).toBeInTheDocument();
    expect(within(rows[2]).getByText("Luka Doncic")).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Rank" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Player" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "PTS" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "3PM" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Rank" })).toHaveAttribute(
      "data-mobile-priority",
      "primary",
    );
    expect(
      screen.getByRole("columnheader", { name: "Player" }),
    ).toHaveAttribute("data-mobile-priority", "primary");
    expect(screen.getByRole("columnheader", { name: "Date" })).toHaveAttribute(
      "data-mobile-priority",
      "primary",
    );
    expect(screen.getByRole("columnheader", { name: "PTS" })).toHaveAttribute(
      "data-mobile-priority",
      "primary",
    );
    expect(screen.getByRole("columnheader", { name: "Opp" })).toHaveAttribute(
      "data-mobile-priority",
      "secondary",
    );
    expect(screen.getByRole("columnheader", { name: "3PM" })).toHaveAttribute(
      "data-mobile-priority",
      "secondary",
    );
    expect(screen.getByText("Showing top 2 of 35")).toBeInTheDocument();
    expect(
      screen.queryByRole("table", { name: "Game log" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("Top Player Games Detail"),
    ).not.toBeInTheDocument();
  });
});
