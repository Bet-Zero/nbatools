import { evidence } from "./evidence";
import Research from "./Research";
import { download, report } from "../../lib/resultExport";
import { exportSelection } from "../../lib/collection";
import { splitExport } from "./split";
import Chart from "./Chart";
import { games } from "../../test/singleFixture";
import useGameLogs from "./useGameLogs";
import { planSplit } from "./presentation";
import { gamePlotMeasures } from "./answerPlot";
import { fireEvent, render, renderHook } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import { pair } from "../../test/answerSamples";
import type { GameResult } from "../../api/search";
import Board from "./Board";
import Inline from "./Inline";
import type { Grid } from "./image";
import { answerFor } from "./answer";
import { comparisonTable, tableReadings, fileReadings } from "./answerTable";

vi.mock(import("../../lib/resultExport"), async (original) => ({
  ...(await original()),
  download: vi.fn(),
}));

vi.mock("./Share", () => ({
  default: ({ grid }: { grid: Grid }) => (
    <output data-testid="projection">{JSON.stringify(grid)}</output>
  ),
}));

function display(Page: typeof Board | typeof Inline, result: GameResult) {
  const props = {
    result,
    wording: "",
    steps: [],
    bookmarked: false,
    refresh: vi.fn(),
    apply: vi.fn(),
    edit: vi.fn(),
    save: vi.fn(),
    ask: vi.fn(),
  };
  const { container, unmount } = render(<Page {...props} />);
  fireEvent.click(container.querySelector("button[aria-label=Share]")!);
  const grid = JSON.parse(
    container.querySelector("output[data-testid=projection]")!.textContent!,
  ) as Grid;
  const cells = Array.from(
    container.querySelectorAll("table:is(.board,.splitTable)>tbody>tr"),
  ).map((r) => r.textContent);
  unmount();
  return { grid, cells };
}

function shooting() {
  const { game, study } = pair();
  const q = study.request.stages[0];
  if (q.kind !== "games") throw Error();
  delete q.period;
  delete game.request.period;
  game.request.analysis = {
    version: "1",
    measures: ["avg_pts", "fg_pct", "ft_pct"],
    within: [],
    minimums: [],
    having: [],
  };
  q.measures = [...game.request.analysis.measures];
  game.unit = "PPG";
  study.columns.avg_pts.unit = "PTS/G";
  for (const k of ["fg_pct", "ft_pct"])
    study.columns[k] = {
      label: k,
      dimension: k,
      unit: "fraction",
      precision: 2,
    };
  game.rows.forEach((r, i) => {
    const s = study.rows[1 - i];
    const [m, a, f, t] = i ? [0, 5, 2, 10] : [7, 15, 11, 11];
    const rates = { fg_pct: m / a, ft_pct: f / t };
    r.line = { pts: Number(r.value), ...rates };
    r.values = { avg_pts: Number(r.value), ...rates };
    r.rate_inputs = { fg_pct: [m, a], ft_pct: [f, t] };
    Object.assign(s.values, rates);
    Object.assign(s.rate_inputs, r.rate_inputs);
  });
  return { game, study };
}

it("binds every requested percentage to the correct attempts for either source and display order", () => {
  const { game, study } = shooting();
  const { grid, cells } = display(Board, game);
  expect(cells[0]).toMatch(/46.7%.*7 FGM \/ 15 FGA.*100.0%.*11 FTM \/ 11 FTA/);
  const s = comparisonTable(study, answerFor(study))!.grid;
  for (const table of [grid, s]) {
    for (const row of table.rows) {
      const north = row[0] === "North Park";
      expect(row.slice(3, 5)).toEqual(
        north
          ? ["46.7%\n7 FGM / 15 FGA", "100.0%\n11 FTM / 11 FTA"]
          : ["0.0%\n0 FGM / 5 FGA", "20.0%\n2 FTM / 10 FTA"],
      );
      expect(row[2]).not.toMatch(/\//);
    }
    expect(table.columns.slice(2, 5).every((c) => c.featured)).toBe(true);
  }
});

it("does not certify a denominator belonging to another percentage", () => {
  const { game, study } = shooting();
  game.rows[0].rate_inputs!.fg_pct = study.rows[1].rate_inputs.fg_pct = [6, 15];
  const g = display(Board, game).grid;
  const s = comparisonTable(study, answerFor(study))!.grid;
  for (const table of [g, s]) {
    const row = table.rows.find((r) => r[0] === "North Park")!;
    expect(row[3]).not.toContain("6 FGM / 15 FGA");
    expect(row[3]).toContain("Attempts unavailable");
    expect(row[4]).toContain("11 FTM / 11 FTA");
  }
});

it("uses one reading of close teammate rates for the chart, table and selected file", () => {
  const game = companion();
  const [withPlayer] = game.rows,
    [without] = game.counterpart!.rows;
  for (const [i, x] of [withPlayer, without].entries()) {
    const attempts: [number, number] = i ? [32, 75] : [61, 143];
    x.values!.fg_pct = x.line!.fg_pct = attempts[0] / attempts[1];
    x.rate_inputs!.fg_pct = attempts;
  }
  const plan = planSplit(game);
  const table = tableReadings(plan.answer, plan.requested);
  const chart = gamePlotMeasures(plan.rows, plan.answer).find(
    (x) => x.key === "fg_pct",
  )!;
  const context = plan.context[0];
  const entry = plan.answer.companion!.values.fg_pct;
  expect(table.values(without)[1]).toBe("42.67%\n32 FGM / 75 FGA");
  expect(chart.read(context)?.text).toEqual(entry.text);
  expect(chart.read(context)).toBe(entry);
  expect(answerFor(game).companion?.values.fg_pct).toEqual(entry);
  expect(plan.answer.locate(without)).toBeUndefined();
  expect(plan.answer.gaps.size).toBe(0);
  expect(plan.answer.companion?.row).toBe(without);
  // Switching sides must retain the sample's own reference line, even
  // though the optional context can never be a directed gap operand.
  const { result } = renderHook(() => useGameLogs(game));
  const logs = Object.fromEntries(
    plan.rows.map(({ label, key, row }, i) => {
      const [made, attempted] = row.rate_inputs!.fg_pct!;
      const n = row.sample.performances;
      const points = Array.from({ length: n }, (_, j) => {
        const credit = (total: number) =>
          Math.floor(total / n) + Number(j < total % n);
        return {
          ...games[j % games.length],
          game_id: "002250000" + i + j,
          player_id: row.player_id!,
          game_date: "2025-12-" + (10 + j),
          stats: {
            ...games[j % games.length].stats,
            fgm: credit(made!),
            fga: credit(attempted!),
          },
        };
      });
      return [key ?? label, { games: points }];
    }),
  );
  const view = render(
    <Chart
      plan={plan}
      rows={plan.rows}
      source={{ ...result.current, logs }}
      refresh={vi.fn()}
    />,
  );
  fireEvent.change(view.getByLabelText("Chart measure"), {
    target: { value: "fg_pct" },
  });
  fireEvent.click(view.getByRole("button", { name: "Trend" }));
  expect(view.container.querySelector(".lineLegend")).toHaveTextContent(
    "42.66%",
  );
  fireEvent.change(view.getByLabelText("Sample"), { target: { value: "1" } });
  expect(view.container.querySelector(".lineLegend")).toHaveTextContent(
    "42.67%",
  );
  view.unmount();

  const changed = {
    ...game,
    counterpart: { ...game.counterpart!, cutoff: "2004-03-02" },
  };
  const fresh = planSplit(changed);
  expect(fresh.context).toHaveLength(0);
  expect(fresh.answer.rows[0].values.fg_pct.text).toBe("42.7%");
  for (const patch of [{ player_id: 3 }, { group: { player: 99 } }]) {
    const other = { ...game.counterpart!, rows: [{ ...without, ...patch }] };
    expect(planSplit({ ...game, counterpart: other }).context).toHaveLength(0);
  }
});

function companion() {
  const { game } = shooting();
  game.request.player_ids = [9];
  game.request.steps = [{ player_id: 4, state: "with" }];
  game.group_count = 1;
  game.identities = { players: [{ id: 4, name: "Shay North" }], teams: [] };
  const row = game.rows.pop()!;
  game.counterpart = {
    ...game,
    request: { ...game.request, steps: [{ player_id: 4, state: "without" }] },
    rows: [
      // pair() starts with two players in the same games. A teammate
      // contrast has a single subject and disjoint appearance IDs.
      {
        ...row,
        player_id: 9,
        player_name: "North Park",
        label: "North Park",
        group: { player: 9 },
        game_ids: row.game_ids.map((_, i) => String(200 + i)),
      },
    ],
  };
  return game;
}

it("rejects a conflicting opposite sample without losing the requested readings", () => {
  const r = companion();
  const other = r.counterpart!.rows[0];
  other.game_ids[1] = r.rows[0].game_ids[0];
  const plan = planSplit(r);
  expect(plan.context).toHaveLength(0);
  expect(plan.answer.companion).toBeUndefined();
  const { grid } = display(Inline, r);
  expect(grid.rows).toHaveLength(1);
  expect(grid.rows[0].slice(3, 5)).toEqual([
    "46.7%\n7 FGM / 15 FGA",
    "100.0%\n11 FTM / 11 FTA",
  ]);
});

it("keeps optional context separate from the requested row and the default table extras", () => {
  const r = companion();
  const { grid, cells } = display(Inline, r);
  expect(grid.rows[0].slice(3, 5)).toEqual([
    "46.7%\n7 FGM / 15 FGA",
    "100.0%\n11 FTM / 11 FTA",
  ]);
  expect(grid.rows[1].slice(3, 5)).toEqual([
    "0.0%\n0 FGM / 5 FGA",
    "20.0%\n2 FTM / 10 FTA",
  ]);
  expect(grid.rows[1][0]).toMatch(/without.*comparison/i);
  expect(cells[1]).toMatch(/0.0%.*0 FGM \/ 5 FGA.*20.0%.*2 FTM \/ 10 FTA/);
  expect(grid.columns.slice(5).some((c) => c.featured)).toBe(false);
  expect(answerFor(r).rows).toHaveLength(1);
  r.counterpart!.generation = "other";
  const invalid = display(Inline, r).grid;
  expect(invalid.rows.flat().join(" ")).not.toMatch(
    /0 FGM \/ 5 FGA|2 FTM \/ 10 FTA/,
  );
  expect(invalid.rows).toHaveLength(1);
  expect(planSplit(r).context).toHaveLength(0);
});

it("carries an explicitly requested GP from the original readings even when the compact line omits it", () => {
  const game = companion();
  game.request.analysis!.measures.push("games");
  for (const r of [game, game.counterpart!]) {
    const x = r.rows[0];
    x.values!.games = x.sample.performances;
  }
  const plan = planSplit(game);
  expect(plan.requested.map((c) => c.key)).not.toContain("games");
  const stale = () => {
    throw new Error("A chart must not re-evaluate the count");
  };
  for (const item of plan.rows)
    Object.defineProperty(item.row.values!, "games", { get: stale });
  const c = gamePlotMeasures(plan.rows, plan.answer).find(
    (c) => c.key === "games",
  );
  expect(c).toBeDefined();
  for (const item of plan.rows)
    expect(c?.read(item)?.raw).toBe(item.row.sample.performances);
});

it.each([true, false])(
  "keeps close primary values in selected files, with optional context %s",
  (context) => {
    const game = context ? companion() : shooting().game;
    const all = game.rows.concat(game.counterpart?.rows ?? []);
    const exact = [61 / 143, 32 / 75];
    for (const [i, row] of all.entries()) {
      const q = ((i && game.counterpart) || game).request;
      q.metric = "fg_pct";
      q.calculation = "rate";
      q.analysis!.measures = ["fg_pct", "avg_pts"];
      row.sample.numerator = i ? 32 : 61;
      row.sample.denominator = i ? 75 : 143;
      row.rate_inputs!.fg_pct = [row.sample.numerator, row.sample.denominator];
      row.value =
        row.answer_value =
        row.values!.fg_pct =
        row.line!.fg_pct =
          exact[i];
    }
    game.unit = "FG%";
    const plan = context ? planSplit(game) : undefined;
    const a = plan?.answer ?? answerFor(game);
    const ordered = plan
      ? splitExport(game, plan.rows, plan.label)
      : { ...game, rows: game.rows.slice().reverse() };
    const part = exportSelection(ordered, Number(context), Number(context) + 1);
    expect(a.rows[0].values.fg_pct.text).toBe("42.66%");
    const file = (data: typeof part, ext: "csv" | "txt" | "json") =>
      report(data, ext, undefined, fileReadings(data, a));
    for (const ext of ["csv", "txt"] as const) {
      expect(file(ordered, ext)).toContain("42.66%");
      expect(file(ordered, ext)).toContain("42.67%");
      expect(file(part, ext)).not.toContain("42.66%");
      expect(file(part, ext)).toContain("42.67%");
      expect(file({ ...part, generation: "another" }, ext)).not.toContain(
        "42.67%",
      );
    }
    if (!context) {
      const { getByLabelText } = render(
        <Research
          result={game}
          onOpen={vi.fn()}
          onPage={vi.fn()}
          wording=""
          steps={[]}
          bookmarked={false}
          apply={vi.fn()}
          ask={vi.fn()}
          save={vi.fn()}
          edit={vi.fn()}
          manage={null}
        />,
      );
      fireEvent.click(getByLabelText("More options"));
      for (const label of ["Export CSV", "Export Text"]) {
        fireEvent.click(getByLabelText(label));
        const contents = vi.mocked(download).mock.lastCall?.[0];
        expect(contents).toContain("42.66%");
        expect(contents).toContain("42.67%");
      }
    }
    expect(file(part, "csv")).toContain(String(exact[1]));
    expect(JSON.parse(file(part, "json")).result.rows).toEqual([
      expect.objectContaining({ value: exact[1] }),
    ]);
  },
);

it("carries the same featured credits and ordered filters through a multi-step teammate split and each graphic", () => {
  const { game } = shooting();
  const q = game.request;
  q.player_ids = [9];
  q.steps = [{ last: 20 }, { wl: "W" }];
  q.split_by_player = 4;
  game.identities = { players: [{ id: 4, name: "Shay North" }], teams: [] };
  game.rows.forEach((row, i) => {
    row.player_id = 9;
    row.player_name = "North Park";
    row.group = { player: 9, presence: i ? "without" : "with" };
  });
  game.differences = { avg_pts: 1, fg_pct: 7 / 15, ft_pct: 0.8 };
  const plan = planSplit(game);
  const a = plan.answer;
  expect(a.presenceLogs).toBe(true);
  const projection = (r: GameResult) =>
    evidence(r, undefined, undefined, undefined, a);
  const grid = projection(game).grid;
  expect(grid.columns.filter((c) => c.featured).map((c) => c.name)).toEqual([
    "PPG",
    "FG%",
    "FT%",
  ]);
  expect(grid.rows[0].slice(0, 5)).toEqual([
    "With Shay North",
    "8",
    "7.3",
    "46.7%\n7 FGM / 15 FGA",
    "100.0%\n11 FTM / 11 FTA",
  ]);
  expect(projection(game).wording).toMatch(
    /North Park.*With and without Shay North.*Last 20 games played by North Park → Wins/i,
  );
  expect(plan.standalone).toBe(projection(game).wording);
  const reversed = { ...game, rows: game.rows.toReversed() };
  expect(projection(reversed).grid.rows[0].slice(0, 5)).toEqual([
    "Without Shay North",
    "4",
    "6.3",
    "0.0%\n0 FGM / 5 FGA",
    "20.0%\n2 FTM / 10 FTA",
  ]);
  expect(
    projection({ ...reversed, generation: "changed" }).grid.columns.filter(
      (c) => c.featured,
    ),
  ).toHaveLength(1);
  const { container } = render(
    <Research
      result={game}
      onOpen={vi.fn()}
      onPage={vi.fn()}
      wording=""
      steps={[]}
      bookmarked={false}
      apply={vi.fn()}
      ask={vi.fn()}
      save={vi.fn()}
      edit={vi.fn()}
      manage={null}
    />,
  );
  const table = container.querySelector("table")!;
  expect(table.querySelectorAll("th[class*=feature]")).toHaveLength(3);
  expect(table.querySelectorAll("td[class*=feature]")).toHaveLength(6);
});

it("prints each date once for a one-game side without losing the opposite interval", () => {
  const { game } = shooting();
  const sample = game.rows[0].sample;
  sample.end_date = sample.start_date;
  sample.performances = sample.games = 1;
  const pair = comparisonTable(game, answerFor(game));
  expect(pair?.grid.rows[0].at(-1)).toBe("Dec 4, 2025");
  expect(pair?.grid.rows[1].at(-1)).toBe("Dec 4, 2025\nJan 19, 2026");
});
