import { it, expect, vi } from "vitest";
import {
  countData,
  exportSelection,
  extend,
  isComplete,
  displayPage,
  localStudyPage,
} from "./collection";
import type { GameResult } from "../api/search";
import type { StudyResult } from "../api/study";
import { runSearch } from "../api/client";
vi.mock("../api/client", () => ({ runSearch: vi.fn() }));
const next = vi.mocked(runSearch);
const signal = new AbortController().signal;
const a = {
  generation: "same",
  request: { season: "2002-03" },
  cutoff: "2003-04-01",
  has_more: true,
  group_count: 3,
  offset: 0,
  drill: null,
  rows: [{ rank: 1 }, { rank: 2 }],
} as GameResult;
const b = { ...a, offset: 2, has_more: false, rows: [{ ...a.rows[1] }] };
it("joins a paired drill only when each game and side matches its locator", async () => {
  function batch(id: string, offset: number, team = 3, locator = id) {
    return {
      ...a,
      offset,
      drill: 0,
      has_more: !offset,
      request: { ...a.request, matchup: { kind: "matrix" } },
      rows: [
        {
          team_id: 3,
          game_ids: [locator],
          sample: { performances: 2 },
          value: [{ game_id: id, team_id: team }],
        },
      ],
    } as GameResult;
  }
  const first = batch("a", 0);
  next.mockResolvedValueOnce(batch("b", 1));
  const result = await extend(first, signal);
  expect(result.rows[0]).toMatchObject({ game_ids: ["a", "b"] });
  for (const wrong of [
    batch("a", 1),
    batch("b", 1, 9),
    batch("b", 1, 3, "x"),
  ]) {
    next.mockResolvedValueOnce(wrong);
    await expect(extend(first, signal)).rejects.toMatchObject({
      code: "generation_changed",
    });
  }
});
it("retains the cutoff tie and never treats a prefix as the selected population", async () => {
  next.mockResolvedValueOnce(b);
  expect(isComplete(a)).toBe(false);
  const result = await extend(a, signal);
  expect(result.rows.map((r) => r.rank)).toEqual([1, 2, 2]);
  expect(isComplete(result)).toBe(true);
  expect(isComplete(b)).toBe(false);
  expect(a.rows).toHaveLength(2);
});
it.each([
  { generation: "new" },
  { cutoff: "other" },
  { offset: 0 },
  { group_count: 4 },
  { rows: [] },
  { has_more: true },
  { request: { season: "2003-04" } },
])("refuses a mixed or incomplete continuation %o", async (change) => {
  next.mockResolvedValueOnce({ ...b, ...change } as GameResult);
  await expect(extend(a, signal)).rejects.toMatchObject({
    code: "generation_changed",
  });
});
it("uses evidence counts, retaining one history and multiple actions from one game", async () => {
  const study = {
    ...a,
    view: "history",
    request: { stages: [] },
    drill: 2,
    support: {
      count: 2,
      records: [{ action: { action_number: 6 } }],
      scope: "One possible history",
    },
  } as unknown as StudyResult;
  next.mockResolvedValueOnce({
    ...study,
    offset: 1,
    has_more: false,
    support: { ...study.support!, records: [{ action: { action_number: 7 } }] },
  } as StudyResult);
  const data = await extend(study, signal);
  expect(next).toHaveBeenLastCalledWith(
    expect.objectContaining({
      view: "history",
      offset: 1,
      drill: 2,
      page_size: 50,
      generation: "same",
    }),
    signal,
  );
  expect(
    "view" in data && data.support?.records.map((r) => r.action?.action_number),
  ).toEqual([6, 7]);
  expect("view" in data && data.support?.scope).toBe("One possible history");
});

it("composes the second 100-row display page without restarting the whole selection", async () => {
  const first = {
    ...a,
    offset: 100,
    page_size: 50,
    group_count: 212,
    rows: Array.from({ length: 50 }, (_, i) => ({
      ...a.rows[0],
      rank: 101 + i,
    })),
  };
  const end = {
    ...first,
    offset: 150,
    rows: first.rows.map((r) => ({ ...r, rank: r.rank! + 50 })),
  };
  next.mockClear();
  next.mockResolvedValueOnce(first).mockResolvedValueOnce(end);
  const assembled = await displayPage(
    {
      request: first.request,
      generation: first.generation,
      offset: 100,
      page_size: 100,
    },
    25,
    signal,
  );
  expect(assembled.page_size).toBe(100);
  expect(assembled.rows.map((x) => x.rank)).toEqual(
    Array.from({ length: 100 }, (_, i) => 101 + i),
  );
  expect(next.mock.calls.map(([input]) => input)).toEqual(
    [100, 150].map((offset) =>
      expect.objectContaining({ generation: "same", offset, page_size: 50 }),
    ),
  );
});
it("does not combine the second half of a display page from a new generation", async () => {
  const rows = Array(50).fill(a.rows[0]);
  next
    .mockResolvedValueOnce({ ...a, rows, group_count: 91 })
    .mockResolvedValueOnce({
      ...b,
      group_count: 91,
      offset: 50,
      rows: rows.slice(0, 41),
      generation: "changed",
    });
  await expect(
    displayPage({ query: "Leaders" }, 100, signal),
  ).rejects.toMatchObject({ code: "generation_changed" });
});

it("pages ranked groups without fetching every member for the first screen", async () => {
  const first = {
    ...a,
    request: { ...a.request, matchup: { kind: "matrix" as const } },
    page_size: 10,
  };
  next.mockClear();
  next.mockResolvedValueOnce(first);
  expect(await displayPage({ query: "Team records" }, 10, signal)).toBe(first);
  expect(next).toHaveBeenCalledOnce();
});

it("collects through the last tied row without widening older display limits", async () => {
  const capped = {
    ...a,
    request: { ...a.request, rank: "desc" as const, limit: 2 },
  };
  expect(countData(capped).total).toBe(2);
  const request = { ...capped.request, include_ties: true };
  const first = { ...capped, request };
  expect(countData(first).total).toBe(3);
  next.mockResolvedValueOnce({ ...b, request });
  const answer = await extend(first, signal);
  expect(isComplete(answer)).toBe(true);
  expect(answer.rows).toHaveLength(3);
});

it("locally sorts all measured values before unknowns without losing canonical ordinals", () => {
  const data = {
    ...a,
    view: "score",
    offset: 0,
    page_size: 10,
    has_more: false,
    group_count: 4,
    columns: { avg_pts: {} },
    rows: [null, 3, 1, 3].map((k, i) => ({
      values: { avg_pts: k },
      rank: i + 1,
    })),
  } as unknown as StudyResult;
  const page = {
    view: data.view,
    generation: data.generation,
    request: data.request,
  };
  const sorted = localStudyPage(data, { ...page, order_by: "-avg_pts" })!;
  expect(sorted.rows.map((r) => r.drill_index)).toEqual([1, 3, 2, 0]);
  const reversed = localStudyPage(sorted, { ...page, order_by: "avg_pts" })!;
  expect(reversed.rows.map((r) => r.drill_index)).toEqual([2, 1, 3, 0]);
  expect(localStudyPage(reversed, page)?.rows.map((r) => r.rank)).toEqual([
    1, 2, 3, 4,
  ]);
  expect(localStudyPage({ ...data, has_more: true }, page)).toBeUndefined();
  expect(localStudyPage(data, { ...page, view: "earlier" })).toBeUndefined();
  expect(localStudyPage(data, { ...page, generation: "new" })).toBeUndefined();
});

it("rejects a changed study order or repeated locator between collected pages", async () => {
  const prefix = {
    ...a,
    view: "score",
    order_by: "-avg_pts",
    rows: [{ drill_index: 2 }, { drill_index: 0 }],
  } as unknown as StudyResult;
  for (const changes of [
    { order_by: "avg_pts" },
    { rows: [{ drill_index: 0 }] },
  ]) {
    next.mockResolvedValueOnce({
      ...prefix,
      has_more: false,
      offset: 2,
      rows: [{ drill_index: 1 }],
      ...changes,
    } as StudyResult);
    await expect(extend(prefix, signal)).rejects.toMatchObject({
      code: "generation_changed",
    });
  }
});

it("keeps a partial study export free of unselected leaders", () => {
  const study = {
    ...a,
    view: "players",
    leaders: [a.rows[0]],
  } as unknown as StudyResult;
  expect(exportSelection(study, 0, 2)).toMatchObject({
    leaders: study.leaders,
  });
  const selected = exportSelection(study, 1, 2);
  expect(selected).toMatchObject({ rows: [a.rows[1]], group_count: 3 });
  expect("view" in selected && selected.leaders).toBeUndefined();
  expect(study.leaders).toHaveLength(1);
});

it("exports the selected teams' cells against every opponent", () => {
  const cells = [1, 2, 3].flatMap((team) =>
    [1, 2, 3]
      .filter((opp) => opp !== team)
      .map((opponent) => ({
        team,
        opponent,
        wins: Number(team < opponent),
        losses: Number(team > opponent),
        unknown: 0,
      })),
  );
  const matrix = {
    ...a,
    matchup: { eligible: 3, finals: 3, unresolved: 0, cells },
    rows: [1, 2, 3].map((team_id) => ({ ...a.rows[0], team_id })),
  };
  const selected = exportSelection(matrix, 1, 2);
  expect(selected).toMatchObject({
    group_count: 3,
    rows: [{ team_id: 2 }],
    matchup: { eligible: 3, cells: [cells[2], cells[3]] },
  });
  expect(matrix.matchup.cells).toHaveLength(6);
});

it("accepts field insertion changes on the next page, never a reordered sequence of filters", async () => {
  const request: GameResult["request"] = {
    ...a.request,
    steps: [{ venue: "home" }, { wl: "W" }],
  };
  const original = { ...a, request };
  next.mockResolvedValueOnce({
    ...b,
    request: {
      steps: request.steps,
      season: request.season,
    } as GameResult["request"],
  });
  expect((await extend(original, signal)).rows).toHaveLength(3);
  next.mockResolvedValueOnce({
    ...b,
    request: { ...request, steps: [...request.steps].reverse() },
  });
  await expect(extend(original, signal)).rejects.toMatchObject({
    code: "generation_changed",
  });
});
