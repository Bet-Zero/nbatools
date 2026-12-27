import RetryButton from "../RetryButton";
import type { LogTarget, useLogPages } from "./useGameLogs";

// A single retry deadline and cancel action follow the sample across every view.
export default function LogProgress<I extends LogTarget>({
  source,
  item,
  resume,
  stop,
  refresh,
}: {
  source: ReturnType<typeof useLogPages<I, unknown>>;
  item: I;
  resume?: () => void;
  stop?: () => void;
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
      ("total" in item ? item.total : item.row.sample.performances) +
      " games verified. "
    : "";
  if (log?.error || !source.pending.includes(key))
    return (
      <p role="alert">
        {log?.error || "Game loading was interrupted."} {progress}
        <RetryButton
          label={progress ? "Resume" : "Retry"}
          until={log?.retryAt}
          onClick={resume ?? (() => source.expand(item, false, true))}
        />
      </p>
    );
  return (
    <p role="status">
      {progress || "Loading games… "}
      <button onClick={stop ?? (() => source.cancel(key))}>Stop</button>
    </p>
  );
}
