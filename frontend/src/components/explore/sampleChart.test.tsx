import { render, fireEvent, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { solo } from "../../test/answerSamples";
import type { Game, Step } from "../../api/search";
import { answerFor } from "./answer";
import Chart from "./Chart";
import AnswerChart from "./AnswerChart";
import type { GameLogs } from "./useGameLogs";
import type { PlotSource } from "./useSampleEvidence";

function show(steps: Step[], period = false, credit?: "opp_pts" | "margin") {
  const { game, study, s } = solo(period, false);
  s.steps = game.request.steps = steps;
  const row = game.rows[0];
  row.line = { pts: 58 / 8 };
  if (credit) {
    game.request.metric = credit;
    const key = "avg_" + credit;
    s.measures = [key];
    const unit = period ? "PTS/Q" : "PTS/G";
    study.columns[key] = {
      ...study.columns.avg_pts,
      unit,
      dimension: unit,
      denominator: "games",
    };
    study.rows[0].values[key] = 58 / 8;
    delete study.columns.avg_pts;
    delete study.rows[0].values.avg_pts;
  }
  const label = row.player_name!,
    collect = vi.fn();
  const games = row.game_ids.map((game_id, i) => ({
    game_id,
    game_date: "2025-12-0" + (i + 1),
    team_id: 1,
    opponent_team_id: 2,
    wl: "W",
    venue: "away",
    team_abbr: "MIA",
    opponent_team_abbr: "LAL",
    pts: credit ? 44 : i === 0 ? 9 : 7,
    ast: 6,
    reb: 3,
    stats: credit ? { [credit]: i === 0 ? 9 : 7 } : {},
  })) as Game[];
  const item = { result: game, row, label, drill: 0 };
  const source = {
    logs: { [label]: { games } },
    expand: collect,
  } as unknown as GameLogs;
  const plot = {
    key: "sample",
    label,
    drill: 0,
    fields: ["pts", "ast"],
    games,
    origin: game,
    file: { type: "game", item },
    collect,
    progress: () => null,
  } satisfies PlotSource;
  const ui = [
    <Chart
      answer={answerFor(game)}
      rows={[item]}
      source={source}
      refresh={vi.fn()}
    />,
    <AnswerChart answer={answerFor(study)} plots={[plot]} />,
  ].map((node) => render(node).container);
  return { ui, collect };
}
const recent = { last: 12 },
  won = { wl: "W" } as const,
  assists = { stat: "ast", min_value: 5 } as const;
it.each([
  {
    steps: [won, recent, assists],
    matches: /up to 12 wins.*8 games with at least 5 assists/i,
  },
  {
    steps: [assists, recent, won],
    matches: /8 wins among.*12.*at least 5 assists/i,
  },
  { steps: [{ last: 8 }], matches: /Last 8 games/i },
])(
  "uses the same samples in every chart tab for $steps",
  ({ steps, matches }) => {
    const { ui, collect } = show(steps);
    for (const view of ui) {
      const el = within(view);
      expect(el.getByText("Trend")).toHaveAttribute("aria-pressed", "true");
      for (const tab of ["Trend", "Summary", "Distribution"]) {
        fireEvent.click(el.getByRole("button", { name: tab }));
        expect(view).toHaveTextContent(matches);
        expect(view.textContent?.match(/North Park/g)).toHaveLength(1);
        if (steps.length === 1)
          expect(view.textContent?.match(/8\s+games/g)).toHaveLength(1);
        if (tab !== "Distribution") expect(view).toHaveTextContent(/7\.3/);
      }
    }
    expect(collect).not.toHaveBeenCalled();
  },
);
it("keeps a period name on the game values in both formats", () => {
  const { ui } = show([], true);
  for (const view of ui) {
    const el = within(view);
    expect(view).toHaveTextContent(/(4th quarter|Q4)/);
    expect(view).not.toHaveTextContent(/7\.3 PPG/);
    fireEvent.click(el.getByRole("button", { name: "Summary" }));
    expect(view).toHaveTextContent(/7\.3/);
    expect(view).toHaveTextContent(/(4th quarter|Q4)/);
  }
});

it.each(["margin", "opp_pts"] as const)(
  "plots the requested score field %s, not the player's points",
  (credit) => {
    const { ui, collect } = show([], true, credit);
    for (const view of ui) {
      const el = within(view);
      const trend = el.getByLabelText("Inspect game");
      expect(trend).toHaveTextContent(
        credit === "opp_pts" ? /9 Opp PTS/ : /9 Margin/,
      );
      expect(trend).not.toHaveTextContent("44 PTS");
      expect(view).toHaveTextContent(/7\.3 .*Q4/);
    }
    expect(collect).not.toHaveBeenCalled();
  },
);
