import { render } from "@testing-library/react";
import { it, expect } from "vitest";
import { solo } from "../../test/answerSamples";
import { validCreditScope } from "../../api/searchEvidence";
import StudyHeadline from "./StudyHeadline";
import { GameHeadline } from "../results/patterns/GameAnswer";
import { answerFor } from "./answer";
import { copyCard } from "./snapshot";
import { evidence } from "./evidence";
import { validRequest } from "../../lib/answerLink";

function selected(period = false, n = 1) {
  const { game, study, s } = solo(period, false);
  const x = game.rows[0],
    y = study.rows[0];
  const ids = Array.from(
    { length: n },
    (_, i) => "002250" + String(i + 1).padStart(4, "0"),
  );
  game.request.game_ids = s.game_ids = ids;
  x.game_ids = ids.slice(0, x.sample.games!);
  if (n === 1) {
    const date = "2025-12-08";
    Object.assign(x.sample, {
      games: 1,
      performances: 1,
      wins: 1,
      losses: 0,
      total: 21,
      average: 21,
      start_date: date,
      end_date: date,
    });
    x.value = x.answer_value = 21;
    Object.assign(y.values, {
      games: 1,
      first_date: date,
      last_date: date,
      avg_pts: 21,
    });
    x.performance = y.performance = {
      game_id: ids[0],
      game_date: date,
      team_id: 1610612748,
      team_abbr: "MIA",
      opponent_team_id: 1610612753,
      opponent_team_abbr: "ORL",
      wl: "W",
      season: "2025-26",
    };
  }
  return { game, study };
}
it.each([false, true])(
  "uses the verified matchup without adding a grouping operation, period=%s",
  (period) => {
    const { game, study } = selected(period);
    for (const r of [game, study]) {
      const a = answerFor(r);
      expect(a.layout).toBe("single");
      expect(a.rows[0].performance?.opponent_team_abbr).toBe("ORL");
      const card = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" />
        ) : (
          <GameHeadline result={r} />
        ),
      ).container;
      for (const el of [card, copyCard(card)]) {
        expect(el).toHaveTextContent(/Dec 8, 2025/);
        expect(el).toHaveTextContent(
          period ? /Full-game win vs ORL/i : /Win vs ORL/i,
        );
        expect(el).not.toHaveTextContent(/002250/);
      }
      const other = structuredClone(r);
      other.rows[0].performance!.game_id = "0022500012";
      expect(validCreditScope(other)).toBe(false);
      expect(answerFor(other).rows[0].performance).toBeUndefined();
    }
  },
);
it.each([false, true])(
  "applies the same selection without exposing game identifiers to the answer · period=%s",
  (period) => {
    const { game, study } = selected(period, 11);
    for (const r of [game, study]) {
      expect(validRequest(r.request)).toBe(true);
      expect(validCreditScope(r)).toBe(true);
      expect(answerFor(r).layout).toBe("single");
      const card = render(
        "view" in r ? (
          <StudyHeadline result={r} wording="" />
        ) : (
          <GameHeadline result={r} />
        ),
      ).container;
      for (const el of [card, copyCard(card)]) {
        expect(el).toHaveTextContent(/11 selected games/);
        expect(el).not.toHaveTextContent(/002250/);
      }
    }
    game.rows[0].game_ids[0] = "0022500499";
    expect(validCreditScope(game)).toBe(false);
    study.rows[0].values.games = 12;
    expect(answerFor(study).single).toBeUndefined();
  },
);
it("keeps the date and both sides of the matchup for a full field", () => {
  const { study: r } = selected();
  const s = r.request.stages[0];
  if (s.kind !== "games") throw Error();
  delete s.player_ids;
  r.group_count = r.stages[0].groups = 2;
  r.page_size = 25;
  r.stages[0].excluded = {};
  const y = structuredClone(r.rows[0]);
  y.keys.player = 8;
  y.labels.player = "Other Player";
  Object.assign(y.performance!, {
    team_id: 1610612753,
    team_abbr: "ORL",
    opponent_team_id: 1610612748,
    opponent_team_abbr: "MIA",
    wl: "L",
  });
  r.rows.push(y);
  const a = answerFor(r);
  expect(a.observed?.dated).toBe(true);
  expect(a.observed?.tag).toBe("MIA vs ORL · Dec 8, 2025");
  const card = render(<StudyHeadline result={r} wording="" />).container;
  for (const t of [card, copyCard(card)]) {
    expect(t.textContent?.match(/Dec.8/g)).toHaveLength(1);
    expect(t).toHaveTextContent(/Other Player · ORL · L/);
  }
  const mismatch = structuredClone(r);
  mismatch.rows[1].performance!.wl = "W";
  expect(answerFor(mismatch).observed?.dated).toBeFalsy();
  const table = evidence(r, undefined, undefined, undefined, a).grid;
  expect(table.rows[1].join(" ")).toMatch(/Other Player.*Dec 8.*MIA/s);
  const bad = structuredClone(r);
  delete bad.rows[1].performance;
  expect(answerFor(bad).observed?.dated).toBeFalsy();
});
