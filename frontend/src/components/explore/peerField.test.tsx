import { it, expect } from "vitest";
import { render } from "@testing-library/react";
import { ranking } from "../../test/rankSamples";
import { describeStage } from "../../lib/studies";
import { planStudy } from "./presentation";
import { copyCard } from "./snapshot";
import StudyHeadline from "./StudyHeadline";
import { evidence } from "./evidence";
import AnswerChart from "./AnswerChart";

function peers(focus = false, weighted = true) {
  const [, r] = ranking("team"),
    s = r.request.stages[0],
    t = r.stages[0];
  if (s.kind !== "games") throw Error();
  s.steps = [];
  s.by = ["team", "outcome"];
  t.keys = [...s.by];
  s.rank = {
    column: "fg3_pct",
    order: "desc",
    within: ["outcome"],
    percentile: true,
    ...(weighted ? { weight: "total_fg3a" } : {}),
    ...(focus ? { focus_id: 1610612748 } : { top: 1 }),
  };
  s.minimums = [{ stat: "fg3a", by: s.by, minimum: 200 }];
  s.measures.push("total_fg3a");
  const key = weighted ? "total_fg3a" : "equal";
  r.columns.total_fg3a = {
    unit: "3PA",
    label: "Attempts",
    dimension: "3PA",
    precision: 1,
  };
  r.columns.percentile = {
    unit: "fraction",
    label: "Place",
    dimension: "percentile:fg3_pct",
    precision: 2,
    denominator: key,
  };
  r.notes = ["Different spelling of a method."];
  r.note_info = [{ code: "percentile", key }];
  t.inputs = 60;
  t.excluded = { below_cutoff: focus ? 0 : 58 };
  if (focus) {
    r.notes.push("Other values can change.", "Omitted an appearance.");
    r.note_info.push(
      { code: "marked_values" },
      { code: "excluded_support", count: 1 },
    );
    t.excluded.unresolved = 1;
    r.complete = t.complete = false;
  }
  r.has_more = false;
  r.group_count = t.groups = 2;
  for (const [i, x] of r.rows.entries()) {
    if (focus) {
      x.keys.team = 1610612748;
      x.labels.team = "MIA";
    }
    x.keys.outcome = x.labels.outcome = i ? "W" : "L";
    x.values.total_fg3a = 240;
    x.rank = x.evidence.verified_rank = focus ? i + 3 : 1;
    x.evidence.peer_count = 30;
    x.values.percentile = weighted
      ? focus
        ? 0.92 - i * 0.04
        : 0.985
      : 1 - (x.rank - 0.5) / 30;
  }
  return { r, s };
}
it.each([false, true])(
  "distinguishes a percentile's weighting from the ranking, volumes and field in every surface (focus %s)",
  (focus) => {
    const { r, s } = peers(focus);
    const plan = planStudy(r);
    expect(plan.answer.ranking).toBeTruthy();
    for (const style of ["Classic", "Minimal", "Comparison", "Context"]) {
      const node = render(
        <StudyHeadline result={r} plan={plan} style={style} wording="" />,
      ).container;
      for (const card of [node, copyCard(node)]) {
        expect(card).toHaveTextContent(/Wins/i);
        expect(card).toHaveTextContent(/Losses/i);
        expect(card).toHaveTextContent(/103 3PM \/ 240 3PA/);
        expect(card).toHaveTextContent(/102 3PM \/ 240 3PA/);
        expect(card).toHaveTextContent(/42\.9%/);
        expect(card).toHaveTextContent(/42\.5%/);
        expect(card).toHaveTextContent(/Minimum 200/);
        expect(card).toHaveTextContent(
          /percentiles? weighted by (total )?(three.point attempts|3PA)/i,
        );
        expect(card).not.toHaveTextContent(
          /3P% weighted|total_fg3a|marked values|Other values can change|different spelling/i,
        );
        if (focus) {
          expect(card).toHaveTextContent(/#3.*30/);
          expect(card).toHaveTextContent(/#4.*30/);
          expect(card).toHaveTextContent(/92\.0%/);
          expect(card).toHaveTextContent(/88\.0%/);
          expect(card).toHaveTextContent(
            /ranks confirmed|positions confirmed/i,
          );
          expect(card).toHaveTextContent(/Omitted an appearance/);
        } else expect(card).toHaveTextContent(/98\.5%/);
      }
    }
    expect(describeStage(s)).toMatch(/percentiles? weighted/i);
    const proof = evidence(r, undefined, plan);
    expect(proof.wording).toMatch(/percentiles? weighted/i);
    expect(proof.grid.rows[0].join(" ")).toContain(focus ? "92.0%" : "98.5%");
    expect(
      render(<AnswerChart answer={plan.answer} />).container,
    ).toHaveTextContent(/Wins/);
  },
);
it("validates equal peer midranks, impossible positions, missing weights and uncertain peer readings", () => {
  const { r } = peers(true, false);
  expect(planStudy(r).answer.ranking?.entries).toHaveLength(2);
  for (const fault of [
    "percentile",
    "underflow",
    "position",
    "weight",
    "tie",
    "uncertain",
    "denom",
    "absence",
  ]) {
    const { r, s } = peers(true, fault === "weight");
    const x = r.rows[0];
    if (fault === "percentile") x.values.percentile = 0.32;
    if (fault === "underflow") x.evidence.peer_count = 2;
    if (fault === "position") x.evidence.position_complete = false;
    if (fault === "weight") x.values.total_fg3a = null;
    if (fault === "tie") x.tied = 2;
    if (fault === "uncertain") x.evidence.uncertain_measures.push("percentile");
    if (fault === "denom") r.columns.percentile.denominator = "total_pts";
    if (fault === "absence") s.rank!.focus_id = 1610612749;
    expect(planStudy(r).answer.ranking, fault).toBeUndefined();
  }
});

it.each([false, true])(
  "retains weighted percentile and shooting volume on one field too (focus %s)",
  (focus) => {
    const { r, s } = peers(focus);
    const rank = s.rank!,
      t = r.stages[0];
    s.by = ["team"];
    t.keys = ["team"];
    delete rank.within;
    s.minimums![0].by = ["team"];
    for (const x of r.rows) {
      delete x.labels.outcome;
      delete x.keys.outcome;
    }
    r.rows.splice(1);
    t.groups = r.group_count = 1;
    r.complete = t.complete = true;
    t.inputs = 30;
    t.excluded = { below_cutoff: focus ? 0 : 29 };
    r.notes.splice(1);
    r.note_info!.splice(1);
    if (focus) {
      t.notes = ["Result count."];
      t.note_info = [{ code: "individual_rank", count: 30 }];
    }
    const plan = planStudy(r);
    expect(focus ? plan.answer.focus : plan.answer.ranking).toBeTruthy();
    for (const style of ["Classic", "Minimal", "Comparison", "Context"]) {
      const node = render(
        <StudyHeadline result={r} plan={plan} style={style} wording="" />,
      ).container;
      for (const card of [node, copyCard(node)]) {
        expect(card).toHaveTextContent(
          /percentile[s]? weighted by total three.point attempts/i,
        );
        expect(card).toHaveTextContent(focus ? "92.0%" : "98.5%");
        expect(card).toHaveTextContent(/103.*240/);
        expect(card).toHaveTextContent(/30 teams/);
      }
    }
  },
);
it("uses a known final W–L for a period-result partition and never substitutes the quarter record", () => {
  const { r, s } = peers();
  s.period = r.stages[0].period = "Q3";
  s.by = ["team", "period_result"];
  r.stages[0].keys = s.by;
  s.rank = {
    column: "win_pct",
    order: "desc",
    within: ["period_result"],
    top: 1,
  };
  r.notes = [];
  r.note_info = [];
  s.minimums = [{ stat: "games", by: s.by, minimum: 10 }];
  s.measures = ["wins", "losses", "win_pct"];
  r.columns = {
    games: r.columns.games,
    win_pct: { ...r.columns.fg3_pct, denominator: "games" },
    wins: { unit: "games", label: "Won", dimension: "games", precision: 0 },
    losses: { unit: "games", label: "Lost", dimension: "games", precision: 0 },
  };
  r.rows.forEach((x, i) => {
    delete x.labels.outcome;
    delete x.keys.outcome;
    x.keys.period_result = x.labels.period_result = i ? "W" : "L";
    x.values = {
      games: 24,
      wins: 18 - i,
      losses: 6 + i,
      win_pct: (18 - i) / 24,
      first_date: "2025-10-28",
      last_date: "2026-03-11",
    };
    x.rate_inputs = { win_pct: [18 - i, 24] };
  });
  const node = render(<StudyHeadline result={r} wording="" />).container;
  expect(node).toHaveTextContent(/Q3 lost.*18–6/);
  expect(node).toHaveTextContent(/Q3 won.*17–7/);
  expect(node).not.toHaveTextContent("period_result");
});

it("keeps a focused figure with its own place and explains exclusions across the field in every style", () => {
  const { r } = peers(true, false),
    s = r.stages[0];
  r.rank_complete = s.rank_complete = true;
  r.membership_complete = s.membership_complete = true;
  s.notes = ["Different words for the same field-wide omission."];
  s.note_info = [{ code: "excluded_support", count: 1 }];
  const plan = planStudy(r);
  for (const style of ["Classic", "Context", "Comparison", "Minimal"]) {
    const body = render(
      <StudyHeadline result={r} plan={plan} style={style} wording="" />,
    ).container;
    for (const reading of [body, copyCard(body)]) {
      expect(reading).toHaveTextContent(
        /Wins.*42\.5%.*#4.*Losses.*42\.9%.*#3/i,
      );
      expect(reading).toHaveTextContent(
        /1 unresolved team.game.*cannot change.*(ranks|positions).*figures/i,
      );
      expect(reading).not.toHaveTextContent(
        /Omitted an appearance|wider field|marked values/i,
      );
    }
  }
  const proof = evidence(r, undefined, plan);
  expect(proof.wording).toMatch(/1 unresolved team.game/i);
  expect(proof.grid.rows[0].join(" ")).toMatch(/Losses.*42\.9%/i);
  s.note_info[0] = { code: "excluded_support", count: 3 };
  expect(planStudy(r).answer.ranking?.notices).toContain(
    "Omitted an appearance.",
  );
});
