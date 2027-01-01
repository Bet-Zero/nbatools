import { expect, it } from "vitest";
import { render } from "@testing-library/react";
import { pair } from "../../test/answerSamples";
import { answerFor } from "./answer";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
function quotient(share = false, single = false) {
  const { study: r } = pair();
  const q = r.request.stages[0];
  if (q.kind !== "games") throw Error();
  delete q.period;
  const [a, b] = share
    ? ["total_pts", "total_team_pts"]
    : ["total_stl", "total_pf"];
  q.measures = [a, b];
  q.compute = [{ id: "mystery", op: share ? "share" : "ratio", args: [a, b] }];
  if (single) {
    q.player_ids = [9];
    r.rows = r.rows.slice(-1);
    r.group_count = 1;
  }
  delete r.columns.avg_pts;
  function column(unit: string, precision = 0) {
    return { unit, precision, dimension: unit, label: "old title" };
  }
  r.columns[a] = column(share ? "PTS" : "STL");
  r.columns[b] = column(share ? "PTS" : "PF");
  r.columns.mystery = {
    ...column(share ? "fraction" : "STL/PF", share ? 2 : 4),
    denominator: b,
  };
  for (const x of r.rows) {
    const u = share
        ? x.keys.player === 9
          ? 65
          : 58
        : x.keys.player === 9
          ? 8
          : 7,
      d = share ? 250 : 15;
    delete x.values.avg_pts;
    Object.assign(x.values, { [a]: u, [b]: d, mystery: u / d });
  }
  return r;
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "reads the ratio from its operands and shares the same rounded text and raw gap · %s",
  (style) => {
    const r = quotient();
    const a = answerFor(r);
    expect(a.layout).toBe("subjects");
    expect(a.gaps.get("mystery")?.delta).toBeCloseTo(1 / 15, 10);
    const el = render(
      <StudyHeadline result={r} style={style} wording="" />,
    ).container;
    for (const card of [el, copyCard(el)]) {
      expect(card).toHaveTextContent(
        /North Park.*0\.53.*STL\/PF.*East Lake.*0\.47/,
      );
      expect(card).toHaveTextContent(/0\.07/);
      expect(card).toHaveTextContent(/unrounded/i);
      expect(card).toHaveTextContent(/8\/15 − 7\/15 ≈ 0\.07/);
      expect(card).not.toHaveTextContent(/mystery|old title|0\.533|0\.466/);
    }
    expect(
      evidence(r, undefined, undefined, undefined, a).grid.rows.flat(),
    ).toContain("0.53");
  },
);
it("explains an unfamiliar rate and names the team denominator on a scoring share", () => {
  for (const share of [true, false]) {
    const r = quotient(share, true);
    const a = answerFor(r);
    expect(a.layout).toBe("single");
    expect(a.measures).toHaveLength(1);
    const card = render(<StudyHeadline result={r} wording="" />).container;
    expect(card).toHaveTextContent(
      share ? /26\.0%.*team points/i : /0\.53 steals per (personal )?foul/i,
    );
    expect(card).toHaveTextContent(
      share ? /65 of 250/ : /8 steals.*15 (personal )?fouls/,
    );
    expect(card).toHaveTextContent(/8 games/);
  }
});
it("never computes a gap on mismatched operands or unverified denominators", () => {
  for (const bad of [
    "value",
    "zero",
    "unknown",
    "wrong field",
    "wrong unit",
    "version",
  ]) {
    const r = quotient();
    const [x] = r.rows;
    if (bad === "value") x.values.mystery = 78;
    if (bad === "zero") x.values.total_pf = 0;
    if (bad === "unknown") x.evidence.uncertain_measures = ["total_pf"];
    if (bad === "wrong field") r.columns.mystery.denominator = "total_stl";
    if (bad === "wrong unit") r.columns.mystery.unit = "AST/TOV";
    if (bad === "version") r.generation = "";
    expect(answerFor(r).gaps.size).toBe(0);
  }
});

it.each([false, true])(
  "keeps coupled bounds on the requested ratio with unresolved games · share=%s",
  (share) => {
    const r = quotient(share, true);
    r.complete = r.stages[0].complete = false;
    r.stages[0].excluded = { unresolved: 2 };
    r.additional_possible_groups = 0;
    const x = r.rows[0],
      e = x.evidence,
      top = share ? "total_pts" : "total_stl",
      bottom = share ? "total_team_pts" : "total_pf";
    e.uncertain_measures = ["games", top, bottom, "mystery"];
    e.value_ranges = {
      games: [8, 10],
      [top]: share ? [65, 75] : [8, 10],
      [bottom]: share ? [250, 297] : [15, 20],
      mystery: share ? [75 / 297, 65 / 250] : [10 / 20, 8 / 15],
    };
    for (const k of e.uncertain_measures) x.values[k] = null;
    const a = answerFor(r);
    expect(a.layout).toBe("provisional");
    const view = render(<StudyHeadline result={r} wording="" />).container;
    for (const card of [view, copyCard(view)]) {
      expect(card).toHaveTextContent("8–10 games");
      expect(card).toHaveTextContent(
        share ? /25\.3%–26\.0%.*Team scoring share/ : /0\.5–0\.53.*STL\/PF/,
      );
      expect(card).toHaveTextContent("2 appearances");
      expect(card).not.toHaveTextContent(/mystery|old title/);
    }
    expect(a.gaps.size).toBe(0);
    e.value_ranges[bottom] = [0, 300];
    expect(answerFor(r).provisional).toBeUndefined();
    e.value_ranges[bottom] = [400, 500];
    expect(answerFor(r).provisional).toBeUndefined();
  },
);

it.each([true, false])(
  "keeps an unanswered calculation and its filters with no invented zero (share %s)",
  (share) => {
    const r = quotient(share, true);
    const stage = r.request.stages[0];
    if (stage.kind !== "games") throw Error();
    stage.steps = [{ stat: "ast", min_value: 19 }];
    r.stages[0].inputs = r.stages[0].groups = r.group_count = 0;
    r.rows = [];
    const a = answerFor(r);
    expect(a.layout).toBe("empty");
    const card = render(
      <StudyHeadline result={r} wording="unknown" />,
    ).container;
    for (const el of [card, copyCard(card)]) {
      expect(el).toHaveTextContent(share ? /share/i : /STL\/PF/);
      expect(el).toHaveTextContent(/19/);
      expect(el).not.toHaveTextContent(
        /0\.0|mystery|old title|player 9|0 players/i,
      );
    }
    r.complete = false;
    expect(answerFor(r).empty).toBeUndefined();
  },
);
