import {
  metricLabels,
  type Game,
  type GameResult,
  type ResultRow,
  type Sample,
  type SearchPage,
} from "../../../api/search";
import { Button } from "../../../design-system";
import { describeScope } from "../../../lib/search";
import ResultActions from "../../ResultActions";
import RawJsonToggle from "../../RawJsonToggle";
import ResultHero from "../primitives/ResultHero";
import ResultShell from "../primitives/ResultShell";
import ResultTable, { type ResultTableColumn } from "../primitives/ResultTable";
import styles from "./GameAnswer.module.css";

const integer = new Intl.NumberFormat("en-US");
function amount(value: number | null) {
  return value == null ? "—" : integer.format(value);
}

function valueText(result: GameResult, row: ResultRow) {
  const { calculation } = result.request;
  if (calculation === "games") return amount(row.sample.performances);
  const value = Array.isArray(row.value)
    ? calculation === "average"
      ? row.sample.average
      : calculation === "count"
        ? row.sample.performances
        : row.sample.total
    : row.value;
  if (value == null) return "—";
  return calculation === "average" ? value.toFixed(2) : amount(value);
}

function identity(row: ResultRow) {
  return row.venue ? row.player_name + " · " + row.venue : row.player_name;
}

function dateRange(sample: Sample) {
  if (!sample.start_date || !sample.end_date) return "";
  return sample.start_date === sample.end_date
    ? sample.start_date
    : sample.start_date + " to " + sample.end_date;
}

function sampleText(result: GameResult, sample: Sample) {
  return [
    amount(sample.performances) +
      (sample.performances === 1 ? " game" : " games"),
    sample.total == null
      ? ""
      : amount(sample.total) +
        " " +
        metricLabels[result.request.metric].toLowerCase(),
    dateRange(sample),
  ]
    .filter(Boolean)
    .join(" · ");
}

function title(result: GameResult) {
  const { rows, matched, qualified, request, unit, drill, group_count } =
    result;
  const named =
    drill != null || group_count === 1
      ? rows[0]
      : rows.find((row) => row.rank === 1);
  if (matched.performances === 0) return "0 matching performances";
  if (group_count === 0) return "No players met the game minimum";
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
        {amount(qualified.players)} qualifying{" "}
        {qualified.players === 1 ? "player" : "players"} · {unit}
      </>
    );
  return (
    <>
      <span className={styles.name}>{identity(named)}</span>
      <strong className={styles.measure}>
        {valueText(result, named)} {unit}
      </strong>
      {named.rank != null && (
        <span className={styles.rank}>
          {" Rank " + named.rank}
          {named.tied > 1 && " · " + named.tied + " tied"}
        </span>
      )}
      <span className={styles.detail}>{sampleText(result, named.sample)}</span>
      {request.calculation === "games" && drill == null && (
        <span className={styles.detail}>Open a player for the full log.</span>
      )}
    </>
  );
}

function Log({ result, games }: { result: GameResult; games: Game[] }) {
  const metric = result.request.metric;
  const columns: ResultTableColumn<Game>[] = [
    {
      key: "date",
      header: "Date",
      minWidth: "0",
      render: (game) => <time dateTime={game.game_date}>{game.game_date}</time>,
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
          <small className={styles.detail}>{game.venue}</small>
        </>
      ),
    },
    {
      key: "wl",
      header: "W/L",
      minWidth: "0",
      render: (game) => (
        <strong className={game.wl === "W" ? styles.win : styles.loss}>
          {game.wl}
        </strong>
      ),
    },
    ...(["pts", "reb", "ast"] as const).map((key) => ({
      key,
      header: key.toUpperCase(),
      minWidth: "0",
      numeric: true,
      render: (game: Game) => amount(game[key]),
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
      ariaLabel="Supporting games"
      highlightColumnKey={metric}
      getRowKey={(row) => row.game_id}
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
    unit,
  } = result;
  const opened = drill == null ? null : rows[0];
  const games = opened && Array.isArray(opened.value) ? opened.value : null;
  const stat = metricLabels[request.metric].toLowerCase();
  const count = games ? games.length : rows.length;
  const columns: ResultTableColumn<ResultRow>[] = [];
  if (request.rank)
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
    header: "Player",
    minWidth: "0",
    nowrap: false,
    render: (row, i) => (
      <button
        type="button"
        className={styles.player}
        onClick={() => onOpen({ request, generation, drill: offset + i })}
        aria-label={"View games for " + identity(row)}
      >
        {identity(row)}
      </button>
    ),
  });
  if (request.calculation !== "count" && request.calculation !== "games")
    columns.push({
      key: "performances",
      header: "GP",
      minWidth: "0",
      numeric: true,
      render: (row) => amount(row.sample.performances),
    });
  if (request.calculation !== "total")
    columns.push({
      key: "total",
      header: "Total " + request.metric.toUpperCase(),
      minWidth: "0",
      numeric: true,
      render: (row) => amount(row.sample.total),
    });
  columns.push({
    key: "value",
    header: unit,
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
        <ResultHero
          tone="accent"
          sentence={title(result)}
          disambiguationNote={
            <>
              {!opened && (
                <span className={styles.summary}>
                  {amount(qualified.players)}{" "}
                  {qualified.players === 1 ? "qualifier" : "qualifiers"}
                  {" · " + amount(qualified.performances)} qualifying
                  performances
                  {matched.players !== qualified.players &&
                    " from " +
                      amount(matched.players) +
                      " players before the minimum"}
                </span>
              )}
              <span className={styles.detail}>{describeScope(request)}</span>
              <span className={styles.detail}>
                Source through {result.cutoff}
              </span>
            </>
          }
        />
        {result.notes.map((note, index) => (
          <p key={index} className={styles.notice}>
            {note}
          </p>
        ))}

        <ResultActions result={result} />
        {opened && request.group_by === "player" && (
          <div>
            <Button
              size="sm"
              onClick={() =>
                onOpen({
                  generation,
                  request: {
                    ...request,
                    player_ids: [opened.player_id],
                    group_by: "player_venue",
                    rank: null,
                    limit: null,
                  },
                })
              }
            >
              Split by venue
            </Button>
          </div>
        )}
        {count > 0 && (
          <>
            <div className={styles.head}>
              <h2>
                {opened
                  ? "Supporting games"
                  : request.rank
                    ? unit + " rankings"
                    : "Player results"}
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
                  Select a player to inspect games and {stat}.
                </p>
                <ResultTable
                  columns={columns}
                  rows={rows}
                  className={styles.table}
                  ariaLabel="Player results"
                  highlightColumnKey="value"
                  getRowKey={(row) => row.player_id + "-" + row.venue}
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
