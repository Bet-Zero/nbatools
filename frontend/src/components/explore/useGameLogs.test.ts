import { sameSplit } from "../../api/searchEvidence";
import { act, renderHook, waitFor } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import { runSearch } from "../../api/client";
import type { GameResult } from "../../api/search";
import { ApiRequestError } from "../../api/requestError";
import { newRequest } from "../../lib/search";
import { loadGames } from "./logs";
import useGameLogs from "./useGameLogs";
import { follow } from "./split";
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
  rows: [
    {
      ...row,
      value: [
        { player_id: 2, game_id: "001" },
        { player_id: 2, game_id: "002" },
      ],
    },
  ],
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
  {
    rows: [
      {
        ...row,
        value: [
          { player_id: 2, game_id: "001" },
          { player_id: 2, game_id: "001" },
        ],
      },
    ],
  },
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
});

it("resumes only at a verified page boundary and never exposes an interrupted log as complete", async () => {
  const first = {
    ...page,
    has_more: true,
    rows: [{ ...row, value: [{ player_id: 2, game_id: "001" }] }],
  } as unknown as GameResult;
  const last = {
    ...page,
    offset: 1,
    rows: [{ ...row, value: [{ player_id: 2, game_id: "002" }] }],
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
    rows: [{ ...row, value: [{ player_id: 2, game_id: "001" }] }],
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

function historyOf(count: number) {
  const ids = Array.from({ length: count }, (_, i) =>
    String(i + 1).padStart(3, "0"),
  );
  const total = {
    ...row,
    game_ids: ids.slice(0, 100),
    sample: { performances: count },
  };
  const item = { ...sample, row: total as typeof sample.row };
  function batch(offset: number) {
    const game_ids = ids.slice(offset, offset + 50);
    return {
      ...page,
      offset,
      has_more: offset + 50 < count,
      rows: [
        {
          ...total,
          game_ids,
          value: game_ids.map((game_id) => ({ player_id: 2, game_id })),
        },
      ],
    } as unknown as GameResult;
  }
  return { item, batch };
}

it("exposes only one page of a long log until the reader requests older games or a complete export", async () => {
  const { item, batch } = historyOf(192);
  next.mockClear();
  for (const offset of [0, 50, 100, 150])
    next.mockResolvedValueOnce(batch(offset));
  const owner = { ...data };
  const { result } = renderHook(() => useGameLogs(owner));
  act(() => result.current.expand(item));
  await waitFor(() =>
    expect(result.current.logs.Subject.partial).toHaveLength(50),
  );
  expect(result.current.logs.Subject.games).toBeUndefined();
  expect(result.current.pending).toEqual([]);
  act(() => result.current.expand(item, false));
  act(() => result.current.expand(item));
  expect(next).toHaveBeenCalledTimes(1);
  await act(async () => {
    expect(await result.current.continuation(item)?.load()).toBe(true);
  });
  expect(result.current.logs.Subject.partial).toHaveLength(100);
  expect(result.current.logs.Subject.games).toBeUndefined();
  expect(next).toHaveBeenCalledTimes(2);
  act(() => result.current.expand(item, false, true));
  await waitFor(() =>
    expect(result.current.logs.Subject.games).toHaveLength(192),
  );
  expect(result.current.continuation(item)).toBeUndefined();
  expect(next.mock.calls.map(([p]) => "offset" in p && p.offset)).toEqual([
    0, 50, 100, 150,
  ]);
});
it("upgrades an in-flight preview without restarting the same drill", async () => {
  const { item, batch } = historyOf(70);
  next
    .mockClear()
    .mockResolvedValueOnce(batch(0))
    .mockResolvedValueOnce(batch(50));
  const { result } = renderHook(() => useGameLogs({ ...data }));
  act(() => {
    result.current.preview(item);
    result.current.expand(item, false, true);
  });
  await waitFor(() =>
    expect(result.current.logs.Subject.games).toHaveLength(70),
  );
  expect(next.mock.calls.map(([p]) => "offset" in p && p.offset)).toEqual([
    0, 50,
  ]);
});
it("does not expose even a preview when it disagrees with the original game IDs", async () => {
  const { item, batch } = historyOf(70);
  const first = batch(0);
  (first.rows[0].value as { game_id: string }[])[15].game_id = "unrelated";
  next.mockClear().mockResolvedValueOnce(first);
  const { result } = renderHook(() => useGameLogs({ ...data }));
  act(() => result.current.expand(item));
  await waitFor(() => expect(result.current.stale).toBe(true));
  expect(result.current.logs.Subject.partial).toBeUndefined();
  expect(result.current.logs.Subject.games).toBeUndefined();
  expect(next).toHaveBeenCalledTimes(1);
});

it("withdraws only the export when Share borrows the in-flight visible page", async () => {
  const { item, batch } = historyOf(120);
  next
    .mockReset()
    .mockResolvedValueOnce(batch(0))
    .mockResolvedValueOnce(batch(50));
  const { result } = renderHook(() => useGameLogs({ ...data }));
  act(() => {
    result.current.preview(item);
    const close = result.current.collect(item);
    close();
  });
  await waitFor(() =>
    expect(result.current.logs.Subject.partial).toHaveLength(50),
  );
  expect(result.current.logs.Subject.error).toBeUndefined();
  expect(next).toHaveBeenCalledTimes(1);
  expect(next.mock.calls[0][1]?.aborted).toBe(false);
});
it("stops a withdrawn collection at its verified prefix without losing the display page", async () => {
  const { item, batch } = historyOf(120);
  next
    .mockReset()
    .mockResolvedValueOnce(batch(0))
    .mockImplementationOnce(() => new Promise(() => {}));
  const fresh = { ...data };
  const { result } = renderHook(() => useGameLogs(fresh));
  let close!: () => void;
  act(() => {
    result.current.preview(item);
    close = result.current.collect(item);
  });
  await waitFor(() => expect(next).toHaveBeenCalledTimes(2));
  act(close);
  expect(next.mock.calls[1][1]?.aborted).toBe(true);
  expect(result.current.pending).toHaveLength(0);
  expect(result.current.logs.Subject.partial).toHaveLength(50);
  expect(result.current.logs.Subject.error).toBeUndefined();
  next.mockResolvedValueOnce(batch(50)).mockResolvedValueOnce(batch(100));
  act(() => {
    result.current.collect(item);
    close();
  });
  await waitFor(() =>
    expect(result.current.logs.Subject.games).toHaveLength(120),
  );
  expect(next.mock.calls.map(([p]) => "offset" in p && p.offset)).toEqual([
    0, 50, 50, 100,
  ]);
});

it("keeps the current page and its box links stable until the chosen games arrive", async () => {
  const { item, batch } = historyOf(182);
  let finish!: (answer: GameResult) => void;
  next.mockResolvedValueOnce(batch(0)).mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  const owner = { ...data };
  const { result } = renderHook(() => useGameLogs(owner));
  act(() => result.current.expand(item));
  await waitFor(() =>
    expect(result.current.logs.Subject.partial).toHaveLength(50),
  );
  let moving!: Promise<boolean>;
  act(() => {
    moving = result.current.continuation(item)!.move!({ offset: 50 }, false);
  });
  expect(result.current.continuation(item)?.moving).toBe(true);
  await act(async () => {
    finish(batch(50));
    expect(await moving).toBe(true);
  });
  expect(result.current.logs.Subject.partial).toHaveLength(100);
  expect(result.current.continuation(item)?.moving).toBe(false);
});

it.each([false, true])(
  "retries the actual interrupted log action without silently changing its scope (full sort %s)",
  async (sort) => {
    const { item, batch } = historyOf(117);
    next.mockClear();
    next
      .mockResolvedValueOnce(batch(0))
      .mockRejectedValueOnce(
        new ApiRequestError("Paused for search limit.", "rate_limited"),
      )
      .mockResolvedValueOnce(batch(50))
      .mockResolvedValueOnce(batch(100));
    const owner = { ...data };
    const { result } = renderHook(() => useGameLogs(owner));
    act(() => result.current.expand(item));
    await waitFor(() =>
      expect(result.current.logs.Subject.partial).toHaveLength(50),
    );
    const wanted = sort ? { sort: "pts", offset: 0 } : { offset: 50 };
    act(() => result.current.view("Subject", { expanded: true }));
    await act(async () => {
      await result.current.continuation(item)!.move!(wanted, sort);
    });
    expect(result.current.logs.Subject.error).toMatch(/Paused/);
    expect(result.current.logs.Subject.view?.offset).toBeUndefined();
    // Moving between two boxes on this same page reports the same view.
    act(() => result.current.view("Subject", { offset: 0, expanded: true }));
    await act(async () => {
      await result.current.resume(item);
    });
    const log = result.current.logs.Subject;
    expect(log.error).toBeUndefined();
    expect(log.view).toMatchObject({ ...wanted, expanded: true });
    expect(next.mock.calls.map(([p]) => "offset" in p && p.offset)).toEqual(
      sort ? [0, 50, 50, 100] : [0, 50, 50],
    );
    if (sort) expect(log.games).toHaveLength(117);
    else {
      expect(log.partial).toHaveLength(100);
      next.mockReset();
    }
  },
);

it("retries just the interrupted preview, even on a long sample", async () => {
  const { item, batch } = historyOf(128);
  next.mockReset();
  next
    .mockRejectedValueOnce(new Error("Interrupted"))
    .mockResolvedValueOnce(batch(0))
    .mockResolvedValueOnce(batch(50))
    .mockResolvedValueOnce(batch(100));
  const owner = { ...data };
  const { result } = renderHook(() => useGameLogs(owner));
  act(() => result.current.preview(item));
  await waitFor(() => expect(result.current.logs.Subject?.error).toBeTruthy());
  await act(async () => {
    await result.current.resume(item);
  });
  expect(next.mock.calls.map(([q]) => "offset" in q && q.offset)).toEqual([
    0, 0,
  ]);
  expect(result.current.logs.Subject.partial).toHaveLength(50);
  expect(result.current.logs.Subject.games).toBeUndefined();
});

it.each([
  "subject",
  "team",
  "period",
  "missing-period",
  "unexpected-period",
  "resume",
  "calendar",
  "opponent",
  "venue",
  "outcome",
  "edition",
  "complete",
  "membership",
  "evidence",
  "groups",
])(
  "verifies %s on an ordinary group drill, even with identical game IDs",
  async (kind) => {
    const q = {
      ...newRequest(),
      season: "2025-26",
      period: kind === "unexpected-period" ? undefined : ("Q4" as const),
      player_ids: [2, 9],
      rank: null,
    };
    const subject = kind === "team" ? "team" : "player";
    const resultRow = {
      ...row,
      player_id: subject === "player" ? 2 : null,
      team_id: subject === "team" ? 4 : null,
      group: {
        [subject]: subject === "team" ? 4 : 2,
        ...(kind === "calendar"
          ? { month: "2025-11" }
          : kind === "opponent"
            ? { opponent: 12 }
            : kind === "outcome"
              ? { outcome: "L" }
              : kind === "venue"
                ? { venue: "home" }
                : {}),
      },
    };
    const draft = {
      ...data,
      request: { ...q, subject, group_by: Object.keys(resultRow.group) },
      rows: [resultRow],
      group_count: 2,
      complete: true,
      definition_version: "1",
    } as unknown as GameResult;
    const value = row.game_ids.map((game_id, i) => ({
      game_id,
      player_id: subject === "player" ? 2 : null,
      team_id: 4,
      venue: "away",
      opponent_team_id: 15,
      wl: "W",
      game_date: "2025-12-0" + (3 - i),
      stats: { season: "2025-26", period: "Q4" },
    }));
    if (kind === "subject") value[0].player_id = 9;
    if (kind === "team") value[0].team_id = 5;
    if (kind === "period" || kind === "resume") value[0].stats.period = "Q3";
    if (kind === "missing-period")
      Reflect.deleteProperty(value[0].stats, "period");
    const offset = kind === "resume" ? 1 : 0;
    const reply = {
      ...draft,
      drill: 0,
      offset,
      has_more: false,
      rows: [
        {
          ...resultRow,
          value: value.slice(offset),
          game_ids: row.game_ids.slice(offset),
        },
      ],
    };
    if (kind === "edition") reply.definition_version = "changed";
    if (kind === "complete") reply.complete = false;
    if (kind === "membership") reply.membership_complete = false;
    if (kind === "groups") reply.group_count++;
    if (kind === "evidence")
      Object.assign(reply.rows[0], { evidence: { sample_complete: false } });
    next.mockReset().mockResolvedValueOnce(reply as unknown as GameResult);
    await expect(
      loadGames(
        { result: draft, row: draft.rows[0], drill: 0, label: "group" },
        new AbortController().signal,
        value.slice(0, offset) as unknown as import("../../api/search").Game[],
      ),
    ).rejects.toMatchObject({ code: "generation_changed" });
  },
);

it("accepts reordered fields on a log but preserves exact step order and the whole sample", async () => {
  const request = Object.fromEntries(
    Object.entries(data.request).reverse(),
  ) as GameResult["request"];
  const basis = { ...row.sample, start_date: null, end_date: null, players: 1 };
  const sampleInfo = { ...basis, total: 37, average: 18.5 };
  const original = { ...sample, row: { ...sample.row, sample: sampleInfo } };
  for (const change of ["none", "step", "total", "key"]) {
    const altered =
      change === "step"
        ? { ...request, steps: [...request.steps].reverse() }
        : request;
    const summary = {
      average: 18.5,
      total: change === "total" ? 38 : 37,
      ...basis,
    };
    if (change === "key") Reflect.deleteProperty(summary, "total");
    next.mockResolvedValueOnce({
      ...page,
      request: altered,
      rows: [{ ...page.rows[0], sample: summary }],
    });
    const task = loadGames(original, new AbortController().signal);
    if (change === "none") await expect(task).resolves.toHaveLength(2);
    else
      await expect(task).rejects.toMatchObject({ code: "generation_changed" });
  }
});

it("verifies the opposite presence independent of map order but checks each condition", () => {
  const request = Object.fromEntries(
    Object.entries(data.request).reverse(),
  ) as GameResult["request"];
  request.steps = [{ venue: "home" }, { state: "with", player_id: 4 }];
  expect(sameSplit(data, { ...data, request })).toBe(true);
  request.steps[0] = { venue: "away" };
  expect(sameSplit(data, { ...data, request })).toBe(false);
});
