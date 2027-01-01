import type {
  Contributor,
  GameStage,
  StudyResult,
  StudyRow,
} from "../../api/study";
import { timeLabel } from "../../lib/groupDisplay";
import { shortDate, withinSeasons } from "../../lib/displayDates";
import { studyTeam } from "../../lib/studyTeams";
import { plural } from "../../lib/resultDisplay";
import { performance } from "../../lib/performance";

// A grouped contribution has the date of its one verified fixture. It
// need not expose first/last-date columns on the final summary.
export function fixtureLabel(m: Contributor, q: GameStage, defense = false) {
  const day = m.performance?.game_date;
  if (!day || m.games !== 1 || !m.keys.game) return;
  const game = performance(
    {
      keys: m.keys,
      performance: m.performance,
      values: { first_date: day, last_date: day, games: 1 },
    },
    q,
  );
  if (!game) return;
  if (defense)
    return (
      shortDate(day) +
      " vs " +
      game.team_abbr +
      " · " +
      (game.wl === "W" ? "L" : "W")
    );
  return shortDate(day) + " vs " + game.opponent_team_abbr + " · " + game.wl;
}
function memberLabel(
  m: Contributor,
  axis: string,
  q: GameStage,
  defense = false,
) {
  const id = m.keys[axis],
    label = m.labels?.[axis];
  if (axis === "month" || axis === "season") {
    if (
      typeof id !== "string" ||
      label !== id ||
      (axis === "season" && !withinSeasons(q, id))
    )
      return;
    const shown = timeLabel(axis, id);
    if (shown !== id) return shown;
    return;
  }
  if (axis === "game") return fixtureLabel(m, q, defense);
  if (
    typeof id !== "number" ||
    !Number.isSafeInteger(id) ||
    id < 1 ||
    typeof label !== "string" ||
    !label.trim()
  )
    return;
  if (axis === "player" && (!q.player_ids?.length || q.player_ids.includes(id)))
    return label.trim();
  if ((axis === "team" || axis === "opponent") && studyTeam(id, q) === label)
    return label;
}

// The minimum or maximum may be settled while its source identity isn't.
// Bind only an explicit proof for this field, value, group and membership.
// The order of the displayed table and the open game page play no role.
export function summaryMark(r: StudyResult, row: StudyRow, key: string) {
  const proof = row.extrema?.[key];
  if (!proof) return;
  const stage = r.request.stages.find((s) => s.name === r.view);
  if (stage?.kind !== "summary") return;
  const metric = stage.metrics.find((m) => m.id === key);
  const q = r.request.stages.find((s) => s.name === stage.source);
  const source = r.stages.find((s) => s.name === stage.source);
  const { evidence: e } = row;
  if (
    !metric ||
    (metric.op !== "min" && metric.op !== "max") ||
    metric.op !== proof.op ||
    metric.column !== proof.column ||
    q?.kind !== "games" ||
    !source?.membership_complete ||
    source.additional_possible_groups ||
    !e.eligibility_complete ||
    !e.membership_complete ||
    e.uncertain_measures.includes(key) ||
    e.value_ranges?.[key] ||
    row.missing.includes(key) ||
    !Number.isFinite(proof.value) ||
    proof.value !== row.values[key] ||
    !Number.isSafeInteger(proof.tied) ||
    proof.tied < 1 ||
    proof.tied > source.groups ||
    !Array.isArray(proof.members) ||
    proof.members.length !== Math.min(3, proof.tied) ||
    Object.keys(row.keys).length !== stage.by.length ||
    !stage.by.every((k) => Object.hasOwn(row.keys, k))
  )
    return;
  const axes = source.keys.filter((k) => !stage.by.includes(k));
  const defense =
    axes.length === 2 &&
    axes.includes("team") &&
    axes.includes("game") &&
    stage.by.includes("opponent") &&
    q.subject === "team";
  if (
    !defense &&
    (axes.length !== 1 || source.keys.length !== stage.by.length + 1)
  )
    return;
  const axis = defense ? "game" : axes[0];
  const seen = new Set<string | number>();
  const labels = [];
  for (const m of proof.members) {
    if (
      !m?.keys ||
      Object.keys(m.keys).length !== source.keys.length ||
      stage.by.some((k) => m.keys[k] !== row.keys[k]) ||
      seen.has(m.keys[axis]) ||
      (m.games != null && (!Number.isSafeInteger(m.games) || m.games < 1))
    )
      return;
    const label = memberLabel(m, axis, q, defense);
    if (!label) return;
    labels.push(label);
    seen.add(m.keys[axis]);
  }
  const { tied } = proof;
  const games =
    tied === 1 && axis !== "game" ? proof.members[0].games : undefined;
  const names = new Intl.ListFormat("en").format(labels);
  const text =
    tied === 1
      ? [names, games && plural(games, "game")].filter(Boolean).join(" · ")
      : tied > labels.length
        ? plural(tied, axis) + " tied"
        : names + " tied";
  return { text, names, tied, axis, games };
}
