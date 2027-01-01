import type {
  GameStage,
  Identity,
  StudyResult,
  StudyRow,
} from "../../api/study";
import {
  amount,
  basketballNumber,
  distinctLabels,
  plural,
} from "../../lib/resultDisplay";
import { labels } from "./split";
import { playerScope, verifiedSubject } from "./studyPair";
import type { StudySide, StudyStory } from "./studyStory";

// A meeting is an appearance for opposing teams in the same game.
// With subject filters the two sets can differ. Don't imply shared
// games (let alone shared minutes) when the two samples can diverge.
export function meetings(
  r: StudyResult,
  s: GameStage,
  selected?: StudyRow,
  overview?: Identity[],
): StudyStory | undefined {
  const ids = s.player_ids,
    scope = playerScope(s);
  if (
    !s.opposed ||
    !ids ||
    ids.length !== 2 ||
    ids[0] === ids[1] ||
    !scope ||
    s.steps?.length ||
    s.having?.length ||
    s.compute?.length ||
    s.rank ||
    r.request.stages.length !== 1
  )
    return;
  if (!r.group_count && !r.rows.length && !r.has_more && !selected) {
    const names = ids.map(
      (id) => overview?.find((x) => x.keys.player === id)?.labels.player,
    );
    const players = names.every((x) => typeof x === "string")
      ? names.join(" and ")
      : "These players";
    return {
      heading: "Head to head",
      value: scope.minimum > 1 ? "<" + amount(scope.minimum) : "0",
      unit: "games",
      sentence:
        scope.minimum > 1
          ? players +
            " faced each other in fewer than " +
            plural(scope.minimum, "game") +
            "."
          : players + " did not play against each other.",
      tableTitle: "Head to head",
    };
  }
  if (r.group_count !== 2 || (!selected && (r.has_more || r.rows.length !== 2)))
    return;
  const keys = s.measures.filter((k) => k.startsWith("avg_"));
  if (
    !keys.length ||
    keys.some(
      (k) => !labels[k.slice(4)] || !r.columns[k]?.unit.endsWith("/G"),
    ) ||
    s.measures.some((k) => k !== "fg_pct" && !keys.includes(k))
  )
    return;
  const gp = r.rows[0].values.games;
  if (
    typeof gp !== "number" ||
    !Number.isSafeInteger(gp) ||
    gp < scope.minimum ||
    r.rows.some(
      (row) =>
        !verifiedSubject(row) ||
        row.values.games !== gp ||
        !ids.includes(Number(row.keys.player)) ||
        keys.some((k) => typeof row.values[k] !== "number"),
    )
  )
    return;
  const games = plural(gp, "game");
  const conditions =
    scope.minimum > 1
      ? "Minimum " + plural(scope.minimum, "meeting")
      : undefined;
  const tableTitle = "Head to head";
  const readings = keys.map((k) => {
    const values = r.rows.map((x) => Number(x.values[k]));
    const refined = distinctLabels(values, false);
    return (row: StudyRow) => {
      const n = Number(row.values[k]);
      return {
        value: refined.get(n) ?? basketballNumber(n),
        unit: labels[k.slice(4)],
      };
    };
  });
  const line = (row: StudyRow) => readings.map((read) => read(row));
  if (selected) {
    const opponent = ids.find((id) => id !== selected.keys.player);
    const other = overview?.find((x) => x.keys.player === opponent)?.labels
      .player;
    if (typeof other !== "string" || r.support?.count !== gp) return;
    return {
      identity: selected,
      heading: tableTitle,
      unit: "",
      line: line(selected),
      conditions,
      sentence: `${selected.labels.player} played ${games} against ${other}.`,
      tableTitle: "Meeting stats",
    };
  }
  const side = (id: number): StudySide | undefined => {
    const row = r.rows.find((x) => x.keys.player === id);
    if (!row) return;
    const [made, attempts] = row.rate_inputs.fg_pct ?? [];
    const rate = row.values.fg_pct;
    const detail =
      typeof rate === "number" &&
      made != null &&
      attempts != null &&
      attempts > 0
        ? `${basketballNumber(rate, true)} FG · ${amount(made)} of ${amount(attempts)}`
        : undefined;
    const readings = line(row);
    return {
      metric: keys[0],
      basis: "average",
      label: String(row.labels.player),
      player: id,
      count: "",
      ...readings[0],
      n: Number(row.values[keys[0]]),
      line: readings.slice(0, 3),
      detail,
    };
  };
  const [first, second] = ids.map(side);
  if (!first || !second) return;
  return {
    sides: [first, second],
    heading: "",
    unit: "",
    conditions,
    tableTitle,
    sentence: `${first.label} and ${second.label} faced each other in ${games}.`,
  };
}
