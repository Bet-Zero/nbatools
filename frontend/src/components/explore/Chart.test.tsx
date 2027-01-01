import Research from "./Research";
import { answer as summary, games as boxes } from "../../test/singleFixture";
import AnswerChart from "./AnswerChart";
import { answerFor } from "./answer";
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
  const complete: GameResult = {
    ...rows[0].result,
    request: { ...rows[0].result.request, rank: null, player_ids: [10, 20] },
    group_count: 2,
    offset: 0,
    complete: true,
    generation: "one",
    notes: [],
    rows: rows.map(({ row }, i) => ({ ...row, player_id: 10 + i * 10 })),
    comparison: {
      first: 10,
      second: 20,
      differences: { primary: 32 },
      relative: {},
    },
  };
  rows.forEach((sample, i) => {
    sample.row = complete.rows[i];
    sample.result = complete;
  });
  render(
    <Chart
      answer={answerFor(complete)}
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
    screen.getByText("Nov 1, 2025 · 0 PTS", { selector: "p" }),
  ).toBeVisible();
  expect(
    screen.getByRole("button", { name: "Nov 1, 2025 · 0 PTS" }),
  ).toHaveAttribute("aria-pressed", "true");
  fireEvent.change(picker, { target: { value: "" } });
  expect(screen.queryByRole("table")).toBeNull();
});

it("keeps individual observations visible for a short sample and restores eligible windows", () => {
  chart();
  fireEvent.click(screen.getByText("Trend"));
  fireEvent.click(screen.getByLabelText("Rolling five qualifying games"));
  fireEvent.click(
    screen.getByRole("button", { name: "Nov 5, 2025 · 10.2 PTS" }),
  );
  expect(screen.getByLabelText("Window ending")).toHaveValue("4");
  expect(screen.getByText("Nov 1 – Nov 5, 2025 · 10.2 PTS")).toBeVisible();
  const sample = screen.getByLabelText("Sample");
  fireEvent.change(sample, { target: { value: "1" } });
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.getByText("3 games")).toBeVisible();
  expect(
    screen.getByRole("button", { name: "Nov 1, 2025 · 0 PTS" }),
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
    notes: [],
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
      answer={answerFor(result)}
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
    notes: [],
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
      answer={answerFor(result)}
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
  expect(picker).toHaveDisplayValue("Nov 1, 2025");
  expect(container.querySelector(".pointPicker strong")).toHaveTextContent(
    "100.0% FT%",
  );
  expect(
    screen.getByRole("button", { name: "Nov 1, 2025 · 100.0% FT%" }),
  ).toHaveAttribute("aria-pressed", "true");
  fireEvent.change(picker, { target: { value: "" } });
  expect(container.querySelector(".pointPicker strong")).toBeNull();
  expect(picker).toHaveDisplayValue("Choose a date");
});

function missingCredit(team: boolean, pair = false) {
  const r = summary("games");
  const q = r.request;
  q.metric = team ? "net_rating" : "series_game";
  const clubs = [1610612743, 1610612752].slice(0, pair ? 2 : 1);
  if (team) {
    q.subject = "team";
    q.group_by = "team";
    delete q.player_ids;
    q.team_ids = clubs;
  }
  r.group_count = clubs.length;
  r.rows = clubs.map((id, i) => {
    const code = i ? "NYK" : "DEN";
    const row = {
      ...r.rows[0],
      sample: { ...r.rows[0].sample, average: null, total: null },
      answer_value: null,
    };
    if (team) {
      Object.assign(row, {
        group: { team: id },
        team_name: code,
        team_id: id,
        team_abbrs: [code],
        player_id: null,
        player_name: null,
      });
      row.value = boxes.map((g) => ({
        ...g,
        team_id: id,
        team_abbr: code,
        player_id: null,
        player_name: null,
      }));
    }
    return row;
  });
  return r;
}

it.each([true, false])(
  "retains a missing requested measure on the chart before optional box credits (team %s)",
  (team) => {
    const r = missingCredit(team);
    const source = { logs: {}, collect: vi.fn() } as unknown as GameLogs;
    const view = render(
      <Chart
        source={source}
        rows={[{ label: "West", row: r.rows[0], drill: 0, result: r }]}
        answer={answerFor(r)}
        refresh={vi.fn()}
      />,
    );
    const select = view.getByLabelText("Chart measure");
    expect(select).toHaveValue(r.request.metric);
    expect(view.getByText("Summary")).toHaveAttribute("aria-pressed", "true");
    expect(view.container).toHaveTextContent(/Unavailable/i);
    expect(view.container).not.toHaveTextContent(/23\.0|0\.0|no attempts/i);
    expect(source.collect).not.toHaveBeenCalled();
    fireEvent.change(select, { target: { value: "pts" } });
    expect(view.container).toHaveTextContent("23.0");
  },
);

it("keeps both named teams and the missing credit visible when neither supplies a comparison bar", () => {
  const r = missingCredit(true, true);
  const a = answerFor(r);
  expect(a.layout).toBe("subjects");
  const view = render(<AnswerChart answer={a} />).container;
  expect(view).toHaveTextContent(/Net rating/i);
  expect(view).toHaveTextContent(/DEN.*Unavailable.*NYK.*Unavailable/i);
  expect(view.querySelector(".chartTicks")).toBeNull();
  const { container } = render(
    <Research
      result={r}
      wording=""
      steps={[]}
      onOpen={vi.fn()}
      onPage={vi.fn()}
      ask={vi.fn()}
      apply={vi.fn()}
      edit={vi.fn()}
      save={vi.fn()}
      bookmarked={false}
      manage={null}
    />,
  );
  const rows = container.querySelectorAll("tbody tr");
  expect(rows).toHaveLength(2);
  for (const row of rows)
    expect(row.lastChild).toHaveTextContent(/Unavailable/);
});
