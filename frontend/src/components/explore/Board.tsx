import AnswerCard from "./AnswerCard";
import { fileNotes } from "../../api/notes";
import { sampleClubs } from "../../lib/artworkEras";
import { tagged } from "../../api/notes";
import { gameSeries, sampleTrends } from "./useSampleEvidence";
import { rankMark, tableReadings } from "./answerTable";
import GameHint from "./GameHint";
import AnswerChart from "./AnswerChart";
import { answerFor } from "./answer";
import SingleLog from "./SingleLog";
import { efficiency } from "../../lib/shooting";
import { SplitBasis } from "./SplitMeasures";
import useDetailHistory from "../../hooks/useDetailHistory";
import { useAnswerPending, type SearchStep } from "../../hooks/useSearch";
import { CoverageWarning } from "./CoverageNote";
import { useCoverageNotice } from "../../hooks/coverage";
import { gamePrompts } from "./prompts";
import { rowArt } from "./artwork";
import FollowUp from "./FollowUp";
import { gameChanges } from "./refine";
import WideTable from "./WideTable";
import RetryButton from "../RetryButton";
import Icon from "./Icon";
import Art from "./Art";
import usePresentation from "../../hooks/usePresentation";
import {
  useCallback,
  useMemo,
  useLayoutEffect,
  useContext,
  useRef,
  useState,
  useSyncExternalStore,
  type CSSProperties,
} from "react";
import type { GameResult, ResultRow, GameRequest } from "../../api/search";
import { plural } from "../../lib/resultDisplay";
import { describeScope, matchupStat } from "../../lib/search";
import { Settings } from "../../hooks/preferences";
import BoardTools from "./BoardTools";
import { boardOpponent } from "./presentation";
import { BoardDifference } from "./BoardDifference";
import { findRow } from "./leader";
import type { SampleRow } from "./logs";
import Person from "./Person";
import Chart from "./Chart";
import useGameLogs from "./useGameLogs";
import { useCollection } from "./collection";
import QuickBoard from "./QuickBoard";
import { families } from "./split";
import Share, { GameListShare } from "./Share";
import AnswerQuestion from "./AnswerQuestion";

import { cutoffLabel, lookbackNote } from "./gameScope";
import { cardText } from "./cardText";
import {
  requestedColumns,
  supportingAverage,
  tableColumns,
  name as subjectName,
} from "./boardColumns";
import { BoardHeadline } from "./BoardHeadline";
import FormatMenu from "./FormatMenu";
import Columns from "./Columns";

const desktop = window.matchMedia?.("(min-width:1200px)");
function watchDesktop(update: () => void) {
  desktop?.addEventListener?.("change", update);
  return () => desktop?.removeEventListener?.("change", update);
}
const isDesktop = () => !!desktop?.matches;

function boardSource(result: GameResult) {
  const requested = requestedColumns(result);
  return { requested, answer: answerFor(result, requested) };
}

export default function Board({
  result,
  save,
  bookmarked,
  manage,
  initialSize,
  edit,
  ask,
  refresh,
  apply,
  steps,
  wording,
  english,
  back,
}: {
  result: GameResult;
  save: () => void;
  bookmarked: boolean;
  manage?: React.ReactNode;
  initialSize?: number;
  edit: (draft?: GameRequest) => void;
  ask: (text: string) => void;
  refresh: () => void;
  apply: (q: GameRequest) => void;
  steps: SearchStep[];
  wording: string;
  english?: string;
  back?: () => void;
}) {
  const pendingAnswer = useAnswerPending();
  const { prefs, accent, update } = useContext(Settings);
  const [size, resize] = usePresentation(
      result,
      "size",
      initialSize ?? prefs.size,
    ),
    [start, page] = usePresentation(result, "page", 0);
  // Only the original result can opt into progressive log loading.
  // Collecting a previously incomplete table cannot turn it into a log.
  const original = useMemo(() => boardSource(result), [result]);
  const single = !!original.answer.gameSamples?.ordinary;
  const gameList = single && result.request.calculation === "games";
  const collection = useCollection(result, gameList ? 0 : size);
  const { data, busy, error, changed, more, cancel, retryAt } = collection;
  const coverage = useCoverageNotice(data);
  const resume = changed ? (
    <button onClick={refresh}>Run on latest data</button>
  ) : (
    <RetryButton until={retryAt} label="Resume" onClick={() => more()} />
  );
  const { requested, answer } = useMemo(
    () => (data === result ? original : boardSource(data)),
    [original, result, data],
  );
  const q = data.request;
  const lookback = single && lookbackNote(data);
  const [selected, inspect] = useState<SampleRow & { openGames?: boolean }>();
  const [lastViewed, markViewed] = usePresentation<number | undefined>(
    result,
    "lastViewed",
    undefined,
  );
  const [sort, order] = usePresentation(result, "sort", ""),
    [asc, direction] = usePresentation(result, "asc", false);
  const [find, filter] = usePresentation(result, "find", ""),
    [panel, open] = useState("");
  const [family, setFamily] = usePresentation(result, "family", "Compact");
  const [card, style] = usePresentation(result, "card", prefs.card);
  function changeTable(next: string) {
    setFamily(next);
    if (
      !requested.some((c) => c.key === sort) &&
      sort !== "Name" &&
      sort !== "GP"
    ) {
      order("");
      direction(false);
    }
  }
  const trigger = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => inspect(undefined), []);
  useLayoutEffect(() => {
    if (!selected) trigger.current?.focus({ preventScroll: true });
  }, [selected]);
  const wide = useSyncExternalStore(watchDesktop, isDesktop);
  const expanded =
    family === "Compact" &&
    q.rank &&
    !q.analysis &&
    q.calculation !== "record" &&
    (wide ||
      (sort.startsWith("line_") && !families.Compact.includes(sort.slice(5))));
  const cols = expanded
    ? tableColumns(data, requested, "Mine", [
        ...families.Compact,
        "minutes",
        "fg_pct",
        "fg3_pct",
        "ts_pct",
      ])
    : tableColumns(data, requested, family, prefs.mine);
  const projected = tableReadings(answer, cols);
  const separateGP =
    !(single && !q.analysis && q.calculation === "count") &&
    !cols.some((c) => c.key === "games");
  const name = (row: ResultRow) => {
    const x = answer.listing?.splits && answer.locate(row);
    return (
      (x && answer.listing?.splits?.names.get(x.drill)) ?? subjectName(row)
    );
  };
  const seen = new Set<string>();
  const collisions = new Set<string>();
  for (const row of data.rows) {
    const key = name(row);
    if (seen.has(key)) collisions.add(key);
    seen.add(key);
  }
  const pool = data.rows.map((row, drill) => ({
    row,
    drill,
    key: "group " + drill,
    result: data,
    label:
      name(row) +
      (collisions.has(name(row)) ? " #" + (row.player_id ?? row.team_id) : ""),
  }));
  const gameSource = useGameLogs(
    result,
    // Presets apply to the game records, even when counts and lists
    // carry no aggregate line from which to build extra table columns.
    family === "Compact"
      ? undefined
      : single
        ? family === "Mine"
          ? prefs.mine
          : families[family]
        : cols.map((c) => c.metric),
    single ? pool[0] : undefined,
  );
  const rememberPanel = useDetailHistory(
    "nbaPerson",
    (prior: SampleRow & { openGames?: boolean }) => {
      if (selected) return true;
      const item = pool[prior.drill];
      if (
        pendingAnswer ||
        !trigger.current?.isConnected ||
        item?.row !== prior.row
      )
        return false;
      inspect({ ...item, openGames: prior.openGames });
      return true;
    },
  );
  function show(
    item: SampleRow,
    button?: HTMLButtonElement,
    openGames = false,
  ) {
    if (pendingAnswer) return;
    markViewed(item.drill);
    if (button) trigger.current = button;
    const detail = openGames ? { ...item, openGames } : item;
    rememberPanel(detail);
    inspect(detail);
    if (!single) gameSource.preview(item);
  }
  function gameCount(item: SampleRow) {
    const n = item.row.sample.performances;
    return n ? (
      <button
        className="openGames"
        aria-haspopup="dialog"
        disabled={pendingAnswer}
        type="button"
        aria-label={"Game log for " + item.label + ", " + plural(n, "game")}
        onClick={(e) => show(item, e.currentTarget, true)}
      >
        {n}
        <Icon name="forward" size={12} />
      </button>
    ) : (
      0
    );
  }
  const total =
    q.limit && !q.include_ties
      ? Math.min(data.group_count, q.limit)
      : data.group_count;
  const primary = cols[0],
    leader = data.rows[0];
  const sorted = pool.slice();
  const column = cols.find((c) => c.key === sort);
  if (sort && !data.has_more)
    sorted.sort((a, b) => {
      const value = (r: ResultRow) =>
        column
          ? column.get(r)
          : sort === "GP"
            ? r.sample.performances
            : name(r);
      const x = value(a.row),
        y = value(b.row);
      return (
        (x == null || y == null
          ? Number(x == null) - Number(y == null)
          : (x > y ? 1 : x < y ? -1 : 0) * (asc ? 1 : -1)) || a.drill - b.drill
      );
    });
  function sortBy(key: string) {
    if (changed) return;
    order(key);
    direction(
      !sort && key === primary.key && q.rank
        ? q.rank === "desc"
        : key === sort
          ? !asc
          : key === "Name",
    );
    page(0);
    if (data.has_more) more();
  }
  const index = findRow(sorted, find);
  const board = useRef<HTMLTableElement>(null);
  const offset = index >= 0 ? Math.floor(index / size) * size : start;
  const visible = sorted.slice(offset, offset + size);
  const header = (key: string, title: string, description?: string) => (
    <th
      scope="col"
      key={key}
      className={
        key === "Name"
          ? "identity"
          : key === primary.key
            ? "featured"
            : requested.some((c) => c.key === key)
              ? "requested"
              : ""
      }
      aria-sort={
        !sort && key === primary.key && q.rank
          ? q.rank === "desc"
            ? "descending"
            : "ascending"
          : sort === key && !data.has_more
            ? asc
              ? "ascending"
              : "descending"
            : "none"
      }
    >
      <button aria-description={description} onClick={() => sortBy(key)}>
        {title}
        {!sort && key === primary.key && q.rank ? (
          <span aria-hidden="true">{q.rank === "desc" ? " ↓" : " ↑"}</span>
        ) : sort === key && !data.has_more ? (
          asc ? (
            " ↑"
          ) : (
            " ↓"
          )
        ) : (
          ""
        )}
      </button>
    </th>
  );
  function toggle(k: string) {
    open(panel === k ? "" : k);
  }
  const ranked = !!q.rank;
  const teams = sampleClubs(leader);
  const team =
    ((!ranked && total === 1) ||
      (ranked && leader.rank === 1 && leader.tied === 1 && data.complete)) &&
    teams.length === 1
      ? teams[0]
      : undefined;
  // Detail, trend and Share consume the same row key and lazy reader.
  // Keep Board's existing label collision handling and panel navigation.
  const files =
    (answer.rankedSamples ?? answer.listing?.drills)?.flatMap((x) => {
      const item = pool[x.drill];
      if (item?.row !== x.row) return [];
      const label = answer.ranking?.entry?.get(x).label ?? item.label;
      return gameSeries({ ...item, label }, gameSource, refresh);
    }) ?? [];
  const plots = sampleTrends(answer, files);
  const canCompare = answer.comparison === "subjects";
  const chartable =
    (!single || answer.canTrend) &&
    !ranked &&
    (canCompare || total <= 12) &&
    !data.has_more &&
    data.rows.every(
      (r) =>
        r.sample.performances > 0 &&
        ["pts", "ast", "reb"].some(
          (k) => (single ? supportingAverage(r, k) : r.line?.[k]) != null,
        ),
    );
  const summary = () => {
    const rows = sorted.map((x) => x.row);
    if (!single || leader.game_ids.length >= leader.sample.performances)
      return { ...data, rows };
    const games = gameSource.logs[pool[0].key]?.games;
    if (games)
      return {
        ...data,
        rows: [{ ...leader, game_ids: games.map((g) => g.game_id) }],
      };
    return {
      ...data,
      rows,
      ...fileNotes(
        data,
        "Summary includes " +
          leader.game_ids.length +
          " of " +
          leader.sample.performances +
          " game IDs. Select Game log for all games.",
      ),
    };
  };
  const opponent = boardOpponent(data, total);
  const { relative, gaps } = answer;
  const formulas =
    single || (canCompare && (answer.rows.length > 2 || gaps.size > 0))
      ? requested.filter((c) => c.fraction && efficiency(c.metric))
      : [];
  const heading =
    answer.listing?.heading ??
    (answer.population?.empty
      ? (q.subject === "team" ? "Team" : "Player") + " results"
      : ranked
        ? (answer.ranking?.heading ??
          (primary.key === "games" && answer.rankingBy
            ? answer.rankingBy.title
            : q.rank === "asc"
              ? "Lowest " + primary.title
              : primary.basis === "average" && primary.metric === "pts"
                ? "Scoring leaders"
                : primary.title + " leaders"))
        : answer.subjects && q.limit && total < answer.ids.length
          ? "Limited results"
          : total === 1 &&
              (q.subject === "team" ? q.team_ids : q.player_ids)?.length !== 2
            ? opponent
              ? name(leader) + " vs " + opponent
              : "Stat line"
            : "Comparison");
  return (
    <div className="explore" style={{ "--ink": accent(team) } as CSSProperties}>
      <AnswerQuestion
        actions={{
          save,
          bookmarked,
          sharing: panel === "share",
          expanded: panel === "more",
          share: () => toggle("share"),
          more: () => toggle("more"),
        }}
        title={
          !english && answer.listing
            ? answer.listing.standalone
            : !english && answer.comparisonText
              ? answer.comparisonText.caption
              : !english && answer.ranking
                ? answer.ranking.standalone
                : !english && requested.length > 3
                  ? [
                      requested
                        .slice(0, 3)
                        .map((c) => c.title)
                        .join(" · ") +
                        " + " +
                        (requested.length - 3) +
                        " more",
                      describeScope(q, data.identities, false, false),
                    ].join(" · ")
                  : wording
        }
        english={english}
        request={q}
        editing={panel === "question"}
        change={() => toggle("question")}
        quick={() => toggle("quick")}
        edit={() => edit()}
        back={back}
        ask={ask}
      />
      {panel === "quick" && (
        <QuickBoard
          result={result}
          apply={apply}
          cancel={() => toggle("quick")}
          edit={edit}
        />
      )}
      <div className="layout">
        <AnswerCard result={data} className={"answerCard " + card}>
          <BoardHeadline
            answer={answer}
            result={data}
            columns={requested}
            style={card}
            heading={heading}
            total={total}
          />
          {!coverage?.atCutoff && <CoverageWarning note={coverage?.text} />}
          <footer>
            {coverage?.atCutoff && (
              <small role="status" className="leagueUpdate">
                {cardText(coverage.text)}
              </small>
            )}
          </footer>
          {panel === "mine" && (
            <Columns
              initial={prefs.mine}
              featured={requested}
              record={q.calculation === "record"}
              apply={(mine) => {
                update({ mine });
                changeTable("Mine");
                open("");
              }}
              cancel={() => open("more")}
            />
          )}
          {panel === "more" && (
            <FormatMenu
              steps={steps}
              close={() => open("")}
              quick={() => open("quick")}
              back={back}
              edit={() => edit()}
              manage={manage}
              style={style}
              summary={wording}
              card={card}
              table={{ family, select: changeTable, mine: () => open("mine") }}
            />
          )}
          {panel === "share" &&
            (gameList ? (
              <GameListShare
                item={pool[0]}
                source={gameSource}
                english={english}
                wording={wording}
                close={() => toggle("share")}
              />
            ) : (
              <Share
                facts={answer}
                shooting={answer.shooting ?? null}
                collection={data.has_more ? collection : undefined}
                selfContainedCard
                key={sort + asc}
                result={result}
                logs={
                  files.length
                    ? { series: files }
                    : chartable || single
                      ? {
                          samples: pool,
                          source: gameSource,
                          refresh,
                        }
                      : undefined
                }
                wording={
                  answer.listing?.standalone ??
                  answer.ranking?.standalone ??
                  answer.comparisonText?.standalone ??
                  answer.single?.standalone ??
                  wording
                }
                english={english}
                label={
                  heading +
                  (sort
                    ? " · Sorted by " +
                      (column?.title || sort) +
                      (asc ? " ascending" : " descending")
                    : "")
                }
                close={() => toggle("share")}
                data={summary()}
                grid={{
                  art: sorted.map(({ row: r }) => ({
                    ...rowArt(r, q),
                    column: q.subject === "team" ? "Team" : "Player",
                    kind:
                      prefs.art === "Headshots" && r.player_id
                        ? "thumbnail"
                        : "mark",
                  })),
                  columns: [
                    ...(ranked ? [{ name: "#", fixed: true }] : []),
                    {
                      name: q.subject === "team" ? "Team" : "Player",
                      identity: true,
                      fixed: true,
                    },
                    ...(separateGP ? [{ name: "GP", fixed: true }] : []),
                    ...projected.columns,
                  ],
                  rows: sorted.map(({ row: r }) => [
                    ...(ranked ? [rankMark(r)] : []),
                    name(r),
                    ...(separateGP ? [String(r.sample.performances)] : []),
                    ...projected.values(r),
                  ]),
                }}
              />
            ))}
        </AnswerCard>
        <section className="evidence">
          {single ? (
            <SingleLog
              item={pool[0]}
              source={gameSource}
              refresh={refresh}
              details={(button) => show(pool[0], button)}
            />
          ) : (
            <>
              <div className="spread">
                <div>
                  <h3>
                    {heading}
                    {requested.length > 3 &&
                      " · " + requested.length + " measures"}
                  </h3>
                  {(separateGP ||
                    cols.some(
                      (c) =>
                        c.key === "games" &&
                        pool.some(
                          ({ row }) =>
                            row.sample.performances &&
                            row.sample.performances === c.get(row),
                        ),
                    )) && <GameHint answer={answer} target="GP" />}
                </div>
                {total > 10 ? (
                  <button
                    type="button"
                    className="boardDepth"
                    aria-pressed={family !== "Compact"}
                    onClick={() =>
                      changeTable(family === "Compact" ? "Extended" : "Compact")
                    }
                  >
                    {family === "Compact" ? "More stats" : "Compact"}{" "}
                    <Icon name="forward" size={13} />
                  </button>
                ) : (
                  <small>
                    {plural(total, q.subject === "team" ? "team" : "player")}
                  </small>
                )}
              </div>
              {total > 10 && (
                <BoardTools
                  count={total}
                  noun={q.subject === "team" ? "team" : "player"}
                  size={size}
                  resize={(n) => {
                    resize(n);
                    page(0);
                    more(n);
                  }}
                  index={index}
                  needMore={!!data.has_more && !error && !busy}
                  more={() => more()}
                  find={find}
                  filter={filter}
                  focusMatch={() => {
                    const target =
                      board.current?.querySelector<HTMLButtonElement>(
                        'tr[aria-selected="true"] th button',
                      );
                    target?.focus();
                    target?.scrollIntoView?.({
                      block: "center",
                      inline: "nearest",
                    });
                  }}
                />
              )}
              {find && index < 0 && !data.has_more && (
                <p>No match in this result</p>
              )}
              {busy && panel !== "share" && (
                <p role="status">
                  Loading results · {pool.length} of {total}{" "}
                  <button onClick={cancel}>Cancel</button>
                </p>
              )}
              {error && panel !== "share" && (
                <p role="alert" className="collectionStatus">
                  {error}
                  {resume}
                </p>
              )}
              <WideTable owner={result} label="results">
                <table
                  ref={board}
                  className="board"
                  data-ranked={ranked}
                  data-compact={family === "Compact" && cols.length <= 3}
                >
                  <thead>
                    <tr>
                      {ranked && <th>#</th>}
                      {header(
                        "Name",
                        answer.listing?.splits?.caption ??
                          (q.subject === "team" ? "Team" : "Player"),
                      )}
                      {separateGP && header("GP", "GP", "Games played")}
                      {cols.map((c) => header(c.key, c.title, c.description))}
                    </tr>
                  </thead>
                  <tbody>
                    {visible.map((item, i) => {
                      const r = item.row;
                      const clubs = sampleClubs(r);
                      const badge =
                        prefs.art === "Headshots" && r.player_name
                          ? r.player_name
                              .split(" ")
                              .map((t) => t[0])
                              .slice(0, 2)
                              .join("")
                          : clubs.length > 2
                            ? clubs.length + " teams"
                            : clubs.join("/") || "";
                      return (
                        <tr
                          key={item.drill}
                          data-viewed={item.drill === lastViewed || undefined}
                          aria-selected={offset + i === index}
                        >
                          {ranked && <td>{rankMark(r, true)}</td>}
                          <th scope="row">
                            <button
                              aria-label={[name(r), clubs.join(" / ")]
                                .filter(Boolean)
                                .join(" · ")}
                              title={"View details for " + name(r)}
                              aria-haspopup="dialog"
                              aria-description="Open overview, game log, stats and comparison"
                              disabled={pendingAnswer}
                              onClick={(e) => show(item, e.currentTarget)}
                            >
                              {badge && (
                                <span
                                  style={
                                    {
                                      "--ink": accent(
                                        clubs.length === 1
                                          ? clubs[0]
                                          : undefined,
                                      ),
                                    } as CSSProperties
                                  }
                                >
                                  <Art
                                    {...rowArt(r, q)}
                                    kind={
                                      prefs.art === "Headshots" && !!r.player_id
                                        ? "thumbnail"
                                        : "mark"
                                    }
                                    label={badge}
                                  />
                                </span>
                              )}{" "}
                              <span className="boardName">{name(r)}</span>
                            </button>
                          </th>
                          {separateGP && <td>{gameCount(item)}</td>}
                          {cols.map((k, j) => {
                            const { text, detail } = projected.cell(r, k);
                            return (
                              <td
                                key={k.key}
                                className={
                                  !j
                                    ? "featured"
                                    : j < requested.length
                                      ? "requested"
                                      : ""
                                }
                              >
                                {k.key === "games" &&
                                k.get(r) === r.sample.performances
                                  ? gameCount(item)
                                  : text}
                                {detail && (
                                  <small className="shotVolume">{detail}</small>
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </WideTable>
              {(total > size || offset > 0) && (
                <nav className="spread">
                  <button
                    disabled={!offset}
                    onClick={() => {
                      filter("");
                      page(offset - size);
                    }}
                  >
                    Previous
                  </button>
                  {offset + 1}–{offset + visible.length} of {total}
                  <button
                    disabled={offset + size >= total || busy}
                    onClick={() => {
                      filter("");
                      page(offset + size);
                      more(offset + 2 * size);
                    }}
                  >
                    Next
                  </button>
                </nav>
              )}
            </>
          )}
          <nav className="spread">
            {(chartable ||
              answer.listing?.chart ||
              answer.ranking?.chart ||
              plots.length > 0) && (
              <button
                aria-expanded={panel === "chart"}
                onClick={() => toggle("chart")}
              >
                <Icon name="chart" size={16} />
                {panel === "chart" ? "Hide chart" : "Show chart"}
              </button>
            )}
            {["What counted?", "Follow up"].map((v) => (
              <button
                key={v}
                data-follow={v === "Follow up" || undefined}
                aria-expanded={panel === v}
                onClick={() => toggle(v)}
              >
                <Icon name={v === "Follow up" ? "follow" : "info"} size={16} />
                {v}
              </button>
            ))}
          </nav>
          {panel === "chart" &&
            (answer.listing?.chart ||
            answer.ranking?.chart ||
            plots.length > 0 ? (
              <AnswerChart answer={answer} plots={plots} />
            ) : (
              <Chart
                answer={answer}
                rows={pool}
                source={gameSource}
                refresh={refresh}
                reveal={
                  pendingAnswer
                    ? undefined
                    : (item) =>
                        show(item, document.activeElement as HTMLButtonElement)
                }
              />
            ))}
          {panel === "What counted?" && (
            <section className="sampleNotes">
              <p>{describeScope(q, data.identities)}</p>
              {lookback && <p>{lookback}</p>}
              {ranked &&
              (q.calculation === "average" || primary.basis === "average") ? (
                <p>
                  Ranks and cutoffs use unrounded values. Two averages can look
                  the same and still have different ranks.
                </p>
              ) : null}
              {single ? (
                <p>
                  Each row opens the full box score. Sorting uses all qualifying
                  games.
                </p>
              ) : (
                <p>Choose a row to see the games behind it.</p>
              )}
              {single &&
                !q.analysis &&
                ["games", "count"].includes(q.calculation) && (
                  <button
                    type="button"
                    onClick={() =>
                      apply({
                        ...q,
                        group_by:
                          q.subject === "team"
                            ? ["team", "venue"]
                            : "player_venue",
                        rank: null,
                        limit: null,
                        include_ties: undefined,
                      })
                    }
                  >
                    Split by venue
                  </button>
                )}
              <details>
                <summary>Calculation details</summary>
                {!!formulas.length &&
                  pool.map(({ row, label, key }) => (
                    <p key={key}>
                      {!single && <b>{label}</b>}
                      <SplitBasis q={q} row={row} columns={formulas} />
                    </p>
                  ))}
                {data.notes
                  .filter((n) => !tagged(data, n, "default_regular"))
                  .map((note) => (
                    <p key={note}>{note}</p>
                  ))}
                {canCompare && !q.analysis && q.calculation === "average" && (
                  <ul>
                    {pool.map(
                      ({ row, label }) =>
                        row.sample.total != null && (
                          <li key={label}>
                            {label} · {row.sample.total} {matchupStat(q.metric)}{" "}
                            in {plural(row.sample.performances, "game")}
                          </li>
                        ),
                    )}
                  </ul>
                )}
                <p>
                  {data.matched.performances} matched ·{" "}
                  {data.qualified.performances} qualifying ·{" "}
                  {data.qualified_group_count ?? data.group_count} groups
                </p>
                {q.analysis?.top && (
                  <p>
                    Top {q.analysis.top} ranks including cutoff ties ·{" "}
                    {data.extra_ties ?? 0} extra rows
                  </p>
                )}
                {canCompare && gaps.size > 0 && (
                  <>
                    {(answer.measures.length === 1 ||
                      !Array.from(gaps.values()).some((g) => g.rounding)) && (
                      <p>Differences use unrounded results.</p>
                    )}
                    {answer.measures.length > 1 && (
                      <>
                        <h4>Differences</h4>
                        <BoardDifference
                          answer={answer}
                          measures={answer.measures}
                        />
                      </>
                    )}
                  </>
                )}
                {relative && (
                  <>
                    <h4>Relative change</h4>
                    <p>
                      {relative.first} relative to {relative.second}. A zero
                      baseline has no defined percent change.
                    </p>
                    {relative.entries.map((c) => (
                      <p key={c.key}>
                        {c.label} · {c.text}
                      </p>
                    ))}
                  </>
                )}
                <p>
                  {cutoffLabel(data)} · {data.generation}
                </p>
              </details>
              <button type="button" onClick={() => open("quick")}>
                Quick edit
              </button>
            </section>
          )}
          {panel === "Follow up" && (
            <FollowUp
              current={q}
              changes={(text) => gameChanges(q, text)}
              examples={gamePrompts(q)}
              close={() => open("")}
              apply={apply}
              edit={() => open("quick")}
            />
          )}
          {selected && (
            <Person
              item={selected}
              startStats={single}
              startGames={selected.openGames}
              cols={cols}
              close={close}
              peers={sorted}
              total={total}
              source={gameSource}
              wording={wording}
              busy={busy}
              error={error}
              retryAt={retryAt}
              more={() => more()}
              incomplete={data.has_more}
              refresh={refresh}
              openSearch={apply}
            />
          )}
        </section>
      </div>
    </div>
  );
}
