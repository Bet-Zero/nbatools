import { selectedGames } from "./performance";
import { playerName } from "../../lib/search";
import { ratioPhrase } from "../../lib/creditRatio";
import { annotation, type NoteSource } from "../../api/notes";
import { distributionName } from "./linePhrase";
import {
  gameContext,
  contextLabel,
  contextPhrase,
} from "../../lib/gameContext";
import { teamFieldLine } from "./teamField";
import { teamField, restField } from "../../lib/scoreField";
import { minuteRate } from "../../lib/quantities";
import { appearanceScope } from "./outcome";
import type { DirectLine } from "./answerLine";
import { qualifications, scopeParts } from "./answerScope";
import { periods, type Metric } from "../../api/search";
import { metricLabels, type GameResult } from "../../api/search";
import {
  shotCounts,
  amount,
  creditText,
  plural,
  individualEvent,
} from "../../lib/resultDisplay";
import { attemptField, floorLabels } from "../../lib/statLines";
import { timeLabel } from "../../lib/groupDisplay";

import {
  clubName,
  dateCondition,
  dateSpan,
  describeSample,
  periodName,
  periodPhrase,
  shootingPhrase,
  thresholdActions,
  scoreFilter,
} from "./gameScope";
import {
  boxCount,
  combinedPhrase,
  shot,
  verifiedShots,
  signedTerm,
} from "./linePhrase";
import { competition, sampleCount, sampleUnit, surname } from "./split";

const list = new Intl.ListFormat("en");
const start = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

// The averages of the entering records belong to the player's teams.
// They are neither his W–L nor a pooled record over these appearances.
function contextStory(
  field: NonNullable<ReturnType<typeof gameContext>>,
  number: string,
  c: DirectLine["columns"][number],
  n: number,
  entitledClub: boolean,
  period?: string,
) {
  const key = field.key;
  if (key === "game_score") {
    const interval = period ? period + " " : "";
    return {
      verb:
        " had " +
        (c.basis === "total" ? "a total " : n === 1 ? "a " : "an average ") +
        interval +
        "Game Score of ",
      value: number,
    };
  }
  if (key === "off_rating" || key === "def_rating")
    return {
      verb: key === "off_rating" ? " scored " : " allowed ",
      value: number + " points per 100 possessions",
    };
  if (key === "pace")
    return {
      verb: " played at a pace of ",
      value: number + " possessions per 48 minutes",
    };
  if (key === "experience_years")
    return {
      verb: n === 1 ? " had " : " averaged ",
      value: number + " years of NBA experience",
    };
  const label = contextPhrase(key, c.basis, entitledClub) ?? field.title;
  const adj = n === 1 ? label.replace(/^average /, "") : label;
  return {
    verb: " had " + (/^[aeiou]/.test(adj) ? "an " : "a ") + adj + " of ",
    value: number,
  };
}

// Coverage dates describe the evidence, not the requested range or a
// player's debut. Links and saves need this even without an English note.
export function lineCoverage(
  q: Pick<GameResult["request"], "season" | "end_season">,
  s: { start_date?: string | null; end_date?: string | null },
  teams: string[],
  career: boolean,
  scoped = true,
  verifiedDebut = false,
) {
  const range =
    scoped && q.end_season && q.end_season !== q.season
      ? q.season.replace("-", "–") +
        " through " +
        q.end_season.replace("-", "–")
      : "";
  // Be especially clear when the sample reaches the database boundary.
  // Do not imply the first recorded box is the start of a playing career.
  const boundary =
    (career || range) &&
    (!s.start_date ||
      s.start_date < `${Number(q.season.slice(0, 4)) + 1}-07-01`);
  const years = dateSpan(s.start_date, s.end_date);
  const shorterRun =
    range &&
    q.end_season &&
    ((s.start_date &&
      s.start_date.slice(0, 4) > String(Number(q.season.slice(0, 4)) + 1)) ||
      (s.end_date && s.end_date.slice(0, 4) < q.end_season.slice(0, 4)));
  const sampleSpan =
    (shorterRun || career) &&
    s.start_date &&
    s.end_date &&
    s.start_date <= s.end_date
      ? s.start_date.slice(0, 7) === s.end_date.slice(0, 7)
        ? years
        : timeLabel("month", s.start_date.slice(0, 7)) +
          " to " +
          timeLabel("month", s.end_date.slice(0, 7))
      : "";
  const recorded = teams.length > 1;
  const coverage = (exactDates: boolean, spokenRange = false) =>
    range || career
      ? [
          recorded &&
            "For " +
              (teams.length === 2 ? list.format(teams) : teams.join(", ")),
          !exactDates && sampleSpan,
          // A late first match says nothing about whether earlier
          // seasons were played. Keep the league boundary explicit.
          career &&
            !boundary &&
            "League data since " + q.season.replace("-", "–"),
          !career && !spokenRange && (sampleSpan ? "Searched " + range : range),
          boundary &&
            !verifiedDebut &&
            (career || shorterRun || !s.start_date) &&
            "Earlier games excluded",
        ]
          .filter(Boolean)
          .join(" · ")
      : "";
  return { range, boundary, years, shorterRun, coverage };
}

// One box credit can be requested on two bases. Describe that credit
// once, only when the exact per-game value confirms the same sample.
function pairedTotal({ all, x }: DirectLine) {
  if (all.length !== 2 || !x.games || x.minuteBasis) return;
  const avg = all.find((m) => m.basis === "average");
  const total = all.find((m) => m.basis === "total");
  if (
    !avg ||
    !total ||
    total.raw == null ||
    avg.uncertain ||
    total.uncertain ||
    total.metric !== avg.metric ||
    total.key !== "total_" + total.metric ||
    avg.key !== "avg_" + avg.metric ||
    total.raw / x.games !== avg.raw
  )
    return;
  return boxCount(total.metric, total.raw);
}

// The same scope travels with the hero, even when a style shortens the prose.
// The visible log is deliberately not an input to the answer.
export function lineStory(input: DirectLine) {
  const {
    a,
    q,
    x,
    observed,
    columns,
    teams,
    outcomeRecord: record,
    asRecord,
    wins,
    clock,
  } = input;
  const result = a.source;
  const entered =
    "view" in result
      ? result.request.stages.length === 1 &&
        result.stages.length === 1 &&
        result.request.stages[0].name === result.view &&
        result.stages[0].name === result.view &&
        result.stages[0].kind === "games" &&
        result.stages[0].complete &&
        result.stages[0].membership_complete &&
        result.stages[0].keys.join() === a.subject
        ? result.stages[0].selection_count
        : undefined
      : result.selection_count;
  const n = x.games,
    row = x.row;
  const team = q.subject === "team";
  const scope = describeSample(
    q,
    x.name,
    n,
    {
      identities: a.identities,
      notes: a.notes ?? [],
      note_info: a.source.note_info,
      selection_count:
        a.whole &&
        !a.period &&
        a.complete &&
        a.generation &&
        !a.opened &&
        a.ids.length === 1 &&
        a.ids[0] === x.id &&
        a.by.join() === a.subject &&
        a.steps.filter((t) => "last" in t).length === 1
          ? entered
          : undefined,
    },
    clock,
  );
  const gameList = a.purpose === "list" && !q.period;
  const gamesOrder = gameList && scope?.selection ? scope.selection : undefined;
  const multi = !asRecord && columns.length > 1;
  const c = columns[0];
  const who = x.name;
  const number = asRecord ? record : c.text;
  const counting = !multi && c.metric === "games";
  const unknown =
    c.raw == null && (!gameList || c.key === "primary") && !asRecord;
  const made = shot[c.metric] && c.basis === "fraction";
  const shooting =
    (!q.period || c.basis === "fraction") &&
    !c.perMinutes &&
    shootingPhrase(
      c.metric,
      number,
      c.basis === "fraction"
        ? "rate"
        : c.basis === "total"
          ? "total"
          : "average",
    );
  const original = "view" in result ? undefined : result.request;
  const code = original && attemptField(original.metric);
  const dated =
    scope?.queryDates &&
    (!q.end_season || q.end_season === q.season) &&
    !scope.career &&
    (!q.period || a.purpose === "list")
      ? dateCondition(q)
      : "";
  const extra = [
    dated ? competition(q) : scope?.queryDates,
    selectedGames(a),
    ...(original && !original.analysis
      ? [
          original.minimum > 1 && "Minimum " + plural(original.minimum, "game"),
          original.min_attempts &&
            "Minimum " +
              amount(original.min_attempts) +
              " total " +
              (code ? floorLabels[code] : "attempts"),
        ]
      : qualifications(a)),
    ...a.unresolved,
  ]
    .filter(Boolean)
    .join(" · ");
  const basis = c.inputs ?? [];
  const shots =
    made &&
    basis[0] != null &&
    basis[1] != null &&
    (observed || c.raw == null || verifiedShots(basis, c.raw))
      ? shotCounts(c.metric, amount(basis[0]), amount(basis[1]))
      : "";
  let lead = "",
    value = "",
    end = "";
  const simple = scope && scope.before;
  const subject = start(scope?.who ?? (team ? clubName(who) : who));
  const label = (text: string) =>
    observed ? text.replace(/^([\d,]+) /, "$1 confirmed ") : text;
  const periodWindow =
    q.period &&
    !team &&
    scope?.limit &&
    !scope.filtered &&
    scope.before.noun === "games" &&
    q.period !== "OT" &&
    !counting
      ? q.period
      : undefined;
  const selectedClubs =
    q.team_ids?.length || q.steps.some((s) => "ids" in s && s.side === "team");
  const recorded =
    !team &&
    !selectedClubs &&
    teams.length > 1 &&
    (!q.end_season || q.end_season === q.season)
      ? " for " + list.format(teams)
      : "";
  // The hero already names a sole rate filter on the same stat.
  // Leave the sample size in the sentence without saying it twice.
  const step = q.steps[0];
  const rateTag =
    scope?.tag &&
    !scope.matchup &&
    !multi &&
    c.basis === "fraction" &&
    q.steps.length === 1 &&
    "stat" in step &&
    step.stat === c.metric &&
    (!step.owner || step.owner === "subject") &&
    !scope.limit;
  const sample = scope && !rateTag ? scope.games : plural(n, "qualifying game");
  const games =
    label(
      periodWindow
        ? sample.replace(
            periodWindow + " appearance",
            periodName[periodWindow] + " appearance",
          )
        : sample,
    ) + (!multi && teamField(c.metric) && !unknown ? "" : recorded);
  // A fixed save or link has the resolved range, even when the original
  // English coverage note isn't present. Never imply a player's debut.
  const { range, boundary, years, shorterRun, coverage } = lineCoverage(
    q,
    { start_date: x.dates?.[0], end_date: x.dates?.[1] },
    team || q.team_ids?.length === 1 ? [] : teams,
    !!scope?.career,
    !!scope,
    clock?.debut,
  );
  const period = range
    ? "in the " + q.season_type.toLowerCase()
    : dated || (scope?.when ?? "");
  const time = period ? " " + period + "." : ".";
  const seasonGames = plural(
    n,
    q.season_type === "Playoffs" ? "playoff game" : "regular-season game",
  );
  const rangeMatchup =
    range &&
    scope?.opponent &&
    !q.steps.length &&
    !q.team_ids?.length &&
    !observed &&
    !q.period
      ? " in " + seasonGames + " " + scope.matchup + "."
      : "";
  const within = rangeMatchup || " in " + games + time;
  const inPeriod =
    q.period && !periodWindow
      ? periodPhrase(q.period) + " across " + games + time
      : within;
  let facet = scope?.career
    ? [
        boundary ? "Data since " + q.season.replace("-", "–") : "Career search",
        scope.tag,
      ]
        .filter(Boolean)
        .join(" · ")
    : scope?.tag;

  // A named teammate is the sample restriction. Use the short name as
  // a cue when the sentence or sample supplies the full identity.
  const peers = q.steps.filter((s) => "player_id" in s);
  const peer = peers.length === 1 ? peers[0] : undefined;
  const name = peer && playerName(a.identities, peer.player_id);
  const teammate =
    name &&
    scope &&
    !scope.limit &&
    !scope.career &&
    !scope.matchup &&
    !q.period &&
    !a.unresolved.length &&
    peer &&
    peer.side !== "opponent" &&
    peer.state !== "missed" &&
    !peer.conditions?.length &&
    !peer.reason &&
    q.steps.every((s) => "wl" in s || "venue" in s || s === peer)
      ? [
          (peer.state === "without" ? "Without " : "With ") +
            (surname(name) === surname(who) ? name : surname(name)),
          scope.before.noun !== "games" && scope.before.noun,
        ]
          .filter(Boolean)
          .join(" · ")
      : undefined;
  let spokenRange = false;
  if (
    !team &&
    multi &&
    !teammate &&
    !gameList &&
    !range &&
    teams.length === 1 &&
    !q.team_ids?.length &&
    !scope?.matchup &&
    !scope?.limit
  )
    facet = [teams[0], facet].filter(Boolean).join(" · ");
  // A full calendar month is a useful label on its own. Keep partial
  // ranges explicit in the description, even if all games fell in one month.
  const appearances = appearanceScope(a);
  const periodTotals =
    q.period && a.purpose === "list" && c.basis === "average";
  if (q.period)
    facet = [
      periodTotals
        ? periods[q.period] + " totals"
        : (appearances ?? periods[q.period]),
      team && c.metric === "minutes" && "Combined player minutes",
      facet,
    ]
      .filter(Boolean)
      .join(" · ");
  if (dated.startsWith("during ") && q.start_date && !scope?.limit) {
    facet = [facet, timeLabel("month", q.start_date.slice(0, 7))]
      .filter(Boolean)
      .join(" · ");
  }
  // A player sample may span a trade. Use possessive team language only
  // with one verified club. A drill page cannot establish that fact.
  const competitor =
    !team && !selectedClubs && teams.length === 1
      ? subject + (subject.endsWith("s") ? "’ team" : "’s team")
      : subject;
  const event =
    !("view" in result) && "sample" in row && individualEvent(result, row);
  const won =
    !multi &&
    c.metric === "win_pct" &&
    c.basis === "fraction" &&
    !asRecord &&
    wins != null &&
    basis[0] === wins &&
    basis[1] === n &&
    c.raw === wins / n;
  const frequency = event && event.rate ? event.count : won ? wins : undefined;
  const outcome = q.steps.find((step) => "wl" in step);
  const line =
    !observed &&
    !gameList &&
    !asRecord &&
    !input.scaled &&
    combinedPhrase(n, columns);
  const paired =
    !observed && !q.period && !input.scaled && !line && !gameList && !asRecord
      ? pairedTotal(input)
      : undefined;
  // A team record can add context to a complete last-N sample, but
  // should not displace the requested scoring or box credit.
  const recentLine =
    multi &&
    !paired &&
    !line &&
    !unknown &&
    record &&
    scope?.limit === n &&
    q.steps.length === 1 &&
    !a.measures
      .map((m) => m.key)
      .some((k) => k === "wins" || k === "losses" || k === "win_pct");
  const contextStat =
    !multi &&
    !unknown &&
    !c.perMinutes &&
    contextLabel(c.metric, c.basis, q.period)
      ? gameContext(c.metric)
      : undefined;
  const score =
    !multi &&
    !unknown &&
    teamFieldLine(
      c,
      subject,
      team,
      c,
      periodWindow ? undefined : q.period,
      n,
      recorded ? list.format(teams) : undefined,
    );
  const distribution = !multi && distributionName(c, q.period, number);
  const signed = !multi && signedTerm(c);
  const performance =
    !observed &&
    n === 1 &&
    !q.period &&
    !c.perMinutes &&
    (c.basis === "average" ||
      (c.basis === "total" &&
        !!x.performance &&
        !(team && c.metric === "minutes")))
      ? boxCount(c.metric, c.raw)
      : paired;
  if (!multi && c.quotient && !unknown) {
    lead = subject + (c.quotient.share ? " scored " : " had ");
    value =
      c.text +
      " " +
      (c.quotient.share
        ? "of the team’s points"
        : ratioPhrase(c.quotient, c.text));
    end = within;
  } else if (
    (gameList &&
      !unknown &&
      c.basis !== "fraction" &&
      !contextStat &&
      !score) ||
    recentLine
  ) {
    // For an explicit box credit, give the full count behind the leading
    // per-game value. A generic game list still gets its team record.
    const total =
      "sample" in row &&
      gameList &&
      !observed &&
      original &&
      original.metric !== "pts" &&
      c.metric === original.metric &&
      row.sample.total === row.sample.totals?.[original.metric]
        ? row.sample.total
        : null;
    const credit = boxCount(c.metric, total);
    if (credit) {
      lead = subject + credit.verb;
      value = credit.figure;
      end = within;
    } else if (
      c.metric === "plus_minus" &&
      total != null &&
      Number.isSafeInteger(total)
    ) {
      lead = subject + " had a plus/minus of ";
      value = creditText(c.metric, total, amount(total));
      end = within;
    } else if (
      gameList &&
      outcome &&
      c.key === "avg_pts" &&
      Number.isFinite(c.raw)
    ) {
      // A 5–0 record tells a fan nothing about the last five wins.
      const scored = n === 1 && Number.isInteger(c.raw);
      lead = subject + (scored ? " scored " : " averaged ");
      value = scored ? plural(c.raw!, "point") : number + " points";
      end = within;
    } else if (record && !outcome) {
      const club =
        !team &&
        teams.length === 1 &&
        !q.team_ids?.length &&
        !scope?.matchup &&
        q.steps.length === 1 &&
        scope?.limit === n
          ? teams[0]
          : undefined;
      lead = (club ?? competitor) + " went ";
      value = record;
      end = club
        ? " in " +
          subject +
          (subject.endsWith("s") ? "’" : "’s") +
          " last " +
          plural(n, "game") +
          time
        : within;
    } else {
      lead = subject + " played ";
      value = games;
      end = time;
    }
  } else if (!multi && c.intervals === 0) {
    lead = subject + " has ";
    value = "no earlier selected game";
    end = " to compare with " + games + time;
  } else if (unknown) {
    const filtered =
      c.noAttempts &&
      !!scope &&
      !q.period &&
      q.steps.some(
        (s) =>
          "stat" in s &&
          s.stat === attemptField(c.metric) &&
          (!s.owner || s.owner === "subject") &&
          s.max_value === 0 &&
          !s.strict_max,
      );
    if (filtered) {
      lead = subject + " played ";
      value = games;
      end = time;
    } else {
      lead =
        subject +
        (c.noAttempts
          ? c.metric === "fta_rate"
            ? " had no field goal attempts"
            : " had no attempts"
          : (team ? " have" : " has") +
            " no verified " +
            (contextPhrase(c.metric, c.basis, team) ?? c.label));
      end = inPeriod;
    }
  } else if (frequency != null) {
    if (event) facet = [start(event.name), facet].filter(Boolean).join(" · ");
    lead = event
      ? subject + " recorded a " + event.name + " in "
      : competitor + " won ";
    value = amount(frequency) + " of " + games;
    end = time;
  } else if (event) {
    lead = subject + " recorded ";
    value = plural(event.count, event.name);
    end = within;
  } else if (counting) {
    const stats = q.steps.filter((step) => "stat" in step);
    // When the window comes first, leadIn already describes its full
    // scope. Only voice filters that apply to the selected games.
    const withinWindow =
      !!scope?.leadIn &&
      !scope.matchup &&
      !q.period &&
      q.steps.length === stats.length + 1 &&
      "last" in q.steps[0];
    if (
      outcome &&
      simple &&
      !scope.limit &&
      !q.period &&
      !simple.details.length &&
      (simple.decision || (team && !stats.length))
    ) {
      lead =
        subject +
        (!team ? " played in " : outcome.wl === "W" ? " won " : " lost ");
      value = label(
        sampleCount(
          n,
          team ? simple.noun.replace(/(wins|losses)$/, "games") : simple.noun,
        ),
      );
      end =
        (simple.decision ? " " + simple.decision : "") +
        (scope.matchup
          ? " " + scope.matchup
          : team && scope.opponent
            ? " against " + scope.opponent
            : recorded) +
        time;
    } else if (
      simple &&
      stats.length &&
      !simple.details.length &&
      (!scope.limit || withinWindow) &&
      stats.every((t) => !scoreFilter(t) && (!t.owner || t.owner === "subject"))
    ) {
      lead =
        subject +
        " " +
        thresholdActions(stats) +
        " in " +
        (q.period
          ? (q.period === "OT"
              ? "overtime"
              : "the " + periodName[q.period].replace("-", " ")) + " of "
          : "");
      const includeSeason = range && !observed && simple.noun === "games";
      spokenRange = !!includeSeason && !scope.career && !shorterRun;
      value = includeSeason
        ? seasonGames
        : amount(n) +
          (observed ? " confirmed " : " ") +
          (n === 1
            ? simple.noun
                .replace(/losses$/, "loss")
                .replace(/(win|game)s$/, "$1")
            : simple.noun);
      end =
        (scope.matchup ? " " + scope.matchup : "") +
        (spokenRange ? " from " + range + "." : includeSeason ? "." : time);
    } else {
      lead = subject + (team ? " played " : " appeared in ");
      value = games;
      end = time;
    }
  } else if (input.periods && q.period) {
    const { w, l, t } = input.periods;
    lead = competitor + " won ";
    value = amount(w) + ", lost " + amount(l) + " and tied " + amount(t);
    end = periodPhrase(q.period) + " across " + games + time;
  } else if (!multi && !asRecord && c.outcome && c.basis === "count") {
    const lost = c.outcome === "losses" || c.outcome === "period_losses";
    lead =
      competitor +
      (lost ? " lost " : c.outcome === "period_ties" ? " tied " : " won ");
    if (q.period && c.outcome.startsWith("period_"))
      lead +=
        (q.period === "OT"
          ? "in overtime"
          : "the " + periodName[q.period].replace("-", " ")) + " in ";
    value = number + " of " + games;
    end = time;
  } else if (asRecord || input.recordWithRate) {
    lead = competitor + " went ";
    value = record;
    end = within;
  } else if (input.scaled && input.x.minuteBasis) {
    lead = subject + " played ";
    value = input.x.minuteBasis;
    end = within;
  } else if (score) {
    lead = score.start + " ";
    value = score.emphasis;
    end =
      restField(c.metric) && !rangeMatchup ? " before " + games + time : within;
  } else if (signed) {
    lead =
      subject +
      (n === 1 && !c.perMinutes
        ? " had a plus/minus of "
        : " had " +
          (c.basis === "average" && !c.perMinutes ? "an " : "a ") +
          signed +
          " of ");
    value =
      c.raw != null && c.raw > 0 && !number.startsWith("+")
        ? "+" + number
        : number;
    end = inPeriod;
  } else if (distribution) {
    const { credit, plusMinus } = distribution;
    if (c.basis === "median") {
      lead =
        subject + " had a median " + (plusMinus ? credit + " " : "") + "of ";
      value = number + (plusMinus ? "" : " " + credit);
    } else {
      lead =
        subject +
        (subject.endsWith("s") ? "’ " : "’s ") +
        credit +
        " had a standard deviation of ";
      value = number;
    }
    end = within;
  } else if (!multi && c.metric === "age") {
    lead = subject + (n === 1 ? " was " : " had an average age of ");
    value = number + " years" + (n === 1 ? " old" : "");
    end = within;
  } else if (!multi && c.metric === "gap") {
    lead = subject + " had ";
    value =
      (c.intervals === 1 ? "a gap of " : "an average gap of ") +
      number +
      (c.raw === 1 ? " day" : " days");
    end =
      c.intervals === n - 1 && !("window" in q && q.window)
        ? " between " + games + time
        : within;
  } else if (contextStat?.key === "overtimes") {
    // A player needn't have taken the floor in OT. The count belongs
    // to the game and includes every overtime period, not just OT wins.
    const count = n === 1 || c.basis === "total";
    const owner = subject + (subject.endsWith("s") ? "’ " : "’s ");
    lead =
      owner +
      games.replace(/^(his|their) /, "") +
      (count || c.raw === 0 ? " included " : " averaged ");
    value =
      c.raw === 0
        ? "no overtime"
        : count
          ? plural(c.raw!, "overtime period")
          : number + " overtime periods per game";
    end = time;
  } else if (contextStat) {
    const credit = contextStory(
      contextStat,
      number,
      c,
      n,
      team || teams.length === 1,
      !periodWindow && q.period ? periodName[q.period] : undefined,
    );
    lead =
      ((contextStat.standing || contextStat.rank) && !team && teams.length === 1
        ? subject + (subject.endsWith("s") ? "’ team" : "’s team")
        : subject) + credit.verb;
    value = credit.value;
    end = within;
  } else if (performance && !line) {
    lead = subject + performance.verb;
    value = performance.figure;
    end = within;
  } else if (
    line ||
    (multi &&
      !q.period &&
      !observed &&
      c.key === "avg_pts" &&
      Number.isFinite(c.raw))
  ) {
    lead = subject + " " + (line ? line.verb : "averaged") + " ";
    value = line ? line.figure : number + " points";
    end = inPeriod;
  } else if (multi) {
    if (range && scope?.opponent && !q.steps.length && !q.team_ids?.length) {
      lead = who + " faced " + scope.opponent + " in ";
      value = plural(
        n,
        q.season_type === "Playoffs" ? "playoff game" : "regular-season game",
      );
      end = ".";
    } else {
      // The line already carries the requested measures. State what
      // connects the games, without reading every number back to the fan.
      lead =
        subject +
        (scope?.limit && !scope.filtered && n === scope.limit
          ? " played "
          : " played in ");
      value = games;
      end = time;
    }
  } else if (shooting) {
    lead = subject + shooting.verb;
    value = shooting.figure;
    end = inPeriod;
  } else if (made) {
    lead = subject + " shot ";
    value = number;
    end = " " + shot[c.metric] + inPeriod;
  } else if (
    team &&
    c.metric === "minutes" &&
    (c.basis === "average" || c.basis === "total")
  ) {
    lead = subject + (c.basis === "average" ? " averaged " : " totaled ");
    value = number + " combined player minutes";
    end = inPeriod;
  } else if (c.basis === "average" || c.basis === "total") {
    lead = subject + (c.basis === "average" ? " averaged " : " totaled ");
    const stat = metricLabels[c.metric as Metric];
    const quantity = [
      q.period && !periodWindow && periodName[q.period],
      c.combination ??
        (stat && !stat.includes("%") ? stat.toLowerCase() : c.label),
      c.perMinutes && minuteRate(c.perMinutes),
    ]
      .filter(Boolean)
      .join(" ");
    value = number + " " + quantity;
    end = within;
  } else {
    lead = subject + " posted ";
    value = number + " " + c.label;
    end = within;
  }
  const span =
    range || scope?.career
      ? q.season_type
      : dated
        ? start(dated.replace(/^(during|on) /, ""))
        : competition(q);
  const run = start(games.replace(/^(his|their) (?=last |first )/, ""));
  const selection = scope?.contextGames
    ? start(label(scope.contextGames))
    : run;
  // In a direct count the number of qualifying games is already the
  // headline. Keep any condition that isn't fully captured by its tag.
  const countShown =
    counting &&
    !observed &&
    scope &&
    !scope.limit &&
    (!scope.matchup || (scope.opponent && (team || !q.team_ids?.length))) &&
    c.raw === n &&
    !q.period &&
    !event &&
    !simple?.details.length &&
    q.steps.every((step) => "stat" in step || "wl" in step || "venue" in step);
  // An opponent takes over the tag. Venue alone fits beside it. With
  // thresholds or an outcome the unit carries the full game description.
  const against = countShown && scope.opponent && scope.before;
  const context = [
    frequency != null
      ? amount(frequency) + " of " + selection.replace(/^Last /, "the last ")
      : against
        ? start(list.format(against.stats))
        : !countShown && selection !== facet && selection,
    gameList && !outcome && record && record + " record",
    scope && (dated.startsWith("during ") && !scope.limit ? "" : span),
    scope?.contextGames && recorded.trim(),
  ]
    .filter(Boolean)
    .join(" · ");
  const fallback = !scope ? scopeParts(a).join(" · ") : "";
  // Use the same population and ordering in each chart mode. The
  // selection can itself supply the game count, but never replace the
  // clock interval for a schedule or calendar window.
  const window =
    scope?.limit &&
    !observed &&
    !q.period &&
    (!clock || clock.unit === "appearance") &&
    !input.all.some((v) => v.metric === "games");
  const plot =
    window && scope?.limit
      ? {
          recent: [
            gamesOrder ||
              scope.leadIn?.replace(/, $/, "") ||
              (clock
                ? clock.slots < clock.size && clock.label + " requested"
                : !scope.filtered &&
                  n < scope.limit &&
                  "Up to " + plural(scope.limit, "qualifying game")),
            run,
          ]
            .filter(Boolean)
            .join(" · "),
          context: [
            ...scopeParts(a, "season"),
            scope.queryDates,
            selectedGames(a),
            ...qualifications(a),
            ...a.unresolved,
          ]
            .filter(Boolean)
            .join(" · "),
        }
      : undefined;
  return {
    plot,
    listScope:
      gamesOrder ||
      (scope &&
      (scope.career || (scope.limit && n < scope.limit && !scope.filtered))
        ? facet
        : undefined),
    lead:
      scope?.leadIn && !gamesOrder
        ? scope.leadIn +
          (team
            ? lead.replace(/^The /, "the ")
            : lead.replace(subject, () => subject.replaceAll(" ", "\u00a0")))
        : lead,
    observed,
    value,
    end,
    condition: gamesOrder ?? teammate ?? facet,
    countUnit:
      against && (outcome || against.stats.length)
        ? sampleUnit(n, against.noun)
        : undefined,
    focus:
      scope?.career || event || q.period || gamesOrder
        ? undefined
        : (teammate ?? scope?.focus),
    coverage: (exactDates: boolean, classic: boolean) =>
      coverage(exactDates, classic && spokenRange),
    frequency:
      frequency == null
        ? undefined
        : won
          ? q.period
            ? "Final win %"
            : "win rate"
          : "of games",
    shots,
    overall: line && "overall" in line ? line.overall : undefined,
    record,
    years,
    limit: scope?.limit,
    extra: scope ? extra : "",
    fallback,
    context,
    fullScope: [run, span].filter(Boolean).join(" · "),
    career: scope?.career,
  };
}

// Keep franchise transitions visible when they can affect this sample.
// The full coverage notes remain in What counted for every result.
export function outsideFranchiseEra(
  r: NoteSource,
  note: string,
  start?: string | null,
) {
  const info = annotation(r, note);
  return !!(
    info?.code === "franchise_era" &&
    info.key &&
    start &&
    Number(start.slice(0, 4)) > Number(info.key.slice(0, 4)) + 1
  );
}
