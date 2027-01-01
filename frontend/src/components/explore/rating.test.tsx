import { featuredSubjects } from "./presentation";
import { plotScope } from "./answerPlot";
import { expect, it } from "vitest";
import { render } from "@testing-library/react";
import { ranking } from "../../test/rankSamples";
import { pair } from "../../test/answerSamples";
import { answerFor } from "./answer";
import StudyHeadline from "./StudyHeadline";
import { GameHeadline } from "../results/patterns/GameAnswer";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
const period = { season: "2025-26", season_type: "Regular Season" as const };
function reports() {
  const [g, r] = ranking("team");
  const stat = "def_rating";
  Object.assign(g.request, {
    metric: stat,
    steps: [],
    calculation: "average",
    rank: "asc",
  });
  delete g.request.analysis;
  delete g.request.min_attempts;
  g.unit = "points / 100 possessions";
  r.request.stages = [
    {
      name: r.view,
      kind: "ratings",
      ...period,
      measures: [stat],
      rank: { column: stat, order: "asc" },
    },
  ];
  r.stages[0].keys = ["season", "team"];
  r.stages[0].kind = "ratings";
  r.columns = {
    [stat]: {
      label: "Any wording",
      dimension: stat,
      unit: "PTS/100",
      precision: 1,
    },
  };
  for (const [i, x] of r.rows.entries()) {
    const score = 106.5 + i * 0.5;
    x.keys.season = x.labels.season = period.season;
    x.context = { games_played: 24, as_of_date: g.cutoff! };
    x.values = { [stat]: score };
    x.rate_inputs = {};
    const y = g.rows[i];
    y.value = y.answer_value = score;
    y.sample.numerator = y.sample.denominator = null;
    y.team_name = i ? "Milwaukee Bucks" : "Miami Heat";
  }
  return [g, r] as const;
}
it.each(["Classic", "Comparison", "Minimal", "Context"])(
  "explains the same defensive ranking with either spelling and either contract • %s",
  (style) => {
    const [g, r] = reports();
    for (const data of [
      r,
      g,
      { ...g, request: { ...g.request, calculation: "rate" as const } },
    ]) {
      const a = answerFor(data);
      const el = render(
        "view" in data ? (
          <StudyHeadline result={data} style={style} wording="" />
        ) : (
          <GameHeadline result={data} style={style} />
        ),
      ).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent(/Miami Heat.*106\.5\D/);
        expect(card).toHaveTextContent(/allowed.*100 possessions/i);
        expect(card).toHaveTextContent(/24 games/);
        expect(card).not.toHaveTextContent(
          /averaged|No minimum|106\.50|per game|Any wording|2025-26/i,
        );
      }
      expect(a.layout).toBe("ranking");
      expect(
        evidence(data, undefined, undefined, undefined, a).wording,
      ).toMatch(/defensive rating/i);
    }
  },
);
function comparison() {
  const { study: r } = pair(true);
  r.request.stages = [
    {
      ...period,
      kind: "ratings",
      name: r.view,
      player_ids: [9, 2],
      measures: ["net_rating"],
    },
  ];
  r.stages[0].keys = ["season", "player"];
  r.stages[0].kind = "ratings";
  r.columns = {
    net_rating: {
      label: "Ignore",
      dimension: "net_rating",
      unit: "PTS/100",
      precision: 1,
    },
  };
  for (const [i, x] of r.rows.entries()) {
    x.keys.season = x.labels.season = period.season;
    x.values = { net_rating: i ? 6.8 : 6.5 };
    x.context = { games_played: 50 + i, as_of_date: "2026-04-12" };
  }
  return r;
}
it("takes the season from the report key, independent of the dash in its caption", () => {
  const [, r] = reports();
  for (const x of r.rows)
    x.labels.season = String(x.keys.season).replace("-", "–");
  expect(answerFor(r).layout).toBe("ranking");
  r.rows[0].keys.season = "2017-18";
  expect(answerFor(r).layout).not.toBe("ranking");
});
it("names the on-court denominator, games and signed values of the requested players", () => {
  const r = comparison();
  const a = answerFor(r);
  expect(a.layout).toBe("subjects");
  expect(a.rows[0].games).toBe(50);
  expect(a.gaps.get("net_rating")?.delta).toBeCloseTo(0.3);
  const el = render(<StudyHeadline result={r} wording="" />).container;
  expect(el).toHaveTextContent(/North Park.*\+6\.8.*East Lake.*\+6\.5/);
  expect(el).toHaveTextContent(/0\.3/);
  expect(el).toHaveTextContent(/on (?:the )?court|on-court|on the floor/i);
  expect(el).toHaveTextContent(/100 (team )?possessions/);
  expect(el).not.toHaveTextContent(/2 groups|per game|Ignore|2025-26/);
});
it("does not compare a missing, off-season, repeated or uncertain rating", () => {
  for (const variant of [
    "denominator",
    "games",
    "season",
    "duplicate",
    "value",
  ]) {
    const r = comparison();
    const [x, y] = r.rows;
    if (variant === "denominator") r.columns.net_rating.unit = "PTS/G";
    if (variant === "games") x.context.games_played = 0;
    if (variant === "season") x.keys.season = "2024-25";
    if (variant === "duplicate") x.keys.player = y.keys.player;
    if (variant === "value") x.evidence.uncertain_measures = ["net_rating"];
    expect(answerFor(r).gaps.size).toBe(0);
  }
});
it("explains both ratings, including a shared value and a lower defensive rating", () => {
  const r = comparison();
  const s = r.request.stages[0];
  if (s.kind !== "ratings") throw Error();
  s.measures = ["off_rating", "def_rating"];
  r.columns = {
    off_rating: { ...r.columns.net_rating, dimension: "off_rating" },
    def_rating: { ...r.columns.net_rating, dimension: "def_rating" },
  };
  const [other, x] = r.rows;
  x.values = { off_rating: 109.2, def_rating: 100 };
  other.values = { off_rating: 108, def_rating: 102.8 };
  for (const tie of [false, true]) {
    if (tie) other.values.off_rating = 109.2;
    const el = render(<StudyHeadline result={r} wording="" />).container;
    expect(el).toHaveTextContent(
      tie
        ? /same offensive rating.*defensive rating 2\.8 lower/i
        : /an offensive rating 1\.2 higher and a defensive rating 2\.8 lower/i,
    );
  }
});

it("labels each season, even for a single player with multiple reports, and never pools them", () => {
  const r = comparison(),
    s = r.request.stages[0];
  if (s.kind !== "ratings") throw Error();
  s.season = "2024-25";
  s.end_season = "2025-26";
  r.stages[0].groups = r.rows.length;
  const [x, y] = r.rows;
  x.keys.season = x.labels.season = "2024-25";
  x.context.as_of_date = "2025-04-13";
  x.keys.player = y.keys.player;
  x.labels.player = y.labels.player;
  s.player_ids = [Number(y.keys.player)];
  const a = answerFor(r);
  const el = render(<StudyHeadline result={r} wording="" />).container;
  expect(el).toHaveTextContent(/2024–25.*6\.5.*2025–26.*6\.8/);
  expect(el).not.toHaveTextContent(/groups|2025-26|per game|averaged/);
  expect(a.listing?.chart).toHaveLength(2);
  expect(a.gaps.size).toBe(0);
  expect(a.listing?.drills).toBeUndefined();
  for (const card of [el, copyCard(el)])
    expect(card).toHaveTextContent(
      /on-court net rating was .6.5 in 2024–25 and .6.8 in 2025–26/i,
    );
  r.rows.reverse();
  s.season = "2023-24";
  const reversed = answerFor(r);
  expect(reversed.listing?.splits?.guide).toBe(a.listing?.splits?.guide);
  expect(reversed.ordered.map((x) => x.groups.season)).toEqual([
    "2024-25",
    "2025-26",
  ]);
  expect(reversed.listing?.standalone).toContain("No result for 2023–24");
  expect(reversed.listing?.chart?.[0].row).toBe(x);
  expect(r.rows[0]).toBe(y);
  for (const field of [
    { groups: 3 },
    { complete: false },
    { membership_complete: false },
  ]) {
    const bad = structuredClone(r);
    Object.assign(bad.stages[0], field);
    const listing = answerFor(bad).listing;
    expect(listing?.splits?.guide ?? "").not.toMatch(/rating was/);
    expect(listing?.standalone ?? "").not.toMatch(/No result for/);
  }
  r.has_more = true;
  r.group_count = 3;
  expect(answerFor(r).listing?.splits?.guide ?? "").not.toMatch(/rating was/);
});
it("shows the first and last named reports when the season list is longer than the card", () => {
  const r = comparison(),
    s = r.request.stages[0];
  if (s.kind !== "ratings") throw Error();
  s.season = "2019-20";
  s.end_season = "2025-26";
  s.player_ids = [Number(r.rows[0].keys.player)];
  const seasons = ["2020-21", "2022-23", "2023-24", "2024-25", "2025-26"];
  r.rows = seasons
    .map((year, i) => {
      const row = structuredClone(r.rows[0]);
      row.keys.season = row.labels.season = year;
      row.values.net_rating = i + 1.2;
      row.context.as_of_date = String(Number(year.slice(0, 4)) + 1) + "-04-01";
      return row;
    })
    .reverse();
  r.page_size = r.group_count = r.stages[0].groups = r.rows.length;
  const a = answerFor(r);
  expect(a.listing?.chart?.map((x) => x.groups.season)).toEqual(seasons);
  expect(plotScope(a)).toMatch(/No results for 2019–20 and 2021–22/);
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const { rows } = featuredSubjects(a, style === "Minimal");
    expect(rows.map((x) => x.groups.season)).toEqual(["2020-21", "2025-26"]);
    const el = render(
      <StudyHeadline result={r} style={style} wording="" />,
    ).container;
    for (const card of [el, copyCard(el)]) {
      expect(card).toHaveTextContent(/2020–21.*1\.2.*2025–26.*5\.2/);
      expect(card).toHaveTextContent(/first and last of 5 seasons/i);
    }
  }
});
it("identifies a ranked team season separately from an unranked list", () => {
  const [, r] = reports(),
    s = r.request.stages[0];
  if (s.kind !== "ratings") throw Error();
  s.season = "2024-25";
  s.end_season = "2025-26";
  const y = r.rows[1];
  y.keys.season = y.labels.season = "2024-25";
  y.context.as_of_date = "2025-04-13";
  const el = render(<StudyHeadline result={r} wording="" />).container;
  expect(el).toHaveTextContent(/Miami Heat.*106\.5.*2025–26/);
  expect(answerFor(r).ranking?.entries[0].basis).toContain("2025–26");
  delete s.rank;
  r.rows.forEach((x) => {
    x.rank = null;
    x.tied = null;
  });
  const a = answerFor(r);
  expect(a.listing?.standalone).toMatch(/team and season.*100 possessions/i);
  expect(a.ranking).toBeUndefined();
  expect(a.listing?.splits?.names.get(1)).toMatch(/2024–25/);
});

it("assigns each rating leader to one season without declaring a pooled leader", () => {
  const [, r] = reports(),
    s = r.request.stages[0];
  if (s.kind !== "ratings" || !s.rank) throw Error();
  s.season = "2024-25";
  s.end_season = "2025-26";
  s.rank.within = ["season"];
  s.rank.top = 1;
  const x = r.rows[1];
  x.keys.season = x.labels.season = "2024-25";
  x.context.as_of_date = "2025-04-13";
  x.evidence.verified_rank = x.rank = 1;
  const a = answerFor(r);
  expect(a.ranking?.entries).toHaveLength(2);
  expect(a.ranking?.tied).toBeUndefined();
  const el = render(<StudyHeadline result={r} wording="" />).container;
  expect(el).toHaveTextContent(
    /Milwaukee Bucks.*2024–25.*107\.0.*Miami Heat.*2025–26.*106\.5/,
  );
  expect(el).toHaveTextContent(/lowest defensive rating/i);
  expect(el).toHaveTextContent(/points allowed per 100 possessions/i);
  x.evidence.verified_rank = 2;
  expect(answerFor(r).ranking).toBeUndefined();
});
it("reports verified leaders inside each team, with their own sample conditions, on a partial page", () => {
  const [, r] = ranking(),
    s = r.request.stages[0];
  if (s.kind !== "games" || !s.rank) throw Error();
  s.by = ["team", "player"];
  s.rank.top = 1;
  s.rank.within = ["team"];
  r.stages[0].keys = ["team", "player"];
  Object.assign(r, { page_size: 2, has_more: true, group_count: 30 });
  for (const [i, x] of r.rows.entries()) {
    x.keys.team = 1610612748 + i;
    x.labels.team = i ? "MIL" : "MIA";
    x.rank = x.evidence.verified_rank = 1;
  }
  const a = answerFor(r);
  expect(a.ranking?.entries).toHaveLength(2);
  expect(a.ranking?.entries[0].x.name).toBe("Pat Moss");
  expect(a.ranking?.entries[0].basis).toMatch(/MIA.*2 games/);
  expect(a.ranking?.standalone).toMatch(/team/i);
  const el = render(<StudyHeadline result={r} wording="" />).container;
  expect(el).toHaveTextContent(/Pat Moss.*23\.0.*Bonnie Foil.*21\.4/i);
  expect(el).toHaveTextContent(/bench/i);
  expect(el).toHaveTextContent(/more results/i);
  expect(el).toHaveTextContent(/small sample/i);
  const key = s.rank.column;
  r.rows[0].values[key] = 22.981;
  r.rows[1].values[key] = 22.976;
  expect(answerFor(r).ranking?.entries.map((p) => p.value)).toEqual([
    "23.0",
    "23.0",
  ]);
  r.rows[0].evidence.ties_complete = false;
  expect(answerFor(r).ranking).toBeUndefined();
});

it("checks each per-team attempt count and eligibility test, including tied leaders", () => {
  const [, r] = ranking(),
    s = r.request.stages[0];
  if (s.kind !== "games" || !s.rank) throw Error();
  s.by = ["team", "player"];
  s.rank.top = 1;
  s.rank.within = ["team"];
  s.measures = [(s.rank.column = "fg3_pct")];
  s.steps = [];
  r.columns.fg3_pct = {
    label: "Three",
    unit: "fraction",
    dimension: "fraction",
    precision: 2,
  };
  r.stages[0].keys = s.by;
  for (const [i, x] of r.rows.entries()) {
    x.keys.team = 1610612748;
    x.labels.team = "MIA";
    x.values.fg3_pct = 0.5;
    x.rate_inputs.fg3_pct = i ? [3, 6] : [20, 40];
    x.rank = x.evidence.verified_rank = 1;
    x.tied = x.evidence.verified_tied = 2;
  }
  const el = render(<StudyHeadline result={r} wording="" />).container;
  for (const node of [el, copyCard(el)]) {
    expect(node).toHaveTextContent(
      /Pat Moss.*2 games.*20 3PM \/ 40 3PA.*Bonnie Foil.*8 games.*3 3PM \/ 6 3PA/,
    );
    expect(node).toHaveTextContent(/small sample/i);
  }
  s.having = [{ column: "games", op: "ge", value: 10 }];
  expect(answerFor(r).ranking).toBeUndefined();
  delete s.having;
  r.rows[0].rate_inputs.fg3_pct = [1, 100];
  expect(answerFor(r).ranking).toBeUndefined();
});

it("identifies the comparison field and won't infer a rating winner from a missing competitor", () => {
  const [, r] = reports(),
    s = r.request.stages[0];
  if (s.kind !== "ratings") throw Error();
  s.player_ids = [9, 2];
  r.has_more = false;
  r.group_count = r.stages[0].inputs = r.stages[0].groups = 2;
  r.stages[0].keys = ["season", "player"];
  for (const [i, x] of r.rows.entries()) {
    x.keys = { season: period.season, player: s.player_ids[i] };
    x.labels = {
      season: period.season,
      player: i ? "Robin Roe" : "Angel Moss",
    };
  }
  expect(answerFor(r).ranking?.standalone).toContain("Robin Roe");
  r.stages[0].rank_complete = false;
  expect(answerFor(r).ranking).toBeUndefined();
  r.stages[0].rank_complete = true;
  r.rows[0].context.as_of_date = "2026-06-13";
  expect(answerFor(r).ranking).toBeUndefined();
  r.rows[0].context.as_of_date = "2026-04-12";
  r.rows.pop();
  r.group_count = r.stages[0].groups = 1;
  r.stages[0].excluded = { undefined_rank: 1 };
  expect(answerFor(r).ranking).toBeUndefined();
});

it("uses the checked pre-cutoff team population for season ratings, independent of the page size", () => {
  const [, r] = reports();
  r.has_more = false;
  r.group_count = r.stages[0].groups = 2;
  r.stages[0].inputs = 27;
  r.request.stages[0].rank!.top = 2;
  r.stages[0].excluded = {
    below_cutoff: 25,
    undefined_rank: 0,
    calculated_filters: 0,
  };
  expect(answerFor(r).ranking?.story).toMatch(/among 27 teams/i);
  r.stages[0].inputs = 25;
  expect(answerFor(r).ranking?.story).not.toMatch(/27 teams/i);
});
