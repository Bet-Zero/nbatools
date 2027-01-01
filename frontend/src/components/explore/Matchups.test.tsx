import { matchupAnswer } from "./answerMatchup";
import AnswerChart from "./AnswerChart";
import { copyCard } from "./snapshot";
import { answerFor } from "./answer";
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
    notes: ["Only the reported finals could be checked."],
    note_info: [{ code: "new_scope" }],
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
  for (const node of [container, copyCard(container)])
    expect(node).toHaveTextContent(
      "Only the reported finals could be checked.",
    );
  expect(screen.getByText("60.0%")).toBeVisible();
  expect(container).toHaveTextContent(
    "The winner made more threes in 6 of 10 games.",
  );
  expect(screen.getByText(/Ties count as misses/)).toHaveTextContent(
    "2 tied on 3PM",
  );
  expect(evidence(result).grid.rows[0]).toContain("60.0% · 6/10");
  const csv = report(result, "csv");
  expect(csv).toContain("60.0%");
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
  const view = render(<MatchupHeadline result={result} />);
  expect(screen.getByText("BOS win rate")).toBeVisible();
  expect(matchupAnswer(result)?.mark?.abbr).toBe("BOS");
  expect(screen.getByText("3 of 4 games")).toBeVisible();
  const conflict = {
    ...result,
    identities: {
      ...result.identities!,
      teams: [
        ...result.identities!.teams,
        { ...result.identities!.teams[0], abbr: "MIA", name: "Miami Heat" },
      ],
    },
  };
  view.rerender(<MatchupHeadline result={conflict} />);
  expect(view.container).not.toHaveTextContent(/BOS|MIA|Team 12/i);
  expect(matchupAnswer(conflict)?.mark).toBeUndefined();
  expect(screen.getByText("3 of 4 games")).toBeVisible();
});

function matrix(reverse = false) {
  const request = {
    ...base,
    group_by: "team",
    team_ids: reverse ? [2, 1] : [1, 2],
    matchup: { kind: "matrix" },
  };
  const ids = [1, 2];
  return {
    request,
    identities: {
      teams: ids.map((id) => ({
        id,
        name: id === 1 ? "Lake City" : "Grand Hills",
        abbr: id === 1 ? "LC" : "GH",
      })),
    },
    generation: "edition",
    cutoff: "2026-05-01",
    unit: "W–L",
    complete: true,
    group_count: 2,
    offset: 0,
    page_size: 25,
    has_more: false,
    notes: [],
    matched: { performances: 8 },
    qualified: { performances: 8 },
    matchup: {
      eligible: 4,
      finals: 4,
      unresolved: 0,
      cells: ids.map((team) => ({
        team,
        opponent: 3 - team,
        wins: team === 1 ? 1 : 3,
        losses: team === 1 ? 3 : 1,
        unknown: 0,
      })),
    },
    rows: ids.map((id) => ({
      team_id: id,
      label: String(id),
      group: { team: id },
      game_ids: ["a", "b", "c", "d"],
      sample: {
        performances: 4,
        wins: id === 1 ? 1 : 3,
        losses: id === 1 ? 3 : 1,
      },
      value: id === 1 ? 0.25 : 0.75,
    })),
  } as unknown as GameResult;
}
it.each([false, true])(
  "leads with the first requested club's record from both verified cells, reversed %s",
  (reverse) => {
    const r = matrix(reverse);
    const a = answerFor(r);
    expect(a.purpose).toBe("matchup");
    const { container } = render(<MatchupHeadline result={r} />);
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(
        reverse ? "Grand Hills vs Lake City" : "Lake City vs Grand Hills",
      );
      expect(el).toHaveTextContent(reverse ? "3–1" : "1–3");
      expect(el).toHaveTextContent("4 games");
    }
    const file = evidence(r, undefined, undefined, undefined, a);
    expect(file.wording).toContain(reverse ? "GH vs LC" : "LC vs GH");
    expect(file.grid.rows[0]).toContain("1–3");
    expect(file.grid.rows[0]).toContain("25.0%");
  },
);
it.each(["unknown", "different", "empty"] as const)(
  "refuses to imply a certain record from %s meetings",
  (mode) => {
    const r = matrix();
    const m = r.matchup!;
    if (mode === "unknown") {
      r.complete = false;
      m.unresolved = 1;
      m.cells![1].unknown = 1;
    } else if (mode === "different") m.cells![1].wins = 1;
    else {
      m.finals = m.eligible = 0;
      m.cells!.forEach((c) => (c.wins = c.losses = 0));
      r.rows.forEach((x) => {
        x.sample.performances = 0;
        x.game_ids = [];
        x.value = null;
      });
    }
    const { container } = render(<MatchupHeadline result={r} />);
    expect(container).not.toHaveTextContent(/1–3|3–1|0–0|W–L|0 games against/);
    expect(container).toHaveTextContent(
      mode === "empty"
        ? /No meetings/
        : /verified|uncertain|unresolved|not confirmed/i,
    );
  },
);
it.each(["eligible", "all"] as const)(
  "keeps the full basketball test, numerator and %s basis on the card and table",
  (denominator) => {
    const r = matrix();
    const all = denominator === "all",
      n = all ? 10 : 8;
    r.request = {
      ...query,
      matchup: {
        ...population,
        stat: "oreb",
        lose: "tov",
        secondary_margin: 2,
        denominator,
      },
    };
    r.matchup = {
      finals: 10,
      eligible: n,
      successes: 6,
      excluded: 10 - n,
      ties: 2,
      unresolved: 0,
    };
    const sample = {
      performances: n,
      numerator: 6,
      denominator: n,
      average: 6 / n,
    };
    r.matched = sample as typeof r.matched;
    r.group_count = 1;
    r.rows = [
      {
        label: all ? "All finals" : "Qualifying games",
        sample,
        value: 6 / n,
        game_ids: [],
      } as unknown as GameResult["rows"][number],
    ];
    const a = answerFor(r);
    expect(a.purpose).toBe("frequency");
    const { container } = render(<MatchupHeadline result={r} />);
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(
        "more offensive rebounds and at least 2 fewer turnovers",
      );
      expect(el).toHaveTextContent("6 of " + n + " games");
      expect(el).toHaveTextContent(all ? "60.0%" : "75.0%");
    }
    const file = evidence(r, undefined, undefined, undefined, a);
    expect(file.wording).toContain(
      "more offensive rebounds and at least 2 fewer turnovers",
    );
    expect(file.wording).toMatch(all ? /all games/i : /qualifying games/i);
    const { container: table } = render(<Matchups result={r} />);
    expect(table).toHaveTextContent(/Select .* for games/);
  },
);
it("names each setting of a band chart and retains whole percentages including a zero", () => {
  const r = matrix();
  r.request = {
    ...query,
    matchup: {
      ...population,
      stat: "oreb",
      denominator: "eligible",
      band: "stl",
      cuts: [1],
    },
  };
  r.matchup = {
    finals: 10,
    eligible: 8,
    successes: 6,
    excluded: 2,
    unresolved: 0,
    ties: 2,
  };
  r.matched = {
    performances: 8,
    numerator: 6,
    denominator: 8,
    average: 0.75,
  } as typeof r.matched;
  r.rows = [2, 6].map(
    (n, i) =>
      ({
        label: i ? "Δ ≥ 1" : "Δ < 1",
        sample: { performances: n, numerator: i ? 6 : 0, denominator: n },
        value: i ? 1 : 0,
        game_ids: [],
      }) as unknown as GameResult["rows"][number],
  );
  const a = answerFor(r);
  const { container } = render(<AnswerChart answer={a} />);
  expect(container).toHaveTextContent(/steal/i);
  expect(container).toHaveTextContent("Δ < 1");
  expect(container).toHaveTextContent("Δ ≥ 1");
  expect(container).toHaveTextContent("0.0%");
  expect(container).toHaveTextContent("100.0%");
});

it("uses the team group labels even when the page has no directory", () => {
  const r = matrix();
  r.request = {
    ...base,
    group_by: "team",
    matchup: { ...population, stat: "ast", denominator: "eligible" },
  };
  r.matchup = {
    eligible: 8,
    successes: 4,
    finals: 9,
    excluded: 1,
    ties: 1,
    unresolved: 0,
  };
  r.matched = { ...r.matched, average: 0.5 };
  r.identities = undefined;
  r.rows.forEach((row, i) => {
    row.label = i ? "NYK" : "BOS";
    row.team_id = i ? 1610612752 : 1610612738;
    row.group = { team: row.team_id };
  });
  const a = answerFor(r);
  const { container } = render(<AnswerChart answer={a} />);
  expect(container).toHaveTextContent("BOS");
  expect(container).toHaveTextContent("NYK");
  expect(container).not.toHaveTextContent("1610612");
  expect(
    evidence(r, undefined, undefined, undefined, a).grid.rows.map(
      (row) => row[0],
    ),
  ).toEqual(["BOS", "NYK"]);
});
