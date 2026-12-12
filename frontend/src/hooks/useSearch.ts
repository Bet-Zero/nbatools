import { useEffect, useRef, useState } from "react";
import { runSearch } from "../api/client";
import { ApiRequestError } from "../api/requestError";
import type { GameResult, SearchInput } from "../api/search";

interface Snapshot {
  result: GameResult;
  scroll: number;
}

interface Failure {
  message: string;
  code: string;
  page: SearchInput;
  action: Action;
}

type Action = "new" | "open" | "page";

export default function useSearch() {
  const [current, setCurrent] = useState<GameResult | null>(null);
  const [parents, setParents] = useState<Snapshot[]>([]);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const active = useRef<AbortController | null>(null);
  const region = useRef<HTMLDivElement>(null);

  useEffect(() => () => active.current?.abort(), []);

  function stop() {
    active.current?.abort();
    active.current = null;
    setBusy(false);
    setFailure(null);
  }

  function reset() {
    stop();
    setParents([]);
    setCurrent(null);
  }

  function focus(scroll?: number) {
    requestAnimationFrame(() => {
      region.current?.focus({ preventScroll: true });
      if (scroll != null) window.scrollTo?.(0, scroll);
      else region.current?.scrollIntoView?.({ block: "start" });
    });
  }

  function back() {
    const prior = parents.at(-1);
    if (!prior) return;
    stop();
    setParents(parents.slice(0, -1));
    setCurrent(prior.result);
    focus(prior.scroll);
  }

  async function search(page: SearchInput, action: Action = "new") {
    const scroll = window.scrollY;
    if (action === "new") reset();
    else stop();
    setBusy(true);
    const controller = new AbortController();
    active.current = controller;
    const timer = window.setTimeout(() => controller.abort(), 22_000);
    try {
      const result = await runSearch(page, controller.signal);
      if (active.current !== controller) return;
      if (action === "open" && current)
        setParents([...parents, { result: current, scroll }]);
      setCurrent(result);
      focus();
    } catch (error) {
      if (active.current !== controller) return;
      const problem =
        error instanceof ApiRequestError && error.code !== "invalid_response"
          ? error
          : controller.signal.aborted
            ? new ApiRequestError(
                "The request timed out. Try again or narrow the sample.",
                "execution_timeout",
              )
            : new ApiRequestError(
                "The service could not return a valid answer.",
                "invalid_response",
              );
      setFailure({
        message: problem.message,
        code: problem.code,
        page,
        action,
      });
      focus();
    } finally {
      window.clearTimeout(timer);
      if (active.current === controller) {
        active.current = null;
        setBusy(false);
      }
    }
  }

  function retry() {
    if (!failure) return;
    if (failure.code === "generation_changed" && "request" in failure.page) {
      void search({
        request: parents[0]?.result.request ?? failure.page.request,
      });
    } else {
      void search(failure.page, failure.action);
    }
  }

  return {
    current,
    busy,
    failure,
    region,
    search,
    reset,
    retry,
    back: parents.length ? back : undefined,
  };
}
