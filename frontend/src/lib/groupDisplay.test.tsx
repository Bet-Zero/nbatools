import AnswerChart from "../components/explore/AnswerChart";
import { answerFor } from "../components/explore/answer";
import { report } from "./resultExport";
import { render, fireEvent, screen } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import type { Game, GameResult } from "../api/search";
import { evidence as exportEvidence } from "../components/explore/evidence";
import { copyCard } from "../components/explore/snapshot";
import Research from "../components/explore/Research";
import { GameHeadline } from "../components/results/patterns/GameAnswer";
import { newRequest, shownLog } from "./search";
import { orderedGroups, groupNames, groupPage } from "./groupDisplay";

const sample = {
  players: 1,
  performances: 3,
  total: 50,
  average: 50 / 3,
  start_date: "2025-11-01",
  end_date: "2025-12-30",
};

it("orders the complete log by the final, not a quarter margin, and keeps matching game IDs", () => {
  const games = [-10, 8, 2].map(
    (final, i): Game => ({
      team_id: 1,
      opponent_team_id: 2,
      venue: "home",
      wl: final > 0 ? "W" : "L",
      reb: 2,
      ast: 3,
      game_id: "002250000" + i,
      game_date: "2025-11-0" + (i + 1),
      team_abbr: "PHI",
      opponent_team_abbr: "ATL",
      pts: 12,
      stats: {
        period: "Q4",
        margin: -final,
        final_team_pts: 100 + final,
        final_opp_pts: 100,
      },
    }),
  );
  const data: GameResult = {
    ...fixture,
    drill: 2,
    rows: [
      {
        ...fixture.rows[0],
        sample,
        game_ids: games.map((g) => g.game_id),
        value: games,
      },
    ],
  };
  const sorted = orderedGroups(data, {
    column: "wl",
    label: "Final",
    ascending: false,
  }) as GameResult;
  expect(groupNames(sorted)[0]).toContain("2025-11-02 PHI ATL");
  const last = groupPage(sorted, 2, 2) as GameResult;
  expect(last.rows[0].game_ids).toEqual(["0022500000"]);
  expect(shownLog(last)?.games).toEqual([games[0]]);
  expect(last.has_more).toBe(false);
  expect(data.rows[0].game_ids).toEqual(games.map((g) => g.game_id));
});
const fixture: GameResult = {
  request: { ...newRequest(), rank: "desc", season: "2025-26", steps: [] },
  rows: ["First", "Émile", "Third", "Fourth"].map((player_name, i) => ({
    player_id: i + 10,
    player_name,
    rank: i + 1,
    tied: 1,
    game_ids: [],
    venue: null,
    sample: { ...sample, performances: [3, 6, 6, 8][i] },
    value: 21 - i / 2,
    ...(i === 3
      ? {
          evidence: {
            sample_complete: false,
            uncertain_measures: ["avg_pts"],
            eligibility_complete: true,
            membership_complete: true,
            position_complete: false,
            ties_complete: false,
            verified_rank: 4,
            verified_tied: 1,
            rank_range: [2, 4] as [number, number],
            value_ranges: { avg_pts: [16, 22] as [number, number] },
          },
        }
      : {}),
  })),
  group_count: 4,
  unit: "PPG",
  cutoff: "2026-04-12",
  generation: "test",
  has_more: false,
  matched: { ...sample, performances: 25 },
  qualified: { ...sample, performances: 23 },
  offset: 0,
  page_size: 4,
  drill: null,
  notes: [],
  complete: false,
};

it("shows separate first places and ties rather than choosing a single overall leader", () => {
  const result: GameResult = {
    ...fixture,
    complete: true,
    request: {
      ...fixture.request,
      group_by: ["player", "team"],
      analysis: {
        version: "1",
        measures: ["avg_pts"],
        minimums: [],
        having: [],
        rank_by: "avg_pts",
        within: ["team"],
        top: 1,
      },
    },
    group_count: 3,
    rows: fixture.rows.slice(0, 3).map((row, i) => ({
      ...row,
      rank: 1,
      tied: i < 2 ? 2 : 1,
      label: row.player_name + (i < 2 ? " · PHI" : " · BOS"),
      values: { avg_pts: i < 2 ? 21 : 19.01 },
    })),
  };
  const { container } = render(<GameHeadline result={result} />);
  const peers = container.querySelector(".peerLeaders")!;
  expect(peers).toHaveTextContent("Highest points per game by team");
  expect(peers).toHaveTextContent("First · PHI · Tied");
  expect(peers).toHaveTextContent("Émile · PHI · Tied");
  expect(peers).toHaveTextContent("Third · BOS");
  expect(peers).toHaveTextContent("19.0");
  expect(peers).not.toHaveTextContent("Fourth");
});

it("orders only complete selections, keeping uncertain values last and breaking exact ties by original position", () => {
  const sort = { column: "performances", label: "GP", ascending: false };
  const partial = {
    ...fixture,
    rows: fixture.rows.slice(0, 2),
    has_more: true,
  };
  expect(orderedGroups(partial, sort)).toBe(partial);
  const all = orderedGroups(fixture, sort) as GameResult;
  expect(all.rows.map((r) => r.drill_index)).toEqual([1, 2, 0, 3]);
  expect(groupPage(all, 2, 2).rows.map((r) => r.rank)).toEqual([1, 4]);
  expect(
    orderedGroups(fixture, {
      column: "value",
      label: "PPG",
      ascending: true,
    }).rows.map((r) => r.rank),
  ).toEqual([3, 2, 1, 4]);
  expect(fixture.rows.map((r) => r.rank)).toEqual([1, 2, 3, 4]);
});

it("retains the headline and original drill after changing order and locating a name", () => {
  const open = vi.fn(),
    page = vi.fn();
  render(
    <Research
      result={{ ...fixture }}
      wording="Scoring leaders"
      steps={[]}
      onOpen={open}
      onPage={page}
      ask={vi.fn()}
      apply={vi.fn()}
      edit={vi.fn()}
      save={vi.fn()}
      bookmarked={false}
      manage={null}
    />,
  );
  const click = (name: string) =>
    fireEvent.click(screen.getByRole("button", { name }));
  click("More options");
  click("Context");
  expect(screen.getByText(/23 qualifying of 25 matched/)).toBeVisible();
  click("More options");
  expect(screen.queryByLabelText("Find in results")).toBeNull();
  click("GP");
  expect(screen.getByText(/Sorted by GP/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("Find in results"), {
    target: { value: "emile" },
  });
  click("Find");
  expect(screen.getByText("Match 1 of 1 · Row 1 of 4")).toBeVisible();
  click("View games for Émile");
  expect(open).toHaveBeenCalledWith(
    expect.objectContaining({ drill: 1, generation: fixture.generation }),
  );
  click("Restore order");
  expect(screen.getByText("Match 1 of 1 · Row 2 of 4")).toBeVisible();
  fireEvent.change(screen.getByLabelText("Find in results"), {
    target: { value: "" },
  });
  expect(screen.queryByText(/Match 1 of 1/)).toBeNull();
  expect(screen.queryByLabelText("Find in results")).toBeNull();
  expect(page).not.toHaveBeenCalled();
});

const controlled: GameResult = {
  ...fixture,
  complete: true,
  request: { ...fixture.request, rank: null, player_ids: [10] },
  rows: [{ ...fixture.rows[0], rank: null, tied: null }],
  group_count: 1,
};
it("orders reported months without inventing missing periods or changing drill identities", () => {
  const calendar: GameResult = {
    ...controlled,
    group_count: 2,
    request: { ...controlled.request, group_by: ["player", "month"] },
    rows: ["2026-01", "2025-11"].map((month, i) => ({
      ...controlled.rows[0],
      label: "First · " + month,
      group: { player: 10, month },
      value: i ? 24 : 16,
    })),
  };
  const display = orderedGroups(calendar) as GameResult;
  expect(display.rows.map((r) => r.drill_index)).toEqual([1, 0]);
  expect(groupNames(display)[0]).toContain("Nov 2025");
  expect(orderedGroups({ ...calendar, has_more: true }).rows[0]).toBe(
    calendar.rows[0],
  );
  const { container, rerender } = render(<GameHeadline result={calendar} />);
  expect(container).toHaveTextContent(
    /PPG by month.*Nov 2025 24.0.*Jan 2026 16.0.*No result for Dec 2025/,
  );
  expect(container).not.toHaveTextContent(/2 groups|Dec 2025 0|missed|injur/i);
  expect(container.querySelectorAll(".calendar > div")).toHaveLength(2);
  expect(copyCard(container)).toHaveTextContent("No result for Dec 2025");
  expect(exportEvidence(calendar).wording).toMatch(
    /First · PPG.*regular season.*No result for Dec 2025/,
  );
  expect(exportEvidence(calendar).label).toBe("PPG by month");
  expect(
    exportEvidence({ ...calendar, complete: false }).wording,
  ).not.toContain("No result");
  rerender(
    <GameHeadline
      result={{
        ...calendar,
        group_count: 3,
        request: { ...calendar.request, limit: 2 },
      }}
    />,
  );
  expect(container).not.toHaveTextContent(/Dec 2025|no result for/i);
  rerender(<GameHeadline result={{ ...calendar, complete: false }} />);
  expect(container).toHaveTextContent("Partial coverage");
  expect(container).not.toHaveTextContent(/Gaps between|No result for/);
});

it("keeps the count unit, streak length and actual dates separate from activity claims", () => {
  const count: GameResult = {
    ...controlled,
    unit: "games",
    request: {
      ...controlled.request,
      calculation: "count",
      steps: [{ stat: "ast", min_value: 7 }],
    },
    rows: [{ ...controlled.rows[0], value: 3 }],
  };
  const { container, rerender } = render(<GameHeadline result={count} />);
  expect(container).toHaveTextContent("3 games");
  expect(container).not.toHaveTextContent(/streak/i);
  const streak: GameResult = {
    ...count,
    request: { ...count.request, sequence: "longest" },
  };
  rerender(<GameHeadline result={streak} />);
  expect(container).toHaveTextContent(
    /Longest streak.*3 games.*Nov 1, 2025 to Dec 30, 2025.*at least 7 assists in 3 straight games/,
  );
  expect(container).not.toHaveTextContent(/current|active/i);
  rerender(
    <GameHeadline
      result={{
        ...streak,
        request: { ...streak.request, sequence: "current" },
      }}
    />,
  );
  expect(container).toHaveTextContent("Current streak");
});

it("keeps the best game's opponent and date with the performance and all ties tied", () => {
  const result: GameResult = {
    ...controlled,
    unit: "PTS",
    group_count: 2,
    request: {
      ...controlled.request,
      calculation: "total",
      group_by: ["player", "game"],
      rank: "desc",
      limit: 1,
      include_ties: true,
    },
    identities: {
      players: [],
      teams: [{ id: 2, name: "Atlanta Hawks", abbr: "ATL" }],
    },
    rows: ["2025-11-01", "2025-11-05"].map((date, i) => ({
      ...controlled.rows[0],
      rank: 1,
      tied: 2,
      value: 42,
      sample: { ...sample, start_date: date, end_date: date, performances: 1 },
      group: {
        game: "002250000" + i,
        player: 10,
        ...(i ? {} : { opponent: 2 }),
      },
    })),
  };
  const { container, rerender } = render(<GameHeadline result={result} />);
  expect(container).toHaveTextContent(
    /Highest single game · 2 tied.*42 PTS.*2025-11-01 vs ATL.*2025-11-05/,
  );
  expect(container.textContent?.match(/vs ATL/g)).toHaveLength(1);
  rerender(
    <GameHeadline
      result={{ ...result, complete: false, rank_complete: false }}
    />,
  );
  expect(container).not.toHaveTextContent(/Highest single game|tied for first/);
});

it("identifies an alphabetical opponent excerpt and preserves the supplied order for full evidence", () => {
  const result: GameResult = {
    ...controlled,
    request: { ...controlled.request, group_by: ["player", "opponent"] },
    group_count: 27,
    has_more: true,
    rows: ["ATL", "BOS", "CLE", "CHI"].map((label, i) => ({
      ...controlled.rows[0],
      label: "First · " + label,
      group: { player: 10, opponent: i + 1 },
      value: [19, 37, 28.2, 44][i],
    })),
  };
  const { container, rerender } = render(<GameHeadline result={result} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /PPG by opponent.*First.*ATL.*19.0.*BOS.*37.0.*CHI.*44.0.*A–Z examples from this page.*3 of 27 opponents/,
    );
    expect(card).not.toHaveTextContent(/groups|highest|leader|CLE|ranked/);
  }
  const grid = exportEvidence(result).grid;
  expect(grid.columns[0].name).toBe("Opponent");
  expect(grid.rows.map((row) => row[0])).toEqual(["ATL", "BOS", "CLE", "CHI"]);
  expect(grid.rows[2]).toContain("28.2");
  expect(groupNames(result)[0]).toContain("First · ATL");
  rerender(
    <GameHeadline
      result={{
        ...result,
        unit: "APG",
        request: {
          ...result.request,
          metric: "ast",
          group_by: ["player", "venue"],
        },
        rows: result.rows.slice(0, 2).map((r, i) => ({
          ...r,
          group: { player: 10, venue: i ? "home" : "away" },
          label: i ? "First · home" : "First · away",
        })),
      }}
    />,
  );
  expect(container).toHaveTextContent(/APG by venue.*away.*home/);
  expect(container).not.toHaveTextContent("opponents");
});

it("counts every streak and names only the latest verifiable dates, including in Share", () => {
  const r: GameResult = {
    ...controlled,
    unit: "games",
    request: {
      ...controlled.request,
      calculation: "count",
      sequence: "runs",
      minimum: 2,
      steps: [{ stat: "reb", min_value: 10 }],
    },
    group_count: 2,
    rows: ["11", "12"].map((month, i) => ({
      ...controlled.rows[0],
      value: 4 - i,
      sample: {
        ...sample,
        performances: 4 - i,
        start_date: "2025-" + month + "-01",
        end_date: "2025-" + month + "-09",
      },
    })),
  };
  const { container, rerender } = render(<GameHeadline result={r} />);
  expect(container).toHaveTextContent(
    /2 streaks.*Latest · 3 games.*Dec 1, 2025 to Dec 9, 2025.*at least 2 straight games with at least 10 rebounds/,
  );
  expect(container).not.toHaveTextContent(/active|current|longest|groups/i);
  expect(
    Array.from(copyCard(container).querySelectorAll("time"), (t) => t.dateTime),
  ).toEqual(["2025-12-01", "2025-12-09"]);
  expect(exportEvidence(r).grid.rows[0][0]).toMatch(/Nov 1 – Nov 9, 2025/);
  rerender(<GameHeadline result={{ ...r, has_more: true, group_count: 12 }} />);
  expect(container).toHaveTextContent("12 streaks");
  expect(container).not.toHaveTextContent("Latest");
});

function partialBoard(): GameResult {
  const proof = {
    ...fixture.rows[3].evidence!,
    verified_rank: 1,
    verified_tied: 1,
    position_complete: true,
    ties_complete: true,
    rank_range: null,
    uncertain_measures: ["total_pts"],
    value_ranges: { total_pts: [565, 757] as [number, number] },
  };
  return {
    ...fixture,
    request: { ...fixture.request, calculation: "total" },
    unit: "PTS",
    display_complete: false,
    rank_complete: false,
    membership_complete: false,
    possible_entrants: ["Other player"],
    additional_possible_groups: 1,
    rows: [
      {
        ...fixture.rows[0],
        player_name: "Sample leader",
        value: 565,
        evidence: proof,
      },
      ...fixture.rows.slice(1).map((row) => ({ ...row })),
    ],
  };
}
it("separates a certain first place from a possible total, the remaining ranks and missing entrants", () => {
  const r = partialBoard();
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /Sample leader.*First place confirmed.*565–757 PTS.*Possible range.*verified games.*Partial coverage.*Other player/,
    );
    expect(card).not.toHaveTextContent(/565 PTS|4 groups/);
  }
  expect(exportEvidence(r).grid.columns[1].name).toBe("Player");
  expect(exportEvidence(r).grid.rows[0]).toContain("Possible 565–757");
  r.rows[0].evidence!.value_ranges = {};
  rerender(<GameHeadline result={r} />);
  expect(container).toHaveTextContent(/First place confirmed.*PTS unresolved/);
  expect(container).not.toHaveTextContent("565");
});
it("explains why uncertain scoring can still have a conclusive leader", () => {
  const r = partialBoard();
  r.excluded = 22;
  r.note_info = [{ code: "excluded_conditions", count: 22 }];
  r.notes = ["Excluded 22 rows with unresolved appearances or conditions."];
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /Possible range.*Unresolved games can’t change the leader/,
    );
    expect(card).toHaveTextContent(
      /Partial coverage.*22 player-game records excluded.*Other ranks may change/,
    );
    expect(card.textContent?.match(/player-game records/g)).toHaveLength(1);
    expect(card).not.toHaveTextContent("22 rows");
    expect(card).toHaveTextContent("Possible additions include Other player");
    expect(card.querySelector(".singleHero .rangeValue")).toHaveTextContent(
      "565–757",
    );
  }
  r.rows[0].evidence!.ties_complete = false;
  rerender(<GameHeadline result={r} />);
  expect(container).not.toHaveTextContent(
    /can’t change the leader|first place confirmed/i,
  );
  expect(container.querySelector(".rangeValue")).toBeNull();
});

it("distinguishes a player's verified appearances from team games and leaves unproved bounds alone", () => {
  const r = partialBoard();
  r.request.team_ids = [1];
  r.request.steps = [{ player_id: 2, state: "missed" }];
  r.identities = {
    teams: [{ id: 1, name: "Indiana Pacers", abbr: "IND" }],
    players: [{ id: 2, name: "Bo Hill" }],
  };
  const row = r.rows[0];
  row.sample = { ...row.sample, total: 565, performances: 3, games: 3 };
  row.game_ids = ["a", "b", "c"];
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card.querySelector(".shotBasis")?.textContent).toMatch(
      /Possible range\n565/,
    );
    expect(card).toHaveTextContent(
      /First place confirmed.*IND games missed by Bo Hill.*565–757 PTS.*Possible range.*565 confirmed in 3 appearances.*led the Indiana Pacers.*Partial coverage/,
    );
    expect(card).not.toHaveTextContent("3 team games");
  }
  row.game_ids = ["a", "a", "c"];
  rerender(<GameHeadline result={r} />);
  expect(container).not.toHaveTextContent("565 confirmed");
  row.game_ids = ["a", "b", "c"];
  row.evidence!.value_ranges.total_pts = [514, 757];
  rerender(<GameHeadline result={r} />);
  expect(container).toHaveTextContent("514–757 PTS");
  expect(container).not.toHaveTextContent(/(514|565) confirmed/);
});
it.each([
  "position_complete",
  "eligibility_complete",
  "membership_complete",
  "ties_complete",
] as const)("withholds first place without %s", (key) => {
  const r = partialBoard();
  r.rows[0].evidence![key] = false;
  const { container } = render(<GameHeadline result={r} />);
  expect(container).toHaveTextContent(
    /Partial coverage.*PTS by player.*unresolved.*Other player/,
  );
  expect(container).not.toHaveTextContent(
    /First place confirmed|Sample leader|565/,
  );
});
it("keeps a confirmed tie and percentage ranges even when alternative values round alike", () => {
  const r = partialBoard();
  r.request = { ...r.request, metric: "fg_pct", calculation: "rate" };
  r.unit = "FG%";
  // Make the verified rank, tie size and rates agree with this close tie.
  r.rows.forEach((row, i) => {
    row.value = i < 2 ? 0.51 : 0.5 - i / 100;
    row.rank = i < 2 ? 1 : i + 1;
    row.tied = i < 2 ? 2 : 1;
  });
  r.rows.slice(0, 2).forEach((row) => {
    row.evidence = {
      ...r.rows[0].evidence!,
      verified_tied: 2,
      uncertain_measures: ["fg_pct"],
      value_ranges: { fg_pct: [0.51, 0.5100001] },
    };
  });
  const { container } = render(<GameHeadline result={r} />);
  expect(container).toHaveTextContent(
    /2 tied for first.*Sample leader.*51%–51\.00001.*%.*Émile/,
  );
});
it("shows the best or worst returned performance and game outcome, keeping cutoff ties separate", () => {
  const r: GameResult = {
    ...controlled,
    request: {
      ...controlled.request,
      rank: "asc",
      limit: 3,
      include_ties: true,
      metric: "ast",
      calculation: "total",
      group_by: ["player", "game"],
    },
    unit: "AST",
    group_count: 4,
    extra_ties: 1,
    rows: fixture.rows.map((row, i) => ({
      ...row,
      player_id: 10,
      player_name: "First",
      value: i + 1,
      rank: i < 3 ? i + 1 : 3,
      evidence: undefined,
      group: { game: 123 + i, opponent: 1610612738 },
      sample: {
        ...sample,
        start_date: "2025-11-01",
        end_date: "2025-11-01",
        performances: 1,
        wins: 0,
        losses: 1,
      },
    })),
  };
  // A claimed third-place tie on different scores is not evidence of a valid order.
  const { container, rerender } = render(<GameHeadline result={r} />);
  expect(container).toHaveTextContent(/cannot verify the order/i);
  for (const row of r.rows.slice(2)) Object.assign(row, { value: 3, tied: 2 });
  rerender(<GameHeadline result={{ ...r }} />);
  expect(container).toHaveTextContent(
    /First.*Lowest single game.*1 AST.*First had 1 assist in a loss against BOS on Nov 1, 2025.*Through rank 3 including ties/,
  );
  expect(container).not.toHaveTextContent(/tied for first|2 tied/);
  expect(exportEvidence(r).grid.columns[1].name).toBe("Game");
});

it("can show a certain game before the rest of the leaderboard is complete", () => {
  const r = partialBoard();
  r.request.group_by = ["player", "game"];
  const row = r.rows[0],
    proof = row.evidence!;
  Object.assign(row, {
    group: { player: 10, game: "0022500001" },
    label: "Sample leader · 0022500001",
    value: 49,
    sample: {
      ...sample,
      performances: 1,
      games: 1,
      end_date: sample.start_date,
      wins: 1,
      losses: 0,
    },
  });
  Object.assign(proof, {
    uncertain_measures: [],
    value_ranges: {},
    sample_complete: true,
  });
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /Partial coverage.*First place confirmed.*Highest single game.*49 PTS.*Sample leader.*2025-11-01.*Win.*Other player/,
    );
  }
  proof.ties_complete = false;
  rerender(<GameHeadline result={r} />);
  expect(container).not.toHaveTextContent(
    /First place confirmed|Highest single game/,
  );
  proof.ties_complete = true;
  proof.sample_complete = false;
  rerender(<GameHeadline result={r} />);
  expect(container).not.toHaveTextContent(
    /First place confirmed|Highest single game/,
  );
});
it("identifies both clubs for one combined score, with no implied winner", () => {
  const r: GameResult = {
    ...controlled,
    unit: "COMBINED PTS",
    request: {
      ...fixture.request,
      subject: "team",
      group_by: "game",
      metric: "combined_pts",
      calculation: "high",
    },
    rows: [
      {
        ...controlled.rows[0],
        player_name: null,
        player_id: null,
        team_abbrs: ["DET", "UTA"],
        rank: 1,
        tied: 1,
        value: 287,
        label: "0022500001",
        group: { game: "0022500001" },
        sample: {
          ...sample,
          games: 1,
          performances: 2,
          end_date: sample.start_date,
          wins: 1,
          losses: 1,
        },
      },
    ],
  };
  const { container } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /DET vs UTA.*Highest single game.*287 COMBINED PTS.*DET and UTA combined for 287 points on Nov 1, 2025/,
    );
    expect(card).not.toHaveTextContent(/Win|Loss|0022500001/);
  }
  expect(exportEvidence(r).grid.rows[0].join(" ")).toBe(
    "1 DET vs UTA\n2025-11-01 287",
  );
});
it("keeps the role, sample and possible position with a known per-game value", () => {
  const r = partialBoard();
  r.request = {
    ...fixture.request,
    steps: [{ field: "role", value: "bench" }],
  };
  r.unit = "PPG";
  const row = r.rows[0],
    proof = row.evidence!;
  row.value = 23;
  row.sample = { ...sample, performances: 2, total: 46, average: 23 };
  Object.assign(proof, {
    sample_complete: true,
    uncertain_measures: [],
    value_ranges: {},
  });
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /First place confirmed.*23.0 PPG.*2 bench appearances.*Small sample.*No minimum games set.*Partial coverage.*Other player/,
    );
  }
  Object.assign(proof, {
    position_complete: false,
    ties_complete: false,
    rank_range: [1, 3],
  });
  rerender(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /No confirmed leader.*Provisional rank 1–3.*23.0 PPG.*2 bench appearances.*Other player/,
    );
    expect(card).not.toHaveTextContent("First place confirmed");
  }
  proof.eligibility_complete = false;
  rerender(<GameHeadline result={r} />);
  expect(container).not.toHaveTextContent(/Sample leader|23.0 PPG/);
});

it("gives a fan the scope of a breakdown without calling a selected preview a leader", () => {
  const r: GameResult = {
    ...controlled,
    qualified: { ...controlled.qualified, games: 12, performances: 12 },
    request: {
      ...controlled.request,
      metric: "ast",
      group_by: ["player", "opponent"],
    },
    unit: "APG",
    group_count: 5,
    has_more: true,
    rows: ["NYK", "BOS"].map((label, i) => ({
      ...controlled.rows[0],
      label: "First · " + label,
      group: { player: 10, opponent: i + 1 },
      value: i ? 14 : 3.65,
    })),
  };
  const { container } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /BOS.*14.0.*NYK.*3.7.*A–Z examples from this page.*2 of 5 opponents/,
    );
    expect(card).toHaveTextContent(
      /First faced 5 opponents (in|across) 12 games.*2025–26 regular season/,
    );
    expect(card).not.toHaveTextContent(/best|leader|rank|highest/i);
  }
});
it("answers a streak condition in words and never claims it is active", () => {
  const r: GameResult = {
    ...controlled,
    unit: "games",
    request: {
      ...controlled.request,
      calculation: "count",
      minimum: 2,
      sequence: "runs",
      steps: [{ stat: "triple_double", min_value: 1 }],
    },
  };
  const { container } = render(<GameHeadline result={r} />);
  expect(container).toHaveTextContent(
    /First had 1 streak of at least 2 (consecutive|straight) triple-doubles/,
  );
  expect(container).not.toHaveTextContent(/active|current/i);
});
it("separates a confirmed conditional leader from an uncertain total in prose and the exported card", () => {
  const r = partialBoard();
  r.request = {
    ...r.request,
    team_ids: [900],
    steps: [{ state: "missed", player_id: 100 }],
  };
  r.identities = {
    teams: [{ id: 900, name: "Denver Nuggets", abbr: "DEN" }],
    players: [{ id: 100, name: "Special Guest" }],
  };
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    rerender(<GameHeadline result={r} style={style} />);
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(
        /DEN games missed by Special Guest.*565–757.*regular season/,
      );
      if (style === "Classic")
        expect(card).toHaveTextContent(
          /Sample leader led the Denver Nuggets in total points across the games Special Guest missed/,
        );
      expect(card).not.toHaveTextContent(
        /scored 565|Highest first|without Special Guest/,
      );
    }
  }
  const average = {
    ...r,
    request: { ...r.request, calculation: "average" as const },
  };
  average.rows[0].evidence!.uncertain_measures = ["avg_pts"];
  average.rows[0].evidence!.value_ranges = { avg_pts: [18, 23] };
  rerender(<GameHeadline result={average} />);
  expect(container).toHaveTextContent(/points per game.*No minimum games set/);
});

function pooled(): GameResult {
  const stats = {
    ...sample,
    games: 3,
    performances: 12,
    players: 5,
    teams: 4,
    total: null,
    average: 7 / 19,
    numerator: 7,
    denominator: 19,
  };
  return {
    ...fixture,
    complete: true,
    group_count: 1,
    matched: stats,
    qualified: stats,
    unit: "3P%",
    request: {
      ...fixture.request,
      subject: "player",
      metric: "fg3_pct",
      calculation: "rate",
      group_by: "all",
      rank: null,
    },
    rows: [
      {
        ...controlled.rows[0],
        player_id: null,
        player_name: null,
        sample: stats,
        value: stats.average,
      },
    ],
  };
}
it("describes a league rate with the shooting basis, distinct games and separate player appearances", () => {
  const r = pooled();
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent(
      /NBA players shot 36.8% from three in 3 games during the 2025–26 regular season/,
    );
    expect(el).toHaveTextContent(/7 3PM \/ 19 3PA/);
    expect(el).not.toHaveTextContent(/All matches|12 games/);
  }
  expect(exportEvidence(r).grid.columns.map((c) => c.name)).toContain(
    "Appearances",
  );
  expect(exportEvidence(r).grid.rows[0].join(" ")).toMatch(
    /NBA players 12 36.8%.*7 3PM \/ 19 3PA/,
  );
  for (const style of ["Context", "Minimal", "Comparison"]) {
    rerender(<GameHeadline result={r} style={style} />);
    expect(container).toHaveTextContent(
      /NBA players.*36.8%.*7 3PM \/ 19 3PA.*3 games.*2025–26/,
    );
  }
});
it("names the winning team sample and keeps it out of restricted or unverified answers", () => {
  const r = pooled();
  r.unit = "APG";
  r.request = {
    ...r.request,
    subject: "team",
    steps: [{ venue: "away" }, { wl: "W" }],
    metric: "ast",
    calculation: "average",
  };
  r.rows[0].sample = {
    ...sample,
    games: 3,
    team_games: 3,
    players: 0,
    wins: 3,
    losses: 0,
  };
  r.rows[0].value = 50 / 3;
  r.matched = r.qualified = r.rows[0].sample;
  const { container, rerender } = render(<GameHeadline result={r} />);
  expect(container).toHaveTextContent(
    /NBA teams averaged 16.7 assists in 3 road wins during the 2025–26 regular season/,
  );
  expect(exportEvidence(r).grid.columns.map((c) => c.name)).toContain(
    "Team games",
  );
  for (const next of [
    { ...r, complete: false },
    { ...r, request: { ...r.request, team_ids: [34] } },
    { ...r, request: { ...r.request, steps: [{ last: 3 }] } },
  ] as GameResult[]) {
    rerender(<GameHeadline result={next} />);
    expect(container).not.toHaveTextContent(/NBA teams averaged/);
  }
});

function byMonth() {
  const counts = [
    [3, 1],
    [2, 3],
    [1, 3],
    [0, 5],
    [2, 2],
  ];
  const sample = {
    ...controlled.qualified,
    performances: 22,
    games: 22,
    team_games: 22,
    teams: 1,
    players: 0,
    wins: 8,
    losses: 14,
  };
  return {
    ...controlled,
    request: {
      ...controlled.request,
      subject: "team",
      player_ids: undefined,
      team_ids: [40],
      calculation: "record",
      group_by: ["team", "month"],
      steps: [{ venue: "away" }],
    },
    qualified: sample,
    matched: sample,
    group_count: 5,
    page_size: 5,
    unit: "W–L",
    rows: counts.map(([wins, losses], i) => ({
      ...controlled.rows[0],
      player_id: null,
      player_name: null,
      team_id: 40,
      team_name: "South Stars",
      team_abbrs: ["SST"],
      group: {
        team: 40,
        month: i < 3 ? "2025-" + (10 + i) : "2026-0" + (i - 2),
      },
      sample: {
        ...sample,
        performances: wins + losses,
        games: wins + losses,
        team_games: wins + losses,
        wins,
        losses,
      },
      value: wins / (wins + losses),
    })),
  } as GameResult;
}
it("keeps the location and verified overall record with the ordered months, not just a count or the endpoints", () => {
  const r = byMonth();
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /Road record by month.*Oct 2025.*3–1.*Nov 2025.*Dec 2025.*Jan 2026.*Feb 2026.*2–2/i,
    );
    expect(card).toHaveTextContent(
      /The South Stars went 8–14 in 22 road games during the 2025–26 regular season/,
    );
    expect(card).not.toHaveTextContent(/· away|best month/i);
  }
  for (const style of ["Minimal", "Comparison", "Context"] as const) {
    rerender(<GameHeadline result={r} style={style} />);
    expect(container).toHaveTextContent(/Road record by month/i);
    if (style === "Minimal")
      expect(container).toHaveTextContent(/First and last of 5 months/i);
  }
  rerender(<GameHeadline result={{ ...r, complete: false }} />);
  expect(container).not.toHaveTextContent("went 8–14");
  rerender(
    <GameHeadline
      result={{ ...r, qualified: { ...r.qualified, losses: undefined } }}
    />,
  );
  expect(container).not.toHaveTextContent("went 8–14");
});
function coveredMonths() {
  const r = byMonth();
  r.request.season = "2025-26";
  r.request.minimum = 1;
  r.cutoff = "2026-04-13";
  for (const [i, row] of r.rows.entries()) {
    const month = i === 4 ? "2026-03" : String(row.group!.month);
    row.group = { ...row.group, month };
    row.sample.start_date = month + "-07";
    row.sample.end_date = month + "-11";
    row.game_ids = Array.from(
      { length: row.sample.performances },
      (_, n) => i + "-" + n,
    );
  }
  return r;
}
it("shows proven calendar gaps even if only one month has games", () => {
  const r = coveredMonths();
  r.request.start_date = "2026-02-01";
  r.rows = [r.rows.at(-1)!];
  r.group_count = 1;
  r.matched = r.qualified = r.rows[0].sample;
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /Feb 2026 · No matching games.*Mar 2026.*2–2.*Apr 2026 · No matching games/,
    );
    expect(card.querySelectorAll(".calendar > div")).toHaveLength(1);
    expect(card).toHaveTextContent(/went 2–2 in 4 road games from Feb 1, 2026/);
    expect(card).not.toHaveTextContent("2026-02-01");
  }
  expect(exportEvidence(r).wording).toContain(
    "No matching games in Feb 2026 and Apr 2026",
  );
  expect(exportEvidence(r).grid.rows).toHaveLength(1);
  for (const style of ["Minimal", "Context", "Comparison"]) {
    rerender(<GameHeadline result={r} style={style} />);
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(/from Feb 1, 2026/i);
      expect(card).toHaveTextContent(/Apr 2026 · No matching games/);
    }
  }
  r.rows[0].game_ids.pop();
  rerender(<GameHeadline result={r} />);
  expect(container.querySelector(".calendarGap")).toBeNull();
  expect(exportEvidence(r).wording).not.toContain("No matching games");
});
it("puts gaps in calendar order through the verified cutoff without inserting any statistical rows", () => {
  const r = coveredMonths();
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /Jan 2026.*Feb 2026.*No matching games.*Mar 2026.*Apr 2026.*No matching games/,
    );
    expect(card).not.toHaveTextContent(
      /Feb 2026 (?:0|missed)|Apr 2026 0|Sep 2025|injury/i,
    );
    expect(card.querySelectorAll(".calendar > div")).toHaveLength(5);
  }
  const file = exportEvidence(r);
  expect(file.grid.rows).toHaveLength(5);
  expect(file.wording).toContain("No matching games in Feb 2026 and Apr 2026");
  rerender(<GameHeadline result={r} style="Minimal" />);
  expect(container).toHaveTextContent(
    "No matching games in Feb 2026 and Apr 2026",
  );
  r.request.end_date = "2026-03-19";
  expect(exportEvidence(r).wording).toContain("No matching games in Feb 2026");
  expect(exportEvidence(r).wording).not.toContain("Apr 2026");
});

it("names the missing appearances only when the month covers the full player or venue sample", () => {
  const r = coveredMonths();
  r.request = {
    ...r.request,
    subject: "player",
    player_ids: [22],
    team_ids: undefined,
    metric: "pts",
    group_by: ["player", "month"],
    calculation: "average",
    steps: [],
  };
  r.unit = "PPG";
  for (const row of r.rows) {
    row.group = { player: 22, month: row.group!.month };
    row.player_id = 22;
    row.player_name = "Lake West";
    row.value = 10;
  }
  const message = () => exportEvidence(r).wording;
  expect(message()).toContain("No appearances in Feb 2026 and Apr 2026");
  r.request.steps = [{ venue: "away" }];
  const { container } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /Feb 2026 · No road appearances.*Mar 2026.*Apr 2026 · No road appearances/,
    );
  }
  expect(message()).toContain("No road appearances in Feb 2026 and Apr 2026");
  r.request.steps.push({ wl: "W" });
  expect(message()).toContain("No matching games in Feb 2026 and Apr 2026");
  expect(message()).not.toContain("No road appearances");
});
it("never treats a filtered-out or unresolved month as a verified absence", () => {
  const r = coveredMonths();
  for (const changed of [
    { ...r, excluded: 1 },
    { ...r, cutoff: "2026-08-31" },
    { ...r, has_more: true },
    { ...r, complete: false },
    { ...r, membership_complete: false },
    { ...r, display_complete: false },
    {
      ...r,
      matched: { ...r.matched, performances: r.matched.performances + 1 },
    },
    { ...r, request: { ...r.request, minimum: 3 } },
    { ...r, request: { ...r.request, min_attempts: 40 } },
    { ...r, rows: r.rows.map((x) => ({ ...x, game_ids: ["dup"] })) },
  ]) {
    expect(exportEvidence(changed).wording).not.toMatch(
      /No matching games|Apr 2026/,
    );
  }
});

it("names only the real gaps even if the graphic shortens a long run of months", () => {
  const r = byMonth();
  r.rows = [
    "2025-09",
    "2025-11",
    "2025-12",
    "2026-01",
    "2026-02",
    "2026-03",
    "2026-04",
    "2026-06",
  ].map((month, i) => ({
    ...r.rows[i % r.rows.length],
    group: { team: 40, month },
  }));
  r.group_count = r.rows.length;
  const { container } = render(<GameHeadline result={r} />);
  expect(container).toHaveTextContent("First and last of 8 months");
  expect(container).toHaveTextContent(/No results for Oct 2025 and May 2026/);
  expect(container).not.toHaveTextContent(/Dec 2025|Jan 2026|Mar 2026/);
});

it("distinguishes a run of absent seasons from a partial or ranked series", () => {
  const data: GameResult = {
    ...controlled,
    request: {
      ...controlled.request,
      season: "2019-20",
      end_season: "2024-25",
      group_by: ["player", "season"],
    },
    group_count: 2,
    rows: ["2023-24", "2020-21"].map((season) => ({
      ...controlled.rows[0],
      player_id: 10,
      group: { player: 10, season },
    })),
  };
  const { container } = render(<GameHeadline result={data} />);
  expect(container).toHaveTextContent(
    "No results for 2019–20, 2021–22 through 2022–23, and 2024–25",
  );
  expect(exportEvidence(data).wording).toContain(
    "No results for 2019–20, 2021–22 through 2022–23, and 2024–25",
  );
  for (const other of [
    { ...data, membership_complete: false },
    { ...data, has_more: true },
    { ...data, request: { ...data.request, rank: "desc" as const } },
  ])
    expect(exportEvidence(other).wording).not.toContain("No result");
});

it("takes a single player's season average from the qualified sample, keeping ordered restrictions separate", () => {
  const r = byMonth();
  r.request = {
    ...controlled.request,
    metric: "reb",
    group_by: ["player", "month"],
    steps: [{ wl: "W" }],
  };
  r.unit = "RPG";
  r.rows = r.rows.map((row, i) => ({
    ...row,
    player_id: 10,
    player_name: "First",
    team_id: undefined,
    team_name: undefined,
    group: { player: 10, month: row.group!.month },
    value: [1, 4, 4, 3, 2][i],
  }));
  r.matched = r.qualified = {
    ...r.qualified,
    wins: 22,
    losses: 0,
    players: 1,
    total: 63,
    totals: { reb: 63 },
    average: 63 / 22,
  };
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)])
    expect(card).toHaveTextContent(
      /First averaged 2.9 rebounds in 22 wins during the 2025–26 regular season/,
    );
  r.request.steps = [{ last: 25 }, { wl: "W" }];
  rerender(<GameHeadline result={r} />);
  expect(container).toHaveTextContent(/Last 25.*Wins/i);
});

it("uses pooled shooting across groups and declines to report a denominator-free rate", () => {
  const r = byMonth();
  r.request = { ...r.request, metric: "fg_pct", calculation: "rate" };
  r.unit = "FG%";
  r.rows.forEach((row, i) => {
    const numerator = [5, 1, 3, 2, 3][i],
      denominator = [10, 3, 7, 3, 8][i];
    row.value = numerator / denominator;
    Object.assign(row.sample, { numerator, denominator, average: row.value });
  });
  r.matched = r.qualified = {
    ...r.qualified,
    numerator: 14,
    denominator: 31,
    average: 14 / 31,
  };
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)])
    expect(card).toHaveTextContent(
      /South Stars shot 45.2% from the field \(14 FGM \/ 31 FGA\) in 22 road games/,
    );
  for (const qualified of [
    { ...r.qualified, denominator: 0 },
    { ...r.qualified, numerator: 1.5, denominator: 4, average: 0.375 },
    { ...r.qualified, games: 21, performances: 21 },
  ]) {
    rerender(<GameHeadline result={{ ...r, qualified }} />);
    expect(container).not.toHaveTextContent("shot 45.2%");
  }
});

it("gives Context the overall record and sample, and keeps calendar graphics free of repeated subject names", () => {
  const r = byMonth();
  for (const row of r.rows) row.label = "SST · " + row.group!.month;
  const { container, rerender } = render(
    <GameHeadline result={r} style="Context" />,
  );
  expect(container).toHaveTextContent(
    /Overall.*8–14 in 22 road games.*2025–26 regular season/,
  );
  rerender(<GameHeadline result={r} style="Comparison" />);
  expect(container).toHaveTextContent(/Oct 2025.*3–1.*Feb 2026.*2–2/);
  expect(container).not.toHaveTextContent(/Overall/);
  expect(exportEvidence(r).grid.rows.map((row) => row[0])).toEqual([
    "Oct 2025",
    "Nov 2025",
    "Dec 2025",
    "Jan 2026",
    "Feb 2026",
  ]);
  const multi = { ...r, request: { ...r.request, team_ids: [40, 41] } };
  expect(exportEvidence(multi).grid.rows[0][0]).toContain("SST");
});

function monthDrill() {
  const r = byMonth();
  const row = r.rows[1];
  row.label = "SST · 2025-11";
  row.answer_value = 0.4;
  row.sample.start_date = "2025-11-11";
  row.sample.end_date = "2025-11-15";
  row.value = Array.from(
    { length: 5 },
    (_, i): Game => ({
      game_id: "002250004" + i,
      game_date: "2025-11-" + (15 - i),
      team_id: 40,
      team_abbr: "SST",
      opponent_team_id: 2,
      opponent_team_abbr: "ATL",
      venue: "away",
      wl: i > 2 ? "W" : "L",
      pts: 100,
      reb: 30,
      ast: 16,
      stats: { season: "2025-26" },
    }),
  );
  row.game_ids = row.value.map((game) => game.game_id);
  return { ...r, drill: 1, rows: [row] };
}

it("keeps the team, selected month and outcome on a record drill without borrowing the parent record", () => {
  const r = monthDrill();
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const card of [container, copyCard(container)]) {
    expect(card).toHaveTextContent(
      /South Stars.*Nov 2025.*2–3.*The South Stars went 2–3 in 5 road games.*2025–26 regular season/,
    );
    expect(card).not.toHaveTextContent(/8–14|2025-11-11|By team and month/);
  }
  for (const style of ["Minimal", "Context", "Comparison"]) {
    rerender(<GameHeadline result={r} style={style} />);
    expect(container).toHaveTextContent(
      /South Stars.*Nov 2025.*2–3.*5 road games/,
    );
  }
  const ev = exportEvidence(r);
  expect(ev.wording).toMatch(/South Stars.*Nov 2025/);
  expect(ev.grid.columns.filter((c) => c.featured).map((c) => c.name)).toEqual([
    "Result",
  ]);
});
it("does not upgrade conflicting or uncertain drill evidence to a selected sample", () => {
  const r = monthDrill(),
    row = r.rows[0];
  for (const x of [
    { ...r, complete: false },
    { ...r, request: { ...r.request, team_ids: [41] } },
    { ...r, rows: [{ ...row, answer_value: 0.6 }] },
    { ...r, rows: [{ ...row, group: { team: 40, month: "2025-12" } }] },
  ] as GameResult[]) {
    const { container, unmount } = render(<GameHeadline result={x} />);
    expect(container).not.toHaveTextContent("went 2–3");
    unmount();
  }
});

it("gives the box score and outcome priority over extra scoring columns in a selected record", () => {
  const result = monthDrill();
  render(
    <Research
      result={result}
      wording="Road record by month"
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
  const table = screen.getByRole("table", { name: "Supporting games" });
  expect(table.querySelector("th[data-featured]")).toHaveTextContent("W/L");
  expect(
    screen.getAllByRole("button", { name: /Full box score/ }),
  ).toHaveLength(5);
  expect(table.querySelector("thead")).not.toHaveTextContent("PTS");
  const more = screen.getByRole("button", { name: "More stats" });
  fireEvent.click(more);
  expect(table.querySelector("thead")).toHaveTextContent("PTS");
  fireEvent.click(screen.getByRole("button", { name: "PTS" }));
  expect(table).toHaveTextContent("PTS");
  fireEvent.click(screen.getByRole("button", { name: "Date" }));
  fireEvent.click(screen.getByRole("button", { name: "Fewer stats" }));
  expect(table.querySelector("thead")).not.toHaveTextContent("PTS");
  const { grid } = exportEvidence(result);
  expect(grid.columns.map((x) => x.name)).toEqual([
    "Date",
    "Opponent",
    "Result",
  ]);
  expect(grid.rows.map((x) => x[1])).toEqual(Array(5).fill("@ ATL"));
  expect(grid.rows.map((x) => x[2].slice(0, 1))).toEqual([
    "L",
    "L",
    "L",
    "W",
    "W",
  ]);
});

it("keeps a provisional player's name attached to the drill, Find result and exported total", () => {
  const current = {
    ...fixture,
    rows: fixture.rows.map((r, i) => ({
      ...r,
      group: { player: r.player_id! },
      label: fixture.rows[(i + 1) % 4].player_name!,
    })),
  };
  const open = vi.fn();
  render(
    <Research
      result={current}
      wording="Scoring leaders"
      steps={[]}
      onOpen={open}
      onPage={vi.fn()}
      ask={vi.fn()}
      apply={vi.fn()}
      edit={vi.fn()}
      save={vi.fn()}
      bookmarked={false}
      manage={null}
    />,
  );
  const b = screen.getByRole("button", { name: "View games for Fourth" });
  fireEvent.click(b);
  expect(open).toHaveBeenCalledWith(
    expect.objectContaining({ drill: 3, generation: current.generation }),
  );
  expect(groupNames(current)[0]).not.toContain("Émile");
  expect(groupNames(current)[3]).toContain("Fourth");
  expect(exportEvidence(current).grid.rows).toEqual(
    exportEvidence(fixture).grid.rows,
  );
  expect(JSON.parse(report(current, "json")).result.rows[3]).toMatchObject({
    player_id: 13,
    player_name: "Fourth",
    label: "Fourth",
    evidence: { value_ranges: { avg_pts: [16, 22] } },
  });
  expect(report(current, "txt")).not.toMatch(/group First .*player Fourth/);
  expect(current.rows[3].label).toBe("First");
});

it("retains the club matched by ID, the actual date and the player when group headings change", () => {
  const player = { ...fixture.rows[0], label: "Third", group: { player: 10 } };
  const team = {
    ...player,
    player_id: null,
    player_name: null,
    group: { team: 7 },
    team_name: "Home team",
    team_id: 7,
    team_abbrs: ["ALT"],
    label: "WRG",
  };
  const teamResult: GameResult = {
    ...fixture,
    request: { ...fixture.request, subject: "team", group_by: ["team"] },
    rows: [team],
  };
  expect(groupNames(teamResult)[0]).not.toContain("WRG");
  expect(exportEvidence(teamResult).grid.rows[0]).toContain("ALT");
  for (const keys of [
    ["player", "game"],
    ["game", "player"],
  ] as const) {
    const group = { game: "0022500001", player: 10 };
    const performance: GameResult = {
      ...fixture,
      request: { ...fixture.request, group_by: [...keys] },
      rows: [
        {
          ...player,
          group,
          sample: { ...sample, performances: 1, end_date: sample.start_date },
        },
      ],
    };
    expect(groupNames(performance)[0]).toContain(
      "First · " + sample.start_date,
    );
    expect(groupNames(performance)[0]).not.toContain("Third");
  }
});

it("separates qualifying team games from distinct finals on every card and table", () => {
  const r = pooled(),
    row = r.rows[0];
  Object.assign(row.sample, {
    performances: 5,
    games: 3,
    team_games: 5,
    players: 0,
    wins: 3,
    losses: 2,
    numerator: 3,
    denominator: 5,
    average: 0.6,
  });
  row.value = 0.6;
  r.unit = "Win %";
  r.request = {
    ...r.request,
    subject: "team",
    metric: "win_pct",
    steps: [{ stat: "fg3m", min_value: 14 }],
  };
  const { container, rerender } = render(<GameHeadline result={r} />);
  expect(container).toHaveTextContent(
    /NBA teams won 3 of 5 team games with at least 14 threes/,
  );
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    rerender(<GameHeadline result={r} style={style} />);
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/NBA teams.*60.0%.*3 distinct games/);
      expect(el).toHaveTextContent(/3 of 5|3 wins in 5/);
      expect(el).toHaveTextContent(/14.*threes/);
      expect(el).not.toHaveTextContent(
        /All matches|3 wins in 3|5 distinct games/,
      );
    }
  }
  const { grid, wording } = exportEvidence(r);
  expect(wording).toMatch(/NBA teams.*Win %.*14.*threes.*3 distinct games/);
  const { container: chart } = render(<AnswerChart answer={answerFor(r)} />);
  expect(chart).toHaveTextContent(
    /NBA teams.*14.*threes.*3 distinct games.*3 wins in 5 team games.*60.0%/,
  );
  expect(grid.rows[0].join(" ")).toMatch(/NBA teams 5 60.0%.*3\/5/);
  for (const sample of [
    { wins: 2 },
    { performances: 4 },
    { numerator: 4 },
    { team_games: 6 },
  ]) {
    const mismatch = {
      ...r,
      rows: [{ ...row, sample: { ...row.sample, ...sample } }],
    };
    rerender(<GameHeadline result={mismatch} />);
    expect(container).not.toHaveTextContent(/NBA teams won/);
  }
});
it("keeps league player conditions attached to appearances instead of treating them as conditions on the entire game", () => {
  const r = pooled();
  r.request.steps = [{ stat: "minutes", min_value: 30 }];
  const { container } = render(<GameHeadline result={r} />);
  expect(copyCard(container)).toHaveTextContent(
    /NBA players shot 36.8% from three in 12 appearances.*30.*minutes.*3 distinct games/,
  );
  expect(exportEvidence(r).wording).toMatch(/30.*MIN.*3 distinct games/);
});

it("keeps the venue and outcome when selecting league-wide performances by a box condition", () => {
  const r = pooled();
  r.request.steps = [
    { venue: "away" },
    { wl: "L" },
    { stat: "minutes", min_value: 30 },
  ];
  const { container } = render(<GameHeadline result={r} />);
  expect(copyCard(container)).toHaveTextContent(
    /NBA players shot 36.8% from three.*12 appearances.*road losses.*30.*minutes/,
  );
});

it("gives a recent comparison on long season lines without dropping the first observation or masking gaps", () => {
  const years = [
    "2015-16",
    "2016-17",
    "2017-18",
    "2018-19",
    "2019-20",
    "2020-21",
    "2022-23",
    "2023-24",
    "2024-25",
  ];
  const data: GameResult = {
    ...controlled,
    request: {
      ...controlled.request,
      season: years[0],
      end_season: years.at(-1),
      group_by: ["player", "season"],
    },
    group_count: years.length,
    rows: years
      .map((season, i) => ({
        ...controlled.rows[0],
        value: 10 + i,
        player_id: 10,
        group: { player: 10, season },
      }))
      .reverse(),
  };
  const { container } = render(<GameHeadline result={data} />);
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent(
      /2015–16 10.0.*2022–23 16.0.*2023–24 17.0.*2024–25 18.0/i,
    );
    expect(el).toHaveTextContent(
      /first and latest 3 of 9 seasons.*no result for 2021–22/i,
    );
  }
  expect(data.rows.map((x) => x.group?.season)).toEqual([...years].reverse());
});
