import { fireEvent, render, screen } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import { examples, sample } from "../study/examples";
import { newRequest } from "../../lib/search";
import { validRequest } from "../../lib/answerLink";
import { gameChanges, studyChanges } from "./refine";
import type { StudyRequest } from "../../api/study";
import type { GameRequest } from "../../api/search";
import FollowUp from "./FollowUp";
import { gamePrompts, suggestionsFor } from "./prompts";

it("varies only the upstream defense cutoff or the per-season game minimum, never both", () => {
  const q: StudyRequest = {
    version: "2",
    stages: examples["Repeat seasons against top defenses"],
  };
  const [up] = studyChanges(q, "What about top 4 defenses?");
  expect(up.request.stages[0].rank).toEqual({
    column: "def_rating",
    order: "asc",
    top: 4,
    within: ["season"],
  });
  expect(up.request.stages.slice(1)).toEqual(q.stages.slice(1));
  const [down] = studyChanges(q, "require 10 games per season");
  expect(down.request.stages[1]).toMatchObject({
    minimums: [{ stat: "games", minimum: 10, by: ["player", "season"] }],
  });
  expect(down.request.stages[0]).toBe(q.stages[0]);
  expect(down.request.stages[2]).toBe(q.stages[2]);
  expect(validRequest(up.request) && validRequest(down.request)).toBe(true);
  expect(studyChanges(q, "top 4 defenses with no minimum")).toEqual([]);
});

it("distinguishes selecting wins before the window from wins within it", () => {
  const q: StudyRequest = {
    version: "2",
    stages: [sample("recent", { window: { mode: "last", size: 10 } })],
  };
  const choices = studyChanges(q, "Wins only");
  expect(choices).toHaveLength(2);
  expect(choices[0].request.stages[0]).toEqual({
    ...q.stages[0],
    steps: [{ wl: "W" }],
  });
  expect(choices[1].request.stages[0]).toMatchObject({
    window: { after: [{ wl: "W" }] },
  });
  const [loss] = studyChanges(choices[1].request, "losses instead");
  expect(loss.request.stages[0]).toMatchObject({
    window: { mode: "last", size: 10, after: [{ wl: "L" }] },
  });
  expect(studyChanges(q, "First 5 games")).toEqual([]);
  expect(studyChanges(q, "last 6 games")[0].request.stages[0]).toMatchObject({
    window: { size: 6 },
  });
});

it("asks which of two floors to remove, then preserves the other stage and the comparison", () => {
  const q: StudyRequest = {
    version: "2",
    stages: examples["Playoff gains with shooting maintained"],
  };
  const apply = vi.fn();
  render(
    <FollowUp
      current={q}
      close={() => {}}
      examples={["Wins only"]}
      changes={(t) => studyChanges(q, t)}
      edit={() => {}}
      apply={apply}
    />,
  );
  fireEvent.change(screen.getByLabelText("Follow up"), {
    target: { value: "Remove the minimum" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Apply" }));
  expect(apply).not.toHaveBeenCalled();
  expect(screen.getByText("Which part should change?")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /Step 2/ }));
  expect(apply).toHaveBeenCalledWith({
    ...q,
    stages: [q.stages[0], { ...q.stages[1], minimums: [] }, q.stages[2]],
  });
  expect(
    studyChanges(q, "Step 1, minimum 34 games")[0].request.stages[0],
  ).toMatchObject({ minimums: [{ minimum: 34 }] });
});

it("keeps the first side and its signed margin for secondary conditions", () => {
  const q: GameRequest = {
    ...newRequest(),
    rank: null,
    subject: "team",
    group_by: "all",
    calculation: "record",
    metric: "win_pct",
    matchup: {
      kind: "frequency",
      stat: "fg3m",
      margin: 1,
      direction: "more",
      denominator: "eligible",
      cuts: [],
    },
  };
  const [a] = gameChanges(q, "at least 5 more threes");
  const [exact] = gameChanges(q, "exactly 5 more threes");
  const [second] = gameChanges(exact.request, "but at least 3 fewer rebounds");
  expect(second.request.matchup).toMatchObject({
    margin: 5,
    exact_margin: true,
    lose: "reb",
    secondary_margin: 3,
    exact_secondary: false,
  });
  expect(
    gameChanges(second.request, "at least 5 more")[0].request.matchup,
  ).toMatchObject({ margin: 5, exact_margin: false, secondary_margin: 3 });
  expect(gameChanges(a.request, "and 0 fewer steals")).toHaveLength(0);
  const [b] = gameChanges(a.request, "and lose the rebounding battle");
  expect(b.request.matchup).toEqual({ ...q.matchup, margin: 5, lose: "reb" });
  expect(gameChanges(b.request, "also more assists")).toHaveLength(0);
  expect(
    gameChanges(a.request, "include ties")[0].request.matchup,
  ).toMatchObject({ margin: 5, denominator: "all" });
  const all = gameChanges(q, "including ties")[0].request;
  expect(all.matchup).toEqual({ ...q.matchup, denominator: "all" });
  expect(gameChanges(all, "without ties")[0].request.matchup).toEqual(
    q.matchup,
  );
  expect(gameChanges(q, "more turnovers")[0].request.matchup).toMatchObject({
    stat: "tov",
  });
  expect(gameChanges(q, "wins only")).toHaveLength(0);
});
it("keeps ordered steps and explicit times when editing a parent", () => {
  const q: GameRequest = {
    ...newRequest(),
    start_date: "2024-12-01",
    metric: "fg_pct",
    calculation: "rate",
    minimum: 20,
    min_attempts: 10,
    steps: [{ venue: "home" }, { last: 5 }],
  };
  expect(gameChanges(q, "remove the minimum")).toHaveLength(2);
  expect(gameChanges(q, "Remove the game minimum")[0].request).toEqual({
    ...q,
    minimum: 1,
  });
  expect(gameChanges(q, "road games instead")[0].request.steps).toEqual([
    { venue: "away" },
    { last: 5 },
  ]);
  expect(gameChanges(q, "last year")).toHaveLength(0);
  expect(
    gameChanges({ ...newRequest(), rank: null }, "constructor"),
  ).toHaveLength(0);
});

it("distinguishes ordered game edits and rejects a mismatched ranking population", () => {
  const q = {
    ...newRequest(),
    rank: "desc" as const,
    subject: "player" as const,
  };
  const [{ request }] = gameChanges(q, "last 10 games");
  const [before, within] = gameChanges(request, "Wins only");
  expect(before.request.steps).toEqual([{ wl: "W" }, { last: 10 }]);
  expect(within.request.steps).toEqual([{ last: 10 }, { wl: "W" }]);
  expect(gameChanges(q, "top 5 teams")).toEqual([]);
  expect(gameChanges(q, "rank by wins")).toEqual([]);
  expect(gameChanges(q, "top 5 players")[0].request).toMatchObject({
    limit: 5,
    include_ties: true,
  });
});

it("only offers executable changes, including after wins, repeated prompts or a qualifying filter", () => {
  const q: GameRequest = {
    ...newRequest(),
    season: "2025-26",
    subject: "player",
    rank: null,
    player_ids: [11],
    steps: [{ wl: "W" }],
  };
  const choices = suggestionsFor(
    q,
    [
      "In wins",
      "Unknown condition",
      "In losses",
      "In losses",
      ...gamePrompts(q),
    ],
    (t) => gameChanges(q, t),
  );
  expect(choices).toEqual(["In losses", "All games", "Compare last season"]);
  expect(
    suggestionsFor(
      { ...q, rank: "desc" },
      gamePrompts({ ...q, rank: "desc" }),
      (t) => gameChanges({ ...q, rank: "desc" }, t),
    ),
  ).not.toContain("In wins");
});

it("names both possible samples without suggesting dates before the last games", () => {
  const q: GameRequest = {
    ...newRequest(),
    season: "2025-26",
    rank: null,
    player_ids: [9],
    steps: [{ last: 10 }],
  };
  expect(gameChanges(q, "in wins").map((c) => c.title)).toEqual([
    "Last 10 wins",
    "Wins among the last 10 games",
  ]);
  const [first, inTen] = gameChanges(q, "on the road");
  expect([first.title, inTen.title]).toEqual([
    "Last 10 road games",
    "Road games among the last 10 games",
  ]);
  expect(first.request.steps).toEqual([{ venue: "away" }, { last: 10 }]);
  expect(inTen.request.steps).toEqual([{ last: 10 }, { venue: "away" }]);
  const period = gameChanges({ ...q, period: "Q4" }, "in losses");
  expect(period[1].title).toMatch(/losses among the last 10 Q4 appearances/i);
  const one = gameChanges({ ...q, steps: [{ last: 1 }] }, "in losses");
  expect(one[0].title).toBe("Last loss");
  expect(one[1].title).toMatch(/last game/i);
});

it("describes the same choice for opening games while preserving steps on linked studies", () => {
  const query: StudyRequest = {
    version: "2",
    stages: [sample("opening", { window: { mode: "first", size: 7 } })],
  };
  const pair = studyChanges(query, "home games");
  expect(pair.map((c) => c.title)).toEqual([
    "First 7 home games",
    "Home games among the first 7 games",
  ]);
  expect(pair[0].request.stages[0]).toMatchObject({
    steps: [{ venue: "home" }],
  });
  expect(pair[1].request.stages[0]).toMatchObject({
    window: { after: [{ venue: "home" }] },
  });
  const rolling = studyChanges(
    {
      version: "2",
      stages: [sample("stretches", { window: { mode: "rolling", size: 7 } })],
    },
    "in wins",
  );
  expect(rolling[0].title).toMatch(/filter.*wins.*first/i);
  expect(rolling[1].title).toMatch(/wins.*within/i);
});
