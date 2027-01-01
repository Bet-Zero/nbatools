import { expect, it } from "vitest";
import type { Game } from "../../api/search";
import { answer } from "../../test/singleFixture";
import {
  compactFields,
  gameFields,
  orderedGames,
  defaultLog,
  logMetric,
} from "./logs";
import { report } from "../../lib/resultExport";

it("features the named box statistic in the evidence behind a conditional record", () => {
  const game = answer("average");
  game.request.calculation = "record";
  game.request.steps = [{ stat: "fg3m", min_value: 15 }];
  expect(logMetric(game)).toBe("fg3m");
  expect(gameFields(game)[0]).toBe("fg3m");
  game.request.steps = [{ stat: "fg3m", min_value: 15, owner: "opponent" }];
  expect(logMetric(game)).toBe("pts");
  game.request.steps = [{ stat: "reb", min_value: 8 }];
  expect(logMetric(game)).toBe("reb");
  game.request.calculation = "average";
  expect(logMetric(game)).toBe("pts");
});

it("labels the record fraction separately from the engine's supporting sample metric", () => {
  const r = answer("average");
  r.request.calculation = "record";
  r.unit = "W–L";
  r.rows[0].value = 1;
  const [header, row] = report(r, "csv").split("\r\n");
  expect(header).toContain('"sample_metric","total","average"');
  expect(row).toContain('"pts",138,23');
  expect(header).toContain('"calculation","value_basis"');
  expect(row).toContain('"record","wins / team_games"');
  expect(row).toContain('"6–0"');
  expect(JSON.parse(report(r, "json")).result.request).toEqual(r.request);
});

it("uses supported sub-minute times in the same units as the rest of a log", () => {
  const games = [
    { stats: { minutes: 0, appearance_seconds: 30 } },
    { stats: { minutes: 0.3, appearance_seconds: null } },
  ].map(
    ({ stats }, i): Game => ({
      team_id: 1,
      opponent_team_id: 2,
      team_abbr: "AAA",
      opponent_team_abbr: "BBB",
      wl: "W",
      venue: "home",
      game_id: String(i),
      game_date: "2025-11-0" + (i + 1),
      pts: 0,
      ast: 0,
      reb: 0,
      stats,
    }),
  );
  expect(orderedGames(games, { ...defaultLog, sort: "minutes" })[0]).toBe(
    games[0],
  );
});

it("orders all games by a signed result, keeps unknowns last and leaves chronology alone", () => {
  const games = [-7, 5, null, 9, 5].map((margin, i) => ({
    team_id: 1,
    opponent_team_id: 2,
    team_abbr: "AAA",
    opponent_team_abbr: "BBB",
    wl: "W",
    pts: 20,
    reb: 2,
    ast: 3,
    game_date: "2026-01-0" + (i + 1),
    game_id: String(i),
    stats: { margin },
    venue: i % 2 ? "home" : "away",
  })) as Game[];
  const sorted = { ...defaultLog, sort: "Result" };
  expect(orderedGames(games, sorted).map((g) => g.game_id)).toEqual([
    "3",
    "4",
    "1",
    "0",
    "2",
  ]);
  expect(
    orderedGames(games, { ...sorted, asc: true }).map((g) => g.game_id),
  ).toEqual(["0", "4", "1", "3", "2"]);
  expect(
    orderedGames(games, { ...sorted, venue: "away" }).map((g) => g.game_id),
  ).toEqual(["4", "0", "2"]);
  expect(games.map((g) => g.game_id)).toEqual(["0", "1", "2", "3", "4"]);
});

it.each([
  ["fg_pct", "fgm", "fga"],
  ["fg3_pct", "fg3m", "fg3a"],
  ["ft_pct", "ftm", "fta"],
] as const)(
  "prioritizes the evidence for %s without losing a condition, sort or custom column",
  (rate, made, shots) => {
    const r = answer("rate");
    r.request.metric = rate;
    r.request.steps = [];
    expect(gameFields(r)).toEqual([rate, made, shots]);
    r.request.steps = [{ stat: shots, min_value: 10 }];
    expect(gameFields(r)).toEqual([rate, shots, made]);
    r.request.steps = [{ stat: "ast", min_value: 5 }];
    expect(gameFields(r)).toEqual([rate, "ast", shots, made]);
    expect(gameFields(r, rate, ["tov"], "pts")).toEqual([rate, "tov", "pts"]);
  },
);

it.each([
  ["ts_pct", ["pts", "fga", "fta"]],
  ["efg_pct", ["fgm", "fg3m", "fga"]],
  ["fta_rate", ["fta", "fga"]],
] as const)(
  "keeps the inputs of %s ahead of unrelated stats in both log formats",
  (key, basis) => {
    const r = answer("rate");
    r.request.metric = key;
    r.request.steps = [];
    const order = [key, ...basis];
    expect(gameFields(r)).toEqual(order);
    expect(compactFields([key], [])).toEqual(order);
  },
);
