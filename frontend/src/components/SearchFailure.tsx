import ErrorBox from "./ErrorBox";
import { Card } from "../design-system";
import styles from "./SearchForm.module.css";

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
}

export default function SearchFailure({ issue, onRetry }: Props) {
  if (
    !Object.hasOwn(titles, issue.code) ||
    issue.code === "generation_changed"
  ) {
    return (
      <ErrorBox
        message={issue.message}
        title={
          issue.code === "network_error"
            ? "Connection interrupted"
            : issue.code === "rate_limited"
              ? "Request limit reached"
              : issue.code === "execution_timeout"
                ? "Search timed out"
                : issue.code === "generation_changed"
                  ? "Data version changed"
                  : undefined
        }
        retryAt={issue.retryAt}
        onRetry={onRetry}
        retryLabel={
          issue.code === "generation_changed"
            ? "Run again with latest data"
            : "Retry"
        }
      />
    );
  }
  return (
    <Card role="alert" depth="card" padding="md" className={styles.message}>
      <h2>
        {issue.problem?.kind === "wording"
          ? "Check this wording"
          : titles[issue.code as keyof typeof titles]}
      </h2>
      <p>{issue.message}</p>
    </Card>
  );
}
