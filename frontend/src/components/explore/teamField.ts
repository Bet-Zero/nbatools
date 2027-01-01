import { scoreField, fullScore, restField } from "../../lib/scoreField";
import { sampleUnit } from "./split";
import { periodName, periodPhrase } from "./gameScope";
import type { PeriodScope } from "../../api/study";
import type { Reading } from "./answerMeasures";
import type { Basis, DisplayGap } from "../../lib/quantities";

type TeamMeasure = { metric: string; basis: Basis };
export const teamOwner = (name: string, team: boolean) =>
  team ? name : name + "’s team";

// A quarter or half comparison is between two sets of period scores.
// The player's appearances select the sample but the club owns the score.
export function periodScoreDifference(
  { metric, basis }: TeamMeasure,
  who: string,
  team: boolean,
  now: PeriodScope | null | undefined,
  base: PeriodScope | null | undefined,
  change: DisplayGap,
) {
  if (
    basis !== "average" ||
    !change.delta ||
    !now ||
    !base ||
    now === "quarters" ||
    now === "halves" ||
    base === "quarters" ||
    base === "halves"
  )
    return;
  const owner = teamOwner(who, team),
    higher = change.delta > 0;
  const points =
    change.magnitude + (Math.abs(change.delta) === 1 ? " point" : " points");
  const scope = periodPhrase(now) + " than" + periodPhrase(base) + ".";
  if (metric === "margin")
    return (
      owner +
      " had an average scoring margin " +
      points +
      (higher ? " higher" : " lower") +
      scope
    );
  if (metric === "team_pts" || metric === "opp_pts")
    return (
      owner +
      (metric === "opp_pts" ? " allowed " : " scored ") +
      change.magnitude +
      (higher ? " more" : " fewer") +
      (Math.abs(change.delta) === 1 ? " point" : " points") +
      " on average" +
      scope
    );
}

// The scope describes whose appearances qualified. Only a team can be
// the subject of a scoring margin or the points allowed in those games.
export function teamFieldLine(
  c: TeamMeasure,
  who: string,
  team: boolean,
  value: Pick<Reading, "text" | "raw"> | DisplayGap,
  period?: PeriodScope | null,
  games?: number,
  clubs?: string,
) {
  if (!scoreField(c.metric) || (c.basis !== "average" && c.basis !== "total"))
    return;
  const more = "magnitude" in value;
  const raw = more ? Math.abs(value.delta) : value.raw;
  if (raw == null || !Number.isFinite(raw)) return;
  const number = more ? value.magnitude : value.text;
  const average = c.basis === "average";
  const part =
    period && period !== "quarters" && period !== "halves"
      ? periodName[period] + " "
      : "";
  const owner =
    !team && clubs ? who + "’s teams (" + clubs + ")" : teamOwner(who, team);
  if (restField(c.metric)) {
    const edge = c.metric === "rest_advantage";
    const oneGame = games === 1;
    const day = Math.abs(raw) === 1 ? "day" : "days";
    const start = owner + (average && !oneGame ? " averaged" : " had");
    if (more && edge)
      return {
        start:
          owner +
          " had " +
          (average ? "an average" : "a total") +
          " rest advantage",
        emphasis: number + " " + day + " greater",
      };
    const amount = number.replace(/^[−-]/, "");
    const direction = edge || more ? (raw < 0 ? " fewer" : " more") : "";
    return {
      start: edge && raw === 0 ? owner + " had" : start,
      emphasis:
        edge && raw === 0
          ? "the same " +
            (average && !oneGame ? "average " : "") +
            "rest as " +
            (oneGame ? "the opponent" : "opponents")
          : amount +
            direction +
            " " +
            day +
            " of rest" +
            (edge ? " than " + (oneGame ? "the opponent" : "opponents") : ""),
    };
  }
  const pts = Math.abs(raw) === 1 ? "point" : "points";
  const full = fullScore(c.metric);
  const absolute = c.metric === "abs_margin" || c.metric === "final_abs_margin";
  const diff = absolute || c.metric === "margin" || c.metric === "final_margin";
  const figure =
    number + (more && !diff ? " more " : " ") + (diff ? "" : part) + pts;
  if (absolute && !average && games !== 1)
    return {
      start:
        owner +
        " had a combined " +
        (full ? "final " : part) +
        "scoring gap" +
        (more ? "" : " of"),
      emphasis: figure + (more ? " wider" : ""),
    };
  if (diff)
    return {
      start:
        owner +
        " had " +
        (average ? "an average " : "a ") +
        (full ? "final " : part) +
        (absolute
          ? "scoring gap"
          : average
            ? "scoring margin"
            : "point differential") +
        (more ? "" : " of"),
      emphasis: figure + (more ? (absolute ? " wider" : " higher") : ""),
    };
  if (full) {
    const own = c.metric === "game_pts";
    const verb =
      c.metric === "final_opp_pts"
        ? " allowed"
        : own && average
          ? " averaged"
          : " scored";
    return {
      start: (own ? who : owner) + verb,
      emphasis:
        number +
        (more ? " more " : " ") +
        pts +
        (average
          ? " per full game"
          : games === 1
            ? " in the full game"
            : " across full games"),
    };
  }
  const action =
    c.metric === "opp_pts"
      ? " allowed"
      : c.metric === "combined_pts"
        ? " and their opponents combined for"
        : " scored";
  return {
    start: owner + action,
    emphasis: figure + (average ? " per game" : ""),
  };
}
export function teamFieldRank(
  c: TeamMeasure,
  who: string,
  team: boolean,
  high: boolean,
  condition?: string,
  period?: PeriodScope | null,
  /** The complete wording when the condition is more than a result. */
  phrase = condition ? " in " + condition : "",
  players = "qualifying players",
) {
  if (!scoreField(c.metric) || (c.basis !== "average" && c.basis !== "total"))
    return;
  if (period === "quarters" || period === "halves") return;
  const part = fullScore(c.metric)
    ? "full-game "
    : period
      ? periodName[period] + " "
      : "";
  const avg = c.basis === "average";
  const owner = teamOwner(who, team);
  const when = phrase;
  const field = team ? "" : "Across " + players + ", ";
  const prefix = c.metric === "game_pts" ? who : field + owner;

  if (restField(c.metric)) {
    return (
      prefix +
      " had the " +
      (c.metric === "rest"
        ? (high ? "most" : "fewest") +
          " days of rest" +
          (avg ? " per game" : " in total")
        : (high ? "highest" : "lowest") +
          (avg ? " average" : " total") +
          " rest advantage over opponents") +
      when +
      "."
    );
  }
  if (c.metric.endsWith("margin") || c.metric === "combined_pts")
    return (
      prefix +
      " had the " +
      (high ? "highest " : "lowest ") +
      (avg ? "average " : "total ") +
      part +
      (c.metric === "combined_pts"
        ? "combined score"
        : c.metric.endsWith("abs_margin")
          ? "scoring gap"
          : "scoring margin") +
      when +
      "."
    );
  const count = condition && sampleUnit(1, condition);
  return (
    prefix +
    (c.metric === "opp_pts" || c.metric === "final_opp_pts"
      ? " allowed"
      : " scored") +
    " the " +
    (high ? "most" : "fewest") +
    " " +
    part +
    "points" +
    (avg ? " per " + (count || "game") + (count ? "" : when) : when) +
    "."
  );
}
