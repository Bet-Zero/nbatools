import Research from "./Research";
import { localStudyPage } from "../../lib/collection";
import AnswerChart from "./AnswerChart";
import { previousFocus } from "../../lib/studies";
import { planStudy } from "./presentation";
import { fireEvent, render } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import { newRequest } from "../../lib/search";
import type { GameResult } from "../../api/search";
import type { StudyResult } from "../../api/study";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import { answerFor } from "./answer";
import { evidence } from "./evidence";
import { copyCard } from "./snapshot";
import { orderedGroups } from "../../lib/groupDisplay";

function field(kind: "opponent" | "month" | "team", ranked = true) {
  const season = "2025-26",
    season_type = "Regular Season",
    by = ["player", kind];
  const common = {
    season,
    season_type,
    player_ids: [79],
    subject: "player",
    steps: [{ stat: "reb", min_value: 4 }],
  };
  const status = {
    complete: true,
    membership_complete: true,
    rank_complete: ranked ? true : null,
    additional_possible_groups: 0,
  };
  const base = {
    ...status,
    generation: "stats",
    cutoff: "2026-02-20",
    group_count: 2,
    offset: 0,
    page_size: 25,
    notes: [],
    has_more: false,
    possible_entrants: [],
  };
  const floors = kind === "opponent" ? [{ stat: "games", minimum: 3, by }] : [];
  const rank = ranked ? "desc" : null;
  const stage = {
    ...common,
    kind: "games",
    name: "basic",
    measures: ["avg_ast"],
    by,
    minimums: floors,
    ...(rank && { rank: { column: "avg_ast", order: rank } }),
  };
  const samples = [0, 1].map((i) => {
    const group =
      kind !== "month"
        ? i
          ? 1610612748
          : 1610612745
        : i
          ? "2025-12"
          : "2026-02";
    const label = kind !== "month" ? (i ? "MIA" : "HOU") : group;
    const keys = { player: 79, [kind]: group };
    const played = 3 + i;
    const start = (i ? "2025-12" : "2026-02") + "-01",
      end = (i ? "2025-12" : "2026-02") + "-11";
    const position = ranked ? i + 1 : null,
      tied = ranked ? 1 : null;
    const evidence = {
      eligibility_complete: true,
      membership_complete: true,
      sample_complete: true,
      uncertain_measures: [],
      value_ranges: {},
      verified_rank: position,
      verified_tied: tied,
      position_complete: ranked || null,
      ties_complete: ranked || null,
    };
    const player = "Terrence West";
    return {
      label,
      keys,
      player,
      played,
      start,
      end,
      avg: (i ? 19 : 17) / played,
      placement: { rank: position, tied, evidence },
    };
  });
  const game = {
    ...base,
    unit: "APG",
    matched: { performances: 7 },
    qualified: {
      performances: 7,
      average: 36 / 7,
      games: 7,
      players: 1,
      total: 36,
    },
    request: {
      ...newRequest(),
      ...common,
      group_by: by,
      metric: "ast",
      rank,
      calculation: "average",
      analysis: {
        version: "1",
        measures: ["avg_ast"],
        having: [],
        within: [],
        minimums: floors,
        ...(ranked && { rank_by: "avg_ast" }),
      },
    },
    rows: samples.map(
      ({ player, keys, label, avg, placement, start, end, played }, i) => ({
        ...placement,
        group: keys,
        player_id: 79,
        player_name: player,
        label: player + " · " + label,
        game_ids: Array.from({ length: played }, (_, j) => "g" + i + j),
        team_abbrs: kind === "team" ? [String(label)] : ["NYK"],
        values: { avg_ast: avg },
        value: avg,
        rate_inputs: {},
        sample: {
          games: played,
          performances: played,
          players: 1,
          start_date: start,
          end_date: end,
          total: avg * played,
          average: avg,
        },
      }),
    ),
  } as unknown as GameResult;
  const study = {
    ...base,
    request: { version: "2", stages: [stage] },
    view: "basic",
    stages: [
      { ...stage, ...status, keys: by, groups: 2, excluded: { unresolved: 0 } },
    ],
    columns: {
      games: { label: "Games", unit: "games", precision: 0 },
      avg_ast: { label: "custom", unit: "AST/G", precision: 2 },
    },
    rows: samples.map(
      ({ player, keys, label, avg, placement, start, end, played }) => ({
        ...placement,
        keys,
        labels: { player, [kind]: label },
        context: {},
        missing: [],
        rate_inputs: {},
        values: {
          avg_ast: avg,
          games: played,
          first_date: start,
          last_date: end,
        },
      }),
    ),
  } as unknown as StudyResult;
  return { game, study: structuredClone(study) };
}
it("explains an empty opponent ranking with the subject, requested stat and floor in either format", () => {
  const { game, study } = field("opponent");
  const empty = { ...study, group_count: 0, rows: [] };
  Object.assign(game, {
    group_count: 0,
    rows: [],
    identities: { players: [{ id: 79, name: "Terrence West" }], teams: [] },
  });
  game.qualified.performances = 0;
  const focus = previousFocus(empty, study);
  expect(focus).toEqual({
    keys: { player: 79 },
    labels: { player: "Terrence West" },
  });
  expect(
    previousFocus({ ...empty, generation: "changed" }, study),
  ).toBeUndefined();
  const plan = planStudy(empty, [focus!]);
  for (const h of [
    headline(game),
    render(<StudyHeadline plan={plan} result={empty} wording="a question" />)
      .container,
  ]) {
    for (const v of [h, copyCard(h)]) {
      expect(v).toHaveTextContent("Terrence West");
      expect(v).toHaveTextContent("No qualifying opponents");
      expect(v).toHaveTextContent(/highest APG/i);
      expect(v).toHaveTextContent(/3 games per opponent/);
      expect(v).toHaveTextContent(/4\+ REB|4 rebounds/i);
      expect(v).not.toHaveTextContent(/0 groups|79|0 games|0\.0 APG/i);
    }
  }
  expect(answerFor({ ...empty, complete: false }).layout).toBeFalsy();
});
function headline(r: GameResult | StudyResult, style = "Classic") {
  return render(
    "view" in r && r.view ? (
      <StudyHeadline result={r} style={style} wording="Summary" />
    ) : (
      <GameHeadline result={r as GameResult} style={style} />
    ),
  ).container;
}
it.each(["Classic", "Minimal", "Comparison", "Context"])(
  "reports the qualifying opponent, not a rank of the player in %s",
  (style) => {
    for (const r of Object.values(field("opponent"))) {
      const card = headline(r, style);
      for (const surface of [card, copyCard(card)]) {
        expect(surface).toHaveTextContent("Terrence West");
        expect(surface).toHaveTextContent(/against HOU|vs\.? HOU/i);
        expect(surface).toHaveTextContent(/highest APG by opponent/i);
        if (style === "Classic")
          expect(surface).toHaveTextContent("against the Houston Rockets");
        expect(surface).toHaveTextContent("5.7 APG");
        if (style === "Comparison")
          expect(surface).toHaveTextContent(
            /5\.7 APG.*3 games.*Second.*MIA.*4 games/,
          );
        expect(surface).toHaveTextContent(/highest|most/i);
        expect(surface).toHaveTextContent(/3 games per opponent/i);
        expect(surface).toHaveTextContent("4+ REB");
        expect(surface).toHaveTextContent("2025–26");
        expect(surface).not.toHaveTextContent(
          /groups|custom|rank by|basic|player ×/i,
        );
      }
      const graphic = evidence(
        r,
        undefined,
        undefined,
        undefined,
        answerFor(r),
      );
      expect(graphic.wording).toMatch(/3 games per opponent/i);
      expect(graphic.grid.columns.map((x) => x.name).slice(0, 4)).toEqual([
        "Rank",
        "Opponent",
        "GP",
        "APG",
      ]);
      expect(graphic.grid.rows[0].slice(1, 4)).toEqual(["HOU", "3", "5.7"]);
    }
  },
);
it("keeps the scoped opponent examples in the same order when only the table was sorted", () => {
  const { study: r } = field("opponent", false);
  const change = localStudyPage(r, {
    generation: r.generation,
    request: r.request,
    view: r.view,
    order_by: "games",
  })!;
  const reversed = localStudyPage(change, {
    generation: r.generation,
    request: r.request,
    view: r.view,
    order_by: "-games",
  })!;
  expect(reversed.rows.map((x) => x.drill_index)).toEqual([1, 0]);
  const a = answerFor(reversed);
  expect(a.field?.points.map((p) => p.label)).toEqual(["HOU", "MIA"]);
  expect(a.locate(reversed.rows[0])?.drill).toBe(1);
  expect(headline(reversed).textContent).toBe(headline(r).textContent);
  const image = evidence(reversed, undefined, undefined, undefined, a);
  expect(image.grid.rows.map((x) => x[0])).toEqual(["MIA", "HOU"]);
  expect(image.label).toMatch(/Sorted by.*(games|GP)/i);
});
it("shows true ties with both samples, and withholds a leader if rank proof is lost", () => {
  for (const r of Object.values(field("opponent"))) {
    for (const x of r.rows) {
      x.rank = 1;
      x.tied = 2;
      if ("sample" in x) {
        x.value = 5;
        x.sample.total = 5 * x.sample.performances;
      }
      x.values!.avg_ast = 5;
      x.evidence!.verified_rank = 1;
      x.evidence!.verified_tied = 2;
    }
    expect(headline(r)).toHaveTextContent(/tied/i);
    expect(headline(r)).toHaveTextContent("MIA");
    expect(headline(r)).toHaveTextContent("HOU");
    r.rank_complete = false;
    r.complete = false;
    r.rows[0].evidence!.position_complete = false;
    expect(headline(r)).not.toHaveTextContent(
      /highest APG|averaged the most|tied for first/i,
    );
  }
});
it("keeps the requested month order without treating missing months as zeroes", () => {
  for (const r of Object.values(field("month", false))) {
    expect(orderedGroups(r).rows.map((x) => x.drill_index)).toEqual([1, 0]);
    const card = headline(r);
    for (const surface of [card, copyCard(card)]) {
      expect(surface).toHaveTextContent(
        /APG by month.*Dec 2025 4.8.*Feb 2026 5.7/i,
      );
      expect(surface).toHaveTextContent(/Jan 2026/);
      expect(surface).toHaveTextContent(/No (matching games|result)/);
      expect(surface).not.toHaveTextContent(
        /January 0|Jan 2026 0|best|leader|winner|custom/i,
      );
      expect(surface).toHaveTextContent(/4\+ REB|4 rebounds/);
    }
  }
});
function multipleMonths() {
  const { study, game } = field("month", false);
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.measures = game.request.analysis!.measures = ["avg_ast", "avg_reb"];
  study.columns.avg_reb = { ...study.columns.avg_ast, unit: "REB/G" };
  for (const r of [game, study]) {
    for (const [i, row] of r.rows.entries()) {
      row.values!.avg_reb = i ? 6.25 : 7;
    }
  }
  return { study, game };
}
it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "shows both requested averages in date order with the missing month in %s",
  (style) => {
    const { game, study } = multipleMonths();
    for (const r of [game, study]) {
      const card = headline(r, style);
      for (const c of [card, copyCard(card)]) {
        expect(c).toHaveTextContent(
          /APG.*RPG.*Dec 2025.*4\.8.*6\.3.*Feb 2026.*5\.7.*7\.0/,
        );
        expect(c).toHaveTextContent(/Jan 2026/);
        expect(c).not.toHaveTextContent(/Jan 2026 0|Also in the table|winner/);
      }
    }
  },
);
it("joins verified final counts on the calendar only, preserving the measures and their game controls", () => {
  const { study } = multipleMonths();
  const stage = study.request.stages[0];
  if (stage.kind !== "games") throw Error();
  stage.measures = ["losses", "avg_ast", "wins"];
  for (const [i, row] of study.rows.entries()) {
    row.values.losses = 1;
    row.values.wins = i + 2;
  }
  for (const [key, unit] of [
    ["wins", "W"],
    ["losses", "L"],
  ]) {
    study.columns[key] = {
      label: "ignored",
      precision: 0,
      unit,
      dimension: unit,
    };
  }
  const a = answerFor(study);
  const c = headline(study);
  expect(c).toHaveTextContent(
    /W–L.*APG.*Dec 2025.*3–1.*4.8.*Feb 2026.*2–1.*5.7/,
  );
  expect(c).toHaveTextContent("Jan 2026");
  expect(a.field?.points.map((p) => p.x.drill)).toEqual([1, 0]);
  expect(a.measures.map((m) => m.key)).toEqual(stage.measures);
  const grid = evidence(study, undefined, planStudy(study)).grid;
  expect(grid.columns.map((c) => c.name)).toEqual(
    expect.arrayContaining(["Losses", "APG", "Wins"]),
  );
  study.columns.win_pct = {
    label: "ignored",
    precision: 2,
    unit: "fraction",
    dimension: "win_pct",
  };
  for (const [i, row] of study.rows.entries()) {
    row.values.win_pct = (i + 2) / (i + 3);
    row.rate_inputs = { win_pct: [i + 2, i + 3] };
  }
  stage.measures.unshift("win_pct");
  expect(headline(study)).toHaveTextContent(
    /Win %.*APG.*Dec 2025.*75.0%.*3–1.*4.8.*Feb 2026.*66.7%.*2–1.*5.7/,
  );
  stage.measures.push(stage.measures.shift()!);
  expect(headline(study)).toHaveTextContent(
    /W–L.*APG.*Dec 2025.*3–1.*75.0%.*4.8/,
  );
  study.rows[1].values.win_pct = 1;
  expect(headline(study)).not.toHaveTextContent("3–1");
  study.rows[1].values.losses = 2;
  expect(headline(study)).not.toHaveTextContent("3–2");
});
it("distinguishes a whole-season floor from one on each opponent", () => {
  const { study, game } = field("opponent");
  game.request.analysis!.minimums[0].by = ["player"];
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.minimums![0].by = ["player"];
  for (const r of [game, study]) {
    const card = headline(r);
    expect(card).not.toHaveTextContent(/3 games per opponent/i);
    expect(card).toHaveTextContent(/3 games (per player|overall)/i);
  }
});

it("rejects colliding drills, inconsistent identities and unjustified ties", () => {
  for (const r of Object.values(field("opponent"))) {
    r.rows[0].drill_index = 1;
    expect(answerFor(r).field).toBeUndefined();
    r.rows[0].drill_index = 0;
    r.rows[0].tied = 2;
    expect(answerFor(r).field).toBeUndefined();
    r.rows[0].tied = 1;
    const row = r.rows[0];
    if ("sample" in row) row.group!.player = 45;
    else row.keys.player = 45;
    expect(answerFor(r).field).toBeUndefined();
  }
});
it("binds a re-ordered month to the correct value in an exported subset", () => {
  for (const r of Object.values(field("month", false))) {
    const sorted = orderedGroups(r);
    sorted.rows = sorted.rows.slice(0, 1);
    const file = evidence(
      sorted,
      undefined,
      undefined,
      undefined,
      answerFor(r),
    );
    expect(file.grid.rows).toHaveLength(1);
    expect(file.grid.rows[0].slice(0, 3)).toEqual(["Dec 2025", "4", "4.8"]);
    expect(file.wording).toContain("Jan 2026");
  }
});
it("never upgrades filtered or incomplete periods into nonappearances", () => {
  for (const r of Object.values(field("month", false))) {
    if ("view" in r) r.stages[0].excluded = { minimum_or_keys: 2 };
    else r.request.minimum = 3;
    const card = headline(r);
    expect(card).toHaveTextContent("No result for Jan 2026");
    expect(card).not.toHaveTextContent(/No matching games|No appearances/);
  }
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps a top cutoff distinct from the opponent floor in %s and in downloads",
  (style) => {
    const { game, study } = field("opponent");
    game.request.analysis!.top = 2;
    study.request.stages[0].rank!.top = 2;
    for (const r of [game, study]) {
      const c = headline(r, style);
      for (const e of [c, copyCard(c)]) {
        expect(e).toHaveTextContent(/3 games per opponent/i);
        expect(e).toHaveTextContent(/rank 2 including ties/i);
      }
      const plan = "view" in r ? planStudy(r) : undefined;
      expect(
        evidence(r, undefined, plan, undefined, answerFor(r)).wording,
      ).toMatch(/rank 2 including ties/i);
    }
    game.request.analysis = undefined;
    game.request.limit = 2;
    game.request.include_ties = false;
    expect(headline(game, style)).toHaveTextContent(
      /Top 2.*tie for 2nd may extend beyond the list/i,
    );
    game.request.limit = 5;
    const short = headline(game, style);
    expect(short).toHaveTextContent(/Top 5 requested.*2 results/i);
    expect(short).not.toHaveTextContent(
      /cutoff ties may be omitted|may extend beyond the list/i,
    );
  },
);

it("keeps the last season's data cutoff on the pooled context line on both contracts", () => {
  const { game, study } = field("month", false);
  game.matched.games = 7;
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  for (const q of [s, game.request]) {
    q.season = "2024-25";
    q.end_season = "2025-26";
  }
  for (const r of [game, study]) {
    const a = answerFor(r);
    expect(a.field?.summary).toMatch(/5\.1 APG.*As of Feb 20, 2026/);
    for (const style of ["Classic", "Minimal", "Context", "Comparison"])
      expect(copyCard(headline(r, style))).toHaveTextContent(
        /As of Feb 20, 2026/,
      );
  }
});

it("shows one data boundary on the whole card while preserving independent dates", () => {
  const { game, study } = field("month", false);
  game.matched.games = 7;
  study.stages[0].notes = [];
  study.unmatched = {};
  study.withheld = [];
  for (const r of [game, study]) {
    const source = "view" in r ? r.request.stages[0] : r.request;
    Object.assign(source, { season: "2024-25", end_season: "2025-26" });
    r.notes = ["Through 2024-25. Report dated 2025-02-01."];
    r.note_info = [{ code: "history" }];
    const page = render(
      <Research
        result={r}
        onOpen={vi.fn()}
        onPage={vi.fn()}
        wording=""
        steps={[]}
        bookmarked={false}
        apply={vi.fn()}
        ask={vi.fn()}
        save={vi.fn()}
        edit={vi.fn()}
        manage={null}
      />,
    );
    const el = page.container.querySelector<HTMLElement>(".answerCard")!;
    for (const card of [el, copyCard(el)]) {
      expect(card).toHaveTextContent(/2024–25 through 2025–26/);
      expect(card).toHaveTextContent(/Data through Feb 20, 2026/);
      expect(card.textContent?.match(/Feb\s20,\s2026/g)).toHaveLength(1);
      expect(card).toHaveTextContent(
        "Through 2024–25. Report dated 2025-02-01.",
      );
    }
    page.unmount();
  }
});

it("restores the exact overall instead of averaging monthly averages", () => {
  for (const r of Object.values(field("month", false))) {
    if (!("view" in r)) r.matched.games = 7;
    const a = answerFor(r);
    expect(a.field?.story).toContain("averaged 5.1 assists in 7 games");
    expect(a.field?.summary).toContain("5.1 APG");
    const card = headline(r);
    expect(copyCard(card)).toHaveTextContent(
      /5\.1 assists.*7 games.*4 rebounds/,
    );
  }
});
it.each(["rounded", "omissions", "period", "inconsistent dates", "qualified"])(
  "does not infer whole credits from %s groups",
  (kind) => {
    const { study: r } = field("month", false);
    const s = r.request.stages[0];
    if (s.kind !== "games") throw Error();
    if (kind === "rounded") r.rows[0].values.avg_ast = 5.67;
    if (kind === "omissions") r.stages[0].excluded = { calculated_filters: 2 };
    if (kind === "period") s.period = "OT";
    if (kind === "inconsistent dates")
      r.rows[1].values.first_date = "2025-11-30";
    if (kind === "qualified")
      s.having = [{ column: "games", op: "ge", value: 2 }];
    expect(answerFor(r).field?.story ?? "").not.toContain("averaged");
  },
);
function shootingField(tied: boolean) {
  const { study, game } = field(tied ? "opponent" : "month", tied);
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  const key = "ft_pct" as const;
  game.request.metric = key;
  game.request.calculation = "rate";
  game.unit = "FT%";
  game.request.analysis!.measures = s.measures = [key];
  if (s.rank) game.request.analysis!.rank_by = s.rank.column = key;
  delete study.columns.avg_ast;
  study.columns[key] = {
    unit: "fraction",
    label: "FT%",
    precision: 2,
    dimension: key,
  };
  game.matched.games = 7;
  for (const r of [study, game]) {
    r.rows.forEach((x, i) => {
      const d = i ? 9 : 3,
        n = tied ? d : i ? 5 : 2;
      Object.assign(x, {
        values: { ...x.values, [key]: n / d },
        rate_inputs: { [key]: [n, d] },
      });
      if ("sample" in x) {
        x.value = x.answer_value = n / d;
        Object.assign(x.sample, {
          average: n / d,
          numerator: n,
          denominator: d,
        });
      }
      if (tied) {
        x.rank = 1;
        x.tied = 2;
        x.evidence!.verified_rank = 1;
        x.evidence!.verified_tied = 2;
      }
    });
  }
  return { study, game };
}
it.each(["Classic", "Minimal", "Comparison", "Context"])(
  "anchors each tied shooting percentage to its own attempts in %s",
  (style) => {
    for (const r of Object.values(shootingField(true))) {
      const el = headline(r, style);
      for (const e of [el, copyCard(el)]) {
        expect(e).toHaveTextContent(/HOU.*100\.0%.*3\/3/);
        expect(e).toHaveTextContent(/MIA.*100\.0%.*9\/9/);
      }
    }
  },
);
it("pools actual makes and attempts, not unweighted percentages", () => {
  for (const r of Object.values(shootingField(false))) {
    const a = answerFor(r);
    expect(a.field?.story).toMatch(/58.3%.*7 of 12 attempts/);
    const el = headline(r);
    expect(el).toHaveTextContent(/55.6%.*5\/9/);
    expect(el).toHaveTextContent(/66.7%.*2\/3/);
  }
});

it("keeps dated results and scopes a visible page without treating missing rows as missing games", () => {
  for (const r of Object.values(field("month", false))) {
    r.group_count = 7;
    r.has_more = true;
    r.offset = 2;
    r.page_size = 2;
    if ("view" in r) r.stages[0].groups = 7;
    const a = answerFor(r);
    expect(a.field?.key).toBe("month");
    expect(a.field?.time?.detail).toBeUndefined();
    expect(answerFor({ ...r, offset: 6 }).field).toBeUndefined();
    expect(answerFor({ ...r, has_more: false }).field).toBeUndefined();
    const el = headline(r);
    for (const x of [el, copyCard(el)]) {
      expect(x).toHaveTextContent(/Dec 2025.*Feb 2026/);
      expect(x).toHaveTextContent(/2 of 7 months/);
      expect(x).not.toHaveTextContent(
        /No result|No appearances|averaged 5.1|groups/i,
      );
    }
  }
});

function sparseShots() {
  const { study, game } = shootingField(false);
  for (const r of [study, game]) {
    const x = r.rows[0];
    x.values!.ft_pct = null;
    x.rate_inputs!.ft_pct = [0, 0];
    if ("sample" in x) {
      x.value = x.answer_value = null;
      Object.assign(x.sample, { numerator: 0, denominator: 0, average: null });
    }
  }
  const scalar = structuredClone(game);
  delete scalar.request.analysis;
  Object.assign(scalar.qualified, {
    numerator: 5,
    denominator: 9,
    average: 5 / 9,
  });
  return [game, study, scalar];
}
it.each(["Classic", "Minimal", "Comparison", "Context"])(
  "keeps a proven 0/0 month separate from a zero percentage and an absent month in %s",
  (style) => {
    for (const r of sparseShots()) {
      const a = answerFor(r);
      expect(a.field?.story).toMatch(/55.6%.*5 of 9 attempts.*7 games/);
      expect(a.field?.time?.detail).toContain("Jan");
      const card = headline(r, style);
      expect(
        evidence(r, undefined, undefined, undefined, a).grid.rows[0],
      ).toContain("No attempts");
      for (const e of [card, copyCard(card)]) {
        expect(e).toHaveTextContent(
          /Dec 2025.*55\.6%.*5\/9.*Feb 2026.*No attempts/,
        );
        expect(e).not.toHaveTextContent(/0\.0%|undefined|NaN/i);
      }
      const plot = render(<AnswerChart answer={a} />).container;
      expect(plot).toHaveTextContent(/Dec 2025.*55\.6%.*Feb 2026.*No attempts/);
      expect(plot).not.toHaveTextContent(/Unavailable/);
    }
  },
);
it("does not infer no attempts from missing, uncertain or inconsistent inputs", () => {
  for (const reason of [
    "missing",
    "range",
    "inputs",
    "membership",
    "unreported",
  ]) {
    for (const r of sparseShots()) {
      const x = r.rows[0];
      if (reason === "missing") x.missing = ["ft_pct"];
      if (reason === "range") x.evidence!.value_ranges = { ft_pct: [0, 1] };
      if (reason === "membership") x.evidence!.membership_complete = false;
      if (reason === "inputs") {
        x.rate_inputs!.ft_pct = [0, 2];
        if ("sample" in x) x.sample.denominator = 2;
      }
      if (reason === "unreported") {
        delete x.values!.ft_pct;
        if ("sample" in x) Object.assign(x, { value: undefined });
      }
      expect(answerFor(r).field, reason).toBeUndefined();
    }
  }
});

it("retains the actual opponent breakdown on the next page without inventing a leader", () => {
  for (const r of Object.values(field("opponent", false))) {
    r.group_count = 7;
    r.offset = 5;
    r.page_size = 5;
    if ("view" in r) r.stages[0].groups = 7;
    const a = answerFor(r);
    expect(a.field?.leaders).toEqual([]);
    expect(a.field?.points.map((p) => p.x.drill)).toEqual([5, 6]);
    expect(headline(r)).toHaveTextContent(/HOU.*MIA.*2 of 7 opponents/);
    expect(answerFor({ ...r, offset: 6 }).field).toBeUndefined();
    expect(answerFor({ ...r, has_more: true }).field).toBeUndefined();
  }
});

function tiedOpponents() {
  const { game, study } = field("opponent");
  game.request.analysis!.top = 2;
  study.request.stages[0].rank!.top = 2;
  game.qualified_group_count = 12;
  Object.assign(study.stages[0], {
    groups: 3,
    inputs: 12,
    excluded: { below_cutoff: 9 },
  });
  game.extra_ties = 1;
  game.note_info = [{ code: "cutoff_ties", count: 1 }];
  game.notes = ["Additional rows tied at the rank cutoff: 1."];
  const third = structuredClone(game.rows[1]);
  third.group!.opponent = 1610612747;
  third.game_ids = ["12", "13", "14", "15"];
  third.label = "Terrence West · LAL";
  game.rows.push(third);
  const extra = structuredClone(study.rows[1]);
  extra.keys.opponent = 1610612747;
  extra.labels.opponent = "LAL";
  study.rows.push(extra);
  for (const r of [game, study]) {
    r.group_count = 3;
    for (const x of r.rows.slice(1)) x.tied = x.evidence!.verified_tied = 2;
    r.rows.reverse();
  }
  return [game, study];
}
it.each(["Classic", "Minimal", "Comparison", "Context"])(
  "explains a cutoff tie across the two protocols in %s, including the export",
  (style) => {
    for (const r of tiedOpponents()) {
      const card = headline(r, style);
      for (const c of [card, copyCard(card)]) {
        expect(c).toHaveTextContent("12 opponents qualified");
        expect(c).toHaveTextContent("Top 2 · 2 opponents tied for 2nd");
        expect(c).not.toHaveTextContent("Additional rows tied");
        if (style === "Context")
          expect(c).toHaveTextContent(/Games vs HOU · Feb/);
      }
      const plan = "view" in r ? planStudy(r) : undefined;
      expect(
        evidence(r, undefined, plan, undefined, answerFor(r)).wording,
      ).toContain("2 opponents tied for 2nd");
    }
  },
);
it("does not explain extra positions from a partial page or mismatched ranks, values or tie counts", () => {
  for (const fault of ["page", "rank", "value", "tie", "partial", "cutoff"])
    for (const r of tiedOpponents()) {
      if (fault === "page") {
        r.has_more = true;
        r.group_count = 4;
      }
      if (fault === "partial") r.complete = false;
      const x = r.rows[0];
      if (fault === "rank") x.rank = x.evidence!.verified_rank = 3;
      if (fault === "value") {
        x.values!.avg_ast = 4.751;
        if ("sample" in x) x.value = 4.751;
      }
      if (fault === "tie") x.tied = x.evidence!.verified_tied = 1;
      if (fault === "cutoff") {
        if ("view" in r) continue;
        r.extra_ties = 2;
      }
      expect(answerFor(r).field?.scope ?? "").not.toMatch(/tied for 2nd/);
    }
});

it("reports a verified full tie count even when its last member falls on the next page", () => {
  for (const r of tiedOpponents()) {
    r.rows.reverse();
    r.rows.pop();
    r.has_more = true;
    r.page_size = 2;
    expect(answerFor(r).field?.scope).toContain(
      "Top 2 · 2 opponents tied for 2nd",
    );
    r.rows[1].evidence!.verified_tied = null;
    expect(answerFor(r).field?.scope ?? "").not.toContain("tied for 2nd");
    r.rows.pop();
    r.page_size = 1;
    expect(answerFor(r).field?.scope).toContain(
      "Top 2 · 3 opponents including ties",
    );
    r.membership_complete = false;
    expect(answerFor(r).field?.scope ?? "").not.toContain(
      "3 opponents including ties",
    );
  }
});

it("uses the same qualifying population and tie boundary on comparison bars", () => {
  for (const r of tiedOpponents()) {
    const graph = render(<AnswerChart answer={answerFor(r)} />).container;
    expect(graph).toHaveTextContent(
      "12 opponents qualified · Top 2 · 2 opponents tied for 2nd",
    );
  }
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "keeps a third short average visible without scrolling the evidence grid in %s",
  (style) => {
    const { game, study } = multipleMonths();
    const s = study.request.stages[0];
    if (s.kind !== "games") throw Error();
    s.measures = game.request.analysis!.measures = [
      "avg_ast",
      "avg_reb",
      "avg_pts",
    ];
    study.columns.avg_pts = { ...study.columns.avg_ast, unit: "PTS/G" };
    for (const r of [game, study]) {
      for (const [i, row] of r.rows.entries())
        row.values!.avg_pts = i ? 21.25 : 20;
      const el = headline(r, style);
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent(
          /APG, RPG, and PPG by month.*Dec 2025.*4.8.*6.3.*21.3.*Feb 2026.*5.7.*7.0.*20.0/i,
        );
        expect(card).toHaveTextContent(/Jan 2026/);
        expect(card).not.toHaveTextContent(/Also in the table/i);
      }
      r.rows[0].values!.avg_pts = null;
      expect(headline(r, style)).not.toHaveTextContent(
        /APG, RPG, and PPG by month/i,
      );
    }
  },
);

it.each(["month", "opponent"] as const)(
  "retains the verified whole shooting line on a partial %s page in the scalar and named formats",
  (kind) => {
    const { game, study } = shootingField(false);
    Object.assign(game.qualified, {
      total: null,
      average: 8 / 14,
      numerator: 8,
      denominator: 14,
      totals: { fta: 14, ftm: 8 },
      performances: 10,
      games: 10,
    });
    game.matched = { ...game.qualified };
    for (const r of [game, study]) {
      r.has_more = true;
      r.group_count = 3;
      r.page_size = 2;
      if ("view" in r) r.stages[0].groups = 3;
      if (kind === "opponent") {
        if ("view" in r) {
          const s = r.request.stages[0];
          if (s.kind !== "games") throw Error();
          s.by = ["player", "opponent"];
        } else r.request.group_by = ["player", "opponent"];
        r.rows.forEach((x, i) => {
          const code = i ? "NYK" : "BOS",
            id = i ? 1610612752 : 1610612738;
          if ("keys" in x) {
            x.keys = { player: 79, opponent: id };
            x.labels = { player: "Terrence West", opponent: code };
          } else {
            x.group = { player: 79, opponent: id };
            x.label = "Terrence West · " + code;
          }
        });
      }
    }
    const analysis = game.request.analysis!;
    delete game.request.analysis;
    const overall = answerFor(game).field!.story;
    expect(overall).toMatch(/57.1%.*8 of 14 attempts.*10 games/);
    game.request.analysis = analysis;
    expect(answerFor(game).field?.story).toEqual(overall);
    expect(copyCard(headline(game))).toHaveTextContent(
      /57.1%.*8 of 14 attempts/,
    );
    expect(answerFor(study).field?.story ?? "").not.toMatch(
      /57.1%|8 of 14|58.3%/,
    );
    analysis.minimums = [{ stat: "games", minimum: 2, by: ["player"] }];
    expect(answerFor(game).field?.story ?? "").not.toContain("57.1%");
  },
);

it.each([
  "average",
  "matched totals",
  "rate inputs",
  "matched rate",
  "coverage",
] as const)(
  "withholds a single-subject summary for inconsistent %s on a thin page",
  (caseName) => {
    const rates = caseName.includes("rate");
    const { game } = rates ? shootingField(false) : field("month", false);
    game.group_count = 4;
    game.page_size = 2;
    game.has_more = true;
    Object.assign(
      game.qualified,
      rates
        ? {
            games: 12,
            performances: 12,
            total: null,
            average: 15 / 24,
            numerator: 15,
            denominator: 24,
            totals: { ftm: 15, fta: 24 },
          }
        : {
            games: 12,
            performances: 12,
            total: 50,
            average: 50 / 12,
            totals: { ast: 50 },
          },
    );
    game.matched = structuredClone(game.qualified);
    expect(answerFor(game).field?.story).toMatch(
      rates ? /62.5%/ : /4.2 assists/,
    );
    switch (caseName) {
      case "average":
        game.qualified.average = game.matched.average = 999;
        break;
      case "matched totals":
        Object.assign(game.matched, {
          total: 90,
          average: 7.5,
          totals: { ast: 90 },
        });
        break;
      case "rate inputs":
        game.qualified.totals!.fta = game.matched.totals!.fta = 31;
        break;
      case "matched rate":
        Object.assign(game.qualified, {
          numerator: 1,
          denominator: 2,
          average: 0.5,
          totals: { ftm: 1, fta: 2 },
        });
        break;
      case "coverage":
        game.complete = false;
    }
    for (const named of [true, false]) {
      if (!named) delete game.request.analysis;
      expect(answerFor(game).field?.story ?? "").not.toMatch(
        /averaged|shot |999|50\.0%|62\.5%/,
      );
      expect(copyCard(headline(game))).not.toHaveTextContent(
        /averaged|shot |999|50\.0%|62\.5%/,
      );
    }
  },
);

it.each(["game", "study"] as const)(
  "identifies the restricted field and opens the right opponent on the second %s page",
  (source) => {
    const r = field("opponent", false)[source];
    r.group_count = 7;
    r.offset = r.page_size = 5;
    const q = "view" in r ? r.request.stages[0] : r.request;
    if ("kind" in q && q.kind !== "games") throw Error();
    q.steps = [{ venue: "away" }, { wl: "L" }];
    if ("view" in r) {
      r.stages[0].groups = 7;
      r.stages[0].notes = [];
      r.unmatched = {};
      r.withheld = [];
      if (r.request.stages[0].kind !== "games") throw Error();
      r.request.stages[0].minimums = [];
    } else r.request.analysis!.minimums = [];
    const onOpen = vi.fn();
    const page = render(
      <Research
        result={r}
        onOpen={onOpen}
        onPage={vi.fn()}
        wording=""
        steps={[]}
        bookmarked={false}
        apply={vi.fn()}
        ask={vi.fn()}
        save={vi.fn()}
        edit={vi.fn()}
        manage={null}
      />,
    );
    expect(page.getByText("Select an opponent for games")).toBeVisible();
    expect(page.container.querySelector(".answerCard h4")).toHaveTextContent(
      /APG by opponent.*Road losses/i,
    );
    expect(
      copyCard(page.container.querySelector<HTMLElement>(".answerCard")!),
    ).toHaveTextContent(/APG by opponent.*Road losses/i);
    const miami = page.getByRole("button", { name: /View games for .*MIA/ });
    fireEvent.click(miami);
    expect(onOpen).toHaveBeenCalledWith(
      expect.objectContaining({
        request: r.request,
        generation: r.generation,
        drill: 6,
      }),
    );
  },
);

it("retains a named calendar breakdown through verified calculation stages", () => {
  const { study: r } = field("month", false);
  Object.assign(r.stages[0], { parents: [], inputs: r.group_count });
  const [s] = r.request.stages;
  if (s.kind !== "games") throw Error();
  s.measures.push("avg_reb");
  r.columns.avg_reb = { ...r.columns.avg_ast, unit: "REB/G" };
  r.columns.line = { ...r.columns.avg_ast, unit: "(REB+AST)/G", label: "line" };
  for (const x of r.rows) {
    x.values.avg_reb = 5;
    x.values.line = Number(x.values.avg_ast) + 5;
  }
  r.request.stages.push({
    kind: "derive",
    source: s.name,
    name: "changed",
    compute: [{ id: "line", op: "sum", args: ["avg_ast", "avg_reb"] }],
  });
  r.stages.push({
    ...r.stages[0],
    kind: "derive",
    name: "changed",
    parents: [s.name],
  });
  r.view = "changed";
  const a = answerFor(r);
  expect(a.field?.points.map((x) => x.x.drill)).toEqual([1, 0]);
  expect(a.measures[0]?.key).toBe("line");
  for (const card of [headline(r), copyCard(headline(r))]) {
    expect(card).toHaveTextContent(/REB\+AST.*month/i);
    expect(card).toHaveTextContent(/Dec.*9\.8.*Feb.*10\.7/);
    expect(card).toHaveTextContent(/4\+ REB|4 rebounds/i);
  }
  r.stages[1].inputs--;
  expect(answerFor(r).field).toBeUndefined();
});

it.each(["round", "series"] as const)(
  "binds each playoff %s to its own shooting volume in round order",
  (key) => {
    const { game, study } = shootingField(false);
    const by = ["player", key] as ("player" | typeof key)[];
    const parts = ["Second Round", "First Round"].map((round, i) =>
      key === "round"
        ? round
        : "2025-26 · " + round + " · GSW vs " + (i ? "HOU" : "LAL"),
    );
    const s = study.request.stages[0];
    if (s.kind !== "games") throw Error();
    s.season_type = game.request.season_type = "Playoffs";
    game.request.group_by = s.by = study.stages[0].keys = by;
    for (const r of [game, study]) {
      r.rows.forEach((x, i) => {
        const dims = { player: 79, [key]: parts[i] };
        if ("keys" in x) {
          x.keys = dims;
          x.labels = { player: x.labels.player, [key]: parts[i] };
        } else x.group = dims;
      });
      const a = answerFor(r);
      expect(a.field?.points.map((p) => p.x.drill)).toEqual([1, 0]);
      for (const style of ["Classic", "Comparison", "Context", "Minimal"]) {
        const card = headline(r, style);
        for (const node of [card, copyCard(card)]) {
          expect(node).toHaveTextContent(
            /First Round.*55\.6%.*5\s*\/\s*9.*Second Round.*66\.7%.*2\s*\/\s*3/,
          );
          expect(node).not.toHaveTextContent(
            /2025-26|Bad label|half averages|Quarter averages/,
          );
        }
      }
      const chart = render(<AnswerChart answer={a} />).container;
      expect(chart).toHaveTextContent(/First Round.*Second Round/);
      const grid = evidence(r, undefined, undefined, undefined, a).grid;
      expect(grid.rows.flat().join(" ")).toMatch(/First Round/);
      expect(grid.rows.flat().join(" ")).not.toMatch(/2025-26/);
      const row = r.rows[0];
      const keys = "keys" in row ? row.keys : row.group!;
      keys[key] =
        key === "series" ? parts[0].replace("2025-26", "2023-24") : "Semi";
      expect(answerFor(r).field).toBeUndefined();
    }
  },
);

it.each(["month", "opponent"] as const)(
  "keeps the named athlete in a %s breakdown without requiring a repeated player key",
  (axis) => {
    const { game: r } = field(axis, false);
    const name = r.rows[0].player_name!;
    r.identities = { players: [{ id: 79, name }], teams: [] };
    r.request.group_by = [axis];
    delete r.request.analysis;
    for (const row of r.rows) {
      row.player_name = row.player_id = null;
      delete row.group!.player;
      row.label = String(row.group![axis]);
    }
    const a = answerFor(r);
    expect(a.layout).toBe("field");
    expect(a.field?.who).toBe(name);
    expect(a.field?.art).toMatchObject({ person: 79, team: "NYK" });
    expect(a.rows[1].row).toBe(r.rows[1]);
    r.rows[1].player_id = 50;
    expect(answerFor(r).field).toBeUndefined();
    r.rows[1].player_id = null;
    r.identities.players.push({ id: 79, name: "Another Wing" });
    expect(answerFor(r).field).toBeUndefined();
  },
);

it("keeps a single player's different clubs as samples without privileging the first", () => {
  for (const r of Object.values(field("team", false))) {
    const a = answerFor(r);
    expect(a.field?.key).toBe("team");
    expect(a.field?.art).toEqual({ person: 79 });
    expect(a.field?.points.map((p) => p.label)).toEqual(["HOU", "MIA"]);
    for (const style of ["Classic", "Minimal", "Comparison", "Context"]) {
      const card = headline(r, style);
      for (const surface of [card, copyCard(card)]) {
        expect(surface).toHaveTextContent(/Terrence West/);
        expect(surface).toHaveTextContent(/APG by team/i);
        expect(surface).toHaveTextContent(/HOU.*5\.7.*MIA.*4\.8/);
        expect(surface).not.toHaveTextContent(/the first result|highest/i);
      }
    }
  }
});

it("locates one-game samples without attaching them to the previewed opponents", () => {
  const { game: r } = field("opponent", false);
  r.request.analysis!.minimums = [];
  r.rows.push(
    ...[1610612751, 1610612752].map((id, i) => {
      const x = structuredClone(r.rows[0]);
      x.group!.opponent = id;
      x.sample.games = x.sample.performances = 1;
      x.game_ids = [String(98 + i)];
      x.sample.end_date = x.sample.start_date;
      return x;
    }),
  );
  r.group_count = r.rows.length;
  const card = headline(r);
  for (const c of [card, copyCard(card)]) {
    expect(c).toHaveTextContent(/examples/i);
    expect(c).toHaveTextContent(/single game|1 game/i);
    expect(c).toHaveTextContent(/BKN.*NYK/);
  }
});

it.each([true, false])(
  "explains how opponent examples were chosen and scopes the one-game warning on a partial page (local %s)",
  (local) => {
    const { study: r } = field("opponent", false);
    const stage = r.request.stages[0];
    if (stage.kind !== "games") throw Error();
    stage.minimums = [];
    for (const [n, abbr] of ["ATL", "UTA", "DEN"].entries()) {
      const x = structuredClone(r.rows[0]);
      x.keys.opponent = [1610612737, 1610612762, 1610612743][n];
      x.labels.opponent = abbr;
      if (local && abbr === "UTA") {
        x.values.games = 1;
        x.values.last_date = x.values.first_date;
      }
      r.rows.push(x);
    }
    r.group_count = r.stages[0].groups = 9;
    r.page_size = 5;
    r.has_more = true;
    r.notes = ["Based on one night.", "Another qualification."];
    r.note_info = [{ code: "one_game" }, null];
    const a = answerFor(r);
    expect(a.field?.leaders).toEqual([]);
    const card = headline(r, "Minimal");
    for (const view of [card, copyCard(card)]) {
      expect(view).toHaveTextContent(
        /ATL.*DEN.*A–Z.*this page.*2 of 9 opponents/i,
      );
      expect(view).toHaveTextContent(
        local ? /UTA.*single game/i : /full (table|breakdown).*single game/i,
      );
      expect(view).not.toHaveTextContent(
        /Based on one night|highest|led with/i,
      );
      expect(view).toHaveTextContent("Another qualification.");
    }
    expect(r.rows.map((x) => x.labels.opponent)).toEqual([
      "HOU",
      "MIA",
      "ATL",
      "UTA",
      "DEN",
    ]);
    expect(a.locate(r.rows[2])?.drill).toBe(2);
  },
);

it("keeps a tied lead and exact sample on a one-row opponent page across both contracts", () => {
  for (const r of Object.values(field("opponent"))) {
    r.rows.length = 1;
    r.page_size = 1;
    r.has_more = true;
    const x = r.rows[0];
    x.tied = x.evidence!.verified_tied = 2;
    const a = answerFor(r);
    expect(a.layout).toBe("field");
    expect(a.field?.lead).toBeFalsy();
    expect(a.field?.standalone).toMatch(/2 tied for first/);
    const el = headline(r);
    for (const card of [el, copyCard(el)]) {
      expect(card).toHaveTextContent("2 tied for first");
      expect(card).toHaveTextContent("5.7");
      expect(card).toHaveTextContent(/HOU/);
      expect(card).not.toHaveTextContent(/MIA/);
    }
  }
});

it("says over which games one subject's best was chosen", () => {
  const story = (scope: Partial<GameResult["request"]>) => {
    const { game: r } = field("month");
    Object.assign(r.request, { steps: [] }, scope);
    return answerFor(r).field?.story ?? "";
  };
  expect(story({})).toMatch(/ That was .*’s? highest .* in any month\.$/);
  for (const [scope, words] of [
    [{ steps: [{ venue: "away" }] }, "in any month in road games."],
    [{ steps: [{ wl: "W" }] }, "in any month in wins."],
    [{ start_date: "2025-12-01" }, "in any month since Dec 1, 2025."],
    [{ opponent_ids: [1610612738] }, "in any month against "],
    [{ minimum: 3 }, "in any qualifying month."],
    [{ steps: [{ last: 10 }] }, "in any month in their last 10 games."],
  ] as [Partial<GameResult["request"]>, string][])
    expect(story(scope)).toContain(words);
  expect(story({ steps: [{ venue: "away" }] })).toMatch(/\d road games? in /);
});
