import { evidence } from "./evidence";
import { plotScope } from "./answerPlot";
import { it, expect } from "vitest";
import { render } from "@testing-library/react";
import { pair, solo } from "../../test/answerSamples";
import type { Metric } from "../../api/search";
import { gameCell, gameLabel } from "./logs";
import { answerFor } from "./answer";
import { GameHeadline } from "../results/patterns/GameAnswer";
import { plottedAverage, seriesFields } from "./answerPlot";
import { copyCard } from "./snapshot";
import { display } from "./split";
import { Histogram } from "./ChartViews";

function player(metric: Metric, value: number, period = false) {
  const { game } = solo(period, false);
  game.request.metric = metric;
  game.request.calculation = metric === "usg_pct" ? "rate" : "average";
  game.request.steps = [{ venue: "away" }, { last: 8 }];
  game.unit = "WIRE ONLY";
  const row = game.rows[0];
  row.value = row.answer_value = row.sample.average = value;
  row.sample.total = value * 8;
  return game;
}

for (const [metric, value, log, wording] of [
  ["usg_pct", 31.25, "USG%", "estimated usage rate of 31.3%"],
  [
    "pregame_pct",
    0.6427,
    "Pregame win %",
    "average team pregame win percentage of 64.27%",
  ],
  ["game_score", 21.555, "Game Score", "average Game Score of 21.6"],
  ["experience_years", 7, "Experience", "7.0 years of NBA experience"],
  ["overtimes", 0.25, "OT periods", "0.3 overtime periods per game"],
] as const) {
  it(
    "carries " + metric + " through the standalone copy, game log and chart",
    () => {
      const game = player(metric, value);
      const a = answerFor(game);
      const card = render(
        <GameHeadline result={game} style="Classic" />,
      ).container;
      for (const node of [card, copyCard(card)]) {
        expect(node).toHaveTextContent(wording);
        expect(node).not.toHaveTextContent(
          /WIRE ONLY|EXPERIENCE YEARS total|averaged .*game score/i,
        );
      }
      expect(gameLabel(metric)).toBe(log);
      expect(seriesFields([metric, "pts"], () => true)[0]).toBe(metric);
      const ref = plottedAverage(a, a.rows[0], metric);
      expect(ref.reading?.raw).toBe(value);
      expect(ref.unit).toBe(a.measures[0].label);
    },
  );
}
it("keeps whole-game overtime separate from a qualifying half", () => {
  const game = player("overtimes", 0, true);
  game.request.period = "H1";
  const card = render(<GameHeadline result={game} style="Classic" />).container;
  expect(card).toHaveTextContent("OT periods/G");
  expect(card).toHaveTextContent("included no overtime");
  expect(card).toHaveTextContent("first-half appearance");
  expect(card).not.toHaveTextContent(/OT periods \/ H1|first-half overtime/i);
  expect(gameCell({ stats: { overtimes: -0 } } as never, "overtimes")).toBe(
    "0",
  );
});
it("never rescales an advanced percentage as a fraction", () => {
  expect(display(32.5, "usg_pct")).toBe("32.5%");
  expect(display(0.325, "pregame_pct")).toBe("32.50%");
  expect(display(0.325, "fg_pct")).toBe("32.5%");
  const card = render(
    <Histogram
      metric="usg_pct"
      games={[1, 2, 3]}
      series={[25, 28.45, 33.5]}
      pick={() => {}}
    />,
  ).container;
  expect(card).not.toHaveTextContent(/\d{4}%/);
  expect(card).toHaveTextContent(/30%/);
});
it("uses the pooled rating from the answer for both compatible request variants", () => {
  for (const calculation of ["average", "rate"] as const) {
    const game = player("off_rating", 112.785);
    game.request.calculation = calculation;
    game.request.subject = "team";
    game.request.player_ids = [];
    game.request.team_ids = [99];
    const row = game.rows[0];
    row.group = { team: 99 };
    row.team_id = 99;
    row.player_id = null;
    row.label = "West Stars";
    const a = answerFor(game);
    expect(plottedAverage(a, a.rows[0], "off_rating").reading?.raw).toBe(
      112.785,
    );
    expect(seriesFields(["off_rating", "pts"], () => true)[0]).toBe(
      "off_rating",
    );
    expect(gameLabel("off_rating")).toBe("OffRtg");
  }
});

function means(metric: Metric, win: boolean) {
  const { game } = pair();
  delete game.request.period;
  game.request.metric = metric;
  game.request.calculation = "average";
  game.unit = "Team percentage";
  const [a, b] = game.rows;
  for (const [r, p] of [
    [a, win ? 0.6 : 0.5],
    [b, 0.5],
  ] as const) {
    r.sample.average = r.value = r.answer_value = p;
    r.sample.total = null;
    r.sample.team_games = r.sample.games = r.sample.performances;
  }
  game.comparison = {
    first: 9,
    second: 2,
    differences: { primary: win ? 0.1 : 0 },
    relative: { primary: win ? 0.2 : 0 },
  };
  return game;
}

it("compares verified team-game means without passing off an absent shooting denominator as valid", () => {
  const pair = means("pregame_pct", true);
  const a = answerFor(pair);
  expect(a.gaps.get("primary")).toMatchObject({
    rate: true,
    delta: 0.1,
    unit: "percentage points",
  });
  expect(
    answerFor(means("standing_pct", false)).gaps.get("primary")?.delta,
  ).toBe(0);
  const text = render(<GameHeadline result={pair} style="Classic" />).container;
  expect(text).toHaveTextContent(/team.+10.0 percentage points/i);
  expect(text).not.toHaveTextContent("led Lake");
  expect(answerFor(means("fg_pct", true)).gaps.size).toBe(0);
  const [r] = pair.rows;
  r.sample.team_games = 1;
  expect(answerFor(pair).gaps.size).toBe(0);
  r.sample.team_games = r.sample.performances;
  pair.comparison!.differences.primary = -0.1;
  expect(answerFor(pair).gaps.size).toBe(0);
});
it("keeps the team-game denominator through split order and rejects an unrelated wire delta", () => {
  const game = means("standing_pct", true);
  game.request.player_ids = [9];
  game.request.group_by = ["player", "outcome"];
  game.rows.forEach((r, i) => {
    r.player_id = 9;
    r.player_name = r.label = "North Park";
    r.group = { player: 9, outcome: i ? "W" : "L" };
  });
  delete game.comparison;
  game.differences = { primary: 0.1 };
  const x = answerFor(game);
  expect(x.operands.map((s) => s.groups.outcome)).toEqual(["W", "L"]);
  expect(x.gaps.get("primary")).toMatchObject({ rate: true, delta: -0.1 });
  game.differences.primary = 0;
  expect(answerFor(game).gaps.size).toBe(0);
  game.differences.primary = 0.1;
  game.rows[1].sample.average = null;
  expect(answerFor(game).gaps.size).toBe(0);
});

it("keeps weighted usage exposures out of the makes/attempts position", () => {
  const pair = means("usg_pct", true);
  pair.request.calculation = "rate";
  pair.comparison!.differences.primary = 10;
  for (const [i, r] of pair.rows.entries()) {
    r.sample.average = r.value = r.answer_value = i ? 50 : 60;
    r.sample.numerator = i ? 12.5 : 15;
    r.sample.denominator = 25;
  }
  const a = answerFor(pair);
  expect(a.gaps.get("primary")?.delta).toBe(10);
  expect(a.rows[1].values.primary.inputs).toEqual([12.5, 25]);
  const card = render(<GameHeadline result={pair} style="Classic" />).container;
  expect(card).not.toHaveTextContent("12.5/25");
  expect(card).toHaveTextContent("10.0 percentage points");
  pair.rows[0].sample.denominator = 0;
  expect(answerFor(pair).gaps.size).toBe(0);
});

function entering() {
  const r = means("pregame_pct", true);
  r.excluded = 2;
  r.notes = [
    "method phrased differently",
    "reason phrased differently",
    "Special review warning",
  ];
  r.note_info = [
    { code: "equal_games" },
    { code: "excluded_context", count: 2 },
    null,
  ];
  return r;
}
it("shares defined pregame means and the missing prior records without declaring a gap", () => {
  const r = entering(),
    a = answerFor(r);
  expect(a.layout).toBe("subjects");
  expect(a.comparable).toBe(false);
  expect(a.gaps.size).toBe(0);
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const { container } = render(<GameHeadline result={r} style={style} />);
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/North Park.*60.00%.*East Lake.*50.00%/);
      expect(el).toHaveTextContent(
        /team.*entering.*2 appearances excluded.*no prior record.*Special review warning/i,
      );
      expect(el).not.toHaveTextContent(
        /percentage points|led|phrased differently|each player.s Pregame win %/i,
      );
    }
  }
  const table = evidence(r, undefined, undefined, undefined, a);
  for (const scope of [plotScope(a), table.wording]) {
    expect(scope).toMatch(
      /team.*entering.*2 appearances excluded.*no prior record/i,
    );
  }
  expect(table.grid.rows.flat().join(" ").replace(/\s+/g, " ")).toMatch(
    /North Park.*60.00%.*East Lake.*50.00%/,
  );
});
it("declines the pregame explanation for other exclusions, inconsistent credits and missing prior-record evidence", () => {
  for (const bad of [
    (r: ReturnType<typeof means>) => {
      r.excluded = 3;
    },
    (r: ReturnType<typeof means>) => {
      r.note_info?.splice(0, 1);
    },
    (r: ReturnType<typeof means>) => {
      r.rows[0].sample.team_games = 1;
    },
    (r: ReturnType<typeof means>) => {
      r.rows[0].answer_value = 0.4;
    },
    (r: ReturnType<typeof means>) => {
      r.request.metric = "standing_pct";
    },
    (r: ReturnType<typeof means>) => {
      r.complete = false;
    },
    (r: ReturnType<typeof means>) => {
      r.rows[1].player_id = r.rows[0].player_id;
    },
    (r: ReturnType<typeof means>) => {
      r.has_more = true;
    },
    (r: ReturnType<typeof means>) => {
      r.qualified = { ...r.qualified, performances: 13 };
    },
  ]) {
    const r = entering();
    bad(r);
    const a = answerFor(r);
    expect(a.gaps.size).toBe(0);
    expect(plotScope(a), String(bad)).not.toMatch(/no prior record/i);
    expect(a.layout).not.toBe("subjects");
  }
});

it("describes prior team records, including each subject's omissions independent of the sort", () => {
  const r = entering();
  const note = r.note_info![1]!;
  Object.assign(note, {
    by_subject: [
      [2, 0],
      [9, 2],
    ],
  });
  for (const rows of [r.rows, [...r.rows].reverse()]) {
    const result = { ...r, rows };
    const a = answerFor(result);
    const screen = render(
      <GameHeadline result={result} style="Classic" />,
    ).container;
    for (const item of [screen, copyCard(screen)]) {
      expect(item).toHaveTextContent(/team win % before tipoff/i);
      expect(item).toHaveTextContent(/GP (?:counts|includes|excludes)/i);
      expect(item).toHaveTextContent(/Park 2/i);
      expect(item).toHaveTextContent(/Lake 0/i);
      expect(item).not.toHaveTextContent(
        /forecast|percentage points|betting|odds/i,
      );
    }
    expect(plotScope(a)).toMatch(/Park 2/i);
    expect(
      evidence(result, undefined, undefined, undefined, a).wording,
    ).toMatch(/Lake 0/i);
    expect(a.gaps.size).toBe(0);
  }
  Object.assign(note, {
    by_subject: [
      [2, 1],
      [9, 1],
    ],
  });
  expect(answerFor(r).pregame?.text).toMatch(/one (each|per player)/i);
  for (const values of [
    [
      [2, 1],
      [777, 1],
    ],
    [
      [9, 1],
      [9, 1],
    ],
    [
      [9, 3],
      [2, -1],
    ],
    [
      [2, 0],
      [9, 1],
    ],
    undefined,
  ]) {
    Object.assign(note, { by_subject: values });
    const text = answerFor(r).pregame?.text;
    expect(text).toContain("2 appearances excluded");
    expect(text).not.toMatch(/one each|Lake [0-9]|Park [0-9]/i);
  }
});
