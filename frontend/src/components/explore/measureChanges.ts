import words from "../../api/measureWords.json";
import catalog from "../../api/statLines.json";
import type { ColumnId, GameRequest, Metric } from "../../api/search";
import { groups, playerOnly, rates, ratings } from "../../lib/search";
import { attemptField, keyFor, withMeasures } from "../../lib/statLines";
import { calculationAllowed, measureAllowed } from "../builder/sources";
import type { Change } from "./refine";

type Unit = "average" | "total" | "rate";
type Intent = { metric?: Metric; unit?: Unit };

// A bare field can inherit a unit. A label like APG carries its own, even
// when both total assists and assists per game are already in the answer.
const aliases = new Map<string, Metric>();
for (const [key, names] of Object.entries(words.terms)) {
  for (const name of [key, ...names.split("|")])
    aliases.set(name, key as Metric);
}
const perGame = new Map(Object.entries(words.perGame));
const total = "(?:totals?|sum)(?: of)?";
const average = "(?:averages?|avg|per game|per appearance)";
const leading = new RegExp("^(" + total + "|" + average + ")(?: |$)");
const trailing =
  /(?:\s+(?:in |as )?(totals?|per game|per appearance|average|avg)|\/(g|game))$/;
function parse(raw: string): Intent | undefined {
  const text = raw
    .replace(/\bthree\b/g, "3")
    .replace(/(\w)[‑–-](?=[a-z])/g, "$1 ")
    .replace(/\s*\/\s*/g, "/")
    .replace(/\s+%$/, "%");
  const prefix = text.match(leading);
  const rest = text.slice(prefix?.[0].length ?? 0);
  const suffix = rest.match(trailing);
  const field = suffix ? rest.slice(0, suffix.index) : rest;
  const short = perGame.get(field);
  const metric = (short as Metric | undefined) ?? aliases.get(field);
  if (field && !metric) return;
  const units = new Set<Unit>();
  if (prefix) units.add(/^(?:total|sum)/.test(prefix[1]) ? "total" : "average");
  if (suffix) units.add(suffix[1]?.startsWith("total") ? "total" : "average");
  if (short) units.add("average");
  if (metric && (rates.has(metric) || ratings.has(metric))) units.add("rate");
  if (units.size > 1 || (!metric && !units.size)) return;
  return { metric, unit: [...units][0] };
}

export function supported(
  q: GameRequest,
  metric: Metric,
  unit: GameRequest["calculation"],
) {
  const team = q.subject === "team";
  const basis = q.basis ?? "game";
  return (
    !(team && playerOnly.has(metric)) &&
    (!q.court_minutes || metric === "minutes") &&
    (!!keyFor(metric, unit) ||
      rates.has(metric) ||
      ratings.has(metric) ||
      metric === q.metric) &&
    measureAllowed(basis, metric) &&
    calculationAllowed(unit, metric, team, basis)
  );
}

export function canUseLine(q: GameRequest) {
  return (
    !q.period &&
    !q.sequence &&
    !q.matchup &&
    (q.basis ?? "game") === "game" &&
    groups(q).some((k) => k === (q.subject ?? "player"))
  );
}

function resolve(q: GameRequest, intent: Intent, prior?: ColumnId) {
  const inherited = prior ? catalog[prior] : q;
  const metric = intent.metric ?? (inherited.metric as Metric);
  const calculation =
    intent.unit ?? (inherited.calculation === "total" ? "total" : "average");
  if (
    !supported(q, metric, calculation) ||
    (calculation !== "rate" && (rates.has(metric) || ratings.has(metric)))
  )
    return;
  return { metric, calculation };
}

function matches(keys: ColumnId[], target: Intent) {
  return keys.filter(
    (k) =>
      (!target.metric || catalog[k].metric === target.metric) &&
      (!target.unit || catalog[k].calculation === target.unit),
  );
}

function columns(q: GameRequest, intents: Intent[], from?: ColumnId) {
  const keys: ColumnId[] = [];
  let previous = from;
  for (const intent of intents) {
    const value = resolve(q, intent, previous);
    const key = value && keyFor(value.metric, value.calculation);
    if (!key) return;
    keys.push(key);
    if (value.calculation !== "rate") previous = key;
  }
  return keys;
}

/** Undefined means this may instead be a schedule, sample or filter edit. */
export function measureChanges(
  q: GameRequest,
  raw: string,
): Change<GameRequest>[] | undefined {
  const text = raw
    .toLowerCase()
    .trim()
    .replace(/[?.!]$/, "")
    .replace(/\s+/g, " ")
    .replace(
      /^(?:please )?(?:what about |how about |switch to |change to |make (?:that|it) |show (?:me )?|only )?/,
      "",
    )
    .replace(/ (?:instead|only)$/, "");
  const add = text.match(/^(?:also(?: show)?|add|include) (.+)$/);
  const swap = text.match(
    /^(?:replace|change|switch) (.+) (?:with|to|for) (.+)$/,
  );
  const rank = text.match(/^(?:rank|sort) by (.+)$/);
  const target = swap && parse(swap[1]);
  if (swap && !target) return [];
  const value = add?.[1] ?? swap?.[2] ?? rank?.[1] ?? text;
  const parts = value.split(/\s*,\s*(?:and )?|\s+(?:and|&)\s+/);
  const intents = parts.map(parse).filter((v): v is Intent => !!v);
  if (intents.length !== parts.length) return;
  const [intent] = intents;
  if (
    q.matchup ||
    (!q.analysis && !["average", "total", "rate"].includes(q.calculation))
  )
    return [];
  if ((add || rank || intents.length > 1) && intents.some((i) => !i.metric))
    return [];
  if (rank && (intents.length > 1 || (!q.rank && !q.analysis))) return [];

  if (!q.analysis && !add && !swap && intents.length === 1) {
    const next = resolve(q, intent);
    if (
      !next ||
      (q.min_attempts && attemptField(next.metric) !== attemptField(q.metric))
    )
      return [];
    return [{ title: text, request: { ...q, ...next } }];
  }
  if (!canUseLine(q)) return [];
  const primary = keyFor(q.metric, q.calculation);
  const keys = q.analysis?.measures ?? (primary ? [primary] : []);
  if (!keys.length) return [];
  function line(next: ColumnId[], title = text): Change<GameRequest>[] {
    if (
      next.length > 20 ||
      new Set(next).size !== next.length ||
      q.analysis?.having.some((h) => !next.includes(h.column))
    )
      return [];
    return [{ title, request: withMeasures(q, next) }];
  }
  if (
    rank ||
    (!swap && !add && q.rank && intents.length === 1 && intent.metric)
  ) {
    const existing = matches(keys, intent);
    const candidates = existing.length ? existing : columns(q, intents);
    return (candidates ?? []).flatMap((key) =>
      line(keys.includes(key) ? keys : [...keys, key], catalog[key].label).map(
        ({ title, request }) => ({
          title,
          request: {
            ...request,
            rank: q.rank ?? "desc",
            analysis: { ...request.analysis!, rank_by: key },
          },
        }),
      ),
    );
  }
  if (add || (!swap && intents.length > 1)) {
    const next = columns(q, intents);
    if (!next || (!add && keys.length > 1)) return [];
    return line(add ? [...keys, ...next] : next);
  }
  const sameField = intent.metric
    ? matches(keys, { metric: intent.metric })
    : [];
  const choices = target
    ? matches(keys, target)
    : sameField.length
      ? sameField
      : keys;
  return choices.flatMap((key) => {
    const next = columns(q, intents, key);
    if (!next || (next.length === 1 && next[0] === key)) return [];
    return line(
      keys.flatMap((k) => (k === key ? next : [k])),
      catalog[key].label,
    );
  });
}
