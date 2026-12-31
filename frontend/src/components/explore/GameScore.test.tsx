import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { GameBox } from "../../api/client";
import type { Game, GameResult } from "../../api/search";
import { newRequest } from "../../lib/search";
import { BoxRoster } from "./BoxRoster";
import GameScore, { GameList } from "./GameScore";

const game: Game = {
  game_id: "0022500001",
  game_date: "2025-10-22",
  team_id: 1,
  opponent_team_id: 2,
  team_abbr: "AAA",
  opponent_team_abbr: "BBB",
  player_name: "Devon Brown",
  player_id: 37,
  venue: "home",
  wl: "W",
  pts: 7,
  reb: 3,
  ast: 2,
  stats: { team_pts: 25, opp_pts: 28, period: "Q4", period_result: "L" },
};
const result = {
  request: { ...newRequest(), period: "Q4", metric: "ast" },
} as GameResult;
type Side = GameBox["teams"][number];
const home: Side = {
  id: 1,
  abbr: "AAA",
  venue: "home",
  periods: { Q1: 30, Q2: 28, Q3: 29, Q4: 25, OT: 15 },
  stats: { pts: 127 },
  players: [],
};
const away: Side = {
  id: 2,
  abbr: "BBB",
  venue: "away",
  periods: { Q1: 31, Q2: 27, Q3: 26, Q4: 28, OT: 12 },
  stats: { pts: 124 },
  players: [],
};
it("keeps the period result separate from the final and exposes aggregate overtime only once", () => {
  const { rerender } = render(
    <GameScore g={game} teams={[]} result={result} />,
  );
  const heading = screen.getByRole("heading");
  expect(heading).not.toHaveTextContent("25");
  expect(screen.getByText("Why it counted").parentElement).toHaveTextContent(
    "Devon Brown · 2 AST",
  );
  rerender(<GameScore g={game} teams={[home, away]} result={result} />);
  expect(heading).toHaveTextContent("127 – 124");
  const scores = screen.getByRole("table");
  expect(within(scores).getAllByText("OT total")).toHaveLength(1);
  const lines = within(scores).getAllByRole("row");
  expect(
    within(lines[1])
      .getAllByRole("cell")
      .map((x) => x.textContent),
  ).toEqual(["30", "28", "29", "25", "15", "127"]);
  expect(
    within(lines[2])
      .getAllByRole("cell")
      .map((x) => x.textContent),
  ).toEqual(["31", "27", "26", "28", "12", "124"]);
});
it("keeps a bounded current-order picker and only opens a game when selected", () => {
  const games = Array.from({ length: 300 }, (_, i) => ({
    ...game,
    game_id: String(i),
    ast: i,
  }));
  const choose = vi.fn();
  render(
    <GameList games={games} index={100} result={result} choose={choose} />,
  );
  const buttons = within(screen.getByRole("toolbar")).getAllByRole("button");
  expect(buttons).toHaveLength(50);
  const current = buttons.findIndex(
    (b) => b.getAttribute("aria-current") === "true",
  );
  expect(buttons[current]).toHaveTextContent("100 AST");
  fireEvent.keyDown(buttons[current], { key: "ArrowUp" });
  expect(buttons[current - 1]).toHaveFocus();
  expect(choose).not.toHaveBeenCalled();
  fireEvent.click(buttons[current - 1]);
  expect(choose).toHaveBeenCalledWith(99);
});
it("groups only explicit starter and bench roles and preserves unverified credits", () => {
  const t: Side = {
    ...home,
    players: [
      {
        id: 1,
        name: "One",
        participation: "played",
        role: "starter",
        stats: { pts: 0 },
      },
      {
        id: 2,
        name: "Two",
        participation: "played",
        role: "bench",
        stats: { pts: 5 },
      },
      { id: 3, name: "Three", participation: "unknown", stats: {} },
      {
        id: 4,
        name: "Four",
        participation: "did_not_play",
        listing: "inactive",
        stats: {},
      },
    ],
  };
  render(<BoxRoster t={t} tab="Traditional" g={game} />);
  expect(screen.getByRole("rowgroup", { name: "Starters" })).toHaveTextContent(
    "One—0",
  );
  expect(screen.getByRole("rowgroup", { name: "Bench" })).toHaveTextContent(
    "Two",
  );
  expect(screen.getByRole("rowgroup", { name: "Bench" })).not.toHaveTextContent(
    "Three",
  );
  expect(screen.getByRole("rowgroup", { name: "Players" })).toHaveTextContent(
    "Participation unverified",
  );
  expect(screen.getByText("Inactive").parentElement).toHaveTextContent("Four");
});

it("remembers the columns for each team and box category separately", () => {
  const a = { ...home },
    b = { ...away };
  const view = (side: Side, tab: "Traditional" | "Shooting" | "More") => (
    <BoxRoster t={side} tab={tab} g={game} />
  );
  const { container, rerender } = render(view(a, "Traditional"));
  const pane = () => container.querySelector<HTMLElement>(".pan")!;
  const move = (left: number) => {
    pane().scrollLeft = left;
    fireEvent.scroll(pane());
  };
  move(225);
  rerender(view(a, "Shooting"));
  expect(pane().scrollLeft).toBe(0);
  move(300);
  rerender(view(a, "More"));
  expect(pane().scrollLeft).toBe(0);
  rerender(view(a, "Traditional"));
  expect(pane().scrollLeft).toBe(225);
  rerender(view(b, "Traditional"));
  expect(pane().scrollLeft).toBe(0);
  rerender(view(a, "Shooting"));
  expect(pane().scrollLeft).toBe(300);
});
