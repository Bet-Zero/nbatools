import type { Facts } from "./answer";
import type { Measure } from "./answerMeasures";
import type { DisplayGap } from "../../lib/quantities";
import { clubName } from "./gameScope";
export function ratingMeaning(c: Measure, player: boolean) {
  const title =
    c.metric === "net_rating"
      ? "Point differential"
      : c.metric === "off_rating"
        ? "Points scored"
        : "Points allowed";
  return c.metric === "pace"
    ? "Possessions per 48 minutes"
    : title +
        " per 100 " +
        (player
          ? "team possessions with each player on the floor"
          : "possessions");
}

export function ratingScope(a: Facts) {
  const player = a.subject === "player";
  if (a.measures.length === 1) return ratingMeaning(a.measures[0], player);
  return [
    player
      ? "On-court ratings per 100 team possessions"
      : "Ratings per 100 possessions",
    a.measures.some((m) => m.metric === "pace") && "Pace per 48 minutes",
  ]
    .filter(Boolean)
    .join(" · ");
}

// Describe the sign of each measured gap. In particular a higher
// defensive rating means more points allowed, never better defense.
export function ratingLine(
  a: Facts,
  gaps: Map<string, DisplayGap>,
  names: string[],
) {
  const [x, y] = a.measures;
  if (
    !x ||
    !gaps.has(x.key) ||
    a.measures.length > 2 ||
    (y && !gaps.has(y.key))
  )
    return;
  const subjects = names.map((name) =>
    a.subject === "team" ? clubName(name) : name,
  );
  const [p, q] = [subjects[0].replace(/^the /, "The "), subjects[1]];
  const l = gaps.get(x.key)!,
    r = y && gaps.get(y.key);
  const comparison = (c: Measure, g: DisplayGap) => {
    const higher = g.delta > 0;
    if (!g.delta) return "the same " + c.label.toLowerCase();
    const dir =
      c.metric === "pace"
        ? higher
          ? "faster"
          : "slower"
        : higher
          ? "higher"
          : "lower";
    return (
      (c.metric === "off_rating" ? "an " : "a ") +
      c.label.toLowerCase() +
      " " +
      g.magnitude +
      " " +
      dir
    );
  };
  if (!y) {
    const possessive = (name: string) =>
      name + (name.endsWith("s") ? "’" : "’s");
    const less = x.metric === "def_rating";
    const reverse = l.delta !== 0 && l.delta > 0 === less;
    return {
      lead: !l.delta
        ? p + " and " + q + " had the same "
        : possessive(reverse ? q.replace(/^the /, "The ") : p) +
          " " +
          x.label.toLowerCase() +
          " was ",
      first: !l.delta
        ? x.label.toLowerCase()
        : l.magnitude +
          " " +
          (x.metric === "pace" ? "faster" : less ? "lower" : "higher"),
      join: "",
      second: "",
      end: !l.delta
        ? "."
        : " than " + possessive(reverse ? subjects[0] : q) + ".",
      rounding: l.rounding,
    };
  }
  if (!r) return;
  if (!l.delta || !r.delta) {
    const [first, tie] = l.delta ? [x, y] : [y, x];
    return {
      lead: p + " and " + q + " had the same ",
      first: tie.label.toLowerCase(),
      join: l.delta || r.delta ? ", but " + subjects[0] + " had " : " and ",
      second:
        l.delta || r.delta
          ? comparison(first, l.delta || !r.delta ? l : r)
          : first.label.toLowerCase(),
      end: ".",
      rounding: l.rounding || r.rounding,
    };
  }
  return {
    lead: p + " had ",
    first: comparison(x, l),
    join: " and ",
    second: comparison(y, r),
    end: " than " + q + ".",
    rounding: l.rounding || r.rounding,
  };
}
