import { GameLog } from "./Games";
import { games } from "../../test/singleFixture";
import { describe, it, expect } from "vitest";
import { render, fireEvent } from "@testing-library/react";
import { solo } from "../../test/answerSamples";
import { studyLog } from "./studyGames";
import { planStudy } from "./presentation";
import { evidence } from "./evidence";
import { copyCard } from "./snapshot";
import StudyHeadline from "./StudyHeadline";

function rates(op: "ratio" | "per_minute", duration: number) {
  const { study: r, s } = solo(false, false);
  const row = r.rows[0];
  delete r.columns.avg_pts;
  delete row.values.avg_pts;
  const column = (id: string, value: number, unit: string) => {
    r.columns[id] = {
      ...r.columns.games,
      unit,
      label: id,
      precision: unit.endsWith("min") ? 4 : 0,
    };
    row.values[id] = value;
  };
  column("total_minutes", 235, "min");
  s.measures = ["total_minutes"];
  s.compute = [];
  for (const [stat, v] of [
    ["ast", 58],
    ["pts", 159],
    ["reb", 43],
    ["tov", 12],
  ] as const) {
    const input = "total_" + stat,
      raw = "input_" + stat,
      output = "output_" + stat;
    s.measures.push(input);
    s.compute.push(
      { id: raw, op, args: [input, "total_minutes"] },
      { id: output, op: "product", args: [raw, duration] },
    );
    column(input, v, stat.toUpperCase());
    column(raw, v / 235, stat.toUpperCase() + "/min");
    column(
      output,
      (v * duration) / 235,
      stat.toUpperCase() + "/" + duration + " min",
    );
  }
  return { r, s, row };
}

it("plans a dated single once, keeping the one evidence target and title", () => {
  const { study: r } = solo(false, false);
  const plan = planStudy(r);
  expect(plan.answer.single).toBeDefined();
  expect(plan.story).toBeUndefined();
  expect(plan.step).toBe("Game sample");
  expect(studyLog(r, plan.story, plan.answer)).toMatchObject({
    id: 9,
    total: 8,
    drill: 0,
    fields: ["pts", "reb", "ast"],
  });
});
for (const op of ["ratio", "per_minute"] as const)
  describe(op, () => {
    it.each(["Classic", "Context", "Comparison", "Minimal"])(
      "keeps a line per 36 on %s and puts the requested credits before minutes",
      (style) => {
        const { r } = rates(op, 36);
        const plan = planStudy(r);
        expect(plan.answer.single).toBeDefined();
        expect(plan.step).toBe("Calculation");
        expect(plan.answer.single?.readings.map((x) => x.value)).toEqual([
          "8.9",
          "24.4",
          "6.6",
        ]);
        const target = studyLog(r, plan.story, plan.answer);
        expect(target?.fields.slice(0, 3)).toEqual(["ast", "pts", "reb"]);
        expect(target?.fields).toContain("minutes");
        const { container } = render(
          <StudyHeadline result={r} style={style} wording="unrelated" />,
        );
        for (const x of [container, copyCard(container)]) {
          expect(x).toHaveTextContent(/North Park.*8\.9.*24\.4/);
          expect(x).toHaveTextContent(/per 36 minutes/i);
          expect(x).toHaveTextContent(/8 games/);
          expect(x.textContent?.match(/235\sminutes/g)).toHaveLength(1);
          expect(x).not.toHaveTextContent(
            /per game|1 player|total_minutes|input_|output_|0\.246/,
          );
        }
        const grid = evidence(r, undefined, plan);
        expect(grid.wording).toMatch(/per 36 minutes/i);
        expect(grid.grid.columns.slice(2, 6).map((c) => c.name)).toEqual([
          "AST/36 min",
          "PTS/36 min",
          "REB/36 min",
          "TOV/36 min",
        ]);
        expect(grid.grid.rows[0]).toContain("1.8");
      },
    );
    it("keeps one appearance and other scales distinct", () => {
      const { r, row } = rates(op, 48);
      row.values.games = 1;
      // A one-game rate is still normalized, not the actual box score.
      const line = planStudy(r).answer.single;
      expect(line?.lead).not.toMatch(/scored/);
      expect(line?.standalone).toMatch(/per 48 minutes/i);
      expect(line?.lead).not.toMatch(/per game/i);
    });
  });
it("never gives a per-minute label to unproved or combined scales", () => {
  const { r, s } = rates("ratio", 36);
  s.compute![1].args![1] = 48;
  r.columns.output_ast.unit = "AST/48 min";
  expect(planStudy(r).answer.single).toBeUndefined();
  s.compute![1].args![1] = 36;
  r.columns.output_ast.unit = "AST/36 min";
  s.compute![0].args![1] = "total_reb";
  expect(planStudy(r).answer.single).toBeUndefined();
});

function minutes(op: "ratio" | "per_minute", pair: boolean) {
  const { r, s, row } = rates(op, 36);
  s.measures = ["total_minutes", "total_pts"];
  s.compute = [{ id: "avg_reb", op, args: ["total_pts", "total_minutes"] }];
  const keep = ["first_date", "last_date", "games", ...s.measures];
  r.columns = Object.fromEntries(
    Object.entries(r.columns).filter(([key]) => keep.includes(key)),
  );
  r.columns.avg_reb = {
    ...r.columns.total_pts,
    label: "avg_reb",
    unit: "PTS/min",
    precision: 4,
  };
  row.values = {
    games: 8,
    first_date: row.values.first_date,
    last_date: row.values.last_date,
    total_pts: 152,
    total_minutes: 235,
    avg_reb: 152 / 235,
  };
  if (pair) {
    s.player_ids = [9, 2];
    r.group_count = 2;
    r.stages[0].groups = 2;
    r.rows.push({
      ...row,
      keys: { player: 2 },
      labels: { player: "East Lake" },
      values: {
        ...row.values,
        games: 7,
        total_pts: 130,
        total_minutes: 199,
        avg_reb: 130 / 199,
      },
    });
  }
  return r;
}

for (const op of ["per_minute", "ratio"] as const) {
  it(
    "binds one minute to the input in a single player sample via " + op,
    () => {
      const r = minutes(op, false);
      const plan = planStudy(r);
      expect(plan.answer.single?.basis).toBe("235 minutes");
      expect(plan.answer.measures[0]).toMatchObject({
        metric: "pts",
        perMinutes: 1,
        label: "PTS/min",
      });
      expect(
        [plan.answer.single?.lead, plan.answer.single?.figure].join("").trim(),
      ).toMatch(/averaged 0\.6468 points per minute/);
      const target = studyLog(r, plan.story, plan.answer);
      expect(target?.fields[0]).toBe("pts");
      expect(target?.fields).toContain("minutes");
    },
  );
  it("compares per minute using both underlying clocks via " + op, () => {
    const r = minutes(op, true);
    const plan = planStudy(r);
    expect(plan.answer.comparison).toBe("subjects");
    expect(plan.answer.gaps.get("avg_reb")?.delta).toBe(152 / 235 - 130 / 199);
    for (const style of ["Classic", "Minimal", "Comparison", "Context"]) {
      const { container } = render(
        <StudyHeadline result={r} style={style} wording="Other" />,
      );
      for (const el of [container, copyCard(container)]) {
        expect(el).toHaveTextContent(/North Park.*0\.6468.*East Lake.*0\.6533/);
        expect(el).toHaveTextContent(/0\.0065 more points per minute/);
        expect(el).toHaveTextContent(
          /North Park.*235 minutes.*East Lake.*199 minutes/,
        );
        expect(el).not.toHaveTextContent(
          /Players ·|RPG|per game|1 minutes| · 2025-/,
        );
        if (style === "Comparison")
          expect(el).toHaveTextContent(/scale 0.* to 0\.6533/);
      }
    }
    r.rows[0].values.total_minutes = 0;
    expect(planStudy(r).answer.gaps.size).toBe(0);
  });
}

it("keeps the sentence about the sample clock readable without rounding the calculation", () => {
  const { r, row } = rates("ratio", 36),
    minutes = 235 + 34 / 60;
  row.values.total_minutes = minutes;
  for (const stat of ["pts", "reb", "ast", "tov"]) {
    const credit = Number(row.values["total_" + stat]);
    row.values["input_" + stat] = credit / minutes;
    row.values["output_" + stat] = (credit * 36) / minutes;
  }
  const plan = planStudy(r);
  expect(plan.answer.single?.figure).toBe("235.6 minutes");
  expect(plan.answer.rows[0].values.output_pts.raw).toBe((159 * 36) / minutes);
});

function differentUnits(extra: "total_ast" | "avg_ast" | "fg3_pct") {
  const { r, s, row } = rates("per_minute", 36);
  s.measures = ["total_minutes", "total_pts", extra];
  s.compute = s.compute!.slice(2, 4);
  const keep = [
    "first_date",
    "last_date",
    "games",
    ...s.measures,
    "output_pts",
    "input_pts",
  ];
  if (extra === "avg_ast") {
    r.columns[extra] = {
      ...r.columns.total_ast,
      unit: "AST/G",
      label: "Assists per game",
      precision: 2,
      denominator: "games",
    };
    row.values.avg_ast = 58 / 8;
  }
  if (extra === "fg3_pct") {
    r.columns[extra] = {
      ...r.columns.total_ast,
      unit: "fraction",
      label: "3P%",
      precision: 2,
      denominator: "fg3a",
    };
    row.values.fg3_pct = 14 / 35;
    row.rate_inputs = { fg3_pct: [14, 35] };
  }
  for (const key of Object.keys(r.columns))
    if (!keep.includes(key)) {
      delete r.columns[key];
      delete row.values[key];
    }
  return { r, s, row };
}

it.each(["Classic", "Comparison", "Minimal", "Context"])(
  "preserves each measure's basis in a mixed line and its copy in %s",
  (style) => {
    for (const [key, label, value] of [
      ["total_ast", "Total AST", "58"],
      ["avg_ast", "APG", "7.3"],
      ["fg3_pct", "3P%", "40.0%"],
    ] as const) {
      const { r } = differentUnits(key);
      const plan = planStudy(r);
      expect(
        plan.answer.single?.readings.map((x) => [x.unit, x.value]),
      ).toEqual([
        ["PTS/36 min", "24.4"],
        [label, value],
      ]);
      expect(plan.story).toBeUndefined();
      expect(studyLog(r, plan.story, plan.answer)?.fields.slice(0, 2)).toEqual([
        "pts",
        key === "fg3_pct" ? "fg3_pct" : "ast",
      ]);
      const { container } = render(
        <StudyHeadline result={r} style={style} wording="Other" />,
      );
      for (const el of [container, copyCard(container)]) {
        expect(el).toHaveTextContent(/North Park.*24\.4\s*PTS\/36 min/);
        expect(el).toHaveTextContent(value);
        expect(el).toHaveTextContent(label);
        expect(el).toHaveTextContent(/8 games/);
        expect(el.textContent?.match(/235\sminutes/g)).toHaveLength(1);
        if (key === "fg3_pct") expect(el).toHaveTextContent("14 3PM / 35 3PA");
        expect(el).not.toHaveTextContent(
          /24\.4 points (and|per game)|1 player|Total MIN|output_|input_/i,
        );
      }
      const grid = evidence(r, undefined, plan);
      expect(grid.grid.columns.slice(2, 4).map((c) => c.name)).toEqual([
        "PTS/36 min",
        label,
      ]);
      expect(grid.wording).toContain(label);
    }
  },
);

it("separates different scales verified from one clock without assigning either to the entire line", () => {
  const { r, s, row } = rates("ratio", 36);
  s.compute![1].args![1] = 24;
  r.columns.output_ast.unit = "AST/24 min";
  row.values.output_ast = (58 * 24) / 235;
  const line = planStudy(r).answer.single;
  expect(line?.readings.map((x) => x.unit)).toEqual([
    "AST/24 min",
    "PTS/36 min",
    "REB/36 min",
  ]);
  expect(line?.basis).toBe("235 minutes");
  expect(line?.lead).not.toMatch(/averaged/i);
  row.values.total_minutes = 0;
  expect(planStudy(r).answer.single).toBeUndefined();
});

function matchedUnits(
  extra: "fg3_pct" | "avg_ast" | "total_ast",
  assists = 33,
) {
  const { r, s, row } = differentUnits(extra);
  s.player_ids = [9, 2];
  r.group_count = r.stages[0].groups = 2;
  const second = structuredClone(row);
  second.keys.player = 2;
  second.labels.player = "East Lake";
  Object.assign(second.values, {
    games: 6,
    total_minutes: 200,
    total_pts: 140,
    input_pts: 140 / 200,
    output_pts: (140 * 36) / 200,
    [extra]:
      extra === "total_ast"
        ? assists
        : extra === "avg_ast"
          ? assists / 6
          : 10 / 50,
  });
  if (extra === "fg3_pct") second.rate_inputs = { fg3_pct: [10, 50] };
  r.rows.unshift(second);
  return r;
}

it.each([
  [
    "total_ast",
    33,
    /Lake averaged 0\.8 more points per 36 minutes.*Park (?:recorded|had) 25 more assists in total/,
  ],
  [
    "total_ast",
    68,
    /Lake averaged 0\.8 more points per 36 minutes and (?:recorded|had) 10 more assists in total/,
  ],
  [
    "total_ast",
    58,
    /Lake averaged 0\.8 more points per 36 minutes than Park.*tied in Total AST/,
  ],
  [
    "avg_ast",
    54,
    /Lake averaged 0\.8 more points per 36 minutes and 1\.8 more assists per game than Park/,
  ],
  [
    "fg3_pct",
    0,
    /Lake averaged 0\.8 more points per 36 minutes.*Park led in 3P% by 20\.0 percentage points/,
  ],
] as const)(
  "keeps two different units on their own margins when comparing %s (%s)",
  (extra, assists, meaning) => {
    const r = matchedUnits(extra, assists);
    const { container } = render(
      <StudyHeadline result={r} style="Classic" wording="" />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(meaning);
      expect(card).toHaveTextContent(
        /North Park.*235 minutes.*East Lake.*200 minutes/,
      );
    }
    r.rows[1].missing = [extra];
    expect(planStudy(r).answer.comparisonLine).toBeUndefined();
  },
);

it.each([1, 36, 48])(
  "keeps the clock in the first game log view at scale %i without dropping any credits",
  (duration) => {
    const { r, s } = rates("per_minute", duration);
    const plan = planStudy(r);
    const item = studyLog(r, plan.story, plan.answer)!;
    const { container, getByText } = render(
      <GameLog
        games={[
          {
            ...games[0],
            stats: { ...games[0].stats, minutes: 19, appearance_seconds: 1153 },
          },
        ]}
        result={{
          generation: r.generation,
          request: s,
          caption: "Example",
          records: [],
          evidenceFields: item.evidenceFields,
        }}
        columns={item.fields}
        metric={item.fields[0]}
        hide={() => {}}
      />,
    );
    const columns = () =>
      Array.from(container.querySelectorAll("th"))
        .slice(3)
        .map((e) => e.textContent);
    expect(columns()).toEqual(["AST", "PTS", "REB", "MIN"]);
    expect(getByText("19.2")).toBeVisible();
    fireEvent.click(getByText(/More stats/));
    expect(columns()).toContain("TOV");
    expect(columns()).toHaveLength(5);
  },
);

it.each([
  [
    "avg_ast",
    /Park averaged 0\.8 more points per 36 minutes and 1\.8 more assists per game in wins/,
  ],
  [
    "total_ast",
    /Park averaged 0\.8 more points per 36 minutes and totaled 4 fewer assists in wins/,
  ],
  [
    "fg3_pct",
    /Park averaged 0\.8 more points per 36 minutes and shot 20\.0 percentage points worse from three in wins/,
  ],
] as const)(
  "keeps the changing denominator when the other measure is %s on an outcome split",
  (extra, sentence) => {
    const r = matchedUnits(extra, 54);
    const s = r.request.stages[0];
    if (s.kind !== "games") throw Error();
    s.player_ids = [9];
    s.by = ["player", "outcome"];
    r.rows.forEach((x, i) => {
      x.keys = { player: 9, outcome: i ? "L" : "W" };
      x.labels = { player: "North Park", outcome: i ? "Losses" : "Wins" };
    });
    const p = planStudy(r);
    const { container } = render(
      <StudyHeadline result={r} style="Classic" plan={p} wording="hidden" />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(sentence);
      expect(el).toHaveTextContent(
        /6 games.*200 minutes.*8 games.*235 minutes/,
      );
    }
  },
);

it.each(["value", "clock", "unit", "intermediate", "factor"])(
  "rejects an inconsistent rate %s before any fallback headline or exported copy",
  (fault) => {
    const { r, row, s } = rates("per_minute", 36);
    if (fault === "value") row.values.output_pts = 999;
    if (fault === "clock") row.values.total_minutes = 0;
    if (fault === "unit") r.columns.output_pts.unit = "AST/36 min";
    if (fault === "intermediate") row.values.input_pts = 0;
    if (fault === "factor") s.compute![3].args![1] = 37;
    const plan = planStudy(r);
    expect(plan.answer.layout).toBe("conflict");
    expect(plan.story).toBeUndefined();
    const { container } = render(
      <StudyHeadline result={r} plan={plan} wording="Answer" />,
    );
    for (const view of [container, copyCard(container)]) {
      expect(view).toHaveTextContent(/cannot verify/);
      expect(view).not.toHaveTextContent(/999|averaged|per 36 minutes/);
    }
  },
);

it("shows a fractional clock like the whole total beside it", () => {
  const { r, s, row } = rates("per_minute", 36);
  for (const [clock, text] of [
    [235, "235 minutes"],
    [2443.0166666666664, "2,443 minutes"],
    [2133.7, "2,133.7 minutes"],
    [1, "1 minute"],
  ] as const) {
    row.values.total_minutes = clock;
    for (const f of s.compute!) {
      const [a, b] = f.args!;
      row.values[f.id] =
        f.op === "product"
          ? +row.values[a as string]! * +b!
          : +row.values[a as string]! / clock;
    }
    expect(planStudy(r).answer.rows[0].minuteBasis).toBe(text);
  }
});
