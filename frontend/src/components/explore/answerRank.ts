import { shortNames } from "./answerComparison";
import { minuteRate } from "../../lib/quantities";
import { groupedLeaders } from "./groupedLeaders";
import { firstClaim, rankedRange } from "./rankEvidence";
import {
  possibleAdditions,
  coveredOrderNote,
  exclusionSummary,
} from "./answerNotes";
import { countRanking } from "./countedOutcome";
import { changeRanking } from "./changeRank";
import { rankedRating } from "./seasonRating";
import { ratioEvidence, ratioPhrase } from "../../lib/creditRatio";
import { rankChart } from "./rankIntent";
import { rankedSequence } from "./sequenceRank";
import { performanceLabel } from "./performance";
import { tagged } from "../../api/notes";
import { finalCount } from "./outcome";
import { dateCredit } from "../../lib/studyGameField";
import { axisName, separateLeaders, rankedSplitStory } from "./rankInterval";
import { cutoffGroup, intervalDirection, rankedUnit } from "./rankIntent";
import { places } from "./rankOrder";
import { gameEnding, performanceBoard, supportingCredits } from "./rankEvent";
import { teamFieldRank, teamFieldLine } from "./teamField";
import { fullScore, teamField } from "../../lib/scoreField";
import { coveredRankNote, cutoffTies } from "./answerNotes";
import type { RankPopulation } from "./rankPopulation";
import { bounds } from "../../lib/studyDisplay";
import { verifiedSubtotal } from "./groupFinding";
import type { Facts, Sample } from "./answer";
import { shortDate, dateSpan } from "../../lib/displayDates";
import {
  amount,
  shotCounts,
  basketballNumber,
  doubleName,
  leadingPeer,
  plural,
  percentage,
  creditText,
} from "../../lib/resultDisplay";
import { qualifiedBeforeLimit } from "./rankPopulation";
import { gameMinimum, scopeParts } from "./answerScope";
import { sampleCount, sampleUnit, surname } from "./split";
import {
  clubName,
  conditionPhrase,
  datesPhrase,
  sampleParts,
  countedSample,
  searchedSeasons,
  periodPhrase,
} from "./gameScope";
import {
  nouns,
  distributionName,
  boxCount,
  shot,
  verifiedShots,
  attemptsLabel,
  withShotBasis,
  rateNames,
} from "./linePhrase";
import { leaderFinding, missedLeaderScope, rankNotices } from "./rankAnswer";

import { matchupStat } from "../../lib/search";
import { metricLabels, type Metric } from "../../api/search";

function placingUnit(c: Facts["measures"][number], s: Sample, unit: string) {
  const v = s.values[c.key];
  return finalCount(c)
    ? sampleUnit(v.range ? 0 : (v.raw ?? 0), c.label.toLowerCase())
    : unit;
}

function subjectName(a: Facts, x: Sample) {
  return a.subject === "player"
    ? (surname(x.name) ?? x.name)
    : /^[A-Z]{2,4}$/.test(x.name)
      ? x.name
      : clubName(x.name).replace(/^the /, "The ");
}

// A provisional ranking shows one verified figure, not an asserted
// runner-up. Keep the ordinary headline precision and expose the same
// two close readings as the table without assigning either a final place.
function closeRates(sorted: Sample[], c: Facts["measures"][number]) {
  if (c.basis !== "average" && c.basis !== "fraction") return;
  const [first, other] = sorted;
  if (!first || !other || !first.id || !other.id || first.id === other.id)
    return;
  for (const s of [first, other]) {
    const v = s.values[c.key];
    if (
      !s.name ||
      !leadingPeer(s.row, c.key) ||
      !v ||
      v.raw == null ||
      !Number.isFinite(v.raw) ||
      v.uncertain ||
      v.range ||
      v.missing ||
      v.noAttempts
    )
      return;
  }
  const a = first.values[c.key],
    b = other.values[c.key];
  const shown = (n: number) =>
    creditText(c.metric, n, basketballNumber(n, c.basis === "fraction"));
  const value = shown(a.raw!);
  if (
    a.text === value ||
    a.raw === b.raw ||
    a.text === b.text ||
    shown(b.raw!) !== value
  )
    return;
  const pair = [first, other];
  const names = shortNames(pair);
  return {
    value,
    // Keep the ordinary scale in the closed caption, distinguish a
    // rounding collision from a tie, and retain both readings on expansion.
    summary:
      (names[0] === names[1]
        ? "Two different verified rates round to "
        : names.join(" and ") +
          " have different verified rates. Both round to ") +
      value +
      ".",
    lines: pair.map(
      (s) => s.name + " · " + s.values[c.key].text + " " + c.label,
    ),
  };
}

export function rankedAnswer(a: Facts, pool: RankPopulation) {
  if (a.gameSamples?.tally) return countRanking(a);
  if (a.outputs?.changes) return changeRanking(a);
  if (a.purpose === "streak") return rankedSequence(a);
  if (a.rankingBy?.within.length) {
    const groups = groupedLeaders(a);
    if (groups) return groups;
  }
  if (a.measures[0]?.rating) return rankedRating(a);
  // Prefer individual first-place guarantees over a warning about
  // the order as a whole. Do this before density and page-size choices.
  if (
    !a.complete &&
    a.rows.some(({ row }) => {
      const e = row.evidence;
      return (
        e?.verified_rank === 1 &&
        (e.verified_tied ?? 0) > 1 &&
        e.ties_complete === false
      );
    })
  ) {
    const tied = boundedLeader(a);
    if (tied) return tied;
  }
  const cutoff = a.confirmed;
  const proof = places(a, pool);
  if (!proof) return !a.complete && !cutoff ? boundedLeader(a) : undefined;
  const {
    sorted,
    partial,
    game,
    event,
    parts,
    interval,
    tied,
    leaders,
    top,
    limit: requestedLimit,
    selected,
    title,
  } = proof;
  const section = parts ?? interval;
  const entry = event ?? section;
  const settled = cutoff ?? proof.confirmed;
  const {
    source: r,
    steps,
    subject,
    rank,
    measures: [c],
    floors,
    having,
  } = a;
  const q = a.scope!;
  // A page ending mid-tie may have a common value but no named lead.
  const [x = sorted[0]] = leaders,
    high = rank === "desc",
    team = subject === "team";
  const precision =
    partial && !entry && tied === 1 && x === sorted[0]
      ? closeRates(sorted, c)
      : undefined;
  const score = precision?.value ?? x.values[c.key].text;
  const margin =
    !event &&
    !interval &&
    c.metric === "margin" &&
    c.basis === "average" &&
    a.period
      ? (high ? "Highest" : "Lowest") + " average " + a.period + " margin"
      : undefined;
  const winning = a.rankingBy!.winning;
  const unit = margin
    ? "PTS"
    : c.outcome === "win_pct"
      ? a.period
        ? "final win rate"
        : "win rate"
      : rankedUnit(c);
  const counting = c.metric === "games";
  const results = finalCount(c);
  const labeledUnit = (s: Sample) => placingUnit(c, s, unit);
  const heading =
    (c.extreme
      ? ["Single-game " + c.extreme + "s · " + unit, event?.category]
          .filter(Boolean)
          .join(" · ")
      : undefined) ??
    event?.heading ??
    parts?.heading ??
    margin ??
    (interval
      ? "Single-" +
        interval.key +
        " " +
        (counting ? "games" : unit) +
        " rankings"
      : counting || results || winning
        ? title
        : !high
          ? "Lowest " + c.label
          : c.label + " rankings");
  const { role, rookie } = playerField(a);
  const minimum = gameMinimum(a, interval?.key);
  const dist = distributionName(c, a.period);
  const average = c.basis === "average";
  const sampleSensitive =
    average || !!c.quotient || !!dist || winning || c.basis === "percent";
  const { percentile } = proof;
  const shooting = a.shooting;
  const volume = (s: Sample) => {
    const v = s.values[c.key];
    if (c.quotient && v.inputs && !v.uncertain)
      return ratioEvidence(c.quotient, v.inputs[0]!, v.inputs[1]!, true);
    if (winning && s.record)
      return c.basis === "record"
        ? s.record.percent + " win rate"
        : s.record.value + " W–L";
    if (
      c.outcome === "win_pct" &&
      !supplements.some((m) => m.outcome === "wins")
    )
      return plural(v.inputs![0]!, "win");
    if (!shooting) return "";
    return shooting.inputs(s.row).basis;
  };
  const time = having.some(
    (m) => m.column === "total_minutes" || m.column === "avg_minutes",
  );
  // Keep the definition adjacent to a requested secondary credit. A
  // qualification or a primary turnover result still needs the full note.
  const supplements =
    !game &&
    ((leaders.length === 1 && tied === 1) ||
      (parts && !partial && !shooting && !winning))
      ? (shooting ? withShotBasis(x, a.measures) : a.measures)
          .slice(1)
          .filter(
            (m) =>
              !(percentile && m.key === "percentile") &&
              !(winning && x.record && finalCount(m)) &&
              (!m.derived || m.quotient) &&
              leaders.every(
                (l) =>
                  !l.values[m.key].uncertain && l.values[m.key].raw != null,
              ) &&
              !having.some((test) => test.column === m.key) &&
              m.metric !== "games",
          )
          .slice(0, 2)
      : [];
  const creditOnly =
    team &&
    c.metric !== "tov" &&
    a.notices.some((n) => tagged(r, n, "player_turnovers")) &&
    supplements.some((m) => m.metric === "tov") &&
    !a.steps.some((s) => "stat" in s || "op" in s);
  const supporting = (leader: Sample) =>
    supplements.map((m) => {
      const v = leader.values[m.key];
      const inputs =
        m.quotient && v.inputs
          ? " (" + v.inputs.join("/") + ")"
          : shot[m.metric] && verifiedShots(v.inputs, v.raw)
            ? " (" +
              shotCounts(m.metric, amount(v.inputs[0]), amount(v.inputs[1])) +
              ")"
            : "";
      const note = creditOnly && m.metric === "tov" ? " (players only)" : "";
      return (
        v.text +
        " " +
        (m.basis === "total" && parts && !m.derived
          ? rankedUnit(m) + " total"
          : m.label) +
        inputs +
        note
      );
    });
  const notices = rankNotices(r, a.notices, {
    average,
    qualified: !!having.length,
    role,
    rookie,
    time,
    who: subject,
  }).filter(
    (n) =>
      !(percentile && tagged(r, n, "percentile")) &&
      !(parts && "kind" in q && q.bands?.length && tagged(r, n, "bands")) &&
      !partial?.captionNotes?.includes(n) &&
      !(
        c.basis === "percent" &&
        tagged(r, n, "player_turnovers", "reported_team_clock")
      ) &&
      !(settled && coveredRankNote(r, n, settled.excluded)) &&
      !(settled && !top && !r.complete && tagged(r, n, "marked_values")) &&
      !(top && cutoffTies(n, r)) &&
      !(creditOnly && tagged(r, n, "player_turnovers")) &&
      n !== pool?.explained &&
      !tagged(r, n, "one_game") &&
      !(shooting && tagged(r, n, "no_attempt_floor")),
  );
  const noMinimum =
    !game &&
    sampleSensitive &&
    !parts?.rolling &&
    !minimum &&
    (!winning || !team || leaders.some((s) => s.games! < 5));
  const small =
    !game &&
    (sampleSensitive || !!shooting) &&
    leaders.some((s) => s.games! < 5);
  const averagedPeriod =
    a.period &&
    a.period !== "quarters" &&
    a.period !== "halves" &&
    !interval &&
    !game &&
    average &&
    !c.perMinutes &&
    !c.outcome &&
    !c.derived
      ? a.period
      : undefined;
  const activity =
    averagedPeriod &&
    !team &&
    r.notes.some((n) => tagged(r, n, "period_activity"));
  const direction =
    percentile && !high && "Lower values earn higher percentiles.";
  if (percentile?.method && "kind" in q && q.rank?.weight)
    notices.push(percentile.method);
  if (direction) notices.push(direction);
  const placement = partial?.placement;
  const warningFor = (table = false, card = false) =>
    [
      !table && small && "Small sample",
      noMinimum && "No minimum games set",
      shooting?.absence,
      activity &&
        "Only appearances with playing time or a credited play count.",
      pool?.note,
      settled?.warning,
      table
        ? partial?.fieldWarning
        : card && placement
          ? partial?.cardFieldWarning
          : partial?.warning,
    ]
      .filter(Boolean)
      .join(" · ");
  const warning = warningFor();
  if (tied === undefined)
    return separateLeaders(a, proof.partition, sorted, {
      warning,
      notices,
      volume,
      selected,
      unit,
    });
  const scope = scopeParts(
    a,
    event?.roster ? "rosterGame" : event ? "datedGame" : "all",
  );
  if (parts?.guide) scope.push(parts.guide);
  const absence = !("view" in r) ? missedLeaderScope(r) : undefined;
  const simple =
    steps.every((s) => "wl" in s || "venue" in s) &&
    steps.length > 0 &&
    sampleParts(steps, { identities: a.identities }, a.period);
  const noun =
    role === "bench"
      ? "bench appearances"
      : role === "starter"
        ? "starts"
        : simple
          ? simple.noun
          : "games";
  const subjectGames =
    absence &&
    absence.teamGames &&
    absence.teamGames >= x.games! &&
    x.ids?.length === x.games &&
    new Set(x.ids).size === x.games
      ? x.games + " of " + plural(absence.teamGames, "team game")
      : undefined;
  const only = leaders.length === 1 && tied === 1;
  const shortened =
    only &&
    !c.extreme &&
    !game &&
    !counting &&
    (role || simple) &&
    !a.period &&
    !a.groupedFloors &&
    !section;
  const simpleCondition = simple && simple.noun;
  const countCondition =
    (counting &&
      !game &&
      !section &&
      !a.groupedFloors &&
      a.steps.length &&
      sampleParts(a.steps, { identities: a.identities }, a.period, team)
        ?.tag) ||
    undefined;
  const conditions =
    absence && only
      ? [scope[0], absence.condition]
      : shortened || countCondition
        ? scopeParts(a, "briefRank")
        : scope;
  const category =
    section?.unit ?? (game ? (team ? "team game" : "performance") : undefined);
  const population =
    !top && !pool?.note && !percentile && (!settled || a.complete)
      ? plural(r.group_count, category ?? subject)
      : "";
  const boundary =
    requestedLimit &&
    cutoffGroup(a, sorted, category ?? subject, partial?.confirmed);
  // A verified leader's possible rank can extend beyond the requested
  // cutoff. Keep the list boundary distinct from the player's range.
  const limit =
    boundary ||
    (placement && requestedLimit
      ? "Table · " + requestedLimit
      : requestedLimit);
  const extra = boundary
    ? undefined
    : partial
      ? top && sorted.length > top && (game || leaders.length !== sorted.length)
        ? plural(
            sorted.length,
            game ? "verified performance" : "listed " + subject,
          )
        : undefined
      : (!a.whole || parts) && tied > 1 && tied === r.group_count
        ? undefined
        : top &&
            a.rankingBy?.includeTies &&
            a.whole &&
            sorted.length > top &&
            sorted.at(-1)!.row.rank! <= top &&
            sorted.at(-1)!.row.tied! > 1
          ? plural(sorted.length, category ?? subject) + " in ranking"
          : limit && "extra_ties" in r && r.extra_ties
            ? plural(r.extra_ties, "extra row") + " for ties"
            : undefined;
  const qualified = qualifiedBeforeLimit(a, category);
  const size =
    averagedPeriod && population
      ? population
      : percentile
        ? plural(percentile.size, subject) + " ranked"
        : margin && population
          ? population
          : qualified;
  const field = [selected, size, limit, extra].filter(Boolean).join(" · ");
  const highlighted = rankScope(
    conditions,
    !!partial && !game && !absence && !countCondition,
  );
  const context = [...highlighted.below, field].filter(Boolean).join(" · ");
  // A table can start on any row after a sort or selection. Per-player
  // ranges, events and small samples stay with their own rows.
  const caption = (table = false) =>
    [
      heading,
      percentile &&
        (top
          ? "Percentiles before the cutoff"
          : "Percentiles across all ranked " + subject + "s"),
      percentile?.method,
      direction,
      ...scope,
      ...(table ? [selected, size, limit] : [field]),
      !table && partial && only && event?.get(x).label,
      !table && partial?.confirmed && "First place confirmed",
      table ? warningFor(true) : warning,
      creditOnly && "Turnovers charged to players only",
    ]
      .filter(Boolean)
      .join(" · ");
  const date =
    x.dates &&
    (subjectGames
      ? "Player appearances · "
      : "Games for " + (team ? clubName(x.name) : subjectName(a, x)) + " · ") +
      dateSpan(...x.dates);
  const extreme =
    c.extreme &&
    ((c.extreme === "high") === high
      ? "Single-game " + c.extreme
      : (high ? "Highest" : "Lowest") + " single-game " + c.extreme);
  const periodTitle =
    averagedPeriod &&
    !margin &&
    (high ? "Highest" : "Lowest") + " " + averagedPeriod + " average";
  const tag = extreme
    ? [
        extreme,
        partial
          ? partial.confirmed
            ? "First place confirmed"
            : "Verified games only"
          : tied > 1
            ? plural(tied, "tied " + subject)
            : "#1",
      ].join(" · ")
    : partial
      ? [
          partial.confirmed
            ? "First place confirmed"
            : (high ? "Highest" : "Lowest") +
              (game ? " verified" : " in verified games"),
          game
            ? partial.confirmed
              ? (high ? "Highest " : "Lowest ") +
                (a.period ? a.period + " game" : "single game")
              : a.period || "Single game"
            : tied > 1 && tied + " tied for first",
        ]
          .filter(Boolean)
          .join(" · ")
      : (event?.tag ??
        (parts
          ? (tied > 1 ? tied + " tied for first · " : "#1 · ") + parts.heading
          : interval
            ? (tied > 1 ? tied + " tied · " : "#1 · ") +
              intervalDirection(c, a.rankingBy!.order, interval.key)
            : tied > 1
              ? tied + " tied for first · " + (periodTitle ?? margin ?? title)
              : periodTitle || margin
                ? "#1 · " + (periodTitle || margin)
                : "#1 · " +
                  (counting ? title : high ? population || title : title)));
  const credits = event && only ? supportingCredits(a, x) : "";
  const entries = leaders.slice(0, 3).map((s) => ({
    x: s,
    unit:
      ((shooting && (tied > 1 || !high || !population)) ||
        (c.outcome === "win_pct" && tied > 1 && !partial)) &&
      !game &&
      !interval
        ? ""
        : labeledUnit(s),
    value: s === x ? score : s.values[c.key].text,
    shortBasis:
      c.extreme && !game && s.performance?.matches === 1
        ? sampleCount(s.games!, noun)
        : undefined,
    basis: [
      event
        ? event.get(s).game
        : [
            section?.get(s).when,
            c.extreme && performanceLabel(s),
            s.values[c.key].intervals != null &&
              plural(s.values[c.key].intervals!, "interval"),
            !counting &&
              (subjectGames && only
                ? subjectGames
                : sampleCount(
                    s.games!,
                    "sample" in s.row &&
                      s.row.evidence?.sample_complete === false
                      ? "verified " + noun
                      : noun,
                  ) +
                  (activity ? " with " + averagedPeriod + " activity" : "")),
          ]
            .filter(Boolean)
            .join(" · "),
      time &&
        s.row.missing?.some(
          (m) => m === "total_minutes" || m === "avg_minutes",
        ) &&
        "Minutes cutoff met · Exact time unavailable",
      volume(s),
      percentile?.label(s),
      credits || supporting(s).join(" · "),
    ]
      .filter(Boolean)
      .join("\n"),
  }));
  const league =
    !interval &&
    !selected &&
    !a.steps.length &&
    !a.period &&
    !q.start_date &&
    !q.end_date &&
    !q.team_ids?.length &&
    !q.opponent_ids?.length &&
    !floors.length &&
    !having.length &&
    !minimum &&
    !("calculation" in q && q.min_attempts);
  const metric = metricLabels[c.metric as Metric]?.toLowerCase();
  const most = high ? "most" : "fewest";
  const terms = fieldTerms(a);
  const condition = conditionPhrase(a);
  const dates = datesPhrase(q);
  const chosen = a.ids.length ? " among the selected " + subject + "s" : "";
  const restriction = !absence && !section && rankRestriction(a);
  const withFilter =
    only &&
    !interval &&
    restriction &&
    metric &&
    !a.period &&
    c.metric !== "plus_minus" &&
    (average || c.basis === "total"
      ? scopedCredit(
          subjectName(a, x),
          metric,
          average,
          high,
          restriction,
        ).replace(/\.$/, chosen + ".")
      : shooting && shot[c.metric]
        ? subjectName(a, x) +
          " shot " +
          score +
          " " +
          shot[c.metric] +
          restriction.phrase +
          ", the " +
          (high ? "highest" : "lowest") +
          " percentage" +
          (chosen || " among qualifying " + subject + "s") +
          "."
        : undefined);
  const peers =
    !game &&
    !c.extreme &&
    !interval &&
    only &&
    selected &&
    sorted.length === a.rows.length &&
    sorted.length <= 3 &&
    sorted.every((s) => s.certain && !s.values[c.key].uncertain) &&
    !pool?.note
      ? new Intl.ListFormat("en").format(
          sorted
            .slice(1)
            .map(
              (s) =>
                s.name +
                " (" +
                s.values[c.key].text +
                (counting ? "" : " " + labeledUnit(s)) +
                ")",
            ),
        )
      : undefined;
  const tiedTeams =
    tied > 1 &&
    !game &&
    !a.period &&
    teamFieldLine(
      c,
      team ? "The tied teams" : "The leaders’ teams",
      true,
      x.values[c.key],
    );
  const summary = dateCredit(c.metric) ?? dist;
  const marked = x.performance;
  const periodCredit =
    averagedPeriod &&
    only &&
    !partial &&
    nouns[c.metric] &&
    !c.combination &&
    !teamField(c.metric) &&
    !peers;
  // One great game can be a player's own best or the league's. Say which.
  const record =
    league &&
    nouns[c.metric] &&
    // The lowest season high is a rank, never the fewest in any game.
    (!c.extreme || (c.extreme === "high") === high)
      ? ", the " +
        most +
        " by any " +
        subject +
        (partial && !partial.confirmed ? " in verified games" : "") +
        searchedSeasons(q)
      : "";
  const led =
    !game && !a.period && !c.perMinutes && !(interval && a.ids.length === 1)
      ? leaderFinding({
          who: subjectName(a, x),
          team,
          score,
          leader: c.label,
          basis: c.basis,
          metric: c.metric,
          combination: c.combination,
          high,
          tied,
          league: league && !partial,
          span: interval && {
            key:
              interval.key === "month"
                ? "month"
                : q.season_type === "Playoffs"
                  ? "postseason"
                  : "regular season",
            // A season is only the best of those searched.
            field:
              condition +
              (!dates
                ? searchedSeasons(q, interval.key === "season")
                : interval.key === "month"
                  ? " in the " + q.season_type.toLowerCase()
                  : "") +
              chosen,
            qualified:
              !!minimum ||
              !!floors.length ||
              !!having.length ||
              !!("calculation" in q && q.min_attempts),
          },
          selected: !!a.ids.length,
          condition: terms.condition,
          sample: { ...terms.sample, absence: absence || undefined },
        })
      : undefined;
  const teamRank =
    only &&
    teamFieldRank(
      c,
      subjectName(a, x),
      team,
      high,
      // A plain venue or result reads as "per road win".
      condition === " in " + simpleCondition && !chosen
        ? simpleCondition || undefined
        : undefined,
      a.period,
      condition.replace(/^ (?=off|as)/, " in games ") + (team ? chosen : ""),
      a.ids.length ? "the selected players" : undefined,
    );
  const described =
    !a.ids.length &&
    !!(
      c.combination ||
      shot[c.metric] ||
      rateNames[c.metric] ||
      c.metric === "plus_minus" ||
      (nouns[c.metric] && (average || c.basis === "total"))
    );
  const story = parts
    ? partial
      ? undefined
      : rankedSplitStory(a, leaders, tied, parts)
    : periodCredit && averagedPeriod
      ? subjectName(a, x) +
        (x.games === 1
          ? "’s average of " +
            score +
            " " +
            nouns[c.metric] +
            periodPhrase(averagedPeriod) +
            " came from just one game."
          : " averaged " +
            score +
            " " +
            nouns[c.metric] +
            periodPhrase(averagedPeriod) +
            " across " +
            sampleCount(x.games!, noun) +
            ".")
      : c.quotient && !partial && !interval && !event && only
        ? subjectName(a, x) +
          (c.quotient.share
            ? " scored " + score + " of the team’s points"
            : " had " + score + " " + ratioPhrase(c.quotient, score)) +
          ", the " +
          (high ? "highest" : "lowest") +
          (c.quotient.share ? " share" : " ratio") +
          (chosen || " among qualifying " + subject + "s") +
          condition +
          "."
        : c.extreme && only && marked && marked.matches === 1
          ? performanceSentence(
              a,
              x,
              score,
              {
                date: shortDate(marked.game_date),
                opponent: marked.opponent_team_abbr,
                result: marked.wl,
              },
              record,
            )
          : c.extreme
            ? undefined
            : partial && !game
              ? only
                ? (verifiedLine(
                    x,
                    score,
                    unit,
                    c,
                    high,
                    partial.confirmed,
                    condition,
                  ) ??
                  (partial.confirmed && !a.ids.length
                    ? teamRank || withFilter || (described ? led : undefined)
                    : undefined))
                : partial.confirmed &&
                    c.basis === "total" &&
                    x.values[c.key].raw === 0 &&
                    doubleName(c.metric)
                  ? plural(tied, subject) +
                    " recorded no " +
                    unit.toLowerCase() +
                    condition +
                    "."
                  : undefined
              : summary && !event && !interval && !peers
                ? (only
                    ? subjectName(a, x) + " had the "
                    : plural(tied, subject) + " tied for the ") +
                  (c.metric === "gap"
                    ? high
                      ? "longest"
                      : "shortest"
                    : high
                      ? "highest"
                      : "lowest") +
                  " " +
                  summary.phrase +
                  condition +
                  (only ? chosen || " among qualifying " + subject + "s" : "") +
                  "."
                : interval && tied > 1
                  ? undefined
                  : tiedTeams
                    ? tiedTeams.start + " " + tiedTeams.emphasis + "."
                    : peers
                      ? (counting || results
                          ? subjectName(a, x) +
                            " had the " +
                            most +
                            " " +
                            (results ? c.label.toLowerCase() : noun)
                          : subjectName(a, x) +
                            " had the " +
                            (high ? "highest " : "lowest ") +
                            c.label) +
                        (counting && !results && (simple || role)
                          ? dates
                          : condition) +
                        ", " +
                        (high ? "ahead of " : "compared with ") +
                        peers +
                        "."
                      : counting && only
                        ? subjectName(a, x) +
                          " had the " +
                          most +
                          " " +
                          (terms.sample?.role
                            ? noun
                            : (countedSample(a)?.phrase ??
                              "qualifying " + noun)) +
                          dates +
                          "."
                        : event && only
                          ? performanceSentence(
                              a,
                              x,
                              score,
                              event.get(x),
                              record,
                            )
                          : teamRank || withFilter || led;
  const second =
    !partial &&
    only &&
    sorted.find(
      (s) =>
        s.row.rank === 2 &&
        s.row.tied === 1 &&
        s.certain &&
        !s.values[c.key].uncertain,
    );
  const runner =
    second &&
    [
      second.name,
      section?.get(second).when,
      second.values[c.key].text + " " + labeledUnit(second),
      (shooting || winning) && volume(second),
      event
        ? event.get(second).game
        : !counting && sampleCount(second.games!, noun),
    ]
      .filter(Boolean)
      .join(" · ");
  return {
    heading,
    caption: [heading, ...scope, selected, limit].filter(Boolean).join(" · "),
    partial,
    precision,
    entries,
    entry,
    credits:
      event && only
        ? [event.get(x).attributesLine, credits].filter(Boolean).join(" · ")
        : credits,
    game,
    tag,
    tied,
    story,
    runner,
    warning,
    notices,
    context,
    field,
    condition:
      [event?.population ?? countCondition ?? highlighted.label, placement]
        .filter(Boolean)
        .join(" · ") || undefined,
    cardWarning: warningFor(false, true),
    tableCutoff:
      boundary &&
      !a.rankingBy?.includeTies &&
      top &&
      sorted.at(-1)!.row.tied! > 1
        ? "Table · " + field
        : field,
    classicContext: peers
      ? [...(highlighted.label ? highlighted.below : scope), size, limit, extra]
          .filter(Boolean)
          .join(" · ")
      : absence && only
        ? scope[0]
        : context,
    standalone: caption(),
    tableScope: caption(true),
    date,
    unit,
    chart:
      !partial && !proof.summary && r.complete
        ? rankChart(
            sorted,
            c.key,
            (s) =>
              s.name +
              (event
                ? " · " + event.get(s).game
                : section
                  ? " · " +
                    section.get(s).when +
                    (parts?.clock && s.games
                      ? " · " + plural(s.games, "game")
                      : "")
                  : ""),
          )
        : undefined,
  };
}
// Characterise the observed value without promoting it to a winner.
function verifiedLine(
  x: Sample,
  score: string,
  unit: string,
  { metric, perMinutes, combination }: Facts["measures"][number],
  high: boolean,
  settled: boolean,
  condition = "",
) {
  const who = surname(x.name) ?? x.name;
  const part =
    condition +
    (settled
      ? ""
      : condition
        ? ", from verified games only"
        : " in verified games");
  const event = doubleName(metric);
  if (event) {
    const what = event + (score === "1" ? "" : "s");
    return (
      who +
      " recorded " +
      score +
      " " +
      what +
      condition +
      ", the " +
      (high ? "most" : "fewest") +
      (settled ? "" : " in verified games") +
      "."
    );
  }
  if (perMinutes && (combination || nouns[metric]))
    return (
      who +
      (high ? " averaged the most " : " averaged the fewest ") +
      (combination || nouns[metric]) +
      " " +
      minuteRate(perMinutes) +
      part +
      "."
    );
  if (metric === "usg_pct")
    return (
      who +
      " used an estimated " +
      score +
      " of his team’s possessions while on the floor" +
      condition +
      "."
    );
  if (!settled)
    return (
      who +
      " had the " +
      (high ? "highest" : "lowest") +
      " " +
      (rateNames[metric] ?? unit) +
      part +
      "."
    );
}

function playerField(a: Facts) {
  const [s] = a.steps;
  if (
    a.subject !== "player" ||
    a.steps.length !== 1 ||
    !("field" in s) ||
    s.side === "opponent"
  )
    return {};
  return {
    role: s.field === "role" ? s.value : undefined,
    rookie: s.field === "rookie" && s.value === "yes",
  };
}
// Role and rookie name the field itself when no club limits it too.
function fieldTerms(a: Facts) {
  const sample = playerField(a);
  const q = a.scope;
  if (
    !(sample.role || sample.rookie) ||
    q?.team_ids?.length ||
    q?.opponent_ids?.length
  )
    return { condition: conditionPhrase(a) };
  return { sample, condition: q ? datesPhrase(q) : "" };
}

function performanceSentence(
  a: Facts,
  x: Sample,
  score: string,
  {
    date,
    opponent,
    result,
  }: Pick<
    ReturnType<NonNullable<ReturnType<typeof performanceBoard>>["get"]>,
    "date" | "opponent" | "result"
  >,
  record = "",
) {
  const [c] = a.measures;
  if ((!c.extreme && c.basis !== "total") || c.derived) return;

  const detail = teamFieldLine(
    c,
    subjectName(a, x),
    a.subject === "team",
    x.values[c.key],
    undefined,
    1,
  );
  const box = boxCount(c.metric, x.values[c.key].raw);
  const unit = metricLabels[c.metric as Metric]?.toLowerCase();
  if (!detail && !box && (!unit || a.period)) return;
  const name = a.subject === "team" ? subjectName(a, x) : x.name;
  return (
    (detail
      ? [detail.start, detail.emphasis].join(" ")
      : box
        ? name + box.verb + box.figure
        : name +
          (c.metric === "plus_minus" ? " had a " : " had ") +
          score +
          " " +
          (x.values[c.key].raw === 1 && c.metric !== "plus_minus"
            ? unit!.replace(/s$/, "")
            : unit)) +
    gameEnding(
      date,
      opponent,
      result,
      fullScore(c.metric) ? undefined : a.period,
    ) +
    record +
    "."
  );
}

// Explain the field in the conclusion as well as the scope line. Only
// merge predicates when their order and subject survive as one phrase.
function rankRestriction(a: Facts, venue?: string) {
  const sample = countedSample(a);
  if (!sample) return;
  const { noun, suffix, phrase } = sample;
  const who = playerField(a);
  const field = !!(a.scope?.team_ids?.length || a.scope?.opponent_ids?.length);
  if (
    !venue &&
    ((!field && (who.role || who.rookie)) || (noun === "games" && !suffix))
  )
    return;
  const direct = !venue && suffix && !a.steps.length;
  const when = a.scope ? datesPhrase(a.scope) : "";
  const label = (venue ? venue + " " + phrase : phrase) + when;
  return {
    phrase: direct ? " " + suffix + when : " in " + label,
    opening: noun === "games" && !direct ? "In " + label + ", " : undefined,
  };
}

function scopedCredit(
  who: string,
  metric: string,
  average: boolean,
  high: boolean,
  scope: NonNullable<ReturnType<typeof rankRestriction>>,
  rival?: string,
) {
  const extent = rival
    ? high
      ? "more"
      : "fewer"
    : high
      ? "the most"
      : "the fewest";
  const claim =
    who +
    (average ? " averaged " : " had ") +
    extent +
    " " +
    metric +
    (rival ? " than " + rival : "");
  if (average && scope.opening) return scope.opening + claim + ".";
  return claim + (average && !rival ? " per game" : "") + scope.phrase + ".";
}

// Keep a short eligibility rule beside the score it limits. Long or
// nested selections keep their original order in the complete scope.
function rankScope(parts: (string | undefined)[], highlight: boolean) {
  const detail = parts.slice(1).join(" · ");
  return highlight && detail && detail.length <= 74
    ? { label: detail, below: parts.slice(0, 1) }
    : { label: undefined, below: parts };
}

function boundedLeader(a: Facts) {
  const claim = firstClaim(a);
  if (!claim) return;
  const {
    x,
    v,
    ev,
    c,
    secure,
    shared,
    games,
    entry,
    category,
    lower,
    verifiedTie,
  } = claim;
  const { source: r, rank, subject, scope: q, coverage } = a;
  const unit =
    c.outcome === "win_pct"
      ? "win rate"
      : c.basis === "total"
        ? matchupStat(c.metric)
        : rankedUnit(c);
  const entries = claim.credits
    .slice(0, 3)
    .map(
      ({
        x,
        v,
        ev,
        games,
        lower,
        category,
        volume: attempts,
        supporting,
        score,
        unsettled,
      }) => {
        const value = unsettled
          ? "Unsettled"
          : v.range
            ? rankedRange(c, v.range)
            : claim.record
              ? percentage("win_pct", v.raw)
              : v.text;
        const subtotal =
          !("view" in r) &&
          "sample" in x.row &&
          verifiedSubtotal(r, x.row, true);
        const volume = unsettled
          ? undefined
          : attempts
            ? c.outcome === "win_pct"
              ? undefined
              : bounds(attempts, "games", 0) + " possible attempts"
            : c.quotient && v.inputs
              ? ratioEvidence(c.quotient, v.inputs[0]!, v.inputs[1]!, true)
              : attemptsLabel(x, c);
        const exact = !("sample_complete" in ev) || ev.sample_complete;
        const moreWins =
          claim.record &&
          v.raw === 1 &&
          attempts &&
          lower != null &&
          attempts[0] === lower
            ? attempts[1] - lower
            : 0;
        const sample =
          moreWins > 0
            ? "Up to " + plural(moreWins, "more win") + " possible"
            : games
              ? bounds(games, "games", 0) + " possible games"
              : lower == null
                ? "Game count uncertain"
                : plural(lower, exact ? "game" : "verified game");
        const support = supporting.slice(0, 2).map((m) => {
          const w = x.values[m.key];
          const credit = w.range
            ? (v.range ? "" : "Possible ") + rankedRange(m, w.range)
            : w.text;
          const outcome =
            m.outcome === "win_pct"
              ? "win rate"
              : m.outcome === "wins" || m.outcome === "losses"
                ? m.outcome
                : rankedUnit(m);
          return credit + " " + outcome;
        });
        return {
          x,
          value,
          unit: placingUnit(c, x, unit),
          basis: [
            category,
            v.range && (support.length ? "Possible ranges" : "Possible range"),
            score,
            subtotal || sample,
            volume,
            // variableVolume has checked both endpoints against this exact
            // percentage. The attempts can vary while the rate cannot.
            attempts &&
              !moreWins &&
              v.raw === 1 &&
              (c.outcome === "win_pct"
                ? "Only wins could be added"
                : "All made"),
            ...support,
          ]
            .filter(Boolean)
            .join(" · "),
          wide: !!v.range || !!unsettled,
        };
      },
    );
  const scope = scopeParts(a);
  const absence = !("view" in r) ? missedLeaderScope(r) : undefined;
  const orderBy = a.rankingBy!;
  const by = entry?.dimension;
  const namedField =
    a.ids.length > 1
      ? new Intl.ListFormat("en").format(a.rows.map((x) => x.name))
      : undefined;
  const target =
    by === "month" || by === "season"
      ? intervalDirection(c, orderBy.order, by)
      : orderBy.title +
        (entry
          ? " by " + subject + " and " + axisName(a, entry.dimension)
          : "");
  const highlighted = rankScope(scope, true);
  const context = [
    target,
    namedField,
    ...(absence?.condition ? scope.slice(0, 1) : highlighted.below),
    !namedField && orderBy.limit,
  ]
    .filter(Boolean)
    .join(" · ");
  const name = subject === "player" ? x.name : subjectName(a, x);
  const label = metricLabels[c.metric as Metric]?.toLowerCase() ?? unit;
  const club =
    subject === "player" &&
    q?.team_ids?.length === 1 &&
    a.identities?.teams.find((t) => t.id === q.team_ids![0])?.name;
  const order =
    rank === "asc"
      ? " had the lowest total for "
      : " led" + (club ? " " + clubName(club) : "") + " in total ";
  const place = ev.rank_range;
  const language = c.quotient
    ? c.quotient.phrase
    : c.basis === "average"
      ? label + " per game"
      : (rateNames[c.metric] ??
        (c.basis === "fraction"
          ? metricLabels[c.metric as Metric]
              ?.replace(" %", " percentage")
              .toLowerCase()
          : undefined));
  const dimension = by;
  const categoryText = category
    ? dimension === "month" || dimension === "season"
      ? " in " + category
      : dimension === "venue"
        ? " in " +
          (x.groups.venue === "neutral"
            ? "neutral-site"
            : category.toLowerCase()) +
          " games"
        : " (" + category + ")"
    : "";
  const restriction =
    !absence &&
    (!category || dimension === "venue") &&
    rankRestriction(
      a,
      dimension === "venue"
        ? x.groups.venue === "neutral"
          ? "neutral-site"
          : category?.toLowerCase()
        : undefined,
    );
  const scoped =
    restriction &&
    secure &&
    !verifiedTie &&
    !claim.openScore &&
    label &&
    !c.derived &&
    c.metric !== "plus_minus" &&
    (c.basis === "average" || c.basis === "total")
      ? scopedCredit(
          subjectName(a, x),
          label,
          c.basis === "average",
          rank === "desc",
          restriction,
          namedField && a.rows.length === 2
            ? subjectName(a, a.rows.find((s) => s.id !== x.id)!)
            : undefined,
        ) + (v.range ? " The exact figure is uncertain." : "")
      : undefined;
  const leadersFixed =
    shared && verifiedTie && verifiedTie === claim.credits.length;
  const verifiedField =
    verifiedTie &&
    !claim.settledTie &&
    plural(verifiedTie, subject) + " tied for first in verified games";
  const preciseAverage =
    c.basis === "average" &&
    !category &&
    !v.range &&
    !v.uncertain &&
    !claim.openScore &&
    !verifiedTie
      ? secure
        ? leaderFinding({
            who: subjectName(a, x),
            team: subject === "team",
            score: v.text,
            leader: c.label,
            basis: c.basis,
            metric: c.metric,
            high: rank === "desc",
            tied: 1,
            league: false,
            selected: !!a.ids.length,
            ...fieldTerms(a),
            combination: c.combination,
          })
        : !shared &&
          verifiedLine(
            x,
            v.text,
            unit,
            c,
            rank === "desc",
            false,
            conditionPhrase(a),
          )
      : undefined;
  // A venue split already names the venue, and a named club already
  // leads the total sentence.
  const split = dimension === "venue";
  const others = conditionPhrase({
    ...a,
    steps: split ? a.steps.filter((s) => !("venue" in s)) : a.steps,
    scope:
      club && secure && c.basis === "total" && !category && rank === "desc"
        ? { ...q!, team_ids: undefined }
        : q,
  });
  const limits = split ? others.replace(/^ in games /, " ") : others;
  const venueFinding =
    scoped &&
    dimension === "venue" &&
    category &&
    !namedField &&
    (category === "Neutral" ? "Neutral-site" : category) +
      " games for " +
      name +
      " ranked " +
      (rank === "desc" ? "first" : "lowest") +
      " in " +
      label +
      (c.basis === "average" ? " per game" : " in total") +
      " across all venue splits" +
      limits +
      "." +
      (v.range ? " The exact figure is uncertain." : "");
  const positionFinding =
    dimension === "position" &&
    category &&
    subject === "player" &&
    !verifiedTie &&
    !claim.openScore &&
    !shared &&
    (!place || place[1] === 1)
      ? name +
        "’s games at " +
        category +
        " rank first among " +
        (secure ? "all" : "verified") +
        " player–position splits" +
        limits +
        "." +
        (secure
          ? v.range
            ? " The exact figure is uncertain."
            : ""
          : " The final order could change.")
      : undefined;
  const story =
    positionFinding ||
    venueFinding ||
    scoped ||
    preciseAverage ||
    (verifiedTie || claim.openScore
      ? undefined
      : secure
        ? c.basis === "total" && !category
          ? name +
            (absence ? absence.claim : order + label + limits + ".") +
            (v.range ? " Unresolved games can’t change the leader." : "")
          : name +
            " had the " +
            (rank === "asc" ? "lowest " : "highest ") +
            (language ?? unit) +
            categoryText +
            limits +
            "." +
            (v.range ? " The exact figure is uncertain." : "")
        : shared
          ? name +
            " can’t be overtaken" +
            categoryText +
            limits +
            ", but another " +
            subject +
            " could tie."
          : place && place[1] > 1
            ? lower != null && games && typeof games[1] === "number"
              ? "Up to " +
                plural(games[1] - lower, "more game") +
                " could qualify for " +
                name +
                "."
              : undefined
            : name +
              " ranks first in verified games" +
              categoryText +
              limits +
              ", but the final order could change.");
  const tag = claim.settledTie
    ? verifiedTie +
      " tied for first · Confirmed" +
      (verifiedTie && verifiedTie > entries.length
        ? " · " + entries.length + " shown"
        : "")
    : verifiedTie
      ? shared
        ? "First place secured" +
          (entries.length === 1
            ? " · May share the lead"
            : claim.credits.length > entries.length
              ? " · Examples"
              : "")
        : "Tied in verified games · Provisional"
      : secure
        ? "First place confirmed"
        : shared
          ? "First place secured · May share the lead"
          : place
            ? "First in verified games · Provisional rank " + place.join("–")
            : "First in verified games · Provisional";
  const exclusions = exclusionSummary(a);
  const average = c.basis === "average" || c.basis === "fraction" || c.quotient;
  const warningFor = (table = false) =>
    [
      table && (claim.settledTie ? tag : verifiedField),
      !verifiedField && "Partial coverage",
      !table &&
        average &&
        claim.credits.slice(0, 3).some((p) => p.lower != null && p.lower < 5) &&
        "Small sample",
      average && !gameMinimum(a) && "No minimum games set",
      a.shooting?.absence,
      exclusions?.text ??
        (coverage.excluded &&
          plural(coverage.excluded, "unresolved " + subject + "-game record") +
            " excluded"),
      claim.fixedResults
        ? "Ranks and ties confirmed. Game counts may change."
        : leadersFixed
          ? "Others could tie for first."
          : shared && verifiedTie
            ? "Who shares first may change."
            : claim.openScore
              ? "Qualification and positions can change."
              : coverage.rank === true
                ? "Ranks and ties confirmed. Some values may change."
                : secure
                  ? "Other ranks may change."
                  : "Ranks or ties may change.",
    ]
      .filter(Boolean)
      .join(" · ");
  const warning = warningFor();
  const notices = a.notices.filter(
    (n) =>
      !coveredOrderNote(r, n, coverage.excluded, coverage.additional) &&
      !exclusions?.lines.includes(n) &&
      !(
        claim.settledTie &&
        verifiedTie === r.group_count &&
        tagged(r, n, "cutoff_ties")
      ) &&
      !(a.shooting?.absence && tagged(r, n, "no_attempt_floor")) &&
      !(a.by.includes("position") && tagged(r, n, "roster")) &&
      !tagged(
        r,
        n,
        "marked_values",
        "verified_values",
        "changing_membership",
        "one_game",
        "sample_limit",
        "unknown_inputs",
      ),
  );
  const captionNotes = a.notices.filter((n) => !notices.includes(n));
  if (!verifiedField) captionNotes.push("Partial coverage");
  const extra = possibleAdditions(a);
  if (extra) notices.push(extra + ".");
  const heading = [target, namedField || orderBy.limit]
    .filter(Boolean)
    .join(" · ");
  return {
    heading,
    entries,
    entry,
    partial: { ...claim.partial, captionNotes },
    credits: "",
    game: false as const,
    tag,
    tied: entries.length === 1 ? 1 : undefined,
    story,
    runner: undefined,
    warning,
    notices,
    context,
    condition:
      [absence?.condition || highlighted.label, verifiedField]
        .filter(Boolean)
        .join(" · ") || undefined,
    classicContext: context,
    standalone: [heading, ...scope, tag, verifiedField, warning, ...notices]
      .filter(Boolean)
      .join(" · "),
    tableScope: [
      heading,
      ...scope,
      warningFor(true),
      ...notices.filter((n) => !a.notices.includes(n)),
    ].join(" · "),
    date: undefined,
    unit,
    chart: undefined,
  };
}
