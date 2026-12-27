import { useMemo } from "react";
import type { StudyResult } from "../../api/study";
import type { StudyTarget, StudyAppearance } from "./studyGames";
import type { useLogPages } from "./useGameLogs";
import { GameLog } from "./Games";
import LogProgress from "./LogProgress";
import Icon from "./Icon";

export default function StudyLog({
  item,
  source,
  caption,
  open,
  show,
  refresh,
}: {
  item: StudyTarget;
  source: ReturnType<typeof useLogPages<StudyTarget, StudyAppearance>>;
  caption: string;
  open: boolean;
  show: () => void;
  refresh: () => void;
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
  return (
    <div className="singleLog">
      {games ? (
        <GameLog
          action={button}
          columns={item.fields}
          metric={item.fields[0]}
          games={games}
          result={origin}
          view={log?.view}
          onView={(view) => source.view(key, view)}
          continuation={source.continuation(item)}
        />
      ) : (
        <div className="spread">
          <strong>Game log</strong>
          {button}
        </div>
      )}
      {source.stale || log?.error || busy ? (
        <LogProgress source={source} item={item} refresh={refresh} />
      ) : (
        !games && <p role="status">Loading games…</p>
      )}
    </div>
  );
}
