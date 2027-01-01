import { playerName } from "../../lib/search";
import { plausibleShots, variableVolume, shot } from "./linePhrase";
import { boundedRatio } from "../../lib/creditRatio";
import { tagged, additionsNote, excludedNote } from "../../api/notes";
import { observedStudy } from "./observedStudy";
import { boundedOutcomes, creditLabel } from "./outcome";
import { missingRest } from "./answerNotes";
import { sourceSample } from "./sourceSample";
import { windowNote } from "./studyWindow";
import { sampleHistories } from "./sampleHistories";
import type { Facts, Sample } from "./answer";
import type { Measure } from "./answerMeasures";
import { scopeParts, comparisonDescription } from "./answerScope";
import { splitLabel } from "./answerSplit";
import { bounds, outcomeRange } from "../../lib/studyDisplay";
import { amount, plural } from "../../lib/resultDisplay";

function count(n: unknown): n is number {
  return typeof n === "number" && Number.isSafeInteger(n) && n > 0;
}

// Group membership and the games inside the group have separate proofs.
// A possible count belongs to that row only. Never apportion a page-wide
// exclusion across subjects or use it to derive an upper bound.
// A dash between two win counts looks like a final score or record.
function possibleCounts([lo, hi]: readonly [number, number]) {
  return amount(lo) + (hi === lo + 1 ? " or " : " to ") + amount(hi);
}
export function observedCount(x: Sample, results = false, pooled = false) {
  const row = x.row,
    e = row.evidence;
  if ("sample" in row) {
    const { game_ids: ids, sample } = row;
    const distinct = new Set(ids).size;
    // The capped source list is indexed by appearance. Different players
    // in the same fixture share its game ID. Never use it as a drill for
    // an individual, or as the denominator for a pooled average.
    if (
      !count(x.games) ||
      !count(sample.games) ||
      !x.dates ||
      ids.length !== Math.min(x.games, 100) ||
      ids.some((id) => !id) ||
      (pooled
        ? sample.games > x.games ||
          distinct > sample.games ||
          (ids.length === x.games && distinct !== sample.games)
        : sample.games !== x.games || distinct !== ids.length)
    )
      return;
  }
  const pair = e?.value_ranges.games;
  if (pair || e?.uncertain_measures.includes("games")) {
    if (!pair && "keys" in row && row.values.games === null)
      return { count: "Game count unresolved", gp: "Unresolved", range: false };
    if (
      !pair ||
      !e?.uncertain_measures.includes("games") ||
      !count(pair[0]) ||
      !count(pair[1]) ||
      pair[0] >= pair[1] ||
      (x.games != null && pair[0] !== x.games)
    )
      return;
    const value = results
      ? possibleCounts([pair[0], pair[1]])
      : bounds(pair, "games", 0);
    return { count: value + " games", gp: value, range: true };
  }
  if (!count(x.games)) return;
  const confirmed = "sample" in row && !row.evidence?.sample_complete;
  return {
    count: plural(x.games, confirmed ? "confirmed game" : "game"),
    gp: amount(x.games) + (confirmed ? " verified" : ""),
    range: false,
  };
}

function volume(x: Sample, c: Measure) {
  const v = x.values[c.key];
  if (c.quotient) {
    if (v.range)
      return "keys" in x.row && boundedRatio(x.row, c.quotient)
        ? ""
        : undefined;
    return !v.uncertain && v.inputs
      ? v.inputs.map(amount).join(" / ")
      : undefined;
  }
  if (c.basis !== "fraction") return "";
  const ranges =
    x.row.evidence?.rate_ranges?.[c.key === "primary" ? c.metric : c.key];
  if (shot[c.metric] && !plausibleShots(v, ranges) && !variableVolume(x, c))
    return;
  const inputs = [0, 1].map((i) => {
    const pair = ranges?.[i],
      raw = v.inputs?.[i];
    if (!pair)
      return raw != null &&
        Number.isFinite(raw) &&
        raw >= 0 &&
        (i === 0 || raw > 0)
        ? amount(raw)
        : undefined;
    if (
      pair.length !== 2 ||
      !pair.every(Number.isFinite) ||
      pair[0] < 0 ||
      pair[0] > pair[1] ||
      (i === 1 && pair[0] === 0) ||
      (raw != null && !(raw >= pair[0] && raw <= pair[1]))
    )
      return;
    return pair[0] === pair[1] ? amount(pair[0]) : bounds(pair, "number", 3);
  });
  if (inputs.some((t) => !t)) return;
  const [n, d] = inputs;
  if (c.outcome === "win_pct") {
    const wins = ranges?.[0];
    return wins && wins[0] !== wins[1]
      ? possibleCounts(wins) + " wins"
      : n + (v.inputs?.[0] === 1 ? " win" : " wins");
  }
  if (c.metric === "ts_pct") return n + " PTS / " + d + " weighted denominator";
  if (c.metric === "efg_pct") return n + " weighted makes / " + d + " FGA";
  if (c.metric === "fta_rate") return n + " FTA / " + d + " FGA";
  return inputs.join(" / ");
}

export function observedCells(
  x: Sample,
  measures: Measure[],
  fixedRate = false,
  showMissing = false,
) {
  const values: Record<
    string,
    {
      value: string;
      unit: string;
      possible: boolean;
      inputs: string;
      unbounded: boolean;
    }
  > = {};
  for (const c of measures) {
    const v = x.values[c.key],
      pair = v.range;
    const e = x.row.evidence;
    // A declared uncertain measure with no interval is different from a
    // malformed interval. Only the former can report a verified subset.
    const unbounded = !!(
      v.uncertain &&
      !pair &&
      e?.uncertain_measures.includes(c.key) &&
      !Object.hasOwn(e.value_ranges, c.key) &&
      !e.rate_ranges?.[c.key] &&
      c.basis !== "fraction"
    );
    if (showMissing && v.missing) {
      values[c.key] = {
        value: "Missing",
        unit: c.label,
        possible: false,
        inputs: "",
        unbounded: false,
      };
      continue;
    }
    const inputs = volume(x, c);
    if (
      v.missing ||
      inputs == null ||
      (v.uncertain &&
        !pair &&
        !unbounded &&
        !(fixedRate && c.metric === "win_pct") &&
        !variableVolume(x, c)) ||
      (pair &&
        (pair[0] === pair[1] ||
          (v.raw != null && (pair[0] > v.raw || pair[1] < v.raw)))) ||
      ("sample" in x.row && v.raw == null)
    )
      return;
    values[c.key] = {
      unit:
        c.outcome === "win_pct"
          ? "win rate"
          : v.uncertain || v.range
            ? c.label
            : creditLabel(c, v),
      value: pair
        ? c.outcome && c.basis === "count"
          ? possibleCounts(pair)
          : outcomeRange([...pair], c.key, c.basis === "fraction", c.metric)
        : unbounded && v.raw == null
          ? "Unresolved"
          : v.text,
      unbounded,
      possible: !!pair,
      inputs,
    };
  }
  return values;
}

// If only some requested players have verified rows, name the others
// separately. They must account for every possible entrant by identity.
// This cannot create a row, an operand or a zero-game sample.
function possibleNames(a: Facts) {
  const { source: r, coverage: cv, rows, ids } = a;
  // A plain game average reports only the players clearing the floor on
  // verified appearances. It makes no prediction about missing subjects.
  const absent =
    !("view" in r) &&
    !r.request.analysis &&
    cv.membership == null &&
    !cv.possible?.length &&
    !cv.additional &&
    count(cv.excluded) &&
    a.whole &&
    r.request.minimum > 1 &&
    a.by.join() === a.subject &&
    rows.every((x) => !x.row.evidence);
  const n = absent ? ids.length - rows.length : cv.additional;
  if (
    !a.subjects ||
    a.subject !== "player" ||
    (!absent && (cv.membership !== false || n !== cv.possible?.length)) ||
    !count(n) ||
    ids.length !== rows.length + n ||
    ids.length > 6 ||
    new Set(ids).size !== ids.length ||
    rows.some((x) => !x.id || !ids.includes(x.id)) ||
    new Set(rows.map((x) => x.id)).size !== rows.length
  )
    return;
  const names = ids
    .filter((id) => !rows.some((x) => x.id === id))
    .flatMap((id) => {
      const p =
        "view" in r
          ? r.possible_entrants.find((item) => item.keys.player === id)?.labels
              .player
          : playerName(r.identities, id);
      return typeof p === "string" &&
        p &&
        (absent || cv.possible!.includes(p)) &&
        !rows.some((x) => x.name === p)
        ? [p]
        : [];
    });
  if (new Set(names).size === n) return { names, absent };
}

// Missing observations do not necessarily make membership uncertain.
// Accept only explicit nulls for requested fields on a fixed set of
// games. An absent value cannot contribute to a gap or a ranking.
function missingValues(a: Facts) {
  const { source: r, scope: s, measures } = a;
  if (
    !("view" in r) ||
    r.complete !== false ||
    !r.membership_complete ||
    !s ||
    !("kind" in s) ||
    s.compute?.length ||
    a.coverage.excluded !== 0 ||
    !r.rows.some((row) => row.missing?.length)
  )
    return;
  const absent = new Set<Measure>();
  for (const x of a.rows) {
    const { row } = x;
    if (
      !("keys" in row) ||
      !x.dates ||
      !count(x.games) ||
      !row.evidence ||
      row.evidence.uncertain_measures.length ||
      Object.keys(row.evidence.value_ranges).length ||
      row.missing.some((key) => !measures.some((m) => m.key === key))
    )
      return;
    for (const m of measures) {
      const v = x.values[m.key];
      if (
        v.missing &&
        row.values[m.key] === null &&
        row.missing.includes(m.key) &&
        !v.range
      )
        absent.add(m);
      else if (v.uncertain) return;
    }
  }
  if (!absent.size) return;
  const fields = Array.from(absent);
  return (
    missingRest(
      [],
      fields.map((c) => c.metric),
    ) ??
    "Some games lack evidence for " +
      new Intl.ListFormat("en").format(fields.map((c) => c.label)) +
      "."
  );
}

// A GP floor applied to each subject is already met if even the lower
// bound clears it. Never use a midpoint, an unrelated group or a point
// estimate for uncertain eligibility.
function meetsGames(a: Facts) {
  return (
    a.by.join() === a.subject &&
    a.floors.every(
      (f) =>
        f.stat === "games" &&
        f.by.join() === a.subject &&
        count(f.minimum) &&
        a.rows.every((x) => {
          const e = x.row.evidence;
          const lower = e?.uncertain_measures.includes("games")
            ? e.value_ranges.games?.[0]
            : x.games;
          return count(lower) && lower >= f.minimum;
        }),
    )
  );
}
// Only named, unranked samples with established eligibility. No promotion
// to a complete result, a chart or a difference. A fixed subset needs
// separate verification in observedStudy and its own evidence count.
export function provisionalSamples(a: Facts) {
  const { scope: q, source: r, ordered: rows, coverage, measures } = a;
  const n = coverage.excluded;
  const possible = possibleNames(a);
  const missing = missingValues(a);
  const histories = sampleHistories(a);
  const source = sourceSample(a);
  // The game contract can certify every requested total despite a
  // missing zero-credit appearance. A study also reports uncertainty
  // about the supporting GP. Keep those two claims separate.
  const settled =
    !!n &&
    a.namedSamples &&
    a.whole &&
    r.membership_complete &&
    ("view" in r
      ? r.complete === false
      : !!r.request.analysis &&
        r.display_complete === true &&
        r.complete === true) &&
    rows.some(({ row }) =>
      "sample" in row
        ? row.evidence?.sample_complete === false
        : row.evidence.uncertain_measures.includes("games"),
    ) &&
    measures.every(
      (c) =>
        (c.basis === "total" || c.basis === "count") &&
        rows.every((x) => {
          const v = x.values[c.key],
            e = x.row.evidence;
          return (
            e &&
            e.membership_complete &&
            e.eligibility_complete &&
            v &&
            !v.uncertain &&
            !v.missing &&
            !v.range &&
            Number.isFinite(v.raw) &&
            !e.uncertain_measures.includes(c.key) &&
            !e.value_ranges[c.key]
          );
        }),
    );
  const outcomes = measures.some((c) => c.outcome)
    ? boundedOutcomes(a)
    : undefined;
  if (
    !q ||
    !r.generation ||
    (!source?.isExact &&
      !missing &&
      ((!settled && r.complete !== false) || !count(n))) ||
    (!a.whole && !histories?.note && !source) ||
    !a.uniqueDrills ||
    (!a.namedSamples && !possible) ||
    !rows.length ||
    rows.length > 6 ||
    a.rank ||
    a.period ||
    (q.basis && q.basis !== "game") ||
    (!possible &&
      (coverage.additional ||
        coverage.possible?.length ||
        coverage.membership === false)) ||
    coverage.rank === false ||
    (a.floors.length && !meetsGames(a)) ||
    a.having.length ||
    !measures.length ||
    measures.some(
      (c) =>
        (c.derived && !c.quotient) ||
        (c.outcome && !outcomes) ||
        c.perMinutes ||
        (!c.quotient &&
          !c.extreme &&
          !(c.basis === "record" && outcomes) &&
          !["average", "count", "fraction", "total"].includes(c.basis)),
    )
  )
    return;
  const split = a.purpose === "split";
  if (split && (a.dimension === "presence" || rows.length < 2)) return;
  if ("view" in r) {
    const active = source?.meta ?? r.stages[0];
    if (
      (!source && r.request.stages.length !== 1) ||
      (r.support && !histories?.note && !source) ||
      r.withheld?.length ||
      (!r.membership_complete && !possible) ||
      !("kind" in q) ||
      (q.window && !histories) ||
      q.shots ||
      q.game_ids?.length ||
      (!source && r.stages.length !== 1) ||
      active.membership_complete !== r.membership_complete ||
      (active.additional_possible_groups ?? 0) !== (coverage.additional ?? 0)
    )
      return;
  } else if (
    !("calculation" in q) ||
    r.context_only ||
    r.counterpart ||
    r.population_note ||
    (r.display_complete === true && !settled) ||
    q.limit ||
    q.split_by_player ||
    q.min_attempts ||
    !count(q.minimum) ||
    (q.minimum > 1 && !a.floors.length) ||
    q.analysis?.top ||
    q.analysis?.within.length ||
    (!["count", "average", "total", "rate"].includes(q.calculation) &&
      !(outcomes && ["wins", "losses", "record"].includes(q.calculation)) &&
      !(
        a.subjects &&
        measures.length === 1 &&
        measures[0].extreme === q.calculation &&
        !q.analysis &&
        !q.sequence
      )) ||
    (q.analysis && !r.membership_complete && !possible)
  )
    return;
  const samples = rows.flatMap((x) => {
    const { row } = x,
      e = row.evidence;
    if (
      !x.name ||
      x.groups[a.subject] !== x.id ||
      row.rank != null ||
      (!missing && row.missing?.length) ||
      (e &&
        (!e.eligibility_complete ||
          !e.membership_complete ||
          ("missing" in e && e.missing?.length) ||
          ("outcomes" in e && e.outcomes?.length && !histories))) ||
      ("keys" in row
        ? !e || row.context.empty || !row.labels[a.subject]
        : !("calculation" in q) || !!q.analysis !== !!e)
    )
      return [];
    const label = split ? splitLabel(a, x) : x.name;
    const totals = observedCount(x, !!outcomes),
      readings = observedCells(
        x,
        measures,
        outcomes?.forSample(x)?.fixedRate,
        !!missing,
      );
    if (!totals || !readings || !label) return [];
    return [{ x, label, ...totals, readings }];
  });
  if (samples.length !== rows.length) return;
  const ranges = samples.some(
    (s) => s.range || Object.values(s.readings).some((v) => v.possible),
  );
  const unresolved = samples.filter((s) =>
    Object.values(s.readings).some((v) => v.unbounded),
  );
  if (
    unresolved.length &&
    (!a.subjects || (unresolved.length === samples.length && "view" in r))
  )
    return;
  const list = new Intl.ListFormat("en");
  const verified = observedStudy(a);
  const notices = a.notices.filter((n) => !routine(n));
  const scope = [...scopeParts(a, "season"), ...scopeParts(a, "sample")].join(
    " · ",
  );
  const warning = [
    histories?.note,
    possible &&
      (possible.absent
        ? "No confirmed qualifying result for " +
          list.format(possible.names) +
          "."
        : list.format(possible.names) + " may also qualify."),
    unresolved.length > 0 &&
      "The full sample remains unresolved for " +
        list.format(unresolved.map((s) => s.label)) +
        ".",
    source?.isExact
      ? "Uncertainty in the other sample does not affect these figures."
      : source && count(n)
        ? "This log omits " + plural(n, "unresolved game") + "."
        : histories && count(n)
          ? plural(n, "appearance") +
            (n === 1 ? " is" : " are") +
            " unresolved." +
            (histories.unchanged
              ? measures.length === 1
                ? " This figure is unchanged across the possible samples."
                : " The requested values are unchanged."
              : "")
          : settled
            ? plural(n, "unresolved appearance") +
              " cannot change the requested figures."
            : (verified?.outside ??
              (count(n) &&
                (outcomes
                  ? plural(n, "game") + " may also qualify."
                  : plural(n, "appearance") + " could change the result."))),
    outcomes?.fixedRate && "The win percentage is unchanged.",
    missing ?? (!source?.isExact && missingRest(a.steps)),
  ]
    .filter(Boolean)
    .join(" ");
  const captionNotes = ["Partial coverage", ...a.notices.filter(routine)];
  const tag = missing
    ? "Partial coverage"
    : source?.isExact
      ? "Comparison sample"
      : settled && !histories
        ? "Values confirmed · Game counts may change"
        : outcomes && rows.some((x) => x.row.evidence)
          ? outcomes.record
            ? "Partial record"
            : "Partial coverage"
          : histories
            ? "Partial coverage · " +
              plural(histories.lines.length, "possible sample")
            : ranges
              ? "Partial coverage · Possible ranges"
              : "Partial coverage · Confirmed games only";
  const description = comparisonDescription(a, split, possible?.names);
  return {
    samples,
    settled,
    outcomes,
    verified,
    source,
    histories,
    captionNotes,
    split,
    scope,
    tag,
    warning,
    notices,
    ranges,
    forRow(row: Sample["row"]) {
      const x = a.locate(row);
      return x && samples.find((s) => s.x === x);
    },
    get(x: Sample) {
      return samples.find((s) => s.x === x);
    },
    basis(x: Sample, columns: Measure[]) {
      const s = samples.find((s) => s.x === x);
      if (
        !s ||
        columns.length !== 1 ||
        !["fg_pct", "fg3_pct", "ft_pct", "win_pct"].includes(columns[0].metric)
      )
        return;
      return s.readings[columns[0].key].inputs;
    },
    description,
    standalone: [description.standalone, tag, warning].join(" · "),
  };
  // These stock notices duplicate the structured coverage. Other caveats
  // stay next to the numbers and every original note stays in the data.
  function routine(note: string) {
    return (
      (!!missing && tagged(r, note, "missing_values")) ||
      (!!verified && tagged(r, note, "one_game")) ||
      source?.note(note) ||
      (!!histories && windowNote(r, note, histories.rule)) ||
      (possible &&
        (tagged(r, note, "changing_membership") ||
          additionsNote(r, note, coverage.additional))) ||
      (unresolved.length > 0 &&
        tagged(r, note, "sample_limit", "unknown_inputs")) ||
      (!!n && excludedNote(r, note, n)) ||
      (settled && tagged(r, note, "rows_settled")) ||
      tagged(r, note, "verified_values", "marked_values")
    );
  }
}
