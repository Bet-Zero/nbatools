import RetryButton from "../RetryButton";
import type { GameLogs } from "./useGameLogs";
import type { SampleRow } from "./logs";

// A single retry deadline and cancel action follow the sample across every view.
export default function LogProgress({
  source,
  item,
  refresh,
}: {
  source: GameLogs;
  item: SampleRow;
  refresh: () => void;
}) {
  const key = item.key ?? item.label;
  const log = source.logs[key];
  if (source.stale)
    return (
      <p role="alert">
        The data changed. <button onClick={refresh}>Run on latest data</button>
      </p>
    );
  const progress = log?.partial
    ? log.partial.length +
      " of " +
      item.row.sample.performances +
      " games verified. "
    : "";
  if (log?.error || !source.pending.includes(key))
    return (
      <p role="alert">
        {log?.error || "Game loading was interrupted."} {progress}
        <RetryButton
          label={progress ? "Resume" : "Retry"}
          until={log?.retryAt}
          onClick={() => source.expand(item, false, true)}
        />
      </p>
    );
  return (
    <p role="status">
      {progress || "Loading games… "}
      <button onClick={() => source.cancel(key)}>Stop</button>
    </p>
  );
}
