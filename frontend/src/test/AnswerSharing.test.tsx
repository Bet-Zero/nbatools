import { primaryMeasure } from "../lib/statLines";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import App from "../App";
import GameAnswer from "../components/results/patterns/GameAnswer";
import type { Game, GameResult } from "../api/search";
import { budgetError, shareUrl, sharedPage } from "../lib/answerLink";
import { report } from "../lib/resultExport";
import { currentSeasonYear, newRequest } from "../lib/search";

const sample = {
  players: 1,
  performances: 38,
  total: 1344,
  average: 1344 / 38,
  start_date: "2025-10-27",
  end_date: "2026-04-10",
};
const result: GameResult = {
  request: {
    ...newRequest(),
    season: "2025-26",
    player_ids: [123],
    rank: null,
    steps: [{ wl: "W" }],
  },
  generation: "approved-local",
  cutoff: "2026-04-12",
  offset: 0,
  drill: 0,
  page_size: 1,
  has_more: true,
  unit: "PPG",
  matched: sample,
  qualified: sample,
  notes: [],
  group_count: 1,
  rows: [
    {
      player_name: "Test Player",
      venue: null,
      rank: null,
      tied: 1,
      game_ids: ["0022500033"],
      player_id: 123,
      sample,
      value: [
        {
          game_id: "0022500033",
          game_date: "2026-04-10",
          team_id: 1,
          team_abbr: "BOS",
          opponent_team_id: 2,
          opponent_team_abbr: "CLE",
          pts: 22,
          ast: 7,
          reb: 8,
          wl: "W",
          venue: "away",
        },
      ],
    },
  ],
};

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  window.history.replaceState(null, "", "/");
});

it("uses the same Detroit August season boundary as the engine", () => {
  expect(currentSeasonYear(new Date("2026-08-01T03:59:59Z"))).toBe(2025);
  expect(currentSeasonYear(new Date("2026-08-01T04:00:00Z"))).toBe(2026);
  expect(currentSeasonYear(new Date("2026-09-02T04:00:00Z"))).toBe(2026);
});

it("reopens a shared drill from its resolved settings and generation, omitting private state", async () => {
  window.history.replaceState(null, "", "/?q=secret&debug=1");
  const url = new URL(shareUrl(result));
  expect(url.search).toBe("");
  expect(decodeURIComponent(url.href)).not.toMatch(
    /secret|debug|Test Player|0022500033|1344/,
  );
  const page = sharedPage(url.hash);
  expect(page).toEqual({
    request: result.request,
    generation: result.generation,
    offset: 0,
    drill: 0,
    page_size: 1,
  });
  window.history.replaceState(null, "", url);
  const submit = vi.fn();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url, init) => {
      if (url === "/health") return Response.json({ status: "ok" });
      if (url === "/freshness")
        return Response.json({ status: "unknown", seasons: [] });
      submit(url, JSON.parse(init.body));
      return Response.json({ ok: true, result });
    }),
  );
  render(<App />);
  expect(await screen.findByText("35.4 PPG")).toBeVisible();
  expect(submit).toHaveBeenCalledExactlyOnceWith("/structured-query", page);
  expect(window.location.hash).toBe(url.hash);
});

it("rejects malformed, private and unbounded links before submitting a search", async () => {
  const page = sharedPage(new URL(shareUrl(result)).hash)!;
  for (const corrupt of [
    { ...page, request: { ...page.request, player_ids: [0] } },
    {
      ...page,
      request: {
        ...page.request,
        steps: [{ stat: "ast", min_value: 5, max_value: 3 }],
      },
    },
    {
      ...page,
      request: { ...page.request, steps: Array(40).fill({ last: 1 }) },
    },
    { ...page, page_size: 100000 },
    { ...page, generation: "../../elsewhere" },
    { ...page, query: "secret" },
    { ...page, admin: true },
    { ...page, offset: -1 },
  ]) {
    expect(
      sharedPage("#answer=" + encodeURIComponent(JSON.stringify(corrupt))),
    ).toBeNull();
  }
  window.history.replaceState(null, "", "/#answer=%x");
  const requests = vi.fn(async () => Response.json({ status: "unknown" }));
  vi.stubGlobal("fetch", requests);
  render(<App />);
  expect(await screen.findByText("This link can’t be opened")).toBeVisible();
  expect(requests.mock.calls).toEqual([["/health", undefined]]);
});

it("labels limited exports and preserves game IDs, full samples and CSV text safety", () => {
  const fixture = {
    ...result,
    rows: [{ ...result.rows[0], player_name: '=TEST("x")' }],
  };
  const json = JSON.parse(report(fixture, "json"));
  expect(json.export_scope).toBe("Only games 1–1 of 38");
  expect(json.result.rows[0].sample).toEqual(sample);
  for (const format of ["txt", "csv"] as const) {
    const data = report(fixture, format);
    expect(data).toContain("0022500033");
    expect(data).toContain("Only games 1–1 of 38");
    expect(data).toContain("1344");
    expect(data).toContain("approved-local");
  }
  expect(report(fixture, "csv")).toContain('"\'=TEST(""x"")"');
});

it("keeps a context record separate from an empty sample of missed games", () => {
  const empty = {
    ...sample,
    players: 0,
    performances: 0,
    average: null,
    total: null,
  };
  const context = {
    ...result,
    notes: ["18–6 for context only."],
    context_only: true,
    drill: null,
    rows: [],
    group_count: 0,
    matched: empty,
    qualified: empty,
  };
  render(<GameAnswer result={context} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getByText("No verified roster dates")).toBeVisible();
  expect(screen.queryByText(/0 matching/)).toBeNull();
  for (const format of ["txt", "csv", "json"] as const) {
    const text = report(context, format);
    expect(text).toContain("Context only · no verified roster dates");
    expect(text).toContain("18–6 for context only.");
  }
});

it("shows named participation on each side and keeps reported clocks in every export", () => {
  const original = result.rows[0];
  if (!Array.isArray(original.value)) throw new Error("Expected a log");
  const game: Game = {
    ...original.value[0],
    stats: { usg_pct: 27.1234, opp_tov: 16, team_minutes: 240 },
    participants: [
      {
        player_id: 8,
        player_name: "A. Smith",
        side: "team",
        participation: "did_not_play",
        stats: {},
        appearance_team_abbr: "CLE",
      },
      {
        player_id: 8,
        player_name: "A. Smith",
        side: "opponent",
        participation: "played",
        stats: { pts: 0, minutes: 0, appearance_seconds: 1 },
        appearance_team_abbr: "CLE",
      },
      {
        player_id: 9,
        player_name: null,
        side: "team",
        participation: "unknown",
        stats: {},
      },
    ],
  };
  const fixture: GameResult = {
    ...result,
    request: {
      ...result.request,
      calculation: "rate",
      metric: "usg_pct",
      steps: [
        { player_id: 8, state: "without" },
        { player_id: 8, side: "opponent" },
        { stat: "tov", min_value: 15, owner: "opponent" },
      ],
    },
    rows: [{ ...original, value: [game] }],
  };
  render(<GameAnswer result={fixture} onOpen={vi.fn()} onPage={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: /Game details for BOS/ }));
  const details = screen.getByRole("region", { name: "Game details" });
  expect(details).toHaveTextContent("Estimated usage %27.1%");
  expect(details).toHaveTextContent("Opponent turnovers16");
  expect(details).toHaveTextContent("Did not play for BOS · Played for CLE");
  expect(details).toHaveTextContent("Opponent · Played for CLE");
  expect(details).toHaveTextContent("1s reported");
  expect(details).toHaveTextContent(
    "Player name unavailableParticipation unknown for BOS",
  );
  expect(details).not.toHaveTextContent("#9");
  expect(report(fixture, "csv")).toContain("team_9_participation");
  expect(details).not.toHaveTextContent("Minutes0");
  for (const format of ["txt", "csv", "json"] as const) {
    const data = report(fixture, format);
    expect(data).toContain("A. Smith");
    expect(data).toContain("did_not_play");
    expect(data).toContain("27.1234");
    expect(data).toContain("CLE");
    expect(data).not.toContain("[object Object]");
  }
  const csv = report(fixture, "csv");
  expect(csv).toContain("team_8_participation");
  expect(csv).toContain("opponent_8_appearance_seconds");
  expect(csv).not.toContain("team_8_pts");
});

it("retains valid context and sequences and rejects unsupported combinations in links", () => {
  const request = {
    ...result.request,
    sequence: "rolling" as const,
    overlap: false,
    width: 4,
    rank: "desc" as const,
    steps: [
      { field: "role" as const, value: "bench" },
      { stat: "pts" as const, min_value: 20 },
    ],
  };
  const page = sharedPage(new URL(shareUrl({ ...result, request })).hash)!;
  expect(page.request).toEqual(request);
  for (const change of [
    { steps: [{ field: "role", value: "reserve" }] },
    { split_by_player: 1 },
    { group_by: "team" },
    { rank: null },
    { width: 0 },
    { width: 101 },
    { sequence: "longest" },
  ]) {
    const hash =
      "#answer=" +
      encodeURIComponent(
        JSON.stringify({ ...page, request: { ...request, ...change } }),
      );
    expect(sharedPage(hash)).toBeNull();
  }
});

it("shows a bounded first log inline and describes that same slice in every export", () => {
  const fixture: GameResult = {
    ...result,
    request: { ...result.request, calculation: "games", period: "OT" },
    unit: "periods",
    drill: null,
    has_more: false,
    rows: [
      {
        ...result.rows[0],
        team_abbrs: ["BOS", "NYK"],
        sample: { ...sample, totals: { pts: 1344, reb: 351, ast: 120 } },
      },
    ],
  };
  const open = vi.fn();
  render(<GameAnswer result={fixture} onOpen={open} onPage={vi.fn()} />);
  expect(screen.getByLabelText("Query result")).toHaveTextContent(
    "38 overtime games",
  );
  expect(screen.getByLabelText("Query result")).toHaveTextContent("BOS · NYK");
  expect(screen.getByLabelText("Query result")).toHaveTextContent(
    "1,344 PTS · 351 REB · 120 AST",
  );
  const table = screen.getByRole("table", { name: "Supporting games" });
  const entry = within(table).getByRole("button", {
    name: /Game details.*0022500033/,
  });
  expect(entry).toHaveTextContent("Apr 10 2026");
  expect(entry.querySelector("time")).toHaveAttribute("datetime", "2026-04-10");
  for (const kind of ["csv", "txt", "json"] as const) {
    const exported = report(fixture, kind);
    expect(exported).toContain("Only games 1–1 of 38");
    expect(exported).toContain("0022500033");
    expect(exported).toContain("351");
  }
  fireEvent.click(
    screen.getByRole("button", { name: "View games for Test Player" }),
  );
  expect(open).toHaveBeenCalledWith({
    request: fixture.request,
    generation: fixture.generation,
    drill: 0,
  });
});

it("reopens and exports lineup minutes without inventing a game log", () => {
  const one = {
    performances: 1,
    teams: 1,
    players: 5,
    games: 0,
    total: null,
    average: 0.616,
    start_date: null,
    end_date: null,
    totals: { minutes: 709.7 },
  };
  const lineup: GameResult = {
    ...result,
    request: {
      ...result.request,
      group_by: "lineup",
      basis: "lineup",
      subject: "team",
      metric: "ts_pct",
      calculation: "rate",
      player_ids: [1, 2],
      steps: [{ stat: "minutes", min_value: 200 }],
    },
    matched: one,
    qualified: one,
    drill: null,
    has_more: false,
    unit: "TS%",
    rows: [
      {
        ...result.rows[0],
        sample: one,
        player_name: null,
        player_id: null,
        label: "MIN · A - B - C - D - E",
        group: { lineup: "-1-2-3-4-5-" },
        game_ids: [],
        value: 0.616,
      },
    ],
  };
  render(<GameAnswer result={lineup} onOpen={vi.fn()} onPage={vi.fn()} />);
  const card = screen.getByLabelText("Query result");
  expect(card).toHaveTextContent("MIN · A - B - C - D - E");
  expect(card).toHaveTextContent("61.6% TS");
  expect(card).toHaveTextContent("709.7 lineup minutes");
  expect(card).not.toHaveTextContent("0 games");
  expect(screen.queryByRole("button", { name: /View games/ })).toBeNull();
  expect(report(lineup, "csv")).toContain("709.7");
  expect(report(lineup, "csv")).not.toContain("team_games");
  expect(JSON.parse(report(lineup, "json")).export_scope).toBe("1 lineup");
  const page = sharedPage(new URL(shareUrl(lineup)).hash)!;
  expect(page.request).toEqual(lineup.request);
  const forged =
    "#answer=" + encodeURIComponent(JSON.stringify({ ...page, drill: 0 }));
  expect(sharedPage(forged)).toBeNull();
  expect(
    shareUrl({
      ...lineup,
      request: { ...lineup.request, game_ids: ["0022500003"] },
    }),
  ).toBe("");
});

it("bounds the full wire envelope before posting or sharing, including default page fields", () => {
  const ids = Array.from({ length: 64 }, (_, i) => i + 1);
  const maxIds = { ...newRequest(), player_ids: ids, team_ids: ids };
  expect(budgetError({ request: maxIds })).toBeNull();
  expect(shareUrl({ ...result, request: maxIds })).not.toBe("");
  const overflow = { ...maxIds, steps: [{ last: 5 }] };
  expect(shareUrl({ ...result, request: overflow })).toBe("");
  expect(shareUrl({ ...result, generation: "../untrusted" })).toBe("");
  const threshold = {
    stat: "pts",
    min_value: 1,
    max_value: 4,
    strict_min: true,
    strict_max: true,
    owner: "subject",
  };
  const maxMembers = {
    request: { ...newRequest(), steps: Array(30).fill(threshold) },
    generation: "sample",
    offset: 0,
    drill: 0,
  };
  expect(budgetError(maxMembers)).toBeNull();
  expect(budgetError({ ...maxMembers, page_size: 20 })).toContain("too many");
  const question = "é".repeat(2042);
  expect(budgetError({ query: question })).toBeNull();
  expect(budgetError({ query: question + "?" })).toContain("4 KiB");
});

it("leads with the answer for complete data and the warning for partial samples", () => {
  const ranked: GameResult = {
    ...result,
    request: { ...result.request, rank: "desc" },
    drill: null,
    complete: true,
    notes: ["The box score identifies the starters."],
    rows: [{ ...result.rows[0], rank: 1, value: 1344 / 38 }],
  };
  const { rerender } = render(
    <GameAnswer result={ranked} onOpen={vi.fn()} onPage={vi.fn()} />,
  );
  const card = screen.getByLabelText("Query result");
  const note = screen.getByRole("note");
  expect(note).toHaveTextContent(ranked.notes[0]);
  expect(
    note.compareDocumentPosition(screen.getByText("35.4 PPG")) &
      Node.DOCUMENT_POSITION_PRECEDING,
  ).toBeTruthy();
  expect(
    note.compareDocumentPosition(screen.getByRole("table")) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  const partial = { ...ranked, complete: false, excluded: 42 };
  rerender(<GameAnswer result={partial} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(card.textContent).toMatch(/^Partial coverage/);
  expect(card).toHaveTextContent("42 rows excluded");
  expect(card).not.toHaveTextContent("Rank 1");
  for (const kind of ["txt", "csv"] as const) {
    const data = report(partial, kind);
    expect(data).toContain("Partial");
    expect(data).toContain("42");
    // The requested ordering is part of the definition. An unconfirmed
    // position or tie must still be absent from every exported result.
    const definition = JSON.stringify(partial.request);
    const serialized =
      kind === "csv" ? definition.replaceAll('"', '""') : definition;
    expect(data).toContain(serialized);
    expect(data.replaceAll(serialized, "")).not.toMatch(/\brank\b|\btied\b/i);
  }
  expect(JSON.parse(report(partial, "json")).result).toEqual(partial);
});

it("shows reported seconds in short appearances without inventing clocks from zeros", () => {
  const original = result.rows[0];
  if (!Array.isArray(original.value)) throw new Error("Expected a log");
  const first = original.value[0];
  const clocks: Game["stats"][] = [
    { minutes: 0, appearance_seconds: 1 },
    { minutes: 0, appearance_seconds: 9 },
    { minutes: 34.25 },
    { minutes: 0 },
  ];
  const games = clocks.map((stats, index) => ({
    ...first,
    game_id: "002250000" + (index + 1),
    stats,
  }));
  const compact: GameResult = {
    ...result,
    request: { ...result.request, calculation: "games", metric: "minutes" },
    unit: "games",
    rows: [{ ...original, value: games }],
  };
  render(<GameAnswer result={compact} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getByRole("columnheader", { name: "Time" })).toBeVisible();
  for (const name of ["1s", "9s", "34.25m", "0m"]) {
    expect(screen.getByRole("cell", { name })).toBeVisible();
  }
  expect(screen.queryByText("0s")).not.toBeInTheDocument();
  fireEvent.click(
    screen.getByRole("button", { name: /Game details.*0022500001/ }),
  );
  expect(
    screen.getByRole("region", { name: "Game details" }),
  ).toHaveTextContent("1s reported");
});

it("keeps verified subsecond minutes distinct from a true zero in the answer and export", () => {
  const minute = 1 / 600;
  const subsecond: GameResult = {
    ...result,
    request: { ...result.request, metric: "minutes", calculation: "average" },
    drill: null,
    unit: "MPG",
    rows: [
      {
        ...result.rows[0],
        sample: { ...sample, total: minute, average: minute, performances: 1 },
        value: minute,
      },
    ],
  };
  const { rerender } = render(
    <GameAnswer result={subsecond} onOpen={vi.fn()} onPage={vi.fn()} />,
  );
  expect(screen.getByLabelText("Query result")).toHaveTextContent(
    "0.001667 MPG",
  );
  expect(screen.getByLabelText("Query result")).toHaveTextContent(
    "1 game · 0.001667 minutes",
  );
  expect(report(subsecond, "csv")).toContain("0.001667");
  expect(JSON.parse(report(subsecond, "json")).result.rows[0].value).toEqual(
    minute,
  );
  const zero = {
    ...subsecond,
    rows: [
      {
        ...subsecond.rows[0],
        value: 0,
        sample: { ...sample, total: 0, average: 0 },
      },
    ],
  };
  rerender(<GameAnswer result={zero} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getByLabelText("Query result")).toHaveTextContent("0.0 MPG");
});

it("confines player contexts to the named side throughout links, evidence and exports", () => {
  const row = result.rows[0];
  if (!Array.isArray(row.value)) throw new Error("Expected a log");
  const fixture: GameResult = {
    ...result,
    request: {
      ...result.request,
      subject: "team",
      player_ids: null,
      group_by: "all",
      calculation: "games",
      steps: [
        {
          player_id: 1642844,
          side: "opponent",
          conditions: [
            { field: "role", value: "bench" },
            { field: "position", value: "G" },
            { field: "rookie", value: "yes" },
            { stat: "pts", min_value: 14 },
          ],
        },
      ],
    },
    identities: { players: [{ id: 1642844, name: "Dylan Harper" }], teams: [] },
    rows: [
      {
        ...row,
        value: [
          {
            ...row.value[0],
            participants: [
              {
                player_id: 1642844,
                player_name: "Dylan Harper",
                side: "opponent",
                participation: "played",
                stats: { role: "bench", position: "G", rookie: "yes", pts: 16 },
              },
            ],
          },
        ],
      },
    ],
  };
  const url = new URL(shareUrl(fixture));
  const page = sharedPage(url.hash)!;
  expect(page.request).toEqual(fixture.request);
  const link = (conditions: unknown[], state = "with") =>
    "#answer=" +
    encodeURIComponent(
      JSON.stringify({
        ...page,
        request: {
          ...page.request,
          steps: [{ player_id: 1642844, state, conditions }],
        },
      }),
    );
  const valid = { field: "role", value: "bench" };
  expect(sharedPage(link([valid]))).not.toBeNull();
  for (const invalid of [
    link([valid], "without"),
    link([valid], "missed"),
    link(Array(9).fill(valid)),
    link([{ field: "conference", value: "East" }]),
    link([{ ...valid, side: "opponent" }]),
    link([{ ...valid, value: "rookie" }]),
    link([{ stat: "pts", min_value: 14, owner: "team" }]),
    link([{ wl: "W" }]),
    link([{ op: "or", conditions: [valid] }]),
  ])
    expect(sharedPage(invalid)).toBeNull();
  render(<GameAnswer result={fixture} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getByLabelText("Query result")).toHaveTextContent(
    "Opponent with Dylan Harper Role bench AND Position G AND Rookie yes AND Points ≥ 14",
  );
  fireEvent.click(screen.getByRole("button", { name: /Game details for BOS/ }));
  const detail = screen.getByRole("region", { name: "Game details" });
  expect(detail).toHaveTextContent("Dylan Harper");
  expect(detail).toHaveTextContent("Rolebench");
  expect(detail).toHaveTextContent("PositionG");
  expect(detail).toHaveTextContent("Rookieyes");
  const csv = report(fixture, "csv");
  for (const key of ["role", "position", "rookie", "pts"])
    expect(csv).toContain("opponent_1642844_" + key);
  expect(report(fixture, "txt")).toContain("opponent 1642844 role bench");
});

it("keeps a disputed period denominator visible through the original answer and exports", () => {
  const row = {
    ...result.rows[0],
    sample: {
      ...sample,
      total: null,
      average: null,
      numerator: 113,
      denominator: null,
    },
    value: null,
    answer_value: null,
    evidence: {
      sample_complete: true,
      membership_complete: true,
      eligibility_complete: true,
      position_complete: null,
      ties_complete: null,
      verified_rank: null,
      verified_tied: null,
      rank_range: null,
      uncertain_measures: ["fg_pct"],
      missing: ["fg_pct"],
      value_ranges: { fg_pct: [113 / 253, 113 / 252] as [number, number] },
      rate_ranges: { fg_pct: [null, [252, 253]] as [null, [number, number]] },
    },
  };
  const fixture: GameResult = {
    ...result,
    request: {
      ...result.request,
      period: "Q2",
      metric: "fg_pct",
      calculation: "rate",
      steps: [],
    },
    period_measure: "fg_pct",
    definition_version: "2.1",
    complete: false,
    membership_complete: true,
    unit: "FG%",
    drill: null,
    has_more: false,
    rows: [row],
    matched: row.sample,
    qualified: row.sample,
  };
  render(<GameAnswer result={fixture} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getAllByText(/No exact value/).length).toBeGreaterThan(0);
  expect(screen.getAllByText(/113 FGM \/ 252–253 FGA/).length).toBeGreaterThan(
    0,
  );
  expect(screen.getAllByText(/Within 44.66%–44.84%/).length).toBeGreaterThan(0);
  const csv = report(fixture, "csv");
  expect(csv).toContain("fg_pct_denominator_min");
  expect(csv).toContain("fg_pct_denominator_max");
  expect(csv).toContain("No exact value");
  expect(report(fixture, "txt")).toContain("253");
  expect(JSON.parse(report(fixture, "json")).result.rows[0]).toEqual(row);
});

it("keeps a supporting total range beside a period average and exports both bounds", () => {
  const empty = { ...sample, total: null, average: null };
  const fixture: GameResult = {
    ...result,
    request: {
      ...result.request,
      period: "Q2",
      metric: "fga",
      calculation: "average",
      steps: [],
    },
    period_measure: "avg_fga",
    unit: "FGA / Q2",
    drill: null,
    complete: false,
    membership_complete: true,
    has_more: false,
    rows: [
      {
        ...result.rows[0],
        value: null,
        answer_value: null,
        sample: empty,
        evidence: {
          sample_complete: true,
          membership_complete: true,
          eligibility_complete: true,
          position_complete: null,
          ties_complete: null,
          verified_rank: null,
          verified_tied: null,
          rank_range: null,
          missing: ["avg_fga", "total_fga"],
          uncertain_measures: ["avg_fga", "total_fga"],
          value_ranges: {
            avg_fga: [113 / 38, 114 / 38],
            total_fga: [113, 114],
          },
        },
      },
    ],
    matched: empty,
    qualified: empty,
  };
  render(<GameAnswer result={fixture} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getAllByText(/Within 113–114/).length).toBeGreaterThan(0);
  expect(screen.getAllByText(/Within 2.97–3.00/).length).toBeGreaterThan(0);
  const csv = report(fixture, "csv");
  for (const k of ["avg_fga", "total_fga"]) {
    expect(csv).toContain(k + "_min");
    expect(csv).toContain(k + "_max");
  }
});

it("names an unconfirmed qualifier without showing a row and retains the notice in text", () => {
  const fixture: GameResult = {
    ...result,
    request: {
      ...result.request,
      period: "Q2",
      metric: "fg_pct",
      calculation: "rate",
      min_attempts: 253,
      steps: [],
    },
    period_measure: "fg_pct",
    group_count: 0,
    complete: false,
    membership_complete: false,
    additional_possible_groups: 1,
    possible_entrants: ["Test Player"],
    note_info: [{ code: "possible_additions" }],
    notes: ["Possible additions include Test Player."],
    drill: null,
    has_more: false,
    rows: [],
    qualified: { ...sample, performances: 0, players: 0 },
  };
  render(<GameAnswer result={fixture} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getByRole("note")).toHaveTextContent(
    "The qualifying groups may change.",
  );
  expect(screen.getByRole("note")).toHaveTextContent(
    "Possible additions include Test Player.",
  );
  expect(screen.queryByRole("table")).toBeNull();
  expect(report(fixture, "txt")).toContain(
    "Possible additions include Test Player.",
  );
  expect(report(fixture, "csv")).toContain("additional_possible_groups");
});

it("exports a guaranteed position without inventing a tie size for a bounded score", () => {
  const fixture: GameResult = {
    ...result,
    request: { ...result.request, period: "Q1", rank: "desc", steps: [] },
    period_measure: "avg_pts",
    complete: false,
    membership_complete: true,
    rank_complete: false,
    drill: null,
    has_more: false,
    rows: [
      {
        ...result.rows[0],
        value: 3,
        rank: 1,
        tied: null,
        evidence: {
          sample_complete: true,
          membership_complete: true,
          eligibility_complete: true,
          position_complete: true,
          ties_complete: false,
          verified_rank: 1,
          verified_tied: null,
          rank_range: null,
          uncertain_measures: [],
          value_ranges: {},
        },
      },
    ],
  };
  const text = report(fixture, "txt");
  expect(text).toContain("verified position 1");
  expect(text).toContain("position status Confirmed");
  expect(text).not.toContain("verified tie size");
  expect(text).toContain("tie status Uncertain");
  fixture.rows[0].rank = null;
  Object.assign(fixture.rows[0].evidence!, {
    position_complete: false,
    verified_rank: null,
    rank_range: [1, 2],
  });
  render(<GameAnswer result={fixture} onOpen={vi.fn()} onPage={vi.fn()} />);
  expect(screen.getByText("Possible rank 1–2")).toBeVisible();
});

it("separates verified-only figures from unknown exact columns, even with a settled rank", () => {
  const rate = 61 / 103;
  const row: GameResult["rows"][number] = {
    ...result.rows[0],
    sample: { ...sample, average: rate, numerator: 61, denominator: 103 },
    rank: 9,
    value: rate,
    values: { fg_pct: rate, avg_pts: 4, total_pts: 152 },
    rate_inputs: { fg_pct: [61, 103] },
    evidence: {
      eligibility_complete: true,
      membership_complete: true,
      position_complete: true,
      ties_complete: true,
      sample_complete: false,
      verified_rank: 9,
      verified_tied: 1,
      rank_range: null,
      uncertain_measures: ["fg_pct", "avg_pts"],
      value_ranges: { fg_pct: [61 / 104, rate], avg_pts: [152 / 39, 4] },
      rate_ranges: { fg_pct: [null, [103, 104]] },
    },
  };
  const fixture: GameResult = {
    ...result,
    drill: null,
    complete: false,
    rank_complete: true,
    has_more: false,
    unit: "FG%",
    request: {
      ...result.request,
      rank: "desc",
      calculation: "rate",
      metric: "fg_pct",
      analysis: {
        version: "1",
        measures: ["fg_pct", "avg_pts", "total_pts"],
        rank_by: "fg_pct",
        minimums: [],
        having: [],
        within: [],
      },
    },
    rows: [row],
  };
  const saved = JSON.parse(report(fixture, "json")).result.rows[0];
  expect(saved).toMatchObject({
    rank: 9,
    value: null,
    sample: { average: null, numerator: 61, denominator: null },
    sample_basis: "Verified records only",
    values: { fg_pct: null, avg_pts: null, total_pts: 152 },
    rate_inputs: { fg_pct: [61, null] },
    verified_only: { fg_pct: rate, avg_pts: 4, fg_pct_denominator: 103 },
    evidence: row.evidence,
  });
  const [headers, record] = report(fixture, "csv").split("\r\n");
  expect(headers).toContain('"fg_pct_denominator_max"');
  expect(headers).toContain('"verified_avg_pts"');
  expect(record).toMatch(/^,,152,/);
  expect(report(fixture, "txt")).toContain("No exact value");
  expect(row.values).toEqual({ fg_pct: rate, avg_pts: 4, total_pts: 152 });
  expect(row.sample.denominator).toBe(103);
});

it("does not replace uncertain requested counts with the size of the verified subset", () => {
  const known = { games: 38, wins: 30, losses: 8 };
  const fixture: GameResult = {
    ...result,
    request: {
      ...result.request,
      calculation: "count",
      steps: [],
      analysis: {
        version: "1",
        measures: ["games", "wins", "losses"],
        minimums: [],
        having: [],
        within: [],
      },
    },
    complete: false,
    has_more: false,
    unit: "games",
    drill: null,
    rows: [
      {
        ...result.rows[0],
        value: known.games,
        values: known,
        sample: { ...sample, ...known },
        evidence: {
          sample_complete: false,
          membership_complete: true,
          eligibility_complete: true,
          position_complete: null,
          ties_complete: null,
          verified_rank: null,
          verified_tied: null,
          rank_range: null,
          uncertain_measures: ["games", "wins"],
          value_ranges: { games: [38, 40], wins: [30, 32] },
        },
      },
    ],
  };
  const [headers, row] = report(fixture, "csv").split("\r\n");
  expect(headers).toMatch(/^"games","wins","losses"/);
  expect(row).toMatch(/^,,8,/);
  expect(headers).toContain('"verified_games"');
  expect(headers).toContain('"verified_wins"');
  const text = report(fixture, "txt");
  expect(text).toContain("verified games 38");
  expect(text).toContain("verified wins 30");
  expect(text).not.toMatch(/(?:^|· )(?:games 38|wins 30)(?: ·|$)/m);
  expect(JSON.parse(report(fixture, "json")).result.rows[0]).toMatchObject({
    verified_only: { games: 38, wins: 30 },
    values: { games: null, wins: null, losses: 8 },
    sample: known,
  });
  expect(fixture.rows[0].values).toEqual({ games: 38, wins: 30, losses: 8 });
});

it("keeps an exact win fraction when only the number of wins can change", () => {
  const fixture: GameResult = {
    ...result,
    has_more: false,
    drill: null,
    complete: false,
    unit: "record",
    request: {
      ...result.request,
      metric: "pts",
      calculation: "record",
      steps: [],
    },
    rows: [
      {
        ...result.rows[0],
        game_ids: ["0022500033", "0022500044"],
        value: 1,
        answer_value: 1,
        sample: {
          ...sample,
          performances: 2,
          games: 2,
          team_games: 2,
          wins: 2,
          losses: 0,
          total: 42,
          average: 21,
        },
        evidence: {
          sample_complete: false,
          membership_complete: true,
          eligibility_complete: true,
          position_complete: null,
          ties_complete: null,
          verified_rank: null,
          verified_tied: null,
          rank_range: null,
          uncertain_measures: ["wins"],
          value_ranges: { wins: [2, 3] },
        },
      },
    ],
  };
  const json = JSON.parse(report(fixture, "json")).result.rows[0];
  expect(json).toMatchObject({
    value: 1,
    answer_value: 1,
    verified_only: { wins: 2 },
    sample_basis: "Verified records only",
    sample: { wins: 2, losses: 0 },
  });
  const [header, record] = report(fixture, "csv")
    .split("\r\n")
    .map((row) => row.split(",").map((s) => s.replace(/^"|"$/g, "")));
  const csv = Object.fromEntries(header.map((k, i) => [k, record[i]]));
  expect(csv).toMatchObject({
    wins: "",
    losses: "0",
    verified_wins: "2",
    wins_min: "2",
    wins_max: "3",
    value: "1",
  });
  expect(csv.displayed_value).toMatch(/100(?:\.0+)?%.*2–0.*verified/i);
  expect(report(fixture, "txt")).toMatch(/100(?:\.0+)?%.*2–0.*verified/i);
  expect(fixture.rows[0].value).toBe(1);
});

it.each([
  ["average", "fg_pct", "fg_pct"],
  ["average", "ast", "avg_ast"],
  ["total", "plus_minus", "total_plus_minus"],
  ["count", "ast", "games"],
  ["team_games", "reb", "games"],
  ["distinct_games", "pts", "games"],
  ["wins", "reb", "wins"],
  ["losses", "ast", "losses"],
  ["record", "pts", "win_pct"],
] as const)(
  "matches legacy %s of %s to its own bounds",
  (calculation, metric, key) => {
    const r = {
      ...result,
      request: { ...result.request, calculation, metric },
    };
    expect(primaryMeasure(r)).toBe(key);
    expect(primaryMeasure({ ...r, period_measure: "period_pts" })).toBe(
      "period_pts",
    );
  },
);
