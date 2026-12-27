import { matchesBoundary } from "./studyBoundary";
import { runSearch } from "../../api/client";
import { checkContinuation } from "../../api/collectionBudget";
import { ApiRequestError } from "../../api/requestError";
import { matchesClub } from "../../lib/artworkEras";
import type { Game } from "../../api/search";
import type { GameStage, StudyResult, Support } from "../../api/study";
import catalog from "../../api/statLines.json";
import { labels } from "./split";
import { logPageSize } from "./logs";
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
        if (Object.hasOwn(catalog, k))
          return catalog[k as keyof typeof catalog].inputs.filter(
            (x) => x !== "wl",
          );
        const field = k.replace(/^(avg|total|median|sd)_/, "");
        return Object.hasOwn(labels, field) ||
          ["opp_pts", "team_pts", "margin", "rest", "rest_advantage"].includes(
            field,
          )
          ? [field]
          : [];
      }),
    ),
  ];
}
export function studyLog(r: StudyResult, story?: StudyStory) {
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
  const measures = studyInputs(stage);
  const fields = [...new Set([...measures, "pts", "reb", "ast"])].slice(
    0,
    Math.max(3, measures.length),
  );
  return {
    label: String(row.labels[subject]),
    total: games,
    stage,
    result: r,
    id,
    subject,
    fields,
    ...(measures.length && {
      evidenceFields: [...new Set(measures)].slice(0, 2),
    }),
    ...(frequency && { frequency }),
    ...(cached && { initial: cached.initial }),
  };
}
export type StudyTarget = NonNullable<ReturnType<typeof studyLog>>;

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
  const { generation, request, view } = r;
  const row = r.rows[0];
  const records = prefix.slice();
  const seen = new Set(records.map((x) => x.game.game_id));
  do {
    signal.throwIfAborted();
    const offset = records.length;
    if (offset)
      checkContinuation(
        (frequency ? total : Math.min(total, target())) - offset,
      );
    const drill = row.drill_index ?? 0;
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
      !page.complete ||
      !page.membership_complete ||
      page.rows.length !== 1 ||
      page.rows[0].rank !== row.rank ||
      page.rows[0].tied !== row.tied ||
      page.group_count !== 1 ||
      page.support.count !== total ||
      JSON.stringify(page.request) !== JSON.stringify(request) ||
      JSON.stringify(page.rows[0].keys) !== JSON.stringify(row.keys) ||
      JSON.stringify(page.rows[0].labels) !== JSON.stringify(row.labels) ||
      JSON.stringify(page.rows[0].values) !== JSON.stringify(row.values) ||
      JSON.stringify(page.rows[0].context) !== JSON.stringify(row.context) ||
      JSON.stringify(page.rows[0].evidence) !== JSON.stringify(row.evidence)
    )
      mismatch();
    const batch = page.support.records,
      n = offset + batch.length;
    if (
      !batch.length ||
      batch.length > logPageSize ||
      n > total ||
      page.has_more !== n < total
    )
      throw Error("Incomplete game log.");
    for (const entry of batch) {
      const g = entry.game;
      const previous = records.at(-1)?.game;
      if (
        !g ||
        entry.stage !== stage.name ||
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
            (stage.opponent_ids?.length &&
              !stage.opponent_ids.includes(g.opponent_team_id)) ||
            entry.context?.[frequency.eligible] !== 1 ||
            (entry.context?.[frequency.matched] !== 0 &&
              entry.context?.[frequency.matched] !== 1))) ||
        g.stats?.season !== stage.season ||
        (records.length === 0 &&
          row.values.last_date &&
          g.game_date !== row.values.last_date) ||
        (records.length === total - 1 &&
          row.values.first_date &&
          g.game_date !== row.values.first_date)
      )
        mismatch();
      seen.add(g.game_id);
      records.push({ ...entry, game: g });
    }
    if (n === total || (!frequency && n >= target())) break;
    progress(records.slice());
  } while (records.length < total);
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

// A player can change clubs midseason. The most recent page or a name
// alone is never sufficient evidence for a single-club portrait.
export function studyClub(records?: Support[]) {
  if (!records?.[0]?.game) return;
  const { team_abbr: team, team_id: teamId } = records[0].game;
  if (
    matchesClub(teamId, team) &&
    records.every(
      ({ game: g }) => g?.team_id === teamId && g?.team_abbr === team,
    )
  )
    return { team, teamId };
}
