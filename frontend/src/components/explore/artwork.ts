import { uniform } from "./uniform";
import { exportArt as authorizedImage } from "../../lib/artwork";
import { artSeason } from "../../lib/artwork";
import { matchesClub } from "../../lib/artworkEras";
import type { GameRequest, ResultRow } from "../../api/search";
export function sampleTeam(
  rows: { row: { team_abbrs?: string[] | null; team_id?: number | null } }[],
) {
  const code = rows[0]?.row.team_abbrs?.[0];
  return code &&
    rows.every(
      ({ row }) =>
        row.team_abbrs?.length === 1 &&
        row.team_abbrs[0] === code &&
        (row.team_id == null || matchesClub(row.team_id, code)),
    )
    ? code
    : undefined;
}

export function rowArt(r: ResultRow, q: GameRequest) {
  return {
    season: artSeason(q),
    team: r.team_abbrs?.length === 1 ? r.team_abbrs[0] : undefined,
    teamId:
      r.team_abbrs?.length === 1 ||
      (q.subject === "team" && !r.team_abbrs?.length)
        ? r.team_id
        : undefined,
    person: r.player_id,
  };
}

// The fallback has no third-party assets. Never copy a substituted URI.
export function exportArt(img: HTMLImageElement) {
  if (img.dataset.localArt) return authorizedImage(img);
  if (!img.dataset.initials) return;
  const safe = exportUniform(img);
  if (
    img.getAttribute("src") === safe &&
    (!img.currentSrc || img.currentSrc === safe)
  )
    return safe;
}

export function exportUniform(img: HTMLImageElement) {
  if (!img.dataset.initials) return;
  return uniform(
    img.dataset.team,
    img.dataset.initials,
    img.dataset.alternate === "true",
  );
}
