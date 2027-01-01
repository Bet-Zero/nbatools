import { expect, it } from "vitest";
import { render } from "@testing-library/react";
import { ranking } from "../../test/rankSamples";
import StudyHeadline from "./StudyHeadline";
import { GameHeadline } from "../results/patterns/GameAnswer";
import { copyCard } from "./snapshot";
import { answerFor } from "./answer";
import { evidence } from "./evidence";

function periods(halves = false) {
  const [, r] = ranking();
  const q = r.request.stages[0];
  if (q.kind !== "games" || !q.rank) throw Error();
  q.steps = [];
  q.period = halves ? "halves" : "quarters";
  q.by = ["player", "period"];
  q.rank.within = ["period"];
  q.rank.top = 2;
  r.stages[0].keys = q.by;
  r.columns.avg_pts.unit = halves ? "PTS/H" : "PTS/Q";
  r.rows = Array.from({ length: halves ? 2 : 4 }, (_, i) =>
    r.rows.map((row) => {
      const x = structuredClone(row);
      x.keys.period = x.labels.period = (halves ? "H" : "Q") + (i + 1);
      x.values.avg_pts = Number(x.values.avg_pts) - 16 + i;
      return x;
    }),
  ).flat();
  r.group_count = r.page_size = r.stages[0].groups = r.rows.length;
  r.has_more = false;
  r.notes = ["credit reconciliation text", "threshold arbitrary"];
  r.note_info = [{ code: "period_conflict", key: "PTS" }, { code: "one_game" }];
  return r;
}

it.each([false, true])(
  "uses a separate result for every regulation period including the last (halves %s)",
  (halves) => {
    const r = periods(halves);
    const a = answerFor(r);
    expect(a.ranking?.entries).toHaveLength(halves ? 2 : 4);
    const key = halves ? "H2" : "Q4";
    for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
      const root = render(
        <StudyHeadline result={r} wording="" style={style} />,
      ).container;
      for (const el of [root, copyCard(root)]) {
        expect(el).toHaveTextContent(key);
        expect(el).toHaveTextContent(/Pat Moss.*7\.0/);
        expect(el).toHaveTextContent(/2.*ties/i);
        expect(el).toHaveTextContent(/box scores.*disagree/i);
        expect(el).not.toHaveTextContent(
          /groups|credit reconciliation text|wire|threshold arbitrary/i,
        );
      }
    }
    const grid = evidence(r, undefined, undefined, undefined, a).grid;
    expect(grid.rows.at(-1)!.join(" ")).toContain(key);
    expect(a.ranking?.chart?.at(-1)?.label).toContain(key);
  },
);
it.each([true, false])(
  "explains the qualifying period for full game stats while distinguishing first from the requested list (half %s)",
  (halves) => {
    const r = periods(halves),
      q = r.request.stages[0];
    if (q.kind !== "games" || !q.rank) throw Error();
    q.measures = ["avg_game_pts"];
    q.rank.column = "avg_game_pts";
    r.columns.avg_game_pts = {
      label: "Internal value",
      unit: "PTS/G",
      dimension: "PTS/G",
      precision: 2,
      denominator: "games",
    };
    delete r.columns.avg_pts;
    for (const row of r.rows) {
      row.values.avg_game_pts = row.values.avg_pts;
      delete row.values.avg_pts;
    }
    r.notes = ["Unfamiliar activity message."];
    r.note_info = [{ code: "period_activity" }];
    const a = answerFor(r);
    expect(a.ranking && "actor" in a.ranking && a.ranking.actor?.name).toBe(
      "Pat Moss",
    );
    for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
      const el = copyCard(
        render(<StudyHeadline result={r} wording="" style={style} />).container,
      );
      expect(el).toHaveTextContent(/full-game PPG/i);
      expect(el).toHaveTextContent(
        halves ? /H1.*#1.*H2.*#1/ : /Q1.*#1.*Q4.*#1/,
      );
      expect(el).toHaveTextContent(
        halves
          ? /playing time or a credited play in that half/i
          : /playing time or a credited play in that quarter/i,
      );
      expect(el).not.toHaveTextContent(/unfamiliar activity/i);
    }
  },
);

it("uses period keys and placements even when period labels are translated", () => {
  const r = periods();
  for (const x of r.rows)
    x.labels.period = "Quarter " + String(x.keys.period).slice(1);
  const a = answerFor(r);
  expect(a.ranking?.entries).toHaveLength(4);
  expect(a.ranking?.chart?.at(-1)?.label).toContain("Q4");
});
it("cannot confirm peer leaders without their row proof or in a contradictory sort", () => {
  for (const bad of ["direction", "rank", "tie", "category"]) {
    const r = periods();
    if (bad === "direction") r.request.stages[0].rank!.order = "asc";
    if (bad === "rank") r.rows[0].evidence.verified_rank = null;
    if (bad === "tie") r.rows[1].evidence.verified_tied = 3;
    if (bad === "category") r.rows[1].keys.period = "OT";
    expect(answerFor(r).ranking, bad).toBeUndefined();
    const root = render(<StudyHeadline result={r} wording="" />).container;
    expect(root, bad).not.toHaveTextContent(/Pat Moss.*7\.0/);
  }
});
it("uses per-club qualifications with the same verified positions on both contracts", () => {
  const [g, s] = ranking("total");
  const q = s.request.stages[0];
  if (q.kind !== "games" || !q.rank) throw Error();
  g.request.group_by = q.by = ["player", "team"];
  g.request.analysis!.within = ["team"];
  q.rank.within = ["team"];
  g.request.analysis!.top = q.rank.top = 2;
  q.minimums![0].by = g.request.analysis!.minimums[0].by = ["player", "team"];
  for (const x of s.rows) {
    x.keys.team = 1610612748;
    x.labels.team = "MIA";
  }
  for (const x of g.rows) {
    x.group!.team = x.team_id = 1610612748;
    x.game_ids = Array.from({ length: x.sample.games! }, (_, i) => String(i));
  }
  for (const r of [g, s]) {
    const a = answerFor(r);
    expect(a.ranking?.entries[0].x.name).toBe("Pat Moss");
    const el = render(
      "view" in r ? (
        <StudyHeadline result={r} wording="" />
      ) : (
        <GameHeadline result={r} />
      ),
    ).container;
    expect(el).toHaveTextContent(/MIA/);
    expect(el).toHaveTextContent(/15/);
    expect(el).toHaveTextContent(/15 games per player on that team/i);
  }
  g.request.rank = "asc";
  expect(answerFor(g).ranking).toBeUndefined();
  expect(render(<GameHeadline result={g} />).container).not.toHaveTextContent(
    /Pat Moss.*40/,
  );
});

function quarterPage(offset: number, sorted = false) {
  const r = periods();
  r.rows[2].tied = r.rows[3].tied = 2;
  for (const i of [2, 3]) {
    const x = r.rows[i];
    x.rank = x.evidence.verified_rank = 1;
    x.evidence.verified_tied = 2;
    x.values.avg_pts = r.rows[2].values.avg_pts;
  }
  r.leaders = structuredClone(r.rows.filter((x) => x.rank === 1));
  if (sorted) {
    r.order_by = "avg_pts";
    r.rows = r.rows
      .map((x, drill_index) => ({ ...x, drill_index }))
      .sort((a, b) => Number(a.values.avg_pts) - Number(b.values.avg_pts));
  }
  r.offset = offset;
  r.page_size = 3;
  r.rows = r.rows.slice(offset, offset + r.page_size);
  r.has_more = offset + r.page_size < r.group_count;
  return r;
}
it.each([0, 3, 6])(
  "carries every supplied period leader across page %i without adding rows or drills",
  (offset) => {
    for (const sorted of [false, true]) {
      const result = quarterPage(offset, sorted);
      const a = answerFor(result);
      const card = render(
        <StudyHeadline result={result} wording="" />,
      ).container;
      for (const surface of [card, copyCard(card)]) {
        for (const i of [1, 2, 3, 4])
          expect(surface).toHaveTextContent("Q" + i);
        expect(surface).toHaveTextContent(/Q2.*2 tied.*Pat Moss.*Bonnie Foil/);
      }
      expect(a.ranking?.entries).toHaveLength(4);
      expect(a.rows).toHaveLength(result.rows.length);
      expect(a.ranking?.chart).toBeUndefined();
      for (const row of result.leaders!) expect(a.locate(row)).toBeUndefined();
      for (const [i, row] of result.rows.entries())
        expect(a.locate(row)?.drill).toBe(row.drill_index ?? offset + i);
    }
  },
);
it("checks off-page leaders against their own places, tie membership, labels and visible scores", () => {
  for (const issue of [
    "rank",
    "tie",
    "partial",
    "duplicate",
    "score",
    "visible",
    "label",
  ]) {
    const r = quarterPage(0);
    const leader = r.leaders![0];
    if (issue === "rank") leader.evidence.verified_rank = 2;
    if (issue === "tie") r.leaders!.at(-1)!.evidence.verified_tied = 2;
    if (issue === "partial") leader.evidence.uncertain_measures = ["avg_pts"];
    if (issue === "duplicate") r.leaders!.push(structuredClone(leader));
    if (issue === "score") leader.values.avg_pts = 0;
    if (issue === "visible") r.rows[0].labels.player = "Other person";
    if (issue === "label") r.leaders!.at(-1)!.labels.player = " ";
    expect(answerFor(r).ranking, issue).toBeUndefined();
    expect(
      render(<StudyHeadline result={r} wording="" />).container,
      issue,
    ).toHaveTextContent(/cannot verify/i);
  }
});

it.each(["round", "series"] as const)(
  "ranks independently in each playoff %s and restores basketball order",
  (key) => {
    const [r] = ranking("total");
    r.request.analysis!.minimums = [];
    r.request.season_type = "Playoffs";
    r.request.group_by = ["player", key];
    r.request.analysis!.within = [key];
    r.request.analysis!.top = 2;
    r.rows = [
      "Finals",
      "First Round",
      "Conference Finals",
      "Second Round",
    ].flatMap((round, i) =>
      r.rows.map((y) => {
        const x = structuredClone(y);
        x.group![key] =
          key === "round" ? round : "2025-26 · " + round + " · MIA vs OKC";
        x.sample.performances = x.sample.games = 4;
        x.sample.start_date = "2026-05-02";
        x.sample.end_date = "2026-05-11";
        x.sample.average = x.sample.total! / 4;
        x.game_ids = Array.from(
          { length: x.sample.games! },
          (_, j) => i + "-" + j,
        );
        return x;
      }),
    );
    r.has_more = false;
    r.page_size = r.group_count = r.rows.length;
    const a = answerFor(r);
    expect(a.ranking?.entries).toHaveLength(4);
    const node = render(<GameHeadline result={r} />).container;
    expect(node).toHaveTextContent(
      /First Round.*Second Round.*Conference Finals.*Finals/,
    );
    expect(node).not.toHaveTextContent(/2025-26|4 groups/);
    expect(a.ranking?.chart?.[0].label).toContain("First Round");
    r.rows[0].rank = 2;
    expect(answerFor(r).ranking).toBeUndefined();
  },
);

function peers(personal = false) {
  const [g, s] = ranking("total");
  const stage = s.request.stages[0];
  if (stage.kind !== "games" || !stage.rank) throw Error();
  const by: import("../../api/search").Dimension[] = personal
    ? ["player", "venue"]
    : ["player", "season", "venue"];
  const within: import("../../api/search").Dimension[] = personal
    ? ["player"]
    : ["season", "venue"];
  const line = g.request.analysis!;
  g.request.steps = stage.steps = [];
  g.request.group_by = stage.by = s.stages[0].keys = by;
  line.within = stage.rank.within = within;
  line.top = stage.rank.top = 2;
  line.minimums[0].by = stage.minimums![0].by = by;
  g.has_more = s.has_more = false;
  g.matched.performances = 33210;
  g.qualified.performances = 22140;
  const sides = ["away", "home"] as const;
  g.rows = sides.flatMap((venue, i) =>
    g.rows.map((y) => {
      const x = structuredClone(y);
      if (personal) {
        x.rank = x.evidence!.verified_rank = i + 1;
        x.values!.total_blk =
          x.value =
          x.answer_value =
          x.sample.total =
            x.sample.total! - i;
        x.sample.average = x.sample.total / x.sample.games!;
      } else x.group!.season = "2025-26";
      x.group!.venue = venue;
      x.game_ids = Array.from(
        { length: x.sample.games! },
        (_, j) => i + "-" + j,
      );
      return x;
    }),
  );
  s.rows = sides.flatMap((venue, i) =>
    s.rows.map((y) => {
      const x = structuredClone(y);
      if (personal) {
        x.rank = x.evidence.verified_rank = i + 1;
        x.values.total_blk = Number(x.values.total_blk) - i;
      } else x.keys.season = x.labels.season = "2025-26";
      x.keys.venue = x.labels.venue = venue;
      return x;
    }),
  );
  s.page_size =
    s.group_count =
    s.stages[0].groups =
    g.group_count =
    g.page_size =
      4;
  return [g, s] as const;
}
it.each([false, true])(
  "keeps source places and labels each ranked pool without reducing it to its first key (personal %s)",
  (personal) => {
    for (const r of peers(personal)) {
      const a = answerFor(r),
        p = a.ranking;
      expect(p?.entries).toHaveLength(2);
      expect(p?.chart).toHaveLength(4);
      expect(p?.chart?.map((x) => x.x.drill)).toEqual(
        personal ? [0, 2, 1, 3] : [2, 3, 0, 1],
      );
      for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
        const card = render(
          "view" in r ? (
            <StudyHeadline result={r} wording="Sample" style={style} />
          ) : (
            <GameHeadline result={r} style={style} />
          ),
        ).container;
        for (const v of [card, copyCard(card)]) {
          expect(v).toHaveTextContent(
            personal
              ? /Pat Moss.*Road.*40.*Bonnie Foil.*Road.*39/
              : /Home.*40.*Road.*40/,
          );
          expect(v).toHaveTextContent(
            personal ? /per player/i : /season and venue/i,
          );
          expect(v).toHaveTextContent(/15 games/);
          if (style === "Context" && !("view" in r))
            expect(v).toHaveTextContent(/22,140 of 33,210 player appearances/);
          expect(v).not.toHaveTextContent(
            /\baway\b|2025-26|separate rankings|#1 overall/i,
          );
        }
      }
      const rows = evidence(r, undefined, undefined, undefined, a)
        .grid.rows.flat()
        .join(" ");
      expect(rows).toMatch(/Road/);
      expect(rows).toMatch(/Home/);
      r.rows[1].rank = r.rows[1].evidence!.verified_rank = personal ? 2 : 1;
      expect(answerFor(r).ranking).toBeUndefined();
    }
  },
);
it("keeps one label and sample per opponent tied within a player", () => {
  const [g] = peers(true);
  g.request.group_by = ["player", "opponent"];
  const t = g.request.analysis!;
  t.minimums[0].by = g.request.group_by;
  t.top = 1;
  g.rows = g.rows.slice(0, 2);
  g.rows.forEach((x, i) => {
    x.group = { player: i ? 204 : 203, opponent: i ? 1610612744 : 1610612745 };
  });
  const other = structuredClone(g.rows[0]);
  other.group!.opponent = 1610612748;
  other.sample.games = other.sample.performances = 18;
  other.sample.average = other.sample.total! / 18;
  other.game_ids = Array.from({ length: 18 }, (_, i) => String(i));
  for (const x of [g.rows[0], other]) x.tied = x.evidence!.verified_tied = 2;
  g.rows.splice(1, 0, other);
  g.group_count = g.page_size = 3;
  const a = answerFor(g);
  expect(a.ranking?.entries[0].basis).toMatch(
    /HOU.*22 games.*MIA.*18 games.*tied/i,
  );
  expect(a.ranking?.entries[1].basis).toContain("GSW");
  expect(a.ranking?.heading).toMatch(/opponent.*player/i);
});
