import { metricLabels, type ResultRow } from "../../api/search";
import { amount, plural } from "../../lib/resultDisplay";
import { efficiency, efficiencyLabel } from "../../lib/shooting";
import { cardValue, type Column } from "./boardColumns";
import { shootingPhrase } from "./gameScope";

export const shot: Record<string, string> = {
  fg_pct: "from the field",
  fg3_pct: "from three",
  ft_pct: "from the line",
};
// Only identify makes and attempts for a known literal shooting percentage
// when its inputs agree at source precision.
export function verifiedShots(
  pair: (number | null | undefined)[] | undefined,
  rate: number | null | undefined,
): pair is [number, number] {
  if (!pair) return false;
  const [made, attempts] = pair;
  return (
    made != null &&
    attempts != null &&
    Number.isSafeInteger(made) &&
    Number.isSafeInteger(attempts) &&
    attempts > 0 &&
    made >= 0 &&
    made <= attempts &&
    made / attempts === rate
  );
}

export function shotPair(row: ResultRow, c: Column) {
  const pair = row.rate_inputs?.[c.key as keyof typeof row.rate_inputs];
  if (c.fraction && shot[c.metric] && verifiedShots(pair, c.get(row)))
    return amount(pair[0]) + "/" + amount(pair[1]);
}

// Preserve each shot's own denominator. Partial or mixed bases use the
// ordinary labeled detail instead of borrowing from the leading measure.
export function shootingLine(row: ResultRow, readings: Column[]) {
  if (readings.length < 2) return;
  const pairs: (string | undefined)[] = [];
  for (const c of readings) {
    if (c.fraction && efficiency(c.metric) && Number.isFinite(c.get(row))) {
      // These formulas have weighted inputs, never a literal makes/attempts pair.
      pairs.push(undefined);
      continue;
    }
    const pair = shotPair(row, c);
    if (!pair) return;
    pairs.push(pair);
  }
  return pairs.some(Boolean) ? pairs : undefined;
}

// A short remainder fits on one secondary line. Leave longer sets in
// the full stat line rather than creating a second headline.
export function supportingStats(row: ResultRow, remaining: Column[]) {
  if (!remaining.length || remaining.length > 2) return;
  return remaining.map((c) => {
    if (!Number.isFinite(c.get(row))) return c.title + " unavailable";
    const label = (c.fraction && shot[c.metric]) || c.title;
    const pair = shotPair(row, c);
    return cardValue(row, c) + " " + label + (pair ? " (" + pair + ")" : "");
  });
}
const list = new Intl.ListFormat("en");
export const boxAverages = new Set([
  "pts",
  "reb",
  "ast",
  "stl",
  "blk",
  "tov",
  "oreb",
  "dreb",
  "minutes",
  "pf",
]);

// A single appearance or an explicit total can be stated as box-score
// counts. Preserve the requested basis and unit in the hero.
export function boxCount(metric: string, value?: number | null) {
  if (value == null || value < 0 || !Number.isSafeInteger(value)) return;
  const shot = shootingPhrase(metric, amount(value), "total");
  if (shot) return shot;
  if (!boxAverages.has(metric)) return;
  const label = metricLabels[metric as keyof typeof metricLabels].toLowerCase();
  return {
    verb:
      metric === "pts"
        ? " scored "
        : metric === "blk"
          ? " blocked "
          : metric === "minutes"
            ? " played "
            : " had ",
    figure: plural(value, metric === "blk" ? "shot" : label.replace(/s$/, "")),
  };
}

// A volume line combines makes, attempts and (optionally) accuracy. Use the
// returned rate, not the ratio of the two rounded per-game figures. Never
// pair different shot types, per-game makes with total attempts, or a
// percentage with an unrelated pair of inputs.
export function shotVolume(row: ResultRow, columns: Column[]) {
  const make = columns.find((c) => /^(?:fg3?|ft)m$/.test(c.metric));
  if (!make) return;
  const kind = make.metric.slice(0, -1);
  const attempt = columns.find((c) => c.metric === kind + "a");
  const rate = columns.find((c) => c.fraction && c.key === kind + "_pct");
  if (!attempt || columns.length !== (rate ? 3 : 2)) return;
  const average = make.key.startsWith("avg_");
  const prefix = average ? "avg_" : "total_";
  if (!make.key.startsWith(prefix) || !attempt.key.startsWith(prefix)) return;
  const n = row.sample.performances;
  const made = make.get(row),
    taken = attempt.get(row);
  if (
    made == null ||
    taken == null ||
    !Number.isFinite(made) ||
    !Number.isFinite(taken) ||
    taken <= 0 ||
    made < 0 ||
    made > taken ||
    !Number.isSafeInteger(n) ||
    n < 1
  )
    return null;
  const single = !average || n === 1;
  if (single && (!Number.isSafeInteger(made) || !Number.isSafeInteger(taken)))
    return null;
  let overall;
  if (rate) {
    const pair = row.rate_inputs?.[rate.key as keyof typeof row.rate_inputs];
    if (!verifiedShots(pair, rate.get(row))) return null;
    const [hits, shots] = pair;
    const divisor = average ? n : 1;
    if (hits / divisor !== made || shots / divisor !== taken) return null;
    if (!single)
      overall = "Total made · " + amount(hits) + " of " + amount(shots);
  }
  const noun = shootingPhrase(make.metric, cardValue(row, make), "total")!;
  const figure = single
    ? amount(made) +
      " of " +
      plural(
        taken,
        metricLabels[attempt.metric as keyof typeof metricLabels]
          .toLowerCase()
          .replace(/s$/, ""),
      )
    : noun.figure + " on " + cardValue(row, attempt) + " attempts";
  return {
    verb: single ? "made" : "averaged",
    figure: figure + (rate ? " (" + cardValue(row, rate) + ")" : ""),
    overall,
  };
}

// Speak the featured measures together only when they have compatible units.
// A shooting percentage is pooled across the sample, never averaged per game.
export function linePhrase(row: ResultRow, columns: Column[]) {
  if (columns.length < 2 || columns.some((c) => !Number.isFinite(c.get(row))))
    return;
  const volume = shotVolume(row, columns);
  if (volume !== undefined) return volume ?? undefined;
  const countable = (c: Column) =>
    boxAverages.has(c.metric) || /^(?:fg3?|ft)[ma]$/.test(c.metric);
  const labelFor = (c: Column) =>
    metricLabels[c.metric as keyof typeof metricLabels]
      .toLowerCase()
      .replace(/ made$/, "");
  const averages = columns.filter(
    (c) => c.key.startsWith("avg_") && countable(c),
  );
  const rates = columns.filter((c) => c.fraction && shot[c.metric]);
  const calculated = columns.flatMap((c) =>
    c.fraction && efficiency(c.metric)
      ? [efficiencyLabel(c.metric) + " of " + cardValue(row, c)]
      : [],
  );
  if (columns.every((c) => c.key.startsWith("total_") && countable(c))) {
    return {
      verb: "totaled",
      figure: list.format(
        columns.map((c) => {
          const label = labelFor(c);
          return (
            cardValue(row, c) +
            " " +
            (c.get(row) === 1 ? label.replace(/s$/, "") : label)
          );
        }),
      ),
    };
  }
  if (averages.length + rates.length + calculated.length !== columns.length)
    return;
  const detail = calculated.length ? " with " + list.format(calculated) : "";
  const shooting = list.format(
    rates.map((c) => cardValue(row, c) + " " + shot[c.metric]),
  );
  if (!averages.length)
    return shooting
      ? { verb: "shot", figure: shooting + detail }
      : { verb: "had", figure: list.format(calculated) };
  const single =
    row.sample.performances === 1 &&
    averages.every((c) => boxCount(c.metric, c.get(row)));
  const counting = list.format(
    averages.map((c) => {
      const label = labelFor(c);
      return single
        ? plural(c.get(row)!, label.replace(/s$/, ""))
        : cardValue(row, c) + " " + label;
    }),
  );
  const verb = single ? "had" : "averaged";
  if (rates[0] === columns[0])
    return {
      verb: "shot",
      figure: shooting + " and " + verb + " " + counting + detail,
    };
  return {
    verb,
    figure: counting + (shooting ? " while shooting " + shooting : "") + detail,
  };
}
