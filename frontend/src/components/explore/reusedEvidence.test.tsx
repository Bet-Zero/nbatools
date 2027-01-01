import type { Game } from "../../api/search";
import { groupLabels } from "../../lib/search";
import { pageFor } from "./gameFinding";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { ranking } from "../../test/rankSamples";
import { solo } from "../../test/answerSamples";
import { answerFor } from "./answer";
import { performance } from "../../lib/performance";
import StudyHeadline from "./StudyHeadline";
import AnswerChart from "./AnswerChart";
import { evidence } from "./evidence";
import { copyCard } from "./snapshot";

it("recovers an older game-only mark from one verified season without rewriting the reply", () => {
  const [r] = ranking("game");
  Object.assign(r.request, {
    subject: "team",
    group_by: ["game"],
    calculation: "low",
    rank: "asc",
  });
  const [x] = r.rows;
  const game_id = x.game_ids[0];
  x.group = { game: game_id };
  x.player_name = null;
  x.player_id = null;
  x.performance = {
    season: "2025-26",
    game_id,
    game_date: x.sample.start_date!,
    team_abbr: "MIA",
    opponent_team_abbr: "ORL",
    team_id: 1610612748,
    opponent_team_id: 1610612753,
    wl: "L",
    index: 0,
    matches: 1,
    calculation: "low",
    metric: "pts",
    value: x.answer_value!,
  };
  Reflect.deleteProperty(x.performance, "season");
  const sample = answerFor(r).rows[0];
  expect(sample.art.season).toBe("2025-26");
  expect(sample.name).toMatch(/Miami Heat/);
  expect(x.performance).not.toHaveProperty("season");
  expect(
    performance(x, { ...r.request, end_season: "2026-27" }),
  ).toBeUndefined();
  x.performance.game_date =
    x.sample.start_date =
    x.sample.end_date =
      "2018-01-04";
  expect(performance(x, r.request)).toBeUndefined();
});

it("exports the verified date, opponent and final when the game heading changes", () => {
  const [r] = ranking("game");
  const [x] = r.rows;
  x.team_abbrs = ["MIL"];
  const games: Game[] = [
    {
      game_id: x.game_ids[0],
      player_id: x.player_id,
      game_date: x.sample.start_date!,
      team_id: 1610612749,
      team_abbr: "MIL",
      opponent_team_id: 1610612748,
      pts: x.answer_value ?? null,
      reb: 8,
      ast: 5,
      opponent_team_abbr: "MIA",
      venue: "away",
      wl: "W",
      stats: { team_pts: 108, opp_pts: 95 },
    },
  ];
  const captions: Record<string, string> = groupLabels;
  const title = captions.game;
  try {
    captions.game = "Performance";
    const answer = answerFor(r);
    const g = evidence(r, undefined, undefined, games).grid;
    expect(g).toEqual(evidence(r, undefined, undefined, games, answer).grid);
    expect(g.columns[1]).toMatchObject({
      paired: true,
      name: "Player · Performance",
    });
    expect(g.rows[0][1]).toMatch(/2025-12-03\s+@ MIA · W 108–95/);
    const altered = { ...games[0], team_abbr: "BOS" };
    for (const mismatched of [
      [altered],
      [games[0], altered],
      [{ ...games[0], game_date: "1999-10-10" }],
    ]) {
      expect(
        evidence(r, undefined, undefined, mismatched, answer).grid.rows[0][1],
      ).not.toMatch(/108–95/);
    }
    games[0].player_id = 88;
    expect(
      evidence(r, undefined, undefined, games).grid.rows[0][1],
    ).not.toMatch(/108–95/);
  } finally {
    captions.game = title;
  }
});
function monthlyRatio() {
  const { study: r, s } = solo(false, false);
  s.by = ["player", "month"];
  r.stages[0].keys = s.by;
  s.measures = ["total_ast", "total_tov"];
  s.compute = [{ id: "credit", op: "ratio", args: s.measures }];
  delete r.columns.avg_pts;
  const column = (unit: string, precision = 0) => ({
    unit,
    precision,
    dimension: unit,
    label: "legacy label",
  });
  r.columns.total_ast = column("AST");
  r.columns.total_tov = column("TOV");
  r.columns.credit = { ...column("AST/TOV", 4), denominator: "total_tov" };
  r.group_count = r.stages[0].groups = 2;
  r.rows = ["2025-12", "2026-01"].map((month, i) => {
    const row = structuredClone(r.rows[0]);
    row.keys.month = row.labels.month = month;
    row.drill_index = i;
    delete row.values.avg_pts;
    Object.assign(row.values, {
      total_ast: 23 + i,
      total_tov: 8,
      credit: (23 + i) / 8,
      first_date: month + "-02",
      last_date: month + "-24",
    });
    return row;
  });
  return r;
}
it("keeps a monthly ratio tied to the same two credits across card, copy, table and chart", () => {
  const r = monthlyRatio();
  const a = answerFor(r);
  expect(a.field?.chart).toBe(true);
  expect(a.gaps.size).toBe(0);
  expect(a.rows[0].values.credit.raw).toBe(2.875);
  const el = render(<StudyHeadline result={r} wording="" />).container;
  for (const card of [el, copyCard(el)]) {
    expect(card).toHaveTextContent(/Dec 2025.*2\.88.*23 AST · 8 TOV/);
    expect(card).not.toHaveTextContent(/leader|highest|legacy label|2\.875/i);
  }
  expect(render(<AnswerChart answer={a} />).container).toHaveTextContent(
    /Dec 2025.*2\.88/,
  );
  expect(evidence(r, undefined, undefined, undefined, a).grid.rows[0]).toEqual(
    expect.arrayContaining(["2.88", "23", "8"]),
  );
});
it("declines a ratio breakdown if a credit is disputed, inconsistent or undefined", () => {
  for (const bad of ["uncertain", "mismatch", "zero"]) {
    const r = monthlyRatio();
    const [x] = r.rows;
    if (bad === "uncertain") x.evidence.uncertain_measures = ["total_ast"];
    if (bad === "mismatch") x.values.total_ast = 13;
    if (bad === "zero") x.values.total_tov = 0;
    expect(answerFor(r).field).toBeUndefined();
  }
});

it("rechecks a second page or drill even if it shares the same request and snapshot", () => {
  const [r] = ranking("game");
  const a = answerFor(r);
  expect(pageFor(r, a)).toBe(a.gameSamples);
  expect(a.gameSamples?.singleGames).toBe(true);
  const drill = { ...r, drill: 1, rows: r.rows.slice(1) };
  const next = structuredClone(r);
  next.request = r.request;
  next.offset = 2;
  next.rows[1].evidence!.sample_complete = false;
  for (const page of [drill, next, { ...next, generation: "other" }]) {
    expect(pageFor(page, a)).not.toBe(a.gameSamples);
    expect(pageFor(page, a).singleGames).toBe(false);
  }
});
