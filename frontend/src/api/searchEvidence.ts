/** Validate optional evidence before it can enter history, a card or a download. */
import type { GameRequest, GameResult, ResultRow } from "./search";
import type { StudyResult, StudyRow } from "./study";
import { record } from "../lib/answerLink";
import { keysFor } from "../lib/studies";

const count = (n: unknown) =>
  typeof n === "number" && Number.isSafeInteger(n) && n >= 0;
const numbers = (obj: unknown) =>
  record(obj) &&
  Object.values(obj).every((n) => n === null || Number.isFinite(n));
const texts = (v: unknown) =>
  Array.isArray(v) && v.every((x) => typeof x === "string");
const scalar = (v: unknown) =>
  v === null || typeof v === "string" || Number.isFinite(v);
const pair = (v: unknown) =>
  Array.isArray(v) && v.length === 2 && v.every(scalar);
const fields = (row: StudyRow | ResultRow) => {
  const e = row.evidence;
  return (
    (!row.missing || texts(row.missing)) &&
    (!row.rate_inputs ||
      (record(row.rate_inputs) &&
        Object.values(row.rate_inputs).every(pair))) &&
    (!e ||
      (record(e) &&
        texts(e.uncertain_measures) &&
        (!e.rank_range || pair(e.rank_range)) &&
        record(e.value_ranges) &&
        Object.values(e.value_ranges).every(pair) &&
        (!e.rate_ranges ||
          (record(e.rate_ranges) &&
            Object.values(e.rate_ranges).every(
              (v) =>
                Array.isArray(v) &&
                v.length === 2 &&
                v.every((p) => p === null || pair(p)),
            )))))
  );
};
export function validStudyRow(row: StudyRow) {
  return (
    !!row &&
    [row.values, row.keys, row.labels].every(
      (o) => record(o) && Object.values(o).every(scalar),
    ) &&
    record(row.context) &&
    record(row.rate_inputs) &&
    texts(row.missing) &&
    record(row.evidence) &&
    fields(row) &&
    (!row.evidence.outcomes ||
      (Array.isArray(row.evidence.outcomes) &&
        row.evidence.outcomes.every(
          (o) => record(o) && Object.values(o).every(scalar),
        )))
  );
}
export function validDisplayOrder(result: StudyResult, expected?: string) {
  if (expected !== result.order_by) return false;
  if (
    result.leaders !== undefined &&
    !(
      Array.isArray(result.leaders) &&
      result.leaders.length <= 6 &&
      result.leaders.every(validStudyRow)
    )
  )
    return false;
  const stage = result.request.stages.find((s) => s.name === result.view);
  if (
    stage?.rank?.focus_id ||
    (stage?.kind === "ratings" && stage.player_ids)
  ) {
    const { rank } = stage;
    const [subject] = keysFor(stage, new Map()).filter(
      (key) => !rank?.within?.includes(key),
    );
    const ids = stage.kind === "ratings" ? stage.player_ids : undefined;
    if (
      [...result.rows, ...(result.leaders ?? [])].some(
        (row) =>
          (rank?.focus_id && row.keys[subject] !== rank.focus_id) ||
          (ids && !ids.some((id) => row.keys.player === id)),
      )
    )
      return false;
  }
  if (!expected) return result.rows.every((x) => x.drill_index === undefined);
  if (
    result.drill != null ||
    !Object.hasOwn(result.columns, expected.replace(/^-/, ""))
  )
    return false;
  const positions = result.rows.map((x) => x.drill_index);
  return (
    positions.every((i) => count(i) && i! < result.group_count) &&
    new Set(positions).size === positions.length
  );
}
function validMatrix(result: GameResult) {
  const info = result.matchup,
    m = result.request.matchup;
  if (!m) return !info;
  if (
    !info ||
    ![info.finals, info.eligible, info.unresolved].every(count) ||
    info.eligible > info.finals
  )
    return false;
  if (m.kind === "frequency")
    return (
      count(info.ties) &&
      count(info.successes) &&
      info.successes! <= info.eligible &&
      count(info.excluded)
    );
  if (
    m.ranking &&
    (!Array.isArray(info.members) ||
      !info.members.every(
        (t) =>
          count(t?.id) &&
          (m.ranking?.clock === "entering"
            ? count(t.days)
            : [t.rank, t.wins, t.losses].every(count)),
      ))
  )
    return false;
  const ids = new Set(
    result.request.team_ids ?? info.members?.map((t) => t.id),
  );
  if (
    !Array.isArray(info.cells) ||
    info.cells.length !== ids.size * (ids.size - 1) ||
    ids.size !== result.group_count
  )
    return false;
  const cells = new Map(
    info.cells.map((c) => [c?.team + "-" + c?.opponent, c]),
  );
  return (
    cells.size === info.cells.length &&
    info.cells.every((c) => {
      if (
        !c ||
        !ids.has(c.team) ||
        c.team === c.opponent ||
        !ids.has(c.opponent) ||
        ![c.wins, c.losses, c.unknown].every(count)
      )
        return false;
      const other = cells.get(c.opponent + "-" + c.team);
      return other?.wins === c.losses && other.unknown === c.unknown;
    })
  );
}
// The service elides optional defaults when returning the resolved definition.
// A structured edit may never acquire, reverse or lose a requested difference.
export function sameDirection(q: GameRequest, sent?: GameRequest) {
  if (!sent || (!q.split_difference && !sent.split_difference)) return true;
  function canonical(value: unknown): unknown {
    if (Array.isArray(value)) return value.map(canonical);
    if (!record(value)) return value;
    return Object.entries(value)
      .filter(
        ([k, v]) =>
          v != null &&
          v !== false &&
          !(k === "owner" && v === "subject") &&
          !(k === "state" && v === "with") &&
          !(k === "conditions" && Array.isArray(v) && !v.length) &&
          !(k === "side" && v === "team" && !("ids" in value)),
      )
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([key, v]) => [key, canonical(v)]);
  }
  const scope = (r: GameRequest) =>
    JSON.stringify([
      r.split_difference,
      r.player_ids,
      r.split_by_player,
      r.metric,
      r.calculation,
      r.analysis?.measures,
      r.analysis?.minimums.map((m) => [m.stat, m.minimum, m.by]),
      r.analysis?.having.map((h) => [h.column, h.op, h.value]),
      r.minimum,
      r.min_attempts,
      r.game_ids,
      r.season,
      r.end_season,
      r.season_type,
      r.start_date,
      r.end_date,
      r.team_ids,
      r.opponent_ids,
      canonical(r.steps),
    ]);
  return scope(sent) === scope(q);
}

export function validGameEvidence(result: GameResult) {
  const comparison = result.comparison;
  const team = result.request.subject === "team";
  const pair = team ? result.request.team_ids : result.request.player_ids;
  return (
    validMatrix(result) &&
    (!result.request.split_difference ||
      (!result.counterpart &&
        result.rows.length <= 2 &&
        new Set(result.rows.map((r) => r?.group?.presence)).size ===
          result.rows.length &&
        result.rows.every(
          (r) =>
            r?.player_id === pair?.[0] &&
            (r.group?.player == null || r.group.player === r.player_id) &&
            (r.group?.presence === "with" || r.group?.presence === "without"),
        ))) &&
    (!result.differences || numbers(result.differences)) &&
    (!comparison ||
      (pair?.length === 2 &&
        result.rows.length === 2 &&
        comparison.first === pair[0] &&
        comparison.second === pair[1] &&
        comparison.first !== comparison.second &&
        pair.every((id) =>
          result.rows.some(
            (row) => id === (team ? row?.team_id : row?.player_id),
          ),
        ) &&
        numbers(comparison.relative) &&
        numbers(comparison.differences))) &&
    result.rows.every(
      (r) =>
        !!r &&
        fields(r) &&
        (result.request.matchup?.kind !== "frequency" ||
          result.request.group_by !== "team" ||
          (count(r.team_id) && r.team_id && r.group?.team === r.team_id)) &&
        (!r.line || numbers(r.line)) &&
        (!r.values || numbers(r.values)) &&
        (!r.team_abbrs || texts(r.team_abbrs)) &&
        (!r.group ||
          (record(r.group) && Object.values(r.group).every(scalar))) &&
        [r.player_name, r.team_name, r.label].every(
          (s) => s == null || typeof s === "string",
        ) &&
        texts(r.game_ids),
    )
  );
}
export function sameSplit(
  result: GameResult,
  other: GameResult,
  size = result.page_size,
) {
  if (
    other.counterpart ||
    other.generation !== result.generation ||
    other.cutoff !== result.cutoff ||
    other.offset ||
    other.drill !== result.drill ||
    other.page_size !== size
  )
    return false;
  const { steps, ...subject } = result.request;
  const { steps: partner, ...alternate } = other.request;
  if (
    JSON.stringify(subject) !== JSON.stringify(alternate) ||
    steps.length !== partner.length
  )
    return false;
  let presence = 0;
  const unchanged = steps.every((step, i) => {
    const opposite = partner[i];
    if (!("player_id" in step))
      return JSON.stringify(step) === JSON.stringify(opposite);
    presence++;
    return (
      "player_id" in opposite &&
      step.player_id === opposite.player_id &&
      [step, opposite].every(
        (s) =>
          s.side !== "opponent" &&
          s.state !== "missed" &&
          !s.reason &&
          !s.conditions?.length,
      ) &&
      (step.state ?? "with") !== (opposite.state ?? "with")
    );
  });
  return presence === 1 && unchanged;
}
