import { primaryMeasure } from "../../lib/statLines";
import { performance as fixture } from "../../lib/performance";
import type {
  Game,
  GameResult,
  ResultRow,
  RowEvidence,
} from "../../api/search";
import catalog from "../../api/statLines.json";
import { isComplete } from "../../lib/collection";
import { bounds } from "../../lib/studyDisplay";
import { rankedSample } from "./rankAnswer";
import { requestedColumns } from "./boardColumns";
import { combinedClubs, pairedBox } from "../../lib/gameOrder";
import { groupIdentity, teammateSplit } from "../../lib/groupDisplay";
import {
  amount,
  displayUnit,
  type placement,
  plural,
} from "../../lib/resultDisplay";
import {
  calculationLabel,
  describeScope,
  groupLabels,
  sampleKeys,
} from "../../lib/search";
import { studyTeam } from "../../lib/studyTeams";

// Keep full identities in the accessible drill name and source data.
export function dimensionLabel(r: GameResult, row: ResultRow) {
  const label = groupIdentity(row, r);
  const names =
    r.request.subject === "team"
      ? [row.team_name, ...(row.team_abbrs ?? [])]
      : [row.player_name];
  const prefix = names.find((n) => n && label.startsWith(n + " · "));
  return prefix ? label.slice(prefix.length + 3) : label;
}

export function opponentTable(r: GameResult) {
  const q = r.request,
    team = q.subject === "team";
  const ids = team ? q.team_ids : q.player_ids;
  return (
    r.drill == null &&
    ids?.length === 1 &&
    !q.sequence &&
    !q.rank &&
    sampleKeys(q).join() === (team ? "team,opponent" : "player,opponent") &&
    r.rows.every((row) => (team ? row.team_id : row.player_id) === ids[0])
  );
}

// Use the same identity column in the interactive table and its graphic.
export function groupColumn(q: GameResult["request"], opponents: boolean) {
  const by = sampleKeys(q);
  if (opponents) return { key: "opponent", title: "Opponent" };
  if (teammateSplit(q)) return { key: "presence", title: "Split" };
  const key =
    by.length === 1
      ? by[0]
      : by.length === 2 &&
          by[0] === (q.subject ?? "player") &&
          (by[1] === "month" || by[1] === "season" || by[1] === "game")
        ? by[1]
        : undefined;
  return { key, title: key ? groupLabels[key] : "Group" };
}

export function gameDetails(r: GameResult, row: ResultRow, performance?: Game) {
  const q = r.request;
  const game =
    Array.isArray(row.value) && row.value.length === 1
      ? row.value[0]
      : (performance ?? fixture(row, q));
  const id =
    game?.opponent_team_id ??
    row.group?.opponent ??
    (q.opponent_ids?.length === 1 ? q.opponent_ids[0] : undefined);
  const club = r.identities?.teams.find((t) => t.id === id);
  const opponent =
    game?.opponent_team_abbr ??
    club?.abbr ??
    club?.name ??
    (typeof id === "number" ? studyTeam(id, q) : undefined);
  const { wins, losses } = row.sample;
  const result =
    game?.wl ??
    (wins === 1 && losses === 0
      ? "W"
      : losses === 1 && wins === 0
        ? "L"
        : undefined);
  const clubs = combinedClubs(row, r);
  const sides =
    clubs && pairedBox(r) && Array.isArray(row.value) ? row.value : undefined;
  const first = sides?.find((g) => g.wl === "W"),
    otherSide = sides?.find((g) => g.wl === "L");
  return {
    row,
    clubs: clubs ? row.team_abbrs : undefined,
    score:
      first && otherSide
        ? {
            winner: first.team_abbr,
            loser: otherSide.team_abbr,
            points: first.pts + "–" + otherSide.pts,
            label:
              first.team_abbr +
              " " +
              first.pts +
              " · " +
              otherSide.team_abbr +
              " " +
              otherSide.pts,
          }
        : undefined,
    subject: clubs ?? row.player_name ?? row.team_name,
    opponent: clubs ? undefined : opponent,
    result: clubs ? undefined : result,
  };
}

// Labels describe the dimensions actually returned, including the case
// where there are several players or no valid first-place finding.
export function groupHeading(r: GameResult, identified = false) {
  const q = r.request;
  const by = sampleKeys(q).filter(
    (k) => !identified || k !== (q.subject ?? "player"),
  );
  const dims = by.map((k) => groupLabels[k].toLowerCase()).join(" and ");
  const metric = q.analysis?.rank_by ?? q.analysis?.measures[0];
  const label = metric
    ? catalog[metric].label
    : q.calculation === "record"
      ? "Record"
      : q.calculation === "games"
        ? "Game logs"
        : q.sequence === "runs"
          ? "Streaks"
          : q.sequence === "rolling"
            ? "Rolling " + displayUnit(r)
            : q.calculation === "high" || q.calculation === "low"
              ? calculationLabel(q.calculation, q.period) +
                " · " +
                displayUnit(r)
              : displayUnit(r);
  const byline = dims ? " by " + dims : "";
  const [step] = q.steps;
  if (identified && dims && q.steps.length === 1 && "venue" in step) {
    const venue =
      step.venue === "away"
        ? "Road"
        : step.venue === "home"
          ? "Home"
          : "Neutral-site";
    return venue + " " + (label === "Record" ? "record" : label) + byline;
  }
  return label + byline;
}

// Confidence in a particular rank, tie and membership is independent
// of the completeness of the rest of the field and of the measured value.
export function confirmedFirst(
  e?: Pick<
    RowEvidence,
    | "verified_rank"
    | "verified_tied"
    | "eligibility_complete"
    | "membership_complete"
    | "position_complete"
    | "ties_complete"
  >,
) {
  return (
    e?.verified_rank === 1 &&
    e.verified_tied != null &&
    e.verified_tied >= 1 &&
    e.eligibility_complete &&
    e.membership_complete &&
    e.position_complete === true &&
    e.ties_complete === true
  );
}

export function incompleteRanking(r: GameResult, valid: boolean) {
  const q = r.request;
  if (
    !q.rank ||
    r.offset ||
    r.drill != null ||
    q.analysis?.within?.length ||
    q.period ||
    q.sequence ||
    !r.rows.length ||
    !["total", "average", "rate", "count"].includes(q.calculation) ||
    sampleKeys(q).join() !== (q.subject ?? "player")
  )
    return;
  const sample = q.analysis ? undefined : rankedSample(r);
  const scope =
    (sample?.scope ?? describeScope(q, r.identities)) +
    (sample?.noMinimum ? " · No minimum games set" : "");
  const unconfirmed = {
    kind: "provisional" as const,
    example: undefined,
    scope,
    heading: groupHeading(r),
  };
  const first = r.rows.filter((row) => confirmedFirst(row.evidence));
  // A verified sample can have an unsettled position. Keep the rank
  // interval with the value and never label this row a winner.
  const candidate = r.rows[0],
    proof = candidate.evidence;
  const range = proof?.rank_range;
  const [column] = requestedColumns(r);
  if (!valid || !column || (q.analysis && q.analysis.rank_by !== column.key))
    return unconfirmed;
  if (
    sample &&
    column &&
    !first.length &&
    proof?.verified_rank === 1 &&
    proof.position_complete === false &&
    range?.[0] === 1 &&
    range[1] > 1 &&
    proof.verified_tied === 1 &&
    proof.sample_complete &&
    proof.eligibility_complete &&
    proof.membership_complete &&
    !proof.missing?.length &&
    !proof.uncertain_measures.length &&
    candidate.sample.performances > 0 &&
    Number.isFinite(column.get(candidate))
  )
    return {
      ...unconfirmed,
      example: {
        row: candidate,
        value: column.show(candidate),
        unit: column.title,
        range,
        noun: sample.noun,
      },
    };
  const e = first[0]?.evidence;
  if (
    !e ||
    first.length > e.verified_tied! ||
    first.some((x) => x.evidence!.verified_tied !== e.verified_tied)
  )
    return unconfirmed;
  // A row can be certain first yet have only a lower and upper bound.
  // Do not promote the verified-only value to an exact answer.

  const entries = first.slice(0, 3).map((row) => {
    const proof = row.evidence!;
    const key = q.analysis?.rank_by ?? primaryMeasure(r);
    const uncertain = key && proof.uncertain_measures.includes(key);
    const range = uncertain ? proof.value_ranges[key] : undefined;
    const valid = !(key && proof.missing?.includes(key));
    const possible =
      valid && range && range.every(Number.isFinite) && range[0] <= range[1];
    const precision = q.analysis?.rank_by
      ? catalog[q.analysis.rank_by].precision
      : 3;
    const value = possible
      ? bounds(range, column.fraction ? "fraction" : "number", precision)
      : valid &&
          !uncertain &&
          (proof.sample_complete || q.analysis) &&
          column.get(row) != null
        ? column.show(row)
        : undefined;
    return { row, value, possible };
  });
  const tied = e.verified_tied!;
  return {
    kind: "leader" as const,
    scope,
    noMinimum: sample?.noMinimum,
    heading:
      tied > 1 ? tied + " tied for first · Confirmed" : "First place confirmed",
    entries,
    noun: sample?.noun ?? "game",
    more: tied > Math.min(3, first.length),
    unit: column.title,
  };
}

export function verifiedSubtotal(
  r: GameResult,
  row: ResultRow,
  possible?: boolean,
) {
  const count = row.sample.performances;
  // The low end is not generally a known subtotal. Identify the games behind
  // it only if this player's measure, source value and full list agree.
  const q = r.request;
  const metric = "total_" + q.metric;
  const e = row.evidence;
  return possible &&
    q.calculation === "total" &&
    !q.analysis &&
    (!q.basis || q.basis === "game") &&
    (q.subject ?? "player") === "player" &&
    row.player_id != null &&
    e?.sample_complete === false &&
    e.uncertain_measures.length === 1 &&
    e.uncertain_measures[0] === metric &&
    e.value_ranges[metric]?.[0] === row.value &&
    row.value === row.sample.total &&
    typeof row.value === "number" &&
    Number.isSafeInteger(row.value) &&
    count > 0 &&
    row.game_ids.length === count &&
    new Set(row.game_ids).size === count
    ? amount(row.value) + " confirmed in " + plural(count, "appearance")
    : null;
}

// Reuse the ordinary player or team header only for a single, identified
// result. The ranking plan still owns the proof and any possible range.
export function partialProfile(
  r: GameResult,
  finding: NonNullable<ReturnType<typeof incompleteRanking>>,
) {
  const confirmed = finding.kind === "leader";
  const entry = confirmed
    ? finding.entries.length === 1 &&
      !finding.more && {
        ...finding.entries[0],
        tag: finding.heading,
        noun: finding.noun,
        unit: finding.unit,
      }
    : finding.example && {
        ...finding.example,
        tag:
          "No confirmed leader · Provisional rank " +
          finding.example.range.join("–"),
        possible: false,
      };
  if (!entry || !entry.value) return;
  const { row, value, tag, noun, unit, possible } = entry;
  const count = row.sample.performances;
  const e = row.evidence;
  const subtotal = verifiedSubtotal(r, row, !!possible);
  const sample =
    subtotal ?? plural(count, (e?.sample_complete ? "" : "verified ") + noun);
  return {
    row,
    tag,
    reading: { value, unit, wide: !!possible },
    basis: [
      possible ? "Possible range" + (subtotal ? "\n" : " · ") + sample : sample,
      (r.request.calculation === "average" || !confirmed) &&
        count < 5 &&
        "Small sample",
    ]
      .filter(Boolean)
      .join(" · "),
    coverage: !confirmed
      ? "Rank uncertain."
      : r.rank_complete && r.membership_complete
        ? "Ranks and ties confirmed. Some values may change."
        : "Other ranks may change.",
  };
}

export function groupedFinding(
  r: GameResult,
  identified: boolean,
  rank?: ReturnType<typeof placement>,
) {
  const q = r.request;
  const first = r.rows[0];
  const subject = q.subject ?? "player";
  const who = identified
    ? subject === "team"
      ? first.team_name
      : first.player_name
    : null;
  const by = sampleKeys(q);
  if (r.drill != null || q.period || !r.group_count) return;
  if (
    q.sequence === "runs" &&
    !q.rank &&
    !q.limit &&
    q.calculation === "count"
  ) {
    const latest =
      identified &&
      isComplete(r) &&
      r.rows.every((x) => x.sample.end_date && x.sample.start_date)
        ? r.rows.reduce((a, b) =>
            a.sample.end_date! > b.sample.end_date! ? a : b,
          )
        : undefined;
    return {
      kind: "streaks" as const,
      who,
      scope: describeScope(q, r.identities, identified, false, "streak"),
      count: r.group_count,
      latest,
    };
  }
  if (
    rank &&
    q.rank &&
    !r.offset &&
    rank.position === 1 &&
    rank.certain &&
    rank.tiesCertain &&
    rank.tied === 1 &&
    Number.isFinite(first.value) &&
    by.join() === subject &&
    ((q.sequence === "rolling" && q.width) ||
      (!q.sequence && ["high", "low"].includes(q.calculation)))
  ) {
    return {
      kind: "performance" as const,
      who: subject === "team" ? first.team_name : first.player_name,
      heading:
        q.sequence === "rolling"
          ? (q.rank === "asc" ? "Lowest" : "Highest") +
            " " +
            q.width +
            "-game " +
            calculationLabel(q.calculation).toLowerCase()
          : "Game " + q.calculation + "s by " + subject,
      scope: describeScope(q, r.identities, identified, false, "streak"),
      span: q.sequence === "rolling",
    };
  }
  const dims = by.filter((k) => !identified || k !== subject);
  if (
    q.rank ||
    q.limit ||
    q.sequence ||
    !dims.length ||
    r.group_count < 2 ||
    by.some((k) => k === "game") ||
    !["average", "total", "record", "rate", "count", "wins", "losses"].includes(
      q.calculation,
    ) ||
    (!identified && dims.length === 1 && dims[0] === subject)
  )
    return;
  const points = r.rows.slice(0, 3).map((row) => ({
    row,
    label: who ? dimensionLabel(r, row) : groupIdentity(row, r),
  }));
  const opponents = identified && dims.join() === "opponent";
  const remaining = r.group_count > points.length;
  return {
    kind: "breakdown" as const,
    who,
    points,
    heading: groupHeading(r, identified),
    scope: describeScope(q, r.identities, identified, false, "breakdown"),
    detail: remaining
      ? opponents
        ? "Showing " +
          points.length +
          " of " +
          plural(r.group_count, "opponent")
        : "Sample of results"
      : "",
  };
}

// A game is the row identity here. "GP 1" and a second copy of the
// score add no evidence. Combined points represent both clubs, never two games.
export function gameRows(r: GameResult) {
  const q = r.request;
  if (
    !r.complete ||
    r.drill != null ||
    !q.rank ||
    q.analysis ||
    q.period ||
    q.sequence ||
    !r.rows.length ||
    !sampleKeys(q).some((k) => k === "game")
  )
    return false;
  return r.rows.every(
    (row) =>
      row.group?.game &&
      row.sample.games === 1 &&
      row.sample.start_date &&
      row.sample.start_date === row.sample.end_date &&
      row.evidence?.sample_complete !== false &&
      !row.evidence?.uncertain_measures.length &&
      (row.sample.performances === 1 || !!combinedClubs(row, r)),
  );
}
