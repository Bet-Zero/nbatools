import { copyCard } from "./snapshot";
import { supportingMetric, supportingKeys } from "../../lib/gameOrder";
import { orderedGroups, groupNames } from "../../lib/groupDisplay";
import { render, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { answer, games, open } from "../../test/singleFixture";
import { answerFor } from "./answer";
import { evidence } from "./evidence";
import { GameHeadline } from "../results/patterns/GameAnswer";
import AnswerChart from "./AnswerChart";
import { sameSample, streakSample } from "./singleSample";

function runs(count = false) {
  const r = answer("count");
  r.request.steps = [{ stat: "ast", min_value: 6 }];
  r.request.sequence = count ? "run_count" : "runs";
  r.request.minimum = 1;
  const [row] = r.rows;
  if (count) {
    r.unit = "runs";
    row.answer_value = row.value = 3;
    row.group = { player: 42, runs: 3 };
  } else {
    r.group_count = 3;
    r.rows = [
      [0, 1],
      [1, 3],
      [3, 6],
    ].map(([i, j], drill_index) => ({
      ...row,
      drill_index,
      value: j - i,
      answer_value: j - i,
      game_ids: row.game_ids.slice(i, j),
      group: { player: 42, run: row.game_ids[i] },
      sample: {
        ...row.sample,
        games: j - i,
        performances: j - i,
        start_date: games[j - 1].game_date,
        end_date: games[i].game_date,
      },
    }));
  }
  return r;
}

it.each(["Classic", "Context", "Minimal", "Comparison"])(
  "distinguishes a minimum from an exact length on a %s list",
  (style) => {
    const r = runs();
    const { container } = render(<GameHeadline result={r} style={style} />);
    expect(container).not.toHaveTextContent("3 streaks of 1 game");
    expect(container).toHaveTextContent(
      /Sam Wing.*6\+ AST.*3 streaks.*6 games/i,
    );
    expect(container).toHaveTextContent(
      /longest.*3 games.*Nov 22.*Nov 24, 2025/i,
    );
    expect(container).toHaveTextContent("2025–26");
  },
);

it("explains a latest-run selection only when another maximal streak can fit", () => {
  const r = answer("count");
  r.request.steps = [{ stat: "fg3m", min_value: 4 }];
  r.request.sequence = "longest";
  r.request.minimum = 1;
  const [x] = r.rows;
  x.answer_value = 6;
  x.group = { player: 42, run: x.game_ids[0] };
  r.matched = { ...r.matched, performances: 12, games: 12 };
  const a = answerFor(r);
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const c = render(
      <GameHeadline result={r} answer={a} style={style} />,
    ).container;
    for (const el of [c, copyCard(c)]) {
      expect(el).toHaveTextContent(/Nov 22.*Nov 27, 2025/);
      expect(el).toHaveTextContent("4+ made threes");
      expect(el).toHaveTextContent(/If tied.*latest streak/);
      expect(el).not.toHaveTextContent(/2 streaks|unique|only streak/);
    }
  }
  expect(evidence(r, undefined, undefined, undefined, a).wording).toContain(
    "If tied",
  );
  r.matched = { ...r.matched, performances: 11, games: 11 };
  expect(answerFor(r).streak?.explanation).toBeUndefined();
  r.request.sequence = "current";
  r.matched = { ...r.matched, performances: 20, games: 20 };
  expect(answerFor(r).streak?.explanation).toBeUndefined();
});
it("distinguishes games in streaks from isolated matches, including in the chart and table export", () => {
  const r = runs();
  r.rows.shift();
  r.group_count = 2;
  r.qualified = { ...r.qualified, games: 5, performances: 5 };
  r.rows.forEach((x, i) => (x.drill_index = i));
  r.request.minimum = 2;
  const a = answerFor(r);
  const { container } = render(<GameHeadline result={r} answer={a} />);
  expect(container).toHaveTextContent(/Minimum 2 games per streak/i);
  expect(container).toHaveTextContent(/5 of (the )?6/);
  const file = evidence(r, undefined, undefined, undefined, a);
  expect(file.wording).toMatch(
    /Sam Wing.*6\+ AST.*Minimum 2 games per streak/i,
  );
  expect(file.grid.rows.map((row) => row[0])).toEqual([
    "Nov 25 – Nov 26, 2025",
    "Nov 22 – Nov 24, 2025",
  ]);
  const plot = render(<AnswerChart answer={a} />);
  expect(plot.container).toHaveTextContent(/Nov 25.*Nov 26.*Nov 22.*Nov 24/);
});

it("uses streaks as the unit of the count and keeps the games in those streaks accessible", async () => {
  const r = runs(true),
    a = answerFor(r);
  const { ui, logIds, sent } = open(r);
  await screen.findByText("Sam Wing", { selector: ".singleHero *" });
  expect(ui.container.querySelector(".answerCard")).toHaveTextContent(
    /3 streaks.*6 games/i,
  );
  await waitFor(() =>
    expect(logIds()).toEqual(games.slice(0, 5).map((x) => x.game_id)),
  );
  expect(sent).toHaveLength(2);
  expect(a.measures[0]).toMatchObject({ metric: "streaks", label: "Streaks" });
  const file = evidence(r, undefined, undefined, undefined, a);
  expect(file.grid.columns.map((c) => c.name)).toEqual([
    "Player",
    "GP",
    "Streaks",
  ]);
  expect(file.grid.rows[0].slice(1)).toEqual(["6", "3"]);
});

it("does not reuse a different count or trust duplicated appearances", () => {
  const r = runs(true);
  expect(streakSample(r)).toBeTruthy();
  expect(sameSample(r, { ...r, drill: 0 })).toBe(true);
  for (const row of [
    { ...r.rows[0], group: { player: 42, runs: 2 } },
    { ...r.rows[0], answer_value: 2 },
  ])
    expect(sameSample(r, { ...r, drill: 0, rows: [row] })).toBe(false);
  r.rows[0].game_ids = Array(6).fill("duplicate");
  expect(streakSample(r)).toBeUndefined();
});

it("identifies a tie and only draws a longest conclusion from a complete list", () => {
  const r = runs();
  r.rows[0].sample.performances = r.rows[0].sample.games = 3;
  r.rows[0].value = r.rows[0].answer_value = 3;
  r.rows[0].sample.end_date = "2025-11-30";
  r.rows[0].game_ids.unshift("a", "b");
  r.rows[0].group!.run = "a";
  r.qualified = r.matched = { ...r.qualified, performances: 8, games: 8 };
  const { container, rerender } = render(<GameHeadline result={r} />);
  expect(container).toHaveTextContent(/2 streaks tied.*3 games/i);
  for (const bad of [
    { ...r, has_more: true, group_count: 5 },
    { ...r, complete: false },
    { ...r, excluded: 1 },
    { ...r, rows: [r.rows[0], r.rows[0], r.rows[2]] },
  ]) {
    rerender(<GameHeadline result={bad} />);
    expect(container).not.toHaveTextContent(/longest|tied at 3 games/i);
  }
});

it("preserves the subject and minimum even when no run qualifies", () => {
  const r = runs();
  r.identities = { players: [{ id: 42, name: "Sam Wing" }], teams: [] };
  r.rows = [];
  r.group_count = 0;
  r.qualified = { ...r.qualified, performances: 0, games: 0 };
  r.request.minimum = 4;
  const { container } = render(<GameHeadline result={r} />);
  expect(container).toHaveTextContent(
    /Sam Wing.*No qualifying streaks.*6\+ AST.*Minimum 4 games per streak/i,
  );
});

it("sorts and locates a streak by date without changing the drill index", () => {
  const r = runs();
  const sorted = orderedGroups(r, {
    column: "name",
    label: "Streak dates",
    ascending: true,
  });
  expect(sorted.rows.map((x) => x.drill_index)).toEqual([2, 1, 0]);
  expect(groupNames(sorted)[0]).toContain("Nov 22");
});

it("preserves the selected run and its condition when inspecting the full evidence", () => {
  const r = runs(),
    row = r.rows[1];
  const page = { ...r, drill: 1, rows: [{ ...row, value: games.slice(1, 3) }] };
  const parsed = answerFor(page);
  expect(parsed.inspection?.standalone).toMatch(
    /Sam Wing.*Streak.*Nov 25.*Nov 26.*6\+ AST.*2 games/i,
  );
  for (const bad of [
    { ...row, answer_value: 6 },
    { ...row, group: { ...row.group, run: "other" } },
  ]) {
    expect(
      answerFor({ ...page, rows: [{ ...bad, value: games.slice(1, 3) }] })
        .inspection,
    ).toBeUndefined();
  }
});

it("features the streak condition on screen and in the full game evidence export, ahead of the default scoring field", () => {
  const r = runs(),
    row = r.rows[1];
  const page = { ...r, drill: 1, rows: [{ ...row, value: games.slice(1, 3) }] };
  const a = answerFor(page);
  const first = supportingMetric(page);
  expect(first).toBe("ast");
  expect(supportingKeys(page, games)[0]).toBe(first);
  expect(
    evidence(page, undefined, undefined, undefined, a).grid.columns.find(
      (c) => c.featured,
    )?.name,
  ).toBe("AST");
});

it("features the final result for a winning streak without adding an unrelated team turnover caveat", () => {
  const r = runs();
  r.request.steps = [{ wl: "W" }];
  const row = r.rows[2],
    log = games.slice(3);
  const page = {
    ...r,
    note_info: [{ code: "player_turnovers" }],
    notes: ["Team turnovers include only player credits across this sample."],
    drill: 2,
    rows: [{ ...row, value: log }],
  };
  const a = answerFor(page);
  expect(a.notices).toEqual([]);
  expect(
    evidence(page, undefined, undefined, undefined, a).grid.columns.find(
      (c) => c.featured,
    )?.name,
  ).toBe("Result");
});
