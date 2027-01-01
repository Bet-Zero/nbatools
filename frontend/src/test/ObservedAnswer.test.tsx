import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { games, answer, open } from "./singleFixture";
import { loadGames } from "../components/explore/logs";
import {
  observedSample,
  singleSample,
} from "../components/explore/singleSample";
import { evidence } from "../components/explore/evidence";

function partial(mode: "count" | "average" | "rate" = "average") {
  const r = structuredClone(answer(mode));
  r.complete = false;
  r.excluded = 2;
  r.request.steps = [{ wl: "W" }, { stat: "minutes", min_value: 30 }];
  r.note_info = [
    ...(r.note_info ?? r.notes.map(() => null)),
    ...[{ code: "excluded_conditions", count: 2 }],
  ];
  r.notes.push("Excluded 2 rows with unresolved appearances or conditions.");
  const row = r.rows[0];
  delete row.line;
  row.answer_value = mode === "count" ? 6 : mode === "average" ? 23 : 17 / 36;
  return r;
}
it.each(["count", "average", "rate"] as const)(
  "keeps partial %s evidence visible and scoped to the confirmed games",
  async (mode) => {
    const r = partial(mode);
    expect(singleSample(r)).toBe(false);
    const { ui, sent, logIds } = open(r);
    const find = () => ui.container.querySelector(".answerCard");
    await waitFor(() => expect(find()).not.toBeNull(), { timeout: 5000 });
    const card = find()!;
    expect(card.querySelector(".singleHero")).toHaveTextContent("Sam Wing");
    expect(card).toHaveTextContent(/6 confirmed wins/i);
    expect(card).toHaveTextContent(/2 (?:other )?games.*may (also )?qualify/i);
    expect(card).not.toHaveTextContent(
      /Rankings|rows|regular season by default/,
    );
    expect(card).toHaveTextContent(
      mode === "average"
        ? "averaged 23.0 points"
        : mode === "rate"
          ? "shot 47.2% from the field"
          : "played at least 30 minutes",
    );
    await waitFor(() =>
      expect(logIds()).toEqual(r.rows[0].game_ids.slice(0, 5)),
    );
    expect(sent).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Full stat line" }));
    expect(ui.container.querySelector(".periodDetails")).toHaveTextContent(
      /confirmed games/i,
    );
    expect(ui.container.querySelector(".periodDetails")).not.toHaveTextContent(
      /Streak/,
    );
    fireEvent.click(screen.getByRole("button", { name: "What counted?" }));
    expect(ui.container).toHaveTextContent(
      /unresolved appearances or conditions/,
    );
    expect(sent).toHaveLength(2);
    const summary = evidence(r);
    expect(summary.grid.columns[1].name).toBe("Confirmed GP");
    expect(summary.grid.rows[0][1]).toBe("6");
    if (mode === "count") expect(summary.wording).not.toMatch(/^Points/);
  },
);
it.each(["generation", "answer", "excluded", "note", "ids", "sample"] as const)(
  "rejects changed %s while reading partial evidence",
  async (change) => {
    const result = partial();
    const row = result.rows[0];
    const page = structuredClone(result);
    page.drill = 0;
    page.page_size = 50;
    page.rows[0].value = games;
    if (change === "excluded") page.excluded = 1;
    if (change === "note") {
      page.notes = [];
      page.note_info = [];
    }
    if (change === "answer") page.rows[0].answer_value = 99;
    if (change === "generation") page.generation = "next";
    if (change === "ids") page.rows[0].game_ids.reverse();
    if (change === "sample") page.rows[0].sample.total = 151;
    vi.stubGlobal("fetch", async () =>
      Response.json({ ok: true, result: page }),
    );
    await expect(
      loadGames(
        { row, result, drill: 0, label: "Confirmed games" },
        new AbortController().signal,
      ),
    ).rejects.toMatchObject({ code: "generation_changed" });
  },
);

function uncertainLine() {
  const r = partial();
  r.request.analysis = {
    version: "1",
    measures: ["avg_pts", "avg_ast"],
    within: [],
    minimums: [],
    having: [],
  };
  r.membership_complete = true;
  r.display_complete = false;
  const row = r.rows[0];
  row.values = { avg_pts: 23, avg_ast: 7 };
  row.evidence = {
    sample_complete: false,
    membership_complete: true,
    eligibility_complete: true,
    position_complete: null,
    ties_complete: null,
    verified_rank: null,
    verified_tied: null,
    rank_range: null,
    uncertain_measures: ["avg_pts", "avg_ast"],
    value_ranges: { avg_pts: [22.5, 24], avg_ast: [6.8, 7.3] },
  };
  return r;
}

it("shows the exact games behind an observed line without turning its range into a definite value", async () => {
  const r = uncertainLine();
  expect(singleSample(r)).toBe(false);
  const { ui, logIds } = open(r);
  await waitFor(
    () => expect(logIds()).toEqual(r.rows[0].game_ids.slice(0, 5)),
    { timeout: 4000 },
  );
  const card = ui.container.querySelector(".answerCard")!;
  expect(card).toHaveTextContent(/23.0 PPG.*7.0 APG/);
  expect(card).toHaveTextContent(/Possible ranges.*22.5–24.0.*6.8–7.3/);
  expect(card).toHaveTextContent(/6 confirmed wins/);
});
it("rejects a drill whose uncertainty changed even when the totals agree", async () => {
  const result = uncertainLine();
  const page = structuredClone(result);
  page.drill = 0;
  page.page_size = 50;
  page.rows[0].value = games;
  page.rows[0].evidence!.value_ranges.avg_pts = [19, 23];
  vi.stubGlobal("fetch", async () => Response.json({ ok: true, result: page }));
  await expect(
    loadGames(
      { row: result.rows[0], result, drill: 0, label: "Confirmed games" },
      new AbortController().signal,
    ),
  ).rejects.toMatchObject({ code: "generation_changed" });
});
it("opens a confirmed list from the embedded prefix, verifies the rest and keeps the partial disclosure", async () => {
  const r = partial();
  r.request.calculation = "games";
  r.unit = "games";
  const row = r.rows[0];
  row.answer_value = null;
  row.value = games.slice(0, 5);
  row.game_ids = row.value.map((g) => g.game_id);
  const { ui, logIds, sent } = open(r);
  await waitFor(() => expect(logIds()).toEqual(row.game_ids));
  expect(sent).toHaveLength(1);
  expect(ui.container.querySelector(".answerCard")).toHaveTextContent(
    /23.0 PPG.*6 confirmed wins.*may also qualify/,
  );
  fireEvent.click(screen.getByRole("button", { name: "Show all 6 games" }));
  await waitFor(() => expect(logIds()).toEqual(games.map((g) => g.game_id)));
  expect(sent[1]).toMatchObject({ offset: 5, drill: 0 });
});

it("does not promote an uncertain rank, missing measure, conflicting denominator or unidentified sample", () => {
  const r = partial();
  const row = r.rows[0];
  expect(observedSample(r)?.row).toBe(row);
  for (const patch of [
    { complete: true },
    { display_complete: true },
    { has_more: true },
    { offset: 1 },
    { membership_complete: false },
    { additional_possible_groups: 1 },
    { notes: [] },
    { excluded: 3 },
    { possible_entrants: ["Another player"] },
    { rows: [{ ...row, team_abbrs: ["Fake"], player_id: 91 }] },
    { rows: [{ ...row, game_ids: Array(6).fill(row.game_ids[0]) }] },
    { rows: [{ ...row, sample: { ...row.sample, games: 5 } }] },
    { request: { ...r.request, minimum: 5 } },
    { request: { ...r.request, period: "Q2" as const } },
    { request: { ...r.request, rank: "desc" as const } },
  ])
    expect(observedSample({ ...r, ...patch })).toBeUndefined();
  const line = uncertainLine();
  line.rows[0].evidence!.eligibility_complete = false;
  expect(observedSample(line)).toBeUndefined();
  line.rows[0].evidence!.eligibility_complete = true;
  line.rows[0].evidence!.value_ranges.avg_pts = [12, 13];
  expect(observedSample(line)).toBeUndefined();
  const shooting = partial("rate");
  shooting.rows[0].sample.denominator = 0;
  expect(observedSample(shooting)).toBeUndefined();
});

it("recognizes the exact bounded parent prefix and verifies every page of a longer confirmed sample", async () => {
  const r = partial();
  const row = r.rows[0];
  const records = Array.from({ length: 106 }, (_, i) => ({
    ...games[0],
    pts: 23,
    game_id: "00225" + String(180 - i).padStart(5, "0"),
    game_date: new Date(Date.UTC(2026, 2, 31 - i)).toISOString().slice(0, 10),
  }));
  Object.assign(row.sample, {
    performances: 106,
    games: 106,
    wins: 106,
    start_date: records.at(-1)!.game_date,
    end_date: records[0].game_date,
    total: 2438,
  });
  row.game_ids = records.slice(0, 100).map((g) => g.game_id);
  expect(singleSample(r)).toBe(false);
  expect(observedSample(r)?.row).toBe(row);
  expect(
    observedSample({
      ...r,
      rows: [{ ...row, game_ids: row.game_ids.slice(1) }],
    }),
  ).toBeUndefined();
  let bad = false;
  const fetcher = vi.fn(async (_: string, init: RequestInit) => {
    const { offset } = JSON.parse(String(init.body));
    const batch = records
      .slice(offset, offset + 50)
      .map((g, i) =>
        bad && offset === 100 && i === 0 ? { ...g, player_id: 109 } : g,
      );
    return Response.json({
      ok: true,
      result: {
        ...r,
        drill: 0,
        offset,
        page_size: 50,
        has_more: offset + batch.length < records.length,
        rows: [{ ...row, game_ids: batch.map((g) => g.game_id), value: batch }],
      },
    });
  });
  vi.stubGlobal("fetch", fetcher);
  const read = (saved: typeof games = [], limit = 50) =>
    loadGames(
      observedSample(r)!,
      new AbortController().signal,
      saved,
      undefined,
      undefined,
      () => limit,
    );
  const latest = await read();
  expect(latest).toHaveLength(50);
  expect(fetcher).toHaveBeenCalledTimes(1);
  const second = await read(latest, 100);
  expect(second).toHaveLength(100);
  expect(await read(second, 150)).toEqual(records);
  bad = true;
  await expect(read(second, 150)).rejects.toMatchObject({
    code: "generation_changed",
  });
});

it("explains the effect of unresolved eligibility on recent games without repeating a filter", async () => {
  const r = partial();
  r.request.steps.push({ last: 8 });
  r.note_info = [
    ...(r.note_info ?? r.notes.map(() => null)),
    ...[{ code: "window_unresolved" }],
  ];
  r.notes.push("Uncertain games may affect the ordered window.");
  const { ui } = open(r);
  await screen.findByRole(
    "button",
    { name: "What counted?" },
    { timeout: 5000 },
  );
  const card = ui.container.querySelector(".answerCard")!;
  expect(card.querySelector(".hero")).toHaveTextContent(
    /up to 8 qualifying wins/i,
  );
  expect(card.querySelector(".hero")).not.toHaveTextContent(/wins.*wins/i);
  expect(card).toHaveTextContent(/6 confirmed wins.*at least 30 minutes/);
  expect(card).toHaveTextContent(/which games count could change/i);
  expect(card).not.toHaveTextContent(/ordered window/);
  fireEvent.click(screen.getByRole("button", { name: "What counted?" }));
  expect(ui.container).toHaveTextContent(
    /Uncertain games may affect the ordered window/,
  );
});
