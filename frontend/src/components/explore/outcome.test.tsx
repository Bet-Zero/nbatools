import { planStudy } from "./presentation";

import { columnLabel } from "../../lib/studyDisplay";
import { resultSeries } from "./answerPlot";
import { panelSize } from "./image";
import AnswerChart from "./AnswerChart";
import type { Game } from "../../api/search";
import { evidence } from "./evidence";
import { expect, it, vi } from "vitest";
import { render, fireEvent, within } from "@testing-library/react";
import { pair, solo } from "../../test/answerSamples";
import type { StudyResult } from "../../api/study";
import { answerFor } from "./answer";
import { copyCard } from "./snapshot";
import { studyFields } from "./studyGames";
import { logColumns } from "./logColumns";
import { comparisonTable } from "./answerTable";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
const playerTurnovers =
  "Team turnovers include only player credits across this sample.";

type Key = keyof typeof units;
const units = {
  wins: "W",
  losses: "L",
  win_pct: "fraction",
  period_wins: "periods",
  period_losses: "periods",
  period_ties: "periods",
  avg_pts: "PTS/Q",
  avg_ast: "AST/Q",
};
function study(keys: Key[], two = false) {
  const r: StudyResult = two ? pair().study : solo(true, false).study;
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.measures = keys;
  delete r.columns.avg_pts;
  for (const key of keys) {
    r.columns[key] = {
      ...r.columns.games,
      label: "Caption",
      unit: units[key],
      precision: key === "win_pct" || key.startsWith("avg_") ? 2 : 0,
    };
  }
  for (const x of r.rows) {
    const n = Number(x.values.games);
    delete x.values.avg_pts;
    const values = {
      wins: n - 1,
      losses: 1,
      win_pct: (n - 1) / n,
      period_wins: 1,
      period_losses: n - 2,
      period_ties: 1,
      avg_pts: 7,
      avg_ast: 2,
    };
    keys.forEach((k) => {
      x.values[k] = values[k];
    });
    if (keys.includes("win_pct")) x.rate_inputs = { win_pct: [n - 1, n] };
  }
  return { r, s };
}
function teamRecord(rateFirst = false) {
  const { r, s } = study(
    rateFirst ? ["win_pct", "losses", "wins"] : ["wins", "losses", "win_pct"],
  );
  delete s.period;
  delete s.player_ids;
  s.subject = "team";
  s.team_ids = [1610612748];
  s.by = ["team"];
  s.steps = [
    {
      player_id: 25,
      conditions: [
        { stat: "ast", min_value: 6 },
        { stat: "tov", max_value: 3 },
      ],
    },
  ];
  r.stages[0].keys = ["team"];
  r.notes = [playerTurnovers];
  r.note_info = [{ code: "player_turnovers" }];
  r.rows[0].keys = { team: 1610612748 };
  r.rows[0].labels = { team: "MIA" };
  return { r, s };
}
it.each([true, false])(
  "voices a verified record plus rate without turning the named player's limit into team totals (rate first %s)",
  (rateFirst) => {
    const { r, s } = teamRecord(rateFirst);
    const names = {
      generation: r.generation,
      players: [{ id: 25, name: "Chris Finch" }],
      teams: [],
    };
    for (const warm of [true, false]) {
      const plan = planStudy(
        r,
        undefined,
        warm ? names : { ...names, generation: "different" },
      );
      const { container } = render(
        <StudyHeadline plan={plan} result={r} wording="" style="Classic" />,
      );
      for (const card of [container, copyCard(container)]) {
        expect(card).toHaveTextContent(/Miami Heat went 7–1 in 8 games when/i);
        expect(card).toHaveTextContent(/87\.5%/);
        expect(card).toHaveTextContent(
          /had at least 6 assists and at most 3 turnovers/i,
        );
        expect(card).not.toHaveTextContent(
          /teammate|charged to individual|player credits/i,
        );
        if (warm) expect(card).toHaveTextContent(/when Chris Finch/);
        else {
          expect(card).toHaveTextContent(/selected player/i);
          expect(card).toHaveTextContent(/Player name unavailable/);
          expect(card).not.toHaveTextContent(/Chris Finch|Player 25/i);
        }
      }
    }
    expect(r.notes).toEqual([playerTurnovers]);
    s.steps!.push({ stat: "tov", max_value: 16 });
    expect(answerFor(r).notices).toContain(playerTurnovers);
  },
);
it("cannot tell a combined record story from contradictory win counts and percentage", () => {
  const { r } = teamRecord();
  r.rows[0].rate_inputs.win_pct = [6, 8];
  r.rows[0].values.win_pct = 0.75;
  expect(answerFor(r).single).toBeUndefined();
});
function game(kind: "wins" | "record" | "rate") {
  const { game: g } = solo(true, false);
  g.request.calculation = kind;
  if (kind === "rate") g.request.metric = "win_pct";
  g.period_measure = kind === "wins" ? "wins" : "win_pct";
  g.unit = kind === "record" ? "W–L" : kind === "rate" ? "Win %" : "wins";
  const x = g.rows[0];
  Object.assign(x.sample, { wins: 7, losses: 1, numerator: 7, denominator: 8 });
  x.value = x.answer_value = kind === "wins" ? 7 : 7 / 8;
  return g;
}
it("exports the actual outcome basis independently of format", () => {
  for (const r of [study(["wins", "losses"]).r, game("record")]) {
    const a = answerFor(r);
    const x = evidence(r, undefined, undefined, undefined, a);
    const columns = x.grid.columns.map((c) => c.name);
    expect(columns).toContain("view" in r ? "Final wins" : "Final W–L");
    expect(x.wording).toContain("Q4 appearances");
  }
});
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps final outcomes distinct from period scores on %s and its graphic",
  (style) => {
    const cases = [
      game("record"),
      study(["wins", "losses"]).r,
      study(["losses", "wins"]).r,
      game("rate"),
      study(["win_pct"]).r,
      study(["win_pct"], true).r,
      game("wins"),
      study(["wins"]).r,
    ];
    for (const [i, r] of cases.entries()) {
      const { container } = render(
        "view" in r ? (
          <StudyHeadline result={r} style={style} wording="Sample" />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      );
      for (const el of [container, copyCard(container)]) {
        expect(el).toHaveTextContent(
          /Q4 appearance|fourth.quarter appearance|played in the fourth quarter/i,
        );
        expect(el).toHaveTextContent(
          i < 3
            ? /7–1 Final W–L/
            : i < 6
              ? /87\.5% Final win/i
              : /7 Final wins/i,
        );
        expect(el).not.toHaveTextContent(/8 periods|Caption|PTS|Win % 7\/8/i);
      }
    }
  },
);
it("retains the same final basis and counts in paired labels, logs and differences", () => {
  const { r, s } = study(["win_pct"], true);
  const a = answerFor(r);
  expect(a.comparison).toBe("subjects");
  expect(a.gaps.get("win_pct")?.rate).toBe(true);
  expect(comparisonTable(r, a)?.grid.columns.map((c) => c.name)).toContain(
    "Final win %",
  );
  expect(
    logColumns(undefined, [], "pts", undefined, undefined, false, {
      ...s,
      measures: ["losses", "wins"],
    }).field("Result").featured,
  ).toBe(true);
});
it.each([
  ["period_wins", "period_losses"],
  ["period_losses", "period_wins"],
  ["period_wins", "period_losses", "period_ties"],
] satisfies Key[][])(
  "carries a verified period record and period log for %s then %s",
  (...keys) => {
    const { r, s } = study(keys as Key[]);
    const a = answerFor(r);
    expect(a.single?.readings[0]).toMatchObject({
      value: "1–6–1",
      unit: "Q4 W–L–T",
    });
    expect(a.single?.context).toContain("8");
    expect(studyFields(s).fields[0]).toBe("period_result");
    const { container } = render(
      <StudyHeadline result={r} style="Classic" wording="Sample" />,
    );
    expect(copyCard(container)).toHaveTextContent(/1–6–1 Q4 W–L–T/);
    expect(copyCard(container)).toHaveTextContent(/tied (1|one)/);
  },
);
it("shows both results of a lost quarter in a win, without inferring an unknown score", () => {
  const { s } = study(["period_wins"]);
  const stats = {
    period: "Q4",
    period_result: "L",
    team_pts: 27,
    opp_pts: 32,
    final_team_pts: 110,
    final_opp_pts: 100,
  };
  const g = { wl: "W", stats } as unknown as Game;
  const log = logColumns(
    undefined,
    [g],
    "period_result",
    undefined,
    undefined,
    false,
    s,
  );
  expect(log.field("period_result")).toMatchObject({
    label: "Q4",
    featured: true,
  });
  expect(log.cell(g, "period_result")).toBe("L 27–32");
  stats.period_result = "T";
  expect(log.cell(g, "period_result")).toBe("T");
});
it("does not infer a period record from contradicting or uncertain inputs", () => {
  const { r } = study(["period_losses", "period_wins", "period_ties"]);
  r.rows[0].values.period_ties = 0;
  expect(answerFor(r).single).toBeUndefined();
  r.rows[0].values.period_ties = 1;
  r.rows[0].evidence!.uncertain_measures = ["period_wins"];
  expect(answerFor(r).single).toBeUndefined();
});
it("keeps period credits and final results separate in one line", () => {
  const { r } = study(["avg_pts", "period_wins", "wins"]);
  const a = answerFor(r);
  expect(a.single?.readings.map((x) => x.unit)).toEqual([
    "PTS / Q4",
    "Q4 win",
    "Final wins",
  ]);
  expect(a.single?.end).not.toMatch(/averaged/);
  expect(
    studyFields(study(["avg_pts", "period_wins", "wins"]).s).fields.slice(0, 2),
  ).toEqual(["pts", "period_result"]);
});

function headline(r: StudyResult | ReturnType<typeof game>, style: string) {
  return render(
    "view" in r ? (
      <StudyHeadline result={r} style={style} wording="Sample" />
    ) : (
      <GameHeadline result={r} style={style} />
    ),
  ).container;
}
function byOutcome() {
  const { game: g, study: r } = pair();
  g.request.player_ids = [9];
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.player_ids = [9];
  s.by = g.request.group_by = ["player", "outcome"];
  r.stages[0].keys = s.by;
  for (const data of [g, r]) {
    data.rows.forEach((x) => {
      const wl =
        ("sample" in x ? x.player_id : x.keys.player) === 9 ? "W" : "L";
      if ("sample" in x) {
        x.player_id = 9;
        x.player_name = "North Park";
        x.group = { player: 9, outcome: wl };
        x.sample.wins = wl === "W" ? 8 : 0;
        x.sample.losses = wl === "L" ? 4 : 0;
      } else {
        x.keys = { player: 9, outcome: wl };
        x.labels = { player: "North Park", outcome: wl };
      }
    });
  }
  return [g, r];
}
it.each(["Classic", "Context", "Minimal", "Comparison"])(
  "distinguishes a period result from the final result defining its samples in %s",
  (style) => {
    for (const r of byOutcome()) {
      const a = answerFor(r);
      expect(a.comparison).toBe("dimension");
      const card = headline(r, style);
      const plot = render(<AnswerChart answer={a} />).container;
      for (const el of [card, copyCard(card), plot]) {
        expect(el).toHaveTextContent(/Full-game wins/i);
        expect(el).toHaveTextContent(/Full-game losses/i);
        expect(el).toHaveTextContent("Q4 appearances");
        expect(el).not.toHaveTextContent("in full-game");
      }
      const table = comparisonTable(r, a)!;
      expect(table.grid.columns[0].name).toBe("Final result");
      expect(panelSize(table.grid).cells[0]).toBeGreaterThanOrEqual(136);
      expect(table.grid.rows.map((x) => x[0]).sort()).toEqual([
        "Full-game losses",
        "Full-game wins",
      ]);
      expect(table.wording).toContain("Q4 appearances");
    }
  },
);
it.each(["Classic", "Context", "Minimal", "Comparison"])(
  "keeps the game outcome on a filtered line and on both counts in %s",
  (style) => {
    const { game: g, study: r } = solo(true, true);
    for (const x of [g, r]) {
      const a = answerFor(x);
      expect(a.single?.standalone).toMatch(
        /Q4 appearances.*Full-game wins.*5\+ AST/i,
      );
      const el = headline(x, style);
      expect(copyCard(el)).toHaveTextContent(/Q4 appearances.*full-game wins/i);
    }
    const count = pair(true);
    const stage = count.study.request.stages[0];
    if (stage.kind !== "games") throw Error();
    stage.steps = count.game.request.steps = [{ wl: "L" }];
    stage.period = count.game.request.period = "Q4";
    for (const x of [count.game, count.study]) {
      const a = answerFor(x);
      const el = headline(x, style);
      expect(copyCard(el)).toHaveTextContent(
        /Q4 appearances.*full-game losses/i,
      );
      expect(comparisonTable(x, a)?.wording).toContain("Full-game losses");
    }
  },
);
it("keeps ordinary outcomes short when the stats are for the full game", () => {
  const { game: g, study: r } = solo(false, true);
  for (const x of [g, r])
    expect(headline(x, "Classic")).not.toHaveTextContent(
      /Full-game|Q4 appearances/i,
    );
});

function periodSplit(keys: Key[]) {
  const { r, s } = study(keys, true);
  s.by = ["player", "outcome"];
  s.player_ids = [9];
  r.stages[0].keys = s.by;
  for (const row of r.rows) {
    const wl = row.keys.player === 9 ? "W" : "L";
    row.keys = { player: 9, outcome: wl };
    row.labels = { player: "North Park", outcome: wl };
    if (keys.includes("wins"))
      row.values.wins = wl === "W" ? row.values.games : 0;
    if (keys.includes("losses"))
      row.values.losses = wl === "L" ? row.values.games : 0;
  }
  return r;
}
it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "binds a period record to each full-game sample in %s",
  (style) => {
    const r = periodSplit(["period_wins", "period_losses", "period_ties"]);
    const a = answerFor(r);
    expect(a.comparison).toBe("dimension");
    const card = copyCard(headline(r, style));
    expect(card).toHaveTextContent(
      /Full-game wins.*1–6–1 Q4 W–L–T.*Full-game losses.*1–2–1 Q4 W–L–T/,
    );
    expect(card).not.toHaveTextContent(/groups|by 4|by 6|Period wins/i);
    const chart = render(<AnswerChart answer={a} />).container;
    expect(chart).toHaveTextContent(/Q4 wins/);
    const grid = comparisonTable(r, a)?.grid;
    expect(grid?.columns.map((x) => x.name)).toEqual([
      "Final result",
      "GP",
      "Q4 wins",
      "Q4 losses",
      "Q4 ties",
      "First / last",
    ]);
    expect(grid?.rows[0].slice(1, 5)).toEqual(["4", "1", "2", "1"]);
  },
);
it("keeps the unit of a quarter credit in mixed splits and does not imply a new rate", () => {
  const r = periodSplit(["avg_pts", "period_wins", "wins", "losses"]);
  r.rows[1].values.period_wins = 3;
  const a = answerFor(r);
  expect(a.comparison).toBe("dimension");
  expect(a.operands.map((x) => x.groups.outcome)).toEqual(["W", "L"]);
  expect(a.gaps.get("period_wins")?.delta).toBe(2);
  expect(headline(r, "Classic")).toHaveTextContent(
    /3 Q4 wins.*7\.0 PTS \/ Q4.*1 Q4 win/,
  );
  expect(comparisonTable(r, a)?.grid.columns.map((x) => x.name)).toContain(
    "Final wins",
  );
});
it("cannot claim a period record from impossible, missing, uncertain or conflicting credits", () => {
  for (const fail of [
    "too many",
    "missing",
    "uncertain",
    "result",
    "fraction",
  ]) {
    const r = periodSplit([
      "period_wins",
      "period_losses",
      "period_ties",
      "wins",
    ]);
    const x = r.rows[0];
    if (fail === "too many") x.values.period_ties = 3;
    if (fail === "missing") x.values.period_losses = null;
    if (fail === "uncertain") x.evidence.uncertain_measures = ["period_wins"];
    if (fail === "result") x.values.wins = 1;
    if (fail === "fraction") x.values.period_ties = 0.5;
    const a = answerFor(r);
    expect(a.comparison, fail).toBeUndefined();
    expect(a.gaps.size, fail).toBe(0);
  }
});

it("describes equal quarter-win counts as a tie, not an equal win rate", () => {
  const r = periodSplit(["period_wins"]);
  expect(headline(r, "Classic")).toHaveTextContent(/same number of Q4 wins/);
});
it("keeps both records distinct for two named players", () => {
  const { r } = study(["period_wins", "period_losses", "period_ties"], true);
  const a = answerFor(r);
  expect(a.records?.get(a.ordered[0].drill)?.value).toBe("1–6–1");
  for (const style of ["Classic", "Comparison"]) {
    const card = copyCard(headline(r, style));
    expect(card).toHaveTextContent(
      /North Park.*1–6–1 Q4 W–L–T.*East Lake.*1–2–1 Q4 W–L–T/,
    );
    expect(card).not.toHaveTextContent(/higher|led |scale|by 4/);
  }
});

function outcomeChart(r: StudyResult | ReturnType<typeof game>) {
  const a = answerFor(r);
  const collect = vi.fn(() => () => {});
  const games = Array.from({ length: 8 }, (_, i) => ({
    game_id: "002250000" + i,
    game_date: "2025-10-2" + i,
    team_id: 1,
    opponent_team_id: 2,
    team_abbr: "BOS",
    opponent_team_abbr: "ATL",
    wl: i ? "W" : "L",
    venue: "home",
    pts: 3,
    ast: 1,
    reb: 1,
    stats: {
      period: "Q4",
      margin: i === 1 ? 4 : i === 2 ? 0 : -3,
      team_pts: i === 1 ? 32 : i === 2 ? 28 : 25,
      opp_pts: 28,
      final_margin: i ? 11 : -2,
      final_team_pts: i ? 110 : 97,
      final_opp_pts: 99,
    },
  })) as Game[];
  const drawer = {
    key: "sample",
    label: "Sample",
    games,
    collect,
    fields: ["pts", "ast"],
    origin: {},
    file: { type: "game" },
    drill: a.rows[0].drill,
  } as unknown as import("./useSampleEvidence").PlotSource;
  const { container } = render(<AnswerChart answer={a} plots={[drawer]} />);
  return { collect, container, ui: within(container) };
}
it("starts a full-game record on a quarter sample with the actual record, not a scoring trend", () => {
  for (const r of [game("record"), study(["losses", "wins"]).r]) {
    const { collect, container, ui } = outcomeChart(r);
    expect(container).toHaveTextContent(/Final W–L/i);
    expect(container).toHaveTextContent(/7–1 · 87\.5%/);
    expect(ui.getByText("Summary")).toHaveAttribute("aria-pressed", "true");
    expect(collect).not.toHaveBeenCalled();
    fireEvent.click(ui.getByText("Trend"));
    expect(ui.getByLabelText("Chart measure")).toHaveDisplayValue(
      "Final margin",
    );
    expect(container).toHaveTextContent(/Won by 11/);
    expect(
      ui.getByRole("button", { name: "Oct 20, 2025 · Lost by 2" }),
    ).toBeEnabled();
  }
});
it("plots period results with ties, a period margin and no invented win rate", () => {
  const { r } = study(["period_losses", "period_wins"]);
  const { container, ui } = outcomeChart(r);
  expect(container).toHaveTextContent(/Q4 W–L–T/);
  expect(container).toHaveTextContent(/Wins1.*Losses6.*Ties1/);
  expect(container).not.toHaveTextContent(/Win %|87\.5%/);
  fireEvent.click(ui.getByText("Trend"));
  expect(ui.getByLabelText("Chart measure")).toHaveDisplayValue("Q4 margin");
  expect(
    ui.getByRole("button", { name: "Oct 21, 2025 · Won Q4 by 4" }),
  ).toBeEnabled();
  expect(
    ui.getByRole("button", { name: "Oct 22, 2025 · Tied Q4" }),
  ).toBeEnabled();
  fireEvent.click(ui.getByText("Distribution"));
  expect(container.querySelector(".buckets")).toHaveTextContent("−4 to −3");
});

it("only charts a recorded margin in the requested scope with agreeing scores", () => {
  const a = answerFor(game("record"));
  const valid = {
    period: "Q4",
    team_pts: 24,
    opp_pts: 18,
    margin: 6,
    final_team_pts: 96,
    final_opp_pts: 98,
    final_margin: -2,
  };
  const choose = (stats: object) =>
    resultSeries(a, [{ stats, wl: "L" } as Game])?.key;
  expect(choose(valid)).toBe("final_margin");
  for (const diff of [
    { final_margin: null },
    { final_margin: 6 },
    { period: "Q3" },
    { final_margin: 2, final_opp_pts: 94 },
    { final_team_pts: null },
  ]) {
    expect(choose({ ...valid, ...diff })).toBeUndefined();
  }
});

function recordPair() {
  const g = pair().game;
  g.request.calculation = "record";
  g.period_measure = "win_pct";
  g.unit = "W–L";
  for (const x of g.rows) {
    const n = x.sample.performances;
    x.value = x.answer_value = (n - 1) / n;
    Object.assign(x.sample, { wins: n - 1, losses: 1 });
  }
  return [
    g,
    study(["wins", "losses"], true).r,
    study(["losses", "wins"], true).r,
  ];
}
it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "compares final records by win rate across different GP and both count orders on %s",
  (style) => {
    for (const r of recordPair()) {
      const a = answerFor(r),
        c = headline(r, style);
      const plot = render(<AnswerChart answer={a} />).container;
      for (const el of [c, copyCard(c), plot]) {
        expect(el).toHaveTextContent(/7–1/);
        expect(el).toHaveTextContent(/3–1/);
        expect(el).toHaveTextContent(/87\.5%/);
        expect(el).toHaveTextContent(/75\.0%/);
        expect(el).toHaveTextContent(/Q4 appearances/);
        expect(el).toHaveTextContent(/12\.5 percentage points/);
        expect(el).not.toHaveTextContent(
          /more wins|tied.*losses|Wins by|Losses by|no verified/i,
        );
      }
      const { grid } = comparisonTable(r, a)!;
      expect(grid.columns.map((c) => c.name)).toEqual([
        "Player",
        "GP",
        "Final W–L",
        "Win %",
        "First / last",
      ]);
      const sorted = grid.rows.map((x) => x.slice(0, 4));
      const north = ["North Park", "8", "7–1", "87.5%"];
      const east = ["East Lake", "4", "3–1", "75.0%"];
      expect(sorted).toEqual("view" in r ? [east, north] : [north, east]);
    }
  },
);
it("requires a complete, consistent final outcome for every appearance before comparing records", () => {
  for (const r of recordPair()) {
    const [x] = r.rows;
    if ("sample" in x) x.sample.losses = 2;
    else x.values.losses = 2;
    const a = answerFor(r);
    expect(a.gaps.size).toBe(0);
    expect(a.comparison).toBeUndefined();
  }
});
it("doesn’t use unrelated inputs as the denominator of a verified venue record", () => {
  const r = pair().game;
  r.request.calculation = "record";
  r.request.player_ids = [9];
  r.request.group_by = ["player", "venue"];
  delete r.request.period;
  r.unit = "W–L";
  for (const [i, x] of r.rows.entries()) {
    x.player_id = 9;
    x.player_name = "North Park";
    x.label = "North Park";
    x.group = { player: 9, venue: i ? "away" : "home" };
    const n = x.sample.performances;
    x.value = x.answer_value = (n - 1) / n;
    Object.assign(x.sample, { wins: n - 1, losses: 1 });
  }
  r.differences = { primary: 0.125 };
  expect(answerFor(r).gaps.get("primary")?.delta).toBe(0.125);
  r.differences = {};
  expect(answerFor(r).gaps.size).toBe(0);
  r.differences.primary = 0.126;
  expect(answerFor(r).gaps.size).toBe(0);
});

it("names period sort and inspection fields from the typed period, including beside final-game counts", () => {
  const { r } = study(["period_wins", "period_ties", "wins"]);
  for (const k of ["period_wins", "period_ties", "wins"])
    r.columns[k].label = "Assists per game";
  expect(columnLabel(r, "period_wins")).toBe("Q4 wins");
  expect(columnLabel(r, "period_ties")).toBe("Q4 ties");
  expect(columnLabel(r, "wins")).toBe("Final game wins");
});

function mixedRecord(keys: ("wins" | "losses" | "avg_pts" | "avg_ast")[]) {
  const { game: g } = solo(false, false);
  const { r, s } = study(keys);
  delete s.period;
  if (r.columns.avg_pts) r.columns.avg_pts.unit = "PTS/G";
  if (r.columns.avg_ast) r.columns.avg_ast.unit = "AST/G";
  g.request.analysis = {
    version: "1",
    measures: keys,
    minimums: [],
    having: [],
    within: [],
  };
  Object.assign(g.rows[0].sample, { wins: 7, losses: 1 });
  const values = { wins: 7, losses: 1, avg_pts: 7, avg_ast: 2 };
  g.rows[0].values = Object.fromEntries(keys.map((k) => [k, values[k]]));
  g.rows[0].value = g.rows[0].answer_value = values[keys[0]];
  g.request.calculation = keys[0] === "wins" ? "wins" : "average";
  return [g, r] as const;
}
it.each(["Classic", "Comparison", "Minimal", "Context"])(
  "gives one exact W–L slot to mixed lines before density in %s",
  (style) => {
    for (const r of mixedRecord(["wins", "losses", "avg_pts", "avg_ast"])) {
      const a = answerFor(r);
      expect(a.single?.readings.map((c) => c.unit)).toEqual([
        "W–L",
        "PPG",
        "APG",
      ]);
      const h = headline(r, style);
      for (const el of [h, copyCard(h)]) {
        expect(el).toHaveTextContent(/7–1 W–L.*7.0 PPG.*2.0 APG/);
        expect(el.textContent?.match(/7–1/g)).toHaveLength(1);
        expect(el).toHaveTextContent(/8 games/);
      }
      expect(a.measures.map((c) => c.key)).toEqual([
        "wins",
        "losses",
        "avg_pts",
        "avg_ast",
      ]);
      expect(a.single?.dense).toBe(false);
    }
  },
);
it("keeps the first requested measure and preserves a standalone win count", () => {
  for (const r of mixedRecord(["avg_pts", "losses", "wins"])) {
    const a = answerFor(r);
    expect(a.single?.readings.map((c) => c.unit)).toEqual(["PPG", "W–L"]);
  }
  const { r } = study(["wins", "avg_pts"]);
  expect(answerFor(r).single?.readings.map((c) => c.unit)).toEqual([
    "Final wins",
    "PTS / Q4",
  ]);
});
it("separates final records from outcomes of a selected period and refuses a mismatched denominator", () => {
  const { r } = study(["wins", "losses", "period_wins", "avg_ast"]);
  expect(answerFor(r).single?.readings.map((c) => c.unit)).toEqual([
    "Final W–L",
    "Q4 win",
    "AST / Q4",
  ]);
  const mismatch = study(["avg_pts", "losses", "wins"]).r;
  mismatch.rows[0].values.losses = 2;
  expect(answerFor(mismatch).single).toBeUndefined();
});

it("uses the verified club in a mixed line without extending that identity into another season", () => {
  const [, r] = mixedRecord(["wins", "losses", "avg_ast"]);
  const stage = r.request.stages[0];
  if (stage.kind !== "games") throw Error();
  stage.team_ids = [1610612743];
  expect(headline(r, "Classic")).toHaveTextContent(
    /8 games for the Denver Nuggets/,
  );
  stage.season = "2005-06";
  stage.team_ids = [1610612760];
  expect(headline(r, "Classic")).not.toHaveTextContent(/Thunder/);
});

it.each(["period_ties", "period_losses", "period_wins"] as Key[])(
  "defines %s from scoring within the requested period, regardless of the final score",
  (key) => {
    const { r } = study([key, "wins", "losses"]);
    const plan = planStudy(r);
    for (const style of ["Minimal", "Classic", "Comparison", "Context"]) {
      const card = render(
        <StudyHeadline result={r} plan={plan} style={style} wording="" />,
      ).container;
      for (const el of [card, copyCard(card)])
        expect(el).toHaveTextContent(/compare only points scored in Q4/i);
    }
    expect(
      answerFor(study(["wins", "losses"]).r).notices.join(" "),
    ).not.toMatch(/compare only points/i);
  },
);
