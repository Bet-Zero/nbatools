import { expect, it } from "vitest";
import { render } from "@testing-library/react";
import { pair, solo } from "../../test/answerSamples";
import { ranking } from "../../test/rankSamples";
import { answerFor } from "./answer";
import { sampleParts, describeSample } from "./gameScope";
import { copyCard } from "./snapshot";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import type { Step } from "../../api/search";

it("describes what was counted in a margin, in either contract and in Share", () => {
  const { game, study } = pair(true);
  for (const body of [
    <GameHeadline result={game} />,
    <StudyHeadline result={study} wording="" />,
  ]) {
    const a = render(<article>{body}</article>).container.querySelector(
      "article",
    )!;
    for (const card of [a, copyCard(a)])
      expect(card).toHaveTextContent(
        /4 more games with at least 30 points than/i,
      );
  }
});
it("leaves the scoring proxy out of an assists-and-turnovers count", () => {
  const [r] = ranking();
  const q = r.request;
  delete q.analysis;
  q.calculation = "count";
  q.steps = [
    { stat: "ast", min_value: 10 },
    { stat: "tov", max_value: 0 },
  ];
  r.unit = "games";
  for (const [i, x] of r.rows.entries())
    x.answer_value = x.value = x.sample.performances = x.sample.games = 8 - i;
  expect(answerFor(r).ranking?.story).toMatch(
    /most games with at least 10 assists and no turnovers/i,
  );
});
it("can explain two ways to meet a threshold without turning or into and", () => {
  const { s, study } = solo(false, false);
  s.steps = [
    {
      op: "or",
      conditions: [
        { stat: "pts", min_value: 30 },
        { stat: "ast", min_value: 10 },
      ],
    },
  ];
  s.measures = ["games"];
  study.rows[0].values = {
    games: 8,
    first_date: "2025-12-04",
    last_date: "2026-01-19",
  };
  delete study.columns.avg_pts;
  const el = render(<StudyHeadline result={study} wording="" />).container;
  expect(el).toHaveTextContent(
    /8 games with at least 30 points or at least 10 assists/i,
  );
  expect(
    sampleParts(
      [{ op: "not", conditions: [{ stat: "reb", min_value: 8 }] }],
      {},
    )?.suffix,
  ).toMatch(/fewer than 8 rebounds/);
});
it("does not drop the opponent, second night or standings cutoff in the spoken scope", () => {
  const { game } = solo(false, false);
  const q = {
    ...game.request,
    opponent_ids: [2],
    subject: "team" as const,
    player_ids: [],
    team_ids: [3],
  };
  const scope = describeSample(q, "Bay City", 5, {
    notes: [],
    identities: {
      players: [],
      teams: [{ id: 2, name: "Port City", abbr: "PTC" }],
    },
  });
  expect(scope?.games).toContain("against the Port City");
  expect(sampleParts([{ stat: "rest", max_value: 0 }], {})?.tag).toContain(
    "2nd night",
  );
  const win: Step = {
    stat: "standing_pct",
    min_value: 0.5,
    owner: "opponent",
    strict_min: true,
  };
  expect(sampleParts([win], {})?.suffix).toContain("above .500");
  expect(sampleParts([{ ...win, strict_min: false }], {})?.suffix).toContain(
    "at or above .500",
  );
  expect(sampleParts([{ stat: "rest", max_value: 0 }], {})?.suffix).toContain(
    "back-to-back",
  );
});
