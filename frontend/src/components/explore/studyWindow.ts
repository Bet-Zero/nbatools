import type { GameStage, StudyResult } from "../../api/study";
import { plural } from "../../lib/resultDisplay";
import { outcomeLabels } from "../../lib/studyDisplay";
import { dateSpan, sampleParts } from "./gameScope";
import { labels, sampleCount } from "./split";
import type { StudyStory } from "./studyStory";

type Sample = NonNullable<StudyStory["gameSample"]>;
export function windowScope({ stage: s, games, pool, slots }: Sample) {
  const team = s.subject === "team",
    w = s.window;
  const before = sampleParts(s.steps ?? [], {});
  const after = sampleParts(w?.after ?? [], {});
  if (
    !before ||
    !after ||
    w?.reset === "career" ||
    w?.clock === "calendar" ||
    w?.clock === "team"
  )
    return;
  const common = [before.suffix, pool && "against the " + pool]
    .filter(Boolean)
    .join(" ");
  if (!w)
    return [sampleCount(games, before.noun), common].filter(Boolean).join(" ");
  if (!w.size) return;
  const full = slots === w.size || games === w.size;
  if (!full) return;
  const window = [
    team ? "their" : "his",
    w.mode,
    sampleCount(w.size, before.noun),
    common,
  ]
    .filter(Boolean)
    .join(" ");
  if (!w.after?.length) return games === w.size ? window : undefined;
  return [sampleCount(games, after.noun), after.suffix, "among " + window]
    .filter(Boolean)
    .join(" ");
}

// A full clock can still contain different games. Only the evidence table
// can show one possible history. It is never the confirmed inline log.
export function uncertainWindow(
  r: StudyResult,
  s: GameStage,
): StudyStory | undefined {
  const [row] = r.rows,
    [trace] = r.stages,
    w = s.window;
  const n = trace?.excluded?.unresolved;
  if (
    (r.drill != null || r.support) &&
    (r.drill !== 0 ||
      !r.support?.scope ||
      r.support.count !== w?.size ||
      r.support.records.some(
        (record) =>
          record.stage !== s.name ||
          !record.game ||
          record.game.player_id !== row?.keys.player,
      ))
  )
    return;
  if (
    r.complete ||
    !r.membership_complete ||
    r.rank_complete === false ||
    r.offset ||
    r.has_more ||
    r.additional_possible_groups ||
    r.group_count !== 1 ||
    r.rows.length !== 1 ||
    r.request.stages.length !== 1 ||
    trace?.name !== s.name ||
    !Number.isSafeInteger(n) ||
    n < 1 ||
    s.by?.join() !== "player" ||
    s.subject === "team" ||
    s.player_ids?.length !== 1 ||
    s.team_ids?.length ||
    s.player_ids[0] !== row.keys.player ||
    !row.labels.player ||
    s.member ||
    s.compute?.length ||
    s.minimums?.length ||
    !w ||
    w.mode !== "first" ||
    !w.size ||
    w.after?.length ||
    w.max_gap != null ||
    w.min_age != null ||
    w.max_age != null ||
    w.size !== row.values.slots ||
    w.size !== row.values.games ||
    !s.steps?.length ||
    s.steps.some((t) => !("stat" in t || "venue" in t || "wl" in t)) ||
    row.missing.length ||
    !row.evidence.eligibility_complete ||
    !row.evidence.membership_complete
  )
    return;
  const [key] = s.measures;
  const unit = key?.startsWith("avg_") && labels[key.slice(4)];
  const {
    uncertain_measures: unknown,
    value_ranges: ranges,
    outcomes,
  } = row.evidence;
  const endpoints = ranges.last_date,
    bounds = ranges[key];
  const scope = windowScope({ stage: s, games: w.size });
  if (
    !unit ||
    !r.columns[key] ||
    !scope ||
    !unknown.includes(key) ||
    !unknown.includes("last_date") ||
    unknown.some((k) => k !== "last_date" && !s.measures.includes(k)) ||
    !endpoints ||
    endpoints.some(
      (t) => typeof t !== "string" || !Number.isFinite(Date.parse(t)),
    ) ||
    typeof endpoints[0] !== "string" ||
    typeof endpoints[1] !== "string" ||
    endpoints[0] >= endpoints[1] ||
    !bounds ||
    typeof bounds[0] !== "number" ||
    typeof bounds[1] !== "number" ||
    !bounds.every(Number.isFinite) ||
    bounds[0] >= bounds[1]
  )
    return;
  const values = outcomeLabels([bounds[0], bounds[1]], key, false);
  // Only pair a date with a number if those two actually occur together.
  let options: StudyStory["alternatives"];
  if (outcomes?.length && s.measures.length === 1) {
    const choices = outcomes.flatMap((o) => {
      const value = o[key],
        end = o.last_date;
      return typeof value === "number" &&
        Number.isFinite(value) &&
        typeof end === "string" &&
        Number.isFinite(Date.parse(end)) &&
        Object.keys(o).every((k) => k === key || k === "last_date")
        ? [{ value, end }]
        : [];
    });
    const raw = choices.map((c) => c.value),
      dates = choices.map((c) => c.end).sort();
    if (
      raw.length !== outcomes.length ||
      Math.min(...raw) !== bounds[0] ||
      Math.max(...raw) !== bounds[1] ||
      dates[0] !== endpoints[0] ||
      dates.at(-1) !== endpoints[1]
    )
      return;
    const readings = outcomeLabels(raw, key, false);
    options = choices.map(({ end }, i) => ({ end, value: readings[i] }));
  }
  const alternatives = options?.length === 2 ? options : undefined;
  const name = String(row.labels.player);
  const sample = scope.replace(/^his /, "");
  const scopeNote = r.support?.scope;
  const explanation = !scopeNote
    ? "The log shows one possible set."
    : scopeNote ===
        "Records show one possible history with disputed appearances left out. Dates, selected games and eligibility can differ in another history."
      ? "This log leaves disputed games out. Different games and dates could qualify."
      : scopeNote;
  return {
    identity: row,
    heading: alternatives ? "Possible averages" : "Possible range",
    unit,
    ...(alternatives
      ? { alternatives }
      : {
          value: values.join("–"),
          sample:
            "Possible end dates · " + dateSpan(endpoints[0], endpoints[1]),
        }),
    sentence:
      name +
      "’s " +
      (s.measures.length > 1 ? "stat line" : "average") +
      " for his " +
      sample +
      " can still change.",
    possibleGames: { key, options },
    coverage: plural(n, "game") + " unresolved this season. " + explanation,
    tableTitle: "Possible results",
  };
}
