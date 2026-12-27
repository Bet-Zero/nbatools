import { matchesBoundary } from "./studyBoundary";
import { runSearch } from "../../api/client";
import { checkContinuation } from "../../api/collectionBudget";
import { ApiRequestError } from "../../api/requestError";
import { matchesClub } from "../../lib/artworkEras";
import type { Game } from "../../api/search";
import type { StudyResult, Support } from "../../api/study";
import catalog from "../../api/statLines.json";
import { labels } from "./split";
import { logPageSize } from "./logs";
import type { StudyStory } from "./studyStory";

export type StudyAppearance = Support & { game: Game };

export function studyLog(r: StudyResult, story?: StudyStory) {
  const spec = story?.gameSample;
  if (
    !spec ||
    !r.complete ||
    !r.membership_complete ||
    r.drill != null ||
    r.support ||
    r.offset ||
    r.has_more ||
    r.rows.length !== 1
  )
    return;
  const { stage, games } = spec;
  const row = r.rows[0],
    subject = stage.subject ?? "player";
  const id = row.keys[subject];
  if (
    typeof id !== "number" ||
    !Number.isSafeInteger(games) ||
    games <= 0 ||
    stage.name !== r.view
  )
    return;
  // Study drills carry the box score inputs. A median or SD still needs
  // its underlying field, and a pooled percentage needs makes and attempts.
  const measures = stage.measures.flatMap((k) => {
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
  });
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
  const { result: r, id, subject, total, stage } = item;
  const { generation, request, view } = r;
  const row = r.rows[0];
  const records = prefix.slice();
  const seen = new Set(records.map((x) => x.game.game_id));
  do {
    signal.throwIfAborted();
    const offset = records.length;
    if (offset) checkContinuation(Math.min(total, target()) - offset);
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
      page.group_count !== 1 ||
      page.support.count !== total ||
      JSON.stringify(page.request) !== JSON.stringify(request) ||
      JSON.stringify(page.rows[0].keys) !== JSON.stringify(row.keys) ||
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
        entry.stage !== view ||
        !matchesBoundary(stage, row, entry) ||
        entry.action ||
        entry.rating ||
        seen.has(g.game_id) ||
        (subject === "player" ? g.player_id : g.team_id) !== id ||
        (previous && g.game_date > previous.game_date) ||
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
    if (n === total || n >= target()) break;
    progress(records.slice());
  } while (records.length < total);
  return records;
}

// A player can change clubs midseason. The most recent page or a name
// alone is never sufficient evidence for a single-club portrait.
export function studyClub(records?: StudyAppearance[]) {
  if (!records?.length) return;
  const { team_abbr: team, team_id: teamId } = records[0].game;
  if (
    matchesClub(teamId, team) &&
    records.every(({ game: g }) => g.team_id === teamId && g.team_abbr === team)
  )
    return { team, teamId };
}
