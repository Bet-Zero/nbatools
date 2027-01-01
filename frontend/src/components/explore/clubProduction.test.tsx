import StudyAnswer from "../study/StudyAnswer";
import { it, expect } from "vitest";
import { render } from "@testing-library/react";
import type { GameStage, StudyResult, SummaryStage } from "../../api/study";
import { ranking } from "../../test/rankSamples";
import { planStudy } from "./presentation";
import { evidence } from "./evidence";
import { copyCard } from "./snapshot";
import StudyHeadline from "./StudyHeadline";
import AnswerChart from "./AnswerChart";
import { studyLabel, studyValue } from "./studyCard";

function fixture(against = false, shot = false, ranked = true) {
  const [, r] = ranking("team");
  const games = {
    season: "2025-26",
    season_type: "Regular Season",
    kind: "games",
  } as const;
  const metrics = shot ? ["fg3m", "fg3a"] : ["stl"];
  const unit = shot ? ["FG3M", "FG3A"] : ["STL"];
  const filters = ranked ? {} : { team_ids: [1610612748] };
  const club = against ? "opponent" : "team";
  const n = ranked ? 2 : 1;
  const first: GameStage = against
    ? {
        ...games,
        ...filters,
        name: "alpha",
        subject: "team",
        by: ["team", "game"],
        measures: ["games"],
        steps: [{ venue: "away" }],
        minimums: [{ stat: "games", minimum: 6, by: ["team"] }],
      }
    : {
        ...games,
        ...filters,
        name: "alpha",
        subject: "player",
        by: ["player", "team", "game"],
        measures: metrics.map((m) => "total_" + m),
        steps: [{ field: "role", value: "bench" }],
      };
  const input = (i: number) => (against ? "total_" + metrics[i] : "source" + i);
  const second: GameStage | SummaryStage = against
    ? {
        ...games,
        name: "beta",
        subject: "team",
        by: ["team", "game", "opponent"],
        ...(ranked ? {} : { opponent_ids: filters.team_ids }),
        measures: metrics.map((m) => "total_" + m),
        member: { stage: first.name, on: { opponent: "team", game: "game" } },
      }
    : {
        kind: "summary",
        name: "beta",
        source: first.name,
        by: ["team", "game"],
        metrics: metrics.map((m, i) => ({
          id: input(i),
          op: "sum",
          column: "total_" + m,
        })),
      };
  const title = "games";
  const stage: SummaryStage = {
    kind: "summary",
    name: "gamma",
    source: second.name,
    by: [club],
    metrics: [
      { id: "last_date", op: "count" },
      ...metrics.map((_, i) => ({
        id: shot ? "total" + i : title,
        op: shot ? ("sum" as const) : ("mean" as const),
        column: input(i),
      })),
    ],
    ...(ranked && { rank: { column: title, order: "desc" } }),
    ...(shot && {
      compute: [{ id: title, op: "ratio", args: ["total0", "total1"] }],
      having: [{ column: "total1", op: "ge", value: 55 }],
    }),
  };
  r.request.stages = [first, second, stage];
  r.view = stage.name;
  r.group_count = r.page_size = n;
  r.rank_complete = ranked ? true : null;
  r.has_more = false;
  r.stages = r.request.stages.map((s, i) => ({
    ...r.stages[0],
    notes: [],
    keys: "by" in s ? s.by! : [],
    kind: s.kind,
    name: s.name,
    parents: i ? [r.request.stages[i - 1].name] : [],
    groups: i === 2 ? n : (i === 0 && !against ? 4 : 1) * 10 * n,
    inputs: i === 2 ? n : 10 * n,
    rank_complete: i === 2 ? r.rank_complete : null,
  }));
  r.unmatched = {};
  r.columns = {};
  function column(k: string, u: string, denominator?: string) {
    r.columns[k] = {
      label: k,
      unit: u,
      dimension: u,
      precision: denominator ? 4 : u === "rows" ? 0 : 2,
      denominator,
    };
  }
  column("last_date", "rows");
  if (shot) unit.forEach((u, i) => column("total" + i, u));
  column(title, unit.join("/"), shot ? "total1" : undefined);
  r.rows = r.rows.slice(0, n);
  r.notes = ["The team total is regrouped here."];
  r.note_info = [{ code: against ? "opponent_box" : "combined_appearances" }];
  for (const [i, x] of r.rows.entries()) {
    const id = 1610612748 + i,
      label = i ? "MIL" : "MIA";
    x.keys = { [club]: id };
    x.labels = { [club]: label };
    const proof = {
      team_id: id,
      team_abbr: label,
      first_season: "2025-26",
      last_season: "2025-26",
    };
    Object.assign(
      x,
      against ? { club: null, opponent_club: proof } : { club: proof },
    );
    x.rate_inputs = {};
    x.values = {
      last_date: 10,
      ...(shot ? { total0: 30 - i, total1: 80 } : {}),
      [title]: shot ? (30 - i) / 80 : 6.2 - i,
    };
    if (!ranked)
      x.rank =
        x.tied =
        x.evidence.verified_rank =
        x.evidence.verified_tied =
        x.evidence.position_complete =
        x.evidence.ties_complete =
          null;
  }
  return { r, first, second, stage };
}

const surfaces = (r: StudyResult, words: (string | RegExp)[]) => {
  const plan = planStudy(r);
  expect(plan.answer.layout).toBeDefined();
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const screen = render(
      <StudyHeadline plan={plan} result={r} style={style} wording="" />,
    ).container;
    for (const image of [screen, copyCard(screen)]) {
      for (const word of words) expect(image).toHaveTextContent(word);
      expect(image).not.toHaveTextContent(
        /matched by|alpha|beta|total[01]|regrouped here|groups|FG3M|clock positions|last date|0\.375/,
      );
    }
  }
  const grid = evidence(r, undefined, plan).grid;
  expect(grid.rows[0]).toContain("10");
  expect(grid.columns.map((x) => x.name).join(" ")).not.toMatch(
    /last date|total[01]|alpha|beta|FG3M/,
  );
  return { plan, grid };
};
it.each([true, false])(
  "establishes the pooled shooting unit from both box totals independent of local names (opponent %s)",
  (against) => {
    const { r } = fixture(against, true);
    const a = planStudy(r).answer;
    expect(a.measures[0]).toMatchObject({
      key: "games",
      basis: "fraction",
      metric: "fg3_pct",
    });
    expect(a.rows[0].games).toBe(10);
    expect(a.rows[0].art.team).toBe("MIA");
    expect(a.rows[0].values.games).toMatchObject({
      raw: 0.375,
      text: "37.5%",
      inputs: [30, 80],
      uncertain: false,
    });
    expect(studyLabel(r, "games")).toMatch(/3P%/);
    expect(studyValue(r, r.rows[0], "games")).toBe("37.5%");
    const { grid } = surfaces(r, [
      /Miami|MIA/,
      "37.5%",
      "3P%",
      "55",
      /3PA|attempt/i,
      /30\s*(?:\/|of|for|–)\s*80/i,
      against ? /allowed|opponent/i : /bench/i,
    ]);
    expect(grid.rows[0].join(" ")).toContain("37.5%");
    const chart = render(<AnswerChart answer={a} />).container;
    expect(chart).toHaveTextContent("37.5%");
    expect(chart).toHaveTextContent(against ? /allowed|opponent/i : /bench/i);
  },
);
it.each([true, false])(
  "uses the per-team-game denominator in a scoped single result (%s)",
  (against) => {
    const { r } = fixture(against, false, false);
    const { plan, grid } = surfaces(r, [
      "6.2",
      /Miami|MIA/,
      /SPG|steals/i,
      /10 games/i,
      against ? /on the road|road|away/i : /bench/i,
      ...(against ? [/opponent|allowed/i, /6 games/i] : []),
    ]);
    expect(plan.answer.rows[0].games).toBe(10);
    expect(plan.answer.measures[0].basis).toBe("average");
    expect(grid.columns.map((c) => c.name).join(" ")).toMatch(
      /SPG|STL\/G|steals per game/i,
    );
  },
);
it.each([
  "binding",
  "reduction",
  "unit",
  "denominator",
  "untrusted",
  "inconsistent",
])("never promotes a mismatched or uncertain shooting rate (%s)", (fault) => {
  const { r, second, stage } = fixture(true, true);
  if (fault === "binding" && second.kind === "games")
    second.member!.on.opponent = "opponent";
  if (fault === "reduction") stage.metrics[1].op = "mean";
  if (fault === "unit") r.columns.total0.unit = "AST";
  if (fault === "denominator") r.columns.games.denominator = "total0";
  if (fault === "untrusted") r.rows[0].evidence.uncertain_measures = ["total1"];
  if (fault === "inconsistent") r.rows[0].values.total1 = 70;
  const plan = planStudy(r);
  const image = render(
    <StudyHeadline plan={plan} result={r} style="Classic" wording="" />,
  ).container;
  expect(image).not.toHaveTextContent("37.5%");
});

it.each([false, true])(
  "carries one verified percentage into detail without counting individual appearances as games (%s)",
  (against) => {
    const { r } = fixture(against, true);
    r.drill = 1;
    r.rows = r.rows.slice(1);
    r.support = {
      count: against ? 10 : 66,
      linked_groups: 0,
      records: [
        {
          stage: against ? "beta" : "alpha",
          game: {
            game_id: "0022500123",
            game_date: "2025-11-01",
            team_id: against ? 1610612748 : 1610612749,
            opponent_team_id: against ? 1610612749 : 1610612748,
            team_abbr: against ? "MIA" : "MIL",
            opponent_team_abbr: against ? "MIL" : "MIA",
            wl: "W",
            venue: "home",
            pts: 9,
            ast: 0,
            reb: 0,
            stats: { fg3m: 3, fg3a: 8 },
          },
        },
      ],
      links: [],
    };
    const plan = planStudy(r);
    expect(plan.answer.layout).toBe("listing");
    const detail = render(
      <StudyHeadline plan={plan} result={r} style="Context" wording="" />,
    ).container;
    for (const item of [detail, copyCard(detail)]) {
      expect(item).toHaveTextContent(/Milwaukee|MIL/);
      expect(item).toHaveTextContent("36.3%");
      expect(item).toHaveTextContent("10 games");
      expect(item).toHaveTextContent(
        against ? /opponent|allowed/i : /66 (?:bench |player )?appearances/i,
      );
      expect(item).toHaveTextContent(/2nd|#2/);
      expect(item).not.toHaveTextContent(
        /66 games|1st|leader|highest|matched by|0\.3625/,
      );
    }
    expect(plan.standalone).toMatch(/Milwaukee|MIL/);
    const grid = evidence(r, undefined, plan).grid;
    const screen = render(
      <StudyAnswer
        result={r}
        answer={plan.answer}
        onOpen={() => {}}
        onPage={() => {}}
        tools={(x) => x}
      />,
    ).container;
    expect(screen.querySelector("table")).toHaveTextContent("36.3%");
    expect(grid.rows).toHaveLength(1);
    expect(grid.rows[0][0]).toMatch(against ? /opponent/i : /bench/i);
    expect(grid.rows[0]).toEqual(expect.arrayContaining(["3", "8"]));
    expect(screen.querySelector("article[data-record]")).not.toHaveTextContent(
      /alpha|beta|gamma/i,
    );
  },
);
it("retains the team, role and season when there are no qualifying games", () => {
  const { r } = fixture(false, false, false);
  r.rows = [];
  r.group_count = 0;
  r.stages.forEach((m) => {
    m.groups = 0;
    m.inputs = 0;
  });
  const plan = planStudy(r);
  expect(plan.answer.layout).toBe("empty");
  const detail = render(
    <StudyHeadline plan={plan} result={r} style="Classic" wording="" />,
  ).container;
  for (const item of [detail, copyCard(detail)]) {
    expect(item).toHaveTextContent(/No (qualifying|matching)/i);
    expect(item).toHaveTextContent(/Miami|MIA/);
    expect(item).toHaveTextContent(/Bench SPG/i);
    expect(item).toHaveTextContent(/2025–26/);
    expect(item).not.toHaveTextContent(/0\.0|groups|regrouped/);
  }
  r.complete = r.membership_complete = false;
  expect(planStudy(r).answer.layout).not.toBe("empty");
});
it("keeps the whole ranked field in the table title, including on a later page", () => {
  const { r } = fixture(true, true);
  const plan = planStudy(r);
  expect(plan.step).not.toMatch(/Miami/);
  expect(plan.step).toMatch(/team/i);
  r.rows = r.rows.slice(1);
  r.offset = 1;
  r.page_size = 1;
  const later = planStudy(r);
  expect(later.answer.layout).toBe("listing");
  const card = render(
    <StudyHeadline plan={later} result={r} style="Minimal" wording="" />,
  ).container;
  expect(card).toHaveTextContent(/2nd|#2/);
  expect(card).not.toHaveTextContent(/first place|1st|leader/i);
});

it.each([true, false])(
  "uses the same scale for a derived percentage and its filters, including the unrounded cutoff (%s)",
  (against) => {
    const { r, stage } = fixture(against, true);
    stage.having = [
      ...stage.having!,
      { column: "games", op: "ge", value: 0.3456789 },
      { column: "games", op: "lt", value: 0.4 },
    ];
    const { plan } = surfaces(r, ["34.56789%", "< 40%", "37.5%"]);
    expect(plan.standalone).toMatch(/34.56789%.*< 40%/);
    expect(plan.standalone).not.toMatch(/0\.3456789|0\.4\b/);
  },
);
it.each(["minimum", "attempts", "rate", "strict"])(
  "rejects a claimed qualification that the directly comparable sample fails (%s)",
  (fault) => {
    const { r, first, stage } = fixture(true, true);
    if (fault === "minimum") first.minimums![0].minimum = 11;
    if (fault === "attempts") stage.having![0].value = 81;
    if (fault === "rate")
      stage.having = [{ column: "games", op: "lt", value: 0.375 }];
    if (fault === "strict")
      stage.having = [{ column: "last_date", op: "gt", value: 10 }];
    expect(planStudy(r).answer.summary).toBeUndefined();
  },
);

function partners(roles: boolean, shot = false) {
  const { r, first, stage, second } = fixture(false, shot);
  delete stage.rank;
  r.rank_complete = r.stages[2].rank_complete = null;
  first.team_ids = roles ? [1610612748] : [1610612748, 1610612749];
  if (roles) {
    first.steps = [];
    for (const [i, s] of [first, second, stage].entries()) {
      s.by = [...s.by!, "role"];
      r.stages[i].keys = s.by;
    }
  }
  for (const [i, x] of r.rows.entries()) {
    x.rank =
      x.tied =
      x.evidence.verified_rank =
      x.evidence.verified_tied =
      x.evidence.position_complete =
      x.evidence.ties_complete =
        null;
    if (roles) {
      x.keys = { team: 1610612748, role: i ? "bench" : "starter" };
      x.labels = { team: "MIA", role: i ? "Bench" : "Starter" };
      x.club = r.rows[0].club;
    }
  }
  return r;
}

it.each([true, false])(
  "compares the two complete samples once, with their own basis (by role %s)",
  (roles) => {
    const r = partners(roles);
    for (const rr of [r, { ...r, rows: [...r.rows].reverse() }]) {
      const { plan } = surfaces(rr, [
        "6.2",
        "5.2",
        "10",
        /bench/i,
        roles ? /starters/i : /MIL/,
      ]);
      const story = plan.answer.summary?.story;
      expect(story).toMatch(
        roles
          ? /starters.*1(?:\.0)? more steal per game.*bench/i
          : /MIA.*1(?:\.0)? more steal per game.*MIL/i,
      );
      expect(story).not.toMatch(/undefined|10 steals|appearance/);
    }
  },
);

it("compares shooting on the percentage-point scale, with unrounded inputs even in a tie on screen", () => {
  const r = partners(true, true);
  const story = () => planStudy(r).answer.summary?.story;
  expect(story()).toMatch(/starters.*1\.3 percentage points.*three.*bench/i);
  r.rows[1].values = { ...r.rows[0].values };
  expect(story()).toMatch(/same|equal|tied/i);
  for (const [i, x] of r.rows.entries())
    x.values = {
      ...x.values,
      total0: 74 + 3 * i,
      total1: 197 + 8 * i,
      games: (74 + 3 * i) / (197 + 8 * i),
    };
  expect(story()).toMatch(/less than .*percentage|0\.005 percentage/i);
  expect(story()).not.toMatch(/same|equal|tied/i);
  r.rows[1].values.total1 = 0;
  expect(story()).toBeUndefined();
});

it.each(["open", "excluded", "page", "scope", "duplicate"])(
  "refuses an unproven team comparison (%s)",
  (fault) => {
    const r = partners(false),
      q = r.request.stages[0] as GameStage;
    if (fault === "open") r.complete = false;
    if (fault === "excluded") r.rows[1].evidence.eligibility_complete = false;
    if (fault === "page") {
      r.has_more = true;
      r.group_count++;
      r.stages[2].groups++;
    }
    if (fault === "scope") q.team_ids!.push(1610612746);
    if (fault === "duplicate") r.rows[1].keys.team = r.rows[0].keys.team;
    expect(planStudy(r).answer.summary?.story).toBeUndefined();
  },
);

it("keeps the defending team as subject without treating opponents as a single team", () => {
  const { r } = fixture(true, false, false);
  const plan = planStudy(r);
  expect(plan.answer.summary?.story).toMatch(
    /Miami.*allowed 6.2 steals per (?:road )?game/i,
  );
});

it("names the event and the defensive point of view in a season-high ranking even with ties", () => {
  const { r, stage } = fixture(true);
  stage.metrics[1].op = "max";
  for (const x of r.rows) {
    x.values.games = 9;
    x.tied = x.evidence.verified_tied = 2;
    x.rank = x.evidence.verified_rank = 1;
  }
  const plan = planStudy(r);
  for (const label of [
    plan.step,
    plan.standalone,
    plan.answer.listing?.heading,
  ]) {
    expect(label).toMatch(/most steals allowed in (?:a|one) game/i);
    expect(label).not.toMatch(/Opponent High|undefined/i);
  }
  expect(plan.answer.summary?.tag).toMatch(/2 teams tied/);
});
it("does not invert the meaning of the lowest single-game high", () => {
  const { r, stage } = fixture(true);
  stage.metrics[1].op = "max";
  stage.rank!.order = "asc";
  for (const [i, x] of r.rows.entries()) x.values.games = 5 + i;
  const plan = planStudy(r);
  expect(plan.answer.summary?.tag).toMatch(/lowest single-game high/i);
  expect(plan.answer.listing?.heading).not.toMatch(/fewest steals allowed in/i);
});
it("distinguishes a place in descending order on a later page from the leader", () => {
  const { r } = fixture(true);
  r.offset = 1;
  r.page_size = 1;
  r.rows = r.rows.slice(1);
  const tag = planStudy(r).answer.summary?.tag;
  expect(tag).toMatch(/2nd.*(?:descending|high to low)/i);
  expect(tag).not.toMatch(/1st|winner|leader/i);
});

it("carries the game sample into the statement and keeps the floor separate from it", () => {
  const { r } = fixture(true, false, false);
  const plan = planStudy(r);
  const text = plan.answer.summary!.story!;
  expect(text).toMatch(/road/i);
  expect(text).not.toMatch(/6 games/i);
  const card = render(
    <StudyHeadline plan={plan} result={r} style="Classic" wording="" />,
  ).container;
  for (const c of [card, copyCard(card)])
    expect(c.textContent?.match(/road/gi)).toHaveLength(1);
  expect(plan.standalone).toMatch(/road/i);
});
it("retains which games and whose role inside the paired comparison", () => {
  const r = partners(true);
  (r.request.stages[0] as GameStage).steps = [{ wl: "L" }, { venue: "away" }];
  const plan = planStudy(r);
  expect(plan.answer.summary?.story).toMatch(/starters.*bench.*road losses/i);
  expect(plan.standalone).toMatch(/road losses/i);
});
