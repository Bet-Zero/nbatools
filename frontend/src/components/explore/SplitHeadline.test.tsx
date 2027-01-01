import AnswerChart from "./AnswerChart";
import { evidence } from "./evidence";
import { solo } from "../../test/answerSamples";
import { planStudy } from "./presentation";
import StudyHeadline from "./StudyHeadline";
import { splitTableColumns } from "./boardColumns";
import Inline from "./Inline";
import { fireEvent, render } from "@testing-library/react";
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
          group_count: rows.length - 1,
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

it.each(cards)(
  "anchors the last-N condition ahead of the comparison and signals a thin side in %s",
  (style) => {
    const r = fixture({ ...both, steps: [{ last: 6 }] });
    const original = show(style, r);
    for (const card of [original, copyCard(original)]) {
      expect(card).toHaveTextContent(/last 6.*Lee Chase/i);
      expect(card).toHaveTextContent(/only 1 game with (?:Jay )?Blue/i);
    }
  },
);
it.each(cards)(
  "answers the same dated teammate sample from named and scalar rows in %s",
  (style) => {
    const { game, study, s } = solo(false, false);
    const names = {
      generation: "edition",
      players: [{ id: 456, name: "Jay Lake" }],
      teams: [],
    };
    game.identities = names;
    const row = game.rows[0];
    row.line = { pts: 58 / 8 };
    s.start_date = game.request.start_date = row.sample.start_date;
    s.end_date = game.request.end_date = row.sample.end_date;
    game.request.steps = s.steps = [{ player_id: 456, state: "without" }];
    expect(inline(game)).toBe(true);
    const original = show(style, game);
    const named = render(
      <article>
        <StudyHeadline
          result={study}
          plan={planStudy(study, undefined, names)}
          style={style}
          wording="Other"
        />
      </article>,
    ).container.querySelector("article")!;
    for (const card of [original, named, copyCard(original), copyCard(named)]) {
      expect(card).toHaveTextContent(/7\.3 PPG/);
      expect(card.querySelector("h4")).toHaveTextContent("Without Lake");
      expect(card).toHaveTextContent(/8 games without Jay Lake/i);
      expect(card).not.toHaveTextContent(
        /No qualifying|name unavailable|group/i,
      );
      if (style === "Classic")
        expect(card.querySelector(".matchSummary")).toHaveTextContent(
          /North Park averaged 7.3 points in 8 games without Jay Lake from Dec 4, 2025 through Jan 19, 2026/i,
        );
      if (style === "Context")
        expect(card.textContent?.match(/Jan\s19,\s2026/g)).toHaveLength(1);
    }
  },
);
it("retains the qualifying date, single box credit and proven empty complement in the supporting split", () => {
  const result = lone({
    ...q,
    start_date: "2026-04-12",
    end_date: "2026-04-12",
  });
  const sample = result.rows[0].sample;
  Object.assign(sample, {
    games: 1,
    start_date: result.request.start_date,
    end_date: result.request.end_date,
    total: 18,
  });
  result.rows[0].game_ids = ["single"];
  for (const card of inlineCopies(result)) {
    expect(card).toHaveTextContent(
      /scored 18 points in 1 win without Jay Blue on Apr 12, 2026/,
    );
    expect(card).toHaveTextContent("No qualifying wins with Jay Blue.");
    expect(card.textContent?.match(/2025–26 regular season/gi)).toHaveLength(1);
  }
});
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
    r.note_info = [{ code: "no_appearance", player_id: 2 }, null];
    r.notes = [
      "Player #2 has no appearance on that side in this scope.",
      "Unrelated caveat.",
    ];
    if (!request.split_by_player) {
      r.note_info = [
        ...(r.note_info ?? r.notes.map(() => null)),
        ...[{ code: "all_without", player_id: 2 }],
      ];
      r.notes.push("Without includes all eligible games on that side.");
    }
    const plan = planSplit(r);
    expect(plan.notes.join(" ")).toMatch(
      /No appearances.*all qualifying.*name unavailable/i,
    );
    expect(plan.notes).toContain("Unrelated caveat.");
    expect(plan.standalone).toContain("name unavailable");
    expect([plan.standalone, ...plan.notes].join(" ")).not.toMatch(
      /#2|NBA ID|player 2/i,
    );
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
    r.note_info = [{ code: "no_appearance", player_id: 2 }];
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
          /54.5% from the field \(6 FGM \/ 11 FGA\).*66.7% from three \(2 3PM \/ 3 3PA\)/,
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
        /25.0% 3P% 1 3PM \/ 4 3PA.*85.7% FT% 6 FTM \/ 7 FTA/,
      );
  }
  r.rows[0].rate_inputs.ft_pct = [3, 5];
  const view = show("Classic", r);
  expect(view).not.toHaveTextContent("3/5");
  expect(view).toHaveTextContent("1 3PM / 4 3PA");
});
it("uses the selected sample for shooting volume and the verified rate", () => {
  const r = fixture(withMeasures(q, ["avg_fgm", "avg_fga", "fg_pct"]));
  const row = r.rows[0];
  row.sample.performances = 3;
  row.values = { avg_fgm: 17 / 3, avg_fga: 32 / 3, fg_pct: 17 / 32 };
  row.rate_inputs = { fg_pct: [17, 32] };
  for (const card of [show("Classic", r), copyCard(show("Classic", r))]) {
    expect(card).toHaveTextContent("17 FGM / 32 FGA");
    expect(card).toHaveTextContent(
      /averaged 5.7 field goals on 10.7 attempts \(53.1%\) in 3 wins without Jay Blue/,
    );
    expect(card).not.toHaveTextContent("3 FGM / 7 FGA");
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
    expect(plan.label(plan.context[0])).toBe("With Blue (comparison)");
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
it("keeps the natural percentage scale even when both samples are below 50%", () => {
  const r = fixture(
    { ...both, metric: "fg_pct", calculation: "rate" },
    [0.44, 0.38],
  );
  r.rows.forEach((x, i) =>
    Object.assign(x.sample, { numerator: i ? 19 : 22, denominator: 50 }),
  );
  const rendered = show("Comparison", r);
  for (const card of [rendered, copyCard(rendered)]) {
    expect(
      [...card.querySelectorAll<HTMLElement>(".barTrack span")].map(
        (b) => b.style.width,
      ),
    ).toEqual(["44%", "38%"]);
  }
});

it("extends both bars together for effective shooting above 100%", () => {
  const r = fixture(
    { ...both, metric: "efg_pct", calculation: "rate" },
    [1.125, 0.75],
  );
  r.rows.forEach((x, i) =>
    Object.assign(x.sample, { numerator: i ? 3 : 4.5, denominator: 4 }),
  );
  const rendered = show("Comparison", r);
  for (const card of [rendered, copyCard(rendered)]) {
    expect(
      [...card.querySelectorAll<HTMLElement>(".barTrack span")].map(
        (b) => b.style.width,
      ),
    ).toEqual(["75%", "50%"]);
    expect(card).toHaveTextContent(/0% to 150\.0%/);
  }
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
    show("Context", fixture(directed, [18, 18.003], -0.003)),
  ).toHaveTextContent("−<0.01 PPG");
  // Equal-looking labels can hide a tiny gap. Equal source numbers
  // cannot substantiate a conflicting nonzero difference.
  expect(
    show("Context", fixture(directed, [18, 18], -0.003)),
  ).toHaveTextContent("Difference unavailable");
  const rate = fixture(
    { ...directed, metric: "fg_pct", calculation: "rate" },
    [0.41, 0.45],
  );
  expect(show("Context", rate)).toHaveTextContent("Difference unavailable");
  rate.rows.forEach((x, i) =>
    Object.assign(x.sample, { numerator: i ? 45 : 41, denominator: 100 }),
  );
  expect(show("Context", rate)).toHaveTextContent("−4.0 percentage points");
  const other = fixture(
    { ...directed, metric: "fg_pct", calculation: "rate" },
    [0.4, 0.5],
  );
  other.rows.forEach((x, i) =>
    Object.assign(x.sample, { numerator: 4, denominator: i ? 8 : 10 }),
  );
  expect(show("Classic", other)).toHaveTextContent(
    /−10\.0 percentage points.*Without Blue.*10\.0 percentage points lower with Jay Blue/i,
  );
  rate.rows[0].sample.denominator = 0;
  expect(show("Classic", rate)).toHaveTextContent("Difference unavailable");
  expect(
    show("Comparison", fixture(both, [4, 3], null)).querySelector(
      ".compareExplanation",
    ),
  ).toBeNull();
});
it("requires the exact key, original operands, complete samples and known identity", () => {
  const single = withMeasures(directed, ["avg_pts"]);
  const wrong = fixture(single);
  wrong.differences = { primary: 90, avg_pts: 0.58 };
  expect(planSplit(wrong).gap).toBeUndefined();
  const line = fixture(single, [18, 17.42]);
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
  expect(
    splitTableColumns(dense, planSplit(dense).requested).map((c) => c.key),
  ).toEqual(q9.analysis?.measures);
  for (const card of cards) {
    const view = show(card, dense);
    expect(
      view.querySelectorAll(".measureList strong, .comparisonSample b"),
    ).toHaveLength(4);
    expect(view).not.toHaveTextContent("FT%");
    expect(view).toHaveTextContent("2 of 9 stats featured");
  }
  const record = fixture({
    ...q,
    subject: "team",
    team_ids: [4],
    calculation: "record",
    player_ids: undefined,
  });
  expect(
    splitTableColumns(record, planSplit(record).requested).map((c) => c.title),
  ).toEqual(["W–L", "Win %"]);
  expect(
    splitTableColumns(record, planSplit(record).requested, "Mine", ["pts"]).map(
      (c) => c.title,
    ),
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
    expect(plan.gap?.signed).toBe("+1.0");
    expect(plan.purpose).toBe("compare");
    expect(plan.primary.map((x) => x.drill)).toEqual([1, 0]);
    expect(plan.request.split_difference).toBeUndefined();
    const card = show(style, r);
    for (const snapshot of [card, copyCard(card)]) {
      expect(snapshot).toHaveTextContent(/Wins.*26.4.*Losses.*25.3/);
      if (style !== "Minimal")
        expect(snapshot).toHaveTextContent("one more point per game in wins");
      expect(snapshot).not.toHaveTextContent(
        /1\.1 more|without outcome|with outcome/,
      );
    }
    const original = splitExport(r, [...plan.rows].reverse());
    expect(original.differences?.primary).toBe(r.differences?.primary);
    expect(original.rows.map((x) => x.drill_index)).toEqual([0, 1]);
    expect(planSplit(original).gap?.signed).toBe("+1.0");
    const reordered = splitExport(r, plan.rows);
    expect(reordered.differences?.primary).toBe(-r.differences!.primary!);
    expect(planSplit(reordered).gap?.signed).toBe("+1.0");
    expect(reordered.rows.map((x) => x.drill_index)).toEqual([1, 0]);
    expect(show("Classic", reordered)).toHaveTextContent(
      "one more point per game in wins",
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
    "3.0 percentage points higher on the road",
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
    expect(copy).toHaveTextContent("3 FGM / 7 FGA");
    expect(copy).toHaveTextContent(
      "Lee Chase shot 42.9% from the field in 1 win without Jay Blue",
    );
  }
});
it("speaks about both samples without fabricating a gap for a coordinated line", () => {
  const r = fixture(withMeasures(both, ["avg_pts", "avg_reb"]));
  r.note_info = [
    { code: "default_regular" },
    { code: "scoring_average" },
    null,
  ];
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
  r.note_info = [{ code: "excluded_conditions", count: 1 }];
  r.notes = ["Excluded 1 row with unresolved appearances or conditions."];
  for (const x of r.rows) delete x.line;
  expect(scopedSplit(r)).toBeUndefined();
  expect(
    observedSplit({ ...r, notes: ["We could not confirm one game."] })?.plan
      .gap,
  ).toBeUndefined();
  expect(
    observedSplit({ ...r, notes: ["We could not confirm one game."] }),
  ).toBeDefined();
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
    { notes: ["Incomplete."], note_info: [null] },
    { note_info: [{ code: "excluded_other", count: 1 }] },
    { note_info: [{ code: "excluded_conditions", count: 2 }] },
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
      const { requested } = planSplit(result);
      const columns = splitTableColumns(result, requested);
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
    expect(el).toHaveTextContent(/APG · 5\.66 − 7\.51 ≈ −1\.9/);
  }
  const close = fixture({ ...directed, metric: "reb" }, [8.04, 8], 0.04);
  expect(planSplit(close).gap?.signed).toBe("+0.04");
  const exact = fixture({ ...both, metric: "reb" }, [7.5, 5.7], 1.8);
  expect(show("Classic", exact)).not.toHaveTextContent(/unrounded/);
});

it.each(cards)(
  "keeps attempts by sample and explains any visible percentage-point rounding in %s",
  (card) => {
    const shots = [
      [32, 61],
      [17, 38],
    ] as const;
    const rates = shots.map(([m, a]) => m / a);
    for (const request of [
      both,
      directed,
      { ...directed, split_difference: "without_minus_with" as const },
    ]) {
      const r = fixture(
        { ...request, metric: "fg_pct", calculation: "rate" },
        rates,
      );
      r.unit = "FG%";
      r.rows.forEach((row, i) =>
        Object.assign(row.sample, {
          numerator: shots[i][0],
          denominator: shots[i][1],
        }),
      );
      const el = show(card, r);
      for (const v of [el, copyCard(el)]) {
        expect(v).toHaveTextContent("52.5%");
        expect(v).toHaveTextContent("44.7%");
        expect(v).toHaveTextContent(/32 FGM \/ 61 FGA/);
        expect(v).toHaveTextContent(/17 FGM \/ 38 FGA/);
        if (card !== "Minimal" || request !== both) {
          expect(v).toHaveTextContent(/7\.7 percentage points/i);
          expect(v).toHaveTextContent(
            /unrounded (?:values|percentages|rates)/i,
          );
          expect(v).toHaveTextContent(
            request === both ||
              request.split_difference === "with_minus_without"
              ? /52\.46% − 44\.74% ≈ 7\.7 pp/
              : /44\.74% − 52\.46% ≈ −7\.7 pp/,
          );
        }
      }
    }
  },
);

it.each(cards)(
  "explains the missing half of a complete split on %s, including the standalone image",
  (card) => {
    for (const side of ["with", "without"]) {
      const r = fixture(both);
      r.rows = r.rows.filter((x) => x.group?.presence !== side);
      r.group_count = 1;
      r.qualified = { ...r.rows[0].sample };
      if (side === "with") {
        r.note_info = [{ code: "no_appearance", player_id: 2 }];
        r.notes = ["Jay Blue has no appearance on that side in this scope."];
      }
      const ui = show(card, r);
      for (const s of [ui, copyCard(ui)]) {
        expect(s).toHaveTextContent(
          "No qualifying wins " + side + " Jay Blue.",
        );
        expect(s).not.toHaveTextContent(/played in|higher|0\.0 PPG|tied/i);
      }
      expect(planSplit(r).notes).not.toContain(
        "Jay Blue has no appearance on that side in this scope.",
      );
      r.membership_complete = false;
      expect(show(card, r)).not.toHaveTextContent(/No qualifying/);
    }
  },
);

function lone(request: GameRequest) {
  const r = fixture(request);
  if (request.split_by_player) r.rows = r.rows.slice(1);
  r.group_count = 1;
  r.qualified = { ...r.rows[0].sample };
  if (r.counterpart) {
    r.counterpart.rows = [];
    r.counterpart.group_count = 0;
    r.counterpart.qualified = { ...r.qualified, performances: 0, games: 0 };
  }
  return r;
}

function inlineCopies(result: GameResult) {
  const noop = () => {};
  const { container } = render(
    <Inline
      result={result}
      wording="Question"
      steps={[]}
      ask={noop}
      apply={noop}
      edit={noop}
      refresh={noop}
      save={noop}
      bookmarked={false}
    />,
  );
  const card = container.querySelector("article")!;
  return [card, copyCard(card)];
}

it.each([q, both, directed])(
  "states a proved empty side once, on the complete card and standalone graphic ($split_by_player, $split_difference)",
  (request) => {
    const result = lone({
      ...request,
      start_date: "2026-04-12",
      end_date: "2026-04-12",
    });
    for (const card of inlineCopies(result)) {
      expect(
        card.textContent?.match(/No qualifying wins with Jay Blue\./g),
      ).toHaveLength(1);
      expect(card).toHaveTextContent(/On Apr 12, 2026/);
      expect(card).not.toHaveTextContent(/0\.0 PPG|tied/i);
    }
    result.unit = "PPG";
    const plan = planSplit(result);
    if (request.split_by_player) {
      expect(
        evidence(result, undefined, undefined, undefined, plan.answer).wording,
      ).toContain("No qualifying wins with Jay Blue.");
      expect(plan.standalone).toContain("No qualifying wins with Jay Blue.");
    }
    if (!request.split_by_player)
      expect(planSplit(result).missing).toBe(
        "No qualifying wins with Jay Blue.",
      );
  },
);

it("proves an empty optional side from the same request and edition, never from row count", () => {
  const result = lone(q),
    other = result.counterpart!;
  for (const bad of [
    { generation: "older" },
    { cutoff: "2026-01-01" },
    { definition_version: "next" },
    { membership_complete: false },
    { complete: false },
    { additional_possible_groups: 1 },
    { group_count: 1 },
    { has_more: true },
    { excluded: 1 },
    { rank_complete: false },
    { qualified: result.qualified },
    { request: q },
    {
      request: {
        ...other.request,
        steps: [{ player_id: 3 }, { wl: "W" as const }],
      },
    },
    { request: { ...other.request, player_ids: [4] } },
    { identities: { players: [{ id: 2, name: "Other name" }], teams: [] } },
  ]) {
    const r = { ...result, counterpart: { ...other, ...bad } };
    expect(planSplit(r).missing).toBeUndefined();
    for (const card of inlineCopies(r)) {
      expect(card).toHaveTextContent("18.0 PPG");
      expect(card).not.toHaveTextContent(/No qualifying/);
    }
  }
  for (const r of [result, lone(both)]) {
    for (const bad of [
      { identities: undefined },
      { has_more: true },
      { membership_complete: false },
      { generation: "" },
      { qualified: { ...r.qualified, performances: 6 } },
      { rows: [{ ...r.rows[0], player_id: 4 }] },
    ]) {
      expect(planSplit({ ...r, ...bad }).missing).toBeUndefined();
    }
  }
});

it("explains why the entire without sample qualified without repeating the empty-side messages", () => {
  const r = lone(q);
  r.note_info = [
    { code: "no_appearance", player_id: 2 },
    { code: "all_without", player_id: 2 },
    null,
  ];
  r.notes = [
    "Jay Blue has no appearance on that side in this scope.",
    "Without includes all eligible games on that side.",
    "Separate caveat.",
  ];
  for (const card of inlineCopies(r)) {
    expect(card).toHaveTextContent(/all qualifying wins/i);
    expect(card).toHaveTextContent("Separate caveat.");
    expect(card).not.toHaveTextContent(
      /no appearance on that side|includes all eligible games on that side|no qualifying wins/i,
    );
  }
});

it("reserves Context dates for a qualifying sample that differs from the displayed request interval", () => {
  const r = lone({
    ...directed,
    start_date: "2026-04-10",
    end_date: "2026-04-12",
  });
  Object.assign(r.rows[0].sample, {
    start_date: r.request.start_date,
    end_date: r.request.end_date,
  });
  expect(planSplit(r).constraints).toContain("Apr 10 – Apr 12, 2026");
  const card = show("Context", r);
  expect(card.querySelector(".matchScope")).toHaveTextContent(
    "Apr 10 – Apr 12, 2026",
  );
  expect(card.textContent?.match(/Apr\s10/g)).toHaveLength(1);
  expect(card.querySelector(".hero")).not.toHaveTextContent(/Apr 10/);
  r.rows[0].sample.start_date = "2026-04-11";
  expect(show("Context", r)).toHaveTextContent("Apr 11 – Apr 12, 2026");
});

it.each(cards)(
  "uses prepared split readings after planning without another column lookup in %s",
  (card) => {
    for (const r of [
      fixture(both),
      fixture(directed),
      fixture(withMeasures(both, ["avg_pts", "avg_reb"])),
      fixture(q),
      fixture(withMeasures(q, ["avg_pts", "avg_reb", "avg_ast"])),
    ]) {
      const plan = planSplit(r);
      const view = () =>
        render(<SplitHeadline plan={plan} card={card} />).container.innerHTML;
      const before = view();
      expect(before).toContain("18.0");
      const stale = () => {
        throw new Error("second read of the samples");
      };
      for (const c of plan.requested) {
        c.show = stale;
        c.get = stale;
      }
      expect(view()).toBe(before);
    }
  },
);

it.each(["without", "with"] as const)(
  "opens a single verified %s sample as games and keeps its stat line accessible",
  (state) => {
    const { game: r } = solo(false, false);
    const row = r.rows[0];
    r.request.steps = [{ player_id: 2, state }];
    r.identities = { players: [{ id: 2, name: "Jay Blue" }], teams: [] };
    row.line = { pts: 7.25 } as typeof row.line;
    expect(inline(r)).toBe(true);
    expect(planSplit(r).direct).toBeDefined();
    const [card] = inlineCopies(r);
    const root = card.parentElement!;
    expect(root).toHaveTextContent("Game log");
    expect(root).not.toHaveTextContent("Select a split");
    expect(root.querySelector(".splitTable")).toBeNull();
    const toggle = root.querySelector(".openLine")!;
    fireEvent.click(toggle);
    expect(root.querySelector(".splitTable")).toHaveTextContent(
      /PPG.*Blue.*7\.3/,
    );
    expect(root.querySelector(".splitTable [aria-expanded]")).toBeNull();
    fireEvent.click(toggle);
    expect(root.querySelector(".splitTable")).toBeNull();
    expect(root).toHaveTextContent("Game log");
    for (const other of [
      fixture(q),
      lone(both),
      lone(directed),
      { ...r, membership_complete: false },
    ]) {
      const [copy] = inlineCopies(other);
      expect(copy.parentElement!.querySelector(".splitTable")).not.toBeNull();
      expect(copy.parentElement!.querySelector(".singleLog")).toBeNull();
    }
  },
);

it("explains a pair of named with and without measures, retaining direction under source reversal", () => {
  const r = fixture(withMeasures(both, ["avg_pts", "avg_ast"]));
  r.differences = { avg_pts: 3, avg_ast: -1 };
  for (const x of [false, true]) {
    if (x) {
      r.rows.reverse();
      r.differences = { avg_pts: -3, avg_ast: 1 };
    }
    for (const el of [show("Classic", r), copyCard(show("Classic", r))])
      expect(el).toHaveTextContent(
        /Chase averaged 3\.0 more points and one fewer assist per game with Jay Blue/,
      );
  }
  expect(show("Context", r)).toHaveTextContent(
    /With Blue by 3.0.*Without Blue by 1.0/i,
  );
});

it("answers a qualified comparison, including the opponent test in its sentence", () => {
  const el = show(
    "Classic",
    fixture({
      ...both,
      steps: [
        {
          stat: "standing_pct",
          min_value: 0.5,
          owner: "opponent",
          strict_min: true,
        },
      ],
    }),
  );
  expect(el.querySelector(".compareExplanation")).toHaveTextContent(
    /against.*above \.500/i,
  );
});

it.each([q, both, directed])(
  "uses a neutral teammate when the requested name is ambiguous, missing or blank",
  (request) => {
    for (const players of [
      [],
      [{ id: 2, name: "  " }],
      [
        { id: 2, name: "Wrong Person" },
        { id: 2, name: "Jay Blue" },
      ],
    ]) {
      const r = fixture(request);
      r.identities!.players = players;
      const plan = planSplit(r);
      for (const line of [
        plan.standalone,
        plan.title,
        ...plan.rows.map((x) => x.label),
      ]) {
        expect(line).not.toMatch(/#2|Wrong|Person|Jay|Blue/);
        expect(line).toMatch(/selected player/i);
      }
      for (const card of cards) {
        const view = show(card, r);
        for (const surface of [view, copyCard(view)]) {
          expect(surface).not.toHaveTextContent(
            /#2|Wrong|Person|Jay|Blue|without ,/,
          );
          expect(surface).toHaveTextContent(/selected player/i);
        }
      }
    }
  },
);

it("formats both ends of a shared split's season range without rewriting ISO dates", () => {
  const r = fixture({
    ...both,
    season: "2022-23",
    end_season: "2025-26",
    start_date: "2022-10-18",
  });
  const split = scopedSplit(r);
  expect(split?.scope).toContain("2022–23 through 2025–26");
  expect(split?.scope).toContain("2022-10-18");
});

it.each(["same game", "different names", "directory mismatch"])(
  "vetoes split claims when the two rows contradict each other (%s)",
  (issue) => {
    const r = fixture(directed);
    if (issue === "same game") {
      r.rows[0].game_ids = ["0022500411"];
      r.rows[1].game_ids = ["0022500412", "0022500411"];
    } else {
      if (issue === "directory mismatch")
        r.identities!.players.push({ id: 1, name: "Lee Chase" });
      else r.identities = undefined;
      r.rows[1].player_name = "Jay Blue";
    }
    const plan = planSplit(r);
    const v = render(<SplitHeadline plan={plan} card="Classic" />).container;
    for (const card of [v, copyCard(v)]) {
      expect(card).toHaveTextContent("Sample unavailable");
      expect(card).not.toHaveTextContent(/3\.0|Lee Chase|Jay Blue averaged/);
    }
    expect(inline(r)).toBe(false);
  },
);

it("keeps the requested answer alone if a supplied context game overlaps it", () => {
  const r = fixture();
  r.rows[0].game_ids = ["0022500411"];
  r.counterpart!.rows[0].game_ids = ["0022500412", "0022500411"];
  const plan = planSplit(r);
  expect(plan.answer.complement).toBeNull();
  const v = render(<SplitHeadline plan={plan} card="Classic" />).container;
  expect(v).toHaveTextContent(/18\.0/);
  expect(v).not.toHaveTextContent(/15\.0/);
});

type OutcomeCount = "count" | "wins" | "losses" | "record";
function teammateCount(calculation: OutcomeCount) {
  const result = fixture({ ...both, steps: [], calculation }, [1, 1], null);
  const stats = [
    { wins: 11, losses: 6 },
    { wins: 2, losses: 3 },
  ];
  result.rows.forEach((x, i) => {
    const record = stats[i],
      games = record.wins + record.losses;
    x.sample = {
      ...x.sample,
      ...record,
      games,
      performances: games,
      start_date: i ? "2026-01-03" : "2025-12-03",
      end_date: i ? "2026-02-25" : "2026-03-28",
    };
    x.game_ids = Array.from({ length: games }, (_, j) => i + "-" + j);
    x.value =
      calculation === "record"
        ? record.wins / games
        : calculation === "count"
          ? games
          : record[calculation];
    delete x.values;
    if (calculation !== "record") delete x.line;
  });
  result.qualified = {
    ...result.rows[0].sample,
    games: 22,
    performances: 22,
    wins: 13,
    losses: 9,
  };
  return result;
}
it.each(["Comparison", "Context"])(
  "shows a record's win percentage just once on each %s surface",
  (style) => {
    const result = teammateCount("record");
    const view = show(style, result);
    for (const x of [view, copyCard(view)]) {
      for (const pct of ["64.7%", "40.0%"])
        expect(x.textContent!.split(pct)).toHaveLength(2);
      expect(x).toHaveTextContent(/11–6.*2–3/);
      if (style === "Context") expect(x).toHaveTextContent(/Dec 3.*Jan 3/);
    }
  },
);
it.each(["count", "wins", "losses"] as const)(
  "keeps the source partition for %s even when there is no scoring line",
  (kind) => {
    const r = teammateCount(kind);
    r.rows.reverse();
    expect(inline(r)).toBeFalsy();
    const plan = scopedSplit(r)?.plan;
    expect(plan?.answer.presenceLogs).toBe(true);
    expect(plan!.primary.map(({ drill }) => drill)).toEqual([1, 0]);
    expect(plan?.gap).toBeUndefined();
    const chart = render(<AnswerChart answer={plan!.answer} />).container;
    expect(chart).toHaveTextContent(/With Jay Blue.*Without Jay Blue/);
    const by = {
      wins: /11 wins.*2 wins/i,
      losses: /6 losses.*3 losses/i,
      count: /17 games with Jay Blue and 5 without him/i,
    }[kind];
    for (const style of cards) {
      const card = show(style, r);
      for (const g of [card, copyCard(card)]) {
        expect(g).not.toHaveTextContent(
          /per game|PPG|pts|17 games.*17 games.*5 games.*5 games/i,
        );
        const features = g.querySelector(
          style === "Comparison" ? ".comparisonBars" : ".hero",
        )!;
        expect(features).toHaveTextContent(/With Jay Blue.*Without Jay Blue/);
        if (kind !== "count") {
          const pair = kind === "wins" ? [11, 2] : [6, 3];
          const samples = features.querySelectorAll(
            ".minimalSample,.headlineSample,.comparisonSample",
          );
          expect(samples).toHaveLength(2);
          for (const [i, line] of Array.from(samples).entries()) {
            expect(line).toHaveTextContent(
              new RegExp(
                pair[i] + " " + kind + " in " + (i ? 5 : 17) + " games",
                "i",
              ),
            );
          }
        }
        if (style === "Classic")
          expect(g.querySelector("p")).toHaveTextContent(by);
        if (style === "Comparison")
          expect(g).toHaveTextContent(
            kind === "count" ? "Games" : kind === "wins" ? "Wins" : "Losses",
          );
      }
    }
    for (const bad of [
      { generation: "" },
      { has_more: true },
      { group_count: 3 },
      { complete: false },
      { drill: 0 },
      { membership_complete: false },
    ])
      expect(scopedSplit({ ...r, ...bad })).toBeUndefined();
    for (const bad of [
      { value: 88 },
      { sample: { ...r.rows[0].sample, games: 42 } },
      { group: { player: 1, presence: "with" } },
      { group: { player: 44, presence: "without" } },
      { game_ids: r.rows[1].game_ids!.slice(0, 5) },
    ])
      expect(
        scopedSplit({ ...r, rows: [{ ...r.rows[0], ...bad }, r.rows[1]] }),
      ).toBeUndefined();
  },
);
