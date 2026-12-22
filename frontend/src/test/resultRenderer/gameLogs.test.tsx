import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ResultRenderer from "../../components/results/ResultRenderer";
import { makeResponse } from "./helpers";

describe("ResultRenderer game-log patterns", () => {
  it("keeps named opponent OR bounds paired on a team's game list", () => {
    const value =
      "(Opponent: BOS, WAS; 110+ BOS OPP PTS) OR (Opponent: BOS, WAS; 125+ WAS OPP PTS)";
    render(
      <ResultRenderer
        patterns={[
          {
            type: "game_log",
            mode: "team",
            sectionKey: "finder",
            rawDetailTitle: "Game Detail",
          },
        ]}
        data={makeResponse({
          query:
            "Lakers games against Celtics and Wizards when Celtics score at least 110 or Wizards score at least 125 in 2023-24",
          result: {
            query_class: "finder",
            result_status: "ok",
            notes: [],
            caveats: [],
            metadata: {
              team_context: {
                team_id: 1610612747,
                team_abbr: "LAL",
                team_name: "Lakers",
              },
              season: "2023-24",
              stat: null,
              min_value: null,
              max_value: null,
              boolean_filter_mode: "any",
              threshold_conditions: [],
              boolean_filter_branches: [
                {
                  scope: { team: "LAL", opponent: ["BOS", "WAS"] },
                  conditions: [
                    {
                      stat: "opponent_pts",
                      min_value: 110,
                      max_value: null,
                      opponent_team: "BOS",
                    },
                  ],
                },
                {
                  scope: { team: "LAL", opponent: ["BOS", "WAS"] },
                  conditions: [
                    {
                      stat: "opponent_pts",
                      min_value: 125,
                      max_value: null,
                      opponent_team: "WAS",
                    },
                  ],
                },
              ],
              applied_filters: [
                { kind: "boolean", label: "Any branch (OR)", value },
              ],
            },
            sections: {
              finder: [
                {
                  game_id: 22300403,
                  team_abbr: "LAL",
                  team_name: "Lakers",
                  pts: 115,
                  opponent_pts: 126,
                },
                {
                  game_id: 22300856,
                  team_abbr: "LAL",
                  team_name: "Lakers",
                  pts: 134,
                  opponent_pts: 131,
                },
              ],
            },
          },
        })}
      />,
    );
    expect(
      screen.getByText(
        "Lakers had 2 games matching at least one condition in 2023-24.",
      ),
    ).toBeVisible();
    expect(
      within(screen.getByLabelText("Game-log averages")).queryByText(value),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText(/highest-scoring|games with 110/),
    ).not.toBeInTheDocument();
  });

  it("does not label a mixed-season OR union with its first row's season", () => {
    render(
      <ResultRenderer
        patterns={[
          {
            type: "game_log",
            mode: "player",
            sectionKey: "finder",
            rawDetailTitle: "Player Game Detail",
          },
        ]}
        data={makeResponse({
          query:
            "LeBron James games with 30 points in 2023-24 or 9 assists this season",
          result: {
            query_class: "finder",
            result_status: "ok",
            notes: [],
            caveats: [],
            metadata: {
              player_context: { player_id: 2544, player_name: "LeBron James" },
              season: null,
              boolean_filter_mode: "any",
              boolean_filter_branches: [
                {
                  scope: { season: "2023-24" },
                  conditions: [{ stat: "pts", min_value: 30, max_value: null }],
                },
                {
                  scope: { season: "2025-26" },
                  conditions: [{ stat: "ast", min_value: 9, max_value: null }],
                },
              ],
            },
            sections: {
              finder: [
                {
                  game_id: 2,
                  player_id: 2544,
                  player_name: "LeBron James",
                  season: "2025-26",
                  pts: 25,
                  ast: 9,
                },
                {
                  game_id: 1,
                  player_id: 2544,
                  player_name: "LeBron James",
                  season: "2023-24",
                  pts: 31,
                  ast: 9,
                },
              ],
            },
          },
        })}
      />,
    );
    expect(
      screen.getByText(
        "LeBron James had 2 games matching at least one condition.",
      ),
    ).toBeVisible();
    expect(
      screen.queryByText(/matching at least one condition (in|this)/),
    ).not.toBeInTheDocument();
  });

  it("renders player game finder rows through the game-log pattern", () => {
    const data = makeResponse({
      query: "games where Jokic had over 25 points and 10 rebounds",
      result: {
        query_class: "finder",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
          stat: "pts",
          min_value: 25.0001,
          threshold_conditions: [
            { stat: "pts", min_value: 25.0001, max_value: null },
          ],
          player_context: {
            player_id: 203999,
            player_name: "Nikola Jokic",
          },
        },
        notes: [],
        caveats: [],
        sections: {
          finder: [
            {
              rank: 1,
              game_id: 1,
              game_date: "2026-03-22",
              player_id: 203999,
              player_name: "Nikola Jokic",
              team_id: 1610612743,
              team_abbr: "DEN",
              team_name: "Denver Nuggets",
              opponent_team_id: 1610612757,
              opponent_team_abbr: "POR",
              opponent_team_name: "Portland Trail Blazers",
              is_home: 1,
              wl: "W",
              minutes: 35,
              pts: 32,
              reb: 14,
              ast: 10,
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
            type: "game_log",
            mode: "player",
            sectionKey: "finder",
            preserveOrder: true,
            rawDetailTitle: "Player Game Detail",
          },
        ]}
        data={data}
      />,
    );

    expect(screen.getByRole("table", { name: "Game log" })).toBeInTheDocument();
    expect(
      screen.queryByRole("columnheader", { name: "Player" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "PTS" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Mar 22")).toBeInTheDocument();
    expect(screen.queryByText("Player Game Detail")).not.toBeInTheDocument();
    expect(
      screen.queryByLabelText("Player game cards"),
    ).not.toBeInTheDocument();
  });

  it("renders a zero-count hero without finder rows", () => {
    const data = makeResponse({
      query: "How many 100 point games did LeBron have in 2024-25?",
      result: {
        query_class: "count",
        result_status: "ok",
        metadata: {
          player: "LeBron James",
          primary_count: 0,
          count_phrase:
            "LeBron James has had 0 games with at least 100 points in 2024-25.",
        },
        notes: [],
        caveats: [],
        sections: { count: [{ count: 0 }] },
        current_through: "2025-04-13",
      },
    });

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
        data={data}
      />,
    );

    expect(
      screen.getByText(
        "LeBron James has had 0 games with at least 100 points in 2024-25.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: "Game log result" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("No Displayable Rows")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("table", { name: "Game log" }),
    ).not.toBeInTheDocument();
  });

  it("caps long product game logs and can expand/collapse them", () => {
    const data = makeResponse({
      query: "show Jokic triple doubles this season",
      result: {
        query_class: "finder",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
          occurrence_event: { special_event: "triple_double" },
          player_context: {
            player_id: 203999,
            player_name: "Nikola Jokic",
          },
        },
        notes: [],
        caveats: [],
        sections: {
          finder: Array.from({ length: 13 }, (_, index) => ({
            game_id: index + 1,
            game_date: `2026-03-${String(index + 1).padStart(2, "0")}`,
            player_id: 203999,
            player_name: "Nikola Jokic",
            team_abbr: "DEN",
            opponent_team_abbr: "POR",
            wl: "W",
            pts: 20 + index,
            reb: 10,
            ast: 10,
          })),
        },
        current_through: "2026-04-12",
      },
    });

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
        data={data}
      />,
    );

    const table = screen.getByRole("table", { name: "Game log" });
    expect(within(table).getAllByRole("row")).toHaveLength(13);

    fireEvent.click(screen.getByRole("button", { name: "Show all 13 games" }));
    expect(within(table).getAllByRole("row")).toHaveLength(14);

    fireEvent.click(
      screen.getByRole("button", { name: "Show first 12 games" }),
    );
    expect(within(table).getAllByRole("row")).toHaveLength(13);
  });
});
