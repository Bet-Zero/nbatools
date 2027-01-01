import { periodDenominator } from "../api/metricTerms";
import { dimensions, periods, type Dimension } from "../api/search";
import type {
  GameStage,
  PeriodScope,
  ShotScope,
  StudyDimension,
} from "../api/study";
import extra from "../api/studyMeasures.json";
import catalog from "../api/statLines.json";
import { floorLabels, sampleKeyAllowed } from "./statLines";

export const measures: Record<string, string> = {
  ...Object.fromEntries(Object.entries(catalog).map(([k, d]) => [k, d.label])),
  ...extra,
};
export const studyDimensions = {
  ...dimensions,
  period: "Period",
  period_result: "Period result",
  passer: "Credited passer",
};
export const periodScopes = {
  ...periods,
  quarters: "All quarters separately",
  halves: "Both halves separately",
} satisfies Record<PeriodScope, string>;
export const recordTypes = {
  game: "Full games",
  ...periodScopes,
  shots: "Field goal attempts",
  clutch: "Clutch actions",
};
export const shotZones = {
  all: "All field goal attempts",
  two: "Two-point shots",
  three: "Three-point shots",
  corner: "Corner threes",
  left_corner: "Left corner threes",
  right_corner: "Right corner threes",
  above_break: "Above the break threes",
} satisfies Record<NonNullable<ShotScope["zone"]>, string>;

export function isAction(s: GameStage) {
  return s.basis === "shots" || s.basis === "clutch";
}
export function isCollection(period?: PeriodScope) {
  return period === "quarters" || period === "halves";
}
export function isLinked(s: GameStage) {
  return (
    s.basis === "shots" &&
    (!!s.shots?.assisted_by?.length || !!s.by?.includes("passer"))
  );
}
export function sourceLabel(
  s: GameStage,
  player?: (id: number) => string | undefined,
) {
  if (s.period) return periodScopes[s.period];
  if (s.basis === "clutch") return "Clutch actions";
  if (s.basis !== "shots") return "Full games";
  const shots = s.shots;
  return [
    shotZones[shots?.zone ?? "all"],
    shots?.period && periods[shots.period],
    shots?.clutch && "clutch only",
    shots?.assisted_by?.length &&
      "assisted by " +
        shots.assisted_by
          .map((id) => player?.(id) || "the selected passer")
          .join(", "),
    isLinked(s) && "credited makes only",
  ]
    .filter(Boolean)
    .join(" · ");
}
export function scopedDimensions(s: GameStage) {
  return Object.fromEntries(
    Object.entries(studyDimensions)
      .filter(([key]) => {
        if (key === "period" || key === "period_result") return !!s.period;
        if (key === "passer") return s.basis === "shots";
        if (
          isAction(s) &&
          ["position", "round", "series", "division", "conference"].includes(
            key,
          )
        )
          return false;
        return sampleKeyAllowed(
          key as Dimension,
          s.subject === "team",
          s.season_type === "Playoffs",
        );
      })
      .map(([key, label]) => [
        key,
        key === "outcome" && s.period ? "Final outcome" : label,
      ]),
  );
}

export function allowsMetric(s: GameStage, key: string) {
  if (key === "age" && s.subject === "team") return false;
  if (key === "gap" && (s.by?.includes("passer") || isCollection(s.period)))
    return false;
  if (!isAction(s)) {
    if (key === "clutch_events" || key.startsWith("assisted_")) return false;
    if (key === "game_pts" || /^(period_|final_)/.test(key)) return !!s.period;
    return true;
  }
  if (
    [
      "games",
      "wins",
      "losses",
      "win_pct",
      "gap",
      "fgm",
      "fg3m",
      "pts",
    ].includes(key)
  )
    return true;
  if (["assisted_fgm", "assisted_pts"].includes(key))
    return s.basis === "shots";
  if (isLinked(s)) return false;
  if (["fga", "fg3a", "fg_pct", "fg3_pct", "efg_pct"].includes(key))
    return true;
  return (
    s.basis === "clutch" &&
    [
      "clutch_events",
      "tov",
      "ftm",
      "fta",
      "ft_pct",
      "ts_pct",
      "fta_rate",
    ].includes(key)
  );
}
// Share the basis and period wording between the selector and the
// accessible column title. This does not classify a computed field.
export function scopedMeasure(s: GameStage, key: string) {
  if (!Object.hasOwn(measures, key)) return;
  const label = measures[key];
  const stat = key.replace(/^(avg|total|sd|median)_/, "");
  if (!allowsMetric(s, stat)) return;
  let display = label;
  if (s.period) {
    const span = periodDenominator(s.period);
    const unit = span === "Q" ? "quarter" : span;
    if (key === "games") display = "Participating games";
    else if (["wins", "losses", "win_pct"].includes(key))
      display = "Final game " + label.toLowerCase();
    else if (!/^(game_pts|final_|rest|age|gap)/.test(stat))
      display = label
        .replace("per game", "per " + unit)
        .replace("in the same games", "in the same periods");
  }
  if (isAction(s) && key === "games") display = "Games with matching actions";
  return display;
}
export function scopedMeasures(s: GameStage): Record<string, string> {
  const choices: Record<string, string> = {};
  for (const key of Object.keys(measures)) {
    const display = scopedMeasure(s, key);
    if (display) choices[key] = display;
  }
  return choices;
}
export function scopedFloors(s: GameStage) {
  return Object.fromEntries(
    Object.entries(floorLabels)
      .filter(([key]) => allowsMetric(s, key))
      .map(([key, label]) => [
        key,
        key === "games" && (s.period || isAction(s))
          ? scopedMeasures(s).games.toLowerCase()
          : label,
      ]),
  );
}

function splitKeys(
  keys: StudyDimension[],
  split: StudyDimension,
  keep: boolean,
) {
  return keep
    ? Array.from(new Set([...keys, split]))
    : keys.filter((k) => k !== split);
}
export function changeRecord(
  s: GameStage,
  type: keyof typeof recordTypes,
): Partial<GameStage> {
  const period =
    type === "game" || type === "shots" || type === "clutch" ? undefined : type;
  const basis = type === "shots" || type === "clutch" ? type : undefined;
  function adjust(keys: StudyDimension[]) {
    let next = keys;
    if (isCollection(period)) next = splitKeys(keys, "period", true);
    if (!period)
      next = next.filter((key) => key !== "period" && key !== "period_result");
    if (basis !== "shots") next = splitKeys(next, "passer", false);
    return next.length ? next : ([s.subject ?? "player"] as StudyDimension[]);
  }
  const by = adjust(s.by?.length ? s.by : [s.subject ?? "player"]);
  const removed = (s.by ?? []).filter((key) => !by.includes(key));
  const remains = (key: string) => !removed.some((k) => k === key);
  return {
    basis,
    period,
    shots: basis === "shots" ? s.shots : undefined,
    by,
    minimums: s.minimums?.map((m) => ({ ...m, by: adjust(m.by) })),
    rank: s.rank && { ...s.rank, within: s.rank.within?.filter(remains) },
    subtotals: s.subtotals?.filter(remains),
  };
}
export function changeGroups(
  s: GameStage,
  by: StudyDimension[],
): Partial<GameStage> {
  const passer = by.includes("passer");
  if (s.basis !== "shots" || !!s.by?.includes("passer") === passer)
    return { by };
  return {
    by,
    minimums: s.minimums?.map((m) => ({
      ...m,
      by: splitKeys(m.by, "passer", passer),
    })),
  };
}

export function recordProblem(s: GameStage) {
  if (isAction(s) && (!s.game_ids?.length || s.end_season))
    return "Choose one season and enter the game IDs with verified action records.";
  if (
    s.shots?.clutch &&
    ["Q1", "Q2", "Q3", "H1"].includes(s.shots.period ?? "")
  )
    return "Clutch shots are in the fourth quarter or overtime.";
  const split = isCollection(s.period)
    ? "period"
    : s.by?.includes("passer")
      ? "passer"
      : undefined;
  if (
    split &&
    (!s.by?.includes(split) ||
      s.minimums?.some((m) => !m.by.includes(split)) ||
      s.subtotals?.includes(split))
  )
    return "Keep " + split + " separate in grouping, minimums and subtotals.";
  if (split && (s.window || s.steps?.some((step) => "last" in step)))
    return "Choose a single period or remove the passer split to count through games.";
  if (s.opposed && (isAction(s) || isCollection(s.period)))
    return "Choose full games or one period for opposing appearances.";
  if (
    (isAction(s) || s.period) &&
    (s.window?.reset === "career" || s.window?.mode.endsWith("_move"))
  )
    return "Use full games to identify career starts and team changes.";
  const choices = scopedMeasures(s);
  const bad = s.measures.find((k) => !Object.hasOwn(choices, k));
  if (bad || s.minimums?.some((m) => !allowsMetric(s, m.stat)))
    return isLinked(s)
      ? "Passer credits cover makes only. Remove attempt minimums, attempts and rates."
      : "Change the record type or remove " +
          (bad ? (measures[bad] ?? bad) : "the incompatible minimum") +
          ".";
  return "";
}
