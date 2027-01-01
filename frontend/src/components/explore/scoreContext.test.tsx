import { columnLabel } from "../../lib/studyDisplay";
import { describeRequest } from "../../lib/search";
import { teamFieldRank } from "./teamField";
import { render } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import { solo } from "../../test/answerSamples";
import { answerFor } from "./answer";
import { planStudy } from "./presentation";
import StudyHeadline from "./StudyHeadline";
import GameAnswer, { GameHeadline } from "../results/patterns/GameAnswer";
import { copyCard } from "./snapshot";
import { studyLog } from "./studyGames";
import { evidence } from "./evidence";
import { studyHeader } from "./studyCard";
import { plottedAverage, seriesFields, seriesTitle } from "./answerPlot";

it("keeps per-loss averages distinct from totals across player and team samples", () => {
  const c = { metric: "opp_pts", basis: "average" } as const;
  expect(teamFieldRank(c, "The West Stars", true, false, "road losses")).toBe(
    "The West Stars allowed the fewest points per road loss.",
  );
  expect(
    teamFieldRank({ ...c, basis: "total" }, "North", false, true, "losses"),
  ).toBe(
    "Across qualifying players, North’s team allowed the most points in losses.",
  );
});

function score(
  m: "opp_pts" | "margin" | "team_pts" | "rest" | "rest_advantage",
  total = false,
  quarter = false,
) {
  const { game, study, s } = solo(quarter, false);
  const name = (total ? "total_" : "avg_") + m;
  const calendar = m === "rest" || m === "rest_advantage";
  const v = calendar
    ? m === "rest"
      ? 1.375
      : -0.25
    : m === "margin"
      ? -13.25
      : 104.625;
  const value = total ? v * 8 : v;
  const unit = calendar
    ? total
      ? "days"
      : "days/G"
    : total
      ? "PTS"
      : quarter
        ? "PTS/Q"
        : "PTS/G";
  const row = game.rows[0],
    x = study.rows[0];
  s.steps = game.request.steps = [{ venue: "away" }];
  game.request.metric = m === "team_pts" ? "pts" : m;
  game.request.calculation = total ? "total" : "average";
  game.unit = "SCORE_FIELD";
  row.value = row.answer_value = value;
  row.sample.total = v * 8;
  delete study.columns.avg_pts;
  delete x.values.avg_pts;
  s.measures = [name];
  study.columns[name] = {
    dimension: unit,
    precision: 2,
    label: "Supporting scoreboard measurement",
    unit,
    ...(!total && { denominator: "games" }),
  };
  x.values[name] = value;
  return { game, study, s, name };
}
for (const m of ["opp_pts", "margin", "team_pts"] as const) {
  for (const [total, quarter] of [
    [false, false],
    [true, false],
    [false, true],
  ]) {
    it(
      "binds " + m + " to its actual owner and interval " + [total, quarter],
      () => {
        const { game, study, name } = score(m, total, quarter);
        const plan = planStudy(study);
        const a = plan.answer;
        const expected =
          m === "margin" ? "Margin" : m === "opp_pts" ? "Opp PTS" : "Team PTS";
        const label = total
          ? "Total " + expected
          : expected + (quarter ? " / Q4" : "/G");
        expect(a.layout).toBe("single");
        expect(a.measures[0]).toMatchObject({
          label,
          metric: m,
          basis: total ? "total" : "average",
        });
        for (const style of ["Minimal", "Context", "Comparison"] as const) {
          const owner =
            m === "margin"
              ? "Team scoring margin"
              : m === "opp_pts"
                ? "Team points allowed"
                : "Team scoring";
          const simple = render(
            <StudyHeadline
              result={study}
              plan={plan}
              style={style}
              wording="unused"
            />,
          ).container;
          expect(copyCard(simple)).toHaveTextContent(owner);
          expect(a.single?.standalone).toContain(owner);
          if (m !== "team_pts") {
            expect(
              render(<GameHeadline result={game} style={style} />).container,
            ).toHaveTextContent(owner);
          }
        }
        const views = [
          render(
            <StudyHeadline
              result={study}
              plan={plan}
              style="Classic"
              wording="unused"
            />,
          ).container,
        ];
        if (m !== "team_pts") {
          const g = answerFor(game);
          expect(g.measures[0].label).toBe(label);
          views.push(
            render(<GameHeadline result={game} style="Classic" />).container,
          );
        }
        for (const ui of views)
          for (const el of [ui, copyCard(ui)]) {
            expect(el).toHaveTextContent(label);
            expect(el).toHaveTextContent(/North Park/);
            expect(el).toHaveTextContent(/8 .*road games/i);
            expect(el).toHaveTextContent(
              m === "opp_pts"
                ? /allowed/i
                : m === "margin"
                  ? /point differential|scoring margin/i
                  : /team.*(scored|averaged)/i,
            );
            expect(el).not.toHaveTextContent(
              /averaged .*opponent points|_PTS|score_field|Supporting scoreboard/i,
            );
          }
        expect(studyHeader(study, name).label).toContain(label);
        expect(evidence(study, undefined, plan).wording).toContain(label);
        expect(studyLog(study, plan.story, a)?.evidenceFields?.[0]).toBe(m);
        if (!total) expect(plottedAverage(a, a.rows[0], m).unit).toBe(label);
      },
    );
  }
}
it("requires a source measure and a compatible unit, even when a formula looks like a score", () => {
  const { study, s, name } = score("opp_pts");
  const field = () => answerFor(study).measures[0]?.metric;
  study.columns[name].unit = "AST/G";
  expect(field()).not.toBe("opp_pts");
  study.columns[name].unit = "PTS/G";
  study.columns[name].denominator = "total_minutes";
  expect(field()).not.toBe("opp_pts");
  study.columns[name].denominator = "games";
  s.measures = ["games"];
  s.compute = [{ op: "product", args: ["games", 2], id: name }];
  expect(field()).not.toBe("opp_pts");
});

it.each(["margin", "opp_pts", "team_pts"] as const)(
  "keeps the same game credit across venue and player comparisons for %s",
  (m) => {
    const { study, s, name } = score(m);
    const x = study.rows[0];
    const y = structuredClone(x);
    y.values[name] = Number(x.values[name]) - 1;
    study.group_count = study.stages[0].groups = 2;
    study.rows = [x, y];
    s.steps = [];
    x.keys.venue = "home";
    x.labels.venue = "home";
    y.keys.venue = "away";
    y.labels.venue = "away";
    s.by = ["player", "venue"];
    study.stages[0].keys = s.by;
    function check() {
      const { container } = render(
        <StudyHeadline result={study} style="Classic" wording="unused" />,
      );
      expect(container).toHaveTextContent(
        m === "margin"
          ? /team.*scoring margin.*1\.0.*higher/
          : m === "opp_pts"
            ? /team allowed 1\.0 more point/
            : /team scored 1\.0 more point/,
      );
      expect(container).not.toHaveTextContent(
        /higher Opp PTS|more opponent points|more score margin/,
      );
    }
    check();
    s.by = ["player"];
    study.stages[0].keys = s.by;
    s.player_ids = [9, 2];
    y.keys = { player: 2 };
    y.labels = { player: "East Lake" };
    x.keys = { player: 9 };
    x.labels = { player: "North Park" };
    check();
  },
);

for (const metric of ["rest", "rest_advantage"] as const) {
  it.each([false, true])(
    "uses the team schedule for " + metric + " throughout, total %s",
    (total) => {
      const { game, study, name } = score(metric, total);
      const word = metric === "rest" ? "rest" : "rest edge";
      const label = (total ? "Total " : "Avg ") + word + " (days)";
      expect(studyHeader(study, name).label).toBe(label);
      for (const data of [game, study]) {
        const a = answerFor(data);
        expect(a.layout).toBe("single");
        expect(a.measures[0]).toMatchObject({
          basis: total ? "total" : "average",
          metric,
          label,
        });
        const el = render(
          "view" in data ? (
            <StudyHeadline result={study} style="Classic" wording="" />
          ) : (
            <GameHeadline result={game} style="Classic" />
          ),
        ).container;
        for (const view of [el, copyCard(el)]) {
          expect(view).toHaveTextContent(label);
          expect(view).toHaveTextContent(
            /North Park’s team.*days? of rest.*8 road games/,
          );
          expect(view).not.toHaveTextContent(
            /North Park averaged|REST_ADVANTAGE|days\/G/,
          );
        }
        expect(seriesFields([metric, "pts"], () => true)[0]).toBe(metric);
        expect(seriesTitle(metric, false)).toMatch(/rest/i);
        if (!total)
          expect(plottedAverage(a, a.rows[0], metric).unit).toBe(label);
      }
      expect(
        studyLog(study, planStudy(study).story, answerFor(study))?.fields[0],
      ).toBe(metric);
      study.columns[name].unit = "PTS/G";
      expect(answerFor(study).measures[0]?.metric).not.toBe(metric);
    },
  );
}

it.each(["rest", "rest_advantage"] as const)(
  "keeps %s on the game clock when Q4 participation selects the games",
  (m) => {
    const { game, study, name } = score(m, false, true);
    for (const r of [game, study]) {
      const a = answerFor(r);
      expect(a.layout).toBe("single");
      expect(a.measures[0]).toMatchObject({ basis: "average", metric: m });
      expect(a.measures[0].label).toMatch(/^Avg rest.*\(days\)$/);
      const card = render(
        "view" in r ? (
          <StudyHeadline result={study} style="Classic" wording="" />
        ) : (
          <GameHeadline result={game} style="Classic" />
        ),
      ).container;
      expect(card).toHaveTextContent(/quarter|Q4/i);
      expect(card).toHaveTextContent(/team.*days? of rest/);
      expect(card).not.toHaveTextContent(/days\/Q|REST_ADVANTAGE/);
    }
    study.columns[name].unit = "days/Q";
    expect(answerFor(study).measures[0]?.metric).not.toBe(m);
  },
);

function fullCredit(
  key: "final_margin" | "final_team_pts" | "final_opp_pts" | "game_pts",
) {
  const { game, study, s, name } = score("margin", false, true);
  const label = "avg_" + key;
  s.measures = [label];
  study.columns[label] = { ...study.columns[name], unit: "PTS/G" };
  study.rows[0].values[label] =
    key === "game_pts" ? 26 : key === "final_margin" ? -13.25 : 107;
  delete study.rows[0].values[name];
  delete study.columns[name];
  game.request.metric = "final_margin";
  return { game, study, s, label };
}

it.each([
  [
    "final_margin",
    "Final margin/G",
    /North Park’s team.*final scoring margin.*-13\.3 points/i,
  ],
  [
    "final_team_pts",
    "Full-game team PPG",
    /North Park’s team.*scored.*107.0.*full.game/i,
  ],
  [
    "final_opp_pts",
    "Full-game opp PPG",
    /North Park’s team.*allowed.*107.0.*full.game/i,
  ],
  ["game_pts", "Full-game PPG", /North Park averaged 26.0.*full.game/i],
] as const)(
  "keeps %s on the full-game clock when Q4 selected appearances",
  (key, title, sentence) => {
    const { game, study, s, label } = fullCredit(key);
    for (const r of key === "final_margin" ? [game, study] : [study]) {
      const a = answerFor(r);
      expect(a.layout).toBe("single");
      if (!("view" in r)) {
        expect(describeRequest(r.request)).not.toMatch(/Per period/);
        const table = evidence(r, undefined, undefined, undefined, a);
        expect(table.wording).toContain(title);
        expect(table.grid.columns.at(-1)?.name).toBe(title);
        expect(table.wording).not.toMatch(/FINAL_|SCORE_FIELD|Per period/);
      }
      expect(a.measures[0]).toMatchObject({
        label: title,
        metric: key,
        basis: "average",
      });
      expect(plottedAverage(a, a.rows[0], key).unit).toBe(title);
      expect(seriesFields([key, "pts"], () => true)[0]).toBe(key);
      expect(seriesTitle(key, false)).toMatch(/full.game|final/i);
      for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
        const view = render(
          "view" in r ? (
            <StudyHeadline result={r} wording="" style={style} />
          ) : (
            <GameHeadline result={r} style={style} />
          ),
        ).container;
        for (const el of [view, copyCard(view)]) {
          expect(el).toHaveTextContent(/Q4|4th quarter|fourth.quarter/i);
          expect(el).toHaveTextContent(/8 .*road game/i);
          expect(el).toHaveTextContent(title);
          expect(el).not.toHaveTextContent(
            /GAME_PTS|FINAL_|supporting scoreboard|fourth.quarter game margin|score_field/i,
          );
          if (style === "Classic") expect(el).toHaveTextContent(sentence);
        }
      }
    }
    const plan = planStudy(study);
    expect(studyLog(study, plan.story, plan.answer)?.fields[0]).toBe(key);
    expect(studyHeader(study, label).label).toBe(title);
    expect(evidence(study, undefined, plan).wording).toContain(title);
    study.columns[label].unit = "PTS/Q";
    expect(answerFor(study).measures[0]?.metric).not.toBe(key);
    study.columns[label].unit = "PTS/G";
    delete s.period;
    expect(answerFor(study).measures[0]?.metric).not.toBe(key);
  },
);
it.each(["abs_margin", "final_abs_margin"] as const)(
  "labels absolute %s separately from a net scoring margin",
  (key) => {
    const { game } = score("margin", false, true);
    game.request.metric = key;
    const row = game.rows[0];
    row.answer_value = row.value = 8.75;
    row.sample.total = 70;
    const a = answerFor(game);
    expect(a.measures[0].label).toBe(
      key === "abs_margin" ? "Gap / Q4" : "Final gap/G",
    );
    expect(seriesFields([key, "pts"], () => true)[0]).toBe(key);
    const card = render(
      <GameHeadline result={game} style="Classic" />,
    ).container;
    expect(card).toHaveTextContent(
      /North Park’s team.*(fourth.quarter|final) .*gap.*8.8 points/i,
    );
    expect(card).not.toHaveTextContent(
      /abs.margin|differential|net points|_MARGIN/i,
    );
    const header = render(
      <GameAnswer
        result={game}
        answer={a}
        tools={() => null}
        onOpen={vi.fn()}
        onPage={vi.fn()}
      />,
    ).container.querySelector("thead");
    expect(header).toHaveTextContent(/Total (Final )?(winning margin|gap)/i);
    expect(header).not.toHaveTextContent(/ABS.MARGIN|SCORE_FIELD/);
    const downloaded = evidence(game, undefined, undefined, undefined, a);
    expect(downloaded.grid.columns.at(-1)?.name).toBe(a.measures[0].label);
  },
);

it("uses the selected period and metric for sort labels even when a column title was changed", () => {
  const result = score("margin", false, true);
  expect(columnLabel(result.study, result.name)).toBe(
    "Scoring margin per quarter",
  );
  const { study, name, s } = score("rest", false, true);
  expect(columnLabel(study, name)).toBe("Days of rest per game");
  s.compute = [{ id: name, op: "sum", args: ["total_pts", "total_ast"] }];
  expect(columnLabel(study, name)).not.toBe("Days of rest per game");
});

function missingField(metric: "rest" | "rest_advantage", total = false) {
  const data = score(metric, total);
  const { s, study, name } = data;
  study.complete = false;
  const meta = study.stages[0];
  Object.assign(meta, {
    complete: false,
    kind: "games",
    parents: [],
    period: undefined,
    excluded: { unresolved: 0, minimum_or_keys: 0, calculated_filters: 0 },
  });
  const x = study.rows[0];
  x.values[name] = null;
  x.missing = [name];
  study.cutoff = "2026-04-12";
  study.note_info = [{ code: "missing_values" }];
  study.notes = [
    "Missing evidence is marked separately from zero or an undefined rate.",
  ];
  s.measures.push("avg_ast");
  x.values.avg_ast = 5.25;
  study.columns.avg_ast = {
    label: "Other",
    unit: "AST/G",
    dimension: "AST/G",
    precision: 2,
    denominator: "games",
  };
  return { ...data, x };
}

for (const metric of ["rest", "rest_advantage"] as const)
  it.each([true, false])(
    "separates a missing " +
      metric +
      " value from a missing game or an unknown rate, total %s",
    (total) => {
      const { study, s, x, name } = missingField(metric, total);
      for (const second of [false, true]) {
        if (second) {
          const other = structuredClone(x);
          other.keys.player = 2;
          other.labels.player = "East Lake";
          other.missing = [];
          other.values[name] = total ? 10 : 1.25;
          study.rows.unshift(other);
          s.player_ids = [9, 2];
          study.group_count = study.stages[0].groups = 2;
        }
        const plan = planStudy(study),
          a = plan.answer;
        expect(a.layout).toBe("provisional");
        expect(a.comparison).toBeUndefined();
        expect(a.provisional?.samples[0].x.id).toBe(9);
        for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
          const card = render(
            <StudyHeadline
              result={study}
              style={style}
              plan={plan}
              wording="ignored"
            />,
          ).container;
          for (const view of [card, copyCard(card)]) {
            expect(view).toHaveTextContent("North Park");
            expect(view).toHaveTextContent(/8 games/i);
            expect(view).toHaveTextContent(/Missing/i);
            expect(view).toHaveTextContent(/rest.*first game/i);
            expect(view).toHaveTextContent(/2025–26 regular season.*road/i);
            if (second) expect(view).toHaveTextContent(/East Lake/);
            if (style !== "Minimal")
              expect(view).toHaveTextContent(/5\.3\s*APG/);
            expect(view).not.toHaveTextContent(
              /Supporting scoreboard|Inputs|confirmed games only|excluded|2025-12-04|1 player|0\.0.*Avg rest/i,
            );
          }
        }
        const { grid, wording } = evidence(study, undefined, plan);
        expect(wording).toMatch(/rest.*first game/i);
        expect(
          grid.rows.find((r) => r[0] === "North Park")?.slice(1, 4),
        ).toEqual(["8", "Missing", "5.3"]);
        if (second)
          expect(grid.rows.find((r) => r[0] === "East Lake")?.[2]).toBe(
            total ? "10" : "1.3",
          );
      }
    },
  );

it("does not borrow the known membership wording for a missing game, uncertain number, formula or inconsistent input", () => {
  for (const change of [
    ({ x, name }: ReturnType<typeof missingField>) => (x.values[name] = 0),
    ({ x }: ReturnType<typeof missingField>) => (x.missing = []),
    ({ x }: ReturnType<typeof missingField>) => x.missing.push("unknown"),
    ({ x }: ReturnType<typeof missingField>) =>
      x.evidence.uncertain_measures.push("games"),
    ({ x }: ReturnType<typeof missingField>) => (x.values.avg_ast = null),
    ({ x }: ReturnType<typeof missingField>) =>
      (x.evidence.membership_complete = false),
    ({ study }: ReturnType<typeof missingField>) =>
      (study.stages[0].excluded.unresolved = 1),
    ({ study }: ReturnType<typeof missingField>) =>
      (study.membership_complete = false),
    ({ s }: ReturnType<typeof missingField>) =>
      (s.compute = [{ id: "extra", op: "ratio", args: ["avg_ast", "games"] }]),
  ]) {
    const data = missingField("rest");
    change(data);
    expect(answerFor(data.study).provisional).toBeUndefined();
  }
});
