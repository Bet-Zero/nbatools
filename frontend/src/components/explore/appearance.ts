import { matchesSeries } from "./postseason";
import type { Game, Threshold } from "../../api/search";
import type { PeriodScope } from "../../api/study";

// Validate a returned game against a resolved subject threshold. This
// only checks evidence. It cannot add or remove games from the result.
export function meetsThreshold(value: unknown, t: Threshold) {
  return (
    typeof value === "number" &&
    Number.isFinite(value) &&
    (t.min_value == null ||
      (t.strict_min ? value > t.min_value : value >= t.min_value)) &&
    (t.max_value == null ||
      (t.strict_max ? value < t.max_value : value <= t.max_value))
  );
}

const quarters = ["Q1", "Q2", "Q3", "Q4"],
  halves = ["H1", "H2"];
export const periodsFor = (period: string | null | undefined) =>
  period === "quarters" ? quarters : period === "halves" ? halves : undefined;

export function logPeriod(scope: string | null | undefined, games: Game[]) {
  const valid = periodsFor(scope);
  if (!valid) return { title: scope, code: scope };
  const period = games[0]?.stats?.period;
  if (
    typeof period === "string" &&
    valid.includes(period) &&
    games.every((g) => g.stats?.period === period)
  )
    return { title: period, code: period };
  return {
    title: scope === "quarters" ? "By quarter" : "By half",
    code: undefined,
  };
}

// The same NBA game can supply several subjects and periods. A matching
// game ID alone cannot establish which credit belongs in this sample.
export function inGroup(
  game: Game,
  period: PeriodScope | null | undefined,
  keys?: Record<string, string | number>,
  teammate?: number | null,
) {
  // Some older pages omit participants. When present the record must
  // agree with the group on the subject's side. An appearance against
  // the subject is not an appearance for the subject's team.
  if (
    teammate &&
    game.participants &&
    (keys?.presence === "with" || keys?.presence === "without")
  ) {
    const peers = game.participants.filter(
      (p) => p.player_id === teammate && p.side === "team",
    );
    const [peer] = peers;
    if (
      peers.length !== 1 ||
      (keys.presence === "with"
        ? peer.participation !== "played" ||
          (!!peer.appearance_team_abbr &&
            peer.appearance_team_abbr !== game.team_abbr)
        : peer.participation !== "did_not_play")
    )
      return false;
  }
  const part = game.stats?.period ?? null;
  const valid = periodsFor(period);
  if (valid && (typeof part !== "string" || !valid.includes(part)))
    return false;
  return (
    !!game.game_id &&
    (!!valid || (period ?? null) === part) &&
    (keys?.period == null || keys.period === part) &&
    (keys?.game == null || keys.game === game.game_id) &&
    (keys?.player == null || keys.player === game.player_id) &&
    (keys?.team == null || keys.team === game.team_id) &&
    (keys?.month == null || keys.month === game.game_date?.slice(0, 7)) &&
    (keys?.round == null || keys.round === game.stats?.round) &&
    (keys?.series == null || matchesSeries(game, keys.series)) &&
    (keys?.season == null || keys.season === game.stats?.season) &&
    (keys?.opponent == null || keys.opponent === game.opponent_team_id) &&
    (keys?.role == null || keys.role === game.stats?.role) &&
    (keys?.venue == null || keys.venue === game.venue) &&
    (keys?.period_result == null ||
      (!!part && keys.period_result === game.stats?.period_result)) &&
    (keys?.outcome == null || keys.outcome === game.wl)
  );
}
