import { countMatches } from "./outcome";
import { retainedParents } from "./studyProjection";
import { intervalTitle, rankedIntervals } from "./rankInterval";
import { rankedUnit, selectedField, intervalDirection } from "./rankIntent";
import { undefinedRate, coveredRankNote, cutoffTies } from "./answerNotes";
import { appearanceWindow } from "../../lib/datedCredits";
import { studyFields } from "./studyGames";
import { presenceLabel, teammateSplit } from "../../lib/groupDisplay";
import { validDirection } from "../../lib/answerLink";
import type { GroupAxis } from "./groupAxes";
import { consistentPeriods } from "./outcome";
import { independentSource } from "../../lib/studyGames";
import { inspectionLine } from "./groupSample";
import type { Game } from "../../api/search";
import type { SearchResult } from "../../api/study";
import { dateSpan } from "../../lib/displayDates";
import { timeLabel } from "../../lib/groupDisplay";
import { plural } from "../../lib/resultDisplay";
import type { Facts } from "./answer";
import { inGroup } from "./appearance";
import { opponent } from "./answerField";
import { streakScope, scopeParts } from "./answerScope";
import { splitLabel } from "./answerSplit";
import { sampleBasis, withShotBasis, shot, verifiedShots } from "./linePhrase";

// An inspection is one original aggregate, accompanied by a *page* of
// its credits. Never use page length as GP, or infer a player's club,
// standing, score or sample limits by inspecting the visible games.
export function inspectionGames(r: SearchResult, a: Facts) {
  const {
    scope: q,
    rows: [x],
    source,
  } = a;
  if (!q || !x) return;
  const [y] = r.rows;
  if (r.drill == null || !y || r.rows.length !== 1 || !x.games || !x.dates)
    return;
  let games: Game[];
  if ("view" in r) {
    // Calculation-only steps keep one link per preceding stage. The
    // answer has checked the original links. Recheck them on a selection
    // or continuation before treating its supporting rows as dated games.
    const projection = a.outputs?.projection;
    const p = r.support;
    if (
      !p ||
      p.scope ||
      p.count !== x.games ||
      !("kind" in q) ||
      (projection
        ? q !== projection.source ||
          !("view" in source) ||
          (source !== r && !retainedParents(projection, source, r, r.rows[0]))
        : q !== independentSource(r.request, r.view) ||
          p.links.length ||
          p.linked_groups) ||
      p.records.some(
        (s) =>
          !s.game ||
          s.action ||
          s.rating ||
          s.stage !== q.name ||
          s.links?.length,
      )
    )
      return;
    games = p.records.map((s) => s.game!);
  } else {
    if (
      !("sample" in y) ||
      !Array.isArray(y.value) ||
      y.sample.performances !== x.games ||
      y.game_ids.length !== y.value.length ||
      y.value.some((g, i) => g.game_id !== y.game_ids[i])
    )
      return;
    games = y.value;
  }
  const [start, end] = x.dates;
  if (
    !games.length ||
    new Set(games.map((g) => g.game_id)).size !== games.length ||
    games.some(
      (g) =>
        !inGroup(
          g,
          q.period,
          x.groups,
          "calculation" in q ? q.split_by_player : undefined,
        ) ||
        ("view" in r &&
          r.request.stages.length > 1 &&
          q.steps?.some(
            (s) =>
              ("wl" in s && s.wl !== g.wl) ||
              ("venue" in s && s.venue !== g.venue),
          )) ||
        !/^\d{4}-\d{2}-\d{2}$/.test(g.game_date) ||
        g.game_date < start ||
        g.game_date > end ||
        !g.stats?.season ||
        g.stats.season < q.season ||
        g.stats.season > (q.end_season ?? q.season) ||
        (x.groups.player != null && g.player_name !== x.name) ||
        (q.opponent_ids?.length &&
          !q.opponent_ids.includes(g.opponent_team_id)),
    )
  )
    return;
  return games;
}

export function inspectedSample(a: Facts, axis?: GroupAxis) {
  const {
    source: r,
    scope: q,
    rows: [x],
    by,
    subject,
    measures,
  } = a;
  if (!q || r.drill == null) return;
  const byPeriod = "calculation" in q ? q.analysis?.within : q.rank?.within;
  const groupRank = byPeriod?.length ? rankedIntervals(a) : undefined;
  if (
    byPeriod?.length &&
    (!groupRank ||
      byPeriod.length !== 1 ||
      byPeriod[0] !== groupRank.partition ||
      !a.rankingBy ||
      a.rankingBy.key !== measures[0]?.key ||
      !r.rank_complete ||
      !r.membership_complete ||
      ("kind" in q && (q.rank?.weight || q.rank?.percentile)) ||
      (measures[0].metric === "games" &&
        x?.games !== x?.values[measures[0].key]?.raw))
  )
    return;
  if (
    !Number.isSafeInteger(r.drill) ||
    r.drill < 0 ||
    r.drill >= r.group_count ||
    r.rows.length !== 1 ||
    ((!a.complete || (a.rank && a.coverage.excluded)) && !a.confirmed) ||
    !r.complete ||
    !r.generation ||
    !x?.certain ||
    !x.id ||
    !x.name ||
    x.drill !== r.drill ||
    !x.games ||
    x.games <= 0 ||
    !Number.isSafeInteger(x.games) ||
    !x.dates ||
    x.groups[subject] !== x.id ||
    (a.ids.length && !a.ids.includes(x.id)) ||
    (q.basis && q.basis !== "game") ||
    (!axis &&
      ((!groupRank && by[0] !== subject) ||
        by.length > 2 ||
        q.period === "quarters" ||
        q.period === "halves")) ||
    !measures.length ||
    measures.some(
      (c) =>
        x.values[c.key].uncertain ||
        !["average", "total", "fraction", "count", "record"].includes(c.basis),
    )
  )
    return;
  if ("view" in r) {
    if (!("kind" in q)) return;
    const window = appearanceWindow(q),
      compute = a.outputs?.projection?.compute ?? q.compute;
    if (
      (!!compute?.length &&
        (!x.minuteBasis ||
          // The source minutes and every rate are verified together.
          // Other requested units do not affect the underlying clock.
          compute.some(
            (f) =>
              !measures.some(
                (c) =>
                  c.perMinutes &&
                  (c.key === f.id || c.minuteSource?.rate === f.id),
              ),
          ))) ||
      (q.window &&
        (!window ||
          by.length !== 1 ||
          !("keys" in x.row) ||
          x.row.values.slots !== x.games ||
          window.size < x.games)) ||
      q.shots ||
      q.grid ||
      q.subtotals?.length ||
      q.bands?.length ||
      q.opposed ||
      q.boundary ||
      q.member ||
      q.rank?.focus_id ||
      !r.membership_complete ||
      r.stages.some((s) => !s.complete || !s.membership_complete) ||
      !("keys" in x.row) ||
      x.row.context.empty ||
      x.row.missing.length
    )
      return;
  } else if (
    !("calculation" in q) ||
    q.matchup ||
    (q.sequence && q.sequence !== "runs") ||
    q.court_minutes ||
    ((q.calculation === "wins" || q.calculation === "losses") &&
      (q.analysis || q.sequence || !countMatches(x, measures[0]))) ||
    ![
      "games",
      "count",
      "average",
      "rate",
      "total",
      "record",
      "wins",
      "losses",
    ].includes(q.calculation)
  )
    return;
  const games = inspectionGames(r, a);
  const through = r.offset + (games?.length ?? 0);
  if (!games || through > x.games || r.has_more !== through < x.games) return;
  const key = groupRank?.key ?? by[1];
  let sample;
  const streak = "calculation" in q && q.sequence === "runs";
  if (axis) {
    sample = axis.name(x);
    if (!sample || !consistentPeriods(x, measures)) return;
  } else if ("calculation" in q && q.split_by_player) {
    if (
      "view" in r ||
      !("sample" in x.row) ||
      !teammateSplit(q) ||
      q.rank ||
      q.period ||
      q.sequence ||
      q.limit ||
      !validDirection(q) ||
      (subject === "player" && q.split_by_player === x.id) ||
      !(sample = presenceLabel(x.row, r))
    )
      return;
  } else if (streak) {
    if (
      key ||
      q.rank ||
      q.analysis ||
      q.calculation !== "count" ||
      q.period ||
      !x.groups.run ||
      !("sample" in x.row) ||
      x.row.answer_value !== x.games ||
      x.games < q.minimum ||
      (!r.offset && games[0].game_id !== x.groups.run)
    )
      return;
    sample = "Streak · " + dateSpan(...x.dates);
  } else if (key === "opponent") {
    const abbr = opponent(a, x);
    if (!abbr || games.some((g) => g.opponent_team_abbr !== abbr)) return;
    sample = "vs " + abbr;
  } else if (key === "season" || key === "month") {
    const group = x.groups[key];
    if (
      typeof group !== "string" ||
      (key === "month" && !x.dates.every((d) => d.startsWith(group)))
    )
      return;
    sample = timeLabel(key, group);
  } else if (key) {
    if (!a.dimension || a.dimension !== key || !(sample = splitLabel(a, x)))
      return;
  }
  let place;
  const separate =
    groupRank && intervalTitle(a, groupRank.key, rankedUnit(measures[0]));
  const interval = key === "season" || key === "month" ? key : undefined;
  const field =
    a.rank && interval && !groupRank?.personal && a.ids.length > 1
      ? selectedField(a)
      : undefined;
  if (a.rank) {
    const pos = a.standings?.get(x.row);
    if (
      !pos?.position ||
      !pos.certain ||
      !pos.tiesCertain ||
      pos.position !== x.row.rank ||
      (separate &&
        (pos.tied !== x.row.tied ||
          pos.position + pos.tied - 1 > r.group_count ||
          (a.rankingBy?.cutoff && pos.position > a.rankingBy.cutoff)))
    )
      return;
    place =
      (pos.tied > 1 ? "Tied for #" : "#") +
      pos.position +
      (separate
        ? groupRank?.personal
          ? " for " + x.name + " · " + sample
          : " in " + sample
        : key === "opponent"
          ? " among opponents"
          : !key && a.ids.length > 1
            ? " among " + plural(a.ids.length, "selected " + subject)
            : "") +
      (a.rankingBy
        ? " · " +
          (separate
            ? separate.title
            : interval
              ? intervalDirection(
                  a.rankingBy.measure,
                  a.rankingBy.order,
                  interval,
                )
              : a.rankingBy.title)
        : "");
  }
  // Preserve a proven group sentence. Its denominator is the selected
  // row, never the parent population or this page of evidence.
  const selection =
    !separate && !axis && !streak ? inspectionLine(a, key, sample) : undefined;
  const count = measures[0].metric === "games";
  const scope = streak
    ? streakScope(a)
    : separate?.short
      ? scopeParts(a, "briefRank").slice(1)
      : scopeParts(a, "sample");
  if (field) scope.unshift(field);
  if (a.rankingBy?.limit) scope.push(separate?.limit ?? a.rankingBy.limit);
  const size = plural(x.games, "game");
  const heading =
    selection?.heading ??
    (separate
      ? count
        ? ""
        : size
      : [sample, count ? scope.join(" · ") : size].filter(Boolean).join(" · "));
  const dates = streak ? undefined : dateSpan(...x.dates);
  const details =
    selection?.scope ??
    [...scopeParts(a, "season"), ...(!count || separate ? scope : [])].join(
      " · ",
    );
  const featured = streak ? measures : withShotBasis(x, measures);
  const readings = featured.map((c) => ({
    value: x.values[c.key].text,
    unit:
      c.metric === "games" && x.games === 1
        ? "Game"
        : separate
          ? rankedUnit(c)
          : c.label,
  }));
  const basis = streak ? dateSpan(...x.dates) : sampleBasis(x, featured);
  const standalone = [
    x.name,
    place,
    heading,
    ...readings.map((c) => c.value + " " + c.unit),
    !streak && basis,
    details,
    a.confirmed?.warning,
  ]
    .filter(Boolean)
    .join(" · ");
  const title = [
    x.name,
    sample,
    [!axis && q.period, "Game log"].filter(Boolean).join(" "),
    ...scopeParts(a, "season"),
  ]
    .filter(Boolean)
    .join(" · ");
  const notices = a.notices.filter(
    (n) =>
      !(separate && cutoffTies(n, r)) &&
      !measures.some(
        (c) =>
          shot[c.metric] &&
          n === undefinedRate(r, c) &&
          verifiedShots(x.values[c.key].inputs, x.values[c.key].raw),
      ),
  );
  return {
    fields: "kind" in q ? studyFields(q, measures).fields : undefined,
    sentence: selection?.sentence,
    title,
    size,
    x,
    heading: streak ? ["Streak", ...scope].join(" · ") : heading,
    place,
    notices: a.confirmed
      ? [
          a.confirmed.warning,
          ...notices.filter(
            (n) => !coveredRankNote(r, n, a.confirmed!.excluded),
          ),
        ]
      : notices,
    readings,
    basis,
    dates,
    details,
    standalone,
  };
}
