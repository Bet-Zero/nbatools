import { render } from "@testing-library/react";
import { it, expect } from "vitest";
import { pair } from "../../test/answerSamples";
import { answerFor } from "./answer";
import AnswerHeadline from "./AnswerHeadline";
import { copyCard } from "./snapshot";
import { evidence as graphic } from "./evidence";
function grouped() {
  const { study: r, game: g } = pair();
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  r.group_count = g.group_count = 4;
  g.request.group_by = ["player", "venue"];
  s.by = ["player", "venue"];
  r.stages[0].keys = s.by;
  const labels = ["away", "home"];
  g.rows = labels.flatMap((venue) =>
    g.rows.map((row) => ({ ...row, group: { ...row.group, venue } })),
  );
  r.rows = labels.flatMap((venue) =>
    r.rows.map((row) => ({
      ...row,
      labels: { ...row.labels, venue },
      keys: { ...row.keys, venue },
    })),
  );
  return { r, g, s };
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps each named player's crossed categories attached to the value, without manufacturing a pair · %s",
  (style) => {
    const { g, r } = grouped();
    for (const data of [g, r]) {
      const a = answerFor(data);
      expect(a.layout).toBe("listing");
      expect(a.gaps.size).toBe(0);
      const view = render(
        <AnswerHeadline answer={a} style={style} />,
      ).container;
      for (const card of [view, copyCard(view)]) {
        expect(card).toHaveTextContent(/Q4/);
        expect(card).toHaveTextContent(
          /North Park.*Home.*7\.(?:25|3).*Road.*7\.(?:25|3).*East Lake.*Home.*6\.(?:25|3).*Road.*6\.(?:25|3)/,
        );
        expect(card).not.toHaveTextContent(
          /4 groups|away|led|difference|more than/i,
        );
      }
      const file = graphic(data, undefined, undefined, undefined, a).grid;
      expect(file.rows.map((row) => row[0]).sort()).toEqual([
        "East Lake · Home",
        "East Lake · Road",
        "North Park · Home",
        "North Park · Road",
      ]);
      expect(a.listing?.chart).toHaveLength(4);
    }
  },
);
it("keeps quarter denominators and the original drills without summing the same game twice", () => {
  const { r, s } = grouped();
  s.period = "quarters";
  s.by = ["player", "period"];
  r.stages[0].keys = s.by;
  for (const x of r.rows) {
    const q = x.keys.venue === "home" ? "Q1" : "Q2";
    delete x.keys.venue;
    delete x.labels.venue;
    x.keys.period = x.labels.period = q;
  }
  const a = answerFor(r);
  const el = render(<AnswerHeadline answer={a} style="Classic" />).container;
  expect(el).toHaveTextContent(
    /North Park.*Q1.*8.*Q2.*8.*East Lake.*Q1.*4.*Q2.*4/,
  );
  expect(el).not.toHaveTextContent(/16 games|24 games|quarters results/);
  expect(a.listing?.splits?.names.get(0)).toBe("East Lake · Q2");
  expect(a.listing?.drills?.length).toBe(4);
});
it("does not pair repeated labels, unrelated subjects or invalid group keys", () => {
  for (const variant of ["subject", "group", "duplicate"]) {
    const { g } = grouped();
    const x = g.rows[0];
    if (variant === "subject") x.group!.player = x.player_id = 400;
    else x.group!.venue = variant === "group" ? "inside" : "home";
    expect(answerFor(g).listing).toBeUndefined();
  }
});

it("attaches the teammate to every crossed record even when a side did not occur", () => {
  const { g } = grouped();
  g.request.split_by_player = 71;
  g.request.metric = "win_pct";
  g.request.calculation = "record";
  delete g.request.period;
  g.unit = "W–L";
  g.identities = { players: [{ id: 71, name: "Pat South" }], teams: [] };
  for (const [i, x] of g.rows.entries()) {
    x.sample = { ...x.sample };
    const n = x.sample.games!;
    x.group!.presence = i === 1 ? "with" : "without";
    x.game_ids = x.game_ids.map((id) => String(i) + id);
    x.value = x.answer_value = i / n;
    Object.assign(x.sample, {
      wins: i,
      losses: n - i,
      numerator: i,
      denominator: n,
      average: i / n,
      total: null,
    });
  }
  const a = answerFor(g);
  expect(a.grouped?.clusters).toHaveLength(2);
  const el = render(<AnswerHeadline answer={a} style="Classic" />).container;
  for (const panel of [el, copyCard(el)]) {
    expect(panel).toHaveTextContent(
      /North Park.*Without.*2–6.*Road.*Without.*0–8/,
    );
    expect(panel).toHaveTextContent(/East Lake.*Without.*3–1.*With.*1–3/);
    expect(panel).toHaveTextContent(/Pat South/);
  }
  expect(a.listing?.standalone).toMatch(/Pat South/);
  expect(a.listing?.splits?.names.get(1)).toMatch(
    /East Lake.*Road.*With Pat South/,
  );
});
