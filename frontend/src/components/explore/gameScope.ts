import { notice } from "../../api/notes";
import { studyTeam, teamSubject } from "../../lib/studyTeams";
import type { SelectedWindow } from "./studyWindow";
import { plural } from "../../lib/resultDisplay";
import { resultWord } from "./outcome";
import type { PeriodScope } from "../../api/study";
import { sourceCutoff } from "../../lib/studyGames";
import {
  metricLabels,
  type GameResult,
  type Step,
  type Threshold,
} from "../../api/search";
import {
  roundName,
  advanced,
  asPercent,
  namesFor,
  percentages,
  windowSample,
} from "../../lib/search";
import { competition, sampleCount } from "./split";
import type { SearchResult } from "../../api/study";
import { name } from "./boardColumns";
import { gameLabel } from "./logs";
import { efficiency, efficiencyLabel, isShooting } from "../../lib/shooting";

import { dateSpan, shortDate, seasonSpan } from "../../lib/displayDates";
export { dateSpan, shortDate } from "../../lib/displayDates";

export const periodName = {
  Q1: "first-quarter",
  Q2: "second-quarter",
  Q3: "third-quarter",
  Q4: "fourth-quarter",
  H1: "first-half",
  H2: "second-half",
  OT: "overtime",
};

export function periodPhrase(period?: keyof typeof periodName | null) {
  return period === "OT"
    ? " in overtime"
    : period
      ? " in the " + periodName[period].replace("-", " ")
      : "";
}

const together = new Intl.ListFormat("en");
// The last published day can differ from both the requested interval
// and the last qualifying appearance, including for relative windows.
export function cutoffLabel(r: SearchResult) {
  return "Data through " + shortDate(sourceCutoff(r));
}
// Tell the reader what was requested. The dates of the first and last
// matching games can be much closer together than this range.
export function dateCondition(
  q: Pick<GameResult["request"], "start_date" | "end_date">,
) {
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
  return /^(?:[A-Z]{2,3}\/)+[A-Z]{2,3}$/.test(value) ||
    value.startsWith("#") ||
    value.startsWith("Team ") ||
    value.startsWith("the ") ||
    value.length < 5
    ? value
    : "the " + value;
}

// These IDs filter each appearance, not a list of subjects to compare.
// Even one game can match a list of several possible opponents.
const alternatives = new Intl.ListFormat("en", { type: "disjunction" });
export function clubList(
  ids: number[],
  names?: Parameters<typeof namesFor>[2],
  season?: Parameters<typeof teamSubject>[2],
  combined = false,
) {
  return (combined ? together : alternatives).format(
    ids.map((id) => {
      if (season && ids.length > 1) {
        const code = studyTeam(id, season);
        if (code) return code;
      }
      const label = namesFor([id], "teams", names);
      return clubName(
        season && ids.length === 1 ? teamSubject(id, label, season) : label,
      );
    }),
  );
}

// A shooting count is a number of makes or attempts. A shooting
// percentage is a rate, never a number of extra shots.
export function shootingPhrase(
  metric: string,
  value: string,
  basis: "average" | "total" | "rate",
) {
  if (basis === "rate") {
    if (metric === "fta_rate")
      return { verb: " had a free throw attempt rate of ", figure: value };
    if (efficiency(metric))
      return {
        verb: " had " + efficiencyLabel(metric) + " of ",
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
  fta: "FTA",
  fga: "FGA",
  fg3a: "three-point attempts",
  fg3m: "made threes",
  minutes: "MIN",
  double_double: "double-double",
  triple_double: "triple-double",
};
export function scoreFilter({ stat }: Threshold) {
  return (
    stat === "abs_margin" ||
    stat === "final_abs_margin" ||
    stat === "margin" ||
    stat === "final_margin"
  );
}

export function conditionStat(
  t: Threshold,
  period?: PeriodScope | null,
  teamSubject?: boolean,
) {
  const signed = t.stat === "margin" || t.stat === "final_margin";
  const label = metricLabels[t.stat];
  const show = (n: number) =>
    signed && n !== 0
      ? (n < 0 ? "−" : "+") + Math.abs(n)
      : !percentages.has(t.stat)
        ? String(n)
        : advanced.has(t.stat)
          ? n + "%"
          : asPercent.format(n);
  const { min_value: lo, max_value: hi } = t;
  if (
    (t.stat === "triple_double" || t.stat === "double_double") &&
    lo === 1 &&
    !t.strict_min &&
    hi == null &&
    (!t.owner || t.owner === "subject")
  ) {
    const tag = compactStat[t.stat];
    return { words: "a " + tag, tag, event: tag };
  }
  const exact = lo != null && lo === hi && !t.strict_min && !t.strict_max;
  const lower = lo == null ? "" : show(lo),
    upper = hi == null ? "" : show(hi);
  // A non-negative box count bounded above by zero is exactly zero.
  // Signed margins, shooting rates and missing credits have other meanings.
  const zero =
    hi === 0 &&
    !t.strict_max &&
    (lo == null || (lo === 0 && !t.strict_min)) &&
    [
      "pts",
      "reb",
      "oreb",
      "dreb",
      "ast",
      "stl",
      "blk",
      "tov",
      "pf",
      "fgm",
      "fg3m",
      "ftm",
      "fga",
      "fg3a",
      "fta",
    ].includes(t.stat);
  const range = zero
    ? "no"
    : exact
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
  // A signed differential belongs to one side. An absolute gap is
  // symmetric. Neither refers to the player's personal plus-minus.
  if (scoreFilter(t) || isShooting(t.stat)) {
    const bounds = exact
      ? "= " + lower
      : [
          lo != null && (t.strict_min ? "> " : "≥ ") + lower,
          hi != null && (t.strict_max ? "< " : "≤ ") + upper,
        ]
          .filter(Boolean)
          .join(" & ");
    if (isShooting(t.stat)) {
      const code =
        period === "quarters"
          ? "Quarter"
          : period === "halves"
            ? "Half"
            : (period ?? "Game");
      return {
        range,
        words: team + gameLabel(t.stat) + " of " + range,
        tag: team + code + " " + gameLabel(t.stat) + " " + bounds,
      };
    }
    const final = t.stat.startsWith("final_") || !period;
    const clock = final
      ? "Final"
      : period === "quarters"
        ? "Quarter"
        : period === "halves"
          ? "Half"
          : period;
    const qualifier = final
      ? "final"
      : period === "quarters"
        ? "quarter"
        : period === "halves"
          ? "half"
          : periodName[period];
    const kind = signed ? "differential" : "margin";
    const side = signed ? team : "";
    const points = exact && Math.abs(lo) === 1 ? " point" : " points";
    return {
      range,
      words:
        "a" +
        (side === "opponent " ? "n " : " ") +
        side +
        qualifier +
        " " +
        kind +
        " of " +
        range +
        points,
      tag: side + clock + " " + kind + " " + bounds + (signed ? "" : points),
    };
  }
  // This clock is the team's schedule, even when selecting appearances
  // for an individual. A player's missed games are not extra team rest.
  if (t.stat === "rest_advantage" && !team) {
    const more = (lo === 1 && !t.strict_min) || (lo === 0 && t.strict_min);
    const less = (hi === -1 && !t.strict_max) || (hi === 0 && t.strict_max);
    const comparison =
      more && hi == null
        ? "more rest than the opponent"
        : less && lo == null
          ? "less rest than the opponent"
          : exact && lo === 0
            ? "the same rest as the opponent"
            : undefined;
    if (comparison)
      return {
        range,
        words: comparison,
        tag:
          (teamSubject ? "" : "Team · ") +
          comparison[0].toUpperCase() +
          comparison.slice(1),
      };
  }
  if (t.stat === "rest" && !team) {
    const none =
      hi === 0 && !t.strict_max && (lo == null || (lo === 0 && !t.strict_min));
    const unit = /(?:^| )1$/.test(range) ? "day off" : "days off";
    return {
      range,
      words: none ? "no days off" : range + " " + unit,
      tag:
        (teamSubject ? "" : "Team rest · ") +
        (none ? "No days off" : short + " " + (exact ? unit : "days off")),
    };
  }
  const singular = /(?:^| )1$/.test(range);
  const unit = singular
    ? label
        .toLowerCase()
        .replace(
          /(attempt|point|rebound|assist|minute|steal|block|turnover|foul)s$/,
          "$1",
        )
    : label.toLowerCase();
  const tag = compactStat[t.stat];
  const mark =
    (singular ? tag?.replace(/s$/, "") : tag) ??
    (label.includes(" ") && !percentages.has(t.stat)
      ? label
      : gameLabel(t.stat));
  const shot = !team && shootingPhrase(t.stat, range, "total");
  const amountFirst =
    !percentages.has(t.stat) &&
    ![
      "plus_minus",
      "rest_advantage",
      "conference_rank",
      "division_rank",
    ].includes(t.stat);
  return {
    range,
    words:
      shot && t.stat.endsWith("m")
        ? shot.figure
        : amountFirst
          ? range + " " + team + unit
          : team + unit + " of " + range,
    tag: zero
      ? "No " + team + unit
      : amountFirst
        ? (exact ? "Exactly " : "") + short + " " + team + mark
        : team + mark + " " + short,
  };
}

// Use a verb only when the threshold belongs to the named subject.
// The same games can define a streak or the numerator of a frequency.
function actionParts(
  t: Threshold,
  { words, range }: ReturnType<typeof conditionStat>,
) {
  if (!t.owner || t.owner === "subject") {
    const shot = range && shootingPhrase(t.stat, range, "total");
    if (shot) return { verb: shot.verb.trim(), object: shot.figure };
    if (t.stat === "pts") return { verb: "scored", object: words };
    const shots = {
      fg_pct: "from the field",
      fg3_pct: "from three",
      ft_pct: "from the line",
    };
    if (
      range &&
      (t.stat === "fg_pct" || t.stat === "fg3_pct" || t.stat === "ft_pct")
    )
      return { verb: "shot", object: range + " " + shots[t.stat] };
    if (t.stat === "blk")
      return {
        verb: "blocked",
        object: words.replace(/blocks?$/, (n) =>
          n === "block" ? "shot" : "shots",
        ),
      };
    if (t.stat === "minutes") return { verb: "played", object: words };
  }
  return { verb: "had", object: words };
}

export function thresholdActions(
  stats: Threshold[],
  period?: PeriodScope | null,
) {
  return actionLine(stats.map((t) => actionParts(t, conditionStat(t, period))));
}
function actionLine(actions: { verb: string; object: string }[]) {
  if (
    actions.length &&
    actions.every((a) => a.object && a.verb === actions[0].verb)
  )
    return (
      actions[0].verb + " " + together.format(actions.map((a) => a.object))
    );
  return together.format(
    actions.map((a) => (a.object ? a.verb + " " + a.object : a.verb)),
  );
}
export function thresholdAction(t: Threshold) {
  return thresholdActions([t]);
}

// Only voice a win or loss when the sign is proven. A Q4 differential
// of at most +5, for example, also admits a tie and every Q4 loss.
function decisionBy(
  t: Threshold,
  period?: PeriodScope | null,
  team?: boolean,
  final?: "W" | "L",
) {
  const { stat, min_value: lo, max_value: hi } = t;
  const bound = lo ?? hi;
  if (!scoreFilter(t) || !bound || (lo != null && hi != null)) return;
  const part = stat.startsWith("final_") ? null : period;
  const absolute = stat === "abs_margin" || stat === "final_abs_margin";
  const won = bound > 0 !== (t.owner === "opponent");
  const lower = lo != null;
  const minimum = lower === bound > 0;
  const strict = lower ? t.strict_min : t.strict_max;
  const test = minimum
    ? strict
      ? "more than "
      : "at least "
    : strict
      ? "less than "
      : "at most ";
  const by = "by " + test + plural(Math.abs(bound), "point");
  if (!part)
    return final && (absolute || won === (final === "W")) ? by : undefined;
  if (
    !minimum ||
    absolute ||
    part === "quarters" ||
    part === "halves" ||
    team == null
  )
    return;
  const clock =
    part === "OT" ? "overtime" : "the " + periodName[part].replace("-", " ");
  return (
    "when " +
    (team ? "they" : "his team") +
    (won ? " won " : " lost ") +
    clock +
    " " +
    by
  );
}

function statClause(
  conditions: Threshold[],
  words: string[],
  team?: boolean,
  period?: PeriodScope | null,
) {
  const [test] = conditions;
  if (conditions.length === 1 && test) {
    const named = setting(test);
    if (named) return named.phrase;
  }
  const side = conditions[0]?.owner;
  if (
    team === false &&
    conditions.length === 1 &&
    (conditions[0].stat === "rest" ||
      conditions[0].stat === "rest_advantage") &&
    (!side || side === "subject")
  )
    return "when his team had " + words[0];
  if (
    team != null &&
    conditions.length === 1 &&
    (!side || side === "subject") &&
    ["fg_pct", "fg3_pct", "ft_pct"].includes(conditions[0].stat)
  ) {
    return (
      (team ? "when they " : "when he ") + thresholdActions(conditions, period)
    );
  }
  if (
    (side === "opponent" || side === "team") &&
    conditions.every((c) => c.owner === side)
  ) {
    const actor =
      side === "opponent"
        ? "opponents"
        : team == null
          ? "the team"
          : team
            ? "they"
            : "his team";
    return (
      "when " +
      actor +
      " " +
      thresholdActions(
        conditions.map((t) => ({ ...t, owner: "subject" })),
        period,
      )
    );
  }
  return words.length ? "with " + together.format(words) : "";
}

function setting(t: Threshold) {
  const lo = t.min_value,
    hi = t.max_value;
  if (
    t.stat === "rest" &&
    t.owner !== "opponent" &&
    hi === 0 &&
    !t.strict_max &&
    (lo == null || (lo === 0 && !t.strict_min))
  ) {
    return {
      tag: "Back-to-back · 2nd night",
      phrase: "on the second night of a back-to-back",
    };
  }
  if (
    t.stat === "standing_pct" &&
    t.owner === "opponent" &&
    (lo != null) !== (hi != null)
  ) {
    const n = lo ?? hi!;
    const cutoff = (
      Number.isSafeInteger(n * 1000) ? n.toFixed(3) : String(n)
    ).replace(/^0\./, ".");
    const bound =
      lo != null
        ? t.strict_min
          ? "above"
          : "at or above"
        : t.strict_max
          ? "below"
          : "at or below";
    return {
      tag: "Opponents " + bound + " " + cutoff,
      phrase: "against teams " + bound + " " + cutoff,
    };
  }
}

// Verbalize one level only. A complete Boolean expression that cannot
// be voiced unambiguously remains in the ordered condition labels.
function alternateTests(
  step: Extract<Step, { op: string }>,
  period?: PeriodScope | null,
  team?: boolean,
) {
  const fields = step.conditions.filter((x) => "stat" in x);
  if (
    !fields.length ||
    fields.length !== step.conditions.length ||
    fields.some((x) => x.owner && x.owner !== "subject")
  )
    return;
  if (step.op === "not") {
    const [t] = fields;
    // With no attempts neither a percentage test nor its inverse
    // can qualify. Avoid implying a complementary sample.
    if (percentages.has(t.stat) || t.stat === "fta_rate") return;
    if (fields.length !== 1 || (t.min_value != null) === (t.max_value != null))
      return;
    const inverse: Threshold =
      t.min_value != null
        ? { stat: t.stat, max_value: t.min_value, strict_max: !t.strict_min }
        : { stat: t.stat, min_value: t.max_value, strict_min: !t.strict_max };
    const phrase = conditionStat(inverse, period, team);
    return {
      phrase:
        "with " +
        phrase.words.replace(
          /^less than (?=\d+ (?:point|assist|rebound|turnover|steal|block|foul)s?\b)/,
          "fewer than ",
        ),
      tag: phrase.tag,
    };
  }
  const list = new Intl.ListFormat("en", {
    type: step.op === "or" ? "disjunction" : "conjunction",
  });
  const items = fields.map((t) => conditionStat(t, period, team));
  return {
    phrase: "with " + list.format(items.map((x) => x.words)),
    tag: list.format(items.map((x) => x.tag)),
  };
}

export function countedSample(
  a: Pick<
    import("./answer").Facts,
    "steps" | "identities" | "period" | "subject" | "scope"
  >,
) {
  const q = a.scope;
  const parts = sampleParts(
    a.steps,
    { identities: a.identities },
    a.period,
    a.subject === "team",
  );
  if (!parts || !q) return;
  const suffix = [
    a.subject === "player" &&
      q.team_ids?.length &&
      "for " + clubList(q.team_ids, a.identities, q),
    q.opponent_ids?.length &&
      "against " + clubList(q.opponent_ids, a.identities, q),
    parts.suffix,
  ]
    .filter(Boolean)
    .join(" ");
  return {
    noun: parts.noun,
    suffix,
    phrase: [parts.noun, suffix].filter(Boolean).join(" "),
  };
}

// The requested dates as the end of a sentence.
export function datesPhrase(q: Parameters<typeof dateCondition>[0]) {
  const dates = dateCondition(q);
  return dates && " " + (q.end_date ? dates : dates.replace("from", "since"));
}

// Every condition on a ranked field, in words. A selection prose cannot
// carry is named as one, never dropped from the finding.
export function conditionPhrase(
  a: Pick<
    import("./answer").Facts,
    "steps" | "identities" | "period" | "subject" | "scope"
  >,
): string {
  const { scope: q, steps } = a;
  if (!q) return "";
  const when = datesPhrase(q);
  const other = " in the selected games" + when;
  const clock = "window" in q ? q.window : undefined;
  if (
    q.game_ids?.length ||
    ("kind" in q && (q.boundary || q.member || q.shots))
  )
    return other;
  const words = (part: typeof steps) => {
    // Rookie status describes the player, so it can lead any condition.
    const own = part.filter(
      (s) =>
        !("field" in s && s.field === "rookie" && s.value === "yes") ||
        s.side === "opponent",
    );
    const sample = countedSample({ ...a, steps: own });
    return sample && { ...sample, own, rookie: own.length < part.length };
  };
  const at = steps.findIndex((s) => "last" in s);
  const step = steps[at];
  const last =
    step && "last" in step
      ? step.last
      : clock?.mode === "last" &&
          (clock.clock ?? "appearance") === "appearance" &&
          !clock.after?.length &&
          clock.min_age == null &&
          clock.max_age == null
        ? clock.size
        : undefined;
  if (clock && !last && clock.mode !== "rolling" && clock.mode !== "running")
    return other;
  if (at >= 0 && (at < steps.length - 1 || clock)) return other;
  const sample = words(at < 0 ? steps : steps.slice(0, at));
  if (!sample) return other;
  const { noun, suffix, phrase, own, rookie } = sample;
  if (last)
    return (
      (rookie ? " as a rookie" : "") +
      " in their last " +
      sampleCount(last, noun).replace(/^1 /, "") +
      (suffix ? " " + suffix : "") +
      when
    );
  const plain =
    !own.length ||
    (own.length === 1 && "field" in own[0] && own[0].field === "role");
  return (
    (rookie ? " as a rookie" : "") +
    (noun === "games" &&
    plain &&
    !(own.length && (q.team_ids?.length || q.opponent_ids?.length))
      ? suffix && " " + suffix
      : " in " + phrase) +
    when
  );
}

/** The seasons a best was chosen from, always with their competition. */
export function searchedSeasons(
  q: { season: string; end_season?: string | null; season_type: string },
  axis = false,
) {
  const kind = q.season_type.toLowerCase();
  if (q.end_season && q.end_season !== q.season)
    return (axis ? "" : " during the " + kind) + " from " + seasonSpan(q);
  return axis ? "" : " in the " + seasonSpan(q) + " " + kind;
}

// Only combine predicates within the same window. A last-N step is an
// operation on the population built so far, not a movable description.
export function sampleParts(
  steps: Step[],
  r: Pick<GameResult, "identities">,
  period?: PeriodScope | null,
  team?: boolean,
) {
  const tags: string[] = [],
    details: string[] = [],
    stats: string[] = [],
    conditions: Threshold[] = [];
  let outcome: "W" | "L" | undefined,
    venue = "";
  for (const step of steps) {
    if ("stat" in step) {
      const { words, tag } = conditionStat(step, period, team);
      stats.push(words);
      conditions.push(step);
      tags.push(setting(step)?.tag ?? tag);
    } else if ("op" in step) {
      const alt = alternateTests(step, period, team);
      if (
        !alt ||
        details.length ||
        stats.length ||
        steps.some((s) => !("op" in s || "venue" in s || "wl" in s))
      )
        return;
      details.push(alt.phrase);
      tags.push(alt.tag);
    } else if ("wl" in step && !outcome) {
      outcome = step.wl;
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
      const actions: ReturnType<typeof actionParts>[] = [];
      const limits: string[] = [];
      for (const c of step.conditions) {
        if ("stat" in c) {
          const stat = conditionStat(c);
          actions.push(actionParts(c, stat));
          limits.push(stat.tag);
        } else if (
          c.field === "role" &&
          (c.value === "bench" || c.value === "starter")
        ) {
          const label = c.value === "bench" ? "came off the bench" : "started";
          actions.push({ verb: label, object: "" });
          limits.push(label);
        } else return;
      }
      details.push("when " + person + " " + actionLine(actions));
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
        clubList(step.ids, r.identities);
      const code =
        step.ids.length === 1 &&
        r.identities?.teams.find((team) => team.id === step.ids[0])?.abbr;
      details.push(label);
      tags.push(
        code ? (step.side === "opponent" ? "vs " : "for ") + code : label,
      );
    } else if ("field" in step && step.field === "round") {
      const label = roundName(step);
      if (!label) return;
      tags.push(label);
      details.push("in the " + label);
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
      (step.field === "conference" || step.field === "division")
    ) {
      const group =
        step.field === "division"
          ? step.value + " Division"
          : (step.value === "East"
              ? "Eastern"
              : step.value === "West"
                ? "Western"
                : step.value) + " Conference";
      if (step.side === "opponent") {
        tags.push("Against " + group + " teams");
        details.push("against the " + group);
      } else {
        tags.push("For " + group + " teams");
        details.push(
          team
            ? "as a member of the " + group
            : "for " +
                (/^[AEIOU]/.test(group) ? "an " : "a ") +
                group +
                " team",
        );
      }
    } else {
      // Keep unfamiliar predicates lossless. They are explained separately
      // instead of treating an arbitrary expression as prose.
      return;
    }
  }
  const decision =
    conditions.length === 1
      ? decisionBy(conditions[0], period, team, outcome)
      : undefined;
  const result = outcome && resultWord(outcome, period);
  const noun = [venue, result || "games"].filter(Boolean).join(" ");
  const qualifiers = tags.join(" · ");
  if (venue || result) tags.unshift([venue, result].filter(Boolean).join(" "));
  return {
    noun,
    decision,
    qualifiers,
    tag: tags.join(" · "),
    suffix: [
      ...details,
      decision ?? statClause(conditions, stats, team, period),
    ]
      .filter(Boolean)
      .join(" "),
    stats,
    details,
  };
}
export function windowCount(
  q: Pick<GameResult["request"], "subject" | "period">,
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
    (team ? "" : " with a " + periodName[q.period] + " appearance")
  );
}
export function windowAvailability(w: SelectedWindow) {
  if (w.slots >= w.size || w.unit === "appearance") return;
  return (
    plural(w.slots, w.unit === "team" ? "team game" : "day") + " available"
  );
}

export function gameScope(
  r: GameResult,
  count = r.rows[0].sample.performances,
) {
  return describeSample(r.request, name(r.rows[0]), count, r);
}

// Both protocols apply steps from left to right. Share the same window,
// opponent and chronological language without inventing an engine request.
export function describeSample(
  q: Pick<
    GameResult["request"],
    | "subject"
    | "period"
    | "steps"
    | "season"
    | "season_type"
    | "end_season"
    | "team_ids"
    | "opponent_ids"
    | "start_date"
    | "end_date"
  > &
    Partial<Pick<GameResult["request"], "calculation">>,
  player: string,
  count: number,
  r: Pick<GameResult, "identities" | "notes" | "note_info" | "selection_count">,
  clock?: SelectedWindow | Pick<SelectedWindow, "mode" | "size">,
) {
  const { identities } = r;
  const team = q.subject === "team";
  const who = team ? clubName(player) : player;
  const first = clock?.mode === "first";
  const selected = clock && "unit" in clock ? clock : undefined;
  const window = clock
    ? q.steps.length
    : q.steps.findIndex((step) => "last" in step);
  const before = sampleParts(
    window < 0 ? q.steps : q.steps.slice(0, window),
    r,
    q.period,
    team,
  );
  const after =
    window < 0
      ? undefined
      : sampleParts(
          selected?.after ?? q.steps.slice(window + 1),
          r,
          q.period,
          team,
        );
  const last = q.steps[window];
  const limit = clock?.size ?? (last && "last" in last ? last.last : undefined);
  if (!before || (limit && (!after || count > limit))) return;
  const own = !team && q.team_ids?.length ? q.team_ids : undefined;
  const combined = !!own && own.length > 1 && count >= own.length;
  const clubs = own
    ? "for " +
      clubList(own, identities, q, combined) +
      (combined ? " combined" : "")
    : "";
  const rival = q.opponent_ids?.length
    ? clubList(q.opponent_ids, identities, q)
    : "";
  const opponent =
    q.opponent_ids?.length === 1
      ? namesFor(q.opponent_ids, "teams", identities)
      : rival;
  const teamRecord = team && q.calculation === "record";
  const against = opponent ? "against " + rival : "";
  const matchup = [clubs, against].filter(Boolean).join(" ");
  const order = first ? "first" : "last";
  const ordinalCount = (label: string) =>
    limit === 1 ? label.replace(/^1 /, "") : label;
  let tag =
    opponent && !(team && limit)
      ? team && !teamRecord
        ? "Against " + opponent
        : "vs " +
          (identities?.teams.find(
            (t) => t.id === q.opponent_ids?.[0] && q.opponent_ids.length === 1,
          )?.abbr ?? opponent)
      : limit
        ? (first ? "First " : "Last ") +
          ordinalCount(sampleCount(limit, before.noun))
        : before.tag;
  if (opponent && window < 0 && q.steps.length === 1 && "venue" in q.steps[0])
    tag = before.tag + " · " + tag;
  const filtered = selected
    ? !!selected.age ||
      !!selected.after.length ||
      selected.unit !== "appearance"
    : window >= 0 && window < q.steps.length - 1;
  let contextGames, leadIn, focus, selection;
  const population = (size: number) =>
    selected?.debut && first
      ? plural(size, "career appearance")
      : limit
        ? windowCount(q, size, before.noun)
        : sampleCount(size, before.noun);
  if (selected?.debut && first) tag = selected.label;
  let games = [population(count), matchup, before.suffix]
    .filter(Boolean)
    .join(" ");
  const possessive = team ? "their" : "his";
  // A full team opponent is in the sentence. Short styles have
  // no sentence, so keep the opponent tag and omit it from the count.
  if (!limit && team && opponent && !teamRecord) {
    contextGames = [population(count), before.suffix].filter(Boolean).join(" ");
    const code =
      q.opponent_ids?.length === 1 &&
      identities?.teams.find((t) => t.id === q.opponent_ids![0])?.abbr;
    focus = code ? "vs " + code : "";
  }
  if (limit && after) {
    // Only a verified position count can establish how many games
    // entered a window with a later filter. Otherwise keep the cap.
    const cap = population(limit);
    const { selection_count: n } = r;
    const entered =
      !clock &&
      !q.period &&
      filtered &&
      n != null &&
      Number.isSafeInteger(n) &&
      n >= count &&
      n <= limit
        ? n
        : undefined;
    const full = (entered ?? count) === limit;
    const range = full
      ? (first ? "First " : "Last ") + cap
      : "Looking back up to " + cap;
    const origin = [matchup, before.suffix].filter(Boolean).join(" ");
    if (selected && selected.unit !== "appearance") {
      // Team games are selected before any box restrictions. Calendar
      // intervals are anchored to the filtered game dates, and can then be
      // narrowed again. Neither unit counts the player's appearances.
      const schedule = selected.unit === "team";
      const all = sampleParts(
        [...q.steps, ...selected.after],
        r,
        q.period,
        team,
      );
      if (!all) return;
      const gameCount =
        schedule && !team && all.noun === "games" && !q.period
          ? plural(count, "appearance")
          : windowCount(q, count, all.noun);
      const basis = schedule ? against : matchup;
      games = [gameCount, basis, all.suffix].filter(Boolean).join(" ");
      const qualified = !schedule && selected.after.length && before.tag;
      tag = [qualified, selected.label, windowAvailability(selected)]
        .filter(Boolean)
        .join(" · ");
    } else if (selected && filtered) {
      const chosen = [
        sampleCount(count, after.noun),
        selected.age,
        after.suffix,
      ]
        .filter(Boolean)
        .join(" ");
      const available = selected.slots === limit;
      const prefix = (first ? "First " : "Last ") + cap;
      tag = [prefix, origin, !available && "requested"]
        .filter(Boolean)
        .join(" ");
      games = [
        chosen,
        "among " + possessive,
        available && order,
        population(selected.slots),
        origin,
      ]
        .filter(Boolean)
        .join(" ");
      contextGames = available ? chosen : games;
    } else if (!filtered) {
      if (full)
        games = [possessive + " " + order + " " + ordinalCount(cap), origin]
          .filter(Boolean)
          .join(" ");
      // Qualifiers that define the window belong before the cap, even
      // when there are fewer matches than requested. A later filter is
      // different (e.g. 4 games against a team vs 4 of the last 5 games).
      if (clock && !full) {
        tag = [(first ? "First " : "Last ") + cap, origin, "requested"]
          .filter(Boolean)
          .join(" ");
      } else if (origin && !full && !q.period) {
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
      if (entered && !full) {
        tag = [
          "Last " + cap + " requested",
          population(entered) + " available",
          origin,
        ]
          .filter(Boolean)
          .join(" · ");
        games = [
          contextGames,
          "among " + possessive,
          population(entered),
          origin,
        ]
          .filter(Boolean)
          .join(" ");
      } else if (full) {
        games = [
          contextGames,
          "among " + possessive + " " + order + " " + cap,
          origin,
        ]
          .filter(Boolean)
          .join(" ");
      } else {
        // Carry both operations into the spoken sentence. Keep the window
        // in the heading for styles that omit the sentence instead.
        leadIn = tag + ", ";
        // A downstream restriction can hide how many games actually
        // entered the window. Name the clock and show the evaluation
        // order separately from the resulting game count.
        const base =
          !team && before.noun === "games" ? "appearances" : before.noun;
        if (after.tag)
          selection = [
            "Most recent " + base + " (up to " + limit + ")",
            origin,
            "→",
            after.tag.replace(/^./, (c) => c.toUpperCase()),
          ]
            .filter(Boolean)
            .join(" ");
        games = contextGames;
      }
      focus =
        window === 0 && !origin && after.tag
          ? entered === limit
            ? "Last " +
              cap +
              " → " +
              after.tag.replace(/^./, (c) => c.toUpperCase())
            : entered
              ? undefined
              : "Last " + cap + " requested · " + after.tag
          : after.tag;
    } else {
      const from = [
        full
          ? possessive + " " + order + " " + cap
          : "the most recent " +
            (q.period
              ? population(limit).replace(/^[\d,]+ /, "")
              : before.noun) +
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
  const career = !!q.end_season && !!notice(r, "career");
  const multi = q.end_season && q.end_season !== q.season;
  const season = seasonSpan(q);
  const when = career
    ? "in the " + q.season_type.toLowerCase()
    : multi
      ? "from " + season + " (" + q.season_type.toLowerCase() + ")"
      : (limit &&
        !filtered &&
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
    selection,
    focus,
    tag,
    when,
    career,
    queryDates,
    before,
    filtered,
    limit,
    matchup,
    opponent: rival,
  };
}
