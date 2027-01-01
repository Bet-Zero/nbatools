import { selectedGames } from "./performance";
import { movingWindow, windowDescription } from "./sampleAxis";
import { ratingScope } from "./ratingTerms";
import { seasonLabel, coveredSeason } from "../../lib/displayDates";
import { fullScore } from "../../lib/scoreField";
import { isShooting } from "../../lib/shooting";
import { omittedSample, splitLabels } from "./answerSplit";
import { shapes, testLabel } from "../../lib/studies";
import { appearanceScope, rateBasis } from "./outcome";
import { studyTeam, teamSubject } from "../../lib/studyTeams";
import type { GameStage, StudyFloor, StudyDimension } from "../../api/study";
import { type ColumnId, periods, type Step } from "../../api/search";
import {
  compoundStep,
  describeStep,
  namesFor,
  opposingPair,
} from "../../lib/search";
import {
  aggregateThreshold,
  comparisons,
  floorLabels,
  attemptField,
} from "../../lib/statLines";
import { dateSpan } from "../../lib/displayDates";
import { amount, plural } from "../../lib/resultDisplay";
import {
  clubList,
  clubName,
  sampleParts,
  windowAvailability,
  dateCondition,
} from "./gameScope";
import type { Facts, Sample } from "./answer";

const initial = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);

// A group test uses the combined inputs at the requested grain.
function perSample(a: Facts) {
  const axes = a.by.filter((k) => k !== a.subject || a.ids.length !== 1);
  const group =
    a.dimension === "presence"
      ? "split"
      : axes
          .map((k) =>
            k === "outcome"
              ? "win/loss split"
              : k === "period_result"
                ? "period result"
                : k.replaceAll("_", " "),
          )
          .join(" and ");
  return group ? " per " + group : "";
}
// Overall and group minimums apply independently to the same selected
// games. Only their intersection contributes
// to the final line. The displayed GP can be below the overall minimum.
export function groupedFloors(
  subject: "player" | "team",
  by: readonly string[],
  floors: readonly StudyFloor[],
  steps?: Step[],
) {
  if (
    by.length !== 1 ||
    by[0] !== subject ||
    !floors.some((f) => f.by.length > 1)
  )
    return;
  const noun =
    (steps?.length &&
      steps.every((s) => "venue" in s || "wl" in s) &&
      sampleParts(steps, {})?.noun) ||
    "games";
  const overall: string[] = [],
    parts: string[] = [];
  for (const f of floors) {
    const keys = f.by.filter((k) => k !== subject);
    if (keys.length > 1 || keys.length + 1 !== f.by.length) return;
    const [key] = keys;
    const axis =
      key === "opponent"
        ? "against that opponent"
        : key === "team"
          ? "for that team"
          : key === "month" || key === "season"
            ? "in that " + key
            : undefined;
    if (key && !axis) return;
    const requirement =
      amount(f.minimum) +
      "+ " +
      (f.stat === "games" ? noun : "total " + floorLabels[f.stat]);
    if (axis) parts.push(requirement + " " + axis);
    else overall.push(requirement + " overall");
  }
  return [
    overall.length &&
      (subject === "player" ? "Players" : "Teams") +
        " need " +
        new Intl.ListFormat("en").format(overall),
    "A game counts only if the " +
      subject +
      " logged " +
      new Intl.ListFormat("en").format(parts),
  ]
    .filter(Boolean)
    .join(" · ");
}
export function qualifications(a: Facts, gameUnit = "games") {
  const q = a.scope;
  const player = a.subject;
  const other =
    q && "calculation" in q && (q.sequence || (q.basis && q.basis !== "game"))
      ? q
      : undefined;
  const field = other && attemptField(other.metric);
  const study = "view" in a.source && a.having.length ? a.source : undefined;
  const stage = study?.request.stages.find((s) => s.name === study.view);
  const one = a.purpose === "single" && a.ids.length === 1;
  const labels = study
    ? shapes(study.request.stages).get(study.view)?.labels
    : undefined;
  return [
    other &&
      other.minimum > 1 &&
      "Minimum " +
        amount(other.minimum) +
        " " +
        gameUnit +
        " per " +
        (other.sequence
          ? other.sequence === "rolling"
            ? "window"
            : "streak"
          : player),
    other &&
      other.min_attempts &&
      "Minimum " +
        amount(other.min_attempts) +
        " " +
        (field ? floorLabels[field] : "attempts"),
    ...(a.groupedFloors
      ? [a.groupedFloors]
      : a.floors.map((m) => {
          const by = m.by.filter((b) => b !== player);
          if (
            !by.length &&
            a.rank &&
            (a.having.length || a.floors.length > 1 || gameUnit !== "games") &&
            a.by.length === 1 &&
            m.by.length === 1 &&
            m.stat === "games"
          )
            return amount(m.minimum) + "+ " + gameUnit;
          // A floor can qualify the whole selected sample before venue,
          // opponent, outcome or other splits. The displayed line alone
          // need not clear it. Windows and drills have their own population.
          const broader =
            a.by.some((k) => k !== player && !m.by.some((v) => v === k)) ||
            (!!q && "split_by_player" in q && !!q.split_by_player);
          return (
            "Minimum " +
            amount(m.minimum) +
            " " +
            floorLabels[m.stat] +
            " per " +
            (by.length === 1 &&
            player === "player" &&
            by[0] === "team" &&
            m.by.includes("player")
              ? "player on that team"
              : by.length
                ? by
                    .map((b) =>
                      b === "outcome"
                        ? "win/loss split"
                        : b.replaceAll("_", " "),
                    )
                    .join(" and ")
                : player) +
            (broader
              ? a.by.includes("game")
                ? " across games"
                : " across all splits"
              : "")
          );
        })),
    one && a.having.length > 0 && "Across the sample",
    ...a.having.map((t) => {
      const id = t.column as ColumnId;
      // A formula can legally be named like a native measure.
      const native =
        !study || (stage?.kind === "games" && stage.measures.includes(id));
      if (id === "games" && t.op === "ge" && a.by.includes("opponent"))
        return "Minimum " + t.value + " games per opponent";
      const label =
        (native && !a.period ? aggregateThreshold(t) : undefined) ??
        testLabel(t, labels, stage);
      if (one || !native || a.by.includes("game")) return label;
      if (isShooting(id)) return "Pooled " + label + perSample(a);
      const average = a.measures.find(
        (c) => c.key === id && c.basis === "average" && !c.derived,
      );
      if (
        average &&
        typeof t.value === "number" &&
        Number.isFinite(t.value) &&
        a.steps.some(
          (s) =>
            "stat" in s &&
            s.stat === average.metric &&
            (!s.owner || s.owner === "subject"),
        )
      )
        return (
          ["Average", comparisons[t.op], t.value, average.label].join(" ") +
          perSample(a)
        );
      return label;
    }),
  ].filter((s): s is string => !!s);
}

// A reciprocal presence test proves the relationship. Equal GP does
// not prove the same meetings survived each player's other filters.
export function meetings(
  q:
    | Pick<GameStage, "subject" | "player_ids" | "steps" | "opposed">
    | undefined,
  rows: Sample[],
  comparable: boolean,
) {
  const steps = q?.steps?.filter((s) => opposingPair(q, s)) ?? [];
  const opposed =
    !!q?.opposed &&
    q.subject !== "team" &&
    q.player_ids?.length === 2 &&
    q.player_ids[0] !== q.player_ids[1];
  if (!steps.length && !opposed) return;
  const [first, second] = rows;
  const shared =
    comparable &&
    rows.length === 2 &&
    first.ids &&
    second.ids &&
    first.ids.length === first.games &&
    second.ids.length === second.games &&
    first.games === second.games &&
    [first.ids, second.ids].every((ids) => ids.length === new Set(ids).size) &&
    first.ids.every((id) => second.ids?.includes(id));
  return {
    steps,
    opposed,
    shared: shared ? first.games : undefined,
    labels:
      comparable && rows.length === 2
        ? new Map([
            [first.drill, first.name + " vs " + second.name],
            [second.drill, second.name + " vs " + first.name],
          ])
        : undefined,
  };
}

// A minimum for an entire season need not apply to a ranked interval.
export function gameMinimum(a: Facts, interval?: StudyDimension) {
  const q = a.scope;
  return (
    !!(q && "calculation" in q && q.minimum > 1) ||
    a.floors.some(
      (m) =>
        m.stat === "games" &&
        m.minimum > 1 &&
        (!interval || m.by.includes(interval)),
    ) ||
    a.having.some(
      (m) => m.column === "games" && ["ge", "gt", "eq"].includes(m.op),
    )
  );
}

// Keep operations in execution order. Never hoist a filter over a window.
// A teammate condition and an ordered lookback concern different
// people. The lookback always applies to the identified subject's own
// appearances. Never infer that identity from the player's opponent.
export function windowPlayer(a: Facts) {
  const first = a.rows[0];
  if (
    a.subject !== "player" ||
    !first?.name ||
    a.ids.length !== 1 ||
    !a.rows.every((x) => x.id === a.ids[0] && x.name === first.name) ||
    !(a.dimension === "presence" || a.steps.some((s) => "player_id" in s))
  )
    return;
  return first.name;
}
function scoringBasis(a: Facts) {
  if (a.period || a.subject !== "player") return;
  const uses = (id: string) =>
    a.measures.some((m) => m.metric === id || m.expression?.has(id));
  if (!uses("margin")) return;
  const onCourt = uses("plus_minus");
  if (!onCourt && !a.measures.some((m) => m.expression?.has("margin"))) return;
  return (
    "Margin is the team’s final score minus the opponent’s." +
    (onCourt
      ? " Plus/minus (±) compares points scored while the player is on the court."
      : "")
  );
}
// A paired verdict is easy to read as unconditional. Keep sample
// restrictions above both sides, including in a standalone card.
export function qualifyFirst(a: Facts, featured: number) {
  const q = a.scope;
  return (
    featured > 1 ||
    !!(
      (q?.end_season && q.end_season !== q.season) ||
      a.period ||
      a.steps.length ||
      a.floors.length ||
      a.having.length ||
      q?.start_date ||
      q?.end_date ||
      q?.game_ids?.length ||
      q?.opponent_ids?.length ||
      (a.subject === "player" && q?.team_ids?.length)
    )
  );
}

export function scopeParts(
  a: Facts,
  part:
    | "all"
    | "season"
    | "sample"
    | "fixture"
    | "datedGame"
    | "rosterGame"
    | "perPeriod"
    | "briefRank"
    | "shooters"
    | "shortWindow" = "all",
) {
  const q = a.scope;
  if (!q)
    return a.report && part !== "sample" ? [seasonLabel(a.report.stage)] : [];
  if (typeof q.season !== "string") return [];
  const short =
    part === "briefRank"
      ? sampleParts(a.steps, { identities: a.identities }, a.period)
      : undefined;
  const gameUnit = short?.noun;
  const { meetings, identities } = a;
  const ids = a.subject === "team" ? undefined : q.team_ids;
  const completeGame =
    a.period &&
    a.period !== "quarters" &&
    a.period !== "halves" &&
    a.measures.length &&
    fullScore(a.measures[0].metric);
  const appearances = completeGame
    ? a.subject === "player"
      ? a.period + " appearances"
      : "Games with " + a.period + " results"
    : appearanceScope(a);
  const period =
    appearances ??
    (a.period === "quarters"
      ? "By quarter"
      : a.period === "halves"
        ? "By half"
        : a.period && a.period in periods
          ? periods[a.period as keyof typeof periods]
          : a.period);
  const condition = (s: Step): string => {
    if (meetings?.steps.includes(s))
      return a.subjects && !a.comparable && !a.absence
        ? "Head-to-head filter · Shared games unverified"
        : "Both appeared on opposing teams";
    if ("op" in s) return compoundStep(s, condition);
    // A lookback acts on the previous population. Keep both the
    // appearance clock and the relevant side explicit in a chain.
    if ("last" in s)
      return (
        describeStep(
          s,
          identities,
          a.period,
          a.subject === "team",
          windowPlayer(a),
        ) + (a.subjects ? " per " + a.subject : "")
      );
    if ("player_id" in s && a.steps.some((step) => "last" in step))
      return describeStep(s, identities, a.period, a.subject === "team");
    if (a.rank && "field" in s && s.field === "role" && s.side !== "opponent")
      return s.value === "bench" ? "Bench appearances" : "Starts";
    if (
      a.rank &&
      "player_id" in s &&
      s.state === "missed" &&
      !s.reason &&
      !s.conditions?.length &&
      s.side !== "opponent"
    )
      return (
        "Team games missed by " + namesFor([s.player_id], "players", identities)
      );
    const brief = sampleParts(
      [s],
      { identities },
      a.period,
      a.subject === "team",
    );
    return brief?.tag
      ? initial(brief.tag)
      : describeStep(s, identities, a.period, a.subject === "team");
  };
  const steps = (list: Step[]) => list.map(condition);
  const window = "window" in q ? q.window : undefined;
  const series = movingWindow(window);
  const frame = series && windowDescription(series, !!a.steps.length);
  const windowRow =
    (part === "sample" || part === "all") &&
    a.purpose === "single" &&
    a.rows.length === 1
      ? a.rows[0]
      : undefined;
  const selection = windowRow?.window;
  const interval = selection ?? windowRow?.windowRule ?? a.emptyWindow;
  const teamWindow = interval?.unit === "team";
  const intervalLabel =
    interval &&
    [
      interval.label +
        (windowRow && (!selection || selection.slots < selection.size)
          ? " requested"
          : ""),
      selection && windowAvailability(selection),
    ]
      .filter(Boolean)
      .join(" · ");
  const selected = steps(a.steps);
  if (meetings?.opposed && !meetings.steps.length)
    selected.push("Both appeared on opposing teams");
  const clubs = (list: number[], expand = false) =>
    list.map((id) => {
      const code = studyTeam(id, q);
      if (code && (list.length > 1 || meetings)) return code;
      const name = namesFor([id], "teams", identities);
      return expand ? clubName(teamSubject(id, name, q)) : name;
    });
  // Restrict a matchup only when the subject AND the opponent are
  // constrained to the same two distinct clubs. "For" alone is weaker.
  const fixture =
    meetings &&
    ids?.length === 2 &&
    ids[0] !== ids[1] &&
    q.opponent_ids?.length === 2 &&
    ids.every((id) => q.opponent_ids?.includes(id))
      ? clubs(ids).join(" vs ")
      : undefined;
  const ordered = selected.length > 1 && a.steps.some((s) => "last" in s);
  const filters = ordered
    ? "In order · " + selected.join(" → ")
    : selected.join(" · ");
  const competition = coveredSeason(q, a.coverage.cutoff);
  if (part === "shooters") {
    const sample =
      a.steps.length && sampleParts(a.steps, { identities }, undefined, true);
    const qualified = sample
      ? [sample.noun, sample.qualifiers].filter(Boolean).join(" with ")
      : filters;
    const condition =
      qualified &&
      (a.pool?.opposing ? "Opponents’ " + qualified : initial(qualified));
    return [competition, initial(dateCondition(q)), condition].filter(Boolean);
  }
  return [
    part !== "sample" && competition,
    ...(part === "season"
      ? []
      : [
          dateSpan(q.start_date, q.end_date),
          part !== "perPeriod" &&
            ((part !== "datedGame" && part !== "rosterGame") || completeGame) &&
            period,
          fixture ||
            (part !== "rosterGame" &&
              !teamWindow &&
              ids?.length &&
              "For " + clubs(ids, true).join(", ")),
          teamWindow && intervalLabel,
          !fixture &&
            q.opponent_ids?.length &&
            "Against " +
              (q.opponent_ids.length === 1
                ? clubs(q.opponent_ids)[0]
                : clubList(q.opponent_ids, identities, q)),
          part !== "fixture" && selectedGames(a),
          part === "briefRank" ? undefined : filters,
          window &&
            !teamWindow &&
            (frame
              ? frame.rule
              : intervalLabel
                ? intervalLabel
                : initial(window.mode) +
                  " " +
                  window.size +
                  (part === "shortWindow"
                    ? " requested"
                    : a.steps.length
                      ? " qualifying games"
                      : " games")),
          window &&
            window.after?.length &&
            (series ? "Within each stretch · " : a.emptyWindow ? "Then " : "") +
              steps(window.after).join(" → "),
          frame?.age ?? (interval?.age && initial(interval.age)),
          rateBasis(a),
          part === "all" &&
            a.subjects &&
            !a.rank &&
            a.ids.length > 6 &&
            plural(a.ids.length, "selected " + a.subject),
          ...qualifications(a, gameUnit),
          scoringBasis(a),
          (a.subjects || a.purpose === "split") &&
            "calculation" in q &&
            q.limit &&
            (a.limited
              ? "Display limit · " +
                a.rows.length +
                " of " +
                a.source.group_count +
                " " +
                (a.subjects
                  ? a.subject + "s"
                  : a.dimension === "venue"
                    ? "venues"
                    : a.dimension === "role"
                      ? "roles"
                      : "results") +
                " shown"
              : "Display limit " + amount(q.limit)),
          ...a.unresolved,
          meetings?.shared && plural(meetings.shared, "head-to-head game"),
          meetings &&
            !meetings.shared &&
            (selected.length > 1 ||
              ((!!ids?.length || !!q.opponent_ids?.length) && !fixture)) &&
            "Filters apply to each player separately",
          part === "all" &&
            !meetings &&
            (a.subjects || (period && a.dimension)) &&
            a.complete &&
            !a.subset &&
            a.subject === "player" &&
            !appearances &&
            !a.measures[0]?.extreme &&
            (period || !a.steps.some((s) => "last" in s)) &&
            (period
              ? "Only games with participation in the period"
              : !a.having.length &&
                !a.floors.length &&
                !a.steps.length &&
                !q.start_date &&
                !q.end_date &&
                !q.game_ids?.length &&
                !q.opponent_ids?.length &&
                !q.team_ids?.length &&
                "All appearances on record"),
        ]),
  ].filter((s): s is string => !!s);
}

// The same population can answer many questions. Describe the actual
// measures and split axis, even on a cold link without submitted wording.
export function comparisonDescription(
  a: Facts,
  split: boolean,
  possible?: string[],
) {
  const who = split
    ? a.ordered[0].name
    : (a.absence?.who ??
      (a.limited
        ? namesFor(
            a.ids,
            a.subject === "team" ? "teams" : "players",
            a.identities,
          )
        : [...a.ordered.map((x) => x.name), ...(possible ?? [])].join(
            " vs. ",
          )));
  // Keep long lists of names in the evidence. A card or graphic
  // still needs to identify the scope of the entire comparison.
  const field =
    !split && a.comparable && a.ids.length > 6
      ? "Comparison of " + plural(a.ids.length, a.subject)
      : who;
  const axis = split
    ? splitLabels(a)?.heading
    : a.measures[0]?.extreme
      ? "Single-game " + a.measures[0].extreme + "s"
      : undefined;
  const measures = a.measures.map((m) => m.label);
  const heading = [field, measures.join(", "), axis].filter(Boolean);
  return {
    caption: [
      field,
      measures.length <= 3
        ? measures.join(", ")
        : measures.slice(0, 3).join(", ") +
          " + " +
          (measures.length - 3) +
          " more",
      axis,
      ...scopeParts(a, "season"),
      ...scopeParts(a, "sample"),
    ]
      .filter(Boolean)
      .join(" · "),
    standalone: [
      ...heading,
      ...scopeParts(a),
      a.measures[0]?.rating && ratingScope(a),
      omittedSample(a),
    ]
      .filter(Boolean)
      .join(" · "),
  };
}

export function streakScope(a: Facts) {
  const q = a.scope,
    subject = a.subject;
  if (!q || !("calculation" in q)) return [];
  const basic =
    !q.game_ids?.length &&
    !q.opponent_ids?.length &&
    (!q.team_ids?.length || subject === "team") &&
    !q.start_date &&
    !q.end_date &&
    !q.min_attempts &&
    sampleParts(q.steps, { identities: a.identities }, a.period);
  const condition = basic && basic.tag;
  const scope = condition
    ? [condition, ...qualifications(a)]
    : scopeParts(a, "sample");
  // Selection establishes adjacency before applying any conditions. A
  // loss cannot be skipped to join two scoring runs from different weeks.
  if (q.sequence && q.sequence !== "rolling" && q.steps.length > 1) {
    const result = q.steps.find((s) => "wl" in s);
    if (result)
      scope.push(
        result.wl === "W"
          ? "A loss breaks the streak"
          : "A win breaks the streak",
      );
    else if (!q.steps.some((s) => "last" in s))
      scope.push("Every game in a row must qualify");
  }
  return scope;
}
