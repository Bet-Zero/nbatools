import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { answer } from "./singleFixture";
import { ranking } from "./rankSamples";
import {
  requestedColumns,
  tableColumns,
} from "../components/explore/boardColumns";
import { copyCard } from "../components/explore/snapshot";
import PeriodHeadline from "../components/explore/PeriodHeadline";
import { GameHeadline } from "../components/results/patterns/GameAnswer";
import { outcomeRange } from "../lib/studyDisplay";
import type { GameResult } from "../api/search";

function views(r: GameResult) {
  const { container } = render(<GameHeadline result={r} style="Classic" />);
  return [container, copyCard(container)];
}
it.each([
  [4.2, "+4.2"],
  [-1.7, "−1.7"],
])("shows a %s plus/minus the same way on every surface", (average, text) => {
  const plain = new RegExp(
    "(^|[^+−\\d.])[-]?" + String(Math.abs(average)).replace(".", "\\."),
  );
  const r = answer("average"),
    x = r.rows[0];
  r.request.metric = "plus_minus";
  r.request.period = "Q4";
  r.unit = "±/G";
  x.value = x.answer_value = average;
  const total = average * 6;
  x.sample = { ...x.sample, average, total, totals: { plus_minus: total } };
  const period = render(<PeriodHeadline result={r} style="Classic" />);
  for (const el of [...views(r), period.container]) {
    expect(el).toHaveTextContent(text);
    expect(el.textContent).not.toMatch(plain);
  }
  // It can also appear only as an extra column of another ranking.
  const [s] = ranking();
  s.rows.forEach((row) => (row.line = { plus_minus: average }));
  const extra = tableColumns(s, requestedColumns(s), "Advanced", []).find(
    (c) => c.metric === "plus_minus",
  )!;
  expect(extra.show(s.rows[0])).toBe(text);
});
it("signs one player's best plus/minus in the figure and the sentence", () => {
  const [r] = ranking("game");
  Object.assign(r.request, {
    metric: "plus_minus",
    limit: 1,
    include_ties: true,
    player_ids: [203],
  });
  r.unit = "±";
  r.rows = [r.rows[0]];
  r.group_count = 1;
  r.has_more = false;
  for (const el of views(r)) {
    expect(el).toHaveTextContent(/\+48 ?±/);
    expect(el).toHaveTextContent(/had a \+48 plus\/minus/);
  }
});
it.each([6, 1206])("calls %s verified wins confirmed", (n) => {
  const r = structuredClone(answer("average"));
  r.complete = false;
  r.excluded = 2;
  r.request.steps = [{ wl: "W" }];
  r.note_info = [
    ...(r.note_info ?? r.notes.map(() => null)),
    { code: "excluded_conditions", count: 2 },
  ];
  r.notes.push("Excluded 2 rows with unresolved appearances or conditions.");
  const [x] = r.rows;
  delete x.line;
  x.value = x.answer_value = 23;
  x.sample = {
    ...x.sample,
    performances: n,
    games: n,
    wins: n,
    total: 23 * n,
    average: 23,
    totals: { pts: 23 * n },
  };
  r.matched = r.qualified = x.sample;
  x.game_ids = Array.from({ length: Math.min(100, n) }, (_, i) => "g" + i);
  for (const el of views(r))
    expect(el).toHaveTextContent(n.toLocaleString("en-US") + " confirmed wins");
});

it("gives each end of an uncertain plus/minus its own sign", () => {
  expect(outcomeRange([-2.83, 7.8], "avg_plus_minus", false)).toBe(
    "−2.8 to +7.8",
  );
  expect(outcomeRange([12.61, 12.94], "primary", false, "net_rating")).toMatch(
    /^\+12\.6\d* to \+12\.9\d*$/,
  );
  expect(outcomeRange([2.8, 7.8], "avg_pts", false)).toBe("2.8–7.8");
});
