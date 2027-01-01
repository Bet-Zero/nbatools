import PageActions from "../PageActions";
import { report } from "../../lib/resultExport";
import { render } from "@testing-library/react";
import { it, expect } from "vitest";
import { pair } from "../../test/answerSamples";
import { answerFor } from "./answer";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import { BoardHeadline } from "./BoardHeadline";
import { requestedColumns } from "./boardColumns";
import { copyCard } from "./snapshot";
import { comparisonTable } from "./answerTable";
import AnswerChart from "./AnswerChart";

function openList(count = false) {
  const { game, study } = pair(count);
  const first = study.request.stages[0];
  if (first.kind !== "games") throw Error();
  first.player_ids = game.request.player_ids = undefined;
  first.period = game.request.period = undefined;
  if (!count) {
    first.measures = ["avg_pts", "avg_ast"];
    game.request.analysis = {
      version: "1",
      measures: ["avg_pts", "avg_ast"],
      having: [],
      minimums: [],
      within: [],
    };
    study.columns.avg_pts.unit = "PTS/G";
    study.columns.avg_ast = {
      label: "ignored",
      unit: "AST/G",
      precision: 2,
      dimension: "AST/G",
    };
    game.rows.forEach((x, i) => {
      const pts = x.sample.total! / x.sample.performances,
        ast = i ? 1.5 : 3;
      const values = { avg_pts: pts, avg_ast: ast };
      x.values = values;
      x.line = { pts, ast } as typeof x.line;
      Object.assign(study.rows[1 - i].values, values);
    });
  }
  return { game, study };
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "shows the unranked population instead of a duel, winner or stage name in %s",
  (style) => {
    const { game, study } = openList();
    for (const el of [
      <BoardHeadline
        result={game}
        style={style}
        heading=""
        total={2}
        columns={requestedColumns(game)}
      />,
      <GameHeadline result={game} style={style} />,
      <StudyHeadline result={study} wording="" style={style} />,
    ]) {
      const { container } = render(el);
      for (const card of [container, copyCard(container)]) {
        expect(card).toHaveTextContent("Unranked");
        expect(card).toHaveTextContent("2 players");
        expect(card).toHaveTextContent(/2025.26 regular season/);
        expect(card).toHaveTextContent(
          /North Park.*8 games.*7\.3 PPG.*3\.0 APG/,
        );
        expect(card).toHaveTextContent(
          /East Lake.*4 games.*6\.3 PPG.*1\.5 APG/,
        );
        expect(card).not.toHaveTextContent(
          /versus|\bvs\b|winner|difference|led|base ·/i,
        );
      }
    }
  },
);
it("keeps a count as a count on a loaded page, with no gaps or claims about leaders", () => {
  for (const r of Object.values(openList(true))) {
    r.has_more = true;
    r.group_count = 12;
    const a = answerFor(r);
    expect(a.layout).toBe("listing");
    expect(a.gaps.size).toBe(0);
    const view = render(
      "view" in r ? (
        <StudyHeadline result={r} wording="" />
      ) : (
        <GameHeadline result={r} />
      ),
    );
    for (const el of [view.container, copyCard(view.container)]) {
      expect(el).toHaveTextContent(/2 of 12 players/);
      expect(el).toHaveTextContent(/30\+ PTS/);
      expect(el).toHaveTextContent(/North Park.*8 Games/i);
    }
    const chart = render(<AnswerChart answer={a} />).container;
    expect(chart).toHaveTextContent(/2 of 12 players/);
    expect(chart).toHaveTextContent("Unranked");
    expect(chart).toHaveTextContent(/North Park/);
    const grid = comparisonTable(r, a)!;
    expect(grid.wording).toMatch(/30\+ PTS/);
    expect(grid.grid.columns.map((c) => c.name)).toEqual([
      "Player",
      "Games",
      "First / last",
    ]);
    expect(grid.grid.rows.map((row) => row[0])).toEqual(
      a.rows.map((x) => x.name),
    );
  }
});
it("keeps a selected table in source order and never promotes an incomplete or mismatched display", () => {
  for (const r of Object.values(openList())) {
    const a = answerFor(r);
    expect(a.layout).toBe("listing");
    const data =
      "view" in r
        ? { ...r, rows: r.rows.slice(1) }
        : { ...r, rows: r.rows.slice(1) };
    const selected = comparisonTable(data, a)!;
    expect(selected.grid.rows).toHaveLength(1);
    expect(selected.grid.rows[0][0]).toBe(a.rows[1].name);
    expect(
      comparisonTable({ ...data, generation: "later" }, a),
    ).toBeUndefined();
    expect(answerFor({ ...r, complete: false }).layout).not.toBe("listing");
    expect(answerFor({ ...r, has_more: true }).layout).not.toBe("listing");
    if ("view" in r) r.rows[0].keys.player = 9;
    else r.rows[0].group!.player = 2;
    expect(answerFor(r).layout).not.toBe("listing");
  }
});

it.each([1, 0])(
  "keeps the field and cumulative qualification when %i players remain",
  (n) => {
    const { game, study } = openList();
    const cut = { column: "avg_pts", op: "ge", value: n ? 7 : 8 } as const;
    study.request.stages[0].having = game.request.analysis!.having = [cut];
    game.rows = game.rows.slice(0, n);
    study.rows = study.rows.slice(2 - n);
    game.group_count = study.group_count = study.stages[0].groups = n;
    for (const r of [game, study]) {
      const a = answerFor(r);
      const { container } = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" />
        ) : (
          <GameHeadline result={r} />
        ),
      );
      for (const card of [container, copyCard(container)]) {
        expect(card).toHaveTextContent(
          n ? /7\+ points per game/ : /8\+ points per game/,
        );
        if (n) {
          expect(card).toHaveTextContent(
            /North Park.*8 games.*7\.3 PPG.*3\.0 APG/,
          );
          expect(card).toHaveTextContent(
            /only (one|1) player qualified leaguewide/i,
          );
          expect(card).toHaveTextContent("No minimum games set");
        } else
          expect(card).toHaveTextContent(
            /No (qualifying players|players qualified)/i,
          );
        expect(card).not.toHaveTextContent(
          /unranked|highest|leader|groups|rank 1|no games|base ·/i,
        );
      }
      if (n) {
        expect(a.layout).toBe("listing");
        expect(a.canTrend).toBe(true);
        expect(a.listing?.drills).toEqual(a.rows);
        expect(comparisonTable(r, a)?.wording).toMatch(/7\+ points per game/);
      } else {
        expect(a.layout).toBe("empty");
        const actions = render(
          <PageActions result={r} description={a.emptyScope} />,
        ).container;
        expect(actions).toHaveTextContent(
          /No players qualified.*8\+ points per game/,
        );
        expect(actions).not.toHaveTextContent(/from 1|sample figures/i);
        for (const ext of ["csv", "json", "txt"] as const) {
          expect(report(r, ext, a.emptyScope)).toMatch(
            /No players qualified.*8\+ points per game/,
          );
        }
        expect(answerFor({ ...r, complete: false }).empty).toBeUndefined();
      }
    }
  },
);

function namedList(page = 7) {
  const { game, study } = openList();
  const stage = study.request.stages[0];
  if (stage.kind !== "games") throw Error();
  const ids = Array.from({ length: 7 }, (_, i) => 100 + i);
  stage.player_ids = game.request.player_ids = ids;
  game.group_count = study.group_count = study.stages[0].groups = ids.length;
  game.page_size = study.page_size = page;
  game.has_more = study.has_more = page < 7;
  const source = game.rows[0],
    alt = study.rows[1];
  const name = (i: number) => "Guard " + String.fromCharCode(65 + i);
  game.rows = ids.slice(0, page).map((id, i) => ({
    ...source,
    group: { player: id },
    player_id: id,
    player_name: name(i),
    label: name(i),
  }));
  study.rows = ids
    .map((id, i) => ({
      ...alt,
      keys: { player: id },
      labels: { player: name(i) },
    }))
    .reverse()
    .slice(0, page);
  return { game, study };
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "bounds a seven-player preview without losing comparison order or table evidence in %s",
  (style) => {
    const { game, study } = namedList();
    for (const r of [game, study]) {
      const a = answerFor(r);
      expect(a.comparison).toBe("subjects");
      const { container } = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" style={style} />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      );
      for (const card of [container, copyCard(container)]) {
        expect(card).toHaveTextContent(/Guard A.*7\.3 PPG.*Guard B.*7\.3 PPG/);
        expect(card).toHaveTextContent(
          /Showing [23] of 7 players in requested order/,
        );
        expect(card).toHaveTextContent(/All 7 tied/);
        expect(card.querySelector(".versus")).toBeNull();
        expect(card).not.toHaveTextContent(/unranked|Guard G/i);
      }
      const chart = render(<AnswerChart answer={a} />).container;
      expect(chart).toHaveTextContent(/Guard A.*Guard B.*Guard G/);
      const grid = comparisonTable(r, a)!;
      expect(grid.grid.rows.map((row) => row[0])).toEqual(
        a.rows.map((x) => x.name),
      );
      expect(grid.grid.rows).toHaveLength(7);
      expect(a.ordered[0].drill).toBe("view" in r ? 6 : 0);
    }
  },
);

it("keeps the verified leader visible when requested late without changing the evidence order", () => {
  const { game, study } = namedList();
  for (const r of [game, study]) {
    const leader = "view" in r ? r.rows[0] : r.rows[6];
    leader.values = { ...leader.values, avg_pts: 13, avg_ast: 6 };
    if ("sample" in leader) {
      leader.sample.total = leader.sample.performances * 13;
      leader.line = { pts: 13, ast: 6 } as typeof leader.line;
    }
    for (const style of ["Classic", "Minimal", "Comparison"]) {
      const { container } = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" style={style} />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      );
      for (const v of [container, copyCard(container)]) {
        const names = Array.from(
          v.querySelectorAll(".hero h2"),
          (el) => el.textContent,
        );
        expect(names[0]).toBe("Guard G");
        expect(v).toHaveTextContent(/7 selected players/);
        expect(v).toHaveTextContent(/Also compared.*Guard C.*Guard F/);
        expect(v).toHaveTextContent(/(highest|leaders).*first/i);
        expect(v.querySelector(".hero")).toHaveTextContent(/Guard G.*13.0 PPG/);
        expect(answerFor(r).ordered[0].name).toBe("Guard A");
        expect(v.querySelector(".matchSummary")).toHaveTextContent(
          /Among (?:all )?7 players, Guard G led/i,
        );
      }
    }
  }
});
it("labels a visible page of named subjects without asserting a lead, tie or missing player", () => {
  const { game, study } = namedList(5);
  for (const r of [game, study]) {
    const a = answerFor(r);
    expect(a.comparison).toBeUndefined();
    expect(a.listing?.drills).toBeUndefined();
    const { container } = render(
      "view" in r ? (
        <StudyHeadline result={r} wording="" />
      ) : (
        <GameHeadline result={r} />
      ),
    );
    for (const card of [container, copyCard(container)]) {
      expect(card).toHaveTextContent(/Showing 3 of 7 players/);
      expect(card).not.toHaveTextContent(
        /tie| led |highest|unranked|no (games|sample)/i,
      );
    }
    expect(a.listing?.chart).toHaveLength(5);
    expect(answerFor({ ...r, generation: "" }).listing).toBeUndefined();
  }
  study.rows[0].keys.player = 999;
  expect(answerFor(study).listing).toBeUndefined();
});

it("scopes a lone qualifying player to a supplied club and keeps the games floor", () => {
  const { game } = openList();
  game.request.team_ids = [1610612752];
  game.request.analysis!.minimums = [
    { stat: "games", minimum: 7, by: ["player"] },
  ];
  game.request.analysis!.having = [{ column: "avg_pts", op: "ge", value: 7 }];
  game.rows = game.rows.slice(0, 1);
  game.group_count = 1;
  const listing = answerFor(game).listing;
  expect(listing?.standalone).toContain("Only one player qualified");
  expect(listing?.standalone).not.toMatch(/leaguewide|No minimum/);
  expect(listing?.standalone).toMatch(/7 games|7\+ games/);
});

function roleList(count = false) {
  const { game, study } = openList(count);
  const q = study.request.stages[0];
  if (q.kind !== "games") throw Error();
  q.by = study.stages[0].keys = game.request.group_by = ["player", "role"];
  // Same player in two non-overlapping samples. No explicit comparison.
  const name = game.rows[0].player_name!;
  for (let i = 0; i < 2; i++) {
    const row = game.rows[i],
      item = study.rows[1 - i];
    const role = i ? "bench" : "starter";
    row.player_id = 9;
    row.label = row.player_name = name;
    row.group = { player: 9, role };
    row.game_ids = row.game_ids.map((id) => i + "-" + id);
    item.keys = { player: 9, role };
    item.labels = { player: name, role: "not a source for classification" };
  }
  return { game, study };
}

it.each([false, true])(
  "attaches the actual role to each sample of a field in every view, including a filtered game count (%s)",
  (count) => {
    for (const r of Object.values(roleList(count))) {
      const a = answerFor(r);
      expect(a.layout).toBe("listing");
      expect(a.comparison).toBeUndefined();
      expect(a.gaps.size).toBe(0);
      const [starter, bench] = ["North Park · Starter", "North Park · Bench"];
      const grid = comparisonTable(r, a)!;
      const labels = "view" in r ? [bench, starter] : [starter, bench];
      expect(grid.grid.rows.map((c) => c[0])).toEqual(labels);
      expect(grid.wording).toMatch(/by player and role/i);
      expect(
        comparisonTable({ ...r, rows: r.rows.slice(1) } as typeof r, a)?.grid
          .rows[0][0],
      ).toEqual(labels[1]);
      const chart = render(<AnswerChart answer={a} />).container;
      expect(chart).toHaveTextContent(/North Park.*Starter/);
      expect(chart).toHaveTextContent(/North Park.*Bench/);
      for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
        const { container } = render(
          "view" in r ? (
            <StudyHeadline result={r} wording="" style={style} />
          ) : (
            <GameHeadline result={r} style={style} />
          ),
        );
        for (const el of [container, copyCard(container)]) {
          const cards = el.querySelectorAll(".cardSubject");
          expect(cards).toHaveLength(2);
          expect(cards["view" in r ? 1 : 0]).toHaveTextContent(
            count
              ? /North Park.*Starter.*8 Games/i
              : /North Park.*Starter.*8 games.*7\.3 PPG.*3\.0 APG/,
          );
          expect(cards["view" in r ? 0 : 1]).toHaveTextContent(
            count
              ? /North Park.*Bench.*4 Games/i
              : /North Park.*Bench.*4 games.*6\.3 PPG.*1\.5 APG/,
          );
          expect(el).toHaveTextContent(/Unranked/);
          expect(el).not.toHaveTextContent(
            /leader|highest|not a source| vs |2 players/i,
          );
        }
      }
    }
  },
);
it("does not feature duplicates, unnamed categories, unrequested group keys or mismatched pages as verified splits", () => {
  for (const role of ["starter", "unknown", null]) {
    const { game, study } = roleList();
    Object.assign(game.rows[1].group!, { role });
    Object.assign(study.rows[0].keys, { role });
    for (const r of [game, study]) expect(answerFor(r).listing).toBeUndefined();
  }
  for (const r of Object.values(roleList())) {
    expect(answerFor({ ...r, has_more: true }).listing).toBeUndefined();
    expect(answerFor({ ...r, complete: false }).listing).toBeUndefined();
    if ("view" in r) Object.assign(r.rows[0].keys, { extra: 2 });
    else Object.assign(r.rows[0].group!, { extra: 2 });
    expect(answerFor(r).listing).toBeUndefined();
  }
});

it("does not add precision when an unranked split on another page rounds to the same number", () => {
  const { game, study } = roleList();
  for (const [i, ast] of [1.128, 1.117].entries()) {
    game.rows[i].values!.avg_ast = ast;
    game.rows[i].line!.ast = ast;
    study.rows[1 - i].values.avg_ast = ast;
  }
  for (const r of [game, study]) {
    const a = answerFor(r);
    expect(a.layout).toBe("listing");
    expect(a.rows.map((x) => x.values.avg_ast.text)).toEqual(["1.1", "1.1"]);
    expect(a.gaps.size).toBe(0);
    const b = answerFor({
      ...r,
      rows: r.rows.slice(0, 1),
      has_more: true,
    } as typeof r);
    expect(b.rows[0].values.avg_ast.text).toEqual("1.1");
    expect(b.listing?.splits?.parts.size).toBe(1);
  }
});
