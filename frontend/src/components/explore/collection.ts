import { useEffect, useRef, useState } from "react";
import { runSearch } from "../../api/client";
import type { GameResult } from "../../api/search";
import { ApiRequestError } from "../../api/requestError";

/** Grow a contiguous prefix. Ordinals always refer to the unsorted server view. */
export function useCollection(result: GameResult, initial: number) {
  const [data, set] = useState(result);
  const [busy, working] = useState(false),
    [error, fail] = useState("");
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
        const next = await runSearch(
          {
            generation: data.generation,
            request: data.request,
            offset: data.rows.length,
            page_size: 50,
          },
          AbortSignal.any([controller.signal, AbortSignal.timeout(21000)]),
        );
        if (controller.signal.aborted) return;
        if (
          "view" in next ||
          next.cutoff !== data.cutoff ||
          next.group_count !== data.group_count ||
          next.rows.length === 0 ||
          JSON.stringify(next.request) !== JSON.stringify(data.request)
        )
          throw Error("The result changed. Run the search again.");
        set({
          ...data,
          rows: [...data.rows, ...next.rows],
          has_more: next.has_more,
        });
      } catch (e) {
        if (!controller.signal.aborted) {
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
  }, [data, target, attempt]);
  return {
    data,
    busy,
    error,
    more(n = Infinity) {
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
