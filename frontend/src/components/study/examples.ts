import type { StudyDimension, StudyFloor } from "../../api/study";
import type { GameStage, Stage, StudyRequest } from "../../api/study";

const season = "2023-24";
export function floor(
  minimum: number,
  by: StudyDimension[] = ["player"],
): StudyFloor {
  return { stat: "games", minimum, by };
}
export function sample(
  name: string,
  extra: Partial<GameStage> = {},
): GameStage {
  return {
    name,
    kind: "games",
    season,
    season_type: "Regular Season",
    measures: ["avg_pts"],
    by: ["player"],
    ...extra,
  };
}
const shooting = ["avg_pts", "avg_ast", "fg_pct", "total_fga"];
const stats = ["avg_pts", "avg_reb", "avg_ast", "avg_stl", "avg_blk"];
const playoff: Stage[] = [
  sample("regular", { measures: shooting, minimums: [floor(50)] }),
  sample("post", {
    measures: shooting,
    season_type: "Playoffs",
    minimums: [floor(10)],
  }),
  {
    kind: "match",
    name: "comparison",
    left: "regular",
    right: "post",
    on: ["player"],
    compute: [
      {
        id: "gain",
        op: "difference",
        args: ["post.avg_pts", "regular.avg_pts"],
      },
      {
        id: "shooting_change",
        op: "difference",
        args: ["post.fg_pct", "regular.fg_pct"],
      },
    ],
    having: [
      { column: "gain", op: "gt", value: 0 },
      { column: "post.fg_pct", op: "ge", value: "regular.fg_pct" },
    ],
    rank: { column: "gain", order: "desc", top: 10 },
  },
];
const actionSample = {
  season: "2025-26",
  game_ids: ["0022500003", "0022500622", "0022500726"],
};
export const examples: Record<string, Stage[]> = {
  "Playoff gains with shooting maintained": playoff,
  "Scoring share and points per minute in wins": [
    sample("wins", {
      steps: [{ wl: "W" }],
      minimums: [floor(15)],
      measures: ["total_pts", "total_team_pts", "total_minutes", "fta_rate"],
      compute: [
        { id: "share", op: "share", args: ["total_pts", "total_team_pts"] },
        {
          id: "per_minute",
          op: "per_minute",
          args: ["total_pts", "total_minutes"],
        },
      ],
      rank: { column: "share", order: "desc", top: 10 },
    }),
  ],
  "Triple-double averages": [
    sample("categories", {
      season: "2024-25",
      measures: stats,
      minimums: [floor(30)],
      compute: [
        {
          id: "qualified",
          op: "count_if",
          tests: stats.map((column) => ({ column, op: "ge", value: 10 })),
        },
      ],
      having: [{ column: "qualified", op: "ge", value: 3 }],
      rank: { column: "avg_pts", order: "desc" },
    }),
  ],
  "Consistency and percentiles": [
    sample("scoring", {
      measures: ["avg_pts", "median_pts", "sd_pts"],
      minimums: [floor(50)],
      having: [{ column: "avg_pts", op: "ge", value: 20 }],
      rank: { column: "sd_pts", order: "asc", percentile: true },
    }),
  ],
  "Rest advantage grid with subtotals": [
    sample("rest", {
      by: ["player", "outcome"],
      bands: [{ id: "rest_band", stat: "rest_advantage", cuts: [0, 1] }],
      measures: ["avg_pts", "fg_pct"],
      grid: true,
      subtotals: ["rest_band"],
      minimums: [floor(50)],
    }),
  ],
  "Opposing appearances": [
    sample("meetings", {
      season: "2020-21",
      end_season: season,
      player_ids: [203999, 203954],
      opposed: true,
      measures: shooting,
    }),
  ],
  "Above a weighted league average": [
    sample("players", { minimums: [floor(40)] }),
    {
      kind: "summary",
      name: "league",
      by: [],
      source: "players",
      metrics: [
        { id: "baseline", op: "mean", column: "avg_pts", weight: "games" },
      ],
    },
    {
      kind: "match",
      mode: "benchmark",
      name: "leaders",
      left: "players",
      right: "league",
      on: [],
      compute: [
        {
          id: "difference",
          op: "difference",
          args: ["players.avg_pts", "league.baseline"],
        },
      ],
      rank: { column: "difference", order: "desc", top: 10 },
    },
  ],
  "Wins against a personal baseline": [
    sample("wins", { steps: [{ wl: "W" }], minimums: [floor(20)] }),
    sample("all"),
    {
      kind: "match",
      name: "player_change",
      left: "all",
      right: "wins",
      on: ["player"],
      compute: [
        { id: "increase", op: "change", args: ["wins.avg_pts", "all.avg_pts"] },
      ],
      rank: { column: "increase", order: "desc", top: 10 },
    },
  ],
  "Repeat seasons against top defenses": [
    {
      kind: "ratings",
      name: "defenses",
      season: "2018-19",
      end_season: season,
      season_type: "Regular Season",
      measures: ["def_rating"],
      rank: { column: "def_rating", order: "asc", top: 5, within: ["season"] },
    },
    sample("qualifiers", {
      season: "2018-19",
      end_season: season,
      member: { stage: "defenses", on: { season: "season", opponent: "team" } },
      by: ["player", "season"],
      measures: ["avg_pts", "avg_ast", "total_pts"],
      minimums: [floor(5, ["player", "season"])],
      having: [
        { column: "avg_pts", op: "ge", value: 25 },
        { column: "avg_ast", op: "ge", value: 7 },
      ],
    }),
    {
      kind: "summary",
      name: "players",
      source: "qualifiers",
      by: ["player"],
      metrics: [{ id: "seasons", op: "distinct", column: "season" }],
      having: [{ column: "seasons", op: "ge", value: 3 }],
      rank: { column: "seasons", order: "desc" },
    },
  ],
  "First 100 career appearances before age 21": [
    sample("debut", {
      season: "2015-16",
      end_season: "2016-17",
      player_ids: [203999],
      measures: ["total_pts", "avg_pts", "avg_age"],
      window: { mode: "first", size: 100, reset: "career", max_age: 20 },
    }),
  ],
  "Last 15 team games including absences": [
    sample("schedule", {
      player_ids: [203999],
      by: ["player", "team"],
      measures: ["total_pts", "avg_pts"],
      window: { mode: "last", size: 15, clock: "team" },
    }),
  ],
  "Best five-game stretch by player": [
    sample("best", {
      measures: ["avg_pts", "total_pts"],
      window: { mode: "rolling", size: 5 },
      rank: { column: "avg_pts", order: "desc", within: ["player"], top: 1 },
    }),
  ],
  "Compare 15 appearances before and after a team change": [
    sample("before", { window: { mode: "before_move", size: 15 } }),
    sample("after", { window: { mode: "after_move", size: 15 } }),
    {
      name: "changes",
      kind: "match",
      left: "before",
      right: "after",
      on: ["player", "move"],
      compute: [
        {
          id: "difference",
          op: "difference",
          args: ["after.avg_pts", "before.avg_pts"],
        },
      ],
      rank: { column: "difference", order: "desc" },
    },
  ],
  "Assists after a scoring milestone": [
    sample("running", {
      season: "2022-23",
      player_ids: [2544],
      measures: ["total_pts"],
      window: { mode: "running" },
    }),
    {
      name: "milestone",
      kind: "derive",
      source: "running",
      having: [{ column: "total_pts", op: "ge", value: 1000 }],
      rank: { column: "last_date", order: "asc", within: ["player"], top: 1 },
    },
    {
      name: "dates",
      kind: "summary",
      source: "milestone",
      by: ["player"],
      metrics: [{ id: "reached", op: "min", column: "last_date" }],
    },
    sample("following", {
      season: "2022-23",
      player_ids: [2544],
      measures: ["avg_ast", "total_ast"],
      boundary: {
        stage: "dates",
        on: { player: "player" },
        column: "reached",
        op: "gt",
      },
    }),
  ],
  "Fourth-quarter bench scoring in road wins": [
    sample("fourth", {
      season: "2024-25",
      period: "Q4",
      steps: [
        { field: "role", value: "bench" },
        { venue: "away" },
        { wl: "W" },
      ],
      measures: ["avg_pts", "fg_pct", "avg_reb", "avg_game_pts"],
      minimums: [floor(15)],
      rank: { column: "avg_pts", order: "desc", top: 5 },
    }),
  ],
  "Team scoring leaders by quarter": [
    sample("quarters", {
      season: "2024-25",
      subject: "team",
      period: "quarters",
      by: ["team", "period"],
      measures: ["avg_pts", "period_wins", "period_ties", "wins"],
      rank: { column: "avg_pts", order: "desc", within: ["period"], top: 3 },
    }),
  ],
  "Playoff scoring change from Q1 to Q4": [
    ...(["Q1", "Q4"] as const).map((period) =>
      sample(period === "Q1" ? "first" : "fourth", {
        season: "2025-26",
        season_type: "Playoffs",
        period,
        minimums: [floor(10)],
        measures: ["avg_pts", "fg_pct"],
      }),
    ),
    {
      kind: "match",
      name: "change",
      left: "first",
      right: "fourth",
      on: ["player"],
      compute: [
        {
          id: "gain",
          op: "difference",
          args: ["fourth.avg_pts", "first.avg_pts"],
        },
      ],
      having: [{ column: "gain", op: "gt", value: 0 }],
      rank: { column: "gain", order: "desc", top: 5 },
    },
  ],
  "Fourth-quarter shooting in wins after losing Q3": [
    sample("qualifying", {
      season: "2024-25",
      subject: "team",
      period: "Q3",
      by: ["team", "game"],
      steps: [{ stat: "margin", max_value: 0, strict_max: true }],
      measures: ["avg_margin", "avg_final_margin"],
    }),
    sample("fourth", {
      season: "2024-25",
      period: "Q4",
      steps: [{ wl: "W" }],
      member: { stage: "qualifying", on: { team: "team", game: "game" } },
      measures: ["efg_pct", "total_pts", "total_fga"],
      minimums: [{ stat: "fga", minimum: 35, by: ["player"] }],
      rank: { column: "efg_pct", order: "desc", top: 5 },
    }),
  ],
  "Q3 starts before and after the first team change": [
    sample("move", {
      season: "2024-25",
      window: { mode: "after_move", size: 1 },
      measures: ["games"],
    }),
    {
      kind: "summary",
      name: "debut",
      source: "move",
      by: ["player"],
      metrics: [{ id: "first_change", op: "min", column: "first_date" }],
    },
    ...(["prior", "later"] as const).map((name) =>
      sample(name, {
        season: "2024-25",
        period: "Q3",
        steps: [{ field: "role", value: "starter" }],
        boundary: {
          stage: "debut",
          on: { player: "player" },
          column: "first_change",
          op: name === "prior" ? "lt" : "ge",
        },
        measures: ["avg_pts", "total_pts", "fg_pct", "total_fga"],
        minimums: [floor(8)],
      }),
    ),
    {
      kind: "match",
      name: "change",
      left: "prior",
      right: "later",
      on: ["player"],
      compute: [
        {
          id: "gain",
          op: "difference",
          args: ["later.avg_pts", "prior.avg_pts"],
        },
      ],
      rank: { column: "gain", order: "desc" },
    },
  ],
  "Corner threes · rebuilt sample": [
    sample("corners", {
      ...actionSample,
      basis: "shots",
      shots: { zone: "corner" },
      measures: ["total_fg3m", "total_fg3a", "fg3_pct", "total_assisted_fgm"],
      rank: { column: "total_fg3m", order: "desc", top: 5 },
    }),
  ],
  "Assisted corner threes by pair · rebuilt sample": [
    sample("pairs", {
      ...actionSample,
      basis: "shots",
      shots: { zone: "corner" },
      by: ["player", "passer"],
      measures: ["total_fg3m", "total_assisted_pts"],
      rank: { column: "total_fg3m", order: "desc", top: 5 },
    }),
  ],
  "Clutch points and turnovers · rebuilt sample": [
    sample("credits", {
      ...actionSample,
      subject: "team",
      by: ["team"],
      basis: "clutch",
      measures: ["total_pts", "fg_pct", "total_tov", "total_clutch_events"],
      rank: { column: "total_pts", order: "desc", top: 5 },
    }),
  ],
  "Custom game sample": [sample("games")],
};
export function newStudy(label = Object.keys(examples)[0]): StudyRequest {
  return { version: "2", stages: structuredClone(examples[label]) };
}
