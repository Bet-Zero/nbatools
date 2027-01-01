import * as logs from "./logs";
import Research from "./Research";
import { report } from "../../lib/resultExport";
import AnswerChart from "./AnswerChart";
import { expect, it, vi } from "vitest";
import { render, fireEvent, within } from "@testing-library/react";
import { pair } from "../../test/answerSamples";
import { ranking } from "../../test/rankSamples";
import { answerFor } from "./answer";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
const fixture = {
  season: "2025-26",
  game_date: "2025-12-05",
  team_abbr: "MIA",
  opponent_team_abbr: "ORL",
  team_id: 1610612748,
  opponent_team_id: 1610612753,
  wl: "L" as const,
};
function extremes(low = false) {
  const { game } = pair();
  delete game.request.period;
  game.request.calculation = low ? "low" : "high";
  game.unit = "PTS";
  for (const [i, x] of game.rows.entries()) {
    x.game_ids = x.game_ids.map((id) => id.padStart(10, "0"));
    x.value = x.answer_value = (low ? 8 : 35) + i * 5;
    x.performance = {
      ...fixture,
      game_id: x.game_ids[3],
      index: 3,
      matches: 1 + i,
      calculation: game.request.calculation,
      metric: "pts",
      value: x.value,
      player_id: x.player_id,
      player_name: x.player_name,
    };
  }
  return game;
}
it.each(["Classic", "Minimal", "Comparison", "Context"])(
  "attaches the actual highs or lows and tie count to two names and the copy in %s",
  (style) => {
    for (const low of [false, true]) {
      const r = extremes(low);
      r.rows.reverse();
      const a = answerFor(r);
      expect(a.layout).toBe("subjects");
      expect(a.gaps.get("primary")?.delta).toBe(-5);
      const chart = render(<AnswerChart answer={a} />).container;
      expect(chart.querySelector("h3")).toHaveTextContent(
        low ? /single-game lows/i : /single-game highs/i,
      );
      expect(chart.querySelector(".chartTicks")).toHaveTextContent(
        low ? "Low PTS" : "High PTS",
      );
      const el = render(<GameHeadline result={r} style={style} />).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent(low ? /game low/i : /game high/i);
        expect(card).toHaveTextContent(
          low
            ? /North Park.*8 PTS.*East Lake.*13 PTS/
            : /North Park.*35 PTS.*East Lake.*40 PTS/,
        );
        expect(card).toHaveTextContent(/Dec 5, 2025/);
        expect(card).toHaveTextContent(/ORL/);
        expect(card).toHaveTextContent(
          low
            ? /One of 2 games tied for the low/
            : /One of 2 games tied for the high/,
        );
        expect(card).not.toHaveTextContent(/averaged|game_id|00001/);
      }
      expect(evidence(r, undefined, undefined, undefined, a).wording).toMatch(
        low ? /low/i : /high/i,
      );
    }
  },
);
it("retains valid highs but never attaches a mismatched game log", () => {
  for (const change of [
    { player_id: 31 },
    { team_id: 1610612753 },
    { index: 0 },
    { game_date: "2025-02-01" },
    { game_id: "9" },
    { value: 33 },
    { metric: "reb" },
    { matches: 9 },
    { season: "2013-14" },
    { calculation: "low" as const },
  ]) {
    const r = extremes();
    delete r.rows[1].performance;
    Object.assign(r.rows[0].performance!, change);
    const el = render(<GameHeadline result={r} />).container;
    expect(el).toHaveTextContent(/35 PTS.*40 PTS/);
    expect(el).not.toHaveTextContent(/ORL|Dec 5, 2025/);
  }
});
it("uses the same date, opponent and outcome on direct and named game rankings", () => {
  for (const r of ranking("game")) {
    const [x] = r.rows;
    x.performance = {
      ...fixture,
      game_date: "2025-12-03",
      game_id: "0022500060",
    };
    const el = render(
      "view" in r ? (
        <StudyHeadline result={r} wording="" />
      ) : (
        <GameHeadline result={r} />
      ),
    ).container;
    expect(el).toHaveTextContent(/48 PTS.*loss.*ORL.*Dec 3, 2025/i);
    expect(report(r, "csv")).toMatch(/"performance_opponent_team_abbr"/);
    expect(report(r, "txt")).toMatch(
      /performance[ _]opponent[ _]team[ _]abbr.*ORL/i,
    );
  }
});

function personal() {
  const r = extremes(true);
  r.request.player_ids = [2];
  r.group_count = 1;
  r.rows = r.rows.slice(1);
  r.request.steps = [{ stat: "minutes", min_value: 30 }, { wl: "W" }];
  r.rows[0].performance!.wl = "W";
  return r;
}
it.each(["Classic", "Comparison", "Minimal", "Context"])(
  "keeps the mark, tied games and ordered sample without season totals • %s",
  (style) => {
    const r = personal();
    const el = render(<GameHeadline result={r} style={style} />).container;
    for (const node of [el, copyCard(el)]) {
      expect(node).toHaveTextContent(/Single-game low.*13 PTS/i);
      expect(node).toHaveTextContent(/4 games/);
      expect(node).toHaveTextContent(/Dec 5, 2025/);
      expect(node).toHaveTextContent(/ORL/);
      expect(node).toHaveTextContent(/2 games|twice/);
      expect(node).toHaveTextContent(/30\+ MIN.*Wins/);
      expect(node).not.toHaveTextContent(/Totals|2025-12-05|2025-26/);
    }
    const e = evidence(r, undefined, undefined, undefined, answerFor(r));
    expect(e.wording).toMatch(/East Lake.*low.*13 PTS.*ORL.*30\+ MIN.*Wins/);
  },
);
it("identifies games omitted from the sample and avoids inventing a date without a verified game", () => {
  const r = personal();
  r.complete = false;
  r.excluded = 2;
  delete r.rows[0].performance;
  const el = render(<GameHeadline result={r} />).container;
  expect(el).toHaveTextContent(/13 PTS/);
  expect(el).toHaveTextContent(/verified games|confirmed games/i);
  expect(el).toHaveTextContent(/2 unresolved/);
  expect(el).not.toHaveTextContent(/ORL|Dec 5/);
});

it("keeps confirmed game examples for highs and lows without upgrading a partial sample to a comparison", () => {
  for (const low of [false, true]) {
    const r = extremes(low);
    for (const row of r.rows) delete row.evidence;
    r.request.steps = [{ stat: "minutes", min_value: 27 }];
    r.complete = false;
    r.excluded = 2;
    const a = answerFor(r);
    expect(a.layout).toBe("provisional");
    expect(a.gaps.size).toBe(0);
    const el = render(<GameHeadline result={r} style="Comparison" />).container;
    for (const c of [el, copyCard(el)]) {
      expect(c).toHaveTextContent(/confirmed games only/i);
      expect(c).toHaveTextContent(low ? /8.*13 PTS/ : /35.*40 PTS/);
      expect(c).toHaveTextContent(/27\+ MIN/);
      expect(c).toHaveTextContent(/Dec 5, 2025.*Loss vs ORL/);
      expect(c).not.toHaveTextContent(/more than|higher|lower|led|fewer than/i);
    }
  }
});

it("uses the per-game extreme title only once on a ranked axis", () => {
  const [r] = ranking("game");
  r.request.calculation = "high";
  const a = answerFor(r);
  expect(a.ranking?.entry?.titles.get("primary")).toBe("High PTS");
  const ticks = render(<AnswerChart answer={a} />).container.querySelector(
    ".chartTicks",
  );
  expect(ticks).toHaveTextContent("High PTS");
  expect(ticks).not.toHaveTextContent("High High");
});

function gameHighs(dimension: "outcome" | "venue") {
  const [r] = ranking("game");
  r.request.calculation = "high";
  r.request.group_by = ["game", dimension];
  for (const x of r.rows) {
    x.group = {
      game: x.game_ids[0],
      [dimension]: dimension === "outcome" ? "L" : "away",
    };
    x.venue = dimension === "venue" ? "away" : null;
    x.performance = {
      ...fixture,
      game_id: x.game_ids[0],
      game_date: x.sample.start_date!,
      player_id: x.player_id!,
      player_name: x.player_name!,
      matches: 1,
      index: 1,
      calculation: "high",
      metric: "pts",
      value: Number(x.value),
    };
    x.game_ids.push(x.game_ids[0]);
    x.sample.performances = 2;
    x.sample.players = 2;
    x.sample.losses = 1;
    x.sample.wins = 0;
    x.player_id = null;
    x.player_name = null;
  }
  return r;
}
it.each(["venue", "outcome"] as const)(
  "attributes the high in a game × %s group to its performer and identifies the subgroup",
  (dimension) => {
    const r = gameHighs(dimension);
    const a = answerFor(r);
    expect(a.layout).toBe("ranking");
    const card = render(<GameHeadline result={r} />).container;
    for (const target of [
      card,
      copyCard(card),
      render(<AnswerChart answer={a} />).container,
    ]) {
      expect(target).toHaveTextContent(/Pat Moss/);
      expect(target).toHaveTextContent(/48/);
      expect(target).toHaveTextContent(
        dimension === "venue" ? /road/i : /loss/i,
      );
      expect(target).toHaveTextContent(/ORL/);
      expect(target).not.toHaveTextContent(/00225000/);
    }
    expect(a.ranking?.entry?.identify(r.rows[0])?.label).toMatch(
      /Pat Moss.*ORL.*Dec 3/,
    );
  },
);
it("does not credit a group high on contradictory, duplicate or absent performance evidence", () => {
  for (const kind of ["missing", "outcome", "repeated", "venue"]) {
    const r = gameHighs(kind === "venue" ? "venue" : "outcome");
    const x = r.rows[0];
    if (kind === "missing") delete x.performance;
    if (kind === "repeated") r.rows[1] = { ...x };
    if (kind === "outcome") x.performance!.wl = "W";
    if (kind === "venue") x.venue = "home";
    expect(answerFor(r).ranking).toBeUndefined();
    if (kind !== "repeated") expect(report(r, "csv")).not.toContain("Pat Moss");
  }
});

it("keeps the verified mark and its subgroup without promoting a provisional order", () => {
  const r = gameHighs("venue");
  r.request.group_by = ["player", "venue"];
  r.complete = false;
  r.excluded = 5;
  delete r.rank_complete;
  for (const row of r.rows) {
    row.player_id = row.performance!.player_id!;
    row.player_name = row.performance!.player_name!;
    row.group = { player: row.player_id, venue: "away" };
    row.sample.games = 2;
    row.sample.players = 1;
    row.sample.losses = 2;
    row.game_ids[0] = "0022500050";
    delete row.evidence;
  }
  const a = answerFor(r);
  expect(a.layout).toBe("ranking");
  expect(a.ranking?.chart).toBeUndefined();
  const el = render(<GameHeadline result={r} />).container;
  for (const card of [el, copyCard(el)]) {
    expect(card).toHaveTextContent(/Pat Moss.*48 PTS/);
    expect(card).toHaveTextContent(/Road/);
    expect(card).toHaveTextContent(/ORL/);
    expect(card).toHaveTextContent(/unconfirmed|provisional|may change/i);
    expect(card).not.toHaveTextContent(/confirmed leader|rank #1/i);
  }
  r.rows[1].rank = 1;
  expect(answerFor(r).ranking).toBeUndefined();
});

function browserRows(r: ReturnType<typeof pair>["game"]) {
  const onOpen = vi.fn();
  const { container } = render(
    <Research
      result={r}
      wording=""
      steps={[]}
      onOpen={onOpen}
      onPage={vi.fn()}
      ask={vi.fn()}
      apply={vi.fn()}
      edit={vi.fn()}
      save={vi.fn()}
      bookmarked={false}
      manage={null}
    />,
  );
  const table = container.querySelector("table")!;
  const first = () => table.querySelector("tbody tr")!;
  const open = () => fireEvent.click(first().querySelector("button")!);
  return { container, onOpen, table, first, open };
}
it.each([true, false])(
  "orders the visible game count and original drills together (explicit games %s)",
  (explicit) => {
    const r = pair().game;
    r.request.analysis = {
      version: "1",
      measures: explicit ? ["avg_pts", "games"] : ["avg_pts"],
      minimums: [],
      having: [],
      within: [],
    };
    r.request.player_ids = [2, 9];
    delete r.request.period;
    r.unit = "PPG";
    r.page_size = 20;
    r.rows.reverse();
    for (const row of r.rows) {
      row.values = {
        avg_pts: Number(row.value),
        ...(explicit ? { games: row.sample.games } : {}),
      };
      row.rate_inputs = {};
      row.missing = [];
    }
    const read = vi.fn<ReturnType<typeof logs.logReader>>(
      () => new Promise<never>(() => {}),
    );
    const reader = vi.spyOn(logs, "logReader").mockReturnValue(read);
    try {
      const { table, first, open } = browserRows(r);
      const gp = within(table.querySelector("thead")!).getByRole("button", {
        name: /GP|Games/i,
      });
      expect(first()).toHaveTextContent("East Lake");
      fireEvent.click(gp);
      expect(first()).toHaveTextContent("North Park");
      fireEvent.click(gp);
      expect(first()).toHaveTextContent("East Lake");
      fireEvent.click(gp);
      open();
      expect(read.mock.calls[0]?.at(0)).toMatchObject({
        drill: 1,
        row: r.rows[1],
      });
      expect(JSON.parse(report(r, "json")).result.rows[0].player_name).toBe(
        "East Lake",
      );
    } finally {
      reader.mockRestore();
    }
  },
);

it("sorts and finds the visible performer without changing the game’s drill", () => {
  const r = gameHighs("venue");
  r.group_count = 2;
  r.has_more = false;
  const { table, container, first } = browserRows(r);
  const byName = within(table.querySelector("thead")!).getByRole("button", {
    name: /Player.*Game/i,
  });
  expect(first()).toHaveTextContent("Pat Moss");
  fireEvent.click(byName);
  expect(first()).toHaveTextContent("Bonnie Foil");
  expect(first()).toHaveTextContent("Road");
  const locate = within(container).getByRole("searchbox", {
    name: "Find in results",
  });
  fireEvent.change(locate, { target: { value: "Pat Moss" } });
  fireEvent.submit(locate.closest("form")!);
  expect(container).not.toHaveTextContent("No matches within these results");
  expect(container).toHaveTextContent(/1 (of 1|match)/i);
});
it.each(["high", "low"] as const)(
  "keeps the credited game %s and verified order in flat exports when the order is provisional",
  (calc) => {
    const r = gameHighs("venue");
    if (calc === "low") {
      r.request.calculation = calc;
      r.request.rank = "asc";
    }
    r.complete = false;
    delete r.rank_complete;
    r.excluded = 5;
    for (const x of r.rows) {
      x.performance!.calculation = calc;
      delete x.evidence;
    }
    const csv = report(r, "csv"),
      plain = report(r, "txt");
    for (const f of [csv, plain]) {
      expect(f).toContain("Pat Moss");
      expect(f).toContain("Bonnie Foil");
      expect(f).toMatch(/performance[ _]game[ _]id/);
      expect(f).toContain("ORL");
    }
    expect(plain).toMatch(/verified position 1/);
    expect(plain).toMatch(/position status Uncertain/);
    expect(plain).toMatch(/performance value 48/);
    expect(plain).toMatch(/performance index 1/);
    expect(plain).toContain("performance calculation " + calc);
    expect(csv.split("\r\n")[0]).not.toContain('"rank"');
    expect(JSON.parse(report(r, "json")).result.rows[0].performance).toEqual(
      r.rows[0].performance,
    );
  },
);
