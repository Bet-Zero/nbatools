import AnswerChart from "./AnswerChart";
import { report } from "../../lib/resultExport";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { pair } from "../../test/answerSamples";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import { answerFor } from "./answer";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
import type { SearchResult } from "../../api/study";

function partial() {
  const { game: g, study: s } = pair();
  const q = s.request.stages[0];
  if (q.kind !== "games") throw Error();
  delete q.period;
  delete g.request.period;
  g.request.group_by = q.by = ["player", "venue"];
  g.request.steps = q.steps = [{ stat: "minutes", min_value: 30 }];
  g.unit = "PPG";
  s.columns.avg_pts.unit = "PTS/G";
  for (const r of [g, s]) {
    r.complete = false;
    r.group_count = 4;
    r.has_more = true;
    r.page_size = 2;
  }
  delete g.membership_complete;
  g.excluded = 2;
  Object.assign(s.stages[0], {
    complete: false,
    groups: 4,
    excluded: { unresolved: 2 },
  });
  g.rows.forEach((row, i) => {
    row.group!.venue = i ? "away" : "home";
    row.label = row.player_name + " · " + row.group!.venue;
    delete row.evidence;
    const other = s.rows[1 - i];
    other.keys.venue = row.group!.venue;
    other.labels.venue = String(row.group!.venue);
    other.evidence = structuredClone(other.evidence);
    if (!i) {
      other.values.avg_pts = other.values.games = null;
      other.evidence.uncertain_measures = ["games", "avg_pts"];
      other.evidence.value_ranges = { avg_pts: [6.5, 7.25], games: [8, 9] };
    }
  });
  return [g, s] as const;
}
function cards(r: SearchResult, style = "Classic") {
  const el = render(
    "view" in r ? (
      <StudyHeadline result={r} wording="" style={style} />
    ) : (
      <GameHeadline result={r} style={style} />
    ),
  ).container;
  return [el, copyCard(el)];
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "shows the available subset by player and venue without inventing an order or a gap (%s)",
  (style) => {
    for (const r of partial()) {
      for (const el of cards(r, style)) {
        expect(el).toHaveTextContent(/North Park.*Home/i);
        expect(el).toHaveTextContent(/East Lake.*Road/i);
        expect(el).toHaveTextContent("PPG");
        expect(el).toHaveTextContent("30+ MIN");
        expect(el).toHaveTextContent("2025–26");
        expect(el).toHaveTextContent("6.3");
        expect(el).toHaveTextContent("view" in r ? /6.5–7.3/ : /7.3/);
        expect(el).toHaveTextContent(/partial|verified/i);
        expect(el).toHaveTextContent(/2 of 4/);
        expect(el).not.toHaveTextContent(
          /highest|more than|groups|winner|lead|trend/i,
        );
      }
      const a = answerFor(r);
      expect(a.gaps.size).toBe(0);
      expect(a.listing?.chart).toBeUndefined();
      expect(a.listing?.drills).toBeUndefined();
      const { grid, wording } = evidence(r, undefined, undefined, undefined, a);
      expect(wording).toMatch(/partial|verified/i);
      expect(grid.rows.flat().join(" ")).toContain(
        "view" in r ? "Possible 6.5–7.3" : "7.3",
      );
      expect(grid.rows.map((c) => c[0])).toContain("North Park · Home");
    }
  },
);
it("uses appearances when many players share one position and preserves position exclusions", () => {
  const [r] = partial();
  r.request.player_ids = [];
  r.request.steps = [];
  r.request.group_by = "position";
  r.excluded = 8;
  r.notes = ["One", "Two"];
  r.note_info = [
    { code: "excluded_conditions", count: 2 },
    { code: "excluded_group", count: 6, key: "position" },
  ];
  r.rows.forEach((row, i) => {
    const name = i ? "G-F" : "F";
    row.group = { position: name };
    row.label = name;
    row.player_name = null;
    row.player_id = null;
    row.sample.games = 2;
    row.sample.players = 3;
    row.game_ids = Array.from({ length: row.sample.performances }, (_, j) =>
      j % 2 ? "a" : "b",
    );
  });
  const a = answerFor(r);
  const el = cards(r)[0];
  expect(el).toHaveTextContent(/PTS per appearance by position/i);
  expect(el).not.toHaveTextContent(/per game|PPG/i);
  expect(el).toHaveTextContent(/appearances|player games/i);
  expect(el).toHaveTextContent(/6 without a verified position/);
  expect(el).toHaveTextContent(/G-F.*4.*6.3/);
  const grid = evidence(r, undefined, undefined, undefined, a).grid;
  expect(grid.columns[1].name).toMatch(/appearances/i);
  expect(grid.rows[0][1]).toContain("8");
  r.rows[0].game_ids[0] = "invented";
  expect(answerFor(r).listing).toBeUndefined();
});
it("does not trust mismatched axes, duplicated combinations, incomplete bounds or an unrelated identity", () => {
  for (const cause of ["duplicate", "range", "identity", "key", "page"]) {
    const [, r] = partial(),
      [x, y] = r.rows;
    if (cause === "duplicate") r.rows[0] = structuredClone(y);
    if (cause === "range") y.evidence.value_ranges.games = [10, 5];
    if (cause === "identity") x.keys.player = 54;
    if (cause === "key") x.keys.venue = "morning";
    if (cause === "page") r.offset = 7;
    expect(answerFor(r).listing, cause).toBeUndefined();
  }
});

import { ranking } from "../../test/rankSamples";
function fixtures() {
  const [g, s] = ranking("game");
  const q = s.request.stages[0];
  if (q.kind !== "games") throw Error();
  g.request.player_ids = q.player_ids = [203, 204];
  g.request.rank = null;
  delete q.rank;
  for (const r of [g, s]) {
    for (const row of r.rows) {
      row.rank = row.tied = null;
      row.evidence!.verified_rank = row.evidence!.verified_tied = null;
      row.performance = {
        season: "2025-26",
        game_date: "2025-12-03",
        game_id: String("sample" in row ? row.group!.game : row.keys.game),
        team_id: 1610612748,
        team_abbr: "MIA",
        opponent_team_id: 1610612749,
        opponent_team_abbr: "MIL",
        wl: "W",
      };
    }
  }
  return [g, s] as const;
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "renders a page of appearances with dates and sides instead of game IDs (%s)",
  (style) => {
    for (const r of fixtures()) {
      const a = answerFor(r);
      for (const el of cards(r, style)) {
        expect(el).toHaveTextContent(/Pat Moss.*Dec 3, 2025.*MIL.*48/);
        expect(el).toHaveTextContent(/Bonnie Foil.*47/);
        expect(el).not.toHaveTextContent(
          /002250|groups|winner|highest|first place|partial/i,
        );
      }
      const { grid } = evidence(r, undefined, undefined, undefined, a);
      expect(grid.rows[0].join(" ")).toMatch(/Moss.*MIL.*48/);
      expect(grid.rows.flat().join(" ")).not.toContain("002250");
      r.rows[0].performance!.game_id = "0022500053";
      expect(answerFor(r).observed).toBeUndefined();
    }
  },
);
it("keeps the true contributor apart from a pooled game and tests its ordering", () => {
  const [r] = fixtures();
  r.request.group_by = ["game"];
  r.identities = {
    players: [
      { id: 203, name: "Pat Moss" },
      { id: 204, name: "Bonnie Foil" },
    ],
    teams: [],
  };
  r.request.rank = "desc";
  r.request.calculation = "average";
  r.unit = "PPG";
  r.rows.forEach((row, i) => {
    row.group = { game: row.group!.game! };
    row.label = String(row.group.game);
    row.player_name = null;
    row.player_id = null;
    row.rank = i + 1;
    row.tied = 1;
    delete row.evidence;
    if (!i)
      Object.assign(row.performance!, {
        player_id: 203,
        player_name: "Pat Moss",
      });
    else {
      row.performance = null;
      row.sample.performances = row.sample.players = 2;
      row.sample.total = 94;
      row.game_ids.push(row.game_ids[0]);
    }
  });
  const a = answerFor(r);
  for (const card of cards(r)) {
    expect(card).toHaveTextContent(/highest/i);
    expect(card).toHaveTextContent(/Pat Moss.*MIL.*48/);
    expect(card).toHaveTextContent(/2 (players|appearances)/);
    expect(card).not.toHaveTextContent(/002250/);
  }
  expect(evidence(r, undefined, undefined, undefined, a).grid.rows[0][0]).toBe(
    "1",
  );
  r.request.rank = "asc";
  expect(answerFor(r).observed).toBeUndefined();
  r.request.rank = null;
  r.rows[0].rank = r.rows[1].rank = null;
  r.rows[0].performance!.player_id = 243;
  expect(answerFor(r).observed).toBeUndefined();
});

function matrix() {
  const [, s] = partial();
  s.complete = true;
  s.has_more = false;
  const q = s.request.stages[0];
  if (q.kind !== "games") throw Error();
  q.by = ["player", "outcome"];
  q.player_ids = [9];
  q.steps = [];
  q.grid = true;
  q.bands = [{ id: "interval", stat: "minutes", cuts: [30] }];
  q.subtotals = ["interval"];
  const cases = [
    ["< 30", "W", 1, 7],
    ["≥ 30", "W", 2, 32],
    ["All", "W", 3, 71 / 3],
    ["< 30", "L", 0, null],
    ["≥ 30", "L", 2, 17],
    ["All", "L", 2, 17],
  ] as const;
  s.rows = cases.map(([interval, outcome, games, avg_pts]) => {
    const x = structuredClone(s.rows[0]);
    x.keys = { player: 9, interval, outcome };
    x.labels = { player: "North Park", interval, outcome };
    x.context = { subtotal: interval === "All", empty: !games };
    x.values = {
      games,
      avg_pts,
      first_date: games ? "2025-11-01" : null,
      last_date: games ? "2025-11-02" : null,
    };
    x.club = games
      ? {
          team_id: 1610612738,
          team_abbr: "BOS",
          first_season: "2025-26",
          last_season: "2025-26",
        }
      : null;
    return x;
  });
  s.group_count = s.rows.length;
  Object.assign(s.stages[0], {
    complete: true,
    excluded: {},
    groups: s.rows.length,
    keys: ["player", "outcome", "interval"],
  });
  return s;
}
it.each(["Classic", "Comparison", "Context", "Minimal"])(
  "shows game buckets without folding in a subtotal or making an empty rate zero in %s",
  (style) => {
    const r = matrix();
    const a = answerFor(r);
    expect(a.observed?.art).toMatchObject({ team: "BOS", person: 9 });
    for (const card of cards(r, style)) {
      expect(card).toHaveTextContent("North Park");
      expect(card).toHaveTextContent(/PPG.*minutes/i);
      expect(card).toHaveTextContent(/Wins.*30\+.*32\.0/);
      expect(card).toHaveTextContent(/Losses.*30\+.*17\.0/);
      expect(card).not.toHaveTextContent(/23\.7|interval|groups|10 games/);
    }
    const { grid, wording } = evidence(r, undefined, undefined, undefined, a);
    expect(wording).toMatch(/minutes/i);
    expect(grid.rows).toHaveLength(6);
    expect(grid.rows[3].join(" ")).toMatch(/Losses.*< 30.*No games/);
    expect(grid.rows[2].join(" ")).toMatch(/Wins.*Subtotal.*23\.7/);
    expect(a.listing?.chart?.map((x) => x.drill).sort()).toEqual([0, 1, 4]);
  },
);
it("rejects conflicting empty and subtotal claims, including a column whose cuts have changed", () => {
  for (const bad of ["group", "empty", "subtotal", "cuts", "subject"]) {
    const r = matrix(),
      s = r.request.stages[0];
    if (s.kind !== "games") throw Error();
    if (bad === "group") r.rows[1].keys.interval = "< 30";
    if (bad === "empty") r.rows[3].values.avg_pts = 12;
    if (bad === "subtotal") r.rows[2].context.subtotal = false;
    if (bad === "cuts") s.bands![0].cuts[0] = 40;
    if (bad === "subject") r.rows[0].keys.player = 12;
    expect(answerFor(r).observed, bad).toBeUndefined();
  }
});

it("previews multiple players on a partial page with no unearned winner or subtotal in the card", () => {
  const r = matrix();
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  delete s.player_ids;
  const second = structuredClone(r.rows).map((row) => ({
    ...row,
    keys: { ...row.keys, player: 17 },
    labels: { ...row.labels, player: "Snow Hill" },
  }));
  r.rows.push(...second);
  r.group_count = r.stages[0].groups = 20;
  r.has_more = true;
  const a = answerFor(r);
  expect(a.listing?.chart).toBeUndefined();
  expect(a.tableOrder.cells).toBeUndefined();
  for (const card of cards(r)) {
    expect(card).toHaveTextContent(/North Park.*Snow Hill/);
    expect(card).toHaveTextContent(/4 of 20 rows · Subtotals/);
    expect(card).not.toHaveTextContent(/most|best|better|higher|rowss/i);
  }
});

it.each(["setting", "period", "selection", "combined"] as const)(
  "preserves the dated performance on both contracts when changing only %s",
  (mode) => {
    const [g, s] = fixtures(),
      q = s.request.stages[0];
    if (q.kind !== "games") throw Error();
    if (mode === "period" || mode === "combined")
      g.request.period = q.period = "Q4";
    if (mode === "setting" || mode === "combined") {
      g.request.group_by = q.by = ["player", "game", "venue"];
      for (const r of [g, s])
        for (const [i, x] of r.rows.entries()) {
          const setting = i ? "away" : "home";
          if ("sample" in x) x.group!.venue = setting;
          else x.keys.venue = x.labels.venue = setting;
        }
    }
    if (mode === "selection" || mode === "combined") {
      g.request.game_ids = q.game_ids = g.rows.flatMap((x) => x.game_ids);
    }
    for (const r of [g, s]) {
      const a = answerFor(r);
      expect(a.observed?.dated).toBe(true);
      for (const c of cards(r)) {
        expect(c).toHaveTextContent(/Moss.*Dec 3.*MIL.*48.*Foil.*47/);
        expect(c).not.toHaveTextContent(/002250|winner|highest|first place/i);
        if (g.request.period)
          expect(c).toHaveTextContent(
            /(4th quarter|Q4|fourth.quarter).*Full.game win/i,
          );
        if (mode === "setting" || mode === "combined")
          expect(c).toHaveTextContent(/Home.*Road/i);
      }
      const table = evidence(r, undefined, undefined, undefined, a).grid;
      expect(table.rows.flat().join(" ")).toMatch(/Moss.*MIL.*48/);
      expect(table.rows.flat().join(" ")).not.toMatch(/002250/);
    }
  },
);
it("checks a selected fixture, its participant and its attribution before ranking or listing", () => {
  for (const ranked of [true, false])
    for (const r of fixtures()) {
      const q = "view" in r ? r.request.stages[0] : r.request;
      if ("kind" in q && q.kind !== "games") throw Error();
      q.game_ids = ["0022500060", "0022500061"];
      if (ranked) {
        if ("kind" in q) q.rank = { order: "desc", column: "total_pts" };
        else q.rank = "desc";
        for (const [i, x] of r.rows.entries()) {
          x.rank = x.evidence!.verified_rank = i + 1;
          x.tied = x.evidence!.verified_tied = 1;
        }
        expect(answerFor(r).ranking?.game).toBe(true);
      }
      q.game_ids.pop();
      expect(answerFor(r).ranking).toBeUndefined();
      expect(answerFor(r).observed).toBeUndefined();
      q.game_ids.push("0022500061");
      r.rows[1].performance!.team_id = 1610612749;
      expect(answerFor(r).ranking).toBeUndefined();
      expect(answerFor(r).observed).toBeUndefined();
    }
});

it("attributes a ranking pooled by fixture to both selected clubs only for a shared game", () => {
  const [r] = fixtures();
  r.request.subject = "team";
  delete r.request.player_ids;
  r.request.team_ids = [1610612748, 1610612749];
  r.group_count = 2;
  r.has_more = false;
  r.request.group_by = ["game"];
  r.request.rank = "desc";
  r.request.limit = 2;
  r.rows.forEach((x, i) => {
    x.group = { game: x.group!.game! };
    x.label = String(x.group.game);
    x.player_name = x.player_id = null;
    x.rank = i + 1;
    x.tied = 1;
    delete x.evidence;
    x.sample.players = 0;
    x.sample.team_games = x.sample.performances = i ? 1 : 2;
    if (!i) {
      x.team_abbrs = ["MIL", "MIA"];
      x.game_ids.push(x.game_ids[0]);
      x.sample.wins = x.sample.losses = 1;
      x.performance = null;
      x.value = x.answer_value = x.sample.total = 223;
      x.sample.average = 111.5;
    } else {
      x.team_id = 1610612748;
      x.team_name = "Miami Heat";
      x.value = x.answer_value = x.sample.total = x.sample.average = 108;
    }
  });
  const a = answerFor(r);
  for (const card of cards(r)) {
    expect(card).toHaveTextContent(/MIL.*MIA.*223.*Miami Heat.*108/);
    expect(card).toHaveTextContent(
      /both.*selected teams|selected teams.*both/i,
    );
    expect(card).not.toHaveTextContent(
      /002250|players|two games|2 games · 223/i,
    );
  }
  const grid = evidence(r, undefined, undefined, undefined, a).grid;
  expect(grid.rows[0].join(" ")).toMatch(/MIL.*MIA.*223/);
  r.rows[0].team_abbrs = ["MIL", "TOR"];
  expect(answerFor(r).observed).toBeUndefined();
});

function appearances() {
  const [r] = partial();
  r.page_size = r.group_count = 2;
  r.has_more = false;
  r.request = {
    ...r.request,
    group_by: "team",
    player_ids: null,
    calculation: "rate",
    metric: "fg_pct",
    rank: "desc",
    limit: 2,
    include_ties: true,
    steps: [{ field: "role", value: "bench" }],
  };
  r.unit = "FG%";
  r.notes = ["Not all appearances are settled", "The order could change"];
  r.note_info = [
    { code: "excluded_conditions", count: 2 },
    { code: "provisional_order" },
  ];
  for (const [i, x] of r.rows.entries()) {
    const n = 1610612737 + i,
      label = i ? "BOS" : "ATL";
    const made = 15 - i;
    Object.assign(x, {
      value: made / 33,
      answer_value: made / 33,
      team_name: label,
      team_id: n,
      player_id: null,
      player_name: null,
      team_abbrs: [label],
      group: { team: n },
      label,
      game_ids: ["a", "a", "b", "a", "b"],
      rank: i + 1,
      tied: 1,
    });
    Object.assign(x.sample, {
      players: 4,
      performances: 5,
      games: 2,
      team_games: 2,
      total: null,
      average: made / 33,
      numerator: made,
      denominator: 33,
      totals: { fgm: made, fga: 33 },
    });
  }
  return r;
}
it.each(["Classic", "Minimal", "Comparison", "Context"])(
  "names the leading club in verified appearances with makes, attempts and an open order in %s",
  (style) => {
    const r = appearances();
    for (const card of cards(r, style)) {
      expect(card).toHaveTextContent(/ATL.*45.5%.*15\s*\/\s*33/i);
      expect(card).toHaveTextContent(/Bench/i);
      expect(card).toHaveTextContent(/appearances|player games/i);
      expect(card).toHaveTextContent(/provisional|unconfirmed/i);
      expect(card).toHaveTextContent(/2 unresolved|2 appearances/i);
      expect(card).toHaveTextContent(/no (attempt )?minimum/i);
      expect(card).not.toHaveTextContent(
        /first place confirmed|winner|led the|5 games|2025-26/i,
      );
    }
    const a = answerFor(r);
    expect(a.listing?.chart).toBeUndefined();
    const { grid, wording } = evidence(r, undefined, undefined, undefined, a);
    expect(grid.columns.map((k) => k.name).join(" ")).toMatch(
      /team.*appearances.*FG%/i,
    );
    expect(grid.rows[0].join(" ")).toMatch(/ATL.*45.5%.*15\s*\/\s*33/is);
    expect(wording).toMatch(/provisional/i);
  },
);
it.each(["venue", "role", "team"] as const)(
  "names the denominator of player averages grouped by %s",
  (k) => {
    const r = appearances();
    r.complete = true;
    r.excluded = 0;
    r.notes = [];
    r.note_info = [];
    r.request = {
      ...r.request,
      group_by: k,
      calculation: "average",
      metric: "ast",
      steps: [],
      rank: null,
      limit: undefined,
      include_ties: false,
    };
    r.unit = "APG";
    for (const [i, x] of r.rows.entries()) {
      if (k !== "team") {
        const label = (k === "role" ? ["bench", "starter"] : ["home", "away"])[
          i
        ];
        Object.assign(x, {
          team_name: null,
          team_id: null,
          group: { [k]: label },
          label,
          team_abbrs: ["ATL", "BOS"],
        });
      }
      const v = (12 - i) / 5;
      Object.assign(x, { rank: null, tied: null, value: v, answer_value: v });
      Object.assign(x.sample, {
        total: 12 - i,
        average: v,
        numerator: null,
        denominator: null,
        totals: { ast: 12 - i },
      });
    }
    const a = answerFor(r);
    expect(a.observed?.title("primary")).toMatch(/AST per appearance/i);
    expect(JSON.parse(report(r, "json")).display_unit).toBe(
      "AST per appearance",
    );
    expect(report(r, "csv")).toContain("AST per appearance");
    const chart = render(<AnswerChart answer={a} />).container;
    expect(chart).toHaveTextContent(/5 appearances/i);
    expect(chart).not.toHaveTextContent(/5 games/i);
    for (const card of cards(r)) {
      expect(card).toHaveTextContent(/AST per appearance/i);
      expect(card).toHaveTextContent("2.4");
      expect(card).not.toHaveTextContent(/APG|per game|5 games|provisional/i);
    }
    const { grid } = evidence(r, undefined, undefined, undefined, a);
    expect(grid.columns.map((k) => k.name).join(" ")).toMatch(
      /AST per appearance/i,
    );
  },
);
it.each(["rank", "scope", "keys", "credit", "counts"])(
  "rejects contradictions in pooled player evidence (%s)",
  (fault) => {
    const r = appearances(),
      x = r.rows[0];
    if (fault === "rank") x.rank = 2;
    if (fault === "scope") r.request.team_ids = [1610612748];
    if (fault === "keys") x.team_id = 1610612751;
    if (fault === "credit") x.sample.numerator = 14;
    if (fault === "counts") x.sample.games = 7;
    expect(answerFor(r).observed).toBeUndefined();
  },
);

it("keeps a single qualified team's aggregate in a single card and never asserts a zero from partial exclusions", () => {
  const r = appearances();
  r.request = {
    ...r.request,
    rank: null,
    limit: undefined,
    include_ties: false,
    team_ids: [1610612737],
  };
  r.rows = r.rows.slice(0, 1);
  r.group_count = 1;
  r.rows[0].rank = r.rows[0].tied = null;
  r.complete = true;
  r.excluded = 0;
  r.notes = [];
  r.note_info = [];
  for (const card of cards(r)) {
    expect(card).toHaveTextContent(
      /ATL.*Bench.*45.5%.*5 appearances.*2 games.*15 \/ 33/i,
    );
    expect(card).not.toHaveTextContent(/Breakdown|5 games/);
  }
  r.rows = [];
  r.group_count = 0;
  r.qualified = { ...r.qualified, performances: 0 };
  r.request.min_attempts = 100;
  r.complete = false;
  r.excluded = 3;
  for (const card of cards(r)) {
    expect(card).toHaveTextContent(
      /No confirmed qualifiers.*100.*attempts per player.*3 unresolved/i,
    );
    expect(card).not.toHaveTextContent(/0%|no players|0 games/i);
  }
  r.complete = true;
  r.excluded = 0;
  expect(cards(r)[0]).toHaveTextContent(/No qualifying appearances/i);
});

it("does not mistake a requested maximum for the size of a short field", () => {
  const r = appearances();
  r.request.limit = 5;
  for (const card of cards(r)) {
    expect(card).toHaveTextContent(/highest first/i);
    expect(card).toHaveTextContent(/2 returned/i);
    expect(card).not.toHaveTextContent(/Top 5 with ties/i);
  }
});
