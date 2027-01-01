import { planBoard } from "./presentation";
import { answerFor } from "./answer";
import { Settings, usePreferences } from "../../hooks/preferences";
import { answer } from "../../test/singleFixture";
import { copyCard } from "./snapshot";
import { render, screen } from "@testing-library/react";
import { it, expect } from "vitest";
import { newRequest, describeScope, windowSample } from "../../lib/search";
import { sampleCount } from "./split";
import type { GameResult } from "../../api/search";
import { requestedColumns, tableColumns } from "./boardColumns";
import PeriodHeadline from "./PeriodHeadline";
import { BoardHeadline } from "./BoardHeadline";
import { valueText } from "../../lib/resultDisplay";

const data = {
  complete: true,
  generation: "edition",
  request: {
    ...newRequest(),
    rank: null,
    player_ids: [2, 1],
    analysis: {
      measures: ["avg_pts", "avg_minutes", "fg_pct"],
      minimums: [],
      having: [],
      within: [],
    },
  },
  group_count: 2,
  comparison: {
    first: 2,
    second: 1,
    differences: { avg_pts: 0, avg_minutes: 0.001, fg_pct: -0.1 },
  },
  rows: [2, 1].map((id, i) => ({
    player_id: id,
    player_name: i ? "West" : "Near",
    values: {
      avg_pts: 17,
      fg_pct: i ? 0.5 : 0.4,
      avg_minutes: i ? 22 : 22.001,
    },
    sample: { performances: i ? 3 : 2 },
    line: {
      pts: 17,
      minutes: 22,
      fg_pct: i ? 0.5 : 0.4,
      fgm: 4,
      fga: i ? 8 : 10,
    },
  })),
  notes: [],
} as unknown as GameResult;
const measured: GameResult = {
  ...data,
  rows: data.rows.map((r, i) => ({
    ...r,
    rate_inputs: { fg_pct: [4, i ? 8 : 10] },
  })),
};
it("labels direction and units, preserves the requested order, and distinguishes tiny gaps from ties", () => {
  const cols = requestedColumns(measured);
  render(
    <BoardHeadline
      columns={cols}
      result={measured}
      heading="Comparison"
      total={2}
      style="Comparison"
    />,
  );
  expect(screen.getByText("West by 10.0 percentage points")).toBeVisible();
  expect(screen.getByText("Near by less than 0.01")).toBeVisible();
  expect(screen.getAllByText("Tie")).toHaveLength(1);
  const missing = structuredClone(measured);
  delete missing.comparison!.differences.avg_minutes;
  expect(answerFor(missing).gaps.has("avg_minutes")).toBe(false);
  expect(answerFor(measured).gaps.get("avg_pts")?.signed).toBe("Tie");
  expect(screen.getByText("3 games")).toBeVisible();
  expect(screen.getByText("2 games")).toBeVisible();
  expect(tableColumns(data, cols, "Shooting", []).map((c) => c.title)).toEqual([
    "PPG",
    "MPG",
    "FG%",
    "FGM/G",
    "FGA/G",
  ]);
});
it("does not assign a value or a win to an unavailable comparison", () => {
  const one = { ...data, comparison: undefined, rows: data.rows.slice(0, 1) };
  render(
    <BoardHeadline
      columns={requestedColumns(one)}
      result={one}
      heading="Comparison"
      total={1}
      style="Classic"
    />,
  );
  expect(screen.getByText(/No qualifying sample/)).toHaveTextContent(
    "No difference calculated.",
  );
  expect(screen.queryByText(/minus/)).toBeNull();
});

it("labels only reciprocal opposing appearances as meetings, keeping samples in operand order", () => {
  const sides = [1, 2].map((player_id) => ({
    player_id,
    side: "opponent" as const,
  }));
  const request = {
    ...data.request,
    season: "2020-21",
    end_season: "2023-24",
    steps: [{ op: "or" as const, conditions: sides }],
  };
  render(
    <BoardHeadline
      result={{ ...data, request, rows: measured.rows.slice().reverse() }}
      columns={requestedColumns(data)}
      heading="Comparison"
      total={2}
      style="Comparison"
    />,
  );
  expect(screen.getByText("West by 10.0 percentage points")).toBeVisible();
  expect(
    screen.getByText(/Both appeared/).closest(".matchScope"),
  ).toHaveTextContent(
    /2020–21 through 2023–24.*Both appeared on opposing teams/,
  );
  expect(screen.getByText(/Small sample/)).toHaveTextContent("Near and West");
  expect(
    describeScope({
      ...request,
      steps: [
        { op: "or", conditions: [sides[0], { ...sides[1], state: "without" }] },
      ],
    }),
  ).not.toContain("Head to head");
  expect(describeScope({ ...request, player_ids: [1, 3] })).not.toContain(
    "Head to head",
  );
});

it("keeps a measured zero, no attempts, and missing evidence distinct", () => {
  const shots = {
    ...data,
    unit: "FG%",
    request: {
      ...data.request,
      metric: "fg_pct",
      calculation: "rate",
      analysis: undefined,
    },
    comparison: undefined,
    rows: data.rows.map((r, i) => ({
      ...r,
      value: i ? null : 0,
      sample: { ...r.sample, numerator: 0, denominator: i ? 0 : 5 },
    })),
  } as GameResult;
  render(
    <BoardHeadline
      result={shots}
      columns={requestedColumns(shots)}
      heading="Comparison"
      total={2}
      style="Classic"
    />,
  );
  for (const label of [
    "0 FGM / 5 FGA",
    "0.0%",
    "Undefined",
    "0 FGM / 0 FGA · No attempts",
  ])
    expect(screen.getByText(label)).toBeVisible();
  const empty = shots.rows[1];
  expect(
    valueText(shots, {
      ...empty,
      sample: { ...empty.sample, denominator: null },
    }),
  ).toBe("Missing");
});

function scoring(
  points: number[],
  delta?: number,
  names = ["Tyrese Maxey", "Jayson Tatum", "Luka Dončić"],
): GameResult {
  const rows = points.map((value, i) => ({
    player_id: i + 1,
    player_name: names[i],
    value,
    sample: { performances: [70, 16, 64][i] },
  }));
  return {
    request: {
      ...newRequest(),
      rank: null,
      player_ids: rows.map((r) => r.player_id),
      metric: "pts",
      calculation: "average",
    },
    group_count: rows.length,
    complete: true,
    generation: "edition",
    rows,
    notes: [],
    comparison:
      delta == null
        ? undefined
        : { first: 1, second: 2, differences: { primary: delta } },
  } as unknown as GameResult;
}
function headline(result: GameResult) {
  return render(
    <BoardHeadline
      result={result}
      columns={requestedColumns(result)}
      heading="Comparison"
      total={result.group_count}
      style="Classic"
    />,
  );
}

it.each([
  ["fg3m", "made at least 5 threes"],
  ["ftm", "made at least 5 free throws"],
  ["fga", "attempted at least 5 field goals"],
  ["fg3a", "attempted at least 5 threes"],
  ["blk", "blocked at least 5 shots"],
  ["fg_pct", "shot at least 50% from the field"],
] as const)(
  "describes the action in a count of games filtering %s",
  (stat, verb) => {
    const r = answer("count");
    r.request.steps = [{ stat, min_value: stat === "fg_pct" ? 0.5 : 5 }];
    const { container } = headline(r);
    for (const el of [container, copyCard(container)])
      expect(el).toHaveTextContent("Sam Wing " + verb + " in 6 games");
  },
);

it("explains a difference from the signed unrounded answer even when table order changes", () => {
  const result = scoring([1980 / 70, 348 / 16], 1980 / 70 - 348 / 16);
  result.rows.reverse();
  const { container } = headline(result);
  expect(
    [...container.querySelectorAll("h2")].map((h) => h.textContent),
  ).toEqual(["Tyrese Maxey", "Jayson Tatum"]);
  expect(container).toHaveTextContent("70 GP");
  expect(container).toHaveTextContent("16 GP");
  expect(container).toHaveTextContent(
    "Maxey averaged 6.5 more points per game than Tatum.",
  );
  expect(container).toHaveTextContent("All appearances");
  expect(container).not.toHaveTextContent(/qualifying games/i);
});
it("puts the span and population before a multi-season comparison even with one measure and equal GP", () => {
  const result = scoring([20, 18], 2, ["Pat Reed", "Max Kent"]);
  result.request.season = "2022-23";
  result.request.end_season = "2025-26";
  result.rows[1].sample = { ...result.rows[0].sample };
  const { container } = headline(result);
  expect(container).toHaveTextContent(
    /2022–23 through 2025–26.*All appearances.*Pat Reed.*Max Kent/i,
  );
});

it("does not turn rounding into a tie or collapse identical surnames", () => {
  const { container } = headline(
    scoring([12.301, 12.304], -0.003, ["Jalen Williams", "Jaylin Williams"]),
  );
  expect(container).toHaveTextContent(
    "Jaylin Williams averaged less than 0.01 more points per game than Jalen Williams.",
  );
});
it("keeps a three-player list in order and identifies joint leaders dynamically", () => {
  const { container } = headline(scoring([24, 25.25, 25.25]));
  expect(
    [...container.querySelectorAll("h2")].map((h) => h.textContent),
  ).toEqual(["Tyrese Maxey", "Jayson Tatum", "Luka Dončić"]);
  expect(container).toHaveTextContent(
    "Tatum and Dončić tied for the lead in this group with 25.3 PPG.",
  );
});
it("uses percentage points and reports a true tie without declaring a winner", () => {
  const result = scoring([0.495, 0.5], -0.005);
  result.request.metric = "fg_pct";
  result.request.calculation = "rate";
  result.unit = "FG%";
  result.rows.forEach((row, i) =>
    Object.assign(row.sample, { numerator: i ? 100 : 99, denominator: 200 }),
  );
  const pair = headline(result);
  expect(pair.container).toHaveTextContent(
    "Tatum led Maxey in FG% by 0.5 percentage points.",
  );
  pair.unmount();
  expect(headline(scoring([23, 23], 0)).container).toHaveTextContent(
    "Maxey and Tatum tied in PPG.",
  );
});

it("shows the complete single-line Classic answer, including the sample and season", () => {
  const result = scoring([2207 / 71], undefined, ["Allen Iverson"]);
  result.request.season = "2000-01";
  result.rows[0].sample.performances = 71;
  expect(headline(result).container).toHaveTextContent(
    "Allen Iverson averaged 31.1 points in 71 games during the 2000–01 regular season.",
  );
});

it("compares team records in games only when the sample sizes match", () => {
  function teams(games: number, wins: number) {
    const data = scoring([53 / 82, wins / games], 53 / 82 - wins / games);
    data.request = {
      ...data.request,
      player_ids: null,
      subject: "team",
      group_by: "team",
      team_ids: [1, 2],
      calculation: "record",
    };
    data.rows = data.rows.map((row, i) => ({
      ...row,
      player_id: null,
      player_name: null,
      team_id: i + 1,
      team_name: i ? "Boston Celtics" : "Los Angeles Lakers",
      sample: {
        ...row.sample,
        performances: i ? games : 82,
        wins: i ? wins : 53,
        losses: i ? games - wins : 29,
      },
    }));
    return data;
  }
  const same = headline(teams(82, 56));
  expect(same.container).toHaveTextContent(
    "The Boston Celtics won 3 more games than the Los Angeles Lakers.",
  );
  same.unmount();
  // A smaller number of wins can still mean the higher percentage.
  const shorter = headline(teams(40, 29));
  expect(shorter.container).toHaveTextContent(
    "The Boston Celtics led the Los Angeles Lakers in win percentage by 7.9 percentage points.",
  );
  expect(shorter.container).not.toHaveTextContent("more games");
});

it("keeps shot volume and the absence of a shot minimum on every exported card, including ties", () => {
  const ranked: GameResult = {
    ...data,
    request: {
      ...newRequest(),
      rank: "desc",
      metric: "fg3_pct",
      minimum: 10,
      calculation: "rate",
    },
    unit: "3P%",
    comparison: undefined,
    rows: data.rows.map((r, i) => ({
      ...r,
      rank: 1,
      tied: 2,
      value: 1,
      sample: {
        ...r.sample,
        performances: 20 + i,
        numerator: i ? 1 : 3,
        denominator: i ? 1 : 3,
      },
    })),
  };
  for (const style of ["Classic", "Minimal", "Comparison", "Context"]) {
    const { container, unmount } = render(
      <article>
        <BoardHeadline
          result={ranked}
          columns={requestedColumns(ranked)}
          heading="3P% leaders"
          total={2}
          style={style}
        />
      </article>,
    );
    const card = container.querySelector("article")!;
    for (const view of [card, copyCard(card)]) {
      expect(view).toHaveTextContent("3 3PM / 3 3PA");
      expect(view).toHaveTextContent("1 3PM / 1 3PA");
      expect(view).toHaveTextContent("No minimum attempts for 3P%");
      expect(view).toHaveTextContent("10 games per player");
    }
    unmount();
  }
});

it("displays defensive ratings at the available precision without changing the score used for ordering", () => {
  const result: GameResult = {
    ...data,
    request: {
      ...newRequest(),
      subject: "team",
      metric: "def_rating",
      calculation: "rate",
      group_by: "team",
    },
  };
  const [column] = requestedColumns(result);
  const row = { ...data.rows[0], value: 106.2 };
  expect(column.show(row)).toBe("106.2");
  const sample = { ...row.sample, numerator: 8846, denominator: 8306 };
  const raw = { ...row, sample, value: 884600 / 8306 };
  expect(column.show(raw)).toBe("106.50");
  expect(column.get(raw)).toBe(884600 / 8306);
  expect(
    column.show({
      ...row,
      sample: { ...sample, numerator: 1062, denominator: 1000 },
    }),
  ).toBe("106.20");
});

it.each(["Classic", "Context", "Minimal", "Comparison"])(
  "caps nine requested measures in %s without removing any table columns",
  (style) => {
    const dense: GameResult = {
      ...data,
      request: {
        ...data.request,
        analysis: {
          ...data.request.analysis!,
          measures: [
            "avg_pts",
            "avg_reb",
            "avg_ast",
            "avg_tov",
            "avg_minutes",
            "avg_blk",
            "fg_pct",
            "fg3_pct",
            "ft_pct",
          ],
        },
      },
      rows: data.rows.map((row, i) => ({
        ...row,
        player_name: i
          ? "Alessandro Alexander-Williams Jr."
          : "Alexander Alexander-Williams III",
        team_abbrs: ["PHI"],
        values: { ...row.values, avg_reb: 5, avg_ast: 2 },
      })),
    };
    const columns = requestedColumns(dense);
    const table = tableColumns(dense, columns, "Compact", []);
    expect(table).toHaveLength(9);
    const { container, rerender } = render(
      <BoardHeadline
        result={dense}
        heading="Comparison"
        total={2}
        columns={columns}
        style={style}
      />,
      {
        wrapper: function Preferences({ children }) {
          return (
            <Settings.Provider value={usePreferences()}>
              {children}
            </Settings.Provider>
          );
        },
      },
    );
    const subjects = container.querySelectorAll(".paired .cardSubject");
    expect(subjects).toHaveLength(2);
    for (const subject of subjects) {
      expect(subject.querySelectorAll(".singleStats b")).toHaveLength(2);
      expect(subject).toHaveTextContent(/PPG.*RPG/);
      expect(subject).not.toHaveTextContent("APG");
    }
    expect(subjects[0].getAttribute("style")).not.toBe(
      subjects[1].getAttribute("style"),
    );
    expect(
      container.querySelectorAll(".byStat > div").length,
    ).toBeLessThanOrEqual(2);
    const third = { ...dense.rows[0], player_id: 3, player_name: "Third" };
    const stacked = {
      ...dense,
      request: { ...dense.request, player_ids: [2, 1, 3] },
      group_count: 3,
      rows: [...dense.rows, third],
      comparison: undefined,
    };
    rerender(
      <BoardHeadline
        result={stacked}
        heading="Comparison"
        total={3}
        columns={columns}
        style={style}
      />,
    );
    expect(container.querySelectorAll(".stacked .cardSubject")).toHaveLength(3);
    expect(answerFor({ ...stacked, request: dense.request }).layout).toBe(
      "conflict",
    );
    expect(container.querySelectorAll(".singleStats b")).toHaveLength(6);
    const single = {
      ...dense,
      rows: dense.rows.slice(0, 1),
      request: { ...dense.request, player_ids: [2] },
      comparison: undefined,
    };
    rerender(
      <BoardHeadline
        result={single}
        heading="Stat line"
        total={1}
        columns={columns}
        style={style}
      />,
    );
    expect(container.querySelectorAll(".singleStats b")).toHaveLength(
      style === "Minimal" ? 2 : 3,
    );
    expect(container.querySelector(".barTrack")).toBeNull();
    expect(container.querySelector("p")?.textContent).not.toMatch(
      /17.0|17 PPG/,
    );
  },
);
it("keeps two distinct ordered windows on a single-measure card", () => {
  const current = scoring([15, 20], -5);
  const row = current.rows[0];
  const id = row.player_id!;
  const withOrder = (before: boolean): GameResult => ({
    ...current,
    rows: [row],
    group_count: 1,
    comparison: undefined,
    request: {
      ...current.request,
      player_ids: [id],
      steps: [
        { wl: "W" },
        ...(before ? [{ last: 5 }] : []),
        { player_id: 32, state: "without" },
        ...(before ? [] : [{ last: 5 }]),
      ],
    },
  });
  const build = (before: boolean) => {
    const r = withOrder(before);
    return (
      <BoardHeadline
        result={r}
        columns={requestedColumns(r)}
        heading="Stat line"
        style="Classic"
        total={1}
      />
    );
  };
  const { container, rerender } = render(build(true));
  expect(container).toHaveTextContent(
    /Wins → Last 5 games played by Tyrese Maxey → Team without/,
  );
  expect(container.querySelector(".hero")).toHaveTextContent("PPG");
  expect(container.querySelector(".hero")).not.toHaveTextContent("Stat line");
  rerender(build(false));
  expect(container).toHaveTextContent(
    /Wins → Team without .* → Last 5 games played by Tyrese Maxey/,
  );
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "distinguishes the single team shooting from its opponent in %s and Share",
  (style) => {
    const result: GameResult = {
      ...data,
      comparison: undefined,
      group_count: 1,
      request: {
        ...newRequest(),
        subject: "team",
        team_ids: [2],
        opponent_ids: [3],
        group_by: "team",
        metric: "fg3_pct",
        calculation: "rate",
        rank: null,
      },
      unit: "3P%",
      identities: {
        players: [],
        teams: [
          { id: 2, name: "Team Two" },
          { id: 3, name: "Team Three" },
        ],
      },
      rows: [
        {
          ...data.rows[0],
          team_id: 2,
          team_name: "Team Two",
          player_id: null,
          player_name: null,
          value: 0.4,
          sample: { ...data.rows[0].sample, numerator: 8, denominator: 20 },
        },
      ],
    };
    const { container } = render(
      <BoardHeadline
        result={result}
        heading="3P%"
        columns={requestedColumns(result)}
        total={1}
        style={style}
      />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(
        style === "Classic"
          ? /Team Two.*40.0%.*3P%.*against Team Three/
          : /Team Two.*Against Team Three.*40.0%.*3P%/,
      );
      expect(card.textContent?.match(/Team Three/g)).toHaveLength(1);
      expect(card).not.toHaveTextContent(/led|tied|higher/i);
    }
  },
);

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps the qualifying minutes and selected rate distinct in %s and standalone graphics",
  (style) => {
    const ranked: GameResult = {
      ...data,
      request: {
        ...newRequest(),
        rank: "desc",
        group_by: "player",
        metric: "ts_pct",
        calculation: "rate",
        steps: [{ last: 50 }, { wl: "W" }],
        analysis: {
          version: "1",
          measures: ["total_minutes", "ts_pct"],
          rank_by: "ts_pct",
          within: [],
          minimums: [{ stat: "games", minimum: 25, by: ["player"] }],
          having: [{ column: "total_minutes", op: "ge", value: 1000 }],
        },
      },
      unit: "TS%",
      complete: true,
      rows: [
        {
          ...data.rows[0],
          rank: 1,
          tied: 1,
          sample: { ...data.rows[0].sample, performances: 44 },
          values: { total_minutes: null, ts_pct: 0.625 },
          missing: ["total_minutes"],
          evidence: {
            eligibility_complete: true,
            membership_complete: true,
            sample_complete: true,
            uncertain_measures: [],
            value_ranges: {},
            position_complete: true,
            ties_complete: true,
            verified_rank: 1,
            verified_tied: 1,
            rank_range: null,
          },
          rate_inputs: { ts_pct: [1000, 1600] },
        },
      ],
      note_info: [
        { code: "missing_input", key: "total_minutes", count: 2 },
        null,
      ],
      notes: [
        "Minutes played · total unavailable for 2 groups.",
        "Another material warning.",
      ],
    };
    const cols = requestedColumns(ranked);
    expect(cols.map((c) => c.key)).toEqual(["ts_pct", "total_minutes"]);
    const { container } = render(
      <BoardHeadline
        result={ranked}
        columns={cols}
        heading="TS% leaders"
        total={2}
        style={style}
      />,
    );
    for (const v of [container, copyCard(container)]) {
      expect(v).toHaveTextContent(/62.5%.*44 games/);
      expect(v).toHaveTextContent(
        /Last 50 games → Wins.*25\+ games.*1,000\+ total minutes/,
      );
      expect(v).toHaveTextContent("No minimum attempts for TS%");
      expect(v).toHaveTextContent(
        "Minutes cutoff met · Exact time unavailable",
      );
      expect(v).toHaveTextContent("Exact minutes unavailable for 2 players");
      expect(v).toHaveTextContent("Another material warning.");
      expect(v).not.toHaveTextContent(/After grouping|Missing MINUTES/);
    }
  },
);

it("distinguishes a qualification on averages from a minimum sample", () => {
  const r: GameResult = {
    ...data,
    complete: true,
    request: {
      ...newRequest(),
      rank: "desc",
      metric: "reb",
      group_by: "player",
      calculation: "average",
      minimum: 1,
      analysis: {
        ...data.request.analysis!,
        measures: ["avg_reb", "avg_pts"],
        rank_by: "avg_reb",
        having: [
          { column: "avg_pts", op: "ge", value: 15 },
          { column: "avg_reb", op: "ge", value: 5 },
        ],
      },
    },
    rows: [
      {
        ...data.rows[0],
        rank: 1,
        tied: 1,
        value: 8,
        values: { avg_reb: 8, avg_pts: 20 },
      },
    ],
  };
  const { container } = headline(r);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /15\+ points per game.*5\+ rebounds per game.*No minimum games/i,
    );
  }
  r.request.minimum = 20;
  expect(headline(r).container).not.toHaveTextContent(/No minimum games/);
});

it("distinguishes player appearances from the games a teammate missed on a club leaderboard", () => {
  const r: GameResult = {
    ...data,
    complete: true,
    request: {
      ...newRequest(),
      season: "2025-26",
      metric: "ast",
      calculation: "total",
      team_ids: [455],
      steps: [{ player_id: 12, state: "missed" }],
    },
    identities: {
      players: [{ id: 12, name: "Pat Moon" }],
      teams: [{ id: 455, name: "East Comets", abbr: "EC" }],
    },
    matched: { ...data.rows[0].sample, games: 3, team_games: 3, teams: 1 },
    rows: [
      {
        ...data.rows[0],
        rank: 1,
        tied: 1,
        value: 14,
        game_ids: ["a", "c"],
        sample: {
          ...data.rows[0].sample,
          games: 2,
          total: 14,
          start_date: "2025-12-13",
          end_date: "2026-01-02",
        },
      },
    ],
  };
  const check = headline(r);
  for (const card of [check.container, copyCard(check.container)]) {
    expect(card).toHaveTextContent(
      /14 AST.*2 of 3 team games.*Near led the East Comets in total assists across the games Pat Moon missed.*2025–26 regular season/,
    );
    expect(card).not.toHaveTextContent(/qualifying players|Team games missed/);
  }
  check.rerender(
    <BoardHeadline
      result={r}
      columns={requestedColumns(r)}
      style="Context"
      heading="Assists"
      total={r.group_count}
    />,
  );
  expect(copyCard(check.container)).toHaveTextContent(
    /2 of 3 team games.*Player appearances · Dec 13, 2025.*Jan 2, 2026/,
  );
  r.rows[0].game_ids = ["a", "a"];
  expect(headline(r).container).not.toHaveTextContent("2 of 3");
  r.rows[0].game_ids = ["a", "c"];
  r.excluded = 1;
  expect(headline(r).container).not.toHaveTextContent("2 of 3");
  r.request.steps.push({ wl: "W" });
  const card = headline(r).container;
  expect(card).toHaveTextContent(/Team games missed by Pat Moon.*Wins/i);
  expect(card).not.toHaveTextContent("across the games Pat Moon missed");
});
it("keeps the appearance count with a role leaderboard and makes small samples visible", () => {
  const ranked: GameResult = {
    ...data,
    complete: true,
    request: {
      ...newRequest(),
      rank: "desc",
      group_by: "player",
      calculation: "average",
      minimum: 1,
      metric: "pts",
      steps: [{ field: "role", value: "bench" }],
    },
    rows: [{ ...data.rows[0], rank: 1, tied: 1, value: 23 }],
    note_info: [{ code: "roles" }],
    notes: ["Roles use trusted starters on each game date."],
  };
  const { container } = headline(ranked);
  for (const v of [container, copyCard(container)]) {
    expect(v).toHaveTextContent(/23.0 PPG.*2 bench appearances/);
    expect(v).toHaveTextContent("Small sample");
    expect(v).toHaveTextContent("No minimum games");
    expect(v).not.toHaveTextContent(/Role bench|Roles use trusted/);
  }
});

it("leads a Classic multi-stat comparison with the requested finding and preserves each line", () => {
  const { container } = render(
    <BoardHeadline
      result={data}
      columns={requestedColumns(data)}
      heading="Comparison"
      total={2}
      style="Classic"
    />,
  );
  expect(container.querySelector(".matchSummary")).toHaveTextContent(
    "Near and West tied in PPG.",
  );
  expect(container.querySelectorAll(".paired .singleStats b")).toHaveLength(6);
});
it("describes first place only when the placement and ties are known", () => {
  const ranked = {
    ...data,
    complete: true,
    request: {
      ...newRequest(),
      rank: "desc" as const,
      metric: "pts" as const,
      calculation: "average" as const,
    },
    rows: [{ ...data.rows[0], value: 23, rank: 1, tied: 1 }],
  };
  const props = {
    columns: requestedColumns(ranked),
    heading: "Scoring leaders",
    total: 1,
    style: "Classic",
  };
  const { container, rerender } = render(
    <BoardHeadline result={ranked} {...props} />,
  );
  expect(container).toHaveTextContent(
    "Near led qualifying players with 23.0 points per game.",
  );
  rerender(
    <BoardHeadline
      result={{ ...ranked, complete: false, rank_complete: false }}
      {...props}
    />,
  );
  expect(container).not.toHaveTextContent(/led qualifying|#1/);
});

it("states the tie and attempts before the table without presenting an arbitrary first winner", () => {
  const result = {
    ...data,
    complete: true,
    unit: "FT%",
    request: {
      ...newRequest(),
      rank: "desc" as const,
      calculation: "rate" as const,
      metric: "ft_pct" as const,
    },
    rows: data.rows.map((row, i) => ({
      ...row,
      value: 1,
      rank: 1,
      tied: 8,
      sample: { ...row.sample, numerator: i + 1, denominator: i + 1 },
    })),
  };
  const { container } = render(
    <BoardHeadline
      result={result}
      columns={requestedColumns(result)}
      heading="FT% leaders"
      total={8}
      style="Classic"
    />,
  );
  expect(container).toHaveTextContent("8 tied for first");
  expect(container).toHaveTextContent(
    "The leaders each shot 100.0% from the line.",
  );
  expect(container).toHaveTextContent("No minimum attempts for FT%");
  expect(container).not.toHaveTextContent(/West led|Near led/);
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "puts a win filter on the correct side of the window in %s and its graphic",
  (style) => {
    const r = scoring([23 / 5]);
    const q = r.request;
    q.season = "2025-26";
    q.metric = "ast";
    q.steps = [{ last: 9 }, { wl: "W" }];
    r.rows[0].sample.performances = 5;
    const view = () => (
      <BoardHeadline
        result={r}
        columns={requestedColumns(r)}
        style={style}
        total={1}
        heading="Player"
      />
    );
    const { container, rerender } = render(view());
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/looking back up to 9 games/i);
      expect(el).not.toHaveTextContent(/that stretch/);
      expect(el).toHaveTextContent(/4.6\s*APG/);
      expect(el).toHaveTextContent(/5 wins/i);
      expect(el).not.toHaveTextContent(/last 9 wins/);
      if (style === "Classic") {
        expect(el.querySelector(".hero")).toHaveTextContent(
          /Last 9 games requested.*wins/i,
        );
        expect(el).toHaveTextContent(/averaged 4.6 assists/);
      }
    }
    q.steps.reverse();
    r.rows[0].sample.performances = 9;
    r.rows[0].value = 46 / 9;
    rerender(view());
    for (const el of [container, copyCard(container)]) {
      expect(el.querySelector(".hero")).toHaveTextContent(/last 9 wins/i);
      expect(el).toHaveTextContent(/5.1\s*APG/);
      expect(el).not.toHaveTextContent(/in last 9 games/i);
    }
  },
);

it("distinguishes close ranks and labels the required road losses without technical repetitions", () => {
  const r = scoring([195 / 18, 215 / 20, 235 / 22], undefined, [
    "Alex Wing",
    "Morgan Ball",
    "Ari Score",
  ]);
  r.request = {
    ...r.request,
    player_ids: undefined,
    subject: "player",
    rank: "desc",
    metric: "reb",
    steps: [{ venue: "away" }, { wl: "L" }],
    analysis: {
      version: "1",
      measures: ["avg_reb"],
      rank_by: "avg_reb",
      top: 3,
      minimums: [{ stat: "games", minimum: 15, by: ["player"] }],
      within: [],
      having: [],
    },
  };
  r.rows.forEach((row, i) => {
    row.rank = i + 1;
    row.sample.performances = [18, 20, 22][i];
    row.values = { avg_reb: row.value as number };
  });
  r.qualified_group_count = 236;
  const column = requestedColumns(r)[0];
  expect(r.rows.map(column.show)).toEqual(["10.83", "10.75", "10.7"]);
  const { container } = headline(r);
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent(/10.83\s*RPG/);
    expect(el).toHaveTextContent(/18 road losses/i);
    expect(el).toHaveTextContent(/Minimum 15 road losses per player/i);
    expect(el).toHaveTextContent(/Top 3 including ties/i);
    expect(el).not.toHaveTextContent(/Rank by|overall|no minimum|→/i);
  }
});

it("states the number of head-to-head games only when both players have those actual games", () => {
  const r = scoring([30, 20], 10);
  r.request.steps = [
    {
      op: "or",
      conditions: [1, 2].map((player_id) => ({ player_id, side: "opponent" })),
    },
  ];
  r.rows.forEach((row) => {
    row.game_ids = ["a", "b"];
    row.sample.performances = 2;
  });
  expect(headline(r).container).toHaveTextContent("2 head-to-head games");
  // Repeated drills and conflicting subjects invalidate the comparison
  // even if the two rows still report exactly the same game identifiers.
  for (const conflict of ["subject", "drill"]) {
    const invalid = structuredClone(r);
    if (conflict === "subject") invalid.rows[0].group = { player: 2 };
    else for (const row of invalid.rows) row.drill_index = 0;
    const a = answerFor(invalid);
    expect(a.comparable).toBe(false);
    expect(a.meetings?.shared).toBeUndefined();
    const fallback = planBoard(invalid, 2, a);
    expect(fallback.canCompare).toBeFalsy();
    const face = headline(invalid).container;
    for (const view of [face, copyCard(face)]) {
      expect(view).not.toHaveTextContent(
        /2 head-to-head games|10\.0 more|Both appeared/i,
      );
      expect(view).toHaveTextContent("Shared games unverified");
    }
  }
  r.rows[1].game_ids = ["a", "c"];
  expect(headline(r).container).not.toHaveTextContent("2 head-to-head games");
});

it.each(["Context", "Comparison", "Minimal"])(
  "keeps the sample once on a %s game list",
  (style) => {
    const r: GameResult = {
      ...data,
      comparison: undefined,
      request: {
        ...newRequest(),
        season: "2025-26",
        player_ids: [2],
        rank: null,
        calculation: "games",
        steps: [{ last: 3 }],
      },
      unit: "games",
      group_count: 1,
      rows: [
        {
          ...data.rows[0],
          value: [],
          sample: {
            ...data.rows[0].sample,
            performances: 3,
            wins: 2,
            losses: 1,
          },
        },
      ],
    };
    const { container } = render(
      <BoardHeadline
        result={r}
        heading="Latest"
        columns={requestedColumns(r)}
        style={style}
        total={1}
      />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(
        card.textContent?.replaceAll("\u00a0", " ").match(/Last 3 games/gi),
      ).toHaveLength(1);
      expect(card).toHaveTextContent("2025–26 regular season");
      expect(card).toHaveTextContent("2–1");
    }
  },
);
it("describes a short requested line without referring to 'these averages'", () => {
  const result = {
    ...data,
    group_count: 1,
    request: {
      ...data.request,
      season: "2025-26",
      player_ids: [2],
      opponent_ids: [11],
      analysis: {
        ...data.request.analysis!,
        measures: ["avg_pts" as const, "avg_ast" as const],
      },
    },
    rows: [
      { ...data.rows[0], values: { ...data.rows[0].values, avg_ast: 2.4 } },
    ],
    identities: {
      players: [],
      teams: [{ id: 11, name: "Boston Celtics", abbr: "BOS" }],
    },
  };
  const { container } = render(
    <BoardHeadline
      result={result}
      heading="Two measures"
      columns={requestedColumns(result)}
      style="Classic"
      total={1}
    />,
  );
  expect(container.querySelector(".matchSummary")).toHaveTextContent(
    /Near .*2 games against the Boston Celtics during the 2025–26 regular season/,
  );
  expect(container).not.toHaveTextContent(/these averages|these numbers/i);
});

it("does not suggest a qualifying floor for unfiltered cumulative standings", () => {
  const all = {
    ...data,
    complete: true,
    request: {
      ...newRequest(),
      rank: "desc" as const,
      metric: "stl" as const,
      calculation: "total" as const,
      minimum: 1,
      subject: "player" as const,
      group_by: "player" as const,
    },
    rows: [{ ...data.rows[0], value: 113, rank: 1, tied: 1 }],
  };
  const display = (minimum: number) => (
    <BoardHeadline
      result={{ ...all, request: { ...all.request, minimum } }}
      columns={requestedColumns(all)}
      heading="STL leaders"
      total={32}
      style="Classic"
    />
  );
  const { container, rerender } = render(display(1));
  expect(container).toHaveTextContent("Near led the NBA with 113 steals.");
  rerender(display(20));
  expect(container).not.toHaveTextContent(/among all players|led the NBA/);
  for (const [metric, statement] of [
    ["fg3a", "Near attempted an NBA-high 113 threes."],
    ["fgm", "Near made an NBA-high 113 field goals."],
  ] as const) {
    const r = { ...all, request: { ...all.request, metric } };
    rerender(
      <BoardHeadline
        result={r}
        columns={requestedColumns(r)}
        heading="Leaders"
        total={32}
        style="Classic"
      />,
    );
    expect(container).toHaveTextContent(statement);
    r.request.minimum = 20;
    rerender(
      <BoardHeadline
        result={r}
        columns={requestedColumns(r)}
        heading="Leaders"
        total={32}
        style="Classic"
      />,
    );
    expect(container).not.toHaveTextContent(/NBA-high/);
  }
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "distinguishes a lookback cap from the number of games and keeps the opponent in %s",
  (style) => {
    const r = scoring([95]);
    const q = r.request;
    Object.assign(q, {
      subject: "team",
      group_by: "team",
      team_ids: [9],
      opponent_ids: [10],
      player_ids: [],
      steps: [{ last: 100 }, { venue: "away" }, { wl: "W" }],
    });
    r.identities = {
      players: [],
      teams: [
        { id: 9, name: "North Clubs" },
        { id: 10, name: "South Stars" },
      ],
    };
    Object.assign(r.rows[0], {
      player_id: null,
      player_name: null,
      team_id: 9,
      team_name: "North Clubs",
    });
    r.rows[0].sample.performances = 3;
    const element = () => (
      <BoardHeadline
        result={r}
        columns={requestedColumns(r)}
        heading="Team"
        total={1}
        style={style}
      />
    );
    const { container, rerender } = render(element());
    const check = () => {
      for (const el of [container, copyCard(container)]) {
        expect(el).toHaveTextContent(/North Clubs/);
        expect(el).toHaveTextContent(/South Stars/);
        expect(el).toHaveTextContent(/up to 100 games/i);
        expect(el).toHaveTextContent(/3 road wins/);
        expect(el).not.toHaveTextContent(
          /in last 100 games|last 100 road wins/i,
        );
      }
    };
    check();
    q.opponent_ids = [];
    q.steps.unshift({ side: "opponent", ids: [10] });
    rerender(element());
    check();
    q.steps = [{ side: "opponent", ids: [10] }, { last: 100 }];
    rerender(element());
    expect(container).toHaveTextContent(/up to 100 games/i);
    for (const card of [container, copyCard(container)]) {
      expect(card.querySelector(".hero")).toHaveTextContent(
        /up to 100 games against the South Stars/i,
      );
      expect(card).toHaveTextContent(/3 games against the South Stars/);
    }
    expect(container).not.toHaveTextContent("last 100 requested");
    r.identities!.teams[1].abbr = "SST";
    rerender(element());
    expect(container.querySelector(".hero")).toHaveTextContent(
      /up to 100 meetings with SST/i,
    );
  },
);

it("distinguishes the recorded sample from a career in the graphic and on the card", () => {
  const r = scoring([21.2]);
  Object.assign(r.request, {
    season: "1999-00",
    end_season: "2023-24",
    opponent_ids: [7],
  });
  r.identities = {
    teams: [{ id: 7, name: "South Stars", abbr: "STR" }],
    players: [],
  };
  r.note_info = [{ code: "career" }];
  r.notes = ["Career and all-time coverage begins in 1999-00."];
  Object.assign(r.rows[0].sample, {
    start_date: "2000-02-03",
    end_date: "2001-04-15",
  });
  const { container } = headline(r);
  for (const el of [container, copyCard(container)]) {
    expect(el.querySelector(".hero")).toHaveTextContent(/since 1999–00/i);
    expect(el.querySelector(".hero")).not.toHaveTextContent(/career/i);
    expect(el).toHaveTextContent(/Earlier games excluded/);
    expect(el).toHaveTextContent(/Feb 2000 to Apr 2001/);
    expect(el).toHaveTextContent(
      /70 regular-season games against the South Stars/,
    );
  }
});
it.each(["Classic", "Comparison", "Minimal", "Context"])(
  "shows when the actual games were played in a %s career line",
  (style) => {
    const r = scoring([21.2]);
    Object.assign(r.request, {
      season: "1999-00",
      end_season: "2023-24",
      opponent_ids: [7],
    });
    r.identities = {
      teams: [{ id: 7, name: "South Stars", abbr: "STR" }],
      players: [],
    };
    r.note_info = [{ code: "career" }];
    r.notes = ["Career and all-time coverage begins in 1999-00."];
    r.rows[0].team_abbrs = ["MEM", "UTA"];
    Object.assign(r.rows[0].sample, {
      start_date: "2006-01-06",
      end_date: "2019-03-18",
    });
    const renderLine = () => (
      <BoardHeadline
        result={r}
        columns={requestedColumns(r)}
        heading=""
        total={1}
        style={style}
      />
    );
    const { container, rerender } = render(renderLine());
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(/For MEM and UTA/);
      expect(card).toHaveTextContent(
        style === "Context"
          ? /Jan 6, 2006.*Mar 18, 2019/
          : /Jan 2006 to Mar 2019/,
      );
      expect(card.querySelector(".hero")).toHaveTextContent(
        /Career search.*vs STR/,
      );
      expect(card).toHaveTextContent("League data since 1999–00");
      expect(card).not.toHaveTextContent(/earlier games|debut/i);
    }
    r.notes = [];
    rerender(renderLine());
    expect(container).not.toHaveTextContent(/Career search/i);
    expect(container).toHaveTextContent("1999–00 through 2023–24");
    expect(container).toHaveTextContent(/2006.*2019/);
  },
);
it("keeps a resolved points threshold and range without the parser lesson on a count card", () => {
  const r = answer("count");
  r.request.season = "2011-12";
  r.request.end_season = "2013-14";
  r.request.steps = [{ stat: "pts", min_value: 20 }];
  r.note_info = [{ code: "game_threshold" }, null];
  r.notes = [
    "A game threshold without a comparison means at least that much. Say exactly to require equality.",
    "Results exclude unverified games.",
  ];
  Object.assign(r.rows[0].sample, {
    start_date: "2011-12-25",
    end_date: "2014-04-12",
  });
  const { container } = headline(r);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /scored at least 20 points in 6 regular-season games/,
    );
    expect(card).toHaveTextContent("2011–12 through 2013–14");
    expect(card).toHaveTextContent("Results exclude unverified games.");
    expect(card).not.toHaveTextContent(
      /threshold without a comparison|Dec 2011/,
    );
  }
});
it("leads a game list filtered by outcome with scoring instead of a tautological record", () => {
  const r = scoring([0]);
  r.request.calculation = "games";
  r.request.steps = [{ last: 6 }, { venue: "away" }, { wl: "W" }];
  Object.assign(r.rows[0].sample, {
    performances: 1,
    wins: 1,
    losses: 0,
    totals: { pts: 27, ast: 6, reb: 4 },
  });
  const { container } = headline(r);
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent(
      /Most recent appearances.*up to 6.*→ Road wins.*Tyrese Maxey scored 27 points in 1 road win/i,
    );
    expect(el).not.toHaveTextContent(/1–0/);
  }
});
it("expresses the actual filter after a full window rather than substituting the last wins", () => {
  const r = scoring([21.2]);
  r.request.steps = [{ last: 8 }, { wl: "W" }];
  r.rows[0].sample.performances = 8;
  const { container } = headline(r);
  expect(container.querySelector(".matchSummary")).toHaveTextContent(
    /8 wins among his last 8 games/,
  );
  expect(container).not.toHaveTextContent(/from that stretch|last 8 wins/);
});
it("names a complete calendar month with the averages and retains the exact limits for a partial one", () => {
  const r = scoring([12.3]);
  Object.assign(r.request, {
    season: "2023-24",
    start_date: "2024-02-01",
    end_date: "2024-02-29",
    analysis: { ...data.request.analysis!, measures: ["avg_pts", "avg_reb"] },
  });
  r.rows[0].values = { avg_pts: 12.3, avg_reb: 7.1 };
  const { container } = headline(r);
  for (const el of [container, copyCard(container)]) {
    expect(el.querySelector(".matchSummary")).toHaveTextContent(
      /12.3 points and 7.1 rebounds.*February 2024/,
    );
    expect(el).toHaveTextContent("2023–24 regular season");
    expect(el.querySelector(".hero")).toHaveTextContent("Feb 2024");
    expect(el).not.toHaveTextContent("Feb 1 –");
  }
  r.request.end_date = "2024-02-28";
  const subset = headline(r).container;
  expect(subset.querySelector(".matchSummary")).toHaveTextContent(
    /Feb 1 through Feb 28, 2024/,
  );
  expect(subset).not.toHaveTextContent("during February 2024");
  expect(subset.querySelector(".hero")).not.toHaveTextContent("Feb 2024");
});

it("does not imply missing earlier coverage when a fixed range spans its requested seasons", () => {
  const r = answer("count");
  Object.assign(r.request, {
    season: "2018-19",
    end_season: "2020-21",
    steps: [{ stat: "pts", min_value: 20 }],
  });
  Object.assign(r.rows[0].sample, {
    start_date: "2018-10-14",
    end_date: "2021-03-20",
  });
  const { container } = headline(r);
  for (const v of [container, copyCard(container)]) {
    expect(v.querySelector(".matchSummary")).toHaveTextContent(
      /regular-season games from 2018–19 through 2020–21/,
    );
    expect(v).not.toHaveTextContent(/Earlier games excluded|coverage starts/);
  }
});
it.each(["Comparison", "Context", "Minimal"])(
  "states a named threshold count once in %s",
  (style) => {
    const r = answer("count");
    const { container } = render(
      <BoardHeadline
        result={r}
        style={style}
        columns={requestedColumns(r)}
        heading=""
        total={1}
      />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/wins.*5\+ AST.*6 games/i);
      expect(el.querySelector(".matchScope")).not.toHaveTextContent(
        /6 (games|wins)/,
      );
    }
  },
);

it.each(["Classic", "Comparison", "Context", "Minimal"])(
  "keeps outcome and scoring conditions when the opponent occupies the tag in %s",
  (style) => {
    const r = answer("count");
    Object.assign(r.request, {
      subject: "team",
      group_by: "team",
      player_ids: undefined,
      team_ids: [1],
      opponent_ids: [2],
      steps: [{ wl: "L" }, { venue: "away" }],
    });
    Object.assign(r.rows[0], {
      player_id: null,
      player_name: null,
      team_id: 1,
      team_name: "Green Stars",
      sample: { ...r.rows[0].sample, wins: 0, losses: 6 },
    });
    r.identities = {
      players: [],
      teams: [
        { id: 1, name: "Green Stars", abbr: "GST" },
        { id: 2, name: "Red Suns", abbr: "RSN" },
      ],
    };
    const view = () => (
      <BoardHeadline
        result={r}
        style={style}
        columns={requestedColumns(r)}
        heading=""
        total={1}
      />
    );
    const { container, rerender } = render(view());
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(/Green Stars.*Red Suns/i);
      expect(card).toHaveTextContent(
        style === "Classic" ? /lost 6 road games/ : /6 road losses/,
      );
      expect(card).not.toHaveTextContent(/played 6 road losses/i);
    }
    r.request.steps = [{ stat: "pts", min_value: 105 }];
    rerender(view());
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(/Red Suns/i);
      expect(card).toHaveTextContent(/at least 105 points/i);
      if (style !== "Classic")
        expect(card.querySelector(".matchScope")).not.toHaveTextContent(
          "6 games",
        );
    }
    r.request.steps.unshift({ venue: "away" });
    rerender(view());
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(/Red Suns/i);
      expect(card).toHaveTextContent(/at least 105 points/i);
      expect(card).toHaveTextContent("6 road games");
    }
    r.request.steps.pop();
    rerender(view());
    expect(container).toHaveTextContent(/road/i);
    if (style !== "Classic")
      expect(container.textContent?.match(/road/gi)).toHaveLength(1);
  },
);

it("keeps a short requested line together in a single basketball sentence", () => {
  const r = scoring([12.3]);
  r.request.steps = [{ venue: "away" }];
  r.request.analysis = {
    ...data.request.analysis!,
    measures: ["avg_pts", "avg_reb", "avg_ast"],
  };
  r.rows[0].values = { avg_pts: 12.3, avg_ast: 6.15, avg_reb: 8 };
  const { container } = headline(r);
  expect(container.querySelector(".matchSummary")).toHaveTextContent(
    /averaged 12.3 points, 8.0 rebounds, and 6.2 assists in 70 road games/,
  );
});

it("tells the core of a broad line in requested order without listing every field", () => {
  const r = scoring([12.3]);
  r.request.steps = [{ wl: "W" }];
  r.request.analysis = {
    ...data.request.analysis!,
    measures: ["avg_pts", "avg_ast", "avg_reb", "avg_stl", "fg_pct"],
  };
  r.rows[0].values = {
    avg_pts: 12.3,
    avg_ast: 6.15,
    avg_reb: 8,
    avg_stl: 2,
    fg_pct: 0.43,
  };
  r.rows[0].rate_inputs = { fg_pct: [86, 200] };
  const { container } = headline(r);
  for (const el of [container, copyCard(container)]) {
    const sentence = el.querySelector(".matchSummary");
    expect(sentence).toHaveTextContent(
      /averaged 12.3 points, 6.2 assists, and 8.0 rebounds in 70 wins/,
    );
    expect(sentence).not.toHaveTextContent(/steals|43.0%/);
    expect(el.querySelector(".singleStats")?.children).toHaveLength(3);
    expect(el.querySelector(".supportingStats")).toHaveTextContent(
      /2.0 SPG.*43.0% from the field \(86 FGM \/ 200 FGA\)/,
    );
  }
  r.rows[0].rate_inputs.fg_pct = [86, 201];
  expect(
    headline(r).container.querySelector(".supportingStats"),
  ).not.toHaveTextContent("86/201");
  r.request.analysis.measures.push("avg_blk", "avg_tov", "ft_pct", "fg3_pct");
  Object.assign(r.rows[0].values!, {
    avg_blk: 2,
    avg_tov: 2,
    ft_pct: 0.85,
    fg3_pct: 0.4,
  });
  const dense = headline(r).container;
  expect(dense.querySelector(".singleStats")?.children).toHaveLength(3);
  expect(dense.querySelector(".supportingStats")).toBeNull();
});

it("keeps made shots and attempts with the corresponding percentage in a shooting line", () => {
  const r = scoring([0.25]);
  r.request.analysis = {
    ...data.request.analysis!,
    measures: ["ft_pct", "fg3_pct", "fg_pct"],
  };
  r.rows[0].values = { ft_pct: 0.25, fg3_pct: 14 / 37, fg_pct: 39 / 88 };
  r.rows[0].rate_inputs = {
    ft_pct: [2, 8],
    fg3_pct: [14, 37],
    fg_pct: [39, 88],
  };
  const { container } = headline(r);
  for (const el of [container, copyCard(container)]) {
    const shots = el.querySelectorAll(".singleStats b");
    expect(shots[0]).toHaveTextContent(/25.0% FT% 2 FTM \/ 8 FTA/);
    expect(shots[1]).toHaveTextContent(/37.8% 3P% 14 3PM \/ 37 3PA/);
    expect(shots[2]).toHaveTextContent(/44.3% FG% 39 FGM \/ 88 FGA/);
    expect(el.querySelector(".matchSummary")).toHaveTextContent(
      /shot 25.0% from the line, 37.8% from three, and 44.3% from the field/,
    );
  }
  delete r.rows[0].rate_inputs!.fg3_pct;
  const partial = headline(r).container;
  expect(partial.querySelector("[data-shots]")).toBeNull();
  expect(partial.querySelector(".shotBasis")).toHaveTextContent(
    /2 FTM \/ 8 FTA.*39 FGM \/ 88 FGA/,
  );
  // A pair must support this precise figure, even if the displayed
  // percentage happens to round to the same digit.
  for (const pair of [
    [1, 2],
    [31, 82],
  ] as [number, number][]) {
    r.rows[0].rate_inputs!.fg3_pct = pair;
    const mixed = headline(r).container;
    for (const el of [mixed, copyCard(mixed)]) {
      expect(el).toHaveTextContent("37.8%");
      expect(el.querySelector("[data-shots]")).toBeNull();
      expect(el.querySelector(".shotBasis")).toHaveTextContent(
        /2 FTM \/ 8 FTA.*39 FGM \/ 88 FGA/,
      );
      expect(el.querySelector(".shotBasis")).not.toHaveTextContent("3PM/3PA");
    }
  }
});

it("names efficiency measures without presenting weighted inputs as made shots", () => {
  const r = scoring([0.625]);
  r.request.analysis = {
    ...data.request.analysis!,
    measures: ["ts_pct", "fg3_pct", "efg_pct"],
  };
  r.rows[0].values = {
    ts_pct: 250 / 408.8,
    fg3_pct: 0.375,
    efg_pct: 100.5 / 200,
  };
  r.rows[0].sample.totals = { fga: 200, fta: 10 };
  r.rows[0].rate_inputs = {
    ts_pct: [250, 408.8],
    fg3_pct: [9, 24],
    efg_pct: [100.5, 200],
  };
  const { container } = headline(r);
  for (const el of [container, copyCard(container)]) {
    expect(el).not.toHaveTextContent(/100.5\/|408.8/);
    expect(el.querySelector(".singleStats b:nth-child(2)")).toHaveTextContent(
      "37.5% 3P% 9 3PM / 24 3PA",
    );
    expect(el.querySelector(".matchSummary")).toHaveTextContent(
      /shot 37.5% from three.*true shooting percentage of 61.2%.*effective field goal percentage of 50.3% in 70 games/,
    );
  }
  r.request.analysis.measures = ["avg_pts", "ts_pct"];
  r.rows[0].values.avg_pts = 250 / 70;
  expect(
    headline(r).container.querySelector(".matchSummary"),
  ).toHaveTextContent(
    /averaged 3.6 points with a true shooting percentage of 61.2% in 70 games/,
  );
});

it("uses field goal attempts on both sides of a verified eFG% comparison", () => {
  const r = scoring([108.5 / 198, 91 / 174], 108.5 / 198 - 91 / 174);
  r.request.metric = "efg_pct";
  r.request.calculation = "rate";
  r.unit = "eFG%";
  r.rows.forEach((row, i) =>
    Object.assign(row.sample, {
      numerator: i ? 91 : 108.5,
      denominator: i ? 174 : 198,
    }),
  );
  const { container } = headline(r);
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent(/198 FGA.*174 FGA/);
    expect(el).not.toHaveTextContent(/108.5\/|91\//);
  }
});

it("names the action when a game count filters the games after the lookback", () => {
  const r = scoring([2]);
  r.request.calculation = "count";
  r.request.steps = [{ last: 8 }, { stat: "ast", min_value: 10 }];
  r.rows[0].sample.performances = 2;
  const { container } = headline(r);
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent(
      /Looking back up to 8 games, Tyrese Maxey had at least 10 assists in 2 games/,
    );
    expect(el).not.toHaveTextContent(/last 8 qualifying/i);
  }
});

it.each(["Classic", "Context", "Minimal", "Comparison"])(
  "keeps per-game makes and attempts distinct from pooled totals in %s and its graphic",
  (style) => {
    const r = scoring([13 / 3]);
    r.request.analysis = {
      ...data.request.analysis!,
      measures: ["avg_fg3m", "avg_fg3a", "fg3_pct"],
    };
    r.rows[0].sample.performances = 3;
    r.rows[0].values = { avg_fg3m: 13 / 3, avg_fg3a: 35 / 3, fg3_pct: 13 / 35 };
    r.rows[0].rate_inputs = { fg3_pct: [13, 35] };
    const { container } = render(
      <BoardHeadline
        result={r}
        columns={requestedColumns(r)}
        style={style}
        heading="Line"
        total={1}
      />,
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(
        /4.3 3PM\/G.*11.7 3PA\/G.*37.1% 3P%.*13 3PM \/ 35 3PA/,
      );
      if (style === "Classic")
        expect(card.querySelector(".matchSummary")).toHaveTextContent(
          "averaged 4.3 threes on 11.7 attempts (37.1%) in 3 games",
        );
      expect(card).not.toHaveTextContent(/36.8%|played in 3 games/);
    }
  },
);

it("names the correct volume and shot type for totals, single games and mixed shooting lines", () => {
  const r = scoring([5]);
  r.request.analysis = {
    ...data.request.analysis!,
    measures: ["total_ftm", "total_fta", "ft_pct"],
  };
  r.rows[0].values = { total_ftm: 5, total_fta: 8, ft_pct: 5 / 8 };
  r.rows[0].rate_inputs = { ft_pct: [5, 8] };
  const summary = () => headline(r).container.querySelector(".matchSummary");
  expect(summary()).toHaveTextContent(
    "made 5 of 8 free throw attempts (62.5%) in 70 games",
  );
  r.rows[0].sample.performances = 1;
  r.request.analysis.measures = ["avg_ftm", "avg_fta", "ft_pct"];
  r.rows[0].values = { avg_ftm: 5, avg_fta: 8, ft_pct: 5 / 8 };
  expect(summary()).toHaveTextContent(
    "made 5 of 8 free throw attempts (62.5%) in 1 game",
  );
  r.rows[0].sample.performances = 10;
  r.request.analysis.measures = ["avg_pts", "avg_fg3m", "fg3_pct"];
  r.rows[0].values = { avg_pts: 16, avg_fg3m: 2.1, fg3_pct: 0.42 };
  r.rows[0].rate_inputs = { fg3_pct: [21, 50] };
  expect(summary()).toHaveTextContent(
    /averaged 16.0 points and 2.1 threes while shooting 42.0% from three/,
  );
});

it("does not join a missing or conflicting shooting pair to a rounded rate", () => {
  const r = scoring([6]);
  r.request.analysis = {
    ...data.request.analysis!,
    measures: ["fg_pct", "avg_fgm", "avg_fga"],
  };
  r.rows[0].sample.performances = 4;
  r.rows[0].values = { avg_fgm: 6, avg_fga: 10, fg_pct: 0.6 };
  for (const bad of [null, [12, 20], [0, 0], [20, 40], [null, null]] as const) {
    r.rows[0].rate_inputs = bad ? { fg_pct: [...bad] } : {};
    expect(headline(r).container).not.toHaveTextContent(
      /Total made ·|6.0 field goals on|60.0% from the field/,
    );
  }
});

it("explains which team turnovers count without changing the evidence note", () => {
  const r = scoring([12.5]);
  const note = "Team turnovers include only player credits across this sample.";
  r.request.metric = "tov";
  r.note_info = [{ code: "player_turnovers" }];
  r.notes = [note];
  expect(copyCard(headline(r).container)).toHaveTextContent(
    "Only turnovers charged to individual players count.",
  );
  expect(r.notes).toEqual([note]);
});

it("keeps pooled shooting distinct from averages in a mixed line", () => {
  const r = scoring([15.3]);
  r.request.analysis = {
    ...data.request.analysis!,
    measures: ["avg_pts", "avg_ast", "fg3_pct"],
  };
  r.rows[0].values = { avg_pts: 15.3, avg_ast: 2, fg3_pct: 14 / 37 };
  r.rows[0].rate_inputs = { fg3_pct: [14, 37] };
  const { container } = headline(r);
  for (const el of [container, copyCard(container)]) {
    expect(el.querySelector(".matchSummary")).toHaveTextContent(
      /averaged 15.3 points and 2.0 assists while shooting 37.8% from three in 70 games/,
    );
    expect(el.querySelector(".shotBasis")).toHaveTextContent("14 3PM / 37 3PA");
  }
});
it("names the opponent in a team record, even away from its header", () => {
  const r = scoring([0.75]);
  Object.assign(r.request, {
    subject: "team",
    group_by: "team",
    team_ids: [9],
    opponent_ids: [10],
    player_ids: [],
    calculation: "record",
  });
  r.identities = {
    players: [],
    teams: [
      { id: 9, name: "North Clubs" },
      { id: 10, name: "South Stars" },
    ],
  };
  Object.assign(r.rows[0], {
    player_id: null,
    player_name: null,
    team_id: 9,
    team_name: "North Clubs",
  });
  Object.assign(r.rows[0].sample, { performances: 4, wins: 3, losses: 1 });
  const { container } = headline(r);
  expect(container.querySelector(".matchSummary")).toHaveTextContent(
    /The North Clubs went 3–1 in 4 games against the South Stars/,
  );
});
it("keeps season totals and each shooting percentage in their own units", () => {
  const r = scoring([35]);
  r.request.analysis = {
    ...data.request.analysis!,
    measures: ["total_ast", "total_blk"],
  };
  r.rows[0].values = { total_ast: 35, total_blk: 1 };
  expect(
    headline(r).container.querySelector(".matchSummary"),
  ).toHaveTextContent("totaled 35 assists and 1 block in 70 games");
  r.request.analysis.measures = ["fg_pct", "ft_pct"];
  r.rows[0].values = { fg_pct: 0.4, ft_pct: 0.75 };
  expect(
    headline(r).container.querySelector(".matchSummary"),
  ).toHaveTextContent(
    "shot 40.0% from the field and 75.0% from the line in 70 games",
  );
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "retains the covered seasons and the actual clubs on a reopened %s answer without English notes",
  (style) => {
    const r = scoring([21.2]);
    Object.assign(r.request, {
      season: "2005-06",
      end_season: "2021-22",
      opponent_ids: [7],
    });
    r.identities = {
      teams: [{ id: 7, name: "South Stars", abbr: "STR" }],
      players: [],
    };
    Object.assign(r.rows[0].sample, {
      start_date: "2006-01-06",
      end_date: "2019-03-18",
    });
    r.rows[0].team_abbrs = ["MIL", "NOP"];
    const { container } = render(
      <BoardHeadline
        result={r}
        columns={requestedColumns(r)}
        heading=""
        total={1}
        style={style}
      />,
    );
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent("For MIL and NOP");
      expect(el).toHaveTextContent("Earlier games excluded");
      expect(el).toHaveTextContent("2005–06 through 2021–22");
      expect(el).not.toHaveTextContent(/career|NBA data since/i);
      expect(el).toHaveTextContent(/70 (?:regular-season )?games/);
      if (style === "Classic")
        expect(el).toHaveTextContent(
          /averaged 21.2 points in 70 regular-season games against the South Stars/,
        );
    }
  },
);

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "distinguishes a threshold before a lookback from one within it in %s",
  (style) => {
    const r = scoring([19]);
    r.request.steps = [{ stat: "ast", min_value: 9 }, { last: 20 }];
    r.rows[0].sample.performances = 4;
    const element = () => (
      <BoardHeadline
        result={r}
        columns={requestedColumns(r)}
        heading="Player"
        total={1}
        style={style}
      />
    );
    const { container, rerender } = render(element());
    for (const card of [container, copyCard(container)]) {
      expect(card.querySelector(".hero")).toHaveTextContent(
        /up to 20 qualifying games/i,
      );
      expect(card).toHaveTextContent(/4 games with at least 9 assists/i);
    }
    r.request.steps.reverse();
    rerender(element());
    for (const card of [container, copyCard(container)]) {
      expect(card.querySelector(".hero")).not.toHaveTextContent(
        /up to 20 qualifying games/i,
      );
      expect(card).toHaveTextContent(/looking back up to 20 games/i);
      expect(card).toHaveTextContent(/4 games with at least 9 assists/i);
    }
  },
);

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "counts period appearances rather than full-game appearances in %s lookbacks and graphics",
  (style) => {
    const r = scoring([2]);
    r.rows[0].sample.performances = 2;
    r.unit = "PTS / OT";
    r.request.period = "OT";
    r.request.steps = [{ last: 2 }];
    const element = () => <PeriodHeadline result={r} style={style} />;
    const { container, rerender } = render(element());
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/last 2 (OT|overtime) games/i);
      expect(el).not.toHaveTextContent(
        /last 2 games|all (OT|overtime) periods per game/i,
      );
    }
    r.unit = "PTS / Q4";
    r.request.period = "Q4";
    rerender(element());
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/last 2 (fourth-quarter|Q4) appearances/i);
      expect(el).not.toHaveTextContent(
        /last 2 games|all (OT|overtime) periods per game/i,
      );
    }
    r.unit = "PTS / OT";
    r.request.period = "OT";
    r.request.steps = [{ last: 5 }];
    rerender(element());
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/2 (OT|overtime) games/i);
      expect(el).toHaveTextContent(/up to 5 (OT|overtime) games/i);
      expect(el).not.toHaveTextContent(/last 5 games|last 5 requested/i);
    }
  },
);

it("describes an observed performance, not an average across games, without changing a per-game request", () => {
  const r = scoring([33]);
  r.rows[0].sample.performances = 1;
  r.request.steps = [{ venue: "away" }];
  r.request.opponent_ids = [10];
  r.identities = {
    players: [],
    teams: [{ id: 10, abbr: "SST", name: "South Stars" }],
  };
  r.request.analysis = {
    version: "1",
    measures: ["avg_pts", "avg_ast", "avg_reb", "avg_stl"],
    within: [],
    having: [],
    minimums: [],
  };
  r.rows[0].values = { avg_pts: 33, avg_ast: 8, avg_reb: 3, avg_stl: 1 };
  const { container } = headline(r);
  for (const el of [container, copyCard(container)]) {
    expect(el.querySelector(".hero")).toHaveTextContent(/road.*vs SST/i);
    expect(el.querySelector(".hero")).toHaveTextContent(/33.0.*PPG/);
    expect(el).toHaveTextContent(
      /Maxey had 33 points, 8 assists, and 3 rebounds in 1 road game against the South Stars/,
    );
    expect(el).not.toHaveTextContent("averaged 33.0");
  }
});
it.each([
  ["ast", "had 1 assist"],
  ["blk", "blocked 1 shot"],
  ["fg3m", "made 1 three"],
] as const)(
  "uses a singular %s performance when there is one game",
  (metric, action) => {
    const r = scoring([1]);
    r.request.metric = metric;
    r.rows[0].sample.performances = 1;
    const { container } = headline(r);
    expect(container).toHaveTextContent("Maxey " + action + " in 1 game");
  },
);

it("calls the player's blocks blocks when listing a one-game line", () => {
  const r = scoring([8]);
  r.rows[0].sample.performances = 1;
  r.request.analysis = {
    version: "1",
    measures: ["avg_pts", "avg_blk", "avg_reb"],
    within: [],
    having: [],
    minimums: [],
  };
  r.rows[0].values = { avg_pts: 8, avg_blk: 1, avg_reb: 3 };
  const { container } = headline(r);
  expect(container).toHaveTextContent(
    /Maxey had 8 points, 1 block, and 3 rebounds in 1 game/,
  );
});

function withRelative() {
  const r = structuredClone(measured);
  r.comparison!.relative = {
    fg_pct: -0.2,
    avg_minutes: 0.001 / 22,
    avg_pts: 0,
  };
  return r;
}
it("binds relative changes to the supplied baseline independently of table order and point gaps", () => {
  const r = withRelative();
  r.rows.reverse();
  const a = answerFor(r);
  expect(a.relative).toMatchObject({
    first: "Near",
    second: "West",
    entries: [
      { key: "avg_pts", text: "0%" },
      { key: "avg_minutes", text: "+<0.01%" },
      { key: "fg_pct", text: "−20.00%" },
    ],
  });
  expect(a.gaps.get("fg_pct")).toMatchObject({
    signed: "−10.0",
    unit: "percentage points",
  });
});
it("does not promote relative changes for an unknown baseline or missing, contradictory or unverified gap", () => {
  const r = withRelative();
  Object.assign(r.comparison!.relative, { fg_pct: 0.2 });
  expect(
    answerFor(r).relative?.entries.find((e) => e.key === "fg_pct")?.text,
  ).toBe("Unavailable");
  delete r.comparison!.differences.fg_pct;
  expect(
    answerFor(r).relative?.entries.find((e) => e.key === "fg_pct")?.text,
  ).toBe("Unavailable");
  for (const patch of [
    { comparison: { ...r.comparison!, first: 444 } },
    { complete: false },
    { membership_complete: false },
    { possible_entrants: [r.rows[1]] },
    { has_more: true },
    { generation: "" },
  ])
    expect(
      answerFor({ ...r, ...patch } as GameResult).relative,
    ).toBeUndefined();
});
it("distinguishes an explicitly undefined relative change from an unverified one", () => {
  const r = withRelative();
  r.rows[1].values!.avg_pts = 0;
  r.comparison!.differences.avg_pts = 17;
  r.comparison!.relative.avg_pts = null;
  expect(answerFor(r).relative?.entries[0].text).toBe("Undefined");
  delete r.comparison!.relative.avg_pts;
  expect(answerFor(r).relative?.entries[0].text).toBe("Unavailable");
});

it("uses the actual selection size only when it can cover exactly this lookback", () => {
  const r = scoring([22]);
  r.request.steps = [{ last: 12 }, { wl: "W" }];
  r.rows[0].sample.performances = 6;
  for (const [count, check] of [
    [12, /6 wins among his last 12 games/],
    [8, /6 wins among his 8 games/],
    [3, /up to 12 games/],
    [13, /up to 12 games/],
  ] as const) {
    r.selection_count = count;
    const { container } = headline(r);
    for (const node of [container, copyCard(container)]) {
      expect(node).toHaveTextContent(check);
      expect(node).not.toHaveTextContent(/last 12 wins|12-game window/);
    }
  }
});

it.each(["double_double", "triple_double"] as const)(
  "shares %s frequencies, denominators and percentage-point gaps between the comparison and table",
  (metric) => {
    const r = scoring([7 / 70, 3 / 16], 7 / 70 - 3 / 16);
    r.request.metric = metric;
    r.unit = metric.toUpperCase().replace("_", " ") + "/G";
    r.rows.forEach((row, i) =>
      Object.assign(row.sample, {
        total: i ? 3 : 7,
        average: row.value,
        games: row.sample.performances,
      }),
    );
    const col = requestedColumns(r)[0];
    expect(col.basis).toBe("fraction");
    expect(col.show(r.rows[1])).toBe("18.8%");
    const head = headline(r);
    expect(head.container).toHaveTextContent(/10.0%.*7\/70.*18.8%.*3\/16/);
    expect(head.container).toHaveTextContent(
      /(?:double|triple)-double rate.*8.8 percentage points/i,
    );
    head.unmount();
    r.rows[0].sample.total = 70;
    expect(headline(r).container).not.toHaveTextContent(/7\/70|8.8 percentage/);
  },
);

it("declines a contradicted winner, tie or margin while keeping the two measurements", () => {
  for (const gap of [3.5, 0, -12]) {
    const r = scoring([21.5, 25], gap);
    const a = answerFor(r);
    expect(a.gaps.size).toBe(0);
    const { container } = headline(r);
    expect(container).not.toHaveTextContent(/more|fewer|tied/);
    expect(container).toHaveTextContent(/21.5.*25.0/);
  }
});
it("requires each shooting sample to match its own attempts before a comparison", () => {
  const r = scoring([0.4, 0.5], -0.1);
  r.request.metric = "fg_pct";
  r.request.calculation = "rate";
  r.unit = "FG%";
  for (const x of r.rows)
    Object.assign(x.sample, { numerator: 5, denominator: 10 });
  expect(answerFor(r).gaps.size).toBe(0);
  r.rows[0].sample.numerator = 4;
  expect(answerFor(r).gaps.get("primary")?.delta).toBe(-0.1);
});

it.each(["double_double", "triple_double"] as const)(
  "compares %s totals as counted achievements, separately from rates",
  (metric) => {
    const name = metric.replace("_", "-");
    for (const [points, delta, expected] of [
      [[4, 3], 1, "Maxey recorded 1 more " + name + " than Tatum"],
      [[3, 9], -6, "Tatum recorded 6 more " + name + "s than Maxey"],
      [[1, 1], 0, "tied with 1 " + name + " each"],
      [[1, 3, 5], undefined, "Dončić recorded the most " + name + "s"],
    ] as const) {
      const r = scoring([...points], delta);
      r.request.metric = metric;
      r.request.calculation = "total";
      r.unit = name + "s";
      r.rows.forEach((row) =>
        Object.assign(row.sample, {
          total: row.value,
          games: row.sample.performances,
        }),
      );
      const el = headline(r).container;
      for (const c of [el, copyCard(el)]) {
        expect(c).toHaveTextContent(expected);
        expect(c).not.toHaveTextContent(
          /higher double|higher triple|percentage point/i,
        );
      }
    }
  },
);
it.each(["average", "total"] as const)(
  "compares signed %s plus/minus even when both players finished below zero",
  (calculation) => {
    const r = scoring([-8, -3], -5);
    r.request.metric = "plus_minus";
    r.request.calculation = calculation;
    r.unit = calculation === "total" ? "±" : "±/G";
    const el = headline(r).container;
    for (const c of [el, copyCard(el)]) {
      expect(c).toHaveTextContent(
        new RegExp(
          calculation +
            " plus/minus was 5(?:\\.0)? higher for Tatum than for Maxey",
          "i",
        ),
      );
      expect(c).not.toHaveTextContent(/more plus|had the higher ±/i);
    }
  },
);

it.each(["average", "total"] as const)(
  "treats %s plus/minus as a signed reading, including in the standalone copy",
  (calculation) => {
    const r = answer("average"),
      x = r.rows[0];
    r.request.metric = "plus_minus";
    r.request.calculation = calculation;
    r.unit = calculation === "average" ? "±/G" : "±";
    x.value = calculation === "average" ? 3 : 18;
    x.sample =
      r.matched =
      r.qualified =
        {
          ...x.sample,
          total: 18,
          average: 3,
          totals: { ...x.sample.totals, plus_minus: 18 },
        };
    x.line = { plus_minus: 3 };
    const el = headline(r).container;
    for (const card of [el, copyCard(el)]) {
      expect(card).toHaveTextContent(
        calculation === "average"
          ? "an average plus/minus of +3.0"
          : "a total plus/minus of +18",
      );
      expect(card).toHaveTextContent(/last 6 games/i);
    }
  },
);

it("signs a plus/minus beside a player just like a net rating", () => {
  const r = scoring([4.2, -1.7], 5.9);
  r.request.metric = "plus_minus";
  r.unit = "±/G";
  const el = headline(r).container;
  for (const c of [el, copyCard(el)]) {
    expect(c).toHaveTextContent(/\+4\.2/);
    expect(c).toHaveTextContent(/−1\.7/);
    expect(c).not.toHaveTextContent(/-1\.7|\+\+|(?<!\+)4\.2/);
  }
});
it("names the free throw rate in a sentence, keeping the formula by the number", () => {
  const r = scoring([0.465, 0.306], 0.159);
  r.request.metric = "fta_rate";
  r.request.calculation = "rate";
  r.unit = "FTA / FGA";
  r.rows.forEach((x, i) => {
    const [n, d] = i ? [306, 1000] : [465, 1000];
    x.value = n / d;
    Object.assign(x.sample, { numerator: n, denominator: d, average: n / d });
  });
  r.comparison!.differences.primary = 0.465 - 0.306;
  const el = headline(r).container;
  for (const c of [el, copyCard(el)])
    expect(c.querySelector(".matchSummary")).toHaveTextContent(
      /in free throw rate by 15\.9 percentage points/,
    );
});

it("groups a long sample the same way as a long total", () => {
  expect(sampleCount(1640, "wins")).toBe("1,640 wins");
  expect(sampleCount(1, "wins")).toBe("1 win");
  expect(windowSample(1640)).toBe("1,640 games");
  expect(windowSample(1, "Q4")).toBe("1 Q4 appearance");
});

it("still separates two close plus/minus values after signing them", () => {
  const r = scoring([205 / 49, 210 / 50], 205 / 49 - 210 / 50);
  r.request.metric = "plus_minus";
  r.unit = "±/G";
  const values = () =>
    requestedColumns(r)[0] && r.rows.map((x) => requestedColumns(r)[0].show(x));
  r.rows.forEach((x, i) =>
    Object.assign(x.sample, {
      performances: [49, 50][i],
      total: [205, 210][i],
      average: x.value,
    }),
  );
  expect(values()).toEqual(["+4.18", "+4.20"]);
  r.rows.forEach((x) => (x.value = -(x.value as number)));
  expect(values()).toEqual(["−4.18", "−4.20"]);
});
