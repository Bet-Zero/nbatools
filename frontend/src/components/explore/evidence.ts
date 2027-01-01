import { stretchColumns } from "./studyContext";
import { annotation } from "../../api/notes";
import { isFraction } from "../../lib/search";
import { sampleTiming, windowNote } from "./studyWindow";
import { matchupAnswer, recordCell, winRate } from "./answerMatchup";
import { inspectionGames } from "./answerInspection";
import { gameLogGrid } from "./logSource";
import { inspectionColumns, logColumns } from "./logColumns";
import { appearanceView, type StudyAppearance } from "./studyGames";
import { columnHeading, cellText, reportedCell } from "./answerMeasures";
import { answerFor, type Answer } from "./answer";
import {
  comparisonTable,
  sameAnswer,
  shotDetail,
  sortTitle,
} from "./answerTable";
import { gameCell, gameLabel, rankedMatchup, finalScore } from "./logs";
import { dateSpan, shortDate } from "./gameScope";
import { dimensionLabel, groupColumn } from "./groupFinding";
import type { planStudy } from "./presentation";
import { evidenceFinding, pageFor } from "./gameFinding";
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
import { studyMembership } from "./studyRates";
import { studyPrecision } from "./studyPair";
import { outputsFor, studyColumns, studyLabel, studyHeader } from "./studyCard";
import { timing } from "./studyContext";
import type { GameResult, ResultRow, Game } from "../../api/search";
import type {
  SearchResult,
  GameStage,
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
import { describeRequest, shownLog, splitPhrase } from "../../lib/search";
import { readable, studyTitle, studyIdentities } from "../../lib/studies";
import {
  rateLabels,
  name,
  format,
  histories,
  outcomeRange,
  bounds,
  possibilities,
  sampleField,
} from "../../lib/studyDisplay";
import {
  amount,
  clockBounds,
  sampleInputs,
  displayUnit,
  gameMembership,
  placement,
  recordFigures,
  valueText,
} from "../../lib/resultDisplay";
import type { Grid, ImageColumn } from "./image";

function position(
  r: StudyRow | ResultRow,
  place?: ReturnType<typeof placement>,
  bounds = false,
) {
  const e = r.evidence;
  if (place?.certain === false || e?.position_complete === false)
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
function studyGrid(
  data: StudyResult,
  plan?: ReturnType<typeof planStudy>,
  a?: Answer,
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
        { name: "Player", identity: true, fixed: true },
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
  const outputs = outputsFor(data, a?.outputs ?? plan?.answer.outputs);
  // Keep the window beside the identity. A second position count can
  // need an entire extra image panel. Structured exports keep every field.
  const window = a?.single?.x.window;
  const stretch = stretchColumns(a);
  const choices = plan?.answer.provisional?.histories;
  const sorted = studyColumns(data, milestone, outputs).filter(
    (k) =>
      !choices?.grouped.has(k) &&
      !(window && k === "slots") &&
      stretch?.available(k) !== false &&
      (!a?.ranking?.game || !sampleField(data, k)),
  );
  const shooting = a ? a.shooting : shootingRank(data);
  const primary = outputs.ordered[0];
  const precision = studyPrecision(data);
  const alternatives = data.rows.some((r) => r.evidence.outcomes?.length);
  const stage = data.request.stages.find((x) => x.name === data.view);
  const ranked = !!stage?.rank && !milestone;
  const bounds = clockBounds(stage);
  const attendance = attendanceFor(data);
  const season = countSeason(data);
  const period = plan?.answer.tally?.period;
  const board = a?.ranking;
  const heading = (key: string) => {
    const counted = stretch?.title(key);
    if (counted) return counted;
    const absent = (a ?? plan?.answer)?.linkedHeadings?.get(key);
    if (absent) return absent;
    const trial = plan?.answer.frequency?.headers.get(key);
    if (trial) return trial;
    if (a?.single && sampleField(data, key)) {
      if (key === "games" && !a.measures.some((m) => m.key === "games"))
        return a.period ? a.period + " games" : "GP";
      if (key === "first_date" || key === "last_date")
        return key === "first_date" ? "First game" : "Last game";
    }
    const requested =
      (board || a?.single) && a.measures.find((c) => c.key === key);
    if (requested) return board?.entry?.titles.get(key) ?? requested.label;
    if (shooting && key === shooting.key) return studyLabel(data, key);
    const { label, unit } = studyHeader(data, key, true, outputs);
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
        plan?.answer.stageLabels?.get(s.stage) ?? readable(s.stage),
        shortDate(g?.game_date || String(s.rating?.context?.as_of_date ?? "—")),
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
        ...extra.map((k) => (g ? gameCell(g, k) : "—")),
        ...ratings.map((k) => String(s.rating?.values[k] ?? "—")),
      ];
    };
    return {
      columns: [
        { name: "Step", fixed: true },
        { name: "Date", fixed: true },
        { name: "Record", identity: true, fixed: true },
        ...(action ? ["Clock", "Action", "Passer"] : []).map((name) => ({
          name,
        })),
        ...tests.map((k) => ({ name: readable(k.slice(5)) })),
        ...extra.map((k) => ({ name: gameLabel(k) })),
        ...ratings.map((k) => ({ name: readable(k) })),
      ],
      rows: data.support.records.map(fields),
    };
  }
  return {
    columns: [
      ...(ranked ? [{ name: "#", fixed: true }] : []),
      {
        name: period
          ? period.title
          : board || a?.single
            ? (board?.entry?.subject ??
              (a.subject === "team" ? "Team" : "Player"))
            : teams || season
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
                        (stage?.kind === "games" &&
                          stage.by?.join() === "player")
                      ? "Player"
                      : "Group",
        fixed: true,
        identity: true,
        paired: !!board?.entry,
      },
      // Keep coupled values together without repeating each date and
      // statistic as an independent range or an extra selectable row.
      ...(choices
        ? [
            {
              name: "Possible samples",
              paired: true,
              fixed: true,
              featured: !choices.unchanged,
            },
          ]
        : []),
      ...(teams ? [{ name: "Teams", identity: true, fixed: true }] : []),
      ...(teamRating || playerRating ? [{ name: "GP", fixed: true }] : []),
      ...(teamRating ? [{ name: "W–L", fixed: true }] : []),
      ...sorted.map(
        (k): ImageColumn => ({
          name: heading(k),
          date: data.columns[k].unit === "date",
          endpoint:
            a?.single?.x.dates && (k === "first_date" || k === "last_date")
              ? k
              : undefined,
          featured:
            k === primary ||
            !!(a?.single && a.measures.some((m) => m.key === k)),
          fixed: k === "games" && !!outputs.games,
          rankBy: stage?.rank?.column === k,
        }),
      ),
    ],
    rows: data.rows.map((r) => [
      ...(ranked
        ? [board?.partial?.mark(r) ?? position(r, undefined, bounds)]
        : []),
      [
        attendance
          ? "Games"
          : milestone
            ? r.labels.player
            : board?.entry
              ? (board.entry.identify(r)?.cell ?? name(r))
              : period
                ? period.label(r)
                : (a?.matched?.label(r) ?? season ?? name(r)),
        ...(choices || stretch
          ? []
          : window
            ? [sampleTiming(window)]
            : timing(data, r)),
      ].join(" · ") +
        (r.evidence.membership_complete === false
          ? " · " + studyMembership(r, stage)
          : "") +
        (!choices && alternatives && r.evidence.outcomes?.length
          ? " · Possible histories · " + histories(data, r).join(" OR ")
          : ""),
      ...(choices ? [choices.lines.join("\nor\n")] : []),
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
                ? precision.label(v)
                : undefined) ??
              (typeof v === "number" ? nearTen(data, k, v) : undefined) ??
              format(v, c.unit, c.precision));
        const partial = plan?.answer.provisional;
        const sample = partial?.forRow(r);
        if (partial?.outcomes && sample && k === "games")
          return "Possible " + sample.gp;
        const reading = (choices || partial?.outcomes) && sample?.readings[k];
        if (reading)
          return (
            (reading.possible ? "Possible " : "") +
            reading.value +
            (reading.inputs ? " · " + reading.inputs : "")
          );
        const known =
          board || a?.matched || a?.frequency || a?.single || a?.outputs?.series
            ? cellText(a, r, k)
            : undefined;
        if (r.values[k] == null && known) return known;
        const basis = rateLabels(r, k)
          ?.map((v) => v ?? "?")
          .join("/");
        const label =
          reportedCell(a, r, k) ??
          (r.evidence.uncertain_measures.includes(k)
            ? (possibilities(data, r, k) ?? "No exact value")
            : r.missing.includes(k)
              ? "Missing"
              : r.values[k] == null
                ? "Undefined"
                : (known ?? show(r.values[k])));
        if (shooting && k === shooting.key)
          return label + "\n" + shooting.inputs(r).basis;
        const attempts = shotDetail(a, r, k);
        if (attempts) return label + "\n" + attempts;
        return label + (basis ? " · " + basis : "");
      }),
    ]),
  };
}
function gameGrid(
  data: GameResult,
  page: ReturnType<typeof pageFor>,
  rankedGames?: Game[],
  selection = false,
  ranking?: Answer,
): Grid {
  const log = shownLog(data);
  const shooting = ranking ? ranking.shooting : shootingRank(data);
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
        { name: pair ? "Team" : "Game", identity: true, fixed: true },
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
        shortDate(g.game_date),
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
        ...fields.map((k) => gameCell(g, k)),
      ]),
    };
  }
  if (
    data.request.matchup?.kind === "frequency" &&
    data.request.group_by === "team"
  ) {
    return {
      columns: [
        { name: "Team", identity: true, fixed: true },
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
  const q = data.request,
    measures = q.analysis && [
      ...new Set([
        q.analysis.rank_by ?? q.analysis.measures[0],
        ...q.analysis.measures,
      ]),
    ];
  const { bounds: interval, observed, opponents } = page;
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
  const league = ranking?.league;
  const split = teammateSplit(q);
  const subject = q.subject === "team" ? q.team_ids : q.player_ids;
  const calendar =
    subject?.length === 1 &&
    data.rows.every(
      (r) => (q.subject === "team" ? r.team_id : r.player_id) === subject[0],
    );
  const entry = ranking?.ranking?.entry;
  const tally = data.drill == null ? page.tally : undefined;
  const axis =
    !tally?.ungrouped &&
    q.sequence !== "runs" &&
    q.sequence !== "rolling" &&
    !league &&
    !entry
      ? groupColumn(q, !!opponents)
      : undefined;
  const group = tally?.ungrouped
    ? "Sample"
    : q.sequence === "runs"
      ? "Streak"
      : q.sequence === "rolling"
        ? "Window"
        : league
          ? "League"
          : (entry?.subject ?? axis?.title ?? "Group");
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
  const performances =
    !!ranking?.ranking?.game || page.singleGames || page.mark === "open";
  // A requested game count carries its own denominator. Keep a verified
  // count beside a range in one cell, never as a second column of totals.
  const gameCount =
    measures?.includes("games") &&
    !q.period &&
    (!q.basis || q.basis === "game") &&
    data.rows.every(
      (r) =>
        r.sample.games === r.sample.performances &&
        r.sample.denominator == null &&
        r.values?.games === r.sample.performances &&
        (r.evidence?.sample_complete !== false ||
          r.evidence.uncertain_measures.includes("games")),
    );
  const showSample = !countsSample && !gameCount && !performances;
  function gameName(r: ResultRow) {
    const item = entry?.identify(r);
    if (item) {
      if (item.kind === "game") {
        const score = rankedMatchup(r, rankedGames);
        const sample = ranking?.locate(r);
        if (score && sample) return [sample.name, item.day, score].join("\n");
      }
      return item.cell;
    }
    if (league) return league.title;
    if (calendar && axis?.key === "month" && typeof r.group?.month === "string")
      return timeLabel("month", r.group.month);
    if (
      calendar &&
      axis?.key === "season" &&
      typeof r.group?.season === "string"
    )
      return timeLabel("season", r.group.season);
    const label = identity(r, data);
    if (!performances || axis?.key !== "game") return label;
    const date = r.sample.start_date!;
    const headline = label.endsWith(" · " + date)
      ? label.slice(0, -date.length - 3) + "\n" + date
      : label;
    return [headline, rankedMatchup(r, rankedGames)].filter(Boolean).join("\n");
  }
  const standing =
    ranking?.ranking &&
    ranking.measures[0]?.basis === "record" &&
    (ranking.ranking.partial ||
      data.rows.every((r) => ranking.locate(r)?.record));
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
      {
        name: group,
        fixed: true,
        identity: true,
        date: axis?.key === "game" || !!ranking?.ranking?.game,
        paired: !!entry || (performances && axis?.key === "game"),
      },
      ...(!showSample
        ? []
        : [
            {
              name: observed
                ? "Confirmed GP"
                : (tally?.sample ?? league?.sampleLabel ?? sample),
              fixed: true,
            },
          ]),
      ...(measures
        ? measures.map((k) => ({
            name:
              entry?.titles.get(k) ??
              (ranking?.single &&
                ranking.measures.find((c) => c.key === k)?.label) ??
              catalog[k].label,
            metric: catalog[k].metric,
            featured: (q.analysis?.rank_by ?? measures[0]) === k,
            rankBy: q.analysis?.rank_by === k,
          }))
        : [
            {
              name:
                tally?.label ??
                entry?.titles.get("primary") ??
                (ranking?.streak ||
                ((ranking?.single || ranking?.ranking || ranking?.focus) &&
                  !countsSample)
                  ? columnHeading(ranking.measures[0])
                  : undefined) ??
                (countsSample ? periodGames || "Games" : displayUnit(data)),
              featured: true,
              rankBy: !!q.rank,
            },
          ]),
      ...(standing ? [{ name: "Win %" }] : []),
      ...(basis ? [{ name: basis.name }] : []),
    ],
    rows: data.rows.map((r) => [
      ...(q.rank
        ? [
            ranking?.ranking?.partial?.mark(r) ??
              position(r, ranking?.standings?.get(r) ?? placement(data, r)),
          ]
        : []),
      ranking?.streak?.names
        ? dateSpan(r.sample.start_date, r.sample.end_date)
        : [
            (opponents ? dimensionLabel(data, r) : gameName(r)) +
              (q.sequence &&
              !entry?.identify(r) &&
              r.sample.start_date &&
              r.sample.end_date
                ? "\n" + dateSpan(r.sample.start_date, r.sample.end_date)
                : ""),
            gameMembership(data, r),
          ]
            .filter(Boolean)
            .join(" · "),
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
            const known = cellText(ranking, r, k);
            if (v == null && known) return known;
            const precision = k === "avg_pts" ? 1 : spec.precision;
            const show = (n: number) => format(n, spec.unit, precision);
            const range = r.evidence?.value_ranges[k];
            const value =
              reportedCell(ranking, r, k) ??
              (r.evidence?.uncertain_measures.includes(k)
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
                  : (known ?? show(v)));
            if (
              gameCount &&
              k === "games" &&
              r.evidence?.uncertain_measures.includes(k)
            )
              return r.sample.performances + " verified\n" + value;
            const inputs = r.rate_inputs?.[k];
            const basis = inputs && sampleInputs(r, k, inputs);
            if (shooting && k === shooting.key)
              return value + "\n" + shooting.inputs(r).basis;
            const attempts = shotDetail(ranking, r, k);
            if (attempts) return value + "\n" + attempts;
            return value + (basis ? " · " + basis : "");
          })
        : [
            (standing
              ? recordFigures(r).line
              : (reportedCell(ranking, r, "primary") ??
                (interval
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
                                  isFraction(k === "primary" ? q.metric : k)
                                    ? "fraction"
                                    : "number",
                                  3,
                                )
                              : "No exact value"),
                        )
                        .join(" · ") || "No exact value"
                    : (cellText(ranking, r, "primary") ??
                      valueText(data, r))))) +
              (shooting
                ? "\n" + shooting.inputs(r).basis
                : (q.calculation === "rate" ||
                      q.matchup?.kind === "frequency") &&
                    r.sample.denominator != null
                  ? " · " +
                    sampleInputs(r, q.metric, [
                      r.sample.numerator,
                      r.sample.denominator,
                    ])
                  : ""),
          ]),
      ...(standing
        ? [ranking!.locate(r)?.record?.percent ?? recordFigures(r).percent]
        : []),
      ...(basis ? [basis.value] : []),
    ]),
  };
}
// Only after one-credit-per-game validation by the parent sample.
// The PNG follows the same requested columns as a visible log. The data
// downloads always retain the original records and stage metadata.
function studyLogGrid(
  stage: GameStage,
  records: Support[],
  fields: string[],
  players = false,
) {
  const games = appearanceView(records as StudyAppearance[], fields)!.map(
    (s) => s.game,
  );
  return gameLogGrid(
    stage,
    games,
    logColumns(undefined, games, fields[0], fields, undefined, false, stage),
    players,
  );
}
function inspectionTable(data: SearchResult, a: Answer) {
  const { inspection, source: r, scope: q } = a;
  if (
    !inspection ||
    !q ||
    data.request !== r.request ||
    data.generation !== a.generation ||
    data.drill !== r.drill ||
    data.cutoff !== r.cutoff
  )
    return;
  const { x, standalone } = inspection;
  const [row] = data.rows;
  if (
    !row ||
    ("keys" in row
      ? !("keys" in x.row) ||
        row.keys !== x.row.keys ||
        row.values !== x.row.values
      : !("sample" in x.row) ||
        row.group !== x.row.group ||
        row.sample !== x.row.sample)
  )
    return;
  const games = inspectionGames(data, a);
  if (!games) return;
  if ("view" in data) {
    if (!("kind" in q) || !data.support) return;
    const { fields } = inspection;
    if (!fields) return;
    return {
      grid: studyLogGrid(q, data.support.records, fields),
      wording: standalone,
      label: "Game log",
    };
  }
  return {
    grid: gameLogGrid(q, games, inspectionColumns(data, games)),
    wording: standalone,
    label: "Game log",
  };
}

export function evidence(
  data: SearchResult,
  playerName?: string,
  plan?: ReturnType<typeof planStudy>,
  rankedGames?: Game[],
  prepared: Answer | undefined = plan?.answer,
) {
  // A study's stage selection belongs to its full study plan. Discard
  // that plan and any borrowed game evidence on a version mismatch.
  const answer = prepared
    ? sameAnswer(data, prepared)
      ? prepared
      : undefined
    : "view" in data
      ? undefined
      : answerFor(data);
  const preparedTable = evidenceTable(
    data,
    answer,
    playerName,
    plan && sameAnswer(data, plan.answer) ? plan : undefined,
    prepared && !answer ? undefined : rankedGames,
  );
  if (answer?.evidenceWarning)
    return {
      ...preparedTable,
      captionNotes: [answer.evidenceWarning],
      label: answer.rankingBy ? "Reported positions" : "Reported sample",
    };
  const ranked = answer?.ranking;
  const table =
    ranked?.game || ranked?.partial?.captionNotes
      ? {
          ...preparedTable,
          ...(ranked.game && { label: "Performances" }),
          ...(ranked.partial?.captionNotes && {
            captionNotes: ranked.partial.captionNotes,
          }),
        }
      : preparedTable;
  const key = "view" in data ? data.order_by?.replace(/^-/, "") : undefined;
  const sorted =
    "view" in data
      ? key &&
        data.order_by &&
        Object.hasOwn(data.columns, key) &&
        sortTitle(data, key, answer) +
          (data.order_by.startsWith("-") ? " ↓" : " ↑")
      : data.display_order;
  // The requested operand order is part of the definition, not a user sort.
  if (
    !("view" in data) &&
    data.request.split_difference &&
    sorted === splitPhrase(data.request)
  )
    return table;
  return sorted
    ? { ...table, label: table.label + " · Sorted by " + sorted }
    : table;
}

function evidenceTable(
  data: SearchResult,
  answer: Answer | undefined,
  playerName?: string,
  plan?: ReturnType<typeof planStudy>,
  rankedGames?: Game[],
) {
  const detail = answer && inspectionTable(data, answer);
  if (detail) return detail;
  const comparison = answer && comparisonTable(data, answer);
  if (comparison) return comparison;
  const planMatches = answer && data.drill == null;
  // Date labels, ordinals, named values and no-attempt markers come
  // from the same credits as the visible table and chart.
  const series = planMatches && answer.series;
  if (
    series &&
    !("support" in data && data.support) &&
    data.rows.every((row) => answer.locate(row))
  ) {
    const final = !("view" in data);
    const embedded = !("view" in data) && data.request.calculation === "games";
    const against =
      !embedded && [...series.credits.values()].some((x) => x.opponent);
    const grid: Grid = {
      columns: [
        {
          name: "Game",
          identity: true,
          fixed: true,
          date: true,
          paired: embedded,
        },
        ...(against ? [{ name: "Opponent", identity: true, fixed: true }] : []),
        ...series.columns.map((f) => ({
          name: f.label,
          featured: true,
          metric: f.metric,
        })),
        ...(final ? [{ name: "Final" }] : []),
      ],
      rows: data.rows.map((row) => {
        const credit = series.credits.get(answer.locate(row)!.drill)!;
        return [
          embedded
            ? [credit.game_date, credit.opponent].filter(Boolean).join("\n")
            : credit.game_date,
          ...(against ? [credit.opponent ?? "—"] : []),
          ...credit.cells.map((cell) =>
            [cell.text, cell.detail].filter(Boolean).join("\n"),
          ),
          ...("sample" in row
            ? [
                row.sample.wins === 1
                  ? "Win"
                  : row.sample.losses === 1
                    ? "Loss"
                    : "—",
              ]
            : []),
        ];
      }),
    };
    return { grid, wording: series.standalone, label: "By game" };
  }
  const single =
    planMatches &&
    (answer.single || answer.focus) &&
    data.rows.length === 1 &&
    answer.locate(data.rows[0]) &&
    !("support" in data && data.support)
      ? (answer.single ?? answer.focus)
      : undefined;
  const point = answer?.selected;
  if (
    point &&
    data.rows.length === 1 &&
    ("view" in data
      ? data.support?.records.length === 1 &&
        data.support.records[0].game === point.game
      : "sample" in data.rows[0] &&
        Array.isArray(data.rows[0].value) &&
        data.rows[0].value.length === 1 &&
        data.rows[0].value[0] === point.game)
  ) {
    const g = point.game;
    const grid: Grid = {
      columns: [
        { name: "Game", identity: true, date: true, fixed: true },
        { name: "Opponent", identity: true, fixed: true },
        { name: "Final", fixed: true },
        ...point.readings.map((f) => ({ name: f.unit, featured: true })),
      ],
      rows: [
        [
          g.game_date,
          g.opponent_team_abbr,
          g.wl + " " + finalScore(g),
          ...point.readings.map((f) =>
            f.makes ? f.value + "\n" + f.makes : f.value,
          ),
        ],
      ],
    };
    return {
      grid,
      wording: point.standalone,
      label: "Game details",
      captionNotes: point.captionNotes,
    };
  }
  const board = planMatches ? answer.ranking : undefined;
  const streak = planMatches ? answer.streak : undefined;
  if ("view" in data) {
    if (data === answer?.source && answer.tally?.emptyScope) {
      // Draw the proven aggregate without inserting a synthetic raw row.
      const grid: Grid = {
        columns: [{ name: answer.tally.who, fixed: true, featured: true }],
        rows: [["0"]],
      };
      return {
        grid,
        wording: answer.tally.emptyScope,
        label: answer.tally.emptyScope,
      };
    }
    const pool = answer?.pool;
    if (data.support && pool && pool.accepts(data, true) && answer?.listing)
      return {
        grid: studyLogGrid(pool.source, data.support.records, pool.fields),
        wording: answer.listing.standalone,
        label: pool.opposing ? "Opponents’ games" : "Games",
      };
    const qualifiers = answer?.tally?.qualifiers;
    const partial = answer?.provisional;
    const source = partial?.source;
    if (data.support && partial && source?.accepts(data)) {
      return {
        grid: studyLogGrid(source.stage, data.support.records, source.fields),
        wording: partial.standalone,
        captionNotes: partial.captionNotes,
        label: source.isExact ? "Game log" : "Available games",
      };
    }
    if (qualifiers && data.support && qualifiers.accepts(data)) {
      const { fields, stage, standalone } = qualifiers;
      return {
        grid: studyLogGrid(stage, data.support.records, fields, true),
        wording: standalone,
        label: "Player appearances",
      };
    }
    const linked = planMatches && (answer.linked ?? answer.bounded);
    if (
      linked &&
      !data.support &&
      data.rows.length === 1 &&
      answer.locate(data.rows[0])
    ) {
      const dense = linked.fields.length > 2;
      const grid: Grid = {
        comparison: true,
        columns: [
          {
            name: linked.axis,
            identity: true,
            fixed: true,
            paired: dense,
            summary: dense ? linked.deltaHeading : undefined,
          },
          { name: "GP", fixed: true },
          ...linked.fields.map((f) => ({
            name: f.unit,
            featured: true,
            summary: dense ? f.cell : undefined,
          })),
          ...(dense
            ? []
            : [
                { name: "First game", date: true },
                { name: "Last game", date: true },
              ]),
        ],
        rows: linked.sides.map((s) => [
          dense ? [s.label, s.dates].join("\n") : s.label,
          String(s.games),
          ...s.readings.map((v) => v.value + (v.detail ? "\n" + v.detail : "")),
          ...(dense ? [] : [s.first, s.last]),
        ]),
      };
      return {
        grid,
        wording: linked.standalone,
        ...(answer.bounded && { captionNotes: answer.bounded.captions }),
        label:
          (linked.fields.length > 1 ? linked.axis : linked.unit) +
          (answer.bounded ? " · Possible ranges" : " comparison"),
      };
    }
    const shooting = planMatches ? answer.shooting : shootingRank(data);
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
      grid: studyGrid(data, plan, answer),
      ...(answer?.tally?.captionNotes &&
        !data.support && {
          captionNotes: answer.tally.captionNotes,
        }),
      wording:
        board?.standalone ??
        single?.standalone ??
        plan?.standalone ??
        studyTitle(data.request, studyIdentities(data), playerName),
      ...((plan?.answer.provisional?.outcomes ||
        plan?.answer.provisional?.histories ||
        plan?.answer.provisional?.source) && {
        captionNotes: plan.answer.provisional.captionNotes,
      }),
      ...(single &&
        "x" in single &&
        single.x.window && {
          captionNotes: data.notes.filter((n) =>
            windowNote(data, n, single.x.window!),
          ),
        }),
      ...(shortField &&
        plan?.standalone && {
          captionNotes: [
            "Partial coverage",
            ...data.notes.filter((n) => {
              const info = annotation(data, n);
              return (
                info?.code === "provisional_rank" &&
                info.key === data.view &&
                info.count === shortField.entries.length
              );
            }),
          ],
        }),
      label:
        (answer?.single && !data.support
          ? "Stat line"
          : board
            ? "Standings"
            : (plan?.step ?? (titled ? studyEvidenceTitle(data) : data.view))) +
        (data.support
          ? " · Supporting records"
          : titled || plan
            ? ""
            : " · Groups") +
        (data.support && data.rows[0]?.evidence.outcomes?.length
          ? " · Possible histories · " +
            (
              plan?.answer.provisional?.histories?.lines ??
              histories(data, data.rows[0])
            ).join(" OR ")
          : ""),
    };
  }
  const page = pageFor(data, answer);
  const meeting = planMatches ? answer.matchup : matchupAnswer(data);
  if (meeting?.matrix) {
    const { team } = meeting;
    // When there are exactly two teams each row is already the full
    // head-to-head record. Preserve the opponent even on a one-row export.
    const ids = meeting.record ? [] : meeting.ids;
    const grid: Grid = {
      columns: [
        { name: "Team", identity: true, fixed: true },
        ...(meeting.record ? [{ name: "Against" }] : []),
        { name: "GP" },
        { name: "W–L", featured: true },
        { name: "Win %" },
        ...ids.map((id) => ({ name: team(id) })),
      ],
      rows: data.rows.map((r) => [
        r.team_id ? team(r.team_id) : "Unknown",
        ...(meeting.record
          ? [team(meeting.ids.find((id) => id !== r.team_id)!)]
          : []),
        String(r.sample.performances),
        meeting.teamRecord(r),
        winRate(r.value),
        ...ids.map((id) =>
          id === r.team_id
            ? "—"
            : recordCell(
                data.matchup?.cells?.find(
                  (c) => c.team === r.team_id && c.opponent === id,
                ),
              ),
        ),
      ]),
    };
    return { grid, wording: meeting.scope, label: "Head-to-head records" };
  }
  if (meeting)
    return {
      grid: gameGrid(data, page),
      wording: meeting.scope,
      label: meeting.title,
    };
  const pair = pairedBox(data);
  const finding = evidenceFinding(data, answer);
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
      page,
      rankedGames,
      !!finding && finding.kind === "selection",
      answer,
    ),
    wording:
      answer?.league?.standalone ??
      (single
        ? single.standalone
        : streak
          ? streak.standalone
          : board
            ? board.standalone
            : finding && finding.kind === "selection"
              ? [
                  finding.who,
                  finding.heading,
                  displayUnit(data),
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
                    data.request.rank === "asc"
                      ? "Lowest first"
                      : "Highest first",
                    selected.scope,
                  ].join(" · ")
                : wording),
    ...(answer?.pregame && { captionNotes: answer.pregame.captionNotes }),
    label: streak?.names
      ? "Streaks"
      : shownLog(data)
        ? pair
          ? "Team scores"
          : "Supporting records"
        : data.request.matchup
          ? "Team matchups"
          : !data.display_order && page.observed
            ? "Stat line"
            : label,
  };
}
