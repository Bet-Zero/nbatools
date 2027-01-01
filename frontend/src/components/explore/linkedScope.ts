import { scopedMeasure } from "../../lib/records";
import { testLabel } from "../../lib/studies";
import { isShooting } from "../../lib/shooting";
import type { GameStage, StudyRow, Test } from "../../api/study";
import { appearanceWindow } from "../../lib/datedCredits";
import { sameFields } from "../../api/sameFields";
import { plural } from "../../lib/resultDisplay";
import { sampleKeys } from "../../lib/search";
import {
  aggregateThreshold,
  attemptField,
  floorLabels,
} from "../../lib/statLines";
import { conditionStat, dateCondition, sampleParts } from "./gameScope";

// Only a literal limit on the verified group is comparable between
// stages. A column reference, a derived flag or a per-game filter is not.
export function satisfied(raw: unknown, op: Test["op"], limit: number) {
  if (typeof raw !== "number" || !Number.isFinite(raw)) return false;
  return {
    ge: raw >= limit,
    gt: raw > limit,
    le: raw <= limit,
    lt: raw < limit,
    eq: raw === limit,
    ne: raw !== limit,
  }[op];
}

type LinkedInterval = {
  row: StudyRow;
  games: number;
  first: string;
  last: string;
};

function linkedQualifications(
  s: GameStage,
  sample?: LinkedInterval,
  matched: Test[] = [],
) {
  const floors = [...(s.minimums ?? [])];
  const tests: Test[] = [];
  const cutoffs: string[] = [];
  for (const test of [...(s.having ?? []), ...matched]) {
    const { column, op, value } = test;
    if (typeof value !== "number" || !Number.isFinite(value)) return;
    // A test on the final GP applies to this precise group, including
    // any split axes. Never substitute a floor across the whole season.
    if (
      column === "games" &&
      (op === "ge" || op === "gt") &&
      Number.isSafeInteger(value)
    ) {
      const minimum = value + Number(op === "gt");
      if (minimum > 0) {
        floors.push({ stat: "games", by: [...sampleKeys(s)], minimum });
        continue;
      }
    }
    if (column !== "games" && !s.measures.includes(column)) return;
    const label = scopedMeasure(s, column);
    if (
      !label ||
      (sample &&
        !satisfied(sample.row.values[s.name + "." + column], op, value))
    )
      return;
    tests.push(test);
    const text =
      (!s.period && aggregateThreshold(test)) ||
      testLabel(test, { [column]: label }, s);
    cutoffs.push((isShooting(column) ? "Pooled " : "") + text);
  }
  const labels: string[] = [];
  for (const { stat, minimum, by } of floors) {
    if (
      !floorLabels[stat] ||
      !Number.isSafeInteger(minimum) ||
      minimum < 1 ||
      !sameFields([...by].sort(), [...sampleKeys(s)].sort())
    )
      return;
    labels.push(plural(minimum, floorLabels[stat].slice(0, -1)));
    if (!sample) continue;
    const { row, games } = sample;
    // Require a count for this exact subject, never the other side or a
    // weighted denominator. An unrelated threshold can stay in Research.
    const counts =
      stat === "games"
        ? [games]
        : s.measures.flatMap((key) => {
            const ref = s.name + "." + key;
            if (key === "total_" + stat) return [row.values[ref]];
            if (attemptField(key) === stat) return [row.rate_inputs[ref]?.[1]];
            if (stat === "fta" && key === "fta_rate")
              return [row.rate_inputs[ref]?.[0]];
            return [];
          });
    if (
      !counts.length ||
      counts.some(
        (n) =>
          n !== counts[0] ||
          typeof n !== "number" ||
          !Number.isSafeInteger(n) ||
          n < minimum,
      )
    )
      return;
  }
  const minimum = labels.length
    ? "Minimum " + new Intl.ListFormat("en").format(labels)
    : "";
  const qualification = [minimum, ...cutoffs].filter(Boolean).join(" · ");
  return { requirements: { floors, tests }, qualification };
}

// The grain, clock and qualifications belong to each verified population.
// Never infer them by comparing the prose, stage names or table headings.
export function sharedPeriod(period: GameStage["period"], ranking = false) {
  if (period === "OT") return "OT stats only";
  if (period) return period + (ranking ? " appearances" : "");
}

export function linkedScope(
  s: GameStage,
  sample?: LinkedInterval,
  member?: { id?: number; tests: Test[]; axes: string[] },
) {
  const side = s.subject ?? "player";
  const ids = side === "team" ? s.team_ids : s.player_ids;
  const window = appearanceWindow(s);
  if (
    !s.season ||
    !sameFields(
      [...sampleKeys(s)].sort(),
      [...(member?.axes ?? [side])].sort(),
    ) ||
    (member
      ? ids?.length && (member.id === undefined || !ids.includes(member.id))
      : ids?.length !== 1) ||
    s.end_season ||
    s.shots ||
    s.grid ||
    s.opposed ||
    s.period === "quarters" ||
    s.period === "halves" ||
    (s.window &&
      (!window ||
        (sample &&
          (sample.games > window.size ||
            sample.row.values[s.name + ".slots"] !== sample.games)))) ||
    s.game_ids?.length ||
    (sample && s.start_date && sample.first < s.start_date) ||
    (sample && s.end_date && sample.last > s.end_date) ||
    s.rank ||
    s.compute?.length ||
    s.boundary ||
    s.member ||
    s.opponent_ids?.length ||
    s.subtotals?.length ||
    s.bands?.length ||
    (s.basis && s.basis !== "game") ||
    (side === "player" ? s.team_ids : s.player_ids)?.length ||
    !s.measures.length
  )
    return;
  const stage = s.season_type === "Playoffs" ? "Playoffs" : "Regular season";
  const steps = s.steps ?? [];
  const scopes: string[] = [];
  for (const f of steps) {
    if ("wl" in f)
      scopes.push(
        (s.period ? "Final " : "") + (f.wl === "W" ? "Wins" : "Losses"),
      );
    else if ("venue" in f)
      scopes.push(
        f.venue === "home" ? "Home" : f.venue === "away" ? "Road" : "Neutral",
      );
    else if ("stat" in f)
      scopes.push(conditionStat(f, s.period, side === "team").tag);
    else if (
      "last" in f &&
      Number.isSafeInteger(f.last) &&
      f.last >= (sample?.games ?? 1)
    )
      scopes.push(
        "Last " + plural(f.last, scopes.length ? "qualifying game" : "game"),
      );
    else if (
      "field" in f &&
      f.field === "role" &&
      side === "player" &&
      f.side !== "opponent" &&
      ["starter", "bench"].includes(f.value)
    )
      scopes.push(f.value === "starter" ? "Starts" : "Off the bench");
    else return;
  }
  if (window)
    scopes.push(
      (window.mode === "last" ? "Last " : "First ") +
        plural(window.size, scopes.length ? "qualifying game" : "game"),
    );
  const bounds = dateCondition(s);
  const threshold = linkedQualifications(s, sample, member?.tests);
  if (!threshold) return;
  const tail = steps.at(-1);
  const limit =
    window?.size ?? (tail && "last" in tail ? tail.last : undefined);
  const selection = {
    steps,
    window,
    start: s.start_date ?? null,
    end: s.end_date ?? null,
  };
  return {
    id: member ? member.id : ids![0],
    side,
    date: s.season.replace("-", "–"),
    stage,
    bounds,
    scopes,
    selection,
    short: !!limit && (!sample || sample.games < limit),
    ...threshold,
  };
}

type Population = NonNullable<ReturnType<typeof linkedScope>>;

// Factor out an identical date interval and a leading sequence only.
// “Last 10 wins” and “wins in the last 10” have no common leading step,
// even though the same two predicates occur on both sides.
export function linkedConditions(
  a: Population,
  b: Population,
  samePeriod: boolean,
) {
  const x = a.selection,
    y = b.selection;
  const calendar = x.start === y.start && x.end === y.end;
  let shared = 0;
  while (calendar && shared < x.steps.length && shared < y.steps.length) {
    const step = x.steps[shared];
    if ((!samePeriod && "stat" in step) || !sameFields(step, y.steps[shared]))
      break;
    shared++;
  }
  const identical =
    calendar &&
    shared === x.steps.length &&
    shared === y.steps.length &&
    sameFields(x.window, y.window);
  const join = (parts: (string | false)[]) => parts.filter(Boolean).join(" · ");
  // Repeated owner labels would obscure the comparison on a phone.
  // A player comparison still needs to say whose schedule defines rest.
  const rest = (s: Population) => {
    const step = s.selection.steps[shared];
    return step &&
      "stat" in step &&
      step.stat === "rest" &&
      (!step.owner || step.owner === "subject")
      ? step
      : undefined;
  };
  const teamRest = a.side === "player" && rest(a) && rest(b);
  const outcome = x.steps.slice(0, shared).find((step) => "wl" in step);
  const tx = x.steps.at(-1);
  // A terminal limit is applied separately after each side qualifies.
  // Never collapse unequal dates, unequal limits or a shared middle step.
  const perSide =
    calendar &&
    !identical &&
    a.scopes.length > shared + 1 &&
    b.scopes.length > shared + 1 &&
    sameFields(x.window, y.window) &&
    (!!x.window || (!!tx && "last" in tx && sameFields(tx, y.steps.at(-1))));
  const prefix = identical ? a.scopes : a.scopes.slice(0, shared);
  const prior = x.steps[shared - 1];
  if (!identical && prior && "last" in prior)
    prefix[shared - 1] =
      "Among the last " +
      plural(prior.last, shared > 1 ? "qualifying game" : "game");
  const common = join([
    calendar && a.bounds,
    prefix.join(" → ") +
      (identical && (a.short || b.short) ? " requested" : ""),
    !!teamRest && "Team rest",
    perSide &&
      a.scopes.at(-1) +
        (a.short || b.short ? " requested" : "") +
        " in each sample",
  ]);
  function label(s: Population) {
    const details = s.scopes.slice(shared, perSide ? -1 : undefined);
    if (!perSide && s.short && details.length)
      details[details.length - 1] += " requested";
    if (teamRest) details[0] = conditionStat(rest(s)!, undefined, true).tag;
    return (
      join([!calendar && s.bounds, details.join(" → ")]) ||
      (shared ? "All qualifying games" : "All games")
    );
  }
  function describe(s: Population, count: number) {
    if (
      !calendar ||
      shared ||
      s.selection.window ||
      s.selection.steps.length !== 1
    )
      return;
    const pieces = sampleParts(
      s.selection.steps,
      {},
      undefined,
      s.side === "team",
    );
    if (!pieces) return;
    return [count, pieces.noun, pieces.suffix].filter(Boolean).join(" ");
  }
  // Keep a shared venue or outcome when it reads as "home wins".
  // Never move a predicate across a last-N operation to do this.
  const changed = (s: Population) =>
    s.selection.steps.slice(shared, perSide ? -1 : undefined);
  // A final "last" step and a window on the same appearance clock
  // select the same endpoints. Don't move it ahead of another test.
  function endpoint(s: Population) {
    if (!calendar) return;
    const { window, steps } = s.selection;
    if (steps.length === shared) return window;
    const tail = steps[shared];
    if (!window && steps.length === shared + 1 && "last" in tail)
      return { mode: "last" as const, size: tail.last };
  }
  const left = endpoint(a),
    right = endpoint(b);
  const firstSide =
    left && right && left.mode !== right.mode
      ? left.mode === "first"
        ? 0
        : 1
      : undefined;
  function contrast() {
    if (left && firstSide != null && !a.short && !b.short) {
      const noun = outcome
        ? outcome.wl === "W"
          ? "win"
          : "loss"
        : shared
          ? "qualifying game"
          : a.side === "player"
            ? "appearance"
            : "game";
      return (
        "in the " +
        left.mode +
        " " +
        (left.size === 1 ? noun : plural(left.size, noun))
      );
    }
    if (
      !calendar ||
      (!perSide && !sameFields(x.window, y.window)) ||
      !changed(a).length ||
      !changed(b).length
    )
      return;
    const simpleOutcomes = (s: Population) =>
      changed(s).every((t) => "venue" in t || "wl" in t);
    if (simpleOutcomes(a) && simpleOutcomes(b)) {
      const first =
        shared === 1 && ("venue" in x.steps[0] || "wl" in x.steps[0])
          ? x.steps[0]
          : undefined;
      const parts = first ? [first, ...changed(a)] : changed(a);
      const words = sampleParts(parts, {});
      if (!words) return;
      if (parts.some((t) => "wl" in t)) return "in " + words.noun;
    }
    if (changed(a).length !== 1 || changed(b).length !== 1) return;
    const [step] = changed(a),
      [other] = changed(b);
    if ("venue" in step && "venue" in other)
      return step.venue === "home"
        ? "at home"
        : step.venue === "away"
          ? "on the road"
          : "at neutral sites";
    if (
      ("field" in step && "field" in other) ||
      ("stat" in step && "stat" in other && step.stat === other.stat)
    )
      return sampleParts([step], {}, undefined, a.side === "team")?.suffix;
  }
  const differentDates =
    !calendar && sameFields(x.steps, y.steps) && sameFields(x.window, y.window);
  return {
    identical,
    common,
    label,
    describe,
    outcome,
    contrast,
    differentDates,
    firstSide,
  };
}
