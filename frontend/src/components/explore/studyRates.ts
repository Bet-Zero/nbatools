import type { GameStage, Stage, StudyResult, StudyRow } from "../../api/study";
import { metricLabels, type Metric } from "../../api/search";
import { amount, plural } from "../../lib/resultDisplay";
import { format } from "../../lib/studyDisplay";
import { sampleCount } from "./split";
import type { StudyStory } from "./studyStory";
import { playerScope, studyPrecision, verifiedSubject } from "./studyPair";
import { poolLabel } from "./studyContext";

function metric(key: string | number | undefined) {
  if (typeof key !== "string" || !key.startsWith("total_")) return;
  const label = metricLabels[key.slice(6) as Metric];
  if (!label) return;
  return { key, label: label.toLowerCase() };
}

// Trace the actual operands. A share of team points in appearances has
// a different denominator from a contribution to the full team season.
function calculation(s: GameStage, r: StudyResult, row: StudyRow) {
  const formulas = s.compute ?? [],
    key = s.rank?.column;
  const main = formulas.find((f) => f.id === key);
  if (!main || !key || !r.columns[key]) return;
  const v = row.values,
    first = v[key],
    unit = r.columns[key].unit;
  const numeric = (k: string) =>
    typeof v[k] === "number" && Number.isFinite(v[k]);
  if (
    !numeric(key) ||
    typeof first !== "number" ||
    s.measures.some((k) => !numeric(k))
  )
    return;
  const shown = (k: string) =>
    format(v[k], r.columns[k].unit, r.columns[k].precision);
  const value = studyPrecision(r)?.labels.get(first) ?? shown(key);
  const [a, b] = main.args ?? [];
  const per = formulas.find((f) => f.op === "per_minute");
  if (
    per &&
    (per.args?.[1] !== "total_minutes" ||
      !numeric("total_minutes") ||
      Number(v.total_minutes) <= 0 ||
      !s.measures.includes("total_minutes"))
  )
    return;
  if (main.op === "share" && a === "total_pts" && b === "total_team_pts") {
    if (
      unit !== "fraction" ||
      first < 0 ||
      first > 1 ||
      formulas.length !== (per ? 2 : 1) ||
      s.measures.length !== (per ? 3 : 2) ||
      !s.measures.includes(a) ||
      !s.measures.includes(b) ||
      Number(v[b]) <= 0 ||
      (per &&
        (per.args?.[0] !== a ||
          !numeric(per.id) ||
          r.columns[per.id]?.unit !== "PTS/min"))
    )
      return;
    return {
      value,
      unit: "",
      title: "Share of team points",
      proportion: first,
      action: `scored ${amount(Number(v[a]))} of ${amount(Number(v[b]))} team points`,
      line: per
        ? [
            { value, unit: "PTS share" },
            { value: shown(per.id), unit: "PTS/min" },
          ]
        : undefined,
    };
  }
  if (s.measures.length !== 2) return;
  if (main.op === "ratio" && formulas.length === 1) {
    const top = metric(a),
      bottom = metric(b);
    if (
      !top ||
      !bottom ||
      !s.measures.includes(top.key) ||
      !s.measures.includes(bottom.key) ||
      !(Number(v[bottom.key]) > 0) ||
      !unit.includes("/")
    )
      return;
    return {
      value,
      unit,
      title: "Ratio · " + unit,
      action: `had ${amount(Number(v[top.key]))} ${top.label} and ${amount(Number(v[bottom.key]))} ${bottom.label}`,
    };
  }
  const numerator = metric(per?.args?.[0]);
  if (
    !per ||
    !numerator ||
    !s.measures.includes(numerator.key) ||
    !r.columns[numerator.key] ||
    !numeric(per.id)
  )
    return;
  const scaled =
    main.op === "product" &&
    a === per.id &&
    typeof b === "number" &&
    Number.isSafeInteger(b) &&
    b > 0;
  if (scaled ? formulas.length !== 2 : main !== per || formulas.length !== 1)
    return;
  const basis = scaled ? String(b) + " min" : "min";
  if (unit !== r.columns[numerator.key].unit + "/" + basis) return;
  return {
    value,
    unit,
    title: unit,
    minutes: true,
    action: `recorded ${amount(Number(v[numerator.key]))} ${numerator.label} in ${plural(Number(v.total_minutes), "minute")}`,
  };
}

// Missing clocks can leave the field wider than the set of players who
// can actually beat a verified rate. A focused peer rank is a separate result.
export function clockBounds(s?: Stage) {
  return (
    s?.kind === "games" &&
    !!s.rank &&
    !s.rank.focus_id &&
    !!s.compute?.some((x) => x.op === "per_minute")
  );
}

// Eligibility and a spot above the cutoff are separate claims. If the
// rates are known but other clocks aren't, explain what can still move.
export function studyMembership(row: StudyRow, stage?: Stage) {
  const e = row.evidence;
  if (e.membership_complete !== false) return "";
  if (e.eligibility_complete === false) return "May not qualify";
  if (clockBounds(stage) && stage?.rank?.top && e.position_complete === false) {
    const { top, order } = stage.rank;
    if (top === 1) return "First place uncertain";
    return (order === "asc" ? "Bottom " : "Top ") + top + " spot uncertain";
  }
  return "Membership uncertain";
}

// A returned row can be fully measured without a guaranteed position.
// Name only its verified inputs and the supplied interval, never a winner
// based on the first visible row or a reconstructed missing clock.
export function rankedRate(
  r: StudyResult,
  s: GameStage,
  leaders: StudyRow[],
  unsafe: boolean,
  selected?: StudyRow,
): StudyStory | undefined {
  if (
    !s.rank ||
    s.opposed ||
    s.player_ids?.length ||
    !s.compute?.length ||
    r.request.stages.length !== 1
  )
    return;
  const scope = playerScope(s),
    floor = s.having?.[0];
  if (
    !scope ||
    (floor &&
      (s.having?.length !== 1 ||
        floor.column !== "total_minutes" ||
        floor.op !== "ge" ||
        typeof floor.value !== "number" ||
        !s.measures.includes(floor.column)))
  )
    return;
  const partial =
    unsafe ||
    r.stages.some(
      (x) => !x.complete || !x.membership_complete || x.rank_complete === false,
    );
  const first = partial
    ? r.rows.filter((x) => x.evidence.verified_rank === 1)
    : leaders;
  const row = selected ?? (first.length === 1 ? first[0] : undefined);
  if (!row) return;
  const reading = (row: StudyRow) => {
    const e = row.evidence,
      rank = e.verified_rank,
      games = row.values.games,
      values = row.values;
    if (
      !rank ||
      typeof games !== "number" ||
      !Number.isSafeInteger(games) ||
      games < scope.minimum ||
      (floor && !(Number(values.total_minutes) >= Number(floor.value))) ||
      e.verified_tied !== 1 ||
      !e.eligibility_complete ||
      e.uncertain_measures.length ||
      row.missing.length ||
      row.context.empty ||
      e.outcomes?.length
    )
      return;
    const result = calculation(s, r, row);
    if (!result) return;
    const range = e.rank_range;
    const who = row.labels.player;
    if (partial) {
      if (
        !result.minutes ||
        !clockBounds(s) ||
        r.rank_complete !== false ||
        typeof who !== "string" ||
        typeof row.keys.player !== "number" ||
        e.position_complete !== false ||
        !range ||
        range[0] !== rank ||
        range[1] <= range[0] ||
        row.rank != null ||
        (row.tied ?? 0) > 1 ||
        (!selected && leaders.length)
      )
        return;
    } else if (
      !r.rank_complete ||
      !verifiedSubject(row) ||
      row.rank !== rank ||
      row.tied !== 1 ||
      !e.ties_complete ||
      !e.position_complete
    )
      return;
    return { row, e, rank, range, who, games, result };
  };
  const main = reading(row);
  if (!main || (!selected && main.rank !== 1)) return;
  const { e, rank, range, who, games, result } = main;
  const { value, unit, title, line, action } = result;
  const { top, order } = s.rank;
  // A request for a short list is not answered by the first measured
  // player alone. Only show the whole list when each result independently
  // passes the rate and position checks. Never promote a possible entrant.
  let rates: StudyStory["rates"];
  if (
    partial &&
    !selected &&
    top &&
    top > 1 &&
    top <= 5 &&
    !r.has_more &&
    r.group_count === top &&
    r.rows.length === top
  ) {
    const entries = r.rows
      .flatMap((x) => {
        const item = reading(x);
        return item?.range && item.result.unit === unit
          ? [
              {
                row: x,
                value: item.result.value,
                sample:
                  sampleCount(item.games, scope.noun) +
                  " · Rank range " +
                  item.range.join("–"),
              },
            ]
          : [];
      })
      .sort(
        (a, b) => a.row.evidence.verified_rank! - b.row.evidence.verified_rank!,
      );
    if (
      entries.length === top &&
      new Set(entries.map((x) => x.row.keys.player)).size === top &&
      entries.every(({ row }, i) => row.evidence.verified_rank === i + 1)
    ) {
      rates = {
        title: "Provisional " + (order === "asc" ? "bottom " : "top ") + top,
        entries,
      };
    }
  }
  const minimum = [
    // A standalone table has GP, not the card's per-player "road games"
    // labels. Preserve the population even with no qualifying floor.
    rates && scope.minimum <= 1 && scope.noun !== "games" && scope.label,
    scope.minimum > 1 && "Minimum " + sampleCount(scope.minimum, scope.noun),
    floor && "Minimum " + amount(Number(floor.value)) + " total minutes",
    (rates
      ? rates.entries.some(({ row }) => Number(row.values.games) < 5)
      : games < 5) && "Small sample",
  ].filter(Boolean);
  const position = partial
    ? top === 1
      ? ""
      : (order === "asc" ? "Bottom " : "Top ") + top + " provisional"
    : top === 1
      ? "First place including ties"
      : (order === "asc" ? "Lowest " : "Top ") + top + " including ties";
  const count = sampleCount(games, scope.noun);
  const label =
    result.proportion != null
      ? title
      : (order === "asc" ? "Lowest" : "Highest") +
        (result.minutes ? " rate" : " ratio");
  const uncertain =
    range && partial
      ? [
          rank === 1 &&
            (order === "asc"
              ? "Lowest verified rate"
              : "Highest verified rate"),
          "Rank range " + range.join("–"),
          !e.ties_complete && "Ties uncertain",
        ]
          .filter(Boolean)
          .join(" · ")
      : undefined;
  const others = r.additional_possible_groups;
  const clocks = r.notes.some((n) =>
    n.endsWith("Unverified rounded zeros cannot supply playing time."),
  );
  const coverage = partial
    ? "Partial coverage. " +
      (others
        ? (rates
            ? "Conservative rank ranges allow for "
            : "The conservative range allows for ") +
          plural(others, "other player") +
          "." +
          (floor
            ? others === 1
              ? " That player may miss the minimum."
              : " Some may miss the minimum."
            : "")
        : "The field could change.") +
      (clocks
        ? " Unverified minutes can change the order and ties."
        : rates
          ? " The list and ties can change."
          : "")
    : undefined;
  return {
    identity: row,
    rates,
    heading: partial
      ? rank === 1
        ? "No confirmed leader"
        : "Unconfirmed position"
      : "#" +
        rank +
        " · " +
        (rank === 1 ? label : title === unit ? "Rate" : title),
    value,
    unit,
    line,
    proportion: result.proportion,
    sample: uncertain,
    sentence: rates
      ? who +
        " " +
        action +
        ". That’s the " +
        (order === "asc" ? "lowest" : "highest") +
        " verified rate."
      : `${who} ${action} ${result.minutes ? "across" : "in"} ${count}.`,
    conditions: [...minimum, top && !rates && position]
      .filter(Boolean)
      .join(" · "),
    coverage,
    detail: !partial && !selected ? poolLabel(r, s) : undefined,
    tableTitle: partial ? title + " · provisional" : title,
  };
}
