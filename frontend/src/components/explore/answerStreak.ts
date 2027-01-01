import { sharedArt } from "./artwork";
import { dateSpan } from "../../lib/displayDates";
import { plural } from "../../lib/resultDisplay";
import { perSubject } from "../../lib/search";
import type { Facts } from "./answer";
import { scopeParts, streakScope } from "./answerScope";
import { streakPhrase } from "./findingStory";
import { verifiedRun } from "./singleSample";

// In a list each row is one maximal run. A run count is a single row
// containing all its games, without the breaks between runs. A longest
// or last run supplies only its own games. Never infer breaks from dates.
export function streakAnswer(a: Facts) {
  const { source: r, rows, ids, subject } = a;
  if (
    "view" in r ||
    !a.complete ||
    !r.complete ||
    r.drill != null ||
    ids.length !== 1
  )
    return;
  const q = r.request;
  const kind = q.sequence;
  if (
    !kind ||
    kind === "rolling" ||
    q.calculation !== "count" ||
    q.analysis ||
    q.period ||
    !perSubject(q) ||
    q.rank ||
    q.limit ||
    q.split_by_player ||
    q.matchup ||
    q.court_minutes ||
    (q.basis && q.basis !== "game") ||
    !Number.isSafeInteger(q.minimum) ||
    q.minimum < 1
  )
    return;
  const season = scopeParts(a, "season").join(" · ");
  const scope = streakScope(a);
  const tag =
    kind === "longest"
      ? "Longest streak"
      : kind === "current"
        ? "Streak at last game"
        : kind === "run_count"
          ? "Streak count"
          : "Streaks";
  if (a.purpose === "empty" && a.whole && !r.qualified.performances) {
    const people = a.identities?.[
      subject === "player" ? "players" : "teams"
    ]?.filter((x) => x.id === ids[0]);
    if (people?.length === 1 && people[0].name)
      return {
        empty: {
          title:
            kind === "current"
              ? "No qualifying streak at last game"
              : "No qualifying streaks",
          who: people[0].name,
          finding: tag,
          scope: [...scope, season].join(" · "),
          notices: a.notices,
        },
      };
    return;
  }
  const [first] = rows;
  const who = first?.name;
  if (
    !who ||
    !a.uniqueDrills ||
    !rows.every(
      (x) =>
        x.id === ids[0] &&
        x.name === who &&
        x.groups[subject] === ids[0] &&
        x.certain &&
        "sample" in x.row &&
        verifiedRun(q, x.row),
    )
  )
    return;
  const list = kind === "runs";
  const multiple = list || kind === "run_count";
  const total = r.qualified.performances;
  const matches = r.matched.performances;
  const names = new Map<number, string>();
  let extra: string | undefined;
  if (list) {
    const seen = new Set<string>();
    for (const x of rows) {
      names.set(x.drill, dateSpan(...x.dates!));
      for (const id of x.ids!) {
        if (seen.has(id)) return;
        seen.add(id);
      }
    }
    if (
      names.size !== new Set(names.values()).size ||
      seen.size > total ||
      r.group_count * q.minimum > total ||
      (a.whole && seen.size !== total)
    )
      return;
    if (a.whole) {
      const max = Math.max(...rows.map((x) => x.games!));
      const longest = rows.filter((x) => x.games === max);
      const one = rows.filter((x) => x.games === 1).length;
      extra =
        rows.length === 1
          ? "Streak dates · " + names.get(first.drill)
          : one === rows.length
            ? "All were single games."
            : [
                one > 0 &&
                  (one === 1
                    ? "1 was a single game."
                    : one + " were single games."),
                longest.length === 1
                  ? "Longest · " +
                    plural(max, "game") +
                    " · " +
                    names.get(longest[0].drill)
                  : plural(longest.length, "streak") +
                    " tied for longest at " +
                    plural(max, "game") +
                    ".",
              ]
                .filter(Boolean)
                .join(" ");
    }
  } else if (!a.gameSamples?.streak) return;
  if (
    !total ||
    total > matches ||
    !Number.isSafeInteger(matches) ||
    !Number.isSafeInteger(total)
  )
    return;
  const value = list ? r.group_count : r.rows[0].value;
  if (typeof value !== "number") return;
  const unit = multiple ? "streak" : "game";
  const basis = multiple ? plural(total, "game") : dateSpan(...first.dates!);
  const amount = plural(value, unit);
  const label = multiple ? scope.join(" · ") : [tag, ...scope].join(" · ");
  const phrase =
    !multiple &&
    kind === "longest" &&
    value > 1 &&
    streakPhrase(r, { kind: "streak", who });
  // The longest request returns just the most recent maximal run per
  // subject. The total matches can rule out a tie, never establish one.
  const tieRule =
    kind === "longest" && matches >= 2 * value
      ? "If tied, dates show the latest streak."
      : undefined;
  const explanation =
    multiple && total < matches
      ? total +
        " of the " +
        plural(matches, "matching game") +
        " belonged to qualifying streaks."
      : tieRule;
  const sentence = phrase ? phrase + " during the " + season + "." : undefined;
  const title = [who, tag, ...scope, season].join(" · ");
  const standalone = [title, amount, basis, tieRule]
    .filter(Boolean)
    .join(" · ");
  return {
    line: {
      who,
      art:
        a.groupIdentity ??
        (a.team ? sharedArt(a.rows) : { person: first.art.person }),
      label,
      value: String(value),
      unit: unit + (value === 1 ? "" : "s"),
      basis,
      season,
      extra,
      explanation,
      sentence,
      names: list ? names : undefined,
      title,
      standalone,
      context:
        !multiple && matches > total
          ? plural(matches, "game") +
            " met the " +
            (q.steps.length === 1 ? "condition" : "conditions") +
            " overall"
          : undefined,
      notices: a.notices,
    },
  };
}
