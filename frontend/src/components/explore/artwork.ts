import { artSeason } from "../../lib/artwork";
import type { GameRequest, ResultRow } from "../../api/search";
export function sampleTeam(rows: { row: { team_abbrs?: string[] | null } }[]) {
  const code = rows[0]?.row.team_abbrs?.[0];
  return code &&
    rows.every(
      ({ row }) => row.team_abbrs?.length === 1 && row.team_abbrs[0] === code,
    )
    ? code
    : undefined;
}

export function rowArt(r: ResultRow, q: GameRequest) {
  return {
    season: artSeason(q),
    team: r.team_abbrs?.length === 1 ? r.team_abbrs[0] : undefined,
    teamId:
      q.subject === "team" && (r.team_abbrs?.length ?? 0) <= 1
        ? r.team_id
        : undefined,
    person: r.player_id,
  };
}
