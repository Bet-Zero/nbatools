import { createRoot } from "react-dom/client";
import "../src/styles/global.css";
import "../src/components/explore/inline.css";
import Board from "../src/components/explore/Board";
import { Settings, usePreferences } from "../src/hooks/preferences";
import { newRequest } from "../src/lib/search";
import type { GameResult } from "../src/api/search";
const options = new URLSearchParams(location.search);
const teams = options.has("team");
const ranked = options.has("rank");
const franchises = [1610612738, 1610612743, 1610612741];
const rows = ["Kai Reed", "Drew West", "Max Green"]
  .slice(0, Number(options.get("n") || 1))
  .map((name, i) => ({
    ...(teams
      ? {
          team_id: franchises[i],
          team_name: ["Boston", "Denver", "Chicago"][i],
        }
      : { player_id: i + 1, player_name: name }),
    team_abbrs: [["BOS", "DEN", "CHI"][i]],
    value: 26.5 - 3 * i,
    line: { pts: 26.5 - 3 * i, ast: 8.2 - i, reb: 5 + i },
    answer_value: 26.5 - 3 * i,
    // The API always supplies the sample and its games with a row.
    sample: {
      performances: 24,
      games: 24,
      wins: 14,
      losses: 10,
      average: 26.5 - 3 * i,
      total: (26.5 - 3 * i) * 24,
      start_date: "2025-10-22",
      end_date: "2026-04-10",
    },
    game_ids: Array.from({ length: 24 }, (_, j) => `synthetic-${i}-${j}`),
    rank: ranked ? i + 1 : undefined,
  }));
const result = {
  request: {
    ...newRequest(),
    season: options.get("season") || "2025-26",
    rank: ranked ? "desc" : null,
    ...(teams
      ? {
          subject: "team",
          group_by: "team",
          team_ids: franchises.slice(0, rows.length),
        }
      : ranked
        ? {}
        : { player_ids: rows.map((_, i) => i + 1) }),
  },
  generation: "synthetic",
  cutoff: "2026-04-12",
  group_count: rows.length,
  offset: 0,
  has_more: false,
  notes: [],
  matched: { performances: 24 },
  qualified: { performances: 24 },
  rows,
} as unknown as GameResult;
const noop = () => {};
localStorage.setItem(
  "nbatools_preferences_v1",
  JSON.stringify({
    theme: options.get("theme") || "Black",
    art: "Headshots",
    card: options.get("style") || "Classic",
  }),
);
export function Example() {
  const settings = usePreferences();
  return (
    <Settings.Provider value={settings}>
      <Board
        result={result}
        bookmarked={false}
        steps={[]}
        save={noop}
        edit={noop}
        ask={noop}
        apply={noop}
        refresh={noop}
        wording={
          ranked
            ? "Points per game leaders"
            : teams
              ? "Boston points per game"
              : rows.length > 1
                ? "Compare points per game"
                : "Kai Reed points per game"
        }
      />
    </Settings.Provider>
  );
}
createRoot(document.getElementById("root")!).render(<Example />);
