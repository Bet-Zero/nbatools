import { gameStat } from "../../lib/resultDisplay";
import { report } from "../../lib/resultExport";
import { solo } from "../../test/answerSamples";
import { display, isFraction, wordingFor } from "./split";
import { requestedColumns } from "./boardColumns";
import { render } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import { validRequest } from "../../lib/answerLink";
import { pair } from "../../test/answerSamples";
import { answerFor } from "./answer";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";

// An isolated future catalog, never a measure offered by the application.
vi.mock("../../api/statLines.json", async (importOriginal) => {
  const { default: catalog } = await importOriginal<{
    default: typeof import("../../api/statLines.json");
  }>();
  const credit = { metric: "recoveries", inputs: ["recoveries"] };
  return {
    default: {
      ...catalog,
      conversion_rate: {
        ...catalog.fg3_pct,
        metric: "conversion_rate",
        label: "Conversion %",
      },
      avg_recoveries: {
        ...catalog.avg_stl,
        ...credit,
        unit: "RCV/G",
        label: "Recoveries per game",
      },
      total_recoveries: {
        ...catalog.total_stl,
        ...credit,
        unit: "RCV",
        label: "Total recoveries",
      },
    },
  };
});

it.each(["game", "study"] as const)(
  "inherits a catalogued box credit in %s with no change to the renderer or link allowlist",
  (side) => {
    const { game, study } = pair();
    delete game.request.period;
    game.request.metric = "recoveries" as typeof game.request.metric;
    game.unit = "RCV/G";
    game.comparison = {
      first: 9,
      second: 2,
      differences: { primary: 1 },
      relative: { primary: null },
    };
    const stage = study.request.stages[0];
    if (stage.kind !== "games") throw Error();
    delete stage.period;
    stage.measures = ["avg_recoveries"];
    study.columns.avg_recoveries = {
      ...study.columns.avg_pts,
      unit: "RCV/G",
      label: "Different editorial heading",
    };
    delete study.columns.avg_pts;
    for (const row of study.rows) {
      row.values.avg_recoveries = row.values.avg_pts;
      delete row.values.avg_pts;
    }
    const source = side === "game" ? game : study;
    expect(validRequest(source.request)).toBe(true);
    expect(validRequest({ ...game.request, metric: "not_listed" })).toBe(false);
    expect(validRequest({ ...game.request, metric: "constructor" })).toBe(
      false,
    );
    expect(validRequest({ ...game.request, metric: "avg_recoveries" })).toBe(
      false,
    );
    expect(
      validRequest({
        ...study.request,
        stages: [{ ...stage, measures: ["avg_not_listed"] }],
      }),
    ).toBe(false);
    const a = answerFor(source);
    expect(a.layout).toBe("subjects");
    expect(a.measures[0]).toMatchObject({
      metric: "recoveries",
      label: "RCV/G",
      basis: "average",
      denominator: "games",
    });
    expect(a.gaps.size).toBe(1);
    expect([...a.gaps.values()][0]).toMatchObject({
      delta: 1,
      magnitude: "1.0",
    });
    const { container } = render(
      "view" in source ? (
        <StudyHeadline result={source} wording="ignored" />
      ) : (
        <GameHeadline result={source} />
      ),
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(/7\.3\s*RCV\/G.*6\.3\s*RCV\/G/);
      expect(card).toHaveTextContent(/one more recovery per game/i);
      expect(card).not.toHaveTextContent(
        /different editorial heading|avg_recoveries|st[e]als|first result/i,
      );
    }
  },
);

it("uses the catalog fraction scale for split values, game columns and machine-readable headings", () => {
  const { game } = solo(false, false);
  const field = "conversion_rate" as typeof game.request.metric;
  game.request.metric = field;
  game.request.calculation = "rate";
  game.unit = "Conversion %";
  const [x] = game.rows;
  const rate = 66 / 194;
  Object.assign(x.sample, {
    totals: { fg3a: 194, fg3m: 66 },
    numerator: 66,
    denominator: 194,
  });
  x.answer_value = x.value = rate;
  x.line = { [field]: rate };
  expect(validRequest(game.request)).toBe(true);
  expect(isFraction(field)).toBe(true);
  expect(isFraction("usg_pct")).toBe(false);
  expect(isFraction("fictional_pct")).toBe(false);
  expect(display(rate, field)).toBe("34.0%");
  expect(gameStat(field, rate)).toBe("34.0%");
  const c = requestedColumns(game)[0];
  expect(c.basis).toBe("fraction");
  expect(c.show(x)).toBe("34.0%");
  const csv = report(game, "csv");
  expect(csv).toContain("conversion_rate_fraction");
  expect(csv).not.toContain("conversion_rate_per_game");
  expect(csv).toContain(String(rate));
});

it("uses a new counting credit in compact summaries without substituting a signed statistic", () => {
  const { game } = solo(false, false);
  const q = game.request;
  q.metric = "recoveries" as typeof q.metric;
  q.group_by = ["player", "venue"];
  game.rows[0].group = { player: 9, venue: "home" };
  expect(wordingFor(game)).toContain("recoveries per game by venue");
  q.calculation = "total";
  expect(wordingFor(game)).toContain("total recoveries by venue");
  q.metric = "plus_minus";
  expect(wordingFor(game)).toMatch(/total plus.minus by venue/);
});

it.each(["game", "study"] as const)(
  "inherits a sole fraction in %s without promoting unchecked operands",
  (side) => {
    const { game, study, s } = solo(false, false);
    const field = "conversion_rate" as typeof game.request.metric;
    const rate = 7 / 20;
    game.request.metric = field;
    game.request.calculation = "rate";
    game.unit = "Conversion %";
    const [x] = game.rows;
    x.answer_value = x.value = rate;
    Object.assign(x.sample, {
      totals: { fg3a: 20, fg3m: 7 },
      numerator: 7,
      denominator: 20,
    });
    s.measures = [field];
    const [y] = study.rows;
    delete study.columns.avg_pts;
    delete y.values.avg_pts;
    study.columns[field] = {
      dimension: field,
      label: "Conversion %",
      unit: "fraction",
      denominator: "fg3a",
      precision: 2,
    };
    y.values[field] = rate;
    y.rate_inputs[field] = [7, 20];
    const r = side === "game" ? game : study;
    expect(validRequest(r.request)).toBe(true);
    const a = answerFor(r);
    expect(a.layout).toBe("single");
    expect(a.requested[0]).toMatchObject({
      denominator: "fg3a",
      metric: field,
      basis: "fraction",
    });
    for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
      const { container } = render(
        "view" in r ? (
          <StudyHeadline result={r} style={style} wording="" />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      );
      for (const card of [container, copyCard(container)]) {
        expect(card).toHaveTextContent(/35\.0%/);
        expect(card).toHaveTextContent("Conversion %");
        expect(card).not.toHaveTextContent(
          /primary|conversion_rate|three.point/i,
        );
      }
    }
    for (const [n, d, v] of [
      [7, 0, rate],
      [7, 19, rate],
      [21, 20, 1.05],
    ]) {
      Object.assign(x.sample, { numerator: n, denominator: d });
      y.rate_inputs[field] = [n, d];
      y.values[field] = x.answer_value = x.value = v;
      expect(answerFor({ ...r }).single).toBeUndefined();
    }
  },
);
