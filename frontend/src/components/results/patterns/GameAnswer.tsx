import {
  metricLabels,
  sequences,
  type Game,
  type GameResult,
  type ResultRow,
  type Sample,
  type SearchPage,
} from "../../../api/search";
import { Button } from "../../../design-system";
import {
  describeScope,
  groupLabels,
  groups,
  independent,
  rates,
  shownLog,
  rateBasis,
  ratings,
} from "../../../lib/search";
import {
  amount,
  plural,
  percentage,
  valueText,
  displayUnit,
} from "../../../lib/resultDisplay";
import ResultActions from "../../ResultActions";
import RawJsonToggle from "../../RawJsonToggle";
import ResultHero from "../primitives/ResultHero";
import ResultShell from "../primitives/ResultShell";
import ResultTable, { type ResultTableColumn } from "../primitives/ResultTable";
import styles from "./GameAnswer.module.css";

function identity(row: ResultRow) {
  return (
    row.label ||
    [row.player_name || row.team_name, row.venue].filter(Boolean).join(" · ") ||
    "All matches"
  );
}
function playerTeams(row: ResultRow) {
  if (!row.player_id || row.team_id || !row.team_abbrs?.length) return null;
  return <small className={styles.teams}>{row.team_abbrs.join(" · ")}</small>;
}
function dateRange(sample: Sample) {
  if (!sample.start_date || !sample.end_date) return "";
  return sample.start_date === sample.end_date
    ? sample.start_date
    : sample.start_date + " to " + sample.end_date;
}
function rowNoun(result: GameResult, sample: Sample) {
  if (result.request.period === "OT") return "overtime game";
  if (result.request.period) return "period";
  if (sample.games == null || sample.games === sample.performances)
    return "game";
  return result.request.subject === "team" ? "team game" : "performance";
}
function sampleText(result: GameResult, sample: Sample) {
  const { metric, calculation } = result.request;
  return [
    plural(sample.performances, rowNoun(result, sample)),
    calculation !== "record" &&
      sample.wins != null &&
      sample.losses != null &&
      (calculation === "games" || sample.players > 1) &&
      amount(sample.wins) + "–" + amount(sample.losses) + " W–L",
    sample.total == null || independent.has(calculation)
      ? ""
      : amount(sample.total) + " " + metricLabels[metric].toLowerCase(),
    (calculation !== "average" && calculation !== "rate") ||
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
  return [
    qualifier
      ? plural(
          result.request.subject === "team" ? sample.teams! : sample.players,
          "qualifier",
        )
      : result.request.subject === "team"
        ? sample.teams != null && plural(sample.teams, "team")
        : plural(sample.players, "player"),
    result.request.subject !== "team" &&
      plural(sample.performances, "performance"),
    sample.team_games != null && plural(sample.team_games, "team game"),
    sample.games != null && plural(sample.games, "NBA game"),
  ]
    .filter(Boolean)
    .join(" · ");
}

function title(result: GameResult) {
  const { rows, matched, qualified, request, drill, group_count, complete } =
    result;
  const unit = displayUnit(result);
  const named =
    drill != null || group_count === 1
      ? rows[0]
      : complete === false
        ? undefined
        : rows.find((row) => row.rank === 1);
  if (matched.performances === 0) {
    if (complete === false) return "No confirmed matches";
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
    if (qualified.performances > 0 && rates.has(request.metric))
      return "No defined rate in this sample";
    return "No matches met the minimum";
  }
  if (
    drill == null &&
    request.split_by_player &&
    group_count === 2 &&
    request.calculation === "record" &&
    rows.length === 2
  ) {
    const present = rows.find((row) => row.group?.presence === "with");
    const absent = rows.find((row) => row.group?.presence === "without");
    if (
      present &&
      absent &&
      present.team_id &&
      present.team_id === absent.team_id
    )
      return (
        <>
          <span className={styles.name}>{present.team_name || "Record"}</span>
          <strong className={styles.measure}>
            {valueText(result, present)}
          </strong>{" "}
          with{" · "}
          <strong className={styles.measure}>
            {valueText(result, absent)}
          </strong>{" "}
          without
        </>
      );
  }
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
  if (!named)
    return (
      <>
        {plural(group_count, "group")} · {unit}
      </>
    );
  const rate =
    rates.has(request.metric) && !independent.has(request.calculation);
  const rating = ratings.has(request.metric);
  const kind =
    request.calculation === "high" || request.calculation === "low"
      ? request.calculation + " "
      : "";
  return (
    <>
      <span className={styles.name}>
        {identity(named)}
        {playerTeams(named)}
        {request.sequence && " · " + sequences[request.sequence]}
      </span>
      <strong className={styles.measure}>
        {valueText(result, named)} {kind}
        {rating
          ? metricLabels[request.metric]
          : rate
            ? unit.replace("%", "").trim()
            : unit.replaceAll("_", " ")}
      </strong>
      {named.rank != null && complete !== false && (
        <span className={styles.rank}>
          {" Rank " + named.rank}
          {named.tied > 1 && " · " + named.tied + " tied"}
        </span>
      )}
      <span className={styles.detail}>{sampleText(result, named.sample)}</span>
      {named.sample.totals &&
        request.subject !== "team" &&
        (drill != null ||
          (group_count === 1 &&
            request.player_ids?.length === 1 &&
            !rates.has(request.metric))) && (
          <span className={styles.detail}>
            Totals · {amount(named.sample.totals.pts)} PTS ·{" "}
            {amount(named.sample.totals.reb)} REB ·{" "}
            {amount(named.sample.totals.ast)} AST
          </span>
        )}
    </>
  );
}

function Log({ result, games }: { result: GameResult; games: Game[] }) {
  const metric = result.request.metric;
  const shotBasis = {
    fg_pct: ["fgm", "fga"],
    fg3_pct: ["fg3m", "fg3a"],
    ft_pct: ["ftm", "fta"],
    efg_pct: ["fgm", "fga", "fg3m"],
    ts_pct: ["pts", "fga", "fta"],
    off_rating: ["pts", "possessions"],
    def_rating: ["opp_pts", "opp_possessions"],
    pace: ["possessions", "opp_possessions", "elapsed"],
    net_rating: ["pts", "opp_pts", "possessions"],
  };
  const focus = Object.hasOwn(shotBasis, metric)
    ? shotBasis[metric as keyof typeof shotBasis]
    : [metric];
  const extras = games.some((g) => g.stats)
    ? focus.filter((k) => games.some((g) => k in (g.stats ?? {})))
    : [];
  const keys = Array.from(new Set([...extras, "pts", "reb", "ast"])).slice(
    0,
    3,
  );
  const mixed = result.request.subject !== "team" && !result.rows[0]?.player_id;
  const columns: ResultTableColumn<Game>[] = [
    {
      key: "date",
      header: "Date",
      minWidth: "0",
      render: (game) => (
        <>
          <time dateTime={game.game_date}>{game.game_date}</time>
          {mixed && <small className={styles.detail}>{game.player_name}</small>}
        </>
      ),
    },
    {
      key: "matchup",
      header: "Game",
      nowrap: false,
      minWidth: "0",
      render: (game) => (
        <>
          {game.team_abbr} {game.venue === "away" ? "@" : "vs"}{" "}
          {game.opponent_team_abbr}
          <small className={styles.detail}>
            {[
              game.venue,
              game.stats?.role,
              game.stats?.round,
              game.stats?.network,
            ]
              .filter(Boolean)
              .join(" · ")}
          </small>
        </>
      ),
    },
    {
      key: "wl",
      header: result.request.period ? "Final" : "W/L",
      minWidth: "0",
      render: (game) => (
        <>
          <strong className={game.wl === "W" ? styles.win : styles.loss}>
            {game.wl}
          </strong>
          {game.stats?.team_pts != null && game.stats.opp_pts != null && (
            <small className={styles.detail}>
              {result.request.period && result.request.period + " "}
              {game.stats.team_pts}–{game.stats.opp_pts}
            </small>
          )}
        </>
      ),
    },
    ...keys.map((key) => ({
      key,
      header: key.toUpperCase().replaceAll("_", " "),
      minWidth: "0",
      numeric: true,
      render: (game: Game) => {
        const stat =
          game.stats?.[key] ??
          (key === "pts" || key === "reb" || key === "ast" ? game[key] : null);
        if (typeof stat === "string") return stat;
        return key === "standing_pct" || key === "pregame_pct"
          ? percentage("win_pct", stat)
          : amount(stat);
      },
    })),
    {
      key: "game_id",
      header: "Game ID",
      mobilePriority: "secondary",
      render: (game) => game.game_id,
    },
  ];
  return (
    <ResultTable
      columns={columns}
      rows={games}
      className={styles.table}
      ariaLabel={
        result.request.period && result.request.period !== "OT"
          ? "Supporting periods"
          : "Supporting games"
      }
      highlightColumnKey={metric}
      getRowKey={(row) => [row.game_id, row.team_id, row.player_id].join("-")}
    />
  );
}

interface Props {
  result: GameResult;
  onOpen: (page: SearchPage) => void;
  onPage: (page: SearchPage) => void;
  onBack?: () => void;
}

export default function GameAnswer({ result, onOpen, onPage, onBack }: Props) {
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
  const rating = ratings.has(metric);
  const count = games ? games.length : rows.length;
  const by = groups(request);
  const group = by.length === 1 ? groupLabels[by[0]] : "Group";
  const ranked = request.rank && complete !== false;
  const columns: ResultTableColumn<ResultRow>[] = [];
  if (ranked)
    columns.push({
      key: "rank",
      header: "Rank",
      minWidth: "0",
      render: (row) => (
        <>
          {row.rank}
          {row.tied > 1 && (
            <span className={styles.detail}>{row.tied} tied</span>
          )}
        </>
      ),
    });
  columns.push({
    key: "name",
    header: group,
    minWidth: "0",
    nowrap: false,
    render: (row, i) => (
      <button
        type="button"
        className={styles.player}
        onClick={() => onOpen({ request, generation, drill: offset + i })}
        aria-label={
          "View games for " +
          identity(row) +
          (request.sequence ? " " + dateRange(row.sample) : "")
        }
      >
        {identity(row)}
        {playerTeams(row)}
        {request.sequence && (
          <small className={styles.detail}>{dateRange(row.sample)}</small>
        )}
      </button>
    ),
  });
  if (calculation !== "count" && calculation !== "games")
    columns.push({
      key: "performances",
      header: request.period
        ? request.period === "OT"
          ? "OT GP"
          : "Periods"
        : by.some((dim) => dim === (subject ?? "player"))
          ? "GP"
          : "Rows",
      minWidth: "0",
      numeric: true,
      render: (row) => amount(row.sample.performances),
    });
  if (
    calculation !== "total" &&
    !independent.has(calculation) &&
    !rates.has(metric) &&
    !rating
  )
    columns.push({
      key: "total",
      header: "Total " + metric.toUpperCase().replaceAll("_", " "),
      minWidth: "0",
      numeric: true,
      render: (row) => amount(row.sample.total),
    });
  if (
    rates.has(metric) &&
    (calculation === "rate" || calculation === "average")
  )
    columns.push({
      key: "basis",
      header: "Basis",
      minWidth: "0",
      numeric: true,
      render: (row) =>
        amount(row.sample.numerator) + "/" + amount(row.sample.denominator),
    });
  columns.push({
    key: "value",
    header: rating ? metricLabels[metric] : unit.replaceAll("_", " "),
    minWidth: "0",
    numeric: true,
    render: (row) => valueText(result, row),
  });

  function page(next: number) {
    onPage({
      request,
      generation,
      offset: next,
      page_size,
      drill: drill ?? undefined,
    });
  }
  const split =
    request.group_by === "player" && opened?.player_id
      ? {
          player_ids: [opened.player_id],
          group_by: "player_venue" as const,
        }
      : request.group_by === "team" && opened?.team_id
        ? {
            team_ids: [opened.team_id],
            group_by: ["team", "venue"] as ("team" | "venue")[],
          }
        : null;
  const qualifiedCount =
    subject === "team" ? qualified.teams : qualified.players;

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
        {(complete === false || !!excluded || result.notes.length > 0) && (
          <div
            role="note"
            className={
              complete === false || !!excluded ? styles.notice : styles.hint
            }
          >
            {complete === false && (
              <strong>
                Partial coverage · Confirmed matches only. Rankings and totals
                may change.
              </strong>
            )}
            {!!excluded && <p>{plural(excluded, "row")} excluded.</p>}
            {result.notes.map((note, index) => (
              <p key={index}>{note}</p>
            ))}
          </div>
        )}
        <ResultHero
          tone="accent"
          sentence={title(result)}
          disambiguationNote={
            <>
              {!opened &&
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
                        Before minimum · {counts(result, matched)}
                      </span>
                    )}
                  </span>
                )}
              {rateBasis[metric] && !independent.has(calculation) && (
                <span className={styles.detail}>
                  {rateBasis[metric]}
                  {(metric === "tov_pct" || metric === "usg_pct") &&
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
        <ResultActions result={result} />
        {((log?.preview && log.games.length < log.group.sample.performances) ||
          (split && !request.sequence && !rating)) && (
          <div className={styles.controls}>
            {log?.preview &&
              log.games.length < log.group.sample.performances && (
                <Button
                  size="sm"
                  aria-label={"View games for " + identity(log.group)}
                  onClick={() => onOpen({ request, generation, drill: 0 })}
                >
                  Open full log
                </Button>
              )}
            {split && !request.sequence && !rating && (
              <Button
                size="sm"
                onClick={() =>
                  onOpen({
                    generation,
                    request: { ...request, ...split, rank: null, limit: null },
                  })
                }
              >
                Split by venue
              </Button>
            )}
          </div>
        )}
        {count > 0 && (
          <>
            <div className={styles.head}>
              <h2>
                {opened
                  ? request.period && request.period !== "OT"
                    ? "Supporting periods"
                    : "Supporting games"
                  : ranked
                    ? (rating
                        ? metricLabels[metric]
                        : unit.replaceAll("_", " ")) + " rankings"
                    : group + " results"}
              </h2>
              <span>
                {offset + 1}–{offset + count} of{" "}
                {amount(
                  opened ? opened.sample.performances : result.group_count,
                )}
              </span>
            </div>
            {games ? (
              <Log result={result} games={games} />
            ) : (
              <>
                <p className={styles.hint}>
                  Select a row to inspect supporting{" "}
                  {request.period && request.period !== "OT"
                    ? "periods"
                    : "games"}
                  .
                </p>
                <ResultTable
                  columns={columns}
                  rows={rows}
                  className={styles.table}
                  ariaLabel={group + " results"}
                  highlightColumnKey="value"
                  getRowKey={(row) =>
                    row.group ? JSON.stringify(row.group) : identity(row)
                  }
                />
              </>
            )}
          </>
        )}
        {(offset > 0 || has_more) && (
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
        <p className={styles.hint}>Data version {generation}</p>
        <RawJsonToggle data={result} />
      </section>
    </ResultShell>
  );
}
