import catalog from "../../api/statLines.json";
import { primary } from "../../lib/statLines";
import {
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
  Metric,
  Presence,
} from "../../api/search";
import type { SampleRow } from "./logs";
export const families: Record<string, string[]> = {
  Compact: ["pts", "reb", "ast"],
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
export const splitKeys = (Object.keys(catalog) as ColumnId[]).filter((k) => {
  const c = catalog[k];
  return (
    (labels[c.metric] || c.metric === "win_pct") &&
    ["average", "total", "rate"].includes(c.calculation)
  );
});
export function withMeasures(
  q: GameRequest,
  measures: ColumnId[],
): GameRequest {
  return {
    ...q,
    ...primary(measures[0]),
    analysis: {
      version: "1",
      within: [],
      minimums: [],
      having: [],
      ...q.analysis,
      measures,
    },
  };
}
export function titleFor(k: ColumnId) {
  const spec = catalog[k];
  return k === "win_pct"
    ? "Win %"
    : k.startsWith("total_")
      ? "Total " + matchupStat(spec.metric)
      : labels[spec.metric] || spec.unit;
}
export function splitTitle(q: GameRequest) {
  if (q.analysis) return q.analysis.measures.map(titleFor).join(" · ");
  if (q.calculation === "record") return "W–L";
  if (q.calculation === "total") return "Total " + matchupStat(q.metric);
  if (q.metric === "win_pct") return "Win %";
  return labels[q.metric];
}
function surname(name?: string) {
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
  const selected = q.split_by_player ? "with and without" : p?.state || "with";
  const wl = resultFilter(q),
    venue = venueFilter(q);
  const outcome =
    (venue ? venue + " " : "") +
    (wl === "W" ? "wins" : wl === "L" ? "losses" : "games");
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
      splitTitle(q) +
      " by " +
      by +
      (wl || venue ? " in " + outcome : "") +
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
    splitTitle(q) +
    " " +
    (selected === "without"
      ? "w/o"
      : selected === "with"
        ? "with"
        : "with & without") +
    " " +
    last +
    (wl || venue ? " in " + outcome : "") +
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
    (dimension || q.split_by_player || r.counterpart) &&
    q.steps.every((s) => !("last" in s || "op" in s)) &&
    r.rows.length &&
    r.rows.every((x) => x.line && typeof x.value === "number") &&
    (!r.counterpart || r.counterpart.generation === r.generation)
  );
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
  const metric = q.analysis
    ? q.analysis.measures.map((k) => catalog[k].label).join(" and ")
    : q.calculation === "record"
      ? "record"
      : q.metric === "win_pct"
        ? "win percentage"
        : q.calculation === "total"
          ? "total " +
            (Object.keys(counting).find((k) => counting[k] === q.metric) ||
              "plus minus")
          : q.calculation === "rate"
            ? q.metric === "fta_rate"
              ? "free throw attempt rate"
              : labels[q.metric]
            : (Object.keys(counting).find((k) => counting[k] === q.metric) ||
                "plus minus") + " per game";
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
  const ranking = /^rank by /i.test(raw.trim());
  const text = raw
    .toLowerCase()
    .trim()
    .replace(/[?.!]$/, "")
    .replace(/^(what about |how about |only |in |rank by )/, "")
    .replace(/ (instead|only)$/, "");
  const named = (word: string) =>
    Object.keys(labels).find(
      (k) => labels[k].toLowerCase() === word || k === word,
    ) || (Object.hasOwn(counting, word) ? counting[word] : undefined);
  const key = named(text);
  if (ranking && !key) return null;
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
  const add = text.match(/^(?:also(?: show)?|add|include) (.+)$/);
  const swap = text.match(/^(?:replace|change) (.+) (?:with|to) (.+)$/);
  if (
    (add || swap) &&
    !q.rank &&
    !q.sequence &&
    !q.period &&
    !q.min_attempts &&
    !q.matchup &&
    (q.basis ?? "game") === "game" &&
    !q.analysis?.having.length &&
    ["average", "rate", "total"].includes(q.calculation)
  ) {
    const target = named((add?.[1] ?? swap?.[2])!);
    const current =
      q.analysis?.measures ??
      splitKeys.filter(
        (k) =>
          catalog[k].calculation === q.calculation &&
          catalog[k].metric === q.metric,
      );
    if (!target || !current.length) return null;
    const from = swap ? named(swap[1]) : null;
    const existing = current.filter((k) => catalog[k].metric === from);
    if (swap && existing.length !== 1) return null;
    const calc = swap ? catalog[existing[0]].calculation : q.calculation;
    const next = splitKeys.find(
      (k) =>
        catalog[k].metric === target &&
        catalog[k].calculation ===
          (isFraction(target)
            ? "rate"
            : calc === "total"
              ? "total"
              : "average"),
    );
    if (!next || current.includes(next) || (add && current.length >= 20))
      return null;
    return withMeasures(
      q,
      add
        ? [...current, next]
        : current.map((k) => (k === existing[0] ? next : k)),
    );
  }
  if (key && q.analysis) {
    if (!q.rank && !ranking) {
      if (q.analysis.measures.length !== 1 || q.analysis.having.length)
        return null;
      return follow(q, "replace " + q.metric + " with " + key);
    }
    const matches = q.analysis.measures.filter(
      (k) => k === "avg_" + key || k === "total_" + key || k === key,
    );
    if (matches.length === 1)
      return {
        ...q,
        rank: q.rank ?? "desc",
        analysis: { ...q.analysis, rank_by: matches[0] },
      };
    return null;
  }
  if (
    key &&
    (q.calculation === "average" ||
      q.calculation === "total" ||
      q.calculation === "rate") &&
    !q.min_attempts
  ) {
    if (isFraction(key) && q.calculation === "total") return null;
    if (ranking && !q.rank) return null;
    return {
      ...q,
      metric: key as Metric,
      calculation: isFraction(key)
        ? "rate"
        : q.calculation === "rate"
          ? "average"
          : q.calculation,
    };
  }
  const p = participant(q);
  if (
    /^(with|without) (him|them)$/.test(text) &&
    (p || q.split_by_player) &&
    (!p || (p.state !== "missed" && !p.conditions?.length && !p.reason)) &&
    q.steps.filter((s) => "player_id" in s).length <= 1
  ) {
    const state = text.startsWith("with ") ? "with" : "without";
    if (q.split_by_player)
      return {
        ...q,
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
