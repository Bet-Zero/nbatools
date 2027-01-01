import { it, expect } from "vitest";
import { render } from "@testing-library/react";
import { ranking } from "../../test/rankSamples";
import type { SummaryStage, GameStage } from "../../api/study";
import { planStudy, studyDetails } from "./presentation";
import { sampleField } from "../../lib/studyDisplay";
import { copyCard } from "./snapshot";
import StudyHeadline from "./StudyHeadline";
import { evidence } from "./evidence";
import AnswerChart from "./AnswerChart";
import { studyValue, studyLabel } from "./studyCard";

function summary(
  source: Partial<GameStage>,
  study: Pick<SummaryStage, "by" | "metrics" | "compute" | "rank">,
  n = 2,
) {
  const [, r] = ranking("team");
  const s: GameStage = {
    kind: "games",
    name: "opaque_a",
    subject: "team",
    season: "2025-26",
    season_type: "Regular Season",
    measures: [],
    ...source,
  };
  const t: SummaryStage = {
    kind: "summary",
    name: "opaque_b",
    source: s.name,
    ...study,
  };
  r.view = t.name;
  r.request.stages = [s, t];
  const a = r.stages[0];
  a.name = s.name;
  a.keys = s.by!;
  a.groups = a.inputs = 50;
  a.parents = [];
  a.rank_complete = null;
  r.stages.push({
    ...a,
    name: t.name,
    kind: t.kind,
    keys: t.by,
    parents: [s.name],
    groups: n,
    inputs: n,
    rank_complete: t.rank ? true : null,
  });
  r.columns = {};
  r.has_more = false;
  r.group_count = r.page_size = n;
  r.rank_complete = t.rank ? true : null;
  r.rows = Array.from({ length: n }, (_, i) => {
    const x = structuredClone(r.rows[i % 2]);
    x.values = {};
    x.rate_inputs = {};
    if (!t.rank)
      x.rank =
        x.tied =
        x.evidence.position_complete =
        x.evidence.ties_complete =
        x.evidence.verified_rank =
        x.evidence.verified_tied =
          null;
    return x;
  });
  function column(key: string, unit: string, denominator?: string) {
    r.columns[key] = {
      label: key,
      unit,
      dimension: unit,
      precision: unit === "rows" ? 0 : 2,
      denominator,
    };
  }
  column("opaque_n", "rows");
  return { r, s, t, column };
}
type Study = ReturnType<typeof summary>["r"];
function verify(
  r: Study,
  lines: (string | RegExp)[],
  headers: RegExp,
  chart: RegExp,
) {
  const plan = planStudy(r);
  expect(plan.answer.layout).toBe("listing");
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const node = render(
      <StudyHeadline plan={plan} result={r} style={style} wording="" />,
    ).container;
    for (const card of [node, copyCard(node)]) {
      for (const line of lines) expect(card).toHaveTextContent(line);
      expect(card).not.toHaveTextContent(
        /opaque|rows|groups|see the table for|W\/rows/i,
      );
    }
  }
  const proof = evidence(r, undefined, plan);
  const text = proof.grid.columns.map((c) => c.name).join(" ");
  expect(text).toMatch(headers);
  expect(text + " " + proof.wording).not.toMatch(/opaque|W\/rows|GP .*Months/i);
  expect(proof.grid.rows).toHaveLength(r.rows.length);
  const graphic = render(<AnswerChart answer={plan.answer} />).container;
  expect(graphic).toHaveTextContent(chart);
  expect(graphic).not.toHaveTextContent(/opaque|undefined/);
  return proof;
}
const count = { id: "opaque_n", op: "count" } as const;
it.each(["fg3m", "ast"])(
  "attaches the statistic and source interval to the ranked maximum (%s)",
  (stat) => {
    const key = "total_" + stat;
    const { r, s, column } = summary(
      { measures: [key], by: ["team", "month"] },
      {
        by: ["team"],
        metrics: [
          count,
          { op: "max", id: "opaque_hi", column: key },
          { op: "mean", id: "opaque_mm", column: key },
        ],
        rank: { column: "opaque_hi", order: "desc", top: 2 },
      },
    );
    const threes = stat === "fg3m",
      label = threes ? /threes made|made threes|3PM/i : /assists|AST/i;
    column("opaque_hi", threes ? "FG3M" : "AST");
    column("opaque_mm", r.columns.opaque_hi.unit);
    for (const [i, x] of r.rows.entries())
      x.values = { opaque_n: 7, opaque_hi: 273 - i, opaque_mm: 172.285714 - i };
    r.stages[0].groups = 14;
    const ev = verify(
      r,
      [/Miami Heat|MIA/, "273", /month/i, label, /first|leader|highest|most/i],
      label,
      label,
    );
    expect(ev.grid.columns.map((c) => c.name).join(" ")).toMatch(
      /mean|average/i,
    );
    expect(ev.grid.rows[0].join(" ")).toContain("273");
    r.rows[1].values.opaque_hi = 300;
    expect(planStudy(r).answer.listing).toBeUndefined();
    r.rows[1].values.opaque_hi = 272;
    s.subtotals = ["team"];
    expect(planStudy(r).answer.listing).toBeUndefined();
  },
);

it("keeps attempt minimums, weights and counts distinct in each qualifying field", () => {
  const by = ["player", "outcome"] as const;
  const { r, column } = summary(
    {
      subject: "player",
      measures: ["ft_pct", "total_fta"],
      by: [...by],
      minimums: [{ stat: "fta", minimum: 125, by: [...by] }],
    },
    {
      by: ["outcome"],
      metrics: [
        count,
        { op: "mean", id: "opaque_q", column: "ft_pct", weight: "total_fta" },
      ],
    },
  );
  column("opaque_q", "fraction", "total_fta");
  r.stages[0].inputs = r.stages[0].groups = 174;
  for (const [i, x] of r.rows.entries()) {
    x.keys = x.labels = { outcome: i ? "W" : "L" };
    x.values = { opaque_n: i ? 86 : 88, opaque_q: i ? 0.812 : 0.7906 };
  }
  const ev = verify(
    r,
    [
      /86/,
      "88",
      "81.2%",
      "79.1%",
      /players/i,
      /Wins/,
      /Losses/,
      /125.*free.throw attempts/i,
      /weight/i,
    ],
    /players.*FT%/i,
    /players.*Wins/is,
  );
  expect(ev.grid.rows.map((x) => x[0])).toEqual(["Losses", "Wins"]);
  r.columns.opaque_q.denominator = "games";
  expect(planStudy(r).answer.listing).toBeUndefined();
});
it("gives a named overview beyond six groups with the full average and games requirements", () => {
  const by = ["player", "month"] as const;
  const { r, column } = summary(
    {
      subject: "player",
      measures: ["avg_reb", "avg_ast"],
      by: [...by],
      minimums: [{ stat: "games", minimum: 6, by: [...by] }],
      having: [
        { column: "avg_reb", op: "ge", value: 7 },
        { column: "avg_ast", op: "ge", value: 5 },
      ],
    },
    {
      by: ["month"],
      metrics: [count, { op: "max", id: "opaque_high", column: "avg_reb" }],
    },
    7,
  );
  column("opaque_high", "REB/G");
  r.stages[0].groups = 35;
  for (const [i, x] of r.rows.entries()) {
    x.keys = x.labels = {
      month: i < 3 ? "2025-" + (10 + i) : "2026-0" + (i - 2),
    };
    x.values = { opaque_n: 8 - i, opaque_high: 16.3 - i };
  }
  const ev = verify(
    r,
    [/Oct.*2025/, /16.3/, /RPG/, /APG/, /6.*games/i, /of 7 months/i],
    /players.*RPG/i,
    /Apr.*2026/,
  );
  expect(ev.grid.rows[6][0]).toMatch(/Apr.*2026/);
});
function records() {
  const { r, column } = summary(
    {
      by: ["team", "game"],
      measures: ["wins", "losses"],
      steps: [{ stat: "ast", min_value: 30 }],
    },
    {
      by: ["team"],
      metrics: [
        { id: "opaque_success", op: "sum", column: "wins" },
        { id: "opaque_failure", op: "sum", column: "losses" },
        count,
      ],
      compute: [
        {
          id: "opaque_rate",
          op: "ratio",
          args: ["opaque_success", "opaque_n"],
        },
      ],
    },
  );
  column("opaque_success", "W");
  column("opaque_failure", "L");
  column("opaque_rate", "W/rows", "opaque_n");
  r.stages[0].groups = 47;
  r.rows[0].values = {
    opaque_success: 21,
    opaque_failure: 4,
    opaque_n: 25,
    opaque_rate: 21 / 25,
  };
  r.rows[1].values = {
    opaque_success: 18,
    opaque_failure: 4,
    opaque_n: 22,
    opaque_rate: 18 / 22,
  };
  return r;
}
it("distinguishes verified win share from an arbitrary ratio, without changing the structured values", () => {
  const r = records();
  const ev = verify(
    r,
    ["84.0%", "81.8%", "21–4", "18–4", /assists.*30/i],
    /Team.*Win %/i,
    /81.8%/,
  );
  expect(ev.grid.rows[0].join(" ")).toContain("84.0%");
  expect(studyValue(r, r.rows[0], "opaque_rate")).toBe("84.0%");
  expect(r.rows[0].values.opaque_rate).toBe(21 / 25);
});
it("never treats other units, missing operands or an incompatible count as a record", () => {
  for (const fault of [
    "column",
    "count",
    "ratio",
    "grain",
    "missing",
    "uncertain",
    "groups",
  ]) {
    const r = records(),
      [s, t] = r.request.stages,
      x = r.rows[1];
    if (s.kind !== "games" || t.kind !== "summary") throw Error();
    if (fault === "column") t.metrics[0].column = "total_pts";
    if (fault === "count") x.values.opaque_failure = 6;
    if (fault === "grain") s.by = ["team", "month"];
    if (fault === "ratio") x.values.opaque_rate = 0.93;
    if (fault === "missing") x.missing = ["opaque_success"];
    if (fault === "uncertain")
      x.evidence.uncertain_measures = ["opaque_failure"];
    if (fault === "groups") r.stages[0].groups++;
    expect(planStudy(r).answer.listing, fault).toBeUndefined();
  }
});

it("distinguishes a settled summary from uncertain inputs and never ranks an incomplete tie as a sole team", () => {
  const { r, column } = summary(
    { subject: "player", by: ["player", "team"], measures: ["avg_pts"] },
    {
      by: ["team"],
      metrics: [count, { id: "opaque_leader", op: "max", column: "avg_pts" }],
      rank: { column: "opaque_leader", order: "desc", top: 1 },
    },
  );
  column("opaque_leader", "PTS/G");
  r.stages[0].complete = false;
  r.stages[0].groups = 9;
  for (const x of r.rows) {
    x.rank = x.evidence.verified_rank = 1;
    x.tied = x.evidence.verified_tied = 2;
    x.values = {
      opaque_leader: 22.6,
      opaque_n: x.labels.team === "MIA" ? 4 : 5,
    };
  }
  r.notes = ["Only the supporting detail is unsettled."];
  r.note_info = [{ code: "settled_stage", key: r.stages[0].name }];
  let a = planStudy(r).answer;
  expect(a.summary?.first).toBeUndefined();
  expect(a.summary?.leaders).toHaveLength(2);
  expect(
    render(<StudyHeadline result={r} wording="" />).container,
  ).toHaveTextContent(/2 teams tied for first/i);
  r.note_info = [{ code: "settled_stage", key: r.view }];
  expect(planStudy(r).answer.summary).toBeUndefined();
  r.stages[0].complete = true;
  r.rows[1].evidence.position_complete = false;
  a = planStudy(r).answer;
  expect(a.summary?.leaders).toBeUndefined();
});

function contributor(op: "min" | "max" = "max") {
  const { r, column } = summary(
    {
      subject: "player",
      by: ["team", "player"],
      measures: ["avg_ast", "win_pct"],
    },
    {
      by: ["team"],
      metrics: [
        count,
        { op, id: "marked", column: "avg_ast" },
        { op: "mean", id: "weighted", weight: "games", column: "win_pct" },
      ],
      rank: { column: "marked", order: op === "max" ? "desc" : "asc", top: 2 },
    },
  );
  column("marked", "AST/G");
  column("weighted", "fraction", "games");
  r.stages[0].groups = 8;
  for (const [i, row] of r.rows.entries()) {
    const value = 7.25 + (op === "max" ? -i : i);
    row.values = { opaque_n: 4, marked: value, weighted: 0.62 };
    Object.assign(row, {
      extrema: {
        marked: {
          op,
          column: "avg_ast",
          tied: 1,
          value,
          members: [
            {
              keys: { player: 505 + i, ...row.keys },
              labels: { player: i ? "Alex New" : "Chris Wing", ...row.labels },
              games: 42,
            },
          ],
        },
      },
    });
  }
  return r;
}
it.each(["max", "min"] as const)(
  "identifies the appearance responsible for a team-level %s without changing the winning team",
  (op) => {
    const r = contributor(op);
    const plan = planStudy(r);
    for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
      const c = render(
        <StudyHeadline result={r} plan={plan} style={style} wording="" />,
      ).container;
      for (const node of [c, copyCard(c)]) {
        expect(node).toHaveTextContent(/Chris Wing/);
        expect(node).toHaveTextContent(
          style === "Classic"
            ? /Chris Wing averaged 7\.3 assists in 42 games/i
            : /Chris Wing · 42 games/,
        );
        expect(node).not.toHaveTextContent(/posted/i);
        expect(node).toHaveTextContent(/42 games/);
        expect(node).toHaveTextContent(/player.games|player appearances/i);
        expect(node).toHaveTextContent(/7\.3/);
        expect(node).not.toHaveTextContent(/Alex New/);
      }
    }
    const file = evidence(r, undefined, undefined, undefined, plan.answer);
    expect(file.grid.rows[0].join(" ")).toMatch(/Chris Wing/);
    expect(file.grid.rows[1].join(" ")).toMatch(/Alex New/);
    expect(file.wording).toMatch(/player.games|player appearances/i);
  },
);
it("links only compatible evidence, never the first of tied or conflicting parent rows", () => {
  const r = contributor();
  const row = r.rows[0],
    proof = row.extrema!.marked,
    one = proof.members[0];
  proof.tied = 2;
  proof.members.push({
    ...one,
    keys: { ...one.keys, player: 512 },
    labels: { ...one.labels, player: "Cole Hill" },
  });
  const card = () => render(<StudyHeadline result={r} wording="" />).container;
  expect(card()).toHaveTextContent(/Chris Wing and Cole Hill/);
  expect(card()).toHaveTextContent(/tie|shared/i);
  for (const fault of [
    "parent",
    "duplicate",
    "measure",
    "observed",
    "source",
    "count",
    "value",
  ]) {
    const bad = structuredClone(r);
    const p = bad.rows[0].extrema!.marked;
    if (fault === "parent") p.members[1].keys.team = 9;
    if (fault === "duplicate") p.members[1].keys.player = one.keys.player;
    if (fault === "measure") p.column = "avg_pts";
    if (fault === "source") bad.stages[0].membership_complete = false;
    if (fault === "observed") p.members[1].games = -1;
    if (fault === "count") p.tied = 1;
    if (fault === "value") p.value += 0.001;
    expect(
      render(<StudyHeadline result={bad} wording="" />).container,
      fault,
    ).not.toHaveTextContent(/Chris Wing|Cole Hill/);
  }
});

it.each([
  ["avg_margin", "PTS/G", /margin/i],
  ["median_ast", "AST", /median.*AST/i],
  ["sd_reb", "REB", /REB.*SD/i],
  ["avg_rest", "days/G", /rest/i],
] as const)(
  "carries a non-box average or distribution through an unfamiliar summary (%s)",
  (metric, unit, label) => {
    const { r, column } = summary(
      { by: ["team", "month"], measures: [metric] },
      {
        by: ["team"],
        metrics: [count, { op: "max", id: "opaque", column: metric }],
        rank: { column: "opaque", order: "desc", top: 2 },
      },
    );
    column("opaque", unit);
    r.stages[0].groups = 14;
    for (const [i, x] of r.rows.entries())
      x.values = { opaque_n: 7, opaque: 3.75 - i };
    const a = planStudy(r).answer;
    expect(a.summary?.listing.heading).toMatch(label);
    expect(a.summary?.listing.heading).not.toContain("opaque");
    const file = evidence(r, undefined, undefined, undefined, a);
    expect(file.grid.columns.map((c) => c.name).join(" ")).toMatch(label);
    r.columns.opaque.unit = "seconds";
    expect(planStudy(r).answer.summary).toBeUndefined();
  },
);
it("names the game denominator in a high and keeps every tied performance on the card", () => {
  const { r, column } = summary(
    { by: ["team", "game"], measures: ["total_pts"] },
    {
      by: ["team"],
      metrics: [count, { op: "max", id: "opaque", column: "total_pts" }],
      rank: { column: "opaque", order: "desc", top: 1 },
    },
  );
  column("opaque", "PTS");
  r.stages[0].groups = 14;
  for (const [i, x] of r.rows.entries()) {
    x.rank = x.evidence.verified_rank = 1;
    x.tied = x.evidence.verified_tied = 2;
    x.values = { opaque_n: 7, opaque: 134 };
    const game = "002250000" + (i + 1);
    x.extrema = {
      opaque: {
        op: "max",
        value: 134,
        column: "total_pts",
        tied: 1,
        members: [
          {
            keys: { ...x.keys, game },
            labels: { ...x.labels, game },
            games: 1,
            performance: {
              season: "2025-26",
              game_date: "2026-01-0" + (i + 3),
              game_id: game,
              team_id: Number(x.keys.team),
              team_abbr: String(x.labels.team),
              opponent_team_id: 1610612747,
              opponent_team_abbr: "LAL",
              wl: "W",
            },
          },
        ],
      },
    };
  }
  const node = render(<StudyHeadline result={r} wording="" />).container;
  expect(node).toHaveTextContent(/most points in a game/i);
  expect(node).toHaveTextContent(/Jan 3, 2026 vs LAL/i);
  expect(node).toHaveTextContent(/Jan 4, 2026 vs LAL/i);
  for (const c of [node, copyCard(node)]) {
    expect(c.querySelector("tr td[data-support] b")).toHaveTextContent("7");
    expect(c.querySelector("tr td:not([data-support]) b")).toHaveTextContent(
      "134",
    );
  }
});

it.each([
  ["total_blk", "BLK", 197, /Chris Wing blocked 197 shots in 42 games/i],
  [
    "fg3_pct",
    "fraction",
    0.503,
    /Chris Wing shot 50.3% from three in 42 games/i,
  ],
] as const)(
  "describes the actual %s basis of the contributor",
  (key, unit, raw, story) => {
    const r = contributor(),
      [s, t] = r.request.stages;
    if (s.kind !== "games" || t.kind !== "summary") throw Error();
    s.measures[0] = key;
    t.metrics[1].column = key;
    r.columns.marked.unit = unit;
    for (const [i, x] of r.rows.entries()) {
      const item = x.extrema!.marked;
      item.column = key;
      item.value = x.values.marked = raw / (i + 1);
    }
    expect(planStudy(r).answer.summary?.story).toMatch(story);
  },
);
function uncertainSecondary() {
  const r = contributor();
  r.complete = false;
  r.note_info = [
    { code: "marked_values" },
    { code: "unresolved_stage", key: r.stages[0].name },
  ];
  r.notes = ["New value wording.", "Missing inputs."];
  for (const s of r.stages) s.complete = false;
  r.stages[0].excluded.unresolved = 2;
  const [row] = r.rows;
  row.evidence.uncertain_measures = ["weighted"];
  row.evidence.value_ranges.weighted = [0.6196, 0.6204];
  row.values.weighted = null;
  return r;
}
it("keeps the team, scorer and confirmed rank when only the secondary percentage is uncertain", () => {
  const r = uncertainSecondary();
  const plan = planStudy(r),
    a = plan.answer;
  expect(a.summary?.first?.row).toBe(r.rows[0]);
  const file = evidence(r, undefined, undefined, undefined, a);
  expect(file.grid.rows[0].join(" ")).toContain("61.96%–62.04%");
  expect(file.wording).toMatch(/confirmed/i);
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const c = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="" />,
    ).container;
    for (const node of [c, copyCard(c)]) {
      expect(node).toHaveTextContent(/Miami Heat/);
      expect(node).toHaveTextContent(/Chris Wing/);
      expect(node).toHaveTextContent(/Possible 61.96%–62.04%/i);
      expect(node).toHaveTextContent(/rank.*confirmed/i);
      expect(node).toHaveTextContent(/2 unresolved/i);
      expect(node).not.toHaveTextContent(/opaque|New value|Missing inputs/);
    }
  }
});
it.each(["primary", "membership", "rank", "tie", "range", "count", "coupling"])(
  "declines a settled summary if the %s evidence also changed",
  (bad) => {
    const r = uncertainSecondary(),
      row = r.rows[0],
      e = row.evidence;
    if (bad === "primary") e.uncertain_measures.push("marked");
    if (bad === "membership") r.membership_complete = false;
    if (bad === "rank") r.rank_complete = false;
    if (bad === "tie") e.ties_complete = false;
    if (bad === "range") e.value_ranges.weighted.reverse();
    if (bad === "count") e.uncertain_measures.push("opaque_n");
    if (bad === "coupling")
      e.outcomes = [{ weighted: 0.6196 }, { weighted: 0.6204 }];
    expect(planStudy(r).answer.summary).toBeUndefined();
  },
);

it.each(["high", "games", "first_date", "last_date", "slots", "total_pts"])(
  "uses the reducing operation, not a lookalike metadata column (%s)",
  (id) => {
    for (const ranked of [true, false]) {
      const { r, column } = summary(
        { measures: ["total_ast"], by: ["team", "month"] },
        {
          by: ["team"],
          metrics: [{ id, column: "total_ast", op: "max" }],
          ...(ranked ? { rank: { column: id, order: "desc", top: 2 } } : {}),
        },
      );
      r.stages[0].groups = 14;
      r.columns = {};
      column(id, "AST");
      r.rows.forEach((x, i) => (x.values = { [id]: 273 - i }));
      const plan = planStudy(r);
      expect(plan.answer.rows[0].games).toBeUndefined();
      expect(plan.answer.outputs?.keys).toEqual([id]);
      const ev = verify(
        r,
        [/Miami Heat|MIA/, "273", /month/i, /assists|AST/i],
        /assists|AST/i,
        /assists|AST/i,
      );
      const [heading] = ev.grid.columns.filter((c) =>
        /assist|ast/i.test(c.name),
      );
      expect(heading?.fixed).toBeFalsy();
      expect(ev.grid.rows[0]).toContain("273");
      expect(plan.standalone).not.toMatch(
        /first date|last date|273 games|total pts/i,
      );
    }
  },
);

it("retains a summary output and its unit through derived and matched columns with date-like names", () => {
  const { r, s, t, column } = summary(
    { by: ["team", "month"], measures: ["total_ast"] },
    {
      by: ["team"],
      metrics: [{ id: "last_date", op: "max", column: "total_ast" }],
    },
  );
  r.columns = {};
  column("last_date", "AST");
  r.rows.forEach((x) => (x.values = { last_date: 273 }));
  r.request.stages.push({ name: "carry", kind: "derive", source: t.name });
  r.view = "carry";
  expect(studyLabel(r, "last_date")).toMatch(/most assists in a month/i);
  expect(studyDetails(planStudy(r)).keys).toEqual(["last_date"]);
  r.request.stages.push({
    name: "pair",
    kind: "match",
    left: "carry",
    right: s.name,
    on: ["team"],
  });
  r.view = "pair";
  r.columns = { "carry.last_date": r.columns.last_date };
  column(s.name + ".last_date", "date");
  expect(sampleField(r, s.name + ".last_date")).toBe("last_date");
  expect(sampleField(r, "carry.last_date")).toBeUndefined();
  expect(studyLabel(r, "carry.last_date")).toMatch(/most assists in a month/i);
  expect(studyDetails(planStudy(r)).keys).toEqual(["carry.last_date"]);
});

it("keeps a game denominator named after a date in the table and image", () => {
  const r: Study = JSON.parse(
    JSON.stringify(records()).replaceAll("opaque_n", "first_date"),
  );
  const proof = evidence(r, undefined, planStudy(r));
  const gp = proof.grid.columns.findIndex((c) => c.name === "Games");
  expect(gp).toBeGreaterThan(0);
  expect(proof.grid.rows.map((row) => row[gp])).toEqual(["25", "22"]);
});

it("admits a legacy row-count unit only for its native game dimension and source", () => {
  const [, r] = ranking();
  const c = (r.columns.games = {
    label: "games",
    dimension: "games",
    unit: "rows",
    precision: 0,
  });
  expect(sampleField(r, "games")).toBe("games");
  for (const bad of [
    { dimension: "rows" },
    { precision: 2 },
    { unit: "minutes" },
  ]) {
    r.columns.games = { ...c, ...bad };
    expect(sampleField(r, "games")).toBeUndefined();
  }
  r.columns.games = c;
  r.request.stages.push({
    name: "another",
    kind: "summary",
    source: r.view,
    by: [],
    metrics: [{ id: "games", op: "max", column: "avg_pts" }],
  });
  r.view = "another";
  expect(sampleField(r, "games")).toBeUndefined();
});
