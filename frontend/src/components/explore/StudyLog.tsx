import { useMemo } from "react";
import type { StudyResult } from "../../api/study";
import type { StudyTarget, StudyAppearance } from "./studyGames";
import useGameLogs, { type useLogPages, type LogTarget } from "./useGameLogs";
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
  ...details
}: Details & { item: SampleRow }) {
  const source = useGameLogs(item.result, undefined, item);
  const log = source.logs[item.label];
  return (
    <SampleLog
      {...details}
      source={source}
      item={item}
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
  const records = log?.games ?? log?.partial;
  const games = useMemo(() => records?.map((x) => x.game), [records]);
  const stage = item.stage,
    result: StudyResult = item.result;
  const origin = useMemo(
    () => ({
      generation: result.generation,
      request: stage,
      caption,
      records: records ?? [],
    }),
    [result.generation, stage, caption, records],
  );
  return (
    <SampleLog
      item={item}
      source={source}
      games={games}
      origin={origin}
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
  origin,
  metric,
  columns,
  open,
  show,
  refresh,
}: Details & {
  item: I;
  source: ReturnType<typeof useLogPages<I, unknown>>;
  games?: Game[];
  origin: GameOrigin;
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
      {open ? "Hide stats" : "Full stat line"}{" "}
      <Icon name={open ? "up" : "down"} size={14} />
    </button>
  );
  const busy = source.pending.includes(key);
  const totals =
    open && !("caption" in origin)
      ? Object.entries(origin.rows[0].sample.totals ?? {}).filter(
          ([key, v]) => Object.hasOwn(labels, key) && typeof v === "number",
        )
      : [];
  const details = open ? (
    totals.length ? (
      <section className="periodDetails">
        <h3>
          {!("caption" in origin) && (origin.request.period || "Streak")} totals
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
  return (
    <div className="singleLog">
      {games ? (
        <GameLog
          action={button}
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
          <div className="spread">
            <strong>{open ? "Stat line" : "Game log"}</strong>
            {button}
          </div>
          {details}
        </>
      )}
      {source.stale || log?.error || busy ? (
        <LogProgress source={source} item={item} refresh={refresh} />
      ) : (
        !games && <p role="status">Loading games…</p>
      )}
    </div>
  );
}
