import { previousField } from "../../lib/studies";
import { games } from "../../test/singleFixture";
import { rankMark } from "./answerTable";
import Board from "./Board";
import useSampleEvidence from "./useSampleEvidence";
import AnswerChart from "./AnswerChart";
import { render, act, renderHook } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { GameResult } from "../../api/search";
import type { StudyResult } from "../../api/study";
import { ranking, openStandings } from "../../test/rankSamples";
import { answerFor } from "./answer";
import { evidence as graphic } from "./evidence";
import GameAnswer, { GameHeadline } from "../results/patterns/GameAnswer";
import { BoardHeadline } from "./BoardHeadline";
import { requestedColumns } from "./boardColumns";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";

function paths(kind: Parameters<typeof ranking>[0], style = "Classic") {
  const [g, s] = ranking(kind);
  const flat = {
    ...g,
    request: { ...g.request, group_by: g.request.subject ?? "player" },
  };
  return [
    render(<GameHeadline result={g} style={style} />).container,
    render(<StudyHeadline result={s} style={style} wording="" />).container,
    ...(kind === "game"
      ? []
      : [
          render(
            <BoardHeadline
              result={flat}
              columns={requestedColumns(flat)}
              style={style}
              heading="test"
              total={52}
            />,
          ).container,
        ]),
  ];
}
it.each(["Classic", "Minimal", "Comparison", "Context"])(
  "shows a small role sample at first glance and on its own in %s",
  (style) => {
    for (const card of paths("bench", style)) {
      for (const v of [card, copyCard(card)]) {
        expect(v).toHaveTextContent(
          /Pat Moss.*#1.*23.0 PPG.*2 bench appearances/i,
        );
        expect(v).toHaveTextContent("Small sample");
        expect(v).toHaveTextContent("No minimum games");
        expect(v).toHaveTextContent("2025–26");
        expect(v).not.toHaveTextContent(
          /role bench|trusted starters|higher first|arbitrary|column x/i,
        );
      }
    }
  },
);
it("attributes the dates to the featured sample in Context, including standalone graphics", () => {
  for (const card of paths("total", "Context")) {
    for (const surface of [card, copyCard(card)]) {
      expect(surface).toHaveTextContent(
        /Games for Moss.*Dec 3(, 2025)? .*26, 2025/,
      );
    }
  }
});
it("spells out a total and the cumulative qualifying sample, including on the graphic", () => {
  for (const v of paths("total")) {
    expect(v).toHaveTextContent(
      /Pat Moss.*#1.*40 (?:Total )?BLK.*22 road games/i,
    );
    expect(v).toHaveTextContent(/15\+ (road )?games|Minimum 15 (road )?games/i);
    expect(v).not.toHaveTextContent(
      /blocks per game|group by|highest first|rank by/i,
    );
  }
  for (const r of ranking("total")) {
    const table = graphic(r, undefined, undefined, undefined, answerFor(r));
    expect(table.wording).toMatch(
      /15\+ (road )?games|Minimum 15 (road )?games/i,
    );
    expect(table.wording).toMatch(/total blocks|total blk/i);
  }
});
it("attaches shot volume to a team ranking in wins without copying protocol keys", () => {
  for (const v of paths("team")) {
    expect(v).toHaveTextContent(/MIA.*#1.*42.9% 3P%.*24 wins/i);
    expect(v).toHaveTextContent(/103 3PM \/ 240 3PA/);
    expect(v).toHaveTextContent(/200\+? three-point attempts/i);
    expect(v).not.toHaveTextContent(/fg3a|no minimum|group by|column x/i);
  }
});
it("identifies the performance rather than a technical game key", () => {
  for (const v of paths("game")) {
    expect(v).toHaveTextContent(
      /Pat Moss.*Highest single game.*48 PTS.*Dec 3, 2025/i,
    );
    expect(v).not.toHaveTextContent(/002250006|groups|arbitrary|highest first/);
  }
});

it("separates a confirmed position from a bounded total and its incomplete population", () => {
  const [g, s] = ranking("total");
  const card = (r: GameResult | StudyResult) =>
    render(
      "view" in r ? (
        <StudyHeadline result={r} wording="" />
      ) : (
        <GameHeadline result={r} />
      ),
    ).container;
  for (const r of [g, s]) {
    r.complete = false;
    r.membership_complete = false;
    r.rank_complete = false;
    const x = r.rows[0],
      e = x.evidence!;
    e.uncertain_measures = ["total_blk"];
    e.value_ranges.total_blk = [40, 48];
    if ("sample" in x) x.evidence!.sample_complete = false;
    else {
      x.values.total_blk = null;
      x.values.games = null;
      e.value_ranges.games = [22, 26];
      e.uncertain_measures.push("games");
    }
    if ("view" in r)
      r.possible_entrants = [
        { labels: { player: "River Coast" }, keys: { player: 501 } },
      ];
    else r.possible_entrants = ["River Coast"];
    for (const v of [card(r), copyCard(card(r))]) {
      expect(v).toHaveTextContent(/Pat Moss.*First place confirmed.*40–48 BLK/);
      expect(v).toHaveTextContent(/Partial coverage/);
      expect(v).toHaveTextContent(/road|away/i);
      expect(v).toHaveTextContent(/River Coast/);
      expect(v).not.toHaveTextContent(
        /40 BLK|48 BLK in 22 games|Column X|arbitrary/i,
      );
    }
    e.ties_complete = false;
    expect(card(r)).not.toHaveTextContent(
      /First place confirmed|can't change the leader|led qualifying/i,
    );
  }
});

it("does not invent a chart or a unique leader from a truncated tie", () => {
  for (const r of ranking("bench")) {
    for (const x of r.rows) {
      x.rank = 1;
      x.tied = 7;
      x.evidence!.verified_rank = 1;
      x.evidence!.verified_tied = 7;
      if ("sample" in x) x.value = x.answer_value = 23;
      else x.values.avg_pts = 23;
    }
    const a = answerFor(r);
    expect(a.ranking?.tied).toBe(7);
    expect(a.ranking?.chart).toBeUndefined();
    expect(a.ranking?.story).not.toMatch(/Moss led/);
  }
});

// One format retains undefined values as unranked source rows. The
// other keeps their exact count in the stage exclusion ledger.
function rates() {
  const [g, s] = ranking("team");
  const stage = s.request.stages[0];
  if (stage.kind !== "games") throw Error("stage");
  g.request.analysis!.minimums = [];
  stage.minimums = [];
  const row = structuredClone(g.rows[1]);
  row.group = { team: 1610612755 };
  row.team_id = 1610612755;
  row.team_abbrs = ["PHI"];
  row.team_name = "PHI";
  row.rank = null;
  row.tied = null;
  row.value = row.answer_value = null;
  row.values = { fg3_pct: null };
  row.rate_inputs = { fg3_pct: [0, 0] };
  row.evidence!.verified_rank = null;
  row.evidence!.verified_tied = null;
  g.rows.push(row);
  g.page_size = g.group_count = 3;
  g.has_more = false;
  g.qualified_group_count = 3;
  s.has_more = false;
  s.group_count = 2;
  s.stages[0].groups = 2;
  s.stages[0].inputs = 3;
  s.stages[0].excluded.undefined_rank = 1;
  return { g, s, stage, row };
}

it("keeps a visible unranked cell and the zero denominator on a board without classing it as a zero percentage", () => {
  const { g } = rates();
  const board = render(
    <Board
      result={g}
      save={vi.fn()}
      bookmarked={false}
      edit={vi.fn()}
      ask={vi.fn()}
      refresh={vi.fn()}
      apply={vi.fn()}
      steps={[]}
      wording="Shooting"
    />,
  );
  const last = board.container.querySelector(
    "table[data-ranked] tbody tr:last-child",
  )!;
  expect(last.firstElementChild).toHaveTextContent("—");
  expect(rankMark(g.rows.at(-1)!)).toBe("—");
  expect(rankMark({ rank: 2, tied: 2 })).toBe("2=");
  expect(rankMark({ rank: 2, tied: 2 }, true)).toBe("T2");
  expect(last).toHaveTextContent("No attempts");
  expect(last).not.toHaveTextContent(/null|0\.0%/);
});
it("keeps the same leaders and plot through an unranked zero-attempt tail", () => {
  const { g, s } = rates();
  const partial = {
    ...g,
    rows: g.rows.slice(0, 2),
    has_more: true,
    page_size: 2,
  };
  const full = answerFor(g),
    other = answerFor(s),
    first = answerFor(partial);
  for (const a of [first, full, other]) {
    expect(a.ranking?.entries[0].x.id).toBe(1610612748);
    expect(a.ranking?.chart?.map((p) => p.x.id)).toEqual([
      1610612748, 1610612749,
    ]);
  }
  const bars = render(<AnswerChart answer={full} />);
  expect(bars.container).not.toHaveTextContent("Showing 2 of 3");
  expect(bars.container).toHaveTextContent("2 teams ranked");
  expect(full.rows).toHaveLength(3);
  expect(full.rows[2].drill).toBe(2);
  expect(first.ranking?.standalone).not.toContain("unranked");
  for (const a of [full, other])
    expect(a.ranking?.standalone).toMatch(/2 teams ranked.*1 unranked/i);
});

it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "carries the field and the unranked denominator into %s copies",
  (style) => {
    const { g, s } = rates();
    for (const el of [
      render(<GameHeadline result={g} style={style} />),
      render(<StudyHeadline result={s} style={style} wording="" />),
    ]) {
      expect(copyCard(el.container)).toHaveTextContent(
        /2 teams ranked.*1 unranked.*3P%/i,
      );
    }
  },
);

it("does not exclude a conflicting, unknown or unverified value to get a winner", () => {
  const { g, row } = rates();
  for (const bad of [
    { ...row, rate_inputs: { fg3_pct: [0, 2] } },
    { ...row, values: { fg3_pct: 0 } },
    { ...row, rate_inputs: {} },
    { ...row, missing: ["fg3_pct"] },
    { ...row, evidence: { ...row.evidence!, verified_rank: 3 } },
  ]) {
    expect(
      answerFor({ ...g, rows: [...g.rows.slice(0, 2), bad] } as GameResult)
        .ranking,
    ).toBeUndefined();
  }
});

it("separates qualifying teams without a ranked value from no qualifiers", () => {
  const { g, s, stage } = rates();
  g.request.analysis!.top = 3;
  stage.rank!.top = 3;
  g.rows = [];
  s.rows = [];
  g.group_count = s.group_count = s.stages[0].groups = 0;
  g.qualified_group_count =
    s.stages[0].inputs =
    s.stages[0].excluded.undefined_rank =
      3;
  for (const el of [
    render(<GameHeadline result={g} />),
    render(<StudyHeadline result={s} wording="" />),
  ]) {
    const view = copyCard(el.container);
    expect(view).toHaveTextContent(/3 teams qualified/i);
    expect(view).toHaveTextContent(/No defined 3P% to rank/i);
    expect(view).not.toHaveTextContent(/No qualifying|3P% leaders/);
  }
  s.stages[0].excluded.undefined_rank = g.qualified_group_count = 0;
  for (const a of [answerFor(s), answerFor(g)])
    expect(a.empty?.title ?? "").not.toMatch(/No defined/);
});

it("does not award first place for an unranked individual rate with no attempts", () => {
  const { g, row } = rates();
  g.rows = [row];
  g.group_count = g.qualified_group_count = 1;
  g.request.team_ids = [1610612755];
  const card = render(
    <BoardHeadline
      result={g}
      columns={requestedColumns(g)}
      heading=""
      total={1}
      style="Classic"
    />,
  ).container;
  expect(card).toHaveTextContent(/PHI.*No defined 3P% to rank/i);
  expect(card).not.toHaveTextContent(/leader|#1/i);
  expect(card).toHaveTextContent(/No attempts/i);
});

it.each(["Context", "Comparison", "Classic", "Minimal"])(
  "keeps the direction of ties visible on %s",
  (style) => {
    const [g, s] = ranking("bench");
    g.request.rank = "asc";
    s.request.stages[0].rank!.order = "asc";
    for (const r of [g, s]) {
      for (const x of r.rows) {
        Object.assign(x, { rank: 1, tied: 2 });
        Object.assign(x.evidence!, { verified_rank: 1, verified_tied: 2 });
        if ("sample" in x) {
          x.value = x.answer_value = 23;
          x.sample.average = 23;
        } else x.values.avg_pts = 23;
      }
      const a = answerFor(r);
      const el = render(
        "view" in r ? (
          <StudyHeadline result={r} style={style} wording="Ranking" />
        ) : (
          <GameHeadline result={r} answer={a} style={style} />
        ),
      ).container;
      for (const f of [el, copyCard(el)]) {
        expect(f).toHaveTextContent(/lowest|fewest/i);
        expect(f).toHaveTextContent(/tied/i);
        expect(f).toHaveTextContent(/Pat Moss.*Bonnie Foil/);
      }
      expect(a.ranking?.standalone).toMatch(/lowest|fewest/i);
    }
  },
);
it("keeps a comparison group attached to the requested ranking, including games", () => {
  const [g, s] = ranking();
  const stage = s.request.stages[0];
  if (stage.kind !== "games") throw Error();
  stage.player_ids = g.request.player_ids = [203, 204];
  g.request.rank = "asc";
  g.request.calculation = "count";
  g.request.analysis = {
    version: "1",
    measures: ["games", "avg_pts"],
    rank_by: "games",
    minimums: [],
    having: [],
    within: [],
  };
  stage.measures = ["games", "avg_pts"];
  stage.rank = { column: "games", order: "asc" };
  for (const row of g.rows) {
    row.values = {
      games: row.sample.performances,
      avg_pts: row.value as number,
    };
    row.value = row.answer_value = row.sample.performances;
  }
  for (const r of [g, s]) {
    Object.assign(r, { group_count: 2, has_more: false });
    s.stages[0].groups = 2;
    const a = answerFor(r);
    expect(a.measures.map((c) => c.key)).toEqual(["games", "avg_pts"]);
    expect(a.ranking?.standalone).toMatch(/Bonnie Foil/);
    const el = render(
      "view" in r ? (
        <StudyHeadline result={r} style="Classic" wording="Ranking" />
      ) : (
        <GameHeadline result={r} answer={a} style="Classic" />
      ),
    ).container;
    for (const c of [el, copyCard(el)]) {
      expect(c).toHaveTextContent(/fewest games|fewest bench appearances/i);
      expect(c).toHaveTextContent(/2\s*(games|bench appearances)/i);
      expect(c).toHaveTextContent(/23\.0\s*PPG/);
      expect(c).not.toHaveTextContent(
        /2 (?:GP|games)\s*2 (?:bench |)games|lowest GP/i,
      );
      expect(c).toHaveTextContent(/Bonnie Foil/);
    }
    expect(answerFor({ ...r, has_more: true }).ranking).toBeUndefined();
  }
});

it("keeps a secondary team turnover definition with that statistic and carries verified attempts", () => {
  const [, r] = ranking("team");
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.rank = { column: "avg_stl", order: "desc", top: 3 };
  s.measures = ["avg_stl", "avg_tov", "fg3_pct"];
  s.minimums = [];
  r.note_info = [{ code: "player_turnovers" }];
  r.notes = ["Team turnovers include only player credits across this sample."];
  Object.assign(r.columns, {
    avg_stl: { label: "Steals per game", unit: "STL/G", precision: 2 },
    avg_tov: { label: "Turnovers per game", unit: "TOV/G", precision: 2 },
  });
  r.rows.forEach((x, i) =>
    Object.assign(x.values, { avg_stl: 12 - i, avg_tov: 14.5 }),
  );
  const a = answerFor(r);
  const card = render(
    <StudyHeadline result={r} style="Classic" wording="Ranking" />,
  ).container;
  for (const el of [card, copyCard(card)]) {
    expect(el).toHaveTextContent(/12\.0 SPG/);
    expect(el).toHaveTextContent(/14\.5 TOV\/G.*(?:player|individual)/i);
    expect(el).toHaveTextContent(/42\.9% 3P%.*103 3PM \/ 240 3PA/);
    expect(el).not.toHaveTextContent(/Only turnovers charged.*count/);
  }
  expect(a.ranking?.standalone).toMatch(/turnovers|TOV/i);
});

it("opens verified ranking games inline only on the exact original samples", () => {
  const [, r] = ranking();
  Object.assign(r, {
    has_more: false,
    group_count: 2,
    definition_version: "2",
    support: null,
    unmatched: {},
    drill: null,
  });
  const a = answerFor(r);
  const expand = vi.fn(),
    inspect = vi.fn();
  const actions = renderHook(
    ({ a }) =>
      useSampleEvidence(
        a,
        r,
        {} as never,
        { logs: {}, expand } as never,
        vi.fn(),
        inspect,
      ),
    { initialProps: { a } },
  );
  const ctl = actions.result.current?.controls[1];
  expect(ctl?.label).toBe("Bonnie Foil");
  expect(expand).not.toHaveBeenCalled();
  act(() => ctl?.toggle(document.createElement("button")));
  expect(expand).toHaveBeenCalledExactlyOnceWith(
    expect.objectContaining({ drill: 1, total: 8, row: r.rows[1] }),
  );
  expect(inspect).not.toHaveBeenCalled();
  expect(actions.result.current?.controls[1]?.open).toBe(true);
  expect(actions.result.current?.plots[1]?.fields[0]).toBe("pts");
  const partial = answerFor({ ...r, group_count: 4, has_more: true });
  actions.rerender({ a: partial });
  expect(actions.result.current).toBeUndefined();
});

it("keeps the second team's shot volume when showing its percentage", () => {
  for (const card of paths("team", "Comparison")) {
    expect(card).toHaveTextContent(
      /Second.*(?:MIL|Milwaukee Bucks).*42\.5%.*102 3PM \/ 240 3PA/,
    );
  }
});

function topShooting() {
  const [g, s] = ranking("team");
  g.request.analysis!.top = 2;
  g.group_count = 2;
  g.has_more = false;
  g.qualified_group_count = 19;
  const stage = s.request.stages[0];
  stage.rank!.top = 2;
  s.has_more = false;
  s.group_count = 2;
  Object.assign(s.stages[0], {
    groups: 2,
    inputs: 19,
    excluded: { below_cutoff: 17, undefined_rank: 0 },
  });
  return { g, s };
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps the qualification pool distinct from a top list and names the rate once in %s",
  (style) => {
    const { g, s } = topShooting();
    for (const node of [
      <GameHeadline result={g} style={style} />,
      <StudyHeadline result={s} wording="" style={style} />,
    ]) {
      const shown = render(node).container;
      for (const v of [shown, copyCard(shown)]) {
        expect(v).toHaveTextContent(/19 teams qualified/);
        expect(v).toHaveTextContent(/(highest 3P%.*42.9%|42.9% 3P%)/i);
        expect(v).not.toHaveTextContent(/highest 3P%.*42.9% 3P%/i);
        expect(v).toHaveTextContent("103 3PM / 240 3PA");
        expect(v).toHaveTextContent("Through rank 2 including ties");
      }
    }
  },
);
it("does not infer a qualifying field size from a cutoff, an incomplete pool or an inconsistent stage ledger", () => {
  const { g, s } = topShooting();
  g.qualified_group_count = 1;
  s.stages[0].inputs = 7;
  for (const r of [g, s])
    expect(answerFor(r).ranking?.context).not.toMatch(/teams qualified/);
  s.stages[0].inputs = 19;
  s.stages[0].membership_complete = false;
  expect(answerFor(s).ranking?.context ?? "").not.toMatch(/teams qualified/);
});
it("pairs valid makes and attempts on every ranked row and the downloaded table, including a changed sort", () => {
  const { g, s } = topShooting();
  const el = render(
    <Board
      result={g}
      save={vi.fn()}
      bookmarked={false}
      edit={vi.fn()}
      ask={vi.fn()}
      refresh={vi.fn()}
      apply={vi.fn()}
      steps={[]}
      wording="Shooting"
    />,
  ).container;
  const cells = Array.from(
    el.querySelectorAll("table[data-ranked] tbody td.featured"),
  );
  expect(cells[0]).toHaveTextContent(/42\.9%.*103 3PM \/ 240 3PA/);
  expect(cells[1]).toHaveTextContent(/42\.5%.*102 3PM \/ 240 3PA/);
  for (const r of [g, s]) {
    const a = answerFor(r);
    r.rows.reverse();
    const grid = graphic(r, undefined, undefined, undefined, a).grid;
    expect(grid.rows[0].join(" ")).toMatch(/42\.5%\s+102 3PM \/ 240 3PA/);
  }
});

it("keeps a ranked shot pair bound to its own percentage and measure", () => {
  for (const r of Object.values(topShooting())) {
    r.rows[0].rate_inputs!.fg3_pct = [109, 240];
    const a = answerFor(r),
      bad = r.rows[0],
      good = r.rows[1];
    expect(a.shooting?.accuracy(bad, "fg3_pct")).toBe("Attempts unavailable");
    expect(a.shooting?.detail(bad)).toBe("Attempts unavailable");
    expect(a.shooting?.inputs(bad).basis).toBe("Attempts unavailable");
    expect(a.shooting?.accuracy(good, "fg_pct")).toBeUndefined();
    expect(a.shooting?.accuracy(good, "fg3_pct")).toBe("102 3PM / 240 3PA");
    expect(a.shooting?.accuracy({ ...good }, "fg3_pct")).toBeUndefined();
    const grid = graphic(r, undefined, undefined, undefined, a).grid;
    expect(grid.rows[0].join(" ")).not.toContain("109");
    expect(graphic(r, undefined, undefined, undefined, a)).toMatchObject({
      captionNotes: [expect.stringMatching(/cannot verify/i)],
    });
  }
});

it.each(["Classic", "Comparison", "Context", "Minimal"])(
  "separates an overall minimum from the teams that contribute to a player's line in %s",
  (style) => {
    const [g, r] = ranking("total"),
      s = r.request.stages[0];
    if (s.kind !== "games") throw new Error();
    s.steps = g.request.steps = [];
    g.request.analysis!.minimums = s.minimums = [
      { stat: "games", minimum: 20, by: ["player", "team"] },
      { stat: "games", minimum: 45, by: ["player"] },
    ];
    const board = render(<GameHeadline result={g} style={style} />).container;
    const study = render(
      <StudyHeadline result={r} wording="" style={style} />,
    ).container;
    for (const card of [board, study]) {
      for (const seen of [card, copyCard(card)]) {
        expect(seen).toHaveTextContent(
          /Pat Moss.*#1.*40 (?:Total )?BLK.*22 games/i,
        );
        expect(seen).toHaveTextContent(/45\+ games overall.*20\+ games.*team/i);
        expect(seen).not.toHaveTextContent(
          /player ×|rank by|20\+ games overall/i,
        );
      }
    }
    for (const x of [g, r]) {
      const a = answerFor(x);
      expect(a.ranking?.standalone).toMatch(
        /45\+ games overall.*20\+ games.*team/i,
      );
      expect(graphic(x, undefined, undefined, undefined, a).wording).toContain(
        "45+ games overall",
      );
    }
  },
);
it("requires the same opponent attempts for a team and keeps unsupported group keys out of the shared verdict", () => {
  const [g, r] = ranking("team"),
    s = r.request.stages[0];
  if (s.kind !== "games") throw new Error();
  g.request.analysis!.minimums = s.minimums = [
    { stat: "fg3a", minimum: 25, by: ["opponent", "team"] },
  ];
  for (const result of [g, r]) {
    const a = answerFor(result);
    expect(a.ranking?.standalone).toMatch(
      /25\+ total three-point attempts against that opponent/i,
    );
    expect(a.ranking?.standalone).not.toMatch(/no minimum attempts|fg3a| × /i);
  }
  s.minimums = [{ stat: "fg3a", minimum: 25, by: ["opponent"] }];
  expect(answerFor(r).ranking).toBeUndefined();
});

it.each(["opp_pts", "margin"] as const)(
  "ranks the team's %s in road games instead of crediting a player with the opponent's points",
  (metric) => {
    const [g, s] = ranking("team");
    const key = "avg_" + metric,
      stage = s.request.stages[0];
    if (stage.kind !== "games") throw Error();
    const steps = [{ venue: "away" as const }];
    stage.steps = g.request.steps = steps;
    delete g.request.analysis;
    g.request.metric = metric;
    g.request.calculation = "average";
    g.request.rank = "asc";
    g.unit = "POINTS/G";
    stage.measures = [key];
    stage.minimums = [];
    stage.rank = { order: "asc", column: key };
    delete s.columns.fg3_pct;
    s.columns[key] = {
      label: "Opponent points in the same games per game",
      dimension: "PTS/G",
      unit: "PTS/G",
      denominator: "games",
      precision: 2,
    };
    for (const [i, x] of s.rows.entries()) {
      const v = metric === "opp_pts" ? 107 + i : -12 + i;
      x.values = { ...x.values, [key]: v };
      delete x.values.fg3_pct;
      x.rate_inputs = {};
      const y = g.rows[i];
      y.value = y.answer_value = v;
      y.sample.total = y.sample.performances * v;
      delete y.values;
    }
    for (const a of [answerFor(g), answerFor(s)]) {
      const v = a.ranking;
      expect(v?.story).toMatch(
        metric === "opp_pts"
          ? /allowed the fewest points per road game/
          : /lowest average scoring margin.*road games/,
      );
      expect(v?.heading).toContain(
        metric === "opp_pts" ? "Opp PTS/G" : "Margin/G",
      );
      expect(v?.standalone).toMatch(/Road/);
    }
    stage.period = g.request.period = "Q3";
    s.columns[key].unit = s.columns[key].dimension = "PTS/Q";
    for (const r of [g, s]) {
      const a = answerFor(r);
      const v = a.ranking;
      expect(v?.story).toMatch(
        metric === "opp_pts"
          ? /allowed the fewest third-quarter points per road game/
          : /lowest average third-quarter scoring margin in road games/,
      );
      if (metric === "margin") {
        expect(v?.tag).toMatch(/lowest average Q3 margin/i);
        expect(v?.entries[0]).toMatchObject({ unit: "PTS", value: "-12.0" });
        expect(v?.standalone).toMatch(/average Q3 margin/i);
      }
    }
  },
);

function isolatedPerformances(period?: "Q2" | "H1", clubs = false) {
  const [g, r] = ranking("game"),
    s = r.request.stages[0];
  if (s.kind !== "games") throw new Error();
  if (period) s.period = g.request.period = period;
  if (clubs) {
    g.request.group_by = ["player", "game", "team", "opponent"];
    r.stages[0].keys = s.by = ["player", "game", "team", "opponent"];
    for (const [i, x] of r.rows.entries()) {
      const fields = { team: 1610612748, opponent: 1610612738 };
      Object.assign(x.keys, fields);
      Object.assign(x.labels, { team: "MIA", opponent: "BOS" });
      const v = g.rows[i];
      Object.assign(v.group!, fields);
      v.team_id = fields.team;
    }
  }
  g.request.limit = 2;
  g.request.include_ties = true;
  g.qualified_group_count = 52;
  s.rank!.top = 2;
  r.stages[0].groups = 2;
  r.stages[0].excluded.below_cutoff = 50;
  for (const v of [g, r]) {
    v.group_count = 2;
    v.has_more = false;
  }
  return [g, r] as const;
}
for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
  it.each(["Q2", "H1"] as const)(
    "keeps the ranked interval and optional opponent on the performance · %s " +
      style,
    (period) => {
      const word =
        period === "Q2"
          ? /second.quarter|2nd.quarter/i
          : /first.half|1st.half/i;
      for (const clubs of [false, true]) {
        for (const r of isolatedPerformances(period, clubs)) {
          const a = answerFor(r);
          expect(a.ranking?.heading).toMatch(word);
          expect(a.ranking?.tag).toMatch(word);
          expect(a.ranking?.story).toMatch(
            /scored 48 points in the (second quarter|first half)/,
          );
          expect(a.ranking?.chart?.[0].label).toContain("Dec 3, 2025");
          const card = render(
            "view" in r ? (
              <StudyHeadline result={r} style={style} wording="" />
            ) : (
              <GameHeadline result={r} style={style} />
            ),
          ).container;
          const { grid, wording } = graphic(
            r,
            undefined,
            undefined,
            undefined,
            a,
          );
          expect(wording).toMatch(word);
          expect(grid.columns.map((x) => x.name)).toContain(period + " PTS");
          expect(grid.columns.map((x) => x.name)).not.toContain("GP");
          expect(grid.rows[0].join(" ")).toContain("Dec 3, 2025");
          for (const panel of [card, copyCard(card)]) {
            expect(panel).toHaveTextContent(/Pat Moss.*48 PTS/);
            expect(panel).toHaveTextContent(/Dec 3, 2025/);
            expect(panel).toHaveTextContent(/52 performances qualified/);
            expect(panel).not.toHaveTextContent(
              /single game|002250006|arbitrary|groups|team and opponent/i,
            );
            if (clubs) {
              expect(panel).toHaveTextContent(/BOS/);
              expect(a.ranking?.chart?.[0].label).toContain("BOS");
              expect(grid.rows[0].join(" ")).toContain("BOS");
            } else expect(panel).not.toHaveTextContent(/BOS/);
          }
        }
      }
    },
  );
}
it("does not confuse optional opponent groups with additional games or the final result with winning a period", () => {
  const [g, r] = isolatedPerformances("Q2", true);
  const x = g.rows[0];
  x.sample.wins = 1;
  x.sample.losses = 0;
  const h = render(<GameHeadline result={g} style="Minimal" />).container;
  expect(h).toHaveTextContent(/full.game win/i);
  expect(h).not.toHaveTextContent(/quarter win/i);
  expect(answerFor(g).ranking?.story).toContain(
    "second quarter of a win against BOS",
  );
  const second = r.rows[1];
  second.keys = { ...r.rows[0].keys, opponent: 1610612752 };
  second.labels = { ...r.rows[0].labels, opponent: "NYK" };
  expect(answerFor(r).ranking).toBeUndefined();
  x.game_ids = ["0022500900"];
  expect(answerFor(g).ranking).toBeUndefined();
});
it("keeps extra performance measures and game context without requiring a period", () => {
  const [g, r] = isolatedPerformances(undefined, true);
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  const measures = ["total_pts", "total_reb", "total_ast"] as const;
  g.request.analysis = {
    version: "1",
    rank_by: "total_pts",
    measures: [...measures],
    minimums: [],
    having: [],
    within: [],
    top: 2,
  };
  delete g.request.limit;
  s.measures = [...measures];
  for (const [key, unit] of [
    ["total_reb", "REB"],
    ["total_ast", "AST"],
  ])
    r.columns[key] = { label: "Column", unit, dimension: unit, precision: 0 };
  for (const [i, y] of r.rows.entries()) {
    const values = { total_pts: 48 - i, total_reb: 11 - i, total_ast: 7 + i };
    Object.assign(y.values, values);
    g.rows[i].values = values;
  }
  for (const v of [g, r]) {
    const a = answerFor(v);
    expect(a.ranking?.game).toBe(true);
    const card = render(
      "view" in v ? (
        <StudyHeadline result={v} style="Classic" wording="" />
      ) : (
        <GameHeadline result={v} />
      ),
    ).container;
    expect(card).toHaveTextContent(/11 REB.*7 AST/);
    expect(card).toHaveTextContent("BOS");
    expect(
      graphic(v, undefined, undefined, undefined, a).grid.columns.map(
        (x) => x.name,
      ),
    ).toEqual(["#", "Player · Game", "PTS", "REB", "AST"]);
  }
});

it("keeps repeated performances inside a named field, also when a named player is outside the cutoff", () => {
  const [g, r] = isolatedPerformances("Q2", true);
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  for (const result of [g, r]) {
    const ids = [203, 204];
    if ("view" in result) s.player_ids = ids;
    else result.request.player_ids = ids;
    expect(answerFor(result).ranking?.standalone).toContain(
      "Pat Moss and Bonnie Foil",
    );
    // A row from outside that population invalidates the projection.
    ids.pop();
    expect(answerFor(result).ranking).toBeUndefined();
    if ("view" in result) {
      r.rows[1].keys.player = 203;
      r.rows[1].labels.player = "Pat Moss";
    } else {
      g.rows[1].group!.player = g.rows[1].player_id = 203;
      g.rows[1].player_name = "Pat Moss";
    }
    const a = answerFor(result);
    expect(a.ranking?.standalone).toMatch(/Pat Moss only/);
    expect(a.ranking?.chart?.length).toBe(2);
    expect(a.ranking?.story ?? "").not.toMatch(/ahead|compared/);
    ids.push(900);
    // No ID or name evidence for the second requested subject.
    expect(answerFor(result).ranking).toBeUndefined();
  }
});
it("keeps a break before the year on narrow performance buttons without losing the precise date", () => {
  const [g] = isolatedPerformances("Q2", true);
  const view = render(
    <GameAnswer
      result={g}
      answer={answerFor(g)}
      tools={() => null}
      sorting={{ sortBy: vi.fn() }}
      onOpen={vi.fn()}
      onPage={vi.fn()}
    />,
  );
  const button = view.getByRole("button", {
    name: /View games for Pat Moss.*BOS.*Dec 3, 2025/,
  });
  const date = button.querySelector("time");
  expect(date).toHaveAttribute("datetime", "2025-12-03");
  expect(date?.textContent).toBe("Dec 3, 2025");
});

it("counts a full cutoff tie once and reserves width for game identity on each graphic", () => {
  const [g, r] = isolatedPerformances("H1", true);
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.rank!.top = g.request.limit = 1;
  for (const v of [g, r]) {
    for (const x of v.rows) {
      x.rank = x.evidence!.verified_rank = 1;
      x.tied = x.evidence!.verified_tied = 2;
      if ("sample" in x) x.value = x.answer_value = 48;
      else x.values.total_pts = 48;
    }
    const a = answerFor(v);
    expect(a.ranking?.context).toContain("2 performances in ranking");
    expect(
      graphic(v, undefined, undefined, undefined, a).grid.columns[1].paired,
    ).toBe(true);
  }
});

it("reports a proven boundary tie without declaring the wider performance pool complete", () => {
  const [g, s] = isolatedPerformances(undefined, true);
  g.extra_ties = 1;
  g.display_complete = true;
  g.excluded = s.stages[0].excluded.unresolved = 4;
  s.stages[0].groups = 3;
  s.stages[0].excluded.below_cutoff = 49;
  const game = "0022500062";
  const other = structuredClone(g.rows[1]);
  other.group!.game = game;
  other.game_ids = [game];
  g.rows.push(other);
  const repeated = structuredClone(s.rows[1]);
  repeated.keys.game = game;
  repeated.labels.game = game;
  s.rows.push(repeated);
  for (const r of [g, s]) {
    r.group_count = r.page_size = 3;
    for (const x of r.rows.slice(1)) x.tied = x.evidence!.verified_tied = 2;
    const a = answerFor(r);
    expect(a.ranking?.warning).toMatch(/4 unresolved.*outside/);
    expect(a.ranking?.context).toContain("Top 2 with ties (3 results)");
    expect(a.ranking?.context).toContain("2 performances tied for 2nd");
    expect(a.ranking?.standalone).not.toContain("52 performances");
    if (!("view" in r)) expect(a.complete).toBe(false);
    r.rows[2].evidence!.ties_complete = false;
    expect(answerFor(r).ranking).toBeUndefined();
  }
});

it("reveals one exact performance in place, without making a time series or borrowing its neighbour's drill", () => {
  for (const r of isolatedPerformances("Q2", true)) {
    const a = answerFor(r);
    const expand = vi.fn(),
      inspect = vi.fn();
    const source = { logs: {}, expand };
    const hook = renderHook(() =>
      useSampleEvidence(
        a,
        r,
        source as never,
        source as never,
        vi.fn(),
        inspect,
      ),
    );
    const action = hook.result.current?.controls[1];
    expect(action?.label).toMatch(/Bonnie Foil.*BOS.*Dec 3/);
    expect(expand).not.toHaveBeenCalled();
    const button = document.createElement("button");
    act(() => action?.toggle(button));
    expect(expand).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({ drill: 1, row: r.rows[1] }),
    );
    expect(inspect).not.toHaveBeenCalled();
    expect(hook.result.current?.controls[1]?.open).toBe(true);
    expect(hook.result.current?.controls[1]?.content).toBeDefined();
    expect(hook.result.current?.controls[0]?.content).toBeUndefined();
    expect(hook.result.current?.controls[0]?.open).toBe(false);
    act(() => hook.result.current?.controls[1]?.toggle(button));
    expect(hook.result.current?.controls[1]?.content).toBeUndefined();
    expect(expand).toHaveBeenCalledTimes(1);
  }
});

function calendarRanks(withOmissions = false) {
  const [g, s] = ranking("total");
  const stage = s.request.stages[0];
  if (stage.kind !== "games") throw Error();
  const by: ["player", "season"] = ["player", "season"];
  const interval = { season: "2024-25", end_season: "2025-26" };
  Object.assign(g.request, interval, { group_by: by });
  g.request.analysis!.top = 2;
  g.request.analysis!.minimums[0].by = by;
  g.display_complete = true;
  stage.rank!.top = 2;
  stage.minimums![0].by = by;
  Object.assign(stage, interval, { by });
  Object.assign(s.stages[0], {
    keys: by,
    groups: 2,
    inputs: 9,
    excluded: { below_cutoff: 7 },
  });
  for (const r of [g, s]) {
    r.has_more = false;
    r.group_count = 2;
    r.rows.forEach((row, i) => {
      const season = i ? "2024-25" : "2025-26";
      const start = i ? "2024-11-02" : "2025-11-03",
        end = i ? "2025-03-28" : "2026-01-27";
      const subject = { player: 203, season };
      if ("sample" in row) {
        Object.assign(row, {
          player_id: 203,
          player_name: "Pat Moss",
          group: subject,
          game_ids: Array.from({ length: 22 }, (_, j) => season + j),
        });
        Object.assign(row.sample, { start_date: start, end_date: end });
      } else {
        row.keys = subject;
        row.labels = { player: "Pat Moss", season };
        Object.assign(row.values, { first_date: start, last_date: end });
      }
    });
  }
  if (withOmissions) {
    g.excluded = s.stages[0].excluded.unresolved = 6;
    g.qualified_group_count = 9;
  }
  return [g, s] as const;
}
it.each(["Classic", "Context", "Minimal", "Comparison"])(
  "ranks repeated players by season with a per-season floor in %s",
  (style) => {
    for (const r of calendarRanks()) {
      const a = answerFor(r);
      expect(a.ranking?.entries[0].x.name).toBe("Pat Moss");
      expect(a.ranking?.entries[0].x.art.season).toBe("2025-26");
      expect(a.ranking?.runner).toMatch(/Pat Moss.*2024–25/);
      expect(a.ranking?.chart?.map((p) => p.label)).toMatchObject([
        expect.stringContaining("2025–26"),
        expect.stringContaining("2024–25"),
      ]);
      const c = render(
        "view" in r ? (
          <StudyHeadline result={r} style={style} wording="ignored" />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      ).container;
      for (const node of [c, copyCard(c)]) {
        expect(node).toHaveTextContent("Pat Moss");
        expect(node).toHaveTextContent(/40\s*BLK/);
        expect(node).toHaveTextContent(/2025–26.*22 road games/);
        expect(node).toHaveTextContent(
          /2024–25 through 2025–26.*15 games per season/i,
        );
        expect(node).not.toHaveTextContent(
          /by player and season|Column X|\d{4}-\d{2}-\d{2}/,
        );
      }
      const f = graphic(r, undefined, undefined, undefined, a);
      expect(f.grid.columns[1].name).toBe("Player · Season");
      expect(f.grid.rows.map((x) => x[1])).toEqual([
        expect.stringMatching(/Pat Moss.*2025–26/s),
        expect.stringMatching(/Pat Moss.*2024–25/s),
      ]);
      expect(f.grid.columns.some((x) => x.name === "GP")).toBe(true);
    }
  },
);
it("distinguishes verified returned places from unknown wider eligibility, without granting collection rights", () => {
  for (const r of calendarRanks(true)) {
    const a = answerFor(r);
    expect(a.ranking?.warning).toMatch(
      /rank.*confirmed.*6.*unresolved.*outside/i,
    );
    expect(a.ranking?.standalone).not.toContain("9 player");
    expect(a.ranking?.entries[0].x.values.total_blk.raw).toBe(40);
    if (!("view" in r)) expect(a.complete).toBe(false);
    r.membership_complete = false;
    expect(answerFor(r).ranking).toBeUndefined();
  }
});
it.each([
  "inverted",
  "bad end",
  "wrong year",
  "duplicate",
  "unresolved",
  "uncertain ties",
  "entrant",
])("declines inconsistent ranked seasons (%s)", (edit) => {
  for (const r of calendarRanks(true)) {
    const x = r.rows[0];
    const key = "keys" in x ? x.keys : x.group!;
    if (edit === "inverted" || edit === "bad end" || edit === "wrong year") {
      const season =
        edit === "inverted"
          ? "2027-28"
          : edit === "bad end"
            ? "2025-29"
            : "2024-25";
      key.season = season;
      if ("keys" in x) x.labels.season = season;
    }
    if (edit === "duplicate") {
      const next = r.rows[1];
      if ("keys" in next) next.keys.season = "2025-26";
      else next.group!.season = "2025-26";
      if ("sample" in next) {
        next.sample.start_date = "2025-12-01";
        next.sample.end_date = "2026-01-21";
      } else {
        next.values.first_date = "2025-12-01";
        next.values.last_date = "2026-01-21";
      }
    }
    if (edit === "unresolved") x.evidence!.membership_complete = false;
    if (edit === "uncertain ties") r.rows[1].evidence!.ties_complete = false;
    if (edit === "entrant") r.additional_possible_groups = 1;
    expect(answerFor(r).ranking).toBeUndefined();
  }
});

function shootingMonths() {
  const [g, s] = ranking("team");
  const stage = s.request.stages[0];
  if (stage.kind !== "games") throw Error();
  const by: ["team", "month"] = ["team", "month"];
  stage.by = by;
  s.stages[0].keys = by;
  g.request.group_by = by;
  g.request.analysis!.minimums[0].by = stage.minimums![0].by = by;
  g.request.analysis!.measures.push("total_fg3m", "total_fg3a");
  stage.measures.push("total_fg3m", "total_fg3a");
  s.columns.total_fg3m = {
    unit: "3PM",
    label: "3PM",
    dimension: "3PM",
    precision: 0,
  };
  s.columns.total_fg3a = {
    unit: "3PA",
    label: "3PA",
    dimension: "3PA",
    precision: 0,
  };
  for (const r of [g, s]) {
    r.rows.forEach((x, i) => {
      const group = "keys" in x ? x.keys : x.group!;
      group.month = "2025-12";
      Object.assign(x.values!, { total_fg3m: 103 - i, total_fg3a: 240 });
    });
  }
  return [g, s] as const;
}
it("keeps the month of each shooting result and states makes and attempts once", () => {
  for (const r of shootingMonths()) {
    const a = answerFor(r);
    expect(a.ranking?.entries[0].basis).toMatch(
      /Dec 2025.*24 wins.*103 3PM \/ 240 3PA/s,
    );
    expect(a.ranking?.entries[0].basis.match(/3PM|3PA/g)).toEqual([
      "3PM",
      "3PA",
    ]);
    expect(a.ranking?.context).toContain("200 three-point attempts per month");
    const x = r.rows[1];
    if ("keys" in x) x.keys.month = "2026-01";
    else x.group!.month = "2026-01";
    expect(answerFor(r).ranking).toBeUndefined();
  }
});

it("offers each certified season inline without opening provisional or miscounted game samples", () => {
  for (const edit of [
    "verified",
    "marker",
    "ids",
    "tie",
    "reachable",
    "position",
  ]) {
    const [r] = calendarRanks(true);
    if (edit === "marker") r.display_complete = false;
    if (edit === "ids") r.rows[0].game_ids[1] = r.rows[0].game_ids[0];
    if (edit === "tie") r.rows[0].evidence!.ties_complete = false;
    if (edit === "reachable") r.additional_possible_groups = 3;
    if (edit === "position") r.rows[1].rank = 1;
    const a = answerFor(r);
    expect(a.complete).toBe(false);
    const expand = vi.fn(),
      source = { expand, logs: {} };
    const h = renderHook(() =>
      useSampleEvidence(
        a,
        r,
        source as never,
        source as never,
        vi.fn(),
        vi.fn(),
      ),
    );
    const action = h.result.current?.controls[0];
    if (edit !== "verified") {
      expect(action, edit).toBeUndefined();
      continue;
    }
    expect(action?.label).toMatch(/Pat Moss.*2025–26/);
    expect(expand).not.toHaveBeenCalled();
    act(() => action?.toggle(document.createElement("button")));
    expect(expand).toHaveBeenCalledWith(
      expect.objectContaining({ row: r.rows[0], drill: 0 }),
    );
  }
});
function openCalendar() {
  const [r, s] = calendarRanks(true);
  const game = {
    ...games[0],
    game_date: "2025-03-28",
    team_id: 1610612748,
    team_abbr: "MIA",
    player_id: 203,
    player_name: "Pat Moss",
    season: "2024-25",
    stats: { ...games[0].stats, season: "2024-25" },
  };
  for (const a of [r, s]) {
    a.rows.shift();
    a.drill = 1;
    a.page_size = 1;
    a.has_more = true;
  }
  r.rows[0].game_ids = [game.game_id];
  r.rows[0].value = [game];
  s.support = {
    records: [{ game, stage: s.view, context: {}, links: [] }],
    count: 22,
    linked_groups: 0,
    links: [],
  };
  return [r, s] as const;
}
it("explains the certified rank of an opened season without claiming complete coverage of the wider field", () => {
  for (const data of openCalendar()) {
    const a = answerFor(data);
    expect(a.inspection?.place).toMatch(/#2/);
    expect(a.inspection?.standalone).toMatch(/2024–25.*39.*6 unresolved/s);
    expect(a.ranking).toBeUndefined();
    if ("view" in data) {
      data.stages[0].membership_complete = false;
      expect(answerFor(data).inspection).toBeUndefined();
      data.stages[0].membership_complete = true;
    }
    data.rows[0].evidence!.position_complete = false;
    expect(answerFor(data).inspection).toBeUndefined();
  }
});

it("carries the field but no other season's numbers or names from another request", () => {
  const [, s] = openCalendar();
  const q = s.request.stages[0];
  if (q.kind !== "games") throw Error();
  q.player_ids = [203, 204];
  const parent = structuredClone(s);
  parent.drill = null;
  parent.support = null;
  const peer = structuredClone(parent.rows[0]);
  peer.keys.player = 204;
  peer.labels.player = "Bonnie Foil";
  peer.values.total_blk = 1234;
  parent.rows.unshift(peer);
  const names = previousField(s, parent);
  const opened = answerFor(s, undefined, names).inspection;
  expect(opened?.place).toMatch(/#2 · Most in a season/);
  expect(opened?.standalone).toContain("Among Pat Moss and Bonnie Foil");
  expect(opened?.standalone).not.toContain("1234");
  parent.generation = "old";
  expect(previousField(s, parent)).toBeUndefined();
  expect(answerFor(s).inspection?.standalone).toContain(
    "Among 2 selected players · 1 name unavailable",
  );
  expect(
    answerFor(s, undefined, { ...names!, generation: "old" }).inspection
      ?.standalone,
  ).not.toContain("Bonnie");
});

it("keeps a percentage, its basis and the monthly floor without three copies of a shot total", () => {
  const [g, s] = shootingMonths();
  const game = {
    ...games[0],
    game_date: "2025-12-26",
    team_abbr: "MIA",
    team_id: 1610612748,
    player_name: null,
    player_id: null,
    wl: "W" as const,
  };
  g.rows[0].game_ids = [game.game_id];
  g.rows[0].value = [game];
  s.support = {
    records: [{ game, stage: s.view, context: {}, links: [] }],
    count: 24,
    linked_groups: 0,
    links: [],
  };
  for (const r of [g, s]) {
    r.drill = 0;
    r.rows.pop();
    r.note_info = [{ code: "player_turnovers" }];
    r.notes = [
      "Team turnovers include only player credits across this sample.",
    ];
    const a = answerFor(r);
    expect(a.inspection?.readings).toEqual([{ value: "42.9%", unit: "3P%" }]);
    expect(a.inspection?.standalone).toMatch(
      /24 games.*103 3PM \/ 240 3PA.*200 three-point attempts per month/s,
    );
    expect(a.inspection?.notices).not.toContain(r.notes[0]);
    if ("view" in r) {
      const stage = r.request.stages[0];
      if (stage.kind !== "games") throw Error();
      stage.team_ids = [1610612748, 1610612738];
      expect(answerFor(r).inspection?.standalone).toContain(
        "Among Miami Heat and Boston Celtics",
      );
    }
    expect(a.measures).toHaveLength(3);
    const c = render(
      "view" in r ? (
        <StudyHeadline result={r} wording="" />
      ) : (
        <GameHeadline result={r} />
      ),
    ).container;
    for (const v of [c, copyCard(c)]) {
      expect(v.textContent?.match(/103/g)).toHaveLength(1);
      expect(v).toHaveTextContent(/Highest in a month/i);
      expect(v).not.toHaveTextContent(/turnovers/i);
    }
    r.rows[0].values!.total_fg3m = 104;
    expect(answerFor(r).inspection?.readings.map((c) => c.value)).toContain(
      "104",
    );
  }
});

it("keeps the player-credit caveat for both direct and qualifying team turnovers", () => {
  const [g, s] = shootingMonths();
  const st = s.request.stages[0];
  if (st.kind !== "games") throw Error();
  const note = "Team turnovers include only player credits across this sample.";
  for (const r of [g, s]) {
    r.note_info = [{ code: "player_turnovers" }];
    r.notes = [note];
    expect(answerFor(r).notices).not.toContain(note);
    const line = "view" in r ? st : g.request.analysis!;
    line.having = [{ column: "total_tov", op: "le", value: 35 }];
    expect(answerFor(r).notices).toContain(note);
    line.having = [];
    line.measures.push("total_tov");
    expect(answerFor(r).notices).toContain(note);
    expect(r.notes).toEqual([note]);
  }
});

function provisionalGames(confirmed: boolean) {
  const [g, s] = isolatedPerformances(undefined, true);
  g.excluded = s.stages[0].excluded.unresolved = 14;
  g.display_complete =
    s.stages[0].complete =
    s.stages[0].membership_complete =
    s.stages[0].rank_complete =
      false;
  g.possible_entrants = ["Peer Name · 0022500499 · NYK · BKN"];
  s.possible_entrants = [
    {
      keys: {
        game: "0022500499",
        player: 105,
        team: 1610612752,
        opponent: 1610612751,
      },
      labels: {
        player: "Peer Name",
        game: "0022500499",
        team: "NYK",
        opponent: "BKN",
      },
    },
  ];
  g.note_info = [
    { code: "excluded_conditions", count: 14 },
    { code: "possible_additions" },
  ];
  g.notes = [
    "Excluded 14 rows with unresolved appearances or conditions.",
    "Possible additions include Peer Name · 0022500499 · NYK · BKN.",
  ];
  s.note_info = [
    { code: "excluded_support", count: 14 },
    { code: "provisional_rank" },
  ];
  s.notes = [
    "The supporting sample omits 14 rows with unresolved appearances or conditions.",
    "Showing the top 2 ranks on verified inputs. Ranks, ties or membership may change.",
  ];
  s.stages[0].additional_possible_groups = 2;
  for (const r of [g, s]) {
    r.complete = r.membership_complete = r.rank_complete = false;
    r.additional_possible_groups = 2;
    for (const [i, x] of r.rows.entries()) {
      if (confirmed && !i) continue;
      const e = x.evidence!;
      e.membership_complete = !i;
      e.position_complete = e.ties_complete = false;
      e.rank_range = [i + 1, i + 3];
      if ("keys" in x) x.rank = x.tied = null;
    }
  }
  return [g, s] as const;
}
for (const confirmed of [false, true]) {
  it.each(["Classic", "Context", "Comparison", "Minimal"])(
    "keeps the best verified performance separate from proof of first place (" +
      confirmed +
      ") · %s",
    (style) => {
      for (const r of provisionalGames(confirmed)) {
        const a = answerFor(r);
        expect(a.complete).toBe(false);
        expect(a.ranking?.game).toBe(true);
        expect(a.ranking?.chart).toBeUndefined();
        expect(a.ranking?.runner).toBeFalsy();
        const v = render(
          "view" in r ? (
            <StudyHeadline result={r} style={style} wording="" />
          ) : (
            <GameHeadline result={r} style={style} />
          ),
        ).container;
        for (const el of [v, copyCard(v)]) {
          expect(el).toHaveTextContent(/Pat Moss.*48 PTS/);
          expect(el).toHaveTextContent("Dec 3, 2025");
          expect(el).toHaveTextContent("BOS");
          expect(el).toHaveTextContent(/14.*unresolved/i);
          expect(el).toHaveTextContent(
            /2 other performances could enter the ranking/i,
          );
          expect(el).not.toHaveTextContent(
            /00225|groups|52 performances qualified|by player/i,
          );
          if (confirmed) expect(el).toHaveTextContent(/first place confirmed/i);
          else {
            expect(el).toHaveTextContent(/provisional|unconfirmed/i);
            expect(el).toHaveTextContent(/1–3/);
            expect(el).not.toHaveTextContent(
              /winner|led the|first place confirmed/i,
            );
          }
        }
        const img = graphic(r, undefined, undefined, undefined, a);
        expect(img.grid.rows[0].join(" ")).toContain("Dec 3, 2025");
        expect(img.grid.rows[1].join(" ")).toContain("2–4");
        expect(img.grid.rows[1][0]).toMatch(/2.*verified.*2–4/is);
        expect(img.wording).toMatch(/14.*unresolved/i);
        expect(img.wording).not.toContain("00225");
        expect(img).toMatchObject({
          label: "Performances",
          captionNotes: expect.arrayContaining(r.notes),
        });
        if (confirmed) expect(img.wording).toMatch(/first place confirmed/i);
        else expect(img.wording).toMatch(/Pat Moss.*Provisional rank 1–3/i);
      }
    },
  );
}
it.each([
  "range",
  "position",
  "duplicate",
  "tie",
  "measure",
  "sample",
  "cutoff",
  "eligibility",
  "offset",
  "ranking",
  "replacement",
])(
  "falls back rather than crediting an unverifiable performance · %s",
  (edit) => {
    for (const r of provisionalGames(false)) {
      const [x, y] = r.rows,
        e = x.evidence!;
      if (edit === "position") e.verified_rank = 2;
      if (edit === "range") e.rank_range = [2, 3];
      if (edit === "duplicate") {
        if ("keys" in y) {
          y.keys.player = 203;
          y.keys.game = "0022500060";
        } else {
          y.group!.player = y.player_id = 203;
          y.group!.game = y.game_ids[0] = "0022500060";
        }
      }
      if (edit === "tie") e.verified_tied = 2;
      if (edit === "measure") e.uncertain_measures = ["total_pts"];
      if (edit === "eligibility") e.eligibility_complete = false;
      if (edit === "sample") {
        if ("keys" in x) x.values.games = 2;
        else x.sample.performances = 2;
      }
      if (edit === "cutoff") r.has_more = true;
      if (edit === "replacement") e.value_ranges.total_pts = [47, 49];
      if (edit === "offset") r.offset = 1;
      if (edit === "ranking") {
        if ("view" in r) r.request.stages[0].rank!.order = "asc";
        else r.request.rank = "asc";
      }
      expect(answerFor(r).ranking, edit).toBeUndefined();
    }
  },
);
it("limits a legacy performance to verified results even when its value is exact", () => {
  const [r] = provisionalGames(false);
  delete r.additional_possible_groups;
  delete r.possible_entrants;
  delete r.membership_complete;
  delete r.rank_complete;
  delete r.display_complete;
  r.notes = [];
  r.rows.forEach((x) => delete x.evidence);
  const a = answerFor(r);
  expect(a.ranking?.tag).toMatch(/verified/i);
  expect(a.ranking?.warning).toMatch(/unconfirmed|provisional/i);
  expect(a.ranking?.standalone).not.toContain("1–3");
  const grid = graphic(r, undefined, undefined, undefined, a).grid;
  expect(grid.rows[0][0]).toMatch(/1.*verified/is);
  expect(grid.rows[1][0]).toMatch(/2.*verified/is);
  expect(grid.rows[0][0]).not.toMatch(/confirmed/i);
});

// A new first place in each season is not a tie, and is never a
// comparison of one season's total to a different season's second place.
function localRanks(count = false) {
  const [g, s] = calendarRanks(!count);
  const stage = s.request.stages[0];
  if (stage.kind !== "games") throw Error();
  const line = g.request.analysis!;
  line.within = ["season"];
  stage.rank!.within = ["season"];
  line.top = stage.rank!.top = 1;
  for (const r of [g, s]) {
    r.rows[1].rank = r.rows[1].evidence!.verified_rank = 1;
  }
  if (count) {
    line.rank_by = stage.rank!.column = "games";
    line.measures = ["games"];
    stage.measures = ["games"];
    line.minimums = stage.minimums = [];
    g.unit = "games";
    g.request.calculation = "count";
    g.request.metric = "pts";
    stage.steps = g.request.steps = [{ stat: "ast", min_value: 8 }];
    s.columns.games = {
      label: "Count",
      unit: "games",
      dimension: "games",
      precision: 0,
    };
    for (const row of g.rows) {
      row.values = { games: 22 };
      row.value = row.answer_value = 22;
    }
    for (const row of s.rows) {
      row.values.games = 22;
      delete row.values.total_blk;
    }
  }
  return [g, s] as const;
}
it.each(["Classic", "Comparison", "Context", "Minimal"])(
  "shows each leading sample with its interval and restriction in %s",
  (style) => {
    for (const count of [false, true])
      for (const r of localRanks(count)) {
        const a = answerFor(r);
        const v = a.ranking;
        expect(v?.entries.map((t) => t.x.groups.season)).toEqual([
          "2024-25",
          "2025-26",
        ]);
        expect(v?.chart?.map((t) => t.x.drill)).toEqual([1, 0]);
        expect(v?.runner).toBeUndefined();
        expect(v?.entry?.cue).toMatch(/select.*games/i);
        const h = render(
          "view" in r ? (
            <StudyHeadline result={r} style={style} wording="unused" />
          ) : (
            <GameHeadline result={r} style={style} />
          ),
        ).container;
        const f = graphic(r, undefined, undefined, undefined, a);
        expect(f.grid.rows.map((row) => row[1])).toEqual([
          expect.stringContaining("2025–26"),
          expect.stringContaining("2024–25"),
        ]);
        expect(f.wording).toMatch(/by season|per season/i);
        for (const view of [h, copyCard(h)]) {
          expect(view).toHaveTextContent(
            count
              ? /most games with (8\+ AST|at least 8 assists)/i
              : /most (total )?(blk|blocks)/i,
          );
          expect(view).toHaveTextContent(
            count
              ? /2024–25.*22 games.*2025–26.*22 games/i
              : /2024–25.*39 BLK.*2025–26.*40 BLK/,
          );
          expect(view).not.toHaveTextContent(
            /tied|second|player seasons|highest games|rank by/i,
          );
          if (!count)
            expect(view).toHaveTextContent(/15 games per season.*6 unresolved/);
        }
      }
  },
);
it.each([
  "missing tie",
  "wrong field",
  "second",
  "bad tie",
  "missing rank",
  "missing generation",
  "unknown sample",
])("does not certify separate positions from %s", (edit) => {
  for (const r of localRanks(true)) {
    const x = r.rows[1];
    if (edit === "missing tie") x.tied = x.evidence!.verified_tied = 2;
    if (edit === "wrong field") {
      if ("view" in r) r.request.stages[0].rank!.within = ["player"];
      else r.request.analysis!.within = ["player"];
    }
    if (edit === "second") x.rank = x.evidence!.verified_rank = 2;
    if (edit === "bad tie") x.evidence!.ties_complete = false;
    if (edit === "missing rank") x.evidence!.position_complete = false;
    if (edit === "missing generation") r.generation = "";
    if (edit === "unknown sample") x.evidence!.eligibility_complete = false;
    expect(answerFor(r).ranking).toBeUndefined();
  }
});

it("gives each period a single headline position while keeping every tied player in the chart and table", () => {
  const [g, r] = localRanks(true);
  for (const s of [g, r]) {
    s.group_count = s.page_size = 3;
    if ("view" in s) {
      const x = structuredClone(s.rows[0]);
      x.keys.player = 500;
      x.labels.player = "Co Leader";
      s.rows.push(x);
      s.stages[0].groups = 3;
    } else {
      const x = structuredClone(s.rows[0]);
      x.group!.player = x.player_id = 500;
      x.player_name = "Co Leader";
      s.rows.push(x);
    }
    for (const i of [0, 2])
      s.rows[i].tied = s.rows[i].evidence!.verified_tied = 2;
    const a = answerFor(s);
    expect(a.ranking?.entries).toHaveLength(2);
    const h = render(
      "view" in s ? (
        <StudyHeadline result={s} style="Classic" wording="d" />
      ) : (
        <GameHeadline result={s} style="Classic" />
      ),
    ).container;
    for (const v of [h, copyCard(h)])
      expect(v).toHaveTextContent(
        /2025–26.*2 tied.*Pat Moss.*Co Leader.*22 games/,
      );
    expect(a.ranking?.chart?.map((t) => t.x.drill)).toEqual([1, 0, 2]);
    expect(
      graphic(s, undefined, undefined, undefined, a).grid.rows,
    ).toHaveLength(3);
  }
});

it.each([false, true])(
  "names the actual ranking period after opening the games, reversed dimensions %s",
  (reverse) => {
    const [g, s] = openCalendar();
    const stage = s.request.stages[0];
    if (stage.kind !== "games") throw Error();
    g.request.analysis!.within = ["season"];
    stage.rank!.within = ["season"];
    if (reverse) {
      g.request.group_by = ["season", "player"];
      s.stages[0].keys = stage.by = ["season", "player"];
    }
    for (const r of [g, s]) {
      const a = answerFor(r);
      expect(a.inspection?.place).toMatch(/#2 in 2024–25/);
      expect(a.inspection?.standalone).toMatch(
        /2024–25.*22 games.*39 BLK.*per season.*6 unresolved/,
      );
      expect(a.ranking).toBeUndefined();
      const h = render(
        "view" in r ? (
          <StudyHeadline result={r} style="Classic" wording="unused" />
        ) : (
          <GameHeadline result={r} style="Classic" />
        ),
      ).container;
      for (const card of [h, copyCard(h)]) {
        expect(card).toHaveTextContent("Pat Moss");
        expect(card).toHaveTextContent("39 BLK");
        expect(card).toHaveTextContent("#2 in 2024–25");
        expect(card).not.toHaveTextContent(
          /behind the answer|supporting records|rank by|by player/i,
        );
      }
      const row = r.rows[0];
      const cols = "keys" in row ? row.keys : row.group!;
      cols.season = "2025-26";
      expect(answerFor(r).inspection).toBeUndefined();
      cols.season = "2024-25";
      if ("view" in r) r.request.stages[0].rank!.within = ["player"];
      else r.request.analysis!.within = ["player"];
      const own = answerFor(r).inspection;
      expect(own?.place).toMatch(/#2 for Pat Moss.*2024–25/);
      expect(own?.place).not.toMatch(/#2 in 2024/);
      if ("view" in r) r.request.stages[0].rank!.within = ["opponent"];
      else r.request.analysis!.within = ["opponent"];
      expect(answerFor(r).inspection).toBeUndefined();
    }
  },
);
it.each(["fg3m", "ast"] as const)(
  "uses the qualifying %s and full value from the same game on the opened table and the download",
  (stat) => {
    const [g] = openCalendar();
    const row = g.rows[0];
    if (!Array.isArray(row.value)) throw Error();
    const games = row.value;
    games[0].stats = { ...games[0].stats, [stat]: 7 };
    if (stat === "ast") games[0].ast = 7;
    g.request.steps = [{ stat, min_value: 4 }];
    g.request.metric = "pts";
    g.request.calculation = "count";
    Object.assign(g.request.analysis!, {
      rank_by: "games",
      measures: ["games"],
      within: ["season"],
    });
    row.values = { games: 22 };
    row.answer_value = 22;
    const a = answerFor(g);
    expect(a.inspection).toBeDefined();
    const view = render(
      <GameAnswer
        result={g}
        answer={a}
        tools={() => null}
        sorting={{ sortBy: vi.fn() }}
        onOpen={vi.fn()}
        onPage={vi.fn()}
      />,
    ).container;
    const grid = graphic(g, undefined, undefined, undefined, a).grid;
    const key = stat === "fg3m" ? "3PM" : "AST";
    expect(grid.columns[3].name).toBe(key);
    expect(view.querySelector("thead [data-featured]")).toHaveTextContent(key);
    expect(view.querySelector("tbody [data-featured]")).toHaveTextContent("7");
    expect(view).not.toHaveTextContent("FG3M");
  },
);

function boundedSeasons() {
  const pair = localRanks(true);
  for (const r of pair) {
    Object.assign(r, {
      group_count: 3,
      page_size: 3,
      complete: false,
      membership_complete: false,
      rank_complete: false,
    });
    if ("view" in r) {
      const peer = structuredClone(r.rows[1]);
      peer.keys.player = 250;
      peer.labels.player = "Fran Day";
      r.rows.push(peer);
      Object.assign(r.stages[0], {
        groups: 3,
        complete: false,
        rank_complete: false,
        membership_complete: false,
        excluded: { unresolved: 3 },
      });
    } else {
      const peer = structuredClone(r.rows[1]);
      peer.group!.player = peer.player_id = 250;
      peer.player_name = "Fran Day";
      r.rows.push(peer);
      r.excluded = 3;
      r.display_complete = false;
    }
    for (const x of r.rows.slice(1)) {
      const secure = x === r.rows[2];
      x.tied = null;
      x.rank = secure && "keys" in x ? 1 : null;
      Object.assign(x.evidence!, {
        verified_tied: 2,
        ties_complete: false,
        membership_complete: secure,
        position_complete: secure,
        rank_range: secure ? null : [1, 2],
      });
      if (!secure) continue;
      const extra = "keys" in x;
      Object.assign(x.evidence!, {
        sample_complete: false,
        uncertain_measures: extra ? ["games", "last_date"] : ["games"],
        value_ranges: {
          games: [22, 23],
          ...(extra && { last_date: ["2025-03-28", "2025-04-01"] }),
        },
      });
      if (extra) x.values.games = x.values.last_date = null;
    }
  }
  return pair;
}

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "preserves a confirmed season lead independently of its count or tie in %s",
  (style) => {
    for (const r of boundedSeasons()) {
      const a = answerFor(r);
      expect(a.complete).toBe(false);
      expect(a.ranking?.entries.map((t) => t.x.name)).toEqual([
        "Fran Day",
        "Pat Moss",
      ]);
      expect(a.ranking?.chart).toBeUndefined();
      expect(a.ranking?.runner).toBeUndefined();
      const h = render(
        "view" in r ? (
          <StudyHeadline result={r} style={style} wording="unused" />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      ).container;
      for (const el of [h, copyCard(h)]) {
        expect(el).toHaveTextContent(
          /most games with (8\+ AST|at least 8 assists)/i,
        );
        expect(el).toHaveTextContent(
          /Fran Day.*2024–25.*first.*tie.*22–23 games/i,
        );
        expect(el).toHaveTextContent(/Pat Moss.*2025–26.*22 games/i);
        expect(el).toHaveTextContent(/3 unresolved/i);
        expect(el).not.toHaveTextContent(/2 tied|share first|2 of 2/i);
      }
      const fig = graphic(r, undefined, undefined, undefined, a);
      expect(fig.wording).toMatch(/3 unresolved/i);
      expect(fig.grid.rows.flat().join(" ")).toMatch(/22–23/);
      expect(fig.grid.rows).toHaveLength(3);
    }
  },
);
it.each([
  "ties",
  "cutoff",
  "values",
  "dates",
  "peers",
  "rank",
  "range",
  "population",
  "membership",
])("declines an unproved period lead with conflicting %s", (edit) => {
  for (const r of boundedSeasons()) {
    const x = r.rows[2],
      e = x.evidence!;
    if (edit === "ties") e.verified_tied = 1;
    if (edit === "cutoff") r.has_more = true;
    if (edit === "values") e.value_ranges.games = [24, 25];
    if (edit === "dates") {
      if ("keys" in x) e.value_ranges.last_date = ["2025-03-28", "2026-04-01"];
      else x.sample.end_date = "2026-04-01";
    }
    if (edit === "peers") r.additional_possible_groups = 1;
    if (edit === "rank") e.verified_rank = 2;
    if (edit === "range") e.value_ranges.games = [22, 21];
    if (edit === "population") e.eligibility_complete = false;
    if (edit === "membership") e.membership_complete = false;
    expect(answerFor(r).ranking).toBeUndefined();
  }
});

it("shows all assured co-leaders as a lower bound and retains a possible addition", () => {
  for (const r of boundedSeasons()) {
    r.additional_possible_groups = 1;
    if ("view" in r) {
      r.stages[0].additional_possible_groups = 1;
      r.possible_entrants = [
        {
          keys: { season: "2024-25", player: 501 },
          labels: { season: "2024-25", player: "Jae Lin" },
        },
      ];
    } else r.possible_entrants = ["Jae Lin · 2024-25"];
    for (const x of r.rows.slice(1)) {
      Object.assign(x.evidence!, {
        sample_complete: true,
        membership_complete: true,
        position_complete: true,
        rank_range: null,
        uncertain_measures: [],
        value_ranges: {},
      });
      if ("keys" in x) {
        x.rank = 1;
        x.values.last_date = "2025-03-28";
        x.values.games = 22;
      }
    }
    const a = answerFor(r);
    const card = render(
      "view" in r ? (
        <StudyHeadline result={r} style="Classic" wording="unused" />
      ) : (
        <GameHeadline result={r} style="Classic" />
      ),
    ).container;
    for (const el of [card, copyCard(card)]) {
      expect(el).toHaveTextContent(/2024–25.*at least 2.*tied.*22 games/i);
      expect(el).toHaveTextContent(/possible.*Jae Lin/i);
    }
    expect(graphic(r, undefined, undefined, undefined, a).wording).toMatch(
      /possible.*Jae Lin/i,
    );
    expect(a.ranking?.chart).toBeUndefined();
    r.additional_possible_groups = 2;
    expect(answerFor(r).ranking).toBeUndefined();
  }
});

it("qualifies performances by period participation without presenting the final score as a period score", () => {
  const [g, r] = isolatedPerformances("Q2", true);
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  g.request.metric = "final_margin";
  const key = "total_final_margin";
  r.columns[key] = r.columns.total_pts;
  delete r.columns.total_pts;
  s.rank!.column = key;
  s.measures = [key];
  for (const row of r.rows) {
    row.values[key] = row.values.total_pts;
    delete row.values.total_pts;
  }
  for (const v of [g, r]) {
    const a = answerFor(v);
    expect(a.ranking?.story).toMatch(
      /final point differential of 48 points.*against BOS/,
    );
    expect(a.ranking?.standalone).toContain("Q2 appearances");
    expect(a.ranking?.story).not.toMatch(/second quarter/i);
    expect(a.ranking?.tag).not.toMatch(/second.quarter/i);
    expect(a.ranking?.heading).not.toMatch(/second.quarter/i);
    expect(a.ranking?.entry?.titles.get(a.measures[0].key)).toBe(
      "Final margin",
    );
  }
});

it("distinguishes everyone tied for first from a one-result display limit on both paths", () => {
  const { g, s } = topShooting();
  g.request.analysis!.top = 1;
  s.request.stages[0].rank!.top = 1;
  g.group_count = s.group_count = 1;
  g.rows = g.rows.slice(0, 1);
  s.rows = s.rows.slice(0, 1);
  Object.assign(s.stages[0], {
    groups: 1,
    excluded: { below_cutoff: 18, undefined_rank: 0 },
  });
  for (const element of [
    <GameHeadline result={g} style="Classic" />,
    <StudyHeadline result={s} wording="" style="Classic" />,
  ]) {
    const shown = render(element).container;
    for (const card of [shown, copyCard(shown)]) {
      expect(card).toHaveTextContent("First place including ties");
      expect(card).not.toHaveTextContent(/Through rank 1|Top 1 /i);
    }
  }
});

it.each(["verified", "provisional", "unsettled group", "conflicting tie"])(
  "keeps rank proof separate from provisional values in a grouped study (%s)",
  (state) => {
    const [, s] = localRanks(false);
    s.complete = s.stages[0].complete = false;
    if (state === "provisional")
      s.rank_complete = s.stages[0].rank_complete = false;
    if (state === "unsettled group") {
      s.membership_complete = s.stages[0].membership_complete = false;
      s.rank_complete = s.stages[0].rank_complete = false;
    }
    if (state === "conflicting tie") s.rows[0].evidence.ties_complete = false;
    s.rows[0].values.total_blk = null;
    s.rows[0].evidence.value_ranges.total_blk = [39, 40];
    s.rows[0].evidence.uncertain_measures = ["total_blk"];
    const ui = render(
      <StudyHeadline result={s} wording="ignored" style="Classic" />,
    ).container;
    for (const view of [ui, copyCard(ui)]) {
      expect(view).toHaveTextContent(/partial coverage/i);
      if (state === "verified") {
        expect(view).toHaveTextContent(/ranks confirmed/i);
        expect(view).not.toHaveTextContent(
          /positions are provisional|ranks or ties may change/i,
        );
      } else {
        expect(view).not.toHaveTextContent(/ranks confirmed/i);
        expect(view).toHaveTextContent(
          /ranks or ties may change|positions are provisional/i,
        );
      }
    }
  },
);

function withinPlayer(tie = false) {
  const [g, s] = calendarRanks(true);
  const line = g.request.analysis!,
    stage = s.request.stages[0];
  line.within = ["player"];
  stage.rank!.within = ["player"];
  if (tie) {
    line.top = stage.rank!.top = 1;
    Object.assign(g.rows[1], {
      values: g.rows[0].values,
      value: g.rows[0].value,
      answer_value: g.rows[0].value,
    });
    s.rows[1].values.total_blk = s.rows[0].values.total_blk;
    for (const r of [g, s])
      for (const t of r.rows) {
        t.rank = t.evidence!.verified_rank = 1;
        t.tied = t.evidence!.verified_tied = 2;
      }
  }
  return [g, s] as const;
}
it.each(["Classic", "Comparison", "Context", "Minimal"])(
  "labels a player's own top seasons independently from each season's leaders in %s",
  (style) => {
    for (const tied of [false, true])
      for (const r of withinPlayer(tied)) {
        const a = answerFor(r);
        const v = a.ranking;
        expect(v?.chart?.map((p) => p.x.drill)).toEqual([0, 1]);
        expect(v?.entries[0]).not.toHaveProperty("group", "Pat Moss");
        expect(v?.chart?.[1].label).toMatch(/Pat Moss.*2024–25/);
        expect(v?.runner).toBeUndefined();
        const root = render(
          "view" in r ? (
            <StudyHeadline result={r} style={style} wording="unused" />
          ) : (
            <GameHeadline result={r} style={style} />
          ),
        ).container;
        for (const card of [root, copyCard(root)]) {
          expect(card).toHaveTextContent(/each player|per player/i);
          expect(card).toHaveTextContent(/Pat Moss.*2025–26.*40 BLK/i);
          if (tied)
            expect(card).toHaveTextContent(/tied.*2024–25|2024–25.*tied/i);
          expect(card).toHaveTextContent(/15 games per season.*6 unresolved/);
          expect(card).not.toHaveTextContent(
            /player seasons · |by season|within player|overall|second place/i,
          );
        }
        const f = graphic(r, undefined, undefined, undefined, a);
        expect(f.wording).toMatch(/per player|each player/i);
        expect(f.grid.rows[1][1]).toContain("2024–25");
      }
  },
);
it("previews settled firsts without treating an incomplete study as complete", () => {
  const [, s] = withinPlayer();
  s.stages[0].complete = s.complete = false;
  s.note_info = [{ code: "wider_qualification" }, null];
  s.notes = [
    "Wider qualification is uncertain outside these ranks.",
    "Additional coverage caveat.",
  ];
  const a = answerFor(s);
  expect(a.complete).toBe(false);
  expect(a.confirmed).toBeUndefined();
  expect(a.ranking?.warning).toMatch(/ranks confirmed.*6 unresolved.*outside/i);
  expect(a.ranking?.notices).toContain("Additional coverage caveat.");
  expect(a.ranking?.chart).toBeUndefined();
  for (const modify of [
    (r: StudyResult) => {
      r.rank_complete = false;
    },
    (r: StudyResult) => {
      r.membership_complete = false;
    },
    (r: StudyResult) => {
      r.rows[1].evidence.position_complete = false;
    },
    (r: StudyResult) => {
      r.rows[1].evidence.ties_complete = false;
    },
    (r: StudyResult) => {
      r.rows[0].evidence.uncertain_measures = ["total_blk"];
    },
    (r: StudyResult) => {
      r.rows[1].evidence.rank_range = [1, 2];
    },
    (r: StudyResult) => {
      r.stages[0].complete = true;
    },
    (r: StudyResult) => {
      r.stages[0].rank_complete = false;
    },
    (r: StudyResult) => {
      r.stages[0].excluded.unresolved = 0;
    },
  ]) {
    const other = structuredClone(s);
    modify(other);
    expect(answerFor(other).ranking).toBeUndefined();
  }
});

it.each([1, 2, 3])(
  "keeps seasonal ranks scoped when the first page holds %i of three credits",
  (size) => {
    for (const r of boundedSeasons()) {
      // 2024–25 is a verified tie that can change, 2025–26 is settled.
      const first = r.rows[0];
      r.rows.copyWithin(0, 1);
      r.rows[2] = first;
      r.rows.length = r.page_size = size;
      r.has_more = size < 3;
      const a = answerFor(r);
      expect(a.ranking?.chart).toBeUndefined();
      expect(a.rankedSamples).toBeUndefined();
      const h = render(
        "view" in r ? (
          <StudyHeadline result={r} style="Classic" wording="unused" />
        ) : (
          <GameHeadline result={r} style="Classic" />
        ),
      ).container;
      for (const el of [h, copyCard(h)]) {
        expect(el).toHaveTextContent(
          /most games with (8\+ AST|at least 8 assists)/i,
        );
        expect(el).toHaveTextContent(/3 unresolved/);
        if (size === 1) {
          expect(el).toHaveTextContent(
            /2024–25.*2 tied on verified games.*22 games/,
          );
          expect(el).toHaveTextContent(/tie may change/i);
          expect(el).not.toHaveTextContent(/Pat Moss|Fran Day|confirmed/i);
        } else {
          expect(el).toHaveTextContent(
            /Fran Day.*2024–25.*first.*tie.*22–23 games/i,
          );
        }
        if (size < 3) expect(el).toHaveTextContent(/more results/i);
      }
      const file = graphic(r, undefined, undefined, undefined, a);
      expect(file.wording).toMatch(/3 unresolved/);
      expect(file.grid.rows).toHaveLength(size);
    }
  },
);
it.each(["peers", "size", "offset", "count", "membership", "position"])(
  "declines a tie preview with invalid %s",
  (kind) => {
    for (const r of boundedSeasons()) {
      r.rows.splice(0, 1);
      r.rows.length = r.page_size = 1;
      r.has_more = true;
      const x = r.rows[0];
      if (kind === "peers") x.evidence!.verified_tied = 4;
      if (kind === "size") r.page_size = 2;
      if (kind === "offset") r.offset = 1;
      if (kind === "position") x.evidence!.verified_rank = 2;
      if (kind === "membership") x.evidence!.eligibility_complete = false;
      if (kind === "count") {
        if ("keys" in x) x.values.games = 0;
        else x.sample.performances = 0;
      }
      expect(answerFor(r).ranking).toBeUndefined();
    }
  },
);

it("labels cutoff risk and combines a verified game count with its possible range", () => {
  const [g, s] = boundedSeasons();
  for (const r of [g, s]) {
    const a = answerFor(r);
    const grid = graphic(r, undefined, undefined, undefined, a).grid;
    expect(grid.rows[1].join(" ")).toMatch(/First place uncertain/);
    expect(grid.columns.map((c) => c.name)).not.toContain("Sample");
    const feature = grid.columns.findIndex((c) => c.featured);
    expect(grid.rows[2][feature]).toMatch(/Possible 22–23/);
    if (!("view" in r)) {
      expect(grid.rows[2][feature]).toContain("22 verified");
      const body = render(
        <GameAnswer
          result={r}
          answer={a}
          tools={() => null}
          sorting={{ sortBy: vi.fn() }}
          onOpen={vi.fn()}
          onPage={vi.fn()}
        />,
      ).container;
      expect(body).toHaveTextContent("First place uncertain");
      expect(body).not.toHaveTextContent("May leave top 1");
    }
  }
  // If the credit and sample aren't the same quantity, keep the separate denominator.
  g.rows[1].sample.games = 19;
  expect(
    graphic(g, undefined, undefined, undefined, answerFor(g)).grid.columns.map(
      (c) => c.name,
    ),
  ).toContain("Sample");
});

it("keeps the pre-cutoff field size on ranking charts in either format", () => {
  for (const r of Object.values(topShooting())) {
    const graph = render(<AnswerChart answer={answerFor(r)} />).container;
    expect(graph).toHaveTextContent(
      "19 teams qualified · Through rank 2 including ties",
    );
  }
});

it.each(["Classic", "Minimal", "Context", "Comparison"])(
  "separates the best verified aggregate from an unresolved placement (%s)",
  (style) => {
    for (const total of [false, true])
      for (const r of openStandings(total)) {
        const a = answerFor(r);
        expect(a.ranking?.partial?.confirmed).toBe(false);
        expect(a.rankedSamples).toBeUndefined();
        expect(a.ranking?.chart).toBeUndefined();
        const el = render(
          "view" in r ? (
            <StudyHeadline result={r} style={style} wording="" />
          ) : (
            <GameHeadline result={r} style={style} />
          ),
        ).container;
        for (const v of [el, copyCard(el)]) {
          expect(v).toHaveTextContent(/highest verified|provisional/i);
          expect(v).toHaveTextContent(/rank 1–6/i);
          expect(v).toHaveTextContent(/5 possible|5 other/i);
          expect(v).toHaveTextContent(/West Hill/);
          expect(v).toHaveTextContent(
            total
              ? /Pat Moss.*40 BLK.*22 road games/i
              : /Pat Moss.*23.0 PPG.*2 bench appearances/i,
          );
          if (total)
            expect(v).toHaveTextContent(
              /15\+ (road )?games|Minimum 15 (road )?games/i,
            );
          expect(v).not.toHaveTextContent(
            /tied for first|first place confirmed|led the|single game|had the most|averaged the most|winner|#1\s*·/i,
          );
        }
        const { grid, wording } = graphic(
          r,
          undefined,
          undefined,
          undefined,
          a,
        );
        expect(grid.rows[0][0]).toMatch(/possible 1–6/i);
        expect(wording).toMatch(/provisional rank 1–6/i);
        expect(wording).toMatch(/West Hill/);
      }
  },
);

it("declines an inconsistent provisional aggregate order, qualification or row proof", () => {
  for (const change of [
    (r: StudyResult) => (r.rows[1].values.avg_pts = 50),
    (r: StudyResult) => (r.rows[0].evidence.verified_tied = 2),
    (r: StudyResult) => (r.rows[0].values.games = 0),
    (r: StudyResult) => (r.rows[0].evidence.eligibility_complete = false),
    (r: StudyResult) => (r.rows[0].evidence.rank_range = [2, 6]),
    (r: StudyResult) => r.rows[1].evidence.uncertain_measures.push("avg_pts"),
    (r: StudyResult) => (r.stages[0].additional_possible_groups = 3),
    (r: StudyResult) => (r.has_more = true),
    (r: StudyResult) => (r.drill = 1),
  ]) {
    const [, s] = openStandings();
    change(s);
    expect(answerFor(s).ranking?.partial).toBeUndefined();
  }
});
it("distinguishes a top list with no verified positions from a field with no qualifying subjects", () => {
  const [, r] = openStandings();
  r.rows = [];
  r.group_count = r.stages[0].groups = 0;
  r.note_info = [{ code: "no_positions" }];
  r.notes = ["No verified positions for the top 2 ranks."];
  const a = answerFor(r);
  expect(a.layout).toBe("empty");
  const el = render(
    <StudyHeadline result={r} style="Classic" wording="" />,
  ).container;
  for (const card of [el, copyCard(el)]) {
    expect(card).toHaveTextContent(/Highest PPG/i);
    expect(card).toHaveTextContent(/No confirmed positions/i);
    expect(card).toHaveTextContent(/5 players.*West Hill/i);
    expect(card).toHaveTextContent(/2025–26 regular season.*bench/i);
    expect(card).not.toHaveTextContent(/0 players|no qualifying|groups/i);
  }
  r.rank_complete = true;
  expect(answerFor(r).empty).toBeUndefined();
});

it("gives each tied team its own crest and keeps the approved fallback in the copy", () => {
  const [, s] = ranking("team");
  for (const row of s.rows) {
    row.rank = row.evidence.verified_rank = 1;
    row.tied = row.evidence.verified_tied = 2;
    row.values.fg3_pct = s.rows[0].values.fg3_pct;
    row.rate_inputs = s.rows[0].rate_inputs;
  }
  expect(answerFor(s).ranking?.tied).toBe(2);
  const tree = render(
    <StudyHeadline result={s} style="Classic" wording="" />,
  ).container;
  for (const root of [tree, copyCard(tree)]) {
    expect(
      [...root.querySelectorAll(".matchArt .crest")].map((v) => v.textContent),
    ).toEqual(["MIA", "MIL"]);
  }
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "identifies who competed in a club's individual-game ranking before the table in %s",
  (style) => {
    const [g, s] = isolatedPerformances(undefined, true);
    const stage = s.request.stages[0];
    if (stage.kind !== "games") throw Error();
    stage.team_ids = g.request.team_ids = [1610612748];
    for (const r of [g, s]) {
      const a = answerFor(r);
      const v = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="unreliable" style={style} />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      );
      for (const el of [v.container, copyCard(v.container)]) {
        expect(el).toHaveTextContent(
          /Pat Moss.*Among Miami Heat players.*48 PTS/i,
        );
        expect(el).not.toHaveTextContent(
          /For the Miami Heat|league.wide|personal best/i,
        );
      }
      const table = graphic(r, undefined, undefined, undefined, a);
      expect(table.wording).toMatch(/Miami Heat players/);
    }
  },
);
it("keeps the selected player's appearances distinct from a ranking across the roster", () => {
  const [g, s] = isolatedPerformances(undefined, true);
  const stage = s.request.stages[0];
  if (stage.kind !== "games") throw Error();
  stage.team_ids = g.request.team_ids = [1610612748];
  stage.player_ids = g.request.player_ids = [g.rows[0].player_id!];
  for (const r of [g, s]) {
    const [x, y] = r.rows;
    if ("keys" in y && "keys" in x) {
      y.keys.player = x.keys.player;
      y.labels.player = x.labels.player;
    } else if ("sample" in y && "sample" in x) {
      y.player_name = x.player_name;
      y.player_id = x.player_id;
      y.group!.player = x.group!.player;
    }
    const a = answerFor(r);
    expect(a.ranking?.standalone).toMatch(/Pat Moss only/);
    expect(a.ranking?.standalone).not.toMatch(/Heat players|Across players/i);
  }
});

it("does not claim a club-wide high over conflicting source clubs", () => {
  const [game, study] = isolatedPerformances(undefined, true);
  const stage = study.request.stages[0];
  if (stage.kind !== "games") throw Error();
  stage.team_ids = game.request.team_ids = [1610612752];
  for (const r of [game, study]) expect(answerFor(r).ranking).toBeUndefined();
});

it.each(["ts_pct", "efg_pct"] as const)(
  "rejects impossible %s leaders without discarding unrelated verified rows",
  (key) => {
    for (const fault of [
      "zero",
      "different",
      "volume",
      "fractional",
      "second",
      "valid",
    ]) {
      const { g, s } = topShooting();
      const stage = s.request.stages[0];
      if (stage.kind !== "games") throw Error();
      stage.measures = g.request.analysis!.measures = [key];
      g.request.analysis!.rank_by = stage.rank!.column = key;
      g.request.metric = key;
      g.request.analysis!.minimums = stage.minimums = [
        { minimum: 200, stat: "fga", by: ["team"] },
      ];
      s.columns[key] = { ...s.columns.fg3_pct, label: key };
      for (const [i, game] of g.rows.entries()) {
        const study = s.rows[i];
        const inputs: [number, number] =
          key === "ts_pct"
            ? [310 - i, 2 * (240 + 0.44 * 20)]
            : [142.5 - i, 240];
        game.values = study.values = {
          ...study.values,
          [key]: inputs[0] / inputs[1],
        };
        game.sample.totals = {
          fga: fault === "volume" && !i ? 12 : 240,
          fta: 20,
        };
        const pair: [number, number] =
          i === 1
            ? fault === "second"
              ? [0, 0]
              : inputs
            : fault === "different"
              ? [inputs[0] + 10, inputs[1]]
              : fault === "zero"
                ? [0, 0]
                : fault === "fractional"
                  ? [inputs[0] / 8, inputs[1] / 8]
                  : inputs;
        game.rate_inputs = study.rate_inputs = { [key]: pair };
        study.values.total_fga = game.sample.totals.fga;
        study.values.total_fta = 20;
      }
      for (const r of [g, s]) {
        const a = answerFor(r);
        const c = render(
          "view" in r ? (
            <StudyHeadline result={r} wording="" />
          ) : (
            <GameHeadline result={r} />
          ),
        ).container;
        for (const el of [c, copyCard(c)]) {
          if (fault === "valid") expect(el).toHaveTextContent(/#1/);
          else {
            expect(el, fault).toHaveTextContent(/cannot verify/i);
            expect(el, fault).not.toHaveTextContent(
              /#1|highest|first place|no attempts/i,
            );
          }
        }
        if (fault !== "valid") expect(a.ranking?.chart).toBeUndefined();
        if (!["valid", "second"].includes(fault))
          expect(a.shooting?.inputs(r.rows[0]).basis).toBe(
            "Attempts unavailable",
          );
      }
    }
  },
);

it.each(["Q4", "H2", "OT"] as const)(
  "distinguishes a %s average from a single-game high, even for a single appearance",
  (period) => {
    const [g, s] = ranking();
    g.request.period = period;
    g.request.steps = [];
    const q = s.request.stages[0];
    if (q.kind !== "games") throw Error();
    q.period = period;
    q.steps = [];
    s.columns.avg_pts.unit = period === "H2" ? "PTS/H" : "PTS/Q";
    for (const r of [g, s]) {
      r.notes = ["Only activity counts"];
      r.note_info = [{ code: "period_activity" }];
      if ("view" in r) r.rows[0].values.games = 1;
      else r.rows[0].sample.performances = r.rows[0].sample.games = 1;
      for (const style of ["Classic", "Comparison", "Context", "Minimal"]) {
        const el = render(
          "view" in r ? (
            <StudyHeadline result={r} style={style} wording="" />
          ) : (
            <GameHeadline result={r} style={style} />
          ),
        ).container;
        for (const card of [el, copyCard(el)]) {
          expect(card.querySelector(".hero")).toHaveTextContent(
            /average.*23.0.*1 game/i,
          );
          expect(card.querySelector(".hero")).toHaveTextContent(
            "1 game with " + period + " activity",
          );
          expect(card).toHaveTextContent(/playing time or a credited play/i);
          expect(card).toHaveTextContent(/No minimum games/i);
          if (style === "Classic")
            expect(card.querySelector(".matchSummary")).toHaveTextContent(
              /Moss.*(single|one) (game|appearance)/i,
            );
        }
      }
    }
  },
);
it("presents the actual qualifying box line alongside the count and explains the tie at the end of a limited table", () => {
  const [g] = ranking();
  Object.assign(g.request, {
    steps: [
      { stat: "ast", min_value: 11 },
      { stat: "tov", max_value: 0 },
    ],
    calculation: "count",
    limit: 2,
  });
  g.has_more = false;
  const sample = [8, 6];
  g.rows.forEach((x, i) => {
    x.value =
      x.answer_value =
      x.sample.performances =
      x.sample.games =
        sample[i];
    x.tied = x.evidence!.verified_tied = i ? 4 : 1;
  });
  const card = render(<GameHeadline result={g} />).container;
  expect(card.querySelector(".hero")).toHaveTextContent(
    /11\+ AST.*no turnovers/i,
  );
  expect(card).toHaveTextContent(/1 of 4.*tied for 2nd/i);
  expect(card).not.toHaveTextContent(/cutoff ties/i);
  expect(
    graphic(g, undefined, undefined, undefined, answerFor(g)).wording,
  ).toMatch(/1 of 4.*tied for 2nd/i);
});

it("distinguishes a cut tie in the table from the two whole positions in its chart", () => {
  const [g] = ranking();
  g.request.limit = 3;
  g.page_size = 3;
  g.has_more = false;
  const x = structuredClone(g.rows[1]);
  Object.assign(x, {
    player_id: 999,
    player_name: "Pine Brook",
    group: { player: 999 },
    value: 20,
    answer_value: 20,
    rank: 3,
    tied: 2,
  });
  x.sample.total = 160;
  x.sample.average = 20;
  x.evidence!.verified_rank = 3;
  x.evidence!.verified_tied = 2;
  g.rows.push(x);
  const a = answerFor(g);
  expect(a.ranking?.chart).toHaveLength(2);
  expect(a.ranking?.standalone).toMatch(/1 of 2 tied for 3rd/i);
  expect(a.ranking?.standalone).not.toMatch(/table shows/i);
  const chart = render(<AnswerChart answer={a} />).container;
  expect(chart).toHaveTextContent(/table.*1 of 2 tied for 3rd/i);
  expect(chart).not.toHaveTextContent("Pine Brook");
});

function partialGrid(g: GameResult) {
  return render(
    <GameAnswer
      result={g}
      answer={answerFor(g)}
      tools={() => null}
      sorting={{ sortBy: vi.fn() }}
      onOpen={vi.fn()}
      onPage={vi.fn()}
    />,
  ).container.querySelector("tbody");
}

it("labels a supporting points subtotal when only the average has bounds", () => {
  const [g] = openStandings();
  const row = g.rows[0];
  const e = row.evidence!;
  e.sample_complete = false;
  e.uncertain_measures = ["avg_pts"];
  e.value_ranges = { avg_pts: [21, 25] };
  expect(partialGrid(g)).toHaveTextContent("46 verified");
  e.value_ranges.total_pts = [46, 65];
  e.uncertain_measures.push("total_pts");
  expect(partialGrid(g)).toHaveTextContent("Possible 46–65");
});

it("retains verified makes and attempts without certifying an incomplete sample", () => {
  const [g] = ranking("team");
  delete g.request.analysis;
  g.complete = false;
  const row = g.rows[0];
  delete row.rate_inputs;
  delete row.values;
  row.sample.numerator = 5;
  row.sample.denominator = 11;
  row.value = row.answer_value = 5 / 11;
  const e = row.evidence!;
  e.sample_complete = false;
  e.uncertain_measures = ["fg3_pct"];
  expect(partialGrid(g)).toHaveTextContent("5 3PM / 11 3PA verified");
  const rows = graphic(g, undefined, undefined, undefined, answerFor(g)).grid
    .rows;
  expect(rows[0].join(" ")).toContain("Verified · 5 3PM / 11 3PA");
  e.rate_ranges = { fg3_pct: [null, [11, 14]] };
  expect(partialGrid(g)).toHaveTextContent("5 3PM / 11–14 3PA");
});

it("vetoes impossible positions before any fallback can claim first place", () => {
  for (const r of provisionalGames(true)) {
    r.rows[0].evidence!.rank_range = [2, 3];
    const a = answerFor(r);
    expect(a.layout).toBe("conflict");
    const el = render(
      "view" in r ? (
        <StudyHeadline result={r} wording="" />
      ) : (
        <GameHeadline result={r} />
      ),
    ).container;
    for (const v of [el, copyCard(el)])
      expect(v).not.toHaveTextContent(/First place|ranks first|leads/i);
  }
});

it("bounds ranks only against a known full population", () => {
  const [g, s] = openStandings();
  for (const r of [g, s]) {
    r.rows[0].evidence!.rank_range = [1, 10];
    expect(answerFor(r).layout).not.toBe("conflict");
    if ("view" in r) delete r.request.stages[0].rank!.top;
    else delete r.request.limit;
    expect(answerFor(r).layout).toBe("conflict");
    r.rows[0].evidence!.rank_range = [1, 7];
    expect(answerFor(r).layout).not.toBe("conflict");
  }
});

it("keeps a coded additions notice when the annotated count disagrees", () => {
  const [r] = provisionalGames(false);
  r.note_info![1] = { code: "possible_additions", count: 7 };
  r.notes[1] = "Seven further possibilities are being checked.";
  const view = render(<GameHeadline result={r} />).container;
  for (const v of [view, copyCard(view)])
    expect(v).toHaveTextContent(r.notes[1]);
});

it.each(["Classic", "Context", "Minimal", "Comparison"])(
  "identifies the archive interval on a single career performance across %s and Share",
  (style) => {
    const [r] = ranking("game");
    Object.assign(r.request, {
      player_ids: [203],
      season: "1999-00",
      end_season: "2025-26",
      limit: 1,
      include_ties: true,
    });
    r.has_more = false;
    r.rows = r.rows.slice(0, 1);
    r.notes = ["The wording is immaterial."];
    r.note_info = [{ code: "career" }];
    r.group_count = 1;
    r.complete = r.membership_complete = true;
    const ui = render(<GameHeadline result={r} style={style} />).container;
    for (const v of [ui, copyCard(ui)]) {
      expect(v).toHaveTextContent(/Pat Moss.*48 PTS/);
      expect(v).toHaveTextContent(
        /coverage.*1999–00 through 2025–26 regular season/i,
      );
      expect(v).not.toHaveTextContent(/1999-00|2025-26|1999.*1999|immaterial/);
    }
    expect(graphic(r).wording).toMatch(/1999–00 through 2025–26/);
    expect(r.request.season).toBe("1999-00");
  },
);

it("bounds a best season by the seasons that were searched", () => {
  for (const r of calendarRanks())
    expect(answerFor(r).ranking?.story).toMatch(
      /Moss had the most blocks in a single qualifying regular season in road games from 2024–25 through 2025–26\.$/,
    );
  const story = (edit: (q: GameResult["request"]) => void) => {
    const [r] = calendarRanks();
    edit(r.request);
    return answerFor(r).ranking?.story;
  };
  expect(
    story((q) => (q.steps = [{ field: "role", value: "bench" }])),
  ).toContain("season off the bench from");
  expect(
    story((q) => (q.steps = [{ field: "rookie", value: "yes" }])),
  ).toContain("season as a rookie from");
  expect(story((q) => (q.season_type = "Playoffs"))).toContain(
    "single qualifying postseason in road games from",
  );
  expect(story((q) => (q.steps = [{ last: 10 }]))).toContain(
    "season in their last 10 games from",
  );
  expect(story((q) => (q.start_date = "2025-01-01"))).toMatch(
    /in road games since Jan 1, 2025\.$/,
  );
});
