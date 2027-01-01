import { logColumns } from "./logColumns";
import { games } from "../../test/singleFixture";
import { render } from "@testing-library/react";
import { it, expect } from "vitest";
import { solo } from "../../test/answerSamples";
import type { StudyDimension, PeriodScope, StudyResult } from "../../api/study";

import { answerFor } from "./answer";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
import AnswerChart from "./AnswerChart";
import { studyTarget } from "./studyGames";
import { inGroup } from "./appearance";

function fixture(
  period: PeriodScope,
  by: StudyDimension[],
  groups: string[][],
  other = true,
) {
  const { study: r, s } = solo(true, false);
  s.by = by;
  s.period = period;
  if (other) {
    s.measures = ["avg_pts", "avg_ast"];
    r.columns.avg_ast = {
      ...r.columns.avg_pts,
      label: "Unusable",
      unit: "AST/Q",
    };
  }
  r.stages[0].keys = by;
  r.stages[0].groups = r.group_count = groups.length;
  r.cutoff = "2026-02-04";
  r.page_size = 25;
  const base = r.rows[0];
  r.rows = groups.map((group, i) => {
    const keys = Object.fromEntries(
      by.filter((k) => k !== "player").map((key, j) => [key, group[j]]),
    );
    return {
      ...structuredClone(base),
      keys: { player: 9, ...keys },
      labels: { player: "North Park", ...keys },
      values: {
        ...base.values,
        games: 8 - i,
        avg_pts: 3 + i * 0.5,
        ...(other ? { avg_ast: 1 + i * 0.1 } : {}),
      },
    };
  });
  return { r, s };
}
function run(r: StudyResult, style = "Classic") {
  const a = answerFor(r);
  const card = render(
    <StudyHeadline result={r} style={style} wording="Study" />,
  ).container;
  const chart = render(<AnswerChart answer={a} />).container;
  const image = evidence(r, undefined, undefined, undefined, a);
  return { a, card, chart, image };
}
it.each(["Classic", "Comparison", "Minimal", "Context"])(
  "keeps a quarter's two requested averages and actual appearances in %s",
  (style) => {
    for (const dims of [
      ["period", "player"],
      ["player", "period"],
    ] as StudyDimension[][]) {
      const { r } = fixture("quarters", dims, [["Q4"], ["Q1"], ["Q3"], ["Q2"]]);
      const { a, card, chart, image } = run(r, style);
      expect(a.layout).toBe("field");
      expect(a.field?.points.map((p) => [p.label, p.x.drill])).toEqual([
        ["Q1", 1],
        ["Q2", 3],
        ["Q3", 2],
        ["Q4", 0],
      ]);
      for (const e of [card, copyCard(card)]) {
        expect(e).toHaveTextContent(/North Park/);
        expect(e).toHaveTextContent(/quarter/i);
        expect(e).toHaveTextContent(
          /PTS.*AST.*Q1.*7.*3\.5.*1\.1.*Q4.*8.*3\.0.*1\.0/,
        );
        expect(e).not.toHaveTextContent(
          /26 games|groups|Unusable|leader|per game|PPG|APG/i,
        );
      }
      expect(chart).toHaveTextContent(/Q1.*7 games.*3\.5.*Q4.*8 games.*3\.0/);
      expect(image.grid.columns.map((c) => c.name)).toEqual([
        "Quarter",
        "GP",
        "PTS / Q",
        "AST / Q",
        "First / last",
      ]);
      expect(image.grid.rows[0].slice(0, 4)).toEqual(["Q4", "8", "3.0", "1.0"]);
      expect(studyTarget(a, a.field!.points[0].x, "Q1")?.drill).toBe(1);
    }
  },
);
it("separates the period outcome, final outcome and unreported period", () => {
  const { r } = fixture(
    "H1",
    ["period_result", "player", "outcome"],
    [
      ["L", "W"],
      ["L", "L"],
      ["T", "W"],
      ["W", "L"],
    ],
    false,
  );
  const { a, card, chart, image } = run(r);
  expect(a.layout).toBe("field");
  for (const e of [card, copyCard(card), chart]) {
    expect(e).toHaveTextContent(/H1 L.*Final W/);
    expect(e).toHaveTextContent(/H1 T.*Final W/);
    expect(e).not.toHaveTextContent(
      /period_result|PPG|groups|sample of results/i,
    );
  }
  expect(image.grid.rows[0][0]).toMatch(/H1 L.*Final W/);
  expect(studyTarget(a, a.rows[0], "Pair")?.fields).toContain("period_result");
  const halves = fixture("halves", ["player", "period"], [["H2"]], false);
  const h = run(halves.r);
  expect(h.card).toHaveTextContent(/H2.*3\.0/);
  expect(h.card).not.toHaveTextContent(/H1.*0\.0/);
  expect(h.image.grid.columns[0].name).toEqual("Half");
});
it("does not treat a tied quarter as an overtime tie or a full-game loss", () => {
  const { r } = fixture(
    "Q2",
    ["player", "period_result"],
    [["L"], ["T"], ["W"]],
    false,
  );
  const { a, card } = run(r);
  expect(a.layout).toBe("field");
  expect(card).toHaveTextContent(/Q2 tied.*3\.5/i);
  expect(card).not.toHaveTextContent(/full-game|win rate|higher/i);
  const game = {
    ...games[0],
    game_id: "1",
    player_id: 9,
    wl: "L" as const,
    stats: { ...games[0].stats, period: "Q2", period_result: "T" },
  };
  const log = (list: (typeof game)[]) =>
    logColumns(
      undefined,
      list,
      "pts",
      ["pts", "period_result"],
      undefined,
      false,
      { period: "quarters" },
    );
  expect(log([game]).period).toBe("Q2");
  expect(log([game]).field("period_result").title).toBe("Q2");
  expect(
    log([game, { ...game, stats: { ...game.stats, period: "Q4" } }]).period,
  ).not.toBe("Q2");
  expect(inGroup(game, "Q2", r.rows[1].keys)).toBe(true);
  expect(inGroup(game, "Q2", r.rows[0].keys)).toBe(false);
  expect(
    inGroup(
      { ...game, stats: { ...games[0].stats, period: "Q2" } },
      "Q2",
      r.rows[1].keys,
    ),
  ).toBe(false);
});
it("does not reuse a group across clocks, duplicate rows, incomplete membership or different identities", () => {
  for (const reason of [
    "wrong",
    "duplicate",
    "key",
    "subject",
    "missing",
    "incomplete",
  ]) {
    const { r } = fixture("quarters", ["player", "period"], [["Q1"], ["Q3"]]);
    if (reason === "wrong") r.rows[1].keys.period = "H1";
    if (reason === "duplicate") r.rows[1].keys.period = "Q1";
    if (reason === "key") delete r.rows[1].keys.period;
    if (reason === "subject") r.rows[1].keys.player = 101;
    if (reason === "missing") r.rows[1].missing = ["avg_pts"];
    if (reason === "incomplete") r.rows[1].evidence.membership_complete = false;
    expect(answerFor(r).field, reason).toBeUndefined();
  }
});
it.each(["Classic", "Comparison", "Minimal", "Context"])(
  "keeps the period outcome apart from the final score when grouping quarters in %s",
  (style) => {
    const { r } = fixture(
      "quarters",
      ["player", "period_result", "period"],
      [
        ["L", "Q2"],
        ["T", "Q1"],
        ["W", "Q1"],
        ["L", "Q1"],
        ["W", "Q2"],
      ],
    );
    const { a, card, chart, image } = run(r, style);
    expect(a.layout).toBe("field");
    for (const el of [card, copyCard(card)]) {
      expect(el).toHaveTextContent(/North Park/);
      expect(el).toHaveTextContent(/quarter/i);
      expect(el).toHaveTextContent(
        /PTS.*AST.*Q1.*won.*4\.0.*1\.2.*Q1.*tied.*3\.5.*1\.1/,
      );
      expect(el).not.toHaveTextContent(
        /30 games|groups|leader|per game|PPG|APG/i,
      );
    }
    expect(chart).toHaveTextContent(/Q2.*lost/i);
    expect(image.grid.rows[0][0]).toMatch(/Q2.*lost/);
    r.rows[0].keys.period = "OT3";
    expect(answerFor(r).field).toBeUndefined();
  },
);
it("aligns multiple halves by venue without totaling games over periods", () => {
  const { r } = fixture(
    "halves",
    ["period", "venue", "player"],
    [
      ["H2", "away"],
      ["H1", "home"],
      ["H1", "away"],
    ],
    false,
  );
  const { card } = run(r);
  expect(card).toHaveTextContent(
    /H1.*Home.*3\.5.*H1.*Road.*4\.0.*H2.*Road.*3\.0/,
  );
  expect(card).not.toHaveTextContent(/21 games|groups|per game/i);
});
