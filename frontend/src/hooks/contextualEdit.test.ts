import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { interpretFollowUp } from "../api/client";
import type { GameRequest } from "../api/search";
import type { StudyRequest } from "../api/study";
import { newRequest } from "../lib/search";
import useSearch from "./useSearch";

const previous: GameRequest = {
  ...newRequest(),
  rank: null,
  season: "2025-26",
  player_ids: [17],
  steps: [{ wl: "W" }, { player_id: 43, state: "without" }],
};
const next = { ...previous, opponent_ids: [7] };
const preview = {
  ok: true,
  request: next,
  generation: "one",
  notes: ["Team resolved from the selected season."],
};
function answer(q: GameRequest, generation = "one", complete = true) {
  const sample = { performances: 2, games: 2, players: 1 };
  return Response.json({
    ok: true,
    result: {
      request: q,
      generation,
      cutoff: "2026-04-12",
      offset: 0,
      drill: null,
      page_size: 25,
      has_more: false,
      complete,
      group_count: 1,
      unit: "PPG",
      matched: sample,
      qualified: sample,
      notes: complete ? [] : ["One participation report is incomplete."],
      rows: [
        { player_id: 17, sample, value: (21 + 27) / 2, game_ids: ["01", "02"] },
      ],
    },
  });
}
async function initial() {
  const fetch = vi.fn().mockResolvedValueOnce(answer(previous));
  vi.stubGlobal("fetch", fetch);
  const record = vi.fn();
  const { result } = renderHook(() => useSearch({ record, restore: vi.fn() }));
  await act(() =>
    result.current.search({ query: "Points in wins without my teammate" }),
  );
  expect(result.current.current?.request).toEqual(previous);
  const bodies = () =>
    fetch.mock.calls.map(([, options]) => JSON.parse(options.body));
  return { result, fetch, record, bodies };
}
afterEach(() => {
  vi.unstubAllGlobals();
  history.replaceState(null, "", "/");
});

it("keeps conditions through interpretation, records only a checked answer and retains uncertainty", async () => {
  const { result, fetch, bodies, record } = await initial();
  fetch
    .mockResolvedValueOnce(Response.json(preview))
    .mockResolvedValueOnce(answer(next, "one", false));
  await act(async () => {
    await result.current.followUp("Against Boston");
  });
  expect(bodies().slice(1)).toEqual([
    { interpret: "Against Boston", previous },
    { request: next, generation: "one", page_size: 25 },
  ]);
  expect(result.current.current).toMatchObject({
    request: next,
    complete: false,
    notes: [...preview.notes, "One participation report is incomplete."],
  });
  expect(result.current.steps).toHaveLength(2);
  expect(record).toHaveBeenCalledTimes(2);
  expect(record.mock.calls[1][0]).toEqual({ request: next, generation: "one" });
});

it.each([
  "unsupported",
  "clarification",
  "missing_evidence",
  "validation_error",
])(
  "keeps the prior answer on %s without issuing a speculative search",
  async (code) => {
    const { result, fetch, record } = await initial();
    const prior = result.current.current;
    fetch.mockResolvedValueOnce(
      Response.json(
        { error: code, detail: "Select a different sample." },
        { status: 422 },
      ),
    );
    await act(async () => {
      await result.current.followUp("By month");
    });
    expect(result.current.failure).toMatchObject({
      code,
      message: "Select a different sample.",
    });
    expect(result.current.current).toBe(prior);
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(record).toHaveBeenCalledTimes(1);
  },
);

it("never applies an abandoned interpretation to a later question", async () => {
  const { result, fetch, record } = await initial();
  let finish!: (r: Response) => void;
  fetch
    .mockImplementationOnce(
      () =>
        new Promise<Response>((ok) => {
          finish = ok;
        }),
    )
    .mockResolvedValueOnce(answer({ ...previous, metric: "ast" }));
  let work: ReturnType<typeof result.current.followUp>;
  act(() => {
    work = result.current.followUp("Against Boston");
    result.current.followUp("Against Boston");
  });
  expect(result.current.current?.request).toEqual(previous);
  await act(() => result.current.search({ query: "New question" }));
  await act(async () => {
    finish(Response.json(preview));
    await work;
  });
  expect(result.current.current?.request).toMatchObject({ metric: "ast" });
  expect(result.current.failure).toBeNull();
  expect(record).toHaveBeenCalledTimes(2);
  expect(fetch).toHaveBeenCalledTimes(3);
});

it("stops at a generation boundary and reinterprets only on explicit retry", async () => {
  const { result, fetch, bodies } = await initial();
  const changed = { ...preview, generation: "two" };
  fetch
    .mockResolvedValueOnce(Response.json(changed))
    .mockResolvedValueOnce(Response.json(changed))
    .mockResolvedValueOnce(answer(next, "two"));
  await act(async () => {
    await result.current.followUp("By opponent");
  });
  expect(result.current.failure?.code).toBe("generation_changed");
  expect(result.current.current?.generation).toBe("one");
  expect(fetch).toHaveBeenCalledTimes(2);
  act(() => result.current.retry());
  await waitFor(() => expect(result.current.current?.generation).toBe("two"));
  expect(bodies()[2]).toEqual(bodies()[1]);
  expect(bodies()[3]).toEqual({
    request: next,
    generation: "two",
    page_size: 25,
  });
});

it("retries just the calculation if data change after the edit resolves", async () => {
  const { result, fetch, bodies } = await initial();
  fetch
    .mockResolvedValueOnce(Response.json(preview))
    .mockResolvedValueOnce(
      Response.json(
        { error: "generation_changed", detail: "Data changed." },
        { status: 409 },
      ),
    )
    .mockResolvedValueOnce(answer(next, "two"));
  await act(async () => {
    await result.current.followUp("Against Boston");
  });
  expect(result.current.current?.request).toEqual(previous);
  expect(result.current.failure?.code).toBe("generation_changed");
  act(() => result.current.retry());
  await waitFor(() => expect(result.current.current?.request).toEqual(next));
  expect(bodies()[3]).toEqual({ request: next, page_size: 25 });
  expect(result.current.current?.notes).toEqual(preview.notes);
});

it("will not substitute a different valid definition during calculation", async () => {
  const { result, fetch } = await initial();
  fetch
    .mockResolvedValueOnce(Response.json(preview))
    .mockResolvedValueOnce(answer({ ...next, steps: [] }));
  await act(async () => {
    await result.current.followUp("Against Boston");
  });
  expect(result.current.current?.request).toEqual(previous);
  expect(result.current.failure?.code).toBe("invalid_response");
});

it("round trips linked stages and rejects malformed grants or a change of request family", async () => {
  const request: StudyRequest = {
    version: "2",
    stages: [
      {
        name: "qualifying",
        kind: "games",
        season: "2025-26",
        season_type: "Regular Season",
        by: ["player"],
        measures: ["avg_pts"],
        having: [{ column: "avg_pts", op: "ge", value: 20 }],
      },
      {
        name: "counts",
        kind: "summary",
        source: "qualifying",
        by: [],
        metrics: [{ id: "players", op: "distinct", column: "player" }],
      },
    ],
  };
  const changed = {
    ...request,
    stages: [{ ...request.stages[0], opponent_ids: [7] }, request.stages[1]],
  };
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ ...preview, request: changed }));
  vi.stubGlobal("fetch", fetch);
  const run = () =>
    interpretFollowUp(
      "Against Boston",
      request,
      "one",
      new AbortController().signal,
    );
  await expect(run()).resolves.toMatchObject({ request: changed });
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({
    interpret: "Against Boston",
    previous: request,
  });
  for (const bad of [
    { request: previous },
    { generation: undefined },
    { notes: [{}] },
    { request: { ...changed, unexpected: true } },
    { ok: false },
  ]) {
    fetch.mockResolvedValueOnce(
      Response.json({ ...preview, request: changed, ...bad }),
    );
    await expect(run()).rejects.toMatchObject({ code: "invalid_response" });
  }
});
