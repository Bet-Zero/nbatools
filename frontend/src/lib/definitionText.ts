/** A reversible, labelled text view of Guided. The opening line explicitly
 * selects structured editing. Unmarked English always goes to /query.
 * Newlines separate clauses, parentheses contain ordered lists, and square
 * brackets group fields. Optional fields retain their types and order.
 */
import { isStudy, type ResolvedRequest } from "../api/study";
import { budgetError, validRequest } from "./answerLink";
import { primary } from "./statLines";
import catalog from "../api/statLines.json";
import type { ColumnId } from "../api/search";
const fields: Record<string, string> = {
  season: "Season",
  end_season: "Through season",
  season_type: "Competition",
  group_by: "Group by",
  by: "Per",
  subject: "Subject",
  steps: "Where in order",
  start_date: "From date",
  end_date: "Through date",
  player_ids: "Players",
  team_ids: "Teams",
  opponent_ids: "Opponents",
  game_ids: "Game IDs",
  measures: "Calculate",
  having: "Keep groups",
  minimums: "Require",
  minimum: "Minimum",
  min_attempts: "Minimum attempts",
  min_value: "At least",
  max_value: "At most",
  strict_min: "Exclude lower bound",
  strict_max: "Exclude upper bound",
  split_by_player: "With and without player",
  split_difference: "Split difference",
  court_minutes: "Teammate clock",
  player_id: "Player",
  state: "Participation",
  wl: "Outcome",
  rank: "Rank",
  rank_by: "Rank by",
  limit: "Limit",
  include_ties: "Include cutoff ties",
  top: "Top ranks",
  focus_id: "Show after ranking",
  count_empty: "Count empty samples",
  within: "Within",
  op: "Operation",
  on: "Match on",
  source: "From step",
  member: "Members of",
  order: "Order",
  assisted_by: "Assisted by",
  analysis: "Stat line",
  args: "Inputs",
};
const labels = new Map(
  Object.entries(fields).map(([k, v]) => [v.toLowerCase(), k]),
);
const title = (k: string) =>
  fields[k] || k.slice(0, 1).toUpperCase() + k.slice(1).replaceAll("_", " ");
const openStudy = "Study NBA data",
  openGame = "Search NBA games";
const number = /^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:e[+-]?\d+)?$/i;
const reserved = (s: string) =>
  number.test(s) || ["true", "false", "null"].includes(s);
function encode(item: unknown, bindings = false): string {
  if (Array.isArray(item))
    return "(" + item.map((v) => encode(v)).join(", ") + ")";
  if (item && typeof item === "object")
    return "[" + clauses(item, bindings).join(" | ") + "]";
  if (
    typeof item === "string" &&
    (reserved(item) ||
      !item ||
      /[\n\r,|=()[\]"\\]/.test(item) ||
      item.trim() !== item)
  )
    return JSON.stringify(item);
  return String(item);
}
function clauses(item: object, bindings = false) {
  return Object.entries(item)
    .filter(([, v]) => v !== undefined)
    .map(
      ([k, v]) =>
        (bindings ? k : title(k)) +
        " = " +
        encode(v, k === "on" && !Array.isArray(v)),
    );
}
export function definitionText(q: ResolvedRequest) {
  if (!isStudy(q)) {
    // For a stat line the engine summary mirrors the first column. Expose a
    // single editable source for that unit, just as in Guided search.
    const fields = q.analysis
      ? { ...q, metric: undefined, calculation: undefined }
      : q;
    return [openGame, ...clauses(fields)].join("\n");
  }
  return [
    openStudy,
    ...q.stages.flatMap(({ kind, name, ...rest }) => [
      "Use " + kind + " as " + name,
      ...clauses(rest),
    ]),
  ].join("\n");
}
export function isDefinition(text: string) {
  return /^(?:Study NBA data|Search NBA games)(?:\r?\n|$)/.test(text.trim());
}
function fail(field: string): never {
  throw Error(
    "Check the Guided clause “" +
      field.slice(0, 65) +
      "”. Keep each field on its own line and close every list or group.",
  );
}
// Delimiters inside a quoted value or a nested clause are never separators.
function split(text: string, delimiter: string) {
  const parts: string[] = [];
  const stack: string[] = [];
  let start = 0,
    quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted && c === "\\") {
      i++;
      continue;
    }
    if (c === '"') quoted = !quoted;
    if (quoted) continue;
    if (c === "(" || c === "[") stack.push(c === "(" ? ")" : "]");
    else if (c === ")" || c === "]") {
      if (stack.pop() !== c) fail(text);
    } else if (!stack.length && c === delimiter) {
      parts.push(text.slice(start, i).trim());
      start = i + 1;
    }
    if (stack.length > 12) fail(text);
  }
  if (stack.length || quoted) fail(text);
  parts.push(text.slice(start).trim());
  return parts;
}
function decode(s: string, bindings = false): unknown {
  if (!s) fail(s);
  if (s[0] === "(" || s[0] === "[") {
    const list = s[0] === "(";
    if (!s.endsWith(list ? ")" : "]")) fail(s);
    const inner = s.slice(1, -1).trim();
    if (list) return inner ? split(inner, ",").map((v) => decode(v)) : [];
    return parseClauses(inner ? split(inner, "|") : [], bindings);
  }
  if (s[0] === '"') {
    try {
      const v: unknown = JSON.parse(s);
      if (typeof v === "string") return v;
    } catch {
      fail(s);
    }
  }
  if (/[\n\r,|=()[\]"\\]/.test(s)) fail(s);
  return reserved(s) ? JSON.parse(s) : s;
}
function parseClauses(lines: string[], bindings = false) {
  const entries = new Map<string, unknown>();
  for (const line of lines) {
    const parts = split(line, "=");
    if (parts.length !== 2) fail(line);
    const [field, value] = parts;
    const lower = field.toLowerCase();
    const key = bindings
      ? field
      : (labels.get(lower) ?? lower.replaceAll(" ", "_"));
    if (
      !/^[A-Za-z][.a-zA-Z0-9_]*$/.test(key) ||
      ["constructor", "prototype"].includes(key) ||
      entries.has(key)
    )
      fail(line);
    entries.set(key, decode(value, key === "on"));
  }
  return Object.fromEntries(entries);
}
export function readDefinition(text: string): ResolvedRequest {
  if (text.length > 32000)
    throw Error("This definition is too long. Choose fewer steps.");
  const [heading, ...lines] = text
    .trim()
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);
  let request: unknown;
  if (heading === openGame) {
    const game = parseClauses(lines);
    const plan = game.analysis;
    if (
      !("metric" in game || "calculation" in game) &&
      plan &&
      typeof plan === "object" &&
      "measures" in plan &&
      Array.isArray(plan.measures) &&
      typeof plan.measures[0] === "string" &&
      Object.hasOwn(catalog, plan.measures[0])
    ) {
      Object.assign(game, primary(plan.measures[0] as ColumnId));
    }
    request = game;
  } else if (heading === openStudy) {
    const stages: { kind: string; name: string; fields: string[] }[] = [];
    for (const line of lines) {
      const m = line.match(
        /^Use (games|ratings|derive|match|summary) as ([A-Za-z]\w*)$/,
      );
      if (m) stages.push({ kind: m[1], name: m[2], fields: [] });
      else {
        const stage = stages.at(-1);
        if (!stage) fail(line);
        stage.fields.push(line);
      }
    }
    request = {
      version: "2",
      stages: stages.map(({ kind, name, fields }) => {
        const values = parseClauses(fields);
        if ("name" in values || "kind" in values) fail(name);
        return { name, kind, ...values };
      }),
    };
  } else fail(heading || "heading");
  if (!validRequest(request))
    throw Error(
      "Check the edited fields, step names, measures and conditions. Nothing was dropped.",
    );
  const error = budgetError({ request });
  if (error) throw Error(error);
  return request;
}
