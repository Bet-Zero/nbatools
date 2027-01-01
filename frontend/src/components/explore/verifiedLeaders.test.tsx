import type { GameRequest } from "../../api/search";
import { report } from "../../lib/resultExport";
import { fileRow } from "../../lib/exportEvidence";
import { expect, it } from "vitest";
import { render } from "@testing-library/react";
import { ranking } from "../../test/rankSamples";
import { answerFor } from "./answer";
import { copyCard } from "./snapshot";
import { GameHeadline } from "../results/patterns/GameAnswer";
import { evidence } from "./evidence";
import type { GameResult } from "../../api/search";

function open(
  metric: "triple_double" | "double_double" | "usg_pct" = "triple_double",
) {
  const [r] = ranking();
  delete r.membership_complete;
  delete r.rank_complete;
  delete r.additional_possible_groups;
  r.complete = false;
  r.excluded = 2;
  r.notes = ["Two games still under review.", "Order may change."];
  r.note_info = [
    { code: "excluded_conditions", count: 2 },
    { code: "provisional_order" },
  ];
  r.request = {
    ...r.request,
    metric,
    calculation: metric === "usg_pct" ? "rate" : "total",
    steps: [],
    group_by: "player",
  };
  r.unit = metric === "usg_pct" ? "USG%" : "DOUBLE DOUBLE";
  r.rows.forEach((x, i) => {
    delete x.evidence;
    x.game_ids = Array.from(
      { length: x.sample.performances },
      (_, j) => "g" + j,
    );
    x.value = x.answer_value = metric === "usg_pct" ? 38.31544 - i : 2 - i;
    x.sample.total = 2 - i;
    if (metric === "usg_pct") {
      x.sample.numerator = 38.31544 - i;
      x.sample.denominator = 100;
    }
  });
  return r;
}

it.each(["triple_double", "double_double"] as const)(
  "keeps an open %s total out of exact cells, sort keys and exports",
  (metric) => {
    const r = proved();
    r.request.metric = metric;
    const x = r.rows[0];
    Object.assign(x.evidence!, {
      sample_complete: false,
      uncertain_measures: ["primary"],
      value_ranges: { primary: [2, 3] },
    });
    x.sample.average = 1;
    x.sample.totals = { [metric]: 2 };
    const before = structuredClone(x);
    const snapshot = JSON.parse(report(r, "json")).result;
    for (const row of [snapshot.rows[0], fileRow(r, x)]) {
      expect(row).toMatchObject({
        value: null,
        answer_value: null,
        sample: { total: null, average: null, totals: { [metric]: 2 } },
        verified_only: { value: 2, answer_value: 2, total: 2, average: 1 },
        sample_basis: "Verified records only",
        evidence: { value_ranges: { primary: [2, 3] } },
      });
    }
    expect(snapshot.rows[1].value).toBe(1);
    const [headers, line] = report(r, "csv").split("\r\n");
    expect(headers).toContain('"primary_min","primary_max"');
    expect(headers).toContain('"verified_total"');
    expect(line).toContain('"No exact value"');
    expect(report(r, "txt")).toContain("No exact value");
    expect(x).toEqual(before);
  },
);
function both(r: GameResult, style = "Classic") {
  const card = render(<GameHeadline result={r} style={style} />).container;
  return [card, copyCard(card)];
}
it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "names the result on verified games without certifying the field in %s",
  (style) => {
    const r = open();
    const a = answerFor(r);
    expect(a.ranking?.partial?.confirmed).toBe(false);
    for (const el of both(r, style)) {
      expect(el).toHaveTextContent(/Pat Moss.*2 triple-doubles/i);
      expect(el).toHaveTextContent(/verified games/i);
      expect(el).toHaveTextContent(/provisional|first place unconfirmed/i);
      expect(el).not.toHaveTextContent(
        /led the league|only 2 games qualify|#1|Two games still/,
      );
    }
    const grid = evidence(r, undefined, undefined, undefined, a).grid;
    expect(grid.rows[0][0]).toMatch(/1.*verified/is);
    expect(a.rankedSamples).toBeUndefined();
  },
);
it("keeps the finding inside a valid limit and discloses omitted ties", () => {
  const r = open("double_double");
  r.request.limit = 2;
  r.has_more = false;
  for (const el of both(r)) {
    expect(el).toHaveTextContent(/Pat Moss.*2 double-doubles/i);
    expect(el).toHaveTextContent(
      /Top 2.*tie for 2nd may extend beyond the list/i,
    );
  }
});
it("keeps estimated rates in percent units at basketball precision", () => {
  for (const el of both(open("usg_pct"))) {
    expect(el).toHaveTextContent(/Pat Moss.*38\.3%.*USG%/i);
    expect(el).not.toHaveTextContent(/38\.32%|3,831/);
  }
});
it.each([
  "offset",
  "short",
  "gap",
  "reversed",
  "tie",
  "identity",
  "games",
  "missing",
  "duplicate",
  "contradiction",
  "generation",
])("withholds a lead for conflicting evidence · %s", (edit) => {
  const r = open();
  const [x, y] = r.rows;
  if (edit === "offset") r.offset = 2;
  if (edit === "short") r.rows.pop();
  if (edit === "gap") y.rank = 3;
  if (edit === "reversed") r.request.rank = "asc";
  if (edit === "tie") x.tied = 2;
  if (edit === "identity") x.player_id = 222;
  if (edit === "games") x.game_ids[1] = x.game_ids[0];
  if (edit === "missing") x.value = null;
  if (edit === "duplicate") r.rows[1] = { ...x };
  if (edit === "contradiction") r.rank_complete = true;
  if (edit === "generation") r.generation = "";
  expect(answerFor(r).ranking).toBeUndefined();
});

function proved() {
  const r = open();
  for (const x of r.rows)
    x.evidence = {
      sample_complete: true,
      uncertain_measures: [],
      eligibility_complete: true,
      membership_complete: true,
      position_complete: true,
      ties_complete: true,
      verified_rank: x.rank!,
      verified_tied: 1,
      rank_range: null,
      value_ranges: {},
    };
  return r;
}

it("names the secure event leader in the selected sample and retains field limitations", () => {
  const r = proved();
  r.request.steps = [{ wl: "W" }];
  r.request.limit = 2;
  r.has_more = false;
  for (const el of both(r)) {
    expect(el).toHaveTextContent(/First place confirmed/i);
    expect(el).toHaveTextContent(/Moss recorded 2 triple-doubles in wins/i);
    expect(el).toHaveTextContent(/2 unresolved/i);
    expect(el).not.toHaveTextContent(
      /cutoff ties may be omitted|may extend beyond the list|first place unconfirmed/i,
    );
  }
  const a = answerFor(r);
  expect(a.complete).toBe(false);
  expect(a.ranking?.partial?.confirmed).toBe(true);
  expect(a.rankedSamples).toBeUndefined();
  const rank = a.ranking;
  if (!rank || !("tableScope" in rank) || !("caption" in rank))
    throw Error("Missing ranked summary");
  for (const value of [rank.caption, rank.tableScope, rank.standalone]) {
    expect(value).toContain("Top 2");
    expect(value).not.toMatch(
      /cutoff ties may be omitted|may extend beyond the list/i,
    );
  }
  const grid = evidence(r, undefined, undefined, undefined, a).grid;
  expect(grid.rows[0][0]).not.toMatch(/verified|provisional/i);
});

it("shows the size of a proved zero-event tie across a page without certifying disputed appearances", () => {
  const r = proved();
  r.request.rank = "asc";
  for (const x of r.rows) {
    x.value = x.answer_value = x.sample.total = 0;
    x.rank = x.evidence!.verified_rank = 1;
    x.tied = x.evidence!.verified_tied = 5;
  }
  r.rows[0].evidence!.sample_complete = false;
  for (const el of both(r)) {
    expect(el).toHaveTextContent(/5 (players )?tied.*2 shown/i);
    expect(el).toHaveTextContent(/5 players (had|recorded) no triple-doubles/i);
    expect(el).toHaveTextContent(/2 verified games/i);
  }
  expect(answerFor(r).ranking?.partial?.confirmed).toBe(true);
  r.rows[0].evidence!.ties_complete = false;
  expect(answerFor(r).ranking?.partial?.confirmed).not.toBe(true);
});

it("keeps an established shared lead at a literal row limit and identifies an omitted joint leader", () => {
  const r = proved();
  r.request.limit = 1;
  r.has_more = false;
  r.rows = r.rows.slice(0, 1);
  const x = r.rows[0];
  x.tied = x.evidence!.verified_tied = 2;
  expect(answerFor(r).ranking?.partial?.confirmed).toBe(true);
  for (const card of both(r)) {
    expect(card).toHaveTextContent(/first place confirmed/i);
    expect(card).toHaveTextContent(/2 tied for first.*1 shown/i);
    expect(card).not.toHaveTextContent(
      /unconfirmed|ties may be omitted|may extend beyond the list/i,
    );
  }
  x.evidence!.ties_complete = false;
  expect(answerFor(r).ranking?.partial?.confirmed).toBe(false);
  x.evidence!.ties_complete = true;
  r.request.include_ties = true;
  expect(answerFor(r).ranking?.partial?.confirmed).not.toBe(true);
});

it("does not turn a secure position into a unique lead when another subject may tie", () => {
  const r = proved();
  r.rows[0].evidence!.ties_complete = false;
  const a = answerFor(r);
  expect(a.ranking?.partial?.confirmed).toBe(false);
  for (const el of both(r)) {
    expect(el).toHaveTextContent(/may share the lead/i);
    expect(el).not.toHaveTextContent(/first place confirmed/i);
  }
});

it("distinguishes secure totals from a secure position on a disputed sample", () => {
  const r = proved();
  for (const el of both(r))
    expect(el).toHaveTextContent("Shown values, ranks and ties are secure.");
  r.rows[1].evidence!.sample_complete = false;
  for (const el of both(r)) expect(el).not.toHaveTextContent("Shown values");
  r.rows[1].evidence!.sample_complete = true;
  r.rows[1].evidence!.uncertain_measures = ["primary"];
  expect(answerFor(r).ranking?.warning || "").not.toContain("Shown values");
});

it.each([
  ["desc", "Moss led qualifying players with 33.5 points per game."],
  ["asc", "Moss averaged the fewest points per game among qualifying"],
] as const)(
  "states the finding once a %s average leader is secure, even while the order is open",
  (order, sentence) => {
    const r = proved();
    Object.assign(r.request, { metric: "pts", calculation: "average" });
    r.request.rank = order;
    r.request.limit = 2;
    r.has_more = false;
    r.unit = "PTS/G";
    r.rows.forEach((x, i) => {
      const average = order === "desc" ? 33.5 - i : 33.5 + i;
      const total = average * x.sample.performances;
      x.value = x.answer_value = average;
      Object.assign(x.sample, { total, average, totals: { pts: total } });
    });
    expect(answerFor(r).ranking?.partial?.confirmed).toBe(true);
    for (const el of both(r)) {
      expect(el).toHaveTextContent(/First place confirmed/i);
      expect(el).toHaveTextContent(sentence);
    }
    r.rows[0].evidence!.verified_tied = 2;
    for (const el of both(r)) expect(el).not.toHaveTextContent(sentence);
  },
);
it.each(["desc", "asc"] as const)(
  "says which end of a %s single-game ranking is confirmed",
  (order) => {
    const [r] = ranking("game");
    delete r.membership_complete;
    delete r.rank_complete;
    delete r.additional_possible_groups;
    r.complete = false;
    r.excluded = 2;
    r.note_info = [
      { code: "excluded_conditions", count: 2 },
      { code: "provisional_order" },
    ];
    r.notes = ["Two games still under review.", "Order may change."];
    r.request.rank = order;
    if (order === "asc")
      r.rows.forEach((x, i) => {
        x.value = x.answer_value = x.sample.total = x.sample.average = 3 + i;
        x.sample.totals = { pts: 3 + i };
      });
    for (const el of both(r))
      expect(el).toHaveTextContent(
        order === "desc"
          ? /First place confirmed · Highest single game/i
          : /First place confirmed · Lowest single game/i,
      );
  },
);

function secured(steps: GameResult["request"]["steps"], metric = "pts") {
  const r = proved();
  Object.assign(r.request, { metric, calculation: "average", steps, limit: 2 });
  r.has_more = false;
  r.unit = metric === "plus_minus" ? "±/G" : "PTS/G";
  r.rows.forEach((x, i) => {
    const average = 33.5 - i;
    const total = average * x.sample.performances;
    x.value = x.answer_value = average;
    Object.assign(x.sample, { total, average, totals: { [metric]: total } });
  });
  return r;
}
it("never widens the sample of a secure leader in an open field", () => {
  const story = (...args: Parameters<typeof secured>) => {
    const { ranking: k } = answerFor(secured(...args));
    expect(k?.partial?.confirmed).toBe(true);
    return k?.story;
  };
  expect(story([])).toMatch(/led qualifying players with 33\.5 points/);
  expect(story([{ wl: "W" }])).toMatch(/points per game in wins/);
  expect(story([{ field: "role", value: "bench" }])).toMatch(/off the bench/);
  expect(story([{ field: "role", value: "bench" }, { wl: "W" }])).toMatch(
    /in wins off the bench/,
  );
  for (const steps of [[], [{ wl: "W" as const }]])
    for (const metric of ["pts", "margin", "opp_pts"]) {
      const dated = secured(steps, metric);
      dated.request.start_date = "2025-12-01";
      expect(answerFor(dated).ranking?.story).toMatch(
        steps.length
          ? /in wins since Dec 1, 2025\.$/
          : /[^s] since Dec 1, 2025\.$/,
      );
    }
  for (const metric of ["margin", "rest", "opp_pts"])
    expect(story([], metric) ?? "").not.toMatch(/Moss (led|averaged)/);
});

it.each(["desc", "asc"] as const)(
  "says a %s single-game mark is the league's, and for which seasons",
  (order) => {
    const [r] = ranking("game");
    r.request.rank = order;
    if (order === "asc")
      r.rows.forEach((x, i) => {
        x.value = x.answer_value = x.sample.total = x.sample.average = 3 + i;
      });
    const word = order === "desc" ? "most" : "fewest";
    expect(answerFor(r).ranking?.story).toMatch(
      new RegExp(
        "on Dec 3, 2025, the " +
          word +
          " by any player in the 2025–26 regular season\\.$",
      ),
    );
    r.request.end_season = "2026-27";
    expect(answerFor(r).ranking?.story ?? "").not.toMatch(
      /in the 2025–26 regular/,
    );
    delete r.request.end_season;
    r.request.steps = [{ venue: "home" }];
    expect(answerFor(r).ranking?.story).toMatch(/on Dec 3, 2025\.$/);
  },
);

it("keeps a proven top list when someone below it might still qualify", () => {
  const open = () => {
    const r = secured([{ venue: "away" }], "blk");
    Object.assign(r, {
      membership_complete: false,
      rank_complete: false,
      display_complete: true,
      additional_possible_groups: 1,
      possible_entrants: [],
    });
    r.note_info = [{ code: "excluded_conditions", count: 2 }];
    r.notes = ["Excluded 2 rows with unresolved appearances or conditions."];
    return r;
  };
  const { ranking: k } = answerFor(open());
  expect(k?.partial?.confirmed).toBe(true);
  expect(k?.story).toMatch(/most blocks per game in road games/);
  expect(k?.warning).toMatch(
    /1 other player could qualify outside these ranks.*are secure/,
  );
  expect(k?.warning).not.toMatch(/could enter/);
  // One shown row that can still fall off removes that assurance.
  for (const key of ["membership_complete", "ties_complete"] as const) {
    const r = open();
    r.rows[1].evidence![key] = false;
    expect(answerFor(r).ranking?.warning ?? "").not.toMatch(
      /could qualify outside|ranks and ties are secure/,
    );
  }
});

it("keeps the competition in a claim that spans seasons", () => {
  const [r] = ranking("game");
  r.request.season = "2015-16";
  r.request.end_season = "2025-26";
  for (const [type, name] of [
    ["Playoffs", "playoffs"],
    ["Regular Season", "regular season"],
  ] as const) {
    r.request.season_type = type;
    expect(answerFor(r).ranking?.story).toContain(
      "the most by any player during the " +
        name +
        " from 2015–16 through 2025–26.",
    );
  }
});
it.each([
  ["high", "desc", "the most by any player"],
  ["low", "asc", "the fewest by any player"],
  ["high", "asc", undefined],
  ["low", "desc", undefined],
] as const)(
  "calls a %s ranked %s a record only when it is one",
  (kind, order, record) => {
    const [r] = ranking("bench");
    Object.assign(r.request, { calculation: kind, rank: order, steps: [] });
    r.unit = "PTS";
    r.rows.forEach((x, i) => {
      x.value = x.answer_value = order === "asc" ? 8 + i : 48 - i;
      x.game_ids = Array.from(
        { length: x.sample.games! },
        (_, j) => "00225006" + i + j,
      );
      const [id] = x.game_ids;
      x.performance = {
        season: "2025-26",
        game_date: "2025-12-05",
        game_id: id,
        team_abbr: "MIA",
        opponent_team_abbr: "ORL",
        team_id: 1610612748,
        opponent_team_id: 1610612753,
        wl: "L",
        index: 0,
        matches: 1,
        calculation: kind,
        metric: "pts",
        value: x.value,
        player_id: x.player_id!,
        player_name: x.player_name!,
      };
    });
    const story = answerFor(r).ranking?.story;
    expect(story).toMatch(/^Pat Moss scored \d+ points in a loss .*ORL/);
    if (record)
      expect(story).toContain(record + " in the 2025–26 regular season.");
    else expect(story).not.toMatch(/by any player/);
  },
);
it("names a plus/minus of one in full", () => {
  const [r] = ranking("game");
  r.request.metric = "plus_minus";
  r.rows.forEach((x, i) => {
    x.value = x.answer_value = x.sample.total = x.sample.average = 1 - i;
  });
  expect(answerFor(r).ranking?.story).toContain("a +1 plus/minus on");
});

// A finding may be reworded. It may never outlive one of its conditions.
it.each(["pts", "ts_pct", "margin", "opp_pts", "plus_minus"])(
  "keeps every condition in a leading %s finding",
  (metric) => {
    const cases: [Partial<GameRequest>, RegExp][] = [
      [{ steps: [{ last: 10 }] }, /in their last 10 games/],
      [
        { steps: [{ venue: "away" }, { last: 10 }] },
        /in their last 10 road games/,
      ],
      [{ steps: [{ last: 10 }, { wl: "W" }] }, /in the selected games/],
      [
        { steps: [{ wl: "W" }], start_date: "2025-12-01" },
        /in wins since Dec 1, 2025/,
      ],
      [
        { steps: [], start_date: "2025-12-01", end_date: "2025-12-31" },
        /during December 2025/,
      ],
      [
        {
          steps: [{ field: "role", value: "bench" }],
          opponent_ids: [1610612738],
        },
        /against .*off the bench/,
      ],
      [{ steps: [{ field: "rookie", value: "yes" }] }, /rookie/],
    ];
    for (const complete of [true, false])
      for (const [scope, words] of cases) {
        const [r] = ranking();
        Object.assign(r.request, { metric, calculation: "average" }, scope);
        const { ranking: k } = answerFor(
          complete
            ? r
            : Object.assign(secured([], metric), {
                request: { ...secured([], metric).request, ...scope },
              }),
        );
        expect(k?.story).toMatch(words);
      }
  },
);

it("keeps the people and conditions of a selected field", () => {
  const story = (n: number, scope: Partial<GameRequest>) => {
    const [r] = ranking();
    // The third and fourth players repeat the second at lower ranks.
    for (let i = 2; i < n; i++) {
      const x = structuredClone(r.rows[1]);
      const value = Number(x.value) - i;
      Object.assign(x, {
        player_id: 203 + i,
        player_name: ["Cy Lane", "Al Dunn"][i - 2],
        rank: i + 1,
        value,
        answer_value: value,
        sample: { ...x.sample, average: value, total: value * 8 },
        drill_index: i,
        group: { player: 203 + i },
        evidence: { ...x.evidence!, verified_rank: i + 1 },
      });
      if (x.line) x.line.pts = value;
      r.rows.push(x);
    }
    Object.assign(r, { group_count: n, page_size: 25, has_more: false });
    Object.assign(
      r.request,
      { steps: [], player_ids: [203, 204, 205, 206].slice(0, n) },
      scope,
    );
    return answerFor(r).ranking?.story;
  };
  const road = { steps: [{ venue: "away" as const }] };
  expect(story(4, road)).toMatch(/in road games among the selected players\.$/);
  expect(story(4, { ...road, metric: "margin" })).toMatch(
    /^Across the selected players, Moss’s team .* in road games\.$/,
  );
  expect(story(2, road)).toMatch(/in road games, ahead of Bonnie Foil/);
});
