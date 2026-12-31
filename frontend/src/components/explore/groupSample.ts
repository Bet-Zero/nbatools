import { metricLabels, type GameResult } from "../../api/search";
import { groups, seasonSpan, describeScope } from "../../lib/search";
import { isComplete } from "../../lib/collection";
import { byGame } from "../../lib/gameSeries";
import { gameValue } from "../../lib/gameOrder";
import { sameGames } from "./singleSample";
import { rankedMatchup } from "./logs";
import {
  amount,
  basketballNumber,
  displayUnit,
  plural,
} from "../../lib/resultDisplay";
import { timeLabel } from "../../lib/groupDisplay";
import {
  clubName,
  dateCondition,
  dateSpan,
  gameScope,
  periodName,
  shortDate,
  sampleParts,
  shootingPhrase,
} from "./gameScope";
import { boxAverages, boxCount, shot } from "./linePhrase";
import { sampleCount } from "./split";

// An unranked game breakdown answers a different question from a best
// game. Pick recent examples only from a complete chronology. The summary
// always comes from the API's qualified sample, never a page of games.
export function gameBreakdown(r: GameResult) {
  const series = byGame(r, true);
  if (!series) return;
  const {
    request: q,
    qualified: s,
    rows: [first],
  } = r;
  const team = q.subject === "team";
  const who = (team ? first.team_name : first.player_name)!;
  const subject = team ? clubName(who).replace(/^the /, "The ") : who;
  const list = q.calculation === "games";
  const season = (seasonSpan(q) + " " + q.season_type.toLowerCase()).replace(
    /(\d{4})-(\d{2})/g,
    "$1–$2",
  );
  const part =
    q.period === "OT"
      ? " in overtime"
      : q.period
        ? " in the " + periodName[q.period].replace("-", " ")
        : "";
  const noShots =
    q.metric === "ft_pct"
      ? "free throws"
      : q.metric === "fg3_pct"
        ? "threes"
        : "field goals";
  const fullScope = () =>
    describeScope(q, r.identities, true, false, "calendar").replace(
      /(\d{4})-(\d{2})(?!-\d\d)/g,
      "$1–$2",
    );
  if (r.drill != null) {
    // A selected date has its own credits and full-game result. Check the
    // row against the delivered box before pairing it with an opponent.
    const games = first.value;
    if (!Array.isArray(games) || !sameGames(r, first, first.game_ids, games))
      return;
    const g = games[0],
      stat = q.metric;
    const pair = stat.replace(/_pct$/, "");
    const total = first.sample.totals?.[stat];
    const { numerator, denominator } = first.sample;
    if (
      series.shooting
        ? g.stats?.[pair + "m"] !== numerator ||
          g.stats?.[pair + "a"] !== denominator
        : gameValue(g, stat) !== total
    )
      return;
    const box = boxCount(stat, total);
    const phrase = series.shooting
      ? denominator
        ? " shot " + series.value(first) + " " + shot[stat]
        : " attempted no " + noShots
      : stat === "pts" && total === 0
        ? " went scoreless"
        : box
          ? box.verb + box.figure
          : stat === "minutes"
            ? " played " + series.value(first) + " minutes"
            : undefined;
    if (!phrase) return;
    const matchup = rankedMatchup(first, games);
    // The date in the header identifies the selected game. Keep the
    // conditions and their order even when the selection is shared alone.
    const context = sampleParts(q.steps, r);
    const detail =
      !context ||
      (!team && q.team_ids?.length) ||
      q.opponent_ids?.length ||
      q.game_ids?.length
        ? fullScope()
        : [season, context.tag.replace(/^./, (c) => c.toUpperCase())]
            .filter(Boolean)
            .join(" · ");
    return {
      kind: "selection" as const,
      who,
      heading: shortDate(g.game_date),
      scope: detail,
      detail,
      sentence: subject + phrase + part + ".",
      measure: {
        value: series.value(first),
        unit: series.label,
        basis: [
          series.shooting &&
            (denominator ? numerator + " of " + denominator : "No attempts"),
          matchup && "Final · " + matchup,
        ]
          .filter(Boolean)
          .join(" · "),
      },
    };
  }
  const credit = list && boxCount(q.metric, s.total);
  const summary = credit
    ? {
        value: amount(s.total),
        unit: series.unit + " total",
        phrase: credit.verb + credit.figure,
        basis: undefined,
      }
    : series.shooting && s.denominator === 0 && s.numerator === 0
      ? {
          value: "—",
          unit: series.unit,
          phrase: " attempted no " + noShots,
          basis: "No attempts",
        }
      : measure(r, s);
  if (!summary) return;
  const n = s.performances;
  const scope = gameScope(r, n);
  const simple =
    scope &&
    !scope.career &&
    (!scope.limit || (!q.period && !scope.filtered && scope.limit === n)) &&
    !q.game_ids?.length &&
    !scope.before.stats.length &&
    !(team && scope.opponent);
  const dates = dateCondition(q);
  const games = simple ? scope.games : plural(n, "qualifying game");
  const detail = simple ? season : fullScope();
  const sample = [games, simple && dates].filter(Boolean).join(" ");
  const whole = isComplete(r) && r.rows.length === r.group_count;
  const recent = whole
    ? [...r.rows]
        .sort((a, b) =>
          b.sample.start_date!.localeCompare(a.sample.start_date!),
        )
        .slice(0, series.shooting ? 2 : 3)
    : [];
  // Two empty denominators aren't a useful rate comparison. Keep those
  // games on the table without substituting older games as the "latest".
  const noRecentShots =
    series.shooting &&
    recent.length > 0 &&
    recent.every((row) => row.sample.denominator === 0);
  const latest = noRecentShots ? [] : recent;
  const recentNote =
    noRecentShots && s.denominator
      ? s.numerator +
        " of " +
        s.denominator +
        " · No attempts in the latest " +
        plural(recent.length, "game")
      : undefined;
  const oneYear =
    !q.end_season ||
    q.end_season === q.season ||
    s.start_date?.slice(0, 4) === s.end_date?.slice(0, 4);
  return {
    kind: "byGame" as const,
    who,
    summary: recentNote
      ? { ...summary, unit: "overall", basis: recentNote }
      : summary,
    rateBasis:
      series.shooting && s.denominator && latest.length > 1
        ? "Overall · " +
          summary.value +
          " (" +
          s.numerator +
          "/" +
          s.denominator +
          ")"
        : undefined,
    label: series.label,
    total:
      !series.shooting &&
      !list &&
      q.calculation === "average" &&
      s.total != null
        ? amount(s.total) + " " + series.unit + " total"
        : undefined,
    sentence:
      subject +
      summary.phrase +
      part +
      (part || series.shooting ? " across " : " in ") +
      sample +
      ".",
    detail,
    scope: sample + " · " + detail,
    heading:
      series.label +
      " by game" +
      (latest.length && n > latest.length ? " · Latest " + latest.length : ""),
    examples: latest.map((row) => {
      const date = shortDate(row.sample.start_date!);
      return {
        value: series.value(row),
        unit: (oneYear ? date.replace(/, \d{4}$/, "") : date).replaceAll(
          " ",
          "\u00a0",
        ),
        makes: series.shooting
          ? row.sample.denominator
            ? row.sample.numerator + "/" + row.sample.denominator
            : "No attempts"
          : undefined,
      };
    }),
  };
}

// A breakdown describes the entire qualified sample. After selecting a
// group it describes only that row's sample, even on a later page of games.
// Never sum a page, average month averages, or infer a record from endpoints.
function measure(r: GameResult, s: GameResult["qualified"]) {
  const { request: q } = r,
    { wins: w, losses: l, total, average, numerator, denominator } = s;
  const unit = displayUnit(r);
  if (
    q.calculation === "record" &&
    typeof w === "number" &&
    typeof l === "number" &&
    Number.isSafeInteger(w) &&
    Number.isSafeInteger(l) &&
    w >= 0 &&
    l >= 0 &&
    w + l === s.games &&
    s.team_games === s.games &&
    s.teams === 1
  ) {
    const value = w + "–" + l;
    return {
      value,
      unit,
      raw: w / (w + l),
      phrase: (q.subject === "team" ? " went " : "’s team went ") + value,
    };
  }
  if (
    q.calculation === "rate" &&
    shot[q.metric] &&
    average != null &&
    numerator != null &&
    denominator != null &&
    Number.isSafeInteger(numerator) &&
    Number.isSafeInteger(denominator) &&
    denominator > 0 &&
    numerator >= 0 &&
    numerator <= denominator &&
    numerator / denominator === average
  ) {
    const value = basketballNumber(average, true);
    return {
      value,
      unit,
      raw: average,
      phrase: " shot " + value + " " + shot[q.metric],
      basis: amount(numerator) + " of " + amount(denominator) + " attempts",
    };
  }
  if (
    total == null ||
    !Number.isFinite(total) ||
    s.totals?.[q.metric] !== total
  )
    return;
  if (
    q.calculation === "total" ||
    (q.calculation === "average" && s.games === 1 && average === total)
  ) {
    const count = boxCount(q.metric, total);
    if (count)
      return {
        value:
          q.calculation === "total" ? amount(total) : basketballNumber(total),
        unit,
        raw: total,
        phrase: count.verb + count.figure,
      };
  }
  if (
    q.calculation === "average" &&
    average != null &&
    Number.isFinite(average)
  ) {
    const value = basketballNumber(average);
    const action = shootingPhrase(q.metric, value, "average");
    const phrase = action
      ? action.verb + action.figure
      : boxAverages.has(q.metric)
        ? " averaged " + value + " " + metricLabels[q.metric].toLowerCase()
        : undefined;
    if (phrase) return { value, unit, raw: average, phrase };
  }
}

function selectedLabel(r: GameResult) {
  const {
    request: q,
    rows: [row],
  } = r;
  const [subject, key] = groups(q);
  const games = row.value;
  if (
    groups(q).length !== 2 ||
    subject !== (q.subject ?? "player") ||
    row.group?.[subject] !==
      (subject === "team" ? row.team_id : row.player_id) ||
    !Array.isArray(games) ||
    !games.length ||
    games.length !== row.game_ids.length ||
    games.some(
      (g, i) =>
        g.game_id !== row.game_ids[i] ||
        (subject === "team"
          ? g.team_id !== row.team_id
          : g.player_id !== row.player_id),
    )
  )
    return;
  const group = row.group?.[key];
  if (
    key === "month" &&
    typeof group === "string" &&
    /^\d{4}-(0[1-9]|1[0-2])$/.test(group) &&
    [
      row.sample.start_date,
      row.sample.end_date,
      ...games.map((g) => g.game_date),
    ].every((d) => d?.slice(0, 7) === group)
  )
    return timeLabel(key, group);
  if (
    key === "season" &&
    typeof group === "string" &&
    /^\d{4}-\d{2}$/.test(group) &&
    group >= q.season &&
    group <= (q.end_season ?? q.season) &&
    games.every((g) => g.stats?.season === group)
  )
    return timeLabel(key, group);
  if (
    key === "opponent" &&
    typeof group === "number" &&
    games[0].opponent_team_abbr &&
    games.every(
      (g) =>
        g.opponent_team_id === group &&
        g.opponent_team_abbr === games[0].opponent_team_abbr,
    )
  )
    return "vs " + games[0].opponent_team_abbr;
}

export function groupSample(r: GameResult, who: string) {
  const {
    request: q,
    rows: [row],
    drill,
  } = r;
  const selected = drill != null;
  const s = selected ? row.sample : r.qualified;
  const team = q.subject === "team",
    ids = team ? q.team_ids : q.player_ids;
  const n = s.games;
  if (
    !n ||
    n !== s.performances ||
    q.sequence ||
    q.period ||
    q.minimum > 1 ||
    q.min_attempts ||
    q.limit ||
    q.rank ||
    q.analysis ||
    ids?.length !== 1 ||
    (team ? s.teams : s.players) !== 1 ||
    r.rows.some((x) => (team ? x.team_id : x.player_id) !== ids[0]) ||
    (!selected && (n !== r.matched.games || n !== r.matched.performances))
  )
    return;
  const m = measure(r, s);
  if (!m) return;
  const title =
    (team ? clubName(who).replace(/^the /, "The ") : who) +
    m.phrase +
    (!selected && m.basis ? " (" + m.basis + ")" : "");
  const parts =
    !q.opponent_ids?.length &&
    (!selected || (!q.start_date && !q.end_date)) &&
    !q.game_ids?.length &&
    !(team ? q.player_ids : q.team_ids)?.length &&
    sampleParts(q.steps, r);
  if (!parts)
    return selected
      ? undefined
      : {
          kind: "overall" as const,
          line: title + " in " + plural(n, "qualifying game"),
        };
  const counted = [sampleCount(n, parts.noun), parts.suffix]
    .filter(Boolean)
    .join(" ");
  const by = groups(q)
    .filter((k) => k !== (q.subject ?? "player"))
    .join();
  const field =
    !selected && by === "opponent"
      ? " against " + plural(r.group_count, "opponent")
      : "";
  const line = title + " in " + counted + field;
  const season = (seasonSpan(q) + " " + q.season_type.toLowerCase()).replace(
    /\b(\d{4})-(\d{2})\b/g,
    "$1–$2",
  );
  if (!selected) {
    const value = m.value + (q.calculation === "record" ? "" : " " + m.unit);
    const dates = dateCondition(q);
    return {
      kind: "overall" as const,
      line: line + (dates ? " " + dates : ""),
      dates,
      context: [
        "Overall",
        value + " in " + counted + field,
        m.basis,
        dateSpan(q.start_date, q.end_date),
        season,
      ]
        .filter(Boolean)
        .join(" · "),
    };
  }
  const label = selectedLabel(r);
  if (
    !label ||
    r.rows.length !== 1 ||
    drill < 0 ||
    drill >= r.group_count ||
    row.answer_value !== m.raw
  )
    return;
  const when = by === "season" ? q.season_type.toLowerCase() : season;
  return {
    kind: "selection" as const,
    who,
    heading: label,
    scope: counted + " · " + when,
    sentence: line + " during the " + when + ".",
    measure: m,
  };
}
