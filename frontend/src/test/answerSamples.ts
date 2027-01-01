import type { GameResult } from "../api/search";
import type { StudyResult } from "../api/study";
import { newRequest } from "../lib/search";
// The same sample is delivered with a scalar and game IDs or a named
// column and a lazy drill. There is no full-game line or comparison object.
export function pair(count = false) {
  const season = "2025-26",
    season_type = "Regular Season",
    player_ids = [9, 2],
    by = ["player"],
    steps = count ? [{ stat: "pts", min_value: 30 }] : [],
    period = count ? undefined : "Q4",
    key = count ? "games" : "avg_pts",
    scope = { season, season_type, player_ids, steps, period };
  const stage = { kind: "games", name: "base", ...scope, by, measures: [key] };
  const common = {
    complete: true,
    membership_complete: true,
    group_count: 2,
    generation: "edition",
    has_more: false,
    offset: 0,
    notes: [],
  };
  const people = player_ids.map((id, i) => {
    const games = i ? 4 : 8;
    return {
      id,
      name: i ? "East Lake" : "North Park",
      games,
      value: count ? games : (i ? 25 : 58) / games,
      start_date: "2025-12-04",
      end_date: "2026-01-19",
      evidence: {
        sample_complete: true,
        eligibility_complete: true,
        membership_complete: true,
        uncertain_measures: [],
        value_ranges: {},
      },
    };
  });
  const game = {
    ...common,
    matched: { performances: 12 },
    qualified: { players: 2, performances: 12 },
    unit: count ? "games" : "PTS / Q4",
    request: {
      ...newRequest(),
      ...scope,
      subject: "player",
      rank: null,
      calculation: count ? "count" : "average",
    },
    rows: people.map(
      ({ id, name, games, value, start_date, end_date, evidence }) => ({
        player_id: id,
        player_name: name,
        label: name,
        group: { player: id },
        value,
        answer_value: value,
        sample: {
          performances: games,
          games,
          start_date,
          end_date,
          total: count ? games * 31 : games * value,
        },
        evidence,
        game_ids: Array.from({ length: games }, (_, i) => String(i + 100)),
      }),
    ),
  } as unknown as GameResult;
  const study = {
    ...common,
    request: { version: "2", stages: [stage] },
    view: "base",
    stages: [{ ...stage, keys: by, complete: true, membership_complete: true }],
    columns: {
      games: { label: "Games", unit: "games", precision: 0 },
      ...(!count && {
        avg_pts: {
          label: "Points per Q",
          unit: "PTS/Q",
          precision: 2,
          denominator: "games",
        },
      }),
      first_date: { label: "First Date", unit: "date" },
      last_date: { label: "Last Date", unit: "date" },
    },
    rows: people
      .slice()
      .reverse()
      .map(({ id, name, games, value, start_date, end_date, evidence }) => ({
        keys: { player: id },
        labels: { player: name },
        values: {
          games,
          [key]: value,
          first_date: start_date,
          last_date: end_date,
        },
        context: {},
        missing: [],
        rate_inputs: {},
        evidence,
      })),
  } as unknown as StudyResult;
  return { game, study };
}
export function solo(period: boolean, condition: boolean) {
  const { study, game } = pair();
  study.rows = [study.rows[1]];
  game.rows = [game.rows[0]];
  study.group_count = game.group_count = 1;
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.player_ids = game.request.player_ids = [9];
  study.stages[0].groups = 1;
  if (!period) {
    delete s.period;
    delete game.request.period;
    study.columns.avg_pts.unit = "PTS/G";
    game.unit = "PPG";
  }
  if (condition)
    s.steps = game.request.steps = [{ wl: "W" }, { stat: "ast", min_value: 5 }];
  return { study, game, s };
}
