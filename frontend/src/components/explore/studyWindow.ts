import { annotation, tagged, type NoteSource } from "../../api/notes";
import { windowExtent } from "../../lib/datedCredits";
import { shortDate } from "../../lib/displayDates";
import { studyTeam } from "../../lib/studyTeams";
import type { GameStage, StudyResult, StudyRow } from "../../api/study";
import { plural } from "../../lib/resultDisplay";
import { outcomeLabels } from "../../lib/studyDisplay";
import { dateSpan, sampleParts } from "./gameScope";
import { labels, sampleCount } from "./split";
import type { StudyStory } from "./studyStory";

// A position can represent one appearance, a scheduled team game or
// one calendar day. Only appearances without a later filter require
// the same number of positions as games in the answer.
export function selectedWindow(
  rule: ReturnType<typeof windowRule>,
  row: StudyRow,
) {
  if (!rule) return;
  const { size, unit, after } = rule;
  const { games, first_date, last_date } = row.values;
  if (
    row.evidence.uncertain_measures.includes("slots") ||
    row.missing.includes("slots") ||
    row.evidence.value_ranges?.slots
  )
    return;
  const slots =
    !rule.age &&
    !rule.debut &&
    unit === "appearance" &&
    !after.length &&
    games === size &&
    !Object.hasOwn(row.values, "slots")
      ? games
      : row.values.slots;
  if (
    typeof slots !== "number" ||
    !Number.isSafeInteger(slots) ||
    slots > size ||
    typeof games !== "number" ||
    !Number.isSafeInteger(games) ||
    games < 1 ||
    games > slots
  )
    return;
  if (unit === "appearance" && !after.length && !rule.age && games !== slots)
    return;
  if (unit === "calendar") {
    if (
      typeof first_date !== "string" ||
      typeof last_date !== "string" ||
      !/^\d{4}-\d{2}-\d{2}$/.test(first_date) ||
      !/^\d{4}-\d{2}-\d{2}$/.test(last_date)
    )
      return;
    const span =
      (Date.parse(last_date) - Date.parse(first_date)) / 86400000 + 1;
    if (!(span >= 1 && span <= slots)) return;
  }
  return { ...rule, slots };
}

// Age is applied on each game date after selecting the window. It
// cannot change which appearances fill the first or last N positions.
export function agePhrase(low?: number, high?: number) {
  if (low == null && high == null) return;
  if (
    [low, high].some(
      (n) => n != null && (!Number.isSafeInteger(n) || n < 1 || n > 100),
    ) ||
    (low != null && high != null && low > high)
  )
    return;
  if (low === high) return "at age " + low;
  if (low == null) return "before age " + (high! + 1);
  if (high == null) return "at age " + low + " or older";
  return "at ages " + low + "–" + high;
}

// A request can identify the interval even when it leaves no group.
// Only a verified row supplies a slot count or an observed endpoint.
export function windowRule(s: GameStage, row?: StudyRow) {
  const w = s.window,
    fixed = windowExtent(s);
  const age = agePhrase(w?.min_age, w?.max_age);
  const debut = w?.reset === "career";
  if (
    !w ||
    !fixed ||
    s.compute?.some((c) =>
      ["games", "slots", "first_date", "last_date"].includes(c.id),
    ) ||
    (s.end_season && s.end_season !== s.season && w.reset === "season")
  )
    return;
  const { mode, size } = fixed;
  const unit = w.clock ?? "appearance",
    after = w.after ?? [];

  const first = mode === "first";
  if (!age && (w.min_age != null || w.max_age != null)) return;
  if (age || debut) {
    if (
      !row ||
      unit !== "appearance" ||
      s.subject === "team" ||
      s.period ||
      s.by?.join() !== "player" ||
      s.player_ids?.length !== 1 ||
      row.keys.player !== s.player_ids[0] ||
      s.opposed ||
      s.boundary ||
      s.member ||
      s.game_ids?.length
    )
      return;
    // The career clock is available only with a verified debut. Do not
    // turn a history filtered before numbering into a career claim.
    if (
      debut &&
      (s.start_date ||
        s.season_type !== "Regular Season" ||
        s.steps?.length ||
        s.team_ids?.length ||
        s.opponent_ids?.length)
    )
      return;
  }
  const base = { mode, size, unit, after, age, debut };
  const start = first ? "First " : "Last ";
  if (unit === "appearance") {
    return {
      ...base,
      label:
        start +
        plural(
          size,
          debut && first
            ? "career appearance"
            : s.steps?.length
              ? "qualifying game"
              : "game",
        ),
    };
  }
  if (unit === "team") {
    const id =
      row?.keys.team ?? (s.team_ids?.length === 1 ? s.team_ids[0] : undefined);
    if (
      typeof id !== "number" ||
      (s.team_ids?.length && !s.team_ids.includes(id))
    )
      return;
    const club = studyTeam(id, s);
    if (
      !club ||
      club.includes("/") ||
      (row?.labels.team != null && row.labels.team !== club)
    )
      return;
    return { ...base, label: start + plural(size, club + " game") };
  }
  if (unit !== "calendar") return;
  // A filter after the interval can remove the anchor game. In that
  // case name the rule instead of substituting the first visible date.
  const bound =
    w.reset === "season" ? undefined : first ? s.start_date : s.end_date;
  const date =
    bound ??
    (!after.length && row
      ? first
        ? row.values.first_date
        : row.values.last_date
      : undefined);
  const anchor =
    typeof date === "string"
      ? shortDate(date)
      : (s.subject === "team" ? "their " : "his ") +
        mode +
        (s.steps?.length || s.opponent_ids?.length ? " qualifying" : "") +
        " game";
  return {
    ...base,
    label: plural(size, "day") + (first ? " from " : " through ") + anchor,
  };
}
export type SelectedWindow = NonNullable<ReturnType<typeof selectedWindow>>;

export function windowNote(
  r: NoteSource,
  n: string,
  w: Pick<SelectedWindow, "size" | "unit" | "age" | "debut">,
) {
  const info = annotation(r, n);
  return (
    (info?.code === "short_window" && info.count === w.size) ||
    (w.age != null && info?.code === "age_window") ||
    (w.debut &&
      (tagged(r, n, "roster", "rookie", "prior_appearances") ||
        (info?.code === "debut" && info.count === 0))) ||
    (w.unit === "team" && info?.code === "team_clock") ||
    (w.unit === "calendar" && info?.code === "calendar")
  );
}
export function sampleTiming(w: SelectedWindow) {
  if (w.size === w.slots) return w.label;
  const noun =
    w.unit === "calendar"
      ? "days"
      : w.unit === "team"
        ? "team games"
        : w.debut && w.mode === "first"
          ? "career appearances"
          : "appearances";
  return (
    (w.mode === "first" ? "First" : "Last") +
    " · " +
    w.slots +
    " of " +
    w.size +
    " " +
    noun
  );
}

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
  const common = [before.suffix, pool && "against the " + pool.label]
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
