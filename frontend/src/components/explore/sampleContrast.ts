import { creditNoun } from "../../api/metricTerms";
import { minuteRate } from "../../lib/quantities";
import type { linkedValue } from "./linkedMetrics";
import type { linkedConditions } from "./linkedScope";
import { periodName } from "./gameScope";
import type { DisplayGap, Basis } from "../../lib/quantities";
import { nouns, rateNames, shot, spokenCredit } from "./linePhrase";

// A contrast describes the first named sample relative to the second.
// Use a verified change only. The caller retains the two samples, their
// denominators and any qualifications, even for a very short sentence.
type Change = {
  metric: string;
  basis: Basis;
  gap: DisplayGap;
  perMinutes?: number;
};

export function sampleContrast(
  person: string,
  when: string,
  changes: Change[],
  per: string,
  // In a directed comparison the change itself is already featured.
  // Other splits can state the magnitude beside the chosen sample.
  side?: 0 | 1,
) {
  if (!when || !changes.length || changes.length > 3) return;
  const showAmount = side != null;
  const higher = (x: Change) =>
    side === 1 ? x.gap.delta < 0 : x.gap.delta > 0;
  // Two credits can share a verb or denominator only if the actual
  // bases agree. Keep the requested order even when the direction varies.
  if (
    changes.some((x) =>
      x.basis === "fraction"
        ? !shot[x.metric]
        : (x.basis !== "average" && x.basis !== "total") || !nouns[x.metric],
    )
  )
    return;
  const groups: Change[][] = [];
  for (const x of changes) {
    const group = groups.at(-1);
    if (
      group &&
      group[0].basis === x.basis &&
      group[0].perMinutes === x.perMinutes
    ) {
      if (group.some((y) => y.metric === x.metric)) return;
      group.push(x);
    } else groups.push([x]);
  }
  if (showAmount && changes.some((x) => x.basis === "fraction" && !x.gap.rate))
    return;
  const same = (x: Change) => x.gap.delta === 0;
  const end = changes.every(same) ? " in both samples." : " " + when + ".";
  const direction = (x: Change) => (higher(x) ? "higher" : "lower");
  const list = new Intl.ListFormat("en");
  const number = (x: Change) => (showAmount ? x.gap.magnitude + " " : "");
  const rate = (x: Change) => {
    if (same(x)) return "the same percentage";
    if (!showAmount) return "a " + direction(x) + " percentage";
    return (
      number(x) +
      (Number(x.gap.magnitude) === 1
        ? "percentage point"
        : "percentage points") +
      (higher(x) ? " better" : " worse")
    );
  };
  const credit = (x: Change) => {
    if (same(x)) return "the same number of " + nouns[x.metric];
    const singular = showAmount && Number(x.gap.magnitude) === 1;
    const noun = creditNoun(nouns[x.metric], singular ? 1 : 2);
    return (
      (showAmount ? spokenCredit(x.gap.magnitude) + " " : "") +
      (higher(x) ? "more " : "fewer ") +
      noun
    );
  };
  // Anchor a three-stat comparison on its first requested credit. A
  // turn in direction deserves its own clause, with the same reference
  // sample. Never group across different bases, periods or scales.
  const first = changes[0];
  if (
    showAmount &&
    groups.length === 1 &&
    changes.length === 3 &&
    first.basis !== "fraction" &&
    !changes.some(same)
  ) {
    const aligned = changes.filter((x) => higher(x) === higher(first));
    const other = changes.filter((x) => higher(x) !== higher(first));
    if (other.length) {
      const average = first.basis === "average";
      const unit = first.perMinutes ? " " + minuteRate(first.perMinutes) : per;
      return (
        (person ? person + " " : "") +
        (average ? "averaged " : "totaled ") +
        list.format(aligned.map(credit)) +
        (average ? unit : "") +
        " " +
        when +
        ", but " +
        list.format(other.map(credit)) +
        "."
      );
    }
  }
  const clauses = groups.map((group, index) => {
    const [a, b] = group;
    const shared =
      !showAmount &&
      group.every((x) => Math.sign(x.gap.delta) === Math.sign(a.gap.delta));
    const shooting = a.basis === "fraction";
    const verb = shooting
      ? "shot"
      : a.basis === "average"
        ? "averaged"
        : a.metric === "minutes" && !b
          ? "played"
          : "totaled";
    const phrase = list.format(
      group.map((x, i) => {
        const omit = i && shared;
        if (shooting) return (omit ? "" : rate(x) + " ") + shot[x.metric];
        return omit ? nouns[x.metric] : credit(x);
      }),
    );
    const unit =
      a.basis !== "average"
        ? ""
        : a.perMinutes
          ? " " + minuteRate(a.perMinutes)
          : per;
    const repeat =
      index > 0 &&
      a.basis === "average" &&
      groups[index - 1][0].basis === a.basis;
    return (repeat ? "" : verb + " ") + phrase + unit;
  });
  const predicate =
    clauses.length === 2 && changes.length === 3
      ? clauses.join(", and ")
      : list.format(clauses);
  return (person ? person + " " : "") + predicate + end;
}

// The operand labels retain every filter and qualification. Shorten
// only a single varying dimension. Negative or zero baselines have
// their own explanations and must never use a reversed percentage sign
// as the direction of a basketball result.
type LinkedField = NonNullable<ReturnType<typeof linkedValue>>;
type Conditions = ReturnType<typeof linkedConditions>;

export function linkedContrast(
  person: string,
  fields: LinkedField[],
  axis: "Season" | "Competition" | "Quarter" | "Half" | "Sample",
  filters: Conditions,
  sameScope: boolean,
) {
  const { now, gap } = fields[0];
  const { stage, scope, basis } = now;
  const subject = scope.side;
  const key = now.stat.metric;
  const period = stage.period;
  if (
    !gap ||
    fields.some((f) => f.direction || !f.gap) ||
    period === "quarters" ||
    period === "halves"
  )
    return;
  const when =
    axis === "Season"
      ? "in " + scope.date
      : axis === "Competition"
        ? stage.season_type === "Playoffs"
          ? "in the playoffs"
          : "in the regular season"
        : axis === "Half" && period
          ? "in the " + periodName[period].replace("-", " ")
          : axis === "Quarter"
            ? "in " + period
            : filters.differentDates &&
                stage.season_type === fields[0].base.stage.season_type &&
                period === fields[0].base.stage.period
              ? scope.bounds
              : sameScope && !period
                ? filters.contrast()
                : undefined;
  if (!when) return;
  const per = !period
    ? " per game"
    : axis === "Quarter" || axis === "Half"
      ? ""
      : period === "OT"
        ? " in overtime"
        : " per " + periodName[period].replace("-", " ");
  const spoken = fields.map((f) => ({
    metric: f.now.stat.metric,
    basis: f.now.basis,
    gap: f.gap!,
  }));
  const line =
    sampleContrast(person, when, spoken, per) ??
    (spoken.length > 1
      ? sampleContrast(person, when, [spoken[0]], per)
      : undefined);
  if (line) return line;

  const amount =
    gap.delta > 0 ? "more" : gap.delta < 0 ? "fewer" : "the same number of";
  const end = gap.delta ? " " + when + "." : " in both samples.";
  if (
    (key === "wins" || key === "losses") &&
    axis === "Season" &&
    !period &&
    !filters.outcome
  ) {
    const steps = scope.selection.steps;
    const one = steps.length === 1 ? steps[0] : undefined;
    const venue =
      one && "venue" in one
        ? one.venue === "away"
          ? "road "
          : one.venue === "home"
            ? "home "
            : "neutral-site "
        : "";
    return (
      person +
      (subject === "team" ? " had " : " played in ") +
      amount +
      " " +
      venue +
      key +
      end
    );
  }
  if (key === "opp_pts" && basis === "average" && !period && subject === "team")
    return person + " allowed " + amount + " points per game" + end;
  const attribute: Record<string, string> = {
    ...rateNames,
    win_pct: "win percentage",
    margin: "scoring margin",
    plus_minus: "plus/minus",
  };
  if (attribute[key]) {
    const qualifier =
      basis === "average" ? "average " : basis === "total" ? "total " : "";
    return (
      person +
      " had " +
      (gap.delta > 0 ? "a higher " : gap.delta < 0 ? "a lower " : "the same ") +
      qualifier +
      attribute[key] +
      end
    );
  }
}
