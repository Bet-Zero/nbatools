import { fireEvent, render, screen, within } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import { newRequest } from "../../lib/search";
import type { Game, GameResult, ResultRow } from "../../api/search";
import type { SampleRow } from "./logs";
import { club, findRow } from "./leader";
import { PlayerBars, PlayerStats, PlayerComparison } from "./PlayerViews";
import { requestedColumns } from "./boardColumns";

const result = {
  request: {
    ...newRequest(),
    metric: "pts",
    calculation: "average",
    steps: [{ wl: "W" }],
  },
  rows: [],
} as unknown as GameResult;
const cols = requestedColumns(result);
const games = [12, 33, 20, 27].map((pts, i) => ({
  game_date: "2025-11-0" + (4 - i),
  game_id: String(i),
  pts,
  venue: i % 2 ? "home" : "away",
})) as Game[];
const row = {
  player_id: 1,
  player_name: "Luka Dončić",
  team_abbrs: ["DAL", "LAL"],
  line: { pts: 23, fg_pct: 0.483 },
  value: 23,
  sample: { performances: 4 },
} as unknown as ResultRow;
const item: SampleRow = { drill: 0, row, label: row.player_name!, result };
it("finds a full player name or team across stints, without assigning a misleading single team", () => {
  expect(findRow([item], "doncic")).toBe(0);
  expect(findRow([item], "DAL")).toBe(0);
  expect(findRow([item], "PHI")).toBe(-1);
  expect(club(row)).toBeUndefined();
});
it("uses chronological bars and inclusive cutoffs and keeps filters explicit", () => {
  const limit = vi.fn();
  const { container } = render(
    <PlayerBars
      games={games}
      metric="pts"
      count={3}
      threshold={20}
      full
      result={result}
      limit={limit}
      edit={vi.fn()}
    />,
  );
  expect(
    screen.getByRole("img", { name: /Points in each win. 3 of 4/ }),
  ).toBeVisible();
  expect(
    Array.from(container.querySelectorAll(".profileBars i"), (b) =>
      b.getAttribute("data-pass"),
    ),
  ).toEqual(["true", "true", "true", "false"]);
  fireEvent.click(screen.getByText("25+"));
  expect(limit).toHaveBeenCalledWith(25);
  expect(games[0].pts).toBe(12);
});
it("breaks down verified game averages by venue only for a complete population", () => {
  const { rerender } = render(
    <PlayerStats item={item} cols={cols} games={games} metric="pts" />,
  );
  expect(screen.getByText("30.0 PPG")).toBeVisible();
  expect(screen.getByText("16.0 PPG")).toBeVisible();
  expect(screen.getByText("48.3%")).toBeVisible();
  rerender(
    <PlayerStats item={item} cols={cols} games={games.slice(1)} metric="pts" />,
  );
  expect(screen.queryByText("By location")).toBeNull();
});
it("keeps each player's sample and values separate in the focused comparison", () => {
  const other = {
    ...row,
    player_id: 2,
    player_name: "Kyrie Irving",
    team_abbrs: ["DAL"],
    sample: { ...row.sample, performances: 2 },
    value: 17,
  };
  render(<PlayerComparison item={item} other={other} cols={cols} />);
  const cells = (measure: string) =>
    within(screen.getByRole("rowheader", { name: measure }).parentElement!)
      .getAllByRole("cell")
      .map((c) => c.textContent);
  expect(cells("GP")).toEqual(["4", "2"]);
  expect(cells("PPG")).toEqual(["23.0", "17.0"]);
});
