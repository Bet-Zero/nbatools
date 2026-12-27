import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import useGameLogs from "./useGameLogs";
import { GameLog } from "./Games";
import { newRequest } from "../../lib/search";
import type { Game, GameResult } from "../../api/search";

it("orders the full sample before paging and returns to its first page when the venue changes", () => {
  const games = Array.from({ length: 70 }, (_, i) => ({
    game_id: String(i),
    game_date: "2025-10-20",
    venue: i % 2 ? "home" : "away",
    wl: "W",
    team_abbr: "PHI",
    opponent_team_abbr: "TOR",
    pts: i,
    stats: { margin: 70 - i, team_pts: 120, opp_pts: 50 + i },
  })) as unknown as Game[];
  const result = { request: newRequest() } as GameResult;
  render(
    <GameLog games={games} result={result} metric="pts" hide={() => {}} />,
  );
  const opened = () => screen.getAllByRole("button", { name: /Open game/ });
  const click = (name: string) =>
    fireEvent.click(screen.getByRole("button", { name }));
  expect(opened()).toHaveLength(5);
  click("PTS");
  click("Show all 70 games");
  expect(opened()).toHaveLength(50);
  expect(opened()[0]).toHaveAccessibleName("Open game 69 2025-10-20");
  click("Next games");
  expect(screen.getByText("51–70 of 70 games")).toBeVisible();
  expect(opened()[0]).toHaveAccessibleName("Open game 19 2025-10-20");
  click("Result");
  expect(opened()[0]).toHaveAccessibleName("Open game 0 2025-10-20");
  click("Next games");
  fireEvent.change(screen.getByLabelText("Filter log by venue"), {
    target: { value: "home" },
  });
  expect(opened()).toHaveLength(35);
  expect(opened()[0]).toHaveAccessibleName("Open game 1 2025-10-20");
  click("Show fewer");
  expect(opened()).toHaveLength(5);
});

it("keeps an available prefix readable without presenting it as the sorted sample", async () => {
  const games = Array.from({ length: 50 }, (_, i) => ({
    game_id: String(i),
    game_date: "2025-12-01",
    pts: i,
    venue: "home",
    wl: "W",
    team_abbr: "PHI",
    opponent_team_abbr: "TOR",
  })) as unknown as Game[];
  const result = { request: newRequest() } as GameResult;
  const requests: boolean[] = [];
  const rendered = render(
    <GameLog
      result={result}
      games={games}
      metric="pts"
      hide={() => {}}
      continuation={{
        loading: false,
        total: 176,
        load: async (complete = false) => {
          requests.push(complete);
          return false;
        },
      }}
    />,
  );
  expect(screen.getByText("5 of 176 games")).toBeVisible();
  fireEvent.click(screen.getByText("Show all 176 games"));
  expect(requests).toHaveLength(0);
  expect(screen.getByText("1–50 of 176 games")).toBeVisible();
  fireEvent.click(screen.getByText("Next games"));
  expect(requests).toEqual([false]);
  fireEvent.click(screen.getByText("PTS"));
  fireEvent.change(screen.getByLabelText("Filter log by venue"), {
    target: { value: "home" },
  });
  expect(requests).toEqual([false, true, true]);
  expect(rendered.container.querySelector("th.featured")).toHaveAttribute(
    "aria-sort",
    "none",
  );
  expect(screen.getByText("1–50 of 176 games")).toBeVisible();
});

it("returns to the same ordered page when another view of the log changes its sort", () => {
  const games = Array.from({ length: 61 }, (_, i) => ({
    game_id: String(i),
    game_date: "2025-10-20",
    pts: i,
    wl: "W",
    team_abbr: "ATL",
    opponent_team_abbr: "TOR",
    venue: "away",
  })) as unknown as Game[];
  const result = { request: newRequest() } as GameResult;
  function Views({ both }: { both: boolean }) {
    const source = useGameLogs(result);
    const log = (
      <GameLog
        result={result}
        games={games}
        metric="pts"
        view={source.logs.row?.view}
        onView={(v) => source.view("row", v)}
      />
    );
    return (
      <>
        <div>{log}</div>
        {both && <aside>{log}</aside>}
      </>
    );
  }
  const ui = render(<Views both={false} />);
  fireEvent.click(screen.getByText("Show all 61 games"));
  fireEvent.click(screen.getByText("Next games"));
  ui.rerender(<Views both />);
  expect(screen.getAllByText("51–61 of 61 games")).toHaveLength(2);
  fireEvent.click(screen.getAllByText("PTS")[1]);
  ui.rerender(<Views both={false} />);
  expect(screen.getByText("1–50 of 61 games")).toBeVisible();
  expect(ui.container.querySelector("tr[data-game]")).toHaveAttribute(
    "data-game",
    "60",
  );
});
