import { seasonLabel } from "../../lib/displayDates";
import { playerName } from "../../lib/search";
import { annotation } from "../../api/notes";
import { completePopulation } from "../../lib/collection";
import { displayNote } from "./answerNotes";
import type { GameResult, GameRequest } from "../../api/search";
import { singleSample } from "./singleSample";
import { artSeason } from "../../lib/artwork";
import { validRequest } from "../../lib/answerLink";
import { plural } from "../../lib/resultDisplay";
import { participant, verifiedCompanion, sampleCount } from "./split";
import { perSubject } from "../../lib/search";
import {
  dateCondition,
  dateSpan,
  clubName,
  conditionStat,
  sampleParts,
  windowCount,
} from "./gameScope";

const counts: Record<string, string> = {
  pts: "points",
  ast: "assists",
  reb: "rebounds",
  stl: "steals",
  blk: "blocks",
  fg3m: "made threes",
  tov: "turnovers",
  minutes: "minutes",
};

function questionUnit(r: GameResult) {
  const mode = r.request.calculation;
  return mode === "record"
    ? "Win–loss record"
    : mode === "count"
      ? "Game count"
      : mode === "games"
        ? "Game log"
        : (r.unit ?? "").replace(" / overtime game", " / OT game");
}
// The final predicate is an explicit edit target. Remove it only on
// request, leaving the population and its original window untouched.
function emptyWindow(
  r: GameResult,
  who: string,
  scope: string,
  opponent?: string,
) {
  const q = r.request;
  const index = q.steps.findIndex((s) => "last" in s);
  const limit = q.steps[index];
  const atEnd = index === q.steps.length - 1;
  const edit = atEnd ? index - 1 : index + 1;
  const last = q.steps[edit];
  if (
    !limit ||
    !("last" in limit) ||
    !last ||
    "last" in last ||
    (atEnd ? index !== 1 : edit !== q.steps.length - 1)
  )
    return;
  const team = q.subject === "team";
  const before = sampleParts(q.steps.slice(0, index), r);
  const after = sampleParts([last], r);
  if (
    !before ||
    !after ||
    (q.period &&
      (q.steps.length !== 2 ||
        !("wl" in last || "venue" in last || "ids" in last)))
  )
    return;
  const selection = windowCount(q, limit.last, before.noun);
  const window = [
    "Looking back up to " + selection,
    opponent && "against " + clubName(opponent),
    before.suffix,
  ]
    .filter(Boolean)
    .join(" ");
  if (window.includes("#") || after.suffix.includes("#")) return;
  const next = { ...q, steps: q.steps.filter((_, i) => i !== edit) };
  if (!validRequest(next)) return;
  const game = after.noun;
  const rival =
    "ids" in last &&
    last.side === "opponent" &&
    after.suffix.slice("against ".length);
  const name = team ? clubName(who) : who;
  const outcome = rival
    ? "did not face " + rival
    : ["had no " + game, "on record", after.suffix].filter(Boolean).join(" ");
  const action = "Remove the " + (rival ? "opponent" : after.tag) + " filter";
  const tag = questionUnit(r);
  const title = "No matching " + game;
  if (atEnd) {
    const limitLabel =
      "Up to " +
      (before.suffix
        ? sampleCount(limit.last, "qualifying " + game)
        : selection);
    const extra = [
      q.period &&
        (team
          ? "in " + (q.period === "OT" ? "overtime" : q.period)
          : "with " +
            (q.period === "OT" ? "an overtime" : "a " + q.period) +
            " appearance"),
      opponent && "against " + clubName(opponent),
      before.suffix,
    ]
      .filter(Boolean)
      .join(" ");
    const label = name.replace(/^the /, "The ");
    return {
      unit: game,
      action,
      title,
      next,
      tag: tag + " · " + limitLabel,
      sentence:
        label +
        " had no " +
        game +
        (extra ? " " + extra : "") +
        " on record during the " +
        scope +
        ".",
      context: ["No " + game, extra].filter(Boolean).join(" "),
    };
  }
  const within = [
    "among " + (team ? "their" : "his") + " most recent",
    !team && !q.period && before.noun === "games"
      ? "appearances"
      : selection.replace(/^[\d,]+ /, ""),
    opponent && "against " + clubName(opponent),
    before.suffix,
    "(up to " + limit.last + ")",
  ]
    .filter(Boolean)
    .join(" ");
  const none = rival
    ? "No meetings with " + rival
    : "stat" in last
      ? "No " + after.tag + " games"
      : "No " + game + " " + after.suffix;
  return {
    tag,
    unit: game,
    next,
    action,
    sentence:
      window + ", " + name + " " + outcome + " during the " + scope + ".",
    title,
    context: after.suffix ? none + " " + within : window,
  };
}

/** A confirmed empty sample is not a zero average. Say which condition
 * failed only when there is one subject and the filters can be read literally.
 * The number checked before filtering and a season high are not in this result. */
export function noGames(r: GameResult) {
  const q = r.request;
  const dated = !!(q.start_date || q.end_date);
  if (
    r.complete !== true ||
    !completePopulation(r) ||
    r.has_more ||
    r.offset ||
    r.group_count ||
    r.matched?.performances !== 0 ||
    !!r.qualified?.performances ||
    r.rows.length ||
    r.drill != null ||
    q.analysis ||
    q.split_difference ||
    q.matchup ||
    q.sequence ||
    (q.period && !q.steps.some((s) => "last" in s)) ||
    q.split_by_player ||
    q.court_minutes ||
    (q.basis && q.basis !== "game") ||
    (dated &&
      (!r.cutoff ||
        (q.end_date || q.start_date!) > r.cutoff ||
        q.calculation === "distinct_players" ||
        q.steps.some((s) => "last" in s))) ||
    q.minimum > 1 ||
    q.min_attempts ||
    q.game_ids?.length ||
    q.rank ||
    (q.end_season && q.end_season !== q.season) ||
    ![
      "distinct_players",
      "average",
      "total",
      "games",
      "count",
      "rate",
      "record",
      "high",
      "low",
    ].includes(q.calculation)
  )
    return;
  const scope = seasonLabel(q);
  if (q.calculation === "distinct_players") {
    const [step] = q.steps;
    if (
      q.period ||
      q.subject === "team" ||
      q.player_ids?.length ||
      q.team_ids?.length ||
      q.opponent_ids?.length ||
      q.group_by !== "all" ||
      q.steps.length !== 1 ||
      !("stat" in step) ||
      !counts[step.stat] ||
      (step.owner && step.owner !== "subject")
    )
      return;
    const next = { ...q, steps: [] };
    if (!validRequest(next)) return;
    const { words, tag } = conditionStat(step);
    const verb =
      step.stat === "pts"
        ? "scored"
        : step.stat === "minutes"
          ? "played"
          : "had";
    return {
      who: undefined,
      art: undefined,
      tag: undefined,
      unit: "players",
      title: "0 players",
      context: tag + " in a game",
      scope,
      sentence:
        "No player " +
        verb +
        " " +
        words +
        " in a game during the " +
        scope +
        ".",
      next,
      action: "Remove the " + tag + " filter",
    };
  }
  const team = q.subject === "team";
  const ids = team ? q.team_ids : q.player_ids;
  const who = (team ? r.identities?.teams : r.identities?.players)?.find(
    (p) => p.id === ids?.[0],
  )?.name;
  if (
    !who ||
    ids?.length !== 1 ||
    (team ? q.player_ids : q.team_ids)?.length ||
    !perSubject(q) ||
    (q.opponent_ids?.length ?? 0) > 1
  )
    return;
  const opponent = r.identities?.teams.find(
    (t) => t.id === q.opponent_ids?.[0],
  )?.name;
  if (q.opponent_ids?.length && !opponent) return;
  const side = team
    ? r.identities?.teams.find((t) => t.id === ids[0])
    : undefined;
  const art = {
    season: artSeason(q),
    team: side?.abbr,
    teamId: side?.id,
    person: team ? undefined : ids[0],
  };
  if (q.steps.some((s) => "last" in s)) {
    const window = emptyWindow(r, who, scope, opponent);
    if (window) return { ...window, art, who, scope };
    return;
  }
  let floor, outcome, location, presence;
  for (const step of q.steps) {
    if (
      "stat" in step &&
      !floor &&
      (!step.owner || step.owner === "subject") &&
      counts[step.stat] &&
      step.min_value != null &&
      step.min_value > 0 &&
      !step.strict_min &&
      step.max_value == null
    )
      floor = step.min_value + "+ " + counts[step.stat];
    else if ("wl" in step && !outcome)
      outcome = step.wl === "W" ? "wins" : "losses";
    else if ("venue" in step && !location)
      location =
        step.venue === "home"
          ? "home "
          : step.venue === "away"
            ? "road "
            : "neutral-site ";
    else if (
      "player_id" in step &&
      !presence &&
      step.side !== "opponent" &&
      !step.reason &&
      !step.conditions?.length &&
      step.state !== "missed"
    ) {
      const name = playerName(r.identities, step.player_id);
      if (!name) return;
      presence = (step.state ?? "with") + " " + name;
    } else return;
  }
  const context = [who, opponent && "vs " + opponent, presence]
    .filter(Boolean)
    .join(" · ");
  const games = (location ?? "") + (outcome ?? "games");
  let next: GameRequest, action: string;
  if (floor) {
    next = { ...q, steps: q.steps.filter((s) => !("stat" in s)) };
    action = "Remove the " + floor + " filter";
  } else if (opponent) {
    next = { ...q, opponent_ids: undefined };
    action = "Remove the opponent filter";
  } else if (presence) {
    next = { ...q, steps: q.steps.filter((s) => !("player_id" in s)) };
    action = "Remove the teammate filter";
  } else return;
  if (!validRequest(next)) return;
  const name = team ? clubName(who).replace(/^the /, "The ") : who;
  const against = opponent ? " against " + clubName(opponent) : "";
  const detail = presence ? " " + presence : "";
  const purpose = questionUnit(r);
  const tag = [purpose, presence, floor].filter(Boolean).join(" · ");
  const sentence =
    name +
    " had no " +
    games +
    (dated ? "" : " on record") +
    against +
    detail +
    (floor ? " with " + floor : "") +
    (dated
      ? " " + dateCondition(q) + " (" + scope + ")"
      : " during the " + scope) +
    (q.calculation === "record"
      ? ", so there’s no win–loss record to report."
      : ".");
  return {
    who,
    art,
    tag,
    unit: games,
    sentence,
    title: floor ? "0 " + games + " with " + floor : "No matching " + games,
    context,
    compactContext: opponent ? "vs " + opponent : "",
    scope: dated ? scope + " · " + dateSpan(q.start_date, q.end_date) : scope,
    next,
    action,
  };
}

// A complete, opposite sample may already be attached to a genuine zero.
// It can explain the result, but must never stand in for the requested side.
export function emptyContext(r: GameResult, empty = noGames(r)) {
  const c = verifiedCompanion(r),
    q = r.request,
    original = participant(q);
  if (
    !c ||
    !empty ||
    !original ||
    !singleSample(c) ||
    !Number.isFinite(c.rows[0].value) ||
    c.rows[0].evidence?.missing?.length ||
    c.rows[0].sample.games !== c.rows[0].sample.performances
  )
    return;
  const name = playerName(r.identities, original.player_id);
  if (!name) return;
  const row = c.rows[0];
  if (empty.who !== (q.subject === "team" ? row.team_name : row.player_name))
    return;
  if (
    q.calculation === "record" &&
    (row.sample.wins == null ||
      row.sample.losses == null ||
      row.sample.wins + row.sample.losses !== row.sample.performances)
  )
    return;
  const n = row.sample.performances;
  const sentence =
    original.state === "without" &&
    q.subject === "team" &&
    !q.start_date &&
    !q.end_date &&
    q.steps.length === 1 &&
    !q.opponent_ids?.length &&
    row.team_name &&
    n > 1
      ? name +
        " played in all " +
        plural(n, "game") +
        " on record for " +
        clubName(row.team_name) +
        " during the " +
        empty.scope +
        "."
      : undefined;
  return {
    sentence,
    result: c,
    row,
    label: (original.state === "without" ? "With " : "Without ") + name,
    drill: 0,
  };
}

export function confirmedZero(r: GameResult, notices: string[]) {
  const empty = noGames(r);
  if (!empty) return;
  const player = participant(r.request);
  const name = player && playerName(r.identities, player.player_id);
  return {
    ...empty,
    finding: empty.tag,
    compact: [
      "compactContext" in empty ? empty.compactContext : empty.context,
      empty.scope,
    ]
      .filter(Boolean)
      .join(" · "),
    contextLog: emptyContext(r, empty),
    notices: notices
      .filter((n) => {
        const info = annotation(r, n);
        return (
          !name ||
          !player ||
          info?.code !== "no_appearance" ||
          info.player_id !== player.player_id
        );
      })
      .map((n) => displayNote(n, r)),
  };
}
