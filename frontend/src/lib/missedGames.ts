import type { GameStage, StudyRequest, StudyResult } from "../api/study";

// Only couple these samples if they count the very same player's played
// and verified missed games over the same schedule. Edited studies that
// use different scopes keep their separate controls and full definitions.
export function missedGames({ stages }: StudyRequest) {
  const final = stages.at(-1);
  if (
    stages.length !== 5 ||
    final?.kind !== "match" ||
    final.rank ||
    final.on.length ||
    final.mode === "benchmark" ||
    final.compute?.length !== 2 ||
    final.having?.length !== 1
  )
    return;
  const [sum, share] = final.compute;
  const [floor] = final.having;
  if (
    sum.op !== "sum" ||
    share.op !== "share" ||
    share.args?.[1] !== sum.id ||
    floor.column !== sum.id ||
    floor.op !== "gt" ||
    floor.value !== 0
  )
    return;

  function sample(name: string) {
    const count = stages.find((s) => s.name === name);
    if (
      count?.kind !== "summary" ||
      !count.count_empty ||
      count.by.length ||
      count.rank ||
      count.compute?.length ||
      count.having?.length ||
      count.metrics.length !== 1 ||
      count.metrics[0].op !== "count"
    )
      return;
    const source = stages.find((s) => s.name === count.source);
    if (
      source?.kind !== "games" ||
      source.subject !== "team" ||
      source.by?.join() !== "team,game" ||
      source.measures.join() !== "games" ||
      source.rank ||
      source.having?.length ||
      source.compute?.length ||
      source.window ||
      source.member ||
      source.boundary ||
      source.period ||
      source.bands?.length ||
      source.subtotals?.length ||
      source.minimums?.length ||
      source.grid ||
      source.opposed ||
      source.shots ||
      source.player_ids ||
      (source.basis && source.basis !== "game")
    )
      return;
    const [presence, ...filters] = source.steps ?? [];
    if (
      !presence ||
      !("player_id" in presence) ||
      presence.side === "opponent" ||
      presence.conditions?.length ||
      presence.reason ||
      !filters.every((f) => "venue" in f || "wl" in f)
    )
      return;
    const scope = JSON.stringify([
      source.season,
      source.end_season,
      source.season_type,
      source.start_date,
      source.end_date,
      source.game_ids,
      source.team_ids,
      source.opponent_ids,
      filters,
    ]);
    return {
      source,
      scope,
      filters,
      player: presence.player_id,
      state: presence.state ?? "with",
      column: name + "." + count.metrics[0].id,
    };
  }

  const left = sample(final.left),
    right = sample(final.right);
  if (
    !left ||
    !right ||
    left.scope !== right.scope ||
    left.player !== right.player
  )
    return;
  const [missed, played] =
    left.state === "missed" ? [left, right] : [right, left];
  if (
    missed.state !== "missed" ||
    played.state !== "with" ||
    share.args?.[0] !== missed.column ||
    !sum.args?.includes(missed.column) ||
    !sum.args.includes(played.column)
  )
    return;
  return {
    player: missed.player,
    source: missed.source,
    filters: missed.filters,
    missed: missed.column,
    played: played.column,
    eligible: sum.id,
    rate: share.id,
  };
}

export function attendanceFor(r: StudyResult) {
  return r.view === r.request.stages.at(-1)?.name
    ? missedGames(r.request)
    : undefined;
}

// Older responses could vary a part and its total independently. Preserve
// their raw evidence without presenting impossible rates as attainable.
export function looseRateBound(range?: [number | string, number | string]) {
  if (!range) return false;
  const [lo, hi] = range;
  return (
    typeof lo !== "number" ||
    typeof hi !== "number" ||
    !(0 <= lo && lo <= hi && hi <= 1)
  );
}

export function updateAttendance(
  request: StudyRequest,
  update: (stage: GameStage) => GameStage,
): StudyRequest {
  return {
    ...request,
    stages: request.stages.map((s) => (s.kind === "games" ? update(s) : s)),
  };
}
