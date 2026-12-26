import { createContext, useContext } from "react";
import type { FreshnessResponse } from "../api/types";
import { isStudy, type SearchResult } from "../api/study";
import { currentSeasonYear, seasonName } from "../lib/search";

export const Coverage = createContext<FreshnessResponse | null | undefined>(
  undefined,
);

export function coverageNote(
  { request: q, generation }: Pick<SearchResult, "request" | "generation">,
  info: FreshnessResponse | null | undefined,
) {
  if (info === undefined) return;
  const periods = isStudy(q)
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
      ? "Current season coverage could not be confirmed."
      : undefined;
  if (info.active_generation && generation !== info.active_generation)
    return current
      ? "This answer uses an earlier data update. Run again for the latest games."
      : undefined;
  const matching = info.seasons.filter((s) =>
    includes(s.season, s.season_type, s.current_through),
  );
  if (!matching.length && (info.seasons.length || !current)) return;
  const affected = matching.find((s) => s.status !== "fresh");
  const status = affected?.status ?? (matching.length ? "fresh" : info.status);
  if (status === "failed")
    return "The latest update failed. Some games may be missing.";
  if (status === "unknown") return "Game coverage could not be confirmed.";
  if (status !== "stale") return;
  const count = info.active_generation && info.missing_due_game_ids?.length;
  return count
    ? count +
        (count === 1 ? " game is" : " games are") +
        " overdue league-wide."
    : "Recent games are missing from this update.";
}
export function useCoverage(result: SearchResult) {
  return coverageNote(result, useContext(Coverage));
}
