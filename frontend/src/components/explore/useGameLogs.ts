import { useEffect, useMemo, useRef, useState } from "react";
import type { Game, GameResult } from "../../api/search";
import { ApiRequestError } from "../../api/requestError";
import usePresentation from "../../hooks/usePresentation";
import { logReader, type SampleRow, type LogView } from "./logs";

type Log = {
  open?: boolean;
  view?: LogView;
  games?: Game[];
  partial?: Game[];
  error?: string;
  retryAt?: number;
};
/** One verified copy per row and answer. A table, chart, panel and export
 * can read it independently without issuing another drill. */
export default function useGameLogs(result: GameResult, columns?: string[]) {
  const read = useMemo(() => logReader(result), [result]);
  const [logs, set] = usePresentation<Record<string, Log>>(result, "logs", {});
  const [pending, queue] = useState<string[]>([]);
  const requests = useRef(new Map<string, AbortController>());
  const [stale, mark] = usePresentation(result, "staleLogs", false);
  useEffect(() => {
    const active = requests.current;
    return () => {
      active.forEach((c) => c.abort());
      active.clear();
    };
  }, []);
  function update(key: string, patch: Partial<Log>) {
    set((old) => ({ ...old, [key]: { ...old[key], ...patch } }));
  }
  function expand(item: SampleRow, open = true, background = false) {
    const key = item.key ?? item.label;
    if (!background) update(key, { open });
    if (
      (!open && !background) ||
      logs[key]?.games ||
      requests.current.has(key) ||
      stale
    )
      return;
    if ((logs[key]?.retryAt ?? 0) > Date.now()) return;
    const controller = new AbortController();
    requests.current.set(key, controller);
    queue((old) => [...old, key]);
    update(key, { error: undefined });
    const signal = AbortSignal.any([
      controller.signal,
      AbortSignal.timeout(30000),
    ]);
    read(item, signal, logs[key]?.partial, (partial) => {
      if (!controller.signal.aborted) update(key, { partial });
    })
      .then((games) => {
        if (!controller.signal.aborted)
          update(key, { games, partial: undefined, retryAt: undefined });
      })
      .catch((e) => {
        if (controller.signal.aborted) return;
        if (e instanceof ApiRequestError && e.code === "generation_changed") {
          requests.current.forEach((c) => c.abort());
          requests.current.clear();
          queue([]);
          set((old) =>
            Object.fromEntries(
              Object.entries(old).map(([id, log]) => [
                id,
                { ...log, partial: undefined },
              ]),
            ),
          );
          mark(true);
        }
        update(key, {
          retryAt: e instanceof ApiRequestError ? e.retryAt : undefined,
          error: signal.aborted ? "The game log timed out." : e.message,
        });
      })
      .finally(() => {
        if (requests.current.get(key) === controller) {
          requests.current.delete(key);
          queue((old) => old.filter((s) => s !== key));
        }
      });
  }
  function cancel(key: string) {
    const active = requests.current.get(key);
    if (active) {
      active.abort();
      requests.current.delete(key);
      queue((old) => old.filter((s) => s !== key));
      update(key, { error: "Stopped loading these games." });
    }
  }
  return {
    columns,
    logs,
    pending,
    expand,
    cancel,
    stale,
    view: (key: string, view: LogView) => update(key, { view }),
  };
}

export type GameLogs = ReturnType<typeof useGameLogs>;
