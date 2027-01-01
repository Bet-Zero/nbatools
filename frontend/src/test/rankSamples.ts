import type { GameResult } from "../api/search";
import type { StudyResult } from "../api/study";
import { newRequest } from "../lib/search";

export function ranking(mode: "bench" | "total" | "team" | "game" = "bench") {
  const team = mode === "team",
    game = mode === "game",
    floor = mode === "total";
  const subject = team ? "team" : "player";
  const field = team ? "fg3_pct" : floor ? "blk" : "pts";
  const key = team
    ? "fg3_pct"
    : floor
      ? "total_blk"
      : game
        ? "total_pts"
        : "avg_pts";
  const unit = team ? "fraction" : floor ? "BLK" : game ? "PTS" : "PTS/G";
  const by = game ? [subject, "game"] : [subject];
  const common = {
    season: "2025-26",
    season_type: "Regular Season",
    subject,
    steps: team
      ? [{ wl: "W" }]
      : floor
        ? [{ venue: "away" }]
        : game
          ? []
          : [{ field: "role", value: "bench" }],
  };
  const minimums =
    team || floor
      ? [{ by, stat: team ? "fg3a" : "games", minimum: team ? 200 : 15 }]
      : [];
  const shape = {
    complete: true,
    membership_complete: true,
    rank_complete: true,
    additional_possible_groups: 0,
  };
  const data = {
    ...shape,
    group_count: 52,
    note_info: mode === "bench" ? [{ code: "roles" }] : [],
    notes:
      mode === "bench" ? ["Roles use trusted starters on each game date."] : [],
    offset: 0,
    page_size: 2,
    has_more: true,
    generation: "snapshot",
    cutoff: "2026-04-12",
    possible_entrants: [],
  };
  const rows = [0, 1].map((i) => {
    const rank = i + 1,
      player = i ? "Bonnie Foil" : "Pat Moss",
      person = team ? 1610612748 + i : 203 + i;
    const subjectName = team ? (i ? "MIL" : "MIA") : player;
    const n = team ? 24 : floor ? 22 : game ? 1 : i ? 8 : 2;
    const value = team
      ? (103 - i) / 240
      : floor
        ? 40 - i
        : game
          ? 48 - i
          : (i ? 171 : 46) / n;
    const first_date = "2025-12-03",
      last_date = game ? first_date : "2025-12-26";
    const keys = {
      [subject]: person,
      ...(game ? { game: "002250006" + i } : {}),
    };
    const labels = {
      [subject]: subjectName,
      ...(game ? { game: keys.game } : {}),
    };
    const evidence = {
      eligibility_complete: true,
      membership_complete: true,
      sample_complete: true,
      uncertain_measures: [],
      verified_rank: rank,
      verified_tied: 1,
      position_complete: true,
      ties_complete: true,
      value_ranges: {},
    };
    const placement = {
      rank,
      tied: 1,
      evidence,
      rate_inputs: team ? { [key]: [103 - i, 240] } : {},
      missing: [],
    };
    return {
      keys,
      labels,
      n,
      first_date,
      last_date,
      value,
      person,
      placement,
      subjectName,
    };
  });
  const measurements = { measures: [key], minimums, having: [] };
  const v1 = {
    ...data,
    unit: team ? "3P%" : mode === "bench" ? "PPG" : unit,
    request: {
      ...newRequest(),
      ...common,
      metric: field,
      calculation: team ? "rate" : mode === "bench" ? "average" : "total",
      rank: "desc",
      group_by: by,
      ...((team || floor) && {
        analysis: { version: "1", rank_by: key, ...measurements, within: [] },
      }),
    },
    matched: {},
    qualified: {},
    rows: rows.map(
      ({
        keys,
        n,
        first_date,
        last_date,
        value,
        placement,
        subjectName,
        person,
      }) => ({
        ...placement,
        group: keys,
        [subject + "_id"]: person,
        [subject + "_name"]: subjectName,
        team_abbrs: [team ? subjectName : "MIA"],
        game_ids: game ? [keys.game] : [],
        line: {},
        value,
        answer_value: value,
        values: team || floor ? { [key]: value } : undefined,
        sample: {
          performances: n,
          games: n,
          start_date: first_date,
          end_date: last_date,
          total: mode === "bench" ? n * value : value,
          average: mode === "bench" ? value : value / n,
        },
      }),
    ),
  } as unknown as GameResult;
  const v2 = {
    ...data,
    view: "arbitrary",
    request: {
      version: "2",
      stages: [
        {
          ...common,
          ...measurements,
          kind: "games",
          name: "arbitrary",
          by,
          rank: { column: key, order: "desc" },
        },
      ],
    },
    stages: [
      {
        ...shape,
        kind: "games",
        name: "arbitrary",
        keys: by,
        inputs: 52,
        groups: 52,
        excluded: {},
      },
    ],
    columns: {
      games: { unit: "games", precision: 0, label: "Games" },
      [key]: { label: "Column X", unit, precision: 2 },
    },
    rows: rows.map(
      ({ keys, labels, n, first_date, last_date, value, placement }) => ({
        ...placement,
        keys,
        labels,
        context: {},
        values: { games: n, [key]: value, first_date, last_date },
      }),
    ),
  } as unknown as StudyResult;
  return [v1, structuredClone(v2)] as const;
}

export function openStandings(total = false) {
  const [g, s] = ranking(total ? "total" : "bench");
  for (const r of [g, s]) {
    r.group_count = 2;
    r.has_more = false;
    r.complete = r.membership_complete = r.rank_complete = false;
    r.additional_possible_groups = 5;
    for (const [i, row] of r.rows.entries()) {
      const e = row.evidence!;
      e.membership_complete = e.position_complete = e.ties_complete = false;
      e.rank_range = [i + 1, i + 6];
      if ("keys" in row) row.rank = row.tied = null;
      else
        row.game_ids = Array.from({ length: row.sample.performances }, (_, j) =>
          String(j + 1),
        );
    }
  }
  g.request.limit = s.request.stages[0].rank!.top = 2;
  g.request.include_ties = true;
  Object.assign(s.stages[0], {
    groups: 2,
    complete: false,
    rank_complete: false,
    membership_complete: false,
    additional_possible_groups: 5,
    inputs: 7,
  });
  s.stages[0].excluded.unresolved = g.excluded = 0;
  g.possible_entrants = ["West Hill", "South Oak"];
  s.possible_entrants = g.possible_entrants.map((player, i) => ({
    keys: { player: 500 + i },
    labels: { player },
  }));
  return [g, s] as const;
}
