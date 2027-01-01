import { gameProjection } from "./studyProjection";
import { seriesFile } from "./logSource";
import type { PlotSource } from "./useSampleEvidence";
import { exportSelection } from "../../lib/collection";
import { afterEach, expect, it, vi } from "vitest";
import {
  appearanceView,
  studyLog,
  readAppearances,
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
  row: parent.rows[0],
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
  expect(log?.fields).toEqual(["fg3_pct", "fg3m", "fg3a"]);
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

it.each(["valid", "changed population", "changed inputs", "wrong side"])(
  "verifies the original group locator and population for a paged comparison (%s)",
  async (variant) => {
    const row = {
      ...parent.rows[0],
      keys: { player: subject, venue: "home" },
      rate_inputs: { fg_pct: [1, 2] as [number, number] },
    };
    const source = { ...parent, group_count: 2, rows: [parent.rows[0], row] };
    const records = [appearance(1), appearance(2)];
    if (variant === "wrong side") records[0].game.venue = "away";
    vi.mocked(runSearch).mockResolvedValueOnce({
      ...source,
      drill: 1,
      offset: 0,
      has_more: false,
      rows: [
        variant === "changed inputs"
          ? { ...row, rate_inputs: { fg_pct: [2, 4] } }
          : row,
      ],
      group_count: variant === "changed population" ? 1 : 2,
      support: { records, count: 2, linked_groups: 0, links: [] },
    });
    const load = readAppearances(
      { ...item, row, result: source, drill: 1 },
      new AbortController().signal,
      [],
      () => {},
      () => 2,
    );
    if (variant === "valid") await expect(load).resolves.toHaveLength(2);
    else
      await expect(load).rejects.toMatchObject({ code: "generation_changed" });
    expect(runSearch).toHaveBeenCalledWith(
      expect.objectContaining({ drill: 1 }),
      expect.any(AbortSignal),
    );
  },
);

it("shows game rates only from complete counts and preserves missing values and raw evidence", () => {
  const stats = {
    fgm: 7,
    fga: 15,
    fg3m: 3,
    fg3a: 7,
    ftm: 0,
    fta: 0,
    ts_pct: null,
  };
  const g = appearance(2);
  const records = [{ ...g, game: { ...g.game, stats } }];
  const view = appearanceView(records, [
    "fg_pct",
    "fg3_pct",
    "ft_pct",
    "ts_pct",
    "efg_pct",
  ]);
  const line = view?.[0].game.stats;
  expect(line).toMatchObject({
    fg_pct: 7 / 15,
    fg3_pct: 3 / 7,
    efg_pct: 8.5 / 15,
    ts_pct: null,
  });
  expect(line).not.toHaveProperty("ft_pct");
  expect(stats).not.toHaveProperty("fg3_pct");
  const missing = appearanceView(
    [{ ...g, game: { ...g.game, stats: { ...stats, fg3m: null, fgm: 17 } } }],
    ["fg_pct", "fg3_pct"],
  );
  expect(missing?.[0]).not.toHaveProperty("game.stats.fg_pct");
  expect(missing?.[0]).not.toHaveProperty("game.stats.fg3_pct");
});

it("retains full study provenance and requested drill in a reordered or selected log file", () => {
  const records = [appearance(1), appearance(2)];
  const source: PlotSource = {
    key: "group:2",
    label: "Rae",
    drill: 2,
    fields: ["pts"],
    origin: {
      generation: parent.generation,
      request: stage,
      caption: "Scoring",
      records,
    },
    collect: () => () => {},
    progress: () => null,
    view: { sort: "Date", asc: true, venue: "" },
    file: {
      type: "study",
      item: { ...item, drill: 2, result: { ...parent, group_count: 4 } },
      records,
    },
    games: records.map((x) => x.game),
  };
  const file = seriesFile(source, false)!;
  expect(file.data).toMatchObject({
    generation: "charts",
    drill: 2,
    support: { count: 2, records: records.toReversed() },
  });
  expect(file.grid.rows[0][0]).toBe("Mar 2, 2026");
  expect(exportSelection(file.data, 0, 1)).toMatchObject({
    support: { count: 2, records: [records[1]] },
  });
  expect(
    seriesFile({ ...source, games: [records[0].game] }, false),
  ).toBeUndefined();
  expect(
    seriesFile({ ...source, games: source.games!.toReversed() }, false),
  ).toBeUndefined();
});

it.each(["missing", "different", "whole", "resumed", "player-name", "control"])(
  "checks the exact period and appearance on a %s games-stage log",
  async (kind) => {
    const part = kind === "whole" ? undefined : ("Q4" as const);
    const scoped = { ...stage, period: part };
    const request = { ...parent.request, stages: [scoped] };
    const a = appearance(1),
      b = appearance(2);
    a.game.stats!.period = kind === "resumed" ? "H2" : (part ?? null);
    b.game.stats!.period =
      kind === "different" ? "Q3" : kind === "missing" ? null : "Q4";
    if (kind === "player-name") b.game.player_name = "Ann";
    vi.mocked(runSearch).mockResolvedValueOnce({ ...reply(1, b), request });
    const records = readAppearances(
      { ...item, result: { ...parent, request }, stage: scoped, drill: 0 },
      new AbortController().signal,
      [a],
      () => {},
      () => 2,
    );
    if (kind === "control") await expect(records).resolves.toHaveLength(2);
    else
      await expect(records).rejects.toMatchObject({
        code: "generation_changed",
      });
  },
);

it.each(["order", "label", "value", "input", "key", "sequence"])(
  "compares the contents of a study drill, including %s",
  async (kind) => {
    const reorder = <T extends object>(o: T) =>
      Object.fromEntries(Object.entries(o).reverse()) as T;
    const s = {
      ...stage,
      steps: [{ venue: "home" as const }, { wl: "W" as const }],
    };
    const row = {
      ...parent.rows[0],
      rate_inputs: {
        fg_pct: [2, 4] as [number, number],
        ft_pct: [3, 3] as [number, number],
      },
      context: { opponent: "ORL", player: 29 },
    };
    const request = { ...parent.request, stages: [s] };
    const expected = { ...parent, request, rows: [row] };
    const replyRow = {
      ...row,
      values: reorder(row.values),
      rate_inputs: reorder(row.rate_inputs),
      context: reorder(row.context),
    };
    const modified = structuredClone(s);
    if (kind === "label") replyRow.labels = { player: "Different" };
    if (kind === "input") replyRow.rate_inputs.fg_pct = [4, 2];
    if (kind === "value") replyRow.values.avg_pts = 19.251;
    if (kind === "key") Reflect.deleteProperty(replyRow.context, "opponent");
    if (kind === "sequence") modified.steps.reverse();
    vi.mocked(runSearch).mockResolvedValueOnce({
      ...reply(1),
      request: { stages: [reorder(modified)], version: "2" as const },
      rows: [replyRow],
    });
    const work = readAppearances(
      { ...item, result: expected, stage: s, row },
      new AbortController().signal,
      [appearance(1)],
      () => {},
      () => 2,
    );
    if (kind === "order") await expect(work).resolves.toHaveLength(2);
    else
      await expect(work).rejects.toMatchObject({ code: "generation_changed" });
  },
);

it("refuses a date, club or result outside the ordered schedule even if the subject matches", async () => {
  const target: StudyTarget = {
    ...item,
    stage: {
      ...stage,
      team_ids: [1610612754],
      start_date: "2026-03-01",
      end_date: "2026-04-04",
      steps: [{ venue: "home" }],
      window: { mode: "first", clock: "team", size: 5, after: [{ wl: "W" }] },
    },
  };
  const run = () =>
    readAppearances(target, new AbortController().signal, [], vi.fn(), () => 1);
  vi.mocked(runSearch).mockResolvedValueOnce(reply(0));
  expect(await run()).toHaveLength(1);
  for (const edit of [
    { team_id: 1610612738 },
    { game_date: "2026-05-01" },
    { venue: "away" },
    { wl: "L" },
  ]) {
    const event = appearance(1);
    Object.assign(event.game, edit);
    vi.mocked(runSearch).mockResolvedValueOnce(reply(0, event));
    await expect(run()).rejects.toMatchObject({ code: "generation_changed" });
  }
});

it("checks each retained source row and the original view before accepting a projected log", async () => {
  const result = structuredClone(parent);
  result.view = "shown";
  const trace = {
    complete: true,
    membership_complete: true,
    rank_complete: null,
    additional_possible_groups: 0,
    keys: ["player"],
    cutoff: parent.cutoff,
    excluded: {},
    notes: [],
    groups: 1,
    inputs: 1,
  };
  result.stages = [
    { ...trace, name: stage.name, kind: "games", parents: [] },
    { ...trace, name: result.view, kind: "derive", parents: [stage.name] },
  ];
  result.request.stages.push({
    kind: "derive",
    name: result.view,
    source: stage.name,
  });
  const projection = gameProjection(result)!;
  expect(projection.source).toBe(result.request.stages[0]);
  const page = () => ({
    ...structuredClone(result),
    drill: 0,
    offset: 0,
    has_more: false,
    support: {
      count: 2,
      records: [appearance(1), appearance(2)],
      linked_groups: 1,
      links: [{ stage: stage.name, row: structuredClone(result.rows[0]) }],
    },
  });
  const run = (reply: StudyResult) => {
    vi.mocked(runSearch).mockResolvedValueOnce(reply);
    return readAppearances(
      {
        ...item,
        row: result.rows[0],
        stage: projection.source,
        projection,
        result,
      },
      new AbortController().signal,
      [],
      vi.fn(),
      () => 2,
    );
  };
  await expect(run(page())).resolves.toHaveLength(2);
  expect(runSearch).toHaveBeenCalledWith(
    expect.objectContaining({
      view: result.view,
      request: result.request,
      drill: 0,
    }),
    expect.any(AbortSignal),
  );
  for (const key of [
    "date",
    "value",
    "duplicate",
    "key",
    "name",
    "branch",
    "amount",
    "view",
    "scope",
    "edition",
  ]) {
    const p = page(),
      x = p.support.links[0];
    if (key === "date") x.row.values.last_date = "2026-04-03";
    if (key === "value") x.row.values.avg_pts = 19;
    if (key === "duplicate") p.support.links.push(x);
    if (key === "key") x.row.keys.player = 31;
    if (key === "name") x.row.labels.player = "Other";
    if (key === "branch") x.stage = "other";
    if (key === "amount") p.support.linked_groups = 0;
    if (key === "view") p.view = stage.name;
    if (key === "scope") p.stages[0].keys = ["team"];
    if (key === "edition") p.generation = "new";
    await expect(run(p)).rejects.toMatchObject({ code: "generation_changed" });
  }
});

function openSource() {
  const result = structuredClone(parent);
  result.request.stages.push({
    name: "final",
    kind: "derive",
    source: stage.name,
  });
  const meta = {
    complete: true,
    membership_complete: true,
    rank_complete: null,
    groups: 1,
    inputs: 1,
    additional_possible_groups: 0,
    keys: ["player"],
    excluded: {},
    notes: [],
    cutoff: result.cutoff,
  };
  result.stages = [
    { ...meta, kind: "games", name: "start", parents: [] },
    { ...meta, kind: "derive", name: "final", parents: ["start"] },
  ];
  return { ...item, result };
}
it("retains the active source, original study and verified records when exporting its own game log", () => {
  const records = [appearance(1), appearance(2)];
  const t = openSource();
  const series = {
    file: { type: "study", item: t, records },
    games: records.map((x) => x.game),
  } as PlotSource;
  const file = seriesFile(series, false);
  expect(file?.data).toMatchObject({
    view: "start",
    request: t.result.request,
    support: { count: 2, records },
  });
  t.result.stages[0].parents = ["other"];
  expect(seriesFile(series, false)).toBeUndefined();
});
it.each(["edition", "links", "coverage"])(
  "blocks a changed %s on the drill of an independently opened stage",
  async (which) => {
    const t = openSource();
    const r = {
      ...structuredClone(t.result),
      ...reply(1),
      request: t.result.request,
    };
    if (which === "edition") r.generation = "new";
    if (which === "links") r.support.linked_groups = 1;
    if (which === "coverage") r.stages[0].groups = 0;
    vi.mocked(runSearch).mockResolvedValueOnce(r);
    await expect(
      readAppearances(
        t,
        new AbortController().signal,
        [appearance(1)],
        () => {},
        () => 2,
      ),
    ).rejects.toMatchObject({ code: "generation_changed" });
  },
);

it.each([
  "ok",
  "links",
  "venue",
  "club",
  "opponent",
  "duplicate",
  "stage",
  "generation",
  "period",
])(
  "validates opposed appearances at their original per-player selection (%s)",
  async (variant) => {
    const meeting = {
      ...stage,
      by: ["player"],
      player_ids: [subject, 31],
      opposed: true,
      team_ids: [1610612754],
      opponent_ids: [1610612753],
      steps: [{ venue: "home" }],
    } as StudyTarget["stage"];
    const row = parent.rows[0];
    const source = {
      ...parent,
      group_count: 2,
      request: { ...parent.request, stages: [meeting] },
    };
    const records = [appearance(1), appearance(2)];
    const first = records[0].game;
    if (variant === "venue") first.venue = "away";
    if (variant === "club") first.team_id = 1610612745;
    if (variant === "opponent") first.opponent_team_id = 1610612744;
    if (variant === "duplicate") first.game_id = records[1].game.game_id;
    if (variant === "stage") records[1].stage = "other";
    if (variant === "period") first.stats!.season = "2020-21";
    vi.mocked(runSearch).mockResolvedValueOnce({
      ...source,
      drill: 1,
      offset: 0,
      has_more: false,
      generation: variant === "generation" ? "elsewhere" : parent.generation,
      support: {
        records,
        count: 2,
        linked_groups: variant === "links" ? 1 : 0,
        links: [],
      },
    });
    const question = {
      ...item,
      drill: 1,
      row,
      result: source,
      stage: meeting,
      opposed: true,
    };
    const read = readAppearances(
      question,
      new AbortController().signal,
      [],
      () => {},
      () => 2,
    );
    if (variant !== "ok") {
      await expect(read).rejects.toMatchObject({ code: "generation_changed" });
      return;
    }
    const games = await read;
    expect(games.map((t) => t.game.game_id)).toEqual(["1", "2"]);
    expect(vi.mocked(runSearch)).toHaveBeenCalledTimes(1);
    const graph = {
      file: { type: "study", item: question, records: games },
      games: games.map((t) => t.game),
    } as PlotSource;
    const file = seriesFile(graph, false);
    expect(file?.data.request).toEqual(source.request);
    expect(file?.data.drill).toBe(1);
    expect(
      seriesFile({ ...graph, games: graph.games!.slice(0, 1) }, false),
    ).toBeUndefined();
  },
);

it("rejects a record outside the selected game IDs on a simple subject drill", async () => {
  const result = structuredClone(parent);
  const source = { ...stage, game_ids: ["0022500001", "0022500002"] };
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
