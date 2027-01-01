import { it, expect } from "vitest";
import { render } from "@testing-library/react";
import { ranking } from "../../test/rankSamples";
import { answerFor } from "./answer";
import { planStudy } from "./presentation";
import { copyCard } from "./snapshot";
import StudyHeadline from "./StudyHeadline";

function focus() {
  const [, r] = ranking();
  r.rank_complete = r.complete = false;
  r.has_more = false;
  r.group_count = 1;
  const q = r.request.stages[0],
    m = r.stages[0];
  q.rank!.focus_id = 203;
  r.notes = m.notes = [
    "Editorial qualification, any text",
    "The order might change",
  ];
  r.note_info = m.note_info = [
    { code: "individual_rank", count: 52 },
    { code: "provisional_rank" },
  ];
  m.rank_complete = m.complete = false;
  m.excluded.unresolved = 3;
  m.groups = 1;
  r.rows.splice(1);
  const [x] = r.rows;
  x.rank = x.evidence.verified_rank = 7;
  return r;
}
it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "separates a secure position from a provisional field in %s",
  (style) => {
    const r = focus();
    const el = render(
      <StudyHeadline result={r} style={style} wording="" />,
    ).container;
    for (const c of [el, copyCard(el)]) {
      expect(c).toHaveTextContent(/Pat Moss.*#7.*52 players/);
      expect(c).toHaveTextContent(/23\.0/);
      expect(c).toHaveTextContent(/2 bench appearances/);
      expect(c).toHaveTextContent(/rank confirmed|position confirmed/i);
      expect(c).toHaveTextContent(/3 .*excluded/);
      expect(c).not.toHaveTextContent(/#1|editorial|qualifying peers/i);
    }
    expect(planStudy(r).standalone).toMatch(
      /Pat Moss.*rank.*23\.0|Pat Moss.*23\.0.*rank/i,
    );
  },
);
it("gives a range beside a verified position and keeps field and rank proofs independent", () => {
  const r = focus();
  const [x] = r.rows;
  x.rank = x.tied = null;
  x.evidence.position_complete = x.evidence.ties_complete = false;
  x.evidence.rank_range = [6, 10];
  const el = render(
    <StudyHeadline result={r} style="Minimal" wording="" />,
  ).container;
  expect(el).toHaveTextContent(/#7.*6–10/);
  expect(el).toHaveTextContent(/provisional/i);
  expect(el).not.toHaveTextContent(/rank confirmed/i);
  for (const corrupt of [
    "position",
    "id",
    "range",
    "page",
    "missing",
    "rank",
  ]) {
    const t = structuredClone(r);
    const [y] = t.rows;
    if (corrupt === "position") y.evidence.verified_rank = 0;
    if (corrupt === "id") y.keys.player = 401;
    if (corrupt === "range") y.evidence.rank_range = [8, 10];
    if (corrupt === "page") t.offset = 1;
    if (corrupt === "missing") y.evidence.uncertain_measures.push("avg_pts");
    if (corrupt === "rank") y.rank = 5;
    expect(answerFor(t).focus).toBeUndefined();
  }
});
