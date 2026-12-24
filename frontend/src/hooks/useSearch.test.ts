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
  expect(steps.map((step) => step.title)).toEqual(["Players by points"]);
  steps[0].go();
  expect(go).toHaveBeenCalledWith(-3);
  hook.unmount();
});
