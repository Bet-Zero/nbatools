import type { GameRequest, ResultRow } from "../api/search";
import type { GameStage, StudyRow } from "../api/study";
import { validDate, groupSeason } from "./displayDates";
import { studyTeam } from "./studyTeams";

export function consistentGroup(row: ResultRow) {
  const { group, sample, venue } = row;
  return (
    !(group?.venue != null && venue != null && group.venue !== venue) &&
    !(group?.outcome === "W" && Number(sample.losses) > 0) &&
    !(group?.outcome === "L" && Number(sample.wins) > 0)
  );
}

// Verify the mark against the actual request and source row. A date,
// opponent or game ID taken from a visible log cannot supply this link.
export function performance(
  row: ResultRow | Pick<StudyRow, "performance" | "keys" | "values" | "club">,
  q?: GameRequest | GameStage,
) {
  const p = row.performance;
  if (!p || !q) return;
  const regular = "sample" in row;
  const first = regular ? row.sample.start_date : row.values.first_date;
  const last = regular ? row.sample.end_date : row.values.last_date;
  const group = regular ? row.group : row.keys;
  // Older marks can omit their season. A single requested season can
  // supply it, subject to the same date and club checks as a named season.
  const season = groupSeason(
    q,
    p.season ??
      (q.end_season && q.end_season !== q.season ? undefined : q.season),
    p.game_date,
    p.game_date,
  );
  if (
    !season ||
    !validDate(p.game_date) ||
    !validDate(first) ||
    !validDate(last) ||
    first > p.game_date ||
    last < p.game_date ||
    (group?.season && group.season !== season) ||
    !/^\d{10}$/.test(p.game_id) ||
    (p.wl !== "W" && p.wl !== "L") ||
    p.team_id === p.opponent_team_id ||
    !p.team_id ||
    !p.opponent_team_id ||
    !p.team_abbr ||
    !p.opponent_team_abbr ||
    p.team_abbr === p.opponent_team_abbr ||
    (group?.game != null && group.game !== p.game_id) ||
    (group?.outcome != null && group.outcome !== p.wl) ||
    (regular && !consistentGroup(row)) ||
    (group?.team != null && group.team !== p.team_id) ||
    (group?.opponent != null && group.opponent !== p.opponent_team_id) ||
    (q.team_ids?.length && !q.team_ids.includes(p.team_id)) ||
    (q.opponent_ids?.length && !q.opponent_ids.includes(p.opponent_team_id)) ||
    (q.game_ids?.length && !q.game_ids.includes(p.game_id)) ||
    (row.club &&
      (row.club.team_id !== p.team_id || row.club.team_abbr !== p.team_abbr))
  )
    return;
  for (const [id, abbr] of [
    [p.team_id, p.team_abbr],
    [p.opponent_team_id, p.opponent_team_abbr],
  ] as const) {
    const known = studyTeam(id, { season, season_type: q.season_type });
    if (known && known !== abbr) return;
  }
  if (
    regular &&
    "calculation" in q &&
    (q.calculation === "high" || q.calculation === "low")
  ) {
    const n = row.sample.performances;
    if (
      p.calculation !== q.calculation ||
      p.metric !== q.metric ||
      !Number.isFinite(p.value) ||
      p.value !== row.answer_value ||
      (!Array.isArray(row.value) && row.value !== p.value) ||
      p.index == null ||
      !Number.isSafeInteger(p.index) ||
      p.index < 0 ||
      p.index >= n ||
      !p.matches ||
      !Number.isSafeInteger(p.matches) ||
      p.matches < 1 ||
      p.matches > n ||
      (row.team_id != null && row.team_id !== p.team_id) ||
      (!Array.isArray(row.value) &&
        (row.game_ids?.length !== Math.min(n, 100) ||
          (p.index < row.game_ids.length &&
            row.game_ids[p.index] !== p.game_id))) ||
      (q.subject !== "team" &&
        (!p.player_id ||
          !p.player_name ||
          (q.player_ids?.length && !q.player_ids.includes(p.player_id)) ||
          (row.player_id != null && row.player_id !== p.player_id) ||
          (row.player_name != null && row.player_name !== p.player_name) ||
          (group?.player != null && group.player !== p.player_id)))
    )
      return;
  } else if (
    p.calculation ||
    first !== last ||
    p.game_id !==
      (group?.game ?? (q.game_ids?.length === 1 ? q.game_ids[0] : undefined)) ||
    (regular
      ? row.sample.performances !== 1 ||
        row.game_ids?.[0] !== p.game_id ||
        (row.sample.wins === 1 && p.wl !== "W") ||
        (row.sample.losses === 1 && p.wl !== "L")
      : row.values.games !== 1)
  )
    return;
  // A game-only key is not evidence of a particular player. Accept
  // an attributed appearance only with the matching game and subject.
  if (
    q.subject !== "team" &&
    !p.calculation &&
    (p.player_id != null || p.player_name != null || group?.player == null) &&
    (!p.player_id ||
      !p.player_name ||
      (q.player_ids?.length && !q.player_ids.includes(p.player_id)) ||
      (group?.player != null && group.player !== p.player_id) ||
      (regular && row.player_id != null && row.player_id !== p.player_id))
  )
    return;
  return season === p.season ? p : { ...p, season };
}
