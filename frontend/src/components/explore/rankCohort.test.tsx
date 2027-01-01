import { ranking } from "../../test/rankSamples";
import { evidence } from "./evidence";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { openStandings } from "../../test/rankSamples";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import { answerFor } from "./answer";
import { copyCard } from "./snapshot";

function tied(secureFirst = false) {
  const [g, s] = openStandings();
  g.request.group_by = "player";
  g.rows[1].value = g.rows[1].answer_value = 23;
  g.rows[1].sample.total = 184;
  g.rows[1].sample.average = 23;
  s.rows[1].values.avg_pts = 23;
  for (const r of [g, s]) {
    for (const [i, x] of r.rows.entries()) {
      const secured = (i === 0) === secureFirst;
      const e = x.evidence!;
      Object.assign(e, {
        verified_rank: 1,
        verified_tied: 2,
        position_complete: secured,
        membership_complete: secured,
        rank_range: secured ? null : [1, 6],
      });
      x.rank = "group" in x || secured ? 1 : null;
      x.tied = "group" in x ? 2 : null;
    }
  }
  return [g, s] as const;
}
it.each(["Classic", "Comparison", "Context", "Minimal"])(
  "names only the secure participant in an open tie for first on either format · %s",
  (style) => {
    for (const later of [false, true])
      for (const r of tied(later)) {
        const a = answerFor(r);
        expect(a.ranking?.partial?.confirmed).not.toBe(true);
        expect(a.rankedSamples).toBeUndefined();
        const { container } = render(
          "view" in r ? (
            <StudyHeadline result={r} wording="" style={style} />
          ) : (
            <GameHeadline result={r} style={style} />
          ),
        );
        for (const card of [container, copyCard(container)]) {
          const hero = card.querySelector(".hero")!;
          expect(hero).toHaveTextContent(
            /First place secured.*may share the lead/i,
          );
          expect(hero).toHaveTextContent(later ? /Pat Moss/ : /Bonnie Foil/);
          expect(hero).not.toHaveTextContent(
            later ? /Bonnie Foil/ : /Pat Moss/,
          );
          expect(hero).toHaveTextContent(/23\.0\s*PPG/);
          expect(hero).toHaveTextContent(/2 players tied.*verified/i);
          expect(card.textContent?.match(/2\s+players tied/gi)).toHaveLength(1);
          expect(card).toHaveTextContent(/5 (?:more|other) players could/i);
          expect(card).toHaveTextContent(/ties may change|share.*may change/i);
        }
      }
  },
);
it("keeps first place attached to the row when increasing the page size reveals an uncertain neighbour", () => {
  for (const r of tied(true)) {
    for (const n of [2, 1]) {
      r.page_size = r.rows.length = n;
      r.has_more = n === 1;
      const a = answerFor(r);
      expect(a.ranking?.entries.map((y) => y.x.name)).toEqual(["Pat Moss"]);
      expect(a.ranking?.standalone).toMatch(/2 players tied.*verified/i);
      expect(a.ranking?.chart).toBeUndefined();
    }
  }
});
it("does not promote a neighbour when a confirmed place, population, value or tie is contradicted", () => {
  for (const problem of [
    "rank",
    "range",
    "generation",
    "membership",
    "tied",
    "value",
  ])
    for (const r of tied()) {
      const p = r.rows[1],
        e = p.evidence!;
      if (problem === "rank") p.rank = 2;
      if (problem === "range") e.rank_range = [2, 3];
      if (problem === "generation") r.generation = "";
      if (problem === "membership") e.membership_complete = false;
      if (problem === "tied") e.verified_tied = 3;
      if (problem === "value") {
        if ("sample" in p) p.value = p.answer_value = p.sample.average = 12;
        else p.values.avg_pts = 12;
      }
      expect(answerFor(r).ranking?.tag ?? "", problem).not.toMatch(
        /secured|confirmed/i,
      );
    }
});

function perfect(metric: "win_pct" | "ft_pct") {
  const [, s] = tied();
  if (s.request.stages[0].kind !== "games") throw Error();
  s.request.stages[0].measures = [metric];
  s.request.stages[0].rank!.column = metric;
  delete s.columns.avg_pts;
  s.columns[metric] = {
    label: "Rate",
    unit: "fraction",
    dimension: metric,
    precision: 2,
  };
  s.rows.forEach((x, i) => {
    delete x.values.avg_pts;
    Object.assign(x.values, { [metric]: 1, games: i ? null : 2 });
    x.rate_inputs = { [metric]: i ? [null, null] : [2, 2] };
    if (i) {
      Object.assign(x.evidence, {
        uncertain_measures: ["games"],
        value_ranges: { games: [2, 5] },
        rate_ranges: {
          [metric]: [
            [2, 5],
            [2, 5],
          ],
        },
      });
    }
  });
  return s;
}
it.each(["win_pct", "ft_pct"] as const)(
  "separates a proved %s from its possible sample sizes",
  (metric) => {
    const r = perfect(metric),
      a = answerFor(r);
    expect(a.ranking?.entries[0]).toMatchObject({
      value: "100.0%",
      x: { name: "Bonnie Foil" },
    });
    expect(a.ranking?.entries[0].basis).toContain("2–5 possible games");
    expect(a.ranking?.tag).toMatch(/secured/i);
    const el = render(<StudyHeadline result={r} wording="" />).container;
    for (const card of [el, copyCard(el)]) {
      expect(card.querySelector(".hero")).toHaveTextContent(
        metric === "ft_pct" ? /all made/i : /only wins/i,
      );
      expect(card).not.toHaveTextContent(/Ranks or ties may change/);
      expect(card).toHaveTextContent(/who shares first may change/i);
    }
    if (metric === "ft_pct")
      expect(a.ranking?.entries[0].basis).toContain("2–5 possible attempts");
    for (const issue of [
      "out of range",
      "disputed",
      "missing",
      "wrong volume",
      "unknown denominator",
    ]) {
      const q = structuredClone(r),
        x = q.rows[1],
        e = x.evidence;
      if (issue === "out of range") x.rate_inputs![metric] = [7, 7];
      if (issue === "disputed") e.uncertain_measures.push(metric);
      if (issue === "missing") x.values[metric] = null;
      if (issue === "wrong volume") e.rate_ranges![metric][0] = [1, 4];
      if (issue === "unknown denominator") e.rate_ranges![metric][1] = null;
      expect(answerFor(q).ranking?.tag ?? "", issue).not.toMatch(
        /secured|confirmed/i,
      );
    }
  },
);

function rankedRecords() {
  const [g] = tied();
  g.request.metric = "pts";
  g.request.calculation = "record";
  g.unit = "Record";
  g.note_info = [...g.note_info!, { code: "verified_values" }];
  g.notes.push("The box scores supply a provisional order.");
  for (const [i, x] of g.rows.entries()) {
    x.value = x.answer_value = 1;
    const n = x.sample.games!;
    Object.assign(x.sample, { wins: n, losses: 0, team_games: n });
    Object.assign(x.evidence!, {
      sample_complete: false,
      uncertain_measures: i ? ["wins"] : ["losses", "win_pct"],
      value_ranges: i
        ? { wins: [n, n + 1] }
        : { losses: [0, 2], win_pct: [n / (n + 2), 1] },
      rate_ranges: { win_pct: [i ? [n, n + 1] : null, [n, n + (i ? 1 : 2)]] },
    });
  }
  return g;
}
it("identifies the secure share of first in a changing W–L field and the verified record beside it", () => {
  const g = rankedRecords();
  const a = answerFor(g);
  expect(a.ranking?.entries[0]).toMatchObject({
    x: { name: "Bonnie Foil" },
    value: "100.0%",
  });
  expect(a.ranking?.entries[0].basis).toMatch(
    /8–0 verified.*up to 1 more win possible/i,
  );
  expect(a.ranking?.tag).toMatch(/secured/i);
  expect(a.ranking?.entries[0].basis).not.toMatch(/8–9/);
  expect(a.ranking?.partial?.mark(g.rows[0])).toMatch(/possible 1–6/i);
  const { grid } = evidence(g, undefined, undefined, undefined, a);
  expect(grid.columns.slice(-2).map((c) => c.name)).toEqual(["W–L", "Win %"]);
  expect(grid.rows[1].slice(-2)).toEqual(["8–0 verified", "100.0%"]);
  expect(grid.rows[0].slice(-2)).toEqual([
    "2–0 verified",
    "Possible 50.0%–100.0%",
  ]);
  const card = render(<GameHeadline result={g} />).container;
  for (const el of [card, copyCard(card)]) {
    expect(el).toHaveTextContent(/Bonnie Foil.*100\.0%.*8–0 verified/i);
    expect(el).not.toHaveTextContent(/Pat Moss/);
  }
  for (const issue of ["count", "games", "lower", "upper", "changing"]) {
    const r = structuredClone(g);
    const y = r.rows[1],
      e = y.evidence!;
    if (issue === "count") y.sample.losses = 1;
    if (issue === "games") y.sample.team_games = 9;
    if (issue === "lower") e.rate_ranges!.win_pct[0] = [7, 9];
    if (issue === "upper") e.rate_ranges!.win_pct[1] = [8, 10];
    if (issue === "changing") e.uncertain_measures.push("win_pct");
    expect(answerFor(r).ranking?.tag ?? "", issue).not.toMatch(
      /secured|confirmed/i,
    );
  }
});
it("keeps the confirmed W–L tie distinct from verified-only ties", () => {
  const g = rankedRecords();
  for (const x of g.rows)
    Object.assign(x.evidence!, {
      position_complete: true,
      ties_complete: true,
      membership_complete: true,
      sample_complete: true,
      uncertain_measures: [],
      value_ranges: {},
      rate_ranges: {},
      rank_range: null,
    });
  const a = answerFor(g);
  expect(a.ranking?.tag).toMatch(/tied.*first.*confirmed/i);
  expect(a.ranking?.entries).toHaveLength(2);
  expect(a.ranking?.entries[1].basis).toMatch(/8–0/);
});
it.each(["win_pct", "ft_pct"] as const)(
  "retains secure %s standings with an additional games condition and an optional percentile",
  (metric) => {
    const r = perfect(metric);
    const s = r.request.stages[0];
    if (s.kind !== "games") throw Error();
    s.having = [{ column: "games", op: "ge", value: 2 }];
    s.rank!.percentile = true;
    r.columns.percentile = {
      label: "Percentile",
      unit: "fraction",
      dimension: "percentile",
      precision: 2,
    };
    for (const row of r.rows) {
      row.values.percentile = null;
      row.evidence.uncertain_measures.push("percentile");
    }
    const a = answerFor(r);
    expect(a.ranking?.tag).toMatch(/secured/i);
    expect(a.ranking?.standalone).toMatch(/2 games|games.*2/i);
    expect(a.ranking?.warning).not.toMatch(/No minimum games/i);
    const bad = structuredClone(r);
    if (bad.request.stages[0].kind === "games")
      bad.request.stages[0].having![0].value = 3;
    expect(answerFor(bad).ranking?.tag ?? "").not.toMatch(/secured|confirmed/i);
  },
);

it("names a provisional first place even when both qualification and rate lack finite endpoints", () => {
  const [, r] = openStandings();
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.having = [{ column: "games", op: "ge", value: 2 }];
  r.notes = ["Another phrase for a verified-only order.", "Heavy missingness."];
  r.note_info = [{ code: "provisional_rank" }, { code: "unknown_inputs" }];
  for (const row of r.rows) {
    row.values.avg_pts = row.values.games = null;
    Object.assign(row.evidence, {
      eligibility_complete: false,
      rank_range: null,
      uncertain_measures: ["avg_pts", "games"],
    });
  }
  const a = answerFor(r);
  expect(a.ranking?.entries[0]).toMatchObject({
    x: { name: "Pat Moss" },
    value: "Unsettled",
  });
  expect(a.ranking?.tag).toMatch(/verified games.*provisional/i);
  expect(a.ranking?.warning).toMatch(/qualification.*change/i);
  expect(a.ranking?.chart).toBeUndefined();
  const el = render(<StudyHeadline result={r} wording="" />).container;
  for (const t of [el, copyCard(el)]) {
    expect(t).toHaveTextContent(/Pat Moss/);
    expect(t).toHaveTextContent(/PPG/);
    expect(t).not.toHaveTextContent(
      /highest rate|confirmed first|leader confirmed|0\.0/,
    );
  }
  const q = structuredClone(r);
  q.note_info = [null, null];
  expect(answerFor(q).ranking).toBeUndefined();
  const q2 = structuredClone(r);
  q2.rows[0].rank = 1;
  expect(answerFor(q2).ranking?.tag ?? "").not.toMatch(/confirmed|secured/i);
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "distinguishes the size of the requested ranking from a %s excerpt on both contracts",
  (style) => {
    const [g, s] = ranking();
    g.request.limit = s.request.stages[0].rank!.top = 5;
    g.request.include_ties = true;
    for (const r of [g, s]) {
      r.group_count = 5;
      if ("view" in r) {
        r.stages[0].groups = 5;
        r.stages[0].inputs = 52;
      }
      const el = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" style={style} />
        ) : (
          <GameHeadline result={r} style={style} />
        ),
      ).container;
      for (const card of [el, copyCard(el)]) {
        expect(card).toHaveTextContent(/Through rank 5 including ties/i);
        if (style === "Minimal") {
          expect(card).toHaveTextContent(/1 shown/);
          expect(card).not.toHaveTextContent("Bonnie Foil");
        } else {
          expect(card).toHaveTextContent(
            /Second.*Bonnie Foil.*21.4 PPG.*8 bench appearances/,
          );
          expect(card).toHaveTextContent(/2 shown/);
        }
      }
    }
  },
);
it("lifts provisional rank bounds alongside the value and separates missing scores from omitted games", () => {
  const [, r] = openStandings();
  r.stages[0].excluded.unresolved = 2;
  r.entrants_without_value = 5;
  for (const style of ["Classic", "Context", "Minimal", "Comparison"]) {
    const el = render(
      <StudyHeadline result={r} wording="" style={style} />,
    ).container;
    for (const view of [el, copyCard(el)]) {
      expect(view.querySelector(".hero")).toHaveTextContent(
        /Provisional rank 1–6/i,
      );
      expect(view.textContent?.match(/Provisional rank 1–6/gi)).toHaveLength(1);
      expect(view).toHaveTextContent(
        /5 (?:more|other) players could.*All 5 have no verified PPG/i,
      );
      expect(view).toHaveTextContent(/2 unresolved player-game records/i);
      expect(view).not.toHaveTextContent(/Second|Bonnie Foil/);
    }
  }
  for (const n of [6, -1, 1.5, NaN, 0]) {
    r.entrants_without_value = n;
    expect(answerFor(r).ranking?.notices.join(" ")).not.toMatch(
      /no verified PPG/,
    );
  }
});

it("keeps a named field and the games restriction on a settled rank with unsettled averages", () => {
  const [r] = ranking();
  Object.assign(r, {
    group_count: 2,
    has_more: false,
    complete: false,
    excluded: 2,
  });
  Object.assign(r.request, {
    steps: [{ stat: "minutes", min_value: 26 }],
    player_ids: [203, 204],
  });
  for (const [i, row] of r.rows.entries()) {
    Object.assign(row.evidence!, {
      sample_complete: false,
      uncertain_measures: ["avg_pts"],
      value_ranges: { avg_pts: i ? [20.512, 21.375] : [22.218, 23] },
    });
  }
  const a = answerFor(r);
  expect(a.ranking?.partial?.confirmed).toBe(true);
  const el = render(<GameHeadline result={r} />).container;
  for (const v of [el, copyCard(el)]) {
    expect(v).toHaveTextContent(/22\.2–23\.0/);
    expect(v).toHaveTextContent(/Bonnie Foil/);
    expect(v).toHaveTextContent(/Ranks and ties confirmed/);
    expect(v).not.toHaveTextContent(/ranks may change|NBA-high/i);
  }
  expect(a.ranking?.story).toMatch(/at least 26 minutes/);
  r.request.player_ids = [203, 204, 205];
  expect(answerFor(r).ranking?.partial?.confirmed).not.toBe(true);
});

it("grounds the finding itself in the requested subset, independent of ranks elsewhere", () => {
  for (const r of ranking()) {
    const s = "view" in r ? r.request.stages[0] : r.request;
    Object.assign(s, { steps: [], opponent_ids: [1610612738] });
    r.identities = {
      players: [],
      teams: [{ id: 1610612738, name: "Boston Celtics", abbr: "BOS" }],
    };
    expect(answerFor(r).ranking?.story).toMatch(
      /against (the )?(Boston Celtics|BOS)/i,
    );
  }
});

it("distinguishes possible outcomes from the verified position without combining unrelated endpoints", () => {
  const [, r] = openStandings();
  const s = r.request.stages[0];
  if (s.kind !== "games") throw new Error();
  s.measures = ["wins", "losses", "win_pct"];
  s.rank!.column = "wins";
  s.steps = [{ stat: "minutes", min_value: 30 }];
  delete r.columns.avg_pts;
  for (const [key, unit] of [
    ["wins", "W"],
    ["losses", "L"],
    ["win_pct", "fraction"],
  ]) {
    r.columns[key] = { ...r.columns.games, unit, label: key };
  }
  for (const [i, row] of r.rows.entries()) {
    row.values = { games: null, wins: null, losses: null, win_pct: null };
    const w = 26 - i;
    Object.assign(row.evidence, {
      membership_complete: !i,
      uncertain_measures: ["games", "wins", "losses", "win_pct"],
      value_ranges: {
        games: [w + 10, w + 13],
        wins: [w, w + 1],
        losses: [10, 12],
        win_pct: [w / (w + 12), (w + 1) / (w + 11)],
      },
      rate_ranges: {
        win_pct: [
          [w, w + 1],
          [w + 10, w + 13],
        ],
      },
    });
  }
  const a = answerFor(r);
  expect(a.ranking?.entries[0].value).toBe("26–27");
  expect(a.ranking?.tag).toMatch(/provisional/i);
  const el = render(<StudyHeadline result={r} wording="" />).container;
  for (const v of [el, copyCard(el)]) {
    expect(v).toHaveTextContent(/26–27\s*wins/i);
    expect(v).toHaveTextContent(/68\.4%–73\.0%/);
    expect(v).not.toHaveTextContent(
      /first place confirmed|led (the|in)|68\.42/,
    );
  }
  for (const bad of [
    [26, 44],
    [25, 26.5],
    [-1, 27],
  ]) {
    const z = structuredClone(r);
    z.rows[0].evidence.value_ranges.wins = bad as [number, number];
    expect(answerFor(z).ranking).toBeUndefined();
  }
});

it("names the provisional field and puts its game restriction beside the disputed score", () => {
  for (const r of openStandings()) {
    if ("view" in r) {
      const stage = r.request.stages[0];
      if (stage.kind !== "games") throw Error("Expected game sample");
      stage.steps = [{ stat: "minutes", min_value: 37 }];
    } else r.request.steps = [{ stat: "minutes", min_value: 37 }];
    const el = render(
      "view" in r ? (
        <StudyHeadline result={r} wording="" style="Minimal" />
      ) : (
        <GameHeadline result={r} style="Minimal" />
      ),
    ).container;
    for (const card of [el, copyCard(el)]) {
      expect(card.querySelector(".hero")).toHaveTextContent(/37\+ MIN/);
      expect(card.textContent?.match(/37\+\s*MIN/gi)).toHaveLength(1);
      expect(card).toHaveTextContent(/5 (more|other) players could/);
    }
  }
});

it.each([36, 48])(
  "uses the same conservative bounds on per-%i leader cards, copies and exported standings",
  (minutes) => {
    const [, r] = openStandings();
    const stage = r.request.stages[0];
    if (stage.kind !== "games") throw new Error("Expected game samples");
    stage.steps = [];
    const metric = minutes === 36 ? "total_pts" : "total_reb";
    const unit = minutes === 36 ? "PTS" : "REB";
    stage.measures = [metric, "total_minutes"];
    stage.compute = [
      { id: "rate", op: "per_minute", args: [metric, "total_minutes"] },
      { id: "scaled", op: "product", args: ["rate", minutes] },
    ];
    stage.rank!.column = "scaled";
    delete r.columns.avg_pts;
    Object.assign(r.columns, {
      [metric]: { unit, precision: 0, label: "Total" },
      total_minutes: { unit: "min", precision: 2, label: "Total minutes" },
      rate: {
        unit: unit + "/min",
        precision: 4,
        label: "rate",
        denominator: "total_minutes",
      },
      scaled: {
        unit: unit + "/" + minutes + " min",
        precision: 3,
        label: "scaled",
        denominator: "total_minutes",
      },
    });
    r.rows.forEach(({ values }, i) => {
      delete values.avg_pts;
      Object.assign(values, {
        [metric]: 100 - 10 * i,
        total_minutes: 200,
        rate: (100 - 10 * i) / 200,
        scaled: ((100 - 10 * i) / 200) * minutes,
      });
    });
    r.stages[0].excluded.unresolved = 2;
    r.entrants_without_value = 5;
    r.notes = ["New language"];
    r.note_info = [{ code: "player_clock" }];
    const a = answerFor(r);
    if (!a.ranking || !("tableScope" in a.ranking))
      throw new Error("Expected ranked table");
    for (const text of [a.ranking.tableScope, a.ranking.standalone]) {
      expect(text).toMatch(
        /conservative bounds.*5 other players.*range may be narrower/i,
      );
      expect(text).toMatch(/unverified minutes/i);
    }
    expect(
      evidence(r, undefined, undefined, undefined, a).grid.rows[0][0],
    ).toBe("#1 verified\nBounds 1–6");
    for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
      const card = render(
        <StudyHeadline result={r} wording="" style={style} />,
      ).container;
      for (const view of [card, copyCard(card)]) {
        expect(view).toHaveTextContent(/rank bounds 1–6/i);
        expect(view).toHaveTextContent(
          /conservative bounds.*5 other players.*All 5 have no verified.*range may be narrower/i,
        );
        expect(view).not.toHaveTextContent(/could enter|possible 1–6/i);
      }
    }
    r.entrants_missing_minutes = 5;
    const confirmed = answerFor(r);
    if (!confirmed.ranking || !("tableScope" in confirmed.ranking))
      throw Error();
    for (const value of [
      confirmed.ranking.tableScope,
      confirmed.ranking.standalone,
      confirmed.ranking.warning,
    ]) {
      expect(value).toMatch(
        /2 unresolved player-game records excluded.*Separately, unverified minutes.*5 other players/i,
      );
      expect(value).toMatch(
        /Conservative bounds count all 5.*may be narrower/i,
      );
      expect(value?.match(/unverified minutes/gi)).toHaveLength(1);
    }
    for (const style of ["Classic", "Minimal", "Comparison", "Context"]) {
      const el = render(
        <StudyHeadline result={r} wording="" style={style} />,
      ).container;
      for (const v of [el, copyCard(el)]) {
        expect(v).toHaveTextContent(
          /Separately, unverified minutes.*5 other players/i,
        );
        expect(v).toHaveTextContent(
          /bounds include all 5.*range may be narrower/i,
        );
        expect(v).toHaveTextContent(/2 unresolved player-game records/i);
      }
    }
    for (const count of [0, 4, 6, 1.5, NaN]) {
      r.entrants_missing_minutes = count;
      expect(answerFor(r).ranking?.warning).not.toMatch(
        /Separately, unverified minutes/i,
      );
    }
    delete r.entrants_missing_minutes;
    r.notes = [];
    r.note_info = [];
    expect(answerFor(r).ranking?.warning).not.toMatch(/unverified minutes/i);
    // Rank 1 and 2 are distinct even though both per-minute results
    // would print the same tenth. Neither position is guaranteed.
    Object.assign(r.rows[1].values, {
      [metric]: 100,
      total_minutes: 200.2,
      rate: 100 / 200.2,
      scaled: (100 / 200.2) * minutes,
    });
    const close = answerFor(r);
    const labels = close.rows.map((x) => x.values.scaled.text);
    expect(labels).toEqual(
      minutes === 36 ? ["18.00", "17.98"] : ["24.00", "23.98"],
    );
    const grid = evidence(r, undefined, undefined, undefined, close).grid;
    labels.forEach((label, i) => expect(grid.rows[i]).toContain(label));
    for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
      const card = render(
        <StudyHeadline result={r} wording="" style={style} />,
      ).container;
      if (style === "Classic")
        expect(card).toHaveTextContent(
          minutes === 36
            ? /most points per 36 minutes in verified games/i
            : /most rebounds per 48 minutes in verified games/i,
        );
      const hero = card.querySelector(".hero");
      expect(hero).toHaveTextContent(minutes === 36 ? "18.0" : "24.0");
      expect(hero).not.toHaveTextContent(labels[0]);
      expect(hero).toHaveTextContent(/provisional rank bounds 1–6/i);
      // The list cutoff is a display boundary, not a guaranteed place.
      for (const v of [card, copyCard(card)])
        expect(v).toHaveTextContent(/Table · Through rank 2 including ties/i);
      const detail = card.querySelector("details.rounding");
      expect(detail).not.toHaveAttribute("open");
      expect(detail).toHaveTextContent(/verified (rates|figures)/i);
      expect(detail?.querySelector("summary")).toHaveTextContent(
        minutes === 36 ? /round to 18\.0/ : /round to 24\.0/,
      );
      expect(detail?.querySelector("summary")).toHaveTextContent(
        /Moss and Foil have different verified rates/i,
      );
      for (const [index, label] of labels.entries()) {
        expect(card).toHaveTextContent(label);
        expect(detail).toHaveTextContent(label);
        expect(detail?.querySelector("summary")).not.toHaveTextContent(label);
        const row = detail?.querySelectorAll("span")[index];
        expect(row).toHaveTextContent(index ? "Bonnie Foil" : "Pat Moss");
        expect(row).toHaveTextContent(label);
        expect(copyCard(card)).toHaveTextContent(label);
      }
    }
    // A nearby number alone never establishes a second verified rate.
    r.rows[1].evidence.uncertain_measures.push("scaled");
    r.rows[1].evidence.value_ranges.scaled = [0, 42];
    const conflicted = render(
      <StudyHeadline result={r} wording="" />,
    ).container;
    expect(conflicted.querySelector("details.rounding")).toBeNull();
    expect(copyCard(conflicted)).not.toHaveTextContent(
      /compare the verified rates/i,
    );
  },
);
