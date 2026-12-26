import { render, fireEvent, screen } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import type { Game, GameResult } from "../api/search";
import Research from "../components/explore/Research";
import { GameHeadline } from "../components/results/patterns/GameAnswer";
import { newRequest, shownLog } from "./search";
import { orderedGroups, groupNames, groupPage } from "./groupDisplay";

const sample = {
  players: 1,
  performances: 3,
  total: 50,
  average: 50 / 3,
  start_date: "2025-11-01",
  end_date: "2025-12-30",
};

it("orders the complete log by the final, not a quarter margin, and keeps matching game IDs", () => {
  const games = [-10, 8, 2].map(
    (final, i): Game => ({
      team_id: 1,
      opponent_team_id: 2,
      venue: "home",
      wl: final > 0 ? "W" : "L",
      reb: 2,
      ast: 3,
      game_id: "002250000" + i,
      game_date: "2025-11-0" + (i + 1),
      team_abbr: "PHI",
      opponent_team_abbr: "ATL",
      pts: 12,
      stats: {
        period: "Q4",
        margin: -final,
        final_team_pts: 100 + final,
        final_opp_pts: 100,
      },
    }),
  );
  const data: GameResult = {
    ...fixture,
    drill: 2,
    rows: [
      {
        ...fixture.rows[0],
        sample,
        game_ids: games.map((g) => g.game_id),
        value: games,
      },
    ],
  };
  const sorted = orderedGroups(data, {
    column: "wl",
    label: "Final",
    ascending: false,
  }) as GameResult;
  expect(groupNames(sorted)[0]).toContain("2025-11-02 PHI ATL");
  const last = groupPage(sorted, 2, 2) as GameResult;
  expect(last.rows[0].game_ids).toEqual(["0022500000"]);
  expect(shownLog(last)?.games).toEqual([games[0]]);
  expect(last.has_more).toBe(false);
  expect(data.rows[0].game_ids).toEqual(games.map((g) => g.game_id));
});
const fixture: GameResult = {
  request: { ...newRequest(), rank: "desc", season: "2025-26", steps: [] },
  rows: ["First", "Émile", "Third", "Fourth"].map((player_name, i) => ({
    player_id: i + 10,
    player_name,
    rank: i + 1,
    tied: 1,
    game_ids: [],
    venue: null,
    sample: { ...sample, performances: [3, 6, 6, 8][i] },
    value: 21 - i / 2,
    ...(i === 3
      ? {
          evidence: {
            sample_complete: false,
            uncertain_measures: ["avg_pts"],
            eligibility_complete: true,
            membership_complete: true,
            position_complete: false,
            ties_complete: false,
            verified_rank: 4,
            verified_tied: 1,
            rank_range: [2, 4] as [number, number],
            value_ranges: { avg_pts: [16, 22] as [number, number] },
          },
        }
      : {}),
  })),
  group_count: 4,
  unit: "PPG",
  cutoff: "2026-04-12",
  generation: "test",
  has_more: false,
  matched: { ...sample, performances: 25 },
  qualified: { ...sample, performances: 23 },
  offset: 0,
  page_size: 4,
  drill: null,
  notes: [],
  complete: false,
};

it("shows separate first places and ties rather than choosing a single overall leader", () => {
  const result: GameResult = {
    ...fixture,
    complete: true,
    request: {
      ...fixture.request,
      group_by: ["player", "team"],
      analysis: {
        version: "1",
        measures: ["avg_pts"],
        minimums: [],
        having: [],
        rank_by: "avg_pts",
        within: ["team"],
        top: 1,
      },
    },
    group_count: 3,
    rows: fixture.rows.slice(0, 3).map((row, i) => ({
      ...row,
      rank: 1,
      tied: i < 2 ? 2 : 1,
      label: row.player_name + (i < 2 ? " · PHI" : " · BOS"),
      values: { avg_pts: i < 2 ? 21 : 19.01 },
    })),
  };
  const { container } = render(<GameHeadline result={result} />);
  const peers = container.querySelector(".peerLeaders")!;
  expect(peers).toHaveTextContent("Highest points per game by team");
  expect(peers).toHaveTextContent("First · PHI · Tied");
  expect(peers).toHaveTextContent("Émile · PHI · Tied");
  expect(peers).toHaveTextContent("Third · BOS");
  expect(peers).toHaveTextContent("19.0");
  expect(peers).not.toHaveTextContent("Fourth");
});

it("orders only complete selections, keeping uncertain values last and breaking exact ties by original position", () => {
  const sort = { column: "performances", label: "GP", ascending: false };
  const partial = {
    ...fixture,
    rows: fixture.rows.slice(0, 2),
    has_more: true,
  };
  expect(orderedGroups(partial, sort)).toBe(partial);
  const all = orderedGroups(fixture, sort) as GameResult;
  expect(all.rows.map((r) => r.drill_index)).toEqual([1, 2, 0, 3]);
  expect(groupPage(all, 2, 2).rows.map((r) => r.rank)).toEqual([1, 4]);
  expect(
    orderedGroups(fixture, {
      column: "value",
      label: "PPG",
      ascending: true,
    }).rows.map((r) => r.rank),
  ).toEqual([3, 2, 1, 4]);
  expect(fixture.rows.map((r) => r.rank)).toEqual([1, 2, 3, 4]);
});

it("retains the headline and original drill after changing order and locating a name", () => {
  const open = vi.fn(),
    page = vi.fn();
  render(
    <Research
      result={{ ...fixture }}
      wording="Scoring leaders"
      steps={[]}
      onOpen={open}
      onPage={page}
      ask={vi.fn()}
      apply={vi.fn()}
      edit={vi.fn()}
      save={vi.fn()}
      bookmarked={false}
      manage={null}
    />,
  );
  const click = (name: string) =>
    fireEvent.click(screen.getByRole("button", { name }));
  click("More options");
  click("Context");
  expect(screen.getByText(/23 qualifying of 25 matched/)).toBeVisible();
  click("More options");
  expect(screen.queryByLabelText("Find in results")).toBeNull();
  click("GP");
  expect(screen.getByText(/Sorted by GP/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("Find in results"), {
    target: { value: "emile" },
  });
  click("Find");
  expect(screen.getByText("Match 1 of 1 · Row 1 of 4")).toBeVisible();
  click("View games for Émile");
  expect(open).toHaveBeenCalledWith(
    expect.objectContaining({ drill: 1, generation: fixture.generation }),
  );
  click("Restore order");
  expect(screen.getByText("Match 1 of 1 · Row 2 of 4")).toBeVisible();
  fireEvent.change(screen.getByLabelText("Find in results"), {
    target: { value: "" },
  });
  expect(screen.queryByText(/Match 1 of 1/)).toBeNull();
  expect(screen.queryByLabelText("Find in results")).toBeNull();
  expect(page).not.toHaveBeenCalled();
});

const controlled: GameResult = {
  ...fixture,
  complete: true,
  request: { ...fixture.request, rank: null, player_ids: [10] },
  rows: [{ ...fixture.rows[0], rank: null, tied: null }],
  group_count: 1,
};
it("orders reported months without inventing missing periods or changing drill identities", () => {
  const calendar: GameResult = {
    ...controlled,
    group_count: 2,
    request: { ...controlled.request, group_by: ["player", "month"] },
    rows: ["2026-01", "2025-11"].map((month, i) => ({
      ...controlled.rows[0],
      label: "First · " + month,
      group: { player: 10, month },
      value: i ? 24 : 16,
    })),
  };
  const display = orderedGroups(calendar) as GameResult;
  expect(display.rows.map((r) => r.drill_index)).toEqual([1, 0]);
  expect(groupNames(display)[0]).toContain("Nov 2025");
  expect(orderedGroups({ ...calendar, has_more: true }).rows[0]).toBe(
    calendar.rows[0],
  );
  const { container, rerender } = render(<GameHeadline result={calendar} />);
  expect(container).toHaveTextContent(
    /PPG by month.*Nov 2025 24.0.*Jan 2026 16.0.*Gaps between reported months/,
  );
  expect(container).not.toHaveTextContent(/Dec 2025|2 groups/);
  rerender(<GameHeadline result={{ ...calendar, complete: false }} />);
  expect(container).toHaveTextContent("Partial coverage");
  expect(container).not.toHaveTextContent("Gaps between");
});

it("keeps the count unit, streak length and actual dates separate from activity claims", () => {
  const count: GameResult = {
    ...controlled,
    unit: "games",
    request: {
      ...controlled.request,
      calculation: "count",
      steps: [{ stat: "ast", min_value: 7 }],
    },
    rows: [{ ...controlled.rows[0], value: 3 }],
  };
  const { container, rerender } = render(<GameHeadline result={count} />);
  expect(container).toHaveTextContent("3 games");
  expect(container).not.toHaveTextContent(/streak/i);
  const streak: GameResult = {
    ...count,
    request: { ...count.request, sequence: "longest" },
  };
  rerender(<GameHeadline result={streak} />);
  expect(container).toHaveTextContent(
    /Longest streak.*3 games.*2025-11-01 to 2025-12-30.*Assists ≥ 7/,
  );
  expect(container).not.toHaveTextContent(/current|active/i);
  rerender(
    <GameHeadline
      result={{
        ...streak,
        request: { ...streak.request, sequence: "current" },
      }}
    />,
  );
  expect(container).toHaveTextContent("Current streak");
});

it("keeps the best game's opponent and date with the performance and all ties tied", () => {
  const result: GameResult = {
    ...controlled,
    unit: "PTS",
    group_count: 2,
    request: {
      ...controlled.request,
      calculation: "total",
      group_by: ["player", "game"],
      rank: "desc",
      limit: 1,
      include_ties: true,
    },
    identities: {
      players: [],
      teams: [{ id: 2, name: "Atlanta Hawks", abbr: "ATL" }],
    },
    rows: ["2025-11-01", "2025-11-05"].map((date, i) => ({
      ...controlled.rows[0],
      rank: 1,
      tied: 2,
      value: 42,
      sample: { ...sample, start_date: date, end_date: date, performances: 1 },
      group: {
        game: "002250000" + i,
        player: 10,
        ...(i ? {} : { opponent: 2 }),
      },
    })),
  };
  const { container, rerender } = render(<GameHeadline result={result} />);
  expect(container).toHaveTextContent(
    /Highest single game · 2 tied.*42 PTS.*2025-11-01 vs ATL.*2025-11-05/,
  );
  expect(container.textContent?.match(/vs ATL/g)).toHaveLength(1);
  rerender(
    <GameHeadline
      result={{ ...result, complete: false, rank_complete: false }}
    />,
  );
  expect(container).not.toHaveTextContent(/Highest single game|tied for first/);
});
