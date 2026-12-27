import type { GameLogs } from "./useGameLogs";
import { GameLog } from "./Games";
import { logMetric, type SampleRow } from "./logs";
import LogProgress from "./LogProgress";
import { useAnswerPending } from "../../hooks/useSearch";
import Icon from "./Icon";

export default function SingleLog({
  item,
  source,
  refresh,
  details,
}: {
  item: SampleRow;
  source: GameLogs;
  refresh: () => void;
  details: (opener: HTMLButtonElement) => void;
}) {
  const key = item.key ?? item.label;
  const log = source.logs[key];
  const games = log?.games ?? log?.partial;
  const busy = source.pending.includes(key);
  const action = (
    <button
      type="button"
      className="openLine"
      disabled={useAnswerPending()}
      onClick={(e) => details(e.currentTarget)}
    >
      Full stat line <Icon name="forward" size={14} />
    </button>
  );
  const progress =
    source.stale || log?.error || busy ? (
      <LogProgress item={item} source={source} refresh={refresh} />
    ) : (
      !games && <p role="status">Loading games…</p>
    );
  return (
    <div className="singleLog">
      {games ? (
        <GameLog
          progress={progress}
          action={action}
          columns={source.columns}
          games={games}
          metric={logMetric(item.result)}
          result={item.result}
          view={log?.view}
          onView={(view) => source.view(key, view)}
          continuation={source.continuation(item)}
        />
      ) : (
        <div className="spread">
          <strong>Game log</strong>
          {action}
        </div>
      )}
      {!games && progress}
    </div>
  );
}
