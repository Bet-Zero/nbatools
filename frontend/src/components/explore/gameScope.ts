import {
  metricLabels,
  type GameResult,
  type Step,
  type Threshold,
} from "../../api/search";
import {
  advanced,
  namesFor,
  percentages,
  windowSample,
} from "../../lib/search";
import { competition, sampleCount } from "./split";
import type { SearchResult } from "../../api/study";
import { name } from "./boardColumns";
import { gameLabel } from "./logs";

const together = new Intl.ListFormat("en");
const day = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});
export const shortDate = (s: string) =>
  /^\d{4}-\d{2}-\d{2}$/.test(s) && Number.isFinite(Date.parse(s))
    ? day.format(new Date(s + "T12:00Z"))
    : s;
// A requested interval and the data cutoff are different dates.
export function cutoffLabel(r: SearchResult) {
  const interval =
    !("view" in r) && (r.request.start_date || r.request.end_date);
  return (interval ? "Data through " : "Through ") + shortDate(r.cutoff);
}
export function dateSpan(a?: string | null, b?: string | null) {
  if (a && b && a === b) return shortDate(a);
  if (!a) return b ? "through " + shortDate(b) : "";
  if (!b) return "from " + shortDate(a);
  const from = shortDate(a);
  return (
    (a.slice(0, 4) === b.slice(0, 4) ? from.replace(/, \d{4}$/, "") : from) +
    " – " +
    shortDate(b)
  );
}
// Tell the reader what was requested. The dates of the first and last
// matching games can be much closer together than this range.
export function dateCondition(q: GameResult["request"]) {
  const { start_date: a, end_date: b } = q;
  if (!a || !b) return dateSpan(a, b);
  if (a === b) return "on " + shortDate(a);
  if (/^\d{4}-\d{2}-01$/.test(a)) {
    const last = new Date(
      Date.UTC(Number(a.slice(0, 4)), Number(a.slice(5, 7)), 0),
    );
    if (last.toISOString().slice(0, 10) === b) {
      return (
        "during " +
        last.toLocaleDateString("en-US", {
          month: "long",
          year: "numeric",
          timeZone: "UTC",
        })
      );
    }
  }
  return "from " + dateSpan(a, b).replace(" – ", " through ");
}
export function lookbackNote(r: GameResult) {
  const scope = gameScope(r);
  const n = r.rows[0].sample.performances;
  if (!scope?.filtered || !scope.limit || n >= scope.limit || r.request.period)
    return;
  return (
    "The lookback covers up to " +
    sampleCount(scope.limit, scope.before.noun) +
    ". " +
    sampleCount(n, "games") +
    " matched all conditions. The exact count before filtering is unavailable."
  );
}
export function clubName(value: string) {
  return value.startsWith("#") || value.startsWith("Team ") || value.length < 5
    ? value
    : "the " + value;
}

const pct = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumSignificantDigits: 16,
});
// A shooting count is a number of makes or attempts. A shooting
// percentage is a rate, never a number of extra shots.
export function shootingPhrase(
  metric: string,
  value: string,
  basis: "average" | "total" | "rate",
) {
  if (basis === "rate") {
    if (metric === "ts_pct" || metric === "efg_pct")
      return {
        verb:
          metric === "ts_pct"
            ? " had a true shooting percentage of "
            : " had an effective field goal percentage of ",
        figure: value,
      };
    return;
  }
  const shots: Record<string, string> = {
    fgm: "field goals",
    fg3m: "threes",
    ftm: "free throws",
    fga: "field goals",
    fg3a: "threes",
    fta: "free throws",
  };
  const label = shots[metric];
  if (!label) return;
  return {
    verb: metric.endsWith("m") ? " made " : " attempted ",
    figure:
      value +
      " " +
      (/(?:^| )1$/.test(value) ? label.replace(/s$/, "") : label) +
      (basis === "average" ? " per game" : ""),
  };
}

const compactStat: Record<string, string> = {
  fg3a: "3PA",
  fg3m: "3PM",
  minutes: "MIN",
  double_double: "double-double",
  triple_double: "triple-double",
};
export function conditionStat(t: Threshold) {
  const label = metricLabels[t.stat];
  const show = (n: number) =>
    !percentages.has(t.stat)
      ? String(n)
      : advanced.has(t.stat)
        ? n + "%"
        : pct.format(n);
  const { min_value: lo, max_value: hi } = t;
  if (
    (t.stat === "triple_double" || t.stat === "double_double") &&
    lo === 1 &&
    !t.strict_min &&
    hi == null &&
    (!t.owner || t.owner === "subject")
  ) {
    const tag = compactStat[t.stat];
    return { words: "a " + tag, tag };
  }
  const exact = lo != null && lo === hi && !t.strict_min && !t.strict_max;
  const lower = lo == null ? "" : show(lo),
    upper = hi == null ? "" : show(hi);
  const range = exact
    ? "exactly " + lower
    : [
        lo != null && (t.strict_min ? "more than " : "at least ") + lower,
        hi != null && (t.strict_max ? "less than " : "at most ") + upper,
      ]
        .filter(Boolean)
        .join(" and ");
  const short = exact
    ? lower
    : [
        lo != null && (t.strict_min ? ">" + lower : lower + "+"),
        hi != null && (t.strict_max ? "<" : "≤") + upper,
      ]
        .filter(Boolean)
        .join(" & ");
  const team =
    t.owner === "opponent" ? "opponent " : t.owner === "team" ? "team " : "";
  const unit = label.toLowerCase();
  const mark =
    compactStat[t.stat] ??
    (label.includes(" ") && !t.stat.endsWith("_pct")
      ? label
      : gameLabel(t.stat));
  const amountFirst =
    !percentages.has(t.stat) &&
    ![
      "margin",
      "plus_minus",
      "rest_advantage",
      "conference_rank",
      "division_rank",
    ].includes(t.stat);
  return {
    range,
    words: amountFirst
      ? range + " " + team + unit
      : team + unit + " of " + range,
    tag: amountFirst ? short + " " + team + mark : team + mark + " " + short,
  };
}

// Use a verb only when the threshold belongs to the named subject.
// The same games can define a streak or the numerator of a frequency.
export function thresholdAction(t: Threshold) {
  const { words, range } = conditionStat(t);
  if (!t.owner || t.owner === "subject") {
    const shots = range && shootingPhrase(t.stat, range, "total");
    if (shots) return shots.verb.trimStart() + shots.figure;
    if (t.stat === "pts") return "scored " + words;
    const shooting = {
      fg_pct: "from the field",
      fg3_pct: "from three",
      ft_pct: "from the line",
    };
    if (t.stat === "fg_pct" || t.stat === "fg3_pct" || t.stat === "ft_pct")
      return "shot " + words.replace(/^.*? of /, "") + " " + shooting[t.stat];
    if (t.stat === "blk") return "blocked " + words.replace(/blocks$/, "shots");
    if (t.stat === "minutes") return "played " + words;
  }
  return "had " + words;
}

// Only combine predicates within the same window. A last-N step is an
// operation on the population built so far, not a movable description.
export function sampleParts(steps: Step[], r: Pick<GameResult, "identities">) {
  const tags: string[] = [],
    details: string[] = [],
    stats: string[] = [];
  let result = "",
    venue = "";
  for (const step of steps) {
    if ("stat" in step) {
      const { words, tag } = conditionStat(step);
      stats.push(words);
      tags.push(tag);
    } else if ("wl" in step && !result) {
      result = step.wl === "W" ? "wins" : "losses";
    } else if ("venue" in step && !venue) {
      venue =
        step.venue === "away"
          ? "road"
          : step.venue === "home"
            ? "home"
            : "neutral-site";
    } else if (
      "player_id" in step &&
      step.conditions?.length &&
      (!step.state || step.state === "with") &&
      !step.reason &&
      step.side !== "opponent"
    ) {
      const person = namesFor([step.player_id], "players", r.identities);
      const actions: string[] = [];
      const limits: string[] = [];
      for (const c of step.conditions) {
        if ("stat" in c) {
          const { tag } = conditionStat(c);
          actions.push(thresholdAction(c));
          limits.push(tag);
        } else if (
          c.field === "role" &&
          (c.value === "bench" || c.value === "starter")
        ) {
          const label = c.value === "bench" ? "came off the bench" : "started";
          actions.push(label);
          limits.push(label);
        } else return;
      }
      details.push("when " + person + " " + together.format(actions));
      tags.push(person + " · " + limits.join(" · "));
    } else if (
      "player_id" in step &&
      !step.conditions?.length &&
      !step.reason
    ) {
      const person = namesFor([step.player_id], "players", r.identities);
      const prefix = step.side === "opponent" ? "against teams " : "";
      const state =
        step.state === "missed"
          ? "missed by"
          : step.state === "without"
            ? "without"
            : "with";
      details.push(prefix + state + " " + person);
      tags.push(prefix + state + " " + person);
    } else if ("ids" in step) {
      const label =
        (step.side === "opponent" ? "against " : "for ") +
        clubName(namesFor(step.ids, "teams", r.identities));
      const code =
        step.ids.length === 1 &&
        r.identities?.teams.find((team) => team.id === step.ids[0])?.abbr;
      details.push(label);
      tags.push(
        code ? (step.side === "opponent" ? "vs " : "for ") + code : label,
      );
    } else if (
      "field" in step &&
      step.field === "role" &&
      step.side !== "opponent"
    ) {
      const label = step.value === "bench" ? "off the bench" : "as a starter";
      details.push(label);
      tags.push(label);
    } else if (
      "field" in step &&
      ["division", "conference"].includes(step.field) &&
      step.side === "opponent"
    ) {
      const group =
        step.value +
        " " +
        (step.field === "division" ? "Division" : "Conference");
      details.push("against the " + group);
      tags.push(group);
    } else {
      // Keep unfamiliar predicates lossless. They are explained separately
      // instead of treating an arbitrary expression as prose.
      return;
    }
  }
  const noun = [venue, result || "games"].filter(Boolean).join(" ");
  const qualifiers = tags.join(" · ");
  if (venue || result) tags.unshift([venue, result].filter(Boolean).join(" "));
  return {
    noun,
    qualifiers,
    tag: tags.join(" · "),
    suffix: [...details, stats.length ? "with " + together.format(stats) : ""]
      .filter(Boolean)
      .join(" "),
    stats,
    details,
  };
}
export function windowCount(
  q: GameResult["request"],
  size: number,
  noun: string,
) {
  const team = q.subject === "team";
  if (!q.period) return sampleCount(size, noun);
  if (noun === "games") return windowSample(size, q.period, team);
  if (q.period === "OT")
    return sampleCount(size, noun.replace(/(wins|losses|games)$/, "OT $1"));
  return (
    sampleCount(size, noun) +
    (team ? "" : " with a " + q.period + " appearance")
  );
}
export function gameScope(r: GameResult) {
  const { request: q, identities } = r;
  const row = r.rows[0],
    count = row.sample.performances;
  const team = q.subject === "team";
  const who = team ? clubName(name(row)) : name(row);
  const window = q.steps.findIndex((step) => "last" in step);
  const before = sampleParts(
    window < 0 ? q.steps : q.steps.slice(0, window),
    r,
  );
  const after =
    window < 0 ? undefined : sampleParts(q.steps.slice(window + 1), r);
  const last = q.steps[window];
  const limit = last && "last" in last ? last.last : undefined;
  if (!before || (limit && (!after || count > limit))) return;
  const clubs =
    !team && q.team_ids?.length
      ? "for " + clubName(namesFor(q.team_ids, "teams", identities))
      : "";
  const opponent = q.opponent_ids?.length
    ? namesFor(q.opponent_ids, "teams", identities)
    : "";
  const teamRecord = team && q.calculation === "record";
  const against =
    opponent && (!team || limit || teamRecord)
      ? "against " + clubName(opponent)
      : "";
  const matchup = [clubs, against].filter(Boolean).join(" ");
  let tag =
    opponent && !(team && limit)
      ? team && !teamRecord
        ? "Against " + opponent
        : "vs " +
          (identities?.teams.find(
            (t) => t.id === q.opponent_ids?.[0] && q.opponent_ids.length === 1,
          )?.abbr ?? opponent)
      : limit
        ? "Last " + sampleCount(limit, before.noun)
        : before.tag;
  if (opponent && window < 0 && q.steps.length === 1 && "venue" in q.steps[0])
    tag = before.tag + " · " + tag;
  const filtered = window >= 0 && window < q.steps.length - 1;
  let contextGames, leadIn, focus;
  const population = (size: number) =>
    limit ? windowCount(q, size, before.noun) : sampleCount(size, before.noun);
  let games = [population(count), matchup, before.suffix]
    .filter(Boolean)
    .join(" ");
  const possessive = team ? "their" : "his";
  if (limit && after) {
    // The request defines a lookback cap. Once filters follow the window
    // the result alone can't prove how many games entered that window.
    const cap = population(limit);
    const full = count === limit;
    const range = full ? "Last " + cap : "Looking back up to " + cap;
    const origin = [matchup, before.suffix].filter(Boolean).join(" ");
    if (!filtered) {
      if (full)
        games = [possessive + " last " + cap, origin].filter(Boolean).join(" ");
      // Qualifiers that define the window belong before the cap, even
      // when there are fewer matches than requested. A later filter is
      // different (e.g. 4 games against a team vs 4 of the last 5 games).
      if (origin && !full && !q.period) {
        const first = q.steps[0];
        const meetings =
          !matchup &&
          window === 1 &&
          "ids" in first &&
          first.side === "opponent"
            ? first.ids
            : window === 0 && !clubs
              ? q.opponent_ids
              : undefined;
        const code =
          meetings?.length === 1 &&
          identities?.teams.find((t) => t.id === meetings[0])?.abbr;
        tag = code
          ? "Up to " +
            limit +
            (limit === 1 ? " meeting" : " meetings") +
            " with " +
            code
          : meetings?.length
            ? range + " " + origin
            : "Looking back up to " +
              sampleCount(limit, "qualifying " + before.noun);
      } else if (origin || !full) {
        tag = [matchup, before.qualifiers, range].filter(Boolean).join(" · ");
      }
    } else if (
      !q.period &&
      (!before.suffix ||
        (!before.stats.length && before.details.length === 1 && !matchup))
    ) {
      tag = [range, origin].filter(Boolean).join(" ");
      contextGames = [sampleCount(count, after.noun), after.suffix]
        .filter(Boolean)
        .join(" ");
      if (full) {
        games = [contextGames, "among " + possessive + " last " + cap, origin]
          .filter(Boolean)
          .join(" ");
      } else {
        // Carry both operations into the spoken sentence. Keep the window
        // in the heading for styles that omit the sentence instead.
        leadIn = tag + ", ";
        games = contextGames;
      }
      focus =
        window === 0 && !origin && !after.suffix && after.tag
          ? "Recent games · " + after.tag
          : after.tag;
    } else {
      const from = [
        full
          ? possessive + " last " + cap
          : "the most recent " +
            (q.period ? population(limit).replace(/^\d+ /, "") : before.noun) +
            " (up to " +
            limit +
            ")",
        origin,
      ]
        .filter(Boolean)
        .join(" ");
      tag = after.tag;
      games = [sampleCount(count, after.noun), after.suffix, "among " + from]
        .filter(Boolean)
        .join(" ");
    }
  }
  const career =
    !!q.end_season &&
    r.notes.some((n) => n.startsWith("Career and all-time coverage begins"));
  const multi = q.end_season && q.end_season !== q.season;
  const season = multi
    ? q.season.replace("-", "–") + " through " + q.end_season!.replace("-", "–")
    : q.season.replace("-", "–");
  const when = career
    ? "in the " + q.season_type.toLowerCase()
    : multi
      ? "from " + season + " (" + q.season_type.toLowerCase() + ")"
      : (limit &&
        count === limit &&
        !before.suffix &&
        !matchup &&
        (!q.period || team || before.noun === "games")
          ? "of the "
          : "during the ") + competition(q);
  const queryDates = dateSpan(q.start_date, q.end_date);
  return {
    who,
    games,
    contextGames,
    leadIn,
    focus,
    tag,
    when,
    career,
    queryDates,
    before,
    filtered,
    limit,
    matchup,
    opponent,
  };
}
