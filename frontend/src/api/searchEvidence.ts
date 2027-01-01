import { agreesAtSource, consistentRates } from "./derivedEvidence";
import { totalUnits } from "./metricTerms";
import { sameFields } from "./sameFields";
/** Validate optional evidence before it can enter history, a card or a download. */
import type { GameRequest, GameResult, ResultRow } from "./search";
import type { Stage, StudyResult, StudyRow, BandKeys } from "./study";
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
const club = (value: unknown) =>
  value == null ||
  (record(value) &&
    count(value.team_id) &&
    typeof value.team_abbr === "string" &&
    typeof value.first_season === "string" &&
    typeof value.last_season === "string");
// Coverage and proof flags are optional on older transports. A supplied
// flag must be a boolean. In particular, "false" must never prove a claim.
const flag = (value: unknown) =>
  value === undefined || typeof value === "boolean";
const place = (value: unknown) =>
  value == null || (count(value) && value !== 0);
function coverageProof(
  x: Partial<
    Pick<
      GameResult,
      | "complete"
      | "membership_complete"
      | "rank_complete"
      | "additional_possible_groups"
    >
  >,
) {
  return (
    !!x &&
    flag(x.complete) &&
    flag(x.membership_complete) &&
    (x.rank_complete === null || flag(x.rank_complete)) &&
    (x.additional_possible_groups == null ||
      count(x.additional_possible_groups))
  );
}
function positionProof(row: StudyRow | ResultRow) {
  const e = row?.evidence;
  if (!row || !place(row.rank) || !place(row.tied)) return false;
  if (e == null) return true;
  const range = e.rank_range;
  return (
    typeof e === "object" &&
    !Array.isArray(e) &&
    flag(e.membership_complete) &&
    flag(e.eligibility_complete) &&
    (!("sample_complete" in e) || flag(e.sample_complete)) &&
    (e.position_complete === null || flag(e.position_complete)) &&
    (e.ties_complete === null || flag(e.ties_complete)) &&
    place(e.verified_rank) &&
    place(e.verified_tied) &&
    (!("peer_count" in e) ||
      e.peer_count === undefined ||
      count(e.peer_count)) &&
    (range == null ||
      (Array.isArray(range) &&
        range.length === 2 &&
        range.every((n) => count(n) && n > 0) &&
        range[0] <= range[1])) &&
    !(
      e.position_complete &&
      e.verified_rank != null &&
      row.rank != null &&
      row.rank !== e.verified_rank
    ) &&
    !(
      e.ties_complete &&
      e.verified_tied != null &&
      row.tied != null &&
      row.tied !== e.verified_tied
    )
  );
}
const fields = (row: StudyRow | ResultRow) => {
  const e = row.evidence;
  return (
    club(row.club) &&
    (!("opponent_club" in row) || club(row.opponent_club)) &&
    (!row.missing || texts(row.missing)) &&
    (!row.rate_inputs ||
      (record(row.rate_inputs) &&
        Object.values(row.rate_inputs).every(pair))) &&
    (!e ||
      (record(e) &&
        texts(e.uncertain_measures) &&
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
export function validBand(cuts: number[], band: BandKeys) {
  return (
    !!band &&
    Array.isArray(cuts) &&
    Array.isArray(band.cuts) &&
    cuts.length > 0 &&
    cuts.length === band.cuts.length &&
    cuts.every(
      (v, i) =>
        Number.isFinite(v) && v === band.cuts[i] && (!i || v > cuts[i - 1]),
    ) &&
    Array.isArray(band.keys) &&
    band.keys.length === cuts.length + 1 &&
    new Set(band.keys).size === band.keys.length &&
    band.keys.every(
      (k) =>
        typeof k === "string" &&
        k.trim() &&
        !["All", "Unknown", "Undefined"].includes(k),
    )
  );
}
export function validBandKeys(stage: Stage, axes?: Record<string, BandKeys>) {
  if (axes === undefined) return true;
  return (
    stage.kind === "games" &&
    record(axes) &&
    Array.isArray(stage.bands) &&
    stage.bands.length > 0 &&
    stage.bands.length === Object.keys(axes).length &&
    stage.bands.every(
      (b) => b && Object.hasOwn(axes, b.id) && validBand(b.cuts, axes[b.id]),
    )
  );
}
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
    positionProof(row) &&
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
  if (!validCreditScope(result) || !validSubjects(result)) return false;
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

// A subject can be implicit in a grouped row. Two supplied bindings
// must agree, including when a one-sided sample has no companion.
export function foreignSubject(q: GameRequest, r: ResultRow) {
  if (q.matchup) return false;
  const team = q.subject === "team";
  const ids = team ? q.team_ids : q.player_ids;
  const id = team ? r.team_id : r.player_id;
  const group = r.group?.[team ? "team" : "player"];
  return (
    (id != null && group != null && id !== group) ||
    (!!ids?.length &&
      (id != null || typeof group === "number") &&
      !ids.includes(id ?? Number(group)))
  );
}
// Bind a player to the directory on this response only. A blank name or
// a subtotal is not contradictory. Franchise names may vary across seasons.
export function validSubjects(r: GameResult | StudyResult) {
  const names = new Map<number, string>();
  function agrees(id: unknown, name: unknown) {
    if (typeof id !== "number" || typeof name !== "string" || !name.trim())
      return true;
    const key = name
      .normalize("NFD")
      .replace(/\p{Mark}/gu, "")
      .toLowerCase()
      .trim();
    const existing = names.get(id);
    if (existing != null) return key === existing;
    names.set(id, key);
    return true;
  }
  const ambiguous = new Set<number>();
  for (const person of r.identities?.players ?? []) {
    if (!agrees(person.id, person.name)) ambiguous.add(person.id);
  }
  for (const id of ambiguous) names.delete(id);
  if ("view" in r) {
    // A summary or derived column can keep a source player key. Follow
    // that one lineage only. A match can have two different populations.
    let source = r.view;
    let stage: Stage | undefined;
    for (let i = r.request.stages.length - 1; i >= 0; i--) {
      const current = r.request.stages[i];
      if (current.name !== source) continue;
      if (current.kind === "summary" || current.kind === "derive")
        source = current.source;
      else {
        stage = current;
        break;
      }
    }
    const games = stage?.kind === "games" ? stage : undefined;
    const team = games?.subject === "team";
    const selected = team
      ? games?.team_ids
      : stage?.kind === "ratings"
        ? stage.player_ids
        : games?.player_ids;
    return [...r.rows, ...(r.leaders ?? [])].every((row) => {
      if (!row.keys || !row.labels) return false;
      if (
        ["player", "team", "opponent", "passer"].some((k) => {
          const value = row.keys[k];
          return (
            value != null && value !== "All" && (!count(value) || value === 0)
          );
        })
      )
        return false;
      const id = team ? row.keys.team : row.keys.player;
      return (
        (!selected?.length ||
          typeof id !== "number" ||
          selected.includes(id)) &&
        agrees(row.keys.player, row.labels.player)
      );
    });
  }
  const q = r.request;
  return r.rows.every(
    (x) =>
      !foreignSubject(q, x) &&
      agrees(x.player_id ?? x.group?.player, x.player_name),
  );
}

// Even a truncated list can disprove a purported partition. It can
// never certify one. Periods and rotation intervals are separate credits.
export function distinctPresence(r: GameResult, other?: GameResult) {
  const q = r.request;
  if (
    (!q.split_by_player && !other) ||
    q.sequence ||
    q.period ||
    (q.basis && q.basis !== "game")
  )
    return true;
  const team = q.subject === "team";
  const ids = team ? q.team_ids : q.player_ids;
  const games = new Map<string, string>();
  function check(x: ResultRow, side: unknown) {
    const id =
      (team
        ? (x.team_id ?? x.group?.team)
        : (x.player_id ?? x.group?.player)) ??
      (ids?.length === 1 ? ids[0] : null);
    if (id == null || typeof side !== "string") return true;
    for (const game of x.game_ids ?? []) {
      const k = id + "/" + game;
      const seen = games.get(k);
      if (seen != null && seen !== side) return false;
      games.set(k, side);
    }
    return true;
  }
  return other
    ? r.rows.every((x) => check(x, "requested")) &&
        other.rows.every((x) => check(x, "opposite"))
    : r.rows.every((x) => check(x, x.group?.presence));
}

// The owning request binds every source of game identity, including
// explicit IDs kept separately from the box lines on a continuation.
export function withinGameSelection(
  row: StudyRow | ResultRow,
  games: ReadonlySet<string>,
) {
  if (!row || typeof row !== "object") return false;
  const group = "keys" in row ? row.keys : row.group;
  return (
    (group?.game == null || games.has(String(group.game))) &&
    (!row.performance || games.has(row.performance.game_id)) &&
    (!("game_ids" in row) ||
      (Array.isArray(row.game_ids) &&
        row.game_ids.every((id) => games.has(id)))) &&
    (!("value" in row) ||
      !Array.isArray(row.value) ||
      row.value.every((g) => games.has(g?.game_id)))
  );
}

// Only validate relationships explicitly supplied by the engine. An
// appearance can have multiple credits, so a repeated game ID is valid.
// The same rotation interval cannot represent both sides of a split.
export function validCreditScope(result: StudyResult | GameResult) {
  const study = "view" in result;
  const q = study
    ? result.request.stages.find((s) => s.name === result.view)
    : result.request;
  if (!coverageProof(result)) return false;
  const rows =
    study && result.leaders ? [...result.rows, ...result.leaders] : result.rows;
  if (!rows.every(positionProof)) return false;
  if (study) {
    if (
      (q &&
        "kind" in q &&
        !consistentRates(q, result.columns, rows as StudyRow[])) ||
      !result.stages.every(
        (s) =>
          coverageProof(s) &&
          [s.inputs, s.groups, s.selection_count].every(
            (v) => v === undefined || count(v),
          ) &&
          texts(s.keys) &&
          new Set(s.keys).size === s.keys.length &&
          (s.excluded === undefined ||
            (record(s.excluded) && Object.values(s.excluded).every(count))),
      )
    )
      return false;
  } else {
    // A drill replaces value with the requested game slice. Matrix and
    // matchup counts may have no scalar mirror on this wire version.
    if (
      (result.display_complete !== null && !flag(result.display_complete)) ||
      result.rows.some(
        (row) =>
          !Array.isArray(row.value) &&
          row.answer_value !== undefined &&
          !(result.request.matchup && row.answer_value === null) &&
          row.answer_value !== row.value,
      )
    )
      return false;
  }
  if (!q || ("kind" in q && q.kind !== "games")) return true;
  const ordinary = !q.basis || q.basis === "game";
  if (ordinary && !q.game_ids?.length) return true;
  const games = q.game_ids?.length ? new Set(q.game_ids) : undefined;
  const seen = new Set<string>();
  const valid = (id: unknown, ids?: number[] | null) =>
    id == null ||
    id === "All" ||
    !ids?.length ||
    (typeof id === "number" && ids.includes(id));
  for (const row of rows) {
    if (!row) return false;
    const group = "keys" in row ? row.keys : row.group;
    if (games && !withinGameSelection(row, games)) return false;
    if (ordinary || !group) continue;
    if ("kind" in q) {
      if (
        !valid(group.player, q.player_ids) ||
        !valid(group.team, q.team_ids) ||
        !valid(group.opponent, q.opponent_ids) ||
        (group.passer != null &&
          group.passer !== "All" &&
          (group.player === group.passer ||
            !valid(group.passer, q.shots?.assisted_by)))
      )
        return false;
    } else if (q.basis === "on_off") {
      const p =
        group.player ?? ("player_id" in row ? row.player_id : undefined);
      const state = group.presence_state;
      if (
        q.court_minutes
          ? state !== q.court_minutes ||
            p !== q.player_ids?.[0] ||
            p === q.player_ids?.[1]
          : state !== "off" && state !== "on"
      )
        return false;
      const id = JSON.stringify([
        p,
        Object.keys(group)
          .sort()
          .map((k) => [k, group[k]]),
      ]);
      if (seen.has(id)) return false;
      seen.add(id);
    } else if (q.basis === "lineup" && q.player_ids?.length) {
      const roster = String(group.lineup).split("-").filter(Boolean);
      if (
        roster.length !== 5 ||
        new Set(roster).size !== 5 ||
        !q.player_ids.every((id) => roster.includes(String(id)))
      )
        return false;
    }
  }
  return true;
}
// A personal full-game row has exactly one performance per game. Never
// apply this equality to multi-player groups, periods, runs or court time.
function personalSample(result: GameResult, row: ResultRow) {
  const q = result.request;
  if (
    !row.player_id ||
    q.subject === "team" ||
    q.period ||
    q.matchup ||
    q.sequence ||
    (q.basis && q.basis !== "game") ||
    result.drill != null
  )
    return true;
  const s = row.sample;
  if (
    !s ||
    !count(s.performances) ||
    s.performances > result.qualified.performances ||
    (s.games !== undefined && s.games !== s.performances)
  )
    return false;
  if (
    q.analysis ||
    q.calculation !== "average" ||
    !Object.hasOwn(totalUnits, q.metric) ||
    row.evidence?.sample_complete === false ||
    typeof row.value !== "number"
  )
    return true;
  const total = s.totals?.[q.metric];
  return (
    (s.average == null || agreesAtSource(row.value, s.average)) &&
    (s.total == null || total == null || agreesAtSource(s.total, total)) &&
    (s.total == null ||
      !Number.isSafeInteger(s.total) ||
      !s.performances ||
      agreesAtSource(row.value, s.total / s.performances))
  );
}

export function validGameEvidence(result: GameResult) {
  const comparison = result.comparison;
  const team = result.request.subject === "team";
  const pair = team ? result.request.team_ids : result.request.player_ids;
  return (
    validMatrix(result) &&
    validCreditScope(result) &&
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
        personalSample(result, r) &&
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
    ) &&
    validSubjects(result) &&
    distinctPresence(result)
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
  if (!sameFields(subject, alternate) || steps.length !== partner.length)
    return false;
  let presence = 0;
  const unchanged = steps.every((step, i) => {
    const opposite = partner[i];
    if (!("player_id" in step)) return sameFields(step, opposite);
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
