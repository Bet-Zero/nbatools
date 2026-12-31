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
  // A season with no appearances for one requested subject is not
  // evidence of an outage, a zero-valued result or a particular cause.
  const missingSubject =
    issue.code === "missing_evidence" &&
    /^No boxes for selected (team|player) IDs in this season and competition\.$/.exec(
      issue.message,
    )?.[1];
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
            : titles[issue.code as keyof typeof titles]}
      </h2>
      <p>
        {missingSubject
          ? "At least one " +
            missingSubject +
            " in your search has no recorded box scores for this season and competition. Try another season."
          : issue.message}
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
