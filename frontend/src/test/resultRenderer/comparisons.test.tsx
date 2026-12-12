import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ResultRenderer from "../../components/results/ResultRenderer";
import { makeResponse } from "./helpers";

describe("ResultRenderer comparison patterns", () => {
  it("renders player comparisons with subject panels and metric edges", () => {
    const data = makeResponse({
      query: "Jokic vs Embiid this season",
      result: {
        query_class: "comparison",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
          players_context: [
            { player_id: 203999, player_name: "Nikola Jokic" },
            { player_id: 203954, player_name: "Joel Embiid" },
          ],
        },
        notes: [],
        caveats: [],
        sections: {
          summary: [
            {
              player_name: "Nikola Jokic",
              team_abbr: "DEN",
              games: 72,
              wins: 51,
              losses: 21,
              win_pct: 0.708,
              pts_avg: 26.4,
              reb_avg: 12.1,
              ast_avg: 9.3,
            },
            {
              player_name: "Joel Embiid",
              team_abbr: "PHI",
              games: 68,
              wins: 44,
              losses: 24,
              win_pct: 0.647,
              pts_avg: 30.1,
              reb_avg: 10.8,
              ast_avg: 5.7,
            },
          ],
          comparison: [
            {
              metric: "pts_avg",
              "Nikola Jokic": 26.4,
              "Joel Embiid": 30.1,
            },
            {
              metric: "ast_avg",
              "Nikola Jokic": 9.3,
              "Joel Embiid": 5.7,
            },
          ],
        },
        current_through: "2026-04-12",
      },
    });

    render(
      <ResultRenderer
        patterns={[{ type: "comparison", subject: "player" }]}
        data={data}
      />,
    );

    const compared = screen.getByLabelText("Compared players");
    expect(screen.getByLabelText("Comparison result")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Nikola Jokic has 51 wins to Joel Embiid's 44 in the 2025-26 regular season.",
      ),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Nikola Jokic").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Joel Embiid").length).toBeGreaterThan(0);
    expect(within(compared).getByText("51-21")).toBeInTheDocument();
    expect(
      screen.getByRole("table", { name: "Comparison metrics" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Metric" }),
    ).toHaveAttribute("data-mobile-priority", "primary");
    expect(
      screen.getByRole("columnheader", { name: "Nikola Jokic" }),
    ).toHaveAttribute("data-mobile-priority", "primary");
    expect(
      screen.getByRole("columnheader", { name: "Joel Embiid" }),
    ).toHaveAttribute("data-mobile-priority", "primary");
    expect(
      screen.getByRole("columnheader", { name: "Edge / Difference" }),
    ).toHaveAttribute("data-mobile-priority", "primary");
    expect(screen.getByText("PTS Avg")).toBeInTheDocument();
    expect(screen.getAllByText("Joel Embiid +3.7 PTS").length).toBeGreaterThan(
      0,
    );
    expect(screen.getByText("Nikola Jokic +3.6 AST")).toBeInTheDocument();
    expect(screen.queryByText("Player Summary Detail")).not.toBeInTheDocument();
    expect(screen.queryByText("Full Metric Detail")).not.toBeInTheDocument();
  });

  it("renders team comparisons with team identity and metric deltas", () => {
    const data = makeResponse({
      query: "Celtics vs Lakers",
      result: {
        query_class: "comparison",
        result_status: "ok",
        metadata: {
          season: "2024-25",
          season_type: "Regular Season",
          teams_context: [
            {
              team_id: 1610612738,
              team_abbr: "BOS",
              team_name: "Boston Celtics",
            },
            {
              team_id: 1610612747,
              team_abbr: "LAL",
              team_name: "Los Angeles Lakers",
            },
          ],
        },
        notes: [],
        caveats: [],
        sections: {
          summary: [
            {
              team_name: "Boston Celtics",
              games: 82,
              wins: 60,
              losses: 22,
              win_pct: 0.732,
              pts_avg: 120.6,
            },
            {
              team_name: "Los Angeles Lakers",
              games: 82,
              wins: 47,
              losses: 35,
              win_pct: 0.573,
              pts_avg: 116.1,
            },
          ],
          comparison: [
            { metric: "wins", BOS: 60, LAL: 47 },
            { metric: "pts_avg", BOS: 120.6, LAL: 116.1 },
          ],
        },
        current_through: "2026-04-12",
      },
    });

    render(
      <ResultRenderer
        patterns={[{ type: "comparison", subject: "team" }]}
        data={data}
      />,
    );

    const compared = screen.getByLabelText("Compared teams");
    expect(
      within(compared).getByLabelText("Boston Celtics (BOS)"),
    ).toBeInTheDocument();
    expect(
      within(compared).getByLabelText("Los Angeles Lakers (LAL)"),
    ).toBeInTheDocument();
    expect(within(compared).getByText("60-22")).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "BOS" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "LAL" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Boston Celtics +13 wins")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Show more metrics" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Team Summary Detail")).not.toBeInTheDocument();
    expect(screen.queryByText("Full Metric Detail")).not.toBeInTheDocument();
  });
});
