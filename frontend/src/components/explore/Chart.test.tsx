import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { Game, GameResult } from "../../api/search";
import { newRequest } from "../../lib/search";
import type { GameLogs } from "./useGameLogs";
import Chart from "./Chart";

function chart(oneSide = false, total = false) {
  const games = [0, 7, 12, 19, 13].map(
    (pts, index): Game => ({
      game_id: String(index),
      game_date: "2025-11-0" + (index + 1),
      team_id: 1,
      opponent_team_id: 2,
      team_abbr: "AAA",
      opponent_team_abbr: "BBB",
      venue: "away",
      wl: "W",
      pts,
      reb: 0,
      ast: 1,
      stats: { rolling5_pts: index === 4 ? 10.2 : null },
    }),
  );
  const logs = {
    Long: { games: games.slice().reverse() },
    Short: { games: games.slice(0, 3) },
  };
  const source = { logs, expand: vi.fn() } as unknown as GameLogs;
  const rows = Object.entries(logs).map(([label, log], drill) => {
    const result = {
      request: {
        ...newRequest(),
        metric: "pts",
        calculation: total ? "total" : "average",
      },
      differences: { pts: -2, primary: 32 },
      rows: [
        {
          value: total ? (drill ? 19 : 51) : undefined,
          line: { pts: drill ? 19 / 3 : 10.2 },
          sample: { performances: log.games.length },
        },
      ],
    } as unknown as GameResult;
    return { label, drill, result, row: result.rows[0] };
  });
  render(
    <Chart
      rows={oneSide ? rows.slice(0, 1) : rows}
      source={source}
      reveal={vi.fn()}
      refresh={vi.fn()}
    />,
  );
}

it("defaults to the requested total and distinguishes it from scoring per game", () => {
  chart(false, true);
  const field = screen.getByLabelText("Chart measure");
  expect(field).toHaveDisplayValue("Total PTS");
  expect(screen.getByText("51")).toBeVisible();
  expect(screen.getByText("19")).toBeVisible();
  expect(screen.getByText("32.00 Total PTS")).toBeVisible();
  fireEvent.change(field, { target: { value: "pts" } });
  expect(field).toHaveDisplayValue("PPG");
  expect(screen.getByText("10.2")).toBeVisible();
  expect(screen.getByText("6.3")).toBeVisible();
});

it("does not describe a comparison when only one sample is in view", () => {
  chart(true);
  expect(screen.getByText("Summary")).toBeVisible();
  expect(screen.queryByText(/higher/)).toBeNull();
  fireEvent.click(screen.getByText("Trend"));
  expect(screen.getByText("5 games")).toBeVisible();
  const picker = screen.getByLabelText("Inspect game");
  fireEvent.change(picker, { target: { value: "0" } });
  expect(
    screen.getByText("2025-11-01 · 0.0 PTS", { selector: "p" }),
  ).toBeVisible();
  expect(
    screen.getByRole("button", { name: "2025-11-01 pts 0" }),
  ).toHaveAttribute("aria-pressed", "true");
  fireEvent.change(picker, { target: { value: "" } });
  expect(screen.queryByRole("table")).toBeNull();
});

it("keeps individual observations visible for a short sample and restores eligible windows", () => {
  chart();
  fireEvent.click(screen.getByText("Trend"));
  fireEvent.click(screen.getByLabelText("Rolling five qualifying games"));
  fireEvent.click(screen.getByRole("button", { name: "2025-11-05 pts 10.2" }));
  expect(screen.getByLabelText("Window ending")).toHaveValue("4");
  expect(screen.getByText("2025-11-01 to 2025-11-05 · 10.2 PTS")).toBeVisible();
  const sample = screen.getByLabelText("Sample");
  fireEvent.change(sample, { target: { value: "1" } });
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.getByText("3 games")).toBeVisible();
  expect(
    screen.getByRole("button", { name: "2025-11-01 pts 0" }),
  ).toBeEnabled();
  expect(screen.getByText(/Showing individual games/)).toBeVisible();
  fireEvent.change(sample, { target: { value: "0" } });
  expect(screen.getByLabelText("Rolling five qualifying games")).toBeChecked();
  expect(screen.getByText("5 games · 1 complete window")).toBeVisible();
});

it("labels a selected distribution bin with its full range and contributing records", () => {
  chart();
  fireEvent.click(screen.getByText("Distribution"));
  fireEvent.click(
    screen.getByRole("button", { name: "10 to under 15 · 2 games" }),
  );
  expect(screen.getByText("10 to under 15 PTS · 2 games")).toBeVisible();
  expect(
    Array.from(
      screen.getByRole("table").querySelectorAll("tr[data-game]"),
      (row) => row.getAttribute("data-game"),
    ),
  ).toEqual(["4", "2"]);
  expect(
    screen.getByRole("button", { name: "15 to under 20 · 1 game" }),
  ).toBeVisible();
});
