import { fireEvent, screen, waitFor, render } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { answer, games, open } from "./singleFixture";
import { tiedGames, readTiedGames } from "../components/explore/tiedGames";
import { loadGames } from "../components/explore/logs";
import SupportingGames from "../components/results/patterns/SupportingGames";
import GameScore from "../components/explore/GameScore";
import GameAnswer, {
  GameHeadline,
} from "../components/results/patterns/GameAnswer";
import { evidence } from "../components/explore/evidence";
import { copyCard } from "../components/explore/snapshot";

function peak(n = 1) {
  const r = answer("average");
  r.request = {
    ...r.request,
    rank: "desc",
    limit: 1,
    include_ties: true,
    group_by: ["player", "game"],
    steps: [],
    calculation: "total",
  };
  r.group_count = n;
  r.unit = "PTS";
  r.rows = games.slice(0, n).map((g) => ({
    ...r.rows[0],
    line: undefined,
    label: "Sam Wing · " + g.game_id,
    game_ids: [g.game_id],
    group: { player: 42, game: g.game_id },
    rank: 1,
    tied: n,
    value: 14,
    answer_value: 14,
    sample: {
      ...r.rows[0].sample,
      performances: 1,
      games: 1,
      wins: 1,
      total: 14,
      average: 14,
      totals: { pts: 14, ast: 7, reb: 4 },
      start_date: g.game_date,
      end_date: g.game_date,
    },
  }));
  return r;
}

it("shows a named player's best game with its opponent, full line and box entry in place of a one-row ranking", async () => {
  const r = peak();
  const { ui, logIds, sent } = open(r, undefined, games.slice(0, 1));
  await screen.findByRole("button", { name: "Save query" }, { timeout: 4500 });
  await waitFor(() => expect(logIds()).toEqual(r.rows[0].game_ids));
  const card = ui.container.querySelector(".answerCard")!;
  for (const el of [card, copyCard(card as HTMLElement)]) {
    expect(el).toHaveTextContent(
      /Sam Wing.*Highest single game.*14 PTS.*Sam Wing scored 14 points in a win against BOS on Nov 27, 2025/,
    );
    expect(el).not.toHaveTextContent("0022500137");
  }
  expect(screen.queryByText("PTS rankings")).toBeNull();
  expect(screen.queryByLabelText("Filter log by venue")).toBeNull();
  expect(card.parentElement?.parentElement).not.toHaveTextContent(
    "1 of 1 game",
  );
  expect(
    screen.getByRole("button", { name: /Open game 0022500137/ }),
  ).toBeVisible();
  fireEvent.click(screen.getByText("Full stat line"));
  expect(screen.getByText("Game totals")).toBeVisible();
  expect(sent).toHaveLength(2);
  expect(sent[1]).toMatchObject({
    drill: 0,
    generation: r.generation,
    request: r.request,
  });
});

it("leaves a real tie in the table and names the player just once in the header", async () => {
  const r = peak(2);
  const { ui, logIds, sent } = open(r);
  await screen.findByRole("button", { name: "Save query" }, { timeout: 4500 });
  const card = ui.container.querySelector(".answerCard")!;
  expect(card.querySelector(".hero")).toHaveTextContent(
    /Sam Wing.*2 tied.*14 PTS/,
  );
  expect(
    card.querySelector(".hero")?.textContent?.match(/Sam Wing/g),
  ).toHaveLength(1);
  expect(card.querySelector("img[data-team=ATL]")).toBeInTheDocument();
  expect(card).toHaveTextContent(
    /Sam Wing scored 14 points in each of 2 games/,
  );
  // If the lookup has the wrong number of games the original ranking remains available.
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(logIds()).toEqual([]);
  expect(await screen.findByText("Tied games")).toBeVisible();
  expect(ui.container).toHaveTextContent(/Nov 27, 2025.*Nov 26, 2025/);
  const grid = evidence(r).grid;
  expect(grid.columns.map((c) => c.name)).not.toContain("GP");
  expect(grid.rows).toHaveLength(2);
  expect(grid.rows[0]).toHaveLength(grid.columns.length);
});

it("uses an actual shooting denominator on a low-game card", () => {
  const r = peak();
  r.request = {
    ...r.request,
    metric: "fg_pct",
    calculation: "rate",
    rank: "asc",
  };
  r.unit = "FG%";
  Object.assign(r.rows[0], { value: 3 / 13, answer_value: 3 / 13 });
  Object.assign(r.rows[0].sample, {
    denominator: 13,
    numerator: 3,
    average: 3 / 13,
    total: null,
  });
  const { container } = render(<GameHeadline result={r} />);
  expect(copyCard(container)).toHaveTextContent(
    /23.1% FG%.*3 of 13.*shot 23.1% from the field/,
  );
});

it.each(["group", "rank", "value", "outcome", "subject"] as const)(
  "checks the named performance's %s before adding a game",
  async (change) => {
    const result = peak();
    const row = result.rows[0];
    const game = {
      ...games[0],
      ...(change === "subject" ? { player_id: 43 } : {}),
      ...(change === "outcome" ? { wl: "L" } : {}),
    };
    const page = {
      ...result,
      page_size: 50,
      drill: 0,
      rows: [
        {
          ...row,
          value: [game],
          ...(change === "group"
            ? { group: { player: 42, game: games[1].game_id } }
            : {}),
          ...(change === "rank" ? { rank: 2 } : {}),
          ...(change === "value" ? { answer_value: 12 } : {}),
        },
      ],
    };
    vi.stubGlobal("fetch", async () =>
      Response.json({ ok: true, result: page }),
    );
    await expect(
      loadGames(
        { row, result, drill: 0, label: "Game" },
        new AbortController().signal,
      ),
    ).rejects.toMatchObject({ code: "generation_changed" });
  },
);

it("opens a verified tie newest first in one lookup while keeping each original drill and rank", async () => {
  const r = peak(2);
  r.rows.reverse();
  const tied = games
    .slice(0, 2)
    .map((g) => ({ ...g, pts: 14, stats: { ...g.stats, pts: 14 } }));
  const { ui, logIds, sent } = open(r);
  const fetch = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (
      url !== "/structured-query" ||
      !JSON.parse(String(init.body)).request.game_ids
    )
      return fetch(url, init);
    const page = JSON.parse(String(init.body));
    sent.push(page);
    return Response.json({
      ok: true,
      result: {
        ...r,
        ...page,
        group_count: 1,
        rows: [
          {
            ...r.rows[1],
            rank: null,
            tied: null,
            group: { player: 42 },
            sample: {
              ...r.rows[1].sample,
              games: 2,
              performances: 2,
              wins: 2,
              total: 28,
              start_date: tied[1].game_date,
            },
            value: tied,
            game_ids: tied.map((g) => g.game_id),
          },
        ],
      },
    });
  });
  await screen.findByRole("button", { name: "Save query" }, { timeout: 4000 });
  await waitFor(() => expect(logIds()).toEqual(tied.map((g) => g.game_id)));
  expect(sent[1]).toMatchObject({
    request: {
      player_ids: [42],
      rank: null,
      game_ids: r.rows.map((x) => x.group!.game),
    },
    generation: r.generation,
    drill: 0,
  });
  expect(ui.container.querySelector(".log")).toHaveTextContent(
    /2 of 2 games.*BOS.*115–112/,
  );
  fireEvent.click(screen.getByRole("button", { name: "Ranked games" }));
  expect(await screen.findByText("Tied games")).toBeVisible();
  expect(ui.container).toHaveTextContent("Nov 26, 2025");
  const first = screen.getAllByRole("button", {
    name: /View games for Sam Wing/,
  })[0];
  expect(first).toHaveTextContent(/Nov 26, 2025.*@ BOS.*W 115–112/);
  const sheet = evidence(r, undefined, undefined, tied).grid;
  expect(sheet.columns[1].paired).toBe(true);
  expect(sheet.rows[0][1]).toBe("Sam Wing\n2025-11-26\n@ BOS · W 115–112");
  expect(sheet.rows[1][1]).toMatch(/2025-11-27.*@ BOS.*W 115–112/s);
  fireEvent.click(screen.getByRole("button", { name: "Back to games" }));
  expect(logIds()).toEqual(tied.map((g) => g.game_id));
  expect(sent).toHaveLength(2);
});

it("keeps the chosen tied game and opponent on its drill, with a box score", async () => {
  const r = peak(2);
  r.drill = 0;
  r.rows = [{ ...r.rows[0], value: [games[0]] }];
  const { container } = render(<GameHeadline result={r} />);
  const card = copyCard(container);
  expect(card).toHaveTextContent(
    /Sam Wing.*Tied for.*1.*14 PTS.*Sam Wing scored 14 points in a win against BOS on Nov 27, 2025/,
  );
  expect(card).not.toHaveTextContent("0022500137");
  expect(container.querySelector("img[data-team=ATL]")).toBeInTheDocument();
});

it("uses the confirmed player and tie size across pages without inferring a latest game from a prefix", () => {
  const r = peak(4);
  r.rows = r.rows.slice(0, 2);
  r.page_size = 2;
  r.has_more = true;
  const { container } = render(<GameHeadline result={r} />);
  expect(container.querySelector(".singleHero")).toHaveTextContent(
    /Sam Wing.*High.*4 tied.*14 PTS/,
  );
  expect(container).toHaveTextContent(
    "Sam Wing scored 14 points in each of 4 games.",
  );
  expect(container).not.toHaveTextContent(/Latest|Nov 27/);
  expect(container.querySelectorAll("h2")).toHaveLength(1);
  expect(container.querySelector("img[data-team]")).toBeNull();
});

function openTie() {
  const r = peak(2);
  r.request.steps = [{ stat: "minutes", min_value: 20 }];
  r.complete = false;
  r.display_complete = false;
  r.rank_complete = false;
  r.membership_complete = false;
  r.possible_entrants = ["Sam Wing · 0022500001"];
  r.excluded = 3;
  for (const row of r.rows)
    row.evidence = {
      sample_complete: true,
      eligibility_complete: true,
      membership_complete: true,
      position_complete: true,
      ties_complete: false,
      verified_rank: 1,
      verified_tied: 2,
      uncertain_measures: [],
      rank_range: null,
      value_ranges: {},
    };
  return r;
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "distinguishes confirmed high from possible additional ties in %s",
  (style) => {
    const r = openTie();
    const { container } = render(<GameHeadline result={r} style={style} />);
    for (const el of [container, copyCard(container)]) {
      expect(el.querySelector(".singleHero")).toHaveTextContent(
        /Sam Wing.*High.*2 confirmed.*14 PTS/,
      );
      expect(el).toHaveTextContent(/20.*3 games.*may tie/i);
      expect(el).not.toHaveTextContent(
        /0022500001|2 tied|membership is secure|Latest/,
      );
      if (style === "Classic")
        expect(el).toHaveTextContent(
          "Sam Wing scored 14 points in 2 confirmed games.",
        );
    }
  },
);
it.each([
  "position_complete",
  "sample_complete",
  "eligibility_complete",
  "membership_complete",
] as const)("refuses a definite top performance when %s is missing", (k) => {
  const r = openTie();
  r.rows[1].evidence![k] = false;
  const { container } = render(<GameHeadline result={r} />);
  expect(container.querySelector(".singleHero")).toBeNull();
  expect(container).not.toHaveTextContent(/Sam Wing scored/);
});

it("keeps both teams and the inherited rank on a combined game drill", () => {
  const r = peak();
  r.request = {
    ...r.request,
    subject: "team",
    metric: "combined_pts",
    calculation: "high",
    group_by: "game",
    team_ids: [],
    player_ids: [],
    limit: null,
  };
  r.drill = 7;
  r.unit = "combined points";
  r.group_count = 18;
  const row = r.rows[0];
  const game = games[0];
  const opposing = {
    ...game,
    team_id: 2,
    opponent_team_id: 1,
    team_abbr: "BOS",
    opponent_team_abbr: "ATL",
    venue: "home" as const,
    wl: "L" as const,
    pts: 112,
    stats: { pts: 112, team_pts: 112, opp_pts: 115, combined_pts: 227 },
    player_id: null,
    player_name: null,
  };
  Object.assign(row, {
    group: { game: game.game_id },
    game_ids: [game.game_id, game.game_id],
    label: game.game_id,
    player_id: null,
    player_name: null,
    team_abbrs: ["ATL", "BOS"],
    rank: 7,
    tied: 2,
    value: [
      {
        ...game,
        player_id: null,
        player_name: null,
        pts: 115,
        stats: { ...game.stats, pts: 115, combined_pts: 227 },
      },
      opposing,
    ],
    answer_value: 227,
  });
  Object.assign(row.sample, { performances: 2, losses: 1, total: 227 });
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const el of [container, copyCard(container)]) {
    expect(el).toHaveTextContent(
      /ATL vs BOS.*Tied for #7.*227.*ATL beat BOS 115–112 on Nov 27, 2025/,
    );
    expect(el).not.toHaveTextContent(/0022500137|Rank 1/);
  }
  const pair = row.value;
  if (!Array.isArray(pair)) throw new Error("Missing box lines");
  const graphic = evidence(r);
  expect(
    graphic.grid.columns.filter((c) => c.featured).map((c) => c.name),
  ).toEqual(["PTS"]);
  expect(graphic.grid.rows.map((line) => line[3])).toEqual(["115", "112"]);
  expect(graphic.wording).toMatch(/Tied for #7.*ATL.*BOS.*227/);
  const display = render(<SupportingGames result={r} games={pair} />);
  expect(
    screen.getAllByRole("button", { name: /Full box score/ }),
  ).toHaveLength(1);
  expect(display.container).toHaveTextContent(/Team.*PTS.*ATL.*115.*BOS.*112/);
  expect(display.container).not.toHaveTextContent(/COMBINED_PTS|227/);
  const box = render(<GameScore result={r} g={pair[0]} teams={[]} />);
  expect(box.container.querySelector(".gameReason")).toHaveTextContent(
    /ATL.*BOS.*227 combined points/,
  );
  opposing.opponent_team_id = 3;
  expect(
    evidence(r).grid.columns.find((c) => c.name === "PTS")?.featured,
  ).toBeFalsy();
  rerender(<GameHeadline result={{ ...r }} />);
  expect(container).not.toHaveTextContent(/beat BOS|combined for 227/);
});

it.each([
  ["W", 12, "won"],
  ["L", -9, "lost"],
] as const)(
  "describes a signed margin as a %s without a negative loss",
  (outcome, v, verb) => {
    const r = peak();
    r.unit = "Margin";
    r.request.metric = "margin";
    r.request.rank = v < 0 ? "asc" : "desc";
    const row = r.rows[0];
    row.value = row.answer_value = v;
    row.sample.wins = +(outcome === "W");
    row.sample.losses = +(outcome === "L");
    const { container } = render(<GameHeadline result={r} />);
    expect(container).toHaveTextContent(
      "Sam Wing’s team " + verb + " by " + Math.abs(v) + " points",
    );
  },
);

it.each(["IDs and box lines", "box lines alone"])(
  "pages long ties by newest verified IDs, validating the continuation against the original ranking (%s)",
  async (changed) => {
    const r = peak();
    const sample = r.rows[0];
    r.group_count = 51;
    const entries = Array.from({ length: 51 }, (_, i) => ({
      ...games[0],
      game_id: String(22500137 - i).padStart(10, "0"),
      game_date: new Date(Date.UTC(2025, 11, 24 - i))
        .toISOString()
        .slice(0, 10),
    }));
    r.rows = entries
      .map((g) => ({
        ...sample,
        tied: 51,
        game_ids: [g.game_id],
        group: { player: 42, game: g.game_id },
        sample: {
          ...sample.sample,
          start_date: g.game_date,
          end_date: g.game_date,
        },
      }))
      .reverse();
    const target = tiedGames(r);
    expect(target?.total).toBe(51);
    const requests: string[][] = [];
    let wrong = false;
    vi.stubGlobal("fetch", async (_url: string, init: RequestInit) => {
      const page = JSON.parse(String(init.body)),
        ids = page.request.game_ids;
      requests.push(ids);
      const matched = entries.filter((g) => ids.includes(g.game_id));
      if (wrong) matched[0] = entries[0];
      return Response.json({
        ok: true,
        result: {
          ...r,
          ...page,
          group_count: 1,
          rows: [
            {
              ...sample,
              rank: null,
              tied: null,
              group: { player: 42 },
              value: matched,
              game_ids:
                changed === "box lines alone"
                  ? ids
                  : matched.map((g) => g.game_id),
              sample: {
                ...sample.sample,
                games: ids.length,
                performances: ids.length,
                wins: ids.length,
                start_date: matched.at(-1)!.game_date,
                end_date: matched[0].game_date,
              },
            },
          ],
        },
      });
    });
    const signal = new AbortController().signal;
    const first = await readTiedGames(target!, signal, [], undefined, () => 50);
    expect(first).toEqual(entries.slice(0, 50));
    expect(requests[0]).toEqual(first.map((g) => g.game_id));
    wrong = true;
    await expect(readTiedGames(target!, signal, first)).rejects.toMatchObject({
      code: "generation_changed",
    });
    wrong = false;
    expect(await readTiedGames(target!, signal, first)).toEqual(entries);
    expect(requests.map((x) => x.length)).toEqual([50, 1, 1]);
  },
);

it("offers only confirmed game IDs for a named mark with further possible ties", () => {
  const r = openTie();
  expect(tiedGames(r)?.total).toBe(2);
  const grid = evidence(r, undefined, undefined, games).grid;
  expect(grid.columns.map((c) => c.name)).toEqual(["#", "Game", "PTS"]);
  expect(grid.rows[0]).toEqual([
    "1 · Tie uncertain",
    expect.stringContaining("@ BOS · W 115–112"),
    "14",
  ]);
  r.rows[0].evidence!.position_complete = false;
  expect(tiedGames(r)).toBeUndefined();
});

it("keeps the date and uncertainty of a verified game selected from an open tie", () => {
  const r = openTie();
  r.drill = 0;
  r.rows = r.rows.slice(0, 1);
  r.rows[0].value = [games[0]];
  const { container, rerender } = render(<GameHeadline result={r} />);
  for (const el of [container, copyCard(container)]) {
    expect(el.querySelector(".singleHero")).toHaveTextContent(
      /Sam Wing.*Tied for #1.*14 PTS/,
    );
    expect(el).toHaveTextContent(
      "Sam Wing scored 14 points in a win against BOS on Nov 27, 2025.",
    );
    expect(el).toHaveTextContent(/3 games.*may tie/);
  }
  expect(tiedGames(r)).toBeUndefined();
  for (const invalid of [{ pts: 2 }, { game_id: "0022500001" }]) {
    r.rows[0].value = [{ ...games[0], ...invalid }];
    rerender(<GameHeadline result={{ ...r }} />);
    expect(container.querySelector(".singleHero")).toBeNull();
  }
});

it("shows ranking pagination only while the ranking itself is visible", () => {
  const r = peak(4);
  r.rows = r.rows.slice(0, 2);
  r.page_size = 2;
  r.has_more = true;
  const page = vi.fn();
  const view = (hidden: boolean) => (
    <GameAnswer
      result={r}
      hideTable={hidden}
      tools={() => null}
      onPage={page}
      onOpen={vi.fn()}
    />
  );
  const { rerender } = render(view(true));
  const pages = () =>
    screen.queryByRole("navigation", { name: "Result pages" });
  expect(pages()).toBeNull();
  rerender(view(false));
  expect(pages()).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(page).toHaveBeenCalledWith(expect.objectContaining({ offset: 2 }));
  r.offset = 2;
  r.has_more = false;
  rerender(view(true));
  expect(pages()).toBeNull();
});
