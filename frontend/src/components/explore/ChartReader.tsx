import { useEffect, useEffectEvent, useState, type ReactNode } from "react";
import { useLogConsumer } from "./useGameLogs";

// Own one demand for the entire sample while this chart is visible.
// A retry replaces that demand. Stopping, switching or hiding the chart
// must not withdraw a log page or export being read at the same time.
export default function ChartReader({
  collect,
  progress,
}: {
  collect: () => () => void;
  progress: (stop: () => void, resume: () => void) => ReactNode;
}) {
  const { stop, startWith } = useLogConsumer();
  const [phase, change] = useState<"scheduled" | "loading" | "stopped">(
    "scheduled",
  );
  function resume() {
    startWith(collect);
    change("loading");
  }
  const begin = useEffectEvent(resume);
  useEffect(() => {
    // Match the log's deferred acquisition in Strict Mode.
    const timer = setTimeout(begin, 0);
    return () => clearTimeout(timer);
  }, []);
  if (phase === "scheduled") return <p role="status">Loading chart…</p>;
  if (phase === "stopped")
    return (
      <p role="status">
        Chart loading stopped.{" "}
        <button type="button" onClick={resume}>
          Resume
        </button>
      </p>
    );
  return progress(() => {
    stop();
    change("stopped");
  }, resume);
}
