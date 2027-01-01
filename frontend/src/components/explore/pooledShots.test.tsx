import Research from "./Research";
import { vi } from "vitest";
import { expect, it } from "vitest";
import { render } from "@testing-library/react";
import type { StudyResult, SummaryStage, GameStage } from "../../api/study";
import { planStudy } from "./presentation";
import StudyHeadline from "./StudyHeadline";
import { evidence } from "./evidence";
import { copyCard } from "./snapshot";

// Intentionally misleading formula IDs and labels. The rate is defined
// only by the source totals, the reduction and their numeric relationship.
function pool() {
  const source: GameStage = {
    kind: "games",
    name: "a",
    season: "2024-25",
    season_type: "Regular Season",
    subject: "team",
    by: ["team", "venue"],
    opponent_ids: [1610612748],
    measures: ["total_ftm", "total_fta"],
  };
  const grouped: SummaryStage = {
    kind: "summary",
    name: "b",
    source: "a",
    by: ["venue"],
    metrics: [
      { id: "shots", op: "sum", column: "total_fta" },
      { id: "team", op: "sum", column: "games" },
      { id: "out", op: "sum", column: "total_ftm" },
    ],
    compute: [{ id: "pts", op: "ratio", args: ["out", "shots"] }],
  };
  const coverage = {
    complete: true,
    membership_complete: true,
    rank_complete: null,
    additional_possible_groups: 0,
  };
  const row = (
    venue: string,
    games: number,
    made: number,
    attempts: number,
  ) => ({
    keys: { venue },
    labels: { venue },
    values: {
      shots: attempts,
      team: games,
      out: made,
      pts: attempts ? made / attempts : null,
    },
    missing: [],
    context: {},
    evidence: {
      membership_complete: true,
      eligibility_complete: true,
      uncertain_measures: [],
      value_ranges: {},
    },
    rate_inputs: {},
    rank: null,
    tied: null,
  });
  const column = (unit: string) => ({
    unit,
    dimension: unit,
    precision: 4,
    label: "Games",
  });
  const r = {
    request: { version: "2", stages: [source, grouped] },
    generation: "g",
    definition_version: "2",
    cutoff: "2025-04-13",
    view: "b",
    stages: [source, grouped].map((s, i) => ({
      ...coverage,
      kind: s.kind,
      name: s.name,
      parents: i ? ["a"] : [],
      keys: s.by,
      groups: i ? 3 : 7,
      inputs: i ? 3 : 7,
      cutoff: i ? null : "2025-04-13",
      notes: [],
      excluded: {},
    })),
    group_count: 3,
    offset: 0,
    page_size: 25,
    has_more: false,
    drill: null,
    support: null,
    notes: [],
    unmatched: {},
    withheld: [],
    possible_entrants: [],
    ...coverage,
    columns: {
      shots: column("FTA"),
      team: column("games"),
      out: column("FTM"),
      pts: { ...column("FTM/FTA"), denominator: "shots" },
    },
    rows: [
      row("home", 5, 18, 20),
      row("neutral", 1, 0, 0),
      row("away", 4, 10, 17),
    ],
  } as unknown as StudyResult;
  return { r, source, grouped };
}
it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "labels the subject of a pooled rate and the right side's venue in %s and Share",
  (style) => {
    const { r } = pool();
    const plan = planStudy(r);
    const { container } = render(
      <StudyHeadline plan={plan} result={r} wording="hidden" style={style} />,
    );
    for (const node of [container, copyCard(container)]) {
      expect(node).toHaveTextContent(/Miami Heat/);
      expect(node).toHaveTextContent(/opponent/i);
      expect(node).toHaveTextContent(/FT%/);
      expect(node).toHaveTextContent(
        /MIA (at home|home).*58\.8%.*MIA (on the road|road).*90\.0%.*Neutral/i,
      );
      expect(node).toHaveTextContent(/10 FTM \/ 17 FTA/);
      expect(node).toHaveTextContent(/No attempts/i);
      expect(node).not.toHaveTextContent(/groups|0\.588|out|pts\s*9/i);
    }
    if (style === "Comparison") {
      const bars = container.querySelectorAll<HTMLElement>(".barTrack span");
      expect(bars.length).toBe(2);
      expect(parseFloat(bars[0].style.width)).toBeCloseTo(1000 / 17);
      expect(bars[1].style.width).toBe("90%");
    }
    const { grid, wording } = evidence(r, undefined, plan);
    expect(grid.columns.map((c) => c.name)).toEqual([
      "MIA venue",
      "GP",
      "FT%",
      "FTM",
      "FTA",
    ]);
    expect(grid.rows[0]).toEqual([
      "MIA road",
      "5",
      "90.0%\n18 FTM / 20 FTA",
      "18",
      "20",
    ]);
    expect(wording).toMatch(/Miami Heat/);
    expect(plan.answer.measures.map((c) => c.metric)).toEqual(["ft_pct"]);
    expect(plan.answer.rows[2].values.pts.raw).toBe(10 / 17);
    expect(plan.answer.listing?.chart?.map((x) => x.drill)).toEqual([2, 0, 1]);
  },
);
it("identifies a one-game comparison sample without reading the neutral row as a road game", () => {
  const { r } = pool();
  r.rows[0].values.team = 1;
  expect(planStudy(r).answer.listing?.line(3)).toBe(
    "Opponents went 18 for 20 from the line in the only qualifying MIA road game.",
  );
});

it("keeps the shooting team's own venue, including a true zero", () => {
  const { r, source } = pool();
  source.team_ids = source.opponent_ids;
  delete source.opponent_ids;
  Object.assign(r.rows[0].values, { out: 0, pts: 0 });
  const p = planStudy(r);
  expect(p.answer.rows[0].name).toBe("MIA home");
  expect(p.answer.rows[0].values.pts.text).toBe("0.0%");
  expect(p.standalone).not.toMatch(/opponents/i);
});
it.each([
  "source",
  "population",
  "completeness",
  "rate",
  "weight",
  "pair",
  "duplicate",
  "drill",
  "position",
  "dependencies",
  "inputs",
  "clock",
  "formula",
  "generation",
  "limit",
  "support",
])("cannot assign shooting semantics to inconsistent %s", (fault) => {
  const { r, source, grouped } = pool();
  if (fault === "source") source.measures[0] = "avg_ftm";
  if (fault === "population") source.opponent_ids!.push(1610612752);
  if (fault === "completeness") r.stages[0].membership_complete = false;
  if (fault === "rate") r.rows[2].values.pts = 0.588;
  if (fault === "weight") grouped.metrics[0].weight = "equal";
  if (fault === "pair") grouped.metrics[0].column = "total_fga";
  if (fault === "duplicate") r.rows[2].keys.venue = "home";
  if (fault === "inputs") r.rows[0].values.shots = 17;
  if (fault === "drill") r.rows[2].drill_index = 1;
  if (fault === "position") r.rows[0].drill_index = 3;
  if (fault === "dependencies")
    r.rows[0].evidence!.outcomes = [r.rows[0].values];
  if (fault === "clock") source.window = { mode: "first", size: 4 };
  if (fault === "formula") grouped.compute![0].op = "change";
  if (fault === "generation") r.generation = "";
  if (fault === "limit") r.has_more = true;
  if (fault === "support") r.drill = 0;
  expect(planStudy(r).answer.listing).toBeUndefined();
});

function openPool() {
  const { r } = pool();
  r.drill = 2;
  r.rows = [r.rows[2]];
  const games = [1, 2, 3, 4].map((i) => ({
    stage: "a",
    game: {
      game_id: "002240000" + i,
      game_date: "2025-01-0" + i,
      team_id: 1610612738,
      team_abbr: "BOS",
      opponent_team_id: 1610612748,
      opponent_team_abbr: "MIA",
      venue: "away",
      wl: "L" as const,
      pts: 100,
      ast: 30,
      reb: 40,
      stats: {
        ftm: i,
        fta: i === 1 ? 5 : 4,
        team_pts: 100,
        opp_pts: 112,
        season: "2024-25",
      },
    },
  }));
  r.support = {
    records: games,
    count: 4,
    linked_groups: 1,
    links: [{ stage: "a", row: r.rows[0] }],
  };
  return r;
}
it("keeps the named venue on the opened sample and identifies the shooting team for every selected game", () => {
  const r = openPool();
  const plan = planStudy(r);
  const { container } = render(
    <StudyHeadline plan={plan} result={r} wording="" style="Classic" />,
  );
  expect(container).toHaveTextContent(
    /MIA home.*58\.8%.*4 games.*10 FTM \/ 17 FTA/,
  );
  expect(container).not.toHaveTextContent(/0\.588|away|group/i);
  const selected = {
    ...r,
    support: { ...r.support!, records: r.support!.records.slice(1, 3) },
  };
  const { grid, wording } = evidence(selected, undefined, plan);
  expect(wording).toMatch(/MIA home/);
  expect(grid.rows).toHaveLength(2);
  expect(grid.rows[0]).toContain("BOS @ MIA");
  expect(grid.columns.slice(0, 4).map((x) => x.name)).toEqual([
    "Date",
    "Matchup",
    "Result",
    "FT%",
  ]);
});
it.each([
  "id",
  "count",
  "venue",
  "direction",
  "made",
  "edition",
  "credit",
  "team",
  "cutoff",
  "filter",
  "threshold",
  "shown",
  "nested",
  "opponent",
  "stage",
])("falls back if a supporting %s contradicts the shooting sample", (issue) => {
  const r = openPool(),
    support = r.support!,
    item = support.records[0],
    g = item.game!;
  if (issue === "id") g.game_id = support.records[1].game!.game_id;
  if (issue === "count") support.count = 6;
  if (issue === "venue") g.venue = "home";
  if (issue === "direction") g.team_id = g.opponent_team_id;
  if (issue === "made") g.stats!.ftm = 2;
  if (issue === "edition") r.generation = "";
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  if (issue === "team") g.team_abbr = "MIA";
  if (issue === "opponent") g.opponent_team_abbr = "HOU";
  if (issue === "cutoff") g.game_date = "2026-01-02";
  if (issue === "nested") item.rating = r.rows[0];
  if (issue === "shown") g.stats!.ft_pct = 1;
  if (issue === "threshold")
    s.steps = [{ stat: "fta", min_value: 4, strict_min: true }];
  if (issue === "filter") {
    s.steps = [{ stat: "fta", min_value: 4 }];
    g.stats!.fta = 6;
    support.records[1].game!.stats!.fta = 3;
  }
  if (issue === "credit") g.stats!.fta = null;
  if (issue === "stage") item.stage = "b";
  expect(planStudy(r).answer.listing).toBeUndefined();
});

it("retains dates and says whose appearance filter applies when the venue belongs to the other team", () => {
  const { r, source } = pool();
  source.start_date = "2024-12-01";
  source.end_date = "2024-12-31";
  source.steps = [{ wl: "W" }, { stat: "fta", min_value: 2 }];
  // No contradictory zero-attempt sample for this threshold.
  r.rows.splice(1, 1);
  r.group_count = r.stages[1].groups = r.stages[1].inputs = 2;
  const p = planStudy(r);
  expect(p.answer.layout).toBe("listing");
  const { container } = render(
    <StudyHeadline result={r} plan={p} style="Classic" wording="" />,
  );
  for (const v of [
    container.textContent,
    p.standalone,
    evidence(r, undefined, p).wording,
  ]) {
    expect(v).toMatch(/Dec.*2024/i);
    expect(v).toMatch(/Opponents.*wins.*2\+\s*FTA/i);
  }
});

it("explains an edge too small for the display labels", () => {
  const { r } = pool();
  Object.assign(r.rows[2].values, {
    team: 107,
    out: 1627,
    shots: 3575,
    pts: 1627 / 3575,
  });
  Object.assign(r.rows[0].values, {
    team: 111,
    out: 1561,
    shots: 3430,
    pts: 1561 / 3430,
  });
  const a = planStudy(r).answer;
  expect(a.listing?.line(3)).toMatch(/before rounding/i);
});
function research(r: StudyResult) {
  return render(
    <Research
      result={r}
      wording=""
      steps={[]}
      onOpen={vi.fn()}
      onPage={vi.fn()}
      ask={vi.fn()}
      apply={vi.fn()}
      edit={vi.fn()}
      save={vi.fn()}
      bookmarked={false}
      manage={null}
    />,
  );
}

it("announces and exports the basketball sort heading, keeping the original sort key", () => {
  const { r } = pool();
  const a = research(r);
  for (const column of ["GP", "FT%", "FTM", "FTA"])
    expect(a.getByRole("button", { name: "Sort by " + column })).toBeEnabled();
  const sorted = {
    ...r,
    order_by: "-shots",
    rows: r.rows.map((row, i) => ({ ...row, drill_index: i })).reverse(),
  };
  const { label } = evidence(sorted, undefined, planStudy(r));
  expect(label).toContain("Sorted by FTA ↓");
});

it("shows the shot rate and credits in an inspected record without formula names", () => {
  const { container } = research(openPool());
  const row = container.querySelector('[data-record="0"]')!;
  expect(row).toHaveTextContent(/20\.0% FT%.*1 FTM.*5 FTA/);
  expect(row).not.toHaveTextContent(/BOSa/i);
});
