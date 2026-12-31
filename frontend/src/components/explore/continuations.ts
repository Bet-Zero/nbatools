import type { Identities, Identity } from "../../api/search";
import { normalize } from "../builder/inputs";
import { parseMeasure, supported } from "./measureChanges";

// Complete a simple, known subject and measure. Keep the actual wording
// editable and leave all identity resolution and calculation to Search.
const key = (s: string) => normalize(s).replace(/[.’'‐‑-]/g, "");
const seasonWords =
  /\b(?:(?:in|during|for) (?:the )?)?(?:(?:19|20)\d\d(?:[-–—/]\d{2,4})?|(?:this|last|current|previous) (?:season|year)|(?:regular season|playoffs|postseason))\b/gi;
const results = /\b(?:in )?(?:wins|losses)\b/i;
const location =
  /\b(?:at home|on the road|(?:in )?(?:home|road|away) games)\b/i;
const windowWords = /\b(?:in )?(?:(?:the|his|their) )?last \d+ games\b/i;
const endings = [
  "in wins",
  "in losses",
  "in the last 10 games",
  "with",
  "without",
  "w/o",
  "at home",
  "on the road",
];

function withoutPartial(text: string) {
  // "in w" should narrow the suggestions without changing the draft.
  const parts = text.toLowerCase().split(" ");
  for (let i = Math.max(1, parts.length - 4); i < parts.length; i++) {
    const ending = parts.slice(i).join(" ");
    if (
      ending &&
      endings.some(
        (full) =>
          full.startsWith(ending) &&
          (full !== ending || /^(with|without|w\/o)$/.test(ending)),
      )
    ) {
      return text.slice(0, -ending.length).trimEnd();
    }
  }
  return text;
}
function subjectOf(text: string, data: Identities) {
  const input = key(text);
  if (!input) return;
  const matches: { identity: Identity; length: number }[] = [];
  for (const identity of [...data.players, ...data.teams]) {
    const full = key(identity.name);
    const parts = full.replace(/ (?:jr|sr|ii|iii|iv)$/, "").split(" ");
    const names = identity.abbr
      ? [full, key(identity.abbr), parts.at(-1)!]
      : [full, parts.slice(1).join(" "), parts[0]];
    const match = names.find(
      (name) => name && (input === name || input.startsWith(name + " ")),
    );
    if (match) matches.push({ identity, length: match.split(" ").length });
  }
  const best = matches.sort((a, b) => b.length - a.length)[0];
  if (!best || best.length === matches[1]?.length) return;
  return best;
}

export function teammates(data: Identities, who: Identity) {
  const club = who.abbr ?? (who.clubs?.length === 1 ? who.clubs[0] : undefined);
  if (!club) return [];
  const options = data.split_options?.[club];
  const candidates = data.players.filter(
    (p) =>
      p.id !== who.id &&
      p.clubs?.includes(club) &&
      (!Array.isArray(options) || options.includes(p.id)),
  );
  return candidates
    .slice(0, 3)
    .filter(
      (p) =>
        data.players.filter((item) => key(item.name) === key(p.name)).length ===
        1,
    )
    .sort((a, b) =>
      Array.isArray(options)
        ? options.indexOf(a.id) - options.indexOf(b.id)
        : 0,
    )
    .slice(0, 2);
}

export function continuations(
  text: string,
  data: Identities,
) {
  const typed = text.trim();
  if (!typed || typed.length > 160) return [];
  const statement = withoutPartial(typed);
  const clause = statement
    .replace(seasonWords, " ")
    .trim()
    .replace(/\s+/g, " ");
  const found = subjectOf(clause, data);
  if (!found) return [];
  const who = found.identity;
  const field = clause.split(" ").slice(found.length).join(" ");
  const team = !!who.abbr;

  const record = team && /^record\b/i.test(field);
  const hasResult = results.test(field),
    hasPlace = location.test(field),
    recent = windowWords.test(field);
  const base = field
    .replace(results, "")
    .replace(location, "")
    .replace(windowWords, "")
    .trim()
    .toLowerCase();
  const measure = parseMeasure(base);
  if (
    field &&
    !(record && base === "record") &&
    (!measure?.metric ||
      !supported(
        { subject: team ? "team" : "player" },
        measure.metric,
        measure.unit ?? "average",
      ))
  )
    return [];
  const names = teammates(data, who);
  const without = names[0] && "without " + names[0].name;
  const withPlayer = names[0] && "with " + names[0].name;
  const parts: (string | false | undefined)[] = field
    ? [
        !hasResult && !record && "in wins",
        !hasResult && !record && "in losses",
        !recent && "in the last 10 games",
        without,
        !hasPlace && "at home",
        !hasPlace && "on the road",
        withPlayer,
        names[1] && "without " + names[1].name,
        names[1] && "with " + names[1].name,
      ]
    : [
        team && "record",
        "PPG",
        "APG",
        "RPG",
        "FG%",
        "PPG in wins",
        "PPG in the last 10 games",
      ];
  return parts
    .filter((x): x is string => !!x)
    .map((x) => statement + " " + x)
    .filter((candidate) =>
      candidate
        .toLowerCase()
        .startsWith(typed.toLowerCase().replace(/ w\/o$/, " without")),
    )
    .slice(0, 8);
}
