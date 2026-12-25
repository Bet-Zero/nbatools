import {
  questionKey,
  questionFor,
  parseQuestion,
  withScope,
} from "../storage/question";
import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { GameResult } from "../api/search";
import { newRequest } from "../lib/search";
import useSavedQueries from "../hooks/useSavedQueries";
import useQueryHistory from "../hooks/useQueryHistory";

const saved = "nbatools_saved_queries_v1",
  recent = "nbatools_history_v1";
afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});
it("keeps new saves in the browser session after a rejected write and supports backup", () => {
  const { result } = renderHook(useSavedQueries);
  const prior = { query: "Team record", label: "Private tag" };
  act(() => {
    result.current.add(prior);
  });
  const before = localStorage.getItem(saved);
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new DOMException("Denied", "QuotaExceededError");
  });
  act(() => {
    result.current.add({ query: "Maxey stats", label: "Today" });
  });
  expect(result.current.blocked).toBe(true);
  expect(result.current.queries).toHaveLength(2);
  expect(JSON.parse(result.current.exportJSON())).toHaveLength(2);
  const removed = result.current.queries[0];
  act(() => {
    result.current.remove(removed.id);
  });
  act(() => {
    result.current.restore(removed);
  });
  expect(result.current.queries).toContainEqual(removed);
  expect(localStorage.getItem(saved)).toBe(before);
});
it("keeps unreadable records untouched when the next search succeeds", () => {
  const bad = JSON.stringify([
    false,
    { id: "old", query: "Past season", timestamp: 3, label: "My past season" },
  ]);
  localStorage.setItem(saved, bad);
  localStorage.setItem(recent, bad);
  const { result } = renderHook(() => ({
    s: useSavedQueries(),
    h: useQueryHistory(),
  }));
  act(() => {
    result.current.s.add({ query: "Team assists", label: "New" });
    result.current.h.addEntry({ query: "Team assists" }, {
      request: newRequest(),
      cutoff: "2025-11-16",
    } as GameResult);
  });
  expect(result.current.h.storageError && result.current.s.blocked).toBe(true);
  expect(result.current.s.queries).toHaveLength(2);
  expect(result.current.h.history).toHaveLength(2);
  expect(localStorage.getItem(saved)).toBe(bad);
  expect(localStorage.getItem(recent)).toBe(bad);
});
it("keeps relative English for multiple measures, records the resolved season and deduplicates reruns", () => {
  const { result } = renderHook(useQueryHistory);
  const query = "Maxey PPG and APG this season";
  const response = {
    request: {
      ...newRequest(),
      season: "2025-26",
      analysis: { measures: ["avg_pts", "avg_ast"] },
    },
    cutoff: "2026-01-14",
  } as GameResult;
  act(() => result.current.addEntry({ query }, response));
  act(() =>
    result.current.addEntry({ query }, { ...response, cutoff: "2026-02-24" }),
  );
  expect(result.current.history).toHaveLength(1);
  expect(result.current.history[0]).toMatchObject({
    query,
    lastScope: "2025-26 Regular Season · through 2026-02-24",
  });
  expect(result.current.history[0].request).toBeUndefined();
});

it("retains the previous cutoff of a fixed definition through reload and metadata-only edits", () => {
  const request = { ...newRequest(), season: "2025-26" };
  const source = { request, cutoff: "2026-02-15" } as GameResult;
  const fixed = withScope(questionFor({ request }), source);
  expect(fixed.lastScope).toBe("2025-26 Regular Season · through 2026-02-15");
  expect(parseQuestion(fixed)).toEqual(fixed);
  const { result } = renderHook(useSavedQueries);
  act(() => {
    result.current.add({ ...fixed, label: "Fixed sample" });
  });
  const savedId = result.current.queries[0].id;
  act(() => {
    result.current.update(savedId, { request, label: "Revised label" });
  });
  expect(result.current.queries[0].lastScope).toBe(fixed.lastScope);
  const rerun = withScope(fixed, { ...source, cutoff: "2026-03-02" });
  expect(rerun.lastScope).not.toBe(fixed.lastScope);
  expect(questionKey(fixed)).toEqual(questionKey(rerun));
  expect(questionKey(fixed)).not.toEqual(questionKey({ query: fixed.query }));
});

it("deduplicates English spacing and definition property order without reordering filters", () => {
  const q = { ...newRequest(), steps: [{ wl: "W" as const }, { last: 4 }] };
  const reordered = Object.fromEntries(Object.entries(q).reverse()) as typeof q;
  const key = (request: typeof q) => questionKey({ query: "Sample", request });
  expect(key(q)).toEqual(key(reordered));
  expect(key(q)).not.toEqual(key({ ...q, steps: q.steps.slice().reverse() }));
  expect(questionKey({ query: " Avery   avg pts" })).toBe(
    questionKey({ query: "avery avg PTS" }),
  );
});

it("retains a readable local caption for an edited question, without changing its definition or key", () => {
  const request = { ...newRequest(), player_ids: [1630178] };
  const q = questionFor({ request });
  const detail = withScope(q, {
    request,
    identities: { players: [{ id: 1630178, name: "Tyrese Maxey" }], teams: [] },
    cutoff: "2026-04-12",
  } as unknown as GameResult);
  expect(detail.caption).toContain("Tyrese Maxey");
  expect(questionKey(detail)).toBe(questionKey(q));
  const { result } = renderHook(useSavedQueries);
  act(() => {
    result.current.add({ ...detail, label: "My guard" });
  });
  const id = result.current.queries[0].id;
  expect(result.current.queries[0].caption).toContain("Tyrese Maxey");
  act(() => {
    result.current.update(id, { label: "Renamed" });
  });
  expect(result.current.queries[0].caption).toContain("Tyrese Maxey");
  act(() => {
    result.current.update(id, {
      request: { ...request, player_ids: [203954] },
    });
  });
  expect(result.current.queries[0].caption).toBeUndefined();
});
