import { it, expect } from "vitest";
import { render } from "@testing-library/react";
import { ranking } from "../../test/rankSamples";
import type { Formula } from "../../api/study";
import { planStudy } from "./presentation";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
import AnswerChart from "./AnswerChart";

function measured(venue = true) {
  const [, r] = ranking(),
    s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  delete s.rank;
  s.steps = [];
  s.measures = [];
  s.compute = [];
  s.player_ids = [203, 204];
  s.by = venue ? ["player", "venue"] : ["player"];
  r.stages[0].keys = s.by;
  delete r.columns.avg_pts;
  r.notes = [];
  r.note_info = [];
  r.rank_complete = r.stages[0].rank_complete = null;
  r.has_more = false;
  r.rows = r.rows.flatMap((x) =>
    (venue ? ["home", "away"] : [""]).map((k) => {
      const y = structuredClone(x);
      y.rank =
        y.tied =
        y.evidence.verified_rank =
        y.evidence.verified_tied =
        y.evidence.ties_complete =
        y.evidence.position_complete =
          null;
      y.values.games = 10;
      if (k) y.labels.venue = y.keys.venue = k;
      delete y.values.avg_pts;
      return y;
    }),
  );
  r.group_count = r.stages[0].groups = r.page_size = r.rows.length;
  const field = (
    key: string,
    unit: string,
    value: number,
    denominator?: string,
    formula?: Omit<Formula, "id">,
  ) => {
    if (formula) s.compute!.push({ id: key, ...formula });
    else s.measures.push(key);
    r.columns[key] = {
      unit,
      dimension: unit,
      precision: 4,
      label: key,
      denominator,
    };
    for (const x of r.rows) x.values[key] = value;
  };
  return { r, s, field };
}
function surfaces(r: ReturnType<typeof measured>["r"], pattern: RegExp) {
  const plan = planStudy(r);
  expect(plan.answer.layout).toBeTruthy();
  for (const style of ["Classic", "Comparison", "Minimal", "Context"]) {
    const root = render(
      <StudyHeadline plan={plan} result={r} wording="" style={style} />,
    ).container;
    for (const node of [root, copyCard(root)]) {
      expect(node).toHaveTextContent(pattern);
      expect(node).not.toHaveTextContent(
        /custom|groups|stages|undefined|arbitrary|sample of results/i,
      );
    }
  }
  const proof = evidence(r, undefined, plan);
  expect(proof.grid.columns.map((c) => c.name).join(" ")).toMatch(pattern);
  expect(
    render(<AnswerChart answer={plan.answer} />).container,
  ).toHaveTextContent(pattern);
  return plan.answer;
}
it("does not demote a ratio when a native total and an unfamiliar partition accompany it", () => {
  const { r, field } = measured();
  field("total_blk", "BLK", 23);
  field("total_pf", "PF", 15);
  field("total_ast", "AST", 32);
  field("custom", "BLK/PF", 23 / 15, "total_pf", {
    op: "ratio",
    args: ["total_blk", "total_pf"],
  });
  const a = surfaces(r, /BLK\/PF/);
  expect(a.grouped?.clusters).toHaveLength(2);
  expect(a.rows[0].values.custom.text).toBe("1.53");
});
it("retains the complete combination over the original clock and refuses a contradictory intermediate credit", () => {
  const { r, field } = measured();
  field("total_ast", "AST", 65);
  field("total_reb", "REB", 32);
  field("total_minutes", "min", 292.5);
  field("custom_x", "REB+AST", 97, undefined, {
    op: "sum",
    args: ["total_ast", "total_reb"],
  });
  field("custom_y", "REB+AST/min", 97 / 292.5, "total_minutes", {
    op: "per_minute",
    args: ["custom_x", "total_minutes"],
  });
  field("custom", "REB+AST/48 min", (97 / 292.5) * 48, "total_minutes", {
    op: "product",
    args: [48, "custom_y"],
  });
  const a = surfaces(r, /REB\+AST\/48 min/);
  expect(a.grouped?.clusters).toHaveLength(2);
  expect(a.rows[0].minuteBasis).toContain("292.5");
  for (const k of ["total_ast", "custom_x", "custom_y", "custom"]) {
    const bad = structuredClone(r);
    bad.rows[0].values[k] = 20;
    expect(planStudy(bad).answer.grouped, k).toBeUndefined();
  }
});
it.each([true, false])(
  "keeps formula operands in order with independent stats (grouped %s)",
  (grouped) => {
    const { r, field } = measured(grouped);
    field("avg_pts", "PTS/G", 19.7, "games");
    field("avg_margin", "PTS/G", 3.1, "games");
    field("avg_stl", "STL/G", 1.4, "games");
    field("custom", "PTS/G", 16.6, undefined, {
      op: "difference",
      args: ["avg_pts", "avg_margin"],
    });
    const a = surfaces(r, /PPG\s*−\s*Margin\/G/i);
    expect(a.measures[1].label).toBe("SPG");
    expect(a.rows[0].values.custom.text).toBe("16.6");
    r.rows[1].values.avg_margin = 6;
    const gaps = planStudy(r).answer.gaps;
    expect(gaps.has("custom")).toBe(false);
    if (!grouped) expect(gaps.get("avg_stl")?.delta).toBe(0);
  },
);

it("keeps separate ranking and support ratios in a multi-formula ranking", () => {
  const { r, s, field } = measured(false);
  delete s.player_ids;
  s.rank = { column: "custom", order: "desc", top: 2 };
  s.minimums = [{ stat: "fga", by: ["player"], minimum: 400 }];
  r.rank_complete = r.stages[0].rank_complete = true;
  field("total_fga", "FGA", 500);
  field("total_fg3a", "FG3A", 210);
  field("total_fg3m", "FG3M", 80);
  field("same", "fraction", 1, "total_fg3a", {
    op: "share",
    args: ["total_fg3a", "total_fg3a"],
  });
  field("custom", "FG3A/FGA", 210 / 500, "total_fga", {
    op: "ratio",
    args: ["total_fg3a", "total_fga"],
  });
  field("other", "FG3M/FG3A", 80 / 210, "total_fg3a", {
    op: "ratio",
    args: ["total_fg3m", "total_fg3a"],
  });
  for (const [i, x] of r.rows.entries()) {
    x.values.games = 40;
    x.rank = x.evidence.verified_rank = i + 1;
    x.tied = x.evidence.verified_tied = 1;
    x.evidence.position_complete = x.evidence.ties_complete = true;
    if (i) {
      x.values.total_fga = 550;
      x.values.custom = 210 / 550;
    }
  }
  r.stages[0].excluded = { below_cutoff: 50 };
  const plan = planStudy(r);
  const card = render(
    <StudyHeadline result={r} plan={plan} wording="" />,
  ).container;
  expect(plan.answer.layout).toBe("ranking");
  expect(card).toHaveTextContent(/Pat Moss.*0.42.*3PA\/FGA.*210 3PA.*500 FGA/);
  expect(card).toHaveTextContent(/0.38.*3PM\/3PA/);
  expect(card).not.toHaveTextContent(/custom|FG3/);
  expect(
    evidence(r, undefined, plan).grid.columns.map((c) => c.name),
  ).toContain("3PA share of 3PA");
  r.rows[0].values.total_fga = 590;
  expect(planStudy(r).answer.ranking).toBeUndefined();
});
it("keeps a requested margin column without featuring the equivalent formula twice", () => {
  const { r, field } = measured();
  field("avg_opp_pts", "PTS/G", 106, "games");
  field("avg_team_pts", "PTS/G", 111, "games");
  field("avg_margin", "PTS/G", 5, "games");
  field("avg_plus_minus", "±/G", 3, "games");
  field("custom", "PTS/G", 5, undefined, {
    op: "difference",
    args: ["avg_team_pts", "avg_opp_pts"],
  });
  const a = planStudy(r);
  expect(a.answer.listing?.featured?.map((m) => m.key)).toEqual([
    "custom",
    "avg_plus_minus",
  ]);
  expect(evidence(r, undefined, a).grid.columns.map((c) => c.name)).toContain(
    "Margin/G",
  );
});

it.each([true, false])(
  "distinguishes team margin and on-court plus/minus even inside another calculation (grouped %s)",
  (grouped) => {
    const { r, field } = measured(grouped);
    field("avg_pts", "PTS/G", 21.5, "games");
    field("avg_margin", "PTS/G", -3.5, "games");
    field("avg_plus_minus", "±/G", 2, "games");
    field("custom", "PTS/G", 25, undefined, {
      op: "difference",
      args: ["avg_pts", "avg_margin"],
    });
    field("another", "PTS/G", 25, undefined, {
      op: "difference",
      args: ["custom", 0],
    });
    const plan = planStudy(r),
      explanation =
        /[Mm]argin.*team.*final.*[Pp]lus.minus.*on the (floor|court)/;
    expect(evidence(r, undefined, plan).wording).toMatch(explanation);
    for (const style of ["Classic", "Comparison", "Context", "Minimal"]) {
      const node = render(
        <StudyHeadline result={r} plan={plan} wording="" style={style} />,
      ).container;
      for (const c of [node, copyCard(node)]) {
        expect(c).toHaveTextContent(explanation);
        expect(c).toHaveTextContent(/PPG.*Margin/);
        expect(c).not.toHaveTextContent(/custom|another/);
      }
    }
  },
);
it("does not infer scoring inputs from a formula named margin", () => {
  const { r, field } = measured(false);
  field("avg_ast", "AST/G", 5, "games");
  field("avg_margin", "AST/G", 5, undefined, {
    op: "difference",
    args: ["avg_ast", 0],
  });
  const node = render(<StudyHeadline result={r} wording="" />).container;
  expect(node).not.toHaveTextContent(
    /team.*final|plus.minus|on the (floor|court)/i,
  );
});

it("names the shared statistic and covers every requested split without depending on row order", () => {
  const { r, s, field } = measured();
  field("total_ast", "AST", 40);
  field("total_tov", "TOV", 21);
  field("custom", "AST/TOV", 40 / 21, "total_tov", {
    op: "ratio",
    args: ["total_ast", "total_tov"],
  });
  s.player_ids!.push(205);
  const third = r.rows.slice(-2).map((x) => structuredClone(x));
  for (const x of third) {
    x.keys.player = 205;
    x.labels.player = "Sam Hill";
  }
  r.rows.unshift(...third);
  r.group_count = r.stages[0].groups = r.page_size = r.rows.length;
  for (const x of r.rows) {
    if (x.keys.venue === "home") {
      x.values.total_ast = 48;
      x.values.custom = 48 / 21;
    }
  }
  const plan = planStudy(r);
  for (const style of ["Classic", "Context", "Minimal", "Comparison"]) {
    const body = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="" />,
    ).container;
    for (const card of [body, copyCard(body)]) {
      expect(card).toHaveTextContent(/assists per turnover by venue/i);
      expect(card).toHaveTextContent(
        /Sam Hill.*Home.*2\.29.*48\/21.*Road.*1\.9.*40\/21/,
      );
      if (style === "Classic")
        expect(card).toHaveTextContent(
          /All 3 players had more assists per turnover at home/i,
        );
    }
  }
  const home = third.find((x) => x.keys.venue === "home")!;
  home.values.total_ast = 40;
  home.values.custom = 40 / 21;
  expect(planStudy(r).answer.grouped?.summary).toBeUndefined();
});
