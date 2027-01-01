import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { GameRequest, GameResult } from "../api/search";
import type {
  GameStage,
  RatingStage,
  Stage,
  StudyRequest,
  StudyResult,
  StudyRow,
  SummaryStage,
} from "../api/study";
import { validDisplayOrder, validGameEvidence } from "../api/searchEvidence";
import { sharedPage, shareUrl, validRequest } from "../lib/answerLink";
import { readDefinition, definitionText } from "../lib/definitionText";
import { report } from "../lib/resultExport";
import {
  describeStage,
  previousFocus,
  shapes,
  studyIdentities,
  studyTitle,
  studyScope,
} from "../lib/studies";
import { parseQuestion, withScope } from "../storage/question";
import { evidence } from "../components/explore/evidence";
import { gameChanges, studyChanges } from "../components/explore/refine";
import { PairEditor } from "../components/explore/PairEditor";
import QuickStudy from "../components/explore/QuickStudy";
import StudyHeadline from "../components/explore/StudyHeadline";
import { studyStory } from "../components/explore/studyStory";

const season = { season: "2025-26", season_type: "Regular Season" as const };
const ratings: RatingStage = {
  ...season,
  kind: "ratings",
  name: "on_court",
  player_ids: [203999],
  measures: ["net_rating"],
};
const rank = { column: "total_ast", order: "desc" as const, focus_id: 1629029 };
const standings: GameStage = {
  ...season,
  kind: "games",
  name: "order",
  by: ["player"],
  measures: ["total_ast"],
  minimums: [{ stat: "games", minimum: 35, by: ["player"] }],
  rank,
};
const teams: GameRequest = {
  ...season,
  subject: "team",
  metric: "win_pct",
  calculation: "record",
  group_by: "team",
  rank: null,
  minimum: 1,
  steps: [],
  matchup: {
    kind: "frequency",
    stat: "reb",
    margin: 10,
    direction: "more",
    denominator: "eligible",
    cuts: [],
  },
};
const study = (...stages: Stage[]): StudyRequest => ({ version: "2", stages });
const games = (name: string, missed: boolean): GameStage => ({
  ...season,
  name,
  kind: "games",
  subject: "team",
  steps: [{ player_id: 1629029, ...(missed && { state: "missed" as const }) }],
  by: ["team", "game"],
  measures: ["games"],
});
const count = (name: string, source: string): SummaryStage => ({
  name,
  source,
  kind: "summary",
  count_empty: true,
  by: [],
  metrics: [{ op: "count", id: "n" }],
});
// Different step names and link order than Interpretation uses. The meaning
// must come from the relation between the two populations and the formula.
const attendance = study(
  games("absent", true),
  count("out", "absent"),
  games("active", false),
  count("in", "active"),
  {
    name: "availability",
    kind: "match",
    left: "out",
    right: "in",
    on: [],
    compute: [
      { id: "sample", op: "sum", args: ["in.n", "out.n"] },
      { id: "rate", op: "share", args: ["out.n", "sample"] },
    ],
    having: [{ column: "sample", op: "gt", value: 0 }],
  },
);

it("checks the four new fields at saved, link and definition boundaries", () => {
  for (const request of [study(ratings), study(standings), attendance, teams]) {
    const result = {
      request,
      cutoff: "2026-04-12",
      generation: "test-a",
      offset: 0,
      page_size: 25,
      ...("stages" in request && {
        view: request.stages.at(-1)!.name,
        rows: [],
      }),
    } as unknown as StudyResult | GameResult;
    expect(validRequest(request)).toBe(true);
    expect(readDefinition(definitionText(request))).toEqual(request);
    expect(sharedPage(new URL(shareUrl(result)).hash)?.request).toEqual(
      request,
    );
    const saved = withScope({ query: "An explicit 2025–26 question" }, result);
    expect(parseQuestion(JSON.parse(JSON.stringify(saved)))?.request).toEqual(
      request,
    );
    expect(withScope({ query: "This season" }, result).request).toBeUndefined();
  }
  expect(shapes([ratings]).get(ratings.name)?.keys).toEqual([
    "season",
    "player",
  ]);
  expect(describeStage(standings)).toContain("Rank among all qualifiers");
  expect(describeStage(count("total", "active"))).toContain("empty sample");
});

it("rejects malformed or unsupported rating filters, counts, team frequencies and rank scopes", () => {
  const summary = count("summary", "order");
  const bad: unknown[] = [
    ...[
      null,
      0,
      "203999",
      [],
      [0],
      [1, 1],
      [2.1],
      [2147483648],
      Array.from({ length: 65 }, (_, i) => i + 1),
    ].map((player_ids) => ({
      ...study(),
      stages: [{ ...ratings, player_ids }],
    })),
    study({ ...ratings, measures: ["pace"] }),
    study({ ...ratings, measures: ["net_rating", "net_rating"] }),
    study({ ...ratings, end_season: "2024-25" }),
    study(standings, summary),
    ...[
      { by: ["player"] },
      { count_empty: "true" },
      { metrics: [{ op: "sum", id: "n", column: "total_ast" }] },
      { metrics: [{ op: "distinct", id: "n", column: "team" }] },
      { metrics: [{ op: "count", id: "n", weight: "games" }] },
      {
        metrics: [
          { op: "count", id: "n" },
          { op: "count", id: "n" },
        ],
      },
    ].map((change) => ({
      version: "2",
      stages: [
        { ...standings, rank: undefined },
        { ...summary, ...change },
      ],
    })),
    ...[
      { top: 1 },
      { within: ["player"] },
      { within: ["season"] },
      { column: "avg_pts" },
      { weight: "games" },
      { focus_id: 0 },
      { focus_id: 1.2 },
      { percentile: true, weight: "unknown" },
      { focus_id: "7" },
      { focus_id: 2147483648 },
    ].map((change) => ({
      version: "2",
      stages: [{ ...standings, rank: { ...rank, ...change } }],
    })),
    study({ ...standings, player_ids: [1629029] }),
    study({ ...standings, team_ids: [1] }),
    study({ ...standings, by: ["player", "venue"] }),
    study(
      { ...standings, rank: undefined },
      { ...summary, rank: { ...rank, column: "n" } },
    ),
    study({
      ...ratings,
      rank: { ...rank, column: "net_rating", within: ["season"] },
    }),
    { ...teams, group_by: "player" },
    { ...teams, matchup: { ...teams.matchup, denominator: "all" } },
    { ...teams, matchup: { ...teams.matchup, band: "ast", cuts: [2] } },
    { ...teams, team_ids: [1, 2] },
    { ...teams, steps: [{ wl: "W" }] },
  ];
  for (const request of bad) {
    expect(validRequest(request), JSON.stringify(request)).toBe(false);
    expect(parseQuestion({ request })).toBeNull();
  }
  expect(
    validRequest(
      study(
        { ...standings, rank: undefined },
        {
          ...summary,
          metrics: [{ op: "distinct", id: "people", column: "player" }],
        },
      ),
    ),
  ).toBe(true);
  expect(
    validRequest(
      study({
        ...ratings,
        player_ids: undefined,
        rank: { ...rank, column: "net_rating", within: ["season"] },
      }),
    ),
  ).toBe(true);
  expect(
    validRequest(
      study({
        ...standings,
        by: ["player", "venue"],
        rank: { ...rank, within: ["venue"] },
      }),
    ),
  ).toBe(true);
});

it("keeps a selected player when editing a rating and preserves the full ranked population", () => {
  const apply = vi.fn();
  const props = { apply, edit: vi.fn(), cancel: vi.fn() };
  const { unmount } = render(
    <QuickStudy initial={study(ratings)} view={ratings.name} {...props} />,
  );
  fireEvent.click(screen.getByText("Defensive rating"));
  fireEvent.click(screen.getByText("Update answer"));
  expect(apply).toHaveBeenCalledWith(
    study({ ...ratings, measures: ["def_rating"] }),
  );
  unmount();
  render(
    <QuickStudy initial={study(standings)} view={standings.name} {...props} />,
  );
  expect(screen.queryByLabelText(/Rank cutoff/)).toBeNull();
  fireEvent.change(screen.getByLabelText(/Minimum Games/), {
    target: { value: "40" },
  });
  fireEvent.click(screen.getByText("Update answer"));
  expect(apply).toHaveBeenLastCalledWith(
    study({
      ...standings,
      minimums: [{ stat: "games", minimum: 40, by: ["player"] }],
    }),
  );
  expect(studyChanges(study(standings), "Top 5")).toEqual([]);
  expect(studyChanges(study(ratings), "DRtg")[0].request).toEqual(
    study({ ...ratings, measures: ["def_rating"] }),
  );
  expect(studyChanges(study(ratings), "Offensive rating")[0].request).toEqual(
    study({ ...ratings, measures: ["off_rating"] }),
  );
});

it("edits matched played and missed samples together, leaving unequal schedules independent", () => {
  const apply = vi.fn();
  render(
    <QuickStudy
      initial={attendance}
      view="availability"
      apply={apply}
      edit={vi.fn()}
      cancel={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByText("Playoffs"));
  fireEvent.click(screen.getByText("Update answer"));
  const next = structuredClone(attendance);
  for (const stage of next.stages)
    if (stage.kind === "games") stage.season_type = "Playoffs";
  expect(apply).toHaveBeenCalledWith(next);
  expect(studyChanges(attendance, "playoffs").map((x) => x.request)).toEqual([
    next,
  ]);
  const road = studyChanges(attendance, "Road games");
  expect(road).toHaveLength(1);
  expect(
    road[0].request.stages.flatMap((s) =>
      s.kind === "games" ? [s.steps] : [],
    ),
  ).toEqual([
    [{ player_id: 1629029, state: "missed" }, { venue: "away" }],
    [{ player_id: 1629029 }, { venue: "away" }],
  ]);
  const different = structuredClone(attendance);
  Object.assign(different.stages[0], { season: "2024-25" });
  expect(studyChanges(different, "Playoffs")).toHaveLength(2);
  expect(
    studyChanges(attendance, "step 3 playoffs")[0].request.stages[0],
  ).toEqual(attendance.stages[0]);
});

it("retains per-team qualification, win-loss records and team keys across edits and exports", () => {
  const run = vi.fn();
  render(<PairEditor initial={teams} run={run} busy={false} />);
  fireEvent.change(screen.getByLabelText("Minimum difference"), {
    target: { value: "12" },
  });
  fireEvent.click(screen.getByText("Search matchups"));
  expect(run).toHaveBeenCalledWith({
    ...teams,
    matchup: { ...teams.matchup, margin: 12 },
  });
  expect(gameChanges(teams, "Exactly 8 more")[0].request).toMatchObject({
    group_by: "team",
    matchup: { margin: 8, exact_margin: true },
  });
  expect(gameChanges(teams, "Combined")[0].request.group_by).toBe("all");
  const sample = {
    games: 3,
    performances: 3,
    wins: 2,
    losses: 1,
    numerator: 2,
    denominator: 3,
    average: 2 / 3,
  };
  const result = {
    request: teams,
    unit: "Win %",
    complete: false,
    group_count: 1,
    notes: ["Unresolved appearances"],
    offset: 0,
    matched: sample,
    qualified: sample,
    matchup: {
      eligible: 3,
      successes: 2,
      finals: 5,
      unresolved: 1,
      ties: 1,
      excluded: 2,
    },
    rows: [
      {
        team_id: 1,
        group: { team: 1 },
        label: "ABC",
        sample,
        value: 2 / 3,
        game_ids: [],
      },
    ],
  } as unknown as GameResult;
  expect(validGameEvidence(result)).toBe(true);
  expect(evidence(result).grid.rows[0].slice(0, 3)).toEqual([
    "ABC",
    "3",
    "2–1",
  ]);
  const csv = report(result, "csv");
  expect(csv.split("\n")[0]).toContain("resolved_request");
  expect(csv.split("\n")[0]).toContain("wins");
  expect(report(result, "txt")).toContain(JSON.stringify(teams));
  expect(JSON.parse(report(result, "json")).result.request).toEqual(teams);
  result.rows[0].team_id = 2;
  expect(validGameEvidence(result)).toBe(false);
});

function resultFor(
  request: StudyRequest,
  values: StudyRow["values"],
): StudyResult {
  const covered = {
    complete: true,
    membership_complete: true,
    rank_complete: null,
    additional_possible_groups: 0,
  };
  const columns = Object.fromEntries(
    Object.keys(values).map((k) => [
      k,
      {
        label: k,
        unit: k === "rate" ? "fraction" : k === "total_ast" ? "AST" : "rows",
        precision: k === "rate" ? 2 : 0,
        dimension: k,
      },
    ]),
  );
  return {
    ...covered,
    request,
    columns,
    notes: [],
    unmatched: {},
    possible_entrants: [],
    stages: request.stages.map((s) => ({
      ...covered,
      name: s.name,
      kind: s.kind,
      keys: shapes(request.stages).get(s.name)!.keys,
      groups: 1,
      inputs: 7,
      excluded: {},
      parents: [],
      notes: [],
      cutoff: null,
    })),
    view: request.stages.at(-1)!.name,
    cutoff: "2026-04-12",
    generation: "verified-a",
    definition_version: "2.1",
    group_count: 1,
    offset: 0,
    page_size: 25,
    drill: null,
    support: null,
    has_more: false,
    rows: [
      {
        values,
        keys: {},
        labels: {},
        missing: [],
        context: {},
        rank: null,
        tied: null,
        rate_inputs: {},
        evidence: {
          eligibility_complete: true,
          membership_complete: true,
          position_complete: null,
          ties_complete: null,
          verified_rank: null,
          verified_tied: null,
          rank_range: null,
          uncertain_measures: [],
          value_ranges: {},
        },
      },
    ],
  };
}

it("keeps only the matching name when an edited qualification removes a player", () => {
  const before = resultFor(study(standings), { games: 38, total_ast: 152 });
  Object.assign(before.rows[0], {
    keys: { player: 1629029 },
    labels: { player: "Luka Dončić" },
    rank: 3,
  });
  const request = study({
    ...standings,
    minimums: [{ stat: "games", minimum: 65, by: ["player"] }],
  });
  const empty = { ...before, request, group_count: 0, rows: [] };
  const identity = previousFocus(empty, before);
  expect(identity).toEqual({
    keys: { player: 1629029 },
    labels: { player: "Luka Dončić" },
  });
  const record = withScope({ query: "edit", request }, empty, identity);
  expect(record.caption).toContain("Luka Dončić");
  expect(record.caption).toContain("Minimum 65 games");
  expect(record.caption).not.toContain("152");
  expect(studyIdentities(empty, identity)).toEqual([identity]);
  expect(previousFocus(empty, empty, identity)).toEqual(identity);
  expect(
    previousFocus({ ...empty, generation: "verified-b" }, before),
  ).toBeUndefined();
  const different = study({ ...standings, rank: { ...rank, focus_id: 9 } });
  expect(
    previousFocus({ ...empty, request: different }, before, identity),
  ).toBeUndefined();
  expect(JSON.parse(report(empty, "json")).result.rows).toEqual([]);
  expect(report(empty, "csv")).not.toContain("verified_position");
});

it("shows the peer rank, not a rank recomputed over the selected row, and retains an unsettled range", () => {
  const result = resultFor(study(standings), { games: 38, total_ast: 152 });
  result.rank_complete = true;
  const [row] = result.rows;
  Object.assign(row, {
    keys: { player: 1629029 },
    labels: { player: "Luka Dončić" },
    rank: 3,
    tied: 2,
  });
  Object.assign(row.evidence, {
    verified_rank: 3,
    verified_tied: 2,
    position_complete: true,
    ties_complete: true,
  });
  expect(validDisplayOrder(result)).toBe(true);
  expect(studyStory(result)).toMatchObject({
    value: "T-3",
    sample: "152 AST · 38 games",
    conditions: "Minimum 35 games · 2 players tied for this rank",
    sentence: expect.stringContaining("7 players ranked"),
  });
  row.keys.player = 12;
  expect(validDisplayOrder(result)).toBe(false);
  row.keys.player = 1629029;
  result.complete = result.rank_complete = false;
  row.rank = row.tied = null;
  Object.assign(row.evidence, {
    position_complete: false,
    ties_complete: false,
    rank_range: [2, 5],
  });
  const { container } = render(
    <StudyHeadline result={result} wording="Rank in assists" />,
  );
  expect(container).toHaveTextContent("Provisional rank 2–5");
  expect(container).toHaveTextContent("Tie uncertain");
  expect(container).not.toHaveTextContent("T-3");
  expect(evidence(result).grid.rows[0][0]).toBe("Possible 2–5");
  expect(JSON.parse(report(result, "json")).result.rows[0].rank).toBeNull();
  expect(report(result, "csv")).toContain("worst_position");
});

it("displays a published player rating at source precision and never substitutes another player", () => {
  const result = resultFor(study(ratings), { net_rating: 2.5 });
  const [row] = result.rows;
  result.columns.net_rating.precision = 1;
  Object.assign(row, {
    keys: { season: season.season, player: 203999 },
    labels: { season: season.season, player: "Nikola Jokić" },
    context: { games_played: 9 },
  });
  expect(studyStory(result)).toMatchObject({
    heading: "Net rating",
    value: "+2.5",
    sample: "9 games",
  });
  expect(evidence(result).grid.rows[0]).toEqual([
    "2025-26 · Nikola Jokić",
    "9",
    "2.5",
  ]);
  row.keys.player = 99;
  expect(validDisplayOrder(result)).toBe(false);
  row.keys.player = 203999;
  row.values.net_rating = null;
  row.missing = ["net_rating"];
  expect(studyStory(result)).toBeUndefined();
  expect(evidence(result).grid.rows[0]).toContain("Missing");
});

it.each([
  [0, 4],
  [4, 0],
  [1, 3],
])(
  "keeps verified counts including %i missed and %i played",
  (missed, played) => {
    const r = resultFor(attendance, {
      "in.n": played,
      "out.n": missed,
      sample: 4,
      rate: missed / 4,
    });
    expect(studyStory(r)).toMatchObject({
      value: (25 * missed).toFixed(1) + "%",
      sample: missed + " missed · " + played + " played",
    });
    expect(evidence(r).grid.rows[0]).toEqual([
      "Games",
      (25 * missed).toFixed(1) + "%",
      String(missed),
      String(played),
      "4",
    ]);
    expect(report(r, "csv")).toContain('""count_empty"":true');
  },
);

it("shows coupled missed-game bounds as a range on the card and exports without supplying a point estimate", () => {
  const r = resultFor(attendance, {
    "in.n": 22,
    "out.n": null,
    sample: null,
    rate: null,
  });
  r.complete = false;
  const row = r.rows[0];
  row.evidence.uncertain_measures = ["out.n", "sample", "rate"];
  row.evidence.value_ranges = {
    "out.n": [8, 29],
    sample: [30, 51],
    rate: [8 / 30, 29 / 51],
  };
  const { container } = render(
    <StudyHeadline result={r} wording="Road games" />,
  );
  const interval = "26.67%–56.86%";
  expect(container).toHaveTextContent("No confirmed rate");
  expect(container).toHaveTextContent("Possible range " + interval);
  expect(evidence(r).grid.rows[0]).toEqual([
    "Games",
    "Possible " + interval,
    "At least 8",
    "22",
    "At least 30",
  ]);
  for (const format of ["csv", "txt", "json"] as const) {
    const output = report(r, format);
    expect(output).toContain(interval);
    expect(output).toContain("No missed-game rate is confirmed");
    expect(output).not.toContain("exceed 100%");
  }
  expect(JSON.parse(report(r, "json")).result.rows[0]).toEqual(row);
});

it("keeps loose roster bounds inspectable without presenting an impossible missed-game percentage", () => {
  const result = resultFor(attendance, {
    "in.n": 4,
    "out.n": null,
    sample: null,
    rate: null,
  });
  result.complete = false;
  const uncertain = result.rows[0].evidence;
  uncertain.uncertain_measures = ["out.n", "sample", "rate"];
  uncertain.value_ranges = {
    "out.n": [2, 12],
    sample: [6, 16],
    rate: [2 / 16, 12 / 6],
  };
  const { container, rerender } = render(
    <StudyHeadline result={result} wording="Games missed" />,
  );
  expect(container).toHaveTextContent("No confirmed rate");
  expect(container).not.toHaveTextContent("200.00%");
  expect(evidence(result).grid.rows[0]).toContain("Unresolved roster dates");
  for (const format of ["json", "csv", "txt"] as const)
    expect(report(result, format)).toContain(
      "No missed-game rate is confirmed",
    );
  expect(report(result, "csv")).toContain('"maximum.rate"');
  expect(JSON.parse(report(result, "json")).result.rows[0].evidence).toEqual(
    uncertain,
  );
  result.complete = true;
  result.rows = [];
  result.group_count = 0;
  rerender(<StudyHeadline result={result} wording="Games missed" />);
  expect(container).toHaveTextContent("No eligible games");
  expect(container).not.toHaveTextContent("0.00%");
});

it("shows both rank partitions even when the participant leads one of them", () => {
  const request = study({
    ...standings,
    by: ["player", "venue"],
    rank: { ...rank, within: ["venue"] },
  });
  const r = resultFor(request, { games: 20, total_ast: 113 });
  r.rank_complete = true;
  const seed = r.rows[0];
  r.group_count = 2;
  r.rows = ["Home", "Away"].map((venue, i) => ({
    ...seed,
    keys: { player: 1629029, venue: venue.toLowerCase() },
    labels: { player: "Luka Dončić", venue },
    values: { ...seed.values, total_ast: i === 0 ? 113 : 98 },
    rank: i + 1,
    tied: 1,
    evidence: {
      ...seed.evidence,
      position_complete: true,
      ties_complete: true,
      verified_rank: i + 1,
      verified_tied: 1,
    },
  }));
  const { container } = render(
    <StudyHeadline result={r} wording="Rank within each venue" />,
  );
  expect(container).toHaveTextContent("Luka Dončić · Home");
  expect(container).toHaveTextContent("Luka Dončić · Away");
  expect(container).toHaveTextContent("Rank 2");
  expect(container).not.toHaveTextContent("leaders");
});

it("keeps a peer rank and games on a filtered average, with no invented minimum", () => {
  const s: GameStage = {
    ...standings,
    minimums: [],
    steps: [{ wl: "L" }, { venue: "away" }],
    rank: { ...rank, column: "avg_ast" },
    measures: ["avg_ast"],
  };
  const r = resultFor(study(s), { games: 11, avg_ast: 7.2857 });
  r.rank_complete = true;
  const row = r.rows[0];
  Object.assign(r.columns.avg_ast, {
    label: "Assists per game",
    unit: "AST/G",
    precision: 2,
  });
  Object.assign(row, {
    rank: 4,
    tied: 2,
    labels: { player: "Jordan Hill" },
    keys: { player: rank.focus_id },
  });
  Object.assign(row.evidence, {
    position_complete: true,
    ties_complete: true,
    verified_rank: 4,
    verified_tied: 2,
  });
  const story = studyStory(r);
  expect(story?.gameSample).toMatchObject({ games: 11, stage: s });
  expect(story?.value).toBe("T-4");
  const { container, rerender } = render(
    <StudyHeadline result={r} wording="Rank" />,
  );
  expect(container.querySelector(".singleHero")).toHaveTextContent(
    /Jordan Hill.*T-4.*7 players/,
  );
  expect(container).toHaveTextContent(
    /Jordan Hill averaged 7.3 assists in 11 road losses/,
  );
  expect(container).toHaveTextContent(/No minimum games/);
  expect(container).toHaveTextContent(/2 players tied/);
  for (const style of ["Context", "Comparison", "Minimal"]) {
    rerender(<StudyHeadline result={r} wording="Rank" style={style} />);
    expect(container).toHaveTextContent(
      /T-4.*7 players.*7.3 APG.*11 road losses/,
    );
    expect(container).toHaveTextContent(/2 players tied/);
  }
  row.evidence.verified_rank = 3;
  expect(studyStory(r)).toBeUndefined();
});

it("names the ranked shooting field, true attempts and per-player minimum independently", () => {
  const s: GameStage = {
    ...standings,
    minimums: [],
    rank: { ...rank, column: "fg3_pct" },
    measures: ["fg3_pct"],
  };
  const r = resultFor(study(s), { games: 18, fg3_pct: 35 / 101 });
  r.rank_complete = true;
  r.stages[0].excluded.undefined_rank = 2;
  Object.assign(r.columns.fg3_pct, {
    label: "3P%",
    unit: "fraction",
    precision: 2,
  });
  const row = r.rows[0];
  Object.assign(row, {
    rank: 3,
    tied: 1,
    labels: { player: "Jordan Hill" },
    keys: { player: rank.focus_id },
    rate_inputs: { fg3_pct: [35, 101] },
  });
  Object.assign(row.evidence, {
    position_complete: true,
    ties_complete: true,
    verified_rank: 3,
    verified_tied: 1,
  });
  const { container } = render(<StudyHeadline result={r} wording="Shooting" />);
  expect(container.querySelector(".singleHero")).toHaveTextContent(
    /3P% rank.*#3.*5 players.*35 of 101 attempts/i,
  );
  expect(container).toHaveTextContent(
    /Jordan Hill shot 34.7% from three in 18 games/,
  );
  s.minimums = [{ stat: "fg3a", minimum: 100, by: ["player"] }];
  const qualified = studyStory({ ...r, request: study(s) });
  expect(qualified?.conditions).toContain("100 total three-point attempts");
  row.evidence.position_complete = false;
  expect(studyStory(r)).toBeUndefined();
});

it("keeps the response identity without any visible player key on attendance cards, exports and stored titles", () => {
  const r = resultFor(attendance, {
    "in.n": 20,
    "out.n": 5,
    sample: 25,
    rate: 0.2,
  });
  r.identities = { players: [{ id: 1629029, name: "Kai Point" }], teams: [] };
  r.notes = [
    "Another description of the attendance basis.",
    "Additional evidence caveat.",
  ];
  r.note_info = [{ code: "attendance_basis" }, null];
  const { container } = render(
    <StudyHeadline result={r} wording="Not the name" />,
  );
  expect(container).toHaveTextContent("Kai Point");
  expect(container).not.toHaveTextContent(
    /1629029|Not the name|Another description/i,
  );
  expect(container).toHaveTextContent(
    /verified rostered absences count.*Additional evidence caveat/i,
  );
  expect(report(r, "csv")).toContain("Another description");
  expect(studyTitle(r.request, studyIdentities(r))).toMatch(
    /missed by Kai Point/,
  );
  expect(report(r, "csv")).toContain("Games missed by Kai Point");
  r.identities.players.push({ id: 1629029, name: "Jo Wing" });
  expect(studyTitle(r.request, studyIdentities(r))).not.toMatch(
    /1629029|Kai Point|Jo Wing/,
  );
});

it("binds only a unique player from the response on empty or paged research scopes", () => {
  const s: GameStage = {
    ...season,
    kind: "games",
    name: "filtered",
    by: ["player"],
    player_ids: [70, 88],
    measures: ["avg_pts"],
    steps: [{ player_id: 55, state: "without" }],
  };
  const r = resultFor(study(s), { avg_pts: 9.5 });
  r.identities = {
    players: [
      { id: 70, name: "Kai East" },
      { id: 88, name: "Jo Hill" },
      { id: 55, name: "Ray Lane" },
    ],
    teams: [],
  };
  r.rows[0].keys = { player: 88 };
  r.rows[0].labels = { player: "Jo Hill" };
  for (const n of [1, 0]) {
    r.rows = r.rows.slice(0, n);
    r.group_count = r.stages[0].groups = n;
    const line = studyScope(r);
    expect(line).toMatch(/Kai East, Jo Hill.*without Ray Lane/i);
    expect(line).not.toMatch(/70|88|55/);
  }
  r.identities.players.pop();
  r.identities.players.push({ id: 70, name: "Conflict" });
  expect(studyScope(r)).not.toMatch(/Kai East|Conflict|70|88|55|Lane/);
  expect(studyScope(r)).toContain("Jo Hill");
});
