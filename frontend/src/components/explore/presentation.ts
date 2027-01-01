import { ranges as bandAxis } from "./sampleAxis";
import { sampleTeam } from "./artwork";
import { seasonDashes } from "../../lib/displayDates";
import { countedSample } from "./gameScope";
import { tagged, notice } from "../../api/notes";
import { studyPositions } from "./answerField";
import { combinedPhrase, sampleLine, supportingStats } from "./linePhrase";
import { countsPresence, presenceGroups, missingPresence } from "./answerSplit";
import { scopeParts, windowPlayer } from "./answerScope";
import { answerFor, type Answer } from "./answer";
import type { Identity, StudyResult } from "../../api/study";
import { studyFinding } from "./studyFinding";
import { studyScope } from "../../lib/studies";
import { studyLabel, studyPeriod } from "./studyCard";
import {
  linkedPeriod,
  studyEvidenceTitle,
  studyStory,
  type StudyStory,
} from "./studyStory";
import { poolLabel } from "./studyContext";
import type { GameResult, ResultRow } from "../../api/search";
import { exclusionNote } from "./singleSample";
import { displayNote, routineNote } from "./answerNotes";
import { describeScope, namesFor, playerName } from "../../lib/search";
import { plural } from "../../lib/resultDisplay";
import { isComplete } from "../../lib/collection";
import { firstOperand } from "../../lib/splitDifference";
import { splitMeasures } from "./boardColumns";
import {
  competition,
  participant,
  sampleCount,
  splitConstraints,
  splitDimension,
  splitInfo,
  splitTitle,
} from "./split";

import { featured } from "./answerMeasures";
export { featured };

// Limit the preview only. Leaders, aggregate displays, sample labels and
// available logs continue to use every verified requested subject.
export function featuredSubjects(a: Answer, minimal: boolean) {
  const { ordered, provisional, listing } = a;
  const condensed = a.comparison === "subjects" && ordered.length > 6;
  // Keep the first subject's related rows together where they fit.
  // The table remains in source order, even for interleaved groups.
  let limit = minimal ? 2 : 3;
  if (listing?.splits && ordered[0]?.id != null) {
    const next = ordered.findIndex((row) => row.id !== ordered[0].id);
    const size = next < 0 ? ordered.length : next;
    if (a.whole && !minimal && ordered.length <= 4) limit = ordered.length;
    else if (size > 1 && size <= (minimal ? 2 : 4)) limit = size;
  }
  const columns = featured(a.measures, true, minimal);
  const primary = columns[0];
  const leading =
    condensed &&
    columns.map((c) => a.highs?.get(c.key)).find((h) => h && !h.tied);
  const focus = leading && !leading.tied;
  const single = focus && columns.length === 1;
  // Compact comparisons show the finding they describe. Do not turn
  // a multi-stat comparison into a single league table or sort the data
  // that charts, drill indices and file selections refer to.
  const preview = () => {
    if (!focus) return ordered;
    if (single) {
      const read = (i: number) => ordered[i].values[primary.key].raw!;
      return ordered
        .map((_, i) => i)
        .sort(
          (i, j) => (read(j) - read(i)) * (primary.extreme === "low" ? -1 : 1),
        )
        .map((i) => ordered[i]);
    }
    const leaders = columns.flatMap((c) => {
      const high = a.highs?.get(c.key);
      return high && !high.tied ? high.leaders.map((i) => ordered[i]) : [];
    });
    return [...new Set([...leaders, ...ordered])];
  };
  // Keep both endpoints of a complete season series. The full order
  // remains available to the table, chart and selection controls.
  const years = listing && "chronological" in listing && listing.chronological;
  const rows =
    years && years.length > limit
      ? [years[0], years.at(-1)!]
      : (a.court?.latest?.rows ??
        (listing || condensed ? preview().slice(0, limit) : ordered));
  const few = provisional ? [] : rows.filter((x) => x.games! < 5);
  const notes = provisional
    ? []
    : a.notices.filter(
        (n) =>
          !tagged(a.source, n, "one_game") || !few.some((x) => x.games === 1),
      );
  // If a highlighted leader displaced part of an explicit field,
  // identify the comparison on the card without adding more heroes.
  const rest =
    focus && a.ids.length === ordered.length && ordered.length <= 10
      ? ordered.filter((x) => !rows.includes(x)).map((x) => x.name)
      : [];
  const overview = condensed
    ? "Showing " +
      rows.length +
      " of " +
      plural(ordered.length, a.subject) +
      (focus
        ? " · " +
          (single
            ? (primary.extreme === "low" ? "Lowest " : "Highest ") +
              primary.label
            : "Leaders") +
          " first"
        : " in requested order") +
      (rest.length
        ? ". Also compared · " + new Intl.ListFormat("en").format(rest)
        : "")
    : undefined;
  return { rows, overview, few, notes };
}

export function planSplit(result: GameResult) {
  const q = result.request;
  const answer = answerFor(result);
  const info = splitInfo(result, answer.complement);
  const dimension = splitDimension(q);
  const purpose = q.split_difference
    ? "difference"
    : q.split_by_player || dimension
      ? "compare"
      : "single";
  const requested = splitMeasures(result, answer.gameColumns);
  // A player can be known to the league but absent from every box in this
  // season. Don't turn a numeric reference into a surname or treat an
  // empty counterpart alone as proof that the whole sample qualifies.
  const presence = participant(q);
  const peer = q.split_by_player || presence?.player_id;
  const peerName = playerName(result.identities, peer);
  const noAppearance = notice(
    result,
    "no_appearance",
    (info) => info.player_id === peer,
  );
  const allEligible = notice(
    result,
    "all_without",
    (info) => info.player_id === peer,
  );
  const unlisted =
    !!peer &&
    !dimension &&
    info.rows.length === 1 &&
    result.complete &&
    !!result.generation &&
    answer.complete &&
    answer.whole &&
    answer.rows.length === 1 &&
    answer.rows[0].certain &&
    answer.ids.length === 1 &&
    answer.rows[0].id === answer.ids[0] &&
    (!result.counterpart ||
      (!!answer.complement && !result.counterpart.group_count)) &&
    !result.identities?.players.some((p) => p.id === peer) &&
    !!noAppearance &&
    (q.split_by_player
      ? info.rows[0].row.group?.presence === "without"
      : presence?.side !== "opponent" &&
        presence?.state === "without" &&
        !!allEligible);
  const first = firstOperand(q);
  const gap =
    purpose !== "single" && requested.length === 1
      ? answer.gaps.get(requested[0].key)
      : undefined;
  // These are references to the original evidence and its canonical drill.
  const rows = unlisted
    ? [{ ...info.rows[0], label: "Without" }]
    : q.split_by_player || dimension
      ? answer.ordered.flatMap((x) =>
          info.rows.filter((item) => item.row === x.row),
        )
      : info.rows;
  // Primary items come from the actual result. A context item is
  // deliberately absent from both this lookup and the operands.
  const primary = (purpose === "single" ? rows.slice(0, 1) : rows).map(
    (item) => ({ ...item, sample: answer.locate(item.row)! }),
  );
  const thin =
    peerName &&
    result.complete &&
    primary.length === 2 &&
    q.split_by_player &&
    !dimension &&
    (q.calculation === "average" || q.calculation === "rate")
      ? primary.filter(
          (s) => s.row.sample.performances > 0 && s.row.sample.performances < 5,
        )
      : [];
  const side = thin[0]?.row.group?.presence;
  const sampleCaution =
    thin.length === 2
      ? "Small samples · Fewer than five " + info.outcome + " on each side."
      : side === "with" || side === "without"
        ? "Only " +
          sampleCount(thin[0].row.sample.performances, info.outcome) +
          " " +
          side +
          " " +
          peerName +
          "."
        : undefined;
  const context = purpose === "single" ? rows.slice(1) : [];
  const label = (item: (typeof rows)[number]) =>
    context.includes(item) ? item.label + " (comparison)" : item.label;
  const absent = peerName ? missingPresence(answer) : undefined;
  const noGamesNote = noAppearance;
  const entire = absent === "with" && !!noGamesNote && !!allEligible;
  const missing = entire
    ? "All qualifying " + info.outcome + " were without " + info.name + "."
    : absent
      ? "No qualifying " + info.outcome + " " + absent + " " + info.name + "."
      : undefined;
  // A verified teammate condition restricts the requested sample. Its
  // complement supplies context and a separate drill, never a second lead.
  const direct =
    purpose === "single" &&
    !unlisted &&
    presence &&
    peerName &&
    answer.single?.x.games === primary[0]?.row.sample.games &&
    answer.single?.x.certain
      ? answer.single
      : undefined;
  // Older records and unlisted players may lack the verified sample
  // for a direct story. Their available line still has the same readings.
  const readings =
    !direct &&
    (purpose === "single" || unlisted) &&
    primary[0]?.sample &&
    primary[0].result.complete !== false
      ? sampleLine(primary[0].sample, answer.measures)
      : [];
  const line = readings.length
    ? combinedPhrase(
        primary[0].row.sample.performances,
        featured(readings, false),
      )
    : undefined;
  function visible(page: GameResult, n: string) {
    return !routineNote(n, page) || tagged(page, n, "team_turnovers");
  }
  const notes = [
    ...new Set(
      direct?.notices ??
        primary.flatMap(({ result: page }) =>
          page.notes
            .filter(
              (n) =>
                ((!unlisted && !entire) || n !== allEligible) &&
                (absent !== "with" || n !== noGamesNote) &&
                visible(page, n),
            )
            .map((n) =>
              unlisted && n === noAppearance
                ? "No appearances by the selected player for this team in the sample. All qualifying games count. Name unavailable."
                : displayNote(n, page),
            ),
        ),
    ),
  ];
  const contextNotes = context.flatMap((item) =>
    item.result.notes
      .filter((n) => visible(item.result, n))
      .map((n) => displayNote(n, item.result))
      .filter((n) => !notes.includes(n))
      .map((n) => label(item) + " · " + n),
  );
  const constraints =
    answer.comparison === "dimension" ||
    (q.split_by_player &&
      q.steps.some((s) => "last" in s || "stat" in s || "op" in s))
      ? scopeParts(answer, "sample").join(" · ")
      : splitConstraints(result);
  const standalone =
    answer.comparisonText?.standalone ??
    (direct && requested.length <= 3 ? direct.standalone : undefined) ??
    [
      info.player,
      splitTitle(q),
      competition(q),
      info.outcome !== "games" && info.outcome,
      unlisted
        ? "Without the selected player (name unavailable)"
        : info.selected + " " + info.name,
      constraints,
    ]
      .filter(Boolean)
      .join(" · ");
  return {
    ...info,
    answer,
    sampleCaution,
    spokenSample:
      !dimension && q.split_by_player ? countedSample(answer) : undefined,
    direct,
    // With no second row to choose, the verified answer's own games
    // are the first view. Keep actual splits and context drills lazy.
    initial:
      direct && !context.length && answer.gameSamples?.ordinary
        ? rows[0]
        : undefined,
    line,
    supporting: supportingStats(readings.slice(3)),
    unlisted,
    missing,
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
    (!countsPresence(r) && r.rows.some((x) => !x.line))
  )
    return;
  const split = splitCard(r);
  if (countsPresence(r) && !split?.plan.answer.presenceLogs) return;
  return split;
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
    !note ||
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
  if (!presenceGroups(r)) return;
  const q = r.request;
  const plan = planSplit(r);
  return {
    plan,
    scope: seasonDashes(
      describeScope(
        q,
        r.identities,
        true,
        false,
        "split",
        windowPlayer(plan.answer),
      ),
    ),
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
export function planBoard(data: GameResult, total: number, answer: Answer) {
  const q = data.request;
  const ranked = !!q.rank;
  const lead = data.rows[0];
  const teammate = !!sampleTeam(data.rows.map((row) => ({ row })));
  const listed = q.subject === "team" ? q.team_ids : q.player_ids;
  const id = (r: ResultRow) => (q.subject === "team" ? r.team_id : r.player_id);
  const missing =
    answer.absence?.notice ??
    (answer.unshown &&
      "No qualifying sample shown for " +
        answer.unshown.missing +
        ". No difference calculated.");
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
    answer.source === data &&
    answer.complete &&
    (!answer.subjects || answer.comparable) &&
    shown.every((row) => answer.locate(row)?.certain);
  const opponent = boardOpponent(data, total);
  const canCompare =
    verified &&
    !ranked &&
    !missing?.length &&
    (!listed?.length || listed.length === total) &&
    !data.has_more &&
    (pairRows?.length === 2 || (stacked && shown.length === total));
  return {
    id,
    opponent,
    teammate,
    listed,
    missing,
    stacked,
    shown,
    duel,
    multiple,
    canCompare,
    verified,
  };
}

/** Study stories are optional. Conditions describe the sample even if
 * missing coverage, a tie or a cutoff precludes the richer narrative. */
export function planStudy(
  r: StudyResult,
  overview?: Identity[],
  names?: import("../../api/search").Identities,
) {
  const stage = r.request.stages.find((s) => s.name === r.view)!;
  const rank = stage.rank;
  // A scoped edit may have removed the last row. Keep only the identity
  // carried over by previousFocus from the same statistical edition.
  const previous =
    !r.group_count && !r.rows.length && overview?.length === 1
      ? overview[0]
      : undefined;
  const id = previous?.keys.player,
    name = previous?.labels.player;
  const answer = answerFor(
    r,
    undefined,
    typeof id === "number" &&
      typeof name === "string" &&
      r.generation &&
      (!names ||
        (names.generation === r.generation &&
          !names.players.some((p) => p.id === id)))
      ? {
          generation: r.generation,
          players: [{ id, name }, ...(names?.players ?? [])],
          teams: names?.teams ?? [],
        }
      : names,
  );
  const measures = answer.outputs!;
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
  // A validated projection already owns its evidence. Retain the
  // specialist stories for the remaining results and legacy undated
  // samples whose source view can still supply an evidence path.
  const direct = answer.single?.x.dates && answer.single;
  const fallback = !answer.layout || (answer.single && !direct);
  const specialist =
    answer.focus?.story ??
    answer.frequency ??
    (fallback ? (answer.tally?.partial ?? studyStory(r, answer)) : undefined);
  const positions =
    fallback && !specialist ? studyPositions(r, stage, answer) : undefined;
  const story: StudyStory | undefined =
    specialist ??
    (positions &&
      studyFinding(
        r,
        stage,
        positions.leaders,
        positions.unsafe,
        overview,
        measures,
      ));
  const step =
    answer.matched?.heading ??
    (answer.outputs?.changes && answer.ranking?.heading) ??
    answer.field?.heading ??
    answer.listing?.heading ??
    answer.linked?.heading ??
    answer.bounded?.heading ??
    (answer.provisional?.histories ? "Possible samples" : undefined) ??
    direct?.tableTitle ??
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
  const projected =
    answer.matched?.standalone ||
    (answer.outputs?.changes && answer.ranking?.standalone) ||
    answer.focus?.standalone ||
    answer.cohort?.title ||
    answer.tally?.title ||
    answer.emptyScope ||
    answer.linked?.standalone ||
    answer.bounded?.standalone ||
    answer.inspection?.standalone ||
    answer.selected?.standalone ||
    answer.field?.standalone ||
    answer.listing?.standalone ||
    answer.series?.standalone ||
    answer.single?.standalone ||
    answer.provisional?.standalone ||
    answer.comparisonText?.standalone;
  const timeframe =
    projected && answer.layout
      ? ""
      : (answer.tally?.timeframe ?? studyPeriod(r));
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
  const description =
    projected ||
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
        : story && story === answer.frequency
          ? story.sentence
          : story?.tableTitle
            ? [
                story.displayName ??
                  Object.values(story.identity?.labels ?? {}).join(" · "),
                story.heading,
                story.value,
                story.unit || story.tableTitle,
                timeframe,
                story.sentence,
                story.sample,
                story.conditions,
                story.coverage,
              ]
                .filter(Boolean)
                .join(" · ")
            : undefined);
  const link =
    !description &&
    stage.kind === "games" &&
    r.columns[rank?.column ?? ""] &&
    linkedPeriod(r, stage);
  const scope = description
    ? undefined
    : link && rank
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
  return {
    answer,
    story,
    positions,
    stage,
    rank,
    share,
    step,
    scope,
    timeframe,
    standalone:
      description ||
      (scope
        ? [step, timeframe, scope].filter(Boolean).join(" · ")
        : undefined),
  };
}

// Only a result without a projected layout or specialist story needs
// generic groups. Reuse the proven outputs and positions in that case.
export function studyDetails({
  answer,
  positions,
  stage,
  rank,
}: ReturnType<typeof planStudy>) {
  const measures = answer.outputs!;
  const r = measures.source;
  const { unsafe, leaders, provisional, status, warnPositions } =
    positions ?? studyPositions(r, stage, answer);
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
  const keys = measures.keys;
  const label = provisional
    ? "No confirmed leader"
    : unsafe && leaders.length
      ? "First place confirmed · Other results may change"
      : status;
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
  const axis = band && bandAxis(band, r);
  const ranges =
    band &&
    axis &&
    buckets.length &&
    buckets.length <= 5 &&
    new Set(buckets.map((row) => row.keys[band.id])).size === buckets.length &&
    buckets.every(
      (row) =>
        axis.bounds.has(String(row.keys[band.id])) &&
        row.values.games != null &&
        !row.evidence.uncertain_measures.length &&
        !row.missing.includes("games") &&
        Object.keys(row.keys).every(
          (k) => k === band.id || row.keys[k] === buckets[0].keys[k],
        ),
    )
      ? { band: { ...band, axis }, rows: buckets }
      : undefined;

  const preview = ranges
    ? { rows: ranges.rows, key: keys[0], band: ranges.band }
    : peers.length && rank
      ? { rows: peers, key: rank.column, leaders: true }
      : !displayed.length &&
          !rank &&
          r.complete &&
          !r.support &&
          stage.kind === "games" &&
          !stage.grid &&
          stage.measures.length &&
          r.rows.length
        ? { rows: r.rows.slice(0, 4), key: keys[0] ?? stage.measures[0] }
        : undefined;
  return {
    peers,
    preview,
    displayed,
    keys,
    unsafe,
    label,
    sample,
    ranges,
    warnPositions,
  };
}
