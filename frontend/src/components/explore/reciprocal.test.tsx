import { studyTarget } from "./studyGames";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Step, Presence } from "../../api/search";
import { pair } from "../../test/answerSamples";
import { answerFor } from "./answer";
import { scopeParts } from "./answerScope";
import AnswerChart from "./AnswerChart";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
import { planStudy } from "./presentation";

const appearances: Presence[] = [9, 2].map((player_id) => ({
  player_id,
  side: "opponent",
}));
const versus = { op: "or" as const, conditions: appearances };

function example(steps: Step[] = [versus]) {
  const { game, study } = pair();
  const s = study.request.stages[0];
  if (s.kind !== "games") throw Error();
  s.steps = game.request.steps = steps;
  delete s.period;
  delete game.request.period;
  study.columns.avg_pts.unit = "PTS/G";
  game.unit = "PPG";
  study.rows[0].values.games = 8;
  game.rows[1].sample.performances = game.rows[1].sample.games = 8;
  game.rows[1].game_ids = game.rows[0].game_ids.slice().reverse();
  return { game, study };
}
it.each(["Classic", "Comparison", "Context", "Minimal"])(
  "identifies actual opponents on a cold %s study without inventing a shared count",
  (style) => {
    const { game, study } = example();
    const plan = planStudy(study);
    const answer = plan.answer;
    // Study rows are reversed. The trend and box caption must start with the selected player.
    expect(answer.meetings?.labels?.get(0)).toBe("East Lake vs North Park");
    expect(answer.meetings?.labels?.get(1)).toBe("North Park vs East Lake");
    const { container } = render(
      <StudyHeadline
        result={study}
        plan={plan}
        wording="unused"
        style={style}
      />,
    );
    const copy = copyCard(container);
    const chart = render(<AnswerChart answer={answer} />).container;
    const file = evidence(study, undefined, plan);
    for (const text of [
      container.textContent,
      copy.textContent,
      chart.textContent,
      file.wording,
    ]) {
      expect(text).toContain("North Park");
      expect(text).toContain("East Lake");
      expect(text).toMatch(/Both appeared on opposing teams/i);
      expect(text).not.toMatch(
        /selected opponent|name unavailable|player 9| OR |8 head-to-head/i,
      );
    }
    expect(scopeParts(answerFor(game)).join(" ")).toContain(
      "8 head-to-head games",
    );
    game.rows[1].game_ids[0] = "other";
    expect(scopeParts(answerFor(game)).join(" ")).not.toContain(
      "8 head-to-head games",
    );
  },
);
it("retains per-player restrictions in selection order without equating matching GP", () => {
  for (const steps of [
    [versus, { last: 3 }],
    [{ last: 3 }, versus],
    [versus, { venue: "away" as const }],
  ]) {
    const { game, study } = example(steps);
    game.rows[1].game_ids[0] = "other";
    const [a, b] = [game, study].map((r) =>
      scopeParts(answerFor(r)).join(" · "),
    );
    expect(a).toEqual(b);
    expect(a).toMatch(/Both appeared on opposing teams/);
    if ("last" in steps[1]) expect(a).toMatch(/Both appeared.*Last 3/);
    else if ("last" in steps[0]) expect(a).toMatch(/Last 3.*Both appeared/);
    else expect(a).toContain("Road");
    expect(a).not.toContain("head-to-head games");
  }
});
it("keeps nonreciprocal presence tests distinct and resolves only verified keyed identities", () => {
  const { study } = example([
    {
      op: "or",
      conditions: [appearances[0], { ...appearances[1], state: "without" }],
    },
  ]);
  const description = () => scopeParts(answerFor(study)).join(" ");
  expect(description()).toMatch(/North Park.*OR.*without East Lake/i);
  expect(description()).not.toMatch(/Both appeared/);
  study.rows[0].keys.player = 77;
  expect(description()).toMatch(/name unavailable/);
});

function directMeetings(steps: Step[] = []) {
  const { study } = example(steps);
  const stage = study.request.stages[0];
  if (stage.kind !== "games") throw Error();
  stage.opposed = true;
  stage.measures.push("avg_ast");
  study.columns.avg_ast = {
    ...study.columns.avg_pts,
    label: "Assists",
    unit: "AST/G",
  };
  study.rows.forEach((x, i) => {
    x.values.avg_ast = i ? 4.5 : 3.5;
  });
  study.note_info = [{ code: "opposed" }];
  study.notes = [
    "Head-to-head counts only opposing appearances in the same game. Filters apply to each subject separately. This does not establish shared minutes.",
  ];
  return { study, stage };
}
it.each(["Classic", "Comparison", "Context", "Minimal"])(
  "uses the same comparison for opposed and reciprocal appearance selections in %s",
  (style) => {
    const { study, stage } = directMeetings([{ venue: "home" }]);
    stage.team_ids = [1610612743, 1610612760];
    // The same GP does not prove exactly the same meetings.
    study.rows[0].values.last_date = "2026-01-17";
    const plan = planStudy(study),
      a = plan.answer;
    expect(a.layout).toBe("subjects");
    expect(a.meetings?.shared).toBeUndefined();
    expect(a.ordered.map((x) => x.drill)).toEqual([1, 0]);
    expect(a.gaps.get("avg_ast")?.delta).toBe(1);
    const first = a.ordered[0];
    expect(studyTarget(a, first, first.name)).toMatchObject({
      id: 9,
      drill: 1,
      total: 8,
    });
    const h = render(
      <StudyHeadline
        result={study}
        plan={plan}
        wording="unused"
        style={style}
      />,
    ).container;
    const trend = render(<AnswerChart answer={a} />).container;
    const file = evidence(study, undefined, plan);
    for (const text of [
      h.textContent,
      copyCard(h).textContent,
      trend.textContent,
      file.wording,
    ]) {
      expect(text).toMatch(/North Park.*East Lake/);
      expect(text).toMatch(
        /DEN, OKC.*[Hh]ome.*Both appeared on opposing teams/,
      );
      expect(text).toMatch(/separately/);
      expect(text).not.toMatch(
        /8 head-to-head|shared minutes|all qualifying games|opposing appearances only/i,
      );
    }
    expect(file.grid.rows.flat()).toContain("4.5");
  },
);
it("compresses an exact reciprocal team restriction only when both sets match", () => {
  const { game, study } = example();
  const stage = study.request.stages[0];
  if (stage.kind !== "games") throw Error();
  for (const q of [game.request, stage]) {
    q.team_ids = [1610612743, 1610612760];
    q.opponent_ids = [1610612760, 1610612743];
  }
  for (const r of [game, study]) {
    const context = scopeParts(answerFor(r)).join(" ");
    expect(context).toMatch(/DEN vs OKC.*Both appeared/);
    expect(context).not.toMatch(/For .*Against/);
  }
  stage.opponent_ids = [1610612760];
  expect(scopeParts(answerFor(study)).join(" ")).toMatch(
    /For DEN, OKC.*Against OKC/,
  );
});
it("never promotes one absent player, forged names or unrelated study support to head-to-head games", () => {
  for (const edit of [
    "single",
    "duplicate",
    "keys",
    "name",
    "missing",
    "drill",
    "extra",
  ]) {
    const { study: r, stage } = directMeetings();
    if (edit === "single") {
      r.rows.pop();
      r.group_count = 1;
    }
    if (edit === "duplicate") stage.player_ids = [9, 9];
    if (edit === "keys") r.rows[0].keys.player = 7;
    if (edit === "name") delete r.rows[0].labels.player;
    if (edit === "missing") r.rows[0].evidence.membership_complete = false;
    if (edit === "drill") r.drill = 0;
    if (edit === "extra") r.request.stages.push({ ...stage, name: "another" });
    const a = answerFor(r);
    expect(a.meetings?.labels, edit).toBeUndefined();
    expect(a.gaps.size, edit).toBe(0);
    expect(studyTarget(a, a.rows[0], "Player"), edit).toBeUndefined();
  }
});

it("attaches each bar to its own statistic when adjacent measures reverse the leader", () => {
  const { study } = directMeetings();
  const h = render(
    <StudyHeadline result={study} style="Comparison" wording="unused" />,
  ).container;
  const stats = h.querySelectorAll(".cardSubject .singleStats");
  expect(stats).toHaveLength(2);
  for (const line of stats) {
    const bar = line.querySelector(".barTrack");
    expect(bar?.previousElementSibling).toHaveTextContent("PPG");
    expect(bar?.nextElementSibling).toHaveTextContent("APG");
  }
});
