import { primaryMeasure } from "../../../lib/statLines";
import { sampleClubs } from "../../../lib/artworkEras";
import { elapsedMinutes, sampleInputs } from "../../../lib/resultDisplay";
import { warningNotes, displayNote, entrants } from "../../explore/answerNotes";
import { consistentOpening } from "../../explore/rankIntent";
import { columnHeading } from "../../explore/answerMeasures";
import { tagged, annotation } from "../../../api/notes";
import { gameContext } from "../../../lib/gameContext";
import { inspectionColumns } from "../../explore/logColumns";
import GameHint from "../../explore/GameHint";
import AnswerHeadline from "../../explore/AnswerHeadline";
import { cellText } from "../../explore/answerMeasures";
import type { RowControls } from "../../explore/useSampleEvidence";
import { answerFor, type Answer } from "../../explore/answer";
import type { ReactNode } from "react";
import PeriodValues from "../../explore/PeriodValues";
import GroupPreview from "../../explore/GroupPreview";
import { groupIdentity as identity } from "../../../lib/groupDisplay";
import { sortableColumns, type Sorting } from "./sortableColumns";
import { countData } from "../../../lib/collection";
import { cutoffNote, rankAnswer } from "../../explore/rankAnswer";
import { rowArt, sampleTeam } from "../../explore/artwork";
import { HeroArt } from "../../explore/Art";
import {
  groupHeading,
  groupColumn,
  dimensionLabel,
  partialProfile,
} from "../../explore/groupFinding";
import { shortDate, dateSpan } from "../../explore/gameScope";
import SingleHero from "../../explore/SingleHero";
import PeriodHeadline from "../../explore/PeriodHeadline";
import { creditWarning } from "../../explore/periodBounds";
import { exclusionNote, namedMark } from "../../explore/singleSample";
import { gameLabel, rankedMatchup } from "../../explore/logs";
import { findingStory } from "../../explore/findingStory";
import { cardText } from "../../explore/cardText";
import {
  evidenceFinding,
  type planGame,
  withPerformance,
} from "../../explore/gameFinding";
import { featured } from "../../explore/presentation";
import catalog from "../../../api/statLines.json";
import type { ColumnId } from "../../../api/search";
import {
  metricLabels,
  sequences,
  type GameResult,
  type Game,
  type ResultRow,
  type Sample,
  type SearchPage,
} from "../../../api/search";
import { Button } from "../../../design-system";
import {
  describeScope,
  calculationLabel,
  calculationLabels,
  postseason,
  groupLabels,
  metricLabel,
  groups,
  independent,
  rates,
  percentages,
  winContext,
  shownLog,
  rateBasis,
  ratings,
} from "../../../lib/search";
import {
  amount,
  plural,
  recordFigures,
  valueText,
  placement,
  gameMembership,
  displayUnit,
} from "../../../lib/resultDisplay";
import { format as formatValue } from "../../../lib/studyDisplay";
import { pairedBox } from "../../../lib/gameOrder";
import SupportingGames from "./SupportingGames";
import ResultActions from "../../ResultActions";
import RawJsonToggle from "../../RawJsonToggle";
import ResultHero from "../primitives/ResultHero";
import ResultShell from "../primitives/ResultShell";
import ResultTable, { type ResultTableColumn } from "../primitives/ResultTable";
import styles from "./GameAnswer.module.css";

function playerTeams(row: ResultRow) {
  const clubs = sampleClubs(row);
  if (!row.player_id || row.team_id || !clubs.length) return null;
  return <small className={styles.teams}>{clubs.join(" · ")}</small>;
}
function dateRange(sample: Sample) {
  if (!sample.start_date || !sample.end_date) return "";
  return sample.start_date === sample.end_date
    ? sample.start_date
    : sample.start_date + " to " + sample.end_date;
}
function datedSpan({ start_date: a, end_date: b }: Sample) {
  if (!a || !b) return null;
  return (
    <>
      <time dateTime={a}>{shortDate(a)}</time>
      {a !== b && (
        <>
          {" "}
          to <time dateTime={b}>{shortDate(b)}</time>
        </>
      )}
    </>
  );
}
function rowNoun(result: GameResult, sample: Sample) {
  if (result.request.period === "OT") return "overtime game";
  if (result.request.period) return "period";
  if (sample.games == null || sample.games === sample.performances)
    return "game";
  return result.request.subject === "team" ? "team game" : "performance";
}
function basisText(result: GameResult, row: ResultRow) {
  return sampleInputs(
    row,
    result.request.metric,
    [row.sample.numerator, row.sample.denominator],
    " / ",
  );
}
function totalText(result: GameResult, row: ResultRow) {
  const key = "total_" + result.request.metric;
  const range = row.evidence?.value_ranges[key];
  if (range && row.evidence?.uncertain_measures.includes(key))
    return (
      (row.evidence.missing?.includes(key) ? "Within " : "Possible ") +
      range.map(amount).join("–")
    );
  return row.sample.total == null
    ? ""
    : amount(row.sample.total) +
        (row.evidence?.sample_complete === false && !range ? " verified" : "");
}
function sampleText(result: GameResult, sample: Sample, row?: ResultRow) {
  const { metric, calculation, basis } = result.request;
  const total = row
    ? totalText(result, row)
    : sample.total == null
      ? ""
      : amount(sample.total);
  if (basis === "lineup")
    return (
      "Five players · " + amount(sample.totals?.minutes) + " lineup minutes"
    );
  return [
    basis === "clutch" &&
      sample.totals?.clutch_events != null &&
      plural(sample.totals.clutch_events, "credited action"),
    basis === "on_off" && amount(sample.totals?.minutes) + " minutes",
    plural(sample.performances, rowNoun(result, sample)),
    calculation !== "record" &&
      sample.wins != null &&
      sample.losses != null &&
      (sample.wins + sample.losses === sample.performances ||
        calculation === "games") &&
      (calculation === "games" || sample.players > 1) &&
      amount(sample.wins) + "–" + amount(sample.losses) + " W–L",
    !total ||
    independent.has(calculation) ||
    (calculation === "average" && gameContext(metric)?.additive === false) ||
    basis === "on_off"
      ? ""
      : total + " " + metricLabel(metric, result.request.period).toLowerCase(),
    row &&
    (row.evidence?.rate_ranges?.[metric] ||
      (row.evidence?.sample_complete === false &&
        sample.denominator != null &&
        (calculation === "rate" || calculation === "average")))
      ? basisText(result, row)
      : (calculation !== "average" && calculation !== "rate") ||
          sample.numerator == null ||
          sample.denominator == null
        ? ""
        : amount(sample.numerator) +
          "/" +
          amount(sample.denominator) +
          (sample.denominator ? "" : " · rate undefined"),
    dateRange(sample),
  ]
    .filter(Boolean)
    .join(" · ");
}

function counts(result: GameResult, sample: Sample, qualifier = false) {
  if (result.request.basis === "lineup")
    return [
      plural(sample.performances, "lineup"),
      plural(sample.players, "player"),
      plural(sample.teams ?? 0, "team"),
    ].join(" · ");
  if (result.request.basis === "on_off")
    return [
      plural(sample.players, "player"),
      plural(sample.games ?? 0, "matched game"),
    ].join(" · ");
  const { request, group_count } = result;
  const franchises =
    qualifier &&
    request.subject === "team" &&
    request.season_type === "Playoffs" &&
    (request.calculation === "appearances" ||
      postseason.has(request.calculation));
  const population = request.subject === "team" ? sample.teams : sample.players;
  return [
    franchises && plural(group_count, "franchise"),
    population != null &&
      (franchises
        ? plural(population, "team") + " with games"
        : plural(
            population,
            qualifier ? "qualifier" : (request.subject ?? "player"),
          )),
    result.request.subject !== "team" &&
      plural(sample.performances, "performance"),
    sample.team_games != null && plural(sample.team_games, "team game"),
    sample.games != null && plural(sample.games, "NBA game"),
  ]
    .filter(Boolean)
    .join(" · ");
}

function headlineValue(result: GameResult, named: ResultRow, card = false) {
  const { request } = result;
  const unit = displayUnit(result);
  const rate =
    percentages.has(request.metric) && !independent.has(request.calculation);
  const rating =
    ratings.has(request.metric) && !independent.has(request.calculation);
  const value =
    card &&
    request.metric === "pts" &&
    request.calculation === "average" &&
    typeof named.value === "number" &&
    !named.evidence?.uncertain_measures.length
      ? named.value.toFixed(1)
      : valueText(result, named);
  const countUnit =
    value === "1"
      ? unit
          .replace(
            /(game|period|performance|player|season|run|win|title|appearance|minute)s\b/,
            "$1",
          )
          .replace(/\blosses\b/, "loss")
      : unit;
  const label = rating
    ? metricLabels[request.metric]
    : rate
      ? value.endsWith("%")
        ? unit.replace("%", winContext.has(request.metric) ? "rate" : "").trim()
        : unit
      : countUnit.replaceAll("_", " ");
  return (
    <strong className={styles.measure}>
      {value}{" "}
      {label.includes(" ") ? (
        <span className={styles.unit}>{label}</span>
      ) : (
        label
      )}
    </strong>
  );
}

function pairTitle(result: GameResult, card: boolean) {
  const { request, rows, group_count, drill } = result;
  const court = request.basis === "on_off";
  const by = groups(request);
  const subject = request.subject ?? "player";
  if (
    drill != null ||
    (!court && !request.split_by_player) ||
    group_count !== 2 ||
    rows.length !== 2 ||
    by.length !== 1 ||
    by[0] !== subject ||
    (court && request.calculation === "games")
  )
    return null;
  const field = court ? "presence_state" : "presence";
  const yes = court ? "on" : "with";
  const no = court ? "off" : "without";
  const present = rows.find((row) => row.group?.[field] === yes);
  const absent = rows.find((row) => row.group?.[field] === no);
  const id = subject === "team" ? "team_id" : "player_id";
  if (!present || !absent || !present[id] || present[id] !== absent[id])
    return null;
  const player = subject === "player";
  const showSize =
    request.calculation !== "games" && request.calculation !== "count";
  return (
    <>
      <span className={styles.name}>
        {player ? present.player_name : present.team_name}
        {player &&
          present.team_abbrs?.join() === absent.team_abbrs?.join() &&
          playerTeams(present)}
      </span>
      {court || request.calculation === "record" ? (
        <>
          <strong className={styles.measure}>
            {valueText(result, present)}
          </strong>{" "}
          {yes}
          {" · "}
          <strong className={styles.measure}>
            {valueText(result, absent)}
          </strong>{" "}
          {no}
          {court && (
            <span className={styles.detail}>
              {metricLabels[request.metric]} · {displayUnit(result)}
            </span>
          )}
        </>
      ) : (
        <span className={styles.comparison}>
          {[present, absent].map((row) => (
            <span key={row.group?.presence}>
              <span className={styles.detail}>
                {row === present ? "With" : "Without"}
                {showSize && " · " + plural(row.sample.performances, "game")}
              </span>
              {headlineValue(result, row, card)}
            </span>
          ))}
        </span>
      )}
    </>
  );
}

function measureNote(row: ResultRow, key?: string) {
  const evidence = row.evidence;
  if (!key || !evidence?.uncertain_measures.includes(key)) return null;
  const range = evidence.value_ranges[key];
  const spec = catalog[key as ColumnId];
  const format = (x: number) =>
    spec?.unit === "fraction"
      ? (100 * x).toFixed(spec.precision) + "%"
      : x.toFixed(
          key === "primary" && Number.isInteger(x)
            ? 0
            : key === "avg_pts"
              ? 1
              : (spec?.precision ?? 2),
        );
  const distinct = range && format(range[0]) !== format(range[1]);
  return (
    <small className={styles.uncertain}>
      {distinct
        ? (evidence.missing?.includes(key) ? "Within " : "Possible ") +
          format(range[0]) +
          "–" +
          format(range[1])
        : "May change"}
    </small>
  );
}

function valueNote(result: GameResult, row: ResultRow) {
  const key = primaryMeasure(result);
  if (
    key &&
    row.evidence?.uncertain_measures.includes(key) &&
    result.request.calculation === "record"
  )
    return <small className={styles.uncertain}>Record may change</small>;
  return measureNote(row, key);
}

function membershipNote(result: GameResult, row: ResultRow) {
  const note = gameMembership(result, row);
  return note ? <small className={styles.uncertain}>{note}</small> : null;
}

function lineValue(row: ResultRow, key: ColumnId, answer?: Answer) {
  const v = row.values?.[key],
    spec = catalog[key],
    basis = row.rate_inputs?.[key],
    uncertain = row.evidence?.uncertain_measures.includes(key);
  const reading = answer?.provisional?.forRow(row)?.readings[key];
  const display =
    v == null
      ? row.missing?.includes(key)
        ? "Missing"
        : (cellText(answer, row, key) ?? "Undefined")
      : (cellText(answer, row, key) ??
        formatValue(v, spec.unit, spec.precision));
  return (
    <>
      {uncertain && v != null && "Verified "}
      {display}
      {reading?.possible ? (
        <small className={styles.uncertain}>Possible {reading.value}</small>
      ) : (
        measureNote(row, key)
      )}
      {reading?.inputs ? (
        <small className={styles.detail}>{reading.inputs}</small>
      ) : (
        v != null &&
        basis && (
          <small className={styles.detail}>
            {sampleInputs(row, key, basis)}
          </small>
        )
      )}
    </>
  );
}

function positionText(
  result: GameResult,
  row: ResultRow,
  answer?: Answer,
  stacked = false,
) {
  const { position, tied, certain, tiesCertain } =
    answer?.standings?.get(row) ?? placement(result, row);
  const range = row.evidence?.rank_range;
  if (position == null && range)
    return (
      <small className={styles.uncertain}>
        Possible rank {range.join("–")}
      </small>
    );
  if (position == null)
    return row.evidence?.position_complete === false ? "Unresolved" : "—";
  return (
    <>
      {position}
      {!certain && (
        <small className={styles.uncertain}>
          Provisional{range && " · " + range.join("–")}
        </small>
      )}
      {certain && !tiesCertain && (
        <small className={styles.uncertain}>Tie uncertain</small>
      )}
      {tied > 1 && (
        <small className={styles.detail}>
          {stacked ? " " : " · "}
          {tied} tied{!tiesCertain && " on verified games"}
        </small>
      )}
    </>
  );
}

function coverageText(result: GameResult) {
  if (result.rank_complete === true)
    return "Rankings confirmed. Some values may change.";
  if (result.membership_complete && result.rank_complete === false)
    return "Membership confirmed. Positions or ties may change.";
  if (result.request.analysis?.top && result.membership_complete === false)
    return "The top " + result.request.analysis.top + " can change.";
  if (result.rank_complete === false)
    return "Check the provisional positions and ties.";
  if (!result.request.rank && result.membership_complete)
    return "Membership confirmed. Some values may change.";
  if (!result.request.rank && result.membership_complete === false)
    return "The qualifying groups may change.";
  return "Confirmed matches only. Rankings and totals may change.";
}

function sampleCount(row: ResultRow) {
  return (
    <>
      {amount(row.sample.performances)}
      {row.evidence?.sample_complete === false && (
        <small className={styles.detail}>Verified</small>
      )}
    </>
  );
}

function title(result: GameResult, card = false) {
  const { rows, matched, qualified, request, drill, group_count, complete } =
    result;
  const unit = displayUnit(result);
  if (request.analysis) {
    if (drill != null && rows[0]) return identity(rows[0], result);
    if (
      !group_count &&
      result.qualified_group_count &&
      request.analysis.top &&
      complete !== false
    )
      return "No defined values to rank";
    if (!group_count && request.analysis.top && complete === false)
      return "No confirmed positions";
    if (!group_count)
      return complete === false
        ? "No confirmed qualifiers"
        : "No qualifying stat lines";
    return groupHeading(result);
  }
  const named =
    drill != null || group_count === 1
      ? rows[0]
      : complete === false
        ? undefined
        : rows.find((row) => row.rank === 1);
  // Playoff history can include a franchise with no games and a measured
  // drought or an explicit zero. Use those answers whenever they exist.
  if (matched.performances === 0 && !group_count) {
    if (result.context_only) return "No verified roster dates";
    if (complete === false) return "No confirmed matches";
    if (
      result.excluded &&
      request.metric === "pregame_pct" &&
      !independent.has(request.calculation)
    )
      return "No defined pregame win percentage";
    if (request.basis === "lineup") return "0 matching lineups";
    if (request.basis === "clutch")
      return "0 matching rows with credited clutch actions";
    if (request.period === "OT") return "0 matching overtime games";
    if (request.period) return "0 matching periods";
    return request.subject === "team"
      ? "0 matching team games"
      : "0 matching performances";
  }
  if (group_count === 0) {
    if (complete === false) return "No confirmed qualifiers";
    if (request.sequence === "current")
      return "No current streak meets the minimum";
    if (request.sequence === "rolling")
      return "No complete window in this sample";
    if (qualified.performances > 0 && percentages.has(request.metric))
      return "No defined rate in this sample";
    return "No matches met the minimum";
  }
  const pair = pairTitle(result, card);
  if (pair) return pair;
  if (
    !named &&
    qualified.players === 1 &&
    request.group_by === "player_venue"
  ) {
    return (
      <>
        Venue splits · {unit}
        <span className={styles.detail}>{sampleText(result, qualified)}</span>
      </>
    );
  }
  if (!named) return groupHeading(result);
  return (
    <>
      <span className={styles.name}>
        {identity(named, drill != null ? result : undefined)}
        {playerTeams(named)}
        {request.sequence && " · " + sequences[request.sequence]}
        {request.calculation === "drought" && " · " + calculationLabels.drought}
      </span>
      {headlineValue(result, named, card)}
      {valueNote(result, named)}
      {membershipNote(result, named)}
      {named.rank != null && (complete !== false || named.evidence) && (
        <span className={styles.rank}>
          {placement(result, named).certain ? " Rank " : " Verified order "}
          {positionText(result, named)}
        </span>
      )}
      <span className={styles.detail}>
        {sampleText(result, named.sample, named)}
      </span>
      {named.sample.totals &&
        (!request.basis || request.basis === "game") &&
        request.subject !== "team" &&
        (drill != null ||
          (group_count === 1 &&
            request.player_ids?.length === 1 &&
            !percentages.has(request.metric))) && (
          <span className={styles.detail}>
            Totals · {amount(named.sample.totals.pts)} PTS ·{" "}
            {amount(named.sample.totals.reb)} REB ·{" "}
            {amount(named.sample.totals.ast)} AST
          </span>
        )}
    </>
  );
}

interface Props {
  sampleControls?: RowControls;
  answer?: Answer;
  hideTable?: boolean;
  rankedGames?: Game[];
  scrollOwner?: object;
  selection?: GameResult;
  tableTools?: ReactNode;
  headerTools?: ReactNode;
  highlight?: number;
  sorting?: Sorting;
  tools?: (definition: ReactNode) => ReactNode;
  result: GameResult;
  onOpen: (page: SearchPage) => void;
  onPage: (page: SearchPage) => void;
  onBack?: () => void;
}

export default function GameAnswer({
  result,
  hideTable,
  rankedGames,
  scrollOwner,
  sampleControls,
  answer,
  tableTools,
  headerTools,
  selection,
  sorting,
  highlight,
  onOpen,
  onPage,
  onBack,
  tools,
}: Props) {
  const {
    request,
    qualified,
    matched,
    generation,
    rows,
    drill,
    offset,
    page_size,
    has_more,
    complete,
    excluded,
  } = result;
  const unit = displayUnit(result);
  const log = shownLog(result);
  const opened = log?.group;
  const games = log?.games;
  const { metric, calculation, subject } = request;
  const winRates =
    answer?.rankingBy?.winning &&
    calculation === "record" &&
    (answer.ranking?.partial ||
      (answer.validRecords && rows.every((x) => answer.locate(x)?.record)));
  const lineup = request.basis === "lineup";
  const onOff = request.basis === "on_off";
  const rating = ratings.has(metric) && !independent.has(calculation);
  const count = games ? games.length : rows.length;
  const by = groups(request);
  const layout = tools
    ? answer?.source === result
      ? answer
      : answerFor(result)
    : undefined;
  const proof = layout?.gameSamples;
  const opponents =
    tools && (answer?.field?.key === "opponent" || proof?.opponents);
  const bounded = proof?.bounds;
  const observed = proof?.observed;
  const mark =
    tools && selection && selection !== result
      ? namedMark(selection)
      : proof?.mark;
  const league = layout?.league;
  const entry = !opened ? answer?.ranking?.entry : undefined;
  const grouped = sampleControls || answer?.field || answer?.listing;
  const planned = grouped || answer?.provisional || answer?.ranking;
  const summary = answer?.lists && answer.measures[0]?.metric !== "games";
  const primaryKey = summary ? "sample_average" : "value";
  const tally = opened ? undefined : proof?.tally;
  const group = tally?.ungrouped
    ? "Sample"
    : league
      ? "League"
      : (entry?.subject ??
        answer?.listing?.splits?.caption ??
        answer?.field?.caption ??
        answer?.splitLabels?.caption ??
        groupColumn(request, !!opponents).title);
  const series = layout?.series;
  const opponent = (r: ResultRow) => series?.creditFor(r)?.opponent;
  const singleGames =
    (!opened && (!!answer?.ranking?.game || answer?.onePerformance)) ||
    !!series ||
    (!opened && !!mark) ||
    !!proof?.singleGames;
  function rowLabel(row: ResultRow) {
    const credit = entry?.identify(row);
    if (credit)
      return (
        <>
          {credit.name}
          <small className={styles.teams}>
            {credit.kind === "game" ? (
              <>
                <time dateTime={credit.day}>{credit.date}</time>
                {credit.status && " · " + credit.status}
                {credit.attributesLine && " · " + credit.attributesLine}
              </>
            ) : (
              cardText(credit.when)
            )}
          </small>
        </>
      );
    if (league) return league.title;
    if (
      opponents ||
      (tools &&
        !request.rank &&
        by.length === 2 &&
        by[0] === (subject ?? "player") &&
        (by[1] === "month" || by[1] === "season") &&
        (subject === "team"
          ? request.team_ids?.length === 1 &&
            request.team_ids[0] === row.team_id
          : request.player_ids?.length === 1 &&
            request.player_ids[0] === row.player_id))
    )
      return dimensionLabel(result, row);
    const label = identity(row, result),
      date = row.sample.start_date;
    if (series && date)
      return (
        <>
          <time dateTime={date}>{shortDate(date)}</time>
          {opponent(row) && (
            <small className={styles.gameDetail}>{opponent(row)}</small>
          )}
        </>
      );
    const detail = rankedMatchup(row, rankedGames);
    if (detail && date)
      return (
        <>
          <time dateTime={date}>{shortDate(date)}</time>
          <small className={styles.gameDetail}>{cardText(detail)}</small>
        </>
      );
    if (
      tools &&
      row.group?.game &&
      date &&
      date === row.sample.end_date &&
      label.endsWith(" · " + date)
    ) {
      return (
        <>
          {label.slice(0, -date.length - 3)}{" "}
          <time dateTime={date}>{singleGames ? shortDate(date) : date}</time>
          {singleGames && row.sample.performances === 1 && (
            <small className={styles.teams}>
              {[
                row.player_id && sampleClubs(row).join(" · "),
                row.sample.wins === 1
                  ? "Win"
                  : row.sample.losses === 1
                    ? "Loss"
                    : "",
              ]
                .filter(Boolean)
                .join(" · ")}
            </small>
          )}
        </>
      );
    }
    return label;
  }
  const ranked =
    request.rank && (complete !== false || rows.some((r) => r.evidence));
  const playerRank =
    tools &&
    subject === "player" &&
    request.rank &&
    answer?.ranking &&
    !answer.ranking.game &&
    !rankedGames;
  const columns: ResultTableColumn<ResultRow>[] = [];
  const control = (row: ResultRow, i: number) =>
    sampleControls?.[row.drill_index ?? offset + i];
  if (request.rank)
    columns.push({
      key: "rank",
      header: ranked ? "Rank" : "Verified order",
      minWidth: "0",
      cellClassName: tools ? styles.placement : undefined,
      render: (row) =>
        mark === "open" && result.group_count > 1 ? (
          <>
            {(answer?.standings?.get(row) ?? placement(result, row)).position}
            <small className={styles.uncertain}>
              {result.group_count}+ tied
            </small>
          </>
        ) : (
          positionText(result, row, answer, !!tools)
        ),
    });
  columns.push({
    key: "name",
    rowHeader: !!tools,
    headerClassName: tools ? styles.identity : undefined,
    cellClassName: tools ? styles.identity : undefined,
    header: series ? "Date" : answer?.streak?.names ? "Streak dates" : group,
    minWidth: rankedGames
      ? "min(8.5rem, 48vw)"
      : tools
        ? answer?.ranking?.game
          ? "min(6rem, 43vw)"
          : playerRank
            ? "min(8.125rem,40vw)"
            : request.rank && complete === false
              ? "min(6rem,30vw)"
              : sampleControls
                ? "min(6rem, 29vw)"
                : "min(7rem, 35vw)"
        : "7rem",
    nowrap: false,
    render: (row, i) =>
      lineup || !row.sample.performances ? (
        identity(row, result)
      ) : (
        <button
          type="button"
          className={styles.player}
          ref={control(row, i)?.anchor}
          aria-expanded={control(row, i)?.open}
          aria-controls={control(row, i)?.id}
          onClick={(e) =>
            control(row, i)
              ? control(row, i)!.toggle(e.currentTarget)
              : onOpen({
                  request,
                  generation,
                  drill: row.drill_index ?? offset + i,
                })
          }
          aria-label={
            "View games for " +
            (answer?.field
              ? answer.field.joint
                ? answer.field.names.get(row.drill_index ?? offset + i)
                : identity(row, result)
              : (entry?.identify(row)?.label ??
                control(row, i)?.label ??
                answer?.listing?.splits?.names.get(
                  row.drill_index ?? offset + i,
                ) ??
                league?.title ??
                identity(row, result))) +
            (series && opponent(row) ? " " + opponent(row) : "") +
            (request.sequence && !entry?.identify(row) && !answer?.streak?.names
              ? " " + dateRange(row.sample)
              : "") +
            (rankedGames ? " " + (rankedMatchup(row, rankedGames) ?? "") : "")
          }
        >
          {entry
            ? rowLabel(row)
            : (control(row, i)?.label ??
              answer?.listing?.splits?.names.get(
                row.drill_index ?? offset + i,
              ) ??
              answer?.field?.names.get(row.drill_index ?? offset + i) ??
              rowLabel(row))}
          {bounded && (
            <small className={styles.detail}>
              View {plural(row.sample.performances, "game")}
            </small>
          )}
          {!singleGames &&
            !answer?.streak?.names &&
            (!opponents || (row.team_abbrs?.length ?? 0) > 1) &&
            playerTeams(row)}
          {membershipNote(result, row)}
          {request.sequence &&
            !entry?.identify(row) &&
            !answer?.streak?.names && (
              <small className={styles.detail}>{dateRange(row.sample)}</small>
            )}
        </button>
      ),
  });
  if (series) {
    for (const [index, c] of series.columns.entries()) {
      columns.push({
        key: c.key,
        header: c.label,
        minWidth: "0",
        numeric: true,
        render: (row) => {
          const cell = series.creditFor(row)?.cells[index];
          return cell ? (
            <>
              {cell.text}
              {cell.detail && (
                <small className={styles.detail}>{cell.detail}</small>
              )}
            </>
          ) : (
            "—"
          );
        },
      });
    }
  } else if (request.analysis) {
    const line = request.analysis;
    if (!answer?.ranking?.game && !line.measures.includes("games"))
      columns.push({
        key: "performances",
        header: answer?.countLabel ?? "GP",
        minWidth: "0",
        numeric: true,
        render: sampleCount,
      });
    for (const k of line.measures) {
      const spec = catalog[k];
      columns.push({
        key: k,
        header:
          entry?.titles.get(k) ??
          answer?.observed?.title(k) ??
          (planned && answer?.measures.find((m) => m.key === k)?.label) ??
          (spec.unit === "fraction" ? spec.label : spec.unit),
        minWidth: "0",
        numeric: true,
        render: (r) => lineValue(r, k, planned ? answer : undefined),
      });
    }
  } else {
    if ((lineup || onOff) && metric !== "minutes")
      columns.push({
        key: "minutes",
        header: "MIN",
        minWidth: "0",
        numeric: true,
        render: (row) => amount(row.sample.totals?.minutes),
      });
    if (
      !singleGames &&
      !lineup &&
      calculation !== "count" &&
      (calculation !== "games" || summary)
    )
      columns.push({
        key: "performances",
        header:
          answer?.countLabel ??
          tally?.sample ??
          (request.period
            ? request.period === "OT"
              ? "OT GP"
              : answer?.comparisonText
                ? "GP"
                : "Periods"
            : by.some((dim) => dim === (subject ?? "player"))
              ? "GP"
              : (league?.sampleLabel ?? "Rows")),
        minWidth: "0",
        numeric: true,
        render: sampleCount,
      });
    if (
      calculation !== "total" &&
      calculation !== "high" &&
      calculation !== "low" &&
      !(singleGames && rows.every((row) => row.sample.total === row.value)) &&
      !independent.has(calculation) &&
      !percentages.has(metric) &&
      gameContext(metric)?.additive !== false &&
      !rating
    )
      columns.push({
        key: "total",
        header: "Total " + gameLabel(metric),
        minWidth: "0",
        numeric: true,
        render: (row) => totalText(result, row) || "—",
      });
    if (
      !lineup &&
      rates.has(metric) &&
      (calculation === "rate" || calculation === "average")
    )
      columns.push({
        key: "basis",
        header:
          singleGames && ["fg_pct", "fg3_pct", "ft_pct"].includes(metric)
            ? "Made / Att"
            : tools && metric === "fg3_pct"
              ? "3PM / 3PA"
              : tools && metric === "fg_pct"
                ? "FGM / FGA"
                : tools && metric === "ft_pct"
                  ? "FTM / FTA"
                  : "Basis",
        minWidth: "0",
        numeric: true,
        render: (row) => (
          <span className={styles.basis}>{basisText(result, row)}</span>
        ),
      });
    columns.push({
      key: primaryKey,
      header:
        tally?.label ??
        entry?.titles.get("primary") ??
        answer?.observed?.title("primary") ??
        (answer?.measures.length === 1 &&
        (planned || answer.measures[0].extreme)
          ? columnHeading(answer.measures[0])
          : onOff && metric === "plus_minus"
            ? "+/−"
            : rating
              ? metricLabels[metric]
              : unit.replaceAll("_", " ")),
      minWidth: "0",
      numeric: true,
      render: (row) => (
        <>
          {winRates
            ? recordFigures(row).line
            : summary
              ? (cellText(answer, row, "primary") ?? "Unavailable")
              : ((planned && cellText(answer, row, "primary")) ??
                valueText(result, row))}
          {answer?.observed?.tally &&
            answer.observed.forRow(row)?.readings.primary.inputs && (
              <small className={styles.detail}>
                {answer.observed.forRow(row)!.readings.primary.inputs}
              </small>
            )}
          {winRates && (
            <small className={styles.detail}>
              {answer.locate(row)?.record?.percent ??
                recordFigures(row).percent}
            </small>
          )}
          {bounded ? (
            <small className={styles.uncertain}>Within {bounded.label}</small>
          ) : (
            !winRates && valueNote(result, row)
          )}
        </>
      ),
    });
  }
  if (series)
    columns.push({
      key: "outcome",
      header: "Final",
      minWidth: "0",
      render: (row) =>
        row.sample.wins === 1 ? "Win" : row.sample.losses === 1 ? "Loss" : "—",
    });
  const displayColumns = sortableColumns(columns, sorting);
  if (tools) {
    const focus =
      (series && series.columns[0].key) ||
      (request.analysis?.rank_by ??
        request.analysis?.measures[0] ??
        primaryKey);
    for (const col of displayColumns) {
      const measure = answer?.measures.find((m) => m.key === col.key);
      if (measure && ["average", "total", "fraction"].includes(measure.basis))
        col.logStat = measure.metric;
      else if (
        col.key === primaryKey &&
        ["average", "total", "rate"].includes(calculation)
      )
        col.logStat = metric;
      if (
        col.key === focus ||
        ((answer?.provisional || answer?.splitTeammate) &&
          answer.requested.some((m) => m.key === col.key)) ||
        (series && series.columns.some((f) => f.key === col.key))
      )
        col.headerClassName = col.cellClassName = styles.feature;
    }
    const priority = (key: string) => {
      if (key === "rank") return 0;
      if (key === "name") return 1;
      if ((tally || answer?.observed?.appearances) && key === focus) return 1.5;
      if (key === "performances" || key === "games") return 2;
      return key === focus ? 3 : 4;
    };
    displayColumns.sort((a, b) => priority(a.key) - priority(b.key));
  }
  const expandedRow = sampleControls
    ? rows.findIndex((row, i) => control(row, i)?.open)
    : -1;
  function page(next: number) {
    onPage({
      request,
      generation,
      offset: next,
      page_size,
      drill: drill ?? undefined,
    });
  }
  // Player windows and minimums can span more than one team. Restricting
  // the team before those operations would change the drilled sample.
  const canNarrowTeam =
    subject === "team" ||
    request.team_ids?.length === 1 ||
    (request.minimum === 1 &&
      !request.min_attempts &&
      !request.steps.some((step) => "last" in step));
  // Direction is only defined for the original two player samples.
  // A venue grouping cannot retain that request. Keep the ordinary
  // with/without breakdown available as a separate explicit edit.
  const split =
    request.split_difference ||
    request.analysis ||
    !opened?.sample.performances ||
    by.length !== 1 ||
    request.sequence ||
    (rating && opened.sample.denominator == null) ||
    postseason.has(calculation) ||
    calculation === "appearances"
      ? null
      : by[0] === "player" && opened.player_id
        ? {
            player_ids: [opened.player_id],
            group_by: "player_venue" as const,
          }
        : by[0] === "team" && opened.team_id && canNarrowTeam
          ? {
              team_ids: [opened.team_id],
              group_by: ["team", "venue"] as ("team" | "venue")[],
            }
          : null;
  const qualifiedCount =
    subject === "team" ? qualified.teams : qualified.players;

  // Keep warnings ahead of any figures. On complete, nonempty answers the
  // sample comes first, followed by the supporting notes before the table.
  const uncertain = (result.display_complete ?? complete) === false;
  const partial = uncertain || (!!excluded && !result.display_complete);
  const warnFirst = partial || result.context_only || !result.group_count;
  const notes = (partial ||
    result.notes.length > 0 ||
    !!result.population_note ||
    !!excluded) && (
    <div role="note" className={partial ? styles.notice : styles.hint}>
      {uncertain && <strong>Partial coverage · {coverageText(result)}</strong>}
      {!!excluded && !request.analysis && (
        <p>{plural(excluded, "row")} excluded.</p>
      )}
      {result.population_note && (
        <details>
          <summary>Wider qualifying population</summary>
          <p>{result.population_note}</p>
        </details>
      )}
      {result.notes.map((note, index) => (
        <p key={index}>{note}</p>
      ))}
    </div>
  );

  return (
    <ResultShell>
      <section aria-label="Query result" className={styles.answer}>
        {onBack && (
          <div>
            <Button size="sm" onClick={onBack}>
              ← Back to results
            </Button>
          </div>
        )}
        {!tools && (
          <>
            {warnFirst && notes}
            <ResultHero
              tone="accent"
              sentence={
                <>
                  {(calculation === "high" ||
                    calculation === "low" ||
                    (calculation === "average" && winContext.has(metric))) && (
                    <span className={styles.detail}>
                      {calculationLabel(calculation, request.period, metric)}
                    </span>
                  )}
                  {title(result)}
                </>
              }
              disambiguationNote={
                <>
                  {request.analysis && (
                    <>
                      <span className={styles.detail}>
                        {!!excluded && "Verified only · "}
                        {amount(matched.performances)} matched ·{" "}
                        {amount(qualified.performances)} qualifying{" "}
                        {subject === "team" ? "team games" : "appearances"} in{" "}
                        {plural(result.qualified_group_count ?? 0, "group")}
                      </span>
                      {opened && (
                        <span className={styles.detail}>
                          {request.rank && (
                            <>
                              Position {positionText(result, opened, answer)}{" "}
                              ·{" "}
                            </>
                          )}
                          {membershipNote(result, opened)}
                          {plural(opened.sample.performances, "game")}{" "}
                          {opened.evidence?.sample_complete === false &&
                            "verified "}
                          ·{" "}
                          {request.analysis.measures.map((k) => (
                            <span key={k}>
                              {catalog[k].label} {lineValue(opened, k)}{" "}
                            </span>
                          ))}
                        </span>
                      )}
                      <span className={styles.detail}>Verified box scores</span>
                    </>
                  )}
                  {!request.analysis &&
                    !opened &&
                    matched.performances > 0 &&
                    (result.group_count !== 1 ||
                      qualified.players > 1 ||
                      matched.performances !== qualified.performances ||
                      !!request.sequence) && (
                      <span className={styles.summary}>
                        {request.sequence && "Across matching games · "}
                        {counts(
                          result,
                          qualified,
                          qualifiedCount != null &&
                            by.length === 1 &&
                            by[0] === (subject ?? "player"),
                        )}
                        {matched.performances !== qualified.performances && (
                          <span className={styles.detail}>
                            {request.sequence || excluded
                              ? "All matches"
                              : "Before minimum"}{" "}
                            · {counts(result, matched)}
                          </span>
                        )}
                      </span>
                    )}
                  {!lineup &&
                    rateBasis[metric] &&
                    !independent.has(calculation) && (
                      <span className={styles.detail}>
                        {rateBasis[metric]}
                        {metric === "tov_pct" &&
                          ". Actions count FGA + 0.44 × FTA + turnovers."}
                      </span>
                    )}
                  {rating && (
                    <span className={styles.detail}>
                      {metricLabels[metric]} · {unit}
                    </span>
                  )}
                  <span className={styles.detail}>
                    {describeScope(request, result.identities)}
                  </span>
                  <span className={styles.detail}>
                    Source through {result.cutoff}
                  </span>
                </>
              }
            />
            {!warnFirst && notes}
            {request.analysis &&
              rows.some((r) => r.sample.performances < 5) && (
                <p className={styles.hint}>
                  Small sample · Some rows cover fewer than five games.
                </p>
              )}
            <ResultActions result={result} graphic={title(result)} />
          </>
        )}
        {((!hideTable &&
          log?.preview &&
          log.games.length < log.group.sample.performances) ||
          split) && (
          <div className={styles.controls}>
            {!hideTable &&
              log?.preview &&
              log.games.length < log.group.sample.performances && (
                <Button
                  size="sm"
                  aria-label={"View games for " + identity(log.group)}
                  onClick={() => onOpen({ request, generation, drill: 0 })}
                >
                  Open full log
                </Button>
              )}
            {split && (
              <Button
                size="sm"
                onClick={() =>
                  onOpen({
                    generation,
                    request: {
                      ...request,
                      ...split,
                      rank: null,
                      limit: null,
                      include_ties: undefined,
                    },
                  })
                }
              >
                {onOff && !request.court_minutes
                  ? "Compare on/off by venue"
                  : request.split_by_player
                    ? "Compare both groups by venue"
                    : "Split by venue"}
              </Button>
            )}
          </div>
        )}
        {!hideTable && count > 0 && (
          <>
            <div className={styles.head}>
              <div>
                <h2>
                  {opened
                    ? request.period && request.period !== "OT"
                      ? "Supporting periods"
                      : pairedBox(result)
                        ? "Team scores"
                        : "Supporting games"
                    : tally?.ungrouped
                      ? "Qualifying games"
                      : answer?.lists
                        ? "Game logs"
                        : answer?.ranking
                          ? answer.ranking.heading
                          : answer?.listing
                            ? answer.listing.heading
                            : answer?.field
                              ? answer.field.heading
                              : series
                                ? "By game"
                                : answer?.splitLabels
                                  ? answer.splitLabels.heading
                                  : request.analysis
                                    ? tools &&
                                      ranked &&
                                      request.analysis.rank_by
                                      ? catalog[request.analysis.rank_by]
                                          .label + " rankings"
                                      : "Stat lines"
                                    : rows.length > 1 && (mark || rankedGames)
                                      ? "Tied games"
                                      : ranked
                                        ? (calculation === "drought"
                                            ? calculationLabels.drought
                                            : rating
                                              ? metricLabels[metric]
                                              : unit.replaceAll("_", " ")) +
                                          " rankings"
                                        : opponents
                                          ? "Opponents"
                                          : request.sequence === "runs"
                                            ? "Streaks"
                                            : group + " results"}
                </h2>
                {answer &&
                  !opened &&
                  (grouped || answer.series || answer.ranking) && (
                    <GameHint answer={answer} />
                  )}
              </div>
              {headerTools}
              {(!tools ||
                (countData(result).total > 1 && !pairedBox(result))) && (
                <span>
                  {offset + 1}–{offset + count} of{" "}
                  {amount(countData(result).total)}
                </span>
              )}
            </div>
            {tableTools}
            {games ? (
              <SupportingGames
                compact={
                  result.drill != null &&
                  (!!answer?.inspection ||
                    evidenceFinding(result, answer)?.kind === "selection")
                }
                layout={
                  answer?.inspection
                    ? inspectionColumns(result, games)
                    : undefined
                }
                result={result}
                games={games}
                sorting={sorting}
                highlight={highlight}
                scrollOwner={scrollOwner}
                page={page}
                full={selection && shownLog(selection)?.games}
              />
            ) : (
              <>
                {!tools &&
                  !lineup &&
                  rows.some((row) => row.sample.performances > 0) && (
                    <p className={styles.hint}>
                      Select an underlined name to inspect supporting{" "}
                      {request.period && request.period !== "OT"
                        ? "periods"
                        : "games"}
                      .
                    </p>
                  )}
                <ResultTable
                  scrollOwner={scrollOwner}
                  highlightRow={highlight}
                  rowDetail={
                    expandedRow < 0
                      ? undefined
                      : {
                          row: rows[expandedRow],
                          content: control(rows[expandedRow], expandedRow)
                            ?.content,
                          inset: true,
                        }
                  }
                  columns={displayColumns}
                  rows={rows}
                  className={
                    styles.table +
                    (playerRank ||
                    (sampleControls && displayColumns.length <= 4)
                      ? " " + styles.shortSample
                      : "")
                  }
                  ariaLabel={group + " results"}
                  highlightColumnKey={
                    series?.columns[0].key ??
                    request.analysis?.rank_by ??
                    (grouped && request.analysis?.measures[0]) ??
                    "value"
                  }
                  highlightColumnKeys={
                    series?.columns.map((f) => f.key) ??
                    (grouped && request.analysis?.measures)
                  }
                  getRowKey={(row) =>
                    row.group ? JSON.stringify(row.group) : identity(row)
                  }
                />
              </>
            )}
          </>
        )}
        {!hideTable && (offset > 0 || has_more) && (
          <nav className={styles.head} aria-label="Result pages">
            <Button
              disabled={offset === 0}
              onClick={() => page(Math.max(0, offset - page_size))}
            >
              Previous
            </Button>
            <Button
              disabled={!has_more}
              onClick={() => page(offset + page_size)}
            >
              Next
            </Button>
          </nav>
        )}
        {!tools && (
          <details className={styles.definition}>
            <summary>Calculation details</summary>
            <p>Data version {generation}</p>
            {result.definition_version && (
              <p>Definitions v{result.definition_version}</p>
            )}
          </details>
        )}
        {tools ? (
          tools(
            <section className={styles.definition}>
              <h3>What counted?</h3>
              <p>{describeScope(request, result.identities)}</p>
              <p>
                {observed
                  ? plural(observed.row.sample.performances, "confirmed game") +
                    " · " +
                    plural(observed.excluded, "unresolved game") +
                    " excluded"
                  : mark && result.qualified_group_count != null
                    ? plural(result.qualified_group_count, "qualifying game") +
                      " · " +
                      plural(result.group_count, "confirmed game") +
                      " at this mark"
                    : counts(result, matched) +
                      " matched · " +
                      counts(result, qualified) +
                      " qualifying"}
              </p>
              {mark === "open" && !!result.possible_entrants?.length && (
                <p>
                  Possible additional ties include{" "}
                  {new Intl.ListFormat("en").format(result.possible_entrants)}.
                </p>
              )}
              <p>
                {rateBasis[metric] && rateBasis[metric] + " · "}Through{" "}
                {shortDate(result.cutoff)}
              </p>
              <details>
                <summary>Calculation details</summary>
                {notes}
                <p>Data version {generation}</p>
              </details>
            </section>,
          )
        ) : (
          <RawJsonToggle data={result} />
        )}
      </section>
    </ResultShell>
  );
}

function rotationTime(result: GameResult, row: ResultRow) {
  if (result.request.calculation === "average" || row.sample.total == null)
    return valueText(result, row) + " min per game";
  return elapsedMinutes(row.sample.total);
}

function GameFinding({
  result: r,
  plan,
  minimal,
}: {
  result: GameResult;
  plan: NonNullable<ReturnType<typeof planGame>>;
  minimal: boolean;
}) {
  const row = r.rows[0];
  if (plan.kind === "selection") return null;
  if (plan.kind === "provisional")
    return (
      <>
        <h2>{plan.heading}</h2>
        <small>First place or ties remain unresolved.</small>
      </>
    );
  if (plan.kind === "leader") {
    return (
      <>
        <h4>{plan.heading}</h4>
        {plan.entries.map(({ row, value, possible }, i) => (
          <div key={i}>
            <h2>{identity(row)}</h2>
            {value ? (
              <div className="heroValue">
                <strong>{value}</strong> {plan.unit}
              </div>
            ) : (
              <div>{plan.unit} unresolved</div>
            )}
            <small>
              {possible && "Possible range · "}
              {plural(
                row.sample.performances,
                row.evidence?.sample_complete
                  ? plan.noun
                  : "verified " + plan.noun,
              )}
              {r.request.calculation === "average" &&
                row.sample.performances < 5 &&
                " · Small sample"}
            </small>
          </div>
        ))}
        {plan.more && <small>Only some tied results are shown.</small>}
        <small>Partial coverage · Other ranks may change</small>
      </>
    );
  }
  if (plan.kind === "streaks")
    return (
      <>
        {plan.who && <h2>{plan.who}</h2>}
        <div className="heroValue">
          <strong>{amount(plan.count)}</strong>{" "}
          {plan.count === 1 ? "streak" : "streaks"}
        </div>
        {plan.latest && (
          <small>
            Latest · {plural(plan.latest.sample.performances, "game")} ·{" "}
            {datedSpan(plan.latest.sample)}
          </small>
        )}
      </>
    );
  if (plan.kind === "calendar" || plan.kind === "breakdown")
    return (
      <PeriodValues
        heading={plan.heading}
        who={plan.who}
        minimal={minimal}
        period={plan.kind === "calendar" ? plan.period : undefined}
        time={plan}
        points={plan.points.map(({ row, label }) => ({
          label,
          value: valueText(r, row),
          sample:
            rowNoun(r, row.sample) === "game"
              ? amount(row.sample.performances) + " GP"
              : plural(row.sample.performances, rowNoun(r, row.sample)),
        }))}
      />
    );
  if (plan.kind === "game")
    return (
      <>
        <h4>{plan.heading}</h4>
        <div className="researchValue">{headlineValue(r, row, true)}</div>
        {plan.games.map(({ row, subject, opponent, result }, i) => (
          <div className="gameIdentity" key={i}>
            <b>{subject}</b> <time>{dateRange(row.sample)}</time>
            {opponent && " vs " + opponent}
            {result && " · " + (result === "W" ? "Win" : "Loss")}
          </div>
        ))}
        {plan.detail && <small>{plan.detail}</small>}
      </>
    );
  return (
    <>
      {(plan.kind === "streak" || plan.kind === "performance") && (
        <h4>{plan.heading}</h4>
      )}
      {plan.who && <h2>{plan.who}</h2>}
      <div className="researchValue">{headlineValue(r, row, true)}</div>
      {plan.kind === "performance" && !plan.span ? (
        <small>Rank 1 · {plural(row.sample.performances, "game")}</small>
      ) : plan.kind === "measure" ? (
        <small>{sampleText(r, row.sample, row)}</small>
      ) : (
        <small>{datedSpan(row.sample)}</small>
      )}
    </>
  );
}

/** The short form keeps the exact result, relevant scope and the consequence
 * of any uncertainty in the card. Definitions and source notes stay nearby. */
function tiedDates(r: GameResult) {
  const dates = r.rows.map(({ sample }) => sample.start_date!).sort();
  if (dates.length > 3) return "Latest on " + shortDate(dates.at(-1)!);
  const oneSeason =
    !r.request.end_season || r.request.end_season === r.request.season;
  return new Intl.ListFormat("en").format(
    dates.map((date) =>
      oneSeason ? shortDate(date).replace(/, \d{4}$/, "") : shortDate(date),
    ),
  );
}

export function GameHeadline({
  result: r,
  answer: prepared,
  style = "Classic",
  performance,
}: {
  result: GameResult;
  performance?: Game;
  answer?: Answer;
  style?: string;
}) {
  const q = r.request,
    first = r.rows[0];
  const facts = prepared?.source === r ? prepared : answerFor(r);
  if (facts.layout) return <AnswerHeadline answer={facts} style={style} />;
  const partial = (r.display_complete ?? r.complete) === false;
  const finding = withPerformance(r, facts.finding, performance);
  const profile =
    finding?.kind === "leader" || finding?.kind === "provisional"
      ? partialProfile(r, finding)
      : undefined;
  // Count excluded entries in their actual unit, never as distinct games.
  const excludedRecords =
    (finding?.kind === "leader" || finding?.kind === "provisional") &&
    r.excluded &&
    !q.period &&
    (!q.basis || q.basis === "game") &&
    !!exclusionNote(r)
      ? plural(
          r.excluded,
          q.subject === "team" ? "team-game record" : "player-game record",
        ) + " excluded for unresolved appearances or conditions."
      : undefined;
  const combinedCoverage = profile && partial && excludedRecords;
  const narrative =
    finding &&
    (profile ||
      style === "Classic" ||
      style === "Context" ||
      finding.kind === "streak")
      ? findingStory(r, finding)
      : undefined;
  const story = style === "Classic" ? narrative : undefined;
  const profileCondition =
    profile &&
    narrative &&
    "condition" in narrative &&
    typeof narrative.condition === "string"
      ? narrative.condition
      : undefined;
  const openTie =
    finding?.kind === "game" && finding.named && !finding.standing.tiesCertain;
  const cutoff = partial && !openTie && cutoffNote(r);
  const peers = q.analysis?.within ?? [];
  const within = peers.length && r.drill == null && !!q.rank;
  const peerMetric = q.analysis?.rank_by;
  const canLead = !!q.rank && !partial && consistentOpening(facts);
  const firstPlace = (x: ResultRow) =>
    x.rank === 1 && (facts.standings?.get(x) ?? placement(r, x)).certain;
  const peerLeaders = within && canLead ? r.rows.filter(firstPlace) : [];
  const lead = canLead && !within && q.analysis && r.rows.find(firstPlace);
  const period =
    q.calculation === "total"
      ? first?.evidence?.value_ranges[r.period_measure ?? ""]
      : null;
  const leaders =
    canLead && !q.analysis && r.drill == null && q.rank
      ? r.rows.filter((x) => x.rank === 1 && (x.tied ?? 0) > 1)
      : [];
  const singleGame = Array.isArray(q.group_by) && q.group_by.includes("game");
  const bounded = facts.gameSamples?.bounds;
  const unverifiedCredit = facts.gameSamples?.unavailablePeriod;
  const exactPeriod = facts.gameSamples?.period;
  const periodTotal = !!period && !!first && r.group_count === 1;
  const scope = describeScope(
    q,
    r.identities,
    periodTotal &&
      (q.subject === "team"
        ? q.team_ids?.length === 1 &&
          q.team_ids[0] === first.team_id &&
          !!first.team_name
        : q.player_ids?.length === 1 &&
          q.player_ids[0] === first.player_id &&
          !!first.player_name),
  );
  const partner =
    q.court_minutes &&
    r.identities?.players.find((p) => p.id === q.player_ids?.[1])?.name;
  const single =
    first && q.analysis && (r.drill != null || r.group_count === 1)
      ? first
      : lead;
  const highlighted =
    single ||
    ((period && r.group_count === 1) ||
    (finding &&
      finding.kind !== "leader" &&
      finding.kind !== "provisional" &&
      (finding.kind !== "streaks" || !!finding.who) &&
      (!(finding.kind === "calendar" || finding.kind === "breakdown") ||
        (finding.who && sampleTeam(finding.points) && !q.end_season)) &&
      (finding.kind !== "game" || finding.games.length === 1))
      ? first
      : finding?.kind === "leader" &&
          finding.entries.length === 1 &&
          !finding.more
        ? finding.entries[0].row
        : undefined);
  const primary =
    lead && q.analysis?.measures.length === 1 && facts.gameColumns?.[0];
  const ranking =
    primary &&
    lead &&
    primary.get(lead) != null &&
    rankAnswer(r, primary.title);
  const shooting = facts.shooting;
  const basis =
    primary &&
    lead &&
    (shooting?.inputs(lead).basis ??
      lead.rate_inputs?.[primary.key as ColumnId]?.map(amount).join("/"));
  const game =
    finding?.kind === "game" &&
    (!partial || openTie) &&
    (finding.standing.tied === 1 || finding.named || finding.selected) &&
    finding.games[0];
  const tied =
    game &&
    finding?.kind === "game" &&
    finding.named &&
    !finding.selected &&
    (openTie || finding.standing.tied > 1);
  const shootingLine =
    game &&
    !tied &&
    q.calculation === "rate" &&
    ["fg_pct", "fg3_pct", "ft_pct"].includes(q.metric) &&
    game.row.sample.numerator != null &&
    game.row.sample.denominator &&
    game.row.sample.denominator > 0
      ? amount(game.row.sample.numerator) +
        " of " +
        amount(game.row.sample.denominator) +
        " attempts"
      : "";
  const overall =
    style === "Context" &&
    narrative &&
    "context" in narrative &&
    typeof narrative.context === "string" &&
    narrative.context;
  const scopeNote = story ? (
    <>
      <p className="matchSummary">{cardText(story.sentence)}</p>
      {story.scope && <p className="note">{cardText(story.scope)}</p>}
    </>
  ) : (
    <p>
      {cardText(
        (profileCondition && narrative && narrative.scope) ||
          overall ||
          finding?.scope ||
          scope,
      )}
    </p>
  );
  const header = profile ? (
    <SingleHero
      who={identity(profile.row)}
      art={rowArt(profile.row, q)}
      tag={profile.tag}
      condition={profileCondition}
      readings={[profile.reading]}
      basis={profile.basis}
    />
  ) : finding?.kind === "selection" ? (
    <SingleHero
      who={finding.who}
      tag={finding.heading}
      art={{
        ...rowArt(first, q),
        season:
          typeof first.group?.season === "string"
            ? first.group.season
            : rowArt(first, q).season,
      }}
      readings={[finding.measure]}
      basis={
        finding.measure.basis ??
        (style === "Context"
          ? dateSpan(first.sample.start_date, first.sample.end_date)
          : undefined)
      }
    />
  ) : game && game.subject && finding?.kind === "game" ? (
    <SingleHero
      who={game.subject}
      clubs={game.clubs}
      art={
        tied
          ? {
              ...rowArt(game.row, q),
              team:
                !r.has_more || q.subject === "team"
                  ? sampleTeam(r.rows.map((row) => ({ row })))
                  : undefined,
              teamId: undefined,
            }
          : rowArt(game.row, q)
      }
      tag={finding.heading}
      readings={[{ value: valueText(r, game.row), unit: displayUnit(r) }]}
      basis={
        tied
          ? r.has_more || openTie
            ? undefined
            : tiedDates(r)
          : [
              shootingLine,
              ...(story
                ? []
                : [
                    shortDate(dateRange(game.row.sample)),
                    game.score?.label,
                    game.opponent && "vs " + game.opponent,
                    game.result === "W"
                      ? "Win"
                      : game.result === "L"
                        ? "Loss"
                        : "",
                  ]),
            ]
              .filter(Boolean)
              .join(" · ")
      }
    />
  ) : undefined;
  const answer = (
    <>
      <div className="hero researchHero">
        {highlighted && (
          <HeroArt
            name={highlighted.player_name || ""}
            {...rowArt(highlighted, q)}
          />
        )}
        {partial &&
          finding?.kind !== "leader" &&
          !(finding?.kind === "provisional" && finding.example) && (
            <h4>
              Partial coverage ·{" "}
              {finding?.kind === "game"
                ? "First place confirmed · Other results may change"
                : period && r.membership_complete
                  ? "Total uncertain"
                  : coverageText(r)}
            </h4>
          )}
        {q.split_difference && r.drill == null ? (
          <>
            <h2>Difference unavailable</h2>
            <small>
              Two verified samples and a measured difference are required.
            </small>
          </>
        ) : finding ? (
          <GameFinding
            result={r}
            plan={finding}
            minimal={style === "Minimal"}
          />
        ) : q.court_minutes &&
          first &&
          (r.group_count === 1 || r.drill != null) ? (
          <>
            <h4>
              Verified rotations ·{" "}
              {plural(first.sample.performances, "matched game")}
            </h4>
            <h2>
              {q.court_minutes === "together"
                ? "Time together"
                : first.player_name + " without " + (partner || "teammate")}
            </h2>
            <div className="heroValue">
              <strong>{rotationTime(r, first)}</strong>
            </div>
            <small>{dateRange(first.sample)}</small>
          </>
        ) : within && peerMetric && r.group_count && !partial ? (
          <GroupPreview
            caption="Separate rankings"
            heading={
              (q.rank === "asc" ? "Lowest " : "Highest ") +
              catalog[peerMetric].label.toLowerCase() +
              " by " +
              peers.map((key) => groupLabels[key].toLowerCase()).join(" and ")
            }
            rows={peerLeaders.slice(0, 4).map((row) => ({
              name: identity(row),
              tied: (row.tied ?? 1) > 1,
              value: lineValue(row, peerMetric),
              games:
                peerMetric === "games" ? undefined : row.sample.performances,
            }))}
            note={
              r.has_more || r.offset || peerLeaders.length > 4
                ? (peerLeaders.length
                    ? "Preview of first-place results. "
                    : "") + "See the table for all groups."
                : undefined
            }
          />
        ) : leaders.length ? (
          <>
            <h4>
              {leaders[0].tied} {singleGame ? "games " : ""}tied for first
            </h4>
            {q.calculation === "record" ? (
              <p>Ranked by win percentage</p>
            ) : (
              headlineValue(r, leaders[0], true)
            )}
            {leaders.slice(0, 6).map((x, i) => (
              <div key={i}>
                {singleGame
                  ? x.player_name || x.team_name || identity(x)
                  : identity(x)}
                {q.calculation === "record" && (
                  <strong>
                    {" "}
                    · {valueText(r, x)}{" "}
                    {facts.validRecords && facts.locate(x)?.record?.percent}
                  </strong>
                )}
                {singleGame && (
                  <small>
                    {" "}
                    {playerTeams(x)} · {dateRange(x.sample)}
                  </small>
                )}
              </div>
            ))}
            {(leaders[0].tied ?? 0) > Math.min(leaders.length, 6) && (
              <small>
                {leaders.length >= leaders[0].tied!
                  ? "See the table for remaining ties."
                  : "Showing " +
                    Math.min(leaders.length, 6) +
                    " of " +
                    leaders[0].tied +
                    " tied for first."}
              </small>
            )}
          </>
        ) : ranking && primary && lead ? (
          <>
            <h2>{identity(lead)}</h2>
            <div className="heroValue">
              <strong>{primary.show(lead)}</strong> {primary.title}
            </div>
            <small>
              {plural(lead.sample.performances, "game")}
              {basis && " · " + basis} · Rank 1
            </small>
          </>
        ) : single && q.analysis ? (
          <>
            <h2>{identity(single, r.drill != null ? r : undefined)}</h2>
            <div className="multi">
              {featured(facts.gameColumns ?? [], false)
                .map((c) => c.key as ColumnId)
                .map((k) => (
                  <b key={k}>
                    {catalog[k].label} {lineValue(single, k)}
                  </b>
                ))}
            </div>
            <small>
              {single.evidence?.sample_complete === false &&
                "Verified sample · "}
              {plural(single.sample.performances, "game")}
              {shooting && " · " + shooting.inputs(single).basis}
              {lead && " · Rank 1"}
              {single.tied && single.tied > 1
                ? " · " + single.tied + " tied"
                : ""}
            </small>
          </>
        ) : period && first && r.group_count === 1 ? (
          <>
            <h2>{first.player_name || first.team_name || identity(first)}</h2>
            <div className="heroValue">
              <strong>{period.map(amount).join("–")}</strong> {displayUnit(r)}
            </div>
            <small>
              {plural(first.sample.performances, rowNoun(r, first.sample))} ·{" "}
              {dateRange(first.sample)}
            </small>
          </>
        ) : (
          <div className="researchValue">{title(r, true)}</div>
        )}
      </div>
      {ranking ? (
        <>
          <p>{ranking.summary}</p>
          <p className="note">{ranking.scope}</p>
        </>
      ) : (
        scopeNote
      )}
    </>
  );
  return (
    <>
      {exactPeriod || bounded || unverifiedCredit ? (
        <PeriodHeadline result={r} answer={facts} style={style} />
      ) : header ? (
        <>
          {header}
          {scopeNote}
          {profile && (
            <p className="note">
              {cardText(
                (combinedCoverage
                  ? "Partial coverage · " + excludedRecords + " "
                  : "Partial coverage. ") + profile.coverage,
              )}
            </p>
          )}
        </>
      ) : (
        answer
      )}
      {cutoff && <p>{cutoff}</p>}
      {openTie && r.excluded ? (
        <p className="note">
          Partial coverage · {plural(r.excluded, "game")}{" "}
          {r.excluded === 1 ? "has" : "have"} unresolved conditions. More games
          may tie this mark.
        </p>
      ) : r.possible_entrants?.length ? (
        <p className="note">
          {entrants(facts)
            ? "Possible additions include " + entrants(facts) + "."
            : "Additional games may qualify."}
        </p>
      ) : null}
      {!openTie &&
        !combinedCoverage &&
        !!r.excluded &&
        (finding?.kind === "game" && finding.named && r.display_complete ? (
          <p className="note">
            {plural(r.excluded, "game")} excluded for unresolved conditions. The
            result is confirmed.
          </p>
        ) : (
          <p className="note">
            {excludedRecords
              ? cardText(excludedRecords)
              : (r.notes.find(
                  (n) =>
                    annotation(r, n)?.count === r.excluded &&
                    annotation(r, n)?.code.startsWith("excluded_"),
                ) ?? plural(r.excluded, "row") + " excluded.")}
            {r.display_complete && " Displayed results confirmed."}
          </p>
        ))}
      {!r.context_only &&
        warningNotes(r, facts.notices)
          .filter((n) => {
            if (tagged(r, n, "top_membership"))
              return partial && !(cutoff || openTie);
            if (
              (bounded || exactPeriod) &&
              tagged(r, n, "marked_values", "missing_values")
            )
              return false;
            if (q.end_season && tagged(r, n, "career")) return false;
            return !(
              r.excluded &&
              annotation(r, n)?.count === r.excluded &&
              tagged(
                r,
                n,
                "excluded_conditions",
                "excluded_group",
                "excluded_clock",
              )
            );
          })
          .map((n) => (
            <p className="note" key={n}>
              {bounded || exactPeriod
                ? creditWarning(r, n, q.period, !!bounded)
                : periodTotal && tagged(r, n, "period_conflict")
                  ? "The period totals and final box scores disagree. We can’t tell which period changed, so the exact total is uncertain."
                  : displayNote(n, r)}
            </p>
          ))}
      {r.population_note &&
        !(
          finding?.kind === "game" &&
          finding.named &&
          r.display_complete &&
          r.excluded &&
          r.population_info?.code === "wider_qualification"
        ) && <p className="note">{r.population_note}</p>}
      {q.analysis && r.rows.some((x) => x.sample.performances < 5) && (
        <p className="note">
          Small sample · Some rows cover fewer than five games.
        </p>
      )}
      {r.context_only && r.notes.map((n) => <p key={n}>{n}</p>)}
    </>
  );
}
