import type { ColumnId } from "../../api/search";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { pair } from "../../test/answerSamples";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import { answerFor } from "./answer";
import { comparisonTable } from "./answerTable";
import { copyCard } from "./snapshot";
import { studyLog } from "./studyGames";

function cases() {
  const { game, study } = pair();
  const q = study.request.stages[0];
  if (q.kind !== "games") throw Error();
  delete q.period;
  delete game.request.period;
  game.unit = "PPG";
  study.columns.avg_pts.unit = "PTS/G";
  q.steps = game.request.steps = [{ stat: "minutes", min_value: 25 }];
  study.complete = study.stages[0].complete = game.complete = false;
  study.stages[0].excluded = { unresolved: 2 };
  study.additional_possible_groups = game.additional_possible_groups = 0;
  game.excluded = 2;
  game.display_complete = false;
  game.note_info = [{ code: "excluded_conditions", count: 2 }];
  game.notes = ["Excluded 2 rows with unresolved appearances or conditions."];
  study.note_info = [
    { code: "excluded_support", count: 2 },
    { code: "marked_values" },
  ];
  study.notes = [
    "The supporting sample omits 2 rows with unresolved appearances or conditions.",
    "Marked values can change when unresolved records are settled.",
  ];
  const scalar = structuredClone(game);
  delete scalar.membership_complete;
  for (const row of scalar.rows) delete row.evidence;
  game.request.analysis = {
    version: "1",
    measures: ["avg_pts"],
    within: [],
    minimums: [],
    having: [],
  };
  game.rows.forEach((row, i) => {
    row.values = { avg_pts: Number(row.value) };
    const other = study.rows[1 - i];
    other.evidence = structuredClone(other.evidence);
    other.values.avg_pts = other.values.games = null;
    const e = row.evidence!;
    e.sample_complete = false;
    e.value_ranges = { avg_pts: i ? [6.25, 6.26] : [6.5, 7.25] };
    e.uncertain_measures = ["avg_pts"];
    other.evidence.uncertain_measures = ["games", "avg_pts"];
    other.evidence.value_ranges = {
      avg_pts: e.value_ranges.avg_pts!,
      games: i ? [4, 5] : [8, 9],
    };
  });
  return { game, scalar, study };
}

for (const mode of ["Classic", "Minimal", "Context", "Comparison"]) {
  it.each(["game", "scalar", "study"] as const)(
    mode + " explains each player's own sample on partial %s results",
    (kind) => {
      const r = cases()[kind];
      const { container } = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="Unused" style={mode} />
        ) : (
          <GameHeadline result={r} style={mode} />
        ),
      );
      for (const el of [container, copyCard(container)]) {
        expect(el).toHaveTextContent(/partial/i);
        expect(el).toHaveTextContent(/North Park.*East Lake/);
        expect(el).toHaveTextContent(/25\+ MIN/);
        expect(el).toHaveTextContent(/2025.26/);
        expect(el).toHaveTextContent(/PPG/);
        expect(el).toHaveTextContent(/2 (?:other )?(?:games|appearances)/);
        expect(el).toHaveTextContent(
          kind === "study" ? /8–9 games/ : /8 confirmed games/i,
        );
        expect(el).toHaveTextContent(kind === "scalar" ? /7\.3/ : /6\.5–7\.3/);
        expect(el).toHaveTextContent(
          kind === "scalar" ? /6\.3/ : /6\.25–6\.26/,
        );
        expect(el).not.toHaveTextContent(
          /verified winner|higher|more points|rankings|\.0000|#1|by player|all qualifying|undefined/i,
        );
        expect(el.querySelector(".barTrack")).toBeNull();
      }
      const a = answerFor(r);
      expect(a.comparable).toBe(false);
      expect(a.gaps.size).toBe(0);
      if ("view" in r) expect(studyLog(r, undefined, a)).toBeUndefined();
    },
  );
}

it("keeps source rows, labels and ranges bound together in selected tables", () => {
  const { study, game } = cases();
  for (const a of [answerFor(game), answerFor(study)]) {
    const grid = comparisonTable(a.source, a)?.grid;
    expect(grid).toBeDefined();
    const north = grid!.rows.find((r) => r[0] === "North Park");
    expect(north![1]).toMatch(/8–9|8 verified/);
    expect(north![2]).toContain("6.5–7.3");
    const data = structuredClone(a.source);
    expect(comparisonTable(data, a)).toBeUndefined();
  }
});

it("doesn't turn damaged samples, incomplete membership or possible entrants into side-by-side statements", () => {
  for (const change of [
    (x: ReturnType<typeof cases>) => {
      x.study.membership_complete = false;
    },
    (x: ReturnType<typeof cases>) => {
      x.study.additional_possible_groups = 1;
    },
    (x: ReturnType<typeof cases>) => {
      x.study.has_more = true;
    },
    (x: ReturnType<typeof cases>) => {
      x.study.rows[0].evidence.value_ranges.games = [0, 1];
    },
    (x: ReturnType<typeof cases>) => {
      x.study.rows[0].evidence.value_ranges.avg_pts = [9, 8];
    },
    (x: ReturnType<typeof cases>) => {
      x.study.rows[0].evidence.eligibility_complete = false;
    },
    (x: ReturnType<typeof cases>) => {
      x.study.rows[0].keys.player = 9;
    },
    (x: ReturnType<typeof cases>) => {
      x.study.rows[1].missing.push("avg_pts");
    },
  ]) {
    const x = cases();
    change(x);
    expect(answerFor(x.study).layout).not.toBe("provisional");
  }
  const { game, scalar } = cases();
  game.rows[0].evidence!.value_ranges.avg_pts = [5, 6];
  scalar.rows[1].game_ids[0] = scalar.rows[1].game_ids[1];
  expect(answerFor(game).layout).toBeUndefined();
  expect(answerFor(scalar).layout).toBeUndefined();
});

it("keeps a supported range when another eligible player's full sample has no bounds", () => {
  const { game, study } = cases();
  game.rows[1].evidence!.value_ranges = {};
  study.rows[0].evidence.value_ranges = {};
  for (const r of [game, study]) {
    const { container } = render(
      "view" in r ? (
        <StudyHeadline result={r} wording="Question" style="Classic" />
      ) : (
        <GameHeadline result={r} style="Classic" />
      ),
    );
    const a = answerFor(r);
    expect(a.layout).toBe("provisional");
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent(/North Park.*6.5–7.3.*East Lake/);
      expect(el).toHaveTextContent("PPG");
      expect(el).toHaveTextContent("unresolved");
      expect(el).not.toHaveTextContent(
        /query budget|2 players|[0-9]+ groups|leader|wins by/i,
      );
      if ("view" in r) expect(el).not.toHaveTextContent(/4–5|6.3/);
      else expect(el).toHaveTextContent(/4 confirmed games.*6\.3/);
    }
    expect(a.gaps.size).toBe(0);
    const table = comparisonTable(r, a)!;
    expect(table.grid.rows.find((x) => x[0] === "East Lake")![2]).toMatch(
      /Unresolved|verified/i,
    );
    expect(table.wording).toMatch(/East Lake.*unresolved/i);
  }
});

it("a named possible addition remains outside the verified rows on the card and table", () => {
  const { game, study } = cases();
  game.rows.pop();
  game.identities = {
    players: [
      { id: 2, name: "East Lake" },
      { id: 9, name: "North Park" },
    ],
    teams: [],
  };
  study.rows.shift();
  game.possible_entrants = ["East Lake"];
  study.possible_entrants = [
    { keys: { player: 2 }, labels: { player: "East Lake" } },
  ];
  study.stages[0].additional_possible_groups = 1;
  study.stages[0].membership_complete = false;
  for (const r of [game, study]) {
    r.group_count = r.additional_possible_groups = 1;
    r.membership_complete = false;
    const { container } = render(
      "view" in r ? (
        <StudyHeadline result={r} wording="Question" style="Minimal" />
      ) : (
        <GameHeadline result={r} style="Minimal" />
      ),
    );
    const a = answerFor(r);
    expect(a.layout).toBe("provisional");
    expect(a.comparable).toBe(false);
    expect(a.gaps.size).toBe(0);
    const table = comparisonTable(r, a)!;
    expect(table.grid.rows).toHaveLength(1);
    for (const el of [container, copyCard(container)]) {
      expect(el).toHaveTextContent("6.5–7.3");
      expect(el).toHaveTextContent(/East Lake may also qualify/);
      expect(el).not.toHaveTextContent(
        /2 players|by player|[0-9]+ groups|leader|wins by/i,
      );
    }
    expect(table.wording).toMatch(/East Lake may also qualify/);
  }
  study.possible_entrants[0].keys.player = 7;
  game.possible_entrants = ["Somebody else"];
  expect(answerFor(game).layout).toBeUndefined();
  expect(answerFor(study).layout).toBeUndefined();
});

it("keeps each supported average when its verified sample alone clears the requested floor", () => {
  const { scalar, study } = cases();
  scalar.request.minimum = 4;
  const q = study.request.stages[0];
  if (q.kind !== "games") throw Error();
  q.minimums = [{ by: ["player"], stat: "games", minimum: 4 }];
  for (const r of [scalar, study]) {
    const a = answerFor(r);
    expect(a.layout).toBe("provisional");
    expect(a.provisional?.scope).toContain("Minimum 4 games per player");
    expect(a.provisional?.samples).toHaveLength(2);
    expect(a.gaps.size).toBe(0);
    expect(comparisonTable(r, a)?.wording).toContain(
      "Minimum 4 games per player",
    );
  }
  scalar.request.minimum = q.minimums[0].minimum = 5;
  for (const r of [scalar, study])
    expect(answerFor(r).provisional).toBeUndefined();
});

it("describes a missing verified sample without calling it zero or claiming eligibility", () => {
  const { scalar: r } = cases();
  const [x, y] = r.rows;
  r.rows = [x];
  r.group_count = 1;
  r.identities = {
    players: [x, y].map((p) => ({ id: p.player_id!, name: p.player_name! })),
    teams: [],
  };
  r.request.minimum = 5;
  const a = answerFor(r);
  expect(a.provisional?.warning).toContain(
    "No confirmed qualifying result for East Lake",
  );
  expect(a.gaps.size).toBe(0);
  expect(comparisonTable(r, a)?.grid.rows).toHaveLength(1);
  expect(a.provisional?.standalone).not.toMatch(
    /0 games|may also qualify|failed/i,
  );
  r.has_more = true;
  expect(answerFor(r).provisional).toBeUndefined();
});

it("keeps shooting evidence off a partial card when its makes, attempts and accuracy contradict", () => {
  const { scalar, study } = cases();
  scalar.request.metric = "fg_pct";
  scalar.request.calculation = "rate";
  scalar.unit = "FG%";
  for (const row of scalar.rows) {
    row.value = row.answer_value = 0.5;
    row.sample.numerator = 5;
    row.sample.denominator = 10;
  }
  expect(answerFor(scalar).provisional).toBeDefined();
  scalar.rows[0].sample.denominator = 12;
  expect(answerFor(scalar).provisional).toBeUndefined();
  const q = study.request.stages[0];
  if (q.kind !== "games") throw Error();
  q.measures = ["fg_pct"];
  delete study.columns.avg_pts;
  study.columns.fg_pct = {
    label: "Field goal percentage",
    dimension: "ratio",
    unit: "fraction",
    precision: 1,
  };
  for (const row of study.rows) {
    const e = row.evidence;
    delete row.values.avg_pts;
    row.values.fg_pct = null;
    e.uncertain_measures = ["games", "fg_pct"];
    delete e.value_ranges.avg_pts;
    e.value_ranges.fg_pct = [0.5, 0.55];
    row.rate_inputs = { fg_pct: [null, null] };
    e.rate_ranges = {
      fg_pct: [
        [5, 7],
        [10, 13],
      ],
    };
  }
  expect(answerFor(study).provisional).toBeDefined();
  study.rows[0].evidence.value_ranges.fg_pct = [0.85, 0.95];
  expect(answerFor(study).provisional).toBeUndefined();
});

function openPair(kind: "record" | "wins" | "losses" | "total" | "rate") {
  const { game, study, scalar } = cases();
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  const rate = kind === "rate";
  const keys: ColumnId[] =
    kind === "record"
      ? ["wins", "losses"]
      : [kind === "total" ? "total_pts" : rate ? "win_pct" : kind];
  const settled = kind === "losses" || kind === "total";
  game.complete = game.display_complete = settled;
  game.note_info!.push({ code: settled ? "rows_settled" : "verified_values" });
  game.notes.push("Values have been checked.");
  game.request.analysis!.measures = keys;
  game.request.calculation = kind === "record" ? "wins" : kind;
  game.request.metric = kind === "total" ? "pts" : "win_pct";
  game.unit = rate ? "Win %" : kind === "total" ? "PTS" : kind;
  scalar.request.calculation = kind;
  scalar.request.metric = game.request.metric;
  scalar.unit = kind === "record" ? "W–L" : game.unit;
  s.measures = keys;
  delete study.columns.avg_pts;
  for (const key of keys) {
    const unit = (
      {
        wins: "W",
        losses: "L",
        win_pct: "fraction",
        total_pts: "PTS",
      } as Record<string, string>
    )[key];
    study.columns[key] = { label: key, unit, dimension: unit, precision: 0 };
  }
  for (const [i, row] of game.rows.entries()) {
    const gp = i ? 4 : 8,
      w = i ? 3 : 6,
      l = gp - w,
      v = w / gp;
    const raw: Record<string, number> = {
      wins: w,
      losses: l,
      win_pct: v,
      total_pts: i ? 25 : 58,
    };
    const original = scalar.rows[i],
      other = study.rows[1 - i];
    row.value = row.answer_value = raw[keys[0]];
    original.value = original.answer_value = kind === "record" ? v : row.value;
    for (const x of [original, row])
      Object.assign(x.sample, {
        wins: w,
        losses: l,
        team_games: gp,
        numerator: w,
        denominator: gp,
      });
    if (rate) row.rate_inputs = other.rate_inputs = { win_pct: [w, gp] };
    const e = row.evidence!,
      b = other.evidence;
    e.sample_complete = !i;
    e.uncertain_measures = i && !settled ? [keys[0]] : [];
    e.value_ranges =
      i && !settled ? { [keys[0]]: rate ? [v, 4 / 5] : [3, 4] } : {};
    b.uncertain_measures = i ? ["games", ...e.uncertain_measures] : [];
    b.value_ranges = i ? { ...e.value_ranges, games: [4, 5] } : {};
    row.values = Object.fromEntries(keys.map((k) => [k, raw[k]]));
    other.values = { games: i ? null : gp, ...row.values };
    if (i && !settled) other.values[keys[0]] = null;
    if (i && rate) {
      other.rate_inputs = { win_pct: [null, null] };
      b.rate_ranges = e.rate_ranges = {
        win_pct: [
          [3, 4],
          [4, 5],
        ],
      };
    }
  }
  return { game, study, scalar };
}
it.each(["record", "wins", "losses", "rate", "total"] as const)(
  "distinguishes settled %s from provisional values and verified-only results on named subjects",
  (kind) => {
    const { game, study, scalar } = openPair(kind);
    for (const r of [game, study, scalar]) {
      const a = answerFor(r);
      expect(a.provisional?.samples.map((s) => s.label)).toEqual([
        "North Park",
        "East Lake",
      ]);
      expect(a.gaps.size).toBe(0);
      const table = comparisonTable(r, a)?.grid;
      expect(table?.rows).toHaveLength(2);
      for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
        const v = render(
          "view" in r ? (
            <StudyHeadline result={r} style={style} wording="" />
          ) : (
            <GameHeadline result={r} style={style} />
          ),
        ).container;
        for (const el of [v, copyCard(v)]) {
          expect(el).toHaveTextContent(/North Park.*East Lake/);
          expect(el).toHaveTextContent(/25\+ MIN/);
          expect(el.querySelector(".barTrack")).toBeNull();
          expect(el).not.toHaveTextContent(
            /led|higher|more per game|leader|undefined/,
          );
          if (r === scalar) {
            expect(el).toHaveTextContent(/confirmed games only/i);
            if (kind === "record") expect(el).toHaveTextContent(/6–2.*3–1/);
          } else if (kind === "total" || kind === "losses") {
            expect(el).toHaveTextContent(
              kind === "total" ? /58.*25/ : /2 losses.*1 loss/i,
            );
            expect(el).toHaveTextContent(/figures confirmed|values confirmed/i);
            expect(el).not.toHaveTextContent(
              /could change the result|values may change/,
            );
          } else if (kind === "rate")
            expect(el).toHaveTextContent(/75.0%.*75.0%?–80.0%/);
          else expect(el).toHaveTextContent(/6 wins.*3 or 4 wins/i);
        }
      }
    }
  },
);
it("never infers definitive point totals, a record or a fixed margin from unsupported bounds", () => {
  for (const fault of ["loss", "interval", "volume", "eligibility", "flag"]) {
    const { game, study, scalar } = openPair(
      fault === "flag" ? "total" : fault === "volume" ? "rate" : "record",
    );
    if (fault === "loss") {
      scalar.rows[0].sample.wins = 50;
      expect(answerFor(scalar).provisional).toBeUndefined();
      continue;
    }
    if (fault === "volume")
      game.rows[1].evidence!.rate_ranges!.win_pct[1] = [7, 8];
    if (fault === "interval")
      game.rows[1].evidence!.value_ranges.wins = [3, 10];
    if (fault === "flag") game.display_complete = false;
    if (fault === "eligibility")
      game.rows[1].evidence!.eligibility_complete = false;
    expect(answerFor(game).provisional, fault).toBeUndefined();
    if (fault === "interval") {
      study.rows[0].evidence.value_ranges.wins = [3, 8];
      expect(answerFor(study).provisional).toBeUndefined();
    }
  }
});
