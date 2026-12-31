import { render } from "@testing-library/react";
import { it, expect } from "vitest";
import type { GameResult, GameRequest } from "../../api/search";
import { newRequest } from "../../lib/search";
import { withMeasures, competition, inline, splitExport } from "./split";
import { observedSplit, planSplit, scopedSplit } from "./presentation";
import SplitHeadline from "./SplitHeadline";
import { copyCard } from "./snapshot";

const q: GameRequest = {
  ...newRequest(),
  season: "2025-26",
  rank: null,
  player_ids: [1],
  steps: [{ player_id: 2, state: "without" }, { wl: "W" }],
};
const both: GameRequest = { ...q, split_by_player: 2, steps: [{ wl: "W" }] };
const directed: GameRequest = {
  ...both,
  split_difference: "with_minus_without",
};

function fixture(
  request = q,
  values = [18, 15],
  delta: number | null = values[0] - values[1],
) {
  const rows = values.map((value, i) => ({
    value,
    player_id: 1,
    player_name: "Lee Chase",
    line: { pts: value },
    game_ids: [],
    group: request.split_by_player
      ? { player: 1, presence: i ? "without" : "with" }
      : { player: 1 },
    values: {
      avg_pts: value,
      avg_reb: i ? 3.4 : 6,
      avg_ast: i ? 5 : 4,
      total_ast: i ? 25 : 4,
    },
    sample: { performances: i ? 5 : 1, numerator: 3, denominator: 7 },
  }));
  const base = {
    request,
    notes: [],
    generation: "fixture",
    complete: true,
    offset: 0,
    drill: null,
    has_more: false,
    identities: { players: [{ id: 2, name: "Jay Blue" }], teams: [] },
  };
  return {
    ...base,
    rows: request.split_by_player ? rows : rows.slice(0, 1),
    group_count: request.split_by_player ? rows.length : 1,
    counterpart: request.split_by_player
      ? undefined
      : {
          ...base,
          request: {
            ...request,
            steps: [{ player_id: 2, state: "with" }, { wl: "W" }],
          },
          rows: rows.slice(1),
        },
    differences:
      delta == null ? {} : { primary: delta, avg_pts: delta, total_ast: -21 },
  } as unknown as GameResult;
}
function show(card: string, r = fixture()) {
  const { container } = render(
    <article>
      <SplitHeadline plan={planSplit(r)} card={card} />
      <footer>
        {competition(r.request)}
        <button>private</button>
      </footer>
    </article>,
  );
  return container.querySelector("article")!;
}
const cards = ["Classic", "Context", "Comparison", "Minimal"];
it.each([q, both])(
  "keeps the valid sample when the requested teammate has no appearance or name in these records",
  (request) => {
    const r = fixture(request);
    if (request.split_by_player) {
      r.rows = r.rows.slice(1);
      r.group_count = 1;
    } else {
      r.counterpart!.rows = [];
      r.counterpart!.group_count = 0;
    }
    r.identities!.players = [];
    r.notes = [
      "Player #2 has no appearance on that side in this scope.",
      "Unrelated caveat.",
    ];
    if (!request.split_by_player)
      r.notes.push("Without includes all eligible games on that side.");
    const plan = planSplit(r);
    expect(plan.notes.join(" ")).toMatch(
      /No appearances.*all qualifying.*name unavailable.*NBA ID 2/i,
    );
    expect(plan.notes).toContain("Unrelated caveat.");
    expect(plan.standalone).toContain("Player #2");
    expect(plan.primary[0].row).toBe(r.rows[0]);
    expect(plan.gap).toBeUndefined();
    for (const style of cards) {
      const ui = show(style, r);
      for (const card of [ui, copyCard(ui)]) {
        expect(card).not.toHaveTextContent(/#2|undefined|NaN/);
        expect(card).toHaveTextContent(/without/i);
        if (style === "Classic")
          expect(card).toHaveTextContent(/Lee Chase averaged/);
      }
    }
    expect(planSplit({ ...r, has_more: true }).unlisted).toBe(false);
    expect(planSplit({ ...r, membership_complete: false }).unlisted).toBe(
      false,
    );
    if (r.counterpart) {
      for (const change of [
        { group_count: 1 },
        { generation: "older" },
        { membership_complete: false },
      ]) {
        expect(
          planSplit({ ...r, counterpart: { ...r.counterpart, ...change } })
            .unlisted,
        ).toBe(false);
      }
    }
    // An empty companion row alone doesn't prove non-participation.
    r.notes = ["Unrelated caveat."];
    expect(planSplit(r).notes).toEqual(["Unrelated caveat."]);
    r.notes = ["Player #2 has no appearance on that side in this scope."];
    r.complete = false;
    expect(planSplit(r).notes.join(" ")).not.toContain("all qualifying");
  },
);
it("keeps supporting shots with a short requested line without borrowing from the complementary sample", () => {
  const r = fixture(
    withMeasures(q, ["avg_pts", "avg_ast", "avg_reb", "fg_pct", "fg3_pct"]),
  );
  Object.assign(r.rows[0].values!, { fg_pct: 6 / 11, fg3_pct: 2 / 3 });
  r.rows[0].rate_inputs = { fg_pct: [6, 11], fg3_pct: [2, 3] };
  r.counterpart!.rows[0].rate_inputs = { fg_pct: [16, 26], fg3_pct: [4, 12] };
  for (const style of cards) {
    const view = show(style, r);
    for (const card of [view, copyCard(view)]) {
      expect(card).not.toHaveTextContent(/16\/26|4\/12/);
      if (style !== "Minimal")
        expect(card).toHaveTextContent(
          /54.5% from the field \(6\/11\).*66.7% from three \(2\/3\)/,
        );
      else expect(card.querySelector(".supportingStats")).toBeNull();
    }
  }
});
it("shows verified denominators for featured shooting measures when the split has one requested side", () => {
  const r = fixture(withMeasures(q, ["fg3_pct", "ft_pct"]));
  r.rows[0].values = { fg3_pct: 1 / 4, ft_pct: 6 / 7 };
  r.rows[0].rate_inputs = { fg3_pct: [1, 4], ft_pct: [6, 7] };
  for (const style of ["Classic", "Context", "Comparison"]) {
    const view = show(style, r);
    for (const card of [view, copyCard(view)])
      expect(card.querySelector(".heroValue")).toHaveTextContent(
        /25.0% 3P% 1\/4.*85.7% FT% 6\/7/,
      );
  }
  r.rows[0].rate_inputs.ft_pct = [3, 5];
  const view = show("Classic", r);
  expect(view).not.toHaveTextContent("3/5");
  expect(view).toHaveTextContent("1/4");
});
it("uses the selected sample for shooting volume and the verified rate", () => {
  const r = fixture(withMeasures(q, ["avg_fgm", "avg_fga", "fg_pct"]));
  const row = r.rows[0];
  row.sample.performances = 3;
  row.values = { avg_fgm: 17 / 3, avg_fga: 32 / 3, fg_pct: 17 / 32 };
  row.rate_inputs = { fg_pct: [17, 32] };
  for (const card of [show("Classic", r), copyCard(show("Classic", r))]) {
    expect(card).toHaveTextContent("Total made · 17 of 32");
    expect(card).toHaveTextContent(
      /averaged 5.7 field goals on 10.7 attempts \(53.1%\) in 3 wins without Jay Blue/,
    );
    expect(card).not.toHaveTextContent("3 of 7");
  }
});
it.each(cards)(
  "keeps one requested side in %s and both drills in the table",
  (card) => {
    const result = fixture();
    const plan = planSplit(result);
    for (const view of [show(card, result), copyCard(show(card, result))]) {
      expect(view).toHaveTextContent("18.0 PPG");
      expect(view).toHaveTextContent("1 win");
      expect(view).toHaveTextContent("2025–26 regular season");
      expect(view).not.toHaveTextContent(/15\.0|difference/i);
      if (card === "Classic")
        expect(view).toHaveTextContent(
          "Lee Chase averaged 18.0 points in 1 win without Jay Blue during the 2025–26 regular season.",
        );
      else expect(view.querySelector("p")).toBeNull();
    }
    expect(plan.primary[0].result).toBe(result);
    expect(plan.context[0].result).toBe(result.counterpart);
    expect(plan.label(plan.context[0])).toBe("With Blue (context)");
    expect(copyCard(show(card))).not.toHaveTextContent("private");
    delete result.counterpart;
    expect(inline(result)).toBe(true);
    expect(planSplit(result).context).toHaveLength(0);
  },
);
it.each(cards)(
  "labels both equal samples in %s without a second gap band",
  (card) => {
    const result = fixture(both, [18, 17.4]);
    for (const view of [show(card, result), copyCard(show(card, result))]) {
      expect(view.textContent).toMatch(
        /With (Jay )?Blue · 1 win.*18\.0.*Without (Jay )?Blue · 5 wins.*17\.4/,
      );
      expect(view.querySelector(".differenceBand")).toBeNull();
      if (card !== "Minimal")
        expect(view).toHaveTextContent(
          "Chase averaged 0.6 more points per game with Jay Blue.",
        );
    }
  },
);
it.each(cards)("retains the requested sign and support in %s", (card) => {
  const source = fixture(directed, [15, 18]);
  const cardCopy = copyCard(show(card, source));
  expect(cardCopy.querySelector(".hero")).toHaveTextContent("−3.0 PPG");
  expect(cardCopy.querySelector(".direction")).toHaveTextContent(
    /wins .*With (Jay )?Blue vs\. without him/i,
  );
  expect(cardCopy).toHaveTextContent(
    card === "Classic"
      ? "Chase averaged 3.0 fewer points per game with Jay Blue."
      : "Fewer points per game with Blue",
  );
  expect(cardCopy).toHaveTextContent(/15\.0.*18\.0/);
  source.request = { ...directed, split_difference: "without_minus_with" };
  expect(show(card, source).querySelector(".direction")).toHaveTextContent(
    /Without (Jay )?Blue vs\. with him/i,
  );
  expect(show(card, source).querySelector(".hero")).toHaveTextContent(
    "+3.0 PPG",
  );
  source.rows.reverse();
  source.differences = { primary: 3 };
  expect(show(card, source).querySelector(".hero")).toHaveTextContent(
    "+3.0 PPG",
  );
  const plan = planSplit({ ...source, request: directed });
  expect(plan.primary.map((s) => s.drill)).toEqual([1, 0]);
  const file = splitExport(source, plan.rows);
  expect(file.differences?.primary).toBe(-3);
  expect(file.rows[0].drill_index).toBe(1);
});
it("exports common scales across zero and scales each measure independently", () => {
  const card = copyCard(
    show("Comparison", fixture({ ...both, metric: "plus_minus" }, [-3, 9])),
  );
  const bars = card.querySelectorAll<HTMLElement>(".barTrack span");
  expect(
    [...bars].map((bar) => [bar.style.marginLeft, bar.style.width]),
  ).toEqual([
    ["0%", "25%"],
    ["25%", "75%"],
  ]);
  expect(card.querySelectorAll(".barTrack i")).toHaveLength(2);
  const two = show(
    "Comparison",
    fixture(withMeasures(both, ["avg_pts", "total_ast"]), [18, 9]),
  );
  expect(
    [...two.querySelectorAll<HTMLElement>(".barTrack span")].map(
      (bar) => bar.style.width,
    ),
  ).toEqual(["100%", "50%", "16%", "100%"]);
  expect(two.querySelector(".compareExplanation")).toBeNull();
});
it("distinguishes ties, sub-display differences, percentage points and unknowns", () => {
  const tie = show("Classic", fixture(directed, [0, 0]));
  expect(tie.querySelector(".heroValue")).toHaveTextContent(/^Tie$/);
  expect(tie).toHaveTextContent(
    "Chase had the same points per game in both samples.",
  );
  expect(show("Comparison", fixture(both, [0, 0]))).toHaveTextContent(
    "same points per game",
  );
  expect(show("Comparison", fixture(both, [18.01, 18]))).toHaveTextContent(
    "0.01 more points per game with Jay Blue",
  );
  expect(
    show("Context", fixture(directed, [18, 18], -0.003)),
  ).toHaveTextContent("−<0.01 PPG");
  const rate = fixture(
    { ...directed, metric: "fg_pct", calculation: "rate" },
    [0.41, 0.45],
  );
  expect(show("Context", rate)).toHaveTextContent("−4.00 percentage points");
  rate.rows[0].sample.denominator = 0;
  expect(show("Classic", rate)).toHaveTextContent("Difference unavailable");
  expect(
    show("Comparison", fixture(both, [4, 3], null)).querySelector(
      ".compareExplanation",
    ),
  ).toBeNull();
});
it("requires the exact key, original operands, complete samples and known identity", () => {
  const line = fixture(withMeasures(directed, ["avg_pts"]));
  line.differences = { primary: 90, avg_pts: 0.58 };
  expect(planSplit(line).gap?.signed).toBe("+0.6");
  delete line.differences.avg_pts;
  expect(planSplit(line).gap).toBeUndefined();
  const r = fixture(directed);
  expect(planSplit(fixture(directed, [1])).gap).toBeUndefined();
  for (const patch of [
    { complete: false },
    { membership_complete: false },
    { has_more: true },
    { offset: 1 },
    { generation: "" },
    { group_count: 3 },
    { drill: 0 },
    { rows: [r.rows[0], r.rows[0]] },
  ])
    expect(planSplit({ ...r, ...patch }).gap).toBeUndefined();
  for (const patch of [
    { player_id: 3 },
    { group: { presence: "other" } },
    { sample: { performances: 0 } },
    { evidence: { sample_complete: false } },
  ])
    expect(
      planSplit({
        ...r,
        rows: [r.rows[0], { ...r.rows[1], ...patch }],
      } as GameResult).gap,
    ).toBeUndefined();
});
it("describes the requested line on the card and in copy without claiming absent stats", () => {
  for (const key of ["avg_reb", "total_ast", "avg_stl"] as const) {
    const card = show(
      "Classic",
      fixture(withMeasures(q, ["avg_pts", key, "avg_ast"])),
    );
    for (const view of [card, copyCard(card)]) {
      expect(view.querySelectorAll(".measureList strong")).toHaveLength(3);
      expect(view.querySelector("p")).toHaveTextContent(
        "1 win without Jay Blue during the 2025–26 regular season.",
      );
      if (key === "avg_reb")
        expect(view.querySelector("p")).toHaveTextContent(
          "Lee Chase had 18 points, 6 rebounds, and 4 assists in 1 win",
        );
      else
        expect(view.querySelector("p")).not.toHaveTextContent(
          /Undefined|18\.0|averaged/,
        );
      expect(view).toHaveTextContent(
        key === "avg_stl"
          ? "Undefined"
          : key === "total_ast"
            ? "4 Total AST"
            : "6.0 RPG",
      );
      if (key === "avg_reb")
        expect(view.querySelector(".measureList")).toHaveAttribute(
          "data-compact",
        );
    }
  }
});

it("states both averages for the requested sample without importing the complementary row", () => {
  const result = fixture(withMeasures(q, ["avg_pts", "avg_ast"]));
  result.rows[0].sample.performances = 9;
  const card = show("Classic", result);
  for (const el of [card, copyCard(card)]) {
    expect(el.querySelector("p")).toHaveTextContent(
      "Lee Chase averaged 18.0 points and 4.0 assists in 9 wins without Jay Blue during the 2025–26 regular season.",
    );
    expect(el).not.toHaveTextContent(/15.0|5.0 APG/);
  }
});

it("keeps the dense line and its original order in the table, and never adds scoring to a compact record", () => {
  const q9 = withMeasures(both, [
    "avg_pts",
    "avg_reb",
    "avg_ast",
    "avg_tov",
    "avg_minutes",
    "avg_blk",
    "fg_pct",
    "fg3_pct",
    "ft_pct",
  ]);
  const dense = fixture(q9);
  expect(planSplit(dense).columns.map((c) => c.key)).toEqual(
    q9.analysis?.measures,
  );
  for (const card of cards) {
    const view = show(card, dense);
    expect(
      view.querySelectorAll(".measureList strong, .comparisonSample b"),
    ).toHaveLength(4);
    expect(view).not.toHaveTextContent("FT%");
  }
  const record = fixture({
    ...q,
    subject: "team",
    team_ids: [4],
    calculation: "record",
    player_ids: undefined,
  });
  expect(planSplit(record).columns.map((c) => c.title)).toEqual([
    "W–L",
    "Win %",
  ]);
  expect(
    planSplit(record, "Mine", ["pts"]).columns.map((c) => c.title),
  ).toEqual(["W–L", "PPG"]);
});

function outcome() {
  const r = fixture(both, [608 / 24, 1319 / 50], 608 / 24 - 1319 / 50);
  r.request = { ...q, steps: [], group_by: ["player", "outcome"] };
  for (const [i, x] of r.rows.entries()) {
    x.group = { player: 1, outcome: i ? "W" : "L" };
    x.sample.performances = i ? 50 : 24;
  }
  return r;
}
it.each(cards)(
  "orients an explicit outcome comparison by identity without inventing a directional request in %s",
  (style) => {
    const r = outcome();
    const plan = planSplit(r);
    expect(plan.gap?.signed).toBe("−1.0");
    expect(plan.purpose).toBe("compare");
    expect(plan.primary.map((x) => x.drill)).toEqual([0, 1]);
    expect(plan.request.split_difference).toBeUndefined();
    const card = show(style, r);
    for (const snapshot of [card, copyCard(card)]) {
      expect(snapshot).toHaveTextContent(/Losses.*25.3.*Wins.*26.4/);
      if (style !== "Minimal")
        expect(snapshot).toHaveTextContent("1.0 more points per game in wins");
      expect(snapshot).not.toHaveTextContent(
        /1\.1 more|without outcome|with outcome/,
      );
    }
    const reordered = splitExport(r, [...plan.rows].reverse());
    expect(planSplit(reordered).gap?.signed).toBe("+1.0");
    expect(reordered.rows.map((x) => x.drill_index)).toEqual([1, 0]);
    expect(show("Classic", reordered)).toHaveTextContent(
      "1.0 more points per game in wins",
    );
  },
);
it("uses the verified percentage point gap for comparable venues and declines an undefined rate", () => {
  const r = outcome();
  r.request = {
    ...r.request,
    metric: "fg3_pct",
    calculation: "rate",
    group_by: ["player", "venue"],
  };
  r.rows.forEach((x, i) => {
    x.value = i ? 0.35 : 0.38;
    x.group = { player: 1, venue: i ? "home" : "away" };
    x.sample.numerator = i ? 35 : 38;
    x.sample.denominator = 100;
  });
  r.differences = { primary: 0.03 };
  expect(show("Classic", r)).toHaveTextContent(
    "3.00 percentage points higher on the road",
  );
  r.rows[0].sample.denominator = 0;
  expect(planSplit(r).gap).toBeUndefined();
});
it("requires two different verified sides and a measured delta", () => {
  const r = outcome();
  r.rows[0].group = { player: 1, outcome: "W" };
  expect(planSplit(r).gap).toBeUndefined();
  r.rows[0].group = { player: 1, outcome: "L" };
  r.display_complete = false;
  expect(planSplit(r).gap).toBeUndefined();
  r.display_complete = true;
  delete r.differences;
  expect(planSplit(r).gap).toBeUndefined();
});
it("keeps a tie distinct from a signed difference for rebounds", () => {
  const tie = show("Classic", fixture({ ...directed, metric: "reb" }, [7, 7]));
  expect(tie).toHaveTextContent(
    "Chase had the same rebounds per game in both samples.",
  );
  expect(tie).not.toHaveTextContent("Tie RPG");
});

it("says what happened in a shooting split and preserves both raw shooting inputs", () => {
  const r = fixture({ ...q, calculation: "rate", metric: "fg_pct" }, [
    3 / 7,
    0.6,
  ]);
  for (const copy of [show("Classic", r), copyCard(show("Classic", r))]) {
    expect(copy).toHaveTextContent("3 of 7");
    expect(copy).toHaveTextContent(
      "Lee Chase shot 42.9% from the field in 1 win without Jay Blue",
    );
  }
});
it("speaks about both samples without fabricating a gap for a coordinated line", () => {
  const r = fixture(withMeasures(both, ["avg_pts", "avg_reb"]));
  r.notes = [
    "Regular season by default.",
    "Average interpreted as points per game.",
    "One condition needs review.",
  ];
  expect(planSplit(r).notes).toEqual(["One condition needs review."]);
  const card = show("Classic", r);
  expect(card.querySelector("p")).toHaveTextContent(
    "Chase played in 1 win with Jay Blue and 5 without him.",
  );
  expect(card.querySelector("p")).not.toHaveTextContent(/more|fewer|points/);
});
it("can show the two available samples with exclusions but never treat them as complete", () => {
  const r = fixture(both, [26, 24]);
  r.complete = false;
  r.excluded = 1;
  r.notes = ["Excluded 1 row with unresolved appearances or conditions."];
  for (const x of r.rows) delete x.line;
  expect(scopedSplit(r)).toBeUndefined();
  const plan = observedSplit(r)?.plan;
  expect(plan?.gap).toBeUndefined();
  const card = show("Classic", r);
  expect(card).toHaveTextContent("Verified games only");
  expect(card).toHaveTextContent(/26.0.*24.0/);
  expect(card).not.toHaveTextContent(/more points|fewer points/);
  for (const patch of [
    { request: directed },
    { excluded: 2 },
    { rows: [r.rows[0], r.rows[0]] },
    { offset: 1 },
    { membership_complete: false },
    { additional_possible_groups: 1 },
    { notes: ["Incomplete."] },
  ]) {
    expect(observedSplit({ ...r, ...patch })).toBeUndefined();
  }
});

it.each(cards)(
  "keeps two close rates distinct on the %s card, chart data, and graphic",
  (card) => {
    const values = [52 / 114, 48 / 105];
    const actual = [61 / 143, 32 / 75];
    for (const [i, pair] of [values, actual].entries()) {
      const result = fixture(
        { ...directed, metric: "fg_pct", calculation: "rate" },
        pair,
      );
      result.unit = "FG%";
      result.rows.forEach((row, j) => {
        const [numerator, denominator] = (
          i
            ? [
                [61, 143],
                [32, 75],
              ]
            : [
                [52, 114],
                [48, 105],
              ]
        )[j];
        Object.assign(row.sample, { numerator, denominator });
      });
      const { requested, columns } = planSplit(result);
      const expected = i === 0 ? ["45.6%", "45.7%"] : ["42.66%", "42.67%"];
      expect(result.rows.map(requested[0].get)).toEqual(pair);
      expect(result.rows.map(columns[0].show)).toEqual(expected);
      const ui = show(card, result);
      for (const el of [ui, copyCard(ui)]) {
        expect(el.querySelector(".hero")).toHaveTextContent("FG%");
        expect(el).toHaveTextContent("percentage points");
        for (const x of expected) expect(el).toHaveTextContent(x);
      }
    }
  },
);

it("uses tenths for an ordinary difference and explains a mismatch with the rounded operands", () => {
  const r = fixture({ ...both, metric: "ast" }, [263 / 35, 198 / 35], 65 / 35);
  r.rows.forEach((row) => {
    row.sample.performances = 35;
    row.line = { ast: Number(row.value) };
  });
  const shown = show("Classic", r);
  for (const answer of [shown, copyCard(shown)]) {
    expect(answer).toHaveTextContent("7.5 APG");
    expect(answer).toHaveTextContent("5.7 APG");
    expect(answer).toHaveTextContent("1.9 more assists per game");
    expect(answer).toHaveTextContent(/unrounded/i);
  }
});

it.each(cards)("preserves direction and useful gap precision in %s", (card) => {
  const negative = fixture(
    { ...directed, metric: "ast", split_difference: "without_minus_with" },
    [263 / 35, 198 / 35],
    65 / 35,
  );
  const plan = planSplit(negative);
  expect(plan.gap).toMatchObject({ signed: "−1.9", delta: -65 / 35 });
  const shown = show(card, negative);
  for (const el of [shown, copyCard(shown)]) {
    expect(el).toHaveTextContent(/−1.9 APG/);
    expect(el).toHaveTextContent(/unrounded averages/i);
  }
  const close = fixture({ ...directed, metric: "reb" }, [8.04, 8], 0.04);
  expect(planSplit(close).gap?.signed).toBe("+0.04");
  const exact = fixture({ ...both, metric: "reb" }, [7.5, 5.7], 1.8);
  expect(show("Classic", exact)).not.toHaveTextContent(/unrounded/);
});
