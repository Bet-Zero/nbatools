import { render, screen, fireEvent } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import { newRequest, describeRequest } from "../../lib/search";
import type { GameRequest, GameResult } from "../../api/search";
import { validRequest } from "../../lib/answerLink";
import { readDefinition, definitionText } from "../../lib/definitionText";
import { report } from "../../lib/resultExport";
import Matchups, { MatchupHeadline } from "./Matchups";
import { PairEditor } from "./PairEditor";
import { evidence } from "./evidence";

vi.mock("../../api/client", () => ({
  seasonIdentities: () => Promise.resolve({ teams: [], players: [] }),
}));
const base: GameRequest = {
  ...newRequest(),
  subject: "team",
  metric: "win_pct",
  calculation: "record",
  group_by: "all",
  rank: null,
};
const population = {
  kind: "frequency" as const,
  direction: "more" as const,
  stat: "fg3m",
  margin: 1,
  cuts: [],
  denominator: "all" as const,
};
const query = { ...base, matchup: population };
it("keeps a hit rate, not a winner-first record, in every presentation", () => {
  const sample = {
    performances: 10,
    numerator: 6,
    denominator: 10,
    average: 0.6,
  };
  const result = {
    request: query,
    matched: sample,
    qualified: sample,
    generation: "same",
    cutoff: "2026-01-02",
    unit: "Share of finals",
    group_count: 1,
    offset: 0,
    notes: [],
    complete: true,
    drill: null,
    matchup: {
      eligible: 10,
      successes: 6,
      ties: 2,
      finals: 10,
      excluded: 0,
      unresolved: 0,
    },
    rows: [{ sample, value: 0.6, label: "All finals", game_ids: [] }],
  } as unknown as GameResult;
  const { container, rerender } = render(<MatchupHeadline result={result} />);
  expect(screen.getByText("60.0%")).toBeVisible();
  expect(container).toHaveTextContent(
    "The winner made more threes in 6 of 10 games.",
  );
  expect(screen.getByText(/Ties count as misses/)).toHaveTextContent(
    "2 tied on 3PM",
  );
  expect(evidence(result).grid.rows[0]).toContain("60.00% · 6/10");
  const csv = report(result, "csv");
  expect(csv).toContain("60.00%");
  expect(csv.split("\n")[0]).not.toMatch(/"wins"|"losses"/);
  expect(report(result, "txt")).toContain("Share of finals");
  rerender(
    <MatchupHeadline
      result={{
        ...result,
        request: {
          ...query,
          matchup: { ...population, denominator: "eligible" },
        },
        matched: { ...result.matched, average: 0.75 },
        matchup: { ...result.matchup!, eligible: 8, excluded: 2 },
      }}
    />,
  );
  expect(container).toHaveTextContent(
    "The team that made more threes won 6 of 8 games.",
  );
  expect(container).toHaveTextContent("75.0%");
  expect(container).toHaveTextContent("Ties are excluded.");
});
it("keeps a single team frequency free of unrelated matrix columns", () => {
  const result = {
    request: {
      ...base,
      team_ids: [1],
      matchup: { ...population, denominator: "eligible" },
    },
    matchup: { eligible: 13, successes: 9, finals: 20, ties: 2, excluded: 7 },
    rows: [
      {
        sample: { numerator: 9, denominator: 13 },
        label: "Qualifying games",
        value: 9 / 13,
      },
    ],
    offset: 0,
    page_size: 25,
    group_count: 1,
  } as unknown as GameResult;
  render(<Matchups result={result} />);
  expect(screen.getAllByRole("columnheader").map((c) => c.textContent)).toEqual(
    ["Sample", "Wins / games", "Win %"],
  );
  expect(screen.getByRole("table")).toHaveTextContent("9 / 13");
  expect(screen.getByRole("table")).not.toHaveTextContent("Unknown");
});
it("round trips a signed secondary test and rejects incompatible definitions", () => {
  const q = { ...query, matchup: { ...population, also_more: "tov" } };
  expect(readDefinition(definitionText(q))).toEqual(q);
  expect(describeRequest(q)).toContain("more made threes and more TOV");
  for (const patch of [
    { lose: "reb" },
    { also_more: "unknown" },
    { band: "fta", cuts: [-1, 0] },
  ])
    expect(validRequest({ ...q, matchup: { ...q.matchup, ...patch } })).toBe(
      false,
    );
  expect(validRequest({ ...q, player_ids: [2] })).toBe(false);
});
it("edits independent signed margins and clears the second rule with its measure", () => {
  const run = vi.fn();
  render(<PairEditor initial={query} busy={false} run={run} />);
  const edit = (label: string, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  edit("Difference rule", "Exactly");
  edit("Exact difference", "5");
  edit("Same side also had", "-reb");
  edit("Second difference", "3");
  fireEvent.click(screen.getByText("Search matchups"));
  const request = run.mock.calls[0][0];
  expect(describeRequest(request)).toContain(
    "exactly 5 more made threes and at least 3 fewer rebounds",
  );
  expect(readDefinition(definitionText(request))).toEqual(request);
  for (const patch of [
    { exact_margin: 1 },
    { exact_secondary: "yes" },
    { secondary_margin: 0 },
    { lose: undefined },
  ]) {
    expect(
      validRequest({ ...request, matchup: { ...request.matchup, ...patch } }),
    ).toBe(false);
  }
  edit("Same side also had", "");
  fireEvent.click(screen.getByText("Search matchups"));
  const cleared = run.mock.calls[1][0];
  expect(validRequest(cleared)).toBe(true);
  expect(cleared.matchup.secondary_margin).toBeUndefined();
});
it("edits a fixed group in place and retains the time window", async () => {
  const q: GameRequest = {
    ...base,
    matchup: { kind: "matrix" },
    group_by: "team",
    team_ids: [1, 2],
    start_date: "2025-12-13",
    season: "2025-26",
  };
  const run = vi.fn();
  render(<PairEditor initial={q} busy={false} run={run} />);
  const input = screen.getByLabelText("Teams, separated by commas");
  fireEvent.change(input, { target: { value: "1, 1" } });
  fireEvent.click(screen.getByText("Search matchups"));
  expect(await screen.findByRole("alert")).toHaveTextContent("different teams");
  expect(run).not.toHaveBeenCalled();
  fireEvent.change(input, { target: { value: "1, 9" } });
  fireEvent.click(screen.getByText("Search matchups"));
  expect(run).toHaveBeenCalledWith({ ...q, team_ids: [1, 9] });
  expect(q.team_ids).toEqual([1, 2]);
});

it("requires a ranking clock and keeps it distinct from a named list", () => {
  const request: GameRequest = {
    ...base,
    season: "2025-26",
    group_by: "team",
    end_date: "2026-01-01",
    matchup: {
      kind: "matrix",
      ranking: { clock: "as_of", size: 10, order: "desc" },
    },
  };
  expect(readDefinition(definitionText(request))).toEqual(request);
  expect(describeRequest(request)).toContain("as of 2026-01-01");
  for (const change of [
    { team_ids: [1, 2] },
    { end_date: null },
    { season_type: "Playoffs" },
    { end_season: "2026-27" },
  ]) {
    expect(validRequest({ ...request, ...change })).toBe(false);
  }
  expect(
    validRequest({ ...request, matchup: { ...request.matchup, pair: [1, 1] } }),
  ).toBe(false);
  const run = vi.fn();
  render(<PairEditor initial={request} busy={false} run={run} />);
  fireEvent.change(screen.getByLabelText("Membership"), {
    target: { value: "entering" },
  });
  fireEvent.change(screen.getByLabelText("Cutoff rank"), {
    target: { value: "5" },
  });
  fireEvent.click(screen.getByText("Search matchups"));
  expect(run).toHaveBeenCalledWith({
    ...request,
    matchup: {
      kind: "matrix",
      ranking: { clock: "entering", size: 5, order: "desc" },
    },
  });
});

it("keeps a named club on the qualifying side and refuses a conflicting denominator", () => {
  const single = {
    ...base,
    team_ids: [12],
    matchup: { ...population, denominator: "eligible" as const },
  };
  expect(validRequest(single)).toBe(true);
  expect(readDefinition(definitionText(single))).toEqual(single);
  expect(validRequest({ ...single, team_ids: [12, 45] })).toBe(false);
  expect(validRequest({ ...single, matchup: population })).toBe(false);
  const result = {
    request: single,
    identities: { teams: [{ id: 12, abbr: "BOS" }] },
    matchup: { finals: 6, ties: 1, excluded: 2, eligible: 4, successes: 3 },
    matched: { average: 0.75 },
    notes: [],
    complete: true,
  } as unknown as GameResult;
  render(<MatchupHeadline result={result} />);
  expect(screen.getByText("BOS win rate")).toBeVisible();
  expect(screen.getByText("3 of 4 games")).toBeVisible();
});
