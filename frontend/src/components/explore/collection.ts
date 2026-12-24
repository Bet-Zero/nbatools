import usePresentation from "../../hooks/usePresentation";
import { useEffect, useRef, useState } from "react";
import { extend } from "../../lib/collection";
import type { GameResult } from "../../api/search";
import { ApiRequestError } from "../../api/requestError";

/** Grow a contiguous prefix. Ordinals always refer to the unsorted server view. */
export function useCollection(result: GameResult, initial: number) {
  const [data, set] = usePresentation(result, "collection", result);
  const [busy, working] = useState(false),
    [error, fail] = useState("");
  const [retryAt, delay] = useState<number>();
  const [changed, invalidate] = useState(false);
  const [target, want] = useState(initial);
  const [attempt, again] = useState(0);
  const active = useRef<AbortController | null>(null);
  useEffect(() => {
    if (!data.has_more || data.rows.length >= target || data.offset) return;
    const controller = new AbortController();
    active.current = controller;
    const timer = setTimeout(async () => {
      working(true);
      try {
        const next = await extend(
          data,
          AbortSignal.any([controller.signal, AbortSignal.timeout(21000)]),
        );
        if (!controller.signal.aborted && !("view" in next)) set(next);
      } catch (e) {
        if (!controller.signal.aborted) {
          delay(e instanceof ApiRequestError ? e.retryAt : undefined);
          invalidate(
            e instanceof ApiRequestError && e.code === "generation_changed",
          );
          fail(
            e instanceof ApiRequestError && e.code === "generation_changed"
              ? "Data changed. Rerun the search before continuing."
              : e instanceof Error
                ? e.message
                : "Unable to complete this selection.",
          );
        }
      } finally {
        if (!controller.signal.aborted) working(false);
      }
    }, 50);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [data, target, attempt, set]);
  return {
    data,
    busy,
    error,
    changed,
    retryAt,
    more(n = Infinity) {
      if (changed || (retryAt && retryAt > Date.now())) return;
      fail("");
      want(n);
      again((v) => v + 1);
    },
    cancel() {
      active.current?.abort();
      want(data.rows.length);
      working(false);
      fail("Collection stopped. No partial file was saved.");
    },
  };
}
