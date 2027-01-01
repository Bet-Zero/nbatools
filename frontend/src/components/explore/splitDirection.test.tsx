import useSearch from "../../hooks/useSearch";
import * as architecture from "./answer";
import { clearAnswers } from "../../api/answerCache";
import Inline from "./Inline";
import { renderHook, act } from "@testing-library/react";
import useSampleEvidence from "./useSampleEvidence";
import AnswerChart from "./AnswerChart";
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
import Chart from "./Chart";
import type { GameLogs } from "./useGameLogs";
import { planSplit, scopedSplit } from "./presentation";
import { sameDirection } from "../../api/searchEvidence";
import { orderedGroups, groupIdentity } from "../../lib/groupDisplay";
import { evidence } from "./evidence";
import SplitHeadline from "./SplitHeadline";
import { exportSelection } from "../../lib/collection";
import { splitExport, inline } from "./split";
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
  matched: { ...sample, performances: 4, total: 18, average: 4.5 },
  qualified: { ...sample, performances: 4, total: 18, average: 4.5 },
  rows: ["with", "without"].map((presence, i) => ({
    player_id: 8,
    player_name: "Sky Jones",
    game_ids: [],
    group: { player: 8, presence },
    sample: { ...sample, total: 8 + 2 * i, average: 4 + i },
    venue: null,
    value: 4 + i,
    rank: null,
    tied: null,
    line: { pts: 4 + i },
  })),
  differences: { primary: -1 },
};
it("keeps the same explicit operands, delta, logs and link with a one-item grouping list", () => {
  const request: GameRequest = { ...q, group_by: ["player"] };
  const raw = { ...result, request };
  expect(validRequest(request)).toBe(true);
  expect(inline(raw)).toBe(true);
  expect(planSplit(raw).gap).toEqual(planSplit(result).gap);
  expect(planSplit(raw).rows.map((x) => x.drill)).toEqual(
    planSplit(result).rows.map((x) => x.drill),
  );
  expect(sharedPage(new URL(shareUrl(raw)).hash)).toMatchObject({ request });
});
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
    { steps: [{ player_id: 8 }] },
    { steps: [{ op: "not", conditions: [{ player_id: 9 }] }] },
    { group_by: "team" },
    { sequence: "rolling" },
    { period: "Q4" },
    { basis: "on_off" },
    { min_attempts: 3 },
    { metric: "win_pct", calculation: "rate" },
    { metric: "margin" },
    { metric: "fg_pct", calculation: "total" },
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
  const inconsistent = structuredClone(result);
  inconsistent.rows[1].sample.average = 4;
  answer(inconsistent);
  await expect(runSearch({ request: q }, signal)).rejects.toMatchObject({
    code: "invalid_response",
  });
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

it.each([true, false])(
  "aligns the chart, raw and reordered data files to the requested direction, reversed source %s",
  (flipped) => {
    const raw = flipped
      ? {
          ...result,
          rows: [...result.rows].reverse(),
          differences: { primary: 1 },
        }
      : result;
    const plan = planSplit(raw);
    const source = { logs: {}, expand: vi.fn() } as unknown as GameLogs;
    const { container } = render(
      <Chart
        rows={plan.rows}
        plan={plan}
        source={source}
        refresh={vi.fn()}
        reveal={vi.fn()}
      />,
    );
    expect(container.querySelector(".chartDelta")).toHaveTextContent(
      "+1.0 PPGWithout Blue minus With Blue",
    );
    expect(container).not.toHaveTextContent("higher");
    const file = splitExport(raw, plan.rows, plan.label);
    for (const data of [raw, file]) {
      expect(JSON.parse(report(data, "json"))).toMatchObject({
        difference_direction: "without_minus_with",
        difference_measure: "primary",
        difference_value: 1,
        difference_unit: "PPG",
        result: { request: q, generation: "gen1" },
      });
      expect(report(data, "csv").split("\n")[0]).toContain(
        "difference_direction",
      );
      expect(report(data, "txt")).toContain("Requested difference 1 PPG");
    }
    const part = JSON.parse(report(exportSelection(file, 0, 1), "json"));
    expect(part.difference_value).toBeNull();
    expect(part.result).not.toHaveProperty("differences");
    expect(part.result.rows).toHaveLength(1);
    expect(part.result.rows[0].sample_definition).toEqual(q);
    expect(source.expand).not.toHaveBeenCalled();
  },
);

it("preserves missing deltas and reports points only on verified fractions", () => {
  const r: GameResult = {
    ...result,
    request: { ...q, metric: "fg_pct", calculation: "rate" },
    unit: "FG%",
    rows: result.rows.map((row, i) => ({
      ...row,
      value: i ? 0.25 : 0.5,
      sample: { ...row.sample, denominator: 4, numerator: i ? 1 : 2 },
    })),
    differences: { primary: 0.25 },
  };
  expect(JSON.parse(report(r, "json"))).toMatchObject({
    difference_value: -25,
    difference_unit: "percentage points",
  });
  for (const bad of [null, NaN, Infinity, undefined]) {
    const input = { ...r, differences: { primary: bad as number } };
    const plan = planSplit(input);
    const data = splitExport(input, plan.rows, plan.label);
    expect(JSON.parse(report(data, "json")).difference_value).toBeNull();
    expect(plan.gap).toBeUndefined();
  }
});

it("accepts supported scopes and protects every ordered condition on response and restore", () => {
  const window: GameRequest = { ...q, steps: [{ wl: "W" }, { last: 8 }] };
  const shots: GameRequest = {
    ...window,
    metric: "fg_pct",
    calculation: "rate",
    min_attempts: 100,
  };
  const line = withMeasures({ ...q, minimum: 8 }, ["avg_pts"]);
  const presence: GameRequest = {
    ...q,
    steps: [
      {
        op: "not",
        conditions: [
          { player_id: 5, side: "team", state: "with", conditions: [] },
        ],
      },
    ],
  };
  const valid: GameRequest[] = [
    window,
    shots,
    line,
    presence,
    { ...q, minimum: 5 },
    { ...q, metric: "game_score" },
    { ...q, metric: "triple_double", calculation: "total" },
    { ...q, metric: "double_double" },
    { ...q, metric: "usg_pct", calculation: "rate" },
    { ...q, metric: "fg_pct", calculation: "average" },
  ];
  for (const request of valid) {
    expect(validRequest(request)).toBe(true);
    expect(readDefinition(definitionText(request))).toEqual(request);
    expect(
      sharedPage(new URL(shareUrl({ ...result, request })).hash)?.request,
    ).toEqual(request);
  }
  expect(
    sameDirection(
      { ...presence, steps: [{ op: "not", conditions: [{ player_id: 5 }] }] },
      presence,
    ),
  ).toBe(true);
  expect(
    sameDirection(
      {
        ...presence,
        steps: [
          { op: "not", conditions: [{ player_id: 5, state: "without" }] },
        ],
      },
      presence,
    ),
  ).toBe(false);
  expect(
    sameDirection({ ...shots, steps: [...shots.steps].reverse() }, shots),
  ).toBe(false);
  expect(sameDirection({ ...shots, min_attempts: 99 }, shots)).toBe(false);
  expect(sameDirection(withMeasures(q, ["avg_pts"]), line)).toBe(false);
  expect(gameChanges(shots, "eFG%")[0].request).toMatchObject({
    split_difference: q.split_difference,
    min_attempts: 100,
  });
  expect(gameChanges(shots, "FT%")).toEqual([]);
  expect(gameChanges(shots, "APG")).toEqual([]);
  expect(gameChanges(window, "losses")[0].request.steps).toEqual([
    { wl: "L" },
    { last: 8 },
  ]);
  expect(gameChanges({ ...q, steps: [{ last: 5 }] }, "wins")).toHaveLength(2);
});

it("uses original operand identities for qualified splits, table sorts, exports and drills", () => {
  const stored: GameResult = {
    ...result,
    request: { ...q, minimum: 2, steps: [{ wl: "W" }, { last: 8 }] },
  };
  const split = scopedSplit(stored)!;
  const lookback = "Last 8 games played by " + stored.rows[0].player_name;
  expect(split.scope).toContain("Wins → " + lookback);
  const first = scopedSplit({
    ...stored,
    request: { ...stored.request, steps: [{ last: 8 }, { wl: "W" }] },
  })!;
  expect(first.scope).toContain(lookback + " → Wins");
  expect(first.plan.constraints).toContain(lookback + " → Wins");
  expect(split.scope).toContain("Min. 2 games per player");
  expect(split.plan.gap?.signed).toBe("+1.0");
  const reversed = orderedGroups(stored) as GameResult;
  expect(groupIdentity(reversed.rows[0], reversed)).toBe("Without Lee Blue");
  expect(reversed.rows.map((r) => r.drill_index)).toEqual([1, 0]);
  expect(evidence(reversed).grid.rows[0][0]).toBe("Without Lee Blue");
  expect(evidence(reversed).label).not.toMatch(/Sorted by Without/);
  const ascending = orderedGroups(reversed, {
    column: "value",
    label: "PPG",
    ascending: true,
  }) as GameResult;
  expect(ascending.rows.map((r) => r.drill_index)).toEqual([0, 1]);
  for (const item of [stored, reversed, ascending]) {
    expect(JSON.parse(report(item, "json")).difference_value).toBe(1);
    expect(scopedSplit(item)?.plan.gap?.signed).toBe("+1.0");
  }
  expect(stored.differences).toEqual({ primary: -1 });
  for (const change of [
    { has_more: true },
    { drill: 1 },
    { membership_complete: false },
    { complete: false },
    { offset: 1 },
  ])
    expect(scopedSplit({ ...stored, ...change })).toBeUndefined();
});

it("labels advanced percentage-point changes exactly once and uses lower for scores", () => {
  const usage: GameResult = {
    ...result,
    request: { ...q, metric: "usg_pct", calculation: "rate" },
    unit: "USG%",
    rows: result.rows.map((r, i) => ({
      ...r,
      value: i ? 21 : 24,
      sample: { ...sample, numerator: i ? 21 : 24, denominator: 100 },
    })),
    differences: { primary: 3 },
  };
  const plan = scopedSplit(usage)!.plan;
  expect(plan.gap).toMatchObject({
    signed: "−3.0",
    unit: "percentage points",
  });
  expect(JSON.parse(report(usage, "json"))).toMatchObject({
    difference_value: -3,
    difference_unit: "percentage points",
  });
  const score: GameResult = {
    ...result,
    request: { ...q, metric: "game_score" },
    unit: "GAME SCORE/G",
  };
  const view = render(
    <SplitHeadline plan={scopedSplit(score)!.plan} card="Classic" />,
  );
  expect(view.container).toHaveTextContent(
    "Jones’s average game score was 1.0 higher without Lee Blue.",
  );
  usage.rows[0].sample.denominator = 0;
  expect(scopedSplit(usage)?.plan.gap).toBeUndefined();
});

it("opens the original signed operands locally and labels the same sides in the plot", () => {
  const r: GameResult = {
    ...result,
    request: { ...q, steps: [{ wl: "W" }, { last: 8 }] },
    rows: result.rows.map((x, i) => ({
      ...x,
      label: i ? "wrong side" : "other",
      sample: { ...x.sample, start_date: "2025-11-01", end_date: "2026-01-12" },
    })),
  };
  const a = scopedSplit(r)!.plan.answer;
  const expand = vi.fn();
  const actions = renderHook(() =>
    useSampleEvidence(
      a,
      r,
      { logs: {}, expand } as never,
      {} as never,
      vi.fn(),
      vi.fn(),
    ),
  );
  expect(
    actions.result.current?.plots.map(({ drill, label }) => [drill, label]),
  ).toEqual([
    [1, "Without Lee Blue"],
    [0, "With Lee Blue"],
  ]);
  const chart = render(
    <AnswerChart answer={a} plots={actions.result.current?.plots} />,
  ).container;
  expect(chart).toHaveTextContent(
    /\+1\.0 PPG.*Without Lee Blue minus With Lee Blue/,
  );
  const inverse = scopedSplit({
    ...r,
    request: { ...r.request, split_difference: "with_minus_without" },
  })!.plan.answer;
  const reversed = render(<AnswerChart answer={inverse} />).container;
  expect(reversed).toHaveTextContent(
    /−1\.0 PPG.*With Lee Blue minus Without Lee Blue/,
  );
  expect(chart).not.toHaveTextContent("wrong side");
  expect(expand).not.toHaveBeenCalled();
  act(() =>
    actions.result.current!.controls[1]!.toggle(
      document.createElement("button"),
    ),
  );
  expect(expand).toHaveBeenCalledExactlyOnceWith(
    expect.objectContaining({ drill: 1, row: r.rows[1] }),
  );
});

it("shares the signed reading with the bounded answer trail and restores by identity", async () => {
  const calculate = vi.spyOn(architecture, "answerFor");
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  clearAnswers();
  const hook = renderHook(() =>
    useSearch({ restore: vi.fn(), pageSize: result.page_size }),
  );
  const open = async (r: GameResult, action: "edit" | "new") => {
    fetch.mockResolvedValueOnce(Response.json({ ok: true, result: r }));
    await act(() =>
      hook.result.current.search(
        { request: r.request, generation: r.generation },
        action,
      ),
    );
    expect(hook.result.current.current?.generation).toBe(r.generation);
    return window.history.state;
  };
  const draw = () => {
    const { current, steps, split } = hook.result.current;
    const noop = vi.fn();
    const card = render(
      <Inline
        result={current as GameResult}
        prepared={split}
        steps={steps}
        apply={noop}
        save={noop}
        ask={noop}
        edit={noop}
        refresh={noop}
        wording=""
        bookmarked={false}
      />,
    );
    const text = card.container.querySelector(".answerCard")!.textContent;
    card.unmount();
    return text;
  };
  try {
    const start = await open(result, "new");
    expect(draw()).toContain("+1.0");
    const end = await open(
      { ...result, request: { ...q, split_difference: "with_minus_without" } },
      "edit",
    );
    expect(draw()).toContain("−1.0");
    expect(hook.result.current.steps.map((s) => s.value)).toEqual([
      "+1.0 PPG",
      "−1.0 PPG",
    ]);
    for (const state of [start, end]) {
      act(() => {
        history.replaceState(state, "", "/");
        window.dispatchEvent(new PopStateEvent("popstate", { state }));
      });
      expect(draw()).toContain(state === start ? "+1.0" : "−1.0");
    }
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(calculate).toHaveBeenCalledTimes(2);
    expect(Object.keys(history.state)).toEqual(["nbaView"]);
    await open({ ...result, generation: "other" }, "new");
    expect(draw()).toContain("+1.0");
    expect(calculate).toHaveBeenCalledTimes(3);
    expect(hook.result.current.steps).toHaveLength(0);
  } finally {
    hook.unmount();
    calculate.mockRestore();
    history.replaceState(null, "", "/");
    clearAnswers();
  }
});

it("never signs or exports a directional gap that conflicts with either source operand", () => {
  for (const wrong of [1, 0, -1.2]) {
    const r = { ...result, differences: { primary: wrong } };
    expect(planSplit(r).gap).toBeUndefined();
    expect(JSON.parse(report(r, "json")).difference_value).toBeNull();
  }
  const q2: GameRequest = { ...q, metric: "fg_pct", calculation: "rate" };
  const r = {
    ...result,
    request: q2,
    rows: result.rows.map((row, i) => ({
      ...row,
      value: i ? 0.5 : 0.4,
      sample: { ...sample, numerator: 5, denominator: 10 },
    })),
    differences: { primary: -0.1 },
  };
  expect(JSON.parse(report(r, "json")).difference_value).toBeNull();
});
