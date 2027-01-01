import { loadAnswerViews, type AnswerViews } from "../loadAnswerViews";
import { combineNotes, type NoteSource } from "../api/notes";
import {
  createContext,
  useContext,
  useEffect,
  useEffectEvent,
  useRef,
  useState,
} from "react";
import { restoreDetail } from "./useDetailHistory";
import { displayPage, localStudyPage } from "../lib/collection";
import { cachedAnswer } from "../api/answerCache";
import type { FreshnessResponse } from "../api/types";
import { fetchFreshness, interpretFollowUp } from "../api/client";
import { ApiRequestError } from "../api/requestError";
import type { Identity, SearchResult } from "../api/study";
import type { SearchInput } from "../api/search";
import { questionKey } from "../storage/question";
import { describeRequest } from "../lib/search";
import {
  previousField,
  previousFocus,
  studyIdentities,
  studyTitle,
} from "../lib/studies";
import { isDefinition, readDefinition } from "../lib/definitionText";
import { inline } from "../components/explore/split";
import type { SplitPlan } from "../components/explore/presentation";
import { sharedPage } from "../lib/answerLink";

export type SearchStep = {
  title: string;
  value?: string;
  current?: boolean;
  previous?: boolean;
  go: () => void;
};

interface Snapshot {
  views: AnswerViews;
  series: string;
  index: number;
  key: string;
  result: SearchResult;
  split?: SplitPlan;
  focusIdentity?: Identity;
  fieldNames?: ReturnType<typeof previousField>;
  source: SearchInput;
  scroll?: number;
  focusIndex?: number;
  sortedBy?: string;
  parent?: string;
  ancestors?: string[];
}

export const FollowUpAction = createContext<{
  submit: (words: string) => void;
  busy: boolean;
  cancel: () => void;
} | null>(null);

// A pending replacement must push directly after the answer it replaces.
// Opening another detail on the old answer would leave a phantom Back step.
export const useAnswerPending = () => useContext(FollowUpAction)?.busy ?? false;

type ContextEdit = { words: string } | NoteSource;

interface Failure {
  result?: SearchResult;
  context?: ContextEdit;
  problem?: ApiRequestError["problem"];
  retryAt?: number;
  message: string;
  code: string;
  page: SearchInput;
  action: Action;
}

type Action = "new" | "saved" | "open" | "page" | "shared" | "edit";
interface Options {
  pageSize?: number;
  report?: (info: FreshnessResponse) => void;
  restore: (input: SearchInput) => void;
  record?: (
    input: SearchInput,
    result: SearchResult,
    focusIdentity?: Identity,
  ) => void;
}

export default function useSearch({
  restore,
  record,
  report,
  pageSize = 25,
}: Options) {
  const [view, setView] = useState<Snapshot | null>(null);
  const [steps, setSteps] = useState<SearchStep[]>([]);
  const [pending, setPending] = useState<SearchInput>();
  const busy = !!pending;
  const [paging, setPaging] = useState(false);
  const displayed = useRef<Snapshot | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  const active = useRef<AbortController | null>(null);
  const region = useRef<HTMLDivElement>(null);
  const controls = useRef<HTMLDivElement>(null);
  const sequence = useRef(0);
  const trail = useRef(new Map<string, Snapshot>());

  function stop() {
    active.current?.abort();
    active.current = null;
    setPending(undefined);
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
    // Cancelling a table update leaves the same answer on screen.
    if (paging && !failure && view === displayed.current) return;
    const frame = requestAnimationFrame(() => {
      displayed.current = view;
      const sorted =
        view?.sortedBy &&
        Array.from(
          region.current?.querySelectorAll<HTMLButtonElement>(
            "button[data-column]",
          ) ?? [],
        ).find((b) => b.dataset.column === view.sortedBy);
      const prior = view?.focusIndex;
      const origin =
        !failure && prior != null && prior >= 0
          ? region.current?.querySelectorAll("button")[prior]
          : undefined;
      (sorted || origin || region.current)?.focus({ preventScroll: true });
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
  }, [busy, view, failure, paging]);

  function displaySnapshot(entry: Snapshot) {
    const path = entry.ancestors ?? [];
    // Each edit is a step. Opening the evidence and paging share that step.
    // Include other branches still in the bounded cache. The browser's
    // forward stack alone cannot do this after an edit to an earlier answer.
    const byIndex = new Map<number, Snapshot>();
    for (const item of trail.current.values()) {
      if (item.series === entry.series && !byIndex.has(item.index)) {
        byIndex.set(item.index, item);
      }
    }
    const series = [...byIndex.values()].sort((a, b) => a.index - b.index);
    setSteps(
      series.length < 2
        ? []
        : series.map((item) => {
            const r = item.result;
            const split = item.split;
            const col = split?.answer.measures[0];
            const reading = col && split?.primary[0]?.sample?.values[col.key];
            const title =
              (split?.unlisted && "query" in item.source
                ? item.source.query
                : split?.title) ??
              ("query" in item.source
                ? item.source.query
                : "view" in r
                  ? studyTitle(
                      r.request,
                      studyIdentities(r, item.focusIdentity),
                    )
                  : describeRequest(r.request, r.identities));
            const current = item.index === entry.index;
            return {
              title,
              current,
              previous:
                entry.parent !== undefined &&
                trail.current.get(entry.parent)?.index === item.index,
              value:
                split?.purpose === "difference"
                  ? split.gap
                    ? split.gap.signed + " " + split.gap.unit
                    : "Difference unavailable"
                  : split?.purpose === "single" &&
                      col &&
                      reading?.raw != null &&
                      !reading.uncertain
                    ? reading.text + " " + col.label
                    : undefined,
              go() {
                if (current) return;
                const position = path.lastIndexOf(item.key);
                if (position !== -1) {
                  window.history.go(position - path.length);
                  return;
                }
                stop();
                restore(item.source);
                // A sibling can be missing from browser history. Reopen the
                // original snapshot without a request, re-save or new step.
                show(
                  item.views,
                  item.result,
                  item.source,
                  "edit",
                  window.scrollY,
                  -1,
                  item,
                  entry,
                );
              },
            };
          }),
    );
    setView(entry);
  }

  function show(
    views: AnswerViews,
    result: SearchResult,
    page: SearchInput,
    action: Action,
    scroll: number,
    focusIndex: number,
    cached?: Snapshot,
    from = view,
  ) {
    const opening = (action === "open" || action === "edit") && from !== null;
    const key = crypto.randomUUID();
    const entry: Snapshot = {
      views,
      key,
      series: (opening || action === "page") && from ? from.series : key,
      index:
        cached?.index ??
        ((action === "open" || action === "page") && from
          ? from.index
          : ++sequence.current),
      scroll: action === "page" ? scroll : cached?.scroll,
      focusIndex: action === "page" ? focusIndex : cached?.focusIndex,
      ...(action === "page" &&
      from &&
      "view" in from.result &&
      "view" in result &&
      result.order_by !== from.result.order_by
        ? { sortedBy: result.order_by?.replace(/^-/, "") }
        : {}),
      result,
      // Browser history holds a key only. The bounded in-memory answer
      // owns its exact operands, readings and unchanged evidence references.
      split:
        cached?.result === result
          ? cached.split
          : !("view" in result) && result.complete && inline(result)
            ? views.planSplit(result)
            : undefined,
      fieldNames:
        cached?.fieldNames ??
        (action === "open" && from
          ? previousField(result, from.result)
          : undefined),
      focusIdentity:
        cached?.focusIdentity ??
        ((opening || action === "page") && from
          ? previousFocus(result, from.result, from.focusIdentity)
          : undefined),
      source:
        action === "edit" || action === "new" || action === "shared" || !from
          ? page
          : from.source,
      ancestors: opening
        ? [...(from.ancestors ?? []), window.history.state?.nbaView].slice(-29)
        : action === "page"
          ? from?.ancestors
          : [],
      parent: opening
        ? window.history.state?.nbaView
        : action === "page"
          ? from?.parent
          : undefined,
    };
    // Browser history holds only an opaque key. Drafts and data stay in memory.
    if (opening && entry.parent) {
      trail.current.set(entry.parent, {
        ...from,
        scroll,
        focusIndex,
        sortedBy: undefined,
      });
      window.history.pushState({ nbaView: key }, "", window.location.pathname);
    } else {
      // A replacement page no longer exists in browser history. Paging
      // through a large study must not evict its actual ancestors.
      if (action === "page" && from) trail.current.delete(from.key);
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
    if (
      !cached &&
      (action === "edit" || action === "new" || action === "shared")
    )
      record?.(page, result, entry.focusIdentity);
  }

  async function search(
    page: SearchInput,
    action: Action = "new",
    context?: ContextEdit,
    retained?: SearchResult,
  ) {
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
    setPaging(action === "page");
    setPending(page);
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
      // Keep both requests in the same cancelable transaction. Once the
      // edit resolves, retries need only repeat the calculation.
      if (context && "words" in context && "request" in page) {
        const resolved = await interpretFollowUp(
          context.words,
          page.request,
          page.generation,
          controller.signal,
        );
        if (active.current !== controller) return;
        controller.signal.throwIfAborted();
        page = { request: resolved.request, generation: resolved.generation };
        context = { notes: resolved.notes, note_info: resolved.note_info };
        setPending(page);
      }
      const size = page.page_size ?? pageSize;
      let local: SearchResult | undefined =
        action === "page" ? localStudyPage(view?.result, page) : undefined;
      if (
        action === "edit" &&
        !context &&
        "generation" in page &&
        page.generation
      )
        local = cachedAnswer(page, size, view?.result);
      if (action === "saved") {
        // A fixed saved definition can have a cached answer. Verify the
        // live generation independently. Never replay relative English.
        action = "new";
        const hit = cachedAnswer(page, size);
        if (hit) {
          try {
            const info = await fetchFreshness({
              signal: controller.signal,
              verify: true,
            });
            controller.signal.throwIfAborted();
            if (
              Array.isArray(info.seasons) &&
              (info.status === "fresh" || info.status === "stale")
            ) {
              report?.(info);
              if (info.active_generation === hit.generation)
                local = cachedAnswer(page, size);
            }
          } catch (error) {
            controller.signal.throwIfAborted();
            if (error instanceof ApiRequestError && error.status === 429)
              throw error;
            // An unavailable generation check cannot authorize replay.
          }
        }
      }
      // Wait for the calculation even if loading its display fails first.
      const [result, views] = await Promise.all([
        retained ?? local ?? displayPage(page, pageSize, controller.signal),
        loadAnswerViews(controller.signal, !!retained).catch(() => null),
      ]);
      if (active.current !== controller) return;
      if (!views) {
        setFailure({
          code: "view_load_error",
          message:
            "The result display could not load. Retry to open this answer without rerunning the search.",
          page,
          action,
          context,
          result,
        });
        return;
      }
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
      if (context && "notes" in context && "request" in page) {
        if (
          questionKey({ query: "", request: page.request }) !==
          questionKey({ query: "", request: result.request })
        )
          throw new ApiRequestError(
            "The returned definition did not match the edit.",
            "invalid_response",
          );
        show(
          views,
          {
            ...result,
            ...combineNotes(context, result),
          },
          page,
          action,
          scroll,
          focusIndex,
        );
      } else show(views, result, page, action, scroll, focusIndex);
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
      // A failed calculation may have finished before its display loaded.
      controller.abort();
      setFailure({
        context,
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
        setPending(undefined);
      }
    }
  }

  const navigate = useEffectEvent(() => {
    const snapshot = trail.current.get(window.history.state?.nbaView);
    if (snapshot) {
      // Closing a detail within a shared link keeps the same URL and answer.
      if (view?.key === snapshot.key) {
        restoreDetail();
        return;
      }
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
      void search({ request: failure.page.request }, "new", failure.context);
    } else {
      void search(
        failure.page,
        failure.action,
        failure.context,
        failure.result,
      );
    }
  }

  function followUp(words: string) {
    if (!view || active.current || !words.trim()) return;
    const { request, generation } = view.result;
    return search({ request, generation }, "edit", { words: words.trim() });
  }

  return {
    followUp,
    key: view?.key,
    steps,
    current: view?.result,
    views: view?.views,
    split: view?.split,
    focusIdentity: view?.focusIdentity,
    fieldNames: view?.fieldNames,
    source: view?.source,
    busy,
    pending,
    paging: busy && paging,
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
