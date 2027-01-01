import { render, fireEvent, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { solo } from "../../test/answerSamples";
import type { Game } from "../../api/search";
import type { GameLogs } from "./useGameLogs";
import { answerFor } from "./answer";
import Chart from "./Chart";
import AnswerChart from "./AnswerChart";
import type { PlotSource } from "./useSampleEvidence";

function shooting(
  view: string,
  metric: "fg3_pct" | "fta_rate",
  defined = false,
  partial = false,
) {
  const { game, study, s } = solo(false, false);
  const made = metric === "fta_rate" && !defined ? 24 : 0,
    attempts = defined ? 16 : 0;
  const ratio = attempts ? made / attempts : null;
  const games = game.rows[0].game_ids.map((game_id, i) => ({
    game_id,
    team_id: 1,
    opponent_team_id: 2,
    team_abbr: "BOS",
    opponent_team_abbr: "MIA",
    wl: "W",
    venue: "home",
    game_date: "2025-12-0" + (i + 1),
    pts: 18,
    ast: 2,
    reb: 3,
    stats: {
      fg3m: 0,
      fg3a: defined ? 2 : 0,
      fta: made / 8,
      fga: attempts / 8,
      [metric]: ratio,
    },
  })) as Game[];
  game.request.calculation = "rate";
  game.request.metric = metric;
  game.unit = metric === "fg3_pct" ? "3P%" : "FTA / FGA";
  const row = game.rows[0];
  row.sample.numerator = made;
  row.sample.denominator = attempts;
  row.value = row.answer_value = ratio;
  row.line = { pts: 18, [metric]: ratio };
  if (view === "line") {
    game.request.analysis = {
      version: "1",
      measures: [metric],
      having: [],
      minimums: [],
      within: [],
    };
    row.values = { [metric]: ratio };
    row.rate_inputs = { [metric]: [made, attempts] };
  }
  s.measures = [metric];
  delete study.columns.avg_pts;
  study.columns[metric] = {
    ...study.columns.games,
    label: "A rate",
    unit: "fraction",
    precision: 2,
  };
  const x = study.rows[0];
  delete x.values.avg_pts;
  x.values[metric] = ratio;
  x.rate_inputs[metric] = [made, attempts];
  const label = row.player_name!;
  const item = { result: game, row, label, drill: 0 };
  const a = answerFor(view === "study" ? study : game);
  const source = { logs: { [label]: { games } } } as unknown as GameLogs;
  const plot = {
    key: "test",
    label,
    drill: 0,
    games: partial ? undefined : games,
    preview: partial ? games.slice(0, 2) : undefined,
    origin: game,
    fields: [metric, "fg3m", "fg3a"],
    file: { type: "game", item },
  } as PlotSource;
  const { container } = render(
    view === "study" ? (
      <AnswerChart answer={a} plots={[plot]} />
    ) : (
      <Chart answer={a} rows={[item]} source={source} refresh={vi.fn()} />
    ),
  );
  return { el: container, ui: within(container) };
}
for (const view of ["scalar", "line", "study"]) {
  it.each(["fg3_pct", "fta_rate"] as const)(
    view +
      " keeps an explicitly undefined %s and its inputs ahead of secondary chart options",
    (metric) => {
      const { el, ui } = shooting(view, metric);
      expect(ui.getByText("Summary")).toHaveAttribute("aria-pressed", "true");
      const rate = metric === "fg3_pct" ? /3P%/ : /FTA\s*\/\s*FGA/;
      const volume = metric === "fg3_pct" ? /0\s*\/\s*0/ : /24 FTA.*0 FGA/;
      expect(el).toHaveTextContent(rate);
      expect(el).toHaveTextContent(volume);
      expect(el).not.toHaveTextContent("18.0");
      expect(el.querySelector(".chartTicks")).toBeNull();
      for (const tab of ["Trend", "Distribution"]) {
        fireEvent.click(ui.getByRole("button", { name: tab }));
        const key = ui.getByLabelText("Chart measure");
        expect(key).toHaveValue(metric);
        expect(el).toHaveTextContent(/undefined/i);
        expect(el).toHaveTextContent(volume);
        expect(el.querySelector(".trendPlot")).toBeNull();
        fireEvent.change(key, { target: { value: "pts" } });
        expect(el).toHaveTextContent(/PTS|Points/);
        expect(el.querySelector(".trendPlot, .buckets")).not.toBeNull();
        fireEvent.change(key, { target: { value: metric } });
      }
    },
  );
  it(view + " still plots an actual zero rate based on attempts", () => {
    const { el, ui } = shooting(view, "fta_rate", true);
    expect(ui.getByText("Trend")).toHaveAttribute("aria-pressed", "true");
    expect(ui.getByLabelText("Chart measure")).toHaveValue("fta_rate");
    expect(el).toHaveTextContent("0.0%");
    expect(el.querySelector(".trendPlot")).not.toBeNull();
  });
}

it("offers recorded alternatives from the first page without presenting it as a full sample", () => {
  const { el, ui } = shooting("study", "fg3_pct", false, true);
  fireEvent.click(ui.getByRole("button", { name: "Trend" }));
  expect(ui.getByLabelText("Chart measure")).toHaveValue("fg3_pct");
  expect(ui.getByRole("option", { name: "PTS" })).toBeInTheDocument();
  expect(el).toHaveTextContent("undefined");
  expect(el.querySelector(".trendPlot")).toBeNull();
});
