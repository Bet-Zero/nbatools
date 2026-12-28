import { metricLabels, type GameResult } from "../../api/search";
import { groups, seasonSpan } from "../../lib/search";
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
  sampleParts,
  shootingPhrase,
} from "./gameScope";
import { boxAverages, boxCount, shot } from "./linePhrase";
import { sampleCount } from "./split";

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
