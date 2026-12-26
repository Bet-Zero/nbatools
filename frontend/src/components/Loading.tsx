import { useLayoutEffect, useRef } from "react";
import type { SearchInput } from "../api/search";
import { isStudy, type SearchResult } from "../api/study";
import { resolvedCaption } from "./guided/question";
import { changedStat } from "./searchProgress";
import { Skeleton, SkeletonBlock } from "../design-system";
import styles from "./Loading.module.css";

function message(page?: SearchInput, prior?: SearchResult | null) {
  const q = page && "request" in page ? page.request : undefined;
  if (
    page &&
    "request" in page &&
    (page.drill != null || page.offset || page.view || page.order_by)
  ) {
    return { title: "Loading results…" };
  }
  if (q && isStudy(q)) return { title: "Working through your question…" };
  if (q) {
    const old = prior && !("view" in prior) ? prior : undefined;
    const short = page && prior && changedStat(page, prior.request);
    const detail = resolvedCaption(q, old?.identities);
    if (short) {
      return { title: "Updating to " + short + "…", detail };
    }
    return {
      title: prior ? "Updating answer…" : "Finding qualifying games…",
      detail,
    };
  }
  return { title: prior ? "Finding a new answer…" : "Searching NBA data…" };
}

export default function Loading({
  page,
  prior,
  cancel,
}: {
  page?: SearchInput;
  prior?: SearchResult | null;
  cancel?: () => void;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const { title, detail } = message(page, prior);
  useLayoutEffect(() => {
    panel.current?.scrollIntoView?.({ block: "nearest" });
  }, []);
  return (
    <div className={styles.wrap}>
      <div className={styles.notice} ref={panel}>
        <div role="status" aria-live="polite" aria-busy="true">
          <h2>
            <i className={styles.spinner} aria-hidden="true" />
            {title}
          </h2>
          {detail && <p>{detail}</p>}
        </div>
        {cancel && (
          <div className={styles.actions}>
            <button type="button" onClick={cancel}>
              {prior ? "Cancel update" : "Cancel search"}
            </button>
          </div>
        )}
      </div>
      {!prior && (
        <div
          className={styles.preview}
          role="group"
          aria-label="Loading result preview"
        >
          <div className={styles.stub}>
            <div role="group" aria-label="Loading result metadata">
              <Skeleton width="47%" height="0.9rem" />
            </div>
            <div role="group" aria-label="Loading summary preview">
              <Skeleton width="34%" height="2.75rem" />
              <Skeleton width="96%" height="0.8rem" />
              <Skeleton width="66%" height="0.8rem" />
            </div>
          </div>
          <SkeletonBlock
            role="group"
            aria-label="Loading result rows"
            rows={3}
          />
        </div>
      )}
    </div>
  );
}
