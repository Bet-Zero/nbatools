import Research from "./Research";
import { answerFor } from "./answer";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
import { planStudy } from "./presentation";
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

function forClub() {
  const r = answer();
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.team_ids = [1610612743];
  s.steps = [{ wl: "L" }];
  r.columns.appearances.label = "arbitrary";
  r.columns.successes.label = "sample_a";
  r.columns.portion.label = "ratio0";
  return r;
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "preserves the denominator, club and event across a restricted frequency in %s",
  (style) => {
    const r = forClub();
    const plan = planStudy(r);
    const root = render(
      <StudyHeadline
        result={r}
        wording="unrelated"
        style={style}
        plan={plan}
      />,
    ).container;
    for (const card of [root, copyCard(root)]) {
      expect(card).toHaveTextContent(
        /Sam Runner.*3\+ STL.*66\.7%.*2 of 3 losses.*Denver Nuggets.*2025–26/i,
      );
      expect(card).not.toHaveTextContent(
        /arbitrary|sample_a|ratio0|membership|tests/i,
      );
    }
    expect(plan.answer.purpose).toBe("frequency");
    expect(plan.answer.rows[0]).toMatchObject({
      games: 3,
      art: { team: "DEN", teamId: 1610612743 },
    });
    expect(studyLog(r, plan.story, plan.answer)?.total).toBe(3);
    const f = evidence(r, undefined, plan);
    expect(f.wording).toMatch(/2 of 3 losses.*Denver Nuggets.*2025–26/);
    expect(f.grid.columns.map((c) => c.name)).toEqual([
      "Player",
      "Rate",
      "3+ STL",
      "Losses",
    ]);
    expect(f.grid.rows[0]).toEqual(["Sam Runner", "66.7%", "2", "3"]);
  },
);
it.each(["wrong club", "wrong outcome", "wrong venue"])(
  "refuses a frequency drill with the %s even when both trial counts match",
  async (fault) => {
    const r = forClub();
    const stage = r.request.stages[0] as GameStage;
    stage.steps!.push({ venue: "home" });
    const a = answerFor(r);
    const t = studyLog(r, studyStory(r), a);
    expect(t).toBeDefined();
    const last = event(3);
    if (fault === "wrong club") last.game.team_id = 1610612742;
    if (fault === "wrong outcome") last.game.wl = "W";
    if (fault === "wrong venue") last.game.venue = "away";
    vi.mocked(runSearch).mockResolvedValueOnce({
      ...r,
      drill: 0,
      support: {
        count: 3,
        records: [event(2), event(1), last],
        links: [],
        linked_groups: 0,
      },
    });
    await expect(
      readAppearances(
        t!,
        new AbortController().signal,
        [],
        () => {},
        () => 3,
      ),
    ).rejects.toMatchObject({ code: "generation_changed" });
  },
);

it("orders the event, eligible games and earlier window independently of aliases", () => {
  const r = forClub(),
    stage = r.request.stages[0] as GameStage;
  stage.opponent_ids = [1610612738];
  stage.steps = [{ last: 6 }, { venue: "away" }, { wl: "L" }];
  expect(answerFor(r).frequency?.sentence).toBe(
    "Sam Runner had at least 3 steals in 2 of 3 road losses among his last 6 games for the Denver Nuggets against the Boston Celtics during the 2025–26 regular season.",
  );
  stage.steps = [{ venue: "away" }, { wl: "L" }, { last: 3 }];
  expect(answerFor(r).frequency?.sentence).toContain(
    "2 of his last 3 road losses for the Denver Nuggets against the Boston Celtics",
  );
  stage.opponent_ids = [1610612738, 1610612744];
  expect(answerFor(r).frequency).toBeUndefined();
  stage.opponent_ids = [];
  stage.steps = [{ venue: "away" }, { wl: "L" }, { last: 2 }];
  expect(answerFor(r).frequency).toBeUndefined();
});

it("plots the eligible games, including failures, without a second drill or treating the event rate as a mean", async () => {
  const r = forClub();
  Object.assign(r, {
    unmatched: {},
    page_size: 50,
    through: "2026-04-12",
    support: null,
  });
  r.stages.forEach((s, i) =>
    Object.assign(s, {
      kind: i ? "summary" : "games",
      parents: i ? ["base"] : [],
      notes: [],
      excluded: {},
      groups: i ? 1 : 3,
    }),
  );
  vi.mocked(runSearch).mockResolvedValueOnce({
    ...r,
    drill: 0,
    support: {
      count: 3,
      records: [event(2), event(1), event(3)],
      links: [],
      linked_groups: 0,
    },
  });
  const ui = render(
    <Research
      result={r}
      wording="Test"
      steps={[]}
      onOpen={vi.fn()}
      onPage={vi.fn()}
      ask={vi.fn()}
      apply={vi.fn()}
      edit={vi.fn()}
      save={vi.fn()}
      bookmarked={false}
      manage={null}
    />,
  );
  await screen.findByRole("button", { name: "All games (3)" });
  fireEvent.click(screen.getByRole("button", { name: /Show chart/ }));
  const chart = ui.container.querySelector(".chart");
  expect(chart).toHaveTextContent(/3 steals in 2 of 3 losses.*Denver Nuggets/);
  expect(screen.getByLabelText("Chart measure")).toHaveValue("stl");
  const picker = screen.getByLabelText("Inspect game") as HTMLSelectElement;
  expect([...picker.options].map((o) => o.value)).toEqual([
    "",
    "g1",
    "g2",
    "g3",
  ]);
  fireEvent.change(picker, { target: { value: "g2" } });
  expect(chart?.querySelector('tr[data-game="g2"]')).toHaveTextContent("1");
  expect(chart).not.toHaveTextContent(/66.7%.*in this sample/);
  expect(runSearch).toHaveBeenCalledTimes(1);
});

function tracked(by: "month" | "opponent" = "month") {
  const r = answer();
  const [src, summary] = r.request.stages;
  if (src.kind !== "games" || summary.kind !== "summary") throw Error();
  src.by = ["player", by, "game"];
  summary.by = ["player", by];
  const parts =
    by === "month"
      ? ["2025-10", "2025-11", "2026-01", "2026-02"]
      : [1610612738, 1610612744, 1610612748, 1610612750];
  r.rows = parts.map((p, i) => {
    const x = structuredClone(r.rows[0]);
    x.keys[by] = p;
    x.labels[by] = typeof p === "string" ? p : ["BOS", "GSW", "MIA", "MIN"][i];
    x.values.successes = i;
    x.values.portion = i / 3;
    return x;
  });
  r.group_count = r.stages[1].groups = r.rows.length;
  r.stages[0].groups = 3 * r.rows.length;
  for (const [i, s] of r.stages.entries())
    Object.assign(s, {
      keys: i ? summary.by : src.by,
      kind: i ? "summary" : "games",
      parents: i ? [src.name] : [],
      excluded: {},
    });
  return r;
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps successful and eligible games with the rate by calendar interval in %s",
  (style) => {
    const r = tracked(),
      plan = planStudy(r),
      a = plan.answer;
    expect(a.field?.points).toHaveLength(4);
    expect(a.field?.chart).toBe(true);
    const el = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="ignored" />,
    ).container;
    for (const node of [el, copyCard(el)]) {
      expect(node).toHaveTextContent(/3\+ STL.*month/i);
      expect(node).toHaveTextContent(/Sam Runner/);
      expect(node).toHaveTextContent(/Oct.*0\.0%.*0 of 3/);
      expect(node).toHaveTextContent(/Dec/);
      expect(node).not.toHaveTextContent(
        /groups|tests|full breakdown|eligible_games|portion/i,
      );
    }
    const { grid, wording } = evidence(r, undefined, plan);
    expect(wording).toMatch(/3\+ STL.*month/);
    expect(grid.rows.map((xs) => xs.join(" ")).at(-1)).toMatch(
      /Feb.*100\.0%\s+3 of 3/,
    );
    expect(grid.columns.map((c) => c.name).join(" ")).not.toMatch(
      /tests|portion|games games/i,
    );
  },
);
it("a page can describe local frequencies but can neither pool the field nor pick a winner", () => {
  const r = tracked("opponent");
  r.rows = r.rows.slice(0, 2);
  r.page_size = 2;
  r.has_more = true;
  const plan = planStudy(r);
  expect(plan.answer.field?.points).toHaveLength(2);
  const el = render(
    <StudyHeadline result={r} plan={plan} wording="ignored" />,
  ).container;
  expect(el).toHaveTextContent(/BOS.*0 of 3.*GSW.*1 of 3/);
  expect(el).not.toHaveTextContent(/1 of 6|most|highest|leader|1 of 12/);
});
it("only interprets a one-to-one partition of the source games as grouped frequencies", () => {
  for (const bad of [
    "sum",
    "share",
    "base",
    "membership",
    "unrelated",
    "order",
    "source",
    "duplicate",
    "floor",
  ]) {
    const r = tracked(),
      [s, t] = r.request.stages;
    if (s.kind !== "games" || t.kind !== "summary") throw Error();
    if (bad === "sum") r.stages[0].groups++;
    if (bad === "source") t.source = "other";
    if (bad === "duplicate") r.rows[0].keys.month = r.rows[1].keys.month;
    if (bad === "order") t.compute![0].args!.reverse();
    if (bad === "base") r.rows[1].values.appearances = 0;
    if (bad === "share") r.rows[1].values.portion = 0;
    if (bad === "membership") r.rows[1].evidence.membership_complete = false;
    if (bad === "unrelated") s.compute![1].tests![0].column = "total_stl";
    if (bad === "floor")
      s.minimums = [{ by: ["player"], stat: "games", minimum: 7 }];
    expect(answerFor(r).field, bad).toBeUndefined();
  }
});
it.each(["Classic", "Minimal"])(
  "distinguishes the eligible game condition from the event in %s",
  (style) => {
    const r = answer();
    const s = r.request.stages[0] as GameStage;
    s.steps = [{ stat: "pts", min_value: 20 }];
    const plan = planStudy(r);
    expect(plan.answer.frequency).toBeDefined();
    const el = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="" />,
    ).container;
    expect(el).toHaveTextContent(/3\+ STL.*66\.7%.*2 of 3 games.*20 points/i);
    expect(evidence(r, undefined, plan).wording).toMatch(
      /3 steals.*2 of 3 games.*20 points/i,
    );
  },
);

it("keeps a verified club across pages, but never extrapolates from the visible opponents", () => {
  const r = tracked("opponent");
  const proof = {
    team_id: 1610612743,
    team_abbr: "DEN",
    first_season: "2025-26",
    last_season: "2025-26",
  };
  for (const row of r.rows) row.club = proof;
  r.rows = r.rows.slice(0, 2);
  r.page_size = 2;
  r.has_more = true;
  const art = () => answerFor(r).field?.art;
  expect(art()?.team).toBeUndefined();
  r.group_club = { ...proof, subject: "player", id: 17 };
  expect(art()).toMatchObject({ season: "2025-26", person: 17, team: "DEN" });
  r.group_club.id = 18;
  expect(art()?.team).toBeUndefined();
  r.group_club.id = 17;
  r.rows[0].club = null;
  expect(art()?.team).toBeUndefined();
  r.rows[0].club = { ...proof, team_id: 1610612738, team_abbr: "BOS" };
  expect(art()?.team).toBeUndefined();
  r.rows[0].club = proof;
  r.group_club.last_season = "2026-27";
  expect(art()?.team).toBeUndefined();
});

function roleFrequency(role: "bench" | "starter") {
  const r = answer();
  const [s, t] = r.request.stages;
  if (s.kind !== "games" || t.kind !== "summary") throw Error();
  const team = 1610612743;
  const source = {
    ...s,
    player_ids: [],
    team_ids: [team],
    by: ["player", "team", "game"],
    steps: [{ field: "role", value: role }],
    compute: undefined,
  };
  const middle = {
    name: "together",
    kind: "summary",
    source: s.name,
    by: ["team", "game"],
    metrics: [
      { op: "count", id: "events" },
      { op: "sum", id: "combined", column: "total_stl" },
    ],
    compute: s.compute,
  };
  middle.compute![0].tests![0].column = "combined";
  middle.compute![1].tests![0] = { column: "events", op: "ge", value: 1 };
  t.source = middle.name;
  t.by = ["team"];
  r.request.stages = [source, middle, t] as StudyResult["request"]["stages"];
  r.stages = r.request.stages.map((x, i) => ({
    ...r.stages[0],
    kind: x.kind,
    name: x.name,
    keys: [source.by, middle.by, t.by][i],
    groups: [13, 3, 1][i],
    parents: i ? [r.request.stages[i - 1].name] : [],
    excluded: {},
  }));
  r.rows[0].labels = { team: "DEN" };
  r.rows[0].keys = { team };
  r.rows[0].club = {
    team_id: team,
    team_abbr: "DEN",
    first_season: s.season,
    last_season: s.season,
  };
  return r;
}
it.each(["bench", "starter"] as const)(
  "names the %s unit, not the number of appearances or an individual player",
  (role) => {
    const r = roleFrequency(role);
    const p = planStudy(r);
    const tag = role === "bench" ? "Bench" : "Starters";
    expect(p.answer.purpose).toBe("frequency");
    expect(p.answer.subject).toBe("team");
    expect(p.answer.ids).toEqual([1610612743]);
    expect(p.answer.rows[0]).toMatchObject({ games: 3, art: { team: "DEN" } });
    for (const style of ["Classic", "Comparison", "Context", "Minimal"]) {
      const el = render(
        <StudyHeadline result={r} wording="No hint" style={style} />,
      ).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent("Denver Nuggets");
        expect(card).toHaveTextContent(tag);
        expect(card).toHaveTextContent(
          /3\+ STL.*66\.7%.*2 of 3 games.*2025–26/,
        );
        expect(card).not.toHaveTextContent(/tests|→|13|appearances/);
      }
    }
    expect(studyLog(r, p.story, p.answer)).toBeUndefined();
    const e = evidence(r, undefined, p);
    expect(e.grid.rows[0]).toEqual([
      expect.stringMatching(/DEN|Denver/),
      "66.7%",
      "2",
      "3",
    ]);
    expect(e.wording).toMatch(/2 of 3 games/);
    expect(e.wording.toLowerCase()).toContain(tag.toLowerCase());
  },
);
it("does not treat arbitrary totals or filtered participants as the entire unit", () => {
  for (const bad of [
    "entry",
    "aggregate",
    "event",
    "order",
    "opponent",
    "excluded",
    "keys",
    "denominator",
    "count",
    "participant",
    "links",
  ]) {
    const r = roleFrequency("bench");
    const [s, t, f] = r.request.stages;
    if (s.kind !== "games" || t.kind !== "summary" || f.kind !== "summary")
      throw Error();
    if (bad === "entry")
      s.minimums = [{ stat: "games", by: ["player"], minimum: 10 }];
    if (bad === "aggregate") t.metrics[1].op = "mean";
    if (bad === "event") t.compute![0].tests![0].column = "events";
    if (bad === "order") f.compute![0].args!.reverse();
    if (bad === "opponent") s.opponent_ids = [1610612752];
    if (bad === "excluded") r.stages[1].excluded = { unresolved: 1 };
    if (bad === "keys") t.by = ["team"];
    if (bad === "denominator") t.compute![1].tests![0].value = 3;
    if (bad === "count") r.stages[1].groups = 4;
    if (bad === "participant") s.player_ids = [12];
    if (bad === "links") t.source = "absent";
    expect(answerFor(r).frequency, bad).toBeUndefined();
  }
});

function reduced(
  op: "median" | "sd" | "mean" | "min" | "sum" | "max" = "median",
) {
  const r = tracked();
  const [s, t] = r.request.stages;
  if (s.kind !== "games" || t.kind !== "summary") throw Error();
  delete s.compute;
  delete t.compute;
  t.metrics = [
    { id: "volume", op: "count" },
    { id: "output", op, column: "total_stl" },
  ];
  r.columns = {
    volume: { ...r.columns.appearances, unit: "rows", precision: 0 },
    output: { ...r.columns.successes, unit: "STL", label: "dont_print_this" },
  };
  r.rows.forEach((x, i) => {
    x.values = { volume: 3, output: i + 1 };
  });
  return r;
}
it.each([
  ["mean", "SPG"],
  ["median", "Median STL"],
  ["sd", "STL SD"],
  ["min", "Single-game low · STL"],
  ["max", "Single-game high · STL"],
  ["sum", "Total STL"],
] as const)(
  "names the %s of the underlying box credit, keeping GP and missing months",
  (op, name) => {
    const r = reduced(op),
      p = planStudy(r);
    expect(p.answer.field?.points.map((x) => x.x.games)).toEqual([3, 3, 3, 3]);
    for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
      const el = render(
        <StudyHeadline result={r} plan={p} wording="ignored" style={style} />,
      ).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent(name);
        expect(card).toHaveTextContent(/Oct.*1.*3 GP/);
        expect(card).toHaveTextContent("Dec");
        expect(card).not.toHaveTextContent(
          /volume|groups|dont_print_this|output/,
        );
      }
    }
    const grid = evidence(r, undefined, p).grid;
    expect(grid.columns.map((c) => c.name)).toEqual(["Month", "GP", name]);
    expect(grid.rows[0]).toEqual([
      "Oct 2025",
      "3",
      expect.stringMatching(/^1(\.0)?$/),
    ]);
  },
);
it.each([
  ["min", "low"],
  ["max", "high"],
] as const)(
  "names the single-game basis before GP on grouped %s without inventing a date",
  (op, label) => {
    const r = reduced(op);
    const [s, t] = r.request.stages;
    if (s.kind !== "games" || t.kind !== "summary") throw Error();
    s.by = ["player", "game", "outcome"];
    r.stages[0].keys = s.by;
    t.by = r.stages[1].keys = ["player", "outcome"];
    r.group_count = r.stages[1].groups = 2;
    r.stages[0].groups = 6;
    r.rows = r.rows.slice(0, 2).reverse();
    r.rows.forEach((x, i) => {
      x.keys = { player: 17, outcome: i ? "W" : "L" };
      x.labels = { player: "Sam Runner", outcome: i ? "Wins" : "Losses" };
    });
    const p = planStudy(r);
    const node = render(
      <StudyHeadline plan={p} result={r} wording="" />,
    ).container;
    for (const card of [node, copyCard(node)]) {
      expect(card).toHaveTextContent(
        "Single-game " + label + " · STL by result",
      );
      expect(card).toHaveTextContent(/2 steals in losses/);
      expect(card).toHaveTextContent(/1 steal in wins and 2 steals in losses/);
    }
    expect(evidence(r, undefined, p).grid.columns.at(-1)?.name).toBe(
      "Single-game " + label + " · STL",
    );
    r.has_more = true;
    r.rows = r.rows.slice(1);
    expect(planStudy(r).answer.field?.story).toBeUndefined();
  },
);
it("keeps paired game highs and lows visible and rejects contradictory ranges on either the value or its denominator", () => {
  const r = reduced("max"),
    s = r.request.stages[1];
  if (s.kind !== "summary") throw Error();
  s.metrics.push({ id: "second", op: "min", column: "total_stl" });
  r.columns.second = { ...r.columns.output };
  for (const row of r.rows) row.values.second = 0;
  const a = answerFor(r);
  expect(a.field?.heading).toBe("Single-game highs and lows · STL by month");
  expect(a.field?.compact?.map((c) => c.label)).toEqual([
    "High STL",
    "Low STL",
  ]);
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const el = render(
      <StudyHeadline result={r} wording="" style={style} />,
    ).container;
    for (const card of [el, copyCard(el)]) {
      expect(card).toHaveTextContent(/single-game/i);
      expect(card).toHaveTextContent(/High STL.*Low STL.*Oct.*1.*0/i);
    }
  }
});
it.each(["venue", "role", "outcome"] as const)(
  "keeps single-game lows and highs together by %s",
  (d) => {
    const r = reduced("min");
    const [s, t] = r.request.stages;
    if (s.kind !== "games" || t.kind !== "summary") throw Error();
    s.by = ["player", d, "game"];
    t.by = ["player", d];
    t.metrics.push({ id: "second", op: "max", column: "total_stl" });
    r.stages[0].keys = s.by;
    r.stages[1].keys = t.by;
    r.group_count = r.stages[1].groups = 2;
    r.stages[0].groups = 6;
    r.columns.second = { ...r.columns.output };
    r.rows = r.rows.slice(0, 2);
    for (const [i, x] of r.rows.entries()) {
      const key = {
        venue: ["home", "away"],
        role: ["starter", "bench"],
        outcome: ["W", "L"],
      }[d][i];
      x.keys = { player: 17, [d]: key };
      x.labels = { player: "Sam Runner", [d]: key };
      x.values.second = 5 + i;
    }
    const a = answerFor(r);
    expect(a.field?.heading).toMatch(/Single-game lows and highs · STL by/i);
    expect(a.field?.extras).toEqual([]);
    for (const style of ["Classic", "Comparison", "Minimal", "Context"]) {
      const el = render(
        <StudyHeadline result={r} style={style} wording="" />,
      ).container;
      for (const node of [el, copyCard(el)]) {
        expect(node).toHaveTextContent(/Low STL.*High STL.*1.*5.*2.*6/);
        expect(node).not.toHaveTextContent(/also in the table/i);
      }
    }
  },
);
it.each([
  ["role", "starter", "bench appearances"],
  ["outcome", "L", "wins"],
  ["venue", "away", "home games"],
] as const)(
  "distinguishes the sole %s in a grouped summary from the first page of two",
  (d, level, missing) => {
    const r = reduced("max");
    const [s, t] = r.request.stages;
    if (s.kind !== "games" || t.kind !== "summary") throw Error();
    s.by = ["player", d, "game"];
    t.by = ["player", d];
    r.stages[0].keys = s.by;
    r.stages[1].keys = t.by;
    r.rows = r.rows.slice(0, 1);
    const [row] = r.rows;
    row.keys = { player: 17, [d]: level };
    row.labels = { player: "Sam Runner", [d]: level };
    r.group_count = r.stages[1].groups = 1;
    r.stages[0].groups = 3;
    const notice = new RegExp("no qualifying " + missing, "i");
    for (const style of ["Classic", "Context", "Minimal", "Comparison"]) {
      const el = render(
        <StudyHeadline result={r} style={style} wording="" />,
      ).container;
      for (const node of [el, copyCard(el)])
        expect(node).toHaveTextContent(notice);
    }
    r.has_more = true;
    r.page_size = 1;
    r.group_count = r.stages[1].groups = 2;
    r.stages[0].groups = 6;
    const el = render(<StudyHeadline result={r} wording="" />).container;
    expect(el).not.toHaveTextContent(notice);
    expect(copyCard(el)).not.toHaveTextContent(notice);
  },
);
it.each(["output", "volume"])(
  "does not assert a grouped high with a conflicting interval for %s",
  (key) => {
    const r = reduced("max");
    r.rows[0].evidence.value_ranges[key] = [1, 9];
    expect(answerFor(r).reduction).toBeUndefined();
  },
);
it("never promotes an unrelated or filtered summary count to GP", () => {
  for (const fault of [
    "units",
    "total",
    "weights",
    "count",
    "base",
    "truncated",
    "earlier",
  ]) {
    const r = reduced(),
      [s, t] = r.request.stages;
    if (s.kind !== "games" || t.kind !== "summary") throw Error();
    if (fault === "units") r.columns.output.unit = "points";
    if (fault === "total") r.rows[2].values.volume = 0;
    if (fault === "weights") t.metrics[1].weight = "games";
    if (fault === "count") t.metrics[0].op = "distinct";
    if (fault === "base") t.metrics[1].column = "total_oreb";
    if (fault === "truncated") r.stages[0].groups++;
    if (fault === "earlier")
      s.having = [{ column: "games", op: "eq", value: 1 }];
    expect(answerFor(r).field, fault).toBeUndefined();
  }
});

function countedTrials(alias: string, ratio: boolean) {
  const r = answer();
  const [source, t] = r.request.stages;
  if (source.kind !== "games" || t.kind !== "summary") throw Error();
  source.compute = source.compute!.slice(0, 1);
  const sum = ratio ? "hits" : alias;
  t.metrics = [
    { id: "attempted", op: "count" },
    { id: sum, op: "sum", column: "takeaway" },
  ];
  t.compute = ratio
    ? [{ id: alias, op: "ratio", args: [sum, "attempted"] }]
    : [];
  const field = (label: string, unit: string) => ({
    label,
    unit,
    dimension: unit,
    precision: 4,
  });
  r.columns = {
    attempted: field("attempted", "rows"),
    [sum]: field(sum, "tests"),
  };
  r.rows[0].values = { attempted: 3, [sum]: 2 };
  if (ratio) {
    r.columns[alias] = {
      ...field(alias, "tests/rows"),
      denominator: "attempted",
    };
    r.rows[0].values[alias] = 2 / 3;
  }
  return r;
}
it.each(["avg_pts", "win_pct", "def_rating", "wins", "games", "other"])(
  "reads the event and denominator from their operations even with the alias %s",
  (alias) => {
    for (const ratio of [false, true]) {
      const r = countedTrials(alias, ratio);
      const plan = planStudy(r);
      for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
        const ui = render(
          <StudyHeadline result={r} wording="" style={style} />,
        ).container;
        for (const card of [ui, copyCard(ui)]) {
          expect(card).toHaveTextContent(/3\+ STL.*2 of 3 games/);
          expect(card).not.toHaveTextContent(
            /PPG|defensive rating|wins|win %|tests|rows|trials|0\.666/i,
          );
          if (ratio) expect(card).toHaveTextContent("66.7%");
          else expect(card).not.toHaveTextContent("%");
        }
      }
      const { grid } = evidence(r, undefined, plan);
      const heading = grid.columns.map((c) => c.name);
      expect(heading).toEqual(expect.arrayContaining(["3+ STL", "Games"]));
      expect(heading.join(" ")).not.toMatch(
        /wins|win %|defensive rating|points per game|trials|tests|rows/i,
      );
      if (ratio) expect(grid.rows[0][heading.indexOf("Rate")]).toBe("66.7%");
      expect(studyLog(r, plan.story, plan.answer)?.total).toBe(3);
    }
  },
);
it("keeps the event proof when eligibility is a count of the original games", async () => {
  for (const bad of [false, true]) {
    const r = countedTrials("rate", true);
    const target = studyLog(r, studyStory(r));
    expect(target?.total).toBe(3);
    const records = [event(3), event(1), event(2)];
    for (const e of records) Reflect.deleteProperty(e.context, "test_in_game");
    if (bad) Reflect.deleteProperty(records[0].context, "test_takeaway");
    vi.mocked(runSearch).mockResolvedValueOnce({
      ...r,
      drill: 0,
      support: { records, count: 3, links: [], linked_groups: 0 },
    });
    const got = readAppearances(
      target!,
      new AbortController().signal,
      [],
      () => {},
      () => 1,
    );
    if (bad)
      await expect(got).rejects.toMatchObject({ code: "generation_changed" });
    else expect(await got).toHaveLength(3);
  }
});

it.each([
  "wrong order",
  "mixed basis",
  "extra grouping",
  "mismatched denominator",
  "wrong unit",
  "unproven numerator",
])("does not present row counts as a game frequency with %s", (issue) => {
  const r = countedTrials("ratio", true);
  const [s, t] = r.request.stages;
  if (s.kind !== "games" || t.kind !== "summary") throw Error();
  if (issue === "wrong order") t.compute![0].args!.reverse();
  if (issue === "mixed basis") t.metrics[0].weight = "games";
  if (issue === "extra grouping") s.by!.push("team");
  if (issue === "mismatched denominator") r.columns.ratio.denominator = "hits";
  if (issue === "wrong unit") r.columns.attempted.unit = "players";
  if (issue === "unproven numerator")
    r.rows[0].evidence.uncertain_measures.push("hits");
  expect(answerFor(r).frequency).toBeUndefined();
  expect(studyLog(r, studyStory(r))?.frequency).toBeUndefined();
});

function variableTrials(rate: boolean) {
  const r = countedTrials(rate ? "win_pct" : "avg_pts", rate);
  r.complete = false;
  const row = r.rows[0];
  row.values.attempted = null;
  row.evidence.uncertain_measures = ["attempted"];
  row.evidence.value_ranges.attempted = [2, 3];
  if (rate) {
    row.values.win_pct = null;
    row.evidence.uncertain_measures.push("win_pct");
    row.evidence.value_ranges.win_pct = [2 / 3, 1];
  }
  Object.assign(r.stages[0], {
    kind: "games",
    groups: 2,
    inputs: 3,
    parents: [],
    complete: false,
    membership_complete: false,
    excluded: { unresolved: 1 },
    additional_possible_groups: 1,
  });
  Object.assign(r.stages[1], {
    kind: "summary",
    groups: 1,
    inputs: 1,
    parents: ["base"],
    complete: false,
    excluded: {},
  });
  r.notes = ["Not final.", "See base.", "Clock review needed."];
  r.note_info = [
    { code: "marked_values" },
    { code: "unresolved_stage", key: "base" },
    null,
  ];
  return r;
}

it.each([true, false])(
  "preserves the verified event count when the eligible sample is a range (rate %s)",
  (rate) => {
    const r = variableTrials(rate);
    const plan = planStudy(r);
    for (const style of ["Classic", "Comparison", "Context", "Minimal"]) {
      const body = render(
        <StudyHeadline result={r} wording="" style={style} />,
      ).container;
      for (const card of [body, copyCard(body)]) {
        expect(card).toHaveTextContent(/Sam Runner.*3\+ STL/);
        expect(card).toHaveTextContent(/2 of 2–3 games/);
        if (rate) expect(card).toHaveTextContent(/66\.7%–100\.0%/);
        else expect(card).not.toHaveTextContent(/%/);
        expect(card).toHaveTextContent(/1 unresolved appearance/i);
        expect(card).toHaveTextContent("Clock review needed.");
        expect(card).not.toHaveTextContent(
          /win %|points per game|tests|rows|Not final|See base/i,
        );
        expect(card.querySelector(".barTrack")).toBeNull();
      }
    }
    expect(plan.standalone).toMatch(/2 of 2–3 games.*1 unresolved appearance/i);
    const { grid } = evidence(r, undefined, plan);
    const labels = grid.columns.map((c) => c.name);
    expect(labels).toEqual(expect.arrayContaining(["3+ STL", "Games"]));
    expect(grid.rows[0][labels.indexOf("Games")]).toMatch(/Possible 2–3/);
    if (rate)
      expect(grid.rows[0][labels.indexOf("Rate")]).toBe(
        "Possible 66.7%–100.0%",
      );
    expect(studyLog(r, plan.story, plan.answer)).toBeUndefined();
  },
);
it("states a proven zero or perfect rate even when participation can change", () => {
  for (const [hits, rate] of [
    [0, 0],
    [2, 1],
  ]) {
    const r = variableTrials(true);
    const row = r.rows[0];
    row.values.hits = rate ? null : hits;
    row.values.win_pct = rate;
    row.evidence.uncertain_measures = ["attempted"];
    delete row.evidence.value_ranges.win_pct;
    if (rate) {
      row.evidence.value_ranges.hits = [2, 3];
      row.evidence.uncertain_measures.push("hits");
    }
    const card = render(<StudyHeadline result={r} wording="" />).container;
    expect(card).toHaveTextContent(
      rate ? /100\.0%.*all 2–3 games/i : /0\.0%.*0 of 2–3 games/,
    );
    expect(card).toHaveTextContent(/1 unresolved appearance/i);
    expect(card).not.toHaveTextContent(/possible rate|win %|PPG|tests|rows/i);
  }
});
it.each([
  "page",
  "denominator",
  "identity",
  "membership",
  "bad rate",
  "unmarked",
  "missing",
  "unknown eligibility",
  "unrelated input",
])("retains full evidence for an unsafe variable frequency %s", (fault) => {
  const r = variableTrials(true);
  const row = r.rows[0];
  if (fault === "page") r.has_more = true;
  if (fault === "denominator") r.columns.win_pct.denominator = "hits";
  if (fault === "identity") row.keys.player = 31;
  if (fault === "membership") row.evidence.membership_complete = false;
  if (fault === "bad rate") row.evidence.value_ranges.win_pct = [0.4, 1];
  if (fault === "unmarked") row.evidence.uncertain_measures = ["attempted"];
  if (fault === "missing") row.missing = ["hits"];
  if (fault === "unknown eligibility")
    row.evidence.eligibility_complete = false;
  if (fault === "unrelated input") r.stages[0].groups = 5;
  expect(planStudy(r).answer.frequency).toBeUndefined();
});

it.each([true, false])(
  "keeps visible trial columns in the same order and units as the exported grid (rate %s)",
  (rate) => {
    const r = variableTrials(rate);
    const table = trialTable(r);
    const { grid } = evidence(r, undefined, planStudy(r));
    expect(table).toHaveTextContent(
      rate ? /Possible 66\.7%–100\.0%/ : /3\+ STL.*Games/,
    );
    expect(table).not.toHaveTextContent(/No exact value|0\.6667/);
    expect(grid.columns[1].name).toBe(rate ? "Rate" : "3+ STL");
    expect(grid.rows[0][1]).toBe(rate ? "Possible 66.7%–100.0%" : "2");
    expect(runSearch).not.toHaveBeenCalled();
  },
);

it("keeps the source tests and their unit when other summary outputs prevent a frequency", () => {
  const r = countedTrials("def_rating", true);
  const [source, t] = r.request.stages;
  if (source.kind !== "games" || t.kind !== "summary") throw Error();
  t.metrics.push({ id: "avg_pts", op: "max", column: "total_stl" });
  r.columns.avg_pts = {
    unit: "STL",
    dimension: "STL",
    label: "avg_pts",
    precision: 2,
  };
  r.rows[0].values.avg_pts = 6;
  const plan = planStudy(r);
  expect(plan.answer.frequency).toBeUndefined();
  const output = render(
    <StudyHeadline result={r} plan={plan} wording="" />,
  ).container;
  const grid = evidence(r, undefined, plan).grid;
  for (const text of [
    output.textContent,
    copyCard(output).textContent,
    grid.columns.map((c) => c.name).join(" "),
  ]) {
    expect(text).not.toMatch(
      /points per game|defensive rating|tests\/rows|attempted|avg_pts|hits\b/i,
    );
    expect(text).toMatch(/steals.*3/i);
    expect(text).toMatch(/(?:most|highest|maximum).*steals/i);
    expect(text).toMatch(/games/i);
  }
  expect(grid.rows[0]).toContain("6");
});

function fieldTrials(rate: boolean, partial: boolean) {
  const r = partial
    ? variableTrials(rate)
    : countedTrials(rate ? "win_pct" : "avg_pts", rate);
  const s = r.request.stages[0] as GameStage;
  s.player_ids = [20, 17];
  const confirmed = countedTrials(rate ? "win_pct" : "avg_pts", rate).rows[0];
  confirmed.keys.player = 20;
  confirmed.labels.player = "Jules Rivera";
  r.rows.unshift(confirmed);
  r.stages[1].groups = r.group_count = 2;
  if (partial) {
    r.stages[0].groups = 5;
    r.stages[0].inputs = 6;
  } else {
    Object.assign(r.stages[0], {
      kind: "games",
      groups: 6,
      parents: [],
      excluded: {},
    });
    Object.assign(r.stages[1], {
      kind: "summary",
      parents: ["base"],
      excluded: {},
    });
  }
  return r;
}
it.each([
  [true, true],
  [true, false],
  [false, true],
  [false, false],
])(
  "uses each subject’s own numerator and eligible games (rate %s, partial %s)",
  (rate, partial) => {
    const r = fieldTrials(rate, partial);
    const live = trialTable(r);
    expect(live.querySelectorAll("th")[1]).toHaveTextContent(
      rate ? "Rate" : "3+ STL",
    );
    expect(live).not.toHaveTextContent(
      /No exact value|tests|0\.6667|2 of|win %|points per game/i,
    );
    if (partial && rate)
      expect(live).toHaveTextContent(/Possible 66\.7%–100\.0%/);
    expect(runSearch).not.toHaveBeenCalled();
    const plan = planStudy(r);
    for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
      const ui = render(
        <StudyHeadline result={r} plan={plan} wording="" style={style} />,
      ).container;
      for (const card of [ui, copyCard(ui)]) {
        expect(card).toHaveTextContent("3+ STL");
        expect(card).toHaveTextContent(/Jules Rivera.*2 of 3 games/);
        expect(card).toHaveTextContent(
          partial ? /Sam Runner.*2 of 2–3 games/ : /Sam Runner.*2 of 3 games/,
        );
        if (rate) expect(card).toHaveTextContent("66.7%");
        else expect(card).not.toHaveTextContent("%");
        if (partial && rate)
          expect(card).toHaveTextContent(/Possible 66\.7%–100\.0%/);
        if (partial)
          expect(card).toHaveTextContent(
            /unresolved appearance|appearance is unresolved/i,
          );
        expect(card).not.toHaveTextContent(
          /Tests|rows|win %|PPG|trials|Points per game|0\.6667|GP|led\b/i,
        );
      }
    }
    const grid = evidence(r, undefined, plan).grid;
    expect(grid.columns.map((c) => c.name).join(" ")).toContain("3+ STL");
    expect(grid.rows[0].join(" ")).toMatch(/2 of 3 games/);
    expect(grid.rows[1].join(" ")).toMatch(
      partial ? /2 of 2–3 games/ : /2 of 3 games/,
    );
    if (rate && partial)
      expect(grid.rows[1].join(" ")).toContain("66.7%–100.0%");
  },
);
it("does not transfer missing games from another subject or treat altered bounds as proven rates", () => {
  for (const defect of [
    "missing",
    "denominator",
    "source",
    "duplicate",
    "rangeless",
    "unit",
    "another page",
  ]) {
    const r = fieldTrials(true, true),
      last = r.rows[1];
    if (defect === "missing") r.stages[0].additional_possible_groups = 2;
    if (defect === "denominator") r.columns.win_pct.denominator = "hits";
    if (defect === "source") r.stages[0].groups = 7;
    if (defect === "duplicate") last.keys.player = 20;
    if (defect === "rangeless") delete last.evidence.value_ranges.win_pct;
    if (defect === "unit") r.columns.attempted.unit = "players";
    if (defect === "another page") {
      r.rows.shift();
      r.offset = 1;
    }
    expect(answerFor(r).reduction).toBeUndefined();
  }
});

function trialTable(r: StudyResult) {
  Object.assign(r, {
    unmatched: {},
    page_size: 25,
    through: r.cutoff,
    support: null,
    possible_entrants: [],
    withheld: [],
    additional_possible_groups: 0,
  });
  r.stages.forEach((x) => (x.notes = []));
  const ui = render(
    <Research
      result={r}
      wording="Test"
      steps={[]}
      onOpen={vi.fn()}
      onPage={vi.fn()}
      ask={vi.fn()}
      apply={vi.fn()}
      edit={vi.fn()}
      save={vi.fn()}
      bookmarked={false}
      manage={null}
    />,
  );
  const table = ui.container.querySelector("table")!;
  return table;
}

it("does not use the study fallback to promote a share contradicted by its own counts", () => {
  const r = answer();
  r.rows[0].values.portion = 0.95;
  const plan = planStudy(r);
  expect(plan.answer.layout).toBe("conflict");
  const { container } = render(
    <StudyHeadline result={r} plan={plan} wording="Question" />,
  );
  expect(container).toHaveTextContent(/cannot verify/);
  expect(container).not.toHaveTextContent(/95\.0%/);
});

it("carries the requested player through reductions before crediting a share", () => {
  const r = answer();
  r.rows[0].keys.player = 18;
  r.rows[0].labels.player = "Another athlete";
  for (const derive of [false, true]) {
    if (derive) {
      r.request.stages.push({ kind: "derive", name: "another", source: "end" });
      r.stages.push({ ...r.stages[1], name: "another" });
      r.view = "another";
    }
    expect(answerFor(r).layout).toBe("conflict");
  }
});
