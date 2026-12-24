import { render, fireEvent, screen } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import type { GameResult } from "../api/search";
import Research from "../components/explore/Research";
import { newRequest } from "./search";
import { orderedGroups, groupPage } from "./groupDisplay";

const sample = {
  players: 1,
  performances: 3,
  total: 50,
  average: 50 / 3,
  start_date: "2025-11-01",
  end_date: "2025-12-30",
};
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
  expect(page).not.toHaveBeenCalled();
});
