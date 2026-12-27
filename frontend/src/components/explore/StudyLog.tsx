import { useMemo } from "react";
import type { TiedTarget } from "./tiedGames";
import type { StudyResult } from "../../api/study";
import type { StudyTarget, StudyAppearance } from "./studyGames";
import type { GameLogs, useLogPages, LogTarget } from "./useGameLogs";
import type { Game } from "../../api/search";
import type { GameOrigin } from "./GameScore";
import { gameLabel, logMetric, type SampleRow } from "./logs";
import { GameLog } from "./Games";
import LogProgress from "./LogProgress";
import Icon from "./Icon";
import { amount, basketballNumber } from "../../lib/resultDisplay";
import { labels } from "./split";
import "./player.css";

type Details = { open: boolean; show: () => void; refresh: () => void };

export function SubjectLog({
  item,
  source,
  ...details
}: Details & { item: SampleRow | TiedTarget; source: GameLogs }) {
  const log = source.logs[item.label];
  return (
    <SampleLog
      {...details}
      source={source}
      item={item}
      ranking={"total" in item}
      origin={item.result}
      games={log?.games ?? log?.partial}
      metric={logMetric(item.result)}
    />
  );
}

export default function StudyLog({
  item,
  source,
  caption,
  open,
  show,
  refresh,
}: Details & {
  item: StudyTarget;
  source: ReturnType<typeof useLogPages<StudyTarget, StudyAppearance>>;
  caption: string;
}) {
  const key = item.label,
    log = source.logs[key];
  // A frequency drill arrives in source order. The hook retains progress
  // for retries, but the user needs the complete chronology before sorting.
  const flag = item.frequency?.matched;
  const records = log?.games ?? (flag ? undefined : log?.partial);
  const matching = useMemo(
    () =>
      flag && records
        ? new Set(
            records
              .filter((record) => record.context?.[flag] === 1)
              .map((r) => r.game),
          )
        : undefined,
    [flag, records],
  );
  const games = useMemo(() => records?.map((x) => x.game), [records]);
  const stage = item.stage,
    result: StudyResult = item.result;
  const origin = useMemo(
    () => ({
      generation: result.generation,
      request: stage,
      caption,
      evidenceFields: item.evidenceFields,
      matching,
      records: records ?? [],
    }),
    [result.generation, stage, caption, records, item.evidenceFields, matching],
  );
  return (
    <SampleLog
      item={item}
      source={source}
      games={games}
      origin={origin}
      matching={matching}
      metric={item.fields[0]}
      columns={item.fields}
      open={open}
      show={show}
      refresh={refresh}
    />
  );
}

function SampleLog<I extends LogTarget>({
  item,
  source,
  games,
  matching,
  origin,
  ranking,
  metric,
  columns,
  open,
  show,
  refresh,
}: Details & {
  item: I;
  source: ReturnType<typeof useLogPages<I, unknown>>;
  games?: Game[];
  matching?: Set<Game>;
  origin: GameOrigin;
  ranking?: boolean;
  metric: string;
  columns?: string[];
}) {
  const key = item.key ?? item.label,
    log = source.logs[key];
  const button = (
    <button
      type="button"
      className="openLine"
      aria-expanded={open}
      onClick={show}
    >
      {ranking
        ? open
          ? "Back to games"
          : "Ranked games"
        : open
          ? "Hide stats"
          : "Full stat line"}{" "}
      <Icon name={open ? "up" : "down"} size={14} />
    </button>
  );
  const busy = source.pending.includes(key);
  const totals =
    open && !ranking && !("caption" in origin) && !origin.request.analysis
      ? Object.entries(origin.rows[0].sample.totals ?? {}).filter(
          ([key, v]) => Object.hasOwn(labels, key) && typeof v === "number",
        )
      : [];
  const details = open ? (
    totals.length ? (
      <section className="periodDetails">
        <h3>
          {!("caption" in origin) &&
            (origin.request.period
              ? origin.request.period + " totals"
              : origin.request.sequence
                ? "Streak totals"
                : origin.rows[0].group?.game
                  ? "Game totals"
                  : "Totals for confirmed games")}
        </h3>
        <div className="profileNumbers">
          {totals.map(([k, v]) => (
            <div key={k}>
              <small>{gameLabel(k)}</small>
              {k === "minutes" ? basketballNumber(Number(v)) : amount(v)}
            </div>
          ))}
        </div>
      </section>
    ) : (
      <></>
    )
  ) : undefined;
  const progress =
    source.stale || log?.error || busy || (!games && log?.partial) ? (
      <LogProgress source={source} item={item} refresh={refresh} />
    ) : (
      !games && <p role="status">Loading games…</p>
    );
  return (
    <div className="singleLog">
      {games ? (
        <GameLog
          progress={progress}
          action={button}
          matching={matching}
          details={details}
          columns={columns}
          metric={metric}
          games={games}
          result={origin}
          view={log?.view}
          onView={(view) => source.view(key, view)}
          continuation={source.continuation(item)}
        />
      ) : (
        <>
          {!ranking && (
            <div className="spread">
              <strong>{open ? "Stat line" : "Game log"}</strong>
              {button}
            </div>
          )}
          {details}
        </>
      )}
      {!games && progress}
    </div>
  );
}
