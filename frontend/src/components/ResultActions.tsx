import RetryButton from "./RetryButton";
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { SearchResult } from "../api/study";
import { ApiRequestError } from "../api/requestError";
import { countData, extend, isComplete } from "../lib/collection";
import { Button } from "../design-system";
import Share from "./explore/Share";
import { evidence } from "./explore/evidence";
import PageActions from "./PageActions";

type Props = { result: SearchResult; graphic?: ReactNode; english?: string };

export function FullSelection({
  result,
  originalPage,
  graphic,
  english,
  close,
  selfContainedCard,
}: Props & {
  close: () => void;
  originalPage?: SearchResult;
  selfContainedCard?: boolean;
}) {
  const [data, set] = useState(result);
  const [error, fail] = useState("");
  const [attempt, again] = useState(0);
  const active = useRef<AbortController | null>(null);
  const [retryAt, delay] = useState<number>();
  const [invalid, invalidate] = useState(false);
  useEffect(() => {
    if (error || isComplete(data)) return;
    const controller = new AbortController();
    active.current = controller;
    const timer = setTimeout(() => {
      extend(
        data,
        AbortSignal.any([controller.signal, AbortSignal.timeout(23000)]),
      )
        .then((page) => {
          if (controller.signal.aborted) return;
          set(page);
        })
        .catch((e) => {
          if (controller.signal.aborted) return;
          delay(e instanceof ApiRequestError ? e.retryAt : undefined);
          invalidate(
            e instanceof ApiRequestError && e.code === "generation_changed",
          );
          fail(
            e instanceof ApiRequestError
              ? e.message
              : "Could not finish the selection. Check your connection and try again.",
          );
        });
    }, 60);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [data, error, attempt]);
  const { count, total } = countData(data);
  if (!isComplete(data))
    return (
      <section>
        {error ? (
          <p role="alert">
            {error}{" "}
            {!invalid && (
              <RetryButton
                until={retryAt}
                label="Resume"
                onClick={() => {
                  fail("");
                  again((a) => a + 1);
                }}
              />
            )}
          </p>
        ) : (
          <p role="status">
            Collecting {data.offset ? 0 : count} of {total} records…
            <Button
              onClick={() => {
                active.current?.abort();
                fail("Stopped. No partial file was created.");
              }}
            >
              Cancel
            </Button>
          </p>
        )}
        <Button onClick={close}>Return to answer</Button>
      </section>
    );
  const selection = evidence(data);
  const share = (
    <Share
      {...selection}
      selfContainedCard={selfContainedCard}
      english={english}
      result={originalPage ?? result}
      data={data}
      close={close}
    />
  );
  return graphic ? (
    <div className="explore">
      <article className="answerCard research">
        <div className="hero">
          <h4>{selection.label}</h4>
          <h2>{graphic}</h2>
        </div>
        {data.complete === false && (
          <p>Partial coverage. Check the ranges and exclusions.</p>
        )}
        {share}
      </article>
    </div>
  ) : (
    share
  );
}

export default function ResultActions({
  result,
  graphic,
  collected,
}: Props & { collected?: SearchResult }) {
  const [opened, open] = useState<SearchResult>();
  return (
    <>
      {countData(result).total > 0 && (
        <Button
          size="sm"
          onClick={() => open(result === opened ? undefined : result)}
          aria-expanded={opened === result}
        >
          Share answer
        </Button>
      )}
      {opened === result ? (
        <FullSelection
          result={collected ?? result}
          originalPage={result}
          graphic={graphic}
          close={() => open(undefined)}
        />
      ) : (
        <PageActions result={result} />
      )}
    </>
  );
}
