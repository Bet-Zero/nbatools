import { games } from "../../test/singleFixture";
import { evidence } from "./evidence";
import { logColumns } from "./logColumns";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { solo } from "../../test/answerSamples";
import type { ColumnId, GameResult, Step } from "../../api/search";
import type { StudyResult } from "../../api/study";
import catalog from "../../api/statLines.json";
import { answerFor } from "./answer";
import { BoardHeadline } from "./BoardHeadline";
import { requestedColumns } from "./boardColumns";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { studyLog } from "./studyGames";
import { planStudy } from "./presentation";

function direct(steps: Step[] = []) {
  const { game, study, s } = solo(false, false);
  game.request.steps = s.steps = steps;
  return { game, study, s, x: game.rows[0], y: study.rows[0] };
}
function output(game: GameResult, study: StudyResult, style = "Classic") {
  const result = [
    <BoardHeadline
      result={game}
      total={1}
      style={style}
      columns={requestedColumns(game)}
      heading="Stats"
    />,
    <StudyHeadline result={study} wording="Other" style={style} />,
  ].flatMap((ui) => {
    const c = render(ui).container;
    return [c, copyCard(c)];
  });
  expect(answerFor(study).layout).toBe("single");
  expect(answerFor(game).layout).toBe("single");
  return result;
}
function asCount(steps: Step[]) {
  const { game, study, x, s } = direct(steps);
  game.request.calculation = "count";
  game.unit = "games";
  x.value = x.answer_value = 8;
  s.measures = ["games"];
  delete study.columns.avg_pts;
  delete study.rows[0].values.avg_pts;
  return { game, study };
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps a filtered game count and the supporting games on %s",
  (style) => {
    const { game, study } = asCount([
      { stat: "reb", min_value: 12 },
      { venue: "away" },
    ]);
    for (const c of output(game, study, style)) {
      expect(c).toHaveTextContent(/8 (?:road )?games/i);
      expect(c).toHaveTextContent(/12\+ REB/i);
      expect(c).toHaveTextContent(/road/i);
      expect(c).toHaveTextContent(/2025–26 regular season/i);
      expect(c).not.toHaveTextContent(/Players · 1|2025-12|8\.0/);
      if (style === "Classic")
        expect(c).toHaveTextContent(
          /had at least 12 rebounds in 8 road games/i,
        );
    }
    const plan = planStudy(study);
    expect(studyLog(study, plan.story, plan.answer)?.fields[0]).toBe("reb");
  },
);
it("expresses margin as a result and retains both outcome and inequality", () => {
  const { game, study } = asCount([
    { wl: "L" },
    { stat: "abs_margin", min_value: 10, strict_min: true },
  ]);
  for (const c of output(game, study)) {
    expect(c).not.toHaveTextContent(/absolute margin/i);
    expect(c).toHaveTextContent(/played in 8 losses by more than 10 points/i);
  }
  asTeam(game, study);
  for (const c of output(game, study)) {
    expect(c).toHaveTextContent(
      /The East Lions lost 8 games by more than 10 points/i,
    );
  }
});
function asTeam(game: GameResult, study: StudyResult) {
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  for (const q of [s, game.request])
    Object.assign(q, {
      subject: "team",
      player_ids: undefined,
      team_ids: [981],
    });
  s.by = ["team"];
  game.request.group_by = "team";
  Object.assign(study.rows[0], {
    keys: { team: 981 },
    labels: { team: "East Lions" },
  });
  Object.assign(game.rows[0], {
    team_id: 981,
    team_name: "East Lions",
    group: { team: 981 },
    player_id: null,
    player_name: null,
  });
}
it("puts a team-minute source note beside the claim only if the clock could affect it", () => {
  const { game, study } = asCount([{ stat: "fg3m", min_value: 15 }]);
  asTeam(game, study);
  const clock =
    "Team minutes use reported box totals where a verified clock is unavailable.";
  const clockMessage =
    "Team minutes use reported totals where exact clocks are unavailable.";
  const disputed =
    "Unreconciled NBA game clocks and disputed appearances remain unknown.";
  game.note_info = study.note_info = [{ code: "reported_team_clock" }, null];
  game.notes = study.notes = [clock, disputed];
  for (const c of output(game, study)) {
    expect(c).toHaveTextContent(disputed);
    expect(c).not.toHaveTextContent(clock);
    expect(c).not.toHaveTextContent(clockMessage);
  }
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  expect(answerFor(game).notes).toContain(clock);
  expect(answerFor(study).notes).toContain(clock);
  game.request.steps = s.steps = [{ stat: "minutes", min_value: 246 }];
  for (const c of output(game, study))
    expect(c).toHaveTextContent(clockMessage);
  s.steps = game.request.steps = [];
  s.having = [{ column: "total_minutes", op: "ge", value: 1000 }];
  expect(answerFor(study).notices).toContain(clock);
  s.having = [];
  s.rank = { order: "desc", column: "avg_minutes" };
  expect(answerFor(study).notices).toContain(clock);
  game.request.metric = "minutes";
  game.request.calculation = "total";
  expect(answerFor(game).notices).toContain(clock);
});
function wl(rate = false) {
  const a = direct([{ venue: "away" }]);
  const { game, study, s, x, y } = a;
  Object.assign(game.request, {
    metric: rate ? "win_pct" : "pts",
    calculation: rate ? "rate" : "record",
  });
  game.unit = rate ? "Win %" : "W–L";
  x.value = x.answer_value = 3 / 8;
  Object.assign(x.sample, { wins: 3, losses: 5, numerator: 3, denominator: 8 });
  delete study.columns.avg_pts;
  delete y.values.avg_pts;
  s.measures = rate ? ["win_pct"] : ["wins", "losses"];
  for (const k of s.measures)
    study.columns[k] = {
      label: k,
      unit: catalog[k as ColumnId].unit,
      dimension: k,
      precision: 2,
    };
  if (rate) {
    y.values.win_pct = 3 / 8;
    y.rate_inputs.win_pct = [3, 8];
  } else Object.assign(y.values, { wins: 3, losses: 5 });
  return a;
}
it.each(["Classic", "Comparison", "Minimal", "Context"])(
  "uses the same record and counted win frequency on %s",
  (style) => {
    for (const rate of [true, false]) {
      const { game, study } = wl(rate);
      game.rows[0].team_abbrs = ["IND"];
      study.rows[0].context = { team_id: 1610612754, team_abbr: "IND" };
      for (const c of output(game, study, style)) {
        expect(c).toHaveTextContent(rate ? /37\.5%/ : "3–5");
        expect(c).toHaveTextContent(
          rate ? /3 of 8 road games/ : /8 road games/i,
        );
        if (style === "Classic")
          expect(c).toHaveTextContent(
            rate ? /team won 3 of 8/ : /team went 3–5/,
          );
      }
    }
  },
);
it("names both outcome columns and the subject in a standalone graphic", () => {
  const { study } = wl();
  const { grid } = evidence(study, undefined, planStudy(study));
  expect(grid.columns.map((c) => c.name)).toEqual([
    "Player",
    "GP",
    "Wins",
    "Losses",
    "First game",
    "Last game",
  ]);
  expect(grid.columns.filter((c) => c.featured).map((c) => c.name)).toEqual([
    "Wins",
    "Losses",
  ]);
  expect(grid.rows[0]).toEqual([
    "North Park",
    "8",
    "3",
    "5",
    "Dec 4, 2025",
    "Jan 19, 2026",
  ]);
});
it("highlights the result in record and win-rate logs, preserving a plotted statistic", () => {
  for (const rate of [true, false]) {
    const { game, s } = wl(rate);
    for (const source of [game, undefined]) {
      const grid = logColumns(
        source,
        [],
        "pts",
        undefined,
        undefined,
        false,
        s,
      );
      expect(grid.field("Result").featured).toBe(true);
      expect(grid.field("pts").featured).toBe(false);
      expect(
        logColumns(source, [], "pts", undefined, undefined, true, s).field(
          "pts",
        ).featured,
      ).toBe(true);
    }
  }
});
it("declines a record or a frequency with different denominators or unverified participants", () => {
  const { study, y } = wl();
  y.values.losses = 4;
  expect(answerFor(study).single).toBeUndefined();
  const { study: r, y: row } = wl(true);
  row.rate_inputs.win_pct = [6, 16];
  expect(answerFor(r).single).toBeUndefined();
  const { study: t } = asCount([]);
  t.rows[0].evidence.membership_complete = false;
  expect(answerFor(t).single).toBeUndefined();
});
it("distinguishes dates requested from dates observed", () => {
  const { game, study, s } = direct([{ venue: "home" }]);
  for (const q of [game.request, s])
    Object.assign(q, { start_date: "2025-12-01", end_date: "2026-01-22" });
  for (const c of output(game, study)) {
    expect(c).toHaveTextContent(
      /North Park averaged 7\.3 points in 8 home games/i,
    );
    expect(c).toHaveTextContent(/Dec 1, 2025.*Jan 22, 2026/);
    expect(c).not.toHaveTextContent(/2025-12/);
  }
});
it("keeps a moving filter after the window", () => {
  const { game, study } = direct([{ last: 10 }, { wl: "W" }]);
  for (const c of output(game, study)) {
    expect(c).toHaveTextContent(/(?:10-game window|last 10 games)/i);
    expect(c).toHaveTextContent("8 wins");
    expect(c).not.toHaveTextContent(/last 10 wins/);
  }
});
it("features a dense line in one thought and retains every requested amount", () => {
  const { game, study, s, x, y } = direct([{ wl: "W" }]);
  const keys: ColumnId[] = [
    "avg_pts",
    "avg_reb",
    "avg_ast",
    "avg_stl",
    "avg_blk",
    "avg_tov",
    "fg_pct",
    "fg3_pct",
    "ft_pct",
  ];
  game.request.analysis = {
    version: "1",
    measures: keys,
    minimums: [],
    having: [],
    within: [],
  };
  s.measures = keys;
  const values = {
    avg_pts: 7.25,
    avg_ast: 4,
    avg_reb: 1.875,
    avg_stl: 1,
    avg_blk: 2,
    avg_tov: 1,
    fg_pct: 0.5,
    fg3_pct: 0,
    ft_pct: 1,
  };
  x.values = values;
  Object.assign(y.values, values);
  Object.assign(x, {
    line: {
      pts: 7.25,
      ast: 4,
      reb: 1.875,
      stl: 1,
      blk: 2,
      tov: 1,
      fg_pct: 0.5,
      fg3_pct: 0,
      ft_pct: 1,
    },
  });
  x.rate_inputs = y.rate_inputs = {
    fg_pct: [25, 50],
    fg3_pct: [0, 8],
    ft_pct: [8, 8],
  };
  for (const k of keys)
    study.columns[k] = {
      ...study.columns.avg_pts,
      unit: catalog[k].unit,
      label: k,
    };
  for (const r of [study, game])
    expect(answerFor(r).measures.map((x) => x.key)).toEqual(keys);
  for (const c of output(game, study)) {
    expect(c).toHaveTextContent(
      /averaged 7\.3 points, 1\.9 rebounds, and 4\.0 assists in 8 wins/,
    );
    expect(c).not.toHaveTextContent(/100\.0%/);
    expect(c).toHaveTextContent("3 of 9 stats featured");
  }
  for (const c of output(game, study, "Minimal"))
    expect(c.querySelectorAll(".singleStats > b")).toHaveLength(2);
});

it("lets the game itself establish a role, even when all qualifying appearances were requested off the bench", () => {
  const { game, s } = direct([
    { field: "role", value: "bench" },
    { venue: "home" },
  ]);
  const bench = { ...games[0], stats: { ...games[0].stats, role: "bench" } };
  const unverified = { ...games[1], stats: { ...games[1].stats, role: null } };
  const third = { ...games[2], stats: { ...games[2].stats, role: "starter" } };
  for (const source of [game, undefined]) {
    const grid = logColumns(
      source,
      [bench, unverified],
      "pts",
      undefined,
      undefined,
      false,
      s,
    );
    expect(grid.keys.slice(0, 2)).toEqual(["pts", "role"]);
    expect(grid.field("role").label).toBe("Role");
    expect(grid.cell(bench, "role")).toBe("Bench");
    expect(grid.cell(unverified, "role")).toBe("—");
    expect(grid.cell(third, "role")).toBe("Starter");
    expect(grid.field("pts").featured).toBe(true);
    expect(
      logColumns(source, [bench], "pts", undefined, undefined, true, s).keys,
    ).not.toContain("role");
  }
  expect(logColumns(direct().game, [bench], "pts").keys).not.toContain("role");
});

it.each([false, true])(
  "states a verified total behind a requested per-game figure (total first %s)",
  (totalFirst) => {
    const { game, study, x, y, s } = direct([{ venue: "away" }, { last: 8 }]);
    const keys: ColumnId[] = ["total_ast", "avg_ast"];
    if (!totalFirst) keys.reverse();
    game.request.metric = "ast";
    game.request.analysis = {
      version: "1",
      measures: keys,
      minimums: [],
      having: [],
      within: [],
    };
    s.measures = keys;
    Object.assign(x, {
      value: 49 / 8,
      answer_value: 49 / 8,
      line: { ast: 49 / 8 },
    });
    Object.assign(x.sample, { total: 49, totals: { ast: 49 } });
    x.values = { total_ast: 49, avg_ast: 49 / 8 };
    Object.assign(y.values, x.values);
    for (const k of keys)
      study.columns[k] = {
        ...study.columns.avg_pts,
        unit: catalog[k].unit,
        label: k,
      };
    for (const c of output(game, study)) {
      expect(c).toHaveTextContent(/6\.1\s*APG/);
      expect(c).toHaveTextContent(/49\s*Total AST/);
      expect(c).toHaveTextContent(/had 49 assists in his last 8 road games/);
    }
    game.request.steps = s.steps = [{ last: 8 }];
    Object.assign(x.sample, { wins: 5, losses: 3 });
    for (const c of output(game, study))
      expect(c).toHaveTextContent(/had 49 assists in his last 8 games/);
    x.values.total_ast = y.values.total_ast = 50;
    for (const c of output(game, study))
      expect(c).not.toHaveTextContent(/had 50 assists/);
  },
);

function attemptRate(n: number, d: number) {
  const { game, study, x, y, s } = direct([{ venue: "away" }]);
  const value = d ? n / d : null;
  game.request.metric = "fta_rate";
  game.request.calculation = "rate";
  game.unit = "FTA / FGA";
  x.value = x.answer_value = value;
  Object.assign(x.sample, { numerator: n, denominator: d });
  s.measures = ["fta_rate"];
  delete y.values.avg_pts;
  study.columns.fta_rate = {
    ...study.columns.avg_pts,
    unit: "fraction",
    label: "FTA / FGA",
  };
  delete study.columns.avg_pts;
  y.values.fta_rate = value;
  y.rate_inputs.fta_rate = [n, d];
  return { game, study, x, y, s };
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "binds free throw and field goal attempts on %s, including over 100% and zero attempts",
  (style) => {
    for (const [n, d, label] of [
      [30, 104, "28.8%"],
      [14, 3, "466.7%"],
      [0, 12, "0.0%"],
      [21, 0, "Undefined"],
    ] as const) {
      const { game, study } = attemptRate(n, d);
      for (const view of output(game, study, style)) {
        expect(view).toHaveTextContent(label);
        expect(view).toHaveTextContent(n + " FTA");
        expect(view).toHaveTextContent(d + " FGA");
        expect(view).toHaveTextContent("8 road games");
        expect(view).not.toHaveTextContent(
          d
            ? /no verified|no attempts|shot |undefined/i
            : /no verified|no attempts|shot |0\.0%/i,
        );
        if (style === "Classic")
          expect(view).toHaveTextContent(
            d ? /free throw attempt rate/i : /no field goal attempts/i,
          );
      }
    }
  },
);
it("does not associate a rate with another measure's inputs or missing evidence", () => {
  const { study, y } = attemptRate(20, 50);
  y.rate_inputs.fta_rate = [20, 53];
  expect(answerFor(study).single).toBeUndefined();
  y.rate_inputs.fta_rate = [20, 0];
  y.values.fta_rate = null;
  y.missing = ["fta_rate"];
  expect(answerFor(study).single).toBeUndefined();
});
it("keeps the group rate test separate from per-game filters on a direct answer", () => {
  const { game, study, x, s } = attemptRate(30, 104);
  const cut = { column: "fta_rate", op: "gt", value: 0.251234 } as const;
  s.having = [cut];
  game.request.analysis = {
    version: "1",
    measures: ["fta_rate"],
    minimums: [],
    having: [cut],
    within: [],
  };
  x.values = { fta_rate: 30 / 104 };
  x.rate_inputs = { fta_rate: [30, 104] };
  for (const el of output(game, study)) {
    expect(el).toHaveTextContent("28.8%");
    expect(el).toHaveTextContent("Across the sample · FTA / FGA > 25.1234%");
    expect(el).not.toHaveTextContent(/0\.251234|fraction|averaged/);
  }
  s.having = [{ ...cut, column: "absent" }];
  expect(answerFor(study).single).toBeUndefined();
});

it("pairs the two rates with their respective attempts without repeating the sample or confusing FTA and free throws made", () => {
  const { game, study, s, x, y } = attemptRate(30, 104);
  const keys: ColumnId[] = ["fta_rate", "ft_pct"];
  s.measures = keys;
  game.request.analysis = {
    version: "1",
    measures: keys,
    minimums: [],
    having: [],
    within: [],
  };
  x.values = { fta_rate: 30 / 104, ft_pct: 27 / 30 };
  x.rate_inputs = { fta_rate: [30, 104], ft_pct: [27, 30] };
  y.values.ft_pct = 27 / 30;
  y.rate_inputs.ft_pct = [27, 30];
  study.columns.ft_pct = { ...study.columns.fta_rate, label: "FT%" };
  for (const v of output(game, study)) {
    expect(v).toHaveTextContent("30 FTA / 104 FGA");
    expect(v).toHaveTextContent("27 FTM / 30 FTA");
    expect(v).toHaveTextContent(
      /free throw attempt rate of 28.8% and shot 90.0% from the line in 8 road games/i,
    );
  }
});
it("connects a total and an average with different units without making them both per game", () => {
  const { game, study, x, s, y } = direct([{ wl: "W" }]);
  const keys: ColumnId[] = ["avg_ast", "total_pts"];
  game.request.analysis = {
    version: "1",
    measures: keys,
    minimums: [],
    having: [],
    within: [],
  };
  s.measures = keys;
  x.values = { avg_ast: 31 / 8, total_pts: 58 };
  Object.assign(y.values, x.values);
  for (const k of keys)
    study.columns[k] = {
      ...study.columns.avg_pts,
      unit: catalog[k].unit,
      label: k,
    };
  for (const v of output(game, study))
    expect(v).toHaveTextContent(
      "averaged 3.9 assists and scored 58 points in 8 wins",
    );
});

it("uses a verified zero denominator on the table graphic without erasing the free throws", () => {
  const { study, y } = attemptRate(21, 0);
  const table = () =>
    evidence(study, undefined, planStudy(study)).grid.rows[0].join(" ");
  expect(table()).toContain("21 FTA · No FGA");
  expect(table()).not.toMatch(/Undefined|21\/0/);
  y.missing = ["fta_rate"];
  expect(table()).toContain("Missing");
  expect(table()).not.toContain("No FGA");
});

it("coordinates count conditions and names a confirmed zero in either format", () => {
  const { game, study } = asCount([
    { stat: "ast", min_value: 10 },
    { stat: "tov", max_value: 0 },
  ]);
  for (const c of output(game, study)) {
    expect(c).toHaveTextContent(
      /had at least 10 assists and no turnovers in 8 games/i,
    );
    expect(c).not.toHaveTextContent(/≤0|at most 0/i);
  }
});
it.each([
  [
    { stat: "fg3m", min_value: 15, owner: "opponent" },
    "when opponents made at least 15 threes",
  ],
  [
    { stat: "fg3_pct", min_value: 0.45, owner: "opponent" },
    "when opponents shot at least 45% from three",
  ],
  [
    { stat: "ftm", max_value: 0, owner: "team" },
    "when his team made no free throws",
  ],
  [
    { stat: "pts", min_value: 115, strict_min: true, owner: "team" },
    "when his team scored more than 115 points",
  ],
] as const)("names the side that qualified the game (%o)", (step, words) => {
  const { game, study } = direct([step]);
  for (const c of output(game, study)) expect(c).toHaveTextContent(words);
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "distinguishes absolute and signed period and game score filters on %s",
  (style) => {
    for (const [stat, tag, fact] of [
      [
        "abs_margin",
        "Q4 margin ≤ 5 points",
        "with a fourth-quarter margin of at most 5 points",
      ],
      [
        "margin",
        "Q4 differential ≤ −5",
        "when his team lost the fourth quarter by at least 5 points",
      ],
      ["final_margin", "Final differential ≤ −5", "by at least 5 points"],
      ["final_abs_margin", "Final margin ≤ 5 points", "by at most 5 points"],
    ] as const) {
      const absolute = stat.includes("abs");
      for (const count of [true, false]) {
        const steps: Step[] = [
          { wl: "L" },
          { stat, max_value: absolute ? 5 : -5 },
        ];
        const { game, study } = count ? asCount(steps) : direct(steps);
        const s = study.request.stages[0];
        if (s.kind !== "games") throw Error();
        s.period = game.request.period = "Q4";
        if (!count) {
          game.unit = "PTS / Q4";
          study.columns.avg_pts.unit = "PTS/Q";
        }
        for (const c of output(game, study, style)) {
          expect(c).toHaveTextContent(/full-game losses/i);
          expect(c).toHaveTextContent(tag);
          if (style === "Classic") {
            expect(c).toHaveTextContent("in 8 full-game losses " + fact);
            expect(c).not.toHaveTextContent(/North Park had a/i);
          }
        }
      }
    }
  },
);
it("retains full-game results and the signed period perspective inside a nested condition", () => {
  const { game, study, s } = direct([
    {
      op: "or",
      conditions: [
        { wl: "W" },
        { stat: "margin", owner: "opponent", min_value: 5 },
      ],
    },
  ]);
  s.period = game.request.period = "Q4";
  game.unit = "PTS / Q4";
  study.columns.avg_pts.unit = "PTS/Q";
  for (const c of output(game, study)) {
    expect(c).toHaveTextContent(
      /Full-game wins OR Opponent Q4 differential ≥ \+5/i,
    );
  }
});

it.each([
  [
    "margin",
    "W",
    { min_value: 4, strict_min: true },
    "when his team won the first half by more than 4 points",
  ],
  ["final_margin", "W", { max_value: 7 }, "full-game wins by at most 7 points"],
  [
    "final_margin",
    "L",
    { min_value: -7, strict_min: true },
    "full-game losses by less than 7 points",
  ],
  [
    "margin",
    "W",
    { max_value: 0 },
    "with a first-half differential of at most 0 points",
  ],
  [
    "margin",
    "L",
    { owner: "opponent", max_value: -6 },
    "when his team won the first half by at least 6 points",
  ],
] as const)(
  "never reverses a %s constraint in %s games %j",
  (stat, wl, values, phrase) => {
    const { game, study, s } = direct([{ wl }, { stat, ...values }]);
    s.period = game.request.period = "H1";
    game.unit = "PTS / H1";
    study.columns.avg_pts.unit = "PTS/H1";
    for (const c of output(game, study)) expect(c).toHaveTextContent(phrase);
  },
);

it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "keeps all selected clubs in the scope of margin counts once on %s",
  (style) => {
    for (const ids of [[1610612754], [1610612754, 1610612738]]) {
      const { game, study } = asCount([
        { wl: "W" },
        { stat: "abs_margin", max_value: 9 },
      ]);
      const s = study.request.stages[0];
      if (s.kind !== "games") throw Error();
      game.request.team_ids = s.team_ids = ids;
      game.identities = {
        players: [],
        teams: [
          { id: 1610612754, name: "Indiana Pacers", abbr: "IND" },
          { id: 1610612738, name: "Boston Celtics", abbr: "BOS" },
        ],
      };
      game.rows[0].team_abbrs = ids.length === 1 ? ["IND"] : ["IND", "BOS"];
      for (const c of output(game, study, style)) {
        expect(c).toHaveTextContent(
          ids.length === 1
            ? /for (the Indiana Pacers|IND)/
            : /for (the Indiana Pacers and the Boston Celtics|IND and BOS)/,
        );
        expect(c).not.toHaveTextContent(
          /for the IND\b|Celtics.*for IND and BOS/,
        );
        expect(c).toHaveTextContent(/at most 9 points/);
      }
    }
  },
);
it.each(["conference", "division"] as const)(
  "specifies which side belongs to the %s",
  (field) => {
    const conference = field === "conference";
    for (const side of ["opponent", "team"] as const) {
      const { game, study } = direct([
        { side, field, value: conference ? "East" : "Central" },
      ]);
      const location = conference ? "Eastern Conference" : "Central Division";
      for (const c of output(game, study)) {
        expect(c).toHaveTextContent(
          (side === "opponent" ? "Against " : "For ") + location,
        );
        if (side === "opponent")
          expect(c).toHaveTextContent("against the " + location);
      }
    }
  },
);
it("does not assume one club on a record or win rate without aggregate team evidence", () => {
  for (const rate of [true, false]) {
    const { game, study } = wl(rate);
    for (const c of output(game, study)) {
      expect(c).toHaveTextContent(
        rate
          ? /North Park won 3 of 8 road games/
          : /North Park went 3–5 in 8 road games/,
      );
      expect(c).not.toHaveTextContent(/team(s)? won|team(s)? went/);
    }
    game.rows[0].team_abbrs = ["CLE", "IND"];
    const [card] = output(game, study);
    expect(card).toHaveTextContent(/CLE and IND/);
  }
});

it("uses the visible rate condition once and carries the group requirement into the standalone table", () => {
  const { game, study, s, x } = attemptRate(30, 104);
  game.request.steps = s.steps = [{ stat: "fta_rate", min_value: 0.2 }];
  const having = [{ column: "fta_rate", op: "gt", value: 0.25 } as const];
  game.request.analysis = {
    version: "1",
    measures: ["fta_rate"],
    minimums: [],
    having,
    within: [],
  };
  x.values = { fta_rate: 30 / 104 };
  x.rate_inputs = { fta_rate: [30, 104] };
  s.having = having;
  for (const r of [game, study])
    expect(answerFor(r).single?.standalone).toMatch(
      /Game FTA\/FGA ≥ 20%.*Across the sample · FTA \/ FGA > 25%/,
    );
  for (const c of output(game, study)) {
    expect(c).toHaveTextContent("Game FTA/FGA ≥ 20%");
    expect(c).toHaveTextContent("8 qualifying games");
    expect(c.textContent?.match(/20%/g)).toHaveLength(1);
  }
});

it.each(["Finals", "Conference Finals", "First Round", "Second Round"])(
  "names the %s without a form label",
  (value) => {
    const { game, study, s } = direct([{ field: "round", value }]);
    game.request.season_type = s.season_type = "Playoffs";
    for (const el of output(game, study)) {
      expect(el).toHaveTextContent(
        value === "Finals" ? "NBA Finals" : new RegExp(value, "i"),
      );
      expect(el).not.toHaveTextContent(/Playoff round /i);
    }
  },
);
it("distinguishes exact conditions from inclusive thresholds even without the Classic sentence", () => {
  const { game, study } = asCount([
    { stat: "stl", min_value: 3 },
    { stat: "blk", min_value: 2, max_value: 2 },
  ]);
  for (const el of output(game, study, "Minimal")) {
    expect(el).toHaveTextContent(/3\+ STL.*exactly 2 BLK/i);
  }
});

it("counts an appearance once under overlapping alternatives on either route", () => {
  const { game, study, s, x, y } = direct([
    {
      op: "or",
      conditions: [
        { stat: "pts", min_value: 20 },
        { stat: "reb", min_value: 9 },
      ],
    },
  ]);
  game.request.calculation = "count";
  game.unit = "games";
  x.value = x.answer_value = 8;
  s.measures = ["games"];
  y.values.games = 8;
  study.columns.games = {
    label: "Games",
    unit: "games",
    precision: 0,
    dimension: "games",
  };
  for (const c of output(game, study)) {
    expect(c).toHaveTextContent(
      /8 games with at least 20 points or at least 9 rebounds/i,
    );
    expect(c).toHaveTextContent(/each game counts once/i);
  }
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "retains each alternative opponent in %s without suggesting both teams were faced in one game",
  (style) => {
    const { game, study, s } = direct([{ venue: "away" }]);
    s.opponent_ids = game.request.opponent_ids = [1610612748, 1610612764];
    game.identities = {
      players: [{ id: 9, name: "North Park" }],
      teams: [
        { id: 1610612748, name: "Miami Heat", abbr: "MIA" },
        { id: 1610612764, name: "Washington Wizards", abbr: "WAS" },
      ],
    };
    for (const el of output(game, study, style)) {
      expect(el).toHaveTextContent(/MIA or WAS/);
      expect(el).toHaveTextContent(/road/i);
      expect(el).not.toHaveTextContent(/16106127|Heat and|MIA and WAS/);
    }
    for (const r of [game, study]) {
      const a = answerFor(r);
      const table = evidence(
        r,
        undefined,
        "view" in r ? planStudy(r) : undefined,
        undefined,
        a,
      );
      expect(table.wording).toMatch(/MIA or WAS/);
    }
  },
);

it("uses the verified lookback size on the direct stage only, before narrowing the games", () => {
  const { game, study } = direct([{ last: 12 }, { wl: "W" }]);
  const meta = study.stages[0];
  for (const [entered, pattern] of [
    [12, /8 wins among his last 12 games/],
    [9, /8 wins among his 9 games/],
    [7, /up to 12 games/],
    [13, /up to 12 games/],
    [undefined, /up to 12 games/],
  ] as const) {
    game.selection_count = entered;
    Object.assign(meta, { selection_count: entered });
    const cells = output(game, study);
    for (const el of cells) {
      expect(el).toHaveTextContent(pattern);
      expect(el).not.toHaveTextContent(/last 12 wins/);
    }
  }
  Object.assign(meta, { name: "another", selection_count: 12 });
  expect(answerFor(study).single?.end ?? "").not.toContain("his last 12");
});
