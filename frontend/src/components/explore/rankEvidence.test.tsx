import { fireEvent, render } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import "../../test/singleFixture";
import { ranking } from "../../test/rankSamples";
import type { GameResult } from "../../api/search";
import type { StudyResult } from "../../api/study";
import Board from "./Board";
import Research from "./Research";
import { answerFor } from "./answer";

function ranked(top: number) {
  const [g, s] = ranking();
  g.request.group_by = "player";
  g.request.limit = top;
  g.qualified_group_count = 52;
  s.request.stages[0].rank!.top = top;
  for (const r of [g, s]) {
    r.rows.length = r.group_count = top;
    r.has_more = false;
  }
  Object.assign(s.stages[0], {
    notes: [],
    groups: top,
    excluded: { below_cutoff: 52 - top, undefined_rank: 0 },
  });
  Object.assign(s, {
    definition_version: "2",
    drill: null,
    support: null,
    unmatched: {},
  });
  return [g, s] as const;
}
it("keeps the original rank and tie evidence attached to the row, never to its visible index", () => {
  for (const r of ranked(2)) {
    const [first, other] = r.rows;
    r.rows.reverse();
    const a = answerFor(r);
    expect(a.standings?.get(first)).toMatchObject({
      position: 1,
      tied: 1,
      certain: true,
      tiesCertain: true,
    });
    expect(a.standings?.get(other)?.position).toBe(2);
    expect(a.standings?.get(first)?.x).toBe(a.locate(first));
    expect(a.standings?.has({ ...other, rank: 1 })).toBe(false);
    r.rows.copyWithin(0, 1);
    const duplicate = answerFor(r);
    expect(duplicate.standings).toBeUndefined();
    expect(duplicate.ranking).toBeUndefined();
  }
});

function mount(result: GameResult | StudyResult) {
  const props = {
    save: vi.fn(),
    bookmarked: false,
    manage: null,
    edit: vi.fn(),
    ask: vi.fn(),
    refresh: vi.fn(),
    apply: vi.fn(),
    steps: [],
    wording: "Ranking",
    onPage: vi.fn(),
    onOpen: vi.fn(),
  };
  return render(
    "view" in result ? (
      <Research {...props} result={result} />
    ) : (
      <Board {...props} result={result} />
    ),
  );
}

it.each([1, 2])(
  "keeps ranked game files independent of summary bars for the top %i",
  (top) => {
    const calls = vi.fn(() => new Promise(() => {}));
    vi.stubGlobal("fetch", calls);
    for (const r of [...ranked(top)].reverse()) {
      const a = answerFor(r);
      expect(a.ranking).toBeDefined();
      expect(!!a.ranking?.chart).toBe(top > 1);
      const ui = mount(r);
      expect(ui.getByRole("button", { name: "Show chart" })).toBeVisible();
      if (top > 1) {
        fireEvent.click(ui.getByRole("button", { name: "Show chart" }));
        expect(ui.getByRole("button", { name: "Trend" })).toBeVisible();
        expect(ui.getByRole("button", { name: "Distribution" })).toBeVisible();
        fireEvent.click(ui.getByRole("button", { name: "Hide chart" }));
      }
      fireEvent.click(ui.getByRole("button", { name: "Share" }));
      const options = ui.getByLabelText("Include").querySelectorAll("option");
      expect([...options].slice(1).map((o) => o.textContent)).toEqual(
        ["Pat Moss · Game log", "Bonnie Foil · Game log"].slice(0, top),
      );
      expect(calls).not.toHaveBeenCalled();
      ui.unmount();
    }
  },
);

it("does not turn a page of standings into a complete evidence selection", () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => new Promise(() => {})),
  );
  for (const r of ranked(2)) {
    r.has_more = true;
    r.group_count = 4;
    const ui = mount(r);
    fireEvent.click(ui.getByRole("button", { name: "Share" }));
    expect(ui.queryByLabelText("Include")).toBeNull();
    ui.unmount();
  }
});

it("requires a pinned generation, unique original drills and dated samples", () => {
  for (const r of ranked(2)) {
    expect(answerFor(r).rankedSamples?.map((x) => x.drill)).toEqual([0, 1]);
    const unpinned = { ...r, generation: "" };
    expect(answerFor(unpinned).rankedSamples).toBeUndefined();
    const repeated = structuredClone(r);
    repeated.rows[1].drill_index = 0;
    expect(answerFor(repeated).rankedSamples).toBeUndefined();
    repeated.rows[1].drill_index = repeated.group_count;
    expect(answerFor(repeated).rankedSamples).toBeUndefined();
    if ("view" in r) r.rows[1].values.first_date = null;
    else Object.assign(r.rows[1].sample, { start_date: null });
    expect(answerFor(r).rankedSamples?.map((x) => x.drill) ?? []).not.toContain(
      1,
    );
  }
});

it("keeps a real one-game file even when the sample cannot establish a trend", () => {
  for (const r of ranked(1)) {
    const row = r.rows[0];
    if ("sample" in row)
      Object.assign(row.sample, {
        games: 1,
        performances: 1,
        total: 23,
        end_date: row.sample.start_date,
      });
    else
      Object.assign(row.values, { games: 1, last_date: row.values.first_date });
    const ui = mount(r);
    expect(ui.queryByRole("button", { name: "Show chart" })).toBeNull();
    fireEvent.click(ui.getByRole("button", { name: "Share" }));
    expect(ui.getByLabelText("Include")).toHaveTextContent(
      "Pat Moss · Game log",
    );
    ui.unmount();
  }
});

it.each(["bench", "game", "team", "total"] as const)(
  "doesn't turn contradictory %s rank evidence into a new winner",
  (mode) => {
    const [g, s] = ranking(mode);
    g.request.rank = "asc";
    s.request.stages[0].rank!.order = "asc";
    s.stages[0].notes = [];
    s.unmatched = {};
    for (const r of [g, s]) {
      r.rows.reverse(); // client order alone must not drive detection
      const ui = mount(r);
      const card = ui.container.querySelector(".answerCard")!;
      expect(card).toHaveTextContent(/cannot verify the order/i);
      expect(card).not.toHaveTextContent(
        /#1|first place|\bled\b|least|fewest|1st|lowest/i,
      );
      expect(ui.queryByRole("button", { name: "Show chart" })).toBeNull();
      expect(ui.container.querySelector("table")).toBeTruthy();
      ui.unmount();
    }
  },
);

it("uses the verified global lead on later pages without treating it as a visible sample", () => {
  const [, s] = ranked(2);
  s.offset = 1;
  s.page_size = 1;
  const first = s.rows.shift()!;
  s.leaders = [first];
  const a = answerFor(s);
  expect(a.ranking?.entries[0].x.name).toBe("Pat Moss");
  expect(a.ranking?.chart).toBeUndefined();
  expect(a.locate(first)).toBeUndefined();
  expect(a.locate(s.rows[0])?.drill).toBe(1);
  for (const problem of ["score", "rank", "tie", "certainty"]) {
    const leader = structuredClone(first);
    if (problem === "score") leader.values.avg_pts = 3;
    if (problem === "rank") leader.evidence.verified_rank = 2;
    if (problem === "tie") leader.evidence.verified_tied = 2;
    if (problem === "certainty")
      leader.evidence.uncertain_measures = ["avg_pts"];
    const ui = mount({ ...s, leaders: [leader] });
    const card = ui.container.querySelector(".answerCard")!;
    expect(card, problem).toHaveTextContent(/cannot verify/i);
    expect(card, problem).not.toHaveTextContent(
      /#1|Pat Moss|first place|\bled\b|Rank 1/,
    );
    ui.unmount();
  }
});

it.each([false, true])(
  "retains a separately attested first place across pages on a partial field (settled %s)",
  (secure) => {
    const [, s] = ranked(2);
    delete s.request.stages[0].rank!.top;
    s.offset = s.page_size = 1;
    const lead = s.rows.shift()!,
      last = s.rows[0];
    s.leaders = [lead];
    s.complete = s.stages[0].complete = false;
    s.rank_complete = s.stages[0].rank_complete = secure;
    s.stages[0].excluded = { unresolved: 1 };
    last.evidence.uncertain_measures = ["games"];
    last.evidence.value_ranges = { games: [8, 9] };
    if (!secure) {
      for (const x of [lead, last]) {
        x.evidence.position_complete = x.evidence.ties_complete = false;
        x.evidence.rank_range = [1, 2];
        x.rank = x.tied = null;
      }
      last.evidence.value_ranges.avg_pts = [19, 25];
      last.evidence.uncertain_measures.push("avg_pts");
      last.values.avg_pts = null;
    }
    const a = answerFor(s);
    expect(a.ranking?.partial?.confirmed).toBe(secure);
    expect(a.ranking?.entries[0].x.name).toBe("Pat Moss");
    expect(a.ranking?.chart).toBeUndefined();
    expect(a.locate(lead)).toBeUndefined();
    expect(a.locate(last)?.drill).toBe(1);
    const ui = mount(s);
    const card = ui.container.querySelector(".answerCard")!;
    expect(card).toHaveTextContent(/Pat Moss.*23.0.*PPG/i);
    expect(card).toHaveTextContent(
      secure ? /first place confirmed/i : /provisional rank 1–2/i,
    );
    expect(card).not.toHaveTextContent(/see the table for ranked results/i);
    expect(a.ranking?.story).toMatch(
      secure
        ? /led players off the bench/i
        : /highest PPG off the bench, from verified games only/i,
    );
    if (!secure)
      expect(card).not.toHaveTextContent(
        /first place confirmed|led the|winner/i,
      );
    ui.unmount();
    for (const fault of [
      "rank",
      "boundary",
      "many",
      "generation",
      "qualification",
      "conflict",
      "stage",
    ]) {
      const t = structuredClone(s);
      if (fault === "rank") t.leaders![0].evidence.verified_rank = 2;
      if (fault === "boundary") t.offset = 4;
      if (fault === "many") t.leaders!.push(structuredClone(lead));
      if (fault === "generation") t.generation = "";
      if (fault === "qualification")
        t.leaders![0].evidence.eligibility_complete = false;
      if (fault === "stage") t.stages[0].rank_complete = !secure;
      if (fault === "conflict") {
        t.rows[0].values.avg_pts = 44;
        t.rows[0].evidence.uncertain_measures = [];
        t.rows[0].evidence.value_ranges = {};
      }
      expect(answerFor(t).ranking, fault).toBeUndefined();
    }
  },
);
