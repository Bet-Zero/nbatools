import { seasonLabel } from "../../lib/displayDates";
import { playerName } from "../../lib/search";
import { tagged, annotation, type NoteSource } from "../../api/notes";
import type { Column } from "./boardColumns";
import { rateNames, shot, signedTerm } from "./linePhrase";
import { clubName, sampleParts, shootingPhrase } from "./gameScope";
import { credits } from "../../api/metricTerms";
import type { GameResult, Metric } from "../../api/search";
import { metricLabels } from "../../api/search";
import { perSubject, describeScope, groups } from "../../lib/search";
import {
  tiedCutoff,
  aggregateThreshold,
  floorLabels,
} from "../../lib/statLines";
import { amount, placement, ordinalLabel } from "../../lib/resultDisplay";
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
    !perSubject(q)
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
  const ranks =
    ordinalLabel(range[0]) +
    (range[1] === range[0] + 1 ? " or " : " to ") +
    ordinalLabel(range[1]);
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
    groups(q).join() !== who ||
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
  // A short rank can only voice the subject's own box credits and
  // uncomplicated venue/outcome filters. Keep ordered operations intact.
  if (
    q.steps.some(
      (s) =>
        !(
          "wl" in s ||
          "venue" in s ||
          ("stat" in s &&
            (!s.owner || s.owner === "subject") &&
            Object.hasOwn(credits, s.stat) &&
            ((s.min_value != null) !== (s.max_value != null) ||
              (s.min_value != null &&
                s.min_value === s.max_value &&
                !s.strict_min &&
                !s.strict_max)))
        ),
    )
  )
    return;
  const parts = sampleParts(q.steps, result);
  if (!parts) return;
  const filter = [parts.noun, parts.suffix].filter(Boolean).join(" ");
  const games = parts.stats.length ? "such games" : parts.noun;
  const floors = (plan?.minimums ?? []).map(
    (m) =>
      amount(m.minimum) +
      " " +
      (m.stat === "games" ? games : floorLabels[m.stat]),
  );
  if (q.minimum > 1) floors.push(amount(q.minimum) + " " + games);
  const scope = [
    seasonLabel(q),
    floors.length ? "Minimum " + floors.join(" and ") + " per " + who : "",
    plan?.top
      ? plan.top === 1
        ? tiedCutoff(plan.top)
        : (q.rank === "desc" ? "Top " : "Lowest ") +
          plan.top +
          " including ties"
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
  const what = q.calculation === "record" ? "win percentage" : unit;
  const natural =
    q.calculation === "average" && ["pts", "ast", "reb"].includes(q.metric)
      ? metricLabels[q.metric].toLowerCase()
      : undefined;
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
  return { summary, scope, games: parts.stats.length ? undefined : parts.noun };
}

// These are explanations of the method. Keep them in What counted and in
// the data export. Never suppress an unfamiliar note or an evidence warning.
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
    groups(q).join() !== "player" ||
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
  const missed = playerName(result.identities, step.player_id);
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
    period: seasonLabel(q),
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
    groups(q).join() !== who ||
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
          line?.top && tiedCutoff(line.top),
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
  const notes = rankNotices(result, result.notes, {
    average: !!average,
    role,
    rookie,
    qualified,
    time,
    who,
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

export function rankNotices(
  r: NoteSource,
  notes: string[],
  {
    average,
    role,
    rookie,
    qualified,
    time,
    who,
  }: {
    average: boolean;
    role?: string;
    rookie?: boolean;
    qualified: boolean;
    time: boolean;
    who: string;
  },
) {
  return notes.flatMap((n) => {
    if (average && tagged(r, n, "per_game_rank")) return [];
    if (role && tagged(r, n, "role_average", "role_total", "roles")) return [];
    if (rookie && tagged(r, n, "roster", "rookie", "prior_appearances"))
      return [];
    if (qualified && tagged(r, n, "qualifications")) return [];
    if (time && tagged(r, n, "player_clock")) return [];
    const info = annotation(r, n);
    if (
      time &&
      info?.code === "missing_input" &&
      info.count &&
      (info.key === "total_minutes" || info.key === "avg_minutes")
    )
      return [
        "Exact minutes unavailable for " +
          info.count +
          " " +
          who +
          (info.count === 1 ? "" : "s") +
          ".",
      ];
    return [n];
  });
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
  const league =
    result.complete === true &&
    groups(q).join() === (q.subject ?? "player") &&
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

  return leaderFinding({
    who,
    team,
    score: column.show(lead),
    leader: column.title,
    basis: column.basis,
    metric: column.metric,
    high: q.rank === "desc",
    tied,
    league,
    sample,
  });
}

export function leaderFinding({
  who,
  team,
  score,
  leader,
  basis,
  metric: key,
  high,
  tied,
  league,
  span,
  sample,
  combination,
  condition = "",
  selected,
}: {
  who: string;
  team: boolean;
  score: string;
  leader: string;
  basis: Column["basis"];
  metric: string;
  high: boolean;
  tied: number;
  league: boolean;
  span?: { key: string; field: string; qualified?: boolean };
  /** Every filter on the field, in words. */
  condition?: string;
  selected?: boolean;
  sample?: { role?: string; rookie?: boolean; absence?: { claim: string } };
  combination?: string;
}) {
  const period = span && (span.qualified ? "qualifying " : "") + span.key;
  const label =
    basis === "record" || key === "win_pct" ? "win percentage" : leader;
  if (basis === "count" && (key === "wins" || key === "losses")) {
    if (tied > 1) return;
    const role = sample?.role;
    return (
      who +
      (team ? " had" : " played in") +
      " the " +
      (high ? "most " : "fewest ") +
      key +
      (span
        ? " in a single " + period + span.field
        : role === "bench"
          ? " off the bench"
          : role === "starter"
            ? " as a starter"
            : "") +
      (span ? "" : condition) +
      "."
    );
  }
  const group = team ? "team" : "player";
  const field =
    sample?.role === "bench"
      ? "players off the bench"
      : sample?.role === "starter"
        ? "starters"
        : sample?.rookie
          ? "rookies"
          : (selected ? "the selected " : "qualifying ") + group + "s";
  const among =
    " among " +
    (league && basis === "total" ? "all " + group + "s" : field) +
    condition +
    ".";
  const rateMeasure = basis === "fraction" || basis === "percent";
  const shotType = shot[key];
  if (tied > 1) {
    if (shotType && rateMeasure)
      return "The leaders each shot " + score + " " + shotType + ".";
    if (basis === "record" || key === "win_pct") return;
    return "The leaders each finished with " + score + " " + label + ".";
  }
  if (sample?.absence) return who + sample.absence.claim;

  const best = high ? "highest" : "lowest",
    most = high ? "most" : "fewest";
  const metric = combination ?? metricLabels[key as Metric]?.toLowerCase();
  const total = basis === "total";
  const average = basis === "average";
  if (span && rateMeasure && shotType)
    return (
      who +
      " shot " +
      score +
      " " +
      shotType +
      ", the " +
      best +
      " percentage for a qualifying " +
      span.key +
      span.field +
      "."
    );
  if (span && metric && (average || total) && key !== "plus_minus") {
    return (
      who +
      (average ? " averaged" : " had") +
      " the " +
      most +
      " " +
      metric +
      (average ? " per game" : "") +
      " in a single " +
      period +
      span.field +
      "."
    );
  }
  if (metric && total && key !== "plus_minus") {
    if (league && high) {
      const shots = shootingPhrase(key, "an NBA-high " + score, "total");
      if (shots) return who + shots.verb + shots.figure + ".";
      return who + " led the NBA with " + score + " " + metric + ".";
    }
    return (
      who +
      " " +
      (key === "pts" ? "scored" : "had") +
      " the " +
      most +
      " " +
      metric +
      among
    );
  }
  if (metric && average && key !== "plus_minus") {
    return high
      ? who +
          " led " +
          field +
          " with " +
          score +
          " " +
          metric +
          " per game" +
          condition +
          "."
      : who + " averaged the fewest " + metric + " per game" + among;
  }
  if (shotType && rateMeasure)
    return (
      who +
      " shot " +
      score +
      " " +
      shotType +
      ", the " +
      best +
      " percentage" +
      among
    );
  const rate =
    rateNames[key] ??
    (key === "plus_minus" ? signedTerm({ metric: key, basis }) : undefined) ??
    label;
  return (
    who +
    " had the " +
    best +
    " " +
    rate +
    (span ? " in a single " + period + span.field + "." : among)
  );
}
