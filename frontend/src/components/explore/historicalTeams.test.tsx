import { expect, it } from "vitest";
import { render } from "@testing-library/react";
import type { GameResult } from "../../api/search";
import { answer } from "../../test/singleFixture";
import { GameHeadline } from "../results/patterns/GameAnswer";
import { answerFor } from "./answer";
import { evidence } from "./evidence";
import { copyCard } from "./snapshot";

const id = 1610612760;
const early = {
  team_id: id,
  team_abbr: "SEA",
  first_season: "2007-08",
  last_season: "2007-08",
};
const later = {
  team_id: id,
  team_abbr: "OKC",
  first_season: "2008-09",
  last_season: "2008-09",
};
function spanning() {
  const r = answer("average");
  Object.assign(r.request, {
    season: "2007-08",
    end_season: "2008-09",
    steps: [],
  });
  Object.assign(r, {
    sample_clubs: [early, later],
    cutoff: "2009-04-15",
    notes: [],
    note_info: [],
    identities: {
      teams: [{ id, name: "Oklahoma City Thunder", abbr: "OKC" }],
      players: [{ id: 42, name: "Sam Wing" }],
    },
  });
  Object.assign(r.rows[0].sample, {
    start_date: "2008-01-03",
    end_date: "2009-02-02",
  });
  return r;
}
it.each(["opponent_ids", "team_ids"] as const)(
  "uses the selected seasons for %s, independent of the last directory entry",
  (side) => {
    const r = spanning();
    r.request[side] = [id];
    const a = answerFor(r);
    expect(a.single?.end).toMatch(/(against|for) SEA\/OKC/);
    Object.assign(r, { sample_clubs: [early] });
    r.rows[0].sample.end_date = "2008-02-03";
    expect(answerFor(r).single?.end).toMatch(/(against|for) SEA\b/);
    Object.assign(r, { sample_clubs: [{ ...early, team_abbr: "OKC" }] });
    expect(answerFor(r).single?.end).toContain("SEA/OKC");
  },
);
function low(): GameResult {
  const r = spanning();
  Object.assign(r.request, {
    subject: "team",
    team_ids: [id],
    player_ids: null,
    group_by: "team",
    calculation: "low",
  });
  r.unit = "PTS";
  const game_id = "0020700001";
  const row = r.rows[0];
  Object.assign(row, {
    player_id: null,
    player_name: null,
    group: { team: id },
    team_abbrs: ["OKC", "SEA"],
    team_name: "Oklahoma City Thunder",
    team_id: id,
    label: "OKC",
    value: 82,
    answer_value: 82,
    performance: {
      ...early,
      season: "2007-08",
      game_id,
      game_date: "2008-01-03",
      opponent_team_id: 1610612742,
      opponent_team_abbr: "DAL",
      wl: "L",
      index: 0,
      matches: 1,
      calculation: "low",
      metric: "pts",
      value: 82,
    },
  });
  row.game_ids = [game_id, ...row.game_ids.slice(1)];
  Object.assign(row.sample, { teams: 1, players: 0, average: 101, total: 606 });
  return r;
}
it("attributes a unique game to the dated team and keeps tied or invalid examples neutral", () => {
  const r = low();
  const a = answerFor(r);
  expect(a.focus?.standalone).toMatch(/^SEA · Single-game low/);
  for (const style of ["Classic", "Minimal", "Context", "Comparison"]) {
    const c = render(<GameHeadline result={r} style={style} />).container;
    for (const card of [c, copyCard(c)]) {
      expect(card).toHaveTextContent("SEA");
      expect(card).not.toHaveTextContent(/Oklahoma/);
      expect(card).toHaveTextContent(/6 games · SEA\/OKC/);
    }
  }
  const file = evidence(r, undefined, undefined, undefined, a);
  expect(file.wording).toContain("SEA");
  expect(file.grid.rows[0][0]).toContain("SEA");
  r.rows[0].performance!.matches = 2;
  expect(answerFor(r).focus?.standalone).toContain("SEA/OKC");
  r.rows[0].performance!.matches = 1;
  r.rows[0].performance!.team_abbr = "OKC";
  expect(answerFor(r).focus?.standalone).toContain("SEA/OKC");
});
