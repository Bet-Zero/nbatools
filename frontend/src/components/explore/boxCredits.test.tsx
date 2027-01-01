import StudyAnswer from "../study/StudyAnswer";
import { evidence } from "./evidence";
import { planStudy } from "./presentation";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { pair } from "../../test/answerSamples";
import { ranking } from "../../test/rankSamples";
import { answerFor } from "./answer";
import { qualifications } from "./answerScope";
import { describeStage, shapes, studyScope } from "../../lib/studies";
import { columnLabel } from "../../lib/studyDisplay";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import type { Formula } from "../../api/study";
import catalog from "../../api/statLines.json";

function sum(id: string, a: string, b: string): Formula {
  return { id, op: "sum", args: [a, b] };
}
function combined(id: string, total = false, chain = false) {
  const { study: r } = pair();
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  delete s.period;
  const a = total ? "total_blk" : "avg_ast",
    b = total ? "total_stl" : "avg_reb";
  s.measures = [a, b, ...(chain ? ["avg_pts"] : [])];
  const first = chain ? "sub" : id;
  s.compute = [sum(first, a, b), ...(chain ? [sum(id, first, "avg_pts")] : [])];
  s.having = [{ column: id, op: "lt", value: 40 }];
  const unit = total ? "STL+BLK" : chain ? "(PTS+REB+AST)/G" : "(REB+AST)/G";
  const column = (label: string, unit: string) => ({
    unit,
    label,
    dimension: unit,
    precision: 2,
  });
  delete r.columns.avg_pts;
  for (const k of s.measures) {
    const { label, unit } = catalog[k as keyof typeof catalog];
    r.columns[k] = column(label, unit);
  }
  if (chain) r.columns[first] = column(first, "(REB+AST)/G");
  r.columns[id] = column(id, unit);
  for (const row of r.rows) {
    const y = row.keys.player === 9 ? 9 : 4;
    delete row.values.avg_pts;
    Object.assign(row.values, {
      [a]: y,
      [b]: 5,
      [first]: y + 5,
      ...(chain ? { avg_pts: 16, [id]: y + 21 } : {}),
    });
  }
  return { s, r, unit };
}
it.each(["avg_pts", "total_pts", "ra", "slots"])(
  "recognizes a reversed sum named %s without adopting that field's threshold",
  (id) => {
    const { s, r, unit } = combined(id);
    const a = answerFor(r);
    expect(qualifications(a)).toContain(unit + " < 40");
    expect(studyScope(r)).toContain(unit + " < 40");
    expect(describeStage(s, shapes([s]).get(s.name), r.rows)).toContain(
      unit + " < 40",
    );
    expect(columnLabel(r, id)).toBe(unit);
    expect(a.comparison).toBe("subjects");
    const { container } = render(
      <StudyHeadline result={r} style="Classic" wording="Result" />,
    );
    for (const e of [container, copyCard(container)]) {
      expect(e).toHaveTextContent(
        "5.0 more combined rebounds and assists per game",
      );
      expect(e).toHaveTextContent(unit + " < 40");
      expect(e).not.toHaveTextContent(/points/i);
    }
  },
);
it.each([true, false])(
  "carries the source unit of chained averages or whole totals (total %s)",
  (total) => {
    const { r, unit } = combined("combined", total, !total);
    const a = answerFor(r);
    expect(a.comparison).toBe("subjects");
    expect(a.measures[0]).toMatchObject({
      label: unit,
      basis: total ? "total" : "average",
    });
    const { container } = render(
      <StudyHeadline result={r} style="Classic" wording="Result" />,
    );
    expect(container).toHaveTextContent(
      total
        ? "5 more combined steals and blocks"
        : "5.0 more combined points, rebounds, and assists per game",
    );
  },
);
it("does not promote repeated credits, mixed bases, cycles or mismatching output units", () => {
  for (const right of ["avg_ast", "total_reb", "combined", "avg_reb"]) {
    const { s, r } = combined("combined");
    s.compute = [sum("combined", "avg_ast", right)];
    if (right === "avg_reb") r.columns.combined.unit = "(PTS+AST)/G";
    expect(answerFor(r).measures.every((c) => !c.combination)).toBe(true);
  }
});
it("keeps exact rate limits and names both sides of a field comparison", () => {
  const { s, r } = combined("avg_pts");
  s.having = [
    { column: "ts_pct", op: "gt", value: 0.551234 },
    { column: "avg_pts", op: "ge", value: "avg_ast" },
  ];
  s.measures.push("ts_pct");
  r.columns.ts_pct = {
    label: "TS%",
    unit: "fraction",
    precision: 2,
    dimension: "ts_pct",
  };
  for (const text of [studyScope(r), qualifications(answerFor(r)).join(" ")]) {
    expect(text).toContain("TS% > 55.1234%");
    expect(text).toContain("(REB+AST)/G ≥ Assists per game");
  }
});

it.each(["avg_pts", "total_pts", "other"])(
  "keeps a qualified single credit and the exact cutoff when named %s",
  (id) => {
    const { s, r } = combined(id);
    s.player_ids = [9];
    r.rows = r.rows.filter((x) => x.keys.player === 9);
    r.group_count = r.stages[0].groups = 1;
    const answer = answerFor(r);
    expect(answer.layout).toBe("single");
    expect(answer.single?.conditions).toContain("(REB+AST)/G < 40");
    for (const style of ["Classic", "Comparison", "Minimal", "Context"]) {
      const { container } = render(
        <StudyHeadline result={r} style={style} wording="Other" />,
      );
      for (const view of [container, copyCard(container)]) {
        expect(view).toHaveTextContent("14.0");
        expect(view).toHaveTextContent("(REB+AST)/G < 40");
        expect(view).not.toHaveTextContent(
          /1 player|PTS|points|2025-12|avg_pts/,
        );
        if (style === "Classic")
          expect(view).toHaveTextContent(
            "averaged 14.0 combined rebounds and assists",
          );
      }
    }
  },
);

it("keeps the contributing measures and sort names when upstream captions are reversed", () => {
  const { r } = combined("avg_pts");
  const plan = planStudy(r);
  const original = evidence(r, undefined, plan).grid;
  r.columns.avg_ast.label = "Rebounds per game";
  r.columns.avg_reb.label = "Assists per game";
  r.columns.games.label = "Wins";
  const next = planStudy(r);
  const grid = evidence(r, undefined, next).grid;
  expect(grid.columns.map((c) => c.name)).toEqual(
    original.columns.map((c) => c.name),
  );
  Object.assign(r.stages[0], { excluded: {}, notes: [], parents: [] });
  Object.assign(r, {
    unmatched: {},
    withheld: [],
    possible_entrants: [],
    notes: [],
  });
  const { container } = render(
    <StudyAnswer
      result={r}
      tools={(x) => x}
      answer={next.answer}
      onOpen={() => {}}
      onPage={() => {}}
    />,
  );
  const header = (key: string) =>
    container.querySelector("button[data-column='" + key + "']");
  expect(header("avg_ast")).toHaveTextContent("APG");
  expect(header("avg_reb")).toHaveTextContent("RPG");
  expect(header("avg_ast")).toHaveAccessibleName("Sort by Assists per game");
  expect(header("avg_reb")).toHaveAccessibleName("Sort by Rebounds per game");
  expect(header("games")).toHaveAccessibleName("Sort by Games");
});

it.each([false, true])(
  "says a ranked sum in words instead of its formula (total %s)",
  (total) => {
    const [, r] = ranking();
    const s = r.request.stages[0];
    if (s.kind !== "games") throw Error();
    const keys = total
      ? (["total_stl", "total_blk"] as const)
      : (["avg_stl", "avg_blk"] as const);
    const unit = total ? "STL+BLK" : "(STL+BLK)/G";
    s.steps = [];
    s.measures = [...keys];
    s.compute = [sum("stocks", keys[0], keys[1])];
    s.rank = { column: "stocks", order: "desc" };
    r.columns = { games: r.columns.games };
    for (const k of keys)
      r.columns[k] = {
        unit: catalog[k].unit,
        label: catalog[k].label,
        dimension: k,
        precision: 2,
      };
    r.columns.stocks = {
      unit,
      label: "stocks",
      dimension: unit,
      precision: 2,
    };
    r.note_info = r.notes = [];
    r.rows.forEach((x, i) => {
      delete x.values.avg_pts;
      const [a, b] = total ? [90 - i, 173] : [1.4 - i / 10, 2.7];
      Object.assign(x.values, { [keys[0]]: a, [keys[1]]: b, stocks: a + b });
    });
    const story = answerFor(r).ranking?.story;
    expect(story).toMatch(
      total
        ? /Moss led the NBA with 263 combined steals and blocks\./
        : /Moss led qualifying players with 4\.1 combined steals and blocks per game\./,
    );
    expect(story).not.toContain(unit);
  },
);
