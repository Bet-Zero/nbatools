import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ResultRenderer from "../../components/results/ResultRenderer";
import { ResultContextSummary } from "../../components/ResultEnvelope";
import { makeResponse } from "./helpers";

describe("ResultRenderer summary patterns", () => {
  it("shows the selected identity and same-name alternative beside the summary", () => {
    const note =
      "More than one player is named Marcus Williams. Showing NJN, 2007-08. Another player: SAS, 2007-08.";
    const data = makeResponse({
      notes: [note],
      result: {
        query_class: "summary",
        result_status: "ok",
        metadata: {},
        notes: [note],
        caveats: [],
        sections: {
          summary: [
            { player_name: "Marcus Williams", games: 53, pts_avg: 5.9 },
          ],
        },
      },
    });
    render(
      <ResultRenderer patterns={[{ type: "entity_summary" }]} data={data} />,
    );
    expect(
      within(
        screen.getByRole("region", { name: "Player summary result" }),
      ).getByText(note),
    ).toBeVisible();
    expect(screen.getAllByText(note)).toHaveLength(1);
  });

  it("shows partial-career coverage beside the answer before opening details", () => {
    const data = makeResponse({
      query: "Patrick Ewing career stats",
      result: {
        query_class: "summary",
        result_status: "ok",
        metadata: {
          scope_kind: "career",
          start_season: "1996-97",
          end_season: "2025-26",
          notes: [
            "career_span: covers 1996-97 onward; earlier seasons are not in the data",
          ],
        },
        notes: [],
        caveats: [
          "multi-season summary aggregated from game logs across 1996-97 to 2025-26",
        ],
        sections: {
          summary: [
            {
              player_name: "Patrick Ewing",
              games: 348,
              season_start: "1996-97",
              season_end: "2001-02",
              pts_avg: 14.445,
              reb_avg: 8.414,
              ast_avg: 1.184,
            },
          ],
        },
      },
    });
    render(
      <>
        <ResultRenderer patterns={[{ type: "entity_summary" }]} data={data} />
        <ResultContextSummary data={data} />
      </>,
    );
    const summary = screen.getByRole("region", {
      name: "Player summary result",
    });
    expect(
      within(summary).getByText(
        /over his covered career games \(1996-97–2001-02\)/,
      ),
    ).toBeVisible();
    expect(
      within(summary).getByText(
        "Coverage: covers 1996-97 onward; earlier seasons are not in the data",
      ),
    ).toBeVisible();
    expect(
      within(summary).queryByText(/in his career\./),
    ).not.toBeInTheDocument();
    expect(screen.getByText("Searched seasons")).toBeVisible();
    expect(
      screen.queryByText("Game logs across 1996-97 to 2025-26"),
    ).not.toBeInTheDocument();
  });

  it("composes player last-N summaries with a game-log answer table", () => {
    const data = makeResponse({
      query: "Jokic last 10 games",
      result: {
        query_class: "summary",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
          window_size: 10,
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
              games: 10,
              wins: 10,
              losses: 0,
              pts_avg: 25.3,
              pts_sum: 253,
              reb_avg: 14.5,
              reb_sum: 145,
              ast_avg: 11.9,
              ast_sum: 119,
              minutes_avg: 35.2,
              minutes_sum: 352,
            },
          ],
          game_log: [
            {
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
              pts: 22,
              reb: 14,
              ast: 14,
              fgm: 9,
              fga: 15,
              fg3m: 2,
              fg3a: 5,
              ftm: 2,
              fta: 3,
              stl: 1,
              blk: 2,
              tov: 3,
              plus_minus: 8,
            },
            {
              game_id: 2,
              game_date: "2026-03-24",
              player_id: 203999,
              player_name: "Nikola Jokic",
              team_id: 1610612743,
              team_abbr: "DEN",
              team_name: "Denver Nuggets",
              opponent_team_id: 1610612756,
              opponent_team_abbr: "PHX",
              opponent_team_name: "Phoenix Suns",
              is_away: 1,
              wl: "W",
              minutes: 35,
              pts: 23,
              reb: 17,
              ast: 17,
              fgm: 10,
              fga: 16,
              fg3m: 1,
              fg3a: 4,
              ftm: 2,
              fta: 4,
              stl: 2,
              blk: 1,
              tov: 4,
              plus_minus: 4,
            },
          ],
        },
        current_through: "2026-04-12",
      },
    });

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
        data={data}
      />,
    );

    expect(
      screen.getByText(
        "Nikola Jokic has averaged 25.3 points, 14.5 rebounds and 11.9 assists in his last 10 games.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Game log" })).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "PTS" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "FG" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "3P" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "FT" }),
    ).toBeInTheDocument();
    expect(screen.getByText("10-16")).toBeInTheDocument();
    expect(screen.getByText("Average")).toBeInTheDocument();
    expect(screen.getByText("Total")).toBeInTheDocument();
    expect(screen.getByText("253")).toBeInTheDocument();
    expect(screen.queryByLabelText("Summary averages")).not.toBeInTheDocument();
    expect(
      screen.queryByLabelText("Game-log averages"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Recent Games")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Show raw table" }),
    ).not.toBeInTheDocument();
  });

  it("renders broad player summaries with compact key stat cards", () => {
    const data = makeResponse({
      query: "Curry this season",
      result: {
        query_class: "summary",
        result_status: "ok",
        metadata: {
          season: "2025-26",
          season_type: "Regular Season",
          player_context: {
            player_id: 201939,
            player_name: "Stephen Curry",
          },
        },
        notes: [],
        caveats: [],
        sections: {
          summary: [
            {
              player_name: "Stephen Curry",
              games: 43,
              wins: 24,
              losses: 19,
              season: "2025-26",
              season_type: "Regular Season",
              team_abbr: "GSW",
              pts_avg: 26.558,
              reb_avg: 3.581,
              ast_avg: 4.721,
            },
          ],
          game_log: [
            {
              game_date: "2025-10-21",
              player_name: "Stephen Curry",
              pts: 23,
            },
          ],
        },
        current_through: "2026-04-12",
      },
    });

    render(
      <ResultRenderer patterns={[{ type: "entity_summary" }]} data={data} />,
    );

    expect(
      screen.getByText(
        "Stephen Curry has averaged 26.6 points, 3.6 rebounds and 4.7 assists in the 2025-26 regular season.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Season summary")).toHaveTextContent("Games");
    expect(screen.getByLabelText("Season summary")).toHaveTextContent("43");
    expect(screen.getByLabelText("Season summary")).toHaveTextContent("Record");
    expect(screen.getByLabelText("Season summary")).toHaveTextContent("24-19");
    expect(screen.getByLabelText("Season summary")).toHaveTextContent("PPG");
    expect(screen.getByLabelText("Season summary")).toHaveTextContent("26.6");
    expect(screen.getByLabelText("Season summary")).toHaveTextContent("RPG");
    expect(screen.getByLabelText("Season summary")).toHaveTextContent("3.6");
    expect(screen.getByLabelText("Season summary")).toHaveTextContent("APG");
    expect(screen.getByLabelText("Season summary")).toHaveTextContent("4.7");
    expect(
      screen.queryByRole("table", { name: "Game log" }),
    ).not.toBeInTheDocument();
  });
});
