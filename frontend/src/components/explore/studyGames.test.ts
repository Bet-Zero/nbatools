import { afterEach, expect, it, vi } from "vitest";
import {
  studyLog,
  readAppearances,
  studyClub,
  type StudyTarget,
} from "./studyGames";
import type { Game } from "../../api/search";
import type { StudyResult } from "../../api/study";
import { runSearch } from "../../api/client";

vi.mock("../../api/client", () => ({ runSearch: vi.fn() }));
const subject = 29;
const stage = {
  kind: "games" as const,
  season: "2025-26",
  name: "start",
  season_type: "Regular Season" as const,
  measures: ["avg_pts"],
  player_ids: [subject],
};
const parent = {
  view: "start",
  generation: "charts",
  definition_version: "2",
  cutoff: "2026-04-12",
  group_count: 1,
  complete: true,
  membership_complete: true,
  request: { version: "2", stages: [stage] },
  rows: [
    {
      keys: { player: subject },
      labels: { player: "Rae" },
      values: {
        games: 2,
        first_date: "2026-03-02",
        last_date: "2026-04-02",
        avg_pts: 19.25,
      },
    },
  ],
} as unknown as StudyResult;
const item: StudyTarget = {
  id: subject,
  label: "Rae",
  total: 2,
  result: parent,
  subject: "player",
  stage,
  fields: ["pts"],
};
function appearance(i: number) {
  const game: Game = {
    game_id: String(i),
    player_name: "Rae",
    opponent_team_id: 1610612753,
    opponent_team_abbr: "ORL",
    wl: "W",
    venue: "home",
    pts: 24,
    reb: 4,
    ast: 2,
    player_id: subject,
    team_id: 1610612754,
    team_abbr: "IND",
    game_date: i === 1 ? "2026-04-02" : "2026-03-02",
    stats: { season: "2025-26" },
  };
  return { game, stage: stage.name };
}
function reply(offset: number, game = appearance(offset + 1)) {
  return {
    ...parent,
    drill: 0,
    offset,
    has_more: !offset,
    support: { count: 2, records: [game], links: [], linked_groups: 0 },
  };
}
const load = (prefix: ReturnType<typeof appearance>[] = []) =>
  readAppearances(
    item,
    new AbortController().signal,
    prefix,
    () => {},
    () => 2,
  );

afterEach(() => vi.resetAllMocks());
it("uses only the remaining appearance and carries game evidence into box navigation", async () => {
  const next = reply(1);
  vi.mocked(runSearch).mockResolvedValueOnce(next);
  const rows = await load([appearance(1)]);
  expect(runSearch).toHaveBeenCalledTimes(1);
  expect(runSearch).toHaveBeenCalledWith(
    expect.objectContaining({
      generation: parent.generation,
      request: parent.request,
      drill: 0,
      view: "start",
      offset: 1,
    }),
    expect.any(AbortSignal),
  );
  expect(rows[1].game).toBe(next.support.records[0].game);
  expect(studyClub(rows)).toEqual({ team: "IND", teamId: 1610612754 });
  rows[0].game.team_abbr = "BOS";
  expect(studyClub(rows)).toBeUndefined();
  rows[0].game.team_id = 1610612738;
  expect(studyClub(rows)).toBeUndefined();
});
it.each([
  "player",
  "date",
  "duplicate",
  "season",
  "stage",
  "generation",
  "count",
  "membership",
])("rejects a changed %s before a study page can be shown", async (kind) => {
  const screen = reply(1);
  const row = screen.support.records[0];
  if (kind === "player") row.game.player_id = 35;
  if (kind === "date") row.game.game_date = "2026-04-04";
  if (kind === "duplicate") row.game.game_id = "1";
  if (kind === "season") row.game.stats!.season = "2024-25";
  if (kind === "stage") row.stage = "ratings";
  if (kind === "generation") screen.generation = "new";
  if (kind === "count") screen.support.count = 3;
  if (kind === "membership") screen.membership_complete = false;
  vi.mocked(runSearch).mockResolvedValueOnce(screen);
  await expect(load([appearance(1)])).rejects.toMatchObject({
    code: "generation_changed",
  });
});

it("keeps the underlying game measures ahead of ordinary box score defaults", () => {
  const log = studyLog(parent, {
    heading: "Distribution",
    unit: "",
    sentence: "",
    gameSample: {
      stage: {
        ...stage,
        measures: [
          "median_stl",
          "sd_blk",
          "median_tov",
          "avg_margin",
          "avg_pts",
        ],
      },
      games: 2,
    },
  });
  expect(log?.fields).toEqual(["stl", "blk", "tov", "margin", "pts"]);
});

it("shows the actual makes and attempts when a study supplies a pooled percentage", () => {
  const log = studyLog(parent, {
    heading: "Shooting",
    unit: "",
    sentence: "",
    gameSample: { stage: { ...stage, measures: ["fg3_pct"] }, games: 2 },
  });
  expect(log?.fields).toEqual(["fg3m", "fg3a", "pts"]);
});

it.each(["valid", "lost", "date", "wrong player", "qualifier included"])(
  "checks the actual date link for each appearance after a milestone (%s)",
  async (mode) => {
    const linked = {
      ...stage,
      boundary: {
        stage: "cut",
        on: { player: "player" },
        column: "reached",
        op: "gt" as const,
      },
    };
    const date = mode === "qualifier included" ? "2026-03-02" : "2026-02-01";
    const r: StudyResult = {
      ...parent,
      request: { ...parent.request, stages: [linked] },
      rows: [{ ...parent.rows[0], context: { boundary_date: date } }],
    };
    const records = [appearance(1), appearance(2)].map((item, i) => ({
      ...item,
      links:
        i && mode === "lost"
          ? []
          : [
              {
                stage: "cut",
                row: {
                  ...r.rows[0],
                  keys: { player: i && mode === "wrong player" ? 13 : subject },
                  values: {
                    reached: i && mode === "date" ? "2026-01-31" : date,
                  },
                  evidence: {
                    eligibility_complete: true,
                    membership_complete: true,
                    uncertain_measures: [],
                    value_ranges: {},
                    verified_rank: null,
                    verified_tied: null,
                    position_complete: null,
                    ties_complete: null,
                    rank_range: null,
                  },
                },
              },
            ],
    }));
    vi.mocked(runSearch).mockResolvedValueOnce({
      ...r,
      drill: 0,
      offset: 0,
      has_more: false,
      support: { records, count: 2, links: [], linked_groups: 0 },
    } as StudyResult);
    const work = readAppearances(
      { ...item, stage: linked, result: r },
      new AbortController().signal,
      [],
      () => {},
      () => 2,
    );
    if (mode === "valid") await expect(work).resolves.toHaveLength(2);
    else
      await expect(work).rejects.toMatchObject({ code: "generation_changed" });
  },
);

it("rejects a different game at the endpoint of a running total, even on the same date", async () => {
  const result = structuredClone(parent);
  result.rows[0].keys.window = "0022500003";
  const source = { ...stage, window: { mode: "running" as const } };
  result.request.stages = [source];
  vi.mocked(runSearch).mockResolvedValueOnce({
    ...reply(0),
    rows: result.rows,
    request: result.request,
  });
  await expect(
    readAppearances(
      { ...item, result, stage: source },
      new AbortController().signal,
      [],
      () => {},
      () => 1,
    ),
  ).rejects.toThrow(/changed/);
});

it("reuses just the complete opposing game log with checked player, ordering and dates", () => {
  const records = [appearance(1), appearance(2)];
  const r: StudyResult = {
    ...parent,
    request: {
      version: "2",
      stages: [
        { ...stage, by: ["player"], opposed: true, player_ids: [29, 31] },
      ],
    },
    group_count: 2,
    drill: 1,
    support: { count: 2, records, linked_groups: 0, links: [] },
  };
  const story = {
    identity: r.rows[0],
    heading: "Head to head",
    unit: "",
    sentence: "",
  };
  expect(studyLog(r, story)?.initial).toEqual(records);
  expect(studyLog({ ...r, has_more: true }, story)).toBeUndefined();
  expect(studyLog({ ...r, complete: false }, story)).toBeUndefined();
  expect(studyLog({ ...r, group_count: 1 }, story)).toBeUndefined();
  for (const invalid of [
    records.toReversed(),
    [records[0], records[0]],
    [records[0]],
    [records[0], { ...records[1], stage: "other" }],
    [
      records[0],
      { ...records[1], game: { ...records[1].game, player_id: 31 } },
    ],
  ]) {
    expect(
      studyLog({ ...r, support: { ...r.support!, records: invalid } }, story),
    ).toBeUndefined();
  }
});
