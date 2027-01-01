import { warningNotes, displayNote } from "./answerNotes";
import {
  metricLabels,
  type Metric,
  type GameResult,
  type ResultRow,
} from "../../api/search";
import { dateSpan } from "../../lib/displayDates";
import { amount, basketballNumber, plural } from "../../lib/resultDisplay";
import {
  teamName,
  teamEntry,
  rankedScope,
  matchupStat,
  matchupSide,
} from "../../lib/search";

const credit = (stat: string) =>
  stat === "fg3m"
    ? "made threes"
    : (metricLabels[stat as Metric]?.toLowerCase() ?? matchupStat(stat));
const count = (n?: number | null) =>
  n != null && Number.isSafeInteger(n) && n >= 0;
export const winRate = (n: unknown) =>
  typeof n === "number" && n >= 0 && n <= 1 ? basketballNumber(n, true) : "—";
type Cell = NonNullable<NonNullable<GameResult["matchup"]>["cells"]>[number];
export function recordCell(c?: Cell) {
  if (!c || c.unknown || !count(c.wins) || !count(c.losses)) return "Unknown";
  return !c.wins && !c.losses ? "Unplayed" : c.wins + "–" + c.losses;
}

// A matrix counts each meeting once, but supplies a row for each team.
// The reciprocal cells, unlike a paged row list, cover both directions.
function meeting(ids: number[], cells: Cell[], n: number, complete: boolean) {
  if (!complete || n === 0 || ids.length !== 2 || ids[0] === ids[1]) return;
  const [a, b] = ids.map((id) =>
    cells.filter(
      (c) => c.team === id && c.opponent === ids.find((other) => other !== id),
    ),
  );
  if (a.length !== 1 || b.length !== 1) return;
  const [x] = a,
    [y] = b;
  if (
    x.unknown !== 0 ||
    y.unknown !== 0 ||
    !count(x.wins) ||
    !count(x.losses) ||
    x.wins + x.losses !== n ||
    x.wins !== y.losses ||
    x.losses !== y.wins
  )
    return;
  return x;
}
export function matchupAnswer(r: GameResult) {
  const q = r.request,
    m = q.matchup,
    info = r.matchup;
  if (!m || !info || r.drill != null) return;
  const matrix = m.kind === "matrix",
    frequency = !matrix ? m : undefined;
  const ids = matrix
    ? (m.pair ?? q.team_ids ?? info.members?.map((t) => t.id) ?? [])
    : [];
  const names = r.identities;
  const team = (id: number) => teamName(names, id);
  const club = (id: number) => teamEntry(names, id);
  const sample = info.eligible,
    complete = !!r.complete && !info.unresolved;
  const season =
    [q.season, q.end_season]
      .filter(Boolean)
      .map((x) => x!.replace("-", "–"))
      .join(" through ") +
    " " +
    q.season_type.toLowerCase();
  const time = [
    dateSpan(q.start_date, q.end_date),
    q.game_ids && plural(q.game_ids.length, "selected game"),
  ]
    .filter(Boolean)
    .join(" · ");
  const all = frequency?.denominator === "all";
  const byTeam = !!frequency && q.group_by === "team";
  const pair = matrix && ids.length === 2 && (!m.ranking || !!m.pair);
  const rule =
    matrix && m.ranking ? rankedScope(m.ranking, q.end_date) : undefined;
  const opponents = ids.map(team).join(pair ? " vs " : " · ");
  const threes =
    frequency?.stat === "fg3m" && !frequency.lose && !frequency.also_more;
  const side = frequency ? matchupSide(frequency, credit) : "";
  const subject =
    frequency && q.team_ids?.length === 1 ? team(q.team_ids[0]) : undefined;
  const mark = subject ? club(q.team_ids![0]) : pair ? club(ids[0]) : undefined;
  const clause = threes
    ? "made " + matchupSide(frequency, () => "threes")
    : "had " + side;
  const title = pair
    ? ids.map((id) => club(id)?.name || team(id)).join(" vs ")
    : matrix
      ? "Head-to-head records"
      : all
        ? "Share of all games"
        : subject
          ? subject + " win rate"
          : byTeam
            ? "Combined win rate"
            : "Win rate";
  const record = pair
    ? meeting(ids, info.cells ?? [], sample, complete)
    : undefined;
  const rateKnown =
    sample > 0 &&
    count(info.successes) &&
    info.successes! <= sample &&
    r.matched?.average === info.successes! / sample;
  const value = matrix
    ? !sample
      ? complete
        ? "No meetings"
        : "No verified meetings"
      : record
        ? recordCell(record)
        : plural(sample, complete ? "game" : "verified game")
    : !sample
      ? complete
        ? "No eligible games"
        : "No verified eligible games"
      : rateKnown
        ? winRate(r.matched.average)
        : "Rate unconfirmed";
  const band = frequency?.band && credit(frequency.band);
  const caption = matrix
    ? [rule, (!rule || pair) && opponents].filter(Boolean).join(" · ")
    : [
        (subject || (!all ? "Team" : "Winner")) + " with " + side,
        all
          ? "All games"
          : byTeam
            ? "Qualifying games by team"
            : "Qualifying games",
        band && "By " + band + " margin",
      ]
        .filter(Boolean)
        .join(" · ");
  const delta =
    band &&
    "Δ = " +
      band +
      " for " +
      (all ? "the winner" : "the qualifying team") +
      " minus its opponent.";
  const detail =
    frequency &&
    [
      count(info.ties) &&
        amount(info.ties) + " tied on " + matchupStat(frequency.stat) + ".",
      all ? "Ties count as misses." : "Ties are excluded.",
      !all &&
        info.excluded !== info.ties &&
        count(info.excluded) &&
        amount(info.excluded) + " excluded in all.",
      !all && plural(info.finals, "completed game") + " in scope.",
      delta,
    ]
      .filter(Boolean)
      .join(" ");
  const rowName = (row: ResultRow) =>
    row.team_id && (!byTeam || !row.label)
      ? team(row.team_id)
      : (row.label ?? "");
  const rows = r.rows ?? [];
  const points = rows.map((row) => {
    const s = row.sample,
      n = s.performances,
      k = s.numerator ?? s.wins;
    const value =
      typeof row.value === "number" && n > 0 && k != null && row.value === k / n
        ? row.value
        : null;
    return {
      label: rowName(row),
      value,
      text: winRate(value),
      count: n
        ? all
          ? amount(k) + "/" + amount(n) + " matches"
          : plural(n, "game")
        : "No games",
    };
  });
  const axis = band
    ? (all ? "Share" : "Win rate") + " by " + band + " margin"
    : matrix
      ? "Head-to-head win rate"
      : "Win rate by team";
  const chart =
    complete &&
    (!pair || !!record) &&
    points.filter((p) => p.value != null).length >= 2
      ? {
          axis,
          caption: [
            band
              ? (subject || (all ? "Winner" : "Team")) + " with " + side
              : caption,
            season,
            time,
            delta,
          ]
            .filter(Boolean)
            .join(" · "),
          points,
          range:
            r.offset || r.has_more
              ? "Rows " +
                (r.offset + 1) +
                "–" +
                (r.offset + points.length) +
                " of " +
                r.group_count
              : undefined,
        }
      : undefined;
  const teaser = frequency
    ? subject
      ? subject + " won"
      : all
        ? "The winner " + clause + " in"
        : "The team that " + clause + " won"
    : "";
  return {
    matrix,
    notices: warningNotes(r).map((n) => displayNote(n, r)),
    rowName,
    context: rateKnown
      ? [
          amount(info.successes) + (all ? " matched" : " won"),
          amount(sample - info.successes!) + (all ? " missed" : " lost"),
        ].join(" · ")
      : undefined,
    rate: rateKnown ? r.matched.average : undefined,
    rateKnown,
    teamRecord: (row: ResultRow) =>
      row.sample.performances &&
      row.sample.wins != null &&
      row.sample.losses != null
        ? row.sample.wins + "–" + row.sample.losses
        : "—",
    ids,
    rule,
    byTeam,
    team,
    subject,
    mark,
    band,
    time,
    all,
    season,
    sample,
    complete,
    pair,
    record,
    title,
    value,
    caption,
    clause,
    detail,
    teaser,
    chart,
    opponents,
    empty: !sample,
    sampleText: rateKnown
      ? amount(info.successes) + " of " + plural(sample, "game")
      : undefined,
    scope: [
      caption,
      season,
      time,
      !complete && "Partial coverage · verified games only",
      detail,
    ]
      .filter(Boolean)
      .join(" · "),
    evidence: (row: ResultRow) =>
      row.sample.performances ?? row.sample.denominator ?? 0,
  };
}
export type MatchupPlan = NonNullable<ReturnType<typeof matchupAnswer>>;
