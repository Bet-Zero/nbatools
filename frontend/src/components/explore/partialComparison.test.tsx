import { orderedGroups } from "../../lib/groupDisplay";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { pair } from "../../test/answerSamples";
import { answerFor } from "./answer";
import { planStudy } from "./presentation";
import { evidence } from "./evidence";
import { comparisonTable } from "./answerTable";
import { copyCard } from "./snapshot";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import { plotScope } from "./answerPlot";
import { studyTarget } from "./studyGames";

const names = {
  generation: "edition",
  players: [
    { id: 9, name: "North Park" },
    { id: 2, name: "East Lake" },
    { id: 51, name: "South Hill" },
  ],
  teams: [],
};
function incomplete(count = false, keep = 1) {
  const { game: g, study: r } = pair(count);
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  g.identities = names;
  if (keep === 2) s.player_ids = g.request.player_ids = [9, 2, 51];
  r.rows = r.rows.toReversed().slice(0, keep).reverse();
  g.rows = g.rows.slice(0, keep);
  g.qualified.performances = g.rows.reduce(
    (n, x) => n + x.sample.performances,
    0,
  );
  r.group_count = r.stages[0].groups = g.group_count = keep;
  return { g, r, s };
}
it.each(["Classic", "Comparison", "Context", "Minimal"])(
  "uses the same available line and missing participant in %s and Share",
  (style) => {
    const { g, r } = incomplete();
    const plan = planStudy(r, undefined, names);
    for (const [a, face] of [
      [answerFor(g), <GameHeadline result={g} style={style} />],
      [
        plan.answer,
        <StudyHeadline plan={plan} result={r} style={style} wording="hidden" />,
      ],
    ] as const) {
      const el = render(face).container;
      for (const view of [el, copyCard(el)]) {
        expect(view).toHaveTextContent(/North Park.*7\.3.*Q4/i);
        expect(view).toHaveTextContent(/No qualifying sample for East Lake/);
        expect(view).toHaveTextContent(/8 (games|GP)/);
        expect(view).not.toHaveTextContent(/higher|group|East Lake.*0\.0|tied/);
      }
      expect(a.gaps.size).toBe(0);
      expect(a.comparison).toBeUndefined();
      expect(plotScope(a)).toContain("East Lake");
      const table = comparisonTable(a.source, a)!;
      expect(table.grid.rows).toHaveLength(1);
      expect(table.wording).toMatch(/North Park.*East Lake/);
    }
    expect(evidence(r, undefined, plan).wording).toContain(
      "No qualifying sample",
    );
  },
);
it("does not compare two qualifiers as the complete three-person field or lose their drill order", () => {
  const { r } = incomplete(false, 2);
  const plan = planStudy(r, undefined, names);
  const a = plan.answer;
  const el = render(
    <StudyHeadline
      plan={plan}
      result={r}
      style="Comparison"
      wording="hidden"
    />,
  ).container;
  expect(el).toHaveTextContent(/North Park.*7\.3.*East Lake.*6\.3.*South Hill/);
  expect(el).not.toHaveTextContent(/higher|more|tied|leads|common scale/i);
  expect(a.gaps.size).toBe(0);
  expect(
    orderedGroups(r, undefined, a.tableOrder).rows.map(
      (row) => row.drill_index,
    ),
  ).toEqual([1, 0]);
  expect(a.ordered.map((x) => studyTarget(a, x, x.name)?.drill)).toEqual([
    1, 0,
  ]);
});
it("shows the count and preserves its threshold when only one player has a game", () => {
  const { r, g } = incomplete(true);
  for (const a of [answerFor(g), answerFor(r, undefined, names)]) {
    expect(a.comparisonText?.standalone).toMatch(/30/);
    expect(a.comparisonText?.standalone).toMatch(/No qualifying/);
    expect(a.ordered[0].games).toBe(8);
  }
});
it("distinguishes an entirely empty field from an average of zero", () => {
  const { r, g } = incomplete(false, 0);
  for (const a of [answerFor(g), answerFor(r, undefined, names)]) {
    expect(a.empty?.who).toMatch(/North Park.*East Lake/);
    expect(a.empty?.finding).toMatch(/PTS.*Q4/);
    expect(a.empty?.title).toContain("No qualifying");
    expect(a.gaps.size).toBe(0);
  }
});
it("does not use another edition's names or call omitted and uncertain rows absent", () => {
  const { r, g } = incomplete();
  const a = answerFor(r, undefined, { ...names, generation: "other" });
  expect(a.comparisonText?.standalone).not.toContain("East Lake");
  expect(a.comparisonText?.standalone).toMatch(/unavailable/i);
  for (const result of [r, g]) {
    for (const change of [
      { complete: false },
      { membership_complete: false },
      { group_count: 2 },
      { has_more: true },
      { offset: 1 },
      { additional_possible_groups: 1 },
    ]) {
      expect(
        answerFor({ ...result, ...change }, undefined, names).comparisonText
          ?.standalone ?? "",
      ).not.toMatch(/No qualifying/);
    }
  }
  g.request.limit = 1;
  expect(answerFor(g).comparisonText?.standalone ?? "").not.toMatch(
    /No qualifying/,
  );
});

it.each([0, 1])(
  "reports proven zero games without creating a row when %i participants qualify",
  (shown) => {
    const { r, g, s } = incomplete(true, shown);
    g.matched.performances = g.qualified.performances;
    r.stages[0].inputs = shown;
    r.stages[0].excluded = {
      minimum_or_keys: 0,
      calculated_filters: 0,
      unresolved: 0,
    };
    const statements = () =>
      [answerFor(g), answerFor(r, undefined, names)].map((a) => {
        expect(a.ordered).toHaveLength(shown);
        expect(a.gaps.size).toBe(0);
        return shown ? a.comparisonText?.standalone : a.empty?.title;
      });
    for (const text of statements()) {
      expect(text).toMatch(
        shown ? /0 matching games for East Lake/ : /0 matching games each/,
      );
    }
    g.request.minimum = 5;
    s.minimums = [{ stat: "games", by: ["player"], minimum: 5 }];
    for (const text of statements()) {
      expect(text).toMatch(/No qualifying/);
      expect(text).not.toContain("0 matching games");
    }
    g.request.minimum = 1;
    s.minimums = [];
    r.stages[0].excluded.minimum_or_keys = 4;
    g.matched.performances += 4;
    for (const text of statements())
      expect(text).not.toContain("0 matching games");
  },
);

it("retains the one supported opponent-filtered side without turning the missing side into a tie or zero", () => {
  const { r, s } = incomplete();
  s.opposed = true;
  s.team_ids = [1610612741];
  const plan = planStudy(r, undefined, names);
  const a = plan.answer;
  const card = render(
    <StudyHeadline
      result={r}
      plan={plan}
      style="Comparison"
      wording="unused"
    />,
  ).container;
  for (const el of [card, copyCard(card)]) {
    expect(el).toHaveTextContent(/North Park.*7\.3/);
    expect(el).toHaveTextContent(/No qualifying sample for East Lake/);
    expect(el).toHaveTextContent(/For CHI.*appeared on opposing teams/);
    expect(el).not.toHaveTextContent(/by 7|tie|0 matching|common scale/i);
  }
  expect(a.meetings?.shared).toBeUndefined();
  expect(a.gaps.size).toBe(0);
  expect(studyTarget(a, a.rows[0], "North Park")?.drill).toBe(0);
  expect(evidence(r, undefined, plan).wording).toMatch(
    /East Lake.*For CHI.*opposing/,
  );
  const cold = answerFor(r, undefined, { ...names, generation: "different" });
  expect(cold.absence?.notice).not.toContain("East Lake");
  expect(cold.absence?.notice).toContain("name unavailable");
  expect(cold.absence?.notice).not.toContain("Player 2");
  r.stages[0].excluded = { unresolved: 1 };
  expect(answerFor(r).absence).toBeUndefined();
});

it.each(["Classic", "Comparison", "Minimal", "Context"])(
  "leads with the observed games on a zero-attempt subset in %s",
  (style) => {
    const { g, r, s } = incomplete();
    delete g.request.period;
    delete s.period;
    g.request.metric = "ft_pct";
    g.request.calculation = "rate";
    g.request.steps = s.steps = [{ stat: "fta", max_value: 0 }];
    g.unit = "FT%";
    const y = g.rows[0];
    y.value = y.answer_value = null;
    Object.assign(y.sample, { average: null, numerator: 0, denominator: 0 });
    s.measures = ["ft_pct"];
    r.columns.ft_pct = {
      label: "FT%",
      unit: "fraction",
      precision: 2,
      dimension: "ft_pct",
    };
    const x = r.rows[0];
    x.values.ft_pct = null;
    x.rate_inputs = { ft_pct: [0, 0] };
    for (const result of [g, r]) {
      const a = answerFor(result, undefined, names);
      expect(a.absence?.missing).toBe("East Lake");
      expect(a.gaps.size).toBe(0);
      expect(a.comparable).toBeFalsy();
      const { container } = render(
        "view" in result ? (
          <StudyHeadline
            result={result}
            plan={planStudy(result, undefined, names)}
            style={style}
            wording=""
          />
        ) : (
          <GameHeadline result={result} style={style} />
        ),
      );
      for (const node of [container, copyCard(container)]) {
        expect(node).toHaveTextContent(/North Park.*8 games/i);
        expect(node).toHaveTextContent(/FT%.*no (free throw )?attempts/i);
        expect(node).toHaveTextContent(
          /No qualifying sample for East Lake.*No difference/i,
        );
        expect(node).not.toHaveTextContent(
          /undefined|0 of 0|0\.0%|0 matching/i,
        );
      }
    }
    x.values.total_fta = 12;
    y.sample.totals = { ...y.sample.totals, fta: 12 };
    for (const rec of [g, r])
      expect(answerFor(rec, undefined, names).noShots).toBeUndefined();
    delete x.values.total_fta;
    delete y.sample.totals.fta;
    x.rate_inputs = {};
    y.sample.denominator = null;
    for (const result of [g, r])
      expect(answerFor(result, undefined, names).absence).toBeUndefined();
  },
);
