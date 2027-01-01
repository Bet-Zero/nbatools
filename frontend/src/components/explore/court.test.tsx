import { selectedGames } from "./performance";
import { validDisplayOrder, validGameEvidence } from "../../api/searchEvidence";
import { expect, it } from "vitest";
import { render } from "@testing-library/react";
import { pair } from "../../test/answerSamples";
import { answerFor } from "./answer";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { comparisonTable } from "./answerTable";
import AnswerChart from "./AnswerChart";
import type { SearchResult } from "../../api/study";

function actions() {
  const { game, study } = pair();
  const games = Array.from({ length: 8 }, (_, i) =>
    String(22500001 + i).padStart(10, "0"),
  );
  const scope = { basis: "clutch", game_ids: games, period: undefined };
  for (const r of [game, study]) {
    Object.assign("view" in r ? r.request.stages[0] : r.request, scope);
    r.notes = ["Wording can change", "Use care with this sample."];
    r.note_info = [{ code: "clutch_credits", count: games.length }, null];
  }
  game.unit = "points per game";
  study.columns.avg_pts = {
    label: "Points per game",
    unit: "PTS/G",
    dimension: "PTS/G",
    precision: 2,
    denominator: "games",
  };
  game.rows.forEach((x) => {
    x.game_ids = games.slice(0, x.sample.games);
  });
  return { game, study };
}
function headline(r: SearchResult, style = "Classic") {
  return render(
    "view" in r ? (
      <StudyHeadline result={r} style={style} wording="" />
    ) : (
      <GameHeadline result={r} style={style} />
    ),
  ).container;
}
it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "shows credited clutch comparisons on the same basis for both sources · %s",
  (style) => {
    const { game, study } = actions();
    for (const r of [game, study]) {
      const a = answerFor(r);
      const card = headline(r, style);
      for (const c of [card, copyCard(card)]) {
        expect(c).toHaveTextContent(
          /North Park.*7\.3 PPG.*East Lake.*6\.3 PPG/,
        );
        expect(c).toHaveTextContent(/clutch/i);
        expect(c).toHaveTextContent(/8 selected games/i);
        expect(c).toHaveTextContent(/Use care/);
        expect(c).not.toHaveTextContent(
          /0022500001|Wording can change|Q4 only/,
        );
      }
      expect(a.listing?.chart).toHaveLength(2);
      expect(comparisonTable(r, a)?.wording).toMatch(/clutch/i);
      const chart = render(<AnswerChart answer={a} />).container;
      expect(chart).toHaveTextContent(/clutch/i);
    }
  },
);
it("links the shot condition to the verified passer without treating the passer as a scorer", () => {
  const { study: r } = actions();
  Object.assign(r.request.stages[0], {
    basis: "shots",
    shots: { zone: "right_corner", assisted_by: [155052] },
  });
  r.identities = { players: [{ id: 155052, name: "Orange Hill" }], teams: [] };
  r.note_info![0] = { code: "shot_credits", count: 8 };
  for (const names of [true, false]) {
    if (!names) delete r.identities;
    const card = headline(r);
    expect(card).toHaveTextContent(/Right corner threes/i);
    expect(card).toHaveTextContent(
      names ? /assisted by Orange Hill/i : /selected passer/i,
    );
    expect(card).not.toHaveTextContent(/155052|Wording can change|0022500001/);
    expect(answerFor(r).listing?.chart?.map((x) => x.name)).toEqual([
      "North Park",
      "East Lake",
    ]);
  }
});
it("attaches on and off to both player and interval totals", () => {
  const { game: r } = actions();
  Object.assign(r.request, {
    basis: "on_off",
    player_ids: [9],
    metric: "plus_minus",
    calculation: "total",
  });
  r.note_info![0] = { code: "matched_intervals", count: 8 };
  r.rows.forEach((row, i) => {
    const value = i ? 9 : -2;
    Object.assign(row, {
      player_id: 9,
      player_name: "North Park",
      group: { player: 9, presence_state: i ? "on" : "off" },
      label: "North Park",
      answer_value: value,
      value,
      sample: {
        ...row.sample,
        performances: 8,
        games: 8,
        total: value,
        totals: { minutes: i ? 170 : 80, plus_minus: value },
      },
    });
  });
  const a = answerFor(r);
  expect(a.listing?.splits?.names.get(0)).toMatch(/North Park.*off court/i);
  expect(a.listing?.splits?.names.get(1)).toMatch(/North Park.*on court/i);
  const card = headline(r);
  expect(card).toHaveTextContent(/On court.*170.*\+9.*Off court.*80.*[−-]2/i);
  expect(card).toHaveTextContent(/team.*(differential|margin)/i);
  expect(a.listing?.chart?.map((x) => x.drill)).toEqual([1, 0]);
});
it("keeps an empty selection distinct from scoring zero", () => {
  const { game: r } = actions();
  r.rows = [];
  r.group_count = 0;
  const card = headline(r);
  expect(card).toHaveTextContent(/No qualifying clutch/i);
  expect(card).not.toHaveTextContent(/0 PTS|0022500001/);
  expect(answerFor(r).listing).toBeUndefined();
});

it("retains the opponent within each rotation and names a selected player without a returned row", () => {
  const { game: r } = actions();
  Object.assign(r.request, {
    basis: "on_off",
    player_ids: [9, 2],
    metric: "plus_minus",
    calculation: "total",
    group_by: ["player", "opponent"],
  });
  r.identities = {
    players: [
      { id: 9, name: "North Park" },
      { id: 2, name: "East Lake" },
    ],
    teams: [],
  };
  r.rows = [1610612739, 1610612751].flatMap((opponent) =>
    ["off", "on"].map((state, i) => {
      const value = i ? 9 : -2;
      return {
        ...r.rows[0],
        group: { player: 9, opponent, presence_state: state },
        label: "Additional label",
        answer_value: value,
        value,
      };
    }),
  );
  r.group_count = 4;
  const a = answerFor(r);
  expect(a.listing?.splits?.names.get(0)).toMatch(/North Park.*Off court.*CLE/);
  expect(a.listing?.splits?.names.get(3)).toMatch(/North Park.*On court.*BKN/);
  expect(a.listing?.chart?.map((x) => x.drill)).toEqual([1, 0, 3, 2]);
  expect(a.listing?.standalone).toMatch(/opponent/i);
  for (const el of [
    headline(r),
    render(<AnswerChart answer={a} />).container,
  ]) {
    expect(el).toHaveTextContent(/East Lake/);
    expect(el).toHaveTextContent(/CLE/);
    expect(el).toHaveTextContent(/BKN/);
  }
  expect(headline(r)).toHaveTextContent(/No.*(result|rotation).*East Lake/i);
});

it("uses lineup minutes in the chart without turning one unit into one game", () => {
  const { game: r } = actions();
  Object.assign(r.request, {
    basis: "lineup",
    subject: "team",
    team_ids: [1610612738],
    player_ids: undefined,
    game_ids: undefined,
    group_by: "lineup",
    metric: "off_rating",
    calculation: "rate",
  });
  r.rows.forEach((x, i) => {
    Object.assign(x, {
      player_id: null,
      player_name: null,
      team_id: 1610612738,
      team_name: "Boston Celtics",
      group: { lineup: i ? "-2-3-4-5-6-" : "-1-2-3-4-5-", team: 1610612738 },
      label: i ? "BOS · B - C - D - E - F" : "BOS · A - B - C - D - E",
      value: 120 - i,
      answer_value: 120 - i,
      sample: {
        performances: 1,
        players: 5,
        games: 0,
        teams: 1,
        totals: { minutes: 150 - i },
      },
    });
  });
  r.notes = ["Source figures"];
  r.note_info = [{ code: "season_lineups" }];
  const a = answerFor(r);
  const chart = render(<AnswerChart answer={a} />).container;
  for (const el of [chart, headline(r)]) {
    expect(el).toHaveTextContent(/150 lineup minutes/i);
    expect(el).not.toHaveTextContent(/1 game|GP\b/i);
  }
});
it("retains defined clutch ranks when other players have no attempts", () => {
  const { game: r } = actions();
  Object.assign(r.request, {
    metric: "fg_pct",
    calculation: "rate",
    rank: "desc",
  });
  r.unit = "FG%";
  r.rows.forEach((x, i) => {
    const value = i ? null : 0.5;
    Object.assign(x, {
      rank: i ? null : 1,
      tied: 1,
      answer_value: value,
      value,
      evidence: undefined,
    });
    Object.assign(x.sample, {
      total: null,
      average: value,
      numerator: i ? 0 : 3,
      denominator: i ? 0 : 6,
    });
  });
  const a = answerFor(r);
  expect(headline(r)).toHaveTextContent(/Highest first/i);
  expect(headline(r)).toHaveTextContent(/#1.*North Park/);
  expect(a.listing?.standalone).toMatch(/1 unranked.*FG%/i);
  expect(headline(r)).not.toHaveTextContent(/#2|0\.0% FG%.*East Lake.*0\.0%/);
});
it("attaches each place to its ranking group, including first place in a second club", () => {
  const { study: r } = actions();
  Object.assign(r.request.stages[0], {
    by: ["player", "team"],
    rank: { order: "desc", column: "avg_pts", within: ["team"] },
  });
  r.stages[0].keys = ["player", "team"];
  r.rank_complete = true;
  r.rows.forEach((x, i) => {
    x.keys.team = i ? 1610612751 : 1610612739;
    x.labels.team = i ? "BKN" : "CLE";
    x.rank = x.tied = 1;
    Object.assign(x.evidence, {
      position_complete: true,
      ties_complete: true,
      verified_rank: 1,
      verified_tied: 1,
    });
  });
  const a = answerFor(r);
  expect(a.listing?.standalone).toMatch(/within each team/i);
  for (const el of [headline(r), copyCard(headline(r))]) {
    expect(el).toHaveTextContent(/#1.*East Lake.*CLE.*#1.*North Park.*BKN/);
    expect(el).not.toHaveTextContent(/tied for first/);
  }
});

it.each(["all", "game"] as const)(
  "does not confuse player appearances with game count in an aggregate by %s",
  (group_by) => {
    const { game: r } = actions();
    Object.assign(r.request, {
      player_ids: undefined,
      calculation: "count",
      group_by,
    });
    r.unit = "games with credited actions";
    r.group_count = 1;
    const [row] = r.rows;
    r.rows = [
      {
        ...row,
        group: group_by === "game" ? { game: "0022500001" } : {},
        player_name: null,
        player_id: null,
        label: group_by === "game" ? "0022500001" : "All matches",
        game_ids: ["0022500001", "0022500001", "0022500001"],
        value: 3,
        answer_value: 3,
        sample: {
          ...row.sample,
          performances: 3,
          games: 1,
          players: 3,
          start_date: "2025-12-04",
          end_date: "2025-12-04",
        },
      },
    ];
    const card = headline(r);
    const a = answerFor(r);
    expect(card).toHaveTextContent(/3 appearances/i);
    expect(card).not.toHaveTextContent(/3 games|0022500001/i);
    expect(comparisonTable(r, a)?.grid.columns.map((c) => c.name)).toContain(
      "Appearances",
    );
    Object.assign(r.request, { calculation: "average" });
    r.rows[0].value = 4;
    r.rows[0].answer_value = 4;
    expect(headline(r)).toHaveTextContent(/4\.0 PTS per appearance/i);
    expect(headline(r)).not.toHaveTextContent(/PPG/);
  },
);
it.each([true, false])(
  "keeps the focus player and the larger field (qualified %s)",
  (present) => {
    const { study: r } = actions();
    Object.assign(r.request.stages[0], {
      player_ids: undefined,
      rank: { order: "desc", column: "avg_pts", focus_id: 9 },
    });
    r.identities = { players: [{ id: 9, name: "North Park" }], teams: [] };
    r.rank_complete = true;
    r.rows = present ? r.rows.filter((x) => x.keys.player === 9) : [];
    r.group_count = r.rows.length;
    const notes = ["Unfamiliar wording", "Focused after sorting."],
      note_info = [
        { code: "clutch_credits", count: 8 },
        { code: "individual_rank", count: 11 },
      ];
    Object.assign(r, { notes, note_info });
    Object.assign(r.stages[0], {
      notes,
      note_info,
      inputs: 11,
      groups: r.rows.length,
      rank_complete: true,
      excluded: {},
    });
    if (present) {
      Object.assign(r.rows[0], { rank: 6, tied: 1 });
      Object.assign(r.rows[0].evidence, {
        verified_rank: 6,
        verified_tied: 1,
        position_complete: true,
        ties_complete: true,
      });
    }
    const card = headline(r);
    expect(card).toHaveTextContent(/North Park/);
    expect(card).toHaveTextContent(/clutch/i);
    expect(card).toHaveTextContent(/11 players/i);
    expect(card).not.toHaveTextContent(/Focused after sorting/);
    if (present) {
      r.drill = 0;
      r.support = { count: 23, records: [], links: [], linked_groups: 0 };
      const inspected = headline(r);
      expect(inspected).toHaveTextContent(/#6/);
      expect(inspected).toHaveTextContent(/11 players/);
      expect(inspected).toHaveTextContent(/23 supporting records/i);
      expect(inspected).not.toHaveTextContent(
        /Focused after sorting|0022500001/,
      );
    }
    expect(card).toHaveTextContent(
      present ? /#6/ : /not ranked|no qualifying result for/i,
    );
  },
);

function courtGroups(axis: "window" | "bucket" | "venue") {
  const { study: r } = actions();
  const window = axis === "window",
    band = axis === "bucket";
  const by = window || band ? ["player"] : ["player", axis];
  Object.assign(r.request.stages[0], {
    by,
    ...(window
      ? { window: { mode: "rolling", size: 4 } }
      : band
        ? { bands: [{ id: "bucket", stat: "pts", cuts: [3, 5] }] }
        : { grid: true }),
  });
  Object.assign(r.stages[0], {
    keys: ["player", axis],
    groups: 2,
    inputs: 2,
    excluded: {},
  });
  r.rows.forEach((row, i) => {
    const part = window
      ? String(i + 1)
      : band
        ? i
          ? "≥ 5"
          : "3 to < 5"
        : i
          ? "H"
          : "A";
    row.keys[axis] = part;
    row.labels[axis] = part;
    if (window) {
      Object.assign(row.values, {
        games: 4,
        slots: 4,
        first_date: i ? "2025-11-02" : "2025-12-04",
      });
      Object.assign(row.context, {
        window_start: row.values.first_date,
        window_end: row.values.last_date,
      });
    }
  });
  return r;
}
it.each([
  ["window", /Nov 2/, /Dec 4/],
  ["bucket", /3–4 PTS/, /5\+ PTS/],
] as const)(
  "identifies each %s even when the grouping is separate from the requested by",
  (key, l, rhs) => {
    const r = courtGroups(key);
    const a = answerFor(r);
    for (const card of [
      headline(r),
      copyCard(headline(r, "Minimal")),
      render(<AnswerChart answer={a} />).container,
    ]) {
      expect(card).toHaveTextContent(/Clutch/i);
      expect(card).toHaveTextContent(l);
      expect(card).toHaveTextContent(rhs);
      expect(card).not.toHaveTextContent(/Wording can change/);
    }
    const grid = comparisonTable(r, a)?.grid;
    expect(JSON.stringify(grid)).toMatch(l);
    expect(JSON.stringify(grid)).toMatch(rhs);
  },
);
it("ties each top result to its range, without leaking the study key", () => {
  const r = courtGroups("bucket");
  r.rank_complete = true;
  Object.assign(r.request.stages[0], {
    rank: { column: "avg_pts", order: "desc", top: 1, within: ["bucket"] },
  });
  Object.assign(r.stages[0], {
    rank_complete: true,
    inputs: 7,
    excluded: { below_cutoff: 5 },
  });
  for (const x of r.rows) {
    x.rank = 1;
    x.tied = 1;
    Object.assign(x.evidence, {
      verified_rank: 1,
      verified_tied: 1,
      position_complete: true,
      ties_complete: true,
    });
  }
  const el = headline(r);
  expect(el).toHaveTextContent(/within each (point|scoring|PTS) range/i);
  expect(el).not.toHaveTextContent(/bucket|7 players/);
  expect(el).toHaveTextContent(/#1.*3–4 PTS.*#1.*5\+ PTS/);
});
it.each([0, 1])(
  "accounts for undefined study ranks before announcing an empty sample · %i defined",
  (n) => {
    const { study: r } = actions();
    r.rank_complete = true;
    Object.assign(r.request.stages[0], {
      rank: { column: "avg_pts", order: "desc" },
    });
    Object.assign(r.stages[0], {
      groups: n,
      inputs: n + 2,
      rank_complete: true,
      excluded: { undefined_rank: 2 },
    });
    r.rows = r.rows.slice(0, n);
    r.group_count = n;
    for (const x of r.rows) {
      x.rank = 1;
      x.tied = 1;
      Object.assign(x.evidence, {
        verified_rank: 1,
        verified_tied: 1,
        position_complete: true,
        ties_complete: true,
      });
    }
    const el = headline(r);
    expect(el).toHaveTextContent(/2 unranked/i);
    expect(el).toHaveTextContent(/no defined PPG/i);
    expect(el).not.toHaveTextContent(/No qualifying clutch results/);
    r.stages[0].inputs = 100;
    expect(headline(r)).not.toHaveTextContent(/2 unranked/i);
  },
);

it("keeps the credited scope and named passer on the inspected result independently of record pagination", () => {
  const { study: r } = actions();
  Object.assign(r.request.stages[0], {
    basis: "shots",
    shots: { zone: "corner", assisted_by: [21] },
  });
  r.identities = { players: [{ id: 21, name: "Pine River" }], teams: [] };
  r.note_info![0] = { code: "shot_credits", count: 8 };
  r.drill = 1;
  r.rows = [r.rows[1]];
  r.support = {
    count: 23,
    records: [],
    links: [],
    linked_groups: 0,
    scope: "Only individually verified plays.",
  };
  for (const style of ["Classic", "Minimal"]) {
    const el = headline(r, style);
    expect(el).toHaveTextContent(/Corner threes.*Pine River/i);
    expect(el).toHaveTextContent(/North Park.*7\.3 PPG/);
    expect(el).toHaveTextContent(/23 supporting records/);
    expect(el).toHaveTextContent(/Only individually verified plays/);
    expect(el).not.toHaveTextContent(
      /Wording can change|Showing 1 of|0022500001/,
    );
  }
  r.rows[0].drill_index = 0;
  expect(answerFor(r).court).toBeUndefined();
});
it.each(["high", "total"] as const)(
  "retains a credited %s on a page of supporting games",
  (calculation) => {
    const { game: r } = actions();
    Object.assign(r.request, { calculation });
    r.unit = "points";
    r.drill = 1;
    r.rows = [r.rows[1]];
    Object.assign(r.rows[0], {
      value: [],
      answer_value: calculation === "total" ? 25 : 12,
    });
    const el = headline(r);
    expect(el).toHaveTextContent(
      calculation === "total" ? /25 Total PTS/ : /Single-game high.*12 points/i,
    );
    expect(el).toHaveTextContent(/Clutch/i);
    expect(el).not.toHaveTextContent(/Showing 1 of|0022500001/);
  },
);

it.each(["flipped", "duplicate", "wrong game", "pair", "team"] as const)(
  "blocks contradictory rotation or lineup evidence · %s",
  (kind) => {
    const { game: r } = actions();
    Object.assign(r.request, { basis: "on_off", player_ids: [9, 2] });
    r.rows.forEach((x, i) => {
      x.group = { player: x.player_id!, presence_state: i ? "off" : "on" };
    });
    expect(validGameEvidence(r)).toBe(true);
    const [x, y] = r.rows;
    if (kind === "flipped" || kind === "pair") {
      r.rows = [x];
      r.group_count = 1;
      Object.assign(r.request, {
        court_minutes: "without",
        calculation: "total",
        metric: "minutes",
      });
      x.group!.presence_state = "without";
      expect(validGameEvidence(r)).toBe(true);
      if (kind === "flipped") x.group!.presence_state = "together";
      else r.request.player_ids!.reverse();
    } else if (kind === "team") {
      Object.assign(r.request, {
        basis: "lineup",
        subject: "team",
        game_ids: undefined,
        group_by: "lineup",
      });
      r.rows = [x];
      x.group = { lineup: "-1-2-3-4-5-", team: 31 };
    } else if (kind === "wrong game") x.game_ids[0] = "0022599999";
    else {
      y.group = { ...x.group };
      y.player_id = x.player_id;
    }
    expect(validGameEvidence(r)).toBe(false);
    expect(answerFor(r).layout).toBe("conflict");
    expect(headline(r)).not.toHaveTextContent(/7\.3 PPG/);
  },
);
it.each(["self", "passer", "foreign", "rank", "rate"] as const)(
  "blocks inconsistent shot credits · %s",
  (kind) => {
    const { study: r } = actions();
    const stage = r.request.stages[0];
    Object.assign(stage, {
      basis: "shots",
      shots: { assisted_by: [21] },
      by: ["player", "passer"],
    });
    r.rows.forEach((x) => {
      x.keys.passer = 21;
      x.labels.passer = "Pine River";
    });
    const [x] = r.rows;
    expect(validDisplayOrder(r)).toBe(true);
    if (kind === "self" || kind === "passer")
      x.keys.passer = kind === "self" ? x.keys.player : 35;
    if (kind === "foreign") x.keys.player = 121;
    if (kind === "rank") {
      Object.assign(stage, { rank: { column: "avg_pts", order: "desc" } });
      Object.assign(x, { rank: 1, tied: 1 });
      Object.assign(x.evidence, {
        verified_rank: 2,
        verified_tied: 1,
        position_complete: true,
        ties_complete: true,
      });
    }
    if (kind === "rate") {
      Object.assign(stage, { measures: ["fg_pct"] });
      r.columns.fg_pct = {
        label: "FG%",
        unit: "fraction",
        dimension: "FG%",
        precision: 3,
        denominator: "fga",
      };
      for (const row of r.rows) {
        row.values.fg_pct = 0.5;
        row.rate_inputs.fg_pct = [2, 4];
      }
      expect(answerFor(r).layout).not.toBe("conflict");
      x.rate_inputs.fg_pct = [3, 4];
    } else expect(validDisplayOrder(r)).toBe(false);
    expect(answerFor(r).layout).toBe("conflict");
    expect(headline(r)).toHaveTextContent(/cannot verify/i);
  },
);

it("discloses a requested player without a qualifying credit in cards, charts and table captions", () => {
  const { game, study } = actions();
  for (const r of [game, study]) {
    const q = "view" in r ? r.request.stages[0] : r.request;
    Object.assign(q, { player_ids: [9, 2, 13] });
    if ("view" in r) r.stages[0].groups = 2;
    r.identities = { players: [{ id: 13, name: "Pine City" }], teams: [] };
    const a = answerFor(r);
    expect(a.absence?.notice).toContain("Pine City");
    const el = headline(r);
    const plot = render(<AnswerChart answer={a} />).container;
    for (const text of [
      el.textContent,
      copyCard(el).textContent,
      comparisonTable(r, a)?.wording,
      plot.textContent,
    ]) {
      expect(text?.match(/Pine City/g)).toHaveLength(1);
      expect(text).toMatch(/no qualifying/i);
    }
  }
});

it("shows a running result for each requested subject without counting player dates as separate game dates", () => {
  const { study: r } = actions();
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.window = { mode: "running" };
  r.stages[0].keys = ["player", "window"];
  const samples = r.rows;
  r.rows = samples.flatMap((x, i) =>
    Array.from({ length: 3 - i }, (_, j) => {
      const row = structuredClone(x);
      row.values.games = row.values.slots = j + 1;
      row.values.avg_pts = i ? 5 + j : 7 + j;
      row.keys.window = row.labels.window = s.game_ids![j];
      row.context.window_start = row.values.first_date = "2025-12-04";
      row.context.window_end = row.values.last_date = "2025-12-0" + (j + 4);
      return row;
    }).reverse(),
  );
  r.group_count = r.stages[0].groups = 5;
  for (const style of ["Classic", "Context", "Minimal", "Comparison"]) {
    const card = headline(r, style);
    for (const el of [card, copyCard(card)]) {
      expect(el).toHaveTextContent(
        /North Park.*Dec 5.*6\.0 PPG.*East Lake.*Dec 6.*9\.0 PPG/,
      );
      expect(el).toHaveTextContent(/latest.*per player/i);
      expect(el).toHaveTextContent(/2 shown out of 5 results across 3 dates/i);
      expect(el).not.toHaveTextContent(/5 end dates/);
    }
  }
  expect(answerFor(r).listing?.chart).toHaveLength(5);
  r.rows.pop();
  r.has_more = true;
  expect(headline(r)).not.toHaveTextContent(/latest.*per player/i);
});

it("identifies venue as a split and preserves the requested subject without a qualifying row", () => {
  const { study: r } = actions();
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.by = ["player", "venue"];
  r.stages[0].keys = [...s.by];
  r.rows = r.rows.slice(1);
  r.identities = { players: [{ id: 2, name: "East Lake" }], teams: [] };
  r.group_count = r.stages[0].groups = 1;
  r.rows[0].keys.venue = "home";
  r.rows[0].labels.venue = "Home";
  for (const card of [headline(r), copyCard(headline(r))]) {
    expect(card).toHaveTextContent(/by venue/i);
    expect(card).toHaveTextContent(
      /Only games with credited clutch plays count/i,
    );
    expect(card).toHaveTextContent(/No qualifying result for East Lake/i);
    expect(card).toHaveTextContent(/North Park.*Home.*7\.3 PPG/i);
  }
});

it("identifies the selected fixtures before filtering without deducing them from the returned sample", () => {
  const { game, study } = actions();
  const ids = game.request.game_ids!;
  const games = ids.map((id, i) => ({
    id,
    season: "2025-26",
    date: "2026-01-0" + (i + 1),
    clubs: ["MEM", "PHI"],
  }));
  for (const r of [game, study]) {
    const stage = "view" in r ? r.request.stages[0] : r.request;
    if (!("game_ids" in stage)) throw Error("Expected an explicit selection");
    stage.steps = [{ last: 2 }, { wl: "W" }];
    r.identities = { players: [], teams: [], games: [...games].reverse() };
    for (const displayed of [headline(r), copyCard(headline(r))]) {
      expect(displayed).toHaveTextContent(
        /8 selected games.*Jan 1.*Jan 8, 2026/,
      );
      expect(displayed).toHaveTextContent(/In order.*Last 2.*Wins/i);
      expect(displayed).not.toHaveTextContent(/0022500/);
    }
    stage.game_ids = ids.slice(0, 3);
    const line = () => selectedGames(answerFor(r));
    expect(line()).toMatch(/3 selected games.*MEM vs PHI.*Jan 1.*Jan 3/);
    for (const broken of [
      [games[0], ...games],
      games.slice(1),
      [{ ...games[0], season: "2024-25" }, ...games.slice(1)],
      [{ ...games[0], date: "2026-02-31" }, ...games.slice(1)],
      [{ ...games[0], clubs: ["PHI", "PHI"] }, ...games.slice(1)],
    ]) {
      r.identities.games = broken;
      expect(line()).toBe("3 selected games");
    }
  }
});
