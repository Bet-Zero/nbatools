import { useEffect, useEffectEvent, useRef, useState } from "react";
import { displayPage, localStudyPage } from "../lib/collection";
import { ApiRequestError } from "../api/requestError";
import type { SearchResult } from "../api/study";
import type { SearchInput } from "../api/search";
import { questionKey } from "../storage/question";
import { describeRequest } from "../lib/search";
import { studyTitle } from "../lib/studies";
import { isDefinition, readDefinition } from "../lib/definitionText";
import { sharedPage } from "../lib/answerLink";

interface Snapshot {
  key: string;
  result: SearchResult;
  source: SearchInput;
  scroll?: number;
  focusIndex?: number;
  sortedBy?: string;
  parent?: string;
  ancestors?: string[];
}

interface Failure {
  problem?: ApiRequestError["problem"];
  retryAt?: number;
  message: string;
  code: string;
  page: SearchInput;
  action: Action;
}

type Action = "new" | "open" | "page" | "shared" | "edit";
interface Options {
  pageSize?: number;
  restore: (input: SearchInput) => void;
  record?: (input: SearchInput, result: SearchResult) => void;
}

export default function useSearch({ restore, record, pageSize = 25 }: Options) {
  const [view, setView] = useState<Snapshot | null>(null);
  const [steps, setSteps] = useState<{ title: string; go: () => void }[]>([]);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const active = useRef<AbortController | null>(null);
  const region = useRef<HTMLDivElement>(null);
  const controls = useRef<HTMLDivElement>(null);
  const trail = useRef(new Map<string, Snapshot>());

  function stop() {
    active.current?.abort();
    active.current = null;
    setBusy(false);
    setFailure(null);
  }

  function reset() {
    stop();
    setView(null);
    setSteps([]);
    if (
      window.history.state?.nbaView ||
      window.location.hash.startsWith("#answer=")
    ) {
      window.history.replaceState(null, "", window.location.pathname);
    }
  }

  // React may commit a tall table after the frame in which a fetch resolves.
  // Move focus only after the current answer or error has reached the DOM.
  useEffect(() => {
    if (busy || (!view && !failure)) return;
    const frame = requestAnimationFrame(() => {
      const sorted =
        view?.sortedBy &&
        Array.from(
          region.current?.querySelectorAll<HTMLButtonElement>(
            "button[data-column]",
          ) ?? [],
        ).find((b) => b.dataset.column === view.sortedBy);
      if (!failure && sorted) {
        sorted.focus({ preventScroll: true });
        sorted.scrollIntoView?.({ block: "center", inline: "center" });
        return;
      }
      const prior = view?.focusIndex;
      const origin =
        !failure && prior != null && prior >= 0
          ? region.current?.querySelectorAll("button")[prior]
          : undefined;
      (origin ?? region.current)?.focus({ preventScroll: true });
      if (!failure && view?.scroll != null) window.scrollTo?.(0, view.scroll);
      else if (
        !failure &&
        region.current?.querySelector(".askLine") &&
        document.documentElement.scrollHeight > window.innerHeight
      )
        window.scrollTo?.(0, 0);
      else if (
        !failure &&
        controls.current &&
        controls.current.offsetHeight < window.innerHeight / 5
      )
        controls.current.scrollIntoView?.({ block: "start" });
      else region.current?.scrollIntoView?.({ block: "start" });
    });
    return () => cancelAnimationFrame(frame);
  }, [busy, view, failure]);

  function displaySnapshot(entry: Snapshot) {
    const path = entry.ancestors ?? [];
    // Detail views share the original source. Keep browser distances intact
    // but list a question only once, at the point it was first answered.
    const seen = new Set([entry.source]);
    setSteps(
      path.flatMap((id, i) => {
        const earlier = trail.current.get(id);
        if (!earlier || seen.has(earlier.source)) return [];
        seen.add(earlier.source);
        const r = earlier.result;
        const title =
          "query" in earlier.source
            ? earlier.source.query
            : "view" in r
              ? studyTitle(r.request, r.rows)
              : describeRequest(r.request, r.identities);
        return [{ title, go: () => window.history.go(i - path.length) }];
      }),
    );
    setView(entry);
  }

  function show(
    result: SearchResult,
    page: SearchInput,
    action: Action,
    scroll: number,
    focusIndex: number,
  ) {
    const opening = (action === "open" || action === "edit") && view !== null;
    const key = crypto.randomUUID();
    const entry: Snapshot = {
      key,
      ...(action === "page" &&
      view &&
      "view" in view.result &&
      "view" in result &&
      result.order_by !== view.result.order_by
        ? { sortedBy: result.order_by?.replace(/^-/, "") }
        : {}),
      result,
      source:
        action === "edit" || action === "new" || action === "shared" || !view
          ? page
          : view.source,
      ancestors: opening
        ? [...(view.ancestors ?? []), window.history.state?.nbaView].slice(-29)
        : action === "page"
          ? view?.ancestors
          : [],
      parent: opening
        ? window.history.state?.nbaView
        : action === "page"
          ? view?.parent
          : undefined,
    };
    // Browser history holds only an opaque key. Drafts and data stay in memory.
    if (opening && entry.parent) {
      trail.current.set(entry.parent, {
        ...view,
        scroll,
        focusIndex,
        sortedBy: undefined,
      });
      window.history.pushState({ nbaView: key }, "", window.location.pathname);
    } else {
      // A replacement page no longer exists in browser history. Paging
      // through a large study must not evict its actual ancestors.
      if (action === "page" && view) trail.current.delete(view.key);
      window.history.replaceState(
        { nbaView: key },
        "",
        window.location.pathname +
          (action === "shared" ? window.location.hash : ""),
      );
    }
    trail.current.set(key, entry);
    if (trail.current.size > 30) {
      const oldest = trail.current.keys().next();
      if (!oldest.done) trail.current.delete(oldest.value);
    }
    displaySnapshot(entry);
    if (action === "edit" || action === "new" || action === "shared")
      record?.(page, result);
  }

  async function search(page: SearchInput, action: Action = "new") {
    // Some legacy controls (e.g. "Split by venue") open a changed
    // statistical definition. Treat these as edits, unlike a drill.
    if (
      action === "open" &&
      view &&
      "request" in page &&
      questionKey({ query: "", request: view.result.request }) !==
        questionKey({ query: "", request: page.request })
    )
      action = "edit";
    const scroll = window.scrollY;
    const focusIndex = Array.from(
      region.current?.querySelectorAll("button") ?? [],
    ).findIndex((button) => button === document.activeElement);
    stop();
    if (action === "shared") setView(null);
    setBusy(true);
    const controller = new AbortController();
    active.current = controller;
    const timer = window.setTimeout(() => controller.abort(), 22_000);
    try {
      if ("query" in page && isDefinition(page.query)) {
        try {
          page = { request: readDefinition(page.query) };
        } catch (e) {
          throw new ApiRequestError(
            e instanceof Error ? e.message : "Check the edited definition.",
            "validation_error",
          );
        }
      }
      const local =
        action === "page" ? localStudyPage(view?.result, page) : undefined;
      const result =
        local ?? (await displayPage(page, pageSize, controller.signal));
      if (active.current !== controller) return;
      if (controller.signal.aborted)
        throw new DOMException("Timed out", "AbortError");
      if (
        action === "edit" &&
        view &&
        view.result.generation !== result.generation
      )
        throw new ApiRequestError(
          "Data changed. Run your edited search on the new version to continue.",
          "generation_changed",
        );
      show(result, page, action, scroll, focusIndex);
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
        problem: problem.problem,
        retryAt: problem.retryAt,
        code: problem.code,
        page,
        action,
      });
    } finally {
      window.clearTimeout(timer);
      if (active.current === controller) {
        active.current = null;
        setBusy(false);
      }
    }
  }

  const navigate = useEffectEvent(() => {
    const snapshot = trail.current.get(window.history.state?.nbaView);
    if (snapshot) {
      // Closing a detail within a shared link keeps the same URL and answer.
      if (view?.key === snapshot.key) return;
      stop();
      restore(snapshot.source);
      displaySnapshot(snapshot);
      return;
    }
    if (window.location.hash.startsWith("#answer=")) {
      const link = sharedPage(window.location.hash);
      if (link) {
        restore(link);
        void search(link, "shared");
      } else {
        reset();
        setFailure({
          code: "invalid_link",
          message:
            "The shared answer has invalid settings. Start a new search or ask for another link.",
          action: "new",
          page: { query: "" },
        });
      }
      return;
    }

    if (window.history.state?.nbaView) reset();
  });

  useEffect(() => {
    const onNavigation = () => navigate();
    const initial = requestAnimationFrame(onNavigation);
    window.addEventListener("popstate", onNavigation);
    return () => {
      window.removeEventListener("popstate", onNavigation);
      cancelAnimationFrame(initial);
      active.current?.abort();
      active.current = null;
    };
  }, []);

  function retry() {
    if (!failure) return;
    if (failure.code === "generation_changed" && "request" in failure.page) {
      void search({ request: failure.page.request });
    } else {
      void search(failure.page, failure.action);
    }
  }

  return {
    key: view?.key,
    steps,
    current: view?.result,
    source: view?.source,
    busy,
    failure,
    region,
    controls,
    search,
    reset,
    cancel: stop,
    retry,
    back: view?.parent ? () => window.history.back() : undefined,
  };
}
