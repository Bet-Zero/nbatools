import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ResultRenderer from "../../components/results/ResultRenderer";
import { makeResponse } from "./helpers";

describe("ResultRenderer record patterns", () => {
  it("explains why an out query shows the overall record", () => {
    render(
      <ResultRenderer
        patterns={[{ type: "record", mode: "team_record" }]}
        data={makeResponse({
          query: "Lakers record when Davis sat out in 2025-26",
          result: {
            query_class: "summary",
            result_status: "ok",
            notes: [],
            caveats: [],
            metadata: {
              season: "2025-26",
              without_player: "Anthony Davis",
              record_never_played: ["Anthony Davis"],
            },
            sections: {
              summary: [
                {
                  team_name: "Los Angeles Lakers",
                  wins: 53,
                  losses: 29,
                  games: 82,
                },
              ],
            },
          },
        })}
      />,
    );
    expect(
      screen.getByText(
        /53[–-]29 in 82 games.*Anthony Davis didn't play for the Los Angeles Lakers/,
      ),
    ).toBeVisible();
    expect(
      screen.queryByText(/82 games without Anthony Davis/),
    ).not.toBeInTheDocument();
  });

  it("renders team records with a team hero, record table, and collapsed details", () => {
    const data = makeResponse({
      query: "Lakers record this season",
      result: {
        query_class: "summary",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
          team_context: {
            team_id: 1610612747,
            team_abbr: "LAL",
            team_name: "Lakers",
          },
        },
        notes: [],
        caveats: [],
        sections: {
          summary: [
            {
              team_name: "Los Angeles Lakers",
              season_start: "2025-26",
              season_end: "2025-26",
              season_type: "Regular Season",
              games: 82,
              wins: 53,
              losses: 29,
              win_pct: 0.646,
              pts_avg: 116.341,
              reb_avg: 40.988,
              ast_avg: 25.878,
              fg3m_avg: 11.829,
              plus_minus_avg: 1.751,
            },
          ],
          by_season: [
            {
              season: "2025-26",
              games: 82,
              wins: 53,
              losses: 29,
              win_pct: 0.646,
            },
          ],
        },
        current_through: "2026-04-12",
      },
    });

    render(
      <ResultRenderer
        patterns={[{ type: "record", mode: "team_record" }]}
        data={data}
      />,
    );

    expect(
      screen.getByText(
        "The Los Angeles Lakers are 53-29 in the 2025-26 regular season, a 64.6% win rate.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("table", { name: "Team record" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "W-L" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Win %" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("columnheader", { name: "3PM" }),
    ).not.toBeInTheDocument();
    expect(screen.getByText("Record Detail")).toBeInTheDocument();
    expect(screen.queryByText("By Season Detail")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Show raw table" }),
    ).not.toBeInTheDocument();
  });

  it("renders team records grouped by decade as a dedicated decade table", () => {
    const data = makeResponse({
      query: "Lakers by decade",
      result: {
        query_class: "summary",
        result_status: "ok",
        metadata: {
          season_type: "Regular Season",
          team_context: {
            team_id: 1610612747,
            team_abbr: "LAL",
            team_name: "Lakers",
          },
        },
        notes: [],
        caveats: [],
        sections: {
          summary: [
            {
              team_name: "Los Angeles Lakers",
              season_start: "1996-97",
              season_end: "2025-26",
              season_type: "Regular Season",
              games: 2391,
              wins: 1361,
              losses: 1030,
              win_pct: 0.569,
            },
          ],
          by_season: [
            {
              decade: "1990s",
              games: 296,
              wins: 215,
              losses: 81,
              seasons_appeared: 4,
              win_pct: 0.726,
            },
          ],
        },
        current_through: "2026-04-12",
      },
    });

    render(
      <ResultRenderer
        patterns={[{ type: "record", mode: "record_by_decade" }]}
        data={data}
      />,
    );

    expect(
      screen.getByText(
        "The Los Angeles Lakers are 1,361-1,030 (56.9%) in the regular season from 1996-97 to 2025-26.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("table", { name: "Record by decade" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Decade" }),
    ).toBeInTheDocument();
    expect(screen.getByText("1990s")).toBeInTheDocument();
    expect(screen.getByText("72.6%")).toBeInTheDocument();
    expect(screen.getByText("Record Detail")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Show record details" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("By Season")).not.toBeInTheDocument();
  });
});
