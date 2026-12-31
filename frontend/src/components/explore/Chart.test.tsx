import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { Game, GameResult } from "../../api/search";
import { newRequest } from "../../lib/search";
import type { GameLogs } from "./useGameLogs";
import Chart from "./Chart";
import { Histogram } from "./ChartViews";

function chart(oneSide = false, total = false, readonly = false) {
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
          player_name: label,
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
      reveal={readonly ? undefined : vi.fn()}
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
  expect(screen.getByText("32 Total PTS")).toBeVisible();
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
    screen.getByText("2025-11-01 · 0 PTS", { selector: "p" }),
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

it("keeps appearances with each player without attributing a sum to one of them", () => {
  chart(false, false, true);
  expect(screen.getByRole("heading")).toHaveTextContent("Player comparison");
  expect(screen.queryByText(/8 games|Choose a bar/)).toBeNull();
  expect(screen.getByText("5 games")).toBeVisible();
  expect(screen.getByText("3 games")).toBeVisible();
});

it.each(["fg_pct", "fg3_pct", "ft_pct"])(
  "includes a perfect %s game at the upper endpoint",
  (metric) => {
    const pick = vi.fn();
    const games = ["below", "at", "perfect", "missing"].map(
      (game_id) => ({ game_id }) as Game,
    );
    render(
      <Histogram
        games={games}
        metric={metric}
        series={[0.899, 0.9, 1, null]}
        pick={pick}
      />,
    );
    const top = screen.getByRole("button", { name: "90% to 100% · 2 games" });
    expect(top).toHaveTextContent("90%–100%");
    expect(screen.queryByText(/110%/)).toBeNull();
    fireEvent.click(top);
    expect(pick).toHaveBeenCalledWith(
      expect.objectContaining({ games: games.slice(1, 3) }),
    );
  },
);

it("keeps percentages above a hundred in an unbounded efficiency measure", () => {
  const games = ["one", "two"].map((game_id) => ({ game_id }) as Game);
  render(
    <Histogram
      games={games}
      metric="efg_pct"
      series={[1, 1.5]}
      pick={vi.fn()}
    />,
  );
  expect(
    screen.getByRole("button", { name: "150% to under 160% · 1 game" }),
  ).toBeVisible();
});

it("names both opponents after choosing a single head-to-head trend", () => {
  const result = {
    request: {
      ...newRequest(),
      player_ids: [1, 2],
      rank: null,
      steps: [
        {
          op: "or",
          conditions: [
            { side: "opponent", player_id: 1 },
            { side: "opponent", player_id: 2 },
          ],
        },
      ],
    },
    rows: ["Left Wing", "Right Wing"].map((player_name, i) => ({
      player_name,
      player_id: i + 1,
      line: { pts: 12 + i },
      sample: { performances: 1 },
    })),
  } as unknown as GameResult;
  const rows = result.rows.map((row, drill) => ({
    label: row.player_name!,
    drill,
    result,
    row,
  }));
  const logs = Object.fromEntries(
    rows.map(({ label }) => [
      label,
      { games: [{ game_id: "match", game_date: "2025-11-08", pts: 12 }] },
    ]),
  );
  const { container } = render(
    <Chart
      rows={rows}
      source={{ logs, expand: vi.fn() } as unknown as GameLogs}
      refresh={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByText("Trend"));
  const context = container.querySelector(".chart > small");
  expect(context).toHaveTextContent(/Left Wing.*Right Wing/);
  expect(context).toHaveTextContent(/head to head/i);
});

it("keeps the selected date and a full shooting value legible and separates zero attempts from unknowns", () => {
  const games = [
    { ft_pct: 1, fta: 4, ftm: 4 },
    { ft_pct: null, fta: 0, ftm: 0 },
    { ft_pct: null },
  ].map((stats, i) => ({
    game_id: String(i),
    game_date: "2025-11-0" + (i + 1),
    stats,
  }));
  const result = {
    request: {
      ...newRequest(),
      metric: "ft_pct",
      calculation: "rate",
      rank: null,
    },
    rows: [{ line: { ft_pct: 1 }, value: 1, sample: { performances: 3 } }],
  } as unknown as GameResult;
  const { container } = render(
    <Chart
      rows={[{ result, row: result.rows[0], drill: 0, label: "Shooter" }]}
      source={
        { logs: { Shooter: { games } }, expand: vi.fn() } as unknown as GameLogs
      }
      refresh={vi.fn()}
    />,
  );
  expect(container).toHaveTextContent(
    /3 games.*1 game with no attempts.*1 game without a recorded value/,
  );
  const picker = screen.getByLabelText("Inspect game");
  fireEvent.change(picker, { target: { value: "0" } });
  expect(picker).toHaveDisplayValue("2025-11-01");
  expect(container.querySelector(".pointPicker strong")).toHaveTextContent(
    "100.0% FT%",
  );
  expect(
    screen.getByRole("button", { name: "2025-11-01 ft_pct 100.0%" }),
  ).toHaveAttribute("aria-pressed", "true");
  fireEvent.change(picker, { target: { value: "" } });
  expect(container.querySelector(".pointPicker strong")).toBeNull();
  expect(picker).toHaveDisplayValue("Choose a date");
});
