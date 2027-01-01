import { creditNoun } from "../../api/metricTerms";
import type { ClubSeries } from "../../lib/clubSeries";
import { roundingExample } from "../../lib/quantities";
import { studyTeam } from "../../lib/studyTeams";
import type { Facts, Sample } from "./answer";
import { studyPairGap } from "./answerComparison";
import {
  boxAverage,
  boxCount,
  nouns,
  differenceWords,
  shot,
} from "./linePhrase";
import { clubName } from "./gameScope";

const start = (phrase: string) => phrase.replace(/^the /, "The ");

function roleName(x: Sample) {
  return x.groups.role === "bench"
    ? "bench"
    : x.groups.role === "starter"
      ? "starters"
      : undefined;
}

// A club series has already proved how credits were combined inside a
// game. One row is a sample of games even when many players contributed.
export function clubFinding(
  x: Sample,
  series: ClubSeries,
  a: Facts,
  when: string,
  direct?: string,
) {
  const [c] = a.measures,
    v = x.values[c.key];
  if (
    v.noAttempts ||
    v.raw == null ||
    c.extreme ||
    series.tests ||
    a.measures.length !== 1
  )
    return;
  const name = clubName(x.name),
    defense = series.axis === "opponent";
  const group = series.role?.toLowerCase() ?? roleName(x);
  if (!defense && !group) return;
  const who = defense ? "Opponents" : start(name) + " " + group;
  if (shot[c.metric] && v.inputs)
    return (
      who +
      " shot " +
      v.text +
      " " +
      shot[c.metric] +
      (defense ? " against " + name : "") +
      when +
      "."
    );
  const avg = c.basis === "average";
  const phrase = avg ? boxAverage(c.metric, v.text) : boxCount(c.metric, v.raw);
  if (!phrase) return;
  const quantity =
    phrase.figure +
    (avg && !phrase.figure.endsWith("per game") ? " per game" : "");
  if (!defense) return who + phrase.verb + quantity + when + ".";
  // Attempts, turnovers and fouls belong to the other side, not the
  // defending club. These are observations, not claims of causation.
  if (
    [
      "pts",
      "ast",
      "reb",
      "oreb",
      "dreb",
      "stl",
      "blk",
      "fg3m",
      "fgm",
      "ftm",
    ].includes(c.metric)
  )
    return start(name) + " allowed " + quantity + (direct ?? when) + ".";
  return "Opponents" + phrase.verb + quantity + " against " + name + when + ".";
}

function pairNames(series: ClubSeries, a: Facts) {
  const { stage: t, source, axis, role } = series;
  const ids = source.team_ids;
  if (
    !ids ||
    new Set(ids).size !== ids.length ||
    t.rank ||
    series.tests ||
    a.measures.length !== 1
  )
    return;
  const other = t.by!.filter((k) => k !== axis);
  if (
    axis === "team" &&
    !role &&
    ids.length === 1 &&
    other.length === 1 &&
    other[0] === "role"
  ) {
    const names = a.operands.map((x) => x.id === ids[0] && roleName(x));
    if (names.includes("bench") && names.includes("starters"))
      return names.map((n) => "the " + n);
  }
  if (
    !other.length &&
    ids.length === 2 &&
    ids.every((id) => a.operands.some((x) => x.id === id))
  ) {
    const names = a.operands.map((x) => studyTeam(x.id!, source));
    if (names.every(Boolean) && names[0] !== names[1])
      return names.map((n) =>
        role ? "the " + n + " " + role.toLowerCase() : n!,
      );
  }
}

// Two rows alone do not define a comparison. Require both requested
// clubs, or the two roles for one club, with the same aggregation path.
export function clubContrast(series: ClubSeries, a: Facts, when: string) {
  const names = pairNames(series, a);
  if (!names) return;
  const c = a.measures[0];
  const gap = studyPairGap(a, c);
  if (!gap) return;
  const defense = series.axis === "opponent";
  if (!gap.delta) return "Both had the same " + c.label + when + ".";
  const i = gap.delta > 0 ? 0 : 1;
  const side = names[i],
    next = names[1 - i];
  const mag = gap.magnitude;
  const note = gap.rounding
    ? " " + (roundingExample(gap) ?? "The difference uses unrounded values.")
    : "";
  if (gap.rate && shot[c.metric]) {
    const phrase =
      " shot " +
      mag +
      " " +
      creditNoun("percentage points", Number(mag)) +
      " better " +
      shot[c.metric];
    return (
      (defense
        ? "Opponents" + phrase + " against " + side + " than against " + next
        : start(side) + phrase + " than " + next) +
      when +
      "." +
      note
    );
  }
  const words = differenceWords(c, mag, a.period);
  if (!words.ordinary || !words.noun) return;
  const figure = mag + " more " + words.noun + words.basis;
  const verb = words.average ? " averaged " : " had ";
  return (
    (defense
      ? "Opponents" +
        verb +
        figure +
        " against " +
        side +
        " than against " +
        next
      : start(side) + verb + figure + " than " + next) +
    when +
    "." +
    note
  );
}

// The scoring team is the opponent for an allowed statistic. Describe
// the game, preserving the distinction between a low and the lowest high.
export function performanceHeading(
  a: Facts,
  series: ClubSeries,
  byGame: boolean,
) {
  const [c] = a.measures,
    rank = series.stage.rank;
  if (
    a.measures.length !== 1 ||
    series.tests ||
    !rank ||
    (!c.extreme && (!byGame || c.basis !== "total"))
  )
    return;
  const noun = nouns[c.metric];
  const high = rank.order === "desc";
  if (!noun || (c.extreme && (c.extreme === "high") !== high)) return;
  const group =
    series.role === "Bench" ? "bench " : series.role ? "starter " : "";
  return (
    (high ? "Most " : "Fewest ") +
    group +
    noun +
    (series.axis === "opponent" ? " allowed" : "") +
    " in a game"
  );
}
