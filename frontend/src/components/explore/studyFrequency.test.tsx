import GameScore from "./GameScore";
import { GameLog } from "./Games";
import { fireEvent, screen, render } from "@testing-library/react";
import { it, expect, afterEach, vi } from "vitest";
import type { StudyResult, GameStage } from "../../api/study";
import type { Game } from "../../api/search";
import { runSearch } from "../../api/client";
import { studyLog, readAppearances } from "./studyGames";
import { studyStory } from "./studyStory";
import StudyHeadline from "./StudyHeadline";

vi.mock("../../api/client", () => ({ runSearch: vi.fn() }));
afterEach(() => vi.resetAllMocks());

// Deliberately vary every stage and column name. Their relationships, not
// names or the English prompt, distinguish a frequency from a share.
function answer() {
  const source: GameStage = {
    kind: "games",
    season: "2025-26",
    season_type: "Regular Season",
    player_ids: [17],
    name: "base",
    measures: ["total_stl"],
    by: ["player", "game"],
    compute: [
      {
        id: "takeaway",
        op: "count_if",
        tests: [{ column: "total_stl", op: "ge", value: 3 }],
      },
      {
        id: "in_game",
        op: "count_if",
        tests: [{ column: "games", op: "eq", value: 1 }],
      },
    ],
  };
  const col = { unit: "tests", precision: 2 };
  return {
    request: {
      version: "2",
      stages: [
        source,
        {
          kind: "summary",
          name: "end",
          source: "base",
          by: ["player"],
          metrics: [
            { id: "appearances", op: "sum", column: "in_game" },
            { id: "successes", op: "sum", column: "takeaway" },
          ],
          compute: [
            { id: "portion", op: "share", args: ["successes", "appearances"] },
          ],
        },
      ],
    },
    stages: [
      {
        name: "base",
        keys: ["player", "game"],
        groups: 3,
        complete: true,
        membership_complete: true,
      },
      {
        name: "end",
        keys: ["player"],
        complete: true,
        membership_complete: true,
      },
    ],
    view: "end",
    offset: 0,
    drill: null,
    has_more: false,
    notes: [],
    generation: "abc",
    definition_version: "2",
    cutoff: "2026-04-12",
    group_count: 1,
    complete: true,
    membership_complete: true,
    rows: [
      {
        keys: { player: 17 },
        labels: { player: "Sam Runner" },
        values: { successes: 2, appearances: 3, portion: 2 / 3 },
        context: {},
        missing: [],
        rate_inputs: {},
        evidence: {
          uncertain_measures: [],
          eligibility_complete: true,
          membership_complete: true,
          value_ranges: {},
        },
      },
    ],
    columns: {
      successes: { ...col, label: "Games with 3 steals" },
      appearances: { ...col, label: "Games" },
      portion: { label: "Rate", unit: "fraction", precision: 2 },
    },
  } as unknown as StudyResult;
}
it("answers the question in every style, without losing the eligible sample", () => {
  const r = answer();
  const { container, rerender } = render(
    <StudyHeadline result={r} wording="No hint" />,
  );
  expect(container).toHaveTextContent(
    /Sam Runner had at least 3 steals in 2 of 3 games during the 2025–26 regular season/,
  );
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    rerender(<StudyHeadline result={r} style={style} wording="No hint" />);
    expect(container.querySelector(".singleHero")).toHaveTextContent(
      /Sam Runner.*3\+ STL.*66.7%/,
    );
    expect(
      container.textContent?.replace(/\s+/g, " ").match(/2 of 3 games/g),
    ).toHaveLength(1);
    expect(container).not.toHaveTextContent(
      /takeaway|in_game|Hit rate|1 player/i,
    );
  }
});
it("keeps the definition of both the event and the games eligible for it", () => {
  const r = answer();
  const source = r.request.stages[0] as GameStage;
  source.steps = [{ wl: "L" }];
  source.measures.push("total_reb");
  source.compute!.unshift({
    id: "both",
    op: "count_if",
    tests: [
      ...source.compute![0].tests!,
      { column: "total_reb", op: "gt", value: 8 },
    ],
  });
  source.compute![1].tests = [{ column: "both", op: "eq", value: 2 }];
  const { container } = render(<StudyHeadline result={r} wording="Question" />);
  expect(container).toHaveTextContent(
    /at least 3 steals and more than 8 rebounds in 2 of 3 losses/,
  );
  source.compute![1].tests[0].value = 1;
  expect(studyStory(r)?.gameSample).toBeUndefined();
});
it("keeps zero successes distinct from no eligible games or a missing measure", () => {
  const r = answer(),
    row = r.rows[0];
  row.values.successes = row.values.portion = 0;
  const { container } = render(<StudyHeadline result={r} wording="Question" />);
  expect(container).toHaveTextContent(/0\.0%.*0 of 3 games/);
  expect(studyLog(r, studyStory(r))?.total).toBe(3);
  row.values.appearances = 0;
  row.values.portion = null;
  expect(studyStory(r)?.gameSample).toBeUndefined();
});
it.each([
  "incomplete",
  "missing",
  "population",
  "scope",
  "fraction",
  "identity",
  "other test",
  "weight",
  "stage",
])("keeps the full evidence path for an unsafe %s", (mode) => {
  const r = answer(),
    row = r.rows[0];
  const [s, t] = r.request.stages;
  if (s.kind !== "games" || t.kind !== "summary") throw Error();
  if (mode === "incomplete") r.complete = false;
  if (mode === "missing") row.evidence.uncertain_measures = ["successes"];
  if (mode === "population") r.additional_possible_groups = 1;
  if (mode === "scope") s.window = { mode: "first", size: 9 };
  if (mode === "fraction") row.values.portion = 0.77;
  if (mode === "identity") s.player_ids = [22];
  if (mode === "other test") s.compute![1].tests![0].column = "total_stl";
  if (mode === "weight") t.metrics[0].weight = "games";
  if (mode === "stage") t.source = "ignored";
  expect(studyStory(r)?.gameSample).toBeUndefined();
});
function event(i: number) {
  const stl = i === 2 ? 1 : 3;
  const game: Game = {
    game_id: "g" + i,
    game_date: "2026-01-0" + i,
    team_abbr: "DEN",
    team_id: 1610612743,
    opponent_team_abbr: "BOS",
    opponent_team_id: 1610612738,
    wl: "L",
    venue: "home",
    pts: 14,
    reb: 4,
    ast: 6,
    player_name: "Sam Runner",
    player_id: 17,
    stats: { season: "2025-26", stl },
  };
  return {
    stage: "base",
    game,
    context: { test_takeaway: i === 2 ? 0 : 1, test_in_game: 1 },
  };
}
it.each([
  "valid",
  "lost hit",
  "missing basis",
  "different player",
  "new generation",
  "unrelated stage",
  "duplicate",
])("never shows an unsorted prefix as the latest games (%s)", async (mode) => {
  const r = answer(),
    item = studyLog(r, studyStory(r));
  expect(item?.fields[0]).toBe("stl");
  const last = event(3);
  if (mode === "lost hit") last.context.test_takeaway = 0;
  if (mode === "missing basis") last.context.test_in_game = 0;
  if (mode === "different player") last.game.player_id = 19;
  if (mode === "unrelated stage") last.stage = "end";
  if (mode === "duplicate") last.game.game_id = "g2";
  const page = (offset: number, records: ReturnType<typeof event>[]) => ({
    ...r,
    drill: 0,
    offset,
    has_more: !offset,
    support: { records, count: 3, links: [], linked_groups: 0 },
  });
  vi.mocked(runSearch)
    .mockResolvedValueOnce(page(0, [event(2), event(1)]))
    .mockResolvedValueOnce({
      ...page(2, [last]),
      generation: mode === "new generation" ? "changed" : "abc",
    });
  const work = readAppearances(
    item!,
    new AbortController().signal,
    [],
    () => {},
    () => 1,
  );
  if (mode === "valid") {
    const all = await work;
    expect(all.map(({ game }) => game.game_id)).toEqual(["g3", "g2", "g1"]);
    expect(runSearch).toHaveBeenCalledTimes(2);
  } else
    await expect(work).rejects.toMatchObject({ code: "generation_changed" });
});

it("switches populations without a new search, with the same evidence in the box", () => {
  const r = answer(),
    target = studyLog(r, studyStory(r))!;
  const records = [event(2), event(1), event(3)];
  const games = records.map((x) => x.game);
  const origin = {
    generation: r.generation,
    request: target.stage,
    records,
    evidenceFields: target.evidenceFields,
    caption: "Steals",
    matching: new Set(games.slice(1)),
  };
  const { container, rerender } = render(
    <GameLog
      games={games}
      metric="stl"
      columns={target.fields}
      result={origin}
      matching={origin.matching}
    />,
  );
  const ids = () =>
    [...container.querySelectorAll("tr[data-game]")].map((n) =>
      n.getAttribute("data-game"),
    );
  expect(ids()).toEqual(["g3", "g1"]);
  fireEvent.click(screen.getByRole("button", { name: "All games (3)" }));
  expect(ids()).toEqual(["g3", "g2", "g1"]);
  fireEvent.click(screen.getByRole("button", { name: "STL" }));
  expect(ids()).toEqual(["g3", "g1", "g2"]);
  fireEvent.click(screen.getByRole("button", { name: "Matching (2)" }));
  expect(ids()).toEqual(["g3", "g1"]);
  expect(runSearch).not.toHaveBeenCalled();
  rerender(<GameScore result={origin} g={games[0]} teams={[]} />);
  expect(container.querySelector("summary")).toHaveTextContent(
    /Sam Runner · 1 STL.*No match/,
  );
  rerender(<GameScore result={origin} g={games[1]} teams={[]} />);
  expect(container.querySelector("summary")).toHaveTextContent(
    /Sam Runner · 3 STL.*Matched/,
  );
});
