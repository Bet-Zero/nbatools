import { columnLabel } from "../../lib/studyDisplay";
import { it, expect } from "vitest";
import { render } from "@testing-library/react";
import { solo, pair } from "../../test/answerSamples";
import { planStudy } from "./presentation";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { appearanceView, studyLog, type StudyAppearance } from "./studyGames";
import { gameCell } from "./logs";
import { seriesFields, plottedAverage, plotBar } from "./answerPlot";
import { cellText } from "./answerMeasures";
import { studyHeader } from "./studyCard";
import type { StudyResult } from "../../api/study";
function measure(r: StudyResult, age = false) {
  const s = r.request.stages[0];
  if (s.kind !== "games") throw new Error();
  const m = age ? "avg_age" : "avg_gap";
  s.measures = [m];
  r.columns[m] = {
    label: "wire",
    unit: age ? "years" : "days",
    dimension: age ? "years" : "days",
    denominator: age ? "games" : "intervals",
    precision: 2,
  };
  if (!age)
    r.columns.intervals = {
      unit: "intervals",
      dimension: "intervals",
      label: "wire",
      precision: 0,
    };
  delete r.columns.avg_pts;
  for (const x of r.rows) {
    delete x.values.avg_pts;
    const n = Number(x.values.games);
    x.values[m] = age ? 24.375 : 15 / (n - 1);
    if (!age) x.values.intervals = n - 1;
  }
  return s;
}
for (const age of [true, false]) {
  const metric = age ? "age" : "gap",
    key = "avg_" + metric;
  const unit = age ? "Avg age (years)" : "Avg gap (days)";
  const reading = age ? "24.4" : "2.1";
  it(
    "keeps " +
      metric +
      " distinct from points and team rest even through a period filter",
    () => {
      const { study } = solo(true, false);
      measure(study, age);
      const plan = planStudy(study),
        a = plan.answer;
      expect(a.layout).toBe("single");
      expect(a.measures[0]).toMatchObject({
        metric,
        basis: "average",
        label: unit,
      });
      const ui = render(
        <StudyHeadline result={study} plan={plan} style="Classic" wording="" />,
      ).container;
      for (const card of [ui, copyCard(ui)]) {
        expect(card).toHaveTextContent("North Park");
        expect(card).toHaveTextContent(reading + " " + unit);
        expect(card).toHaveTextContent(age ? /age|years/i : /7 intervals/);
        expect(card).not.toHaveTextContent(/wire|rest|1 player/i);
      }
      expect(cellText(a, study.rows[0], key)).toBe(reading);
      expect(studyHeader(study, key).label).toBe(unit);
      const target = studyLog(study, undefined, a)!;
      expect(target.fields[0]).toBe(metric);
      expect(target.evidenceFields?.[0]).toBe(metric);
      expect(seriesFields(target.fields, () => true)[0]).toBe(metric);
      expect(plottedAverage(a, a.rows[0], metric).unit).toBe(unit);
      if (!age)
        expect(
          plotBar(a.measures[0], a.rows[0].values[key], a.rows[0]).count,
        ).toContain("7 intervals");
    },
  );
  it(
    "projects the declared " +
      metric +
      " onto a view of its original appearance only",
    () => {
      const value = age ? 27 : 4;
      const raw = (stats: Record<string, number | null>) =>
        ({
          context: { [metric]: value },
          game: { game_id: "g", stats },
        }) as unknown as StudyAppearance;
      const source = [
        raw({}),
        raw({ [metric]: null }),
        raw({ [metric + "_min"]: 1, [metric + "_max"]: 5 }),
      ];
      const result = appearanceView(source, [metric])!;
      expect(gameCell(result[0].game, metric)).toBe(String(value));
      expect(gameCell(result[1].game, metric)).toBe("—");
      expect(gameCell(result[2].game, metric)).toBe("1–5");
      expect(source[0].game.stats).toEqual({});
      expect(appearanceView(source, ["pts"])).toBe(source);
    },
  );
  it(
    "never recognizes " +
      metric +
      " from a formula name or mismatched denominator",
    () => {
      const { study } = solo(false, false);
      const s = measure(study, age);
      study.columns[key].denominator = "points";
      expect(planStudy(study).answer.measures[0].metric).not.toBe(metric);
      s.measures = ["games"];
      s.compute = [{ op: "sum", args: ["games", 1], id: key }];
      expect(planStudy(study).answer.measures[0]?.metric).not.toBe(metric);
    },
  );
}
it("does not assume each group has GP minus one gaps", () => {
  const { study } = pair();
  measure(study);
  const row = study.rows.find((r) => r.keys.player === 9)!;
  row.values.intervals = 8;
  row.values.avg_gap = 2.5;
  const plan = planStudy(study);
  expect(plan.answer.layout).toBe("subjects");
  const card = render(
    <StudyHeadline result={study} plan={plan} style="Classic" wording="" />,
  ).container;
  expect(card).toHaveTextContent("8 intervals");
  expect(card).toHaveTextContent("3 intervals");
  expect(card).not.toHaveTextContent("7 intervals");
  row.values.intervals = 9;
  expect(planStudy(study).answer.gaps.size).toBe(0);
});
it("names an absent predecessor without claiming a missing game or a zero day gap", () => {
  const { study } = solo(false, false);
  measure(study);
  const r = study.rows[0];
  Object.assign(r.values, {
    games: 1,
    first_date: r.values.last_date,
    intervals: 0,
    avg_gap: null,
  });
  const plan = planStudy(study);
  expect(plan.answer.single).toBeDefined();
  for (const style of ["Classic", "Minimal"]) {
    const ui = render(
      <StudyHeadline result={study} plan={plan} style={style} wording="" />,
    ).container;
    expect(copyCard(ui)).toHaveTextContent(/no earlier selected game/i);
    expect(ui).not.toHaveTextContent(/undefined|\b0\.0\b|\b0 days/i);
  }
  expect(cellText(plan.answer, r, "avg_gap")).toBe("No interval");
  delete r.values.intervals;
  expect(planStudy(study).answer.single).toBeUndefined();
});

it("identifies gaps between the selected dates, their denominator and age without response titles", () => {
  const { study: r } = solo(false, false);
  measure(r);
  expect(columnLabel(r, "avg_gap")).toBe(
    "Average days since previous selected game",
  );
  expect(columnLabel(r, "intervals")).toBe("Games with a predecessor");
  measure(r, true);
  expect(columnLabel(r, "avg_age")).toBe("Average age on game date");
});
