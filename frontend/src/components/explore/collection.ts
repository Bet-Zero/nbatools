import usePresentation from "../../hooks/usePresentation";
import { useEffect, useRef, useState } from "react";
import { countData, extend, isComplete } from "../../lib/collection";
import type { SearchResult } from "../../api/study";
import { ApiRequestError } from "../../api/requestError";
import { checkContinuation } from "../../api/collectionBudget";

/** Grow a contiguous prefix. Ordinals always refer to the unsorted server view. */
export function useCollection<T extends SearchResult>(
  result: T,
  initial: number,
) {
  const [data, set] = usePresentation(result, "collection", result);
  const [busy, working] = useState(false),
    [error, fail] = useState("");
  const [retryAt, delay] = useState<number>();
  const [changed, invalidate] = useState(false);
  const [target, want] = useState(initial);
  const [attempt, again] = useState(0);
  const active = useRef<AbortController | null>(null);
  useEffect(() => {
    if (
      !target ||
      isComplete(data) ||
      (!data.offset && countData(data).count >= target)
    )
      return;
    const controller = new AbortController();
    active.current = controller;
    const timer = setTimeout(async () => {
      working(true);
      try {
        if (target === Infinity) {
          const { count, total } = countData(data);
          checkContinuation(data.offset ? total : total - count);
        }
        const next = await extend(
          data,
          AbortSignal.any([controller.signal, AbortSignal.timeout(21000)]),
        );
        // extend checks the response type, view, cutoff, order and generation.
        if (!controller.signal.aborted) set(next as T);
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
  function pause() {
    active.current?.abort();
    want(0);
    working(false);
  }
  return {
    data,
    pause,
    collectingAll: target === Infinity && !error && !isComplete(data),
    requested: target > 0 && !error,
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
      pause();
      fail("Collection stopped. No partial file was saved.");
    },
  };
}
