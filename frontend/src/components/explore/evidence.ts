import { gameLabel, rankedMatchup, finalScore } from "./logs";
import { dateSpan, shortDate } from "./gameScope";
import { namedMark, observedSample } from "./singleSample";
import { leagueLine } from "./leagueLine";
import { periodBounds } from "./periodBounds";
import { byGame } from "../../lib/gameSeries";
import {
  dimensionLabel,
  opponentTable,
  groupColumn,
  gameRows,
} from "./groupFinding";
import { planGame, type planStudy } from "./presentation";
import {
  timeLabel,
  groupIdentity as identity,
  teammateSplit,
} from "../../lib/groupDisplay";
import { attendanceFor } from "../../lib/missedGames";
import { studyEvidenceTitle } from "./studyStory";
import { shootingRank } from "../../lib/shooting";
import { rowArt } from "./artwork";
import { countSeason, nearTen, seasonRecords } from "./studyRoster";
import { clockBounds, studyMembership } from "./studyRates";
import { studyPrecision } from "./studyPair";
import { featured, studyColumns, studyLabel, studyHeader } from "./studyCard";
import { timing } from "./studyContext";
import type { GameResult, ResultRow, Game } from "../../api/search";
import type {
  SearchResult,
  StudyResult,
  StudyRow,
  Support,
} from "../../api/study";
import catalog from "../../api/statLines.json";
import {
  combinedClubs,
  supportingKeys,
  supportingMetric,
  pairedBox,
} from "../../lib/gameOrder";
import { describeRequest, groups, shownLog } from "../../lib/search";
import { readable, studyTitle } from "../../lib/studies";
import {
  columnLabel,
  rateLabels,
  name,
  format,
  histories,
  outcomeRange,
  bounds,
  possibilities,
} from "../../lib/studyDisplay";
import {
  amount,
  displayUnit,
  gameStat,
  placement,
  valueText,
} from "../../lib/resultDisplay";
import type { Grid } from "./image";

function position(r: StudyRow | ResultRow, game?: GameResult, bounds = false) {
  const e = r.evidence;
  if (
    ("sample" in r && game && !placement(game, r).certain) ||
    e?.position_complete === false
  )
    return e?.rank_range
      ? (bounds ? "Bounds " : "Possible ") + e.rank_range.join("–")
      : "Unresolved";
  const n = e?.verified_rank ?? r.rank;
  if (n == null) return "—";
  return (
    String(n) +
    (e?.ties_complete === false
      ? " · Tie uncertain"
      : (r.tied ?? 0) > 1
        ? "="
        : "")
  );
}
const membership = (row: StudyRow | ResultRow) =>
  row.evidence?.membership_complete === false ? " · Membership uncertain" : "";

function studyGrid(
  data: StudyResult,
  plan?: ReturnType<typeof planStudy>,
): Grid {
  const possible = plan?.story?.possibleGames;
  // One original row, with each enumerated endpoint attached to its
  // reading. These are alternatives, not independently selectable games.
  if (
    possible?.options &&
    !data.support &&
    data.rows.length === 1 &&
    plan?.story?.identity === data.rows[0]
  ) {
    const [row] = data.rows;
    const start = row.values.first_date;
    return {
      columns: [
        { name: "Player", fixed: true },
        { name: "GP", fixed: true },
        {
          name: "Possible " + plan.story.unit + " · last game",
          paired: true,
          featured: true,
          fixed: true,
        },
        ...(typeof start === "string"
          ? [{ name: "First game", date: true }]
          : []),
      ],
      rows: [
        [
          name(row),
          String(row.values.games),
          possible.options
            .map((o) => o.value + " · " + shortDate(o.end))
            .join("\n"),
          ...(typeof start === "string" ? [shortDate(start)] : []),
        ],
      ],
    };
  }
  const milestone = plan?.story?.milestone;
  const sorted = studyColumns(data, milestone);
  const shooting = shootingRank(data);
  const primary = featured(data)[0];
  const precision = studyPrecision(data);
  const alternatives = data.rows.some((r) => r.evidence.outcomes?.length);
  const stage = data.request.stages.find((x) => x.name === data.view);
  const ranked = !!stage?.rank && !milestone;
  const bounds = clockBounds(stage);
  const attendance = attendanceFor(data);
  const season = countSeason(data);
  const heading = (key: string) => {
    if (shooting && key === shooting.key) return studyLabel(data, key);
    const { label, unit } = studyHeader(data, key);
    return [label, unit].filter(Boolean).join(" · ");
  };
  const teams = plan?.story?.teamCount;
  const teamRating = seasonRecords(data);
  const playerRating =
    stage?.kind === "ratings" &&
    stage.player_ids &&
    data.rows.some((r) => typeof r.context.games_played === "number");
  if (data.support) {
    const extra = Array.from(
      new Set(
        data.support.records.flatMap((s) => Object.keys(s.game?.stats || {})),
      ),
    ).filter((k) => !k.endsWith("_min") && !k.endsWith("_max"));
    const ratings = Array.from(
      new Set(
        data.support.records.flatMap((s) =>
          Object.keys(s.rating?.values ?? {}),
        ),
      ),
    );
    const tests = Array.from(
      new Set(
        data.support.records.flatMap((s) =>
          Object.keys(s.context ?? {}).filter((key) => key.startsWith("test_")),
        ),
      ),
    );
    const action = data.support.records.some((s) => s.action);
    const fields = (s: Support) => {
      const g = s.game,
        a = s.action;
      return [
        s.stage,
        g?.game_date || String(s.rating?.context?.as_of_date ?? "—"),
        s.rating
          ? name(s.rating)
          : (g?.player_name || g?.team_abbr || "") +
            " vs " +
            g?.opponent_team_abbr,
        ...(action
          ? [
              a
                ? "Q" + a.period + " · " + a.clock_seconds_remaining + "s"
                : "—",
              a?.action_type || "—",
              a?.passer_name || "—",
            ]
          : []),
        ...tests.map((k) => String(s.context?.[k] ?? "—")),
        ...extra.map((k) => gameStat(k, g?.stats?.[k], g?.stats)),
        ...ratings.map((k) => String(s.rating?.values[k] ?? "—")),
      ];
    };
    return {
      columns: [
        { name: "Step", fixed: true },
        { name: "Date", fixed: true },
        { name: "Record", fixed: true },
        ...(action ? ["Clock", "Action", "Passer"] : []).map((name) => ({
          name,
        })),
        ...tests.map((k) => ({ name: readable(k.slice(5)) })),
        ...extra.map((name) => ({ name })),
        ...ratings.map((name) => ({ name })),
      ],
      rows: data.support.records.map(fields),
    };
  }
  return {
    columns: [
      ...(ranked ? [{ name: "#", fixed: true }] : []),
      {
        name:
          teams || season
            ? "Season"
            : attendance
              ? "Sample"
              : teamRating
                ? "Season · Team"
                : playerRating
                  ? "Season · Player"
                  : milestone ||
                      data.stages
                        .find((s) => s.name === data.view)
                        ?.keys?.join() === "player" ||
                      (stage?.kind === "games" && stage.by?.join() === "player")
                    ? "Player"
                    : "Group",
        fixed: true,
      },
      ...(teams ? [{ name: "Teams", fixed: true }] : []),
      ...(teamRating || playerRating ? [{ name: "GP", fixed: true }] : []),
      ...(teamRating ? [{ name: "W–L", fixed: true }] : []),
      ...sorted.map((k) => ({
        name: heading(k),
        date: data.columns[k].unit === "date",
        featured: k === primary,
        fixed: k === "games",
        rankBy: stage?.rank?.column === k,
      })),
    ],
    rows: data.rows.map((r) => [
      ...(ranked ? [position(r, undefined, bounds)] : []),
      [
        attendance
          ? "Games"
          : milestone
            ? r.labels.player
            : (season ?? name(r)),
        ...timing(data, r),
      ].join(" · ") +
        (r.evidence.membership_complete === false
          ? " · " + studyMembership(r, stage)
          : "") +
        (alternatives && r.evidence.outcomes?.length
          ? " · Possible histories · " + histories(data, r).join(" OR ")
          : ""),
      ...(teams ? [String(teams)] : []),
      ...(teamRating || playerRating
        ? [String(r.context.games_played ?? "—")]
        : []),
      ...(teamRating ? [r.context.wins + "–" + r.context.losses] : []),
      ...sorted.map((k) => {
        const c = data.columns[k];
        const show = (v: number | string | null) =>
          c.unit === "date" && typeof v === "string"
            ? shortDate(v)
            : ((typeof v === "number" && precision?.key === k
                ? precision.labels.get(v)
                : undefined) ??
              (typeof v === "number" ? nearTen(data, k, v) : undefined) ??
              format(v, c.unit, c.precision));
        const basis = rateLabels(r, k)
          ?.map((v) => v ?? "?")
          .join("/");
        const label = r.evidence.uncertain_measures.includes(k)
          ? (possibilities(data, r, k) ?? "No exact value")
          : r.missing.includes(k)
            ? "Missing"
            : r.values[k] == null
              ? "Undefined"
              : show(r.values[k]);
        if (shooting && k === shooting.key)
          return label + "\n" + shooting.inputs(r).basis;
        return label + (basis ? " · " + basis : "");
      }),
    ]),
  };
}
function gameGrid(
  data: GameResult,
  rankedGames?: Game[],
  selection = false,
): Grid {
  const log = shownLog(data);
  const shooting = shootingRank(data);
  if (log) {
    const pair = pairedBox(data);
    const metric = supportingMetric(data);
    const fields = Array.from(
      new Set([
        ...(selection && data.request.calculation === "record"
          ? []
          : supportingKeys(data, log.games)),
        ...log.games.flatMap((g) =>
          Object.keys(g.stats || {}).filter(
            (k) =>
              k.startsWith("diff_") ||
              k.includes("prior_") ||
              k === "matched_test",
          ),
        ),
      ]),
    );
    return {
      columns: [
        { name: "Date", fixed: true },
        { name: pair ? "Team" : "Game", fixed: true },
        {
          name: "Result",
          fixed: true,
          featured: data.request.calculation === "record",
        },
        ...fields.map((k) => ({
          name: gameLabel(k),
          featured: data.request.calculation !== "record" && k === metric,
        })),
      ],
      rows: log.games.map((g: Game) => [
        g.game_date,
        pair
          ? g.team_abbr + " · " + g.venue
          : (selection ? g.team_abbr : g.player_name || g.team_abbr) +
            (g.venue === "away" ? " @ " : " vs ") +
            g.opponent_team_abbr +
            (g.venue === "neutral" ? " (neutral)" : ""),
        !pair &&
        (g.stats?.period
          ? g.stats.final_team_pts != null && g.stats.final_opp_pts != null
          : g.stats?.team_pts != null && g.stats.opp_pts != null)
          ? g.wl + " " + finalScore(g)
          : g.wl,
        ...fields.map((k) =>
          gameStat(
            k,
            g.stats?.[k] ??
              (k === "pts" || k === "ast" || k === "reb" ? g[k] : null),
            g.stats,
          ),
        ),
      ]),
    };
  }
  if (
    data.request.matchup?.kind === "frequency" &&
    data.request.group_by === "team"
  ) {
    return {
      columns: [
        { name: "Team", fixed: true },
        { name: "GP" },
        { name: "W–L" },
        { name: "Win %", featured: true },
      ],
      art: data.rows.map((row) => ({
        ...rowArt(row, data.request),
        team: row.label ?? undefined,
        column: "Team",
        kind: "mark",
      })),
      rows: data.rows.map((row) => [
        identity(row),
        String(row.sample.performances),
        row.sample.wins == null || row.sample.losses == null
          ? "—"
          : row.sample.wins + "–" + row.sample.losses,
        typeof row.value === "number" ? format(row.value, "fraction", 1) : "—",
      ]),
    };
  }
  const ids =
    data.request.matchup?.kind === "matrix"
      ? (data.request.team_ids ?? data.matchup?.members?.map((t) => t.id) ?? [])
      : [];
  const team = (id: number) =>
    data.identities?.teams.find((t) => t.id === id)?.abbr || String(id);
  const q = data.request,
    measures = q.analysis && [
      ...new Set([
        q.analysis.rank_by ?? q.analysis.measures[0],
        ...q.analysis.measures,
      ]),
    ];
  const observed = observedSample(data);
  const interval = periodBounds(data);
  const basis = interval?.attempts
    ? {
        name: "Made / Att",
        value:
          amount(data.rows[0].sample.numerator) +
          " / " +
          interval.attempts.map(amount).join("–"),
      }
    : interval?.total && q.calculation === "average"
      ? {
          name: "Total " + gameLabel(q.metric),
          value: interval.total.map(amount).join("–"),
        }
      : undefined;
  const league = leagueLine(data);
  const split = teammateSplit(q);
  const opponents = opponentTable(data);
  const subject = q.subject === "team" ? q.team_ids : q.player_ids;
  const calendar =
    subject?.length === 1 &&
    data.rows.every(
      (r) => (q.subject === "team" ? r.team_id : r.player_id) === subject[0],
    );
  const group =
    q.sequence === "runs"
      ? "Streak"
      : q.sequence === "rolling"
        ? "Window"
        : league
          ? "League"
          : groupColumn(q, !!opponents);
  const individualGames =
    (!q.basis || q.basis === "game") &&
    data.rows.length > 0 &&
    data.rows.every(
      (r) =>
        r.sample.games === r.sample.performances &&
        r.evidence?.sample_complete !== false,
    );
  const games = individualGames && !q.period;
  const periodGames = individualGames && q.period ? q.period + " games" : "";
  // A game count is already the sample when both quantities are verified
  // to be identical. Preserve separate GP for rates and uncertain counts.
  const countsSample =
    individualGames &&
    data.complete === true &&
    !measures &&
    q.calculation === "count" &&
    (data.unit === "games" ||
      (!!periodGames &&
        (data.unit === "periods" ||
          (q.period === "OT" && data.unit === "overtime games")))) &&
    data.rows.every(
      (r) =>
        !r.evidence?.uncertain_measures.length &&
        r.sample.denominator == null &&
        (r.answer_value === undefined ? r.value : r.answer_value) ===
          r.sample.performances,
    );
  const series = byGame(data);
  const performances = !!series || gameRows(data) || namedMark(data) === "open";
  const showSample = !countsSample && !performances;
  function gameName(r: ResultRow) {
    if (series)
      return [r.sample.start_date, series.opponent(r)]
        .filter(Boolean)
        .join("\n");
    if (league) return league.who;
    if (calendar && group === "Month" && typeof r.group?.month === "string")
      return timeLabel("month", r.group.month);
    if (calendar && group === "Season" && typeof r.group?.season === "string")
      return timeLabel("season", r.group.season);
    const label = identity(r, data);
    if (!performances || group !== "Game") return label;
    const date = r.sample.start_date!;
    const headline = label.endsWith(" · " + date)
      ? label.slice(0, -date.length - 3) + "\n" + date
      : label;
    return [headline, rankedMatchup(r, rankedGames)].filter(Boolean).join("\n");
  }
  const sample =
    split || games
      ? "GP"
      : q.period
        ? periodGames || (q.period === "OT" ? "OT appearances" : "Periods")
        : q.basis === "lineup"
          ? "Lineups"
          : "Sample";
  return {
    art: data.rows.map((r) => ({
      ...rowArt(r, q),
      column: group,
      kind: "mark",
    })),
    columns: [
      ...(q.rank ? [{ name: "#", fixed: true }] : []),
      { name: group, fixed: true, paired: performances && group === "Game" },
      ...(!showSample
        ? []
        : [
            {
              name: observed ? "Confirmed GP" : (league?.sampleLabel ?? sample),
              fixed: true,
            },
          ]),
      ...(measures
        ? measures.map((k) => ({
            name: catalog[k].label,
            metric: catalog[k].metric,
            featured: (q.analysis?.rank_by ?? measures[0]) === k,
            rankBy: q.analysis?.rank_by === k,
          }))
        : [
            {
              name:
                series?.label ??
                (countsSample ? periodGames || "Games" : displayUnit(data)),
              featured: true,
              rankBy: !!q.rank,
            },
          ]),
      ...(series ? [{ name: "Final" }] : []),
      ...(basis ? [{ name: basis.name }] : []),
      ...ids.map((id) => ({ name: team(id) })),
    ],
    rows: data.rows.map((r) => [
      ...(q.rank ? [position(r, data)] : []),
      (r.team_id && ids.length
        ? team(r.team_id)
        : opponents
          ? dimensionLabel(data, r)
          : gameName(r)) +
        (q.sequence && r.sample.start_date && r.sample.end_date
          ? "\n" + dateSpan(r.sample.start_date, r.sample.end_date)
          : "") +
        membership(r),
      ...(!showSample
        ? []
        : [
            String(r.sample.performances) +
              (!observed && r.evidence?.sample_complete === false
                ? " verified"
                : ""),
          ]),
      ...(measures
        ? measures.map((k) => {
            const spec = catalog[k],
              v = r.values?.[k];
            const precision = k === "avg_pts" ? 1 : spec.precision;
            const show = (n: number) => format(n, spec.unit, precision);
            const range = r.evidence?.value_ranges[k];
            const value = r.evidence?.uncertain_measures.includes(k)
              ? range
                ? "Possible " +
                  (observed
                    ? outcomeRange(range, k, spec.unit === "fraction")
                    : bounds(range, spec.unit, precision))
                : "No exact value"
              : v == null
                ? r.missing?.includes(k)
                  ? "Missing"
                  : "Undefined"
                : show(v);
            const basis = r.rate_inputs?.[k]
              ?.map(
                (n, i) =>
                  r.evidence?.rate_ranges?.[k]?.[i]?.join("–") ?? n ?? "?",
              )
              .join("/");
            if (shooting && k === shooting.key)
              return value + "\n" + shooting.inputs(r).basis;
            return value + (basis ? " · " + basis : "");
          })
        : [
            interval
              ? "Within " + interval.label
              : r.evidence?.uncertain_measures.length
                ? Object.entries(r.evidence.value_ranges)
                    .map(
                      ([k, v]) =>
                        (Object.keys(r.evidence!.value_ranges).length === 1
                          ? "Possible"
                          : readable(k)) +
                        " " +
                        (v
                          ? bounds(
                              v,
                              k.endsWith("_pct") ? "fraction" : "number",
                              3,
                            )
                          : "No exact value"),
                    )
                    .join(" · ") || "No exact value"
                : (series ? series.value(r) : valueText(data, r)) +
                  (shooting
                    ? "\n" + shooting.inputs(r).basis
                    : r.sample.denominator != null
                      ? " · " +
                        (r.sample.numerator ?? "?") +
                        "/" +
                        r.sample.denominator
                      : ""),
          ]),
      ...(series
        ? [r.sample.wins === 1 ? "Win" : r.sample.losses === 1 ? "Loss" : "—"]
        : []),
      ...(basis ? [basis.value] : []),
      ...ids.map((id) => {
        const c = data.matchup?.cells?.find(
          (c) => c.team === r.team_id && c.opponent === id,
        );
        return id === r.team_id
          ? "—"
          : !c || c.unknown
            ? "Unknown"
            : !c.wins && !c.losses
              ? "Unplayed"
              : c.wins + "–" + c.losses;
      }),
    ]),
  };
}
export function evidence(
  data: SearchResult,
  playerName?: string,
  plan?: ReturnType<typeof planStudy>,
  rankedGames?: Game[],
) {
  if ("view" in data) {
    const shooting = shootingRank(data);
    const stage = data.request.stages.find((s) => s.name === data.view);
    // This caption already describes the provisional list and its bounds.
    // The original notes and full ranking label still belong to the data files.
    const shortField = plan?.story?.rates;
    const titled =
      shooting ||
      attendanceFor(data) ||
      stage?.rank?.focus_id ||
      (stage?.kind === "ratings" && stage.player_ids);
    return {
      grid: studyGrid(data, plan),
      wording:
        plan?.standalone ?? studyTitle(data.request, data.rows, playerName),
      ...(shortField &&
        plan?.standalone && {
          captionNotes: [
            "Partial coverage",
            "Showing the top " +
              shortField.entries.length +
              " ranks on verified inputs. Ranks, ties or membership may change.",
          ],
        }),
      label:
        (plan?.step ?? (titled ? studyEvidenceTitle(data) : data.view)) +
        (data.order_by
          ? " · Sorted by " +
            columnLabel(data, data.order_by.replace(/^-/, "")) +
            (data.order_by.startsWith("-") ? " ↓" : " ↑")
          : "") +
        (data.support
          ? " · Supporting records"
          : titled || plan
            ? ""
            : " · Groups") +
        (data.support && data.rows[0]?.evidence.outcomes?.length
          ? " · Possible histories · " +
            histories(data, data.rows[0]).join(" OR ")
          : ""),
    };
  }
  const pair = pairedBox(data);
  const finding =
    (data.drill != null ||
      groups(data.request).some(
        (key) => key === "month" || key === "season" || key === "game",
      )) &&
    planGame(data);
  const selected =
    finding && finding.kind === "game" && finding.selected
      ? finding
      : undefined;
  const calendar = finding && finding.kind === "calendar" && finding;
  // Keep the calendar's named subject, ordered conditions and gap labels
  // together even when the user exports just the table. A stat line can
  // contain more measures than the headline, so retain its full definition.
  const simple =
    calendar &&
    calendar.who &&
    !data.request.analysis &&
    ["average", "rate", "record"].includes(data.request.calculation);
  const wording = [
    simple && calendar
      ? [
          calendar.who,
          data.request.calculation === "record" ? "Record" : displayUnit(data),
          calendar.scope,
        ].join(" · ")
      : describeRequest(data.request, data.identities),
    calendar && calendar.detail,
  ]
    .filter(Boolean)
    .join(" · ");
  const label = calendar
    ? calendar.period === "month"
      ? "Monthly results"
      : "Season results"
    : "Result";
  return {
    grid: gameGrid(
      data,
      rankedGames,
      !!finding && finding.kind === "selection",
    ),
    wording:
      finding && finding.kind === "byGame"
        ? [finding.who, finding.label + " by game", finding.scope].join(" · ")
        : finding && finding.kind === "selection"
          ? [
              finding.who,
              finding.heading,
              "detail" in finding ? finding.measure.unit : displayUnit(data),
              finding.scope,
            ].join(" · ")
          : selected
            ? [
                selected.heading,
                pair
                  ? combinedClubs(data.rows[0], data) +
                    " · " +
                    data.rows[0].answer_value +
                    " combined points"
                  : displayUnit(data),
                data.request.rank === "asc" ? "Lowest first" : "Highest first",
                selected.scope,
              ].join(" · ")
            : wording,
    label: shownLog(data)
      ? (pair ? "Team scores" : "Supporting records") +
        (data.display_order ? " · Sorted by " + data.display_order : "")
      : data.request.matchup
        ? "Team matchups"
        : data.display_order
          ? label + " · Sorted by " + data.display_order
          : observedSample(data)
            ? "Stat line"
            : label,
  };
}
