import { useEffect, useMemo, useRef, useState } from "react";
import type { Game, GameResult } from "../../api/search";
import { ApiRequestError } from "../../api/requestError";
import usePresentation from "../../hooks/usePresentation";
import { logPageSize, logReader, type SampleRow, type LogView } from "./logs";

type PendingLog = {
  controller: AbortController;
  target: number;
  work: Promise<boolean>;
};
export type Continuation = {
  total: number;
  loading: boolean;
  load: (complete?: boolean) => Promise<boolean>;
  error?: string;
  retryAt?: number;
  changed?: boolean;
};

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
  const requests = useRef(new Map<string, PendingLog>());
  const [stale, mark] = usePresentation(result, "staleLogs", false);
  useEffect(() => {
    const active = requests.current;
    return () => {
      active.forEach(({ controller }) => controller.abort());
      active.clear();
    };
  }, []);
  function update(key: string, patch: Partial<Log>) {
    set((old) => ({ ...old, [key]: { ...old[key], ...patch } }));
  }
  function expand(item: SampleRow, open = true, background = false) {
    const key = item.key ?? item.label;
    if (!background) update(key, { open });
    if (open || background)
      void load(item, background ? Infinity : logPageSize);
  }
  function load(item: SampleRow, target: number): Promise<boolean> {
    const key = item.key ?? item.label;
    const log = logs[key];
    if (stale || (log?.retryAt ?? 0) > Date.now())
      return Promise.resolve(false);
    if (log?.games || (log?.partial?.length ?? 0) >= target)
      return Promise.resolve(true);
    const pending = requests.current.get(key);
    if (pending) {
      // An export or chart can request the complete sample during a preview.
      pending.target = Math.max(pending.target, target);
      return pending.work;
    }
    const controller = new AbortController();
    queue((old) => [...old, key]);
    update(key, { error: undefined, retryAt: undefined });
    const signal = AbortSignal.any([
      controller.signal,
      AbortSignal.timeout(30000),
    ]);
    const work: Promise<boolean> = read(
      item,
      signal,
      log?.partial,
      (partial) => {
        if (!controller.signal.aborted) update(key, { partial });
      },
      (count) => count >= (requests.current.get(key)?.target ?? target),
    )
      .then((games) => {
        if (controller.signal.aborted) return false;
        update(
          key,
          games.length === item.row.sample.performances
            ? { games, partial: undefined }
            : { partial: games },
        );
        return true;
      })
      .catch((e) => {
        if (controller.signal.aborted) return false;
        if (e instanceof ApiRequestError && e.code === "generation_changed") {
          requests.current.forEach(({ controller }) => controller.abort());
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
        return false;
      })
      .finally(() => {
        if (requests.current.get(key)?.controller === controller) {
          requests.current.delete(key);
          queue((old) => old.filter((s) => s !== key));
        }
      });
    requests.current.set(key, { controller, target, work });
    return work;
  }
  function continuation(item: SampleRow): Continuation | undefined {
    const key = item.key ?? item.label;
    const log = logs[key];
    const count = log?.partial?.length;
    if (!count || log.games || stale) return;
    return {
      total: item.row.sample.performances,
      loading: pending.includes(key),
      error: log.error,
      retryAt: log.retryAt,
      load: (complete = false) =>
        load(item, complete ? Infinity : count + logPageSize),
    };
  }
  function cancel(key: string) {
    const active = requests.current.get(key);
    if (active) {
      active.controller.abort();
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
    continuation,
    preview: (item: SampleRow) => void load(item, logPageSize),
    stale,
    view: (key: string, view: LogView) => update(key, { view }),
  };
}

export type GameLogs = ReturnType<typeof useGameLogs>;
