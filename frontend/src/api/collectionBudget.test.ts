import { expect, it, vi } from "vitest";
import { fetchHealth, runSearch } from "./client";
import { checkContinuation } from "./collectionBudget";

it("paces bulk reads by distinct POSTs and waits for enough slots for the remaining pages", async () => {
  vi.useFakeTimers();
  const query = (n: number) =>
    runSearch(
      { query: "Which player " + n + "?" },
      new AbortController().signal,
    );
  const fetch = vi.fn(async () =>
    Response.json(
      { error: "clarification", detail: "Choose a player" },
      { status: 422 },
    ),
  );
  vi.stubGlobal("fetch", fetch);
  try {
    fetch.mockResolvedValueOnce(Response.json({ status: "ok", version: "1" }));
    await fetchHealth();
    for (let n = 0; n < 9; n++) {
      // Two simultaneous consumers cost just one admitted query.
      const responses = await Promise.allSettled([query(n), query(n)]);
      expect(responses.map((r) => r.status)).toEqual(["rejected", "rejected"]);
      vi.advanceTimersByTime(1000);
    }
    expect(fetch).toHaveBeenCalledTimes(10);
    fetch.mockResolvedValueOnce(
      Response.json(
        { error: "rate_limited", detail: "Wait" },
        {
          status: 429,
          headers: { "Retry-After": "4" },
        },
      ),
    );
    await expect(query(9)).rejects.toMatchObject({
      status: 429,
      retryAfterSeconds: 4,
    });
    expect(() => checkContinuation(107)).not.toThrow();
    vi.advanceTimersByTime(4000);
    await expect(query(9)).rejects.toMatchObject({ status: 422 });
    // At t=13s the first slot reopens in 47s. To finish 107 rows in
    // three bounded pages we need slots from t=0, 1 and 2 seconds.
    for (const [rows, wait] of [
      [1, 47],
      [107, 49],
      [800, 60],
    ])
      expect(() => checkContinuation(rows)).toThrow(
        expect.objectContaining({
          code: "rate_limited",
          retryAfterSeconds: wait,
        }),
      );
    vi.advanceTimersByTime(49_000);
    expect(() => checkContinuation(107)).not.toThrow();
    expect(fetch).toHaveBeenCalledTimes(12);
  } finally {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});
