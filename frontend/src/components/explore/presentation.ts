import type { Identity, StudyResult } from "../../api/study";
import { studyFinding } from "./studyFinding";
import { studyScope } from "../../lib/studies";
import { studyMeasures, studyLabel, studyPeriod } from "./studyCard";
import { linkedPeriod, studyEvidenceTitle, studyStory } from "./studyStory";
import { poolLabel } from "./studyContext";
import type { Game, GameResult, ResultRow } from "../../api/search";
import { combinedClubs, pairedBox } from "../../lib/gameOrder";
import {
  calendarGaps,
  chronology,
  teammateSplit,
} from "../../lib/groupDisplay";
import { exclusionNote, namedMark, sameGames } from "./singleSample";
import { gameBreakdown, groupSample } from "./groupSample";
import { displayNote, routineNote } from "./lineStory";
import { groups, describeScope, namesFor } from "../../lib/search";
import { placement } from "../../lib/resultDisplay";
import {
  gameDetails,
  groupHeading,
  groupedFinding,
  incompleteRanking,
  confirmedFirst,
} from "./groupFinding";
import { isComplete } from "../../lib/collection";
import { firstOperand, splitDifference } from "../../lib/splitDifference";
import { opposingPair } from "../../lib/search";
import {
  splitColumns,
  gapMagnitude,
  explainRounding,
  type Column,
} from "./boardColumns";
import {
  competition,
  participant,
  splitConstraints,
  splitDimension,
  splitInfo,
  splitTitle,
} from "./split";

/** Order and focus are semantic. Density may only shorten the featured line. */
export function featured<T>(
  measures: readonly T[],
  paired: boolean,
  minimal = false,
) {
  const limit = measures.length > 3 && (paired || minimal) ? 2 : 3;
  return measures.slice(0, limit);
}

function sourceGap(r: GameResult, c: Column) {
  const source = splitDifference(r);
  if (!source || source.key !== c.key || source.fraction !== !!c.fraction)
    return;
  const { delta } = source;
  const { small, value } = gapMagnitude(
    c.title,
    source.amount,
    c.title.startsWith("Total "),
  );
  const unit = source.rate ? "percentage points" : c.title;
  const sign = delta < 0 ? "−" : "+";
  return {
    delta,
    rate: source.rate,
    rounding: explainRounding(r.rows, c, delta),
    small,
    value,
    unit,
    signed: delta === 0 ? "Tie" : sign + (small ? "<" : "") + value,
  };
}

export function planSplit(
  result: GameResult,
  family = "Compact",
  mine: string[] = [],
) {
  const q = result.request;
  const info = splitInfo(result);
  const dimension = splitDimension(q);
  const purpose = q.split_difference
    ? "difference"
    : q.split_by_player || dimension
      ? "compare"
      : "single";
  // A player can be known to the league but absent from every box in this
  // season. Don't turn a numeric reference into a surname or treat an
  // empty counterpart alone as proof that the whole sample qualifies.
  const presence = participant(q);
  const peer = q.split_by_player || presence?.player_id;
  const noAppearance =
    "Player #" + peer + " has no appearance on that side in this scope.";
  const allEligible = "Without includes all eligible games on that side.";
  const unlisted =
    !!peer &&
    !dimension &&
    info.rows.length === 1 &&
    result.group_count === 1 &&
    !result.counterpart?.group_count &&
    [result, result.counterpart].every(
      (source) =>
        !source ||
        (source.generation === result.generation &&
          source.complete &&
          source.display_complete !== false &&
          source.membership_complete !== false &&
          !source.excluded &&
          !source.additional_possible_groups &&
          !source.possible_entrants?.length &&
          !source.has_more &&
          !source.offset),
    ) &&
    info.rows[0].row.evidence?.membership_complete !== false &&
    info.rows[0].row.evidence?.eligibility_complete !== false &&
    !result.identities?.players.some((p) => p.id === peer) &&
    result.notes.includes(noAppearance) &&
    (q.split_by_player
      ? info.rows[0].row.group?.presence === "without"
      : presence?.side !== "opponent" &&
        presence?.state === "without" &&
        result.notes.includes(allEligible));
  const { requested, columns } = splitColumns(
    result,
    family,
    mine,
    info.rows.map((item) => item.row),
  );
  const first = firstOperand(q);
  const gap =
    purpose !== "single" && requested.length === 1
      ? sourceGap(result, requested[0])
      : undefined;
  // These are references to the original evidence and its canonical drill.
  const rows = unlisted
    ? [{ ...info.rows[0], label: "Without" }]
    : q.split_by_player
      ? [...info.rows].sort(
          (a, b) =>
            Number(b.row.group?.presence === first) -
            Number(a.row.group?.presence === first),
        )
      : info.rows;
  const primary = purpose === "single" ? rows.slice(0, 1) : rows;
  const context = purpose === "single" ? rows.slice(1) : [];
  const label = (item: (typeof rows)[number]) =>
    context.includes(item) ? item.label + " (context)" : item.label;
  const notes = [
    ...new Set(
      primary
        .flatMap((x) => x.result.notes)
        .filter((n) => !unlisted || n !== allEligible)
        .map((n) =>
          unlisted && n === noAppearance
            ? "No appearances by the selected player for this team in the sample. All qualifying games count. Name unavailable (NBA ID " +
              peer +
              ")."
            : displayNote(n),
        )
        .filter((n) => !routineNote(n) || n.startsWith("NBA TeamGameLogs")),
    ),
  ];
  const contextNotes = context.flatMap((item) =>
    item.result.notes
      .map(displayNote)
      .filter(
        (n) =>
          !notes.includes(n) &&
          (!routineNote(n) || n.startsWith("NBA TeamGameLogs")),
      )
      .map((n) => label(item) + " · " + n),
  );
  const constraints = splitConstraints(result);
  const standalone = [
    info.player,
    splitTitle(q),
    competition(q),
    info.outcome !== "games" && info.outcome,
    info.selected + " " + info.name,
    constraints,
  ]
    .filter(Boolean)
    .join(" · ");
  return {
    ...info,
    unlisted,
    name: unlisted ? "the selected player" : info.name,
    last: unlisted ? "the selected player" : info.last,
    rows,
    primary,
    context,
    label,
    purpose,
    first,
    gap,
    dimension,
    requested,
    columns,
    notes,
    contextNotes,
    constraints,
    standalone,
    competition: competition(q),
    request: q,
  };
}
export type SplitPlan = ReturnType<typeof planSplit>;

/** Complex filters keep the original Research table, qualification and drills.
 * Only the headline is shared. Never build a pair out of a page or a drill. */
export function scopedSplit(r: GameResult) {
  if (
    !r.complete ||
    r.display_complete === false ||
    r.membership_complete === false ||
    r.rows.some((x) => !x.line)
  )
    return;
  return splitCard(r);
}

// An exclusion can leave two observed averages but no defensible gap.
// Share only the identity and labelled values. This is not a complete
// split for comparison, table expansion or calculation purposes.
export function observedSplit(r: GameResult) {
  const q = r.request;
  const note = exclusionNote(r);
  if (
    r.complete !== false ||
    !r.excluded ||
    r.display_complete === true ||
    r.membership_complete === false ||
    r.additional_possible_groups ||
    r.possible_entrants?.length ||
    q.analysis ||
    q.split_difference ||
    q.calculation !== "average" ||
    q.rank ||
    q.minimum > 1 ||
    q.min_attempts ||
    r.rows.length !== 2 ||
    !r.notes.includes(note) ||
    r.rows.some(
      (x) =>
        typeof x.value !== "number" ||
        !Number.isFinite(x.value) ||
        x.sample.performances < 1 ||
        x.evidence?.eligibility_complete === false ||
        x.evidence?.membership_complete === false,
    )
  )
    return;
  const split = splitCard(r);
  if (split) split.plan.notes = split.plan.notes.filter((n) => n !== note);
  return split;
}

function splitCard(r: GameResult) {
  const q = r.request;
  if (
    !teammateSplit(q) ||
    !isComplete(r) ||
    r.context_only ||
    r.drill != null ||
    q.rank ||
    q.limit ||
    q.sequence ||
    q.period ||
    q.matchup ||
    (q.basis && q.basis !== "game") ||
    r.counterpart ||
    !["average", "total", "rate", "record"].includes(q.calculation) ||
    !r.rows.length ||
    r.rows.length > 2 ||
    new Set(r.rows.map((x) => x.group?.presence)).size !== r.rows.length ||
    r.rows.some(
      (x) =>
        (q.subject === "team"
          ? x.team_id !== q.team_ids?.[0]
          : x.player_id !== q.player_ids?.[0]) ||
        x.evidence?.sample_complete === false ||
        !!x.evidence?.uncertain_measures.length ||
        (x.group?.presence !== "with" && x.group?.presence !== "without"),
    )
  )
    return;
  return {
    plan: planSplit(r),
    scope: describeScope(q, r.identities, true, false, "split"),
  };
}

export function boardOpponent(data: GameResult, total: number) {
  const q = data.request;
  if (
    q.subject === "team" &&
    !q.rank &&
    q.team_ids?.length === 1 &&
    q.team_ids[0] === data.rows[0]?.team_id &&
    total === 1 &&
    q.opponent_ids?.length === 1
  )
    return namesFor(q.opponent_ids, "teams", data.identities);
}

// The ranking and the drill order are properties of the returned evidence.
// Changing a card preference or sorting the table never changes either.
export function planBoard(data: GameResult, total: number) {
  const q = data.request;
  const ranked = !!q.rank;
  const lead = data.rows[0];
  const teammate =
    lead.team_abbrs?.length === 1 &&
    data.rows.every(
      (r) =>
        r.team_abbrs?.length === 1 && r.team_abbrs[0] === lead.team_abbrs?.[0],
    );
  const listed = q.subject === "team" ? q.team_ids : q.player_ids;
  const identities =
    q.subject === "team" ? data.identities?.teams : data.identities?.players;
  const id = (r: ResultRow) => (q.subject === "team" ? r.team_id : r.player_id);
  const absent =
    !data.has_more && !q.limit && !ranked
      ? listed?.filter((x) => !data.rows.some((r) => id(r) === x))
      : [];
  const missing = absent?.map(
    (x) => identities?.find((v) => v.id === x)?.name || "#" + x,
  );
  const pair = !ranked && total === 2;
  const stacked = !ranked && total > 2;
  // Sorting the evidence or reversing a displayed page never reverses
  // the server's signed comparison. Use the operands' identities.
  const pairRows =
    pair && data.comparison
      ? [data.comparison.first, data.comparison.second].flatMap((key) =>
          data.rows.filter((r) => id(r) === key),
        )
      : undefined;
  const rows = (
    ranked ? data.rows.filter((r) => r.rank === 1) : (pairRows ?? data.rows)
  ).slice(0, stacked ? 6 : ranked && (lead.tied ?? 0) > 4 ? 2 : 5);
  const shown = rows.length ? rows : [lead];
  const duel = pair && shown.length === 2;
  const multiple = shown.length > 1;

  const verified =
    data.complete !== false &&
    data.membership_complete !== false &&
    data.display_complete !== false &&
    data.rank_complete !== false &&
    !data.additional_possible_groups &&
    !data.possible_entrants?.length &&
    shown.every(
      (row) =>
        !row.evidence ||
        (row.evidence.sample_complete &&
          row.evidence.eligibility_complete &&
          row.evidence.membership_complete &&
          !row.evidence.uncertain_measures.length),
    );
  const opponent = boardOpponent(data, total);
  const canCompare =
    verified &&
    !ranked &&
    !missing?.length &&
    !data.has_more &&
    (pairRows?.length === 2 || (stacked && shown.length === total));
  // Head to head describes the same meetings only if the complete
  // contributing game IDs agree. A matching GP count alone is insufficient.
  const meetings =
    duel &&
    canCompare &&
    q.steps.length === 1 &&
    opposingPair(q, q.steps[0]) &&
    shown.every(
      (row) =>
        row.game_ids?.length === row.sample.performances &&
        new Set(row.game_ids).size === row.game_ids.length,
    ) &&
    shown[0].game_ids.length === shown[1].game_ids.length &&
    shown[0].game_ids.every((id) => shown[1].game_ids.includes(id))
      ? shown[0].game_ids.length
      : undefined;
  return {
    meetings,
    id,
    opponent,
    teammate,
    listed,
    missing,
    pair,
    stacked,
    shown,
    duel,
    multiple,
    canCompare,
    verified,
  };
}

/** Keep ordinary questions recognizable when their evidence needs Research.
 * Specialized incomplete/uncertain cases retain the detailed evidence view. */
export function planGame(r: GameResult, performance?: Game) {
  const series = gameBreakdown(r);
  if (series) return series;
  const q = r.request,
    row = r.rows[0],
    by = groups(q);
  if (
    !row ||
    r.context_only ||
    (q.basis && q.basis !== "game") ||
    q.matchup ||
    q.court_minutes ||
    q.split_by_player ||
    q.calculation === "games"
  )
    return;
  const partial =
    !r.complete ||
    r.display_complete === false ||
    r.membership_complete === false ||
    r.rank_complete === false ||
    !!r.possible_entrants?.length ||
    !!r.additional_possible_groups;
  const gameRank = by.some((k) => k === "game") && !!q.rank;
  if (partial && !gameRank) return incompleteRanking(r);
  const mark = gameRank && namedMark(r);
  // Possible additions farther down a game leaderboard need not affect
  // the winning performance. Require proof for every first-place row.
  const leaders = gameRank
    ? r.rows.filter((x) => placement(r, x).position === 1)
    : [];
  if (
    partial &&
    !mark &&
    (leaders[0] !== row ||
      leaders.length !== row.evidence?.verified_tied ||
      leaders.some(
        (x) =>
          !confirmedFirst(x.evidence) ||
          x.evidence?.verified_tied !== leaders.length,
      ))
  )
    return;
  if (
    q.analysis ||
    (partial ? leaders : r.rows).some(
      (x) =>
        x.evidence &&
        (!x.evidence.sample_complete ||
          !x.evidence.membership_complete ||
          !x.evidence.eligibility_complete ||
          x.evidence.uncertain_measures.length ||
          x.evidence.missing?.length),
    )
  )
    return;
  const who = q.subject === "team" ? row.team_name : row.player_name;
  const subject = q.subject ?? "player";
  const identified =
    !!who &&
    (q.subject === "team"
      ? q.team_ids?.length === 1 && q.team_ids[0] === row.team_id
      : q.player_ids?.length === 1 && q.player_ids[0] === row.player_id);
  const scope = (kind?: "calendar" | "game" | "streak") =>
    describeScope(q, r.identities, identified, !identified, kind);
  // A drill inherits the source rank. Row zero of a drill need not be first
  // in the population, and a single game must not speak for the entire tie.
  if (
    (!partial || mark === "open") &&
    gameRank &&
    r.drill != null &&
    !q.sequence &&
    !q.period &&
    r.rows.length === 1 &&
    !r.offset &&
    !r.has_more &&
    row.group?.game &&
    row.sample.games === 1 &&
    row.sample.start_date &&
    row.sample.start_date === row.sample.end_date &&
    Array.isArray(row.value) &&
    Number.isFinite(row.answer_value) &&
    (pairedBox(r) ||
      (by.join() === subject + ",game" &&
        row.group[subject] ===
          (subject === "team" ? row.team_id : row.player_id) &&
        row.sample.performances === 1 &&
        row.value.length === 1 &&
        sameGames(r, row, row.game_ids, row.value)))
  ) {
    const { position, tied, certain, tiesCertain } = placement(r, row);
    if (position && certain && (tiesCertain || mark === "open"))
      return {
        kind: "game" as const,
        who,
        scope: scope("game"),
        selected: true,
        named: mark === "open",
        heading: (tied > 1 ? "Tied for #" : "Rank #") + position,
        games: [gameDetails(r, row)],
        detail: "",
      };
  }
  if (!partial && identified && r.drill != null && who) {
    const group = groupSample(r, who);
    if (group?.kind === "selection") return group;
  }
  const time = chronology(r);
  const calendar = time && calendarGaps(r, time);
  if (time && calendar && (r.rows.length > 1 || calendar.gaps?.size)) {
    return {
      kind: "calendar" as const,
      who,
      scope: scope("calendar"),
      heading: groupHeading(r, true),
      points: time.points,
      period: time.key,
      ...calendar,
    };
  }
  if (
    gameRank &&
    by.every((k) => k === subject || k === "game" || k === "opponent") &&
    !q.sequence &&
    !q.period &&
    !r.offset &&
    (r.drill == null || q.limit === 1 || r.group_count === 1) &&
    leaders[0] === row &&
    leaders.every(
      (x) =>
        (x.sample.performances === 1 || combinedClubs(x, r)) &&
        x.sample.start_date &&
        x.sample.start_date === x.sample.end_date &&
        (!partial ||
          (!!x.group?.game &&
            x.value === row.value &&
            Number.isFinite(x.value))),
    ) &&
    placement(r, row).certain &&
    (placement(r, row).tiesCertain || mark === "open") &&
    (typeof row.value === "number" ||
      (r.drill != null && Array.isArray(row.value) && row.value.length === 1))
  ) {
    const ties = placement(r, row).tied;
    const named = !!mark;
    return {
      kind: "game" as const,
      who,
      scope: scope("game"),
      heading:
        (named && (ties > 1 || mark === "open")
          ? q.rank === "asc"
            ? "Low"
            : "High"
          : (q.rank === "asc" ? "Lowest" : "Highest") + " single game") +
        (mark === "open"
          ? " · " + ties + " confirmed"
          : ties > 1
            ? " · " + ties + " tied"
            : ""),
      named,
      selected: false,
      games: leaders
        .slice(0, 3)
        .map((x) =>
          gameDetails(
            r,
            x,
            named && ties === 1 && performance?.game_id === x.group?.game
              ? performance
              : undefined,
          ),
        ),
      detail:
        ties > leaders.length && !q.include_ties
          ? "Only the selected game is shown."
          : ties > 3
            ? "See the table for the full tie."
            : "",
    };
  }
  if (partial) return;
  const grouped = groupedFinding(r, identified);
  if (grouped) return grouped;
  if (
    q.rank ||
    r.drill != null ||
    !isComplete(r) ||
    r.rows.length !== 1 ||
    by.some((k) => k !== subject) ||
    !Number.isFinite(row.value)
  )
    return;
  if (q.sequence && !["longest", "current"].includes(q.sequence)) return;
  if (q.sequence && q.calculation === "count")
    return {
      kind: "streak" as const,
      who,
      scope: scope("streak"),
      heading: q.sequence === "longest" ? "Longest streak" : "Current streak",
    };
  if (
    !q.sequence &&
    [
      "count",
      "distinct_players",
      "distinct_games",
      "team_games",
      "wins",
      "losses",
    ].includes(q.calculation)
  )
    return { kind: "count" as const, who, scope: scope() };
  if (
    !q.sequence &&
    identified &&
    ["average", "rate", "total", "record"].includes(q.calculation)
  )
    return { kind: "measure" as const, who, scope: scope() };
}

/** Study stories are optional. Conditions describe the sample even if
 * missing coverage, a tie or a cutoff precludes the richer narrative. */
export function planStudy(r: StudyResult, overview?: Identity[]) {
  const stage = r.request.stages.find((s) => s.name === r.view)!;
  const rank = stage.rank;
  const measures = studyMeasures(r);
  const share = stage.compute?.find(
    (c) =>
      c.id === measures.keys[0] &&
      c.op === "share" &&
      c.args?.length === 2 &&
      (!rank || rank.column === c.id) &&
      c.args?.every(
        (arg) => typeof arg === "string" && r.columns[arg]?.unit === "tests",
      ),
  );
  const unsafe =
    !r.complete ||
    !r.membership_complete ||
    r.rank_complete === false ||
    !!r.possible_entrants?.length ||
    !!r.additional_possible_groups ||
    !!r.withheld?.length;
  const candidates = r.leaders ?? r.rows;
  const globalRank =
    rank &&
    !rank.within?.length &&
    !rank.focus_id &&
    !r.offset &&
    !r.support &&
    r.drill == null;
  const leaders = candidates.filter(
    (x) =>
      x.rank === 1 &&
      (unsafe
        ? globalRank &&
          confirmedFirst(x.evidence) &&
          x.tied === x.evidence.verified_tied
        : x.evidence.position_complete === true &&
          x.evidence.ties_complete !== false),
  );
  // A provisional rank is useful without a winner when the named row and
  // its eligibility are settled. Never infer it from the first displayed row.
  const provisional =
    unsafe && globalRank && !leaders.length
      ? r.rows.find(
          ({ evidence: e }) =>
            e.verified_rank === 1 &&
            e.position_complete === false &&
            e.rank_range?.[0] === 1 &&
            e.eligibility_complete &&
            e.membership_complete,
        )
      : undefined;
  const peers =
    !rank?.focus_id &&
    rank?.within?.length &&
    r.group_count > 1 &&
    !(stage.kind === "games" && stage.window) &&
    r.complete &&
    r.drill == null &&
    (r.leaders || !(r.offset || r.has_more)) &&
    leaders.length > 0 &&
    leaders.length <= 6
      ? leaders
      : [];
  const displayed =
    r.drill != null || r.group_count === 1 || rank?.focus_id
      ? r.rows
      : !rank?.within?.length && rank
        ? provisional
          ? [provisional]
          : leaders.slice(0, 3)
        : r.group_count <= 3 && !rank
          ? r.rows
          : [];
  const keys = measures.keys.filter(
    (k) => !/\.(first_date|last_date|slots)$/.test(k),
  );
  const label = provisional
    ? "No confirmed leader"
    : unsafe && leaders.length
      ? "First place confirmed · Other results may change"
      : !r.membership_complete
        ? "Qualifying groups may change"
        : r.rank_complete === false
          ? "Ranks or ties may change"
          : r.rank_complete
            ? "Ranks confirmed · Check marked values"
            : "Membership confirmed · Check marked values";
  const sample = poolLabel(r, stage);
  const band =
    stage.kind === "games" && stage.bands?.length === 1
      ? stage.bands[0]
      : undefined;
  // A subtotal already represents its detail. Never add it back into a count.
  const buckets =
    band && !rank && !unsafe && !r.support && r.drill == null && isComplete(r)
      ? r.rows.filter(
          (row) =>
            stage.kind === "games" &&
            (!stage.subtotals?.length || row.context.subtotal),
        )
      : [];
  const ranges =
    band &&
    buckets.length &&
    buckets.length <= 5 &&
    new Set(buckets.map((row) => row.keys[band.id])).size === buckets.length &&
    buckets.every(
      (row) =>
        row.labels[band.id] != null &&
        row.values.games != null &&
        !row.evidence.uncertain_measures.length &&
        !row.missing.includes("games") &&
        Object.keys(row.keys).every(
          (k) => k === band.id || row.keys[k] === buckets[0].keys[k],
        ),
    )
      ? { band, rows: buckets }
      : undefined;

  const link =
    stage.kind === "games" &&
    r.columns[rank?.column ?? ""] &&
    linkedPeriod(r, stage);
  const story =
    studyStory(r) ?? studyFinding(r, stage, leaders, unsafe, overview);
  const step =
    story?.tableTitle ??
    (share
      ? "Frequency"
      : rank?.focus_id
        ? "Ranking"
        : stage.kind === "match" && stage.mode === "benchmark"
          ? "Benchmark comparison"
          : stage.kind === "games" && stage.bands?.length
            ? "Distribution"
            : studyEvidenceTitle(r));
  const scope =
    link && rank
      ? [
          link.period +
            " " +
            studyLabel(r, rank.column) +
            " in " +
            link.scope +
            link.relation,
          link.min && "Minimum " + link.min + " in " + link.period,
          rank.order === "desc" ? "Highest first" : "Lowest first",
          rank.top && "Top " + rank.top + " ranks with ties",
        ]
          .filter(Boolean)
          .join(" · ")
      : studyScope(
          r,
          overview,
          measures.main && rank?.column === measures.main.id
            ? studyLabel(r, rank.column)
            : undefined,
        );
  const timeframe = studyPeriod(r);
  const rateSummary =
    story?.rates &&
    [
      story.rates.title,
      story.unit,
      timeframe,
      story.conditions,
      story.heading,
      story.coverage,
    ]
      .filter(Boolean)
      .join(" · ");
  return {
    story,
    stage,
    rank,
    share,
    peers,
    displayed,
    keys,
    unsafe,
    label,
    sample,
    step,
    scope,
    standalone:
      rateSummary ||
      (story?.sides
        ? [
            story.heading,
            ...story.sides.map((s) =>
              [
                s.label,
                s.count,
                ...(s.line ?? [s]).map((x) => x.value + " " + x.unit),
              ]
                .filter(Boolean)
                .join(" · "),
            ),
            timeframe,
            story.sentence,
            story.conditions,
          ]
            .filter(Boolean)
            .join(" · ")
        : story?.milestone
          ? story.sentence
          : story?.gameSample?.frequency
            ? story.sentence
            : story?.tableTitle
              ? [
                  story.displayName ??
                    Object.values(story.identity?.labels ?? {}).join(" · "),
                  story.heading,
                  story.unit || story.tableTitle,
                  timeframe,
                  story.sentence,
                  story.sample,
                  story.conditions,
                  story.coverage,
                ]
                  .filter(Boolean)
                  .join(" · ")
              : scope
                ? [step, timeframe, scope].filter(Boolean).join(" · ")
                : undefined),
    ranges,
    timeframe,
  };
}
