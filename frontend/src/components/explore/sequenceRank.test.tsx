import AnswerChart from "./AnswerChart";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { pair } from "../../test/answerSamples";
import { answerFor } from "./answer";
import { GameHeadline } from "../results/patterns/GameAnswer";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
function runs(open = false) {
  const { game: r } = pair(true);
  delete r.request.player_ids;
  r.request.rank = "desc";
  r.request.sequence = open ? "current" : "longest";
  r.complete = !open;
  r.membership_complete = !open;
  r.page_size = 2;
  r.group_count = 3;
  r.has_more = true;
  for (const [i, x] of r.rows.entries()) {
    x.group!.run = x.game_ids[0];
    x.rank = i + 1;
    x.tied = 1;
    delete x.evidence;
  }
  return r;
}
it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "states the streak, condition, rank status and dates despite a page boundary in %s",
  (style) => {
    for (const open of [true, false]) {
      const r = runs(open);
      const a = answerFor(r);
      const el = render(<GameHeadline result={r} style={style} />).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent(/North Park.*8 games/i);
        expect(card).toHaveTextContent(/30\+ PTS|at least 30 points/);
        expect(card).toHaveTextContent(/Dec 4, 2025 – Jan 19, 2026/);
        expect(card).not.toHaveTextContent(
          /games by player|active streak|2025-12-04/i,
        );
        if (open) {
          expect(card).toHaveTextContent(/provisional/i);
          if (style === "Classic")
            expect(card).toHaveTextContent(/in verified games, North Park/i);
          expect(card).not.toHaveTextContent(
            /longest streak|leads|first place|winner/i,
          );
        } else if (style === "Classic") {
          expect(card).toHaveTextContent(
            /scored .*30 points in 8 straight games/i,
          );
        }
      }
      const e = evidence(r, undefined, undefined, undefined, a);
      expect(e.wording).toMatch(/streak.*30\+ PTS/i);
      expect(e.grid.rows[0].join(" ").match(/Dec 4, 2025/g)).toHaveLength(1);
      if (open) expect(e.wording).toMatch(/provisional/i);
    }
  },
);
it("names an explicitly selected field on the streak graphic", () => {
  const r = runs();
  r.request.player_ids = [9, 2];
  r.group_count = 2;
  r.has_more = false;
  const a = answerFor(r);
  const view = render(<AnswerChart answer={a} />).container;
  expect(view).toHaveTextContent(/Among North Park and East Lake/);
});

it("preserves ties and never confuses a selected page or corrupt run with an opening order", () => {
  const r = runs();
  const [x, y] = r.rows;
  x.tied = y.tied = 2;
  y.rank = 1;
  y.value = y.answer_value = x.answer_value!;
  y.game_ids = [...x.game_ids];
  y.sample = { ...x.sample };
  y.group!.run = y.game_ids[0];
  expect(answerFor(r).ranking?.tied).toBe(2);
  r.offset = 2;
  expect(answerFor(r).ranking).toBeUndefined();
  r.offset = 0;
  x.group!.run = "elsewhere";
  expect(answerFor(r).ranking).toBeUndefined();
  x.group!.run = x.game_ids[0];
  x.tied = 1;
  expect(answerFor(r).ranking).toBeUndefined();
});
it("uses the actual tie size at a page boundary and validates every rank before naming the subject", () => {
  const r = runs();
  const [x, y] = r.rows;
  y.sample = { ...x.sample };
  y.game_ids = [...x.game_ids];
  y.group!.run = y.game_ids[0];
  y.rank = 1;
  x.tied = y.tied = 3;
  y.value = y.answer_value = x.answer_value!;
  const rank = answerFor(r).ranking!;
  expect(rank.tied).toBe(3);
  expect(rank.entries).toHaveLength(2);
  expect(rank.chart).toBeUndefined();
  expect(render(<GameHeadline result={r} />).container).toHaveTextContent(
    /3 tied.*2 shown/,
  );
  x.tied = y.tied = 0;
  expect(answerFor(r).ranking).toBeUndefined();
});
it("keeps multiple qualifying runs distinct from their number of games", () => {
  const r = runs();
  r.request.sequence = "run_count";
  r.request.minimum = 3;
  r.unit = "runs";
  for (const [i, x] of r.rows.entries()) {
    delete x.group!.run;
    x.value = x.answer_value = x.group!.runs = 2 - i;
  }
  const el = render(<GameHeadline result={r} />).container;
  expect(el).toHaveTextContent(/Most streaks.*2 streaks.*8 games/i);
  expect(el).toHaveTextContent(
    /at least 3 straight games|minimum 3 games per streak/i,
  );
});

it("distinguishes totals and date spans across tied streak counts from one continuous run", () => {
  const r = runs();
  r.request.sequence = "run_count";
  r.request.minimum = 3;
  r.unit = "runs";
  const [x, y] = r.rows;
  y.sample = { ...x.sample };
  y.game_ids = [...x.game_ids];
  r.group_count = 5;
  r.request.limit = 4;
  for (const row of r.rows) {
    delete row.group!.run;
    row.value = row.answer_value = row.group!.runs = 2;
    row.tied = 2;
    row.rank = 1;
  }
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const el = render(<GameHeadline result={r} style={style} />).container;
    for (const node of [el, copyCard(el)]) {
      expect(node).toHaveTextContent(/8 games in all/i);
      expect(node).toHaveTextContent(/2 tied/i);
      expect(node).toHaveTextContent(/Top 4.*2 shown on card/i);
      if (style === "Classic")
        expect(node).toHaveTextContent(/dates span separate streaks/i);
    }
  }
});
it.each(["W", "L"] as const)(
  "identifies the outcome that interrupts a multi-condition %s streak",
  (wl) => {
    const r = runs();
    r.request.steps = [{ wl }, { stat: "ast", min_value: 9 }];
    const rule =
      wl === "W" ? "A loss breaks the streak" : "A win breaks the streak";
    for (const style of ["Minimal", "Classic", "Context", "Comparison"]) {
      const card = render(<GameHeadline result={r} style={style} />).container;
      for (const el of [card, copyCard(card)]) {
        expect(el).toHaveTextContent(/9\+ AST|9 assists/);
        expect(el).toHaveTextContent(rule);
      }
    }
    expect(evidence(r).wording).toContain(rule);
    r.request.steps = [{ wl }];
    expect(evidence(r).wording).not.toContain(rule);
  },
);

it("states which ties the requested limit cuts off, independently of ties for first", () => {
  const r = runs();
  r.request.sequence = "runs";
  r.request.limit = 2;
  r.has_more = false;
  const [x, y] = r.rows;
  x.tied = y.tied = 2;
  y.rank = 1;
  y.value = y.answer_value = x.answer_value!;
  y.game_ids = [...x.game_ids];
  y.sample = { ...x.sample };
  y.group!.run = y.game_ids[0];
  const a = answerFor(r);
  expect(a.ranking?.tag).toContain("2 tied");
  expect(a.ranking?.context).toContain("Top 2");
  expect(a.ranking?.context).toMatch(/Top 2 streaks/);
  expect(a.ranking?.context).not.toMatch(/Top 2 players/);
  expect(a.ranking?.context).not.toMatch(/may be omitted/i);
  x.tied = y.tied = 3;
  expect(answerFor(r).ranking?.context).toMatch(
    /2 of 3 tied for 1st included in table/i,
  );
});
