import { dateCredit } from "../../lib/studyGameField";
import { scoreField } from "../../lib/scoreField";
import { withinSeasons } from "../../lib/displayDates";
import { openedSource } from "../../lib/studyGames";
import { retainedParents, type Projection } from "./studyProjection";
import type { Measure } from "./answerMeasures";
import { sameFields } from "../../api/sameFields";
import type { LinkedSide } from "./linkedSamples";
import { gameValue } from "../../lib/gameOrder";
import { periodResult } from "./outcome";
import { inGroup, meetsThreshold } from "./appearance";
import { matchesBoundary } from "./studyBoundary";
import { runSearch } from "../../api/client";
import { checkContinuation } from "../../api/collectionBudget";
import { ApiRequestError } from "../../api/requestError";
import type { Answer, Sample } from "./answer";
import type { Game } from "../../api/search";
import type { GameStage, StudyResult, Support } from "../../api/study";
import catalog from "../../api/statLines.json";
import { labels, isFraction } from "./split";
import { logPageSize, compactFields, conditionFields } from "./logs";
import type { StudyStory } from "./studyStory";

export type StudyAppearance = Support & { game: Game };

// Some drills already contain every game. Use the existing response only
// for a verified one-record-per-game selection. Other studies keep their
// stage records, linked evidence and original pagination.
function meetingLog(r: StudyResult, story?: StudyStory) {
  const [stage] = r.request.stages,
    [row] = r.rows;
  const { support } = r;
  if (
    !support ||
    r.drill == null ||
    !r.generation ||
    stage.kind !== "games" ||
    !stage.opposed ||
    r.request.stages.length !== 1 ||
    stage.name !== r.view ||
    r.group_count !== 2 ||
    !row ||
    row !== story?.identity ||
    !stage.player_ids?.includes(Number(row.keys.player)) ||
    support.scope ||
    support.linked_groups ||
    support.links.length ||
    support.count !== row.values.games ||
    support.count !== support.records.length ||
    !support.count ||
    r.has_more ||
    r.offset
  )
    return;
  const { records } = support;
  const seen = new Set<string>();
  for (const [i, entry] of records.entries()) {
    const g = entry.game;
    if (
      !g?.game_id ||
      !inGroup(g, stage.period, row.keys) ||
      entry.stage !== stage.name ||
      g.player_id !== row.keys.player ||
      g.player_name !== row.labels.player ||
      g.stats?.season !== stage.season ||
      entry.action ||
      entry.rating ||
      seen.has(g.game_id) ||
      !/^\d{4}-\d{2}-\d{2}$/.test(g.game_date) ||
      (!i && g.game_date !== row.values.last_date) ||
      (i && g.game_date > records[i - 1].game!.game_date) ||
      (i === records.length - 1 && g.game_date !== row.values.first_date)
    )
      return;
    seen.add(g.game_id);
  }
  return { stage, games: support.count, initial: records as StudyAppearance[] };
}
export function studyInputs(stage: GameStage) {
  // Study drills carry the box score inputs. A median or SD still needs
  // its underlying field, and a pooled percentage needs makes and attempts.
  return [
    ...new Set(
      stage.measures.flatMap((k) => {
        if (stage.period && periodResult(k)) return ["period_result"];

        if (Object.hasOwn(catalog, k))
          return catalog[k as keyof typeof catalog].inputs.filter(
            (x) => x !== "wl",
          );
        const field = k.replace(/^(avg|total|median|sd)_/, "");
        if (
          k === "avg_" + field &&
          dateCredit(field) &&
          !(field === "age" && stage.subject === "team")
        )
          return [field];
        return Object.hasOwn(labels, field) || scoreField(field) ? [field] : [];
      }),
    ),
  ];
}
// Match object identities after deriving the display credits. The table,
// chart and box then use the same decision for any individual game.
export function matchingTrials(records?: StudyAppearance[], flag?: string) {
  if (!records || !flag) return;
  return new Set(
    records.filter((r) => r.context?.[flag] === 1).map((r) => r.game),
  );
}

// A study drill can carry just the verified box counts. Make a display
// view for the log, plot and score, without changing a record or the
// aggregate. A reported value (including null) always takes precedence.
export function appearanceView(
  records: StudyAppearance[] | undefined,
  fields: string[],
) {
  const rates = fields.filter((k) =>
    ["fg_pct", "fg3_pct", "ft_pct", "efg_pct", "ts_pct", "fta_rate"].includes(
      k,
    ),
  );
  const dates = fields.filter(dateCredit);
  if (!rates.length && !dates.length) return records;
  return records?.map((entry) => {
    const g = entry.game,
      stats = g.stats;
    if (!stats) return entry;
    const extra: Record<string, number | null> = {};
    for (const key of dates) {
      if (key in stats || key + "_min" in stats || key + "_max" in stats)
        continue;
      const v = entry.context?.[key];
      if (typeof v === "number" && Number.isSafeInteger(v) && v >= 0)
        extra[key] = v;
      if (v === null && key === "gap" && entry.context?.ordinal === 1)
        extra.gap = null;
    }
    for (const key of rates) {
      if (key in stats || key + "_min" in stats || key + "_max" in stats)
        continue;
      const credit = gameValue(g, key);
      if (typeof credit === "number") extra[key] = credit;
    }
    return Object.keys(extra).length
      ? { ...entry, game: { ...g, stats: { ...stats, ...extra } } }
      : entry;
  });
}

export function studyLog(r: StudyResult, story?: StudyStory, a?: Answer) {
  if (
    a?.source === r &&
    a.purpose === "single" &&
    a.rows.length === 1 &&
    a.ids.length === 1 &&
    a.ids[0] === a.rows[0].id &&
    !story?.gameSample
  ) {
    const {
      scope,
      rows: [x],
    } = a;
    const verified = a.provisional?.verified;
    if (verified && scope && "kind" in scope && x.id && "keys" in x.row)
      return appearanceTarget(
        r,
        scope,
        x.row,
        x.id,
        verified.total,
        x.name,
        { drill: x.drill, key: "confirmed:" + x.drill, verified },
        a.measures,
      );
    return studyTarget(a, x, x.name);
  }
  const [stageAtDate] = r.request.stages;
  if (
    a?.source === r &&
    a.selected &&
    stageAtDate.kind === "games" &&
    r.support?.records[0]?.game === a.selected.game
  ) {
    return appearanceTarget(
      r,
      stageAtDate,
      r.rows[0],
      a.rows[0].id!,
      1,
      a.selected.who,
      { drill: r.drill!, initial: r.support.records as StudyAppearance[] },
      a.measures,
    );
  }
  const cached = meetingLog(r, story);
  const spec: StudyStory["gameSample"] = cached ?? story?.gameSample;
  if (
    !spec ||
    !r.complete ||
    !r.membership_complete ||
    (!cached && (r.drill != null || r.support)) ||
    r.offset ||
    r.has_more ||
    r.rows.length !== 1
  )
    return;
  const { stage, games, frequency } = spec;
  const row = r.rows[0],
    subject = stage.subject ?? "player";
  const id = row.keys[subject];
  if (
    typeof id !== "number" ||
    !Number.isSafeInteger(games) ||
    games <= 0 ||
    (!frequency && stage.name !== r.view)
  )
    return;
  return appearanceTarget(
    r,
    stage,
    row,
    id,
    games,
    String(row.labels[subject]),
    {
      ...(frequency && { frequency }),
      ...(cached && { initial: cached.initial }),
    },
  );
}

export function studyFields(
  stage: GameStage,
  requested: Pick<Measure, "metric" | "perMinutes">[] = [],
) {
  const filters = conditionFields(
    [...(stage.steps ?? []), ...(stage.window?.after ?? [])],
    stage.subject,
    stage.period,
  );
  const stored = stage.measures.flatMap((k) => {
    if (k === "games" || !Object.hasOwn(catalog, k)) return [];
    const metric = catalog[k as keyof typeof catalog].metric;
    return Object.hasOwn(labels, metric) ? [metric] : [];
  });
  // Formula inputs may begin with minutes or a qualification. The
  // box credits behind the requested results belong in the first slots.
  const source = studyInputs(stage);
  const outputs = requested.map((c) => c.metric);
  const prefer = (data: string[]) => [
    ...new Set([...outputs.filter((k) => data.includes(k)), ...data]),
  ];
  const primary = prefer([...stored, ...source.filter(dateCredit)]),
    inputs = prefer(source);
  const measures = prefer([...new Set([...primary, ...filters, ...inputs])]);
  const fields =
    primary.length && primary.some(isFraction)
      ? [...new Set([...compactFields(primary, filters), ...inputs])]
      : compactFields(inputs, filters);
  if (
    stage.period &&
    stage.by?.includes("period_result") &&
    !fields.includes("period_result")
  )
    fields.splice(Math.min(1, fields.length), 0, "period_result");
  // When the card shows a rate per minute, keep its denominator
  // beside the first three credits even on a longer requested line.
  const clock = fields.indexOf("minutes");
  if (clock > 3 && requested.some((m) => m.perMinutes))
    fields.splice(3, 0, ...fields.splice(clock, 1));
  return {
    fields,
    ...(measures.length && { evidenceFields: measures.slice(0, 2) }),
  };
}

function appearanceTarget(
  result: StudyResult,
  stage: GameStage,
  row: StudyResult["rows"][number],
  id: number,
  games: number,
  label: string,
  options: {
    link?: LinkedSide;
    projection?: Projection;
    initial?: StudyAppearance[];
    frequency?: NonNullable<StudyStory["gameSample"]>["frequency"];
    verified?: NonNullable<Answer["provisional"]>["verified"];
    opposed?: boolean;
    drill?: number;
    key?: string;
  } = {},
  requested?: Pick<Measure, "metric" | "perMinutes">[],
) {
  const subject = stage.subject ?? "player";
  return {
    label,
    row,
    total: games,
    stage,
    result,
    id,
    subject,
    ...studyFields(stage, requested),
    ...options,
  };
}
export type StudyTarget = ReturnType<typeof appearanceTarget>;

// One row in a match links two original aggregate views. Never read
// their combined support as a single sequence of appearances.
export function linkedTarget(r: StudyResult, link: LinkedSide) {
  return appearanceTarget(
    r,
    link.stage,
    r.rows[0],
    link.scope.id,
    link.games,
    link.label,
    { link, drill: 0, key: "source:" + link.stage.name },
    link.readings.map((x) => x.stat),
  );
}

// Validate both the projected row and the inputs that produced the
// displayed rate. No synthetic stage request or replacement source row.
function sameReadings(
  page: StudyResult,
  item: StudyTarget,
  row: StudyTarget["row"],
) {
  const { values, rate_inputs, context } = page.rows[0];
  if (!item.link)
    return (
      sameFields(values, row.values) &&
      sameFields(rate_inputs, row.rate_inputs) &&
      sameFields(context, row.context)
    );
  const { link } = item;
  const prefix = link.stage.name + ".";
  const matches = (
    from: Record<string, unknown>,
    to: Record<string, unknown>,
  ) => {
    const names = Object.keys(from).filter((k) => k.startsWith(prefix));
    return (
      names.length === Object.keys(to).length &&
      names.every(
        (k) =>
          Object.hasOwn(to, k.slice(prefix.length)) &&
          sameFields(from[k], to[k.slice(prefix.length)]),
      )
    );
  };
  return (
    page.rank_complete !== false &&
    !page.additional_possible_groups &&
    !page.possible_entrants.length &&
    !page.withheld?.length &&
    matches(row.values, values) &&
    matches(row.rate_inputs, rate_inputs) &&
    matches(row.context, context)
  );
}

// Attach a drill to the original aggregate row, even when the visible
// table order differs from the request. Only games with one record per
// appearance can use the game-log reader.
export function studyTarget(a: Answer, x: Sample, label: string) {
  const { scope, source } = a;
  if (
    !("view" in source) ||
    source.support ||
    source.drill != null ||
    !scope ||
    !("kind" in scope) ||
    (scope.basis && scope.basis !== "game") ||
    scope.shots ||
    (scope.opposed &&
      !(
        a.meetings?.opposed &&
        a.generation &&
        a.locate(x.row) === x &&
        ((a.meetings.labels?.has(x.drill) && a.comparison === "subjects") ||
          (a.absence && a.ordered.length === 1 && a.ordered[0] === x)) &&
        source.request.stages.length === 1 &&
        scope.name === source.view
      )) ||
    scope.boundary ||
    scope.member ||
    scope.subtotals?.length ||
    scope.grid ||
    scope.bands?.length ||
    !x.certain ||
    !("keys" in x.row) ||
    !x.id ||
    !x.games ||
    !Number.isSafeInteger(x.games) ||
    x.row.context.empty ||
    !a.complete ||
    !a.whole ||
    x.drill < 0 ||
    !x.dates
  )
    return;
  return appearanceTarget(
    source,
    scope,
    x.row,
    x.id,
    x.games,
    label,
    {
      drill: x.drill,
      key: "group:" + x.drill,
      projection: a.outputs?.projection,
      opposed: scope.opposed,
    },
    a.measures,
  );
}

function mismatch(): never {
  throw new ApiRequestError(
    "The supporting games changed. Run the question again.",
    "generation_changed",
  );
}

// Only one appearance per game, from this exact source. A study's
// participation, action and linked records are never interchangeable.
export async function readAppearances(
  item: StudyTarget,
  signal: AbortSignal,
  prefix: StudyAppearance[] = [],
  progress: (records: StudyAppearance[]) => void,
  target: () => number,
) {
  const { result: r, id, subject, total, stage, frequency } = item;
  const { generation, request } = r;
  const view = item.link?.stage.name ?? r.view;
  const opened = openedSource(r);
  const row = item.drill == null ? r.rows[0] : item.row;
  const { verified } = item;
  const last = verified?.last ?? item.link?.last ?? row.values.last_date;
  const first = verified?.first ?? item.link?.first ?? row.values.first_date;
  const records: StudyAppearance[] = [];
  const seen = new Set<string>();
  function accept(entry: Support) {
    const g = entry.game;
    const previous = records.at(-1)?.game;
    if (
      !g ||
      entry.stage !== stage.name ||
      (stage.game_ids?.length && !stage.game_ids.includes(g.game_id)) ||
      (item.opposed && (!g.game_id || g.team_id === g.opponent_team_id)) ||
      !matchesBoundary(stage, row, entry) ||
      (stage.window?.mode === "running" &&
        (!g.game_id ||
          g.player_name !== row.labels.player ||
          (!records.length && g.game_id !== row.keys.window))) ||
      (stage.rank?.focus_id &&
        (subject === "player"
          ? g.player_name !== row.labels.player
          : g.team_abbr !== row.labels.team)) ||
      entry.action ||
      entry.rating ||
      seen.has(g.game_id) ||
      (subject === "player" ? g.player_id : g.team_id) !== id ||
      (!frequency && previous && g.game_date > previous.game_date) ||
      (frequency &&
        (!g.game_id ||
          !/^\d{4}-\d{2}-\d{2}$/.test(g.game_date) ||
          (subject === "player"
            ? g.player_name !== row.labels.player
            : g.team_abbr !== row.labels.team) ||
          (frequency.eligible !== null &&
            entry.context?.[frequency.eligible] !== 1) ||
          (entry.context?.[frequency.matched] !== 0 &&
            entry.context?.[frequency.matched] !== 1))) ||
      !withinSeasons(stage, g.stats?.season) ||
      (verified && !verified.member(g)) ||
      !inGroup(g, stage.period, row.keys) ||
      (item.drill != null &&
        (!/^\d{4}-\d{2}-\d{2}$/.test(g.game_date) ||
          (subject === "player" &&
            row.labels.player &&
            g.player_name !== row.labels.player))) ||
      ((frequency || stage.window || item.opposed) &&
        ((stage.team_ids?.length && !stage.team_ids.includes(g.team_id)) ||
          (stage.opponent_ids?.length &&
            !stage.opponent_ids.includes(g.opponent_team_id)) ||
          (stage.start_date && g.game_date < stage.start_date) ||
          (stage.end_date && g.game_date > stage.end_date))) ||
      ((verified || frequency || item.link || stage.window || item.opposed) &&
        [...(stage.steps ?? []), ...(stage.window?.after ?? [])].some(
          (s) =>
            ("wl" in s && s.wl !== g.wl) ||
            ("venue" in s && s.venue !== g.venue) ||
            (!!frequency &&
              "stat" in s &&
              conditionFields([s], subject).some((k) => {
                const value = gameValue(g, k);
                // A record may omit a test credit. A supplied, contradictory
                // credit invalidates the drill, even if all hit counts agree.
                return value != null && !meetsThreshold(value, s);
              })),
        )) ||
      (records.length === 0 && last && g.game_date !== last) ||
      (records.length === total - 1 && first && g.game_date !== first)
    )
      mismatch();
    seen.add(g.game_id);
    records.push({ ...entry, game: g });
  }
  for (const entry of prefix) accept(entry);
  do {
    signal.throwIfAborted();
    const offset = records.length;
    if (offset)
      checkContinuation(
        (frequency ? total : Math.min(total, target())) - offset,
      );
    const drill = item.drill ?? row.drill_index ?? 0;
    const page = await runSearch(
      { request, generation, view, drill, offset, page_size: logPageSize },
      signal,
    );
    signal.throwIfAborted();
    if (
      !("view" in page) ||
      page.view !== view ||
      !page.support ||
      page.generation !== generation ||
      page.cutoff !== r.cutoff ||
      page.definition_version !== r.definition_version ||
      page.drill !== drill ||
      page.offset !== offset ||
      (verified
        ? !verified.accepts(page) || page.page_size !== logPageSize
        : !page.complete) ||
      !page.membership_complete ||
      page.rows.length !== 1 ||
      page.rows[0].rank !== row.rank ||
      page.rows[0].tied !== row.tied ||
      page.group_count !== r.group_count ||
      page.support.count !== total ||
      (item.projection && !retainedParents(item.projection, r, page, row)) ||
      (opened &&
        (!sameFields(r.stages, page.stages) ||
          !sameFields(r.columns, page.columns))) ||
      ((item.link || opened || request.stages.length === 1) &&
        (!stage.opposed || item.opposed) &&
        !stage.boundary &&
        !stage.member &&
        (page.support.scope ||
          page.support.links.length ||
          page.support.linked_groups ||
          page.support.records.some((x) => x.links?.length))) ||
      !sameFields(page.request, request) ||
      !sameFields(page.rows[0].keys, row.keys) ||
      !sameFields(page.rows[0].labels, row.labels) ||
      !sameReadings(page, item, row) ||
      !sameFields(page.rows[0].missing, row.missing) ||
      !sameFields(page.rows[0].evidence, row.evidence)
    )
      mismatch();
    const batch = page.support.records,
      n = offset + batch.length;
    if (
      !batch.length ||
      batch.length > logPageSize ||
      (verified && batch.length !== Math.min(total - offset, logPageSize)) ||
      n > total ||
      page.has_more !== n < total
    )
      throw Error("Incomplete game log.");
    for (const entry of batch) accept(entry);
    if (n === total || (!frequency && n >= target())) break;
    progress(records.slice());
  } while (records.length < total);
  if (verified && records.length === total) {
    const won = records.filter((x) => x.game.wl === "W").length;
    if (!verified.agrees(won, total - won)) mismatch();
  }
  // A summary drill is in source identity order. Keep its partial pages for
  // resume only. Never label an arbitrary prefix as the newest qualifying games.
  if (frequency) {
    if (
      records.filter((x) => x.context?.[frequency.matched] === 1).length !==
      frequency.hits
    )
      mismatch();
    records.sort(
      (a, b) =>
        b.game.game_date.localeCompare(a.game.game_date) ||
        b.game.game_id.localeCompare(a.game.game_id),
    );
  }
  return records;
}
