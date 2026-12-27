import { fireEvent, screen, waitFor, render } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { answer, games, open } from "./singleFixture";
import { loadGames } from "../components/explore/logs";
import { GameHeadline } from "../components/results/patterns/GameAnswer";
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
  expect(ui.container).toHaveTextContent(/Nov 27, 2025.*Nov 26, 2025/);
  expect(logIds()).toEqual([]);
  expect(sent).toHaveLength(1);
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
