import { act, renderHook, waitFor } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import { runSearch } from "../../api/client";
import type { GameResult } from "../../api/search";
import { ApiRequestError } from "../../api/requestError";
import { newRequest } from "../../lib/search";
import { loadGames } from "./logs";
import useGameLogs from "./useGameLogs";
import { follow, splitGap } from "./split";
vi.mock("../../api/client", () => ({ runSearch: vi.fn() }));
const row = {
  player_id: 2,
  team_id: 4,
  game_ids: ["001", "002"],
  sample: { performances: 2 },
};
const data = {
  rows: [row],
  request: {
    ...newRequest(),
    rank: null,
    steps: [{ venue: "home" }, { player_id: 4, state: "without" }],
  },
  cutoff: "2026-02-01",
  generation: "base",
} as unknown as GameResult;
const sample = { result: data, label: "Subject", row: data.rows[0], drill: 12 };
const page = {
  ...data,
  offset: 0,
  drill: 12,
  rows: [{ ...row, value: [{ game_id: "001" }, { game_id: "002" }] }],
  has_more: false,
} as unknown as GameResult;
const next = vi.mocked(runSearch);
it("reuses the same verified records in panels, charts and share on a return", async () => {
  next.mockResolvedValueOnce(page);
  const useSample = () => useGameLogs(data);
  const v = renderHook(useSample);
  act(() => {
    v.result.current.expand(sample);
    v.result.current.expand(sample, false, true);
  });
  await waitFor(() =>
    expect(v.result.current.logs.Subject.games).toHaveLength(2),
  );
  act(() => v.result.current.expand(sample, false));
  v.unmount();
  const restored = renderHook(useSample);
  act(() => restored.result.current.expand(sample));
  expect(next).toHaveBeenCalledTimes(1);
  expect(restored.result.current.logs.Subject.open).toBe(true);
});
it.each([
  { offset: 50 },
  { drill: 4 },
  { generation: "new" },
  { rows: [{ ...row, value: [{ game_id: "001" }, { game_id: "001" }] }] },
])("does not attach a mismatched log %o", async (patch) => {
  next.mockResolvedValueOnce({ ...page, ...patch } as GameResult);
  await expect(
    loadGames(sample, new AbortController().signal),
  ).rejects.toThrow();
});
it("stops retrying a withdrawn version", async () => {
  next.mockRejectedValueOnce(
    new ApiRequestError("Data changed", "generation_changed"),
  );
  const v = renderHook(() => useGameLogs({ ...data }));
  act(() => v.result.current.expand(sample));
  await waitFor(() => expect(v.result.current.stale).toBe(true));
  expect(v.result.current.logs.Subject.games).toBeUndefined();
});
it("switches pooled rates and counts without reordering venue or player conditions", () => {
  const rate = follow(data.request, "FG% instead")!;
  expect(rate).toEqual({
    ...data.request,
    metric: "fg_pct",
    calculation: "rate",
  });
  expect(follow(rate, "assists instead")).toEqual({
    ...data.request,
    metric: "ast",
  });
  expect(
    splitGap(-0.1, "fg_pct", [sample, { ...sample, label: "Other" }]),
  ).toBe("10.0 percentage points higher · Other");
});

it("resumes only at a verified page boundary and never exposes an interrupted log as complete", async () => {
  const first = {
    ...page,
    has_more: true,
    rows: [{ ...row, value: [{ game_id: "001" }] }],
  } as unknown as GameResult;
  const last = {
    ...page,
    offset: 1,
    rows: [{ ...row, value: [{ game_id: "002" }] }],
  } as unknown as GameResult;
  next
    .mockClear()
    .mockResolvedValueOnce(first)
    .mockRejectedValueOnce(
      new ApiRequestError("Take a break", "rate_limited", 429),
    )
    .mockResolvedValueOnce(last);
  const v = renderHook(() => useGameLogs({ ...data }));
  act(() => v.result.current.expand(sample));
  await waitFor(() =>
    expect(v.result.current.logs.Subject.error).toBe("Take a break"),
  );
  expect(v.result.current.logs.Subject.games).toBeUndefined();
  expect(v.result.current.logs.Subject.partial).toHaveLength(1);
  act(() => v.result.current.expand(sample));
  await waitFor(() =>
    expect(v.result.current.logs.Subject.games).toEqual(page.rows[0].value),
  );
  expect(v.result.current.logs.Subject.partial).toBeUndefined();
  expect(
    next.mock.calls.map(([request]) => "offset" in request && request.offset),
  ).toEqual([0, 1, 1]);
});

it("drops a saved prefix on a generation change and disables further drills", async () => {
  const first = {
    ...page,
    has_more: true,
    rows: [{ ...row, value: [{ game_id: "001" }] }],
  } as unknown as GameResult;
  next
    .mockClear()
    .mockResolvedValueOnce(first)
    .mockRejectedValueOnce(
      new ApiRequestError("Data changed", "generation_changed"),
    );
  const v = renderHook(() => useGameLogs({ ...data }));
  act(() => v.result.current.expand(sample));
  await waitFor(() => expect(v.result.current.stale).toBe(true));
  expect(v.result.current.logs.Subject.partial).toBeUndefined();
  expect(v.result.current.logs.Subject.games).toBeUndefined();
  act(() => v.result.current.expand(sample));
  expect(next).toHaveBeenCalledTimes(2);
});

it("keeps two identically named rows separate even if their labels are updated later", async () => {
  next
    .mockClear()
    .mockResolvedValueOnce(page)
    .mockResolvedValueOnce({ ...page, drill: 13 });
  const v = renderHook(() => useGameLogs({ ...data }));
  act(() => {
    v.result.current.expand({ ...sample, key: "group 12" });
    v.result.current.expand({ ...sample, key: "group 13", drill: 13 });
  });
  await waitFor(() =>
    expect(v.result.current.logs["group 13"].games).toHaveLength(2),
  );
  act(() =>
    v.result.current.expand({
      ...sample,
      key: "group 12",
      label: "Subject #2",
    }),
  );
  expect(next).toHaveBeenCalledTimes(2);
  expect(v.result.current.logs["group 12"].games).toHaveLength(2);
});
