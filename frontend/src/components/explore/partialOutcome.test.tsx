import { GameHeadline } from "../results/patterns/GameAnswer";
import { vi, afterEach } from "vitest";
import { runSearch } from "../../api/client";
import { studyLog, readAppearances } from "./studyGames";
import { shareableLog } from "./logSource";
vi.mock("../../api/client", () => ({ runSearch: vi.fn() }));
afterEach(() => vi.resetAllMocks());
import { render } from "@testing-library/react";
import { it, expect } from "vitest";
import { solo } from "../../test/answerSamples";
import { answerFor } from "./answer";
import { planStudy } from "./presentation";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
import StudyHeadline from "./StudyHeadline";

function uncertainRecord() {
  const { study: r, s } = solo(false, false);
  s.steps = [{ stat: "rest", min_value: 0, max_value: 0 }];
  s.measures = ["wins", "losses"];
  delete r.columns.avg_pts;
  r.columns.wins = { label: "Wins", unit: "W", dimension: "W", precision: 0 };
  r.columns.losses = {
    label: "Losses",
    unit: "L",
    dimension: "L",
    precision: 0,
  };
  r.complete = r.stages[0].complete = false;
  r.stages[0].excluded = { unresolved: 1 };
  r.note_info = [
    { code: "excluded_support", count: 1 },
    { code: "marked_values" },
  ];
  r.notes = [
    "The supporting sample omits 1 row with unresolved appearances or conditions.",
    "Marked values can change when unresolved records are settled.",
  ];
  Object.assign(r, {
    possible_entrants: [],
    additional_possible_groups: 0,
    cutoff: "2026-01-20",
    definition_version: "2.1",
    page_size: 25,
    unmatched: {},
  });
  const row = r.rows[0];
  row.values = {
    wins: null,
    losses: 1,
    games: null,
    first_date: null,
    last_date: "2026-01-19",
  };
  const e = row.evidence;
  e.uncertain_measures = ["games", "wins", "first_date"];
  e.value_ranges = {
    games: [3, 4],
    wins: [2, 3],
    first_date: ["2025-10-22", "2025-12-04"],
  };
  return { r, s, e, row };
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "distinguishes an uncertain number of wins from a record (%s)",
  (style) => {
    const { r } = uncertainRecord(),
      plan = planStudy(r);
    const root = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="Sample" />,
    ).container;
    for (const card of [root, copyCard(root)]) {
      expect(card).toHaveTextContent(
        /North Park.*3 or 4 games.*2 or 3 wins.*1 loss/i,
      );
      expect(card).toHaveTextContent(/2025–26.*back-to-back/i);
      expect(card).toHaveTextContent(
        /Oct 22, 2025 win may also qualify.*rest.*first game/i,
      );
      expect(card).not.toHaveTextContent(
        /membership|2–3|sample omits|confirmed record/i,
      );
    }
    expect(plan.answer.layout).toBe("provisional");
    const file = evidence(r, undefined, plan);
    expect(file.grid.rows[0].join(" ")).toContain("2 or 3");
    expect(file.wording).toMatch(/rest.*first game/i);
  },
);
it("keeps a loss interval on the right even when the wins are exact", () => {
  const { r, e, row } = uncertainRecord();
  delete e.value_ranges.wins;
  e.value_ranges.losses = [1, 2];
  e.uncertain_measures[1] = "losses";
  Object.assign(row.values, { wins: 2, losses: null });
  expect(answerFor(r).provisional?.samples[0].readings.losses.value).toBe(
    "1 or 2",
  );
});
it.each([
  "inverse",
  "fractional",
  "missing",
  "too high",
  "no games",
  "wrong measure",
  "indefinite eligibility",
])("declines %s record evidence", (kind) => {
  const { r, e, s } = uncertainRecord();
  if (kind === "inverse") e.value_ranges.wins = [3, 2];
  if (kind === "fractional") e.value_ranges.wins = [2, 2.25];
  if (kind === "missing") delete e.value_ranges.wins;
  if (kind === "too high") e.value_ranges.wins = [2, 4];
  if (kind === "no games") e.value_ranges.games = [0, 3];
  if (kind === "wrong measure") s.measures = ["win_pct"];
  if (kind === "indefinite eligibility") e.eligibility_complete = false;
  expect(answerFor(r).provisional).toBeUndefined();
});

it("preserves the direction and amount of a rest comparison", () => {
  const { r, s, e } = uncertainRecord();
  s.steps = [{ stat: "rest_advantage", max_value: -1 }];
  r.stages[0].excluded.unresolved = 2;
  e.value_ranges.games = [3, 5];
  e.value_ranges.wins = [2, 4];
  const p = answerFor(r).provisional!;
  expect(p.scope).toContain("Less rest than the opponent");
  expect(p.samples[0].readings.wins.value).toBe("2 to 4");
  expect(p.warning).toContain("either team");
  s.steps = [{ stat: "rest_advantage", min_value: 1 }];
  expect(answerFor(r).provisional?.scope).toContain(
    "More rest than the opponent",
  );
  s.steps = [{ stat: "rest_advantage", min_value: 2 }];
  expect(answerFor(r).provisional?.scope).toContain("2+");
});

it("labels the numerator behind a supplied percentage range without pairing unrelated endpoints", () => {
  const { r, s, row, e } = uncertainRecord();
  s.measures = ["win_pct"];
  delete row.values.wins;
  delete row.values.losses;
  row.values.win_pct = null;
  row.rate_inputs.win_pct = [null, null];
  delete r.columns.wins;
  delete r.columns.losses;
  r.columns.win_pct = {
    label: "Win %",
    dimension: "win_pct",
    unit: "fraction",
    precision: 2,
  };
  delete e.value_ranges.wins;
  e.uncertain_measures[1] = "win_pct";
  e.value_ranges.win_pct = [2 / 3, 3 / 4];
  e.rate_ranges = {
    win_pct: [
      [2, 3],
      [3, 4],
    ],
  };
  const cells = answerFor(r).provisional?.samples[0].readings;
  expect(cells?.win_pct).toMatchObject({
    value: "66.7%–75.0%",
    inputs: "2 or 3 wins",
  });
  e.rate_ranges.win_pct[1] = [4, 5];
  expect(answerFor(r).provisional).toBeUndefined();
});

function portion() {
  const { r } = uncertainRecord();
  const page = structuredClone(r);
  const records = ["2026-01-19", "2025-12-20", "2025-12-04"].map(
    (game_date, i) => ({
      stage: "base",
      game: {
        game_date,
        game_id: "event" + i,
        player_id: 9,
        player_name: "North Park",
        team_id: 1610612738,
        team_abbr: "BOS",
        opponent_team_id: 1610612756,
        opponent_team_abbr: "PHX",
        wl: i ? ("W" as const) : ("L" as const),
        venue: "home" as const,
        pts: 15,
        reb: 9,
        ast: 5,
        stats: { season: "2025-26", rest: 0 },
      },
      context: {},
    }),
  );
  page.drill = 0;
  page.page_size = 50;
  page.support = { records, count: 3, links: [], linked_groups: 0 };
  const target = studyLog(r, undefined, answerFor(r));
  return { target, r, page, records };
}
it.each([
  "eligible",
  "wrong season",
  "wrong game",
  "wrong dates",
  "wrong outcome",
  "wrong status",
  "duplicate",
  "new edition",
  "wrong count",
  "wrong bounds",
  "missing stat",
  "wrong step",
  "different group",
])(
  "keeps an incomplete result apart from a complete drill (%s)",
  async (mode) => {
    const { r, target, page, records } = portion();
    expect(target).toMatchObject({ total: 3, id: 9 });
    expect(shareableLog({ file: { type: "study", item: target! } })).toBe(
      false,
    );
    if (mode === "wrong season") records[1].game.stats.season = "2000-01";
    if (mode === "wrong game") records[1].game.player_id++;
    if (mode === "wrong dates") records[2].game.game_date = "2025-12-03";
    if (mode === "wrong outcome") records[2].game.wl = "L";
    if (mode === "wrong status") page.complete = true;
    if (mode === "duplicate") records[0].game.game_id = records[1].game.game_id;
    if (mode === "new edition") page.generation += "0";
    if (mode === "wrong count") page.support!.count++;
    if (mode === "wrong bounds")
      page.rows[0].evidence.value_ranges.wins = [0, 3];
    if (mode === "missing stat")
      Reflect.deleteProperty(records[1].game.stats, "rest");
    if (mode === "wrong step") records[1].game.stats.rest = 1;
    if (mode === "different group") page.stages[0].excluded.unresolved++;
    vi.mocked(runSearch).mockResolvedValueOnce(page);
    const read = readAppearances(
      target!,
      new AbortController().signal,
      [],
      () => {},
      () => 3,
    );
    if (mode === "eligible") {
      expect((await read).map((t) => t.game.game_id)).toEqual([
        "event0",
        "event1",
        "event2",
      ]);
      expect(runSearch).toHaveBeenCalledTimes(1);
      expect(r.complete).toBe(false);
    } else
      await expect(read).rejects.toMatchObject({ code: "generation_changed" });
  },
);
it("never treats a possible sliding window or an unresolved group as fixed appearances", () => {
  for (const mode of ["clock", "group", "unrelated", "unbounded"]) {
    const { r, s, e } = uncertainRecord();
    if (mode === "clock") s.steps!.push({ last: 4 });
    if (mode === "group") r.additional_possible_groups = 1;
    if (mode === "unrelated") r.stages[0].excluded.unresolved = 5;
    if (mode === "unbounded") delete e.value_ranges.first_date;
    expect(studyLog(r, undefined, answerFor(r))).toBeUndefined();
  }
});

it("can report an explicitly verified zero rate when every possible denominator is positive", () => {
  const { r, s, row, e } = uncertainRecord();
  s.measures = ["win_pct"];
  delete r.columns.wins;
  delete r.columns.losses;
  r.columns.win_pct = {
    label: "Win %",
    dimension: "win_pct",
    unit: "fraction",
    precision: 2,
  };
  delete row.values.wins;
  delete row.values.losses;
  row.values.win_pct = 0;
  row.rate_inputs.win_pct = [0, null];
  delete e.value_ranges.wins;
  e.uncertain_measures = ["games", "first_date"];
  e.rate_ranges = { win_pct: [null, [3, 4]] };
  const p = answerFor(r).provisional;
  expect(p?.samples[0].readings.win_pct).toMatchObject({
    value: "0.0%",
    inputs: "0 wins",
    possible: false,
  });
  expect(p?.warning).toMatch(/unchanged/);
  for (const n of [0, null, 0.01]) {
    row.values.win_pct = n;
    row.rate_inputs.win_pct[0] = n === 0 ? 1 : 0;
    expect(answerFor(r).provisional).toBeUndefined();
  }
});

it("does not call an uncertain absence of games a verified empty result in either format", () => {
  const { r, s } = uncertainRecord();
  const { game } = solo(false, false);
  const q = game.request;
  q.steps = s.steps!;
  q.calculation = "record";
  game.matched.performances = game.qualified.performances = 0;
  game.unit = "W–L";
  game.identities = { teams: [], players: [{ id: 9, name: "North Park" }] };
  game.excluded = 1;
  game.note_info = [{ code: "excluded_conditions", count: 1 }];
  game.notes = ["Excluded 1 row with unresolved appearances or conditions."];
  r.additional_possible_groups = 1;
  r.stages[0].groups = 0;
  r.stages[0].membership_complete = r.membership_complete = false;
  r.possible_entrants = [
    { keys: { player: 9 }, labels: { player: "North Park" } },
  ];
  r.note_info = [
    { code: "excluded_support", count: 1 },
    { code: "changing_membership" },
  ];
  r.notes = [
    "The supporting sample omits 1 row with unresolved appearances or conditions.",
    "The qualifying groups may change. Verified matches are shown.",
  ];
  for (const item of [r, game]) {
    item.rows = [];
    item.group_count = 0;
    item.complete = false;
    const p = answerFor(item);
    expect(p.zero).toBeUndefined();
    expect(p.layout).toBe("empty");
    const dom = render(
      "view" in item ? (
        <StudyHeadline result={item} wording="Question" />
      ) : (
        <GameHeadline result={item} />
      ),
    ).container;
    for (const root of [dom, copyCard(dom)]) {
      expect(root).toHaveTextContent(/win.loss record/i);
      expect(root).toHaveTextContent(/North Park.*no confirmed games/i);
      expect(root).toHaveTextContent(/back-to-back/i);
      expect(root).toHaveTextContent(/1 unresolved game.*rest.*first game/i);
      expect(root).not.toHaveTextContent(
        /0–0|0 games|qualifying groups|membership|0 groups/,
      );
    }
  }
  r.possible_entrants[0].keys.player = 42;
  expect(answerFor(r).empty).toBeUndefined();
  game.matched.performances = 4;
  expect(answerFor(game).empty).toBeUndefined();
});

it("opens an exact game list despite a missing requested measure and keeps its scope through the drill", async () => {
  const { r, records } = portion();
  const stage = r.request.stages[0];
  if (stage.kind !== "games") throw Error();
  stage.steps = [{ venue: "home" }];
  stage.measures = ["avg_rest"];
  r.columns.avg_rest = {
    label: "Rest",
    dimension: "days/G",
    unit: "days/G",
    precision: 2,
    denominator: "games",
  };
  delete r.columns.wins;
  delete r.columns.losses;
  r.notes = [];
  r.stages[0].excluded.unresolved = 0;
  const x = r.rows[0];
  x.values = {
    avg_rest: null,
    games: 3,
    first_date: "2025-12-04",
    last_date: "2026-01-19",
  };
  x.missing = ["avg_rest"];
  x.evidence.uncertain_measures = [];
  x.evidence.value_ranges = {};
  Reflect.deleteProperty(records[2].game.stats, "rest");
  const a = answerFor(r);
  expect(a.layout).toBe("provisional");
  const target = studyLog(r, undefined, a);
  expect(target).toMatchObject({ total: 3, id: 9 });
  expect(target!.fields[0]).toBe("rest");
  expect(shareableLog({ file: { type: "study", item: target! } })).toBe(false);
  for (const change of [
    "valid",
    "count",
    "missing",
    "step",
    "status",
    "page",
  ]) {
    const page = structuredClone(r);
    page.drill = 0;
    page.page_size = 50;
    page.support = {
      records: structuredClone(records),
      count: 3,
      links: [],
      linked_groups: 0,
    };
    if (change === "count") page.support.count--;
    if (change === "missing") page.rows[0].missing = [];
    if (change === "step") page.support.records[0].game!.venue = "away";
    if (change === "status") page.complete = true;
    if (change === "page") page.support.records.shift();
    vi.mocked(runSearch).mockResolvedValueOnce(page);
    const read = readAppearances(
      target!,
      new AbortController().signal,
      [],
      () => {},
      () => 3,
    );
    if (change === "valid")
      expect((await read).map((t) => t.game.game_id)).toEqual([
        "event0",
        "event1",
        "event2",
      ]);
    else await expect(read).rejects.toThrow();
  }
});
