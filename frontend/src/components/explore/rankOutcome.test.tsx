import GameAnswer from "../results/patterns/GameAnswer";

import { plotBar } from "./answerPlot";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { ranking } from "../../test/rankSamples";
import { answerFor } from "./answer";
import { evidence } from "./evidence";
import RankedAnswer from "./RankedAnswer";
import { copyCard } from "./snapshot";

function field(
  kind: "wins" | "losses" | "record" | "rate",
  low = false,
  team = false,
) {
  const [g, s] = ranking(team ? "team" : "bench");
  const rate = kind === "rate" || kind === "record";
  const column = rate ? "win_pct" : kind;
  const measures = kind === "record" ? ["win_pct", "wins", "losses"] : [column];
  const rank = low ? "asc" : "desc";
  g.unit = rate ? (kind === "record" ? "W–L" : "Win %") : kind;
  Object.assign(g.request, {
    metric: "win_pct",
    calculation: kind,
    steps: team ? [] : g.request.steps,
    rank,
    analysis: undefined,
  });
  Object.assign(s.request.stages[0], {
    steps: g.request.steps,
    rank: { order: rank, column },
    measures,
    minimums: [],
  });
  for (const key of measures)
    s.columns[key] = {
      label: "Result",
      dimension: key,
      unit: key === "win_pct" ? "fraction" : key === "wins" ? "W" : "L",
      precision: 0,
    };
  delete s.columns.fg3_pct;
  delete s.columns.avg_pts;
  for (const [i, row] of g.rows.entries()) {
    const n = team ? 24 : 13;
    const amount = low ? i + 1 : 11 - i;
    const wins = kind === "losses" ? n - amount : amount;
    const losses = n - wins;
    const value = rate ? wins / n : amount;
    Object.assign(row.sample, {
      performances: n,
      games: n,
      wins,
      losses,
      numerator: wins,
      denominator: n,
      total: null,
      average: wins / n,
    });
    Object.assign(row, {
      value,
      answer_value: value,
      values: undefined,
      rate_inputs: {},
    });
    const v = s.rows[i].values;
    delete v.fg3_pct;
    delete v.avg_pts;
    Object.assign(v, {
      games: n,
      [column]: value,
      ...(kind === "record" && { wins, losses }),
    });
    Object.assign(s.rows[i], {
      rate_inputs: rate ? { win_pct: [wins, n] } : {},
    });
  }
  const multi = structuredClone(g);
  Object.assign(multi.request, {
    analysis: {
      version: "1",
      rank_by: column,
      measures,
      minimums: [],
      having: [],
      within: [],
    },
    calculation: rate ? "rate" : kind,
  });
  for (const [i, row] of multi.rows.entries()) {
    const other = s.rows[i];
    Object.assign(row, {
      values: Object.fromEntries(measures.map((k) => [k, other.values[k]])),
      rate_inputs: other.rate_inputs,
    });
  }
  return [g, multi, s] as const;
}

it.each(["wins", "losses"] as const)(
  "ranks final %s without substituting win percentage, across both results and all styles",
  (kind) => {
    for (const low of [false, true]) {
      const title = (low ? "Fewest " : "Most ") + kind;
      const amount = low ? "1" : "11";
      for (const r of field(kind, low)) {
        const a = answerFor(r);
        expect(a.ranking?.heading).toBe(title);
        expect(a.ranking?.chart?.map((v) => v.x.games)).toEqual([13, 13]);
        const { grid, wording } = evidence(
          r,
          undefined,
          undefined,
          undefined,
          a,
        );
        expect(wording).toContain(title);
        expect(grid.rows[0][3]).toBe(amount);
        for (const style of ["Classic", "Comparison", "Context", "Minimal"]) {
          const card = render(
            <RankedAnswer answer={a} style={style} />,
          ).container;
          for (const view of [card, copyCard(card)]) {
            expect(view).toHaveTextContent("Pat Moss");
            expect(view).toHaveTextContent("13 bench appearances");
            expect(view).toHaveTextContent(
              amount +
                " " +
                (low ? (kind === "losses" ? "loss" : "win") : kind),
            );
            expect(view).not.toHaveTextContent(
              /highest [wl]\b|lowest [wl]\b|win %|\/13|%/i,
            );
          }
        }
        expect(a.ranking?.story).toContain(low ? "fewest" : "most");
      }
    }
  },
);
it("withholds the winning summary for impossible or inconsistent outcome counts", () => {
  for (const r of field("losses")) {
    const first = r.rows[0];
    if ("sample" in first) Object.assign(first.sample, { wins: 3, losses: 10 });
    else first.values.losses = 19;
    expect(answerFor(r).ranking).toBeUndefined();
  }
});

it.each([true, false])(
  "orders verified W–L by winning percentage with both figures and a usable graph (ascending %s)",
  (low) => {
    for (const r of field("record", low, true)) {
      const a = answerFor(r);
      expect(a.ranking?.standalone).toMatch(/Win %|win percentage/);
      const pct = low ? "4.2%" : "45.8%";
      const record = low ? "1–23" : "11–13";
      expect(a.ranking?.chart?.length).toBe(2);
      const [point] = a.ranking!.chart!;
      const [c] = a.measures;
      expect(plotBar(c, point.x.values[c.key], point.x).text).toBe(
        record + " · " + pct,
      );
      const card = render(
        <RankedAnswer answer={a} style="Classic" />,
      ).container;
      for (const v of [card, copyCard(card)]) {
        expect(v).toHaveTextContent(record);
        expect(v).toHaveTextContent(pct);
        expect(v).toHaveTextContent("24 games");
        expect(v).not.toHaveTextContent(
          /\d wins\b|highest W–L|lowest W–L|highest Win %/i,
        );
      }
      const { grid } = evidence(r, undefined, undefined, undefined, a);
      const cells = grid.rows[0].join(" ");
      expect(cells).toContain(pct);
      expect(cells).toMatch(low ? /1–23|1 23/ : /11–13|11 13/);
    }
  },
);
it("keeps small tied percentages with their actual game counts", () => {
  for (const r of field("rate")) {
    for (const [i, x] of r.rows.entries()) {
      const n = i ? 4 : 1;
      Object.assign(x, { tied: 2, rank: 1, rate_inputs: { win_pct: [n, n] } });
      Object.assign(x.evidence!, { verified_tied: 2, verified_rank: 1 });
      if ("sample" in x) {
        Object.assign(x.sample, {
          games: n,
          performances: n,
          wins: n,
          losses: 0,
          numerator: n,
          denominator: n,
        });
        Object.assign(x, { answer_value: 1, value: 1 });
      }
      if (x.values) Object.assign(x.values, { games: n, win_pct: 1 });
    }
    const a = answerFor(r);
    const v = render(<RankedAnswer answer={a} style="Classic" />).container;
    expect(v).toHaveTextContent("2 tied for first");
    expect(v).toHaveTextContent(/1 bench appearance\b/);
    expect(v).toHaveTextContent("4 bench appearances");
    expect(v).not.toHaveTextContent("100.0% Win %");
    expect(v).toHaveTextContent(/Small sample.*No minimum games/);
  }
});
it("rejects a record or rank inconsistent with its source games or ordering", () => {
  for (const r of field("record")) {
    const x = r.rows[0];
    if ("sample" in x && !x.values) x.sample.wins = 2;
    else if (x.values) x.values.losses = 99;
    expect(answerFor(r).ranking).toBeUndefined();
  }
  for (const r of field("record")) {
    if ("view" in r)
      Object.assign(r.request.stages[0], {
        rank: { column: "win_pct", order: "asc" },
      });
    else r.request.rank = "asc";
    expect(answerFor(r).ranking).toBeUndefined();
  }
});

it("requires the winning fraction to cover the same games as the displayed appearances", () => {
  for (const r of field("rate")) {
    const x = r.rows[0];
    if ("sample" in x && !x.values) x.sample.denominator = 100;
    else Object.assign(x, { rate_inputs: { win_pct: [11, 100] } });
    expect(answerFor(r).ranking).toBeUndefined();
  }
});

it("ties winning percentage without assigning one team's record to every matchup", () => {
  for (const r of field("record", false, true)) {
    r.group_count = 2;
    r.has_more = false;
    const by = ["team", "opponent"];
    if ("view" in r) {
      Object.assign(r.request.stages[0], { by });
      Object.assign(r.stages[0], { keys: by, groups: 2, inputs: 2 });
    } else Object.assign(r.request, { group_by: by });
    const groups = r.rows.map((x, i) => {
      const n = i ? 4 : 2;
      Object.assign(x, { rank: 1, tied: 2 });
      Object.assign(x.evidence!, { verified_rank: 1, verified_tied: 2 });
      const group = { team: 1610612748, opponent: i ? 1610612751 : 1610612752 };
      if ("sample" in x) {
        Object.assign(x.sample, {
          performances: n,
          games: n,
          average: 1,
          wins: n,
          losses: 0,
          numerator: n,
          denominator: n,
        });
        Object.assign(x, {
          team_id: group.team,
          team_name: "MIA",
          group,
          value: 1,
          answer_value: 1,
          game_ids: Array.from({ length: n }, (_, j) => String(i * 6 + j + 1)),
        });
      } else {
        x.keys = group;
        Object.assign(x.labels, { team: "MIA", opponent: i ? "BKN" : "NYK" });
      }
      if (x.values) {
        Object.assign(x.values, { games: n, wins: n, losses: 0, win_pct: 1 });
        x.rate_inputs = { win_pct: [n, n] };
      }
      return group;
    });
    const a = answerFor(r);
    expect(a.ranking?.tied).toBe(2);
    expect(a.ranking?.chart?.map((p) => p.label).join(" ")).toMatch(/NYK.*BKN/);
    expect(a.ranking?.heading).toMatch(/win percentage.*opponent/i);
    if (!("view" in r) && !r.request.analysis) {
      const body = render(
        <GameAnswer
          result={r}
          answer={a}
          tools={() => null}
          onOpen={() => {}}
          onPage={() => {}}
        />,
      ).container.querySelector("tbody");
      expect(body).toHaveTextContent(/2–0.*100.0%.*4–0.*100.0%/);
    }
    const { grid, wording } = evidence(r, undefined, undefined, undefined, a);
    expect(wording).toMatch(/win percentage.*opponent/i);
    expect(grid.rows[1].join(" ")).toMatch(/BKN.*(4–0|4 0)/);
    for (const style of ["Classic", "Comparison", "Minimal", "Context"]) {
      const node = render(<RankedAnswer answer={a} style={style} />).container;
      for (const face of [node, copyCard(node)]) {
        expect(face).toHaveTextContent("2 tied");
        expect(face).toHaveTextContent("100.0%");
        expect(face).toHaveTextContent(/NYK.*2–0.*BKN.*4–0/);
      }
    }
    groups[1].opponent = groups[0].opponent;
    expect(answerFor(r).ranking).toBeUndefined();
  }
});

function openLeaders(kind: "wins" | "losses" | "record" | "rate") {
  const [, game, study] = field(kind);
  const partial = {
    complete: false,
    membership_complete: false,
    rank_complete: false,
    additional_possible_groups: 1,
  };
  Object.assign(game.request, { limit: 2, include_ties: true });
  Object.assign(study.request.stages[0].rank!, { top: 2 });
  Object.assign(study.stages[0], partial, { groups: 2, inputs: 3 });
  study.stages[0].excluded.unresolved = game.excluded = 1;
  for (const r of [game, study]) {
    Object.assign(r, partial, { group_count: 2, has_more: false });
    for (const x of r.rows) {
      Object.assign(x.evidence!, {
        verified_rank: 1,
        verified_tied: 2,
        ties_complete: false,
      });
      // Stat lines withhold both final fields while a tie is open.
      x.rank = "sample" in x ? null : 1;
      x.tied = null;
      x.values = { ...r.rows[0].values! };
      x.rate_inputs = r.rows[0].rate_inputs;
      if ("sample" in x) {
        Object.assign(x.sample, game.rows[0].sample, { team_games: 13 });
        x.value = x.answer_value = game.rows[0].answer_value ?? null;
        x.game_ids = Array.from({ length: 13 }, (_, i) => String(i + 1));
      }
    }
  }
  return [game, study] as const;
}

it.each(["wins", "losses", "rate", "record"] as const)(
  "retains every proven co-leader when another entrant can tie on %s",
  (kind) => {
    for (const r of openLeaders(kind)) {
      const a = answerFor(r);
      expect(a.ranking?.entries.map((e) => e.x.name)).toEqual([
        "Pat Moss",
        "Bonnie Foil",
      ]);
      expect(a.ranking?.chart).toBeUndefined();
      for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
        const v = render(<RankedAnswer answer={a} style={style} />).container;
        for (const card of [v, copyCard(v)]) {
          expect(card).toHaveTextContent(/First place secured/i);
          expect(card).toHaveTextContent(
            /another .*could tie|more .*could tie|others could tie/i,
          );
          expect(card).not.toHaveTextContent(
            /First place unconfirmed|ranks or ties may change/i,
          );
          expect(card).toHaveTextContent(
            kind === "wins" || kind === "losses"
              ? new RegExp("11 " + kind, "i")
              : /84\.6%/,
          );
          if (kind === "record") expect(card).toHaveTextContent("11–2");
        }
      }
      expect(
        evidence(r, undefined, undefined, undefined, a).wording,
      ).not.toMatch(/first place unconfirmed/i);
    }
  },
);
it("does not explain absent or conflicting positions as unresolved tie counts", () => {
  for (const problem of [
    "mismatch",
    "no tie proof",
    "bad fraction",
    "unsupported count",
  ]) {
    for (const r of openLeaders("record")) {
      const x = r.rows[0];
      if (problem === "mismatch") x.rank = 2;
      if (problem === "no tie proof") x.evidence!.ties_complete = true;
      if (problem === "bad fraction") x.values!.losses = 8;
      if (problem === "unsupported count") x.evidence!.verified_tied = 3;
      expect(answerFor(r).ranking?.tag ?? "", problem).not.toMatch(
        /secured|confirmed/i,
      );
    }
  }
});

it("retains certified tied outcomes when an appearance may change only the games played", () => {
  for (const r of openLeaders("losses")) {
    const shape = {
      rank_complete: true,
      membership_complete: true,
      additional_possible_groups: 0,
    };
    Object.assign(r, shape);
    if ("view" in r) Object.assign(r.stages[0], shape);
    else Object.assign(r, { complete: true, display_complete: true });
    for (const x of r.rows) {
      x.rank = 1;
      x.tied = 2;
      x.evidence!.ties_complete = true;
    }
    const x = r.rows[1];
    if ("keys" in x) {
      x.values.games = null;
      Object.assign(x.evidence, {
        uncertain_measures: ["games"],
        value_ranges: { games: [13, 14] },
      });
    } else x.evidence!.sample_complete = false;
    const a = answerFor(r);
    expect(a.ranking?.entries).toHaveLength(2);
    expect(a.ranking?.tag).toMatch(/2 tied for first.*Confirmed/);
    expect(a.ranking?.entries[1].basis).toMatch(
      /13 verified games|13–14 possible games/,
    );
    expect(a.ranking?.warning).toMatch(/game counts|appearances/i);
    expect(a.ranking?.warning).not.toMatch(
      /some values may change|ranks or ties/i,
    );
    expect(a.ranking?.chart).toBeUndefined();
  }
});
