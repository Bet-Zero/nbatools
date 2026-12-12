import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ResultRenderer from "../../components/results/ResultRenderer";
import { makeResponse } from "./helpers";

describe("ResultRenderer split and streak patterns", () => {
  it("renders player split summaries through the split pattern", () => {
    const data = makeResponse({
      query: "Jokic home vs away",
      result: {
        query_class: "split_summary",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
          split_type: "home_away",
          player_context: {
            player_id: 203999,
            player_name: "Nikola Jokic",
          },
        },
        notes: [],
        caveats: [],
        sections: {
          summary: [
            {
              player_name: "Nikola Jokic",
              season_start: "2025-26",
              season_end: "2025-26",
              season_type: "Regular Season",
              split: "home_away",
              games_total: 8,
            },
          ],
          split_comparison: [
            {
              bucket: "home",
              games: 4,
              wins: 3,
              losses: 1,
              win_pct: 0.75,
              pts_avg: 31.4,
              reb_avg: 12.1,
              ast_avg: 8.2,
              minutes_avg: 34.6,
              ts_pct_avg: 0.668,
              fg3_pct_avg: 0.412,
              plus_minus_avg: 8.5,
            },
            {
              bucket: "away",
              games: 4,
              wins: 2,
              losses: 2,
              win_pct: 0.5,
              pts_avg: 28.2,
              reb_avg: 10,
              ast_avg: 9.4,
              minutes_avg: 35.1,
              ts_pct_avg: 0.631,
              fg3_pct_avg: 0.356,
              plus_minus_avg: 1.2,
            },
          ],
        },
        current_through: "2026-04-12",
      },
    });

    render(
      <ResultRenderer
        patterns={[{ type: "split", subject: "player" }]}
        data={data}
      />,
    );

    expect(
      screen.getByText(
        "Nikola Jokic's home/away split for 2025-26 Regular Season.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("table", { name: "Split buckets" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "PTS" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "+/-" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Home +3.2 PPG")).toBeInTheDocument();
    expect(screen.getByText("Split Summary Detail")).toBeInTheDocument();
    expect(screen.getByText("Split Comparison Detail")).toBeInTheDocument();
    expect(screen.queryByText("Player Split Summary")).not.toBeInTheDocument();
  });

  it("renders player streaks through the streak pattern", () => {
    const data = makeResponse({
      query: "Jokic 25-point game streak",
      result: {
        query_class: "streak",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
          player_context: {
            player_id: 203999,
            player_name: "Nikola Jokic",
          },
        },
        notes: [],
        caveats: [],
        sections: {
          streak: [
            {
              player_name: "Nikola Jokic",
              player_id: 203999,
              condition: "pts>=25",
              streak_length: 6,
              games: 6,
              start_date: "2026-01-01",
              end_date: "2026-01-12",
              is_active: true,
              wins: 5,
              losses: 1,
              pts_avg: 31.5,
              reb_avg: 12.2,
              ast_avg: 9.1,
              minutes_avg: 35.4,
              ts_pct_avg: 0.672,
            },
          ],
        },
        current_through: "2026-04-12",
      },
    });

    render(
      <ResultRenderer
        patterns={[{ type: "streak", sectionKey: "streak" }]}
        data={data}
      />,
    );

    expect(screen.getAllByText("6 games").length).toBeGreaterThan(0);
    expect(
      screen.getByText(
        "Nikola Jokic is on a 6-game streak of scoring 25+ points, ongoing.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Streaks" })).toBeInTheDocument();
    expect(
      screen.queryByRole("columnheader", { name: "Player" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "PTS" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("columnheader", { name: "TS%" }),
    ).not.toBeInTheDocument();
    expect(screen.getByText("Active")).toBeInTheDocument();
    expect(screen.getByText("Full Streak Detail")).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "Show additional columns" }),
    );
    expect(
      screen.getByRole("columnheader", { name: "Ts Pct Avg" }),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Streak results")).not.toBeInTheDocument();
  });

  it("renders team streaks with team identity and hides repetitive completed status", () => {
    const data = makeResponse({
      query: "Lakers longest win streak",
      result: {
        query_class: "streak",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
          team_context: {
            team_id: 1610612747,
            team_abbr: "LAL",
            team_name: "Los Angeles Lakers",
          },
        },
        notes: [],
        caveats: [],
        sections: {
          streak: [
            {
              team_name: "Los Angeles Lakers",
              team_abbr: "LAL",
              team_id: 1610612747,
              condition: "wins",
              streak_length: 4,
              games: 4,
              start_date: "2026-02-01",
              end_date: "2026-02-08",
              is_active: false,
              wins: 4,
              losses: 0,
              pts_avg: 118.2,
              plus_minus_avg: 7.5,
            },
          ],
        },
        current_through: "2026-04-12",
      },
    });

    render(
      <ResultRenderer
        patterns={[{ type: "streak", sectionKey: "streak" }]}
        data={data}
      />,
    );

    expect(screen.getAllByText("Los Angeles Lakers").length).toBeGreaterThan(0);
    expect(
      screen.getByText(
        "The Los Angeles Lakers won 4 straight games from Feb 1 to Feb 8, 2026.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("Completed")).not.toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "PTS" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("columnheader", { name: "+/-" }),
    ).not.toBeInTheDocument();
    expect(screen.getByText("4-0")).toBeInTheDocument();
  });
});
