import RetryButton from "./RetryButton";
import styles from "./Loading.module.css";

interface Props {
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
  apiOnline?: boolean | null;
  retryAt?: number;
  title?: string;
  onReturn?: () => void;
}
export default function ErrorBox({
  message,
  onRetry,
  retryLabel = "Retry",
  apiOnline,
  retryAt,
  title = "Search interrupted",
  onReturn,
}: Props) {
  return (
    <div className={styles.notice} role="alert">
      <h2>
        <i aria-hidden="true" className={styles.warning}>
          !
        </i>
        {apiOnline === false ? "Search is offline" : title}
      </h2>
      <p aria-label="Failure details">{message}</p>
      {(onRetry || onReturn) && (
        <div className={styles.actions}>
          {onRetry && (
            <RetryButton until={retryAt} onClick={onRetry} label={retryLabel} />
          )}
          {onReturn && (
            <button type="button" onClick={onReturn}>
              Keep previous answer
            </button>
          )}
        </div>
      )}
    </div>
  );
}
