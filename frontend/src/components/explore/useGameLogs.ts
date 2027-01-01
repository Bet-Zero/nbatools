import type { TiedTarget } from "./tiedGames";
import { embeddedGames } from "./singleSample";
import {
  useCallback,
  useEffect,
  useEffectEvent,
  useMemo,
  useRef,
  useState,
} from "react";
import type { SearchResult } from "../../api/study";
import type { Game } from "../../api/search";
import { ApiRequestError } from "../../api/requestError";
import usePresentation from "../../hooks/usePresentation";
import {
  defaultLog,
  logPageSize,
  logReader,
  type SampleRow,
  type LogView,
} from "./logs";

type PendingLog = {
  controller: AbortController;
  demand: { target: number; readers: Set<symbol>; received: number };
  work: Promise<boolean>;
};
export type Continuation = {
  total: number;
  loading: boolean;
  moving?: boolean;
  load: (complete?: boolean) => Promise<boolean>;
  move?: (patch: Partial<LogView>, complete: boolean) => Promise<boolean>;
  error?: string;
  retryAt?: number;
  changed?: boolean;
};

type Log<T = Game> = {
  open?: boolean;
  view?: LogView;
  interrupted?: { patch: Partial<LogView>; complete: boolean };
  retryTarget?: number;
  games?: T[];
  partial?: T[];
  error?: string;
  retryAt?: number;
};
// A game list already contains the newest games. A preview is reusable
// only as a prefix of its own row, never as the complete selection.
function initialLog(item?: SampleRow): Record<string, Log> {
  if (!item) return {};
  const { row, label } = item;
  const games = embeddedGames(item.result, row);
  if (!games) return {};
  return {
    [item.key ?? label]:
      games.length === row.sample.performances ? { games } : { partial: games },
  };
}
/** One verified copy per row and answer. A table, chart, panel and export
 * can read it independently without issuing another drill. */
export default function useGameLogs(
  result: SearchResult,
  columns?: string[],
  initial?: SampleRow | TiedTarget,
  lists?: SampleRow[],
) {
  // Research also mounts the study reader. Its state belongs to the
  // opposite branch of this union, even when no game log is active.
  const read = useMemo(
    () => logReader("view" in result ? undefined : result),
    [result],
  );
  const seed = useMemo(() => {
    const initialRows = initialLog(
      initial && !("total" in initial) ? initial : undefined,
    );
    for (const item of lists ?? [])
      Object.assign(initialRows, initialLog(item));
    return initialRows;
  }, [initial, lists]);
  return useLogPages(
    "view" in result ? result.rows : result,
    read,
    initial,
    columns,
    seed,
  );
}

export type LogTarget = { label: string; key?: string } & (
  | { total: number }
  | { row: { sample: { performances: number } } }
);
type Read<I, T> = (
  item: I,
  signal: AbortSignal,
  prefix: T[] | undefined,
  progress: (rows: T[]) => void,
  target: () => number,
) => Promise<T[]>;

// Game and study drills have distinct validation and provenance. Their
// pagination, cancellation, failure and resume rules must stay identical.
export function useLogPages<I extends LogTarget, T>(
  result: object,
  read: Read<I, T>,
  initial?: I,
  columns?: string[],
  seed: Record<string, Log<T>> = {},
) {
  const [logs, set] = usePresentation(result, "logs", seed);
  const total = (item: I) =>
    "total" in item ? item.total : item.row.sample.performances;
  const [pending, queue] = useState<string[]>([]);
  const [ordering, lock] = useState<string[]>([]);
  const requests = useRef(new Map<string, PendingLog>());
  const [stale, mark] = usePresentation(result, "staleLogs", false);
  useEffect(() => {
    const active = requests.current;
    return () => {
      active.forEach(({ controller }) => controller.abort());
      active.clear();
    };
  }, []);
  function update(key: string, patch: Partial<Log<T>>) {
    set((old) => ({ ...old, [key]: { ...old[key], ...patch } }));
  }
  function expand(item: I, open = true, background = false) {
    const key = item.key ?? item.label;
    if (!background) update(key, { open });
    if (open || background)
      void load(item, background ? Infinity : logPageSize);
  }
  // A full-file request may borrow a page the reader is waiting for.
  // Withdrawing it must neither cancel that page nor keep fetching later ones.
  function collect(item: I) {
    const key = item.key ?? item.label;
    const ticket = Symbol();
    void load(item, 0, ticket);
    return () => {
      const demand = requests.current.get(key)?.demand;
      if (!demand?.readers.delete(ticket)) return;
      if (!demand.readers.size && demand.received >= demand.target)
        cancel(key, true);
    };
  }
  function load(item: I, target: number, ticket?: symbol): Promise<boolean> {
    const key = item.key ?? item.label;
    const log = logs[key];
    if (stale || (log?.retryAt ?? 0) > Date.now())
      return Promise.resolve(false);
    if (log?.games || (!ticket && (log?.partial?.length ?? 0) >= target))
      return Promise.resolve(true);
    const pending = requests.current.get(key);
    if (pending) {
      // An export or chart can request the complete sample during a preview.
      if (ticket) pending.demand.readers.add(ticket);
      else pending.demand.target = Math.max(pending.demand.target, target);
      return pending.work;
    }
    const demand = {
      target,
      readers: new Set(ticket ? [ticket] : []),
      received: log?.partial?.length ?? 0,
    };
    const controller = new AbortController();
    queue((old) => [...old, key]);
    update(key, {
      error: undefined,
      retryAt: undefined,
      retryTarget: undefined,
    });
    const signal = AbortSignal.any([
      controller.signal,
      AbortSignal.timeout(30000),
    ]);
    const work: Promise<boolean> = read(
      item,
      signal,
      log?.partial,
      (partial) => {
        if (controller.signal.aborted) return;
        demand.received = partial.length;
        update(key, { partial });
      },
      () => (demand.readers.size ? Infinity : demand.target),
    )
      .then((games) => {
        if (controller.signal.aborted) return false;
        update(
          key,
          games.length === total(item)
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
          retryTarget: demand.target,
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
    requests.current.set(key, { controller, demand, work });
    return work;
  }
  const key = initial && (initial.key ?? initial.label);
  const showFirst = useEffectEvent(() => {
    if (!initial || !key || stale) return;
    const log = logs[key];
    if (!log?.games && !log?.partial && !log?.error)
      void load(initial, logPageSize);
  });
  useEffect(() => {
    if (!key) return;
    const timer = setTimeout(showFirst, 0);
    return () => clearTimeout(timer);
  }, [key, result]);
  // The same sample can be mounted both inline and in the stat panel.
  function view(key: string, patch: Partial<LogView>) {
    set((old) => {
      const log = old[key];
      const before = {
        offset: 0,
        expanded: false,
        ...(log?.view ?? defaultLog),
      };
      // Moving to a neighboring box on the same page isn't a new log
      // action. Don't lose a pending sort or destination on that return.
      const unchanged = Object.entries(patch).every(
        ([k, v]) => before[k as keyof LogView] === v,
      );
      if (unchanged) return old;
      return {
        ...old,
        [key]: {
          ...log,
          interrupted: undefined,
          view: { ...(log?.view ?? defaultLog), ...patch },
        },
      };
    });
  }
  async function move(item: I, patch: Partial<LogView>, complete: boolean) {
    const key = item.key ?? item.label;
    const count = logs[key]?.partial?.length ?? 0;
    // Freeze the cursor across both views until the requested page or the
    // entire population (for a sort or venue change) has been verified.
    lock((old) => [...old, key]);
    try {
      const ok = await load(item, complete ? Infinity : count + logPageSize);
      if (ok) view(key, patch);
      else update(key, { interrupted: { patch, complete } });
      return ok;
    } finally {
      lock((old) => old.filter((other) => other !== key));
    }
  }
  function resume(item: I) {
    const log = logs[item.key ?? item.label];
    const plan = log?.interrupted;
    if (plan) return move(item, plan.patch, plan.complete);
    // A preview only needs its first page. A withdrawn file reader must
    // never upgrade that retry into a request for every game.
    const count = log?.partial?.length ?? 0;
    return load(item, Math.max(log?.retryTarget ?? 0, count + logPageSize));
  }
  function continuation(item: I): Continuation | undefined {
    const key = item.key ?? item.label;
    const log = logs[key];
    const count = log?.partial?.length;
    if (!count || log.games || stale) return;
    return {
      total: total(item),
      loading: pending.includes(key),
      moving: ordering.includes(key),
      error: log.error,
      retryAt: log.retryAt,
      // A box can close before its next game arrives. It decides whether to
      // advance only after checking that its dialog is still open.
      load: (complete = false) =>
        load(item, complete ? Infinity : count + logPageSize),
      move: (patch, complete) => move(item, patch, complete),
    };
  }
  function cancel(key: string, quiet = false) {
    const active = requests.current.get(key);
    if (active) {
      active.controller.abort();
      requests.current.delete(key);
      queue((old) => old.filter((s) => s !== key));
      if (!quiet)
        update(key, {
          error: "Stopped loading these games.",
          retryTarget: active.demand.target,
        });
    }
  }
  return {
    columns,
    logs,
    pending,
    expand,
    collect,
    cancel,
    continuation,
    preview: (item: I) => void load(item, logPageSize),
    stale,
    view,
    resume,
  };
}

export type GameLogs = ReturnType<typeof useGameLogs>;

// A chart, stats panel or share sheet may need a full log while the page
// needs only its next batch. Release just that selection on change or exit.
export function useLogConsumer() {
  const release = useRef<(() => void) | undefined>(undefined);
  useEffect(() => () => release.current?.(), []);
  const stop = useCallback(() => {
    release.current?.();
    release.current = undefined;
  }, []);
  function startWith(collect: () => () => void) {
    stop();
    release.current = collect();
  }
  function start(source: GameLogs, item: SampleRow) {
    startWith(() => source.collect(item));
  }
  return { start, startWith, stop };
}
