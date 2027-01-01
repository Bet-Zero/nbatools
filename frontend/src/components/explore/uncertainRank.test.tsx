import { reportedCell } from "./answerMeasures";
import { render } from "@testing-library/react";
import { it, expect } from "vitest";
import { ranking } from "../../test/rankSamples";
import { answerFor } from "./answer";
import { copyCard } from "./snapshot";
import StudyHeadline from "./StudyHeadline";
import { GameHeadline } from "../results/patterns/GameAnswer";
import type { SearchResult } from "../../api/study";
import { evidence } from "./evidence";

function open() {
  const [g, s] = ranking();
  for (const data of [g, s]) {
    data.complete = data.rank_complete = false;
    const x = data.rows[0],
      e = x.evidence!;
    e.uncertain_measures = ["avg_pts"];
    e.position_complete = e.ties_complete = false;
    e.value_ranges.avg_pts = [20.9, 23];
    e.rank_range = [1, 6];
    if ("sample" in x) {
      x.evidence!.sample_complete = false;
    } else {
      x.rank = x.tied = null;
      x.values.avg_pts = x.values.games = null;
      e.value_ranges.games = [2, 4];
      e.uncertain_measures.push("games");
    }
  }
  g.excluded = 4;
  Object.assign(s.stages[0], {
    complete: false,
    rank_complete: false,
    excluded: { unresolved: 4 },
  });
  return [g, s] as const;
}

const cards = (r: SearchResult, style = "Classic") => {
  const view = render(
    "view" in r ? (
      <StudyHeadline result={r} wording="" style={style} />
    ) : (
      <GameHeadline result={r} style={style} />
    ),
  ).container;
  return [view, copyCard(view)];
};
it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "keeps both numerical and placement bounds in %s and its share copy",
  (style) => {
    for (const r of open()) {
      const a = answerFor(r);
      expect(a.layout).toBe("ranking");
      expect(a.rankedSamples).toBeUndefined();
      expect(a.ranking?.chart).toBeUndefined();
      for (const card of cards(r, style)) {
        expect(card).toHaveTextContent(/Pat Moss.*20\.9–23\.0.*PPG/);
        expect(card).toHaveTextContent(/possible|range/i);
        expect(card).toHaveTextContent(/rank 1–6/i);
        expect(card).toHaveTextContent(/bench/i);
        expect(card).not.toHaveTextContent(
          /led|first place confirmed|winner|query budget/i,
        );
      }
      expect(evidence(r, undefined, undefined, undefined, a).wording).toContain(
        "1–6",
      );
    }
  },
);
it("does not imply placement uncertainty when only a supporting shooting value is unsettled", () => {
  for (const r of ranking("team")) {
    r.complete = false;
    if ("view" in r) {
      r.stages[0].complete = false;
      r.stages[0].excluded.unresolved = 1;
    } else r.excluded = 1;
    const row = r.rows[1];
    row.evidence!.uncertain_measures = ["fg3_pct"];
    row.evidence!.value_ranges.fg3_pct = [102 / 241, 102 / 240];
    for (const card of cards(r)) {
      expect(card).toHaveTextContent(/103 3PM \/ 240 3PA/);
      expect(card).toHaveTextContent(/ranks.*confirmed|positions.*confirmed/i);
      expect(card).toHaveTextContent(/values? (can|may) change/i);
      expect(card).not.toHaveTextContent(
        /ranks may change|no confirmed|provisional rank/i,
      );
    }
  }
});
it("keeps the specific venue, game count and scope on a first place with uncertain peers", () => {
  const [r] = ranking();
  r.request.group_by = ["player", "venue"];
  r.request.steps = [];
  r.rank_complete = r.complete = false;
  r.excluded = 1;
  for (const row of r.rows) row.group!.venue = "neutral";
  r.rows[1].evidence!.position_complete = false;
  r.rows[1].evidence!.ties_complete = false;
  const a = answerFor(r);
  expect(a.layout).toBe("ranking");
  expect(a.ranking?.entry?.get(a.rows[0]).label).toContain("Neutral");
  expect(a.ranking?.story).toMatch(
    /Neutral-site games for Pat Moss.*points per game across all venue splits/,
  );
  const dated = structuredClone(r);
  dated.request.start_date = "2025-12-01";
  expect(answerFor(dated).ranking?.story).toMatch(
    /across all venue splits since Dec 1, 2025\.$/,
  );
  for (const card of cards(r)) {
    expect(card).toHaveTextContent(/Pat Moss/);
    expect(card).toHaveTextContent(/Neutral/);
    expect(card).toHaveTextContent(/Small sample/);
    expect(card).toHaveTextContent(/First place confirmed/i);
    expect(card).toHaveTextContent(/23.0 PPG/);
  }
});
it("declines a displaced or contradictory rank, duplicated tie or unbound value", () => {
  for (const edit of [
    "tie",
    "order",
    "range",
    "value",
    "position",
    "drill",
    "cutoff",
  ]) {
    const [g] = open();
    if (edit === "tie") g.rows[0].evidence!.verified_tied = 2;
    if (edit === "order") g.rows[1].answer_value = g.rows[1].value = 45;
    if (edit === "range") g.rows[0].evidence!.rank_range = [2, 4];
    if (edit === "value") g.rows[0].evidence!.value_ranges.avg_pts = [19, 20];
    if (edit === "position") g.rows[0].evidence!.verified_rank = 2;
    if (edit === "drill") g.drill = 1;
    if (edit === "cutoff") g.offset = 5;
    expect(answerFor(g).ranking, edit).toBeUndefined();
  }
});

it("keeps the returned range when a different player's full value has no bounds", () => {
  const [, r] = open(),
    other = r.rows[1];
  r.notes = ["Alternate language for the incomplete inputs."];
  r.note_info = [{ code: "unknown_inputs" }];
  other.values.avg_pts = null;
  other.evidence.uncertain_measures = ["avg_pts"];
  other.evidence.position_complete = other.evidence.ties_complete = false;
  other.rank = other.tied = null;
  const a = answerFor(r);
  expect(a.ranking?.entries[0].value).toBe("20.9–23.0");
  expect(a.ranking?.tag).toContain("1–6");
  other.evidence.value_ranges.avg_pts = [50, 25];
  expect(answerFor(r).ranking).toBeUndefined();
});
it("counts missing player positions once and never promotes a verified date or position to an unconditional ranking", () => {
  const [r] = ranking();
  r.request.steps = [];
  r.request.group_by = ["player", "position"];
  r.complete = r.membership_complete = r.rank_complete = false;
  r.excluded = 7;
  for (const x of r.rows) {
    x.group!.position = "G-F";
    const e = x.evidence!;
    e.membership_complete =
      e.sample_complete =
      e.position_complete =
      e.ties_complete =
      e.eligibility_complete =
        false;
    e.uncertain_measures = ["avg_pts"];
  }
  r.notes = ["Roster text", "Language A", "Language B", "Language C"];
  r.note_info = [
    { code: "roster" },
    { code: "excluded_group", key: "position", count: 5 },
    { code: "excluded_conditions", count: 2 },
    { code: "verified_values" },
  ];
  const a = answerFor(r);
  expect(a.ranking?.entries[0].basis).toContain("G-F");
  expect(a.ranking?.story).toMatch(
    /G-F.*first.*verified player.position splits\./i,
  );
  const dated = structuredClone(r);
  dated.request.start_date = "2025-12-01";
  expect(answerFor(dated).ranking?.story).toMatch(
    /position splits since Dec 1, 2025\./,
  );
  expect(a.ranking?.story).toMatch(/could change/i);
  for (const el of cards(r)) {
    expect(el).toHaveTextContent(
      /7 player-game records excluded.*5 without.*position.*2 unresolved/,
    );
    expect(el).not.toHaveTextContent(
      /Language|Roster text|First place confirmed/,
    );
  }
  r.note_info[1] = { code: "excluded_group", key: "position", count: 4 };
  expect(cards(r)[0]).toHaveTextContent("Language A");
});

it("does not let absent values disable competition, ties, or direction checks", () => {
  for (const mutation of ["direction", "tie", "incompatible", "swapped"]) {
    const [, s] = open();
    const q = s.request.stages[0];
    if (q.kind !== "games") throw Error();
    const row = s.rows[1];
    row.values.avg_pts = 16;
    if (mutation === "direction") q.rank!.order = "asc";
    if (mutation === "tie") row.evidence.verified_tied = 3;
    if (mutation === "incompatible") row.values.avg_pts = 50;
    if (mutation === "swapped") row.evidence.verified_rank = row.rank = 4;
    expect(answerFor(s).ranking, mutation).toBeUndefined();
  }
});
it("no fallback can revive a disproved shooting leader", () => {
  for (const mutation of ["order", "tie", "games", "attempts"]) {
    for (const r of ranking("team")) {
      r.complete = r.rank_complete = false;
      const q = "view" in r ? r.request.stages[0] : r.request;
      if (!("calculation" in q) && q.kind !== "games") throw Error();
      const floors = "calculation" in q ? q.analysis!.minimums : q.minimums!;
      if (mutation === "attempts") floors[0].minimum = 250;
      if (mutation === "games")
        floors.push({ by: ["team"], stat: "games", minimum: 25 });
      if (mutation === "order") {
        if ("calculation" in q) q.rank = "asc";
        else q.rank!.order = "asc";
      }
      if (mutation === "tie") r.rows[0].evidence!.verified_tied = 2;
      if ("view" in r) {
        r.stages[0].complete = r.stages[0].rank_complete = false;
        r.stages[0].excluded = { unresolved: 2 };
      } else r.excluded = 2;
      const last = r.rows[1].evidence!;
      last.uncertain_measures = ["fg3_pct"];
      last.value_ranges.fg3_pct = [0.4, 0.45];
      last.position_complete = last.ties_complete = false;
      for (const card of cards(r))
        expect(card, mutation).not.toHaveTextContent(
          /first place confirmed|tied for first|had the highest|had the lowest/i,
        );
    }
  }
});
it("keeps the direction, grouping and cutoff with the claim in each style", () => {
  const [r] = ranking();
  r.request.steps = [];
  r.request.limit = 10;
  r.request.include_ties = true;
  r.request.group_by = ["player", "month"];
  r.rank_complete = r.complete = false;
  r.excluded = 1;
  for (const row of r.rows) row.group!.month = "2025-12";
  r.rows[1].evidence!.position_complete =
    r.rows[1].evidence!.ties_complete = false;
  for (const style of ["Classic", "Context", "Comparison", "Minimal"])
    for (const el of cards(r, style)) {
      expect(el).toHaveTextContent(/highest.*month/i);
      expect(el).toHaveTextContent(/10.*including ties/i);
    }
});
it("distinguishes a secure position that could be shared from a provisional rank", () => {
  for (const r of ranking()) {
    r.complete = r.rank_complete = false;
    if ("view" in r) {
      r.stages[0].complete = r.stages[0].rank_complete = false;
      r.stages[0].excluded = { unresolved: 2 };
    } else r.excluded = 2;
    r.rows[0].evidence!.ties_complete = false;
    r.rows[0].tied = null;
    for (const el of cards(r)) {
      expect(el).toHaveTextContent(/may share|could tie|can tie/i);
      expect(el).not.toHaveTextContent(/first place unconfirmed/i);
    }
  }
});

it("keeps verified ranks, the visible precision and the verified-only statistic in table graphics", () => {
  for (const r of open()) {
    const a = answerFor(r);
    const cells = evidence(
      r,
      undefined,
      undefined,
      undefined,
      a,
    ).grid.rows[0].join(" ");
    expect(cells).toMatch(/#1 verified.*Possible 1–6/s);
    expect(cells).toContain("Possible 20.9–23.0");
    const first = r.rows[0];
    const clone = { ...first, drill_index: 0 };
    expect(a.ranking?.partial?.mark(clone)).toMatch(
      /#1 verified.*Possible 1–6/s,
    );
    const partial = a.ranking!.partial!;
    expect(
      "reading" in partial && partial.reading(clone, a.measures[0].key),
    ).toContain("20.9–23.0");
    expect(a.ranking?.partial?.mark(structuredClone(clone))).toBeUndefined();
  }
  const [r] = open();
  const other = r.rows[1];
  other.evidence!.uncertain_measures = ["avg_pts"];
  other.evidence!.position_complete = other.evidence!.ties_complete = false;
  r.notes = ["Changed wording"];
  r.note_info = [{ code: "verified_values" }];
  const a = answerFor(r);
  const cells = evidence(
    r,
    undefined,
    undefined,
    undefined,
    a,
  ).grid.rows[1].join(" ");
  expect(cells).toMatch(/#2 verified.*Provisional/s);
  expect(cells).toMatch(/Verified 21.4/);
  r.note_info = [];
  expect(answerFor(r).ranking).toBeUndefined();
});

function supportingRange() {
  const [g, s] = open();
  const stage = s.request.stages[0];
  if (stage.kind !== "games") throw Error();
  for (const [row, i] of [
    [g.rows[0], 0],
    [g.rows[1], 1],
  ] as const)
    row.values = { avg_pts: row.answer_value, avg_ast: 5 - i };
  stage.measures!.push("avg_ast");
  s.columns.avg_ast = {
    label: "Assists per game",
    dimension: "ast",
    unit: "AST/G",
    precision: 2,
  };
  g.request.analysis = {
    version: "1",
    measures: ["avg_pts", "avg_ast"],
    rank_by: "avg_pts",
    minimums: [],
    having: [],
    within: [],
  };
  for (const [i, row] of s.rows.entries()) row.values.avg_ast = i ? 4 : null;
  for (const row of [g.rows[0], s.rows[0]]) {
    row.evidence!.uncertain_measures.push("avg_ast");
    row.evidence!.value_ranges.avg_ast = [4.25, 5];
  }
  return [g, s] as const;
}
it("keeps provisional ranks on their own metric when a second uncertain statistic is requested", () => {
  for (const r of supportingRange()) {
    const a = answerFor(r);
    expect(a.layout).toBe("ranking");
    expect(a.ranking?.chart).toBeUndefined();
    for (const target of cards(r)) {
      expect(target).toHaveTextContent(/Pat Moss.*20\.9–23\.0 PPG/);
      expect(target).toHaveTextContent(/4\.3–5\.0 APG/);
      expect(target).toHaveTextContent(/1–6/);
      expect(target).not.toHaveTextContent(/winner|leader confirmed/i);
    }
    expect(reportedCell(a, r.rows[0], "avg_ast")).toContain("4.3–5.0");
    const row = evidence(
      r,
      undefined,
      undefined,
      undefined,
      a,
    ).grid.rows[0].join(" ");
    expect(row).toContain("4.3–5.0");
    expect(row).toContain("20.9–23.0");
  }
});
it("rejects unsupported secondary estimates without losing the bounded primary measure", () => {
  for (const r of supportingRange()) {
    const e = r.rows[0].evidence!;
    e.value_ranges.avg_ast = [7, 2];
    for (const target of cards(r)) {
      expect(target).toHaveTextContent(/20\.9–23\.0 PPG/);
      expect(target).not.toHaveTextContent(/APG/);
    }
    e.verified_rank = 3;
    expect(answerFor(r).ranking).toBeUndefined();
  }
});
