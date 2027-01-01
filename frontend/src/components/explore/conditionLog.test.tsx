import { evidenceKey } from "./image";
import GameScore from "./GameScore";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Game, Step, GameResult } from "../../api/search";
import type { GameStage } from "../../api/study";
import { newRequest } from "../../lib/search";
import { GameLog } from "./Games";
import { logMetric, gameLabel, orderedGames, defaultLog } from "./logs";
import { gameLogGrid } from "./logSource";
import { logColumns } from "./logColumns";
import { studyFields } from "./studyGames";

const steps: Step[] = [{ owner: "opponent", stat: "fg3m", min_value: 15 }];
const game = (n: number, stats: Game["stats"]): Game => ({
  game_id: "G" + n,
  game_date: "2025-12-0" + n,
  venue: "home",
  team_abbr: "PHI",
  team_id: 1,
  opponent_team_abbr: "BOS",
  opponent_team_id: 2,
  wl: "W",
  pts: 118,
  reb: 40,
  ast: 21,
  stats: { pts: 118, reb: 40, ast: 21, team_pts: 118, opp_pts: 111, ...stats },
});
const games = [
  game(1, { fg3m: 10, opp_fg3m: 21 }),
  game(2, { fg3m: 18, opp_fg3m: 15 }),
];
const team = {
  request: {
    ...newRequest(),
    subject: "team",
    calculation: "record",
    group_by: "team",
    steps,
  },
} as GameResult;
const study = {
  name: "games",
  kind: "games",
  season: "2025-26",
  season_type: "Regular Season",
  subject: "team",
  steps,
  measures: ["wins", "losses"],
} as GameStage;
it("keeps the final result and shows who made the shots on the compact log and selected image", () => {
  const { container } = render(
    <GameLog
      games={games}
      result={team}
      metric={logMetric(team)}
      hide={() => {}}
    />,
  );
  const sort = screen.getByRole("button", { name: "Opp 3PM" });
  expect(container.querySelector("tbody tr")!.textContent).toContain("15");
  fireEvent.click(sort);
  expect(
    screen.getAllByRole("button", { name: /Open game/ })[0],
  ).toHaveAccessibleName("Open game G1 2025-12-01");
  const c = logColumns(team, games, logMetric(team), undefined, "opp_fg3m");
  expect(c.field("Result").featured).toBe(true);
  expect(c.keys[0]).toBe("opp_fg3m");
  expect(
    orderedGames(games, { ...defaultLog, sort: "opp_fg3m" }, c.sortValue),
  ).toEqual(games);
  const grid = gameLogGrid(team.request, games, c);
  expect(grid.columns[3].name).toBe("Opp 3PM");
  expect(grid.rows.map((r) => r[3])).toEqual(["21", "15"]);
});
it("does not infer opponent makes from a threshold or the subject line in an incomplete study log", () => {
  const g = [game(2, { fg3m: 21 })];
  const { fields, evidenceFields } = studyFields(study);
  const data = {
    generation: "v1",
    caption: "A",
    records: [],
    request: study,
    evidenceFields,
  };
  const { rerender } = render(
    <GameLog
      games={g}
      result={data}
      metric={fields[0]}
      columns={fields}
      hide={() => {}}
    />,
  );
  expect(screen.getByText(/Opp 3PM.*unavailable/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Opp 3PM" })).toBeVisible();
  expect(screen.getByText("—")).toBeVisible();
  rerender(
    <GameLog
      games={games}
      result={data}
      metric={fields[0]}
      columns={fields}
      hide={() => {}}
    />,
  );
  expect(screen.queryByText(/unavailable/)).toBeNull();
  const c = logColumns(
    undefined,
    games,
    fields[0],
    fields,
    undefined,
    false,
    study,
  );
  expect(c.keys[0]).toBe("opp_fg3m");
  expect(c.cell(g[0], "opp_fg3m")).toBe("—");
  const mixed = gameLogGrid(study, [...g, ...games], c);
  expect(evidenceKey(mixed.columns, mixed.rows)).toMatch(/dash.*unavailable/i);
  expect(evidenceKey(mixed.columns, mixed.rows.slice(1))).toBe("");
  expect(evidenceKey(mixed.columns.slice(0, 3), mixed.rows)).toBe("");
  expect(c.cell(games[0], "opp_fg3m")).toBe("21");
  expect(c.field("Result").featured).toBe(true);
});
it("keeps personal, teammate aggregate and opposition credits separate in both layouts", () => {
  const s: Step[] = [
    { stat: "ast", min_value: 3 },
    { stat: "ast", owner: "team", min_value: 17 },
    { stat: "ast", owner: "opponent", max_value: 25 },
  ];
  const q = {
    request: {
      ...newRequest(),
      steps: s,
      subject: "player",
      calculation: "average",
      metric: "ast",
    },
  } as GameResult;
  const stage = {
    ...study,
    subject: "player",
    steps: s,
    measures: ["avg_ast"],
  } as GameStage;
  const { fields } = studyFields(stage);
  const g = game(1, { team_ast: 28, opp_ast: 19 });
  for (const c of [
    logColumns(q, [g], "ast"),
    logColumns(undefined, [g], fields[0], fields, undefined, false, stage),
  ]) {
    const first = c.keys.slice(0, 3);
    expect(first.map((k) => c.field(k).title)).toEqual([
      "AST",
      "Team AST",
      "Opp AST",
    ]);
    expect(first.map((k) => c.cell(g, k))).toEqual(["21", "28", "19"]);
  }
});
it("preserves side-owned proportions, ranges and nested predicates without manufacturing an individual rate", () => {
  const s: Step[] = [
    {
      op: "or",
      conditions: [
        { owner: "opponent", stat: "fg3_pct", min_value: 0.3 },
        { owner: "opponent", stat: "reb", max_value: 42 },
      ],
    },
  ];
  const g = game(1, {
    fg3_pct: 0.3,
    opp_fg3_pct: 0.42857,
    opp_reb_min: 37,
    opp_reb_max: 38,
  });
  const c = logColumns(
    { ...team, request: { ...team.request, steps: s } },
    [g],
    "pts",
  );
  expect(c.keys.slice(0, 2)).toEqual(["opp_fg3_pct", "opp_reb"]);
  expect(c.keys.slice(0, 2).map(gameLabel)).toEqual(["Opp 3P%", "Opp REB"]);
  expect(c.cell(g, "opp_fg3_pct")).toBe("42.9%");
  expect(c.cell(g, "opp_reb")).toBe("37–38");
});

it("uses only the requested side of an opened game to disclose a missing full-game credit", () => {
  const g = game(2, { fg3m: 10 });
  const entry = {
    caption: "Record",
    request: study,
    records: [],
    generation: "snapshot",
    evidenceFields: studyFields(study).evidenceFields,
  };
  const sides = [
    {
      id: 1,
      abbr: "PHI",
      venue: "home",
      players: [],
      stats: { pts: 118, fg3m: 10 },
    },
    {
      id: 2,
      abbr: "BOS",
      venue: "away",
      players: [],
      stats: { pts: 111, fg3m: 16 },
    },
  ];
  const { container, rerender } = render(
    <GameScore g={g} teams={sides} result={entry} />,
  );
  const summary = () => container.querySelector(".gameReason summary b")!;
  expect(summary()).toHaveTextContent("PHI · Win · BOS · 16 3PM");
  expect(summary().textContent).not.toContain("10 3PM");
  for (const invalid of [
    { ...entry, request: { ...study, period: "Q3" as const } },
    { ...entry, request: { ...study, basis: "clutch" as const } },
  ]) {
    rerender(<GameScore g={g} teams={sides} result={invalid} />);
    expect(summary().textContent).not.toContain("16 3PM");
  }
  rerender(
    <GameScore
      g={g}
      teams={[sides[0], { ...sides[1], id: 42 }]}
      result={entry}
    />,
  );
  expect(summary().textContent).not.toContain("16 3PM");
  rerender(
    <GameScore
      g={{ ...g, stats: { ...g.stats, opp_fg3m: null } }}
      teams={sides}
      result={entry}
    />,
  );
  expect(summary().textContent).not.toContain("16 3PM");
  rerender(<GameScore g={games[0]} teams={[]} result={team} />);
  expect(summary()).toHaveTextContent("PHI · Win · BOS · 21 3PM");
  expect(g.stats).not.toHaveProperty("opp_fg3m");
});

it.each(["margin", "abs_margin", "final_margin", "final_abs_margin"] as const)(
  "shows the evidence for a %s condition beside the scoring answer and final",
  (stat) => {
    const steps: Step[] = [
      { op: "or", conditions: [{ stat, min_value: 5 }, { wl: "L" }] },
    ];
    const q = {
      ...team.request,
      period: "Q4",
      steps,
      calculation: "average",
      metric: "pts",
    } as const;
    const s = { ...study, period: q.period, steps, measures: ["avg_pts"] };
    const g = game(4, {
      period: "Q4",
      period_result: "W",
      team_pts: 31,
      opp_pts: 26,
      final_team_pts: 119,
      final_opp_pts: 109,
    });
    g.pts = 31;
    for (const source of [{ ...team, request: q }, undefined]) {
      const c = logColumns(
        source,
        [g],
        "pts",
        source ? undefined : studyFields(s).fields,
        undefined,
        false,
        s,
      );
      const grid = gameLogGrid(q, [g], c);
      expect(grid.columns.slice(2, 4).map((x) => x.name)).toEqual([
        "Final",
        "PTS",
      ]);
      expect(grid.rows[0][2]).toContain("119–109");
      expect(c.field("pts").featured).toBe(true);
      if (stat.startsWith("final_"))
        expect(c.keys).not.toContain("period_result");
      else {
        expect(c.keys[1]).toBe("period_result");
        expect(grid.columns[4].name).toBe("Q4");
        expect(grid.rows[0][4]).toBe("W 31–26");
        expect(c.cell(game(5, { period: "Q4" }), "period_result")).toBe("—");
      }
    }
  },
);

it("binds a player's club to each game and preserves the matchup on a single-row image", () => {
  const steps: Step[] = [{ wl: "L" }, { stat: "abs_margin", max_value: 7 }];
  const q = {
    request: {
      ...newRequest(),
      subject: "player",
      steps,
      calculation: "count",
    },
  } as GameResult;
  const s: GameStage = {
    ...study,
    subject: "player",
    steps,
    measures: ["games"],
  };
  const { fields } = studyFields(s);
  const records = [1610612755, 1610612754].map((id, i) => ({
    ...game(i + 1, { team_pts: 108, opp_pts: 115, abs_margin: 7, margin: -7 }),
    wl: "L" as const,
    team_abbr: i ? "IND" : "PHI",
    team_id: id,
    player_id: 5,
    player_name: "A West",
  }));
  for (const c of [
    logColumns(q, records, logMetric(q)),
    logColumns(undefined, records, fields[0], fields, undefined, false, s),
  ]) {
    expect(c.keys[0]).toBe("abs_margin");
    const grid = gameLogGrid(q.request, records.slice(1), c);
    expect(grid.columns.slice(1, 4).map((x) => x.name)).toEqual([
      "Matchup",
      "Result",
      "Gap",
    ]);
    expect(grid.rows[0][1]).toBe("IND vs BOS");
    expect(grid.rows[0][3]).toBe("7");
    expect(grid.art?.[0]?.column).toBe("Matchup");
  }
  const ui = render(
    <GameLog
      result={q}
      games={records}
      metric={logMetric(q)}
      hide={() => {}}
    />,
  );
  expect(ui.getByRole("button", { name: /Matchup/ })).toBeVisible();
  expect(
    ui.getByRole("button", { name: /Open game G2/ }),
  ).toHaveAccessibleDescription(/Played for IND/);
  expect(ui.getByText("IND")).toBeVisible();
  expect(ui.getByText("PHI")).toBeVisible();
  const one = logColumns(q, records.slice(1), logMetric(q));
  expect(gameLogGrid(q.request, records.slice(1), one).columns[1].name).toBe(
    "Opponent",
  );
});

it.each(["W", "L"] as const)(
  "highlights the %s that qualified a game count without promoting the internal scoring metric",
  (wl) => {
    const steps = [{ venue: "home" as const }, { wl }];
    const q = {
      ...team,
      request: {
        ...team.request,
        steps,
        calculation: "count",
        analysis: {
          version: "1",
          measures: ["games"],
          minimums: [],
          having: [],
          rank_by: "games",
          within: ["season"],
        },
        metric: "pts",
      },
    } as GameResult;
    const s = { ...study, steps, measures: ["games"] };
    const { fields } = studyFields(s);
    for (const c of [
      logColumns(q, [], logMetric(q)),
      logColumns(undefined, [], fields[0], fields, undefined, false, s),
    ]) {
      expect(c.field("Result").featured).toBe(true);
      expect(c.field("pts").featured).toBe(false);
    }
    q.request.steps.push({ stat: "ast", min_value: 9 });
    expect(logColumns(q, [], logMetric(q)).field("ast").featured).toBe(true);
  },
);

it.each([
  "rest",
  "rest_advantage",
  "overtimes",
  "series_game",
  "pregame_pct",
  "usg_pct",
] as const)(
  "keeps %s beside the requested statistic on both game evidence paths without filling gaps from the condition",
  (stat) => {
    const steps: Step[] = [{ stat, min_value: 0 }];
    const q = {
      ...team,
      request: {
        ...team.request,
        steps,
        calculation: "average" as const,
        metric: "pts" as const,
      },
    };
    const s = { ...study, steps, measures: ["avg_pts"] };
    const { fields } = studyFields(s);
    const records = [game(1, { [stat]: 0 }), game(2, {})];
    for (const c of [
      logColumns(q, records, "pts"),
      logColumns(undefined, records, fields[0], fields, undefined, false, s),
    ]) {
      expect(c.keys.slice(0, 2)).toEqual(["pts", stat]);
      expect(c.field(stat).featured).toBe(false);
      const grid = gameLogGrid(q.request, records, c);
      expect(grid.columns[4].name).toBe(gameLabel(stat));
      expect(grid.rows[0][4]).toMatch(/^0/);
      expect(grid.rows[1][4]).toBe("—");
    }
  },
);
it("highlights all inclusion tests for counts instead of the default scoring column", () => {
  const steps: Step[] = [
    { stat: "reb", min_value: 10 },
    { stat: "ast", min_value: 9, max_value: 9 },
  ];
  const q = {
    ...team,
    request: {
      ...team.request,
      steps,
      calculation: "count" as const,
      metric: "pts" as const,
    },
  };
  const s = { ...study, steps, measures: ["games"] };
  const { fields } = studyFields(s);
  for (const c of [
    logColumns(q, games, logMetric(q)),
    logColumns(undefined, games, fields[0], fields, undefined, false, s),
  ]) {
    expect(c.keys.slice(0, 2)).toEqual(["reb", "ast"]);
    expect(c.field("ast").featured).toBe(true);
    expect(c.field("reb").featured).toBe(true);
    expect(c.field("pts").featured).toBe(false);
  }
});

const namedStage: GameStage = {
  ...study,
  team_ids: [1],
  steps: [
    {
      player_id: 17,
      conditions: [
        { stat: "ast", min_value: 6 },
        { stat: "tov", max_value: 2 },
      ],
    },
  ],
  measures: ["wins", "losses", "win_pct"],
};
function playerBox() {
  const player = {
    id: 17,
    name: "Marie Green",
    participation: "played" as const,
    stats: { pts: 29, ast: 11, tov: 1 },
  };
  return [
    {
      id: 1,
      abbr: "PHI",
      venue: "home",
      stats: { pts: 118 },
      players: [player],
    },
    { id: 2, abbr: "BOS", venue: "away", stats: { pts: 111 }, players: [] },
  ];
}
const stageOrigin = {
  generation: "fixture",
  caption: "Sample",
  request: namedStage,
  records: [],
};
it("keeps the team result distinct from the named player's credits in unpopulated study records", () => {
  const g = game(1, { ast: 21, tov: 18 });
  const { fields } = studyFields(namedStage);
  const { container } = render(
    <GameLog
      result={stageOrigin}
      games={[g]}
      metric={fields[0]}
      columns={fields}
      hide={() => {}}
    />,
  );
  const layout = logColumns(
    undefined,
    [g],
    fields[0],
    fields,
    undefined,
    false,
    namedStage,
  );
  expect(layout.field("Result").featured).toBe(true);
  expect(layout.field("ast").title).toMatch(/(Team|PHI) AST/);
  expect(container).toHaveTextContent(/open a game.*player/i);
  const grid = gameLogGrid(namedStage, [g], layout);
  expect(grid.columns.map((c) => c.name)).toContain(layout.field("ast").title);
  expect(grid.rows[0]).toContain("21");
});
it("uses the existing participant fields consistently when either source includes them", () => {
  const g = game(1, { ast: 21, tov: 18 });
  g.participants = [
    {
      player_id: 17,
      player_name: "Marie Green",
      side: "team",
      participation: "played",
      stats: { ast: 11, tov: 1 },
      appearance_team_abbr: "PHI",
    },
  ];
  const { fields } = studyFields(namedStage);
  const layout = logColumns(
    undefined,
    [g],
    fields[0],
    fields,
    undefined,
    false,
    namedStage,
  );
  expect(layout.keys.slice(0, 2)).toEqual([
    "player:17:team:ast",
    "player:17:team:tov",
  ]);
  const grid = gameLogGrid(namedStage, [g], layout);
  expect(grid.rows[0].slice(3, 5)).toEqual(["11", "1"]);
  expect(grid.columns[3].name).toContain("Green AST");
  const { container } = render(
    <GameScore g={g} teams={playerBox()} result={stageOrigin} />,
  );
  expect(container.querySelector(".gameReason summary")).toHaveTextContent(
    /Green.*11 AST.*1 TOV/,
  );
  expect(container.querySelectorAll(".gameReason summary small")).toHaveLength(
    1,
  );
});
it("opens the named player's recorded line from an already verified full game, without filling it from the team", () => {
  const g = game(1, { ast: 21, tov: 18 });
  const { container, rerender } = render(
    <GameScore g={g} teams={playerBox()} result={stageOrigin} />,
  );
  const proof = () => container.querySelector(".gameReason summary");
  expect(proof()).toHaveTextContent(/Win.*Marie Green.*11 AST.*1 TOV/);
  expect(proof()).not.toHaveTextContent(/21 AST|18 TOV|29 PTS/);
  const [first, second] = playerBox();
  const [player] = first.players;
  for (const teams of [
    [{ ...first, id: 78 }, second],
    [
      { ...first, players: [] },
      { ...second, players: [player] },
    ],
    [first, { ...second, players: [player] }],
    [
      { ...first, players: [{ ...player, participation: "unknown" as const }] },
      second,
    ],
    [{ ...first, players: [{ ...player, side_disputed: true }] }, second],
  ]) {
    rerender(<GameScore g={g} teams={teams} result={stageOrigin} />);
    expect(proof()).not.toHaveTextContent(/Marie|11 AST|21 AST/);
  }
  for (const request of [
    { ...namedStage, period: "Q2" as const },
    { ...namedStage, basis: "clutch" as const },
  ]) {
    rerender(
      <GameScore
        g={g}
        teams={playerBox()}
        result={{ ...stageOrigin, request }}
      />,
    );
    expect(proof()).not.toHaveTextContent(/Marie|11 AST/);
  }
  g.participants = [
    {
      player_id: 17,
      player_name: "Marie Green",
      side: "team",
      participation: "unknown",
      stats: {},
    },
  ];
  rerender(<GameScore g={g} teams={playerBox()} result={stageOrigin} />);
  expect(proof()).not.toHaveTextContent(/11 AST/);
});

it("uses the opponent's player ID even when the box is in visitor-first order, skipping unavailable individual credits", () => {
  const [first, other] = playerBox();
  const games = [
    {
      ...other,
      players: [{ ...first.players[0], stats: { ast: 9, tov: null } }],
    },
    { ...first, players: [] },
  ];
  const subject = game(1, { ast: 21, opp_tov: 18 });
  const q = {
    ...namedStage,
    steps: [
      {
        player_id: 17,
        side: "opponent" as const,
        conditions: [
          { stat: "ast" as const, min_value: 7 },
          { stat: "tov" as const, max_value: 2 },
        ],
      },
    ],
  };
  const { container } = render(
    <GameScore
      g={subject}
      teams={games}
      result={{ ...stageOrigin, request: q }}
    />,
  );
  const text = container.querySelector(".gameReason summary");
  expect(text).toHaveTextContent(/Marie Green.*BOS.*9 AST/);
  expect(text).not.toHaveTextContent(/TOV|21 AST/);
});

it.each([true, false])(
  "uses the recorded final and only its qualifying credits by default on both record protocols (qualified %s)",
  (filtered) => {
    const request = { ...team.request, steps: filtered ? steps : [] },
      s = { ...study, steps: request.steps },
      result = { ...team, request };
    const { fields } = studyFields(s);
    for (const c of [
      logColumns(result, games, logMetric(result)),
      logColumns(undefined, games, fields[0], fields, undefined, false, s),
    ]) {
      const grid = gameLogGrid(request, games, c);
      expect(grid.columns.filter((k) => k.featured).map((k) => k.name)).toEqual(
        ["Result"],
      );
      expect(grid.columns.slice(3).map((k) => k.name)).toEqual(
        filtered ? ["Opp 3PM"] : [],
      );
      expect(grid.rows[0]).toHaveLength(grid.columns.length);
      expect(c.keys).toContain("pts");
    }
    const ui = render(
      <GameLog
        games={games}
        result={result}
        metric={logMetric(result)}
        hide={() => {}}
      />,
    );
    const h = ui.container.querySelector("thead")!;
    expect(h).not.toHaveTextContent(/PTS|REB|AST/);
    if (filtered) expect(h).toHaveTextContent("Opp 3PM");
    fireEvent.click(screen.getByRole("button", { name: "More stats" }));
    expect(h).toHaveTextContent(/PTS/);
    fireEvent.click(screen.getByRole("button", { name: "PTS" }));
    fireEvent.click(screen.getByRole("button", { name: "Fewer stats" }));
    expect(h).toHaveTextContent(/PTS/);
    fireEvent.click(screen.getByRole("button", { name: "Date" }));
    expect(h).not.toHaveTextContent(/PTS/);
    const chosen = logColumns(result, games, logMetric(result), ["ast"]);
    expect(
      gameLogGrid(request, games, chosen).columns.map((c) => c.name),
    ).toContain("AST");
  },
);
