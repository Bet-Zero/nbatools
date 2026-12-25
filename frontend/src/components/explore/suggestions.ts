import { directoryRevision, onDirectoryReset } from "../../api/dataRevision";
import { useEffect, useState, useSyncExternalStore } from "react";
import { seasonIdentities } from "../../api/client";
import type { GameRequest, Identities, Identity } from "../../api/search";
import { currentSeasonYear, seasonName } from "../../lib/search";
import { normalize } from "../builder/inputs";
import { continuations } from "./continuations";
import { EXAMPLES } from "./examples";

export type Choice = {
  label: string;
  text: string;
  caret?: number;
  kind: "Player" | "Team" | "Question" | "Recent";
  detail?: string;
  name?: string;
  replaced?: string;
  art?: import("../../lib/artwork").Subject;
};
export type Ambiguity = { mention?: string; useId?: boolean };
const clean = (s: string) => normalize(s).replace(/[.\u2019'‐‑-]/g, "");
const words = /[\p{L}\p{M}0-9’'.‐‑-]+/gu;

// Match the question calendar. These labels help someone complete a name.
// The interpreter still resolves the submitted wording on its own request day.
export function suggestionScope(text: string, now = new Date()) {
  const competition: GameRequest["season_type"] =
    /\b(playoffs?|postseason)\b/i.test(text) ? "Playoffs" : "Regular Season";
  const current = currentSeasonYear(now);
  const month = Number(
    new Intl.DateTimeFormat("en-US", {
      timeZone: "America/Detroit",
      month: "numeric",
    }).format(now),
  );
  const date = text.match(/\b((?:19|20)\d\d)-(\d\d)-\d\d\b/);
  const season = text.match(
    /\b(since )?((?:19|20)\d\d)(?:[-–—/](\d{2,4}))?\b/i,
  );
  let start = current;
  if (date) {
    start =
      Number(date[1]) - Number(Number(date[2]) < (date[1] === "2020" ? 11 : 8));
  } else if (season) {
    start = Number(season[2]) - Number(!season[3] && !season[1]);
  } else if (/\b(?:last|previous) (?:season|year)\b/i.test(text)) {
    start--;
  } else if (
    competition === "Playoffs" &&
    (month < 4 || month >= 8) &&
    !/\b(?:this|current) season\b/i.test(text)
  )
    start--;
  return { season: seasonName(start), competition };
}

function replace(
  text: string,
  start: number,
  stop: number,
  item: Identity,
  season: string,
  useId: boolean,
): Choice {
  const insert = useId ? "player #" + item.id : item.name;
  const context = item.abbr || item.clubs?.join("/") || "";
  const detail = [context, (useId || !context) && "#" + item.id, season]
    .filter(Boolean)
    .join(" · ");
  return {
    name: item.name,
    replaced: text.slice(start, stop),
    art: item.abbr
      ? { teamId: item.id, team: item.abbr, season }
      : {
          person: item.id,
          team: item.clubs?.length === 1 ? item.clubs[0] : undefined,
          season,
        },
    detail,
    label: item.name + " · " + detail,
    text: text.slice(0, start) + insert + text.slice(stop),
    caret: start + insert.length,
    kind: item.abbr ? "Team" : "Player",
  };
}

function mentionSpan(text: string, mention: string) {
  const parts = clean(mention).split(" ");
  const tokens = [...text.matchAll(words)];
  const found = tokens.filter((_, i) =>
    parts.every((p, j) => clean(tokens[i + j]?.[0] ?? "") === p),
  );
  if (found.length !== 1) return;
  const first = found[0],
    last = tokens[tokens.indexOf(first) + parts.length - 1];
  return { start: first.index, stop: last.index + last[0].length };
}

export function entityChoices(
  text: string,
  end: number,
  data: Identities,
  season: string,
  ambiguity?: Ambiguity,
) {
  // A parser hint can refer to a different word than the one under the caret.
  // Never use a guessed span if a name occurs twice in the question.
  const span = ambiguity?.mention
    ? mentionSpan(text, ambiguity.mention)
    : undefined;
  if (ambiguity?.mention && !span) return [];
  const word = text.slice(0, end).match(/[\p{L}\p{M}0-9’'.‐‑-]+$/u)?.[0] ?? "";
  const fragment = clean(ambiguity?.mention || word);
  if (!ambiguity && fragment.length < 2) return [];
  const tokens = [...text.matchAll(words)];
  // A team in a "vs" clause can be the opponent, so only restrict explicit
  // subject context. An identity directory does not prove a particular stint.
  const team =
    ambiguity &&
    data.teams.find(
      (t) =>
        t.abbr &&
        tokens.some(
          (w) =>
            clean(w[0]) === clean(t.abbr!) &&
            !/\b(?:vs\.?|versus|against|facing) (?:the )?$/i.test(
              text.slice(0, w.index),
            ),
        ),
    );
  const options: { choice: Choice; score: number }[] = [];
  const counts = new Map<string, number>();
  for (const p of data.players)
    counts.set(clean(p.name), (counts.get(clean(p.name)) || 0) + 1);
  for (const item of ambiguity
    ? data.players
    : [...data.players, ...data.teams]) {
    const name = clean(item.name),
      parts = name.split(/\s+/);
    let start = span?.start ?? end - word.length;
    let stop =
      span?.stop ??
      end +
        (text.slice(end).match(/^[\p{L}\p{M}0-9’'.‐‑-]*/u)?.[0].length ?? 0);
    let score = 0;
    if (ambiguity) {
      if (team?.abbr && item.clubs?.length && !item.clubs.includes(team.abbr))
        continue;
      if (!span) {
        const token = tokens.find((t) => parts.slice(1).includes(clean(t[0])));
        if (!token) continue;
        start = token.index;
        stop = start + token[0].length;
      } else if (
        name !== fragment &&
        !parts.slice(1).includes(fragment) &&
        !name.startsWith(fragment + " ")
      )
        continue;
    } else {
      const abbr = clean(item.abbr || "");
      const initials = normalize(item.name)
        .split(/[\s-]+/)
        .map((p) => p[0])
        .join("");
      if (
        abbr === fragment ||
        parts.includes(fragment) ||
        (fragment.length >= 3 && initials === fragment)
      )
        score = abbr === fragment || parts.at(-1) === fragment ? 4 : 3;
      else if (
        abbr.startsWith(fragment) ||
        parts.some((p) => p.startsWith(fragment))
      )
        score = parts.at(-1)?.startsWith(fragment) ? 3.5 : 1;
      else continue;
    }
    const prior = text
      .slice(0, start)
      .trimEnd()
      .match(/(?:^|\s)([\p{L}\p{M}’'.‐‑-]+)$/u)?.[1];
    if (
      prior &&
      !item.abbr &&
      (parts
        .slice(1)
        .some((p) => p.startsWith(clean(text.slice(start, stop)))) ||
        (span && !fragment.includes(" ")))
    ) {
      const first = clean(prior),
        initial =
          (first.length === 1 && first !== "a") || /^[A-Z]\.?$/.test(prior);
      if (initial && !name.startsWith(first)) continue;
      if (initial || parts[0] === first) {
        start = text.slice(0, start).trimEnd().length - prior.length;
        score += 5;
      }
    }
    const useId =
      !item.abbr && (ambiguity?.useId || (counts.get(name) ?? 0) > 1);
    options.push({
      choice: replace(text, start, stop, item, season, !!useId),
      score,
    });
  }
  return options
    .sort((a, b) => b.score - a.score)
    .slice(0, ambiguity ? 10 : 5)
    .map((o) => o.choice);
}

// A directory costs the same request as an answer. Don't load one while
// typing a season range or for a completed matchup ending in a date. No
// name at that caret can be inserted, and continuations only extend simple
// subjects. Moving back into either name must still allow editing.
// A ranking or statistical phrase with no name to complete should not
// spend a roster lookup. An unknown token may still be a real name.
const vocabulary = new Set(
  (
    "who which what how many did does had has have was were are is the most fewest highest lowest " +
    "top bottom all show me list rank ranked by leaders leader players player teams team league nba " +
    "with without in at on for per of and or over under more than least minimum min " +
    "points assists rebounds blocks steals turnovers field goal goals percentage shooting total totals " +
    "average averaged averages ppg apg rpg bpg spg pts ast reb ts fg fg3 ft efg record " +
    "win wins losses home away road against vs games game last this previous current regular season playoffs"
  ).split(" "),
);
function needsDirectory(prefix: string, atEnd: boolean) {
  if (!/[\p{L}\p{M}’'.‐‑-]{2,}(?:%|\s+|$)/u.test(prefix)) return false;
  if (
    atEnd &&
    (prefix.toLowerCase().match(/[\p{L}\p{M}]+/gu) ?? []).every((word) =>
      vocabulary.has(word),
    )
  )
    return false;
  if (!atEnd) return /[\p{L}\p{M}0-9’'.‐‑-]{2,}$/u.test(prefix);
  if (/\b(?:19|20)(?:\d?|\d\d[-–—/]\d?)$/.test(prefix)) return false;
  const multiple =
    /\b(?:with|without|w\/o|against|vs|versus|compare|comparison)\b/i.test(
      prefix,
    );
  const sentence = /^(?:who|which|what|how|when|top|bottom|rank|show)\b/i.test(
    prefix.trimStart(),
  );
  if (!sentence && /\b(?:with|without|w\/o)\s*$/i.test(prefix)) return true;
  if (multiple || sentence) {
    // A complete comparison at the end of a pasted question cannot be
    // continued as a single subject. A name at the caret is still useful.
    const last = prefix.trimEnd().match(/[\p{L}\p{M}]+[?%.!]*$/u)?.[0];
    if (!last || vocabulary.has(last.toLowerCase().replace(/[?%.!]/g, "")))
      return false;
  }
  return true;
}

export function useSuggestions(
  text: string,
  end: number,
  show: boolean,
  ambiguity?: Ambiguity,
) {
  const { season, competition } = suggestionScope(text);
  const revision = useSyncExternalStore(onDirectoryReset, directoryRevision);
  const key = season + competition + revision;
  const [loaded, set] = useState<{ key: string; data: Identities }>();
  const data = key === loaded?.key ? loaded.data : undefined;
  const prefix = text.slice(0, end);
  const need =
    show && (!!ambiguity || needsDirectory(prefix, end === text.length));
  const delay = ambiguity ? 0 : 380;
  useEffect(() => {
    if (!need || data) return;
    let active = true;
    const timer = setTimeout(
      () =>
        seasonIdentities(season, competition).then(
          (data) => {
            if (active) set({ key, data });
          },
          () => {},
        ),
      delay,
    );
    return () => {
      active = false;
      clearTimeout(timer);
    };
    // Debounce the actual fragment, including continuous typing in a long name.
  }, [key, season, competition, need, prefix, delay, data]);
  if (!show) return [];
  const choices: Choice[] =
    data && need ? entityChoices(text, end, data, season, ambiguity) : [];
  if (ambiguity) return choices;
  const more = data && end === text.length ? continuations(text, data) : [];
  const examples = more.length
    ? more
    : EXAMPLES.filter((q) => clean(q).includes(clean(text))).slice(0, 3);
  if (more.length && /\s(?:in|at|on|with|without)\s*$/i.test(text))
    choices.length = 0;
  for (const question of examples)
    choices.push({ label: question, text: question, kind: "Question" });
  return choices;
}
