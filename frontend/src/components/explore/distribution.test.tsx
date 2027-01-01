import { it, expect } from "vitest";
import { render } from "@testing-library/react";
import { solo, pair } from "../../test/answerSamples";
import type { StudyResult } from "../../api/study";
import { planStudy } from "./presentation";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { studyHeader } from "./studyCard";
import { studyLog } from "./studyGames";
import { cellText } from "./answerMeasures";
import { plottedAverage } from "./answerPlot";

function dist(
  r: StudyResult,
  stat: "pts" | "fg3m",
  part: "sd" | "median",
  all = false,
) {
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  const key = part + "_" + stat;
  const unit = stat === "pts" ? "PTS" : "FG3M";
  s.measures = all ? ["avg_pts", "median_pts", "sd_pts"] : [key];
  if (!all) delete r.columns.avg_pts;
  for (const [i, row] of r.rows.entries()) {
    if (!all) delete row.values.avg_pts;
    for (const id of s.measures) {
      if (id === "avg_pts") continue;
      const median = id.startsWith("median");
      r.columns[id] = {
        label: "not a box label",
        unit,
        dimension: unit,
        precision: 2,
        denominator: median ? undefined : "games",
      };
      row.values[id] = median ? (i === 0 ? 7.5 : 8.5) : i === 0 ? 1.85 : 2.27;
    }
  }
  return { s, key };
}
for (const op of ["median", "sd"] as const) {
  it(
    "connects a " +
      op +
      " to the requested box credit without calling it a per-game average",
    () => {
      const { study } = solo(true, false);
      const { key } = dist(study, "fg3m", op);
      const plan = planStudy(study),
        a = plan.answer;
      const label = op === "median" ? "Median Q4 3PM" : "Q4 3PM SD";
      expect(a.layout).toBe("single");
      expect(a.measures[0]).toMatchObject({
        label,
        metric: "fg3m",
        basis: op === "median" ? "median" : "deviation",
      });
      expect(studyHeader(study, key).label).toBe(label);
      expect(studyLog(study, undefined, a)?.fields[0]).toBe("fg3m");
      expect(plottedAverage(a, a.rows[0], "fg3m").reading).toBeUndefined();
      const reading = op === "median" ? "7.5" : "1.85";
      expect(cellText(a, study.rows[0], key)).toBe(reading);
      for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
        const card = render(
          <StudyHeadline result={study} plan={plan} style={style} wording="" />,
        ).container;
        for (const node of [card, copyCard(card)]) {
          expect(node).toHaveTextContent(reading + " " + label);
          expect(node).not.toHaveTextContent(
            /not a box label|averaged|per game/i,
          );
          if (op === "sd")
            expect(node).toHaveTextContent(/standard deviation/i);
          if (style === "Classic") expect(node).toHaveTextContent(/threes/i);
        }
      }
    },
  );
  it("compares " + op + " without reusing its PPG gap", () => {
    const { study } = pair();
    const { key } = dist(study, "pts", op);
    const plan = planStudy(study);
    expect(plan.answer.layout).toBe("subjects");
    expect(plan.answer.gaps.get(key)?.delta).toBeCloseTo(
      op === "median" ? 1 : 0.42,
    );
    const card = render(
      <StudyHeadline result={study} plan={plan} style="Classic" wording="" />,
    ).container;
    expect(card).toHaveTextContent(
      op === "median"
        ? /median.*1 higher/i
        : /standard deviation.*0.42 higher/i,
    );
    expect(card).not.toHaveTextContent(/PPG|averaged|not a box label/);
    study.rows[0].missing = [key];
    expect(planStudy(study).answer.gaps.size).toBe(0);
  });
}
it("keeps mean, median and standard deviation together on distinct bases for the same metric", () => {
  const { study } = solo(false, false);
  dist(study, "pts", "sd", true);
  const plan = planStudy(study),
    a = plan.answer;
  expect(a.layout).toBe("single");
  expect(a.measures.map((c) => c.label)).toEqual([
    "PPG",
    "Median PTS",
    "PTS SD",
  ]);
  expect(a.single?.readings.map((x) => x.value)).toEqual([
    "7.3",
    "7.5",
    "1.85",
  ]);
  expect(plottedAverage(a, a.rows[0], "pts").reading?.raw).toBe(58 / 8);
});
it("does not promote reused IDs or invalid statistical credits", () => {
  const { study } = solo(false, false);
  const { s, key } = dist(study, "pts", "sd");
  const plan = () => planStudy(study).answer;
  study.rows[0].values[key] = -1;
  expect(plan().single).toBeUndefined();
  study.rows[0].values[key] = 4;
  delete study.columns[key].denominator;
  expect(plan().measures[0].metric).not.toBe("pts");
  s.measures = ["games"];
  s.compute = [{ op: "sum", args: ["games", 2], id: key }];
  expect(plan().measures[0]?.metric).not.toBe("pts");
});
