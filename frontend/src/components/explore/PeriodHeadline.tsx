import SingleAnswer from "./SingleAnswer";
import { answerFor, type Answer } from "./answer";
import { metricLabels, periods, type GameResult } from "../../api/search";
import { describeScope } from "../../lib/search";
import {
  shotCounts,
  amount,
  displayUnit,
  plural,
  valueText,
} from "../../lib/resultDisplay";
import { rowArt } from "./artwork";
import { clubName, dateCondition, gameScope, periodName } from "./gameScope";
import { cardText } from "./cardText";
import { scopeParts } from "./answerScope";
import { shot } from "./linePhrase";
import { name } from "./boardColumns";
import { competition, sampleCount } from "./split";
import SingleHero from "./SingleHero";

export default function PeriodHeadline({
  result: r,
  answer = answerFor(r),
  style,
}: {
  result: GameResult;
  answer?: Answer;
  style: string;
}) {
  const {
    request: q,
    rows: [row],
  } = r;
  if (!q.period) return null;
  if (answer.single) return <SingleAnswer line={answer.single} style={style} />;
  const length = periodName[q.period],
    when = periods[q.period],
    s = row.sample,
    n = s.performances;
  const scope = gameScope(r),
    who = name(row);
  const stat = q.steps.find((s) => "stat" in s);
  const supported =
    stat &&
    (!stat.owner || stat.owner === "subject") &&
    scope?.before.stats.length === 1 &&
    !scope.before.details.length &&
    !scope.limit;
  const simple =
    scope &&
    !scope.career &&
    (!scope.queryDates || !q.end_season) &&
    !q.game_ids?.length &&
    !(q.subject === "team" && q.opponent_ids?.length) &&
    q.minimum <= 1 &&
    !q.min_attempts &&
    (!stat || (q.calculation === "count" && supported));
  const player =
    q.subject === "team" ? clubName(who).replace(/^the /, "The ") : who;
  // Verified logs use the shared single line. Unsettled credits can
  // never inherit a total from the remaining columns in the prefix.
  if (q.calculation === "games") {
    const missing = answer.gameSamples?.unavailablePeriod;
    if (!missing) return null;
    const key = metricLabels[missing];
    return (
      <>
        <SingleHero
          who={who}
          art={answer.rows[0].art}
          tag={when + " · " + key}
          readings={[{ value: amount(n), unit: n === 1 ? "game" : "games" }]}
        />
        <p className="matchSummary">
          {cardText(key + " is unavailable for the full sample.")}
        </p>
        <p className="note">{cardText(scopeParts(answer).join(" · "))}</p>
      </>
    );
  }
  const value = valueText(r, row);
  const metric = metricLabels[q.metric].toLowerCase();
  const rate = q.calculation === "rate",
    count = q.calculation === "count";
  const games = simple ? scope.games : plural(n, "qualifying game");
  const dates = simple && dateCondition(q);
  const sample = games + (simple ? " " + (dates || scope.when) : "");
  const during =
    length === "overtime"
      ? "in overtime"
      : "in the " + length.replace("-", " ");
  const provisional = answer.gameSamples?.bounds;
  const extra = describeScope(q, r.identities, true, false, "calendar");
  const short = simple && scope.limit && n < scope.limit && !scope.filtered;
  const detail = simple
    ? [
        short && scope.tag,
        style !== "Classic" && games.replace(/^(his|their) last /, "Last "),
        style !== "Classic" && dates && dates.replace(/^during /, ""),
        dates
          ? competition(q)
          : style !== "Classic" &&
            scope.when.replace(/^(?:during|of) the /, ""),
      ]
        .filter(Boolean)
        .join(" · ")
    : style === "Classic"
      ? extra
      : [plural(n, "game"), extra.replace(" · " + when, "")].join(" · ");
  if (provisional) {
    const { label, total, attempts } = provisional;
    const tag = rate
      ? when + " · " + displayUnit(r) + " range"
      : q.calculation === "average"
        ? metric + " per " + (q.period === "OT" ? "OT game" : when)
        : "Total " + length + " " + metric;
    const made =
      q.metric === "fg3_pct"
        ? "threes"
        : q.metric === "ft_pct"
          ? "free throws"
          : "shots";
    const claim = attempts
      ? player + " made " + amount(s.numerator) + " " + length + " " + made
      : total
        ? player +
          " had between " +
          amount(total[0]) +
          " and " +
          amount(total[1]) +
          " " +
          length +
          " " +
          metric
        : player +
          " posted a " +
          length +
          " " +
          metric.replace(/ %$/, " percentage") +
          " of " +
          label;
    const basis = attempts
      ? [
          style !== "Classic" && amount(s.numerator) + " made",
          attempts.map(amount).join("–") + " attempts",
        ]
          .filter(Boolean)
          .join(" · ")
      : total && q.calculation === "average" && style !== "Classic"
        ? total.map(amount).join("–") + " in total"
        : undefined;
    return (
      <>
        <SingleHero
          who={who}
          art={rowArt(row, q)}
          tag={tag}
          readings={[{ value: label, unit: "", wide: true }]}
          basis={basis}
        />
        {style === "Classic" && (
          <p className="matchSummary">
            {cardText(claim + " in " + sample + ".")}
          </p>
        )}
        {detail && <p className="note">{cardText(detail)}</p>}
      </>
    );
  }
  const sentence = count
    ? simple && supported
      ? player +
        (stat.stat === "pts"
          ? " scored "
          : stat.stat === "minutes"
            ? " played "
            : " had ") +
        scope.before.stats[0] +
        " " +
        during +
        " " +
        (length === "overtime" ? "across " : "of ") +
        [sampleCount(n, scope.before.noun), scope.matchup, dates || scope.when]
          .filter(Boolean)
          .join(" ") +
        "."
      : player +
        " appeared " +
        during +
        " " +
        (length === "overtime" ? "across " : "of ") +
        sample +
        "."
    : rate && shot[q.metric]
      ? player +
        " shot " +
        value +
        " " +
        shot[q.metric] +
        " " +
        during +
        " across " +
        sample +
        "."
      : rate
        ? player +
          " recorded a " +
          length +
          " " +
          metric.replace(/ %$/, " percentage") +
          " of " +
          value +
          " across " +
          sample +
          "."
        : player +
          (q.calculation === "average" ? " averaged " : " totaled ") +
          value +
          " " +
          (simple &&
          scope.limit &&
          !scope.filtered &&
          q.subject === "player" &&
          q.period !== "OT" &&
          scope.before.noun === "games"
            ? ""
            : length + " ") +
          metric +
          " in " +
          sample +
          ".";
  const support =
    rate && shot[q.metric] && s.numerator != null && s.denominator != null
      ? shotCounts(q.metric, amount(s.numerator), amount(s.denominator))
      : q.calculation === "average" && s.total != null
        ? amount(s.total) + " " + metric + " in total"
        : undefined;
  return (
    <>
      <SingleHero
        who={who}
        art={rowArt(row, q)}
        tag={when}
        readings={[
          {
            value,
            unit: count
              ? n === 1
                ? "game"
                : "games"
              : displayUnit(r).replace(" / overtime game", " / OT game"),
          },
        ]}
        basis={support}
      />
      {style === "Classic" && (
        <p className="matchSummary">{cardText(sentence)}</p>
      )}
      {detail && <p className="note">{cardText(detail)}</p>}
    </>
  );
}
