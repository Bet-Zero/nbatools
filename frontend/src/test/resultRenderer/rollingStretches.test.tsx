import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ResultRenderer from "../../components/results/ResultRenderer";
import { makeResponse } from "./helpers";

describe("ResultRenderer rolling stretch patterns", () => {
  it("renders league-wide rolling stretch leaderboards with the rolling stretch pattern", () => {
    const data = makeResponse({
      query: "best 3-game scoring stretches this season",
      result: {
        query_class: "leaderboard",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
          window_size: 3,
          stretch_metric: "pts",
          total_count: 24,
        },
        notes: [],
        caveats: [],
        sections: {
          leaderboard: [
            {
              rank: 1,
              player_name: "Luka Doncic",
              player_id: 1629029,
              team_abbr: "LAL",
              window_size: 3,
              stretch_metric: "pts",
              window_start_date: "2026-03-16",
              window_end_date: "2026-03-19",
              games_in_window: 3,
              stretch_value: 45.333,
              games_played: 3,
            },
          ],
        },
        current_through: "2026-04-12",
      },
    });

    render(
      <ResultRenderer
        patterns={[{ type: "rolling_stretch", sectionKey: "leaderboard" }]}
        data={data}
      />,
    );

    expect(
      screen.getByText(
        "Best 3-game scoring stretch in the 2025-26 regular season: Luka Doncic averaged 45.3 PPG from Mar 16 to Mar 19.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "PPG" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Season" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("table", { name: "Rolling stretch leaderboard" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Showing top 1 of 24")).toBeInTheDocument();
    expect(
      screen.queryByRole("table", { name: "Leaderboard" }),
    ).not.toBeInTheDocument();
  });
});
