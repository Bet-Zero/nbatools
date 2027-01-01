import { displayGap } from "../../lib/quantities";
import { sampleContrast } from "./sampleContrast";
import StudyAnswer from "../study/StudyAnswer";
import Inline from "./Inline";
import type { GameLogs } from "./useGameLogs";
import AnswerChart from "./AnswerChart";
import Chart from "./Chart";
import { localStudyPage } from "../../lib/collection";
import { conditionStat } from "./gameScope";
import { qualifications } from "./answerScope";
import { teamSubject } from "../../lib/studyTeams";
import { studyLog } from "./studyGames";

import PeriodHeadline from "./PeriodHeadline";
import { answerFor } from "./answer";
import { planSplit, planStudy } from "./presentation";
import SplitHeadline from "./SplitHeadline";
import { orderedGroups } from "../../lib/groupDisplay";
import { comparisonTable } from "./answerTable";
import { render, fireEvent } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { StudyResult } from "../../api/study";
import { pair, solo } from "../../test/answerSamples";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { BoardHeadline } from "./BoardHeadline";
import { requestedColumns } from "./boardColumns";

for (const source of ["game", "study"]) {
  for (const count of [false, true]) {
    it.each(["Classic", "Context", "Comparison", "Minimal"])(
      source +
        (count ? " count" : " period average") +
        " keeps the comparison and its basis on %s and its graphic",
      (style) => {
        const { game, study } = pair(count);
        if (!count) {
          const a = answerFor(source === "game" ? game : study);
          expect(a.gaps.get(a.measures[0].key)?.magnitude).toBe("1.0");
        }
        const { container } = render(
          source === "game" ? (
            <GameHeadline result={game} style={style} />
          ) : (
            <StudyHeadline result={study} style={style} wording="Comparison" />
          ),
        );
        for (const el of [container, copyCard(container)]) {
          expect(el).toHaveTextContent("North Park");
          expect(el).toHaveTextContent("East Lake");
          expect(el).toHaveTextContent(
            count ? /30/ : /Q4|fourth.quarter|4th quarter/i,
          );
          expect(el).toHaveTextContent(count ? /8 Games/ : /7\.3/);
          expect(el).toHaveTextContent(count ? /4 Games/ : /6\.3/);
          expect(el).toHaveTextContent(
            count
              ? /4 (?:more )?games|by 4\b/
              : /one more point in the fourth quarter/,
          );
          expect(el).not.toHaveTextContent(/6\.25|4\.00|2 groups|2 players/i);
        }
      },
    );
  }
}
it("explains a display-only mismatch even when the gap is part of a longer line", () => {
  const { game: r } = pair();
  r.request.period = undefined;
  r.request.analysis = {
    version: "1",
    measures: ["avg_pts", "avg_ast"],
    minimums: [],
    having: [],
    within: [],
  };
  const a = 461 / 70,
    b = 150 / 38;
  r.comparison = {
    first: 9,
    second: 2,
    relative: {},
    differences: { avg_pts: 2, avg_ast: a - b },
  };
  r.rows.forEach((row, i) => {
    row.sample.performances = row.sample.games = i ? 38 : 70;
    row.values = { avg_pts: i ? 20 : 22, avg_ast: i ? b : a };
    row.line = {
      pts: row.values.avg_pts,
      ast: row.values.avg_ast,
    } as typeof row.line;
  });
  const { container } = render(
    <BoardHeadline
      result={r}
      total={2}
      style="Comparison"
      columns={requestedColumns(r)}
      heading="Comparison"
    />,
  );
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(/6\.6/);
    expect(card).toHaveTextContent(/3\.9/);
    expect(card).toHaveTextContent(/2\.6/);
    expect(card).toHaveTextContent(/round/i);
  }
});

it.each([true, false])(
  "qualifies games and attempts on the subject before a venue split, per season only if grouped (%s)",
  (season) => {
    const { game, study, s } = solo(false, false);
    const by: NonNullable<typeof s.by> = season
      ? ["player", "season"]
      : ["player"];
    Object.assign(game.request, {
      end_season: "2026-27",
      metric: "fg_pct",
      calculation: "rate",
      group_by: [...by, "venue"],
      minimum: 20,
      min_attempts: 120,
    });
    Object.assign(s, {
      end_season: "2026-27",
      measures: ["fg_pct"],
      by: [...by, "venue"],
      minimums: [
        { by, stat: "games", minimum: 20 },
        { by, stat: "fga", minimum: 120 },
      ],
    });
    const at = season ? "per season" : "per player";
    for (const a of [answerFor(game), answerFor(study)]) {
      expect(qualifications(a)).toEqual([
        "Minimum 20 games " + at + " across all splits",
        "Minimum 120 field goal attempts " + at + " across all splits",
      ]);
      expect(a.floors.map((x) => x.by)).toEqual([by, by]);
    }
  },
);
it("qualifies the selected player's overall attempts independently of each home and road minimum", () => {
  const { game, study } = venue();
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  game.request.analysis!.minimums = s.minimums = [
    { by: ["player"], minimum: 20, stat: "fg3a" },
    { by: ["player", "venue"], minimum: 2, stat: "games" },
  ];
  for (const result of [game, study]) {
    const a = answerFor(result);
    const split = "Minimum 2 games per venue";
    const all = "Minimum 20 three-point attempts per player across all splits";
    expect(qualifications(a)).toEqual([all, split]);
    for (const style of ["Classic", "Context", "Minimal", "Comparison"]) {
      const card = render(
        "view" in result ? (
          <StudyHeadline result={result} style={style} wording="" />
        ) : (
          <GameHeadline result={result} style={style} />
        ),
      ).container;
      for (const el of [card, copyCard(card)]) {
        expect(el).toHaveTextContent(all);
        expect(el).toHaveTextContent(split);
      }
    }
  }
});
function venue() {
  const { game, study } = pair();
  const steps = [{ stat: "ast" as const, min_value: 5 }];
  const stage = study.request.stages[0];
  if (stage.kind !== "games") throw new Error("wrong source");
  for (const q of [game.request, stage])
    Object.assign(q, {
      period: undefined,
      season: "2023-24",
      end_season: "2025-26",
      steps,
      player_ids: [9],
    });
  stage.by = ["player", "venue"];
  game.request.group_by = ["player", "venue"];
  stage.measures = ["avg_pts", "avg_ast"];
  game.request.analysis = {
    version: "1",
    measures: ["avg_pts", "avg_ast"],
    within: [],
    having: [],
    minimums: [],
  };
  Object.assign(study.columns.avg_pts, {
    unit: "PTS/G",
    label: "Points per game",
  });
  study.columns.avg_ast = {
    label: "Assists per game",
    precision: 2,
    unit: "AST/G",
    dimension: "AST/G",
  };
  game.rows.forEach((row, i) => {
    const group = { player: 9, venue: i ? "home" : "away" };
    const values = { avg_pts: i ? 6.25 : 7.25, avg_ast: i ? 5.625 : 6.25 };
    Object.assign(row, {
      player_id: 9,
      player_name: "North Park",
      group,
      values,
      line: { pts: values.avg_pts, ast: values.avg_ast },
    });
    const peer = study.rows[1 - i];
    peer.keys = group;
    peer.labels = { player: "North Park", venue: group.venue };
    Object.assign(peer.values, values);
  });
  game.differences = { avg_pts: 1, avg_ast: 0.625 };
  return { game, study };
}

it.each(["Classic", "Minimal", "Comparison", "Context"])(
  "keeps multi-season splits with their conditions and margins in %s",
  (style) => {
    const { game, study } = venue();
    for (const el of [
      <SplitHeadline plan={planSplit(game)} card={style} />,
      <GameHeadline result={game} style={style} />,
      <StudyHeadline result={study} wording="Split" style={style} />,
    ]) {
      const { container } = render(el);
      for (const card of [container, copyCard(container)]) {
        for (const fact of [
          "North Park",
          "Home",
          "7.3",
          "6.3",
          "5.6",
          "PPG",
          "APG",
          style === "Classic" ? "one more point" : "1.0",
          "0.6",
        ])
          expect(card).toHaveTextContent(fact);
        expect(card).toHaveTextContent(/road|Away/i);
        expect(card).toHaveTextContent(/round/i);
        if (el.type !== SplitHeadline) {
          expect(card).toHaveTextContent(/2023–24 through 2025–26/);
          expect(card).toHaveTextContent("5+ AST");
        }
      }
    }
  },
);
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "uses the original operands and evidence with a sorted study table in %s",
  (style) => {
    const { study: r } = venue();
    r.page_size = 25;
    const page = localStudyPage(r, {
      generation: r.generation,
      request: r.request,
      view: r.view,
      order_by: "-avg_pts",
    })!;
    expect(page.rows.map((x) => x.drill_index)).toEqual([1, 0]);
    const before = answerFor(r),
      after = answerFor(page);
    expect(after.gaps.get("avg_pts")).toEqual(before.gaps.get("avg_pts"));
    expect(after.ordered.map((x) => x.drill)).toEqual([0, 1]);
    expect(after.ordered[0].row).toBe(page.rows[1]);
    const card = (data: StudyResult) =>
      render(<StudyHeadline result={data} style={style} wording="Study" />)
        .container;
    const a = card(r),
      b = card(page);
    expect(b.textContent).toEqual(a.textContent);
    expect(copyCard(b).textContent).toEqual(copyCard(a).textContent);
    const selected = comparisonTable(page, after)!;
    expect(selected.grid.rows.map((x) => x[0])).toEqual(["Road", "Home"]);
    const bad = structuredClone(page);
    bad.rows[1].drill_index = 7;
    expect(answerFor(bad).gaps.size).toBe(0);
    delete bad.rows[1].drill_index;
    expect(answerFor(bad).gaps.size).toBe(0);
  },
);
it("binds numbers, dates and evidence to the source row before ordering either comparison", () => {
  const { game, study } = pair();
  for (const [r, i] of [
    [game, 0],
    [study, 1],
  ] as const) {
    const a = answerFor(r);
    expect(a.purpose).toBe("comparison");
    expect(a.ordered[0]).toMatchObject({
      id: 9,
      name: "North Park",
      games: 8,
      drill: i,
      dates: ["2025-12-04", "2026-01-19"],
    });
    expect(a.ordered[0].row).toBe(r.rows[i]);
    expect(a.ordered[0].values[a.measures[0].key]).toMatchObject({
      raw: 58 / 8,
      text: "7.3",
    });
    expect(a.gaps.get(a.measures[0].key)?.delta).toBe(1);
    expect(a.ordered[0].ids).toBe(
      r === game ? game.rows[0].game_ids : undefined,
    );
  }
});
it("declines gaps from a page, conflicting identity, missing reading or uncertain sample", () => {
  const { study } = pair();
  for (const invalid of [
    { complete: false },
    { group_count: 3 },
    { has_more: true },
    { rows: [study.rows[0], study.rows[0]] },
    { generation: "" },
    { membership_complete: false },
    { drill: 0 },
  ]) {
    expect(answerFor({ ...study, ...invalid }).gaps.size).toBe(0);
  }
  study.rows[0].evidence.uncertain_measures = ["avg_pts"];
  expect(answerFor(study).gaps.size).toBe(0);
  study.rows[0].evidence.uncertain_measures = [];
  study.rows[1].values.avg_pts = null;
  expect(answerFor(study).gaps.size).toBe(0);
});

it("uses aggregate club evidence, independent of how many games arrived", () => {
  const { study } = pair();
  const row = study.rows[0];
  const appearance = {
    game: { player_id: 2, team_id: 1610612754, team_abbr: "IND" },
  };
  for (const n of [0, 1, 4, 50, 51]) {
    const source = {
      ...study,
      page_size: n,
      support: {
        count: 4,
        records: Array(n).fill(appearance),
        links: [],
        linked_groups: 0,
      },
    };
    expect(answerFor(source).rows[0].art).toMatchObject({
      person: 2,
      team: undefined,
    });
  }
  row.context = { team_id: 1610612754, team_abbr: "IND" };
  expect(answerFor(study).rows[0].art).toEqual({
    season: "2025-26",
    person: 2,
    team: "IND",
    teamId: 1610612754,
  });
  row.context.team_abbr = "BOS";
  expect(answerFor(study).rows[0].art.team).toBeUndefined();
  row.context.team_id = 1610612738;
  expect(answerFor(study).rows[0].art.team).toBe("BOS");
});
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "shows full-game filters before a period verdict and resolves a tiny gap straddling a rounding boundary in %s",
  (style) => {
    const { game, study } = pair();
    const s = study.request.stages[0];
    if (s.kind !== "games") throw Error();
    s.steps = game.request.steps = [{ wl: "W" }];
    // 603/23 vs 105/4. At tenths 26.2 and 26.3 would obscure a .03 gap.
    const v = 603 / 23;
    for (const [i, row] of game.rows.entries()) {
      row.value = row.answer_value = i ? 26.25 : v;
      row.sample.total = i ? 105 : 603;
      row.sample.games = row.sample.performances = i ? 4 : 23;
      row.game_ids = Array.from({ length: i ? 4 : 23 }, (_, n) =>
        String(n + 1),
      );
      study.rows[1 - i].values.avg_pts = row.value;
      study.rows[1 - i].values.games = i ? 4 : 23;
    }
    game.qualified.performances = game.matched.performances = 27;
    for (const result of [game, study]) {
      const a = answerFor(result),
        key = a.measures[0].key;
      const el = render(
        "view" in result ? (
          <StudyHeadline result={result} style={style} wording="" />
        ) : (
          <GameHeadline result={result} style={style} />
        ),
      ).container;
      for (const card of [el, copyCard(el)])
        expect(card).toHaveTextContent(
          /full-game wins.*North Park.*26\.22.*East Lake.*26\.25/i,
        );
      expect(a.gaps.get(key)?.delta).toBeCloseTo(v - 26.25, 10);
      expect(a.gaps.get(key)?.rounding).toBe(false);
      expect(a.ordered.map((x) => x.values[key].text)).toEqual([
        "26.22",
        "26.25",
      ]);
    }
  },
);
it("retains tiny gaps, true ties and whole counts in their own units", () => {
  const { study } = pair();
  const change = (n: number) => {
    study.rows[0].values.avg_pts = n;
    return answerFor(study).gaps.get("avg_pts");
  };
  expect(change(7.25)).toMatchObject({ signed: "Tie" });
  expect(change(7.251)).toMatchObject({ signed: "−<0.01" });
  expect(answerFor(pair(true).study).gaps.get("games")?.signed).toBe("+4");
});

it("orders the table and selected graphics by identity while retaining original drills", () => {
  const { study } = pair();
  const page = orderedGroups(study) as StudyResult;
  expect(page.rows.map((x) => x.keys.player)).toEqual([9, 2]);
  const a = answerFor(study);
  expect(a.ordered.map((x) => x.drill)).toEqual([1, 0]);
  const subset = { ...page, rows: [page.rows[0]] };
  const file = comparisonTable(subset, a);
  expect(file?.grid.rows).toHaveLength(1);
  expect(file?.grid.rows[0].slice(0, 3)).toEqual(["North Park", "8", "7.3"]);
  expect(comparisonTable({ ...subset, generation: "next" }, a)).toBeUndefined();
  for (const change of [
    { cutoff: "2010-06-14" },
    { view: "another" },
    { drill: 0 },
    { request: structuredClone(subset.request) },
  ]) {
    expect(comparisonTable({ ...subset, ...change }, a)).toBeUndefined();
  }
  const other = structuredClone(subset.rows[0]);
  other.drill_index = 1;
  expect(comparisonTable({ ...subset, rows: [other] }, a)).toBeUndefined();
  expect(orderedGroups({ ...study, order_by: "avg_pts" }).rows).toBe(
    study.rows,
  );
});
it("does not present a definitive gap without a denominator or verified population", () => {
  const { game } = pair();
  Object.assign(game.request, {
    metric: "fg_pct",
    period: null,
    calculation: "rate",
  });
  game.comparison = {
    first: 9,
    second: 2,
    relative: {},
    differences: { primary: 0.01 },
  };
  game.rows.forEach((row, i) => {
    row.value = row.answer_value = i ? 0.49 : 0.5;
    Object.assign(row.sample, { numerator: i ? 49 : 50, denominator: 100 });
  });
  expect(answerFor(game).gaps.get("primary")).toMatchObject({
    delta: 0.01,
    unit: "percentage points",
  });
  for (const denominator of [null, 0, undefined]) {
    game.rows[0].sample.denominator = denominator;
    expect(answerFor(game).gaps.size).toBe(0);
  }
  game.rows[0].sample.denominator = 100;
  game.rows[0].evidence!.missing = ["fg_pct"];
  expect(answerFor(game).gaps.size).toBe(0);
  game.rows[0].evidence!.missing = [];
  game.rows[0].evidence!.sample_complete = false;
  expect(answerFor(game).gaps.size).toBe(0);
});
it("rejects unknown or repeated split keys even with supplied multi-measure differences", () => {
  const { game } = venue();
  game.rows[0].group!.venue = "unknown";
  expect(answerFor(game).gaps.size).toBe(0);
  game.rows[0].group!.venue = "home";
  expect(answerFor(game).gaps.size).toBe(0);
});

for (const period of [true, false]) {
  it.each(["Classic", "Context", "Minimal", "Comparison"])(
    "uses one player's " +
      (period ? "fourth-quarter" : "full-game") +
      " sample and a checked log on %s",
    (style) => {
      const { study, game } = solo(period, !period);
      const plan = planStudy(study);
      const target = studyLog(study, plan.story, plan.answer);
      expect(target).toMatchObject({
        id: 9,
        total: 8,
        label: "North Park",
        fields: expect.arrayContaining(["pts"]),
      });
      expect(target?.fields[0]).toBe("pts");
      for (const element of [
        <StudyHeadline style={style} result={study} wording="Answer" />,
        period ? (
          <PeriodHeadline style={style} result={game} />
        ) : (
          <BoardHeadline
            style={style}
            result={game}
            heading="Answer"
            columns={requestedColumns(game)}
            total={1}
          />
        ),
      ]) {
        const ui = render(element).container;
        for (const el of [ui, copyCard(ui)]) {
          expect(el).toHaveTextContent("North Park");
          expect(el).toHaveTextContent(period ? "7.3 PTS / Q4" : "7.3 PPG");
          expect(el).toHaveTextContent(period ? /8 games/ : /8 wins/i);
          expect(el).toHaveTextContent(
            period
              ? /4th quarter|fourth-quarter/i
              : /5\+ AST|at least 5 assists/i,
          );
          expect(el).toHaveTextContent("2025–26");
          expect(el).not.toHaveTextContent(
            /1 player|1 group|per quarter.*first date/i,
          );
          if (style === "Classic")
            expect(el).toHaveTextContent(/North Park averaged 7\.3/);
        }
      }
    },
  );
}
it("keeps multi-stat sentence, first measure and exact attempts consistent on either provider", () => {
  const { study, game, s } = solo(false, true);
  game.request.analysis = {
    version: "1",
    measures: ["avg_pts", "avg_ast", "fg_pct"],
    minimums: [],
    within: [],
    having: [],
  };
  s.measures = [...game.request.analysis.measures];
  for (const k of ["avg_ast", "fg_pct"])
    study.columns[k] = {
      ...study.columns.avg_pts,
      label: k,
      unit: k === "avg_ast" ? "AST/G" : "fraction",
    };
  const more = { avg_ast: 7.5, fg_pct: 4 / 9 };
  Object.assign(study.rows[0].values, more);
  study.rows[0].rate_inputs.fg_pct = [20, 45];
  Object.assign(game.rows[0], {
    line: { pts: 7.25, ast: 7.5, fg_pct: 4 / 9 },
    values: { avg_pts: 7.25, ...more },
    rate_inputs: { fg_pct: [20, 45] },
  });
  for (const element of [
    <StudyHeadline result={study} wording="Answer" style="Classic" />,
    <BoardHeadline
      style="Classic"
      result={game}
      heading="Answer"
      columns={requestedColumns(game)}
      total={1}
    />,
  ]) {
    const card = render(element).container;
    expect(card).toHaveTextContent("7.3 PPG");
    expect(card).toHaveTextContent("7.5 APG");
    expect(card).toHaveTextContent("44.4% FG%");
    expect(card).toHaveTextContent("20 FGM / 45 FGA");
    expect(card).toHaveTextContent(
      /averaged 7\.3 points and 7\.5 assists while shooting 44\.4% from the field/,
    );
  }
});

it.each(["ratio", "per_minute"] as const)(
  "recognizes a scaled %s by its actual minute denominator",
  (op) => {
    const { study, s } = solo(false, false);
    s.measures = ["total_ast", "total_minutes"];
    s.compute = [
      { id: "raw", op, args: ["total_ast", "total_minutes"] },
      { id: "line", op: "product", args: ["raw", 48] },
    ];
    const defs = {
      total_ast: "AST",
      total_minutes: "min",
      raw: "AST/min",
      line: "AST/48 min",
    };
    for (const [k, unit] of Object.entries(defs))
      study.columns[k] = {
        ...study.columns.avg_pts,
        label: "arbitrary",
        unit,
        precision: 3,
        denominator: "total_minutes",
      };
    Object.assign(study.rows[0].values, {
      total_ast: 29,
      total_minutes: 211,
      raw: 29 / 211,
      line: (29 * 48) / 211,
    });
    const a = answerFor(study);
    expect(a.single?.readings).toEqual([
      expect.objectContaining({ value: "6.6", unit: "AST/48 min" }),
    ]);
    expect(a.single?.figure).toBe("6.6 assists per 48 minutes");
    s.compute[0].args = ["total_ast", "total_pts"];
    expect(answerFor(study).single).toBeUndefined();
  },
);
it("distinguishes a player with no attempts, a team restriction and a positive ceiling", () => {
  for (const [step, tag] of [
    [{ stat: "tov", max_value: 0 }, "No turnovers"],
    [{ stat: "stl", min_value: 0, max_value: 0 }, "No steals"],
    [{ stat: "plus_minus", max_value: 0 }, "± ≤0"],
    [{ stat: "tov", strict_max: true, max_value: 0 }, "<0 TOV"],
    [{ stat: "fga", max_value: 0 }, "No field goal attempts"],
    [
      { stat: "fta", max_value: 0, owner: "team" },
      "No team free throw attempts",
    ],
    [{ stat: "fga", max_value: 2 }, "≤2 FGA"],
  ] as const)
    expect(conditionStat(step).tag).toBe(tag);
  expect(conditionStat({ stat: "fga", max_value: 1 }).words).toBe(
    "at most 1 field goal attempt",
  );
  expect(conditionStat({ stat: "fta", min_value: 1 }).words).toBe(
    "at least 1 free throw attempt",
  );
  expect(conditionStat({ stat: "fga", max_value: 2 }).words).toBe(
    "at most 2 field goal attempts",
  );
});
it("binds supplemental condition names only to this edition and uses verified franchise aliases", () => {
  const { study, s } = solo(false, false);
  s.steps = [{ player_id: 781, state: "without" }];
  const names = {
    generation: "edition",
    players: [{ id: 781, name: "East Nook" }],
    teams: [],
  };
  expect(answerFor(study, undefined, names).single?.end).toContain(
    "without East Nook",
  );
  const conflict = answerFor(study, undefined, {
    ...names,
    players: [...names.players, { id: 781, name: "Other" }],
  });
  expect(conflict.single?.end).toContain("without the selected teammate");
  const missing = answerFor(study, undefined, {
    ...names,
    generation: "another",
  }).single;
  expect(missing?.end).toContain("without the selected teammate");
  expect(missing?.conditions).toMatch(/player name unavailable/i);
  expect(missing?.conditions).not.toMatch(/781|East Nook/);
  expect(missing?.end).not.toContain("East Nook");
  s.steps = [];
  s.season = "2007-08";
  s.end_season = "2011-12";
  s.opponent_ids = [1610612760];
  expect(answerFor(study).single?.end).toContain("against SEA/OKC");
});
it("keeps three shooting statistics in the requested order before box inputs", () => {
  const { study, s } = solo(false, true);
  s.measures = ["fg3_pct", "ft_pct", "fg_pct"];
  const target = studyLog(study, undefined, answerFor(study))!;
  expect(target.fields.slice(0, 3)).toEqual(s.measures);
  expect(target.fields).toEqual(
    expect.arrayContaining(["fg3m", "fg3a", "ftm", "fta", "fgm", "fga"]),
  );
});

// The source may place neutral first, last or between the home and road
// rows. It belongs in the evidence but never in either side of the gap.
function threeVenues() {
  const { game, study } = venue();
  const stage = study.request.stages[0];
  if (stage.kind !== "games") throw new Error("expected games");
  Object.assign(game.request, {
    analysis: undefined,
    metric: "fg3_pct",
    calculation: "rate",
  });
  game.unit = "3P%";
  game.differences = undefined;
  stage.measures = ["fg3_pct"];
  study.columns.fg3_pct = {
    unit: "fraction",
    label: "3P%",
    dimension: "fg3_pct",
    precision: 2,
    denominator: "fg3a",
  };
  const rows = [
    ["neutral", 5, 8],
    ["away", 50, 100],
    ["home", 77, 140],
  ] as const;
  game.rows = rows.map(([venue, m, n]) => ({
    ...game.rows[0],
    group: { player: 9, venue },
    sample: { ...game.rows[0].sample, numerator: m, denominator: n },
    value: m / n,
    answer_value: m / n,
  }));
  study.rows = rows
    .map(([venue, m, n]) => ({
      ...study.rows[0],
      keys: { player: 9, venue },
      labels: { player: "North Park", venue },
      values: { games: 8, fg3_pct: m / n },
      rate_inputs: { fg3_pct: [m, n] as [number, number] },
    }))
    .reverse();
  study.group_count = game.group_count = 3;
  return { game, study };
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "compares home to road and identifies neutral shots separately in %s",
  (style) => {
    const { game, study } = threeVenues();
    for (const el of [
      <GameHeadline result={game} style={style} />,
      <StudyHeadline result={study} wording="Other" style={style} />,
    ]) {
      const { container } = render(el);
      for (const card of [container, copyCard(container)]) {
        expect(card).toHaveTextContent(/home.+55\.0%/i);
        expect(card).toHaveTextContent(/road.+50\.0%/i);
        expect(card).toHaveTextContent(
          /5\.0 percentage points higher at home than on the road/i,
        );
        expect(card).toHaveTextContent(/neutral.+62\.5%/i);
        expect(card).toHaveTextContent(/77 3PM \/ 140 3PA/);
        expect(card).toHaveTextContent(/5 3PM \/ 8 3PA/);
      }
    }
  },
);
it("keeps the neutral drill reference and rejects conflicting or incomplete venues", () => {
  const { game, study } = threeVenues();
  for (const r of [game, study]) {
    const a = answerFor(r);
    const neutral = a.ordered.find((x) => x.groups.venue === "neutral")!;
    expect(neutral.drill).toBe(r.rows.findIndex((x) => x === neutral.row));
    expect(a.gaps.get(a.measures[0].key)?.magnitude).toBe("5.0");
    expect(answerFor({ ...r, has_more: true }).gaps.size).toBe(0);
    expect(answerFor({ ...r, complete: false }).gaps.size).toBe(0);
    neutral.groups.venue = "away";
    expect(answerFor(r).gaps.size).toBe(0);
  }
});

it("only expands a team label for a verified pairing in a known season", () => {
  const scope = venue().study.request.stages[0];
  if (scope.kind !== "games") throw new Error();
  expect(teamSubject(1610612741, "CHI", scope)).toBe("Chicago Bulls");
  expect(teamSubject(1610612741, "CLE", scope)).toBe("CLE");
  expect(teamSubject(1610612766, "CHA", { ...scope, season: "2006-07" })).toBe(
    "CHA",
  );
  expect(
    teamSubject(1610612741, "CHI", { ...scope, end_season: "2027-28" }),
  ).toBe("CHI");
});

it.each(["Classic", "Minimal", "Comparison", "Context"])(
  "labels game counts without treating a whole number as a rate in %s",
  (style) => {
    const { game: g, study: s } = pair(true);
    for (const r of [g, s]) {
      const { container } = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" style={style} />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      );
      expect(container).not.toHaveTextContent("0.0 to 8.0");
      if (style === "Comparison") expect(container).toHaveTextContent("0 to 8");
    }
  },
);
it.each(["count", "period"])(
  "uses complete raw values for a %s split without a server comparison",
  (mode) => {
    const { game, study } = venue();
    const stage = study.request.stages[0];
    if (stage.kind !== "games") throw Error();
    game.differences = undefined;
    game.request.analysis = undefined;
    if (mode === "count") {
      stage.measures = ["games"];
      game.request.calculation = "count";
      game.unit = "games";
      game.rows.forEach((r) => {
        r.value = r.answer_value = r.sample.performances;
      });
    } else {
      stage.period = game.request.period = "Q4";
      stage.measures = ["avg_pts"];
      study.columns.avg_pts.unit = "PTS/Q";
      game.unit = "PTS / Q4";
    }
    for (const r of [game, study]) {
      const a = answerFor(r);
      const gap = a.gaps.get(a.measures[0].key);
      expect(Math.abs(gap!.delta)).toBe(mode === "count" ? 4 : 1);
      const { container } = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" />
        ) : (
          <GameHeadline result={r} />
        ),
      );
      for (const v of [container, copyCard(container)]) {
        if (mode === "count") {
          expect(v).toHaveTextContent(/4 more games on the road/i);
          expect(v).not.toHaveTextContent(/8 games ?8 games|Games was/i);
        } else {
          expect(v).toHaveTextContent(/one more point in the fourth quarter/i);
          // Fewer games than the season split needs its reason here too.
          expect(v).toHaveTextContent(/only games with participation/i);
        }
      }
      expect(answerFor({ ...r, complete: false }).gaps.size).toBe(0);
    }
    game.differences = {};
    expect(answerFor(game).gaps.size).toBe(0);
  },
);

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "reports the sole eligible side of a requested breakdown without inventing a peer in %s",
  (style) => {
    const { game, study, s } = solo(false, false);
    game.request.group_by = s.by = ["player", "role"];
    game.rows[0].group = study.rows[0].keys = { player: 9, role: "starter" };
    study.rows[0].labels.role = "starter";
    for (const r of [game, study]) {
      const a = answerFor(r);
      expect(a.layout).toBe("dimension");
      expect(a.gaps.size).toBe(0);
      const { container } = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" style={style} />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      );
      for (const v of [container, copyCard(container)]) {
        expect(v).toHaveTextContent("North Park");
        expect(v).toHaveTextContent(/Starts.*8 games.*7\.3/i);
        expect(v).toHaveTextContent(/no qualifying bench/i);
        expect(v).not.toHaveTextContent(/0 games|0\.0 PPG|1 group|Tie/i);
      }
      expect(comparisonTable(r, a)?.wording).toMatch(/no qualifying bench/i);
      expect(render(<AnswerChart answer={a} />).container).toHaveTextContent(
        /no qualifying bench/i,
      );
      expect(answerFor({ ...r, complete: false }).layout).toBeUndefined();
    }
  },
);

for (const count of [false, true]) {
  it(
    "distinguishes a true tie from matching display values across more than two subjects (" +
      (count ? "counts" : "periods") +
      ")",
    () => {
      const { game, study } = pair(count);
      game.request.player_ids!.push(106);
      const x = game.rows[0],
        y = study.rows[1];
      const id = { player: 106 };
      const name = "Side Post";
      const raw = count ? 8 : 7.26;
      game.rows.push({
        ...x,
        player_id: 106,
        player_name: name,
        group: id,
        label: name,
        value: raw,
        answer_value: raw,
        sample: {
          ...x.sample,
          total: count ? 256 : 726,
          ...(!count && { games: 100, performances: 100 }),
        },
      });
      study.rows.push({
        ...y,
        keys: id,
        labels: { player: name },
        values: { ...y.values, ...(!count && { avg_pts: raw, games: 100 }) },
      });
      game.group_count = study.group_count = 3;
      for (const tree of [
        <StudyHeadline result={study} wording="Comparison" />,
        <GameHeadline result={game} style="Classic" />,
      ]) {
        const root = render(tree).container;
        for (const el of [root, copyCard(root)]) {
          expect(el).not.toHaveTextContent(/highest Games/);
          if (count)
            expect(el).toHaveTextContent(
              /Park and Post tied for the most games with at least 30 points \(8 each\)/i,
            );
          else {
            expect(el).toHaveTextContent(/Post led/);
            expect(el).toHaveTextContent(/unrounded|7.26/);
          }
        }
      }
    },
  );
}

function outcomeSplit(key: "games" | "wins" | "losses", scalar: boolean) {
  const { game, study } = venue();
  const stage = study.request.stages[0];
  if (stage.kind !== "games") throw Error();
  Object.assign(game.request, {
    calculation: key === "games" ? "count" : key,
    metric: key === "games" ? "pts" : "win_pct",
    analysis: scalar
      ? undefined
      : { ...game.request.analysis, measures: [key] },
  });
  game.unit = key;
  stage.measures = [key];
  Object.assign(study.columns, {
    [key]: { label: key, unit: key, precision: 0 },
  });
  game.rows.forEach((row, i) => {
    const wins = i ? 3 : 6,
      games = i ? 4 : 8,
      losses = games - wins;
    const n = { games, wins, losses }[key];
    Object.assign(row.sample, { wins, losses });
    Object.assign(row, {
      value: n,
      answer_value: n,
      values: scalar ? undefined : { [key]: n },
    });
    study.rows[1 - i].values = { ...study.rows[1 - i].values, [key]: n };
  });
  const delta = key === "games" ? 4 : key === "wins" ? 3 : 1;
  game.differences = scalar ? undefined : { [key]: delta };
  return { game, study, delta };
}
for (const key of ["games", "wins", "losses"] as const) {
  it.each([false, true])(
    "keeps " + key + " comparisons on a venue partition, scalar %s",
    (scalar) => {
      const { game, study, delta } = outcomeSplit(key, scalar);
      for (const r of [game, study]) {
        const a = answerFor(r);
        expect(a.comparison).toBe("dimension");
        expect(Math.abs(a.gaps.get(a.measures[0].key)?.delta ?? NaN)).toBe(
          delta,
        );
        const { container } = render(
          "view" in r ? (
            <StudyHeadline result={r} wording="Split" style="Classic" />
          ) : (
            <GameHeadline result={r} style="Classic" />
          ),
        );
        for (const el of [container, copyCard(container)]) {
          expect(el).toHaveTextContent(
            delta + " more " + (key === "losses" ? "loss " : key),
          );
          expect(el).toHaveTextContent("on the road");
        }
      }
      game.rows[1].sample.losses = 4;
      if (key !== "games") expect(answerFor(game).gaps.size).toBe(0);
    },
  );
}
it("does not replace a withheld or contradictory count difference", () => {
  const { game } = outcomeSplit("losses", false);
  for (const differences of [undefined, {}, { losses: null }, { losses: 4 }]) {
    Object.assign(game, { differences });
    expect(answerFor(game).gaps.size).toBe(0);
  }
});
it("verifies tied losses in a comparison even without a scalar difference entry", () => {
  const { game } = pair(true);
  Object.assign(game.request, { metric: "win_pct", calculation: "losses" });
  game.rows.forEach((x) => {
    x.value = x.answer_value = 2;
    Object.assign(x.sample, { wins: x.sample.performances - 2, losses: 2 });
  });
  expect(answerFor(game).gaps.get("primary")?.delta).toBe(0);
  expect(
    render(<GameHeadline result={game} style="Classic" />).container,
  ).toHaveTextContent("tied with 2 losses each.");
  game.rows[0].value = 4;
  expect(answerFor(game).gaps.size).toBe(0);
});
it("never attributes the default points total to a selected average", () => {
  const { game } = solo(false, false);
  Object.assign(game.request, {
    metric: "pts",
    calculation: "count",
    analysis: {
      version: "1",
      measures: ["games", "avg_ast"],
      minimums: [],
      having: [],
      within: [],
    },
  });
  const row = game.rows[0];
  Object.assign(row, {
    value: 8,
    answer_value: 8,
    values: { games: 8, avg_ast: 51 / 8 },
  });
  Object.assign(row.sample, { total: 192, totals: { pts: 192, ast: 51 } });
  for (const available of [true, false]) {
    if (!available) delete row.sample.totals;
    const { container } = render(
      <GameHeadline result={game} style="Context" />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent("6.4 APG");
      expect(el).not.toHaveTextContent("192 AST");
      if (available) expect(el).toHaveTextContent("51 AST");
    }
  }
});

it.each(["wins", "losses"] as const)(
  "keeps the eligible denominator on a direct %s count",
  (key) => {
    const { game, study, s } = solo(false, false);
    game.request.steps = s.steps = [{ venue: "away" }];
    Object.assign(game.request, { calculation: key, metric: "win_pct" });
    game.unit = key;
    const samples = { wins: 5, losses: 3 };
    const n = samples[key];
    s.measures = [key];
    game.rows[0].value = game.rows[0].answer_value = n;
    Object.assign(game.rows[0].sample, samples);
    Object.assign(study.columns, {
      [key]: { unit: key === "wins" ? "W" : "L", label: key, precision: 0 },
    });
    study.rows[0].values[key] = n;
    for (const source of [game, study]) {
      expect(answerFor(source).single).toBeDefined();
      const { container } = render(
        "view" in source ? (
          <StudyHeadline result={source} style="Classic" wording="Record" />
        ) : (
          <GameHeadline result={source} style="Classic" />
        ),
      );
      expect(container).toHaveTextContent(n + " of 8 road games");
    }
  },
);

it("does not reinterpret a formula's name as a basketball metric", () => {
  for (const id of ["pts", "ra", "ast"]) {
    for (const single of [true, false]) {
      const { study } = single ? solo(false, false) : pair();
      const s = study.request.stages[0];
      if (s.kind !== "games") throw Error();
      delete s.period;
      s.measures = ["avg_reb", "avg_ast"];
      s.compute = [{ op: "sum", id, args: ["avg_reb", "avg_ast"] }];
      delete study.columns.avg_pts;
      const column = (unit: string, label: string) => ({
        unit,
        label,
        dimension: unit,
        precision: 2,
      });
      study.columns.avg_reb = column("REB/G", "Rebounds per game");
      study.columns.avg_ast = column("AST/G", "Assists per game");
      study.columns[id] = column("(REB+AST)/G", id);
      for (const row of study.rows) {
        const reb = row.keys.player === 9 ? 9 : 4;
        delete row.values.avg_pts;
        Object.assign(row.values, { avg_reb: reb, avg_ast: 5, [id]: reb + 5 });
      }
      const a = answerFor(study);
      expect(a.measures[0]).toMatchObject({ key: id, unit: "(REB+AST)/G" });
      expect(["pts", "ast", "reb"]).not.toContain(a.measures[0].metric);
      if (!single) expect(a.comparison).toBe("subjects");
      const { container } = render(
        <StudyHeadline result={study} wording="Study" style="Classic" />,
      );
      for (const el of [container, copyCard(container)]) {
        expect(el).not.toHaveTextContent(
          /14(?:\.0)? (?:points|assists)|5(?:\.0)? more (?:points|assists)/,
        );
        expect(el).toHaveTextContent("(REB+AST)/G");
        expect(el).toHaveTextContent(
          single
            ? "14.0 combined rebounds and assists"
            : "5.0 more combined rebounds and assists per game",
        );
      }
    }
  }
});

it.each(["game", "study"] as const)(
  "keeps player and venue roles when %s groups arrive dimension-first",
  (kind) => {
    const r = venue()[kind];
    if ("view" in r) {
      const s = r.request.stages[0];
      if (s.kind !== "games") throw Error();
      s.by = ["venue", "player"];
      r.stages[0].keys = [...s.by];
    } else r.request.group_by = ["venue", "player"];
    const request = structuredClone(r.request);
    const a = answerFor(r);
    expect(a.by).toEqual(["player", "venue"]);
    expect(a.purpose).toBe("split");
    const { container } = render(
      "view" in r ? (
        <StudyHeadline result={r} style="Classic" wording="hidden" />
      ) : (
        <GameHeadline result={r} style="Classic" />
      ),
    );
    for (const el of [container, copyCard(container)]) {
      for (const fact of [
        "Home",
        "5+ AST",
        "North Park",
        "7.3",
        "6.3",
        "one more point",
        "0.6",
      ])
        expect(el).toHaveTextContent(fact);
      expect(el).toHaveTextContent(/road|Away/i);
    }
    expect(a.rows.map((x) => [x.row, x.drill])).toEqual(
      r.rows.map((row, i) => [row, i]),
    );
    expect(r.request).toEqual(request);
  },
);
it("does not collapse a third grouping or treat another subject as the split", () => {
  const { game } = venue();
  for (const dim of [
    ["venue", "player", "month"],
    ["venue", "team"],
  ] as const) {
    game.request.group_by = [...dim];
    const a = answerFor(game);
    expect(a.by).toEqual(dim);
    expect(a.purpose).toBe("breakdown");
    expect(a.comparison).toBeFalsy();
  }
});

it("uses exact operands only for the ordinary dimension-first partition with no server line or delta", () => {
  for (const game of [venue().game, outcomeSplit("wins", false).game]) {
    const expected = answerFor(game).gaps;
    expect(expected.size).toBeGreaterThan(0);
    game.request.group_by = ["venue", "player"];
    delete game.differences;
    for (const x of game.rows) delete x.line;
    expect(answerFor(game).gaps).toEqual(expected);
    game.differences = {};
    expect(answerFor(game).gaps.size).toBe(0);
    delete game.differences;
    game.complete = false;
    expect(answerFor(game).gaps.size).toBe(0);
    game.complete = true;
    game.request.group_by = ["player", "venue"];
    expect(answerFor(game).gaps.size).toBe(0);
  }
});

it("carries the same basketball label into both formats and the standalone grid", () => {
  for (const r of Object.values(venue())) {
    const a = answerFor(r);
    expect(comparisonTable(r, a)?.grid.columns[0].name).toBe("Venue");
  }
});
it("compares records only with a verified win count and matching games", () => {
  const { game } = outcomeSplit("wins", true);
  game.request.group_by = ["venue", "player"];
  game.request.calculation = "record";
  game.unit = "W–L";
  delete game.differences;
  for (const x of game.rows) {
    delete x.line;
    x.value = x.answer_value = x.sample.wins! / x.sample.performances;
  }
  expect(answerFor(game).gaps.get("primary")?.delta).toBe(0);
  game.rows[0].sample.wins = 3;
  expect(answerFor(game).gaps.size).toBe(0);
});

it("keeps a complete 0 3PM / 0 3PA player line distinct from missing shots in either format", () => {
  const { study, game, s } = solo(false, false);
  s.measures = ["fg3_pct"];
  study.columns.fg3_pct = {
    label: "3P%",
    unit: "fraction",
    precision: 2,
    dimension: "fg3_pct",
  };
  const x = study.rows[0];
  x.values.fg3_pct = null;
  x.rate_inputs = { fg3_pct: [0, 0] };
  game.request.metric = "fg3_pct";
  game.request.calculation = "rate";
  game.unit = "3P%";
  const y = game.rows[0];
  y.value = y.answer_value = null;
  Object.assign(y.sample, { average: null, numerator: 0, denominator: 0 });
  for (const r of [game, study]) {
    const a = answerFor(r);
    expect(a.single?.readings[0]).toMatchObject({
      unit: "3P%",
      value: "Undefined",
      missing: true,
    });
    expect(a.single?.basis).toBe("0 3PM / 0 3PA");
    expect(a.single?.lead).toContain("had no attempts");
  }
  s.steps = game.request.steps = [{ stat: "fg3a", max_value: 0 }];
  for (const r of [game, study]) {
    const { lead, figure, end } = answerFor(r).single!;
    expect(lead + figure + end).toContain(
      "played 8 games with no three-point attempts",
    );
    for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
      const { container } = render(
        "view" in r ? (
          <StudyHeadline result={r} style={style} wording="" />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      );
      for (const node of [container, copyCard(container)]) {
        expect(node.querySelector(".heroValue")).toHaveTextContent("8 games");
        expect(node).toHaveTextContent("3P%");
        expect(node).toHaveTextContent(/no (three-point )?attempts/i);
        expect(node).not.toHaveTextContent(/unavailable/i);
        expect(node.querySelector(".hero")).toHaveTextContent(
          /No 3P%.*no attempts/i,
        );
        expect(node).not.toHaveTextContent(/undefined|0 3PM \/ 0 3PA|0\.0%/i);
      }
    }
  }
  x.rate_inputs = {};
  expect(answerFor(study).single).toBeUndefined();
});

function compareCharts({ game, study }: ReturnType<typeof venue>) {
  const plan = planSplit(game),
    reveal = vi.fn(),
    source = { logs: {}, expand: vi.fn() } as unknown as GameLogs;
  const inline = render(
    <Chart
      rows={plan.rows}
      plan={plan}
      source={source}
      refresh={vi.fn()}
      reveal={reveal}
    />,
  ).container;
  const shared = render(<AnswerChart answer={answerFor(study)} />).container;
  const bars = (el: HTMLElement) =>
    Array.from(el.querySelectorAll(".chartBar")).map((b) => b.textContent);
  return { plan, inline, shared, bars, reveal, source };
}
it("keeps neutral games last on the chart and opens the same original sample as the card", () => {
  const { game, study } = threeVenues();
  const { plan, inline, shared, bars, reveal, source } = compareCharts({
    game,
    study,
  });
  expect(bars(inline)).toEqual(bars(shared));
  expect(bars(inline)[0]).toMatch(/Home.*77 3PM \/ 140 3PA.*55\.0%/);
  expect(bars(inline)[2]).toMatch(/Neutral.*5 3PM \/ 8 3PA.*62\.5%/);
  for (const chart of [inline, shared])
    expect(chart.querySelector(".chartDelta")).toHaveTextContent(
      /5.0.*percentage points.*Home higher than Road/i,
    );
  expect(plan.rows.map((x) => x.drill)).toEqual([2, 1, 0]);
  const first = inline.querySelector<HTMLButtonElement>(".chartBar")!;
  first.click();
  expect(reveal.mock.calls[0][0].row).toBe(game.rows[2]);
  expect(source.expand).not.toHaveBeenCalled();
});
it("does not repeat the count of qualifying games as its own chart denominator", () => {
  const { inline, bars } = compareCharts(outcomeSplit("games", false));
  expect(bars(inline).sort()).toEqual(["Home4", "Road8"]);
});
it("keeps uncertain attempts out of the scale in every chart format", () => {
  const { game, study } = threeVenues();
  const [g] = game.rows;
  const s = study.rows[2];
  g.evidence = { ...g.evidence!, uncertain_measures: ["fg3_pct"] };
  s.evidence = { ...s.evidence, uncertain_measures: ["fg3_pct"] };
  const { inline, shared, bars } = compareCharts({ game, study });
  for (const root of [inline, shared]) {
    const text = bars(root).find((t) => t?.includes("Neutral"));
    expect(text).toMatch(/Unavailable/);
    expect(text).not.toContain("62.5%");
    expect(root.querySelector(".chartDelta")).toBeNull();
  }
});

it("keeps the default neutral table in chart order with stable game locators", () => {
  const { game, study } = threeVenues();
  for (const r of [game, study]) {
    const a = answerFor(r);
    const table = orderedGroups(r, undefined, a.tableOrder);
    expect(table.rows.map((x) => a.locate(x)?.groups.venue)).toEqual([
      "home",
      "away",
      "neutral",
    ]);
    expect(table.rows.map((x) => a.locate(x)?.drill)).toEqual(
      a.ordered.map((s) => s.drill),
    );
  }
});

it.each([
  ["oreb", "offensive rebound", "OREB"],
  ["dreb", "defensive rebound", "DREB"],
  ["fga", "field goal attempt", "FGA"],
  ["fg3a", "three-point attempt", "3PA"],
  ["fta", "free throw attempt", "FTA"],
  ["pf", "personal foul", "PF"],
] as const)(
  "names the actual credit behind a %s gap instead of repeating an abbreviated label",
  (metric, noun, unit) => {
    const { game, study } = pair();
    const key = "avg_" + metric;
    game.request.metric = metric;
    game.unit = unit + "/Q";
    const q = study.request.stages[0];
    if (q.kind !== "games") throw Error();
    q.measures = [key];
    study.columns[key] = { ...study.columns.avg_pts, unit: unit + "/Q" };
    delete study.columns.avg_pts;
    for (const x of study.rows) {
      x.values[key] = x.values.avg_pts;
      delete x.values.avg_pts;
    }
    for (const el of [
      render(<GameHeadline result={game} style="Classic" />).container,
      render(
        <StudyHeadline result={study} style="Classic" wording="Unrelated" />,
      ).container,
    ]) {
      for (const copy of [el, copyCard(el)])
        expect(copy).toHaveTextContent(
          "one more " + noun + " in the fourth quarter",
        );
    }
  },
);

it.each([2, 7])(
  "keeps a complete named comparison with display limit %i including its sample and gap",
  (limit) => {
    const { game } = pair();
    game.request.limit = limit;
    const a = answerFor(game);
    expect(a.comparison).toBe("subjects");
    const grid = comparisonTable(game, a)!;
    expect(grid.wording).toContain("Display limit " + limit);
    expect(grid.wording).toMatch(/North Park.*East Lake.*Q4/);
    for (const style of ["Classic", "Context", "Minimal", "Comparison"]) {
      const el = render(<GameHeadline result={game} style={style} />).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent(/North Park.*7\.3.*East Lake.*6\.3/);
        expect(card).toHaveTextContent("Display limit " + limit);
      }
    }
  },
);
it("never upgrades a display subset, incomplete population or invalid cap to a comparison", () => {
  const { game } = pair();
  for (const r of [
    { ...game, rows: game.rows.slice(0, 1) },
    { ...game, request: { ...game.request, limit: 1 } },
    { ...game, has_more: true },
    { ...game, complete: false },
    { ...game, rows: [game.rows[1], game.rows[1]] },
    { ...game, group_count: 3 },
  ]) {
    if (!r.request.limit) r.request.limit = 2;
    const a = answerFor(r);
    expect(a.comparison).toBeUndefined();
    expect(a.gaps.size).toBe(0);
  }
});
it("uses the measure, comparison axis and sample for the structured question and the share caption", () => {
  const { study, game } = threeVenues();
  for (const [r, title] of [
    [study, planStudy(study).standalone],
    [game, planSplit(game).standalone],
  ] as const) {
    const wording = comparisonTable(r, answerFor(r))!.wording;
    expect(wording).toMatch(/North Park.*3P%.*by venue.*2025–26/i);
    expect(title).toEqual(wording);
  }
});
it.each([false, true])(
  "names a paired measure in both projections (count=%s)",
  (count) => {
    const { study } = pair(count);
    const grid = comparisonTable(study, answerFor(study))!;
    expect(planStudy(study).standalone).toBe(grid.wording);
    expect(grid.wording).toMatch(
      count ? /North Park.*East Lake.*Games.*30/i : /North Park.*East Lake.*Q4/,
    );
  },
);

it("uses a venue cap only when it preserves every group and all the appearances", () => {
  const { game: r } = threeVenues();
  r.request.limit = 3;
  r.qualified.performances = r.rows.reduce(
    (n, x) => n + x.sample.performances,
    0,
  );
  for (const x of r.rows) delete x.line;
  const a = answerFor(r);
  expect(a.comparison).toBe("dimension");
  expect(a.gaps.get("primary")?.magnitude).toBe("5.0");
  expect(a.comparisonText?.standalone).toMatch(/Display limit 3/);
  const partial = {
    ...r,
    rows: r.rows.slice(0, 2),
    request: { ...r.request, limit: 2 },
  };
  const shown = answerFor(partial);
  expect(shown.comparable).toBe(false);
  expect(shown.gaps.size).toBe(0);
  const card = render(
    <GameHeadline result={partial} style="Comparison" />,
  ).container;
  for (const el of [card, copyCard(card)]) {
    expect(el).toHaveTextContent(/2 of 3 venues/i);
    expect(el).not.toHaveTextContent(/higher|tied|no qualifying/i);
    expect(el).toHaveTextContent("62.5%");
  }
  expect(comparisonTable(partial, shown)?.wording).toMatch(/2 of 3 venues/i);
  r.qualified.performances++;
  expect(answerFor(r).gaps.size).toBe(0);
});
it("compares both complete venue groups even if the cap suppressed the related line", () => {
  const { game: r } = venue();
  r.request.limit = 2;
  r.qualified.performances = r.rows.reduce(
    (n, x) => n + x.sample.performances,
    0,
  );
  delete r.differences;
  for (const x of r.rows) delete x.line;
  const a = answerFor(r);
  expect(a.comparison).toBe("dimension");
  expect(a.operands.map((x) => x.groups.venue)).toEqual(["home", "away"]);
  expect(a.gaps.get("avg_pts")?.delta).toBe(-1);
  expect(a.gaps.get("avg_ast")?.delta).toBe(-0.625);
  expect(a.ordered[0].row).toBe(r.rows[1]);
  r.differences = {};
  expect(answerFor(r).gaps.size).toBe(0);
});

it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "separates the shooting predicate in each game from the pooled qualification on %s",
  (style) => {
    const { game, study } = threeVenues();
    const s = study.request.stages[0];
    if (s.kind !== "games") throw Error();
    const having = [{ column: "fg3_pct", op: "gt", value: 0.45 } as const];
    game.request.steps = s.steps = [{ stat: "fg3_pct", min_value: 0.375 }];
    game.request.analysis = {
      version: "1",
      measures: ["fg3_pct"],
      minimums: [],
      within: [],
      having,
    };
    game.rows.forEach((row) => {
      row.values = { fg3_pct: Number(row.value) };
      row.rate_inputs = {
        fg3_pct: [row.sample.numerator!, row.sample.denominator!],
      };
    });
    s.having = having;
    for (const source of [game, study]) {
      const a = answerFor(source);
      expect(a.comparisonText?.standalone).toMatch(
        /Game 3P% ≥ 37.5%.*Pooled 3P% > 45% per venue/,
      );
      const { container } = render(
        "view" in source ? (
          <StudyHeadline result={source} style={style} wording="Other" />
        ) : (
          <GameHeadline result={source} style={style} />
        ),
      );
      for (const card of [container, copyCard(container)]) {
        expect(card).toHaveTextContent(
          /Game 3P% ≥ 37.5%.*Pooled 3P% > 45% per venue/,
        );
        expect(card).not.toHaveTextContent("per player");
      }
    }
  },
);
it("qualifies each player's combined FG% without turning a group test into another condition on every game", () => {
  const { game, study } = pair();
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  const cut = { column: "fg_pct", op: "ge", value: 0.5 } as const;
  s.period = game.request.period = undefined;
  s.measures = ["fg_pct"];
  s.having = [cut];
  game.request.analysis = {
    version: "1",
    measures: ["fg_pct"],
    minimums: [],
    within: [],
    having: [cut],
  };
  for (const r of [game, study]) {
    expect(qualifications(answerFor(r))).toEqual([
      "Pooled FG% ≥ 50% per player",
    ]);
  }
  expect(
    conditionStat({ stat: "fg_pct", max_value: 0.57, strict_max: true }, "H2")
      .tag,
  ).toEqual("H2 FG% < 57%");
  expect(conditionStat({ stat: "ts_pct", min_value: 0.59741 }).tag).toEqual(
    "Game TS% ≥ 59.741%",
  );
});

it("distinguishes a statistical floor on each appearance from one on the average at the requested grouping", () => {
  const { game, study } = venue();
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.having = game.request.analysis!.having = [
    { column: "avg_ast", op: "gt", value: 5.5 },
  ];
  for (const source of [game, study]) {
    expect(answerFor(source).comparisonText?.standalone).toMatch(
      /5\+ AST.*Average > 5.5 APG per venue/,
    );
  }
  s.period = "Q1";
  s.steps = [{ stat: "ast", min_value: 2 }];
  expect(answerFor(study).comparisonText?.standalone).toMatch(
    /2\+ AST.*Average > 5\.5 AST \/ Q1 per venue/,
  );
});

it("keeps the display limit beside every plot, without inventing a comparison", () => {
  const { game } = pair();
  game.request.limit = 1;
  game.rows = game.rows.slice(0, 1);
  const a = answerFor(game);
  expect(a.limited).toBe(true);
  expect(a.comparison).toBeUndefined();
  const source = { logs: {}, expand: vi.fn() } as unknown as GameLogs;
  const { container } = render(
    <Chart
      answer={a}
      rows={[
        { label: "North Park", drill: 0, row: game.rows[0], result: game },
      ]}
      source={source}
      refresh={vi.fn()}
    />,
  );
  expect(container).toHaveTextContent(/Display limit.*1 of 2 players shown/);
  expect(container).not.toHaveTextContent(/higher|gap|tied/i);
  expect(source.expand).not.toHaveBeenCalled();
});

it("keeps both requested home and road gaps on the open chart, and never compares the third venue or an extra stat", () => {
  const { game } = venue();
  const [row] = game.rows;
  game.group_count = 3;
  game.rows.push({
    ...row,
    group: { player: 9, venue: "neutral" },
    line: { pts: 50, ast: 14, reb: 12 },
    values: { avg_pts: 50, avg_ast: 14 },
  });
  game.differences = undefined;
  game.qualified = { ...row.sample };
  const el = render(
    <Inline
      result={game}
      wording="test"
      ask={vi.fn()}
      apply={vi.fn()}
      edit={vi.fn()}
      refresh={vi.fn()}
      steps={[]}
      save={vi.fn()}
      bookmarked={false}
    />,
  );
  fireEvent.click(el.getByRole("button", { name: "Show chart" }));
  const gap = () => el.container.querySelector(".chartDelta");
  expect(el.container.querySelectorAll(".chartBar")).toHaveLength(3);
  expect(gap()).toHaveTextContent(/1.0 PPG.*Road higher than Home/);
  const measure = el.getByLabelText("Chart measure");
  fireEvent.change(measure, { target: { value: "ast" } });
  expect(gap()).toHaveTextContent(/0.6 APG.*Road higher than Home/);
  fireEvent.change(measure, { target: { value: "reb" } });
  expect(gap()).toBeNull();
});

it("omits the planned difference from a subset or an unrelated third bar", () => {
  const { game } = threeVenues();
  const plan = planSplit(game),
    [home, road, other] = plan.rows;
  for (const rows of [
    [home, road],
    [home, other],
    [home, road, road],
    [road, home, { ...other, row: { ...other.row } }],
  ]) {
    const c = render(
      <Chart
        rows={rows}
        plan={plan}
        source={{ logs: {} } as GameLogs}
        refresh={vi.fn()}
      />,
    );
    expect(c.container.querySelector(".chartDelta")).toBeNull();
  }
});

function twoCredits(pts: number, ast: number) {
  const { game, study } = pair();
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.period = game.request.period = undefined;
  s.measures = ["avg_pts", "avg_ast"];
  game.request.analysis = {
    version: "1",
    measures: ["avg_pts", "avg_ast"],
    minimums: [],
    within: [],
    having: [],
  };
  Object.assign(study.columns.avg_pts, {
    unit: "PTS/G",
    label: "Points per game",
  });
  study.columns.avg_ast = {
    label: "Assists per game",
    unit: "AST/G",
    precision: 2,
    dimension: "AST/G",
  };
  game.rows.forEach((row, i) => {
    const values = { avg_pts: i ? 20 : pts, avg_ast: i ? 5.5 : ast };
    row.values = values;
    row.line = { pts: values.avg_pts, ast: values.avg_ast } as typeof row.line;
    Object.assign(study.rows[1 - i].values, values);
  });
  game.comparison = {
    first: 9,
    second: 2,
    differences: { avg_pts: pts - 20, avg_ast: ast - 5.5 },
    relative: {},
  };
  game.rows.reverse();
  return { game, study };
}

it.each([
  [
    21.5,
    5.125,
    /Park averaged 1.5 more points per game.*Lake averaged 0.4 more assists/i,
  ],
  [
    21.5,
    6.5,
    /Park averaged 1\.5 more points and one more assist per game than Lake/i,
  ],
  [20, 6.5, /Park averaged one more assist per game than Lake.*tied in PPG/i],
  [20, 5.5, /Park and Lake tied in PPG and APG/i],
] as const)(
  "speaks both verified credits in one comparison for %s points and %s assists",
  (pts, ast, meaning) => {
    const { game, study } = twoCredits(pts, ast);
    for (const view of [
      <GameHeadline result={game} style="Classic" />,
      <StudyHeadline result={study} style="Classic" wording="Other" />,
    ]) {
      const { container } = render(<article>{view}</article>);
      const card = container.querySelector("article")!;
      for (const el of [card, copyCard(card)])
        expect(el).toHaveTextContent(meaning);
    }
  },
);

it("discloses secondary rounding, and never invents the second margin on incomplete data", () => {
  const { game, study } = twoCredits(21.5, 6.55);
  // Force an apparent discrepancy using independent unrounded operands.
  const a = 461 / 70,
    b = 150 / 38;
  for (const row of game.rows) {
    row.values!.avg_ast = row.player_id === 9 ? a : b;
    row.line!.ast = row.values!.avg_ast;
    row.sample.performances = row.sample.games = row.player_id === 9 ? 70 : 38;
  }
  game.comparison!.differences.avg_ast = a - b;
  const { container } = render(<GameHeadline result={game} style="Classic" />);
  expect(container).toHaveTextContent(/2.6 more assists.*unrounded/i);
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent(/APG · 6\.586 − 3\.947 ≈ 2\.6/);
    expect(el).not.toHaveTextContent(/PPG · .*≈/);
  }
  const proof = container.querySelector("details.rounding")!;
  expect(proof).toBeInTheDocument();
  expect(proof).not.toHaveAttribute("open");
  expect(proof.querySelector("summary")).toHaveTextContent(
    /APG gap uses unrounded averages/,
  );
  const graphic = copyCard(container);
  expect(graphic.querySelector("details,summary")).toBeNull();
  expect(graphic).toHaveTextContent(/unrounded.*6\.586 − 3\.947/i);
  fireEvent.click(proof.querySelector("summary")!);
  expect(proof).toHaveAttribute("open");
  expect(copyCard(container).textContent).toBe(graphic.textContent);
  expect(answerFor({ ...study, has_more: true }).gaps.size).toBe(0);
  study.rows[0].missing = ["avg_ast"];
  const missing = render(
    <StudyHeadline result={study} style="Classic" wording="Other" />,
  );
  expect(missing.container).not.toHaveTextContent(/more assists/);
});

function threeCredits(pts: number, ast: number, other = 20) {
  const { game, study } = twoCredits(22, 5.25);
  const stage = study.request.stages[0];
  if (stage.kind !== "games") throw Error();
  stage.player_ids = game.request.player_ids = [9, 2, 106];
  game.group_count = study.group_count = 3;
  delete game.comparison;
  const values = { avg_pts: pts, avg_ast: ast };
  const x = game.rows[0],
    y = study.rows[0];
  game.rows.push({
    ...x,
    player_id: 106,
    player_name: "Side Post",
    label: "Side Post",
    group: { player: 106 },
    value: pts,
    answer_value: pts,
    values,
    line: { ...x.line!, pts, ast },
    sample: { ...x.sample, total: pts * 50, games: 50, performances: 50 },
  });
  study.rows.push({
    ...y,
    keys: { player: 106 },
    labels: { player: "Side Post" },
    values: { ...y.values, ...values, games: 50 },
  });
  x.values!.avg_pts = x.line!.pts = y.values.avg_pts = other;
  x.value = x.answer_value = other;
  x.sample.total = other * x.sample.performances;
  for (const row of game.rows) {
    row.game_ids = Array.from({ length: row.sample.performances }, (_, i) =>
      String(100 + i),
    );
  }
  return [game, study] as const;
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "identifies both leaders among named subjects in %s without relying on source row order",
  (style) => {
    for (const r of threeCredits(21, 6.5)) {
      const view = render(
        <article>
          {"view" in r ? (
            <StudyHeadline result={r} wording="" style={style} />
          ) : (
            <GameHeadline result={r} style={style} />
          )}
        </article>,
      );
      const root = view.container.querySelector("article")!;
      for (const el of [root, copyCard(root)]) {
        expect(el).toHaveTextContent(
          /Park led in points per game.*Post (led )?in assists per game/,
        );
        expect(el).not.toHaveTextContent(/unrounded|more points|more assists/);
      }
    }
  },
);
it.each([
  [
    22,
    6.5,
    /Park and Post tied for the lead in points per game.*Post led in assists per game/,
  ],
  [22.04, 6.5, /22\.04 PPG.*Post led in points and assists per game/],
  [22.00001, 6.5, /Post led in points and assists per game.*unrounded/],
  [22, 6.5, /All 3 tied in points per game.*Post led in assists per game/, 22],
  [23, 6.5, /Post led in points and assists per game/],
] as const)(
  "distinguishes a shared lead, a true tie and a rounded near tie at %s and %s",
  (pts, ast, words, other?: number) => {
    for (const r of threeCredits(pts, ast, other)) {
      const root = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" />
        ) : (
          <GameHeadline result={r} style="Classic" />
        ),
      ).container;
      expect(root).toHaveTextContent(words);
      if (pts !== 22.00001) expect(root).not.toHaveTextContent(/unrounded/);
      const fallback = render(
        "view" in r ? (
          <StudyHeadline result={{ ...r, complete: false }} wording="" />
        ) : (
          <GameHeadline result={{ ...r, complete: false }} style="Classic" />
        ),
      );
      expect(fallback.container).not.toHaveTextContent(
        /led in|tied in|tied for the lead/,
      );
    }
  },
);

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "places the ordered lookback before a stack and identifies which games it limits in %s",
  (style) => {
    for (const r of threeCredits(21, 6.5)) {
      const stage = "view" in r ? r.request.stages[0] : r.request;
      if ("kind" in stage && stage.kind !== "games") throw Error();
      stage.steps = [{ venue: "away" }, { last: 60 }, { wl: "W" }];
      const view = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" style={style} />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      );
      for (const el of [view.container, copyCard(view.container)]) {
        expect(el).toHaveTextContent(
          /Road.*→.*Last 60 games per player.*→.*Wins.*North Park/i,
        );
        expect(el).not.toHaveTextContent("All qualifying games per player");
      }
    }
  },
);
it.each(["Classic", "Context", "Minimal"])(
  "groups the exact shooting inputs with each of two rates in splits and comparisons in %s",
  (style) => {
    for (const { game, study } of [twoCredits(21, 6), venue()]) {
      const stage = study.request.stages[0];
      if (stage.kind !== "games") throw Error();
      stage.measures = game.request.analysis!.measures = ["fg_pct", "fg3_pct"];
      game.request.metric = "fg_pct";
      game.request.calculation = "rate";
      for (const key of stage.measures)
        study.columns[key] = {
          label: "ignore",
          unit: "fraction",
          precision: 2,
          dimension: key,
        };
      for (const r of [game, study]) {
        for (const [i, x] of r.rows.entries()) {
          x.rate_inputs = { fg_pct: [20 + i, 40], fg3_pct: [5 + i, 20] };
          Object.assign(x.values!, {
            fg_pct: (20 + i) / 40,
            fg3_pct: (5 + i) / 20,
          });
        }
        const view = render(
          "view" in r ? (
            <StudyHeadline result={r} wording="" style={style} />
          ) : (
            <GameHeadline result={r} style={style} />
          ),
        );
        for (const el of [view.container, copyCard(view.container)]) {
          const cells = [
            ...el.querySelectorAll(".measureList > span, .singleStats > b"),
          ];
          expect(
            cells.find((c) => c.textContent?.includes("50.0%")),
          ).toHaveTextContent(/FG%.*20 FGM \/ 40 FGA/);
          expect(
            cells.find((c) => c.textContent?.includes("25.0%")),
          ).toHaveTextContent(/3P%.*5 3PM \/ 20 3PA/);
          expect(el).not.toHaveTextContent(/FGM\/FGA|3PM\/3PA/);
        }
      }
    }
  },
);

it("keeps the size of a longer request on a condensed card without inflating a pair of hero lines", () => {
  const [g, s] = threeCredits(19, 5);
  for (const { game, study } of [
    twoCredits(21, 6),
    { game: g, study: s },
    venue(),
  ]) {
    const stage = study.request.stages[0];
    if (stage.kind !== "games") throw Error();
    stage.measures = game.request.analysis!.measures = [
      "avg_pts",
      "avg_ast",
      "avg_reb",
      "avg_stl",
    ];
    for (const key of ["avg_reb", "avg_stl"])
      study.columns[key] = {
        ...study.columns.avg_pts,
        label: "ignored",
        unit: key === "avg_reb" ? "REB/G" : "STL/G",
      };
    for (const r of [game, study]) {
      for (const x of r.rows)
        Object.assign(x.values!, { avg_reb: 4, avg_stl: 1 });
      const view = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" style="Classic" />
        ) : (
          <GameHeadline result={r} style="Classic" />
        ),
      );
      for (const el of [view.container, copyCard(view.container)]) {
        expect(el).toHaveTextContent("2 of 4 stats featured");
        expect(el).toHaveTextContent(/PPG.*APG/);
        expect(el).not.toHaveTextContent(/RPG|SPG/);
      }
    }
  }
});

it("gives grouped evidence the same verified fractions and rejects a mismatched shooting input on screen and in Share", () => {
  const { study: r } = venue(),
    stage = r.request.stages[0];
  if (stage.kind !== "games") throw Error();
  stage.measures = ["fg_pct", "ft_pct"];
  for (const key of stage.measures)
    r.columns[key] = {
      label: key,
      unit: "fraction",
      precision: 2,
      dimension: key,
    };
  for (const [i, x] of r.rows.entries()) {
    Object.assign(x.values, { fg_pct: 141 / 340, ft_pct: 123 / 261 });
    x.rate_inputs = { fg_pct: [141, 340], ft_pct: [123, 261 + i] };
  }
  Object.assign(r.stages[0], { excluded: {}, notes: [], parents: [] });
  Object.assign(r, {
    unmatched: {},
    withheld: [],
    possible_entrants: [],
    notes: [],
  });
  const a = answerFor(r);
  const { container } = render(
    <StudyAnswer
      result={r}
      tools={(x) => x}
      answer={a}
      onOpen={() => {}}
      onPage={() => {}}
    />,
  );
  expect(container).toHaveTextContent("141 FGM / 340 FGA");
  expect(container).toHaveTextContent("123 FTM / 261 FTA");
  expect(container).toHaveTextContent("Attempts unavailable");
  expect(container).not.toHaveTextContent(/123 FTM \/ 262 FTA/);
  const contents = comparisonTable(r, a)!.grid.rows.flat().join(" ");
  expect(contents).toContain("123 FTM / 261 FTA");
  expect(contents).toContain("Attempts unavailable");
});

it.each([true, false])(
  "names the right leaders and distinguishes averages from totals on a mixed stack, one leader %s",
  (one) => {
    const [game, study] = threeCredits(one ? 23 : 21, 6.5);
    const s = study.request.stages[0];
    if (s.kind !== "games") throw Error();
    s.measures.push("total_reb");
    game.request.analysis!.measures.push("total_reb");
    study.columns.total_reb = {
      label: "Total rebounds",
      unit: "REB",
      dimension: "REB",
      precision: 0,
    };
    const rebounds = (id: unknown) => (id === (one ? 106 : 2) ? 46 : 18);
    for (const row of game.rows)
      row.values!.total_reb = rebounds(row.player_id);
    for (const row of study.rows)
      row.values.total_reb = rebounds(row.keys.player);
    for (const r of [game, study]) {
      const { container } = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" style="Classic" />
        ) : (
          <GameHeadline result={r} style="Classic" />
        ),
      );
      for (const c of [container, copyCard(container)]) {
        expect(c).toHaveTextContent(
          one
            ? "Post led in points per game, assists per game, and total rebounds."
            : "Park led in points per game, Post in assists per game, and Lake in total rebounds.",
        );
      }
    }
  },
);

it("explains both differences in an ordinary partition, independent of technical route and source order", () => {
  const { game, study } = venue();
  for (const tree of [
    <SplitHeadline plan={planSplit(game)} card="Classic" />,
    <GameHeadline result={game} style="Classic" />,
    <StudyHeadline result={study} style="Classic" wording="hidden" />,
  ]) {
    const el = render(tree).container;
    for (const card of [el, copyCard(el)]) {
      expect(card).toHaveTextContent(
        /Park averaged one more point and 0\.6 more assists per game on the road\./,
      );
      expect(card).toHaveTextContent(/unrounded/);
      expect(card).not.toHaveTextContent(/Road by|Home by/);
    }
  }
});

it("uses the same verified differences when the leaders differ or one is tied", () => {
  const { game } = venue();
  function card() {
    return render(<GameHeadline result={game} style="Classic" />).container;
  }
  game.rows[0].values!.avg_ast = 4.625;
  game.differences!.avg_ast = -1;
  expect(card()).toHaveTextContent(
    /one more point and one fewer assist per game on the road/,
  );
  game.rows[0].values!.avg_pts = 6.25;
  game.differences!.avg_pts = 0;
  expect(card()).toHaveTextContent(
    /same number of points and one more assist per game at home/,
  );
  delete game.differences!.avg_pts;
  expect(card()).not.toHaveTextContent(/averaged|same number|tied/i);
});

it("uses the same verified club for either contract across seasons, and distrusts contradictory IDs or absent proof", () => {
  const { game, study } = pair();
  const club = {
    team_id: 1610612754,
    team_abbr: "IND",
    first_season: "2023-24",
    last_season: "2025-26",
  };
  for (const data of [game, study]) {
    const q = "view" in data ? data.request.stages[0] : data.request;
    Object.assign(q, { season: "2023-24", end_season: "2025-26" });
    const row = data.rows[0];
    Object.assign(row, { club });
    expect(answerFor(data).rows[0].art).toMatchObject({
      person: "view" in data ? 2 : 9,
      teamId: club.team_id,
      team: "IND",
      season: "2025-26",
      since: "2023-24",
    });
    for (const bad of [
      null,
      { ...club, team_abbr: "BOS" },
      { ...club, first_season: "1996-97" },
      { ...club, last_season: "2021-22" },
    ]) {
      Object.assign(row, { club: bad });
      const art = answerFor(data).rows[0].art;
      expect(art.team).toBeUndefined();
      expect(art.teamId).toBeUndefined();
    }
  }
});

it.each(["venue", "outcome", "role"] as const)(
  "presents a %s key alone only when one requested player and both sample identities agree",
  (dimension) => {
    const { game } = venue();
    const keys = {
      venue: ["away", "home"],
      outcome: ["W", "L"],
      role: ["bench", "starter"],
    }[dimension];
    game.request.group_by = dimension;
    game.identities = { players: [{ id: 9, name: "North Park" }], teams: [] };
    delete game.differences;
    game.rows.forEach((row, i) => {
      delete row.line;
      Object.assign(row, {
        player_id: null,
        player_name: null,
        group: { [dimension]: keys[i] },
        label: keys[i],
      });
      row.sample.players = 1;
    });
    const display = answerFor(game);
    expect(display.layout).toBe("dimension");
    expect(
      display.ordered.every(
        (x) => x.id === 9 && x.name === "North Park" && x.art.person === 9,
      ),
    ).toBe(true);
    expect(display.gaps.size).toBe(2);
    expect(display.rows[1].row).toBe(game.rows[1]);
    expect(display.rows[1].drill).toBe(1);
    expect(comparisonTable(game, display)?.grid.columns[0].name).toBe(
      { venue: "Venue", outcome: "Result", role: "Role" }[dimension],
    );
    const { container } = render(<GameHeadline result={game} />);
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent("North Park");
      expect(display.gaps.get("avg_pts")?.magnitude).toBe("1.0");
      expect(el).toHaveTextContent("one more point");
      expect(el).not.toHaveTextContent(/first result/i);
    }
    game.rows[1].sample.players = 2;
    expect(answerFor(game).gaps.size).toBe(0);
    game.rows[1].sample.players = 1;
    game.request.player_ids = [9, 2];
    expect(answerFor(game).gaps.size).toBe(0);
  },
);

it("a complete comparison already shows the one-game sample even when its explanation is translated", () => {
  const { study } = venue();
  const row = study.rows[0];
  row.values.games = 1;
  study.notes = [
    "One slice contains a single appearance.",
    "Separate unresolved decision.",
  ];
  study.note_info = [{ code: "one_game" }, null];
  const answer = answerFor(study);
  expect(answer.layout).toBe("dimension");
  expect(answer.notices).toEqual(["Separate unresolved decision."]);
  expect(answer.ordered.map((x) => x.games)).toContain(1);
  study.has_more = true;
  study.group_count++;
  expect(answerFor(study).notices).toEqual(study.notes);
});

it("uses the same side order in both contracts and orients the wire delta only once", () => {
  const { game, study } = venue();
  for (const r of [game, study]) {
    const a = answerFor(r);
    expect(a.ordered.map((x) => x.groups.venue)).toEqual(["home", "away"]);
    expect(a.gaps.get("avg_pts")?.delta).toBe(-1);
    const table = orderedGroups(r, undefined, a.tableOrder);
    expect(table.rows.map((x) => a.locate(x)?.drill)).toEqual(
      a.ordered.map((x) => x.drill),
    );
    if (!("view" in table)) {
      expect(table.differences?.avg_pts).toEqual(-1);
      expect(table.differences?.avg_ast).toEqual(-0.625);
      expect(answerFor(table).gaps).toEqual(a.gaps);
    }
  }
  expect(game.differences?.avg_pts).toBe(1);
  for (const dim of ["venue", "outcome", "role"] as const) {
    const [b, a] =
      dim === "venue"
        ? ["away", "home"]
        : dim === "outcome"
          ? ["L", "W"]
          : ["bench", "starter"];
    const r = structuredClone(game);
    r.request.group_by = ["player", dim];
    r.request.analysis!.measures = ["avg_pts"];
    r.rows.forEach((x, i) => (x.group = { player: 9, [dim]: i ? a : b }));
    r.differences = { avg_pts: 1 };
    const plan = answerFor(r);
    expect(plan.ordered.map((x) => x.groups[dim])).toEqual([a, b]);
    expect(plan.gaps.get("avg_pts")?.delta).toBe(-1);
    expect(
      orderedGroups(r, undefined, plan.tableOrder).rows[0].drill_index,
    ).toBe(1);
    expect(planSplit(r).rows[0].drill).toBe(1);
    r.differences = {};
    expect(answerFor(r).gaps.size).toBe(0);
  }
});

it("explains each of three requested gaps with the same reference player and all the correct signs", () => {
  const { game, study } = twoCredits(21.5, 6.5);
  game.request.analysis!.measures.push("avg_reb");
  game.comparison!.differences.avg_reb = -3.25;
  const stage = study.request.stages[0];
  if (stage.kind !== "games") throw Error();
  stage.measures.push("avg_reb");
  study.columns.avg_reb = {
    label: "Rebounds per game",
    unit: "REB/G",
    precision: 2,
    dimension: "REB/G",
  };
  game.rows.forEach((row, i) => {
    const n = row.player_id === 9 ? 4.75 : 8;
    Object.assign(row.values!, { avg_reb: n });
    Object.assign(row.line!, { reb: n });
    Object.assign(study.rows[i].values, { avg_reb: n });
  });
  for (const view of [
    <GameHeadline result={game} style="Classic" />,
    <StudyHeadline result={study} style="Classic" wording="" />,
  ]) {
    const card = render(<article>{view}</article>).container.querySelector(
      "article",
    )!;
    for (const el of [card, copyCard(card)])
      expect(el).toHaveTextContent(
        /Park averaged 1\.5 more points and one more assist per game than Lake, but 3\.3 fewer rebounds\./,
      );
  }
  delete game.comparison!.differences.avg_reb;
  expect(answerFor(game).gaps.has("avg_reb")).toBe(false);
  expect(
    render(<GameHeadline result={game} style="Classic" />).container,
  ).not.toHaveTextContent(/fewer rebounds/);
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "binds an empty venue to the participant and the same outcome in %s",
  (style) => {
    const { game, study, s } = solo(false, false);
    game.request.steps = s.steps = [{ wl: "L" }];
    game.request.group_by = s.by = ["player", "venue"];
    game.rows[0].group = study.rows[0].keys = { player: 9, venue: "away" };
    study.rows[0].labels.venue = "away";
    for (const r of [game, study]) {
      const { container } = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" style={style} />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      );
      for (const el of [container, copyCard(container)]) {
        expect(el.querySelector(".hero")).toHaveTextContent(
          /Road.*8 losses.*7\.3.*no qualifying home losses/i,
        );
        expect(el).toHaveTextContent(
          /Park (?:didn’t play in any|played in no|had no qualifying) home losses/i,
        );
        expect(el).not.toHaveTextContent(/0 losses|tie|0\.0 PPG/i);
      }
    }
  },
);

it("checks the subject of a simple study and the name bound to a player on either contract", () => {
  const { game, study } = pair();
  for (const r of [game, study]) {
    r.identities = {
      players: [
        { id: 9, name: "North Park" },
        { id: 2, name: "East Lake" },
      ],
      teams: [],
    };
    expect(answerFor(r).layout).not.toBe("conflict");
    if ("view" in r) r.rows[0].labels.player = "North Park";
    else r.rows[0].player_name = "East Lake";
    expect(answerFor(r).layout).toBe("conflict");
  }
  const { study: bad } = solo(false, true);
  bad.rows[0].keys.player = 2;
  expect(answerFor(bad).layout).toBe("conflict");
});
it("uses dates to veto a claimed single season on both contracts, never to imply it", () => {
  const { game, study } = solo(false, false);
  for (const r of [game, study]) {
    const q = "view" in r ? r.request.stages[0] : r.request;
    Object.assign(q, { season: "2022-23", end_season: "2025-26" });
    const row = r.rows[0];
    if ("keys" in row) row.values.first_date = "2022-10-18";
    else row.sample.start_date = "2022-10-18";
    row.club = {
      team_id: 1610612754,
      team_abbr: "IND",
      first_season: "2025-26",
      last_season: "2025-26",
    };
    expect(answerFor(r).rows[0].art.team).toBeUndefined();
    row.club.first_season = "2022-23";
    expect(answerFor(r).rows[0].art.since).toBe("2022-23");
  }
});
it("withholds conflicting club captions together with the portrait, including multiple-team labels", () => {
  for (const list of [["BOS"], ["IND", "BOS"]]) {
    for (const { game: r } of [pair(), solo(false, true)]) {
      Object.assign(r.rows[0], {
        team_abbrs: list,
        club: {
          team_id: 1610612754,
          team_abbr: "IND",
          first_season: "2025-26",
          last_season: "2025-26",
        },
      });
      const el = render(<GameHeadline result={r} style="Classic" />).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent("North Park");
        expect(card).not.toHaveTextContent(/BOS|IND/);
      }
    }
  }
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "states the actual cutoff beside the open multi-season result, never the player's last appearance (%s)",
  (style) => {
    const { game, study } = venue();
    for (const source of [game, study]) {
      const q = "view" in source ? source.request.stages[0] : source.request;
      Object.assign(q, { end_season: "2026-27" });
      source.cutoff = "2026-12-04";
      if ("view" in source) source.stages[0].cutoff = source.cutoff;
      const { container } = render(
        "view" in source ? (
          <StudyHeadline result={source} wording="Split" style={style} />
        ) : (
          <GameHeadline result={source} style={style} />
        ),
      );
      for (const needle of [container, copyCard(container)]) {
        expect(needle).toHaveTextContent(
          /2023–24 through 2026–27 regular season.*(?:through|as of) Dec 4, 2026/i,
        );
        expect(needle.textContent?.match(/Dec\s4,\s2026/g)).toHaveLength(1);
      }
    }
  },
);

it("groups mixed changes around the requested subject without changing values or operand order", () => {
  for (const [p, a, r, line] of [
    [
      2,
      -1,
      3,
      "averaged 2.0 more points and 3.0 more rebounds per game than South, but one fewer assist.",
    ],
    [
      -2,
      1,
      3,
      "averaged 2.0 fewer points per game than South, but one more assist and 3.0 more rebounds.",
    ],
    [
      1,
      0,
      2,
      "averaged one more point, the same number of assists, and 2.0 more rebounds per game than South.",
    ],
  ] as const) {
    const fields = [p, a, r].map((n, i) => ({
      basis: "average" as const,
      metric: ["pts", "ast", "reb"][i],
      gap: displayGap("average", n, ""),
    }));
    expect(sampleContrast("North", "than South", fields, " per game", 0)).toBe(
      "North " + line,
    );
    expect(
      sampleContrast(
        "North",
        "in wins",
        fields.map((x) => ({
          ...x,
          gap: displayGap("average", -x.gap.delta, ""),
        })),
        " per game",
        1,
      ),
    ).toBe("North " + line.replace("than South", "in wins"));
  }
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "puts the one-game limitation before a period advantage on both contracts, including %s graphics",
  (style) => {
    const { game, study } = pair();
    const x = game.rows[1],
      y = study.rows[0];
    x.sample.performances = x.sample.games = 1;
    x.sample.total = 8;
    x.value = x.answer_value = y.values.avg_pts = 8;
    y.values.games = 1;
    x.game_ids = x.game_ids!.slice(0, 1);
    x.sample.end_date = x.sample.start_date;
    y.values.last_date = y.values.first_date;
    game.matched.performances = game.qualified.performances = 9;
    for (const r of [game, study]) {
      const el = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" style={style} />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      ).container;
      for (const v of [el, copyCard(el)]) {
        expect(v).toHaveTextContent(
          /Small sample.*(?:one|1) game for East Lake.*Lake averaged.*more points.*fourth quarter.*Park/i,
        );
        expect(v.textContent?.match(/Small sample/gi)).toHaveLength(1);
      }
    }
  },
);
it.each(["W", "L"] as const)(
  "identifies a single qualifying game by venue and final outcome %s",
  (wl) => {
    const { game, study, s } = solo(false, false);
    game.request.steps = s.steps = [{ wl }];
    game.request.group_by = s.by = ["player", "venue"];
    const x = game.rows[0],
      y = study.rows[0];
    x.group = y.keys = { player: 9, venue: wl === "W" ? "home" : "away" };
    y.labels.venue = String(y.keys.venue);
    x.sample.performances = x.sample.games = 1;
    x.sample.total = 28;
    x.value = x.answer_value = y.values.avg_pts = 28;
    y.values.games = 1;
    x.game_ids = x.game_ids!.slice(0, 1);
    x.sample.end_date = x.sample.start_date;
    y.values.last_date = y.values.first_date;
    game.matched.performances = game.qualified.performances = 1;
    for (const r of [game, study]) {
      const el = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" />
        ) : (
          <GameHeadline result={r} />
        ),
      ).container;
      for (const v of [el, copyCard(el)])
        expect(v).toHaveTextContent(
          wl === "W"
            ? /Home.*1 game.*win.*28\.0.*no qualifying road wins/i
            : /Road.*1 game.*loss.*28\.0.*no qualifying home losses/i,
        );
    }
  },
);

it.each(["double_double", "triple_double", "plus_minus"] as const)(
  "uses the credit's own unit in a venue comparison of %s totals",
  (metric) => {
    const { game: r } = venue();
    delete r.request.analysis;
    r.request.metric = metric;
    r.request.calculation = "total";
    r.unit = metric === "plus_minus" ? "±" : metric.replace("_", "-") + "s";
    r.rows.forEach((x, i) => {
      const total = i ? 1 : 2;
      x.value = x.answer_value = total;
      x.game_ids = x.game_ids!.map((id) => String(200 * i + Number(id)));
      delete x.values;
      delete x.line;
      x.sample = { ...x.sample, total, average: total / x.sample.performances };
    });
    r.differences = { primary: 1 };
    const el = render(<GameHeadline result={r} style="Classic" />).container;
    for (const c of [el, copyCard(el)]) {
      expect(c).toHaveTextContent(
        metric === "plus_minus"
          ? "total plus/minus was 1 higher on the road"
          : "recorded 1 more " + metric.replace("_", "-") + " on the road",
      );
      expect(c).not.toHaveTextContent(/doubles was|higher Total/i);
    }
  },
);
