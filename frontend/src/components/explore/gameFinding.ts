import { notice } from "../../api/notes";
import type { Game, GameResult, ResultRow } from "../../api/search";
import { combinedClubs, pairedBox } from "../../lib/gameOrder";
import { calendarGaps, chronology } from "../../lib/groupDisplay";
import { gameMark, namedMark, observedSample, sameGames } from "./singleSample";
import { periodBounds } from "./periodBounds";
import { counter } from "./countedOutcome";
import { groupSample } from "./groupSample";
import { groups, sampleKeys, describeScope } from "../../lib/search";
import { placement } from "../../lib/resultDisplay";
import {
  gameDetails,
  gameRows,
  opponentTable,
  groupHeading,
  groupedFinding,
  incompleteRanking,
  confirmedFirst,
} from "./groupFinding";
import { isComplete } from "../../lib/collection";
import { consistentOpening } from "./rankIntent";
import type { Answer, Facts } from "./answer";

// Reuse evidence only for this response. A drill, sorted page or full
// collection may have a different population and must prove its own claims.
export function gamePage(r: GameResult) {
  const by = sampleKeys(r.request);
  const rankedGames = !!r.request.rank && by.includes("game");
  return {
    by,
    ...(rankedGames ? gameMark(r) : undefined),
    bounds: r.request.period ? periodBounds(r) : undefined,
    observed: r.complete === false ? observedSample(r) : undefined,
    opponents: by.includes("opponent") && opponentTable(r),
    tally: counter(r),
    singleGames: rankedGames && gameRows(r),
  };
}

export function pageFor(r: GameResult, a?: Facts) {
  return a?.source === r && a.gameSamples ? a.gameSamples : gamePage(r);
}

// Tables only consume a selected game, a selected group or a calendar.
// An undrilled game leaderboard cannot provide any of these.
export function evidenceFinding(r: GameResult, a?: Answer) {
  const q = r.request;
  if (
    q.analysis ||
    (r.drill == null &&
      (q.rank || !groups(q).some((key) => key === "month" || key === "season")))
  )
    return;
  return a?.source === r && !a.layout ? a.finding : planGame(r);
}

/** Keep ordinary questions recognizable when their evidence needs Research.
 * Specialized incomplete/uncertain cases retain the detailed evidence view. */
export function planGame(r: GameResult, a?: Facts) {
  const q = r.request,
    row = r.rows[0],
    by = sampleKeys(q);
  if (
    !row ||
    typeof r.unit !== "string" ||
    r.context_only ||
    (q.basis && q.basis !== "game") ||
    q.matchup ||
    q.court_minutes ||
    q.split_by_player ||
    q.calculation === "games"
  )
    return;
  const partial =
    !r.complete ||
    r.display_complete === false ||
    r.membership_complete === false ||
    r.rank_complete === false ||
    !!r.possible_entrants?.length ||
    !!r.additional_possible_groups;
  const gameRank = by.some((k) => k === "game") && !!q.rank;
  if (partial && !gameRank)
    return incompleteRanking(r, !!a && consistentOpening(a));
  const standings = a?.standings;
  const mark =
    gameRank && (a?.source === r ? a.gameSamples?.mark : namedMark(r));
  const place = (x: ResultRow) => standings?.get(x) ?? placement(r, x);
  const firstPlace = q.rank ? place(row) : undefined;
  // Possible additions farther down a game leaderboard need not affect
  // the winning performance. Require proof for every first-place row.
  const leaders = gameRank
    ? r.rows.filter((x) => (x === row ? firstPlace : place(x))?.position === 1)
    : [];
  if (
    partial &&
    !mark &&
    (leaders[0] !== row ||
      leaders.length !== row.evidence?.verified_tied ||
      leaders.some(
        (x) =>
          !confirmedFirst(x.evidence) ||
          x.evidence?.verified_tied !== leaders.length,
      ))
  )
    return;
  if (
    q.analysis ||
    (partial ? leaders : r.rows).some(
      (x) =>
        x.evidence &&
        (!x.evidence.sample_complete ||
          !x.evidence.membership_complete ||
          !x.evidence.eligibility_complete ||
          x.evidence.uncertain_measures.length ||
          x.evidence.missing?.length),
    )
  )
    return;
  const who =
    q.subject === "team" ? a?.rows[0]?.name || row.team_name : row.player_name;
  const subject = q.subject ?? "player";
  const identified =
    !!who &&
    (q.subject === "team"
      ? q.team_ids?.length === 1 && q.team_ids[0] === row.team_id
      : q.player_ids?.length === 1 && q.player_ids[0] === row.player_id);
  const scope = (kind?: "calendar" | "game" | "streak") =>
    (kind === "game" && q.end_season && notice(r, "career")
      ? "Archive coverage · "
      : "") +
    describeScope(
      q,
      a?.identities ?? r.identities,
      identified,
      !identified,
      kind,
    );
  // A drill inherits the source rank. Row zero of a drill need not be first
  // in the population, and a single game must not speak for the entire tie.
  if (
    (!partial || mark === "open") &&
    gameRank &&
    firstPlace &&
    r.drill != null &&
    !q.sequence &&
    !q.period &&
    r.rows.length === 1 &&
    !r.offset &&
    !r.has_more &&
    row.group?.game &&
    row.sample.games === 1 &&
    row.sample.start_date &&
    row.sample.start_date === row.sample.end_date &&
    Array.isArray(row.value) &&
    Number.isFinite(row.answer_value) &&
    (pairedBox(r) ||
      (by.join() === subject + ",game" &&
        row.group[subject] ===
          (subject === "team" ? row.team_id : row.player_id) &&
        row.sample.performances === 1 &&
        row.value.length === 1 &&
        sameGames(r, row, row.game_ids, row.value)))
  ) {
    const { position, tied, certain, tiesCertain } = firstPlace;
    if (position && certain && (tiesCertain || mark === "open"))
      return {
        kind: "game" as const,
        who,
        scope: scope("game"),
        selected: true,
        standing: firstPlace,
        named: mark === "open",
        heading: (tied > 1 ? "Tied for #" : "Rank #") + position,
        games: [gameDetails(r, row)],
        detail: "",
      };
  }
  if (!partial && identified && r.drill != null && who) {
    const group = groupSample(r, who);
    if (group?.kind === "selection") return group;
  }
  const time = chronology(r);
  const calendar = time && calendarGaps(r, time);
  if (time && calendar && (r.rows.length > 1 || calendar.gaps?.size)) {
    return {
      kind: "calendar" as const,
      who,
      scope: scope("calendar"),
      heading: groupHeading(r, true),
      points: time.points,
      period: time.key,
      ...calendar,
    };
  }
  if (
    gameRank &&
    by.every((k) => k === subject || k === "game" || k === "opponent") &&
    !q.sequence &&
    !q.period &&
    !r.offset &&
    (r.drill == null || q.limit === 1 || r.group_count === 1) &&
    leaders[0] === row &&
    leaders.every(
      (x) =>
        (x.sample.performances === 1 || combinedClubs(x, r)) &&
        x.sample.start_date &&
        x.sample.start_date === x.sample.end_date &&
        (!partial ||
          (!!x.group?.game &&
            x.value === row.value &&
            Number.isFinite(x.value))),
    ) &&
    firstPlace?.certain &&
    (firstPlace.tiesCertain || mark === "open") &&
    (typeof row.value === "number" ||
      (r.drill != null && Array.isArray(row.value) && row.value.length === 1))
  ) {
    const ties = firstPlace.tied;
    const named = !!mark;
    return {
      kind: "game" as const,
      who,
      scope: scope("game"),
      heading:
        (named && (ties > 1 || mark === "open")
          ? q.rank === "asc"
            ? "Low"
            : "High"
          : (q.rank === "asc" ? "Lowest" : "Highest") + " single game") +
        (mark === "open"
          ? " · " + ties + " confirmed"
          : ties > 1
            ? " · " + ties + " tied"
            : ""),
      named,
      selected: false,
      standing: firstPlace,
      games: leaders.slice(0, 3).map((x) => gameDetails(r, x)),
      detail:
        ties > leaders.length && !q.include_ties
          ? "Only the selected game is shown."
          : ties > 3
            ? "See the table for the full tie."
            : "",
    };
  }
  if (partial) return;
  const grouped = groupedFinding(r, identified, firstPlace);
  if (grouped) return grouped;
  if (
    q.rank ||
    r.drill != null ||
    !isComplete(r) ||
    r.rows.length !== 1 ||
    by.some((k) => k !== subject) ||
    !Number.isFinite(row.value)
  )
    return;
  if (q.sequence && !["longest", "current"].includes(q.sequence)) return;
  if (q.sequence && q.calculation === "count")
    return {
      kind: "streak" as const,
      who,
      scope: scope("streak"),
      heading: q.sequence === "longest" ? "Longest streak" : "Current streak",
    };
  if (
    !q.sequence &&
    [
      "count",
      "distinct_players",
      "distinct_games",
      "team_games",
      "wins",
      "losses",
    ].includes(q.calculation)
  )
    return { kind: "count" as const, who, scope: scope() };
  if (
    !q.sequence &&
    identified &&
    ["average", "rate", "total", "record"].includes(q.calculation)
  )
    return { kind: "measure" as const, who, scope: scope() };
}

// The optional verified appearance supplies an opponent and a final
// result. It cannot change the winning row, a tie, the scope or the order.
export function withPerformance(
  r: GameResult,
  finding: ReturnType<typeof planGame>,
  game?: Game,
) {
  if (
    !game ||
    finding?.kind !== "game" ||
    !finding.named ||
    finding.selected ||
    finding.standing.tied !== 1
  )
    return finding;
  const [credit] = finding.games;
  if (!credit || game.game_id !== credit.row.group?.game) return finding;
  return {
    ...finding,
    games: [gameDetails(r, credit.row, game), ...finding.games.slice(1)],
  };
}
