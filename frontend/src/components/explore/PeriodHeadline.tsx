import { metricLabels, periods, type GameResult } from "../../api/search";
import { describeScope } from "../../lib/search";
import {
  amount,
  basketballNumber,
  displayUnit,
  plural,
  valueText,
} from "../../lib/resultDisplay";
import { rowArt } from "./artwork";
import { clubName, dateCondition, gameScope } from "./gameScope";
import { cardText } from "./cardText";
import { periodBounds } from "./periodBounds";
import { shot } from "./linePhrase";
import { name, supportingAverage } from "./boardColumns";
import { competition, sampleCount } from "./split";
import SingleHero from "./SingleHero";

const parts = {
  Q1: "first-quarter",
  Q2: "second-quarter",
  Q3: "third-quarter",
  Q4: "fourth-quarter",
  H1: "first-half",
  H2: "second-half",
  OT: "overtime",
};

export default function PeriodHeadline({
  result: r,
  style,
}: {
  result: GameResult;
  style: string;
}) {
  const {
    request: q,
    rows: [row],
  } = r;
  if (!q.period) return null;
  const length = parts[q.period],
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
  const list = q.calculation === "games";
  const value = list
    ? basketballNumber(supportingAverage(row, "pts")!)
    : valueText(r, row);
  const metric = list ? "points" : metricLabels[q.metric].toLowerCase();
  const rate = q.calculation === "rate",
    count = q.calculation === "count";
  const games = simple ? scope.games : plural(n, "qualifying game");
  const dates = simple && dateCondition(q);
  const sample = games + (simple ? " " + (dates || scope.when) : "");
  const during =
    length === "overtime"
      ? "in overtime"
      : "in the " + length.replace("-", " ");
  const provisional = periodBounds(r);
  const extra = describeScope(q, r.identities, true, false, "calendar").replace(
    /^(\d{4})-(\d{2})/,
    "$1–$2",
  );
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
          (list || q.calculation === "average" ? " averaged " : " totaled ") +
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
  // The full-sample totals and the embedded log have different scopes.
  // A period log has no separate record for the quarter or half.
  const support =
    list && style === "Context"
      ? value + " points per " + (q.period === "OT" ? "OT game" : when)
      : rate && shot[q.metric] && s.numerator != null && s.denominator != null
        ? amount(s.numerator) + " of " + amount(s.denominator)
        : q.calculation === "average" && s.total != null
          ? amount(s.total) + " " + metric + " in total"
          : undefined;
  return (
    <>
      <SingleHero
        who={who}
        art={rowArt(row, q)}
        tag={list ? when + " totals" : when}
        readings={
          list
            ? ["pts", "reb", "ast"].map((key) => ({
                value: amount(s.totals?.[key]),
                unit: key.toUpperCase(),
              }))
            : [
                {
                  value,
                  unit: count
                    ? n === 1
                      ? "game"
                      : "games"
                    : displayUnit(r).replace(" / overtime game", " / OT game"),
                },
              ]
        }
        basis={support}
      />
      {style === "Classic" && (
        <p className="matchSummary">{cardText(sentence)}</p>
      )}
      {detail && <p className="note">{cardText(detail)}</p>}
    </>
  );
}
