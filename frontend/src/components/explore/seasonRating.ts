import { rankedFieldSize } from "./rankPopulation";
import { ratingMeaning } from "./ratingTerms";
import { tagged } from "../../api/notes";
import type { Stage, StudyResult } from "../../api/study";
import { withinSeasons, validDate, shortDate } from "../../lib/displayDates";
import { gameContext } from "../../lib/gameContext";
import { plural } from "../../lib/resultDisplay";
import type { Facts, Sample } from "./answer";
import { scopeParts } from "./answerScope";
import type { Measure } from "./answerMeasures";
import { clubName } from "./gameScope";
import { openingOrder, rankChart, cutoffGroup } from "./rankIntent";
import type { SingleFinding } from "./SingleAnswer";

// The rating source describes one on-court season per identity. GP
// belongs to that report. It cannot authorize a game drill, or turn
// separate seasons into a pooled rate.
export function seasonRatings(
  r: StudyResult,
  s: Stage | undefined,
  measures: Measure[],
) {
  if (
    !s ||
    s.kind !== "ratings" ||
    r.drill != null ||
    r.support ||
    r.request.stages.length !== 1 ||
    s.compute?.length ||
    s.rank?.percentile ||
    !measures.length ||
    !measures.every((m) => m.rating)
  )
    return;
  const stage = r.stages.find((t) => t.name === s.name);
  const subject = s.player_ids?.length ? "player" : "team";
  if (stage?.kind !== "ratings" || stage.keys.join() !== "season," + subject)
    return;
  if (
    s.rank &&
    (stage.rank_complete !== true ||
      !stage.membership_complete ||
      !stage.complete ||
      stage.groups !== r.group_count ||
      stage.additional_possible_groups ||
      stage.excluded?.undefined_rank)
  )
    return;
  if (
    s.rank &&
    s.player_ids?.length &&
    (!s.end_season || s.end_season === s.season) &&
    !s.having?.length &&
    stage.groups + (stage.excluded?.below_cutoff ?? 0) !== s.player_ids.length
  )
    return;
  const keys = new Set<string>();
  for (const row of r.rows) {
    const id = row.keys[subject],
      season = row.keys.season;
    const k = [season, id].join("/");
    const n = row.context.games_played,
      date = row.context.as_of_date;
    if (
      !id ||
      typeof id !== "number" ||
      keys.has(k) ||
      (subject === "player" && !s.player_ids?.includes(id)) ||
      !row.labels[subject] ||
      !withinSeasons(s, season) ||
      !Number.isSafeInteger(n) ||
      Number(n) < 1 ||
      (date != null &&
        (!validDate(date) ||
          date > r.cutoff ||
          (stage.cutoff && date > stage.cutoff)))
    )
      return;
    keys.add(k);
  }
  return {
    stage: s,
    subject,
    year: !s.end_season || s.end_season === s.season,
  } as const;
}

export function ratingNotes(a: Pick<Facts, "notices" | "source">) {
  return a.notices.filter(
    (t) =>
      !tagged(
        a.source,
        t,
        "season_ratings",
        "defense_direction",
        "full_seasons",
        "reported_team_clock",
      ),
  );
}
function caption(a: Facts, x: Sample) {
  const date = "keys" in x.row ? x.row.context.as_of_date : undefined;
  return [
    plural(x.games!, "game"),
    typeof date === "string" &&
      date !== a.coverage.cutoff &&
      "As of " + shortDate(date),
  ]
    .filter(Boolean)
    .join(" · ");
}
function subject(a: Facts, x: Sample) {
  return a.subject === "team"
    ? clubName(x.name).replace(/^the /, "The ")
    : x.name;
}
export function reportable(a: Facts) {
  return (
    a.complete &&
    a.generation &&
    a.uniqueDrills &&
    a.verifiedRows &&
    !a.period &&
    a.measures.length &&
    a.measures.every((m) => m.rating) &&
    a.rows.every(
      (x) =>
        x.certain &&
        x.id &&
        a.measures.every(
          (m) =>
            !x.values[m.key].uncertain && Number.isFinite(x.values[m.key].raw),
        ),
    )
  );
}
export function singleRating(a: Facts) {
  const {
    rows: [x],
    measures: [c],
  } = a;
  if (
    a.purpose !== "single" ||
    !a.whole ||
    a.ids.length !== 1 ||
    !x ||
    a.rows.length !== 1 ||
    x.id !== a.ids[0] ||
    !reportable(a) ||
    a.report?.stage.having?.length
  )
    return;
  const scope = scopeParts(a).join(" · ");
  const player = a.subject === "player";
  const single = a.measures.length === 1;
  const unit = c.metric === "pace" ? "Poss/48" : "PTS/100";
  const heading = single
    ? c.label
    : player
      ? "On-court ratings"
      : "Team ratings";
  const basis = caption(a, x);
  const readings = a.measures.slice(0, 3).map((m) => ({
    value: x.values[m.key].text,
    unit: single ? unit : gameContext(m.metric)!.log,
  }));
  const name = subject(a, x);
  const lead = player
    ? "With " + name + " on the floor, the team "
    : name + " ";
  const action =
    c.metric === "net_rating"
      ? "had a net rating of "
      : c.metric === "def_rating"
        ? "allowed "
        : c.metric === "pace"
          ? "averaged "
          : "scored ";
  const end =
    c.metric === "pace"
      ? " possessions per 48 minutes."
      : " points per 100 possessions.";
  const meaning = single
    ? ratingMeaning(c, player).replace("each player", x.name)
    : [
        a.measures.some((m) => m.metric !== "pace") &&
          (player
            ? "On-court points per 100 team possessions"
            : "Points per 100 possessions"),
        a.measures.some((m) => m.metric === "pace") && "Pace per 48 minutes",
      ]
        .filter(Boolean)
        .join(" · ");
  const notices = ratingNotes(a);
  const off = a.measures.find((m) => m.metric === "off_rating");
  const def = a.measures.find((m) => m.metric === "def_rating");
  const both = off && def && [x.values[off.key].text, x.values[def.key].text];
  const line: SingleFinding = {
    x,
    heading,
    readings,
    basis,
    lead: lead + (both ? "scored " : action),
    figure: both ? both[0] + " and allowed " + both[1] : readings[0].value,
    end: both ? " points per 100 possessions." : end,
    context: meaning,
    conditions: scope,
    notices,
    count: a.measures.length,
  };
  const standalone = [x.name, heading, basis, meaning, scope, ...notices]
    .filter(Boolean)
    .join(" · ");
  return {
    line,
    standalone,
    caption: [x.name, heading, scope].join(" · "),
    story: undefined,
  };
}

export function rankedRating(a: Facts) {
  const {
    rankingBy: rank,
    measures: [c],
    report,
  } = a;
  if (
    !rank ||
    a.purpose !== "ranking" ||
    rank.key !== c.key ||
    !reportable(a) ||
    (report &&
      (report.stage.having?.length ||
        report.stage.rank?.focus_id ||
        report.stage.rank?.weight)) ||
    (!report && a.by.join() !== "team")
  )
    return;
  const proof = openingOrder(a);
  if (!proof) return;
  const { sorted, tied, leaders } = proof;
  const [first] = leaders,
    player = a.subject === "player";
  const more = rank.order === "desc",
    def = c.metric === "def_rating";
  const meaning = ratingMeaning(c, player);
  const label = c.label.toLowerCase();
  const order =
    c.metric === "pace"
      ? more
        ? "Fastest"
        : "Slowest"
      : more
        ? "Highest"
        : "Lowest";
  const heading = order + " " + label;
  const unit = c.metric === "pace" ? "Poss/48" : "PTS/100";
  const years = report && !report.year;
  const stamp = (x: Sample) =>
    years ? String(x.groups.season).replace("-", "–") : "";
  const named = (x: Sample) => [x.name, stamp(x)].filter(Boolean).join(" · ");
  const entries = leaders.slice(0, 3).map((x) => ({
    x,
    value: x.values[c.key].text,
    unit,
    basis: [
      ...(years ? [stamp(x)] : []),
      caption(a, x),
      ...a.measures
        .slice(1, 4)
        .map((m) => gameContext(m.metric)!.log + " " + x.values[m.key].text),
    ].join(" · "),
  }));
  const tag = [tied > 1 ? tied + " tied for first" : "#1", heading].join(" · ");
  const scope = scopeParts(a).join(" · ");
  const name = subject(a, first) + (years ? " in " + stamp(first) : "");
  const peers =
    report && !years && !player && !a.ids.length
      ? rankedFieldSize(a)
      : undefined;
  const population =
    peers && !peers.missing && !peers.dropped && peers.size > 0
      ? plural(peers.size, "team")
      : !report &&
          !a.ids.length &&
          a.complete &&
          a.source.complete &&
          !a.coverage.excluded &&
          !("view" in a.source) &&
          a.source.qualified?.teams === a.source.group_count &&
          a.source.group_count >= sorted.length
        ? plural(a.source.group_count, "team")
        : undefined;
  const story =
    tied !== 1
      ? undefined
      : !player && (def || c.metric === "off_rating")
        ? name +
          (def ? " allowed " : " scored ") +
          first.values[c.key].text +
          " points per 100 possessions, the " +
          (more ? "most" : "fewest") +
          " among " +
          (population ??
            (a.ids.length ? "the selected teams" : "qualifying teams")) +
          "."
        : name +
          " had the " +
          heading.toLowerCase() +
          " among " +
          (population ??
            "the " +
              (a.ids.length ? "selected " : "qualifying ") +
              a.subject +
              (years ? " seasons" : "s")) +
          ".";
  const selected =
    a.ids.length <= 4
      ? a.ids.map((id) => a.rows.find((x) => x.id === id)?.name)
      : [];
  const field = [
    a.ids.length &&
      (selected.length && selected.every(Boolean)
        ? selected.join(" / ")
        : plural(a.ids.length, "selected " + a.subject)),
    cutoffGroup(a, sorted, years ? a.subject + " season" : a.subject) ||
      rank.limit,
  ]
    .filter(Boolean)
    .join(" · ");
  const context = [scope, field].filter(Boolean).join(" · ");
  const notices = ratingNotes(a);
  const second = tied === 1 && sorted[1]?.row.tied === 1 && sorted[1];
  const standalone = [heading, meaning, context, ...notices]
    .filter(Boolean)
    .join(" · ");
  return {
    heading,
    caption: [heading, context].join(" · "),
    entries,
    tag,
    unit,
    story,
    tied,
    context,
    classicContext: context,
    condition: meaning,
    conditionInStory: !player && (def || c.metric === "off_rating"),
    notices,
    standalone,
    game: false,
    partial: undefined,
    entry: undefined,
    date: undefined,
    credits: "",
    warning: first.games! < 5 ? "Small sample" : undefined,
    chart: rankChart(sorted, c.key, named),
    runner: second
      ? named(second) + " · " + second.values[c.key].text + " " + unit
      : undefined,
  };
}
