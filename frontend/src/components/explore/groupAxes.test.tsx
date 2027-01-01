import { games } from "../../test/singleFixture";
import { inGroup } from "./appearance";
import { render } from "@testing-library/react";
import { it, expect } from "vitest";
import { solo } from "../../test/answerSamples";
import { answerFor } from "./answer";
import { copyCard } from "./snapshot";
import { GameHeadline } from "../results/patterns/GameAnswer";
import { evidence } from "./evidence";
import StudyHeadline from "./StudyHeadline";
import AnswerChart from "./AnswerChart";
import { orderedGroups } from "../../lib/groupDisplay";
import { studyTarget } from "./studyGames";

function conditions(withTeammate = false) {
  const { game, study, s } = solo(false, false);
  s.by = ["venue", "player", "outcome"];
  study.stages[0].keys = s.by;
  game.request.group_by = withTeammate
    ? "player_venue"
    : ["player", "venue", "outcome"];
  if (withTeammate) {
    game.request.split_by_player = 12;
    game.identities = { players: [{ id: 12, name: "Ocean Sky" }], teams: [] };
  }
  game.group_count = study.group_count = study.stages[0].groups = 4;
  const inputs = [
    ["away", "W", "without"],
    ["home", "L", "with"],
    ["home", "W", "without"],
    ["away", "L", "with"],
  ];
  game.rows = inputs.map(([venue, outcome, presence], i) => ({
    ...structuredClone(game.rows[0]),
    label: "Bad label",
    group: { player: 9, venue, ...(withTeammate ? { presence } : { outcome }) },
    value: 10 + i,
    answer_value: 10 + i,
    game_ids: Array.from({ length: 8 }, (_, j) => i + "." + j),
  }));
  study.rows = inputs
    .map(([venue, outcome], i) => ({
      ...structuredClone(study.rows[0]),
      keys: { player: 9, venue, outcome },
      labels: { player: "North Park", venue: "x", outcome: "y" },
      values: { ...study.rows[0].values, avg_pts: 10 + i },
    }))
    .reverse();
  return { game, study, s };
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps venue and outcome together without inventing a winner on %s",
  (style) => {
    const { game, study } = conditions();
    for (const r of [game, study]) {
      const a = answerFor(r);
      const card = render(
        "view" in r ? (
          <StudyHeadline result={study} style={style} wording="Study" />
        ) : (
          <GameHeadline result={game} style={style} answer={a} />
        ),
      ).container;
      for (const el of [card, copyCard(card)]) {
        expect(el).toHaveTextContent("North Park");
        expect(el).toHaveTextContent("2025–26");
        expect(el).toHaveTextContent(/Home.*Wins.*12\.0/i);
        expect(el).toHaveTextContent(/Road.*Losses.*13\.0/i);
        expect(el).toHaveTextContent("PPG");
        expect(el).not.toHaveTextContent(
          /Bad label|higher|leading|averaged.*more|4 groups|unavailable/i,
        );
      }
      expect(a.gaps.size).toBe(0);
      const chart = render(<AnswerChart answer={a} />).container;
      expect(chart).toHaveTextContent(/Road.*Wins.*10\.0/);
      const grid = evidence(r, undefined, undefined, undefined, a).grid;
      expect(grid.rows.map((row) => row[0])).toEqual(
        r === game
          ? ["Road · Wins", "Home · Losses", "Home · Wins", "Road · Losses"]
          : ["Road · Losses", "Home · Wins", "Home · Losses", "Road · Wins"],
      );
      const away = a.field!.points.find((p) => p.label === "Road · Wins")!.x;
      expect(away.drill).toBe(r === game ? 0 : 3);
      if ("view" in r)
        expect(studyTarget(a, away, "Road · Wins")?.drill).toBe(3);
    }
  },
);
it("keeps the actual teammate in venue samples even after a table sort", () => {
  const { game } = conditions(true);
  const a = answerFor(game);
  expect(a.purpose).toBe("breakdown");
  const el = render(
    <GameHeadline result={game} style="Classic" answer={a} />,
  ).container;
  expect(el).toHaveTextContent("Ocean Sky");
  expect(el).toHaveTextContent(/Road.*With.*13\.0/);
  expect(a.field?.names.get(0)).toBe("Road · Without Ocean Sky");
  const desc = orderedGroups(game, {
    column: "value",
    label: "PPG",
    ascending: false,
  });
  const e = evidence(desc, undefined, undefined, undefined, a);
  expect(e.grid.rows[0]).toEqual(
    expect.arrayContaining(["Road · With Ocean Sky", "13.0"]),
  );
  expect(e.wording).toContain("Ocean Sky");
  expect(e.grid.rows).toHaveLength(4);
  expect(a.gaps.size).toBe(0);
});

it("declines unsupported key combinations and refuses repeated or uncertain samples", () => {
  const { game, study, s } = conditions();
  const [x, y] = game.rows;
  x.group = { ...y.group };
  expect(answerFor(game).field).toBeUndefined();
  x.group = { player: 9, outcome: "L", venue: "outside" };
  expect(answerFor(game).field).toBeUndefined();
  expect(
    answerFor({ ...study, membership_complete: false }).field,
  ).toBeUndefined();
  s.by = ["venue", "player", "opponent"];
  expect(answerFor(study).field).toBeUndefined();
});

it("keeps a start separate from a bench credit even in the same game", () => {
  const g = { ...games[0], stats: { ...games[0].stats, role: "bench" } };
  expect(inGroup(g, undefined, { venue: "away", role: "bench" })).toBe(true);
  expect(inGroup(g, undefined, { venue: "away", role: "starter" })).toBe(false);
  expect(inGroup(games[0], undefined, { venue: "away", role: "bench" })).toBe(
    false,
  );
});

it("checks supplied participation on the requested side, including players appearing for the other club", () => {
  const g = games[0];
  const p = {
    player_id: 22,
    player_name: "Jean Sky",
    side: "team" as const,
    participation: "did_not_play" as const,
    appearance_team_abbr: g.opponent_team_abbr,
    stats: {},
  };
  const test = (presence: string, participants: typeof g.participants) =>
    inGroup({ ...g, participants }, undefined, { venue: "away", presence }, 22);
  expect(test("without", [p])).toBe(true);
  expect(test("with", [p])).toBe(false);
  expect(test("without", [{ ...p, participation: "unknown" }])).toBe(false);
  expect(test("without", [{ ...p, side: "opponent" }])).toBe(false);
  expect(test("without", [{ ...p, player_id: 11 }])).toBe(false);
  expect(test("without", [p, p])).toBe(false);
  const played = {
    ...p,
    participation: "played" as const,
    appearance_team_abbr: g.team_abbr,
  };
  expect(test("with", [played])).toBe(true);
  expect(test("without", [played])).toBe(false);
  expect(
    test("with", [{ ...played, appearance_team_abbr: g.opponent_team_abbr }]),
  ).toBe(false);
});

it("starts the evidence and its graphic in card order, retaining the source drill and any subsequent sort", () => {
  const { game, study } = conditions();
  for (const r of [game, study]) {
    const a = answerFor(r);
    const projected = orderedGroups(r, undefined, a.tableOrder);
    const ids = a.field!.points.map((p) => p.x.drill);
    expect(projected.rows.map((x) => a.locate(x)?.drill)).toEqual(ids);
    expect(
      evidence(projected, undefined, undefined, undefined, a).grid.rows.map(
        (row) => row[0],
      ),
    ).toEqual(["Home · Wins", "Home · Losses", "Road · Wins", "Road · Losses"]);
    expect(r.rows.every((x) => x.drill_index == null)).toBe(true);
    const another = structuredClone(r);
    expect(orderedGroups(another, undefined, a.tableOrder)).toBe(another);
    if ("view" in r) {
      const ranked = { ...r, order_by: "avg_pts" };
      const plan = answerFor(ranked);
      expect(orderedGroups(ranked, undefined, plan.tableOrder)).toBe(ranked);
    } else {
      const user = orderedGroups(
        r,
        { column: "value", label: "PPG", ascending: true },
        a.tableOrder,
      );
      expect(user.rows.map((x) => a.locate(x)?.drill)).toEqual([0, 1, 2, 3]);
    }
  }
});

it.each(["month", "opponent", "season"] as const)(
  "keeps each observed %s with the requested teammate and original drill",
  (key) => {
    const { game } = conditions(true);
    game.request.group_by = ["player", key];
    const id =
      key === "month"
        ? ["2025-12", "2025-11", "2025-11", "2025-12"]
        : key === "season"
          ? ["2025-26", "2024-25", "2024-25", "2025-26"]
          : [1610612748, 1610612738, 1610612738, 1610612748];
    if (key === "season") {
      game.request.season = "2024-25";
      game.request.end_season = "2025-26";
    }
    game.rows.forEach((row, i) => {
      const month =
        key === "month"
          ? String(id[i])
          : key === "season"
            ? String(id[i]).slice(0, 4) + "-12"
            : "2025-11";
      row.group = { player: 9, [key]: id[i], presence: row.group!.presence };
      row.sample = {
        ...row.sample,
        start_date: month + "-01",
        end_date: month + "-22",
      };
    });
    const a = answerFor(game);
    const first =
      key === "opponent" ? "BOS" : key === "season" ? "2024–25" : "Nov 2025";
    expect(a.field?.names.get(1)).toBe(first + " · With Ocean Sky");
    expect(a.field?.points.map((p) => p.x.drill)).toEqual([1, 2, 3, 0]);
    for (const style of ["Classic", "Comparison", "Minimal", "Context"]) {
      const el = render(
        <GameHeadline result={game} style={style} answer={a} />,
      ).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent("Ocean Sky");
        expect(card).toHaveTextContent(first);
        expect(card).toHaveTextContent(/With.*11\.0.*Without.*12\.0/);
        expect(card).not.toHaveTextContent(
          /most|gap|\b12\b players|highest|groups/,
        );
      }
    }
    const table = evidence(game, undefined, undefined, undefined, a).grid;
    expect(table.rows[1][0]).toBe(first + " · With Ocean Sky");
    expect(a.gaps.size).toBe(0);
    game.rows[2].group!.presence = "with";
    expect(answerFor(game).field).toBeUndefined();
  },
);

it("shows both sides of a real sample instead of four single-sided months", () => {
  const { game } = conditions(true);
  game.request.group_by = ["player", "month"];
  game.rows = [7, 9, 10, 11, 11].map((m, i) => {
    const month = "2025-" + String(m).padStart(2, "0");
    return {
      ...game.rows[1],
      group: { player: 9, month, presence: i === 4 ? "without" : "with" },
      sample: {
        ...game.rows[1].sample,
        start_date: month + "-02",
        end_date: month + "-26",
      },
      game_ids: Array.from({ length: 8 }, (_, k) => i + "." + k),
    };
  });

  game.group_count = game.rows.length;
  const a = answerFor(game);
  const el = render(
    <GameHeadline result={game} style="Classic" answer={a} />,
  ).container;
  expect(el).toHaveTextContent(/Nov 2025.*With.*Nov 2025.*Without/);
  expect(el).toHaveTextContent("No result for Aug");
  expect(el).toHaveTextContent(/2 of 5/);
  expect(el).toHaveTextContent(/same game/i);
  expect(el).not.toHaveTextContent(/shared.*minutes/i);
  expect(
    evidence(game, undefined, undefined, undefined, a).grid.rows,
  ).toHaveLength(5);
});
it("accepts a common team proof on a partial page with a null player field", () => {
  const { game } = conditions(true);
  const id = 1610612752;
  const proof = {
    team_id: id,
    team_abbr: "NYK",
    first_season: "2025-26",
    last_season: "2025-26",
  };
  game.request = {
    ...game.request,
    group_by: ["team", "opponent"],
    subject: "team",
    player_ids: [],
    team_ids: [id],
  };
  game.group_club = { ...proof, subject: "team", id };
  game.rows = game.rows.map((r, i) => ({
    ...r,
    player_id: null,
    player_name: null,
    team_id: id,
    club: proof,
    group: {
      team: id,
      opponent: i < 2 ? 1610612738 : 1610612748,
      presence: r.group!.presence,
    },
  }));
  game.group_count = 13;
  game.has_more = true;
  expect(answerFor(game).groupIdentity).toMatchObject({
    team: "NYK",
    teamId: id,
  });
});
it.each(["Classic", "Comparison", "Minimal", "Context"])(
  "keeps each observed teammate sample on an incomplete page without a manufactured comparison (%s)",
  (style) => {
    const { game } = conditions(true);
    game.complete = false;
    delete game.membership_complete;
    game.excluded = 1;
    for (const row of game.rows) delete row.evidence;
    const a = answerFor(game);
    expect(a.layout).toBe("listing");
    const card = render(
      <GameHeadline result={game} style={style} answer={a} />,
    ).container;
    for (const el of [card, copyCard(card)]) {
      expect(el).toHaveTextContent(/North Park/);
      expect(el).toHaveTextContent(/Partial coverage/);
      expect(el).toHaveTextContent(/With and without Ocean Sky/i);
      expect(el).toHaveTextContent(/Home.*With.*11\.0.*Home.*Without.*12\.0/);
      expect(el).not.toHaveTextContent(
        /Bad label|highest|leader|more than|fewer|gap/i,
      );
    }
    expect(a.gaps.size).toBe(0);
    const exported = evidence(game, undefined, undefined, undefined, a);
    expect(exported.grid.rows).toHaveLength(4);
    expect(exported.grid.rows[0].join(" ")).toMatch(
      /Road.*Without Ocean Sky.*10\.0/,
    );
    expect(exported.wording).toContain("Ocean Sky");
    const replay = structuredClone(game);
    replay.identities = undefined;
    expect(answerFor(replay).observed).toBeUndefined();
    replay.identities = game.identities;
    replay.rows[0].group!.presence = "with";
    expect(answerFor(replay).observed).toBeUndefined();
    replay.rows[0].group!.presence = "opponent";
    expect(answerFor(replay).observed).toBeUndefined();
  },
);

it("proves a playoff drill against the complete series key in canonical club order", () => {
  const g = {
    game_id: "ABC",
    game_date: "2024-05-01",
    wl: "W",
    venue: "home",
    pts: 100,
    ast: 25,
    reb: 42,
    team_id: 1610612745,
    opponent_team_id: 1610612744,
    team_abbr: "HOU",
    opponent_team_abbr: "GSW",
    stats: { season: "2023-24", round: "Second Round" },
  } satisfies import("../../api/search").Game;
  const series = "2023-24 · Second Round · GSW vs HOU";
  expect(inGroup(g, null, { series })).toBe(true);
  for (const k of [
    series.replace("2023-24", "2022-23"),
    series.replace("HOU", "DEN"),
    series.replace("Second", "First"),
    series.replace("GSW vs HOU", "HOU vs GSW"),
  ])
    expect(inGroup(g, null, { series: k })).toBe(false);
  expect(inGroup(g, null, { round: "Finals" })).toBe(false);
});

it.each(["round", "series"] as const)(
  "composes verified %s and teammate axes without fabricating unmatched rows",
  (key) => {
    const { game } = conditions(true);
    Object.assign(game.request, {
      group_by: ["player", key],
      season_type: "Playoffs",
    });
    game.rows = game.rows.slice(0, 3);
    game.group_count = 3;
    game.rows.forEach((x, i) => {
      const round = i === 1 ? "First Round" : "Second Round";
      x.group = {
        player: 9,
        [key]: key === "round" ? round : "2025-26 · " + round + " · BOS vs MIA",
        presence: i === 0 ? "without" : "with",
      };
      x.sample.start_date = x.sample.end_date =
        i === 1 ? "2026-04-25" : "2026-05-10";
    });
    const a = answerFor(game);
    expect(a.layout).toBe("field");
    expect(a.field!.points.map((p) => p.x.drill)).toEqual([1, 2, 0]);
    const el = render(<GameHeadline result={game} answer={a} />).container;
    for (const card of [el, copyCard(el)]) {
      expect(card).toHaveTextContent(/With and without Ocean Sky/);
      expect(card).toHaveTextContent(/First Round.*11\.0/);
      expect(card).toHaveTextContent(
        /Second Round.*With.*12\.0.*Second Round.*Without.*10\.0/,
      );
      expect(card).not.toHaveTextContent(
        /First Round[^\d]*Without|0–0|2025-26|Bad label/,
      );
    }
    if (key === "series") expect(el).toHaveTextContent("BOS vs MIA");
    game.request.season_type = "Regular Season";
    expect(answerFor(game).field).toBeUndefined();
  },
);
it("joins verified final outcomes in crossed playoff groups across a venue", () => {
  const { study, s } = conditions();
  s.season_type = "Playoffs";
  s.by = ["player", "round", "venue"];
  study.stages[0].keys = s.by;
  s.measures = ["wins", "losses", "win_pct"];
  for (const [i, x] of study.rows.entries()) {
    const round = i % 2 ? "First Round" : "Second Round";
    x.keys = { player: 9, round, venue: i > 1 ? "home" : "away" };
    x.values = {
      first_date: "2026-04-28",
      last_date: "2026-05-01",
      games: 8,
      wins: 6 - i,
      losses: 2 + i,
      win_pct: (6 - i) / 8,
    };
    x.rate_inputs = { win_pct: [6 - i, 8] };
  }
  for (const [key, unit] of [
    ["wins", "W"],
    ["losses", "L"],
    ["win_pct", "fraction"],
  ]) {
    study.columns[key] = { label: key, unit, dimension: key, precision: 2 };
  }
  const a = answerFor(study);
  expect(a.layout).toBe("field");
  const el = render(<StudyHeadline result={study} wording="" />).container;
  for (const card of [el, copyCard(el)]) {
    expect(card).toHaveTextContent(/Second Round.*Road.*6–2.*75.0%/);
    expect(card).toHaveTextContent(/First Round.*Home.*3–5.*37.5%/);
  }
});

it("covers both ends of a requested season span on crossed samples without inventing rows", () => {
  const { game, study, s } = conditions();
  for (const q of [game.request, s]) {
    q.season = "2021-22";
    q.end_season = "2025-26";
  }
  game.request.group_by = ["player", "season", "venue"];
  study.stages[0].keys = s.by = ["player", "season", "venue"];
  for (const r of [game, study]) {
    for (const [i, row] of r.rows.entries()) {
      const year = i < 2 ? 2022 : 2024;
      const keys = {
        player: 9,
        season: year + "-" + String(year + 1).slice(2),
        venue: i % 2 ? "home" : "away",
      };
      const dates = { start_date: year + "-11-05", end_date: year + "-12-08" };
      if ("sample" in row) {
        row.group = keys;
        Object.assign(row.sample, dates);
      } else {
        row.keys = keys;
        row.values.first_date = dates.start_date;
        row.values.last_date = dates.end_date;
      }
    }
    const a = answerFor(r);
    expect(a.layout).toBe("field");
    const card = render(
      "view" in r ? (
        <StudyHeadline result={r} wording="" />
      ) : (
        <GameHeadline result={r} />
      ),
    ).container;
    for (const surface of [card, copyCard(card)]) {
      expect(surface).toHaveTextContent(
        /No results for 2021–22, 2023–24, and 2025–26/,
      );
      expect(surface).not.toHaveTextContent(/No appearances|0 games/);
    }
    const table = evidence(r, undefined, undefined, undefined, a);
    expect(table.wording).toContain("2021–22, 2023–24, and 2025–26");
    expect(table.grid.rows).toHaveLength(4);
    r.has_more = true;
    r.group_count = 12;
    expect(answerFor(r).field?.time?.detail).toBeFalsy();
  }
});
