import { independentSource } from "../lib/studyGames";
import { createContext, useContext } from "react";
import type { FreshnessResponse } from "../api/types";
import { isStudy, type SearchResult } from "../api/study";
import { currentSeasonYear, seasonName } from "../lib/search";

export const Coverage = createContext<FreshnessResponse | null | undefined>(
  undefined,
);

export function coverageNotice(
  {
    request: q,
    view,
    generation,
    rows,
  }: Pick<SearchResult, "request" | "generation"> &
    Partial<Pick<SearchResult, "rows">> & { view?: string },
  info: FreshnessResponse | null | undefined,
): { text: string; atCutoff?: boolean } | undefined {
  if (info === undefined) return;
  const active = isStudy(q) && independentSource(q, view);
  const periods = active
    ? [active]
    : isStudy(q)
      ? q.stages.filter((s) => s.kind === "games" || s.kind === "ratings")
      : [q];
  const includes = (
    season: string,
    competition?: string,
    date?: string | null,
  ) =>
    periods.some(
      (period) =>
        period.season <= season &&
        (("end_season" in period && period.end_season) || period.season) >=
          season &&
        (!competition || period.season_type === competition) &&
        !(
          date &&
          "end_date" in period &&
          period.end_date &&
          period.end_date <= date
        ),
    );
  const current = includes(seasonName(currentSeasonYear()));
  if (!info)
    return current
      ? { text: "Current season coverage could not be confirmed." }
      : undefined;
  if (info.active_generation && generation !== info.active_generation)
    return current
      ? {
          text: "This answer uses an earlier data update. Run again for the latest games.",
        }
      : undefined;
  const matching = info.seasons.filter((s) =>
    includes(s.season, s.season_type, s.current_through),
  );
  if (!matching.length && (info.seasons.length || !current)) return;
  const affected = matching.find((s) => s.status !== "fresh");
  const status = affected?.status ?? (matching.length ? "fresh" : info.status);
  if (status === "failed")
    return { text: "The latest update failed. Some games may be missing." };
  if (status === "unknown")
    return { text: "Game coverage could not be confirmed." };
  if (status !== "stale") return;
  // An open range still searches the delayed season. An older last
  // appearance is evidence about these games, not proof of retirement.
  // Keep the league delay with the cutoff, away from the player's sample.
  if (
    affected &&
    !isStudy(q) &&
    q.season < affected.season &&
    q.end_season === affected.season &&
    rows?.length === 1 &&
    "sample" in rows[0] &&
    rows[0].sample.end_date &&
    rows[0].sample.end_date < affected.season.slice(0, 4) + "-07-01"
  )
    return {
      text: affected.season.replace("-", "–") + " update delayed",
      atCutoff: true,
    };
  const count = info.active_generation && info.missing_due_game_ids?.length;
  // The freshness feed counts games across the NBA. It has no player
  // appearances, team assignments or box lines for those pending IDs.
  const named = periods.some(
    (s) =>
      s.player_ids?.length ||
      ("team_ids" in s && s.team_ids?.length) ||
      ("opponent_ids" in s && s.opponent_ids?.length),
  );
  const delay = affected
    ? affected.season.replace("-", "–") + " update delayed"
    : "Update delayed";
  return {
    text: count
      ? delay +
        " · " +
        count +
        (count === 1 ? " NBA game" : " NBA games") +
        " pending league-wide." +
        (named ? " The number missing from this sample is unknown." : "")
      : "Recent games are missing from this update.",
  };
}
export function useCoverageNotice(result: SearchResult) {
  return coverageNotice(result, useContext(Coverage));
}
export function useCoverage(result: SearchResult) {
  return useCoverageNotice(result)?.text;
}
