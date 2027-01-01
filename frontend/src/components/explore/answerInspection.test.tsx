import { exportSelection } from "../../lib/collection";
import { report } from "../../lib/resultExport";
import type { StudyResult } from "../../api/study";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { pair } from "../../test/answerSamples";
import { games } from "../../test/singleFixture";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import { answerFor } from "./answer";
import { evidence } from "./evidence";
import { copyCard } from "./snapshot";
import { planStudy } from "./presentation";

function drill(count = false) {
  const { game, study } = pair(count);
  const played = games.slice(0, 2).map((g, i) => ({
    ...g,
    player_id: 2,
    player_name: "East Lake",
    game_date: "2026-01-" + (19 - i),
    pts: count ? 34 : i ? 9 : 4,
    stats: {
      ...g.stats,
      pts: count ? 34 : i ? 9 : 4,
      minutes: 5 + 11 / 60,
      ...(!count && {
        period: "Q4",
        period_result: "L",
        team_pts: 25,
        opp_pts: 27,
        final_team_pts: 115,
        final_opp_pts: 112,
      }),
    },
  }));
  game.rows = [
    { ...game.rows[1], value: played, game_ids: played.map((g) => g.game_id) },
  ];
  study.rows = [study.rows[0]];
  game.drill = 1;
  study.drill = 0;
  game.page_size = study.page_size = 2;
  game.has_more = study.has_more = true;
  study.support = {
    count: 4,
    records: played.map((game) => ({
      game,
      stage: "base",
      links: [],
      context: {},
    })),
    links: [],
    linked_groups: 0,
  };
  return { game, study, played };
}

for (const count of [false, true]) {
  it.each(["Classic", "Context", "Comparison", "Minimal"])(
    "keeps the requested " +
      (count ? "count" : "period average") +
      " in full evidence and standalone exports on %s",
    (style) => {
      const { game, study } = drill(count);
      const p = planStudy(study);
      for (const r of [game, study]) {
        const studyFormat = "view" in r;
        const a = studyFormat ? p.answer : answerFor(r);
        const tree = studyFormat ? (
          <StudyHeadline result={study} wording="Base" style={style} plan={p} />
        ) : (
          <GameHeadline result={game} style={style} answer={a} />
        );
        const rendered = render(tree).container;
        for (const card of [rendered, copyCard(rendered)]) {
          expect(card).toHaveTextContent("East Lake");
          expect(card).toHaveTextContent(/4 games/i);
          expect(card).toHaveTextContent(
            count ? /30\+ PTS/i : /6\.3\s*PTS\s*\/\s*Q4/i,
          );
          expect(card).toHaveTextContent("2025–26 regular season");
          expect(card).not.toHaveTextContent(
            /2026-01|Behind the answer|Players 9|North Park|supporting records|2 games/i,
          );
        }
        expect(a.rows[0].drill).toBe(r.drill);
        const { grid, wording } = evidence(
          r,
          undefined,
          studyFormat ? p : undefined,
          undefined,
          a,
        );
        expect(wording).toContain("East Lake");
        expect(wording).not.toMatch(/North Park|Players 9/);
        expect(
          grid.columns.some((x) => x.name === "PTS" && x.featured),
        ).toEqual(true);
        expect(grid.columns.map((c) => c.name)).toEqual(
          expect.arrayContaining([
            "Date",
            "Opponent",
            count ? "Result" : "Final",
          ]),
        );
        expect(grid.rows).toHaveLength(2);
        expect(grid.rows[0]).toContain("Jan 19, 2026");
        expect(grid.rows[0]).toContain("W 115–112");
        expect(JSON.stringify(grid)).not.toMatch(
          /period_result|final_opp_pts|5\.183/,
        );
      }
    },
  );
}

it("never attaches an aggregate from another drill or replaces an uncertain population with a complete sample", () => {
  const { study, game } = drill();
  expect(answerFor(study).layout).toBe("inspection");
  expect(answerFor(game).layout).toBe("inspection");
  expect(answerFor({ ...game, complete: false }).layout).toBeUndefined();
  expect(
    answerFor({ ...study, membership_complete: false }).layout,
  ).toBeUndefined();
  expect(
    answerFor({ ...study, support: { ...study.support!, count: 2 } }).layout,
  ).toBeUndefined();
  const first = study.support!.records[0];
  first.game!.player_id = 7;
  expect(answerFor(study).layout).toBeUndefined();
  expect(answerFor(game).layout).toBeUndefined();
});
it("retains linked evidence when an action or a rating is the actual observation", () => {
  const { study } = drill();
  study.support!.records[0].stage = "elsewhere";
  expect(answerFor(study).layout).toBeUndefined();
});

it.each(["asc", "desc"] as const)(
  "keeps %s rank by games attached to an inspection with a secondary measure",
  (order) => {
    const { study } = drill(true);
    const s = study.request.stages[0];
    if (s.kind !== "games") throw Error();
    s.measures = ["games", "avg_minutes"];
    s.rank = { column: "games", order };
    study.columns.avg_minutes = {
      label: "Minutes per game",
      unit: "min/G",
      dimension: "min/G",
      precision: 2,
    };
    const row = study.rows[0];
    row.values.avg_minutes = 30.5;
    row.rank = 1;
    row.tied = 1;
    Object.assign(row.evidence, {
      position_complete: true,
      ties_complete: true,
      verified_rank: 1,
      verified_tied: 1,
    });
    const plan = answerFor(study);
    expect(plan.measures.map((c) => c.key)).toEqual(["games", "avg_minutes"]);
    expect(plan.inspection?.place).toMatch(
      order === "asc" ? /fewest games/i : /most games/i,
    );
    expect(plan.inspection?.standalone).toContain("30.5");
    expect(plan.inspection?.standalone).toContain("among 2 selected players");
    const el = render(
      <StudyHeadline result={study} style="Classic" wording="Ranking" />,
    ).container;
    expect(copyCard(el)).toHaveTextContent(
      order === "asc" ? /fewest games/i : /most games/i,
    );
    expect(el.textContent?.match(/4\s*games/gi)).toHaveLength(1);
  },
);

it.each(["quarter", "period result", "paired"])(
  "only identifies a selected %s behind its own games",
  (kind) => {
    const { study, played } = drill();
    const stage = study.request.stages[0];
    if (stage.kind !== "games") throw new Error();
    stage.by =
      kind === "quarter"
        ? ["player", "period"]
        : kind === "paired"
          ? ["period_result", "player", "outcome"]
          : ["period_result", "player"];
    study.stages[0].keys = stage.by;
    const keys = study.rows[0].keys;
    if (kind === "quarter") {
      stage.period = "quarters";
      keys.period = "Q4";
    } else {
      keys.period_result = "L";
      if (kind === "paired") {
        keys.outcome = "W";
        played.forEach((g) => {
          g.wl = "W";
        });
      }
    }
    study.note_info = [{ code: "one_game" }, null];
    study.notes = [
      "Some results use a single game.",
      "Missing evidence in another season.",
    ];
    const a = answerFor(study);
    expect(a.layout).toBe("inspection");
    expect(a.notices).toEqual([
      "Missing evidence in another season.",
      ...(kind === "quarter"
        ? []
        : ["Period results compare only points scored in Q4."]),
    ]);
    expect(a.inspection?.heading).toMatch(
      kind === "paired"
        ? /Q4 L.*Final W/
        : kind === "quarter"
          ? /Q4/
          : /Q4 lost/,
    );
    expect(a.inspection?.title).not.toContain("quarters Game");
    const g = played[0];
    if (kind === "quarter") g.stats.period = "Q1";
    else if (kind === "paired") g.wl = "L";
    else g.stats.period_result = "W";
    expect(answerFor(study).inspection).toBeUndefined();
  },
);

function teammatePage() {
  const { game } = drill(true);
  game.request = {
    ...game.request,
    calculation: "average",
    metric: "pts",
    steps: [{ wl: "W" }, { last: 8 }],
    player_ids: [2],
    split_by_player: 9,
    split_difference: "without_minus_with",
  };
  game.unit = "PPG";
  game.rows[0].sample.total = 121;
  game.identities = {
    players: [
      { id: 9, name: "North Park" },
      { id: 2, name: "East Lake" },
    ],
    teams: [],
  };
  Object.assign(game.rows[0], {
    group: { player: 2, presence: "without" },
    label: "East Lake · with",
    answer_value: 30.25,
  });
  return game;
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "binds presence evidence to its selected side on %s, regardless of the upstream row label",
  (style) => {
    const r = teammatePage();
    const a = answerFor(r);
    const el = render(
      <GameHeadline result={r} style={style} answer={a} />,
    ).container;
    for (const card of [el, copyCard(el)]) {
      expect(card).toHaveTextContent("East Lake");
      expect(card).toHaveTextContent("Without North Park");
      expect(card).toHaveTextContent(/30\.3\s*PPG/);
      expect(card).toHaveTextContent(/4 games/);
      expect(card).toHaveTextContent(/wins → last 8/i);
      expect(card).not.toHaveTextContent(
        /minus|with and without|East Lake · with\b|more|fewer/i,
      );
    }
    expect(a.inspection?.title).toContain("Without North Park");
    expect(a.gaps.size).toBe(0);
    const e = evidence(r, undefined, undefined, undefined, a);
    expect(e.wording).toContain("Without North Park");
    expect(e.wording).toContain("East Lake");
    expect(e.grid.rows).toHaveLength(2);
  },
);
it("does not promote a missing, ambiguous, or unbound side to selected evidence", () => {
  const r = teammatePage();
  const cases: Record<string, number | string>[] = [
    { player: 2 },
    { player: 2, presence: "other" },
    { player: 9, presence: "with" },
  ];
  for (const group of cases) {
    expect(
      answerFor({ ...r, rows: [{ ...r.rows[0], group }] }).inspection,
    ).toBeUndefined();
  }
  expect(
    answerFor({ ...r, request: { ...r.request, player_ids: [2, 9] } })
      .inspection,
  ).toBeUndefined();
  expect(answerFor({ ...r, complete: false }).inspection).toBeUndefined();
});

function timed(op: "ratio" | "per_minute", scale: number) {
  const { study: r } = drill(true);
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.measures = ["total_minutes", "total_pts", "total_ast"];
  s.compute = [];
  const x = r.rows[0];
  for (const [name, total, unit, alias] of [
    ["pts", 150, "PTS", "avg_reb"],
    ["ast", 42, "AST", "slots"],
  ] as const) {
    const input = "total_" + name;
    s.compute.push({ op, id: alias, args: [input, "total_minutes"] });
    x.values[input] = total;
    x.values[alias] = total / 192;
    r.columns[input] = { ...r.columns.games, label: input, unit };
    r.columns[alias] = {
      ...r.columns.games,
      unit: unit + "/min",
      label: "Rebounds",
      precision: 4,
      denominator: "total_minutes",
    };
    if (scale !== 1) {
      const key = "out_" + name;
      s.compute.push({ id: key, op: "product", args: [scale, alias] });
      x.values[key] = (total * scale) / 192;
      r.columns[key] = {
        ...r.columns[alias],
        unit: unit + "/" + scale + " min",
        precision: 3,
      };
    }
  }
  x.values.total_minutes = 192;
  r.columns.total_minutes = {
    ...r.columns.games,
    label: "Minutes",
    unit: "min",
  };
  return { r, s, x };
}
for (const op of ["ratio", "per_minute"] as const)
  it.each([1, 36, 48])(
    "preserves proven " +
      op +
      " outputs and box credits on an inspection at scale %i",
    (scale) => {
      const { r } = timed(op, scale);
      const p = planStudy(r);
      expect(p.answer.layout).toBe("inspection");
      expect(p.answer.inspection?.fields?.slice(0, 3)).toEqual([
        "pts",
        "ast",
        "minutes",
      ]);
      const title = scale === 1 ? "PTS/min" : "PTS/" + scale + " min";
      for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
        const v = render(
          <StudyHeadline plan={p} result={r} style={style} wording="ignored" />,
        ).container;
        for (const card of [v, copyCard(v)]) {
          expect(card).toHaveTextContent("East Lake");
          expect(card).toHaveTextContent("4 games");
          expect(card).toHaveTextContent("192 minutes");
          expect(card).toHaveTextContent(title);
          expect(card).toHaveTextContent(
            ["0.7813", "28.1", "37.5"][[1, 36, 48].indexOf(scale)],
          );
          expect(card).not.toHaveTextContent(
            /Players 9|Behind the answer|RPG|Rebounds|slots|2 games/i,
          );
        }
      }
      const { grid, wording } = evidence(r, undefined, p, undefined, p.answer);
      expect(wording).toContain(title);
      expect(grid.columns[3].name).toBe("PTS");
      expect(grid.columns[4].name).toBe("AST");
    },
  );

it("declines a mixed clock, unrelated formula, missing input or contradicted calculation", () => {
  for (const alter of [
    ({ x }: ReturnType<typeof timed>) => (x.values.total_pts = 151),
    ({ x }: ReturnType<typeof timed>) => (x.values.total_minutes = 0),
    ({ x }: ReturnType<typeof timed>) => (x.values.avg_reb = 0.78),
    ({ x }: ReturnType<typeof timed>) => (x.values.out_pts = 28.1),
    ({ s }: ReturnType<typeof timed>) => (s.compute![3].args = [48, "slots"]),
    ({ s }: ReturnType<typeof timed>) =>
      s.compute!.push({
        id: "unverified",
        op: "ratio",
        args: ["total_ast", "total_pts"],
      }),
    ({ r }: ReturnType<typeof timed>) =>
      (r.columns.out_pts.denominator = "games"),
    ({ x }: ReturnType<typeof timed>) =>
      x.evidence.uncertain_measures.push("total_minutes"),
  ]) {
    const a = timed("ratio", 36);
    alter(a);
    expect(answerFor(a.r).inspection).toBeUndefined();
  }
});

function project(r: StudyResult, depth: number) {
  Object.assign(r.stages[0], {
    kind: "games",
    parents: [],
    groups: 2,
    inputs: 2,
  });
  for (let i = 0; i < depth; i++) {
    const name = "step" + i;
    r.request.stages.push({ name, kind: "derive", source: r.view });
    r.stages.push({ ...r.stages[0], name, kind: "derive", parents: [r.view] });
    r.support!.links.unshift({
      stage: r.view,
      row: structuredClone(r.rows[0]),
    });
    r.support!.linked_groups++;
    r.view = name;
  }
  return r;
}

it.each([1, 3])(
  "retains the selected player, venue, result and requested order on page two through %i calculation steps",
  (depth) => {
    const { study } = drill();
    study.offset = 2;
    study.has_more = false;
    const derived = project(structuredClone(study), depth);
    const original = planStudy(study),
      plan = planStudy(derived);
    expect(original.answer.inspection).toBeDefined();
    expect(plan.answer.inspection?.standalone).toBe(
      original.answer.inspection!.standalone,
    );
    const card = render(
      <StudyHeadline
        result={derived}
        plan={plan}
        style="Classic"
        wording="ignored"
      />,
    ).container;
    expect(copyCard(card)).toHaveTextContent(
      /East Lake.*4 games.*6\.3\s*PTS\s*\/\s*Q4/,
    );
    expect(card).not.toHaveTextContent(/Players 9|Behind the answer/);
    const selected = exportSelection(derived, 1, 2);
    const graphic = evidence(selected, undefined, plan);
    const reference = evidence(
      exportSelection(study, 1, 2),
      undefined,
      original,
    );
    expect(graphic.wording).toBe(reference.wording);
    expect(graphic.grid).toEqual(reference.grid);
    expect(graphic.grid.rows).toHaveLength(1);
    expect(graphic.grid.rows[0]).toContain("W 115–112");
    const saved = JSON.parse(report(selected, "json")).result;
    expect(saved.support.links).toEqual(derived.support!.links);
    expect(saved.support.records).toEqual(derived.support!.records.slice(1));
    expect(saved.view).toBe(derived.view);
  },
);

it("validates every preceding group, individual game and calculation before adopting a projected inspection", () => {
  for (const change of [
    (r: StudyResult) => r.support!.links.pop(),
    (r: StudyResult) => (r.support!.links[0].row.values.avg_pts = 7),
    (r: StudyResult) => (r.support!.links[1].row.keys.player = 9),
    (r: StudyResult) => (r.support!.links[0].stage = "elsewhere"),
    (r: StudyResult) => (r.support!.records[0].stage = r.view),
    (r: StudyResult) => (r.support!.records[0].game!.player_id = 9),
    (r: StudyResult) => (r.support!.records[0].links = r.support!.links),
    (r: StudyResult) =>
      (r.request.stages[1].having = [{ column: "games", op: "ge", value: 2 }]),
    (r: StudyResult) => (r.stages[1].membership_complete = false),
  ]) {
    const r = project(drill().study, 2);
    change(r);
    expect(answerFor(r).inspection).toBeUndefined();
  }
  const { r, s } = timed("per_minute", 36);
  project(r, 1);
  expect(answerFor(r).inspection?.standalone).toContain("28.1 PTS/36 min");
  const step = r.request.stages[1];
  step.compute = s.compute;
  delete s.compute;
  for (const f of step.compute!) delete r.support!.links[0].row.values[f.id];
  expect(answerFor(r).inspection?.standalone).toContain("28.1 PTS/36 min");
  r.rows[0].values.out_pts = 28;
  expect(answerFor(r).inspection).toBeUndefined();
});

it.each(["average", "total", "rate"])(
  "inspects a per-36 scoring line with a separate %s from its actual sample",
  (basis) => {
    const { s, r, x } = timed("ratio", 36);
    let label = "AST/24 min";
    if (basis === "rate") {
      s.compute![3].args = [24, "slots"];
      x.values.out_ast = (42 * 24) / 192;
      r.columns.out_ast.unit = label;
    } else {
      s.compute = s.compute!.slice(0, 2);
      for (const key of ["slots", "out_ast"]) {
        delete r.columns[key];
        delete x.values[key];
      }
      label = "Total AST";
      if (basis === "average") {
        s.measures![2] = "avg_ast";
        r.columns.avg_ast = {
          ...r.columns.total_ast,
          unit: "AST/G",
          denominator: "games",
          label: "Assists per game",
        };
        x.values.avg_ast = 42 / 4;
        delete r.columns.total_ast;
        delete x.values.total_ast;
        label = "APG";
      }
    }
    const answer = answerFor(r);
    expect(answer.layout).toBe("inspection");
    expect(answer.inspection?.fields?.slice(0, 3)).toEqual([
      "pts",
      "ast",
      "minutes",
    ]);
    const el = render(
      <StudyHeadline result={r} style="Classic" wording="unrelated" />,
    ).container;
    for (const card of [el, copyCard(el)]) {
      expect(card).toHaveTextContent(/28\.1\s*PTS\/36 min/);
      expect(card).toHaveTextContent(label);
      expect(card).toHaveTextContent("192 minutes");
      expect(card).toHaveTextContent(/4 games/);
    }
    x.values.total_minutes = 0;
    expect(answerFor(r).inspection).toBeUndefined();
  },
);

function opponentLog() {
  const { game, study, played } = drill();
  const source = study.request.stages[0];
  if (source.kind !== "games") throw Error();
  const view = study.rows[0],
    row = game.rows[0];
  for (const entry of played) {
    entry.opponent_team_id = 1610612738;
    delete entry.stats.period;
    delete entry.stats.period_result;
  }
  source.player_ids = game.request.player_ids = [2];
  delete source.period;
  delete game.request.period;
  source.by = game.request.group_by = ["player", "opponent"];
  source.steps = game.request.steps = [{ venue: "away" }, { wl: "W" }];
  study.columns.avg_pts.unit = "PTS/G";
  game.unit = "PPG";
  row.group = view.keys = { player: 2, opponent: 1610612738 };
  view.labels.opponent = "BOS";
  Object.assign(row.sample, {
    players: 1,
    average: 25 / 4,
    totals: { pts: 25 },
  });
  return { game, study, source, row, view, played };
}

it("uses the selected opponent and all four appearances in Classic even when only two are visible", () => {
  const { game, study } = opponentLog();
  for (const r of [game, study]) {
    const a = answerFor(r);
    expect(a.inspection?.sentence).toBe(
      "East Lake averaged 6.3 points in 4 road wins during the 2025–26 regular season.",
    );
    const tree =
      "view" in r ? (
        <StudyHeadline result={r} style="Classic" wording="unrelated" />
      ) : (
        <GameHeadline result={r} answer={a} style="Classic" />
      );
    const el = render(tree).container;
    for (const card of [el, copyCard(el)])
      expect(card).toHaveTextContent(
        /East Lake.*vs BOS.*6\.3.*averaged 6\.3 points in 4 road wins/i,
      );
  }
});

it("keeps the selected attempt count and never pools the visible pair of games", () => {
  const { study, view, source, played } = opponentLog();
  source.measures = ["ft_pct"];
  study.columns.ft_pct = {
    ...study.columns.avg_pts,
    unit: "fraction",
    denominator: "total_fta",
  };
  delete study.columns.avg_pts;
  view.values.ft_pct = 13 / 17;
  delete view.values.avg_pts;
  view.rate_inputs.ft_pct = [13, 17];
  study.note_info = [{ code: "zero_attempts", key: "ft_pct" }, null];
  study.notes = [
    "FT% is undefined with zero attempts.",
    "Possible missing offensive rebounds.",
  ];
  const inspected = answerFor(study);
  expect(inspected.inspection?.notices).toEqual([
    "Possible missing offensive rebounds.",
  ]);
  expect(inspected.notes).toEqual(study.notes);
  expect(answerFor(study).inspection?.sentence).toMatch(
    /shot 76.5% from the line in 4 road wins/,
  );
  view.rate_inputs.ft_pct = [13, 18];
  expect(answerFor(study).inspection?.sentence ?? "").not.toMatch(/76.5%/);
  view.rate_inputs.ft_pct = [13, 17];
  played[0].opponent_team_id = 1610612751;
  expect(answerFor(study).inspection).toBeUndefined();
});
