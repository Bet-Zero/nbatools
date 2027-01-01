import type { SearchInput } from "../api/search";
import { unavailableSample, evidenceScope } from "./searchProgress";
import { useIdentities } from "./builder/inputs";
import ErrorBox from "./ErrorBox";
import type { ReactNode } from "react";
import styles from "./QueryBar.module.css";

const titles = {
  clarification: "Which did you mean?",
  unsupported: "That search isn’t supported",
  missing_evidence: "Coverage is incomplete",
  validation_error: "Check your search",
  invalid_link: "This link can’t be opened",
};

interface Props {
  issue: {
    page?: SearchInput;
    context?: { words: string } | { notes: string[] };
    retryAt?: number;
    code: string;
    message: string;
    problem?: import("../api/types").SearchProblem;
  };
  onRetry: () => void;
  children?: ReactNode;
  onReturn?: () => void;
  attemptedStat?: string;
}

export default function SearchFailure({
  issue,
  onRetry,
  onReturn,
  attemptedStat,
  children,
}: Props) {
  const page = issue.code === "missing_evidence" ? issue.page : undefined;
  const sample = unavailableSample(page);
  const generation = page && "request" in page ? page.generation : undefined;
  const { names } = useIdentities(
    sample,
    generation ? "cached" : false,
    generation,
  );
  if (
    !Object.hasOwn(titles, issue.code) ||
    issue.code === "generation_changed"
  ) {
    return (
      <ErrorBox
        message={issue.message}
        title={
          attemptedStat &&
          (issue.code === "network_error" || issue.code === "execution_timeout")
            ? "Couldn’t load " + attemptedStat
            : issue.code === "network_error"
              ? "Connection interrupted"
              : issue.code === "rate_limited"
                ? "Request limit reached"
                : issue.code === "execution_timeout"
                  ? "Search timed out"
                  : issue.code === "generation_changed"
                    ? "The data has been updated"
                    : undefined
        }
        retryAt={issue.retryAt}
        onRetry={onRetry}
        onReturn={onReturn}
        retryLabel={
          issue.code === "generation_changed"
            ? "Run again with latest data"
            : issue.code === "network_error" ||
                issue.code === "execution_timeout"
              ? "Try again"
              : "Retry"
        }
      />
    );
  }
  const missingSubject =
    issue.code === "missing_evidence" &&
    issue.problem?.kind === "evidence" &&
    issue.problem.missing_boxes;
  // Older servers supply only a detail string. Translate technical terms for
  // display without inferring a missing participant or issuing advice.
  const detail =
    issue.code === "missing_evidence"
      ? issue.message
          .replace(/\bboxes for\b/gi, "box scores for")
          .replace(/\b(player|team) IDs\b/g, "$1s")
      : issue.message;
  const scope =
    page &&
    (issue.context && "words" in issue.context
      ? issue.context.words
      : evidenceScope(page, names ?? undefined));
  return (
    <section
      role="alert"
      className={styles.response}
      data-resolution={issue.problem?.resolve_as}
    >
      <small>
        {issue.problem?.kind === "wording"
          ? "One detail"
          : issue.code === "missing_evidence"
            ? "Missing data"
            : "Search"}
      </small>
      <h2>
        {issue.problem?.kind === "wording"
          ? "Check this wording"
          : missingSubject
            ? "Box scores unavailable"
            : issue.code === "missing_evidence" &&
                issue.problem?.kind === "evidence"
              ? "Some records are unavailable"
              : titles[issue.code as keyof typeof titles]}
      </h2>
      {scope && <strong className={styles.attemptedScope}>{scope}</strong>}
      <p>
        {missingSubject
          ? "At least one " +
            missingSubject +
            " in your search has no recorded box scores for this season and competition. Try another season."
          : detail}
      </p>
      {children}
      {onReturn && (
        <button className="notice" onClick={onReturn}>
          Return to previous answer
        </button>
      )}
    </section>
  );
}
