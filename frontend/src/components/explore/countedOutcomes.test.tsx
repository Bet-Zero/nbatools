import { orderedGroups } from "../../lib/groupDisplay";
import AnswerChart from "./AnswerChart";
import GameHint from "./GameHint";
import { evidence } from "./evidence";
import { render } from "@testing-library/react";
import { it, expect } from "vitest";
import { ranking } from "../../test/rankSamples";
import { solo } from "../../test/answerSamples";
import { answerFor } from "./answer";
import { GameHeadline } from "../results/patterns/GameAnswer";
import { copyCard } from "./snapshot";
import type { GameResult, GameRequest } from "../../api/search";

function history(calculation: GameRequest["calculation"] = "titles") {
  const [r] = ranking("team");
  Object.assign(r.request, {
    season: "2019-20",
    end_season: "2025-26",
    season_type: "Playoffs",
    calculation,
    steps: [],
    rank: "desc",
    metric: "pts",
  });
  delete r.request.analysis;
  delete r.request.min_attempts;
  r.unit = calculation === "drought" ? "seasons" : calculation;
  for (const [i, x] of r.rows.entries()) {
    x.answer_value = x.value = 3 - i;
    x.team_name = i ? "Milwaukee Bucks" : "Miami Heat";
  }
  return r;
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "identifies the correct playoff count and franchise in %s and Share",
  (style) => {
    for (const [calc, label] of [
      ["titles", "championships"],
      ["series_wins", "series wins"],
      ["series_losses", "series losses"],
      ["series_count", "completed series"],
      ["appearances", "playoff appearances"],
      ["drought", "playoff drought"],
    ] as const) {
      const r = history(calc),
        a = answerFor(r);
      expect(a.layout).toBe("ranking");
      expect(a.ranking?.standalone.toLowerCase()).toContain(label);
      expect(a.measures[0].metric).toBe(calc);
      const el = render(
        <article>
          <GameHeadline result={r} style={style} />
        </article>,
      ).container.querySelector("article")!;
      for (const item of [el, copyCard(el)]) {
        expect(item).toHaveTextContent(
          /Miami Heat.*3.*2019–20 through 2025–26/,
        );
        expect(item).toHaveTextContent(new RegExp(label, "i"));
        expect(item).not.toHaveTextContent(/series_|scoring|averaged|PTS/);
      }
    }
  },
);
it("leaves nonparticipants in the method for a positive playoff count but preserves them for playoff droughts", () => {
  for (const calc of ["series_count", "drought"] as const) {
    const r = history(calc);
    r.notes = ["Active franchises in scope", "Separate caution"];
    r.note_info = [{ code: "nonparticipants" }, null];
    const el = render(<GameHeadline result={r} />).container;
    for (const item of [el, copyCard(el)]) {
      expect(item).toHaveTextContent("Separate caution");
      if (calc === "drought")
        expect(item).toHaveTextContent("Active franchises in scope");
      else expect(item).not.toHaveTextContent("Active franchises in scope");
    }
    expect(r.notes).toContain("Active franchises in scope");
  }
});
it("requires order, a known count unit and the full verified field for first place", () => {
  const r = history();
  const invalid = [
    (r: GameResult) => (r.unit = "series_count"),
    (r: GameResult) => (r.rows[0].value = 2),
    (r: GameResult) => (r.rank_complete = false),
    (r: GameResult) => (r.rows[1].rank = 1),
    (r: GameResult) => (r.offset = 1),
  ];
  for (const change of invalid) {
    const c = structuredClone(r);
    change(c);
    expect(answerFor(c).ranking).toBeUndefined();
  }
});
it("counts each player once, retains both qualifying thresholds and leaves zero distinct from a mismatch", () => {
  const { game: r } = solo(false, false);
  Object.assign(r.request, {
    group_by: "all",
    calculation: "distinct_players",
    steps: [
      { stat: "ast", min_value: 10 },
      { stat: "tov", max_value: 0 },
    ],
  });
  delete r.request.player_ids;
  const x = r.rows[0];
  x.group = {};
  x.player_id = x.player_name = null;
  x.label = "All matches";
  x.value = x.answer_value = x.sample.players = 4;
  r.unit = "players";
  const a = answerFor(r);
  expect(a.focus?.line.readings[0]).toMatchObject({
    value: "4",
    unit: "players",
  });
  expect(a.focus?.line.end).toMatch(/at least 10 assists and no turnovers/i);
  expect(
    evidence(r, undefined, undefined, undefined, a).grid.columns.map(
      (c) => c.name,
    ),
  ).toEqual(["Sample", "Player games", "Players"]);
  x.sample.players = 7;
  expect(answerFor(r).focus).toBeUndefined();
});

it("distinguishes the member, performance and drill units on a team ranking of individual scorers", () => {
  const r = history();
  Object.assign(r.request, {
    subject: "player",
    calculation: "distinct_players",
    steps: [{ stat: "pts", min_value: 50 }],
    season_type: "Regular Season",
  });
  r.unit = "players";
  for (const [i, x] of r.rows.entries()) {
    x.sample.players = 3 - i;
    x.sample.performances = 9 - i;
    x.sample.games = 6 - i;
  }
  const a = answerFor(r);
  expect(a.ranking?.story).toContain(
    "players who scored at least 50 points in a game",
  );
  expect(a.ranking?.entries[0].basis).toBe("9 player games");
  expect(render(<AnswerChart answer={a} />).container).toHaveTextContent(
    "9 player games",
  );
  expect(render(<GameHint answer={a} />).container).toHaveTextContent(
    "Select a team for games",
  );
  const file = evidence(r, undefined, undefined, undefined, a);
  expect(file.grid.columns.map((c) => c.name)).toEqual([
    "#",
    "Team",
    "Player games",
    "Players",
  ]);
  expect(file.grid.rows[0].slice(-2)).toEqual(["9", "3"]);
});

function grouped(key: "venue" | "month" | "outcome" = "month") {
  const { game: r } = solo(false, false);
  Object.assign(r.request, {
    group_by: key,
    calculation: "distinct_players",
    steps: [{ stat: "pts", min_value: 40 }],
  });
  delete r.request.player_ids;
  r.unit = "players";
  r.group_count = 2;
  r.rows.push(structuredClone(r.rows[0]));
  for (const [i, x] of r.rows.entries()) {
    const day = i ? "2025-12-04" : "2025-11-07";
    x.group = {
      [key]:
        key === "month"
          ? day.slice(0, 7)
          : key === "venue"
            ? i
              ? "away"
              : "home"
            : i
              ? "W"
              : "L",
    };
    x.player_id = x.player_name = null;
    x.venue = key === "venue" ? String(x.group[key]) : null;
    x.value = x.answer_value = x.sample.players = 5 + i;
    Object.assign(x.sample, {
      start_date: day,
      end_date: day,
      performances: 8,
      games: 7,
      wins: i ? 7 : 0,
      losses: i ? 0 : 7,
    });
    x.game_ids = Array.from(
      { length: 8 },
      (_, j) => "0022500" + i + "0" + Math.min(j, 6),
    );
  }
  return r;
}
it.each(["venue", "month", "outcome"] as const)(
  "keeps unique players, fixtures and appearances distinct within %s",
  (key) => {
    const r = grouped(key);
    const a = answerFor(r);
    expect(a.layout).toBe("listing");
    const sorted = orderedGroups(
      r,
      { column: "value", ascending: false, label: "Players" },
      a.tableOrder,
    );
    expect(sorted.rows.map((row) => row.drill_index)).toEqual([1, 0]);
    expect(a.observed?.forRow(sorted.rows[0])).toBe(a.observed?.get(a.rows[1]));
    expect(a.observed?.forRow(structuredClone(sorted.rows[0]))).toBeUndefined();
    const figure = render(<GameHeadline result={r} />).container;
    for (const target of [figure, copyCard(figure)]) {
      expect(target).toHaveTextContent(/Players/);
      expect(target).toHaveTextContent(/40/);
      expect(target).toHaveTextContent(
        key === "month" ? /Nov 2025/ : key === "outcome" ? /Losses/ : /Home/,
      );
      expect(target).toHaveTextContent(/5/);
      expect(target).toHaveTextContent(/7 games/);
      expect(target).not.toHaveTextContent(/8 games|8 GP|first result|leader/i);
    }
    const chart = render(<AnswerChart answer={a} />).container;
    expect(chart).toHaveTextContent(/Players by/i);
    expect(chart).not.toHaveTextContent(/8 games|8 GP/);
    const table = evidence(r, undefined, undefined, undefined, a).grid;
    expect(table.columns.map((x) => x.name)).toContain("Player games");
    expect(table.rows.flat().join(" ")).toMatch(/5\s+7 games/);
    r.rows[0].sample.games = 8;
    expect(answerFor(r).observed).toBeUndefined();
  },
);
it("never promises ties behind a hard limit even on a compound group", () => {
  const r = grouped();
  r.group_count = 17;
  Object.assign(r.request, {
    group_by: ["team", "month"],
    rank: "desc",
    limit: 2,
    include_ties: false,
  });
  for (const [i, x] of r.rows.entries()) {
    x.team_id = x.group!.team = 1610612748 + i;
    x.team_name = i ? "Milwaukee Bucks" : "Miami Heat";
    x.rank = 1;
    x.tied = 12;
    delete x.evidence;
    x.value = x.answer_value = x.sample.players = 5;
  }
  const card = render(<GameHeadline result={r} />).container;
  for (const target of [card, copyCard(card)]) {
    expect(target).toHaveTextContent(/12 tied for first/);
    expect(target).toHaveTextContent(/only 2|2 of 12|10 .*omitted/i);
    expect(target).not.toHaveTextContent(/table for remaining ties/i);
  }
});
