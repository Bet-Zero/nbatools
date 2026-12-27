import { metricLabels, type GameResult } from "../../api/search";
import {
  amount,
  basketballNumber,
  displayUnit,
  placement,
  plural,
  valueText,
} from "../../lib/resultDisplay";
import { groups, seasonSpan } from "../../lib/search";
import {
  clubName,
  conditionStat,
  shortDate,
  sampleParts,
  shootingPhrase,
  thresholdAction,
} from "./gameScope";
import type { planGame } from "./presentation";
import { sampleCount } from "./split";
import { boxAverages, boxCount, shot } from "./lineStory";

type Finding = NonNullable<ReturnType<typeof planGame>>;
const named = (who: string, team: boolean) =>
  team ? clubName(who).replace(/^the /, "The ") : who;

function performance(r: GameResult, plan: Extract<Finding, { kind: "game" }>) {
  const { request: q } = r;
  const { row, subject, opponent, result, score } = plan.games[0];
  const value = valueText(r, row);
  const ties = plan.selected ? 1 : placement(r, row).tied;
  if (ties > 1 && !plan.named)
    return (
      plural(ties, "performance") +
      " tied for " +
      (q.rank === "asc" ? "the lowest" : "the highest") +
      " mark at " +
      value +
      " " +
      displayUnit(r) +
      "."
    );
  if (!subject || !row.sample.start_date) return;
  const date = " on " + shortDate(row.sample.start_date) + ".";
  if (score)
    return score.winner + " beat " + score.loser + " " + score.points + date;
  if (
    q.metric === "combined_pts" &&
    row.sample.performances === 2 &&
    q.subject === "team"
  )
    return (
      subject.replace(" vs ", " and ") +
      " combined for " +
      value +
      " points" +
      date
    );
  const who = named(subject, q.subject === "team");
  const open = !plan.selected && plan.named && !placement(r, row).tiesCertain;
  const end = open
    ? " in " + plural(ties, "confirmed game") + "."
    : ties > 1
      ? " in each of " + plural(ties, "game") + "."
      : (result ? " in a " + (result === "W" ? "win" : "loss") : "") +
        (opponent ? " against " + opponent : "") +
        date;
  const stat = metricLabels[q.metric].toLowerCase();
  if (shot[q.metric])
    return who + " shot " + value + " " + shot[q.metric] + end;
  const shooting = shootingPhrase(
    q.metric,
    value,
    q.calculation === "rate" ? "rate" : "total",
  );
  if (shooting) return who + shooting.verb + shooting.figure + end;
  if (q.metric === "pts")
    return (
      who + " scored " + value + (value === "1" ? " point" : " points") + end
    );
  if (q.metric === "minutes")
    return who + " played " + value + " minutes" + end;
  if (q.metric === "opp_pts")
    return who + " allowed " + value + " points" + end;
  if (q.metric === "margin" && result && !open && ties === 1) {
    const margin = row.answer_value ?? row.value;
    if (
      typeof margin === "number" &&
      Number.isSafeInteger(margin) &&
      margin !== 0 &&
      margin > 0 === (result === "W")
    ) {
      const side =
        q.subject === "team"
          ? who
          : who + (who.endsWith("s") ? "’ team" : "’s team");
      return (
        side +
        (result === "W" ? " won" : " lost") +
        (opponent ? " against " + opponent : "") +
        " by " +
        plural(Math.abs(margin), "point") +
        date
      );
    }
  }
  if (q.metric === "margin" || q.metric === "abs_margin" || stat.includes("%"))
    return who + " recorded " + value + " " + displayUnit(r) + end;
  return (
    who +
    " had " +
    value +
    " " +
    (value === "1" ? stat.replace(/s$/, "") : stat) +
    end
  );
}

function streak(
  r: GameResult,
  p: Extract<Finding, { kind: "streaks" | "streak" }>,
) {
  const { request: q } = r;
  const [s] = q.steps;
  const two = q.steps.length === 2 && q.steps.find((t) => "wl" in t);
  const stat = q.steps.find((t) => "stat" in t);
  if (
    !p.who ||
    (q.steps.length !== 1 && !(two && stat)) ||
    q.opponent_ids?.length ||
    (q.team_ids?.length && q.subject !== "team") ||
    q.min_attempts ||
    q.game_ids?.length ||
    q.start_date ||
    q.end_date ||
    q.period
  )
    return;
  const who = named(p.who, q.subject === "team");
  const threshold = stat ? conditionStat(stat).words : undefined;
  const event =
    threshold === "a triple-double" || threshold === "a double-double"
      ? threshold.slice(2)
      : "";
  const decision = two || ("wl" in s ? s : undefined);
  const outcome = decision ? (decision.wl === "W" ? "win" : "loss") : "";
  if (!threshold && !outcome) return;
  const noun = outcome || event || "game";
  const test = threshold && (!event || outcome) ? " with " + threshold : "";
  const length = p.kind === "streaks" ? q.minimum : Number(r.rows[0].value);
  if (!length) return;
  if (p.kind === "streak" && stat && !event && !decision)
    return (
      who +
      " " +
      thresholdAction(stat) +
      " in " +
      amount(length) +
      (length === 1 ? " game" : " straight games")
    );
  const run =
    (length > 1 ? " straight " : " ") +
    (length === 1 ? noun : noun === "loss" ? "losses" : noun + "s") +
    test;
  if (p.kind === "streaks")
    return (
      who +
      " had " +
      plural(p.count, "streak") +
      " of " +
      (length > 1 ? "at least " : "") +
      length +
      run
    );
  return (
    who +
    (q.sequence === "longest" ? " put together " : " recorded ") +
    amount(length) +
    run
  );
}

function firstPlace(r: GameResult, plan: Extract<Finding, { kind: "leader" }>) {
  const { request: q } = r;
  const { row, possible, value } = plan.entries[0];
  const who = q.subject === "team" ? row.team_name : row.player_name;
  const metric = q.analysis
    ? plan.unit
    : (q.calculation === "total" ? "total " : "") +
      metricLabels[q.metric].toLowerCase() +
      (q.calculation === "average" ? " per game" : "");
  if (plan.entries.length > 1 || plan.more)
    return { sentence: "The tie for first in " + metric + " is confirmed." };
  if (!who) return;
  const team =
    q.team_ids?.length === 1 && q.subject !== "team"
      ? r.identities?.teams.find((t) => t.id === q.team_ids?.[0])?.name
      : undefined;
  const [step] = q.steps;
  const missed =
    q.steps.length === 1 &&
    "player_id" in step &&
    step.state === "missed" &&
    !step.reason &&
    !step.conditions?.length &&
    step.side !== "opponent"
      ? r.identities?.players.find((x) => x.id === step.player_id)?.name
      : undefined;
  const suffix = team && missed ? " in games " + missed + " missed" : "";
  const order =
    q.rank === "asc"
      ? " had the lowest " + metric
      : " led" + (team ? " " + clubName(team) : "") + " in " + metric;
  const note = possible || !value ? " The exact figure is uncertain." : "";
  const specific =
    team &&
    missed &&
    q.subject !== "team" &&
    q.rank === "desc" &&
    !q.analysis &&
    !q.min_attempts &&
    q.minimum === 1 &&
    !q.opponent_ids?.length &&
    !q.game_ids?.length &&
    !q.player_ids?.length &&
    !q.start_date &&
    !q.end_date &&
    !q.limit &&
    !q.period &&
    (!q.basis || q.basis === "game");
  return {
    sentence: named(who, q.subject === "team") + order + suffix + "." + note,
    specific,
  };
}

// One subject, partitioned by time, opponent or another dimension.
// The complete qualified sample comes from the response, never from the
// endpoints, an average of group averages, or just the rows on this page.
function acrossGroups(r: GameResult, who: string) {
  const { request: q, qualified: s } = r;
  const team = q.subject === "team",
    ids = team ? q.team_ids : q.player_ids;
  const n = s.games;
  if (
    !n ||
    n !== s.performances ||
    n !== r.matched.games ||
    n !== r.matched.performances ||
    q.period ||
    q.minimum > 1 ||
    q.min_attempts ||
    q.limit ||
    q.rank ||
    r.drill != null ||
    ids?.length !== 1 ||
    (team ? s.teams : s.players) !== 1 ||
    r.rows.some((x) => (team ? x.team_id : x.player_id) !== ids[0])
  )
    return;
  if (q.calculation === "record") {
    const { wins: w, losses: l } = s;
    if (
      typeof w !== "number" ||
      typeof l !== "number" ||
      !Number.isSafeInteger(w) ||
      !Number.isSafeInteger(l) ||
      w < 0 ||
      l < 0 ||
      w + l !== n ||
      s.team_games !== n ||
      s.teams !== 1
    )
      return;
    return (team ? who : who + "’s team") + " went " + w + "–" + l;
  }
  if (
    q.calculation === "rate" &&
    shot[q.metric] &&
    typeof s.average === "number" &&
    Number.isFinite(s.average) &&
    s.denominator != null &&
    s.denominator > 0 &&
    s.numerator != null &&
    s.numerator >= 0 &&
    s.numerator <= s.denominator
  )
    return (
      who + " shot " + basketballNumber(s.average, true) + " " + shot[q.metric]
    );
  if (
    s.total == null ||
    !Number.isFinite(s.total) ||
    s.totals?.[q.metric] !== s.total
  )
    return;
  if (q.calculation === "total") {
    const count = boxCount(q.metric, s.total);
    if (count) return who + count.verb + count.figure;
  }
  if (
    q.calculation === "average" &&
    s.average != null &&
    Number.isFinite(s.average)
  ) {
    const v = basketballNumber(s.average);
    const action = shootingPhrase(q.metric, v, "average");
    if (action) return who + action.verb + action.figure;
    if (boxAverages.has(q.metric))
      return (
        who + " averaged " + v + " " + metricLabels[q.metric].toLowerCase()
      );
  }
}

// A plan supplies the statistical claims we can make. Never infer winners
// from preview order or aggregate a page to describe the whole population.
export function findingStory(r: GameResult, plan: Finding) {
  const { request: q } = r;
  const team = q.subject === "team";
  const season = seasonSpan(q) + " " + q.season_type.toLowerCase();
  const format = (scope: string) =>
    scope.replace(/\b(\d{4})-(\d{2})(?!-\d{2})\b/g, "$1–$2");
  const scope = format(plan.scope);
  function withSeason(line: string) {
    return plan.scope === season
      ? { sentence: line + " during the " + format(season) + ".", scope: "" }
      : { sentence: line + ".", scope };
  }
  const n = r.qualified.games;
  const who = "who" in plan && plan.who ? named(plan.who, team) : undefined;
  if (plan.kind === "leader") {
    const first = firstPlace(r, plan);
    return (
      first && {
        sentence: first.sentence,
        scope: first.specific ? format(season) : scope,
      }
    );
  }
  if (plan.kind === "provisional")
    return {
      sentence: plan.example
        ? "The leader among verified games could change as missing records are resolved."
        : "The available games do not settle who finished first or tied for the lead.",
      scope,
    };
  if (plan.kind === "game") {
    const sentence = performance(r, plan);
    return sentence && { sentence, scope };
  }
  if (plan.kind === "streaks" || plan.kind === "streak") {
    const sentence = streak(r, plan);
    if (sentence)
      return {
        sentence: sentence + " during the " + format(season) + ".",
        runSeason: format(season),
        scope:
          plan.kind === "streak" && q.minimum > 1
            ? "Minimum " + plural(q.minimum, "game") + " per streak"
            : "",
      };
    return {
      sentence: who
        ? who +
          " recorded " +
          (plan.kind === "streaks"
            ? plural(plan.count, "qualifying streak")
            : "a run of " + plural(Number(r.rows[0].value), "game")) +
          "."
        : "There were " + plural(r.group_count, "qualifying streak") + ".",
      scope,
    };
  }
  if (plan.kind === "calendar" || plan.kind === "breakdown") {
    const by = groups(q)
      .filter((k) => k !== (q.subject ?? "player"))
      .join();
    if (who && n && n === r.qualified.performances) {
      const result = acrossGroups(r, who);
      if (result) {
        const parts =
          !q.opponent_ids?.length &&
          !q.start_date &&
          !q.end_date &&
          !q.game_ids?.length &&
          !(team ? q.player_ids : q.team_ids)?.length &&
          sampleParts(q.steps, r);
        if (parts) {
          const field =
            by === "opponent"
              ? "against " + plural(r.group_count, "opponent")
              : "";
          const line = [
            result,
            "in",
            sampleCount(n, parts.noun),
            parts.suffix,
            field,
          ]
            .filter(Boolean)
            .join(" ");
          return q.end_season
            ? { sentence: line + ".", scope: format(season) }
            : {
                sentence: line + " during the " + format(season) + ".",
                scope: "",
              };
        }
        return {
          sentence: result + " in " + plural(n, "qualifying game") + ".",
          scope,
        };
      }
      if (by === "opponent")
        return withSeason(
          who +
            " faced " +
            plural(r.group_count, "opponent") +
            " in " +
            plural(n, "game"),
        );
      if (by === "month" || by === "season")
        return withSeason(
          who +
            " played " +
            plural(n, "game") +
            " across " +
            plural(r.group_count, by),
        );
      if (by === "venue" || by === "outcome" || by === "role")
        return withSeason(
          who +
            " played " +
            plural(n, "game") +
            " across the " +
            (by === "venue"
              ? "venues"
              : by === "outcome"
                ? "wins and losses"
                : "roles") +
            " shown",
        );
    }
    const point = plan.points[0];
    if (point && typeof point.row.value === "number")
      return {
        sentence:
          (who ? who + " recorded " : "The first result was ") +
          valueText(r, point.row) +
          " " +
          displayUnit(r) +
          " in " +
          plural(point.row.sample.performances, "game") +
          " (" +
          point.label +
          ").",
        scope,
      };
  }
  if (plan.kind === "performance" && who)
    return {
      sentence:
        who +
        " ranked first with " +
        valueText(r, r.rows[0]) +
        " " +
        displayUnit(r) +
        (plan.span
          ? " across " + plural(r.rows[0].sample.performances, "game")
          : " in one game") +
        ".",
      scope,
    };
  if (plan.kind === "measure" || plan.kind === "count") {
    const row = r.rows[0];
    if (plan.kind === "count")
      return {
        sentence:
          (who ? who + " had " : "There were ") +
          valueText(r, row) +
          " " +
          displayUnit(r) +
          " that met the conditions.",
        scope,
      };
    return {
      sentence:
        (who ?? "The selected side") +
        " recorded " +
        valueText(r, row) +
        " " +
        displayUnit(r) +
        " in " +
        plural(row.sample.performances, "game") +
        ".",
      scope,
    };
  }
}
