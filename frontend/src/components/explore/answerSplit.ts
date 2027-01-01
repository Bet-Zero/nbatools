import { sideOrder } from "../../lib/splitDifference";
import { creditNoun } from "../../api/metricTerms";
import { rangeCutoff } from "../../lib/displayDates";
import { validSubjects, distinctPresence } from "../../api/searchEvidence";
import { countMatches } from "./outcome";
import { featured } from "./answerMeasures";
import { sampleContrast } from "./sampleContrast";
import { dateCredit, dateDifference } from "../../lib/studyGameField";
import { contextPhrase } from "../../lib/gameContext";
import { teamFieldLine } from "./teamField";
import type { GameResult } from "../../api/search";
import { presenceLabel, teammateSplit } from "../../lib/groupDisplay";
import { isComplete } from "../../lib/collection";

import { periodResult, resultWord } from "./outcome";
import type { Measure } from "./answerMeasures";
import type { DisplayGap } from "../../lib/quantities";
import { metricLabel, splitPhrase } from "../../lib/search";
import type { Metric } from "../../api/search";
import { clubName, periodName, countedSample } from "./gameScope";
import { participant, surname, splitOutcome, resultFilter } from "./split";
import {
  spokenCredit,
  countedEvent,
  signedTerm,
  differenceWords,
  distributionName,
} from "./linePhrase";
import type { Facts, Sample } from "./answer";

const labels: Record<string, string> = {
  W: "Wins",
  L: "Losses",
  away: "Road",
  home: "Home",
  neutral: "Neutral",
  starter: "Starts",
  bench: "Off the bench",
};
export function splitLabels(a: Facts) {
  if (a.splitTeammate && !("view" in a.source))
    return {
      heading: splitPhrase(a.source.request) + " " + a.splitTeammate,
      caption: "Split",
    };
  if (a.purpose !== "split") return;
  if (a.dimension === "role")
    return { heading: "Starts and bench games", caption: "Role" };
  if (a.dimension === "outcome")
    return a.period
      ? { heading: "Full-game wins and losses", caption: "Final result" }
      : { heading: "Wins and losses", caption: "Result" };
  if (a.dimension === "venue") return { heading: "By venue", caption: "Venue" };
}
// State only which part of the requested breakdown qualifies. No result
// on the other side is different from zero or an observed tie.
export function missingSide(a: Facts) {
  if (a.ordered.length !== 1 || !a.complete || !a.whole) return;
  const g = a.ordered[0].groups;
  const axis =
    a.dimension ?? (a.reduction && a.by.find((key) => key !== a.subject));
  if (!axis || !sideOrder(axis)?.includes(String(g[axis]))) return;
  if (axis === "role")
    return g.role === "starter"
      ? "No qualifying bench appearances."
      : "No qualifying starts.";
  if (axis === "outcome")
    return g.outcome === "W" ? "No qualifying losses." : "No qualifying wins.";
  if (axis === "venue" && (g.venue === "home" || g.venue === "away")) {
    const match = countedSample(a);
    if (match && (match.suffix || match.noun !== "games"))
      return (
        (a.subject === "player"
          ? (surname(a.ordered[0].name) ?? a.ordered[0].name) +
            " had no qualifying "
          : "No ") +
        (g.venue === "home" ? "road" : "home") +
        " " +
        match.phrase +
        "."
      );
  }
  if (axis === "venue")
    return g.venue === "home"
      ? "No qualifying road games."
      : g.venue === "away"
        ? "No qualifying home games."
        : "Only neutral-site games qualified.";
}
/** One returned row does not establish an absent sample. Prove either
 * an exhaustive partition or a matching, explicitly empty complement. */
export function missingPresence(a: Facts) {
  const r = a.source;
  if (
    "view" in r ||
    !r.generation ||
    !r.complete ||
    !a.complete ||
    !a.whole ||
    a.ids.length !== 1 ||
    a.rows.length !== 1
  )
    return;
  const [x] = a.rows;
  if (
    !x.certain ||
    !x.games ||
    x.games < 1 ||
    !Number.isSafeInteger(x.games) ||
    r.qualified?.performances !== x.games ||
    x.id !== a.ids[0] ||
    (x.groups[a.subject] != null && x.groups[a.subject] !== x.id)
  )
    return;
  if (r.request.split_by_player) {
    if (a.comparable && !r.counterpart)
      return x.groups.presence === "with" ? "without" : "with";
    return;
  }
  const other = a.complement;
  if (other && !other.rows.length && other.qualified?.performances === 0)
    return participant(r.request)?.state === "without" ? "with" : "without";
}
// Keep a proved absence with every detached presentation of the
// requested comparison. This never interprets an unloaded page as zero.
export function omittedSample(a: Facts) {
  if (a.pregame) return a.pregame.text;
  if (a.absence) return a.absence.notice;
  if (a.reduction && !a.rank) return missingSide(a);
  if (a.purpose !== "split" && a.purpose !== "difference") return;
  if (a.dimension !== "presence") return missingSide(a);
  if (!a.splitTeammate || "view" in a.source) return;
  const side = missingPresence(a);
  if (side)
    return (
      "No qualifying " +
      splitOutcome(a.source.request) +
      " " +
      side +
      " " +
      a.splitTeammate +
      "."
    );
}

// A complete page of distinct, labelled with/without groups. An observed
// split may share the headline even when the population cannot be compared.
export function presenceGroups(r: GameResult) {
  const q = r.request;
  if (
    !teammateSplit(q) ||
    !isComplete(r) ||
    r.context_only ||
    r.drill != null ||
    q.rank ||
    q.limit ||
    q.sequence ||
    q.period ||
    q.matchup ||
    (q.basis && q.basis !== "game") ||
    r.counterpart ||
    (!["average", "total", "rate", "record"].includes(q.calculation) &&
      !(
        countsPresence(r) &&
        !q.split_difference &&
        !q.analysis &&
        !q.court_minutes &&
        (q.subject === "team" || q.split_by_player !== q.player_ids?.[0])
      )) ||
    !r.rows.length ||
    r.rows.length > 2 ||
    new Set(r.rows.map((x) => x.group?.presence)).size !== r.rows.length ||
    r.rows.some(
      (x) =>
        (q.subject === "team"
          ? x.team_id !== q.team_ids?.[0]
          : x.player_id !== q.player_ids?.[0]) ||
        x.evidence?.sample_complete === false ||
        !!x.evidence?.uncertain_measures.length ||
        (x.group?.presence !== "with" && x.group?.presence !== "without"),
    )
  )
    return false;
  return true;
}
// Pure counts carry no scoring line. Their evidence is the partition
// itself. Verify the counts and disjoint game references independently.
export function countsPresence(r: GameResult) {
  return ["count", "wins", "losses"].includes(r.request.calculation);
}
export function countPartition(
  r: GameResult,
  rows: Sample[],
  measures: Measure[],
) {
  const [m] = measures,
    wl = resultFilter(r.request);
  return (
    distinctPresence(r) &&
    validSubjects(r) &&
    measures.length === 1 &&
    m.basis === "count" &&
    rows.every((x) => {
      if (
        !("sample" in x.row) ||
        !x.games ||
        x.row.sample.games !== x.games ||
        (wl === "W" && x.row.sample.wins !== x.games) ||
        (wl === "L" && x.row.sample.losses !== x.games) ||
        !countMatches(x, m) ||
        x.values[m.key].uncertain ||
        !x.ids ||
        x.ids.length !== Math.min(100, x.games)
      )
        return false;
      return x.ids.every(Boolean) && new Set(x.ids).size === x.ids.length;
    })
  );
}
export function splitLabel(a: Facts, x: Sample) {
  if (a.dimension === "presence" && !("view" in a.source) && "sample" in x.row)
    return presenceLabel(x.row, a.source) ?? "Split unavailable";
  if (
    a.dimension === "outcome" &&
    (x.groups.outcome === "W" || x.groups.outcome === "L")
  ) {
    const word = resultWord(x.groups.outcome, a.period);
    return word[0].toUpperCase() + word.slice(1);
  }
  return labels[String(x.groups[a.dimension!])];
}

export const circumstance: Record<string, string> = {
  W: "in wins",
  L: "in losses",
  home: "at home",
  away: "on the road",
  neutral: "at neutral sites",
  starter: "as a starter",
  bench: "off the bench",
};
// Explain like quantities together. A non-directional split may use
// the first non-tied credit to choose the subject of the sentence.
// Neither the operand order nor any source delta changes.
export function splitContrast(a: Facts, gaps: Map<string, DisplayGap>) {
  const { dimension: d, period } = a;
  if (
    !d ||
    a.purpose !== "split" ||
    !a.comparable ||
    !a.whole ||
    a.operands.length !== 2 ||
    a.neutral ||
    gaps.size < 2 ||
    period === "quarters" ||
    period === "halves"
  )
    return;
  const fields = featured(a.measures, true);
  if (fields.some((x) => x.combination || x.outcome || !gaps.has(x.key)))
    return;
  const changes = fields.map((c) => ({
    metric: c.metric,
    basis: c.basis,
    gap: gaps.get(c.key)!,
    perMinutes: c.perMinutes,
  }));
  const front = changes.find((x) => x.gap.delta);
  const side = front && front.gap.delta < 0 ? 1 : 0;
  const x = a.operands[side];
  const who =
    a.subject === "team"
      ? clubName(x.name).replace(/^the /, "The ")
      : (surname(x.name) ?? x.name);
  let when = circumstance[String(x.groups[d])];
  if (d === "presence") {
    if (!a.splitTeammate) return;
    when = x.groups.presence + " " + a.splitTeammate;
  }
  if (period) {
    const clock =
      period === "OT"
        ? "overtime"
        : "the " + periodName[period].replace("-", " ");
    when =
      d === "outcome"
        ? "in " +
          clock +
          " of " +
          (x.groups.outcome === "W" ? "wins" : "losses")
        : "in " + clock + " " + when;
  }
  const text = sampleContrast(
    who,
    when,
    changes,
    period ? "" : " per game",
    side,
  );
  if (text) return { text, fields };
}

// A role, outcome or venue split compares ordinary quantities. A signed
// teammate difference has a different subject and must keep both operands.
export function splitSentence(a: Facts, c: Measure, g: DisplayGap) {
  const phrase = differenceSentence(a, c, g);
  if (!phrase) return;
  const q = a.scope;
  const restrictions = countedSample(a);
  const when =
    q?.end_season &&
    q.season !== q.end_season &&
    !rangeCutoff(q, a.coverage.cutoff)
      ? "from " +
        q.season.replace("-", "–") +
        " through " +
        q.end_season.replace("-", "–")
      : "";
  const filter =
    restrictions && (restrictions.suffix || restrictions.noun !== "games")
      ? "in " + restrictions.phrase
      : "";
  return {
    ...phrase,
    end: [phrase.end, filter, when].filter(Boolean).join(" "),
  };
}

function differenceSentence(a: Facts, c: Measure, g: DisplayGap) {
  const [first] = a.operands;
  const who =
    a.subject === "team"
      ? clubName(first.name).replace(/^the /, "The ")
      : (surname(first.name) ?? first.name);
  const label =
    c.basis === "record" || c.metric === "win_pct" ? "win percentage" : c.label;
  const context =
    signedTerm(c) ||
    distributionName(c, a.period)?.phrase ||
    dateCredit(c.metric)?.phrase ||
    (!a.period && contextPhrase(c.metric, c.basis, a.subject === "team"));
  const games = c.metric === "games" && c.basis === "count";
  const counted = c.metric === "wins" || c.metric === "losses";
  const periodCount = periodResult(c.metric);
  const event = countedEvent(c);
  if (!g.delta)
    return {
      start: who + " had",
      emphasis:
        "the same " +
        (event
          ? "number of " + event + "s"
          : periodCount
            ? "number of " + label
            : games || counted
              ? "number of " + c.metric
              : context || label),
      end: a.neutral ? "at home and on the road" : "in both samples",
    };
  const leader = a.operands[g.delta < 0 ? 1 : 0],
    other = a.operands[g.delta < 0 ? 0 : 1];
  const when =
    circumstance[String(leader.groups[a.dimension!])] +
    (!a.neutral
      ? ""
      : leader.groups.venue === "home"
        ? " than on the road"
        : " than at home");
  const score = teamFieldLine(c, who, a.subject === "team", g, a.period);
  if (score) return { ...score, end: when };
  const words = differenceWords(c, g.magnitude, a.period);
  const more = spokenCredit(g.magnitude) + " more ";
  if (periodCount)
    return { start: who + " had", emphasis: more + words.noun, end: when };
  if (counted && a.dimension === "outcome") return;
  if (games || counted) {
    if (a.dimension !== "outcome")
      return { start: who + " had", emphasis: more + words.noun, end: when };
    const unit =
      Math.abs(g.delta) === 1
        ? leader.groups.outcome === "W"
          ? "win"
          : "loss"
        : labels[String(leader.groups.outcome)].toLowerCase();
    return {
      start: who + (a.subject === "player" && a.period ? " played in" : " had"),
      emphasis: more + unit,
      end: "than " + labels[String(other.groups.outcome)].toLowerCase(),
    };
  }
  if (words.ordinary && (a.period || c.perMinutes || c.basis === "total")) {
    const front = words.average && a.period && a.dimension === "outcome";
    return {
      start:
        (front
          ? words.basis.trim().replace(/^in /, "In ") +
            ", " +
            who.replace(/^The /, "the ")
          : who) + (words.average ? " averaged" : " recorded"),
      emphasis: more + words.noun + (front ? "" : words.basis),
      end:
        when +
        (front
          ? " than in " + labels[String(other.groups.outcome)].toLowerCase()
          : ""),
    };
  }
  const stat =
    c.basis === "average" &&
    !a.period &&
    !c.perMinutes &&
    metricLabel(c.metric as Metric);
  if (
    !context &&
    stat &&
    c.metric !== "plus_minus" &&
    c.metric !== "game_score"
  )
    return {
      start: who + " averaged",
      emphasis:
        more +
        creditNoun(stat.toLowerCase(), Number(g.magnitude)) +
        " per game",
      end: when,
    };
  const whose = who + (who.endsWith("s") ? "’" : "’s");
  return {
    start: whose + " " + (context || label) + " was",
    emphasis:
      dateDifference(c.metric, g.magnitude) ??
      g.magnitude + (g.rate ? " percentage points" : "") + " higher",
    end: when,
  };
}
