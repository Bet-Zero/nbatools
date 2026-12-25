import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { runSearch } from "../api/client";
import type { GameResult } from "../api/search";
import { newRequest } from "../lib/search";
import useSearch from "./useSearch";

vi.mock("../api/client", () => ({ runSearch: vi.fn() }));
afterEach(() => {
  history.replaceState(null, "", "/");
  vi.restoreAllMocks();
});

it("keeps the question path independent of page replacements and drills", async () => {
  const record = vi.fn();
  const restore = vi.fn();
  const go = vi.spyOn(history, "go").mockImplementation(() => {});
  const hook = renderHook(() => useSearch({ record, restore }));
  const generation = "test";
  const q = newRequest();
  const edited = { ...q, group_by: "player_venue" as const };
  const first = { request: q, generation };
  const second = { request: edited, generation };
  const search = async (
    ...args: Parameters<typeof hook.result.current.search>
  ) => {
    const { request } = "request" in args[0] ? args[0] : first;
    vi.mocked(runSearch).mockResolvedValueOnce({
      request,
      generation,
    } as GameResult);
    await act(() => hook.result.current.search(...args));
  };
  await search({ query: "Players by points" });
  await search({ ...first, drill: 2 }, "open");
  expect(hook.result.current.steps).toHaveLength(0);
  await search(second, "open");
  await search({ ...second, drill: 0 }, "open");
  for (let i = 1; i <= 35; i++)
    await search({ ...second, drill: 0, offset: i }, "page");
  expect(record).toHaveBeenCalledTimes(2);
  expect(hook.result.current.source).toBe(second);
  const { steps } = hook.result.current;
  expect(steps).toHaveLength(2);
  expect(steps[0]).toMatchObject({
    title: "Players by points",
    current: false,
  });
  expect(steps[1].current).toBe(true);
  steps[0].go();
  expect(go).toHaveBeenCalledWith(-3);
  hook.unmount();
});

it("can revisit either branch from memory and starts a separate trail for a fresh question", async () => {
  const restore = vi.fn(),
    record = vi.fn();
  const hook = renderHook(() => useSearch({ record, restore }));
  const run = vi.mocked(runSearch);
  run.mockClear();
  const initial = newRequest();
  const submit = async (
    metric: "pts" | "reb" | "ast",
    action: "new" | "edit",
  ) => {
    const request = { ...initial, metric };
    run.mockResolvedValueOnce({
      request,
      rows: [],
      generation: "v1",
    } as unknown as GameResult);
    await act(() =>
      hook.result.current.search({ request, generation: "v1" }, action),
    );
    return history.state;
  };
  const first = await submit("pts", "new");
  await submit("reb", "edit");
  act(() => {
    history.replaceState(first, "", "/");
    window.dispatchEvent(new PopStateEvent("popstate", { state: first }));
  });
  expect(hook.result.current.steps[0].current).toBe(true);
  await submit("ast", "edit");
  expect(hook.result.current.steps.map((s) => [s.current, s.previous])).toEqual(
    [
      [false, true],
      [false, false],
      [true, false],
    ],
  );
  act(() => hook.result.current.steps[1].go());
  expect(hook.result.current.current?.request).toMatchObject({ metric: "reb" });
  expect(hook.result.current.steps.map((s) => [s.current, s.previous])).toEqual(
    [
      [false, false],
      [true, false],
      [false, true],
    ],
  );
  expect(run).toHaveBeenCalledTimes(3);
  expect(record).toHaveBeenCalledTimes(3);
  expect(restore).toHaveBeenLastCalledWith(
    expect.objectContaining({
      request: expect.objectContaining({ metric: "reb" }),
    }),
  );
  await submit("pts", "new");
  expect(hook.result.current.steps).toHaveLength(0);
  hook.unmount();
});
