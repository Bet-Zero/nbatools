import { it, expect } from "vitest";
import { render } from "@testing-library/react";
import { ranking } from "../../test/rankSamples";
import { planStudy } from "./presentation";
import { copyCard } from "./snapshot";
import StudyHeadline from "./StudyHeadline";
import { evidence } from "./evidence";
import AnswerChart from "./AnswerChart";

function targets() {
  const [, r] = ranking(),
    s = r.request.stages[0],
    t = r.stages[0];
  if (s.kind !== "games") throw Error();
  s.measures.push("avg_stl");
  s.player_ids = [203, 204, 205];
  r.identities = { players: [{ id: 205, name: "Drew Bell" }], teams: [] };
  s.steps = [];
  s.by = ["player", "month"];
  t.keys = s.by;
  s.rank = { column: "arb_flag", order: "desc", within: ["month"], top: 1 };
  s.compute = [
    {
      id: "arb_flag",
      op: "count_if",
      tests: [
        { column: "avg_pts", op: "ge", value: 22 },
        { column: "avg_stl", op: "ge", value: 2 },
      ],
    },
  ];
  s.having = [{ column: "arb_flag", op: "ge", value: 1 }];
  r.columns.avg_stl = {
    unit: "STL/G",
    dimension: "STL/G",
    precision: 2,
    label: "Steals per game",
  };
  r.columns.arb_flag = {
    unit: "tests",
    dimension: "tests",
    label: "arb_flag",
    precision: 0,
  };
  r.notes = [];
  r.note_info = [];
  r.group_count = r.page_size = t.groups = 7;
  r.has_more = false;
  r.rows = Array.from({ length: 7 }, (_, i) => {
    const x = structuredClone(r.rows[i % 2]);
    const month = i < 3 ? "2025-" + (10 + i) : "2026-0" + (i - 2);
    x.keys.month = x.labels.month = month;
    x.rank = x.evidence.verified_rank = 1;
    Object.assign(x.values, {
      avg_stl: 2.5,
      arb_flag: i % 2 ? 1 : 2,
      first_date: month + "-04",
      last_date: month + "-12",
    });
    return x;
  });
  return { r, s };
}
it("shows the verified leaders across seven fields, including the target definitions and whole selected population", () => {
  const { r } = targets();
  const plan = planStudy(r);
  expect(plan.answer.ranking?.entries.length).toBeGreaterThan(1);
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const card = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="" />,
    ).container;
    for (const shot of [card, copyCard(card)]) {
      expect(shot).toHaveTextContent(/Most targets met/i);
      expect(shot).toHaveTextContent(/Oct(?:ober)? 2025/i);
      expect(shot).toHaveTextContent("Drew Bell");
      expect(shot).toHaveTextContent("Bonnie Foil");
      expect(shot).toHaveTextContent(/(22.*PPG|PPG.*22)/);
      expect(shot).toHaveTextContent(/(2.*SPG|SPG.*2)/);
      expect(shot).toHaveTextContent("2 of 2");
      expect(shot).toHaveTextContent("1 of 2");
      expect(shot).toHaveTextContent(/of 7 months/);
      expect(shot).not.toHaveTextContent(/arb.flag|\btests\b/);
    }
  }
  const proof = evidence(r, undefined, plan);
  expect(proof.grid.columns.map((c) => c.name)).toContain("Targets met");
  expect(proof.grid.rows).toHaveLength(7);
  const plot = render(<AnswerChart answer={plan.answer} />).container;
  expect(plot).toHaveTextContent(/Drew Bell/);
  expect(plot).toHaveTextContent(/SPG/);
  expect(plot).not.toHaveTextContent(/arb.flag/);
});
it("cannot present a selected group as a league or silently accept an invalid target count", () => {
  for (const fault of [
    "id",
    "score",
    "missing",
    "operand",
    "field",
    "comparison",
    "tie",
  ]) {
    const { r, s } = targets();
    const x = r.rows[1];
    if (fault === "id") r.identities = undefined;
    if (fault === "score") x.values.arb_flag = 2;
    if (fault === "missing") x.values.avg_stl = null;
    if (fault === "operand") x.evidence.uncertain_measures.push("avg_pts");
    if (fault === "field") s.player_ids = [203, 205];
    if (fault === "comparison") s.compute![0].tests![0].column = "avg_reb";
    if (fault === "tie") x.tied = 2;
    expect(planStudy(r).answer.ranking, fault).toBeUndefined();
  }
});

it("only shares the leader's identity for a complete sweep and locates a short sample outside the preview", () => {
  const { r } = targets();
  for (const x of r.rows) {
    x.keys.player = 203;
    x.labels.player = "Pat Moss";
    x.values.games = 5;
  }
  r.identities!.players.push({ id: 204, name: "Bonnie Foil" });
  r.rows[4].values.games = 1;
  r.rows[4].values.last_date = r.rows[4].values.first_date;
  const node = render(<StudyHeadline result={r} wording="" />).container;
  expect(node).toHaveTextContent(/first in all 7 months/);
  expect(node).toHaveTextContent(/Feb.*2026.*1 game/);
  expect(node.querySelectorAll("h2")[0]).toHaveTextContent("Pat Moss");
  r.has_more = true;
  r.stages[0].groups = ++r.group_count;
  expect(
    render(<StudyHeadline result={r} wording="" />).container,
  ).not.toHaveTextContent(/first in all/);
});
