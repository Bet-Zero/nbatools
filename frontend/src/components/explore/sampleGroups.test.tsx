import { validBandKeys } from "../../api/searchEvidence";
import StudyAnswer from "../study/StudyAnswer";

import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { solo } from "../../test/answerSamples";
import { answerFor } from "./answer";
import { copyCard } from "./snapshot";
import StudyHeadline from "./StudyHeadline";
import { evidence } from "./evidence";
function frames(ranked = false) {
  const { study: r, s } = solo(false, false);
  s.window = ranked
    ? { mode: "rolling", size: 8 }
    : { mode: "running", max_age: 24 };
  const x = r.rows[0];
  x.keys.window = x.labels.window = "0022500919";
  x.context = { window_start: "2025-12-04", window_end: "2026-01-19" };
  x.values.slots = 8;
  r.stages[0].keys = ["player", "window"];
  if (ranked) {
    x.rank = x.tied = 1;
    x.context.window_size = "8 of 8";
    r.stages[0].rank_complete = r.rank_complete = true;
    s.rank = { column: "avg_pts", order: "desc", top: 1 };
    Object.assign(x.evidence, {
      verified_rank: 1,
      verified_tied: 1,
      position_complete: true,
      ties_complete: true,
    });
  } else {
    r.group_count = r.stages[0].groups = 72;
    r.page_size = 1;
    r.has_more = true;
  }
  return r;
}
it.each(["Classic", "Comparison", "Minimal", "Context"])(
  "identifies dated samples without exposing endpoint game IDs · %s",
  (style) => {
    for (const ranked of [true, false]) {
      const r = frames(ranked);
      const a = answerFor(r);
      expect(a.layout).toBe("field");
      const el = render(
        <StudyHeadline result={r} style={style} wording="unused" />,
      ).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent(/North Park/);
        expect(card).toHaveTextContent("PPG");
        expect(card).toHaveTextContent(/7\.3/);
        expect(card).toHaveTextContent(
          ranked ? /highest.*8.game/i : /age 24 or younger on game day/i,
        );
        expect(card).toHaveTextContent("Jan 19, 2026");
        expect(card).toHaveTextContent("2025–26 regular season");
        expect(card).not.toHaveTextContent(
          /0022500919|undefined|ranked ·|clock positions|stages/i,
        );
      }
      const file = evidence(r, undefined, undefined, undefined, a);
      expect(file.grid.rows[0].join(" ")).toContain("Jan 19, 2026");
      expect(file.grid.rows[0].join(" ")).not.toContain("0022500919");
    }
  },
);
it("does not turn conflicting samples or an omitted tie into a definite best stretch", () => {
  const r = frames(true),
    x = r.rows[0];
  x.values.games = 3;
  expect(answerFor(r).field).toBeUndefined();
  x.values.games = 8;
  x.context.window_end = "2025-12-20";
  expect(answerFor(r).field).toBeUndefined();
  x.context.window_end = "2026-01-19";
  x.evidence.verified_tied = x.tied = 2;
  expect(answerFor(r).field?.lead).toBeFalsy();
});
it("reads distributions as disjoint samples and keeps the entire denominator", () => {
  const { study: r, s } = solo(false, false);
  s.measures = ["games"];
  delete r.columns.avg_pts;
  s.bands = [{ id: "line", stat: "reb", cuts: [4, 7] }];
  r.stages[0].keys = ["player", "line"];
  r.group_count = r.stages[0].groups = 3;
  r.rows = ["< 4", "4 to < 7", "≥ 7"].map((l, i) => {
    const x = structuredClone(r.rows[0]);
    delete x.values.avg_pts;
    x.values.games = i + 2;
    x.labels.line = x.keys.line = l;
    return x;
  });
  const a = answerFor(r);
  expect(a.field?.caption).toBe("REB");
  r.stages[0].excluded = {};
  const distribution = answerFor(r);
  expect(distribution.field?.caption).toBe("REB");
  expect(distribution.observed).toBeUndefined();
  expect(a.field?.chart).toBe(true);
  expect(a.field?.standalone).toMatch(/9 games/i);
  const el = render(<StudyHeadline result={r} wording="unused" />).container;
  for (const card of [el, copyCard(el)]) {
    expect(card).toHaveTextContent(/North Park.*rebounds/i);
    expect(card).toHaveTextContent(/4–6.*3/);
    expect(card).toHaveTextContent(/7\+.*4/);
  }
  for (const row of r.rows) row.labels.line = "New display title";
  expect(answerFor(r).field?.standalone).toMatch(/9 games/);
  const wire = structuredClone(r);
  const band = { cuts: [4, 7], keys: ["low", "middle", "high"] };
  wire.stages[0].band_keys = { line: band };
  for (const [i, row] of wire.rows.entries()) row.keys.line = band.keys[i];
  expect(validBandKeys(s, undefined)).toBe(true);
  expect(validBandKeys(s, wire.stages[0].band_keys)).toBe(true);
  for (const keys of [
    ["zero", "high"],
    ["one", "two", "All"],
    ["low", "low", "high"],
  ]) {
    expect(validBandKeys(s, { line: { cuts: band.cuts, keys } })).toBe(false);
  }
  expect(validBandKeys(s, { fake: band })).toBe(false);
  const next = answerFor(wire);
  expect(next.field?.standalone).toEqual(a.field?.standalone);
  const grid = evidence(wire, undefined, undefined, undefined, next).grid;
  expect(grid.rows[1].join(" ")).toMatch(/4–6.*3/);
  const cut = structuredClone(wire);
  const summary = cut.stages[0];
  summary.inputs = summary.groups = cut.group_count = 2;
  cut.rows.shift();
  const short = answerFor(cut);
  expect(short.field?.standalone).toMatch(
    /7 games.*[Nn]one with under 4 rebounds/,
  );
  for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
    const el = render(
      <StudyHeadline result={cut} style={style} wording="" />,
    ).container;
    for (const node of [el, copyCard(el)])
      expect(node).toHaveTextContent(/7 games.*[Nn]one with under 4 rebounds/);
  }
  summary.inputs = 3;
  expect(answerFor(cut).field?.standalone ?? "").not.toMatch(/None with/);
  summary.inputs = 2;
  const singleton = structuredClone(cut);
  const base = singleton.request.stages[0];
  if (base.kind !== "games") throw Error();
  base.bands![0].cuts = [1, 2];
  singleton.stages[0].band_keys!.line.cuts = [1, 2];
  singleton.rows[0].keys.line = "low";
  expect(answerFor(singleton).field?.standalone).toContain(
    "None with 1 rebound",
  );
  expect(answerFor(singleton).field?.standalone).not.toContain("1 rebounds");
  const one = structuredClone(cut);
  one.rows = one.rows.slice(-1);
  one.group_count = one.stages[0].groups = one.stages[0].inputs = 1;
  expect(answerFor(one).field?.standalone).toContain(
    "7+ rebounds in all 4 games",
  );
  summary.excluded.minimum_or_keys = 1;
  expect(answerFor(cut).field?.standalone ?? "").not.toMatch(/None with under/);
  summary.excluded = {};
  cut.group_count = summary.groups = 3;
  cut.has_more = true;
  expect(answerFor(cut).field?.standalone ?? "").not.toMatch(/None with under/);
  band.cuts[0] = 3;
  expect(validBandKeys(s, wire.stages[0].band_keys)).toBe(false);
  expect(answerFor(wire).field).toBeUndefined();
  band.cuts[0] = 4;
  band.keys[1] = "low";
  expect(answerFor(wire).field).toBeUndefined();
  r.rows[1].keys.line = "< 4";
  expect(answerFor(r).field).toBeUndefined();
});

it("keeps the requested field and actual dates on tied overlapping stretches", () => {
  const r = frames(true);
  const q = r.request.stages[0];
  if (q.kind !== "games") throw Error();
  Object.assign(r.stages[0], { excluded: {}, notes: [] });
  Object.assign(r, {
    unmatched: {},
    possible_entrants: [],
    withheld: [],
    additional_possible_groups: 0,
  });
  q.player_ids = [9, 2];
  r.identities = {
    players: [
      { id: 9, name: "North Park" },
      { id: 2, name: "East Lake" },
    ],
    teams: [],
  };
  delete q.rank!.top;
  const x = r.rows[0];
  x.club = {
    team_id: 1610612743,
    team_abbr: "DEN",
    first_season: "2025-26",
    last_season: "2025-26",
  };
  x.tied = x.evidence.verified_tied = 2;
  const y = structuredClone(x);
  y.labels.window = y.keys.window = "0022500920";
  y.values.last_date = y.context.window_end = "2026-01-21";
  y.values.first_date = y.context.window_start = "2025-12-07";
  r.rows.push(y);
  r.group_count = r.stages[0].groups = 2;
  const a = answerFor(r);
  expect(a.ranking?.tied).toBe(2);
  expect(a.ranking?.entry?.subject).toBe("Player · Stretch");
  expect(a.ranking?.standalone).toMatch(/8.game.*North Park and East Lake/);
  const file = evidence(r, undefined, undefined, undefined, a);
  expect(file.grid.rows[1].join(" ")).toContain("Jan 21, 2026");
  const table = render(
    <StudyAnswer
      result={r}
      answer={a}
      tools={() => null}
      onOpen={() => {}}
      onPage={() => {}}
    />,
  ).container.querySelector("table");
  expect(table).toHaveTextContent("Player · Stretch");
  expect(table).not.toHaveTextContent(/window start|window end/);
  const el = render(<StudyHeadline result={r} wording="" />).container;
  for (const v of [el, copyCard(el)]) {
    expect(v).toHaveTextContent(
      /2 tied.*North Park.*Jan 19.*North Park.*Jan 21/i,
    );
    expect(v).toHaveTextContent(/overlap/i);
    expect(v).not.toHaveTextContent(/window|0022500920|stages/i);
  }
  y.context.window_end = "2026-01-20";
  expect(answerFor(r).ranking).toBeUndefined();
});

function stretches(ranked = false) {
  const data = frames(ranked);
  const q = data.request.stages[0];
  if (q.kind !== "games") throw Error();
  q.window = { mode: "rolling", size: 8 };
  q.measures = ["avg_pts", "avg_ast"];
  const x = data.rows[0];
  x.values.avg_ast = 4.75;
  data.columns.avg_ast = {
    label: "Assists",
    unit: "AST/G",
    precision: 2,
    dimension: "ast",
  };
  return { data, q, x };
}
it.each([true, false])(
  "keeps the clock and the subset distinct on grouped stretches, ranked=%s",
  (ranked) => {
    const { data: r, q, x } = stretches(ranked);
    q.by = ["player", "venue"];
    r.stages[0].keys = [...q.by, "window"];
    x.keys.venue = x.labels.venue = "away";
    x.values.games = 1;
    x.values.first_date = x.values.last_date;
    x.values.avg_pts = 42;
    x.values.avg_ast = 5;
    const a = answerFor(r);
    expect(a.layout).toBe("field");
    for (const style of ["Classic", "Minimal", "Comparison", "Context"]) {
      const el = render(
        <StudyHeadline result={r} wording="" style={style} />,
      ).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent(/Road/i);
        expect(card).toHaveTextContent(/Dec 4.*Jan 19/);
        expect(card).toHaveTextContent(/8.game/i);
        expect(card).toHaveTextContent(/42\.0/);
        expect(card).toHaveTextContent("2025–26 regular season");
        if (ranked) expect(card).toHaveTextContent(/1 game(?!s)/);
        expect(card).toHaveTextContent(/5\.0/);
        expect(card).not.toHaveTextContent(/0022500919|2025-12-04|window end/i);
      }
    }
    const row = evidence(
      r,
      undefined,
      undefined,
      undefined,
      a,
    ).grid.rows[0].join(" ");
    expect(row).toMatch(/Dec 4.*Jan 19/);
    expect(row).not.toContain("0022500919");
    x.context.window_end = "2026-01-15";
    expect(answerFor(r).field).toBeUndefined();
    x.context.window_end = "2026-01-19";
    x.keys.venue = "unknown";
    expect(answerFor(r).field).toBeUndefined();
  },
);
it("retains period denominators and additional requested credits on a partial window page", () => {
  const { data: r, q } = stretches();
  q.period = r.stages[0].period = "Q4";
  r.columns.avg_pts.unit = "PTS/Q";
  r.columns.avg_ast.unit = "AST/Q";
  const card = render(<StudyHeadline result={r} wording="" />).container;
  for (const el of [card, copyCard(card)]) {
    expect(el).toHaveTextContent(/Q4|fourth quarter|4th quarter/i);
    expect(el).toHaveTextContent(/Dec 4.*Jan 19/);
    expect(el).toHaveTextContent(/7\.3.*4\.8/);
    expect(el).not.toHaveTextContent(/PPG|APG|0022500919/);
  }
});
it("shows actual running endpoints on the current page, never the latest overall from a prefix", () => {
  const { data: r, q, x } = stretches();
  q.window = { mode: "running", max_age: 29 };
  r.page_size = 5;
  r.rows = Array.from({ length: 5 }, (_, i) => {
    const y = structuredClone(x);
    y.keys.window = "002250092" + i;
    y.values.games = y.values.slots = 8 + i;
    y.values.avg_pts = 21.25 + i / 100;
    y.values.avg_ast = 4.28 + i / 200;
    y.values.last_date = y.context.window_end = "2026-01-" + (19 + i);
    return y;
  }).reverse();
  const a = answerFor(r);
  const el = render(<StudyHeadline result={r} wording="" />).container;
  for (const card of [el, copyCard(el)]) {
    expect(card).toHaveTextContent(/Jan 19.*Jan 23/);
    expect(card).toHaveTextContent(/on this page/i);
    expect(card).toHaveTextContent(/2 dates shown here/i);
    expect(card).toHaveTextContent(/table shows 5 of 72 dates.*Jan 19/i);
    expect(card).toHaveTextContent(/more dates available/i);
    expect(card).toHaveTextContent(/PPG.*APG/);
    expect(card).toHaveTextContent(/21\.3.*4\.3/);
    expect(card).not.toHaveTextContent(/21\.2\d|4\.2\d/);
    expect(card).not.toHaveTextContent(/latest|002250092/);
  }
  expect(a.field!.points[0].x.row).toBe(r.rows[4]);
  const last = structuredClone(r);
  last.offset = 71;
  last.rows = [last.rows[0]];
  last.has_more = false;
  const single = render(<StudyHeadline result={last} wording="" />).container;
  expect(single).toHaveTextContent(/Row 72 of 72 dates/i);
  expect(single).not.toHaveTextContent(/72–72|overall|season average/i);
  expect(el).toHaveTextContent(/running PPG and APG/i);
  expect(el).not.toHaveTextContent(/through each date/i);
  expect(el).toHaveTextContent(/age 29 or younger on game day/i);
});

it("counts rows, never dates, for a running range split with two rows ending on one day", () => {
  const { data: r, q, x } = stretches();
  q.window = { mode: "running", max_age: 29 };
  q.bands = [{ id: "x", stat: "pts", cuts: [5] }];
  r.stages[0].keys = ["player", "x", "window"];
  r.page_size = 5;
  r.rows = Array.from({ length: 5 }, (_, i) => {
    const y = structuredClone(x);
    y.keys.window = "002250092" + Math.floor(i / 2);
    y.keys.x = y.labels.x = i % 2 ? "≥ 5" : "< 5";
    y.values.games = 4 + Math.floor(i / 2);
    y.values.avg_pts = i % 2 ? 12.1 : 3;
    y.values.slots = 8 + i;
    y.values.last_date = y.context.window_end =
      "2026-01-" + (19 + Math.floor(i / 2));
    return y;
  });
  const a = answerFor(r);
  expect(a.field?.key).toBe("sample");
  const el = render(<StudyHeadline result={r} wording="" />).container;
  for (const card of [el, copyCard(el)]) {
    expect(card).toHaveTextContent(/scoring range.*end date/i);
    expect(card).toHaveTextContent(/under 5 PTS.*5\+ PTS/i);
    expect(card).toHaveTextContent(/of 72 samples/);
    expect(card).not.toHaveTextContent(/72 dates/);
  }
  // A later page can contain only one range, without implying the
  // absent range was empty or that a cumulative cutoff is season-final.
  r.rows = r.rows.filter((x) => x.keys.x === "< 5");
  r.offset = 69;
  r.has_more = false;
  for (const style of ["Classic", "Context", "Minimal", "Comparison"]) {
    const card = render(
      <StudyHeadline result={r} style={style} wording="" />,
    ).container;
    for (const v of [card, copyCard(card)]) {
      expect(v).toHaveTextContent(
        /Rows 70–72 of 72 samples.*Under 5 PTS.*Jan 19/i,
      );
      expect(v).toHaveTextContent(/one split on this page/i);
      expect(v).toHaveTextContent(/Ranges.*Under 5.*5\+ PTS/i);
      expect(v).not.toHaveTextContent(/no 5|0 games|72 dates/i);
    }
  }
});
it("selects dated splits by the latest common cutoff on this page, never by repeated opening rows", () => {
  const { data: r, q, x } = stretches();
  q.window = { mode: "running", min_age: 25 };
  q.by = ["player", "venue"];
  r.stages[0].keys = [...q.by, "window"];
  r.offset = r.page_size = 6;
  r.rows = [0, 1, 2, 3, 1, 2].map((day, i) => {
    const y = structuredClone(x);
    y.keys.venue = y.labels.venue = i < 4 ? "away" : "home";
    y.keys.window = "002250092" + day;
    y.values.slots = 8 + day;
    y.values.games = i < 4 ? 6 : 2 + day;
    y.values.avg_pts = i < 4 ? 21 : 20 + day;
    y.values.last_date = "2026-01-19";
    y.context.window_end = "2026-01-" + (19 + day);
    return y;
  });
  const original = r.rows.map((y) => y.keys);
  const check = (yes: RegExp, no: RegExp) => {
    for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
      const el = render(
        <StudyHeadline result={r} style={style} wording="" />,
      ).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent(yes);
        expect(card).not.toHaveTextContent(no);
        expect(card).toHaveTextContent(/of 72 samples/i);
        expect(card).toHaveTextContent(/Through · This page.*GP/i);
        expect(card).not.toHaveTextContent(/72 dates|002250092/);
      }
    }
    expect(
      evidence(r, undefined, undefined, undefined, answerFor(r)).grid.rows,
    ).toHaveLength(r.rows.length);
  };
  check(
    /Road.*Jan 21.*Home.*Jan 21.*shared date on this page/i,
    /Jan 19|Jan 22/,
  );
  expect(r.rows.map((y) => y.keys)).toEqual(original);
  r.rows[4].context.window_end = "2026-02-05";
  r.rows[5].context.window_end = "2026-02-06";
  check(/Jan 22.*Feb 6.*different dates/i, /shared date|Jan 19/i);
  r.page_size = r.offset = 4;
  r.rows.length = 4;
  r.rows.reverse();
  check(
    /Jan 19.*Jan 22.*one split on this page/i,
    /Jan 20|Home|no qualifying|latest overall/i,
  );
});

function groupedStretches(ranked: boolean, bands: boolean) {
  const { data: r, q, x } = stretches(ranked);
  q.player_ids = [9, 2];
  r.identities = {
    players: [
      { id: 9, name: "North Park" },
      { id: 2, name: "East Lake" },
    ],
    teams: [],
  };
  r.group_count = r.stages[0].groups = r.page_size = 2;
  Object.assign(r.stages[0], { excluded: {}, notes: [] });
  Object.assign(r, {
    has_more: false,
    unmatched: {},
    possible_entrants: [],
    withheld: [],
    additional_possible_groups: 0,
  });
  if (ranked) {
    delete q.rank!.top;
    x.tied = x.evidence.verified_tied = 2;
  }
  if (bands) {
    q.bands = [{ id: "x", stat: "pts", cuts: [5] }];
    r.stages[0].keys = ["player", "x", "window"];
    x.keys.x = x.labels.x = "≥ 5";
    Object.assign(x.values, {
      games: 2,
      first_date: "2025-12-20",
      last_date: "2025-12-28",
    });
  }
  const y = structuredClone(x);
  y.keys.window = y.labels.window = "0022500920";
  y.context.window_end = "2026-01-25";
  y.context.window_start = "2025-12-07";
  if (!ranked) {
    y.keys.player = 2;
    y.labels.player = "East Lake";
    y.values.avg_ast = 11;
  }
  if (!bands) {
    y.values.first_date = y.context.window_start;
    y.values.last_date = y.context.window_end;
  }
  r.rows.push(y);
  return r;
}
it.each([true, false])(
  "keeps overlapping dates and the contributing subset on an unfamiliar field · ranked=%s",
  (ranked) => {
    const r = groupedStretches(ranked, true);
    const a = answerFor(r);
    expect(a.layout).toBe(ranked ? "ranking" : "listing");
    for (const style of ["Classic", "Comparison", "Minimal", "Context"]) {
      const { container } = render(
        <StudyHeadline result={r} style={style} wording="" />,
      );
      for (const el of [container, copyCard(container)]) {
        expect(el).toHaveTextContent(/8.game/i);
        expect(el).toHaveTextContent(/5\+ PTS.*Dec 4.*Jan 19/);
        expect(el).toHaveTextContent(/Dec 7.*Jan 25/);
        expect(el).toHaveTextContent(/7\.3/);
        expect(el).not.toHaveTextContent(/00225009|clock positions|· 2 groups/);
        if (ranked) expect(el).toHaveTextContent(/2 games.*4\.8 APG/);
        else expect(el).toHaveTextContent(/East Lake/);
      }
    }
    const grid = evidence(r, undefined, undefined, undefined, a).grid;
    expect(grid.rows[1].join(" ")).toMatch(/Dec 7.*Jan 25/);
    expect(grid.rows.flat().join(" ")).not.toContain("8 of 8");
    expect(grid.columns.map((c) => c.name)).not.toContain("Appearances");
    if (ranked) {
      expect(a.ranking?.chart?.[0].label).toMatch(/Dec 4.*Jan 19.*2 games/);
      expect(grid.columns.map((c) => c.name)).toContain("First counted");
    } else expect(grid.columns.map((c) => c.name)).toContain("Counted dates");
    expect(grid.rows.flat().join(" ")).not.toContain("002250");
    for (const bad of ["id", "dates", "band", "slots"]) {
      const f = structuredClone(r),
        y = f.rows[1];
      if (bad === "id") y.keys.player = 876;
      if (bad === "dates") y.context.window_end = "2025-12-22";
      if (bad === "band") y.keys.x = "unknown";
      if (bad === "slots") y.values.slots = 7;
      const b = answerFor(f);
      expect(b.observed, bad).toBeUndefined();
      expect(b.ranking, bad).toBeUndefined();
    }
  },
);
it("uses named samples and full clock bounds without a ranking or a scoring band", () => {
  const r = groupedStretches(false, false);
  const a = answerFor(r);
  expect(
    a.observed
      ?.preview(2)
      .map((x) => x.label)
      .join(" "),
  ).toMatch(/North Park.*Dec 4.*Jan 19.*East Lake.*Dec 7.*Jan 25/);
  expect(a.listing?.standalone).toMatch(/8.game/i);
  const grid = evidence(r, undefined, undefined, undefined, a).grid;
  expect(grid.columns.map((c) => c.name)).not.toContain("First / last");
  expect(
    grid.rows
      .flat()
      .join(" ")
      .match(/Jan 19/g),
  ).toHaveLength(1);
});

function cutsBoard(shape: "venue" | "two" | "period" | "band", ranked = true) {
  const r = groupedStretches(ranked, true);
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  delete s.window;
  delete r.columns.slots;
  if (shape === "two")
    s.bands!.push({ id: "board_mix", stat: "reb", cuts: [3, 7] });
  if (shape === "venue") s.by = ["player", "venue"];
  if (shape === "period") {
    delete s.bands;
    s.by = ["player", "outcome", "period_result"];
  }
  if (shape === "period" || shape === "band") {
    s.period = "Q3";
    r.columns.avg_pts.unit = "PTS/Q3";
    r.columns.avg_ast.unit = "AST/Q3";
  }
  r.stages[0].keys = [...s.by!, ...(s.bands ?? []).map((b) => b.id)];
  for (const [i, x] of r.rows.entries()) {
    delete x.values.slots;
    delete x.keys.window;
    delete x.labels.window;
    x.context = {};
    if (shape === "two")
      x.keys.board_mix = x.labels.board_mix = i ? "≥ 7" : "3 to < 7";
    if (shape === "venue") x.keys.venue = x.labels.venue = i ? "home" : "away";
    if (shape === "period") {
      delete x.keys.x;
      delete x.labels.x;
      x.keys.outcome = x.labels.outcome = i ? "L" : "W";
      x.keys.period_result = x.labels.period_result = i ? "W" : "T";
    }
    x.keys.player = i ? 2 : 9;
    x.labels.player = i ? "East Lake" : "North Park";
  }
  return r;
}
it.each(["venue", "two", "period", "band"] as const)(
  "keeps every dimension of a ranked split · %s",
  (shape) => {
    const r = cutsBoard(shape);
    const a = answerFor(r);
    expect(a.layout).toBe("ranking");
    const both = a
      .ranking!.entries.map((e) => e.basis)
      .join(" ")
      .replace(/\s+/g, " ");
    if (shape === "two")
      expect(both).toMatch(/5\+ PTS.*3–6 REB.*5\+ PTS.*7\+ REB/);
    if (shape === "venue") expect(both).toMatch(/Road.*5\+ PTS.*Home.*5\+ PTS/);
    if (shape === "period")
      expect(both).toMatch(/Q3 tied.*Final W.*Q3 won.*Final L/);
    if (shape === "band") expect(both).toContain("5+ PTS");
    const grid = evidence(r, undefined, undefined, undefined, a).grid;
    for (const row of grid.rows)
      expect(row.join(" ")).not.toMatch(/board_mix|period_result|to </);
    for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
      const el = render(
        <StudyHeadline result={r} wording="" style={style} />,
      ).container;
      for (const c of [el, copyCard(el)]) {
        expect(c).toHaveTextContent(/North Park.*East Lake/);
        expect(c).toHaveTextContent(/tied/i);
        expect(c).not.toHaveTextContent(
          /groups ranked|board_mix|period_result/,
        );
        if (shape === "period" || shape === "band")
          expect(c).toHaveTextContent(/Q3/);
      }
    }
    const bad = structuredClone(r);
    if (shape === "period") bad.rows[0].keys.period_result = "off";
    else bad.rows[0].keys.x = "bogus";
    expect(answerFor(bad).ranking).toBeUndefined();
  },
);
it("keeps the period on a range breakdown without inventing a comparison", () => {
  const r = cutsBoard("band", false);
  const a = answerFor(r);
  expect(a.listing?.standalone).toMatch(/Q3|third quarter|3rd quarter/i);
  expect(a.observed?.preview(2).every((x) => x.label.includes("5+ PTS"))).toBe(
    true,
  );
  expect(a.ranking).toBeUndefined();
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "reports the verified tie across pages, retaining the stretch and split in %s",
  (style) => {
    const { data: r, q, x } = stretches(true);
    q.by = ["player", "venue"];
    r.stages[0].keys = [...q.by, "window"];
    x.keys.venue = x.labels.venue = "home";
    x.values.games = 4;
    x.values.avg_pts = 21.25;
    x.tied = x.evidence.verified_tied = 7;
    r.stages[0].groups = r.group_count = 7;
    r.has_more = true;
    r.page_size = 1;
    const a = answerFor(r);
    expect(a.layout).toBe("field");
    expect(a.field?.lead).toBeFalsy();
    expect(a.field?.standalone).toMatch(/7 tied for first/i);
    expect(a.field?.chart).toBe(false);
    const el = render(
      <StudyHeadline result={r} style={style} wording="unused" />,
    ).container;
    for (const node of [el, copyCard(el)]) {
      expect(node).toHaveTextContent(/North Park/);
      expect(node).toHaveTextContent(/highest PPG by venue and stretch/i);
      expect(node).toHaveTextContent(/Home.*Jan 19, 2026/);
      expect(node).toHaveTextContent(/8-game stretches/i);
      expect(node).toHaveTextContent(/only games in each split count.*Home/i);
      expect(node).toHaveTextContent(/overlapping stretches/i);
      expect(node).toHaveTextContent(/7 tied for first/i);
      expect(node.querySelector(".hero")).toHaveTextContent("21.3 PPG");
      expect(node.querySelector(".hero")).toHaveTextContent("7 tied for first");
      expect(node.textContent?.match(/7 tied for first/g)).toHaveLength(1);
      expect(node).not.toHaveTextContent(
        /groups ranked|clock positions|0022500919|highest PPG and APG/i,
      );
    }
    const file = evidence(r, undefined, undefined, undefined, a);
    expect(file.grid.rows).toHaveLength(1);
    expect(file.grid.rows[0].join(" ")).toMatch(/Home.*Jan 19, 2026/s);
    expect(file.wording).toMatch(/7 tied for first/i);
  },
);
it("requires matching rank evidence and a verified opening page for a tie that continues", () => {
  for (const fault of [
    "mirror",
    "first",
    "terminal",
    "size",
    "positions",
    "lost count",
    "out of range",
  ]) {
    const r = frames(true),
      x = r.rows[0];
    r.stages[0].groups = r.group_count = x.tied = x.evidence.verified_tied = 6;
    r.has_more = true;
    r.page_size = 1;
    if (fault === "mirror") x.evidence.verified_tied = 5;
    if (fault === "first") r.offset = 1;
    if (fault === "terminal") r.has_more = false;
    if (fault === "size") r.page_size = 3;
    if (fault === "positions") x.evidence.ties_complete = false;
    if (fault === "lost count") x.evidence.verified_tied = null;
    if (fault === "out of range") x.tied = x.evidence.verified_tied = 7;
    expect(answerFor(r).field, fault).toBeUndefined();
  }
});

it("requires club proof for the entire ranked selection, even with just one visible member of a tie", () => {
  const r = frames(true);
  const x = r.rows[0];
  r.group_count = r.stages[0].groups = x.tied = x.evidence.verified_tied = 2;
  x.club = {
    team_abbr: "DEN",
    team_id: 1610612743,
    first_season: "2025-26",
    last_season: "2025-26",
  };
  r.group_club = { ...x.club, subject: "player", id: 9 };
  r.page_size = 1;
  r.has_more = true;
  const field = () => answerFor(r).field;
  expect(field()?.tie?.reading.value).toBe("7.3");
  expect(field()?.art).toMatchObject({
    person: 9,
    team: "DEN",
    season: "2025-26",
  });
  const y = structuredClone(x);
  y.labels.window = y.keys.window = "0022500920";
  y.values.first_date = y.context.window_start = "2025-12-05";
  y.values.last_date = y.context.window_end = "2026-01-21";
  r.rows.push(y);
  r.page_size = 2;
  r.has_more = false;
  expect(field()?.tie?.reading.value).toBe("7.3");
  expect(field()?.art).toMatchObject({
    person: 9,
    team: "DEN",
    season: "2025-26",
  });
  y.club = { ...y.club!, team_abbr: "LAL", team_id: 1610612747 };
  expect(field()?.art.team).toBeUndefined();
  r.rows.pop();
  r.page_size = 1;
  r.has_more = true;
  delete r.group_club;
  expect(field()?.art.team).toBeUndefined();
});
it("ranks by the selected count, and keeps pre-selection ahead of the window", () => {
  const r = frames(true);
  const q = r.request.stages[0];
  if (q.kind !== "games") throw Error();
  q.measures = ["wins"];
  q.rank!.column = "wins";
  q.steps = [{ venue: "away" }];
  r.columns.wins = { ...r.columns.games, label: "Wins" };
  delete r.columns.avg_pts;
  delete r.rows[0].values.avg_pts;
  r.rows[0].values.wins = 6;
  const a = answerFor(r);
  expect(a.field?.standalone).toMatch(
    /most wins.*road.*stretches of 8 qualifying games/i,
  );
  expect(a.field?.leaderTag).toMatch(/Most wins.*8 qualifying games/i);
});

it.each(["W", "L"])(
  "explains a win rate fixed by a result split (%s), never a rate by venue",
  (wl) => {
    const { data: r, x, q } = stretches(true);
    q.by = ["player", "outcome"];
    q.measures = ["win_pct", "wins", "losses"];
    q.rank!.column = "win_pct";
    q.rank!.order = wl === "W" ? "desc" : "asc";
    r.stages[0].keys = [...q.by, "window"];
    for (const [key, unit] of Object.entries({
      win_pct: "fraction",
      wins: "W",
      losses: "L",
    }))
      r.columns[key] = {
        ...r.columns.games,
        label: key,
        unit,
        dimension: key,
        precision: key === "win_pct" ? 2 : 0,
      };
    delete x.values.avg_pts;
    delete x.values.avg_ast;
    x.keys.outcome = x.labels.outcome = wl;
    const wins = wl === "W" ? 3 : 0;
    Object.assign(x.values, {
      games: 3,
      win_pct: wins / 3,
      wins,
      losses: 3 - wins,
    });
    x.rate_inputs = { win_pct: [wins, 3] };
    x.tied = x.evidence.verified_tied = 12;
    r.stages[0].groups = r.group_count = 12;
    r.has_more = true;
    r.page_size = 1;
    const message =
      wl === "W"
        ? /wins alone always give a 100% win rate/i
        : /losses alone always give a 0% win rate/i;
    for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
      const el = render(
        <StudyHeadline result={r} style={style} wording="" />,
      ).container;
      for (const node of [el, copyCard(el)]) {
        expect(node).toHaveTextContent(message);
        expect(node).toHaveTextContent(/12 tied for first/i);
        expect(node).toHaveTextContent(wl === "W" ? "3–0" : "0–3");
      }
    }
    expect(
      evidence(r, undefined, undefined, undefined, answerFor(r)).wording,
    ).toMatch(message);
    q.by = ["player", "venue"];
    r.stages[0].keys = [...q.by, "window"];
    delete x.keys.outcome;
    delete x.labels.outcome;
    x.keys.venue = x.labels.venue = "home";
    const el = render(<StudyHeadline result={r} wording="" />).container;
    expect(el).toHaveTextContent("Home");
    expect(el).not.toHaveTextContent(/alone always/);
  },
);
