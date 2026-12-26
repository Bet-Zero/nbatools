import catalog from "../../api/statLines.json";
import { measureKeys } from "../../lib/statLines";
import { measureChanges } from "./measureChanges";
import {
  splitPhrase,
  describeRequest,
  describeStep,
  seasonName,
  matchupStat,
  groups,
  namesFor,
} from "../../lib/search";
import type {
  ColumnId,
  GameRequest,
  GameResult,
  Presence,
} from "../../api/search";
import type { SampleRow } from "./logs";
export { withMeasures } from "../../lib/statLines";
export const families: Record<string, string[]> = {
  Compact: ["pts", "reb", "ast"],
  Extended: [
    "pts",
    "reb",
    "ast",
    "tov",
    "stl",
    "blk",
    "fg_pct",
    "fg3_pct",
    "ts_pct",
  ],
  Traditional: ["pts", "reb", "ast", "minutes", "tov", "stl", "blk"],
  Shooting: [
    "fgm",
    "fga",
    "fg_pct",
    "fg3m",
    "fg3a",
    "fg3_pct",
    "ftm",
    "fta",
    "ft_pct",
  ],
  Advanced: ["efg_pct", "ts_pct", "fta_rate", "plus_minus"],
};
export const labels: Record<string, string> = {
  pts: "PPG",
  reb: "RPG",
  oreb: "OREB/G",
  dreb: "DREB/G",
  pf: "PF/G",
  ast: "APG",
  stl: "SPG",
  blk: "BPG",
  tov: "TOV/G",
  minutes: "MPG",
  fgm: "FGM/G",
  fga: "FGA/G",
  fg3m: "3PM/G",
  fg3a: "3PA/G",
  ftm: "FTM/G",
  fta: "FTA/G",
  fta_rate: "FTA/FGA",
  fg_pct: "FG%",
  fg3_pct: "3P%",
  ft_pct: "FT%",
  efg_pct: "eFG%",
  ts_pct: "TS%",
  plus_minus: "±/G",
};
export function isFraction(key: string) {
  return key === "fta_rate" || key.endsWith("_pct");
}
export function display(n: unknown, key: string) {
  return typeof n !== "number"
    ? "—"
    : isFraction(key)
      ? (100 * n).toFixed(1) + "%"
      : n.toFixed(1);
}
export function participant(q: GameRequest) {
  return q.steps.find((s): s is Presence => "player_id" in s);
}
export function venueFilter(q: GameRequest) {
  return q.steps.find((s) => "venue" in s)?.venue;
}
export function resultFilter(q: GameRequest) {
  return q.steps.find((s) => "wl" in s)?.wl;
}
export const splitKeys = measureKeys;
export function titleFor(k: ColumnId) {
  const spec = catalog[k];
  return k === "win_pct"
    ? "Win %"
    : k.startsWith("total_")
      ? "Total " + matchupStat(spec.metric)
      : labels[spec.metric] || spec.unit;
}
export function splitTitle(q: GameRequest, compact = false) {
  if (q.analysis) {
    const measures = q.analysis.measures;
    if (compact && measures.length > 3)
      return (
        measures.slice(0, 3).map(titleFor).join(" · ") +
        " + " +
        (measures.length - 3) +
        " more"
      );
    return measures.map(titleFor).join(" · ");
  }
  if (q.calculation === "record") return "W–L";
  if (q.calculation === "total") return "Total " + matchupStat(q.metric);
  if (q.metric === "win_pct") return "Win %";
  return labels[q.metric];
}
export function splitOutcome(q: GameRequest) {
  const wl = resultFilter(q),
    venue = venueFilter(q);
  return (
    (venue ? venue + " " : "") +
    (wl === "W" ? "wins" : wl === "L" ? "losses" : "games")
  );
}
export function sampleCount(n: number, outcome: string) {
  return (
    n +
    " " +
    (n === 1
      ? outcome.replace(/losses$/, "loss").replace(/(win|game)s$/, "$1")
      : outcome)
  );
}

export function competition(q: GameRequest) {
  return q.season.replace("-", "–") + " " + q.season_type.toLowerCase();
}

export function surname(name?: string) {
  return name
    ?.replace(/ (?:Jr\.?|Sr\.?|II|III|IV|V)$/i, "")
    .split(" ")
    .at(-1);
}
export function splitDimension(q: GameRequest) {
  const [primary, by, ...rest] = groups(q);
  return primary === (q.subject ?? "player") &&
    !rest.length &&
    (by === "venue" || by === "outcome" || by === "role")
    ? by
    : null;
}
function groupLabel(value: string | number | undefined) {
  if (value === "W") return "Wins";
  if (value === "L") return "Losses";
  const word = String(value ?? "Unknown").replaceAll("_", " ");
  return word.charAt(0).toUpperCase() + word.slice(1);
}
/** Limits common to each side, beyond the subject, venue and outcome. */
export function splitConstraints({ request: q, identities }: GameResult) {
  return [
    q.start_date && q.start_date === q.end_date
      ? "On " + q.start_date
      : [
          q.start_date && "From " + q.start_date,
          q.end_date && (q.start_date ? "through " : "Through ") + q.end_date,
        ]
          .filter(Boolean)
          .join(" "),
    q.subject !== "team" &&
      q.team_ids?.length &&
      "For " + namesFor(q.team_ids, "teams", identities),
    q.opponent_ids?.length &&
      "vs " + namesFor(q.opponent_ids, "teams", identities),
    ...q.steps
      .filter((s) => !("wl" in s || "venue" in s || "player_id" in s))
      .map((s) => describeStep(s, identities)),
  ]
    .filter(Boolean)
    .join(" · ");
}
export function splitInfo(result: GameResult) {
  const q = result.request,
    p = participant(q),
    id = q.split_by_player || p?.player_id;
  const name =
    result.identities?.players.find((x) => x.id === id)?.name ||
    "Player #" + id;
  const last = surname(name);
  const selected = q.split_by_player
    ? splitPhrase(q).toLowerCase()
    : p?.state || "with";
  const outcome = splitOutcome(q);
  const player =
    q.subject === "team"
      ? result.rows[0]?.team_name ||
        result.counterpart?.rows[0]?.team_name ||
        result.identities?.teams.find((x) => x.id === q.team_ids?.[0])?.name
      : result.rows[0]?.player_name ||
        result.counterpart?.rows[0]?.player_name ||
        result.identities?.players.find((x) => x.id === q.player_ids?.[0])
          ?.name;
  const by = splitDimension(q);
  const constraints = splitConstraints(result);
  const when = [q.season, constraints].filter(Boolean).join(" · ");
  if (by) {
    const title =
      (q.subject === "team" ? player : surname(player)) +
      " " +
      splitTitle(q, true) +
      " by " +
      by +
      (outcome === "games" ? "" : " in " + outcome) +
      " · " +
      when;
    const rows = result.rows.map((row, drill) => ({
      row,
      drill,
      result,
      label: groupLabel(row.group?.[by]),
    }));
    return {
      rows,
      title,
      name: by,
      last: undefined,
      player,
      selected: "by",
      outcome,
    };
  }
  const title =
    (q.subject === "team" ? player : surname(player)) +
    " " +
    splitTitle(q, true) +
    " " +
    (selected === "without"
      ? "w/o"
      : selected === "with"
        ? "with"
        : q.split_difference
          ? selected
          : "with & without") +
    " " +
    last +
    (outcome === "games" ? "" : " in " + outcome) +
    " · " +
    when;
  const rows: SampleRow[] = [];
  for (const r of [result, result.counterpart]) {
    if (!r) continue;
    r.rows.forEach((row, drill) => {
      const state =
        row.group?.presence ?? participant(r.request)?.state ?? "with";
      rows.push({
        row,
        result: r,
        drill,
        label: (state === "with" ? "With " : "Without ") + last,
      });
    });
  }
  return { rows, title, name, last, player, selected, outcome };
}
export function inline(r: GameResult) {
  const q = r.request;
  const p = participant(q);
  const dimension = splitDimension(q);
  if (
    dimension
      ? p ||
        q.split_by_player ||
        r.counterpart ||
        r.rows.some((x) => x.group?.[dimension] == null)
      : q.split_by_player
        ? p
        : !p ||
          p.side === "opponent" ||
          p.conditions?.length ||
          p.reason ||
          p.state === "missed"
  )
    return false;
  if (
    q.split_by_player &&
    (r.counterpart ||
      r.rows.length > 2 ||
      new Set(r.rows.map((row) => row.group?.presence)).size !==
        r.rows.length ||
      r.rows.some(
        (row) =>
          row.group?.presence !== "with" && row.group?.presence !== "without",
      ))
  )
    return false;
  if (
    q.minimum > 1 ||
    q.min_attempts ||
    q.rank ||
    q.limit ||
    q.steps.filter((s) => "venue" in s).length > 1 ||
    q.steps.filter((s) => "wl" in s).length > 1 ||
    q.steps.filter((s) => "player_id" in s).length > 1
  )
    return false;
  if (
    !r.complete ||
    r.counterpart?.complete === false ||
    r.counterpart?.rows.some((x) => typeof x.value !== "number" || !x.line)
  )
    return false;
  return !!(
    r.drill == null &&
    !r.has_more &&
    !r.offset &&
    (!q.analysis ||
      (!q.analysis.having.length &&
        !q.analysis.minimums.length &&
        q.analysis.measures.every((k) => splitKeys.includes(k)))) &&
    ["average", "rate", "total", "record"].includes(q.calculation) &&
    (q.subject === "team"
      ? q.team_ids?.length === 1
      : q.player_ids?.length === 1) &&
    (dimension || q.group_by === (q.subject ?? "player")) &&
    !q.period &&
    !q.sequence &&
    (!q.basis || q.basis === "game") &&
    !q.end_season &&
    !q.game_ids &&
    (labels[q.metric] || q.metric === "win_pct") &&
    (dimension || q.split_by_player || p) &&
    q.steps.every((s) => !("last" in s || "op" in s)) &&
    r.rows.length &&
    r.rows.every((x) => x.line && typeof x.value === "number") &&
    (!r.counterpart || r.counterpart.generation === r.generation)
  );
}
/** A one-sided question also displays the complementary sample. Keep each
 * source definition with its values, without cloning the nested result. */
export function splitExport(
  result: GameResult,
  rows: SampleRow[],
  labelFor = (item: SampleRow) => item.label,
): GameResult {
  return {
    ...result,
    counterpart: undefined,
    rows: rows.map((item) => ({
      ...item.row,
      label: labelFor(item),
      drill_index: item.drill,
      sample_definition: item.result.request,
      group: { ...item.row.group, split: labelFor(item) },
    })),
    // Keep the first-minus-second contract even when the exported order changes.
    differences:
      result.differences && rows.length === 2 && rows[0].drill === 1
        ? Object.fromEntries(
            Object.entries(result.differences).map(([k, v]) => [
              k,
              v == null || v === 0 ? v : -v,
            ]),
          )
        : result.differences,
    group_count: rows.length,
    ...(result.definition_version && { qualified_group_count: rows.length }),
    notes: [...new Set(rows.flatMap((x) => x.result.notes))],
  };
}
export function ordinarySplit(q: GameRequest) {
  const next = { ...q };
  delete next.split_difference;
  return next;
}
export function withOutcome(q: GameRequest, wl: string): GameRequest {
  if (wl !== "W" && wl !== "L")
    return { ...q, steps: q.steps.filter((s) => !("wl" in s)) };
  const steps: GameRequest["steps"] = resultFilter(q)
    ? q.steps.map((s) => ("wl" in s ? { wl } : s))
    : [...q.steps, { wl }];
  return { ...q, steps };
}
const counting: Record<string, string> = {
  points: "pts",
  assists: "ast",
  rebounds: "reb",
  "offensive rebounds": "oreb",
  "defensive rebounds": "dreb",
  "personal fouls": "pf",
  blocks: "blk",
  steals: "stl",
  minutes: "minutes",
  turnovers: "tov",
  "field goals made": "fgm",
  "field goal attempts": "fga",
  "threes made": "fg3m",
  "three point attempts": "fg3a",
  "free throws made": "ftm",
  "free throw attempts": "fta",
  "free throw attempt rate": "fta_rate",
};
export function wordingFor(r: GameResult) {
  if (splitConstraints(r)) return describeRequest(r.request, r.identities);
  const { player, name, selected, outcome } = splitInfo(r);
  const q = r.request;
  const unit = (stat: string, calculation: string) => {
    if (calculation === "rate")
      return stat === "win_pct"
        ? "win percentage"
        : stat === "fta_rate"
          ? "free throw attempt rate"
          : labels[stat];
    const field =
      Object.keys(counting).find((k) => counting[k] === stat) ?? "plus minus";
    return calculation === "total" ? "total " + field : field + " per game";
  };
  const metric = q.analysis
    ? q.analysis.measures
        .map((k) => unit(catalog[k].metric, catalog[k].calculation))
        .join(" and ")
    : q.calculation === "record"
      ? "record"
      : unit(q.metric, q.calculation);
  return (
    player +
    " " +
    metric +
    " " +
    selected +
    " " +
    name +
    (outcome === "games" ? "" : " in " + outcome) +
    " in the " +
    q.season +
    " " +
    q.season_type.toLowerCase()
  );
}
export function follow(q: GameRequest, raw: string): GameRequest | null {
  const edits = measureChanges(q, raw);
  if (edits) return edits.length === 1 ? edits[0].request : null;
  return followFilter(q, raw);
}
export function followFilter(q: GameRequest, raw: string): GameRequest | null {
  const text = raw
    .toLowerCase()
    .trim()
    .replace(/[?.!]$/, "")
    .replace(/^(what about |how about |only |in )/, "")
    .replace(/ (instead|only)$/, "");
  if (
    /^(wins|losses|all games)$/.test(text) &&
    !q.steps.some((s) => "op" in s) &&
    q.steps.filter((s) => "wl" in s).length <= 1
  )
    return withOutcome(q, text === "wins" ? "W" : text === "losses" ? "L" : "");
  if (
    /^(?:at |on the )?(home|away|road|all venues)(?: games)?$/.test(text) &&
    !q.steps.some((s) => "op" in s) &&
    q.steps.filter((s) => "venue" in s).length <= 1
  ) {
    const venue = text.includes("home") ? "home" : "away";
    if (text.includes("all venues"))
      return venueFilter(q)
        ? { ...q, steps: q.steps.filter((s) => !("venue" in s)) }
        : null;
    return {
      ...q,
      steps: venueFilter(q)
        ? q.steps.map((s) => ("venue" in s ? { venue } : s))
        : [...q.steps, { venue }],
    };
  }
  const p = participant(q);
  if (
    q.split_difference &&
    /^(both|with and without(?: him| them)?)$/.test(text)
  )
    return ordinarySplit(q);
  if (
    /^(with|without) (him|them)$/.test(text) &&
    (p || q.split_by_player) &&
    (!p || (p.state !== "missed" && !p.conditions?.length && !p.reason)) &&
    q.steps.filter((s) => "player_id" in s).length <= 1
  ) {
    const state = text.startsWith("with ") ? "with" : "without";
    if (q.split_by_player)
      return {
        ...ordinarySplit(q),
        split_by_player: null,
        steps: [...q.steps, { player_id: q.split_by_player, state }],
      };
    return {
      ...q,
      steps: q.steps.map((s) => ("player_id" in s ? { ...s, state } : s)),
    };
  }
  if (/^remove (the )?(minimum|floor)$/.test(text)) {
    if (q.analysis)
      return q.analysis.minimums.length === 1
        ? { ...q, analysis: { ...q.analysis, minimums: [] } }
        : null;
    if (q.min_attempts && q.minimum > 1) return null;
    return q.min_attempts || q.minimum > 1
      ? { ...q, minimum: 1, min_attempts: null }
      : null;
  }
  const m = text.match(
    /^(?:min(?:imum)?|at least) (\d+)(?: (?:such )?games)?$/,
  );
  if (m && !q.analysis && Number(m[1]) > 0)
    return { ...q, minimum: Number(m[1]) };
  if (
    /^compare (?:with |to )?(?:last|previous) (?:season|year)$/.test(text) &&
    !q.end_season &&
    !q.start_date &&
    !q.end_date &&
    !q.game_ids &&
    !q.sequence &&
    !q.rank &&
    !q.split_by_player &&
    !q.steps.some((s) => "last" in s)
  ) {
    const subject = q.subject || "player";
    const dimension = splitDimension(q);
    if (q.group_by !== subject && !dimension) return null;
    const analysis = q.analysis
      ? {
          ...q.analysis,
          minimums: q.analysis.minimums.map((f) => ({
            ...f,
            by: [...new Set([...f.by, "season" as const])],
          })),
        }
      : undefined;
    return {
      ...q,
      analysis,
      season: seasonName(Number(q.season.slice(0, 4)) - 1),
      end_season: q.season,
      group_by: dimension
        ? [subject, "season", dimension]
        : [subject, "season"],
    };
  }
  return null;
}

export function splitGap(delta: number, metric: string, rows: SampleRow[]) {
  const percentage = isFraction(metric);
  const amount = Math.abs(delta) * (percentage ? 100 : 1);
  if (!amount) return percentage ? "Equal percentages" : "Equal averages";
  return (
    (amount < 0.05 ? "Less than 0.1" : amount.toFixed(1)) +
    " " +
    (percentage ? "percentage points" : labels[metric]) +
    " higher · " +
    rows[delta > 0 ? 0 : 1].label
  );
}
