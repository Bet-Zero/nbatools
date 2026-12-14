import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { StudyResult, StudyRequest } from "../api/study";
import { examples, newStudy } from "../components/study/examples";
import StudyBuilder from "../components/study/StudyBuilder";
import StudyAnswer from "../components/study/StudyAnswer";
import {
  budgetError,
  validRequest,
  shareUrl,
  sharedPage,
} from "../lib/answerLink";
import { renameStep, shapes } from "../lib/studies";
import { parseQuestion } from "../storage/question";
import { report } from "../lib/resultExport";

vi.mock("../api/client", () => ({
  seasonIdentities: () => new Promise(() => {}),
}));
afterEach(() => localStorage.clear());

const repeat = "Repeat seasons against top defenses";
const coverage = {
  complete: false,
  membership_complete: false,
  rank_complete: false,
  additional_possible_groups: 1,
};
function response(request: StudyRequest = newStudy(repeat)): StudyResult {
  const view = request.stages.at(-1)!.name;
  const map = shapes(request.stages);
  return {
    ...coverage,
    request,
    generation: "fixture-42",
    view,
    cutoff: "2024-04-14",
    definition_version: "2",
    offset: 5,
    page_size: 5,
    drill: null,
    group_count: 12,
    has_more: true,
    support: null,
    stages: request.stages.map((s, i) => ({
      name: s.name,
      kind: s.kind,
      parents: [],
      keys: map.get(s.name)!.keys,
      groups: i === 0 ? 31 : 12,
      inputs: 34,
      cutoff: null,
      excluded: {},
      notes: [],
      ...coverage,
    })),
    notes: ["Disputed fifth place."],
    unmatched: {},
    possible_entrants: [
      { keys: { player: 33 }, labels: { player: "Other player" } },
    ],
    columns: {
      seasons: {
        label: "Seasons",
        unit: "seasons",
        dimension: "distinct:season",
        precision: 0,
      },
    },
    rows: [
      {
        keys: { player: 7 },
        labels: { player: "River Bell" },
        values: { seasons: 3 },
        missing: [],
        context: {},
        rank: null,
        tied: null,
        rate_inputs: {},
        evidence: {
          eligibility_complete: false,
          membership_complete: false,
          position_complete: false,
          ties_complete: false,
          verified_rank: 4,
          verified_tied: 1,
          rank_range: [3, 5],
          uncertain_measures: ["seasons"],
          value_ranges: { seasons: [2, 3] },
        },
      },
    ],
  };
}

it.each(Object.keys(examples))(
  "reopens the full editable %s request and a particular drill",
  (label) => {
    const request = newStudy(label);
    expect(validRequest(request)).toBe(true);
    expect(budgetError({ request })).toBeNull();
    expect(parseQuestion({ request })?.request).toEqual(request);
    const page = { ...response(request), drill: 4 };
    const parsed = sharedPage(new URL(shareUrl(page)).hash);
    expect(parsed).toEqual({
      request,
      generation: "fixture-42",
      view: page.view,
      drill: 4,
      offset: 5,
      page_size: 5,
    });
  },
);
it("rejects invalid saved stages and references before executing a request", () => {
  const q = newStudy();
  for (const change of [
    { source: "later" },
    { steps: null },
    { name: "constructor" },
    { bands: null },
    { other: "private" },
    { window: { mode: "running", after: null } },
  ]) {
    expect(
      parseQuestion({
        request: { ...q, stages: [{ ...q.stages[0], ...change }] },
      }),
    ).toBeNull();
  }
  expect(shareUrl({ ...response(), view: "no_such_stage" })).toBe("");
  expect(shareUrl({ ...response(), generation: "path/through" })).toBe("");
});
it("keeps earlier rank, sample, threshold and changed step names editable", () => {
  const onSearch = vi.fn(),
    onEdit = vi.fn();
  render(
    <StudyBuilder
      initial={newStudy(repeat)}
      busy={false}
      onEdit={onEdit}
      onSearch={onSearch}
    />,
  );
  fireEvent.change(screen.getAllByLabelText("Step name")[0], {
    target: { value: "opponents" },
  });
  fireEvent.change(screen.getAllByLabelText("Top ranks, including ties")[0], {
    target: { value: "6" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Run analysis" }));
  expect(onEdit).toHaveBeenCalledTimes(2);
  expect(onSearch).toHaveBeenCalledTimes(1);
  const [peers, groups, last] = onSearch.mock.calls[0][0].stages;
  expect(peers).toMatchObject({
    name: "opponents",
    rank: { top: 6, within: ["season"] },
  });
  expect(groups.member).toEqual({
    stage: "opponents",
    on: { season: "season", opponent: "team" },
  });
  expect(groups.having).toHaveLength(2);
  expect(last.metrics[0].op).toBe("distinct");
  const renamed = renameStep(newStudy().stages, 1, "second");
  expect(renamed[2].compute![0].args![0]).toBe("second.avg_pts");
  expect(renamed[2].having![1].column).toBe("second.fg_pct");
});
it("distinguishes uncertain counts and membership, retaining earlier sets, links, pages and exports", () => {
  const open = vi.fn(),
    page = vi.fn(),
    data = response();
  render(<StudyAnswer result={data} onOpen={open} onPage={page} />);
  const region = within(screen.getByLabelText("Analysis result"));
  const table = region.getByRole("table");
  expect(region.getByRole("note")).toHaveTextContent("Other player");
  expect(table).toHaveTextContent("May not qualify");
  expect(table).toHaveTextContent("Provisional 3–5");
  expect(table).toHaveTextContent("Possible 2–3");
  fireEvent.click(region.getByRole("button", { name: "River Bell" }));
  expect(open).toHaveBeenCalledWith(
    expect.objectContaining({
      request: data.request,
      view: "players",
      generation: data.generation,
      drill: 5,
    }),
  );
  fireEvent.click(region.getByRole("button", { name: "1. defenses · 31" }));
  expect(open).toHaveBeenLastCalledWith(
    expect.objectContaining({ view: "defenses", request: data.request }),
  );
  fireEvent.click(region.getByRole("button", { name: "Next" }));
  expect(page).toHaveBeenCalledWith(
    expect.objectContaining({
      request: data.request,
      generation: data.generation,
      offset: 10,
    }),
  );
  for (const fmt of ["csv", "txt", "json"] as const) {
    const text = report(data, fmt);
    for (const expected of [
      "fixture-42",
      "def_rating",
      "seasons",
      "Disputed fifth place",
      "Other player",
      "River Bell",
      "verified_rank",
    ])
      expect(text).toContain(expected);
  }
});
