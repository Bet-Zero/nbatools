import { tagged } from "../../api/notes";
import { sharedArt } from "./artwork";
import { validDate } from "../../lib/displayDates";
import { gameEnding } from "./rankEvent";
import { matchupStat } from "../../lib/search";
import { selectedPerformance } from "./rankOrder";
import { teamFieldLine } from "./teamField";
import { scoreField, fullScore } from "../../lib/scoreField";
import { inGroup } from "./appearance";
import type { ColumnId, Metric } from "../../api/search";
import type { TableOrder } from "../../lib/groupDisplay";
import {
  datedFields,
  gameOpponent,
  readCredit,
  shotDetail,
} from "../../lib/datedCredits";
import { gameValue } from "../../lib/gameOrder";
import { matchupResult } from "./logs";
import { matchesClub } from "../../lib/artworkEras";
import { artSeason } from "../../lib/artwork";
import { sameGames, embeddedGames } from "./singleSample";
import { shot, nouns } from "./linePhrase";
import type { Facts } from "./answer";
import { byGame, studySeries, gameCredit } from "../../lib/gameSeries";
import {
  amount,
  displayUnit,
  gameStat,
  plural,
  basketballNumber,
} from "../../lib/resultDisplay";
import { qualifications, scopeParts } from "./answerScope";
import { aggregate, attempts, pooled } from "./groupSample";
import { boxCount } from "./linePhrase";
import {
  shortDate,
  periodPhrase,
  dateCondition,
  describeSample,
  clubName,
} from "./gameScope";

type Credit = {
  drill: number;
  game_id: string;
  opponent?: string;
  cells: ReturnType<typeof readCredit>[];
  game_date: string;
  raw: number | null;
  text: string;
  numerator?: number | null;
  denominator?: number | null;
};

type Example = Pick<
  Credit,
  "game_date" | "text" | "denominator" | "numerator" | "opponent"
>;
function examples(points: Example[], singleSeason: boolean, shooting: boolean) {
  return points.map(({ game_date, text, denominator, numerator, opponent }) => {
    const date = shortDate(game_date);
    return {
      value: text,
      unit: [
        (singleSeason ? date.replace(/, \d{4}$/, "") : date).replaceAll(
          " ",
          "\u00a0",
        ),
        opponent,
      ]
        .filter(Boolean)
        .join(" · "),
      makes: shooting
        ? denominator
          ? numerator + "/" + denominator
          : "No attempts"
        : undefined,
    };
  });
}

function datedHeading(label: string, len: number, n: number, first = false) {
  return (
    label + (len && n > len ? (first ? " · First " : " · Latest ") + len : "")
  );
}

// A request for an individual box credit by game can return one row
// containing the newest credits or a dated row per game. Both tell the
// same story. Points is also the default for an unqualified game log,
// so keep the general PTS/REB/AST overview when those cannot be distinguished.
export function logSeries(a: Facts) {
  const {
    source: r,
    rows: [x],
  } = a;
  const { request: q } = r;
  if (
    "view" in r ||
    !("metric" in q) ||
    a.purpose !== "list" ||
    a.period ||
    !a.complete ||
    !a.whole ||
    a.rows.length !== 1 ||
    !x.certain ||
    !("sample" in x.row) ||
    q.metric === "pts" ||
    q.metric === "minutes" ||
    q.metric !== a.measures[0]?.metric
  )
    return;
  const { sample } = x.row;
  const total = sample.total;
  const games = embeddedGames(r, x.row);
  const metric = q.metric;
  if (
    !games ||
    total == null ||
    !boxCount(metric, total) ||
    sample.totals?.[metric] !== total ||
    sample.average !== total / sample.performances ||
    sample.performances !== x.games ||
    games.length < Math.min(3, x.games)
  )
    return;
  const points: Example[] = [];
  let subtotal = 0;
  for (const g of games) {
    const v = gameValue(g, metric),
      s = g.stats;
    if (
      typeof v !== "number" ||
      v < 0 ||
      !Number.isSafeInteger(v) ||
      (s &&
        (metric + "_min" in s ||
          metric + "_max" in s ||
          (metric in s && s[metric] !== v))) ||
      !validDate(g.game_date) ||
      points.at(-1)?.game_date === g.game_date ||
      (q.team_ids?.length && !q.team_ids.includes(g.team_id)) ||
      (q.opponent_ids?.length && !q.opponent_ids.includes(g.opponent_team_id))
    )
      return;
    subtotal += v;
    points.push({ game_date: g.game_date, text: gameStat(metric, v) });
  }
  if (subtotal > total || (points.length === x.games && subtotal !== total))
    return;
  const recent = points.slice(0, 3);
  const label = matchupStat(metric) + " by game";
  return {
    label,
    heading: datedHeading(label, recent.length, x.games),
    readings: examples(
      recent,
      !q.end_season || q.end_season === q.season,
      false,
    ),
  };
}

export function seriesAnswer(a: Facts, order: TableOrder) {
  const { scope: q, source: r, rows, period } = a;
  if (
    a.purpose !== "breakdown" ||
    !q ||
    !a.complete ||
    r.drill != null ||
    !a.uniqueDrills ||
    !rows.length ||
    period === "quarters" ||
    period === "halves"
  )
    return;
  const series = order.study ?? order.game;
  if (!series) return;
  const { line, clock } = series;
  const {
    metric,
    calculation,
    key,
    shooting,
    label: unit,
  } = line?.fields[0] ?? series;
  const columns = line?.fields ?? [
    { key: key ?? "value", metric, shooting, label: unit, unit: series.unit },
  ];
  const primary = columns[0];
  const points: Credit[] = rows.map(({ row, dates, groups, drill }) => {
    const sample = "sample" in row ? row.sample : undefined;
    const raw =
      "sample" in row
        ? gameCredit(row, metric, calculation === "games")
        : undefined;
    const value = typeof raw === "number" ? raw : null;
    const cells = line
      ? line.fields.map((f) => readCredit(row, f))
      : [
          {
            raw: value,
            text: gameStat(metric, value),
            numerator: sample?.numerator,
            denominator: sample?.denominator,
            detail: shooting
              ? sample?.denominator
                ? sample.numerator + "/" + sample.denominator
                : "No attempts"
              : undefined,
          },
        ];
    return {
      drill,
      game_id: String(groups.game),
      game_date: dates![0],
      opponent:
        "sample" in row && "opponent" in series
          ? series.opponent(row)
          : gameOpponent(
              groups.opponent,
              q,
              "keys" in row ? row.labels.opponent : undefined,
            ),
      cells,
      ...cells[0],
    };
  });
  const credits = new Map(points.map((p) => [p.drill, p]));
  const who = rows[0].name,
    team = a.subject === "team",
    n = r.group_count,
    label = unit + " by game",
    singleSeason = !q.end_season || q.end_season === q.season;
  const art =
    a.groupIdentity ??
    (a.team ? sharedArt(rows) : { person: rows[0].art.person });
  const scope = describeSample(
    { ...q, steps: a.steps, period },
    who,
    n,
    {
      identities: a.identities,
      notes: r.notes,
      note_info: r.note_info,
    },
    clock,
  );
  const simple =
    scope &&
    !scope.career &&
    !q.game_ids?.length &&
    !scope.before.stats.length &&
    (!scope.limit ||
      (!period &&
        ((!scope.filtered && scope.limit === n) || scope.selection))) &&
    !(team && scope.opponent);
  const shorter = clock && clock.size > n;
  const detail = (
    simple
      ? [
          ...scopeParts(a, "season"),
          scope.selection,
          ...qualifications(a),
          ...a.unresolved,
        ].filter(Boolean)
      : scopeParts(a, shorter ? "shortWindow" : "all")
  ).join(" · ");
  const sample = simple
    ? [scope.games, dateCondition(q)].filter(Boolean).join(" ")
    : plural(n, "qualifying game");
  const caption = sample
    .replace(/^(his|their) /, "")
    .replace(/^./, (c) => c.toUpperCase());
  const scopeText = caption + " · " + detail;
  const ascending = clock?.mode === "first";
  const stats = columns.map((c) => c.label).join(" · ");
  const chronological = [...points].sort(
    (x, y) => (ascending ? 1 : -1) * x.game_date.localeCompare(y.game_date),
  );
  const example = a.whole ? chronological[0] : points[0];
  const subject = team ? clubName(who).replace(/^the /, "The ") : who;
  const part = periodPhrase(period);
  const lineAverage =
    a.whole &&
    columns.length > 1 &&
    line &&
    line.fields.length <= 3 &&
    line.fields.every((f) => f.calculation === "average" && nouns[f.metric])
      ? new Intl.ListFormat("en-US").format(
          line.fields.map(
            (f, i) =>
              basketballNumber(
                points.reduce((total, x) => total + x.cells[i].raw!, 0) / n,
              ) +
              " " +
              nouns[f.metric],
          ),
        )
      : undefined;
  const multi =
    columns.length > 1
      ? {
          heading: [
            a.whole ? (ascending ? "First game" : "Latest game") : "Example",
            shortDate(example.game_date),
            example.opponent,
          ]
            .filter(Boolean)
            .join(" · "),
          readings: columns.map((f, i) => ({
            value: example.cells[i].text,
            unit: f.label,
            makes: example.cells[i].detail,
          })),
          sentence: lineAverage
            ? subject +
              " averaged " +
              lineAverage +
              part +
              (part ? " across " : " in ") +
              sample +
              "."
            : undefined,
          detail,
        }
      : undefined;
  const summaryScope = {
    multi,
    notices: shorter
      ? a.notices.filter((x) => !tagged(r, x, "short_window"))
      : a.notices,
    columns,
    ascending,
    who,
    label,
    art,
    unit,
    metric,
    credits,
    creditFor(row: Facts["rows"][number]["row"]) {
      const original = a.locate(row);
      return original && credits.get(original.drill);
    },
    detail: scopeText,
    standalone: [who, stats + " by game", scopeText].join(" · "),
  };
  const count = shooting ? 2 : 3;
  // Supply examples on thin pages without implying they are the latest or
  // that the displayed subset establishes a whole-season aggregate.
  const preview = a.whole
    ? []
    : examples(points.slice(0, count), singleSeason, shooting);
  const totals =
    "view" in r || (line && key !== series.key)
      ? a.whole
        ? pooled(points, metric, shooting)
        : undefined
      : r.qualified;
  if (!totals) return { ...summaryScope, preview, summary: undefined };
  const credit = calculation === "games" && boxCount(metric, totals.total);
  const { total, numerator, denominator } = totals;
  const overall = credit
    ? {
        value: amount(total),
        unit: primary.unit + " total",
        phrase: credit.verb + credit.figure,
        basis: undefined,
      }
    : shooting && denominator === 0 && numerator === 0
      ? {
          value: "—",
          unit: primary.unit,
          basis: "No attempts",
          phrase: " attempted no " + attempts(metric),
        }
      : aggregate(
          { metric, calculation, subject: a.subject },
          shooting
            ? primary.unit
            : "view" in r
              ? a.measures[0].label
              : displayUnit(r),
          totals,
        );
  if (!overall) return;
  const recent = a.whole ? chronological.slice(0, count) : [];
  const noAttempts =
    shooting &&
    recent.length > 0 &&
    recent.every((row) => row.denominator === 0);
  const latest = noAttempts ? [] : recent;
  const summary = {
    kind: "byGame" as const,
    who,
    summary:
      noAttempts && denominator
        ? {
            ...overall,
            unit: "overall",
            basis:
              numerator +
              " of " +
              denominator +
              (ascending
                ? " · No attempts in the first "
                : " · No attempts in the latest ") +
              plural(recent.length, "game"),
          }
        : overall,
    rateBasis:
      shooting && denominator && latest.length > 1
        ? "Overall · " +
          overall.value +
          " (" +
          numerator +
          "/" +
          denominator +
          ")"
        : undefined,
    label: unit,
    total:
      !shooting && calculation === "average" && total != null
        ? amount(total) + " " + primary.unit + " total"
        : undefined,
    sentence:
      subject +
      overall.phrase +
      part +
      (part || shooting ? " across " : " in ") +
      sample +
      ".",
    detail,
    scope: scopeText,
    heading: datedHeading(label, latest.length, n, ascending),
    examples: examples(latest, singleSeason, shooting),
  };
  return { ...summaryScope, preview, summary };
}

function rankedCredits(a: Facts) {
  const [c] = a.measures;
  if (!c || c.derived || c.outcome || c.perMinutes) return;
  const line =
    c.key !== "primary"
      ? datedFields(
          a.measures.map((m) => m.key),
          a.period,
        )
      : undefined;
  if (
    c.key !== "primary" &&
    !line &&
    !(
      a.measures.length === 1 &&
      c.basis === "total" &&
      (scoreField(c.metric) || c.metric === "minutes")
    )
  )
    return;
  const v = a.rows[0].values[c.key];
  if (v.uncertain || v.raw == null) return;
  if (line && line.fields[0]?.key !== c.key) return;
  const shooting = c.basis === "fraction";
  if (shooting && !["fg_pct", "fg3_pct", "ft_pct"].includes(c.metric)) return;
  const metric = c.metric as Metric;
  return {
    line,
    metric,
    shooting,
    key: c.key,
    label: [
      !fullScore(metric) && a.period,
      scoreField(metric) ?? (shooting ? c.label : matchupStat(metric)),
    ]
      .filter(Boolean)
      .join(" "),
  };
}

// A selected date may use the club from its one verified appearance.
// That club never flows back to a season, a leaderboard or another date.
export function selectedDate(a: Facts) {
  const {
    source: r,
    scope: q,
    rows: [x],
    period,
  } = a;
  if (
    !q ||
    r.drill == null ||
    (a.purpose !== "breakdown" && a.purpose !== "ranking") ||
    !x ||
    period === "quarters" ||
    period === "halves"
  )
    return;
  const ranked = a.purpose === "ranking" ? selectedPerformance(a) : undefined;
  // A ranked selection has its own proof of identity, precise credit
  // and eligibility even when a different game can change its place.
  if (!ranked && (!a.complete || !x.certain)) return;
  const series =
    a.purpose === "ranking"
      ? ranked && rankedCredits(a)
      : "view" in r
        ? studySeries(r, true)
        : byGame(r, true);
  if (!series) return;
  const {
    metric: stat,
    shooting,
    key,
    label,
  } = series.line?.fields[0] ?? series;
  const { row } = x;
  const games =
    "sample" in row && Array.isArray(row.value) ? row.value : undefined;
  const record = "view" in r ? r.support?.records[0] : undefined;
  const g = record?.game ?? games?.[0];
  if (
    !g ||
    !g.opponent_team_abbr ||
    (ranked && !inGroup(g, period, x.groups)) ||
    (x.groups.opponent != null && x.groups.opponent !== g.opponent_team_id) ||
    (series.line && !series.line.valid(row, g)) ||
    g.game_id !== x.groups.game ||
    g.game_date !== x.dates?.[0] ||
    (g.stats?.period ?? null) !== (period ?? null)
  )
    return;
  if ("view" in r) {
    const year = g.stats?.season;
    if (
      !record ||
      !record.game ||
      record.stage !== r.view ||
      record.links?.length ||
      record.rating ||
      record.action ||
      typeof year !== "string" ||
      year < q.season ||
      year > (q.end_season ?? q.season) ||
      (a.subject === "player"
        ? g.player_id !== x.id || g.player_name !== x.name
        : g.team_id !== x.id || g.player_id != null)
    )
      return;
  } else if (
    !games ||
    !("sample" in row) ||
    !sameGames(r, row, row.game_ids, games)
  )
    return;
  const [numerator, denominator] =
    "sample" in row && !series.line
      ? [row.sample.numerator, row.sample.denominator]
      : (row.rate_inputs?.[key as ColumnId] ?? []);
  const pair = stat.replace(/_pct$/, "");
  const total = "sample" in row ? row.sample.totals?.[stat] : row.values[key!];
  if (
    shooting
      ? g.stats?.[pair + "m"] !== numerator ||
        g.stats?.[pair + "a"] !== denominator
      : gameValue(g, stat) !== total
  )
    return;
  const raw = shooting
    ? denominator
      ? numerator! / denominator
      : null
    : total;
  if (ranked && x.values[a.measures[0].key].raw !== raw) return;
  const value = gameStat(stat, raw);
  const box = boxCount(stat, typeof total === "number" ? total : null);
  const phrase = shooting
    ? denominator
      ? " shot " + value + " " + shot[stat]
      : " attempted no " + attempts(stat)
    : stat === "pts" && total === 0
      ? " went scoreless"
      : box
        ? box.verb + box.figure
        : stat === "minutes"
          ? " played " + value + " minutes"
          : undefined;
  const who = x.name,
    subject =
      a.subject === "team" ? clubName(who).replace(/^the /, "The ") : who;
  const part = periodPhrase(period);
  const score =
    ranked &&
    teamFieldLine(
      a.measures[0],
      subject,
      a.subject === "team",
      { raw: x.values[a.measures[0].key].raw, text: value },
      period,
      1,
    );
  if (!phrase && !score) return;
  const detail = [...scopeParts(a, "datedGame"), ranked?.detail]
    .filter(Boolean)
    .join(" · ");
  const art = matchesClub(g.team_id, g.team_abbr)
    ? {
        ...x.art,
        team: g.team_abbr,
        teamId: g.team_id,
        season: artSeason(q, g.stats?.season),
      }
    : x.art;
  const heading = [ranked?.heading, shortDate(g.game_date)]
    .filter(Boolean)
    .join(" · ");
  const measure = {
    value,
    unit: label,
    basis: [
      shooting && shotDetail(numerator, denominator, " of "),
      "Final · " + matchupResult(g),
    ]
      .filter(Boolean)
      .join(" · "),
  };
  const readings = series.line?.fields.map((f) => {
    const cell = readCredit(row, f);
    return { value: cell.text, unit: f.label, makes: cell.detail };
  }) ?? [
    {
      value,
      unit: label,
      makes: shooting ? shotDetail(numerator, denominator) : undefined,
    },
  ];
  return {
    readings,
    kind: "selection" as const,
    who,
    art,
    heading,
    scope: detail,
    detail,
    sentence:
      (score ? score.start + " " + score.emphasis : subject + phrase + part) +
      (ranked && !period
        ? gameEnding(shortDate(g.game_date), g.opponent_team_abbr, g.wl)
        : "") +
      ".",
    credits: ranked?.credits,
    notices: [
      ranked?.warning,
      ...a.notices.filter((n) => !ranked?.captionNotes?.includes(n)),
    ].filter((n): n is string => !!n),
    captionNotes: ranked?.captionNotes,
    measure,
    game: g,
    games,
    metric: stat,
    standalone: [
      who,
      heading,
      ...readings.map((f) => f.value + " " + f.unit),
      measure.basis,
      detail,
      ranked?.warning,
    ]
      .filter(Boolean)
      .join(" · "),
  };
}
