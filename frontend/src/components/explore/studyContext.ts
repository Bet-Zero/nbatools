import type { Answer } from "./answer";
import type { GameStage, Stage, StudyResult, StudyRow } from "../../api/study";
import { clocks, readable } from "../../lib/studies";
import { name } from "../../lib/studyDisplay";
import { seasonSpan } from "../../lib/search";

export function groupName(keys: string[], n: number) {
  const type = keys.join(",");
  const noun =
    keys.length === 2 && keys.includes("team") && keys.includes("season")
      ? "team season"
      : type === "player"
        ? "player"
        : type === "team"
          ? "team"
          : type === "player,passer"
            ? "pair"
            : type === "player,move"
              ? "team change"
              : type === "player,window"
                ? "window"
                : type === "player,season"
                  ? "player season"
                  : "group";
  return n.toLocaleString("en-US") + " " + noun + (n === 1 ? "" : "s");
}

// A post-rank selection is one displayed row, not a field of one.
// Inputs count peers only if no further filtering or partition intervenes.
export function focusPool(r: StudyResult, stage: Stage) {
  const meta = r.stages.find((s) => s.name === stage.name);
  if (
    !stage.rank?.focus_id ||
    stage.rank.within?.length ||
    stage.having?.length ||
    !r.rank_complete ||
    !r.membership_complete ||
    !meta ||
    meta.keys.length !== 1 ||
    meta.excluded.calculated_filters ||
    !Number.isSafeInteger(meta.inputs) ||
    meta.inputs < r.group_count
  )
    return;
  // For a complete single game-stat ranking only, the peer count is
  // measured before the engine removes undefined denominators. Never count
  // an attempted shot for a player with no attempts.
  const missing = meta.excluded.undefined_rank ?? 0;
  if (
    missing &&
    (stage.kind !== "games" ||
      !r.complete ||
      !meta.complete ||
      !meta.membership_complete ||
      meta.excluded.unresolved ||
      meta.excluded.withheld_subjects ||
      !Number.isSafeInteger(missing) ||
      missing < 0 ||
      meta.inputs - missing < r.group_count)
  )
    return;
  return groupName(meta.keys, meta.inputs - missing);
}

/** Use the pool that actually entered the rank. Earlier filters and a
 * cutoff tie have different effects on the number of rows displayed. */
export function poolLabel(r: StudyResult, stage: Stage) {
  if (r.support)
    return (
      r.support.count +
      (r.support.count === 1 ? " supporting record" : " supporting records")
    );
  const meta = r.stages.find((s) => s.name === stage.name);
  if (stage.rank?.focus_id) {
    const pool = focusPool(r, stage);
    return pool
      ? pool + " ranked"
      : stage.rank.within?.length
        ? "By " + stage.rank.within.map(readable).join(" and ")
        : "All qualifying peers";
  }
  const after = r.group_count;
  const keys = meta?.keys ?? [];
  if (
    !stage.rank?.top ||
    stage.rank.within?.length ||
    !r.membership_complete ||
    !r.rank_complete
  )
    return groupName(keys, after);
  const top = stage.rank.top;
  const size = after + (meta?.excluded?.below_cutoff ?? 0);
  const extra = after - top;
  return (
    groupName(keys, size) +
    " ranked" +
    (size > top
      ? " · " +
        (stage.rank.order === "asc" ? "Lowest " : "Top ") +
        top +
        " ranks"
      : "") +
    (extra > 0
      ? " · " + extra + " extra " + (extra === 1 ? "row" : "rows") + " for ties"
      : "")
  );
}

const relation = { gt: "After", ge: "From", lt: "Before", le: "Through" };

function splitLabel(s: GameStage) {
  const opponent = s.steps?.find(
    (step) =>
      "player_id" in step &&
      step.side === "opponent" &&
      !step.conditions?.length,
  );
  if (
    opponent &&
    "player_id" in opponent &&
    s.steps?.filter((step) => "player_id" in step).length === 1
  )
    return opponent.state === "missed"
      ? "Opponent out"
      : opponent.state === "without"
        ? "Opponent absent"
        : "Opponent played";
  if (s.steps?.length !== 1) return;
  const step = s.steps[0];
  if ("wl" in step) return step.wl === "W" ? "Wins" : "Losses";
  if ("venue" in step)
    return step.venue === "home"
      ? "Home"
      : step.venue === "away"
        ? "Away"
        : "Neutral";
}

function moveMarker(r: StudyResult, stage: GameStage) {
  const binding = stage.boundary;
  if (!binding) return false;
  const dates = r.request.stages.find((s) => s.name === binding.stage);
  if (dates?.kind !== "summary") return false;
  const sample = r.request.stages.find((s) => s.name === dates.source);
  return (
    sample?.kind === "games" &&
    sample.window?.mode === "after_move" &&
    dates.metrics.some(
      (m) =>
        m.id === binding.column && m.column === "first_date" && m.op === "min",
    )
  );
}

/** Human labels come from the two measured samples, never from a
 * presumed meaning of a user-chosen stage name. */
export function sideLabel(r: StudyResult, prefix: string) {
  const step = r.request.stages.find((s) => s.name === r.view);
  const fallback = readable(prefix);
  if (step?.kind !== "match" || (prefix !== step.left && prefix !== step.right))
    return fallback;
  const source = r.request.stages.find((s) => s.name === prefix);
  const other = r.request.stages.find(
    (s) => s.name === (prefix === step.left ? step.right : step.left),
  );
  if (
    step.mode === "benchmark" &&
    (prefix === step.right ? source : other)?.kind === "summary"
  )
    return prefix === step.left ? "Selected" : "Benchmark";
  if (source?.kind !== "games" || other?.kind !== "games") return fallback;
  if (source.season_type !== other.season_type) return source.season_type;
  if (seasonSpan(source) !== seasonSpan(other)) return seasonSpan(source);
  if (source.period !== other.period) return source.period ?? "Full game";
  if (source.window?.mode === "before_move") return "Prior team";
  if (source.window?.mode === "after_move") return "New team";
  if (source.boundary && source.boundary.stage === other.boundary?.stage)
    return (
      relation[source.boundary.op] +
      (moveMarker(r, source) ? " debut" : " marker")
    );
  const split = splitLabel(source);
  if (split && split !== splitLabel(other)) return split;
  if (
    splitLabel(other) &&
    !source.steps?.length &&
    !source.member &&
    !source.boundary &&
    !source.opponent_ids?.length &&
    !source.team_ids?.length &&
    !source.start_date &&
    !source.end_date &&
    !source.window &&
    !source.game_ids?.length &&
    !source.opposed
  )
    return "Full sample";
  return fallback;
}

export function subjectLabel(row: StudyRow) {
  const labels = { ...row.labels };
  if (row.context.change_date) delete labels.move;
  if (row.context.window_end) delete labels.window;
  return Object.keys(labels).length ? name({ ...row, labels }) : name(row);
}

export function timing(r: StudyResult, row: StudyRow) {
  const context = row.context;
  const lines: string[] = [];
  if (context.change_date && context.from_team && context.to_team)
    lines.push(
      context.from_team + " → " + context.to_team + " · " + context.change_date,
    );
  const stage = r.request.stages.find((s) => s.name === r.view);
  const inputs = stage?.kind === "match" ? [stage.left, stage.right] : [r.view];
  const seen = new Set<string>();
  for (const key of inputs) {
    const src = r.request.stages.find((s) => s.name === key);
    if (src?.kind !== "games") continue;
    const prefix = src === stage ? "" : key + ".";
    const marker = context[prefix + "boundary_date"];
    if (src.boundary && typeof marker === "string" && !seen.has(marker)) {
      const { op } = src.boundary;
      const move = moveMarker(r, src);
      if (move) lines.push("First new-team appearance · " + marker);
      else
        lines.push(
          (prefix ? sideLabel(r, key) + " · " : "") +
            relation[op] +
            " " +
            marker +
            (op === "gt" || op === "lt"
              ? " · Date excluded"
              : " · Date included"),
        );
      if (move) seen.add(marker);
    }
    const w = src.window;
    const size = context[prefix + "window_size"];
    if (w && size) {
      const label =
        w.mode === "before_move"
          ? "Prior team · Last"
          : w.mode === "after_move"
            ? "New team · First"
            : w.mode === "first"
              ? "First"
              : w.mode === "last"
                ? "Last"
                : "Window";
      const unit = clocks[w.clock ?? "appearance"].toLowerCase();
      lines.push(
        label + " · " + size + (w.reset === "career" ? " career " : " ") + unit,
      );
    }
  }
  return lines;
}

// Only a verified range caption covers the selection dates. The first
// and last games actually counted may both fall inside that range.
// Keep those dates (and all explicitly requested fields) in that case.
export function stretchColumns(a?: Answer) {
  const e = a?.ranking?.entry;
  const w =
    a?.observed?.clock ??
    a?.field?.clock ??
    (e && "clock" in e ? e.clock : undefined);
  if (!a || w?.mode !== "rolling") return;
  const same = a.rows.every(
    ({ row }) =>
      "keys" in row &&
      row.context.window_start === row.values.first_date &&
      row.context.window_end === row.values.last_date,
  );
  const available = (key: string) =>
    a.requested.some((m) => m.key === key) ||
    (key !== "slots" && (!same || !["first_date", "last_date"].includes(key)));
  function title(k: string) {
    if (k === "first_date") return "First counted";
    if (k === "last_date") return "Last counted";
  }
  return {
    available,
    title,
    dates: available("first_date") || available("last_date"),
  };
}
