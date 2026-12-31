import type { Column } from "./boardColumns";
import { shot } from "./linePhrase";
import { clubName, shootingPhrase } from "./gameScope";
import type { GameResult, Metric } from "../../api/search";
import { metricLabels } from "../../api/search";
import { describeScope, seasonSpan } from "../../lib/search";
import {
  aggregateThreshold,
  floorLabels,
  qualificationNote,
} from "../../lib/statLines";
import { amount, placement } from "../../lib/resultDisplay";
import { surname } from "./split";

/** Say who can cross a cutoff only when we have the whole displayed field.
 * Rank ranges do not establish that a specific entrant displaces a specific player. */
export function cutoffNote(result: GameResult) {
  const q = result.request,
    top = q.analysis?.top;
  if (
    !top ||
    !q.rank ||
    q.analysis?.within.length ||
    result.membership_complete !== false ||
    result.drill != null ||
    result.has_more ||
    result.offset ||
    result.rows.length !== result.group_count ||
    q.group_by !== (q.subject ?? "player")
  )
    return;
  const uncertain = result.rows.filter(
    (row) => row.evidence?.membership_complete !== true,
  );
  if (uncertain.length !== 1) return;
  const row = uncertain[0],
    range = row.evidence?.rank_range;
  const subject = q.subject === "team" ? row.team_name : row.player_name;
  if (!subject || !range || range[0] > top || range[1] <= top) return;
  const safe = result.group_count - 1;
  const noun = q.subject === "team" ? "team" : "player";
  const ordinal = new Intl.PluralRules("en", { type: "ordinal" });
  const label = (n: number) => {
    const category = ordinal.select(n);
    return (
      n +
      (category === "one"
        ? "st"
        : category === "two"
          ? "nd"
          : category === "few"
            ? "rd"
            : "th")
    );
  };
  const ranks =
    label(range[0]) +
    (range[1] === range[0] + 1 ? " or " : " to ") +
    label(range[1]);
  const others = safe === 1 ? noun + " is" : safe + " " + noun + "s are";
  return (
    subject +
    " could finish " +
    ranks +
    "." +
    (safe
      ? " The other " + others + " guaranteed a spot in the top " + top + "."
      : "")
  );
}

/** Only shorten an ordinary league ranking when every filter can be
 * expressed here. Other scopes keep the full structured description. */
export function rankAnswer(result: GameResult, unit: string) {
  const q = result.request,
    who = q.subject ?? "player",
    plan = q.analysis;
  if (
    !q.rank ||
    result.drill != null ||
    !result.rows.length ||
    q.group_by !== who ||
    q.start_date ||
    q.end_date ||
    q.period ||
    q.sequence ||
    q.matchup ||
    q.court_minutes ||
    q.player_ids?.length ||
    q.team_ids?.length ||
    q.opponent_ids?.length ||
    q.game_ids?.length ||
    q.split_by_player ||
    q.min_attempts ||
    q.limit ||
    (q.basis && q.basis !== "game") ||
    plan?.having.length ||
    plan?.within.length ||
    (plan && plan.measures.length !== 1) ||
    plan?.minimums.some((m) => m.by.join() !== who)
  )
    return;
  let venue = "",
    outcome = "";
  const constraints: string[] = [];
  for (const step of q.steps) {
    if ("wl" in step && !outcome) outcome = step.wl === "W" ? "wins" : "losses";
    else if ("venue" in step && !venue)
      venue = step.venue === "away" ? "road" : step.venue;
    else if (
      "stat" in step &&
      (!step.owner || step.owner === "subject") &&
      [
        "pts",
        "ast",
        "reb",
        "blk",
        "stl",
        "tov",
        "minutes",
        "fg3m",
        "fga",
        "fta",
        "oreb",
        "dreb",
      ].includes(step.stat)
    ) {
      const { min_value: low, max_value: high, strict_min, strict_max } = step;
      const stats = metricLabels[step.stat].toLowerCase();
      if (low != null && low === high && !strict_min && !strict_max)
        constraints.push("exactly " + low + " " + stats);
      else if (low != null && high == null)
        constraints.push(
          (strict_min ? "more than " : "at least ") + low + " " + stats,
        );
      else if (high != null && low == null)
        constraints.push(
          (strict_max ? "under " : "at most ") + high + " " + stats,
        );
      else return;
    } else return;
  }
  const filter =
    [venue, outcome || "games"].filter(Boolean).join(" ") +
    (constraints.length
      ? " with " + new Intl.ListFormat("en").format(constraints)
      : "");
  const games = q.steps.length
    ? constraints.length
      ? "such games"
      : filter
    : "games";
  const floors = (plan?.minimums ?? []).map(
    (m) =>
      amount(m.minimum) +
      " " +
      (m.stat === "games" ? games : floorLabels[m.stat]),
  );
  if (q.minimum > 1) floors.push(amount(q.minimum) + " " + games);
  const scope = [
    seasonSpan(q) + " " + q.season_type.toLowerCase(),
    floors.length ? "Minimum " + floors.join(" and ") + " per " + who : "",
    plan?.top
      ? (q.rank === "desc" ? "Top " : "Lowest ") + plan.top + " including ties"
      : "",
  ]
    .filter(Boolean)
    .join(" · ");
  const lead = result.rows.find((r) => r.rank === 1);
  if (
    !lead ||
    (lead.tied ?? 0) > 1 ||
    lead.evidence?.uncertain_measures.length ||
    (result.complete === false &&
      (!lead.evidence?.position_complete || !lead.evidence?.ties_complete)) ||
    lead.evidence?.position_complete === false ||
    lead.evidence?.ties_complete === false ||
    lead.evidence?.membership_complete === false
  )
    return;
  const name = lead.player_name
    ? surname(lead.player_name)
    : lead.team_name
      ? "The " + lead.team_name
      : "";
  if (!name) return;
  const what = unit === "W–L" ? "win percentage" : unit;
  const natural = (
    { PPG: "points", APG: "assists", RPG: "rebounds" } as Record<string, string>
  )[what];
  const summary =
    name +
    (natural
      ? " averaged the " +
        (q.rank === "asc" ? "fewest " : "most ") +
        natural +
        " per game"
      : " had the " + (q.rank === "asc" ? "lowest " : "highest ") + what) +
    (q.steps.length ? " in " + filter : " among qualifying " + who + "s") +
    ".";
  return { summary, scope, games: constraints.length ? undefined : filter };
}

// These are explanations of the method. Keep them in What counted and in
// the data export. Never suppress an unfamiliar note or an evidence warning.
const defaultUnit =
  "Ranking per game. Ask for totals to rank cumulative production. No official leaderboard eligibility rule is applied.";
const roleNotes = new Set([
  "Ranking individual players per appearance in the selected role.",
  "Ranking individual players by totals in the selected role.",
  "Roles use trusted starters on each game date.",
]);
const rookieNotes = new Set([
  "Player attributes use each season’s roster, including players who changed teams.",
  "Rookie status also uses NBA first-season records and verified games.",
  "Prior NBA regular-season appearances also establish veteran status.",
]);

// Only this narrow shape lets the sentence replace the full scope. A
// teammate merely being absent from the box score is not a missed game.
export function missedLeaderScope(result: GameResult) {
  const q = result.request;
  const [step] = q.steps;
  if (
    q.steps.length !== 1 ||
    !("player_id" in step) ||
    step.state !== "missed" ||
    step.side === "opponent" ||
    step.reason ||
    step.conditions?.length ||
    q.team_ids?.length !== 1 ||
    q.subject === "team" ||
    q.group_by !== "player" ||
    q.rank !== "desc" ||
    !["average", "total"].includes(q.calculation) ||
    q.metric === "plus_minus" ||
    q.analysis ||
    q.min_attempts ||
    q.minimum !== 1 ||
    q.opponent_ids?.length ||
    q.game_ids?.length ||
    q.player_ids?.length ||
    q.start_date ||
    q.end_date ||
    q.limit ||
    q.period ||
    q.matchup ||
    q.sequence ||
    q.split_by_player ||
    q.court_minutes ||
    (q.basis && q.basis !== "game")
  )
    return;
  const club = result.identities?.teams.find((t) => t.id === q.team_ids?.[0]);
  const missed = result.identities?.players.find(
    (p) => p.id === step.player_id,
  )?.name;
  if (!club?.name || !missed) return;
  const metric = metricLabels[q.metric].toLowerCase();
  const measure =
    q.calculation === "total" ? "total " + metric : metric + " per game";
  const games = result.matched;
  const teamGames =
    result.complete &&
    result.membership_complete !== false &&
    !result.excluded &&
    games?.teams === 1 &&
    games.games === games.team_games &&
    Number.isSafeInteger(games.games)
      ? games.games
      : undefined;
  return {
    condition: club.abbr && club.abbr + " games missed by " + missed,
    period: seasonSpan(q) + " " + q.season_type.toLowerCase(),
    claim:
      " led " +
      clubName(club.name) +
      " in " +
      measure +
      " across the games " +
      missed +
      " missed.",
    teamGames,
  };
}

export function rankedSample(result: GameResult) {
  const q = result.request,
    line = q.analysis,
    who = q.subject ?? "player";
  if (
    !q.rank ||
    q.group_by !== who ||
    result.drill != null ||
    result.context_only ||
    q.sequence ||
    q.period ||
    q.split_by_player ||
    q.matchup ||
    q.court_minutes ||
    (q.basis && q.basis !== "game") ||
    line?.within.length ||
    line?.minimums.some((m) => m.by.join() !== who)
  )
    return;
  const tests = line?.having ?? [];
  const thresholds = tests.map(aggregateThreshold);
  if (thresholds.some((t) => !t)) return;
  const qualified = !!line?.rank_by && tests.length > 0;
  const step = q.steps.length === 1 && q.steps[0];
  const field =
    who === "player" && step && "field" in step && step.side !== "opponent"
      ? step
      : undefined;
  const role = field?.field === "role" ? field.value : undefined;
  const rookie = field?.field === "rookie" && field.value === "yes";
  const sample =
    role === "bench"
      ? "Bench appearances"
      : role === "starter"
        ? "Starts"
        : rookie
          ? "Rookies"
          : undefined;
  const average =
    (!line || line.rank_by?.startsWith("avg_")) &&
    q.calculation === "average" &&
    who === "player";
  const absence = missedLeaderScope(result);
  if (!qualified && !average && !sample && !absence) return;
  const scope =
    qualified || sample
      ? [
          describeScope(
            {
              ...q,
              analysis: undefined,
              rank: null,
              steps: sample ? [] : q.steps,
            },
            result.identities,
            !q.team_ids?.length && !q.player_ids?.length,
          ),
          role && result.rows[0]?.tied === 1 ? undefined : sample,
          ...(line?.minimums.map(
            (m) => amount(m.minimum) + "+ " + floorLabels[m.stat],
          ) ?? []),
          ...thresholds,
          line?.top && "Through rank " + line.top + " including ties",
        ]
          .filter(Boolean)
          .join(" · ")
      : undefined;
  const checked = new Set<string>(tests.map((t) => t.column));
  // If the ordering measure is itself a milestone, keep the other milestones
  // together. Otherwise the columns used just to qualify belong in the table.
  const support =
    qualified && !checked.has(line.rank_by!) ? checked : new Set<string>();
  const time = tests.some(
    (t) => t.column === "total_minutes" || t.column === "avg_minutes",
  );
  const notes = result.notes.flatMap((n) => {
    if (average && n === defaultUnit) return [];
    if (
      sample &&
      ((role && roleNotes.has(n)) || (rookie && rookieNotes.has(n)))
    )
      return [];
    if (qualified && qualificationNote(n)) return [];
    if (
      time &&
      n ===
        "Historical player minutes use reported box precision unless a more precise clock is verified. Unverified rounded zeros cannot supply playing time."
    )
      return [];
    const unknown =
      time &&
      /^Minutes played (?:· total|per game) unavailable for (\d+) groups?\.$/.exec(
        n,
      );
    if (unknown)
      return [
        "Exact minutes unavailable for " +
          unknown[1] +
          " " +
          who +
          (unknown[1] === "1" ? "" : "s") +
          ".",
      ];
    return [n];
  });
  return {
    absence,
    support,
    scope,
    notes,
    noMinimum:
      average &&
      q.minimum === 1 &&
      !q.min_attempts &&
      !line?.minimums.length &&
      tests.every((t) => t.column.startsWith("avg_")),
    role,
    rookie,
    noun:
      role === "bench"
        ? "bench appearance"
        : role === "starter"
          ? "start"
          : "game",
  };
}

// Board receives league, filtered and role rankings. An unfamiliar filter
// changes the qualifying field, not the meaning of rank 1. Keep the actual
// filter order in the adjoining scope, even when it cannot fit the sentence.
export function boardLeader(
  result: GameResult,
  column: Column,
  sample?: ReturnType<typeof rankedSample>,
) {
  const q = result.request,
    lead = result.rows.find((x) => x.rank === 1);
  if (
    !lead ||
    !q.rank ||
    result.context_only ||
    result.drill != null ||
    q.analysis?.within.length ||
    !Number.isFinite(column.get(lead))
  )
    return;
  const { position, certain, tied, tiesCertain } = placement(result, lead);
  if (
    position !== 1 ||
    !certain ||
    !tiesCertain ||
    lead.evidence?.uncertain_measures.length
  )
    return;
  const team = q.subject === "team";
  const who =
    team && lead.team_name
      ? clubName(lead.team_name).replace(/^the /, "The ")
      : surname(lead.player_name ?? undefined);
  if (!who) return;
  const label = column.title === "W–L" ? "win percentage" : column.title;
  const group = team ? "team" : "player";
  const field =
    sample?.role === "bench"
      ? "players off the bench"
      : sample?.role === "starter"
        ? "starters"
        : sample?.rookie
          ? "rookies"
          : "qualifying " + group + "s";
  const score = column.show(lead);
  const shotType = shot[column.metric];
  if (tied > 1) {
    if (shotType && (column.fraction || column.percent))
      return "The leaders each shot " + score + " " + shotType + ".";
    if (column.title === "W–L")
      return "The leaders finished with the same win percentage.";
    return "The leaders each finished with " + score + " " + label + ".";
  }
  if (sample?.absence) return who + sample.absence.claim;
  const high = q.rank === "desc";
  const best = high ? "highest" : "lowest",
    most = high ? "most" : "fewest";
  const metric = metricLabels[column.metric as Metric]?.toLowerCase();
  const total =
    column.key.startsWith("total_") ||
    (!q.analysis && q.calculation === "total");
  const average =
    column.key.startsWith("avg_") ||
    (!q.analysis && q.calculation === "average");
  if (metric && total) {
    const league =
      result.complete === true &&
      q.group_by === (q.subject ?? "player") &&
      !q.steps.length &&
      !q.player_ids?.length &&
      !q.team_ids?.length &&
      !q.opponent_ids?.length &&
      !q.game_ids?.length &&
      !q.min_attempts &&
      !q.matchup &&
      !q.period &&
      !q.sequence &&
      !q.court_minutes &&
      q.minimum === 1 &&
      !q.analysis?.having.length &&
      !q.analysis?.minimums.length;
    if (league && high && column.metric !== "plus_minus") {
      const shots = shootingPhrase(
        column.metric,
        "an NBA-high " + score,
        "total",
      );
      if (shots) return who + shots.verb + shots.figure + ".";
      return who + " led the NBA with " + score + " " + metric + ".";
    }
    return (
      who +
      " " +
      (column.metric === "pts" ? "scored" : "had") +
      " the " +
      most +
      " " +
      metric +
      " among " +
      (league ? "all " + group + "s" : field) +
      "."
    );
  }
  if (
    metric &&
    average &&
    !column.fraction &&
    !column.percent &&
    column.metric !== "plus_minus"
  ) {
    return high
      ? who + " led " + field + " with " + score + " " + metric + " per game."
      : who +
          " averaged the fewest " +
          metric +
          " per game among " +
          field +
          ".";
  }
  if (shotType && (column.fraction || column.percent))
    return (
      who +
      " shot " +
      score +
      " " +
      shotType +
      ", the " +
      best +
      " percentage among " +
      field +
      "."
    );
  const rate =
    (
      {
        ts_pct: "true shooting percentage",
        efg_pct: "effective field goal percentage",
      } as Record<string, string>
    )[column.metric] ?? label;
  return who + " had the " + best + " " + rate + " among " + field + ".";
}
