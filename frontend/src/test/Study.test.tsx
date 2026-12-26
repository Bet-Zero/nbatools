import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { seasonIdentities } from "../api/client";
import type { StudyResult, StudyRequest } from "../api/study";
import { examples, newStudy } from "../components/study/examples";
import StudyBuilder from "../components/study/StudyBuilder";
import StudyAnswer from "../components/study/StudyAnswer";
import SourceRecord from "../components/study/SourceRecord";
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
  seasonIdentities: vi.fn(() => new Promise(() => {})),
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
it("loads names on opening a sample’s filters and retains edits across step toggles", async () => {
  vi.mocked(seasonIdentities).mockClear();
  render(<StudyBuilder initial={newStudy(repeat)} busy={false} onSearch={vi.fn()} onEdit={vi.fn()} />);
  expect(seasonIdentities).not.toHaveBeenCalled();
  const toggle = screen.getByText("qualifiers", { selector: "summary span" });
  fireEvent.click(toggle);
  const step = within(toggle.closest("details")!);
  const field = await step.findByLabelText("Step name");
  expect(field).toHaveValue("qualifiers");
  expect(seasonIdentities).not.toHaveBeenCalled();
  fireEvent.click(step.getByText("Players, teams and game filters"));
  await waitFor(() =>
    expect(seasonIdentities).toHaveBeenCalledExactlyOnceWith("2018-19", "Regular Season"),
  );
  fireEvent.change(field, { target: { value: "qualified_years" } });
  fireEvent.click(toggle);
  fireEvent.click(toggle);
  expect(step.getByLabelText("Step name")).toHaveValue("qualified_years");
  expect(step.getByLabelText("Step name")).toBeVisible();
  expect(seasonIdentities).toHaveBeenCalledTimes(1);
});

it("keeps earlier rank, sample, threshold and changed step names editable", async () => {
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
  fireEvent.click(screen.getByText("defenses", { selector: "summary span" }));
  fireEvent.change(await screen.findByDisplayValue("defenses"), {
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
it("keeps settled membership distinct from uncertain values, positions and ties", () => {
  const data = response();
  data.request.stages.at(-1)!.rank = { column: "seasons", order: "desc", top: 1 };
  data.membership_complete = true;
  data.possible_entrants = [];
  const props = { onOpen: vi.fn(), onPage: vi.fn() };
  const { rerender } = render(<StudyAnswer result={data} {...props} />);
  expect(screen.getByLabelText("Analysis result")).toHaveTextContent("Top rank with ties");
  expect(screen.getByRole("note")).toHaveTextContent(
    "Membership confirmed. Ranks or ties may change.",
  );
  rerender(<StudyAnswer result={{ ...data, rank_complete: null }} {...props} />);
  expect(screen.getByRole("note")).toHaveTextContent(
    "Membership confirmed. Check the marked values.",
  );
});
it("presents a bounded missing credit without substituting an endpoint or position", () => {
  const data = response();
  const row = data.rows[0];
  row.values.seasons = null;
  data.columns.efg_pct = {
    label: "eFG%",
    unit: "fraction",
    precision: 2,
    dimension: "efg_pct",
  };
  row.values.efg_pct = null;
  row.rate_inputs.efg_pct = [18.5, null];
  row.evidence.rate_ranges = { efg_pct: [null, [31, 32]] };
  row.missing = ["seasons", "efg_pct"];
  row.evidence.verified_rank = null;
  row.evidence.verified_tied = null;
  render(<StudyAnswer result={data} onOpen={vi.fn()} onPage={vi.fn()} />);
  const table = screen.getByRole("table");
  expect(table).toHaveTextContent("Possible rank 3–5");
  expect(table).toHaveTextContent("No exact value");
  expect(table).toHaveTextContent("Within 2–3");
  expect(table).toHaveTextContent("18.5 / 31–32");
  expect(table).not.toHaveTextContent("? / ?");
  expect(report(data, "csv")).toContain("minimum.seasons");
  expect(report(data, "txt")).toContain("maximum.seasons 3");
  expect(report(data, "txt")).toContain("worst_position 5");
  expect(report(data, "txt")).not.toContain("verified_position ");
  expect(JSON.parse(report(data, "json")).result.rows[0].values.seasons).toBeNull();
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

it("keeps quarter units and separate minimums when editing a period and changing the source", () => {
  const onSearch = vi.fn(),
    onEdit = vi.fn();
  render(
    <StudyBuilder
      initial={newStudy("Fourth-quarter bench scoring in road wins")}
      busy={false}
      onSearch={onSearch}
      onEdit={onEdit}
    />,
  );
  const form = within(screen.getByRole("form", { name: "Analysis builder" }));
  const record = form.getByLabelText("Record type");
  expect(record).toHaveValue("Q4");
  expect(form.getByLabelText("Rank by")).toHaveDisplayValue(
    "Points per quarter",
  );
  expect(
    form.getByText(/Top 5 ranks with ties · Points per quarter/),
  ).toBeVisible();
  fireEvent.change(record, { target: { value: "halves" } });
  expect(form.getByLabelText("Rank by")).toHaveDisplayValue("Points per half");
  fireEvent.click(form.getByText("Run analysis"));
  expect(onSearch.mock.calls[0][0].stages[0]).toMatchObject({
    period: "halves",
    by: ["player", "period"],
    minimums: [{ minimum: 15, by: ["player", "period"] }],
  });
  fireEvent.change(record, { target: { value: "game" } });
  fireEvent.click(form.getByText("Run analysis"));
  expect(form.getByRole("alert")).toHaveTextContent("Full-game points");
  expect(onSearch).toHaveBeenCalledTimes(1);
  expect(onEdit).toHaveBeenCalledTimes(2);
});

it("keeps verified shot scope editable and prevents attributing misses to passers", () => {
  const onSearch = vi.fn();
  render(
    <StudyBuilder
      initial={newStudy("Corner threes · rebuilt sample")}
      busy={false}
      onSearch={onSearch}
      onEdit={vi.fn()}
    />,
  );
  const form = within(screen.getByRole("form", { name: "Analysis builder" }));
  fireEvent.change(form.getByLabelText("Shot period"), {
    target: { value: "OT" },
  });
  fireEvent.change(form.getByLabelText("Shot selection"), {
    target: { value: "left_corner" },
  });
  fireEvent.click(form.getByLabelText("Clutch shots only"));
  expect(form.getByText(/5:00 or less left/)).toHaveTextContent(
    "five points or less immediately before the action",
  );
  fireEvent.change(form.getByLabelText("Credited passer"), {
    target: { value: "12345" },
  });
  fireEvent.click(form.getByText("Run analysis"));
  expect(form.getByRole("alert")).toHaveTextContent("makes only");
  expect(onSearch).not.toHaveBeenCalled();
  for (const value of ["total_fg3a", "fg3_pct"])
    fireEvent.click(
      form.getByRole("button", { name: "Remove " + value + " from Measures" }),
    );
  fireEvent.click(form.getByText("Run analysis"));
  expect(onSearch.mock.calls[0][0].stages[0]).toMatchObject({
    basis: "shots",
    shots: {
      zone: "left_corner",
      period: "OT",
      assisted_by: [12345],
      clutch: true,
    },
    measures: ["total_fg3m", "total_assisted_fgm"],
  });
});

it("rejects unknown record sources and unsafe or unsupported embedded shot settings", () => {
  const q = newStudy("Corner threes · rebuilt sample");
  for (const change of [
    { basis: "personal" },
    { period: "OT" },
    { basis: "game" },
    { game_ids: undefined },
    { shots: { zone: "rim" } },
    { shots: { clutch: 1 } },
    { shots: { period: "H3" } },
    { shots: { assisted_by: [2, 2] } },
    { shots: { file: "other.csv" } },
  ]) {
    expect(
      validRequest({ ...q, stages: [{ ...q.stages[0], ...change }] }),
    ).toBe(false);
  }
});

it("shows period and final scores separately and exports the inspected zero with IDs", () => {
  const data = response(newStudy("Team scoring leaders by quarter"));
  const game = {
    game_id: "0022400111",
    game_date: "2024-10-31",
    team_id: 2,
    opponent_team_id: 3,
    team_abbr: "A",
    opponent_team_abbr: "B",
    wl: "W" as const,
    venue: "home",
    pts: 0,
    ast: 0,
    reb: 8,
    stats: {
      period: "Q3",
      period_result: "L",
      team_pts: 0,
      opp_pts: 10,
      final_team_pts: 109,
      final_opp_pts: 94,
      fgm: 0,
      fga: 4,
    },
  };
  data.columns = {
    avg_pts: {
      label: "Points per Q",
      dimension: "PTS/Q",
      unit: "PTS/Q",
      precision: 2,
    },
  };
  data.rows[0].values = { avg_pts: 0 };
  data.rows[0].labels = { team: "A", period: "Q3" };
  data.rows[0].keys = { team: 2, period: "Q3" };
  data.drill = 0;
  data.support = {
    count: 1,
    records: [{ stage: "quarters", game }],
    links: [],
    linked_groups: 0,
  };
  render(<StudyAnswer result={data} onOpen={vi.fn()} onPage={vi.fn()} />);
  const record = screen.getByRole("article");
  expect(record).toHaveTextContent("Q3 L · 0–10 · Final W · 109–94");
  expect(record).toHaveTextContent("0 PTS · 8 REB · 0 AST · 0/4 FG");
  expect(report(data, "csv")).toContain("stats.period_result");
  expect(report(data, "txt")).toContain("stats.fgm 0");
  expect(
    JSON.parse(report(data, "json")).result.support.records[0].game,
  ).toEqual(game);
});

it("presents overtime actions, passer identities, order and scores through export and inspection", () => {
  const data = response(
    newStudy("Assisted corner threes by pair · rebuilt sample"),
  );
  data.columns = {
    total_fg3m: {
      label: "Threes",
      dimension: "3PM",
      unit: "3PM",
      precision: 0,
    },
  };
  data.rows[0].values = { total_fg3m: 1 };
  data.rows[0].labels = { player: "River Bell", passer: "Quinn Ash" };
  data.rows[0].keys = { player: 7, passer: 42 };
  data.drill = 0;
  data.support = {
    count: 1,
    records: [
      {
        stage: "pairs",
        game: {
          game_id: "0022500726",
          game_date: "2026-02-04",
          team_id: 2,
          opponent_team_id: 3,
          team_abbr: "A",
          opponent_team_abbr: "B",
          wl: "L",
          venue: "away",
          pts: 3,
          ast: null,
          reb: null,
          player_id: 7,
          player_name: "River Bell",
          stats: { pts: 3, fgm: 1 },
        },
        action: {
          action_number: 802,
          source_order_number: 803600,
          period: 6,
          clock_seconds_remaining: 64.2,
          team_id: 2,
          player_id: 7,
          player_name: "Bell",
          action_type: "3pt",
          before_score_home: 112,
          before_score_away: 107,
          score_home: 112,
          score_away: 110,
          area: "Left Corner 3",
          passer_id: 42,
          passer_name: "Quinn Ash",
          pts: 3,
          fgm: true,
          fg3m: true,
        },
        context: { sample_pts: 6 },
      },
    ],
    links: [],
    linked_groups: 0,
  };
  render(<StudyAnswer result={data} onOpen={vi.fn()} onPage={vi.fn()} />);
  const record = screen.getByRole("article");
  expect(record).toHaveTextContent("OT2 · 1:04.20 left · Left Corner 3 made");
  expect(record).toHaveTextContent("Assisted by Quinn Ash");
  expect(record).toHaveTextContent("Before play · Home 112–107 away");
  expect(report(data,"csv")).toContain("action.before_score_away");
  expect(record).toHaveTextContent(
    "Home 112–110 away · Action #802 · Order 803600",
  );
  expect(record).not.toHaveTextContent("REB");
  expect(report(data, "csv")).toContain("action.source_order_number");
  expect(report(data, "txt")).toContain("action.passer_id 42");
  expect(
    JSON.parse(report(data, "json")).result.support.records[0].action.period,
  ).toBe(6);
  const play = data.support.records[0];
  const { container } = render(
    <SourceRecord record={play} game={play.game!} compact />,
  );
  expect(container).toHaveTextContent("OT2 · 1:04.20 left · Left Corner 3 made");
  expect(container).toHaveTextContent("Assisted by Quinn Ash");
  expect(container).toHaveTextContent("Before play · Home 112–107 away");
  expect(container).toHaveTextContent("Home 112–110 away · Action #802");
  expect(container.querySelector("details")).toBeNull();
});

it("keeps a disputed sample conditional in details and every export", () => {
  const data = response();
  data.drill = 0;
  data.support = { count: 0, records: [], linked_groups: 0, links: [], scope: "One possible history" };
  data.withheld = [{ keys: { player: 17 }, labels: { player: "Parker Sample" } }];
  data.rows[0].evidence.outcomes = [{ seasons: 2 }, { seasons: 3 }];
  data.rows[0].values.seasons = null;
  render(<StudyAnswer result={data} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getByRole("table")).toHaveTextContent("No exact value");
  expect(screen.getByText("One possible history")).toBeVisible();
  expect(screen.getByText(/Withheld from this calculation · Parker Sample/)).toBeVisible();
  fireEvent.click(screen.getByText("Possible combinations"));
  expect(screen.getByText("Seasons 2")).toBeVisible();
  expect(screen.getByText("Seasons 3")).toBeVisible();
  for (const fmt of ["csv","txt","json"] as const) {
    const text = report(data, fmt);
    expect(text).toContain("One possible history");
    expect(text).toContain("outcomes");
    expect(text).toContain("Parker Sample");
  }
});

it("shows the valid combinations on a single result before opening its records", () => {
  const data = response();
  data.rows[0].values.seasons = null;
  data.rows[0].evidence.outcomes = [{ seasons: 2 }, { seasons: 3 }];
  render(<StudyAnswer result={data} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getByRole("table")).toHaveTextContent("Possible 2 or 3");
  fireEvent.click(screen.getByText("Possible combinations"));
  expect(screen.getByText("Seasons 2")).toBeVisible();
  expect(screen.getByText("Seasons 3")).toBeVisible();
});

it("keeps a study's presentation sort in page links but never applies it as a drill index", () => {
  const data=response(), onOpen=vi.fn(), onPage=vi.fn();
  data.order_by="-seasons";
  data.rows[0].drill_index=9;
  render(<StudyAnswer result={data} onOpen={onOpen} onPage={onPage} tools={content=>content} />);
  const column=screen.getByRole("button",{name:"Sort by Seasons"});
  expect(column.closest("th")).toHaveAttribute("aria-sort","descending");
  fireEvent.click(column);
  expect(onPage).toHaveBeenLastCalledWith(expect.objectContaining({order_by:"seasons",offset:0}));
  fireEvent.click(screen.getByText("Next"));
  expect(onPage).toHaveBeenLastCalledWith(expect.objectContaining({order_by:"-seasons",offset:10}));
  fireEvent.click(screen.getByRole("button",{name:"River Bell"}));
  expect(onOpen.mock.lastCall?.[0]).toMatchObject({drill:9,view:"players"});
  expect(onOpen.mock.lastCall?.[0]).not.toHaveProperty("order_by");
  const link=shareUrl(data);
  expect(sharedPage(new URL(link).hash)).toMatchObject({order_by:"-seasons",offset:5});
  expect(shareUrl({...data,drill:0})).toBe("");
  expect(shareUrl({...data,order_by:"other"})).toBe("");
  expect(report(data,"csv")).toContain("seasons desc");
});
