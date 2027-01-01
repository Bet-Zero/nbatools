import type { Identities, Step } from "../../api/search";
import type { GameStage } from "../../api/study";
import { studyTeam } from "../../lib/studyTeams";
import type { Sample } from "./answer";

// For display only. Never turn a current roster, a partial log or a
// directory from another generation into evidence about this sample.
type NamedSample = Pick<
  GameStage,
  | "subject"
  | "season"
  | "end_season"
  | "season_type"
  | "team_ids"
  | "opponent_ids"
  | "player_ids"
  | "steps"
  | "window"
  | "shots"
> & { rank?: GameStage["rank"] | "asc" | "desc" | null };
export function studyNames(
  q: NamedSample | undefined,
  names?: Identities,
  subjects?: Sample[],
) {
  const missing = new Set<string>();
  if (!q) return { identities: undefined, missing: [] };
  const players = new Map<number, string>();
  const teams = new Set([...(q.opponent_ids ?? []), ...(q.team_ids ?? [])]);
  function lookup(id: number) {
    const matches = names?.players.filter((x) => x.id === id);
    if (matches?.length)
      return matches.length === 1
        ? matches[0].name.trim() || undefined
        : undefined;
    // A study can name a participant through its own group key even on
    // a cold link. A name is not evidence about their team or schedule.
    if (!subjects || !q?.player_ids?.includes(id)) return;
    const rows = subjects.filter((x) => x.groups.player === id);
    if (rows.length === 1 && "keys" in rows[0].row) {
      const name = rows[0].row.labels.player;
      if (typeof name === "string" && name.trim()) return name;
    }
  }
  const focus = typeof q.rank === "object" && q.rank?.focus_id;
  if (focus && q.subject === "team") teams.add(focus);
  for (const id of [
    ...(q.player_ids ?? []),
    ...(q.shots?.assisted_by ?? []),
    ...(focus && q.subject !== "team" ? [focus] : []),
  ]) {
    const name = lookup(id);
    if (name) players.set(id, name);
  }
  function visit(steps: Step[]) {
    for (const s of steps) {
      if ("ids" in s) s.ids.forEach((id) => teams.add(id));
      if ("op" in s) visit(s.conditions);
      if (!("player_id" in s)) continue;
      const id = s.player_id;
      const found = lookup(id);
      players.set(
        id,
        found ??
          "the selected " +
            (s.side === "opponent"
              ? "opponent"
              : q?.subject === "team"
                ? "player"
                : "teammate"),
      );
      if (!found) missing.add("Player name unavailable");
    }
  }
  visit(q.steps ?? []);
  visit(q.window?.after ?? []);
  const identities = {
    players: Array.from(players, ([id, name]) => ({ id, name })),
    teams: Array.from(teams, (id) => {
      const abbr = studyTeam(id, q);
      if (!abbr) missing.add("Team name unavailable");
      return { id, abbr, name: abbr ?? "the selected team" };
    }),
  };
  return { identities, missing: [...missing] };
}
