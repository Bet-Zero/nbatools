import { unitBasis } from "../../lib/quantities";
import { orderedGroups } from "../../lib/groupDisplay";
import CompareBars from "./CompareBars";
import { plotMeasure } from "./answerPlot";
import type { PlotSource } from "./useSampleEvidence";
import AnswerChart from "./AnswerChart";
import { previousFocus } from "../../lib/studies";
import Research from "./Research";
import { report } from "../../lib/resultExport";
import { cutoffLabel } from "./gameScope";
import { render, fireEvent, within } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import type { StudyResult } from "../../api/study";
import { planStudy } from "./presentation";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
import { runSearch } from "../../api/client";
import { readAppearances } from "./studyGames";
import * as study from "./studyGames";
vi.mock("../../api/client", () => ({
  runSearch: vi.fn(),
  cachedIdentities: vi.fn(),
}));

function seasons(relative = false) {
  const player = 5;
  const stage = (name: string, season: string) => ({
    name,
    kind: "games",
    season,
    season_type: "Regular Season",
    by: ["player"],
    measures: ["fg_pct"],
    player_ids: [player],
  });
  const stages = [
    stage("a", "2023-24"),
    stage("b", "2024-25"),
    {
      name: "study",
      kind: "match",
      left: "a",
      right: "b",
      on: ["player"],
      compute: [
        {
          id: "net",
          op: relative ? "change" : "difference",
          args: ["b.fg_pct", "a.fg_pct"],
        },
      ],
    },
  ];
  const coverage = {
    membership_complete: true,
    complete: true,
    rank_complete: null,
    additional_possible_groups: 0,
  };
  const column = (unit: string) => ({
    label: "pct",
    unit,
    precision: 2,
    dimension: unit,
  });
  const range = (s: string, n: string) => ({
    [s + ".first_date"]: n,
    [s + ".last_date"]: n,
  });
  const after = 19 / 39,
    before = 12 / 25;
  const row = {
    keys: { player },
    labels: { player: "Rae Hill" },
    rank: null,
    tied: null,
    missing: [],
    context: {},
    evidence: {
      eligibility_complete: true,
      membership_complete: true,
      value_ranges: {},
      uncertain_measures: [],
    },
    rate_inputs: { "a.fg_pct": [12, 25], "b.fg_pct": [19, 39] },
    values: {
      "a.games": 1,
      "b.games": 1,
      ...range("a", "2024-03-02"),
      ...range("b", "2025-01-02"),
      "a.fg_pct": before,
      "b.fg_pct": after,
      net: relative ? (after - before) / before : 100 * (after - before),
    },
  };
  return {
    definition_version: "2",
    request: { version: "2", stages },
    view: "study",
    generation: "edition",
    cutoff: "2025-04-14",
    group_count: 1,
    stages: stages.map((s) => ({
      ...coverage,
      name: s.name,
      kind: s.kind,
      keys: ["player"],
      groups: 1,
      inputs: 1,
      excluded: {},
      notes: [],
    })),
    ...coverage,
    offset: 0,
    rows: [row],
    notes: [],
    unmatched: {},
    possible_entrants: [],
    columns: {
      "a.games": column("games"),
      "b.games": column("games"),
      "a.fg_pct": column("fraction"),
      "b.fg_pct": column("fraction"),
      net: column(relative ? "relative change" : "percentage points"),
    },
  } as unknown as StudyResult;
}
describe("two linked games samples", () => {
  it.each(["Classic", "Context", "Comparison", "Minimal"])(
    "names the actual comparison and the games behind both rates in %s and its graphic",
    (style) => {
      const r = seasons(),
        plan = planStudy(r);
      const { container } = render(
        <StudyHeadline
          result={r}
          plan={plan}
          wording="hidden question"
          style={style}
        />,
      );
      for (const el of [container, copyCard(container)]) {
        expect(el).toHaveTextContent(/Rae Hill/);
        expect(el).toHaveTextContent(/FG%/);
        expect(el).toHaveTextContent(/\+0.7\s*percentage points/);
        expect(el).toHaveTextContent(/2024–25.*48\.7%/);
        expect(el).toHaveTextContent(/2024–25.*19 FGM \/ 39 FGA/);
        expect(el).toHaveTextContent(/2023–24.*48\.0%/);
        expect(el).toHaveTextContent(/2023–24.*12 FGM \/ 25 FGA/);
        expect(el.textContent?.match(/1\s+game/g)).toHaveLength(2);
        expect(el).not.toHaveTextContent(
          /Compared by player|hidden question|Rae Hill →|study · 1/i,
        );
      }
      const { grid, wording } = evidence(r, undefined, plan);
      expect(grid.rows).toHaveLength(2);
      expect(grid.rows[0].join()).toMatch(/2024–25.*48.7%/);
      expect(wording).toContain("Rae Hill");
      expect(wording).toContain("+0.7");
    },
  );
  it.each([
    ["efg_pct", 11.5, 20, "20 FGA"],
    ["ts_pct", 11, 22.88, "11 PTS"],
    ["fta_rate", 15, 10, "15 FTA"],
  ] as const)(
    "keeps the verified %s basis and filter even in a linked comparison",
    (key, numerator, denominator, volume) => {
      const r = seasons();
      const [a, b, join] = r.request.stages;
      if (a.kind !== "games" || b.kind !== "games") throw Error();
      const [x] = r.rows;
      for (const s of [a, b]) {
        s.measures = [key];
        s.steps = [{ wl: "W" }, { stat: "ast", min_value: 6 }];
        const ref = s.name + "." + key;
        r.columns[ref] = r.columns[s.name + ".fg_pct"];
        const pair: [number, number] =
          s === b ? [numerator, denominator] : [2, 8];
        x.rate_inputs[ref] = pair;
        x.values[ref] = pair[0] / pair[1];
      }
      join.compute![0].args = ["b." + key, "a." + key];
      x.values.net = 100 * (numerator / denominator - 0.25);
      const link = planStudy(r).answer.linked;
      expect(link?.sides[0].detail).toContain(volume);
      expect(link?.heading).toMatch(/Wins.*6\+ AST/i);
      expect(link?.sentence ?? "").not.toContain("undefined");
      x.rate_inputs["b." + key][1] = 0;
      expect(planStudy(r).answer.linked).toBeUndefined();
    },
  );
  it("preserves relative change, formula direction and counts independently of source order", () => {
    const r = seasons(true);
    const { answer } = planStudy(r);
    expect(answer.linked?.gap?.signed).toBe("+1.50");
    expect(answer.linked?.unit).toBe("FG%");
    expect(answer.linked?.relative).toBe(true);
    expect(answer.linked?.standalone).toContain("relative change");
    const q = r.request.stages[2].compute![0];
    q.args!.reverse();
    r.rows[0].values.net = -0.007179487179487187 / (19 / 39);
    const b = planStudy(r).answer;
    expect(b.linked?.gap?.signed).toBe("−1.47");
    expect(b.linked?.sides[0].stage.name).toBe("a");
  });
  it("does not reassign an incomplete, non-comparable or misdirected comparison", () => {
    for (const change of [
      (r: StudyResult) => {
        r.rows[0].evidence.uncertain_measures.push("a.fg_pct");
      },
      (r: StudyResult) => {
        r.rows[0].keys.player = 6;
      },
      (r: StudyResult) => {
        r.rows[0].values.net = -1;
      },
      (r: StudyResult) => {
        r.rows[0].rate_inputs["a.fg_pct"] = [12, 0];
      },
      (r: StudyResult) => {
        r.stages[0].groups = 2;
      },
      (r: StudyResult) => {
        r.rows[0].values["a.first_date"] = null;
      },
      (r: StudyResult) => {
        r.request.stages[2].compute![0].args = ["b.fg_pct", "b.fg_pct"];
      },
    ]) {
      const r = seasons();
      change(r);
      expect(planStudy(r).answer.linked).toBeUndefined();
    }
  });
  it.each([false, true])(
    "loads only the requested source and revalidates its edition, row, stage and date (window %s)",
    async (window) => {
      vi.mocked(runSearch).mockClear();
      const r = seasons();
      if (window) {
        for (const s of r.request.stages.slice(0, 2)) {
          if (s.kind !== "games") throw Error();
          s.window = { mode: "last", size: s.name === "b" ? 1 : 2 };
          r.rows[0].context[s.name + ".window_size"] =
            s.name === "b" ? "1 of 1" : "1 of 2";
          r.rows[0].values[s.name + ".slots"] = 1;
        }
      }
      const x = planStudy(r).answer.linked!.sides[0];
      const item = study.linkedTarget(r, x);
      const date = "2025-01-02";
      const page = {
        ...r,
        view: "b",
        drill: 0,
        has_more: false,
        rows: [
          {
            ...r.rows[0],
            values: {
              games: 1,
              first_date: date,
              last_date: date,
              fg_pct: 19 / 39,
            },
            rate_inputs: { fg_pct: [19, 39] },
          },
        ],
        support: {
          links: [],
          linked_groups: 0,
          count: 1,
          records: [
            {
              stage: "b",
              game: {
                game_id: "g",
                player_name: "Rae Hill",
                game_date: date,
                player_id: 5,
                stats: { season: "2024-25" },
              },
            },
          ],
        },
      } as unknown as StudyResult;
      page.columns = {
        games: r.columns["b.games"],
        fg_pct: r.columns["b.fg_pct"],
      };
      if (window) {
        page.rows[0].context = { window_size: "1 of 1" };
        page.rows[0].values.slots = 1;
      }
      page.stages[1].cutoff = "2025-04-13";
      expect(planStudy(page).answer.inspection?.standalone).toMatch(
        /Rae Hill.*48.7% FG%.*2024–25/,
      );
      expect(cutoffLabel(page)).toContain("Apr 13, 2025");
      expect(planStudy(page).answer.coverage.cutoff).toBe("2025-04-13");
      expect(report(page, "txt")).toContain("through 2025-04-13");
      expect(report(page, "csv")).toContain('"2025-04-13"');
      expect(JSON.parse(report(page, "json"))).toMatchObject({
        through: "2025-04-13",
        result: { cutoff: r.cutoff, view: "b" },
      });
      const load = (v: StudyResult) => {
        vi.mocked(runSearch).mockResolvedValueOnce(v);
        return readAppearances(
          item,
          new AbortController().signal,
          [],
          vi.fn(),
          () => 1,
        );
      };
      expect(runSearch).not.toHaveBeenCalled();
      expect((await load(page))[0].game.game_id).toBe("g");
      expect(runSearch).toHaveBeenCalledWith(
        expect.objectContaining({
          view: "b",
          request: r.request,
          generation: r.generation,
          drill: 0,
        }),
        expect.anything(),
      );
      for (const change of [
        (p: StudyResult) => {
          p.rows[0].context = { window_size: "1 of 2" };
        },
        (p: StudyResult) => {
          p.rows[0].values.slots = 5;
        },
        (p: StudyResult) => {
          p.rows[0].values.fg_pct = 0.481;
        },
        (p: StudyResult) => {
          p.view = "a";
        },
        (p: StudyResult) => {
          p.support!.records[0].stage = "a";
        },
        (p: StudyResult) => {
          p.support!.records[0].game!.game_date = "2025-01-03";
        },
        (p: StudyResult) => {
          p.generation = "another";
        },
        (p: StudyResult) => {
          p.rows[0].rate_inputs.fg_pct = [38, 78];
        },
      ]) {
        const v = structuredClone(page);
        change(v);
        await expect(load(v)).rejects.toThrow(/changed/);
      }
    },
  );
});

it.each([true, false])(
  "accepts omitted grouping only when both inputs confirm the default subject (relative %s)",
  (relative) => {
    const r = seasons(relative),
      expected = planStudy(r).answer.linked!;
    for (const s of r.request.stages) if (s.kind === "games") delete s.by;
    const input = structuredClone(r.request);
    const plan = planStudy(r);
    expect(plan.answer.linked?.standalone).toBe(expected.standalone);
    expect(evidence(r, undefined, plan).grid.rows.length).toBe(2);
    const { container } = render(
      <StudyHeadline result={r} plan={plan} wording="hidden" style="Minimal" />,
    );
    for (const e of [container, copyCard(container)]) {
      expect(e).toHaveTextContent(
        relative ? /relative change/i : /percentage points/i,
      );
      expect(e).toHaveTextContent(/48.7%.*48.0%/);
    }
    expect(r.request).toEqual(input);
    const first = r.request.stages[0];
    if (first.kind !== "games") throw Error();
    first.by = ["team"];
    expect(planStudy(r).answer.linked).toBeUndefined();
    delete first.by;
    r.stages[0].keys = ["team"];
    expect(planStudy(r).answer.linked).toBeUndefined();
  },
);

function comparison(period = false) {
  const r = seasons(),
    [a, b, match] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games") throw Error();
  const x = r.rows[0];
  x.values = {};
  x.rate_inputs = {};
  r.columns = {};
  if (period) b.season = a.season;
  const metas = [
    { name: "avg_pts", unit: period ? "PTS/Q" : "PTS/G", totals: [129, 188] },
    { name: "avg_ast", unit: period ? "AST/Q" : "AST/G", totals: [33, 41] },
  ];
  const put = (k: string, unit: string, n: string | number) => {
    x.values[k] = n;
    r.columns[k] = {
      label: "Not a statistical definition",
      unit,
      dimension: unit,
      precision: 5,
    };
  };
  [a, b].forEach((s, i) => {
    if (period) {
      s.period = i ? "Q4" : "Q1";
      r.stages[i].period = s.period;
    }
    s.measures = metas.map((m) => m.name);
    s.steps = [{ wl: "W" }];
    const prefix = s.name + ".";
    const yr = period || !i ? "2024" : "2025";
    put(prefix + "games", "games", i ? 16 : 11);
    put(prefix + "first_date", "date", yr + "-01-02");
    put(prefix + "last_date", "date", yr + "-03-02");
    for (const { name, totals, unit } of metas)
      put(prefix + name, unit, totals[i] / (i ? 16 : 11));
  });
  match.compute = metas.map(({ name, unit }, i) => {
    const id = "gap" + i;
    const args = ["b." + name, "a." + name];
    put(id, unit, Number(x.values[args[0]]) - Number(x.values[args[1]]));
    return { id, op: "difference", args };
  });
  return r;
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps both directed measurements and the original win counts with the two seasons in %s",
  (style) => {
    const r = comparison(),
      plan = planStudy(r);
    const { container } = render(
      <StudyHeadline result={r} plan={plan} wording="hidden" style={style} />,
    );
    for (const e of [container, copyCard(container)]) {
      expect(e).toHaveTextContent(/Rae Hill/);
      expect(e).toHaveTextContent(/\+0.02\s*PPG/);
      expect(e).toHaveTextContent(/−0.4\s*APG/);
      expect(e).toHaveTextContent(/2024–25/);
      expect(e).toHaveTextContent(/2023–24/);
      expect(e).toHaveTextContent(/16 wins/i);
      expect(e).toHaveTextContent(/11 wins/i);
      expect(e).toHaveTextContent(/11\.8/);
      expect(e).toHaveTextContent(/11\.7/);
      expect(e).toHaveTextContent(/2\.6/);
      expect(e).toHaveTextContent(/3\.0/);
      expect(e).toHaveTextContent(/unrounded/);
      expect(e).not.toHaveTextContent(/→|gap[01]|hidden|definition/i);
    }
    const { grid, wording } = evidence(r, undefined, plan);
    expect(grid.columns.map((c) => c.name)).toEqual([
      "Season",
      "GP",
      "PPG",
      "APG",
      "First game",
      "Last game",
    ]);
    expect(grid.rows.map((row) => row.slice(0, 4))).toEqual([
      ["2024–25", "16", "11.8", "2.6"],
      ["2023–24", "11", "11.7", "3.0"],
    ]);
    expect(wording).toMatch(/\+0.02 PPG.*−0.4 APG.*unrounded/i);
  },
);
it("names comparable period samples including which period was subtracted and each appearance count", () => {
  const r = comparison(true),
    plan = planStudy(r);
  const { container } = render(
    <StudyHeadline result={r} plan={plan} wording="hidden" style="Classic" />,
  );
  expect(container).toHaveTextContent(/Q4 vs Q1/);
  expect(container).toHaveTextContent(/0\.02\s*PTS\s*\/\s*Q/);
  expect(container).toHaveTextContent(/0\.4\s*AST\s*\/\s*Q/);
  expect(container).toHaveTextContent(/16 wins/i);
  expect(container).toHaveTextContent(/11 wins/i);
  expect(container).not.toHaveTextContent(/PPG|APG|→|hidden/);
  expect(plan.answer.linked?.sides.map((x) => x.label)).toEqual(["Q4", "Q1"]);
  expect(evidence(r, undefined, plan).grid.columns[0].name).toBe("Quarter");
});
it("treats overtime games as the denominator on both linked sides without counting periods separately", () => {
  const r = comparison();
  for (const [i, s] of r.request.stages.entries()) {
    if (s.kind !== "games") continue;
    s.period = r.stages[i].period = "OT";
  }
  for (const c of Object.values(r.columns)) {
    c.unit = c.unit.replace("/G", "/OT game");
    c.dimension = c.unit;
  }
  const a = planStudy(r);
  expect(unitBasis("PTS/OT game")).toBe("average");
  expect(unitBasis("PTS/OT loss")).toBe("ratio");
  expect(a.answer.linked?.sides).toHaveLength(2);
  const card = render(
    <StudyHeadline result={r} plan={a} wording="" style="Classic" />,
  ).container;
  for (const el of [card, copyCard(card)]) {
    expect(el).toHaveTextContent(/0\.02\s*PTS\s*\/\s*OT game/i);
    expect(el).toHaveTextContent(/0\.4\s*AST\s*\/\s*OT game/i);
    expect(el).not.toHaveTextContent(/0\.44|APG|PPG|OT periods/);
  }
  expect(JSON.stringify(evidence(r, undefined, a).grid)).toMatch(/OT game/);
  r.columns["b.avg_pts"].unit = "PTS/Q";
  expect(planStudy(r).answer.linked).toBeUndefined();
});
it("never forces unrelated groups, crossed periods, mixed directions or withheld credits into a linked answer", () => {
  for (const mutate of [
    (r: StudyResult) => {
      r.rows[0].values.gap0 = 5;
    },
    (r: StudyResult) => {
      r.request.stages[2].compute![1].args!.reverse();
    },
    (r: StudyResult) => {
      r.stages[0].period = "Q2";
    },
    (r: StudyResult) => {
      r.columns["b.avg_pts"].unit = "AST/Q";
    },
    (r: StudyResult) => {
      r.rows[0].evidence.uncertain_measures.push("a.avg_ast");
    },
    (r: StudyResult) => {
      r.request.stages[2].compute![1].args = ["b.avg_pts", "a.avg_pts"];
    },
    (r: StudyResult) => {
      r.request.stages[2].compute!.pop();
    },
    (r: StudyResult) => {
      r.rows[0].values["b.games"] = 0;
    },
  ]) {
    const r = comparison(true);
    mutate(r);
    expect(planStudy(r).answer.linked).toBeUndefined();
  }
});

it("keeps each requested change with its column on dense graphic panels without making the change another sample", () => {
  const r = comparison();
  const [a, b, m] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games") throw Error();
  for (const input of [a, b]) {
    input.measures.push("avg_reb");
    const k = input.name + ".avg_reb";
    r.columns[k] = { ...r.columns[input.name + ".avg_pts"], unit: "REB/G" };
    r.rows[0].values[k] = input === a ? 4 : 2;
  }
  r.columns.last = { ...r.columns["b.avg_reb"] };
  r.rows[0].values.last = -2;
  m.compute!.push({
    id: "last",
    op: "difference",
    args: ["b.avg_reb", "a.avg_reb"],
  });
  const plan = planStudy(r);
  const { grid, label } = evidence(r, undefined, plan);
  expect(label).not.toMatch(/^PPG comparison/);
  expect(grid.rows).toHaveLength(2);
  expect(grid.columns.map((c) => c.summary).slice(0, 5)).toEqual([
    "Difference",
    undefined,
    "+0.02",
    "−0.4",
    "−2.0",
  ]);
  expect(grid.columns.filter((c) => c.date)).toHaveLength(0);
  expect(grid.rows[0][0]).toMatch(/2024–25.*Jan 2/s);
  const { container } = render(
    <StudyHeadline result={r} plan={plan} wording="hidden" style="Minimal" />,
  );
  expect(copyCard(container)).toHaveTextContent("2 of 3 measures");
  expect(copyCard(container)).not.toHaveTextContent(/in the table/);
});

function recordShift() {
  const r = seasons(),
    [a, b, match] = r.request.stages;
  const x = r.rows[0];
  if (a.kind !== "games" || b.kind !== "games") throw Error();
  x.rate_inputs = {};
  for (const [i, stage] of [a, b].entries()) {
    stage.steps = [{ venue: "away" }];
    stage.measures = ["wins", "losses", "avg_margin"];
    x.values[stage.name + ".games"] = i ? 8 : 9;
    delete x.values[stage.name + ".fg_pct"];
    delete r.columns[stage.name + ".fg_pct"];
  }
  match.compute = [];
  for (const [key, unit, before, after] of [
    ["wins", "W", 3, 5],
    ["losses", "L", 6, 3],
    ["avg_margin", "PTS/G", -20 / 9, 11 / 8],
  ] as const) {
    const id = "field" + match.compute.length;
    match.compute.push({
      id,
      op: "difference",
      args: ["b." + key, "a." + key],
    });
    for (const [name, value] of [
      ["a." + key, before],
      ["b." + key, after],
      [id, after - before],
    ] as const) {
      r.columns[name] = {
        label: "Output",
        dimension: unit,
        unit,
        precision: 2,
        denominator: key === "avg_margin" && name !== id ? "games" : undefined,
      };
      x.values[name] = value;
    }
  }
  return r;
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "carries each directed count and the requested scoring margin through a record comparison in %s",
  (style) => {
    const r = recordShift(),
      plan = planStudy(r);
    const linked = plan.answer.linked;
    expect(linked?.fields.map((f) => f.unit)).toEqual([
      "Wins",
      "Losses",
      "Margin/G",
    ]);
    const c = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="unused" />,
    ).container;
    for (const el of [c, copyCard(c)]) {
      expect(el).toHaveTextContent(/Rae Hill.*Road/);
      expect(el).toHaveTextContent(/\+2\s*Wins.*−3\s*losses/i);
      expect(el).toHaveTextContent(/\+3.6\s*Margin\/G/);
      expect(el).toHaveTextContent(/2024–25 vs 2023–24/);
      expect(el).toHaveTextContent("5–3");
      expect(el).toHaveTextContent("3–6");
      expect(el).not.toHaveTextContent(
        /PTS\/G|field[0-2]|showing 2|Comparison ·/i,
      );
    }
    const { grid } = evidence(r, undefined, plan);
    expect(grid.columns.slice(2).map((c) => [c.name, c.summary])).toEqual([
      ["Wins", "+2"],
      ["Losses", "−3"],
      ["Margin/G", "+3.6"],
    ]);
    expect(grid.rows.map((r) => r.slice(1, 4))).toEqual([
      ["8", "5", "3"],
      ["9", "3", "6"],
    ]);
    for (const side of linked!.sides)
      expect(study.linkedTarget(r, side).fields).toContain("margin");
  },
);
function relativeRecord(start = -20 / 9) {
  const r = recordShift(),
    match = r.request.stages.at(-1)!;
  const x = r.rows[0].values;
  x["a.avg_margin"] = start;
  for (const f of match.compute!) {
    f.op = "change";
    const [a, b] = f.args! as string[];
    const end = Number(x[a]),
      base = Number(x[b]);
    x[f.id] = base ? (end - base) / base : null;
    r.columns[f.id].unit = "relative change";
    r.columns[f.id].denominator = b;
  }
  return r;
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps the formula sign and explains a negative margin baseline in %s",
  (style) => {
    const r = relativeRecord();
    const plan = planStudy(r);
    const { container } = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="" />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(/\+66\.67%\s*Wins.*−50\.00%\s*losses/i);
      expect(card).toHaveTextContent(/−161\.88%\s*Margin\/G/i);
      expect(card).toHaveTextContent(
        /Scoring margin was higher.*negative baseline/i,
      );
      expect(card).not.toHaveTextContent(/field[012]|percentage points|fell/i);
    }
    const { grid, wording } = evidence(r, undefined, plan);
    expect(grid.columns[4]).toMatchObject({
      name: "Margin/G",
      summary: "−161.88%",
    });
    expect(wording).toMatch(/negative baseline/i);
    const plot = render(<AnswerChart answer={plan.answer} />).container;
    expect(plot).toHaveTextContent(/negative baseline/i);
    expect(plot).toHaveTextContent(/−161\.88%/);
  },
);

it("discloses an undefined percentage on a known zero baseline, leaving the rest intact", () => {
  const r = relativeRecord(0);
  const plan = planStudy(r);
  const el = render(
    <StudyHeadline result={r} plan={plan} style="Classic" wording="" />,
  ).container;
  for (const card of [el, copyCard(el)]) {
    expect(card).toHaveTextContent(/\+66\.67%.*−50\.00%/);
    expect(card).toHaveTextContent(/N\/A.*Margin\/G.*zero baseline/i);
    expect(card).toHaveTextContent(
      /2024.25.*5.3.*8 games.*2023.24.*3.6.*9 games/,
    );
    expect(card).not.toHaveTextContent(/field[012]|Tie|NaN|Infinity/i);
  }
  const { grid, wording } = evidence(r, undefined, plan);
  expect(grid.columns[4]).toMatchObject({
    name: "Margin/G",
    summary: "N/A",
  });
  expect(wording).toMatch(/zero baseline/i);
  const plot = render(<AnswerChart answer={plan.answer} />).container;
  expect(plot).toHaveTextContent(/zero baseline/i);
  expect(plot).not.toHaveTextContent(/Tie|NaN|Infinity/i);
});

it("rejects a forged sign, the wrong denominator, an absent output or zero masquerading as a tie", () => {
  for (const starting of [0, -20 / 9]) {
    const r = relativeRecord(starting),
      x = r.rows[0].values;
    const original = x.field2;
    x.field2 = starting ? -Number(original) : 0;
    expect(planStudy(r).answer.linked).toBeUndefined();
    delete x.field2;
    expect(planStudy(r).answer.linked).toBeUndefined();
    x.field2 = original;
    r.columns.field2.denominator = "b.avg_margin";
    expect(planStudy(r).answer.linked).toBeUndefined();
  }
});

it("describes linked final counts as appearances", () => {
  const r = recordShift();
  const [a, b, m] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games") throw Error();
  for (const s of [a, b]) s.measures = ["losses"];
  m.compute = m.compute!.slice(1, 2);
  r.rows[0].values["a.losses"] = 1;
  r.rows[0].values.field1 = 2;
  for (const n of ["a", "b"]) {
    delete r.rows[0].values[n + ".wins"];
    delete r.rows[0].values[n + ".avg_margin"];
  }
  const linked = planStudy(r).answer.linked;
  expect(linked?.sentence).toMatch(
    /played in 3 losses.*8 games.*1 loss in.*9 games/,
  );
  expect(linked?.value).toBe("+2");
  expect(linked?.unit).toBe("Losses");
});
it("requires comparable complete results and valid final counts for both linked samples", () => {
  for (const change of [
    (r: StudyResult) => {
      r.rows[0].values["a.losses"] = 7;
      r.rows[0].values.field1 = -4;
    },
    (r: StudyResult) => {
      r.rows[0].values["b.wins"] = 4.5;
      r.rows[0].values.field0 = 1.5;
    },
    (r: StudyResult) => {
      r.columns["b.wins"].unit = "periods";
    },
    (r: StudyResult) => {
      r.rows[0].values.field0 = -2;
    },
    (r: StudyResult) => {
      r.rows[0].values["a.games"] = 10;
    },
    (r: StudyResult) => {
      r.request.stages[2].compute![0].args!.reverse();
    },
    (r: StudyResult) => {
      r.rows[0].evidence.uncertain_measures.push("b.wins");
    },
  ]) {
    const r = recordShift();
    change(r);
    expect(planStudy(r).answer.linked).toBeUndefined();
  }
});

it("uses the requested changes to order both logs even when the sources list metrics in another order", () => {
  const r = comparison();
  r.request.stages[2].compute!.reverse();
  const linked = planStudy(r).answer.linked!;
  expect(linked.fields.map((c) => c.unit)).toEqual(["APG", "PPG"]);
  for (const side of linked.sides) {
    const item = study.linkedTarget(r, side);
    expect(item.fields.slice(0, 2)).toEqual(["ast", "pts"]);
    expect(item.evidenceFields).toEqual(["ast", "pts"]);
  }
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "carries the minimum, windows and directed measures through %s and Share",
  (style) => {
    const r = comparison();
    const [a, b] = r.request.stages;
    for (const s of [a, b]) {
      if (s.kind !== "games") throw Error();
      s.minimums = [{ stat: "games", minimum: 10, by: ["player"] }];
      s.window = { mode: "last", size: 16 };
      r.rows[0].values[s.name + ".slots"] = r.rows[0].values[s.name + ".games"];
      s.steps!.unshift({ venue: "away" });
    }
    const plan = planStudy(r);
    const { container } = render(
      <StudyHeadline result={r} plan={plan} wording="" style={style} />,
    );
    const { wording, grid } = evidence(r, undefined, plan);
    for (const text of [
      container.textContent,
      copyCard(container).textContent,
      wording,
    ]) {
      expect(text).toMatch(/Road.*Wins.*Last 16 qualifying games requested/i);
      expect(text).toMatch(/Minimum 10\s+games in each sample/i);
      expect(text).not.toMatch(/gap0|gap1|groups|Compared by/);
    }
    expect(grid.rows).toHaveLength(2);
    expect(grid.rows[0].join()).toMatch(/2024–25.*16/);
    expect(grid.rows[1].join()).toMatch(/2023–24.*11/);
  },
);
it("binds different minimums and date bounds to the right operand", () => {
  const r = seasons(true);
  const [a, b] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games") throw Error();
  a.minimums = [{ stat: "fga", minimum: 20, by: ["player"] }];
  b.minimums = [{ stat: "fga", minimum: 30, by: ["player"] }];
  a.start_date = "2024-02-20";
  b.end_date = "2025-02-11";
  const pair = planStudy(r).answer.linked!;
  expect(pair.sides[0].label).toMatch(
    /2024–25.*through Feb 11, 2025.*Minimum 30 field goal attempts/,
  );
  expect(pair.sides[1].label).toMatch(
    /2023–24.*from Feb 20, 2024.*Minimum 20 field goal attempts/,
  );
  expect(pair.order).toBe(
    "2024–25 · through Feb 11, 2025 vs 2023–24 · from Feb 20, 2024",
  );
  expect(pair.standalone).toMatch(/Minimum 30.*Minimum 20.*relative change/);
  b.minimums[0].minimum = 40;
  expect(planStudy(r).answer.linked).toBeUndefined();
  b.minimums[0].minimum = 30;
  a.start_date = "2024-03-03";
  expect(planStudy(r).answer.linked).toBeUndefined();
});
it("keeps the exact evaluation order for a last-N step before an outcome", () => {
  const r = comparison();
  for (const s of r.request.stages) {
    if (s.kind !== "games") continue;
    s.steps!.unshift({ last: 20 });
  }
  expect(planStudy(r).answer.linked?.scope).toMatch(/Last 20 games.*Wins/);
});
it("does not upgrade a suspect rate or change through a specialist fallback", () => {
  for (const invalid of [
    "bad denominator",
    "inconsistent rate",
    "wrong magnitude",
  ]) {
    const r = seasons();
    const [a, b] = r.request.stages;
    if (a.kind !== "games" || b.kind !== "games") throw Error();
    b.season = a.season;
    b.steps = [{ wl: "L" }];
    a.steps = [{ wl: "W" }];
    if (invalid === "bad denominator")
      r.rows[0].rate_inputs["a.fg_pct"] = [26, 25];
    if (invalid === "inconsistent rate")
      r.rows[0].rate_inputs["a.fg_pct"] = [11, 25];
    if (invalid === "wrong magnitude") r.rows[0].values.net = 4;
    const plan = planStudy(r);
    expect(plan.answer.linked).toBeUndefined();
    expect(plan.story?.sides).toBeUndefined();
    expect(plan.standalone).not.toMatch(/26 of 25|11 of 25/);
  }
});

function unmatched(relative = false) {
  const r = seasons(relative);
  const [old, next] = r.request.stages;
  if (old.kind !== "games" || next.kind !== "games") throw Error();
  for (const s of [old, next])
    s.minimums = [{ stat: "games", minimum: 20, by: ["player"] }];
  r.unmatched = {
    a: [],
    b: [{ keys: { player: 5 }, labels: { player: "Rae Hill" } }],
  };
  r.rows = [];
  r.group_count = 0;
  r.stages[0].groups = r.stages[2].groups = 0;
  return r;
}
it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "names the missing side and requested comparison without inventing a zero in %s",
  (style) => {
    const r = unmatched();
    const plan = planStudy(r);
    const { container } = render(
      <StudyHeadline plan={plan} result={r} style={style} wording="hidden" />,
    );
    expect(plan.answer.linked).toBeUndefined();
    expect(plan.answer.empty).toBeDefined();
    for (const v of [container, copyCard(container)]) {
      expect(v).toHaveTextContent("Rae Hill");
      expect(v).toHaveTextContent(/FG%/);
      expect(v).toHaveTextContent(/2024–25.*2023–24/);
      expect(v).toHaveTextContent(
        /2023–24.*did not qualify|No qualifying.*2023–24/i,
      );
      expect(v).toHaveTextContent(/Minimum 20 games in each sample/);
      expect(v).not.toHaveTextContent(
        /0 players|0 groups|player 5|0\.0%|hidden|compared by/i,
      );
    }
    expect(evidence(r, undefined, plan).wording).toMatch(
      /Rae Hill.*2024–25.*2023–24/,
    );
  },
);
it("retains direction and distinguishes both empty sources from one", () => {
  const r = unmatched(true);
  const [, , m] = r.request.stages;
  m.compute![0].args!.reverse();
  expect(planStudy(r).standalone).toMatch(/relative change.*2023–24.*2024–25/i);
  r.unmatched.b = [];
  r.stages[1].groups = 0;
  expect(planStudy(r).standalone).toMatch(/Neither sample qualified/i);
});
it("keeps the qualifying source accessible from an empty comparison", () => {
  const r = unmatched();
  const open = vi.fn();
  const ui = render(
    <Research
      result={r}
      wording="Question"
      steps={[]}
      onOpen={open}
      onPage={vi.fn()}
      ask={vi.fn()}
      apply={vi.fn()}
      edit={vi.fn()}
      save={vi.fn()}
      bookmarked={false}
      manage={null}
    />,
  );
  fireEvent.click(ui.getByRole("button", { name: "Research steps" }));
  const nav = within(
    ui.getByRole("navigation", { name: "Inspect analysis steps" }),
  );
  fireEvent.click(nav.getByRole("button", { name: /2024–25.*1 player/i }));
  expect(open).toHaveBeenCalledWith(
    expect.objectContaining({
      request: r.request,
      generation: r.generation,
      view: "b",
    }),
  );
});
it("reuses only the verified identity when opening the unqualified side", () => {
  const r = unmatched();
  const empty = { ...r, view: "a", unmatched: {} };
  Object.assign(empty.stages[0], { parents: [], cutoff: "2024-04-15" });
  expect(previousFocus(empty, r)).toEqual({
    keys: { player: 5 },
    labels: { player: "Rae Hill" },
  });
  expect(previousFocus({ ...empty, generation: "other" }, r)).toBeUndefined();
  r.unmatched.b.push({ keys: { player: 5 }, labels: { player: "Other" } });
  expect(previousFocus(empty, r)).toBeUndefined();
});
it("does not infer a missing side from the display alone", () => {
  for (const mutate of [
    (r: StudyResult) => (r.stages[1].membership_complete = false),
    (r: StudyResult) => (r.unmatched.b[0].keys.player = 2),
    (r: StudyResult) => (r.unmatched.b = []),
    (r: StudyResult) => (r.request.stages[2].compute![0].args![1] = "b.fg_pct"),
    (r: StudyResult) => (r.stages[0].excluded.unresolved = 1),
    (r: StudyResult) => (r.stages[0].groups = 1),
    (r: StudyResult) => (r.stages[2].groups = 1),
    (r: StudyResult) => (r.has_more = true),
  ]) {
    const r = unmatched();
    mutate(r);
    expect(planStudy(r).answer.empty).toBeUndefined();
  }
});

function sameSeason() {
  const r = comparison();
  const [a, b, m] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games" || m.kind !== "match")
    throw Error();
  b.season = a.season;
  for (const s of [a, b]) {
    s.start_date = "2023-11-01";
    s.end_date = "2024-04-01";
    s.measures = ["avg_pts"];
    delete r.rows[0].values[s.name + ".avg_ast"];
    delete r.columns[s.name + ".avg_ast"];
  }
  for (const key of ["first_date", "last_date"])
    r.rows[0].values["b." + key] = r.rows[0].values["a." + key];
  m.compute = m.compute!.slice(0, 1);
  delete r.columns.gap1;
  delete r.rows[0].values.gap1;
  return { r, a, b };
}

it.each(["Classic", "Minimal", "Comparison", "Context"])(
  "shows the shared calendar once and attaches a distinct condition to each reading in %s",
  (style) => {
    const { r, a, b } = sameSeason();
    a.steps = [{ stat: "rest", min_value: 0, max_value: 0 }];
    b.steps = [{ stat: "rest", min_value: 2 }];
    const plan = planStudy(r);
    const pair = plan.answer.linked!;
    expect(pair.sides.map((x) => x.label)).toEqual([
      "2+ days off",
      "No days off",
    ]);
    expect(pair.order).toMatch(/^2\+ days off vs No days off$/);
    const { container } = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="ignored" />,
    );
    const { wording, grid } = evidence(r, undefined, plan);
    for (const raw of [
      container.textContent,
      copyCard(container).textContent,
      wording,
    ]) {
      const text = raw?.replace(/\s+/g, " ");
      expect(text?.match(/Team rest/g)).toHaveLength(1);
      expect(text?.match(/Nov 1, 2023/g)).toHaveLength(1);
      expect(text).toMatch(/Apr 1, 2024/);
      expect(text).toMatch(/2\+ days off vs No days off/);
    }
    expect(grid.rows.map((x) => x[0])).toEqual(["2+ days off", "No days off"]);
    if (style === "Classic")
      expect(container).toHaveTextContent(
        /averaged 11\.8 points in 16 games.*at least 2 days off.*11\.7 in 11 games.*second night of a back-to-back/i,
      );
  },
);
it("can move an identical leading selection but cannot commute a last-N step across different predicates", () => {
  const { r, a, b } = sameSeason();
  a.steps = [{ last: 45 }, { venue: "away" }];
  b.steps = [{ last: 45 }, { venue: "home" }];
  const p = planStudy(r).answer.linked!;
  expect(p.scope).toMatch(/Nov 1.*Among the last 45 games/);
  expect(p.order).toBe("Home vs Road");
  a.steps.reverse();
  b.steps.reverse();
  const q = planStudy(r).answer.linked!;
  expect(q.scope).toMatch(/Last 45 qualifying games requested in each sample/);
  expect(q.order).toBe("Home vs Road");
  a.steps[1] = { last: 46 };
  const asym = planStudy(r).answer.linked!;
  expect(asym.scope).not.toMatch(/Last 4[56]/);
  expect(asym.order).toMatch(
    /Home.*Last 45 qualifying games.*vs Road.*Last 46 qualifying games/,
  );
  a.steps[1] = { last: 45 };
  a.start_date = "2023-12-01";
  const d = planStudy(r).answer.linked!;
  expect(d.scope).not.toMatch(/Nov|Dec/);
  expect(d.order).toMatch(/Nov.*Home.*Last 45.*vs.*Dec.*Road.*Last 45/);
});

function uncertainLink() {
  const { r, a, b } = sameSeason();
  a.steps = [{ venue: "home" }];
  b.steps = [{ venue: "away" }];
  const row = r.rows[0];
  row.values["a.games"] = null;
  row.values["a.avg_pts"] = null;
  row.values["b.avg_pts"] = 17.5;
  row.values.gap0 = null;
  row.evidence.value_ranges = {
    "a.games": [11, 12],
    "a.avg_pts": [12.5, 13.75],
    gap0: [3.75, 5],
  };
  row.evidence.uncertain_measures = Object.keys(row.evidence.value_ranges);
  r.complete = false;
  r.stages[0].complete = false;
  r.stages[0].excluded = { unresolved: 1 };
  r.stages[2].complete = false;
  r.note_info = [
    { code: "marked_values" },
    { code: "unresolved_stage", key: "a" },
    null,
  ];
  r.notes = [
    "Marked values can change when unresolved records are settled.",
    "Check a for unresolved inputs and exclusions.",
    "December records missing.",
  ];
  return r;
}

it.each(["Classic", "Minimal", "Comparison", "Context"])(
  "preserves both sample bounds and the supplied difference in %s, without a definitive comparison",
  (style) => {
    const r = uncertainLink();
    const plan = planStudy(r);
    expect(plan.answer.linked).toBeUndefined();
    expect(plan.answer.layout).toBe("linked");
    const { container } = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="ignored" />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/Rae Hill.*possible|Rae Hill.*partial/i);
      expect(el).toHaveTextContent(/\+3\.8 to \+5\.0\s*PPG/);
      expect(el).toHaveTextContent(/Road vs Home/);
      expect(el).toHaveTextContent(/17\.5.*16 games.*12\.5–13\.8.*11–12 games/);
      expect(el).toHaveTextContent(/December records missing/);
      expect(el).not.toHaveTextContent(/Check a |gap0|wins by|hidden/i);
    }
    const { grid, wording } = evidence(r, undefined, plan);
    expect(wording).toMatch(/Road vs Home.*\+3\.8 to \+5\.0.*unresolved/i);
    expect(grid.comparison).toBe(true);
    expect(grid.rows[1].join(" ")).toMatch(/Home.*11–12.*12\.5–13\.8/);
  },
);
it("preserves an uncertain sign and a reversed difference without declaring a winner", () => {
  const r = uncertainLink();
  const match = r.request.stages[2];
  if (match.kind !== "match") throw Error();
  const row = r.rows[0];
  row.values["b.avg_pts"] = 13;
  row.evidence.value_ranges.gap0 = [-0.75, 0.5];
  expect(planStudy(r).standalone).toMatch(/Road vs Home.*−0\.8 to \+0\.5/);
  match.compute![0].args!.reverse();
  expect(planStudy(r).answer.layout).not.toBe("linked");
  row.evidence.value_ranges.gap0 = [-0.5, 0.75];
  expect(planStudy(r).standalone).toMatch(/Home vs Road.*−0\.5 to \+0\.8/);
});
it("never treats uncertain eligibility, mismatched operands or unbounded inputs as a supported range", () => {
  for (const modify of [
    (r: StudyResult) => {
      r.rows[0].evidence.eligibility_complete = false;
    },
    (r: StudyResult) => {
      r.stages[0].membership_complete = false;
    },
    (r: StudyResult) => {
      r.rows[0].evidence.value_ranges.gap0 = [3.75, 4.9];
    },
    (r: StudyResult) => {
      r.rows[0].evidence.value_ranges["a.games"] = [0, 12];
    },
    (r: StudyResult) => {
      delete r.rows[0].evidence.value_ranges["a.avg_pts"];
    },
    (r: StudyResult) => {
      r.rows[0].values["a.first_date"] = "2022-01-01";
    },
    (r: StudyResult) => {
      r.rows[0].evidence.uncertain_measures.push("b.avg_pts");
    },
    (r: StudyResult) => {
      r.stages[0].additional_possible_groups = 1;
    },
    (r: StudyResult) => {
      r.stages[1].groups = 2;
    },
    (r: StudyResult) => {
      r.has_more = true;
    },
    (r: StudyResult) => {
      r.offset = 1;
    },
  ]) {
    const r = uncertainLink();
    modify(r);
    expect(planStudy(r).answer.layout).not.toBe("linked");
  }
});

it("retains shooting volume and distinguishes percentage points from relative ranges", () => {
  for (const relative of [false, true]) {
    const r = seasons(relative),
      row = r.rows[0];
    r.complete = false;
    r.stages[2].complete = false;
    r.stages[0].complete = false;
    r.stages[0].excluded = { unresolved: 1 };
    row.values["a.games"] = null;
    row.values["a.fg_pct"] = null;
    row.values.net = null;
    row.rate_inputs["a.fg_pct"] = [null, null];
    row.evidence.rate_ranges = {
      "a.fg_pct": [
        [12, 16],
        [25, 30],
      ],
    };
    const gap = (v: number) =>
      relative ? (19 / 39 - v) / v : 100 * (19 / 39 - v);
    row.evidence.value_ranges = {
      "a.games": [1, 2],
      "a.fg_pct": [12 / 25, 16 / 30],
      net: [gap(16 / 30), gap(12 / 25)],
    };
    row.evidence.uncertain_measures = Object.keys(row.evidence.value_ranges);
    const plan = planStudy(r);
    const { container } = render(
      <StudyHeadline result={r} plan={plan} style="Comparison" wording="" />,
    );
    const file = evidence(r, undefined, plan);
    for (const v of [copyCard(container).textContent, file.wording]) {
      expect(v).toMatch(relative ? /relative change/i : /percentage points/i);
      expect(v).not.toMatch(
        relative ? /percentage points/i : /relative change/i,
      );
    }
    expect(file.grid.rows[1].join(" ")).toMatch(
      /48\.0%–53\.3%[\s\S]*12–16\s*\/\s*25–30/,
    );
    row.evidence.rate_ranges["a.fg_pct"][1] = [0, 30];
    expect(planStudy(r).answer.bounded).toBeUndefined();
  }
});

function sourceOfLink(exact = false) {
  const r = uncertainLink();
  r.view = exact ? "b" : "a";
  const [row] = r.rows,
    sel = r.view + ".";
  const fields = <T,>(a: Record<string, T>) =>
    Object.fromEntries(
      Object.entries(a).flatMap(([k, v]) =>
        k.startsWith(sel) ? [[k.slice(sel.length), v]] : [],
      ),
    );
  row.values = fields(row.values);
  r.columns = fields(r.columns);
  row.evidence.value_ranges = fields(row.evidence.value_ranges);
  row.evidence.uncertain_measures = Object.keys(row.evidence.value_ranges);
  r.complete = exact;
  r.drill = 0;
  r.page_size = 1;
  r.has_more = true;
  r.support = {
    count: exact ? 16 : 11,
    records: [
      {
        stage: r.view,
        game: {
          game_id: "002",
          game_date: "2024-02-03",
          player_id: 5,
          player_name: "Rae Hill",
          pts: 19,
          reb: 9,
          ast: 5,
          team_abbr: "CHI",
          opponent_team_abbr: "SAS",
          venue: exact ? "away" : "home",
          wl: "W",
          stats: {
            season: "2023-24",
            pts: 19,
            team_pts: 112,
            opp_pts: 108,
            reb: 9,
            ast: 5,
          },
        },
      },
    ],
    links: [],
    linked_groups: 0,
  } as unknown as StudyResult["support"];
  r.note_info = exact
    ? [{ code: "settled_stage", key: "a" }, null]
    : [{ code: "marked_values" }, null];
  r.notes = [
    exact
      ? "Unresolved inputs in a cannot change this result."
      : "Marked values can change when unresolved records are settled.",
    "Other material caveat.",
  ];
  return r;
}
it.each([true, false])(
  "preserves the selected side, calendar and certainty on its own supporting page (exact %s)",
  (exact) => {
    const r = sourceOfLink(exact);
    const plan = planStudy(r);
    const { container } = render(
      <StudyHeadline
        result={r}
        plan={plan}
        style="Classic"
        wording="ignored"
      />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent("Rae Hill");
      expect(el).toHaveTextContent(
        exact
          ? /16 games.*17\.5 PPG.*road/i
          : /11–12 games.*12\.5–13\.8 PPG.*home/i,
      );
      expect(el).toHaveTextContent(/2023–24.*Nov 1, 2023.*Apr 1, 2024/);
      expect(el).toHaveTextContent(/Other material caveat/);
      expect(el).not.toHaveTextContent(
        /Behind the answer|gap0|inputs in a|1 player/i,
      );
    }
    expect(plan.answer.linked).toBeUndefined();
    const data = evidence(r, undefined, plan);
    expect(data.wording).toMatch(exact ? /Road/i : /Home/i);
    expect(data.label).toMatch(/available games|game log/i);
    expect(data.grid.columns.slice(0, 4).map((c) => c.name)).toEqual([
      "Date",
      "Opponent",
      "Result",
      "PTS",
    ]);
    expect(data.grid.rows[0].slice(0, 4)).toEqual([
      "Feb 3, 2024",
      exact ? "@ SAS" : "vs SAS",
      "W 112–108",
      "19",
    ]);
    // A later page or selected subset still needs verified membership.
    const next = structuredClone(r.support!);
    next.records[0].game!.player_id = 6;
    expect(
      evidence({ ...r, support: next }, undefined, plan).grid.columns[0].name,
    ).toBe("Step");
  },
);
it("retains source guards while explaining an unresolved sample", () => {
  for (const change of [
    (r: StudyResult) => {
      r.support!.records[0].game!.venue = "away";
    },
    (r: StudyResult) => {
      r.support!.records[0].stage = "b";
    },
    (r: StudyResult) => {
      r.support!.records[0].game!.player_id = 7;
    },
    (r: StudyResult) => {
      r.support!.records[0].game!.game_date = "2024-06-02";
    },
    (r: StudyResult) => {
      r.support!.count = 10;
    },
    (r: StudyResult) => {
      r.support!.linked_groups = 1;
    },
    (r: StudyResult) => {
      r.stages[0].groups = 2;
    },
    (r: StudyResult) => {
      r.drill = 1;
    },
    (r: StudyResult) => {
      r.has_more = false;
    },
    (r: StudyResult) => {
      r.stages[0].complete = true;
    },
  ]) {
    const r = sourceOfLink();
    change(r);
    expect(planStudy(r).answer.provisional).toBeUndefined();
  }
});

it("binds the headings of absent linked readings to the requested output and type of change", () => {
  for (const relative of [true, false]) {
    const r = unmatched(relative);
    r.columns.net.label = "Rebounds";
    const grid = evidence(r, undefined, planStudy(r)).grid;
    expect(grid.rows).toHaveLength(0);
    expect(grid.columns.map((x) => x.name)).toContain(
      relative ? "FG% · Relative change" : "FG% · Difference (pp)",
    );
    expect(grid.columns.map((x) => x.name).join(" ")).not.toMatch(/Rebound/i);
  }
});

function onlyMargin(start: number, end: number) {
  const r = relativeRecord(start),
    [a, b, c] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games") throw Error();
  const row = r.rows[0];
  a.measures = b.measures = ["avg_margin"];
  c.compute = [c.compute![2]];
  for (const k of [
    "field0",
    "field1",
    "a.wins",
    "b.wins",
    "a.losses",
    "b.losses",
  ]) {
    delete row.values[k];
    delete r.columns[k];
  }
  row.values["b.avg_margin"] = end;
  row.values.field2 = start ? (end - start) / start : null;
  return r;
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "puts a signed baseline's basketball direction before its apparently contrary sign in %s",
  (style) => {
    for (const [result, description] of [
      [
        onlyMargin(-5, -7.5),
        /Scoring margin was lower.*\+50\.00%.*negative baseline/i,
      ],
      [
        relativeRecord(),
        /Scoring margin was higher.*−161\.88%.*negative baseline/i,
      ],
      [onlyMargin(0, 4.5), /zero baseline.*undefined.*relative change/i],
    ] as const) {
      const p = planStudy(result);
      expect(p.answer.linked).toBeDefined();
      const { container } = render(
        <StudyHeadline
          plan={p}
          result={result}
          style={style}
          wording="hidden"
        />,
      );
      for (const card of [container, copyCard(container)]) {
        expect(card).toHaveTextContent(description);
        expect(card).not.toHaveTextContent(/N\/A|no change|missing evidence/i);
      }
    }
  },
);

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps the same qualified comparison for a verified group condition and sample floor in %s",
  (style) => {
    const r = comparison(),
      [a, b] = r.request.stages;
    if (a.kind !== "games" || b.kind !== "games") throw Error();
    a.minimums = b.minimums = [{ stat: "games", by: ["player"], minimum: 10 }];
    const before = planStudy(r).answer.linked!;
    delete a.minimums;
    a.having = [{ column: "games", op: "gt", value: 9 }];
    const check = () => {
      const plan = planStudy(r);
      const { container, unmount } = render(
        <StudyHeadline result={r} plan={plan} wording="" style={style} />,
      );
      const { wording, grid } = evidence(r, undefined, plan);
      expect(plan.answer.linked?.standalone).toBe(before.standalone);
      for (const text of [
        container.textContent,
        copyCard(container).textContent,
        wording,
      ]) {
        expect(text).toMatch(/Minimum 10\s+games in each sample/i);
        expect(text).not.toMatch(/gap0|gap1|groups|Compared by/);
      }
      expect(grid.rows).toHaveLength(2);
      unmount();
    };
    check();
    delete b.minimums;
    b.having = [{ column: "games", op: "ge", value: 10 }];
    check();
    a.having[0].value = 11;
    expect(planStudy(r).answer.linked).toBeUndefined();
  },
);

it("labels verified literal sample tests by their own units, never as game filters", () => {
  const r = seasons(true),
    [a, b] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games") throw Error();
  a.having = b.having = [{ column: "fg_pct", op: "ge", value: 0.47 }];
  const x = planStudy(r).answer.linked;
  expect(x?.heading).toContain("FG% ≥ 47% in each sample");
  expect(x?.relative).toBe(true);
  expect(x?.sides[0].detail).toContain("19 FGM / 39 FGA");
  a.having = [{ column: "fg_pct", op: "ge", value: 0.5 }];
  expect(planStudy(r).answer.linked).toBeUndefined();
  a.having = [{ column: "not_an_input", op: "lt", value: 1 }];
  expect(planStudy(r).answer.linked).toBeUndefined();
  a.having = [{ column: "games", op: "gt", value: "attempts" }];
  expect(planStudy(r).answer.linked).toBeUndefined();
});

it.each([
  [
    comparison(),
    /Hill averaged more points and fewer assists per game in 2024–25\./,
  ],
  [comparison(true), /Hill averaged more points and fewer assists in Q4\./],
  [recordShift(), /Hill played in more road wins in 2024–25\./],
] as const)(
  "connects the verified direction of like quantities in Classic without repeating both lines",
  (result, finding) => {
    const plan = planStudy(result);
    for (const style of ["Classic", "Context", "Minimal", "Comparison"]) {
      const { container } = render(
        <StudyHeadline
          result={result}
          plan={plan}
          style={style}
          wording="hidden"
        />,
      );
      for (const el of [container, copyCard(container)]) {
        if (style === "Classic") expect(el).toHaveTextContent(finding);
        else expect(el).not.toHaveTextContent(finding);
      }
    }
  },
);

it("retains the shooting inputs, sample sizes and basketball meaning of an outcome change", () => {
  const r = seasons(),
    [a, b] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games") throw Error();
  a.season = b.season;
  a.steps = [{ wl: "W" }];
  b.steps = [{ wl: "L" }];
  for (const k of ["first_date", "last_date"])
    r.rows[0].values["a." + k] = "2025-02-01";
  const plan = planStudy(r);
  expect(plan.answer.linked?.order).toBe("Losses vs Wins");
  const { container } = render(
    <StudyHeadline result={r} plan={plan} style="Classic" wording="hidden" />,
  );
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent(
      "Hill shot a higher percentage from the field in losses.",
    );
    expect(el).toHaveTextContent(
      /19 FGM \/ 39 FGA.*1 game.*12 FGM \/ 25 FGA.*1 game/,
    );
  }
});

it("keeps the regulation boundary with either operand on a half comparison", () => {
  const r = comparison(true);
  for (const [i, s] of r.request.stages.entries()) {
    if (s.kind === "games") s.period = r.stages[i].period = i ? "H2" : "H1";
  }
  for (const c of Object.values(r.columns))
    c.unit = c.dimension = c.unit.replace("/Q", "/half");
  const plan = planStudy(r);
  expect(plan.answer.linked?.order).toBe("H2 vs H1");
  expect(plan.answer.linked?.insight).toBe(
    "Hill averaged more points and fewer assists in the second half.",
  );
  for (const style of ["Classic", "Minimal", "Comparison", "Context"]) {
    const el = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="ignored" />,
    ).container;
    for (const c of [el, copyCard(el)])
      expect(c).toHaveTextContent(/Excludes OT/i);
  }
  expect(evidence(r, undefined, plan).wording).toMatch(/Excludes OT/);
});

it("describes a change of venue within a shared outcome but never moves the outcome across an ordering step", () => {
  const { r, a, b } = sameSeason();
  a.steps = [{ wl: "W" }, { venue: "away" }];
  b.steps = [{ wl: "W" }, { venue: "home" }];
  expect(planStudy(r).answer.linked?.insight).toBe(
    "Hill averaged more points per game in home wins.",
  );
  a.steps = [{ last: 30 }, { wl: "W" }];
  b.steps = [{ wl: "W" }, { last: 30 }];
  expect(planStudy(r).answer.linked?.insight).toBeUndefined();
});
it("reports a true tie even when both sample sizes differ", () => {
  const { r, a, b } = sameSeason();
  a.steps = [{ wl: "L" }, { venue: "away" }];
  b.steps = [{ wl: "W" }, { venue: "away" }];
  r.rows[0].values["a.avg_pts"] = r.rows[0].values["b.avg_pts"] = 10;
  r.rows[0].values.gap0 = 0;
  expect(planStudy(r).answer.linked?.insight).toBe(
    "Hill averaged the same number of points per game in both samples.",
  );
});

function seasonEnds() {
  const { r, a, b } = sameSeason();
  const row = r.rows[0];
  a.window = { mode: "first", size: 11 };
  b.window = { mode: "last", size: 16 };
  for (const s of [a, b])
    row.values[s.name + ".slots"] = row.values[s.name + ".games"];
  row.values["a.first_date"] = "2023-11-02";
  row.values["a.last_date"] = "2023-12-30";
  return { r, a, b, row };
}

it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "shows the dates of opposite appearance windows, without reversing a change or drill, in %s",
  (style) => {
    const { r } = seasonEnds();
    const plan = planStudy(r);
    const x = plan.answer.linked!;
    expect(x.order).toMatch(
      /^Last 16 qualifying games vs First 11 qualifying games/,
    );
    expect(x.sides.map((s) => [s.stage.name, s.index])).toEqual([
      ["a", 1],
      ["b", 0],
    ]);
    const { container } = render(
      <StudyHeadline result={r} plan={plan} wording="" style={style} />,
    );
    for (const node of [container, copyCard(container)]) {
      expect(node).toHaveTextContent(
        /Last 16.*vs First 11.*First 11.*Nov 2.*Dec 30.*Last 16.*Jan 2.*Mar 2/,
      );
      expect(node).toHaveTextContent(/\+0\.02\s*PPG/);
      if (style === "Classic")
        expect(node).toHaveTextContent(
          /Hill averaged more points per game in the last 16 wins\./,
        );
    }
    const { grid } = evidence(r, undefined, plan);
    expect(grid.rows.map((x) => x[0])).toEqual([
      "First 11 qualifying games",
      "Last 16 qualifying games",
    ]);
  },
);
it("names a shared losing sample on opposite appearance clocks", () => {
  const { r, a, b } = seasonEnds();
  a.steps = b.steps = [{ wl: "L" }];
  expect(planStudy(r).answer.linked?.insight).toContain(
    "in the last 16 losses.",
  );
});
it("retains the minuend with a terminal last step, overlapping windows and reversed operands", () => {
  const { r, b, row } = seasonEnds();
  delete b.window;
  b.steps!.push({ last: 16 });
  delete row.values["b.slots"];
  row.values["a.last_date"] = "2024-01-11";
  const m = r.request.stages[2];
  if (m.kind !== "match") throw Error();
  m.compute![0].args!.reverse();
  row.values.gap0 = -Number(row.values.gap0);
  const p = planStudy(r).answer.linked!;
  expect(p.gap!.delta).toBeLessThan(0);
  expect(p.order).toMatch(/^First 11.*vs Last 16/);
  expect(p.insight).toContain("fewer points per game in the first 11 wins");
  expect(p.standalone).toMatch(/overlap/i);
  row.values["a.first_date"] = "2024-01-12";
  expect(planStudy(r).answer.linked).toBeUndefined();
});
it("does not contrast a substituted or shortened sample as if it were a full pair", () => {
  const { r, b } = seasonEnds();
  b.steps = [{ venue: "home" }];
  expect(planStudy(r).answer.linked?.insight).toBeUndefined();
  b.steps = [{ wl: "W" }];
  b.window!.size = 23;
  const x = planStudy(r).answer.linked!;
  expect(x.order).toContain("23 qualifying games requested");
  expect(x.insight ?? "").not.toMatch(/23 wins/);
});

it("separates equal-looking values across different linked source columns before measuring apparent rounding", () => {
  const { r, row } = seasonEnds();
  for (const s of ["a", "b"])
    row.values[s + ".games"] = row.values[s + ".slots"] = 12;
  const [left, right] = r.request.stages;
  if (left.kind !== "games" || right.kind !== "games") throw Error();
  left.window!.size = right.window!.size = 12;
  row.values["a.avg_pts"] = 9 / 12;
  row.values["b.avg_pts"] = 10 / 12;
  row.values.gap0 = 1 / 12;
  const plan = planStudy(r);
  const x = plan.answer.linked!;
  const first = x.sides[0];
  const target = study.linkedTarget(r, first);
  const games = Array.from({ length: 12 }, (_, i) => ({
    game_id: String(i),
    game_date: "2023-11-" + (10 + i),
    team_abbr: "HOU",
    opponent_team_abbr: "MIA",
    team_id: 1610612745,
    opponent_team_id: 1610612748,
    venue: "home",
    ast: 0,
    reb: 1,
    pts: i < 9 ? 1 : 0,
    wl: "W" as const,
  }));
  const plot: PlotSource = {
    key: "a",
    collect: () => vi.fn(),
    progress: () => null,
    label: first.label,
    drill: first.index,
    games,
    fields: ["pts"],
    origin: {
      caption: "First",
      generation: r.generation,
      request: target.stage,
      records: games.map((game) => ({ game, stage: "a" })),
    },
    file: { type: "study", item: target },
  };
  const chart = render(<AnswerChart answer={plan.answer} plots={[plot]} />);
  fireEvent.click(chart.getByText("Trend"));
  expect(chart.container).toHaveTextContent(/0\.75 PPG in this sample/);
  chart.unmount();
  expect(x.sides.map((y) => y.value)).toEqual(["0.75", "0.83"]);
  expect(x.gap?.delta).toBe(1 / 12);
  expect(x.rounding).toBe(false);
  const { container } = render(
    <StudyHeadline result={r} plan={plan} style="Comparison" wording="" />,
  );
  expect(container).toHaveTextContent(
    /First 12 qualifying games.*0\.75.*Last 12 qualifying games.*0\.83/,
  );
  expect(container).not.toHaveTextContent(/games\s*·\s*12 games/);
  expect(evidence(r, undefined, plan).grid.rows.map((x) => x[2])).toEqual([
    "0.75",
    "0.83",
  ]);
});

function rankedSeasons(relative = false) {
  const r = seasons(relative);
  for (const s of r.request.stages) {
    if (s.kind === "games") {
      delete s.player_ids;
      s.measures.push("games");
    }
    if (s.kind === "match") {
      s.having = ["a", "b"].map((k) => ({
        column: k + ".games",
        op: "ge" as const,
        value: 1,
      }));
      s.rank = { column: "net", order: "desc", top: 3 };
    }
  }
  r.stages[2].rank_complete = r.rank_complete = true;
  r.rows[0].rank = r.rows[0].tied = 1;
  Object.assign(r.rows[0].evidence, {
    verified_rank: 1,
    verified_tied: 1,
    position_complete: true,
    ties_complete: true,
  });
  return r;
}
it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "explains the direction of a ranked change and both qualified samples in %s",
  (style) => {
    const r = rankedSeasons();
    const plan = planStudy(r);
    expect(plan.answer.layout).toBe("ranking");
    const el = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="" />,
    ).container;
    for (const card of [el, copyCard(el)]) {
      expect(card).toHaveTextContent(/Rae Hill/);
      expect(card).toHaveTextContent(/FG%/);
      expect(card).toHaveTextContent(/\+0\.7\s*percentage points/);
      expect(card).toHaveTextContent(/2023–24.*48\.0%/);
      expect(card).toHaveTextContent(/2024–25.*48\.7%/);
      expect(card).toHaveTextContent(/12 FGM \/ 25 FGA/);
      expect(card).toHaveTextContent(/19 FGM \/ 39 FGA/);
      expect(card).toHaveTextContent(/Minimum 1 game in each/i);
      expect(card).not.toHaveTextContent(
        /net\b|2023-24|2024-25|compared by|least net/i,
      );
    }
    const exported = evidence(r, undefined, plan);
    expect(exported.wording).toMatch(/2023–24.*2024–25/);
    expect(exported.grid.rows[0].join(" ")).toMatch(/\+0\.7/);
  },
);
it.each([2.38, -0.124, 0.07])(
  "uses percent ticks on relative changes without treating them as shooting shares (%s)",
  (v) => {
    const m = planStudy(rankedSeasons(true)).answer.measures[0];
    const view = render(
      <CompareBars
        {...plotMeasure(m)}
        bars={[
          { label: "River", value: v, text: v * 100 + "%", count: "2 GP" },
        ]}
      />,
    ).container;
    const ticks = [...view.querySelectorAll(".chartTicks small")].map(
      (x) => x.textContent,
    );
    expect(ticks).toHaveLength(3);
    expect(ticks.every((t) => t?.includes("%"))).toBe(true);
    expect(
      Math.max(...ticks.map((t) => Math.abs(parseFloat(t!)))),
    ).toBeGreaterThanOrEqual(Math.abs(v * 100));
    expect(
      Math.max(...ticks.map((t) => Math.abs(parseFloat(t!)))),
    ).toBeLessThan(Math.abs(v * 200));
  },
);

it("keeps a percentage change distinct from percentage points and refuses invalid proofs", () => {
  const r = rankedSeasons(true);
  expect(
    render(<StudyHeadline result={r} wording="" />).container,
  ).toHaveTextContent(/\+1\.50%/);
  for (const variant of [
    "gap",
    "inputs",
    "settled",
    "outcomes",
    "rank",
    "qualifier",
    "reused",
  ]) {
    const next = structuredClone(r);
    const y = next.rows[0];
    if (variant === "gap") y.values.net = 1.5;
    if (variant === "inputs") y.rate_inputs["b.fg_pct"] = [19, 42];
    if (variant === "rank") y.evidence.position_complete = false;
    if (variant === "qualifier") next.request.stages[2].having![1].value = 4;
    if (variant === "outcomes")
      y.evidence.outcomes = [y.values, { ...y.values, net: 0 }];
    if (variant === "settled") next.rank_complete = false;
    if (variant === "reused")
      next.request.stages[2].compute![0].args = ["b.fg_pct", "b.fg_pct"];
    expect(planStudy(next).answer.ranking).toBeUndefined();
  }
});
it("keeps both periods and does not infer a settled field from an omitted explanatory note", () => {
  const r = rankedSeasons();
  for (let i = 0; i < 2; i++) {
    const s = r.request.stages[i];
    if (s.kind !== "games") throw Error();
    s.period = r.stages[i].period = "Q1";
  }
  r.stages[0].membership_complete = false;
  r.stages[2].excluded = { below_cutoff: 89 };
  const { answer: a } = planStudy(r);
  expect(a.ranking?.standalone).toContain("Q1");
  expect(a.ranking?.standalone).not.toContain("90 players");
  expect(a.ranking?.notices.join(" ")).toMatch(/qualif|uncertain/i);
});

it("substitutes explanations by code without relying on the stage name embedded in a note", () => {
  const r = uncertainLink();
  r.notes.splice(0, 2, "Updated coverage copy.", "New explanation about a.");
  const plan = planStudy(r);
  expect(plan.answer.bounded?.notices).toEqual(["December records missing."]);
  const el = render(<StudyHeadline result={r} wording="" />).container;
  expect(el).toHaveTextContent(/unresolved.*December/i);
  expect(el).not.toHaveTextContent(/Updated coverage|New explanation/);
});

function improvement(partial = false) {
  const r = partial ? uncertainLink() : sameSeason().r;
  const [a, b, m] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games" || m.kind !== "match")
    throw Error();
  for (const [i, s] of [a, b].entries()) {
    delete s.player_ids;
    s.steps = [];
    s.minimums = [{ by: ["player"], stat: "games", minimum: i ? 5 : 11 }];
    s.measures!.push("fg_pct");
    const label = s.name + ".fg_pct";
    const [n, d] = i ? [23, 43] : [11, 22];
    r.rows[0].rate_inputs[label] = [n, d];
    r.rows[0].values[label] = n / d;
    r.columns[label] = {
      ...r.columns["a.avg_pts"],
      unit: "fraction",
      dimension: "fraction",
    };
  }
  delete a.start_date;
  delete b.start_date;
  delete a.end_date;
  delete b.end_date;
  b.season_type = "Playoffs";
  r.rows[0].values["b.first_date"] = "2024-04-20";
  r.rows[0].values["b.last_date"] = "2024-05-20";
  const row = r.rows[0];
  if (!partial) {
    row.values["a.avg_pts"] = 65 / 11;
    row.values["b.avg_pts"] = 137 / 16;
    row.values.gap0 = 137 / 16 - 65 / 11;
  }
  m.having = [
    { column: "gap0", op: "gt", value: 0 },
    { column: "b.fg_pct", op: "ge", value: "a.fg_pct" },
  ];
  m.rank = { column: "gap0", order: "desc", top: 3 };
  r.stages[2].rank_complete = r.rank_complete = true;
  row.rank = row.tied = 1;
  Object.assign(row.evidence, {
    verified_rank: 1,
    verified_tied: 1,
    position_complete: true,
    ties_complete: true,
  });
  return r;
}
it("explains the ranked overtime change in the same terms as the credited points", () => {
  const r = improvement();
  for (const [i, s] of r.request.stages.entries())
    if (s.kind === "games") {
      s.period = r.stages[i].period = "OT";
      r.columns[s.name + ".avg_pts"].unit = "PTS/OT game";
    }
  r.columns.gap0.unit = "PTS/OT game";
  const plan = planStudy(r);
  expect(plan.answer.layout).toBe("ranking");
  const card = render(
    <StudyHeadline result={r} plan={plan} style="Classic" wording="" />,
  ).container;
  for (const view of [card, copyCard(card)]) {
    expect(view).toHaveTextContent(/Hill averaged 2.7 more overtime points/i);
    expect(view).toHaveTextContent(
      /in the playoffs than in the regular season/i,
    );
    expect(view).not.toHaveTextContent(/PPG|OT game change/);
    expect(view).toHaveTextContent(/OT stats only|only overtime stats/i);
  }
});
it.each([false, true])(
  "binds each ranked gain to both samples and cross-sample qualifications (range %s)",
  (partial) => {
    const r = improvement(partial);
    const plan = planStudy(r);
    expect(plan.answer.layout).toBe("ranking");
    for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
      const root = render(
        <StudyHeadline result={r} plan={plan} wording="" style={style} />,
      ).container;
      for (const card of [root, copyCard(root)]) {
        expect(card).toHaveTextContent(/Rae Hill/);
        expect(card).toHaveTextContent(partial ? /\+3\.8 to \+5\.0/ : /\+2\.7/);
        expect(card).toHaveTextContent(/regular season.*playoffs/i);
        expect(card).toHaveTextContent(
          /FG%.*(held|fell|drop|lower|decline|≥|match|maintain)/i,
        );
        expect(card).toHaveTextContent(/11 games.*5 games/);
        expect(card).not.toHaveTextContent(
          /gap0|Check a |a\.fg|Top.*ranks.*highest first/i,
        );
        if (partial) {
          expect(card).toHaveTextContent(/11–12 games/);
          expect(card).toHaveTextContent(/confirmed|certain/i);
          expect(card).toHaveTextContent(/unresolved|partial/i);
          expect(card).toHaveTextContent(/December records missing/);
        }
      }
    }
    const out = evidence(r, undefined, plan);
    expect(out.wording).toMatch(/FG%/);
    expect(out.grid.rows[0].join(" ")).toMatch(
      partial ? /\+3\.8 to \+5\.0/ : /\+2\.7/,
    );
  },
);
it("never certifies a matched ranking with inconsistent range, criterion, provenance, attempts, or placement", () => {
  for (const bad of [
    "gap",
    "floor",
    "qualification",
    "attempts",
    "test",
    "rank",
    "unmarked",
    "column",
    "membership",
    "unknown",
  ]) {
    const r = improvement(true);
    const x = r.rows[0],
      e = x.evidence;
    if (bad === "gap") e.value_ranges.gap0 = [3.2, 5];
    if (bad === "floor") e.value_ranges["a.games"] = [10, 12];
    if (bad === "test") r.request.stages[2].having![0].value = 4;
    if (bad === "rank") e.position_complete = false;
    if (bad === "membership") e.membership_complete = false;
    if (bad === "attempts") x.rate_inputs["b.fg_pct"][1] = 70;
    if (bad === "unmarked") e.uncertain_measures.pop();
    if (bad === "column") r.request.stages[2].having![1].value = "a.avg_pts";
    if (bad === "qualification") {
      x.values["b.fg_pct"] = 19 / 43;
      x.rate_inputs["b.fg_pct"] = [19, 43];
    }
    if (bad === "unknown") e.uncertain_measures.push("b.missing");
    expect(planStudy(r).answer.ranking, bad).toBeUndefined();
  }
});

it.each([true, false])(
  "evaluates a separately projected leader on both regular and sorted pages (bounded=%s)",
  (bounded) => {
    const r = improvement(bounded);
    r.leaders = [structuredClone(r.rows[0])];
    r.order_by = "gap0";
    r.rows[0].drill_index = 0;
    const plan = planStudy(r);
    expect(plan.answer.layout).toBe("ranking");
    expect(plan.answer.leaders?.[0].x.values.gap0.text).toBe(
      plan.answer.rows[0].values.gap0.text,
    );
    expect(evidence(r, undefined, plan).grid.rows).toHaveLength(1);
    const { container } = render(
      <StudyHeadline result={r} plan={plan} wording="" />,
    );
    expect(container).toHaveTextContent(
      bounded ? /\+3\.8 to \+5\.0/ : /\+2\.7/,
    );
    expect(container).not.toHaveTextContent(/unavailable|disagree/i);
  },
);
it("rejects a divergent second copy even when its change and position still match", () => {
  const r = improvement();
  const leader = structuredClone(r.rows[0]);
  r.leaders = [leader];
  r.order_by = "gap0";
  r.rows[0].drill_index = 0;
  for (const k of ["a.avg_pts", "b.avg_pts"])
    leader.values[k] = (leader.values[k] as number) + 1;
  expect(planStudy(r).answer.layout).toBe("conflict");
});

it("retains an independently supplied change leader on a page containing only another qualifier", () => {
  const r = improvement();
  const row = r.rows[0],
    leader = structuredClone(row);
  r.leaders = [leader];
  r.order_by = "gap0";
  r.page_size = 1;
  r.group_count = r.stages[2].groups = 2;
  r.has_more = true;
  row.keys.player = 105;
  row.labels.player = "Rue Lee";
  row.values["b.avg_pts"] = 122 / 16;
  row.values.gap0 = 122 / 16 - 65 / 11;
  row.rank = row.evidence.verified_rank = 2;
  row.drill_index = 1;
  const plan = planStudy(r);
  expect(plan.answer.layout).toBe("ranking");
  expect(plan.answer.ranking?.entries.map((e) => e.x.name)).toEqual([
    "Rae Hill",
  ]);
  const file = evidence(r, undefined, plan);
  expect(file.grid.rows).toHaveLength(1);
  expect(file.grid.rows[0].join(" ")).toContain("Rue Lee");
  expect(file.grid.rows[0].join(" ")).not.toContain("Rae Hill");
  expect(plan.answer.ranking?.chart).toBeUndefined();
  leader.values.gap0 = 42;
  expect(planStudy(r).answer.ranking).toBeUndefined();
});

function linkedScore(ranked: boolean, metric = "avg_margin") {
  const r = comparison(true);
  const [a, b, m] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games" || m.kind !== "match")
    throw Error();
  const x = r.rows[0];
  const unit = ranked ? "PTS/half" : "PTS/Q";
  for (const [i, s] of [a, b].entries()) {
    const ref = s.name + "." + metric;
    if (ranked) {
      s.period = i ? "H2" : "H1";
      delete s.player_ids;
    }
    r.stages[i].period = s.period;
    s.measures = [metric];
    s.steps = [];
    for (const key of ["avg_pts", "avg_ast"]) {
      delete x.values[s.name + "." + key];
      delete r.columns[s.name + "." + key];
    }
    r.columns[ref] = {
      label: "irrelevant",
      precision: 2,
      denominator: "games",
      unit,
      dimension: unit,
    };
    x.values[ref] = i ? 3.5 : 0.768;
  }
  m.compute = [
    { id: "diff", op: "difference", args: ["b." + metric, "a." + metric] },
  ];
  r.columns.diff = { ...r.columns.gap0, unit, dimension: unit };
  x.values.diff = 3.5 - 0.768;
  for (const key of ["gap0", "gap1"]) {
    delete x.values[key];
    delete r.columns[key];
  }
  if (ranked) {
    m.rank = { column: "diff", order: "desc" };
    r.stages[2].rank_complete = r.rank_complete = true;
    const second = structuredClone(x);
    second.keys.player = 9;
    second.labels.player = "June Lake";
    second.values["a." + metric] = 1.041;
    second.values["b." + metric] = 3.7;
    second.values.diff = 3.7 - 1.041;
    r.rows.push(second);
    r.group_count = 2;
    for (const s of r.stages) s.inputs = s.groups = 2;
    for (const [index, row] of r.rows.entries()) {
      row.rank = index + 1;
      row.tied = 1;
      Object.assign(row.evidence, {
        verified_rank: row.rank,
        verified_tied: 1,
        position_complete: true,
        ties_complete: true,
      });
    }
  }
  return r;
}

it.each([false, true])(
  "uses a common credit and period-specific sides for score comparisons · ranked %s",
  (ranked) => {
    const r = linkedScore(ranked, ranked ? "avg_margin" : "avg_opp_pts");
    const plan = planStudy(r);
    expect(plan.answer.layout).toBe(ranked ? "ranking" : "linked");
    const title = ranked ? "Margin / half" : "Opp PTS / Q";
    for (const style of ["Classic", "Comparison", "Minimal", "Context"]) {
      const node = render(
        <StudyHeadline result={r} plan={plan} wording="" style={style} />,
      ).container;
      for (const face of [node, copyCard(node)]) {
        expect(face).toHaveTextContent(title);
        expect(face).not.toHaveTextContent(/Margin \/ H[12]|Opp PTS \/ Q[14]/);
        expect(face).toHaveTextContent(
          ranked
            ? /H1.*0\.8.*H2.*3\.5/
            : style === "Classic"
              ? /3\.5 points in Q4 \(.*games\) and 0\.8 in Q1 \(.*games\)/
              : /Q4.*3\.5.*Q1.*0\.8/,
        );
        if (ranked) expect(face).toHaveTextContent(/2\.73/);
        if (style === "Classic")
          expect(face).toHaveTextContent(
            ranked
              ? /scoring margin .* higher in the second half/
              : /On average, Hill’s team allowed/,
          );
      }
    }
    const g = evidence(r, undefined, plan);
    expect(g.grid.columns.map((x) => x.name).join(" ")).toContain(title);
    expect(g.grid.columns.map((x) => x.name).join(" ")).not.toMatch(
      /Margin \/ H[12]|Opp PTS \/ Q[14]/,
    );
  },
);

function computedSides(credit = "ast", ranked = true) {
  const r = ranked ? rankedSeasons() : seasons(),
    [a, b, m] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games" || m.kind !== "match")
    throw Error();
  const row = r.rows[0];
  row.rate_inputs = {};
  const numerator = "total_" + credit,
    label = credit.toUpperCase(),
    unit = label + "/TOV";
  b.season = a.season;
  [a, b].forEach((s, i) => {
    s.steps = [{ venue: i ? "home" : "away" }];
    s.measures = [numerator, "total_tov"];
    s.minimums = [{ stat: "games", minimum: 20, by: ["player"] }];
    const key = s.name + ".",
      count = i ? 37 : 55,
      top = i ? 105 : 80;
    const id = i ? "early" : "late";
    const column = (unit: string) => ({
      unit,
      dimension: unit,
      precision: 4,
      label: "alias",
    });
    delete r.columns[key + "fg_pct"];
    delete row.values[key + "fg_pct"];
    r.columns[key + numerator] = column(label);
    r.columns[key + "total_tov"] = column("TOV");
    r.columns[id] = { ...column(unit), denominator: key + "total_tov" };
    Object.assign(row.values, {
      [key + "games"]: 31,
      [key + "first_date"]: "2023-11-11",
      [key + "last_date"]: "2024-02-18",
      [key + numerator]: top,
      [key + "total_tov"]: count,
      [id]: top / count,
    });
  });
  r.columns.net = { label: "Net", unit, dimension: unit, precision: 3 };
  row.values.net = 105 / 37 - 80 / 55;
  if (ranked)
    m.having = [a, b].map((s) => ({
      column: s.name + ".total_tov",
      op: "ge",
      value: 20,
    }));
  m.compute = [
    { id: "early", op: "ratio", args: ["b." + numerator, "b.total_tov"] },
    { id: "late", op: "ratio", args: ["a." + numerator, "a.total_tov"] },
    { id: "net", op: "difference", args: ["early", "late"] },
  ];
  return r;
}
it.each([
  ["ast", true],
  ["reb", true],
  ["reb", false],
] as const)(
  "traces %s ratios to the named samples rather than formula aliases (rank %s)",
  (credit, ranked) => {
    const r = computedSides(credit, ranked),
      plan = planStudy(r);
    expect(plan.answer.layout).toEqual(ranked ? "ranking" : "linked");
    for (const style of ["Classic", "Context", "Minimal", "Comparison"]) {
      const node = render(
        <StudyHeadline result={r} plan={plan} wording="" style={style} />,
      ).container;
      for (const card of [node, copyCard(node)]) {
        expect(card).toHaveTextContent(credit.toUpperCase() + "/TOV");
        if (ranked) expect(card).toHaveTextContent(/Home.*2\.84.*Road.*1\.45/);
        expect(card).toHaveTextContent(
          /Home.*(?:2\.84.*105.*37|105.*37.*2\.84)/,
        );
        expect(card).toHaveTextContent(/Road.*(?:1\.45.*80.*55|80.*55.*1\.45)/);
        expect(card).toHaveTextContent(/\+1\.38/);
        expect(card).toHaveTextContent(/31\s*games/);
        expect(card).toHaveTextContent(/Minimum 20 games/);
        if (ranked)
          expect(card).toHaveTextContent(/20.*turnovers|turnovers.*20/i);
        expect(card).not.toHaveTextContent(/alias|early|late\b|\bnet\b/i);
      }
    }
    const grid = evidence(r, undefined, plan).grid;
    const table = [
      grid.columns.map((c) => c.name).join(" "),
      ...grid.rows.flat(),
    ].join(" ");
    expect(table).toContain("Home");
    expect(table).toContain("Road");
    expect(table).toContain("2.84");
    expect(table).toContain("1.45");
  },
);
it("keeps settled source omissions out of a verified change without extending certainty to unranked players", () => {
  const r = computedSides(),
    s = r.stages[0];
  s.complete = s.membership_complete = false;
  s.additional_possible_groups = 1;
  s.notes = ["The inputs have no effect."];
  s.note_info = [{ code: "settled_inputs" }];
  r.notes = ["Other phrasing for the same source."];
  r.note_info = [{ code: "settled_stage", key: "a" }];
  r.stages[2].excluded = { below_cutoff: 32 };
  const { answer } = planStudy(r);
  expect(answer.ranking?.story).toMatch(
    /more assists per turnover at home than on the road/i,
  );
  expect(answer.ranking?.standalone).not.toMatch(
    /may still qualify|33 players|Other phrasing/,
  );
  r.notes.push("The field outside these ranks may change.");
  r.note_info.push({ code: "wider_qualification" });
  expect(planStudy(r).answer.ranking?.standalone).toContain(
    "outside these ranks",
  );
});
it("requires the same supported quotient on both sides with exact totals, valid denominators and direction", () => {
  for (const fault of [
    "side",
    "value",
    "denominator",
    "proof",
    "sign",
    "alias",
    "other",
  ]) {
    const r = computedSides(),
      m = r.request.stages[2],
      row = r.rows[0];
    if (fault === "side") m.compute![0].args![1] = "a.total_tov";
    if (fault === "value") row.values["b.total_ast"] = 104;
    if (fault === "denominator") r.columns.late.denominator = "b.total_tov";
    if (fault === "proof") row.evidence.uncertain_measures.push("a.total_ast");
    if (fault === "sign") row.values.net = 80 / 55 - 105 / 37;
    if (fault === "alias") m.compute![1].id = "early";
    if (fault === "other")
      m.compute!.push({
        id: "other",
        op: "difference",
        args: ["late", "early"],
      });
    expect(planStudy(r).answer.outputs?.changes, fault).toBeUndefined();
  }
});

function matchedSubjects(partition?: "venue" | "outcome") {
  const r = comparison(true),
    [a, b, m] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games" || m.kind !== "match")
    throw Error();
  const x = r.rows[0];
  m.compute = m.compute!.slice(0, 1);
  delete r.columns.gap1;
  delete x.values.gap1;
  if (partition) {
    m.on.push(partition);
    m.rank = { within: [partition], column: "gap0", order: "desc", top: 2 };
    r.stages[2].rank_complete = r.rank_complete = true;
    for (const t of r.stages) t.keys.push(partition);
    for (const s of [a, b]) {
      s.by = ["player", partition];
      delete s.player_ids;
      s.steps = [];
      s.minimums = [{ stat: "games", minimum: 10, by: s.by }];
    }
    x.rank = x.tied = 1;
    Object.assign(x.evidence, {
      verified_rank: 1,
      verified_tied: 1,
      position_complete: true,
      ties_complete: true,
    });
    x.keys[partition] = x.labels[partition] =
      partition === "outcome" ? "L" : "home";
  } else {
    a.player_ids = b.player_ids = [9, Number(x.keys.player)];
  }
  const y = structuredClone(x);
  if (partition)
    y.keys[partition] = y.labels[partition] =
      partition === "outcome" ? "W" : "away";
  y.keys.player = 9;
  y.labels.player = "Wren Lake";
  Object.assign(y.values, {
    "a.avg_pts": 1.25,
    "b.avg_pts": 4.25,
    "b.avg_ast": 9,
    gap0: 3,
  });
  r.rows.push(y);
  r.group_count = 2;
  for (const t of r.stages) t.groups = t.inputs = 2;
  return r;
}
it.each([undefined, "outcome", "venue"] as const)(
  "keeps both operands and samples ahead of other requested values in a matched set %s",
  (partition) => {
    const r = matchedSubjects(partition),
      plan = planStudy(r);
    expect(plan.answer.layout).toBe("matched");
    for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
      const node = render(
        <StudyHeadline result={r} plan={plan} wording="" style={style} />,
      ).container;
      for (const card of [node, copyCard(node)]) {
        expect(card).toHaveTextContent(/Rae Hill/);
        expect(card).toHaveTextContent(/Wren Lake/);
        expect(card).toHaveTextContent(/Q1.*1\.3.*11\s*games/);
        expect(card).toHaveTextContent(/Q4.*4\.3.*16\s*games/);
        expect(card).toHaveTextContent(/\+3\.0/);
        if (!partition)
          expect(card).not.toHaveTextContent(/rank|leader|first place/i);
        else {
          expect(card).toHaveTextContent(/#1.*#1/);
          expect(card).toHaveTextContent(
            partition === "outcome"
              ? /Losses.*Wins|Wins.*Losses/
              : /Home.*Road|Road.*Home/,
          );
          expect(card).toHaveTextContent(/Minimum 10 games/);
        }
        expect(card).not.toHaveTextContent(/gap0|first within|AST/);
      }
    }
    const table = orderedGroups(r, undefined, plan.answer.tableOrder);
    const grid = evidence(table, undefined, plan).grid;
    expect(grid.rows.flat()).toContain("+3.0");
    const names = grid.columns.map((x) => x.name).join(" ");
    expect(names).toMatch(/Q1.*PTS.*Q4.*PTS/);
    expect(names).toMatch(/Assists|AST/i);
    const chart = render(<AnswerChart answer={plan.answer} />).container;
    expect(chart).toHaveTextContent(/Q4/);
    expect(chart).toHaveTextContent(/Lake/);
    if (!partition) expect(grid.rows[0].join(" ")).toContain("Lake");
  },
);
it("does not promote unrelated comparisons, cut partitions or group floors to peer winners", () => {
  for (const fault of ["rank", "gap", "clock", "keys", "floor", "empty"]) {
    const r = matchedSubjects("outcome"),
      x = r.rows[1],
      b = r.request.stages[1];
    if (b.kind !== "games") throw Error();
    if (fault === "rank") x.rank = 2;
    if (fault === "gap") x.values.gap0 = -3;
    if (fault === "clock") b.period = "H1";
    if (fault === "keys") delete x.keys.outcome;
    if (fault === "floor") b.minimums![0].by = ["player"];
    if (fault === "empty") {
      r.rows.pop();
      r.has_more = true;
    }
    expect(planStudy(r).answer.layout, fault).not.toBe("matched");
  }
});

function emptyRanks(relative: boolean) {
  const r = rankedSeasons(relative);
  const [a, b, m] = r.request.stages;
  if (a.kind !== "games" || b.kind !== "games" || m.kind !== "match")
    throw Error();
  a.steps = b.steps = [{ venue: "away" }];
  m.having!.forEach((t) => (t.value = 45));
  r.rows = [];
  r.group_count = r.stages[2].groups = 0;
  r.stages[2].inputs = 5;
  r.stages[2].excluded = { calculated_filters: 5 };
  for (const t of r.stages.slice(0, 2)) {
    t.groups = t.inputs = 5;
    t.complete = false;
    t.excluded = { unresolved: 2 };
    t.notes = ["Translated upstream caveat"];
    t.note_info = [{ code: "settled_inputs" }];
  }
  r.notes = ["Arbitrary A", "Arbitrary B"];
  r.note_info = [
    { code: "settled_stage", key: "a" },
    { code: "settled_stage", key: "b" },
  ];
  return r;
}
it.each([false, true])(
  "keeps the direction, sample and requirements when a ranked match has no surviving entrant (relative %s)",
  (relative) => {
    const r = emptyRanks(relative);
    const p = planStudy(r);
    expect(p.answer.layout).toBe("empty");
    for (const style of ["Classic", "Context", "Minimal", "Comparison"]) {
      const el = render(
        <StudyHeadline result={r} plan={p} wording="" style={style} />,
      ).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent(/FG%/);
        expect(card).toHaveTextContent(
          relative ? /relative change/i : /percentage points|\(pp\)/i,
        );
        expect(card).toHaveTextContent(/2023–24.*2024–25/);
        expect(card).toHaveTextContent(
          /no (qualifying players|players qualified)/i,
        );
        expect(card).toHaveTextContent(/Road.*45 games in each season/i);
        expect(card).not.toHaveTextContent(
          /net\b|Arbitrary|away|0 players|compared by|\.games|0\.0%/i,
        );
      }
    }
    expect(p.answer.linkedHeadings?.get("net")).toMatch(/FG%/);
    expect(p.answer.emptyScope).toMatch(/45 games/);
    expect(p.answer.stageLabels?.get("b")).toMatch(/2024–25/);
  },
);
it.each([
  "missing rank proof",
  "upstream open",
  "possible entrant",
  "wrong units",
  "omitted rows",
])("rejects an unsupported no-qualifier claim with %s", (part) => {
  const r = emptyRanks(false);
  if (part === "missing rank proof") r.rank_complete = false;
  if (part === "upstream open") r.note_info = [];
  if (part === "possible entrant") r.additional_possible_groups = 1;
  if (part === "wrong units") r.columns.net.unit = "PTS";
  if (part === "omitted rows") r.has_more = true;
  expect(planStudy(r).answer.empty).toBeUndefined();
});

it("retains source precision when the leader’s two rounded seasons imply another improvement", () => {
  const r = improvement(),
    v = r.rows[0].values;
  v["a.avg_pts"] = 71 / 11;
  v["b.avg_pts"] = 133 / 16;
  v.gap0 = 133 / 16 - 71 / 11;
  const plan = planStudy(r);
  const card = render(
    <StudyHeadline result={r} plan={plan} style="Classic" wording="" />,
  ).container;
  for (const el of [card, copyCard(card)])
    expect(el).toHaveTextContent(/unrounded.*8\.31 − 6\.45 ≈ 1\.9/);
});
