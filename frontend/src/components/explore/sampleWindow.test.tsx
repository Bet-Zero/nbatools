import { games } from "../../test/singleFixture";
import { plottedSample } from "./answerPlot";
import { panels } from "./image";
import { render } from "@testing-library/react";
import { it, expect } from "vitest";
import { solo } from "../../test/answerSamples";
import { planStudy } from "./presentation";
import StudyHeadline from "./StudyHeadline";
import { evidence } from "./evidence";
import { copyCard } from "./snapshot";
import { studyLog } from "./studyGames";

const styles = ["Classic", "Context", "Comparison", "Minimal"];
function gameSelection() {
  const { study: r, s } = solo(false, false),
    x = r.rows[0];
  s.window = { mode: "last", size: 82 };
  r.columns.slots = {
    label: "Other",
    dimension: "positions",
    unit: "positions",
    precision: 0,
  };
  x.values.slots = 8;
  x.context.window_size = "8 of 82";
  return { r, s, x };
}
function shots() {
  const sample = gameSelection(),
    { r, s, x } = sample;
  s.measures = ["fg_pct", "fg3_pct", "ft_pct"];
  delete r.columns.avg_pts;
  delete x.values.avg_pts;
  const accuracy = [
    [45, 104],
    [15, 40],
    [29, 31],
  ];
  for (const [i, k] of s.measures.entries()) {
    const [m, a] = accuracy[i];
    r.columns[k] = { label: k, dimension: k, unit: "fraction", precision: 2 };
    x.values[k] = m / a;
    x.rate_inputs[k] = [m, a];
  }
  return sample;
}
it.each(styles)(
  "uses the same three shooting readings even if fewer appearances were available in %s",
  (style) => {
    const { r } = shots();
    r.note_info = [{ code: "short_window", count: 82 }];
    r.notes = [
      "Windows shorter than 82 positions are included with the observed size.",
    ];
    const plan = planStudy(r);
    const file = evidence(r, undefined, plan);
    const { container } = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="unused" />,
    );
    for (const view of [container, copyCard(container)]) {
      for (const value of [
        "North Park",
        "43.3%",
        "37.5%",
        "93.5%",
        "45 FGM / 104 FGA",
        "15 3PM / 40 3PA",
        "29 FTM / 31 FTA",
        "8 games",
        "Dec 4",
        "Jan 19",
      ])
        expect(view).toHaveTextContent(value);
      expect(view).toHaveTextContent(/Last 82.*requested/i);
      expect(view).not.toHaveTextContent(/positions|stretches|1 player/i);
    }
    const rendered = panels(file.grid, "Both");
    expect(rendered).toHaveLength(1);
    expect(rendered[0].rows[0].at(-1)).toBe("Dec 4, 2025\nJan 19, 2026");
    // Only the graphic may wrap these cells. Users can omit either date.
    const { columns, rows } = file.grid;
    expect(columns.at(-1)?.name).toBe("Last game");
    const selected = panels(
      {
        columns: columns.slice(0, -1),
        rows: rows.map((cells) => cells.slice(0, -1)),
      },
      "Table",
    );
    expect(selected[0].rows[0].at(-1)).toBe("Dec 4, 2025");
    expect(selected[0].columns.at(-1)?.name).toBe("First game");
    expect(file.wording).toMatch(
      /North Park.*Last 82.*requested.*FG%.*3P%.*FT%/,
    );
    expect(studyLog(r, plan.story, plan.answer)?.total).toBe(8);
  },
);
it("keeps an initial cap distinct from a recent cap and verifies its slots", () => {
  const { r, x, s } = gameSelection();
  s.window!.mode = "first";
  s.steps = [{ wl: "L" }];
  const first = planStudy(r).answer.single;
  expect(first?.heading).toMatch(/First 82 losses requested/i);
  expect(first?.figure + " " + first?.end).toMatch(/8 losses/);
  for (const count of [7, 11, 122, null]) {
    x.values.slots = count;
    expect(planStudy(r).answer.single).toBeUndefined();
  }
});

it("borrows a club from a restriction on every game, never from a log or opponent", () => {
  const { r, s, x } = gameSelection();
  const phx = 1610612756,
    ind = 1610612754;
  const art = () => planStudy(r).answer.rows[0].art;
  s.opponent_ids = [ind];
  expect(art().team).toBeUndefined();
  s.team_ids = [phx];
  expect(art()).toEqual({
    person: 9,
    teamId: phx,
    team: "PHX",
    season: "2025-26",
  });
  s.team_ids = [ind, phx];
  expect(art().team).toBeUndefined();
  s.team_ids = [phx];
  x.evidence.membership_complete = false;
  expect(art().team).toBeUndefined();
  x.evidence.membership_complete = true;
  x.values.games = 0;
  expect(art().team).toBeUndefined();
  x.values.games = 8;
  x.context = { team_id: ind, team_abbr: "IND" };
  expect(art().team).toBeUndefined();
  expect(art().teamId).toBeUndefined();
  x.context = { team_id: phx, team_abbr: "PHX" };
  x.labels.team = "IND";
  expect(art().team).toBeUndefined();
  delete x.labels.team;
  x.context = {};
  s.team_ids = [1610612751];
  s.season = "2009-10";
  expect(art().team).toBe("NJN");
  s.end_season = "2012-13";
  expect(art().team).toBeUndefined();
  s.season = "2013-14";
  delete s.end_season;
  expect(art().team).toBe("BKN");
  s.season = "2028-29";
  expect(art().team).toBeUndefined();
});

function filtered() {
  const sample = gameSelection(),
    { x, s } = sample;
  x.values.slots = 10;
  x.context.window_size = "10 of 10";
  s.window = { mode: "first", size: 10, after: [{ wl: "W" }] };
  return sample;
}
it.each(styles)(
  "distinguishes the schedule from player appearances and applies the post-filter in %s",
  (style) => {
    const { r, s } = filtered();
    s.team_ids = [1610612756];
    for (const clock of ["appearance", "team"] as const) {
      s.window!.clock = clock;
      if (clock === "team") {
        r.note_info = [{ code: "team_clock" }];
        r.notes = [
          "Team-clock positions include all team games in scope, even when the player did not appear. The sample does not assert roster membership.",
        ];
      }
      const plan = planStudy(r);
      expect(plan.answer.single).toBeDefined();
      const { container, unmount } = render(
        <StudyHeadline result={r} plan={plan} style={style} wording="unused" />,
      );
      for (const card of [container, copyCard(container)]) {
        expect(card).toHaveTextContent(
          /North Park.*7\.3 PPG.*8 wins.*2025–26/i,
        );
        expect(card).toHaveTextContent(
          clock === "team" ? /First 10 PHX games/i : /First 10 games/i,
        );
        expect(card).not.toHaveTextContent(
          /10 wins|positions|stretches|1 player/i,
        );
      }
      const data = evidence(r, undefined, plan);
      expect(data.grid.columns).toHaveLength(5);
      expect(data.grid.rows[0][0]).toMatch(
        clock === "team" ? /First 10 PHX games/i : /First 10 games/i,
      );
      expect(data.wording).toMatch(
        clock === "team"
          ? /First 10 PHX games.*Wins.*PPG/i
          : /First 10 games.*Wins.*PPG/i,
      );
      expect(studyLog(r, plan.story, plan.answer)?.total).toBe(8);
      unmount();
    }
  },
);
it("distinguishes pre-selection predicates from post-selection, even for shorter windows", () => {
  const { r, s, x } = filtered();
  s.steps = [{ venue: "away" }];
  const full = planStudy(r).answer.single;
  expect(full?.end).toMatch(/8 wins among his first 10 road games/);
  s.window!.size = 20;
  x.context.window_size = "10 of 20";
  const short = planStudy(r).answer.single;
  expect(short?.heading).toMatch(/First 20 road games requested/i);
  expect(short?.end).toMatch(/8 wins among his 10 road games/);
  expect(short?.context).toMatch(/8 wins.*10 road games/);
  expect(plottedSample(planStudy(r).answer)?.recent).toMatch(
    /First 20.*requested.*8 wins.*10 road games/,
  );
  expect(evidence(r, undefined, planStudy(r)).grid.rows[0][0]).toMatch(
    /10 of 20 appearances/,
  );
  s.window!.after = [{ stat: "ast", min_value: 8 }];
  const plan = planStudy(r);
  expect(studyLog(r, plan.story, plan.answer)?.evidenceFields).toEqual([
    "pts",
    "ast",
  ]);
  expect(plan.answer.single?.end).toMatch(
    /8 games.*8.*assists.*10 road games/i,
  );
});
it("keeps team games available next to a requested schedule, before a later filter", () => {
  const { r, s, x } = filtered();
  s.window = { ...s.window!, size: 20, clock: "team" };
  s.team_ids = [1610612756];
  x.context.window_size = "10 of 20";
  const chart = plottedSample(planStudy(r).answer);
  expect(chart?.context).toMatch(
    /First 20 PHX games.*10 team games available.*Wins/,
  );
  expect(chart?.context).not.toMatch(/10 wins|10 appearances/);
});
it("distinguishes a bound team schedule from a roster claim", () => {
  const { r, s, x } = filtered();
  s.window = { mode: "last", size: 10, clock: "team" };
  expect(planStudy(r).answer.single).toBeUndefined();
  s.by = ["player", "team"];
  x.keys.team = 1610612756;
  x.labels.team = "PHX";
  const plan = planStudy(r);
  expect(plan.answer.single?.heading).toBe("Last 10 PHX games");
  expect(plan.answer.single?.end).toContain("8 appearances");
  expect(studyLog(r, plan.story, plan.answer)?.row).toBe(x);
  s.team_ids = [1610612738];
  expect(planStudy(r).answer.single).toBeUndefined();
});
it("measures calendar spans inclusively and does not use a post-filter endpoint as the anchor", () => {
  const { r, s, x } = filtered();
  x.values.first_date = "2026-01-10";
  s.window = { mode: "last", size: 10, clock: "calendar" };
  const line = planStudy(r).answer.single;
  expect(line?.heading).toMatch(/10 days.*Jan 19/i);
  expect(line?.end).toContain("8 games");
  s.window.after = [{ wl: "L" }];
  const selected = planStudy(r).answer.single;
  expect(selected?.heading).toMatch(/10 days.*last (game|appearance)/i);
  expect(selected?.heading).not.toContain("Jan 19");
  expect(selected?.end).toContain("8 losses");
  s.window.reset = "career";
  expect(planStudy(r).answer.single).toBeUndefined();
});

it.each([
  ["team", /First 10 PHX games.*Road.*Wins/i],
  ["appearance", /Road.*First 10 qualifying games.*Wins/i],
  ["calendar", /Road.*10 days from his first qualifying game.*Wins/i],
] as const)(
  "keeps the %s clock and both filters when no group qualifies",
  (clock, ordered) => {
    const { r, s, x } = gameSelection();
    s.window = { mode: "first", size: 10, clock, after: [{ wl: "W" }] };
    s.team_ids = [1610612756];
    s.steps = [{ venue: "away" }];
    r.rows = [];
    r.group_count = r.stages[0].groups = 0;
    const plan = planStudy(r, [x]);
    const { container } = render(
      <StudyHeadline result={r} plan={plan} wording="hidden" />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/North Park/i);
      expect(el).toHaveTextContent(/PPG/);
      expect(el).toHaveTextContent(/No qualifying/i);
      expect(el).toHaveTextContent(ordered);
      expect(el).not.toHaveTextContent(/stretches|0 games|0\.0|team-clock/i);
    }
    expect(evidence(r, undefined, plan).wording).toMatch(ordered);
    expect(studyLog(r, plan.story, plan.answer)).toBeFalsy();
    s.window.reset = "career";
    expect(planStudy(r).answer.empty).toBeUndefined();
    delete s.window.reset;
    r.membership_complete = false;
    expect(planStudy(r).answer.empty).toBeUndefined();
  },
);

function earlyGames() {
  const { r, s, x } = gameSelection();
  s.window = { mode: "first", size: 20, reset: "career", max_age: 22 };
  delete s.steps;
  delete s.opponent_ids;
  delete s.team_ids;
  x.values.slots = 20;
  x.context.window_size = "different words";
  r.note_info = [{ code: "age_window" }, { code: "debut", count: 0 }];
  r.notes = [
    "Age is tested after numbering games. Remaining games keep their numbers.",
    "Counting from verified NBA regular-season starts only. 0 people lack a covered, verified start in this range.",
  ];
  return { r, s, x };
}
it.each(styles)(
  "counts before the age gate and retains both populations in %s",
  (style) => {
    const { r, x } = earlyGames();
    const plan = planStudy(r);
    expect(plan.answer.layout).toBe("single");
    const card = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="" />,
    ).container;
    for (const v of [card, copyCard(card)]) {
      expect(v).toHaveTextContent(/7.3 PPG/);
      expect(v).toHaveTextContent(/first 20 career appearances/i);
      expect(v).toHaveTextContent(/8 games before age 23/i);
      expect(v).not.toHaveTextContent(
        /after numbering|earlier games excluded|lack a covered|stretches|different words/i,
      );
    }
    expect(studyLog(r, plan.story, plan.answer)?.row).toBe(x);
    expect(plottedSample(plan.answer)?.recent).toMatch(
      /8 games before age 23 among his first 20 career appearances/i,
    );
    expect(evidence(r, undefined, plan).wording).toMatch(
      /first 20 career appearances.*before age 23/i,
    );
  },
);
it("keeps prior outcomes before the window and the later venue and ages after it", () => {
  const { r, s, x } = earlyGames();
  s.steps = [{ wl: "W" }];
  s.window = {
    mode: "last",
    size: 60,
    after: [{ venue: "away" }],
    min_age: 22,
    max_age: 24,
  };
  x.values.slots = 30;
  const plan = planStudy(r);
  expect(plan.answer.single?.heading).toMatch(/last 60 wins requested/i);
  expect(plottedSample(plan.answer)?.recent).toMatch(
    /8 road games at ages 22–24 among his 30 wins/i,
  );
  expect(evidence(r, undefined, plan).wording).toMatch(
    /wins.*last 60.*road.*ages 22–24/i,
  );
});
it("requires the original appearance count and unfiltered debut evidence", () => {
  const { r, s, x } = earlyGames();
  delete x.values.slots;
  expect(planStudy(r).answer.single).toBeUndefined();
  x.values.slots = 20;
  s.steps = [{ wl: "W" }];
  expect(planStudy(r).answer.single).toBeUndefined();
  s.steps = [];
  s.start_date = "2025-10-31";
  expect(planStudy(r).answer.single).toBeUndefined();
  delete s.start_date;
  s.window!.clock = "calendar";
  expect(planStudy(r).answer.single).toBeUndefined();
  s.window!.clock = "appearance";
  s.window!.min_age = 25;
  expect(planStudy(r).answer.single).toBeUndefined();
  delete s.window!.min_age;
  x.evidence.uncertain_measures = ["slots"];
  expect(planStudy(r).answer.single).toBeUndefined();
});

function inDoubt() {
  const { r, s, x } = earlyGames();
  r.complete = r.stages[0].complete = false;
  r.stages[0].excluded = { unresolved: 1 };
  r.note_info = [
    ...(r.note_info ?? r.notes.map(() => null)),
    ...[{ code: "excluded_support", count: 1 }],
  ];
  r.notes.push(
    "The supporting sample omits 1 row with unresolved appearances or conditions.",
  );
  s.measures = ["total_pts"];
  r.columns.total_pts = {
    label: "old text",
    unit: "PTS",
    dimension: "PTS",
    precision: 0,
  };
  delete r.columns.avg_pts;
  delete x.values.avg_pts;
  x.values.total_pts = 58;
  x.values.slots = x.values.games = x.values.last_date = null;
  x.evidence.uncertain_measures = ["games", "slots", "last_date"];
  x.evidence.value_ranges = {
    games: [8, 9],
    slots: [8, 9],
    last_date: ["2026-01-19", "2026-01-21"],
  };
  x.evidence.outcomes = [
    { games: 8, last_date: "2026-01-19", slots: 8 },
    { games: 9, last_date: "2026-01-21", slots: 9 },
  ];
  x.context = {};
  return { r, s, x };
}
it.each(styles)(
  "retains a fixed total and the eligible alternatives together on %s",
  (style) => {
    const { r } = inDoubt();
    const plan = planStudy(r);
    expect(plan.answer.layout).toBe("provisional");
    expect(plan.answer.single).toBeUndefined();
    expect(studyLog(r, plan.story, plan.answer)).toBeFalsy();
    const card = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="" />,
    ).container;
    for (const el of [card, copyCard(card)]) {
      expect(el).toHaveTextContent(/58 Total PTS/);
      expect(el).toHaveTextContent(
        /8 games.*Jan 19, 2026.*9 games.*Jan 21, 2026/,
      );
      expect(el).toHaveTextContent(/Partial coverage/i);
      expect(el).toHaveTextContent(
        /first 20 career appearances.*before age 23/i,
      );
      expect(el).toHaveTextContent(/same total|unchanged/i);
      expect(el).not.toHaveTextContent(/positions|stretches|old text|2026-01/);
    }
    const file = evidence(r, undefined, plan);
    expect(file.wording).toMatch(/first 20 career appearances.*before age 23/i);
    expect(file.grid.rows).toHaveLength(1);
    expect(file.grid.columns.map((c) => c.name)).toEqual([
      "Player",
      "Possible samples",
      "Total PTS",
    ]);
    expect(file.grid.rows[0].at(-1)).toBe("58");
    expect(file.grid.rows.flat().join(" ").replaceAll("\n", " ")).toMatch(
      /8 games.*Jan 19, 2026.*9 games.*Jan 21, 2026/,
    );
  },
);
it("never crosses one possible value with another history's endpoint", () => {
  const { r, s, x } = inDoubt();
  s.measures = ["avg_pts"];
  r.columns.avg_pts = {
    unit: "PTS/G",
    label: "name",
    dimension: "PTS/G",
    precision: 2,
  };
  x.values.avg_pts = null;
  x.evidence.uncertain_measures.push("avg_pts");
  x.evidence.value_ranges.avg_pts = [58 / 9, 58 / 8];
  const [first, second] = x.evidence.outcomes!;
  first.avg_pts = 58 / 8;
  second.avg_pts = 58 / 9;
  const plan = planStudy(r);
  expect(plan.answer.layout).toBe("provisional");
  const card = render(
    <StudyHeadline result={r} plan={plan} style="Classic" wording="" />,
  ).container;
  expect(card).toHaveTextContent(
    /8 games.*7.3 PPG.*Jan 19, 2026.*9 games.*6.4 PPG.*Jan 21, 2026/,
  );
  const grid = evidence(r, undefined, plan).grid;
  expect(grid.columns.map((c) => c.name)).toEqual([
    "Player",
    "Possible samples",
    // This variant retains the fixed input alongside the requested rate.
    "Total PTS",
  ]);
  expect(grid.rows[0][1].replaceAll("\n", " ")).toMatch(
    /8 games.*7.3 PPG.*Jan 19, 2026 or 9 games.*6.4 PPG.*Jan 21, 2026/,
  );
  second.avg_pts = 0;
  expect(planStudy(r).answer.provisional).toBeUndefined();
});
it("preserves discrete outcomes without silently claiming eligibility for an unverified sample", () => {
  const { r, x } = inDoubt();
  x.evidence.eligibility_complete = false;
  expect(planStudy(r).answer.provisional).toBeUndefined();
  x.evidence.eligibility_complete = true;
  x.evidence.outcomes![1].last_date = "2026-02-15";
  expect(planStudy(r).answer.provisional).toBeUndefined();
  x.evidence.outcomes![1].last_date = "2026-01-21";
  x.evidence.outcomes![1].total_pts = 60;
  expect(planStudy(r).answer.provisional).toBeUndefined();
});

it("shows a stable credit and paired alternatives for an ordinary last-N sample", () => {
  const { r, s, x } = inDoubt();
  s.window = { mode: "last", size: 20 };
  s.measures.push("avg_reb");
  r.columns.avg_reb = {
    label: "Rebounds",
    unit: "REB/G",
    dimension: "REB/G",
    precision: 2,
  };
  x.values.avg_reb = null;
  x.evidence.uncertain_measures.push("avg_reb");
  x.evidence.value_ranges.avg_reb = [20 / 9, 20 / 8];
  x.evidence.outcomes![0].avg_reb = 20 / 8;
  x.evidence.outcomes![1].avg_reb = 20 / 9;
  const plan = planStudy(r);
  expect(plan.answer.provisional?.histories?.unchanged).toBe(false);
  const card = render(
    <StudyHeadline result={r} plan={plan} style="Classic" wording="" />,
  ).container;
  for (const node of [card, copyCard(card)]) {
    expect(node).toHaveTextContent(/58 Total PTS.*Last 20 games requested/i);
    expect(node).toHaveTextContent(
      /8 games.*2.5 RPG.*Jan 19, 2026.*9 games.*2.2 RPG.*Jan 21, 2026/,
    );
  }
});

it("carries the partial answer into a possible supporting page without asserting that log", () => {
  const { r, s, x } = inDoubt();
  r.page_size = 1;
  r.drill = 0;
  r.has_more = true;
  const game = {
    ...games[0],
    game_date: "2026-01-19",
    player_id: Number(x.keys.player),
    player_name: String(x.labels.player),
  };
  r.support = {
    count: 8,
    linked_groups: 0,
    links: [],
    records: [{ stage: s.name, game }],
    scope: "Records show one possible history.",
  };
  const plan = planStudy(r);
  expect(plan.answer.layout).toBe("provisional");
  expect(plan.answer.inspection).toBeUndefined();
  expect(studyLog(r, plan.story, plan.answer)).toBeFalsy();
  for (const style of styles) {
    const node = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="" />,
    ).container;
    expect(copyCard(node)).toHaveTextContent(
      /58 Total PTS.*8 games.*9 games.*one possible history/i,
    );
  }
  r.offset = 1;
  expect(planStudy(r).answer.layout).toBe("provisional");
  game.player_id = 9942;
  expect(planStudy(r).answer.provisional).toBeUndefined();
  game.player_id = Number(x.keys.player);
  game.game_date = "2026-02-01";
  expect(planStudy(r).answer.provisional).toBeUndefined();
  game.game_date = "2026-01-19";
  r.support.count = 7;
  expect(planStudy(r).answer.provisional).toBeUndefined();
  r.support.count = 8;
  r.support.scope = null;
  expect(planStudy(r).answer.provisional).toBeUndefined();
});
