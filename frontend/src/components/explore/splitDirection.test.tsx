import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import type { GameRequest, GameResult } from "../../api/search";
import {
  runSearch,
  interpretQuestion,
  interpretFollowUp,
} from "../../api/client";
import { validRequest, shareUrl, sharedPage } from "../../lib/answerLink";
import { definitionText, readDefinition } from "../../lib/definitionText";
import { report } from "../../lib/resultExport";
import { parseQuestion, withScope, questionKey } from "../../storage/question";
import { newRequest } from "../../lib/search";
import { restore } from "../guided/question";
import { gameChanges } from "./refine";
import { ordinarySplit, withMeasures, splitInfo, wordingFor } from "./split";
import QuickSplit from "./QuickSplit";

const q: GameRequest = {
  ...newRequest(),
  season: "2025-26",
  subject: "player",
  rank: null,
  player_ids: [8],
  split_by_player: 9,
  steps: [{ wl: "W" }],
  split_difference: "without_minus_with",
};
const sample = {
  performances: 2,
  players: 1,
  total: 8,
  average: 4,
  start_date: null,
  end_date: null,
};
const result: GameResult = {
  request: q,
  generation: "gen1",
  cutoff: "2026-04-19",
  drill: null,
  offset: 0,
  page_size: 20,
  group_count: 2,
  has_more: false,
  complete: true,
  notes: [],
  unit: "PPG",
  identities: { players: [{ id: 9, name: "Lee Blue" }], teams: [] },
  matched: sample,
  qualified: sample,
  rows: ["with", "without"].map((presence, i) => ({
    player_id: 8,
    player_name: "Sky Jones",
    game_ids: [],
    group: { player: 8, presence },
    sample,
    venue: null,
    value: 4 + i,
    rank: null,
    tied: null,
    line: { pts: 4 + i },
  })),
  differences: { primary: -1 },
};
const signal = new AbortController().signal;
afterEach(() => vi.unstubAllGlobals());
it("round trips the fixed definition, while moving dates rerun as text", () => {
  expect(validRequest(q)).toBe(true);
  expect(readDefinition(definitionText(q))).toEqual(q);
  expect(restore(q)).toBeUndefined();
  expect(splitInfo(result).title).toContain("without minus with Blue");
  expect(wordingFor(result)).toContain("without minus with Lee Blue");
  const fixed = withScope({ query: "Scoring gap 2025–26" }, result);
  expect(parseQuestion(JSON.parse(JSON.stringify(fixed)))?.request).toEqual(q);
  expect(
    withScope({ query: "Scoring gap this season" }, result).request,
  ).toBeUndefined();
  expect(
    withScope({ query: "Scoring gap 2025–26 through yesterday" }, result)
      .request,
  ).toBeUndefined();
  expect(questionKey(fixed)).not.toEqual(
    questionKey({ ...fixed, request: ordinarySplit(q) }),
  );
  for (const request of [q, ordinarySplit(q), withMeasures(q, ["avg_ast"])]) {
    expect(
      sharedPage(new URL(shareUrl({ ...result, request })).hash),
    ).toMatchObject({ request, generation: result.generation });
  }
  expect(report(result, "csv")).toContain("without_minus_with");
  expect(JSON.parse(report(result, "json")).result.request).toEqual(q);
});
it("rejects invalid combinations on import, links, search and previous requests before I/O", async () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  for (const patch of [
    { split_difference: null },
    { split_difference: "winner" },
    { split_difference: "relative" },
    { player_ids: [8, 10] },
    { player_ids: [9] },
    { subject: "team" },
    { split_by_player: null },
    { steps: [{ player_id: 5 }] },
    { steps: [{ op: "or", conditions: [{ wl: "W" }, { wl: "L" }] }] },
    { group_by: "team" },
    { sequence: "rolling" },
    { period: "Q4" },
    { basis: "on_off" },
    { minimum: 3 },
    { limit: 1 },
    { rank: "desc" },
    { calculation: "record" },
    { calculation: "count" },
    { analysis: withMeasures(q, ["avg_pts", "avg_reb"]).analysis },
  ]) {
    const request = { ...q, ...patch } as GameRequest;
    expect(validRequest(request)).toBe(false);
    expect(parseQuestion({ query: "fallback", request })).toBeNull();
    expect(shareUrl({ ...result, request })).toBe("");
    await expect(runSearch({ request }, signal)).rejects.toMatchObject({
      code: "validation_error",
    });
    await expect(
      interpretFollowUp("APG", request, "gen1", signal),
    ).rejects.toMatchObject({ code: "validation_error" });
  }
  expect(fetch).not.toHaveBeenCalled();
});
it("keeps compatible follow-ups and clears direction only on a new sample choice", () => {
  for (const text of ["APG", "losses", "road", "2024-25"])
    expect(gameChanges(q, text)[0].request.split_difference).toBe(
      q.split_difference,
    );
  for (const text of ["both", "with him", "without him", "with and without"])
    expect(gameChanges(q, text)[0].request).not.toHaveProperty(
      "split_difference",
    );
  expect(validRequest(gameChanges(q, "add assists")[0].request)).toBe(false);
});
it.each(["Both", "With", "Without", "APG", "Losses"])(
  "applies Quick edit %s without an implicit Both reset",
  (choice) => {
    const apply = vi.fn();
    render(
      <QuickSplit
        result={result}
        apply={apply}
        edit={vi.fn()}
        cancel={vi.fn()}
      />,
    );
    expect(screen.getByText(/without minus with Lee Blue/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: choice }));
    fireEvent.click(screen.getByRole("button", { name: "Update answer" }));
    const updated = apply.mock.calls[0][0];
    expect(validRequest(updated)).toBe(true);
    if (choice === "APG" || choice === "Losses")
      expect(updated.split_difference).toBe(q.split_difference);
    else expect(updated).not.toHaveProperty("split_difference");
  },
);
it("pins directional responses to subject, teammate, metric, both identities and generation", async () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  function answer(r: GameResult) {
    fetch.mockResolvedValueOnce(Response.json({ ok: true, result: r }));
  }
  answer(result);
  await expect(runSearch({ request: q }, signal)).resolves.toEqual(result);
  for (const request of [
    ordinarySplit(q),
    { ...q, player_ids: [3] },
    { ...q, split_by_player: 7 },
    { ...q, metric: "ast" as const },
    { ...q, steps: [] },
  ]) {
    answer({ ...result, request });
    await expect(runSearch({ request: q }, signal)).rejects.toMatchObject({
      code: "invalid_response",
    });
  }
  answer({ ...result, rows: [result.rows[0], result.rows[0]] });
  await expect(runSearch({ request: q }, signal)).rejects.toMatchObject({
    code: "invalid_response",
  });
  answer(result);
  await expect(
    runSearch({ request: q, generation: "gen2" }, signal),
  ).rejects.toMatchObject({ code: "generation_changed" });
  fetch.mockResolvedValueOnce(
    Response.json({
      ok: true,
      request: { ...q, split_difference: "invalid" },
      notes: [],
      generation: "gen1",
    }),
  );
  await expect(interpretQuestion("difference", signal)).rejects.toMatchObject({
    code: "invalid_response",
  });
});
